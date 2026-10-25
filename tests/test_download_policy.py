"""Catch excess connections, unsafe argument rewriting and transport regressions."""
import io
import unittest
from unittest.mock import Mock, patch
import main

MIB = 1024 * 1024


class ConnectionPolicyTests(unittest.TestCase):
    def test_known_sizes_limit_connections(self):
        self.assertTrue(hasattr(main, 'aria2_connection_limit'), 'connection policy is missing')
        for requested, size, want in [(16,MIB,1), (16,2*MIB,2), (16,8*MIB,8), (8,64*MIB,8), (1,64*MIB,1)]:
            with self.subTest(requested=requested, size=size):
                self.assertEqual(main.aria2_connection_limit(requested, {'filesize':size}), want)

    def test_boundaries_and_unknown_metadata(self):
        for requested in (1,2,4,8,16):
            for size, want in ((2*MIB-1,1), (2*MIB,min(requested,2)), (2*MIB+1,min(requested,2))):
                self.assertEqual(main.aria2_connection_limit(requested, {'filesize':size}), want)
            for invalid in (None, 0, -1, True, '1048576', 1.5):
                self.assertEqual(main.aria2_connection_limit(requested, {'filesize':invalid, 'filesize_approx':MIB}), requested)
            self.assertEqual(main.aria2_connection_limit(requested, {'filesize_approx':MIB}), requested)

    def test_only_effective_connection_options_are_changed(self):
        for flags in (['-x16','-s16','-x','8','-s','8'], ['--max-connection-per-server=8','--split=8'], ['--max-connection-per-server','8','--split','8']):
            prefix = ['aria2c','--header','-x16','--header','Authorization: opaque','--all-proxy=http://proxy:8080','--check-certificate=true','--out','-s16']
            suffix = ['--','https://example.test/video?token=-x16']
            cmd = prefix + flags + suffix
            original = cmd.copy()
            actual, requested, effective = main.tune_aria2_command(cmd, {'url':suffix[1], 'filesize':MIB})
            self.assertEqual((requested,effective), (8,1))
            self.assertEqual(actual, prefix + ['-x','1','-s','1'] + suffix)
            self.assertEqual(cmd, original)

    def test_no_rewrite_for_unknown_size_or_other_protocols(self):
        cmd = ['aria2c','-x8','-s8','--','https://example.test/video']
        for info in ({'url':cmd[-1]}, {'url':cmd[-1], 'filesize_approx':MIB}, {'url':'ftp://example.test/file','filesize':MIB}, {'url':cmd[-1], 'protocol':'m3u8_native','filesize':MIB}):
            self.assertEqual(main.tune_aria2_command(cmd, info)[0], cmd)

    def test_missing_or_malformed_flags_are_not_guessed(self):
        for flags in ([], ['-x','bad','-s','8'], ['-x0','-s8'], ['-x8'], ['-x8','-s8','-x','bad']):
            cmd = ['aria2c'] + flags + ['--','https://example.test/video']
            self.assertEqual(main.tune_aria2_command(cmd, {'url':cmd[-1], 'filesize':MIB})[0], cmd)

    def test_mismatched_limits_do_not_raise_either_limit(self):
        cmd = ['aria2c','-x2','-s8','--','https://example.test/video']
        actual, requested, effective = main.tune_aria2_command(cmd, {'url':cmd[-1],'filesize':MIB})
        self.assertEqual((requested,effective), (2,1))
        self.assertEqual(actual[1:5], ['-x','1','-s','1'])

    def test_progress_is_delivered_before_process_exit(self):
        # A missed CR/LF leaves the watchdog blind during long healthy transfers.
        parsed = []
        first = b"[#abc 1MiB/8MiB(12%) CN:8 DL:1MiB ETA:7s]"
        owner = self

        class ProgressStream(io.BytesIO):
            def read(self, size=-1):
                if self.tell() == len(first) + 1:
                    owner.assertEqual(parsed, [first.decode()])
                return super().read(size)

        for newline in (b"\r", b"\n"):
            parsed.clear()
            app = Mock()
            app._parse_aria2_progress_line.side_effect = lambda line: parsed.append(line) or True
            process = Mock(stdout=ProgressStream(first + newline + b"finished\n"))
            process.poll.return_value = 0
            process.wait.return_value = 0
            with patch.object(main.subprocess, 'Popen', return_value=process):
                main.DownloaderApp._run_aria2_process_with_progress(app, ['aria2c','-x8','-s8','--','https://example.test/video'], {'url':'https://example.test/video'})

    def test_launch_uses_effective_limit_and_translated_log(self):
        for language in ('en','vi'):
            app = Mock()
            app.tr.side_effect = lambda key, **kw: main.TRANSLATIONS[language][key].format(**kw)
            proc = Mock(stdout=io.BytesIO(b''))
            proc.poll.return_value = 0
            proc.wait.return_value = 0
            cmd = ['aria2c','-x8','-s8','--','https://example.test/file']
            with patch.object(main.subprocess, 'Popen', return_value=proc) as launch:
                result = main.DownloaderApp._run_aria2_process_with_progress(app, cmd, {'url':cmd[-1],'filesize':MIB})
            self.assertEqual(result[2], 0)
            self.assertEqual(launch.call_args.args[0][1:5], ['-x','1','-s','1'])
            app._start_aria2_watchdog.assert_called_once_with(1)
            self.assertIn('8', app.log.call_args.args[0])
            self.assertIn('1', app.log.call_args.args[0])
            self.assertNotIn('https://', app.log.call_args.args[0])


if __name__ == '__main__':
    unittest.main()
