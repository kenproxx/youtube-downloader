"""Explicit GUI check: run with DISPLAY and a disposable APPDATA directory."""
import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main


def smoke():
    app = main.DownloaderApp()
    errors = []
    app.report_callback_exception = lambda *args: errors.append(args)
    try:
        for _ in range(20):
            app.update()
            time.sleep(.05)
        assert not errors, errors
        assert app.status_var.get() == app.tr('ready'), app.status_var.get()
        assert all(path.is_file() for path in main.runtime_paths())
        urls = app._parse_urls('https://youtube.com/watch?v=BaW_jenozKc, https://youtu.be/BaW_jenozKc')
        app._prepare_queue(urls)
        assert app.queue_items[1]['state'] == 'skip_duplicate'
        app.geometry('800x650')
        app.update()
        with tempfile.TemporaryDirectory() as directory:
            app.folder_var.set(directory)
            app.is_downloading = True
            app._toggle_pause()
            assert app.is_paused and not app.download_gate.is_set()
            assert str(app.quality_box['state']) == 'readonly'
            app._toggle_pause()
            assert not app.is_paused and app.download_gate.is_set()
            assert str(app.quality_box['state']) == 'disabled'
            app.is_downloading = False
        app.update()
        assert not errors, errors
        print('PASS: GUI/runtime, duplicate queue, resize, pause/resume and control states')
    finally:
        app.destroy()


if __name__ == '__main__':
    smoke()
