"""Finite subprocess target: exercise the product launch hook without a display."""
import json
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
import yt_dlp


class HeadlessApp:
    # Keep real command execution and progress parsing; replace only GUI sinks
    # and watchdog with the caller's finite subprocess deadline.
    _run_aria2_process_with_progress = main.DownloaderApp._run_aria2_process_with_progress
    _parse_aria2_progress_line = main.DownloaderApp._parse_aria2_progress_line
    _aria2_size_to_bytes = staticmethod(main.DownloaderApp._aria2_size_to_bytes)
    _parse_aria2_eta = staticmethod(main.DownloaderApp._parse_aria2_eta)

    def __init__(self):
        self.logs = []
        self.progress = []
        self.aria2_active = False
        self.aria2_received_data = False

    def tr(self, key, **kwargs):
        return main.TRANSLATIONS['en'][key].format(**kwargs)

    def log(self, text):
        self.logs.append(text)

    def _start_aria2_watchdog(self, connections):
        self.aria2_active = True

    def _stop_aria2_watchdog(self):
        self.aria2_active = False

    def _update_progress_display(self, **kwargs):
        self.progress.append(kwargs)


def download(url, directory, connections, profile, size):
    app = HeadlessApp()
    main._ACTIVE_DOWNLOADER_APP = app
    if profile in ('baseline','single'):
        main.tune_aria2_command = lambda cmd, info: (list(cmd),connections,connections)
    paths = main.runtime_paths()
    options = {
        'outtmpl':str(Path(directory)/'media.bin'),
        'external_downloader': str(paths[3]),
        'external_downloader_args': {'aria2c':[
            '-x',str(connections),'-s',str(connections),'-k','1M',
            '--file-allocation=none','--summary-interval=1','--show-console-readout=true',
            '--enable-color=false','--console-log-level=warn','--no-conf=true',
            '--connect-timeout=8','--timeout=15','--max-tries=2','--retry-wait=1',
        ]},
        'quiet':True, 'noprogress':True, 'proxy':'', 'retries':0,
    }
    info = {'id':'media','title':'media','ext':'bin','url':url,'protocol':'http'}
    if size > 0:
        info['filesize'] = size
    start = time.monotonic()
    with yt_dlp.YoutubeDL(options) as dl:
        dl.process_info(info)
    print(json.dumps({'seconds':time.monotonic()-start,'logs':app.logs,
                      'progress_updates':len(app.progress)}))


if __name__ == '__main__':
    download(sys.argv[1],sys.argv[2],int(sys.argv[3]),sys.argv[4],int(sys.argv[5]))
