"""Run the actual batch UI and downloader against loopback media on Xvfb."""
import contextlib
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
from range_server import RangeServer


def smoke(limit=2, jobs=4, same_title=False):
    with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
        root = Path(directory)
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x240:rate=25','-t','1',
                        '-c:v','libx264','-preset','ultrafast',str(root/'source.mp4')],check=True)
        payload = (root/'source.mp4').read_bytes()
        servers = [stack.enter_context(RangeServer(payload,per_connection_bps=32*1024)) for _ in range(jobs)]
        urls = [server.url.replace('media.bin', 'video.mp4' if same_title else f'video{index}.mp4') for index,server in enumerate(servers)]
        app = main.DownloaderApp()
        errors=[]
        app.report_callback_exception=lambda *args:errors.append(args)
        app._fetch_oembed_title=lambda url:Path(url).stem
        app.folder_var.set(str(root/'downloads'))
        app.simultaneous_var.set(str(limit))
        app.connections_var.set('2')
        app.quality_var.set('Best')
        before = main.DownloaderApp._make_options
        def local_options(self,*args,**kwargs):
            options=before(self,*args,**kwargs)
            options['proxy']=''  # Only loopback traffic in this fixture.
            options['sleep_interval_requests']=0
            return options
        with patch.object(main.DownloaderApp,'_make_options',local_options), patch.object(main.random,'randint',return_value=0), patch.object(main.messagebox,'showinfo'), patch.object(main.messagebox,'showwarning'), patch.object(main.messagebox,'showerror'):
            deadline=time.monotonic()+35
            peak=0
            paused=False
            resumed=False
            timeout=False
            def poll():
                nonlocal peak,paused,resumed,timeout
                with app.batch_lock:
                    active=max(len(app.active_transfers), int(app.current_queue_index is not None))
                peak=max(peak,active)
                if active==limit and not paused:
                    app._toggle_pause()
                    assert app.is_paused
                    assert str(app.simultaneous_box['state'])=='disabled'
                    paused=True
                    app.after(300,resume)
                if time.monotonic()>deadline:
                    timeout=True
                    print("TIMEOUT", app.is_downloading, str(app.multi_btn["state"]), "errors", errors, flush=True)
                    import traceback, threading
                    for thread in threading.enumerate():
                        frame=sys._current_frames().get(thread.ident)
                        if frame is not None and thread is not threading.current_thread():
                            traceback.print_stack(frame)
                    app.batch_stop_event.set(); app.download_gate.set(); app._cancel_parallel_transfers()
                    app.quit(); return
                if not app.is_downloading and str(app.multi_btn['state'])=='normal':
                    app.quit(); return
                app.after(30,poll)
            def resume():
                nonlocal resumed
                app._toggle_pause()
                assert not app.is_paused
                resumed=True
            def start():
                app._start_download(urls)
                app.after(30,poll)
            app.after(250,start)
            try:
                app.mainloop()
                assert not timeout,[(q['state'],q.get('reason')) for q in app.queue_items]
                assert not errors,errors
                assert peak==limit,(peak,limit)
                assert paused and resumed
                if same_title:
                    assert sum(q['state']=='done' for q in app.queue_items)==1,app.queue_items
                    assert sum(q['state']=='skip_existing' for q in app.queue_items)==jobs-1,app.queue_items
                else:
                    assert all(q['state']=='done' for q in app.queue_items),app.queue_items
                for index in range(1 if same_title else jobs):
                    output=root/'downloads'/('video.mp4' if same_title else f'video{index}.mp4')
                    assert hashlib.sha256(output.read_bytes()).digest()==hashlib.sha256(payload).digest()
                assert str(app.simultaneous_box['state'])=='readonly'
                app._save_settings()
                assert main.load_settings()['simultaneous_videos']==str(limit)
                app._toggle_language()
                assert app.simultaneous_label['text']==app.tr('simultaneous_videos')
                print(f'PASS: {jobs} real video downloads, peak {peak}, pause/resume, hashes, settings and translation')
            finally:
                app._on_close()


if __name__=='__main__':
    smoke(int(sys.argv[1]) if len(sys.argv)>1 else 2,int(sys.argv[2]) if len(sys.argv)>2 else 4, '--same-title' in sys.argv)
