"""Integration contracts for real range transfers and existing fallback."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from range_server import RangeServer
from download_support import run_worker


class RangeTransferTests(unittest.TestCase):
    def test_server_range_contract(self):
        with RangeServer(b'0123456789') as server:
            with urlopen(Request(server.url, headers={'Range':'bytes=2-5'})) as response:
                self.assertEqual(response.status,206)
                self.assertEqual(response.headers['Content-Range'],'bytes 2-5/10')
                self.assertEqual(response.read(),b'2345')
            from urllib.error import HTTPError
            with self.assertRaises(HTTPError) as raised:
                urlopen(Request(server.url,headers={'Range':'bytes=20-'}))
            self.assertEqual(raised.exception.code,416)

    def test_direct_transfer_integrity_and_parallelism(self):
        payload = bytes(range(256)) * (65536)
        for connections in (1,8):
            with self.subTest(connections=connections), RangeServer(payload, per_connection_bps=4*1024*1024) as server, tempfile.TemporaryDirectory() as temp:
                result = run_worker([sys.executable, str(Path(__file__).with_name('download_worker.py')), server.url, temp, str(connections), 'tuned', str(len(payload))], capture_output=True,text=True,timeout=35)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertEqual(hashlib.sha256((Path(temp)/'media.bin').read_bytes()).digest(), hashlib.sha256(payload).digest())
                if connections > 1:
                    self.assertGreater(server.peak_active,1)
                    self.assertTrue(any(r['status']==206 and r['range'] for r in server.requests))

    def test_server_ignoring_range_still_downloads_correctly(self):
        payload = b'no-range' * (512*1024)
        with RangeServer(payload,mode='ignore_range') as server, tempfile.TemporaryDirectory() as temp:
            result = run_worker([sys.executable,str(Path(__file__).with_name('download_worker.py')),server.url,temp,'8','tuned',str(len(payload))],capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual((Path(temp)/'media.bin').read_bytes(),payload)

    def test_secondary_range_refusal_can_finish_initial_stream(self):
        payload = b'refuse-ranges' * (512*1024)
        with RangeServer(payload,mode='reject_range',per_connection_bps=4*1024*1024) as server, tempfile.TemporaryDirectory() as temp:
            result = run_worker([sys.executable,str(Path(__file__).with_name('download_worker.py')),server.url,temp,'8','tuned',str(len(payload))],capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual((Path(temp)/'media.bin').read_bytes(),payload)

    def test_small_file_uses_one_effective_connection(self):
        payload = b'a' * (1024*1024)
        with RangeServer(payload) as server, tempfile.TemporaryDirectory() as temp:
            result = run_worker([sys.executable,str(Path(__file__).with_name('download_worker.py')),server.url,temp,'8','tuned',str(len(payload))],capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual((Path(temp)/'media.bin').read_bytes(),payload)
            self.assertIn('8 → 1',json.loads(result.stdout)['logs'][0])
            self.assertEqual(server.peak_active,1)

    def test_range_error_reaches_native_fallback(self):
        import main
        from unittest.mock import Mock
        from yt_dlp.utils import DownloadError
        payload = b'reject-range' * (512*1024)
        with RangeServer(payload,mode='reject_all') as server, tempfile.TemporaryDirectory() as temp:
            result = run_worker([sys.executable,str(Path(__file__).with_name('download_worker.py')),server.url,temp,'8','tuned',str(len(payload))],capture_output=True,text=True,timeout=30)
        self.assertNotEqual(result.returncode,0)
        error = DownloadError(result.stderr)
        self.assertIsNotNone(main.DownloaderApp._aria2_exit_code(error), result.stderr)
        for native_error in (None, DownloadError('native also failed')):
            app = Mock()
            app.aria2_disabled_for_job = False
            app.aria2_received_data = False
            app._looks_like_antibot.return_value = False
            app._looks_like_cookie_error.return_value = False
            app._looks_like_403.return_value = False
            app._aria2_exit_code.side_effect = main.DownloaderApp._aria2_exit_code
            app._make_options.side_effect = [{'path':'aria2'}, {'path':'native'}]
            app._download_with_page_reload_retry.side_effect = [error, native_error]
            if native_error:
                with self.assertRaisesRegex(DownloadError,'native also failed'):
                    main.DownloaderApp._download_url(app,'url','folder','1080','mp4','none','',8)
            else:
                self.assertTrue(main.DownloaderApp._download_url(app,'url','folder','1080','mp4','none','',8))
            self.assertTrue(app.aria2_disabled_for_job)
            self.assertTrue(app._make_options.call_args.kwargs['force_native'])
            self.assertEqual(app._download_with_page_reload_retry.call_args.args, ({'path':'native'},'url'))

    def test_native_options_preserved(self):
        import main
        from download_worker import HeadlessApp
        app = HeadlessApp()
        app.job_download_archive = set()
        app._queue_match_filter = lambda *args,**kwargs: None
        app._progress_hook = lambda data: None
        app._post_download_hook = lambda filename: None
        app.ffmpeg_path, _, app.deno_path, app.aria2c_path = main.runtime_paths()
        app._normal_format_selector = main.DownloaderApp._normal_format_selector
        app._hls_format_selector = main.DownloaderApp._hls_format_selector
        app._postprocessors_for_container = lambda *args,**kw: []
        app._build_auth_options = lambda *args: {}
        app.aria2_disabled_for_job = False
        for connections in (1,2,4,8,16):
            options = main.DownloaderApp._make_options(app,'/tmp','1080','mp4','none','',connections)
            self.assertEqual(options['concurrent_fragment_downloads'],connections)
            if connections > 1:
                self.assertEqual(options['external_downloader']['dash'],'native')
                self.assertEqual(options['external_downloader']['m3u8'],'native')
            for flag in ('force_native','hls_fallback'):
                options = main.DownloaderApp._make_options(app,'/tmp','1080','mp4','none','',connections,**{flag:True})
                self.assertNotIn('external_downloader',options)
