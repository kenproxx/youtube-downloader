"""Guard bounded scheduling, pause/stop, and per-video isolation."""
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
import main
try:
    from batch_downloads import run_download_pool, VideoTransfer, DownloadCancelled
except ImportError:
    run_download_pool = VideoTransfer = DownloadCancelled = None


class PoolTests(unittest.TestCase):
    def test_limits_one_through_eight(self):
        self.assertIsNotNone(run_download_pool, 'bounded video scheduler is missing')
        for limit in range(1,9):
            active = peak = 0
            lock = threading.Lock()
            gate = threading.Event(); gate.set()
            results = []
            def worker(index):
                nonlocal active, peak
                with lock:
                    active += 1; peak = max(peak,active)
                time.sleep(.025)
                with lock:
                    active -= 1
                return index
            run_download_pool(range(10),limit,worker,gate,threading.Event(),lambda i,value,error: results.append((i,value,error)))
            self.assertEqual(peak,limit)
            self.assertEqual(sorted((i,v) for i,v,e in results),[(i,i) for i in range(10)])
            self.assertTrue(all(e is None for i,v,e in results))

    def test_pause_blocks_new_work_and_removed_jobs_are_not_started(self):
        self.assertIsNotNone(run_download_pool)
        gate = threading.Event()
        stop = threading.Event()
        started = []
        removed = {1}
        thread = threading.Thread(target=run_download_pool,args=(range(3),1,lambda i: started.append(i),gate,stop,lambda *a: None),kwargs={'eligible':lambda i:i not in removed})
        thread.start()
        time.sleep(.08)
        self.assertEqual(started,[])
        gate.set(); thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(started,[0,2])

    def test_fatal_result_stops_pending_jobs(self):
        self.assertIsNotNone(run_download_pool)
        gate = threading.Event(); gate.set()
        stop = threading.Event()
        both = threading.Barrier(2)
        started = []
        def worker(index):
            started.append(index)
            both.wait(timeout=2)
            if index == 0:
                raise ValueError('fatal')
            stop.wait(2)
        def result(index,value,error):
            if error:
                stop.set()
        run_download_pool(range(8),2,worker,gate,stop,result)
        self.assertEqual(sorted(started),[0,1])

    def test_stop_unblocks_paused_scheduler(self):
        self.assertIsNotNone(run_download_pool)
        gate = threading.Event(); stop = threading.Event()
        thread = threading.Thread(target=run_download_pool,args=([0],1,lambda i:self.fail('started after cancellation'),gate,stop,lambda *a:None))
        thread.start(); stop.set(); thread.join(2)
        self.assertFalse(thread.is_alive())

    def test_limits_reject_invalid_values(self):
        self.assertIsNotNone(run_download_pool)
        for value in (0,9,-1,True,1.5,'8'):
            with self.assertRaises(ValueError):
                run_download_pool([],value,None,None,None,None)


class IsolationTests(unittest.TestCase):
    def test_aria2_launch_routes_to_the_owning_video(self):
        first,second = Mock(),Mock()
        for owner in (first,second):
            fd = SimpleNamespace(ydl=SimpleNamespace(params={'_aria2_runner':owner}))
            main._patched_aria2_call_process(fd,['aria2c'],{'id':'video'})
            owner.assert_called_once_with(['aria2c'],{'id':'video'})

    def test_context_does_not_share_progress_archive_or_watchdog(self):
        self.assertIsNotNone(VideoTransfer)
        app = SimpleNamespace(download_gate=threading.Event(),batch_stop_event=threading.Event())
        a,b = VideoTransfer(app,0,main.DownloaderApp), VideoTransfer(app,1,main.DownloaderApp)
        a.job_download_archive.add('youtube one')
        a.aria2_received_data=True
        a.current_runtime_skip_state='skip_existing'
        self.assertEqual(b.job_download_archive,set())
        self.assertFalse(b.aria2_received_data)
        self.assertIsNone(b.current_runtime_skip_state)
        self.assertNotEqual(a.current_queue_index,b.current_queue_index)
        self.assertIsNot(a.speed_lock,b.speed_lock)

    def test_cookie_file_is_private_to_each_video(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)/'cookies.txt'
            source.write_text('# Netscape HTTP Cookie File\n')
            app = SimpleNamespace(download_gate=threading.Event(),batch_stop_event=threading.Event())
            a,b = VideoTransfer(app,0,main.DownloaderApp), VideoTransfer(app,1,main.DownloaderApp)
            try:
                with patch.object(main.DownloaderApp,'_make_options',side_effect=lambda *args,**kwargs: {'cookiefile':str(source)}):
                    first = a._make_options()
                    second = b._make_options()
                self.assertNotEqual(first['cookiefile'],str(source))
                self.assertNotEqual(first['cookiefile'],second['cookiefile'])
                Path(first['cookiefile']).write_text('worker update')
                self.assertEqual(source.read_text(),'# Netscape HTTP Cookie File\n')
                self.assertEqual(Path(second['cookiefile']).read_text(),source.read_text())
            finally:
                a.close(); b.close()
            self.assertFalse(Path(first['cookiefile']).exists())

    def test_paused_watchdog_exits_cleanly_when_batch_is_stopped(self):
        app = SimpleNamespace(download_gate=threading.Event(),batch_stop_event=threading.Event(),
                              tr=lambda key,**kw:key,log=lambda text:None)
        app.download_gate.set()
        transfer=VideoTransfer(app,0,main.DownloaderApp)
        transfer.aria2_start_timeout_seconds=2
        errors=[]
        old=threading.excepthook
        threading.excepthook=lambda args:errors.append(args.exc_value)
        try:
            transfer._start_aria2_watchdog(2)
            app.download_gate.clear()
            time.sleep(.12)
            app.batch_stop_event.set()
            time.sleep(.3)
            self.assertEqual(errors,[])
        finally:
            transfer.close()
            threading.excepthook=old

    def test_new_process_is_paused_if_it_launches_during_global_pause(self):
        from unittest.mock import patch
        app=SimpleNamespace(batch_lock=threading.Lock(),batch_stop_event=threading.Event(),
                            is_paused=True,suspended_child_pids=set())
        transfer=VideoTransfer(app,0,main.DownloaderApp)
        process=Mock(pid=123)
        with patch('psutil.Process') as child:
            transfer._register_aria2_process(process)
            child.return_value.suspend.assert_called_once()
        self.assertIn(123,app.suspended_child_pids)

    def test_each_process_is_suspended_only_once_per_pause(self):
        from unittest.mock import patch
        import os
        for register_first in (False,True):
            app=SimpleNamespace(batch_lock=threading.Lock(), batch_stop_event=threading.Event(),
                                is_paused=True,suspended_child_pids=set())
            child=Mock(pid=123)
            child.name.return_value='aria2c'
            parent=Mock()
            parent.children.return_value=[child]
            transfer=VideoTransfer(app,0,main.DownloaderApp)
            with patch.object(main.psutil,'Process',side_effect=lambda pid:child if pid==123 else parent):
                if register_first:
                    transfer._register_aria2_process(Mock(pid=123))
                main.DownloaderApp._suspend_download_children(app)
                if not register_first:
                    transfer._register_aria2_process(Mock(pid=123))
                main.DownloaderApp._suspend_download_children(app)
                child.suspend.assert_called_once()
                main.DownloaderApp._resume_download_children(app)
                child.resume.assert_called_once()
            self.assertEqual(app.suspended_child_pids,set())

    def test_close_cleanup_targets_only_download_tools(self):
        from unittest.mock import patch
        self.assertTrue(hasattr(main.DownloaderApp,'_terminate_download_children'))
        children=[Mock() for _ in range(4)]
        for child,name in zip(children,('ffmpeg','aria2c','deno.exe','other-tool')):
            child.name.return_value=name
        with patch.object(main.psutil,'Process') as process:
            process.return_value.children.return_value=children
            main.DownloaderApp._terminate_download_children(SimpleNamespace())
        for child in children[:3]:
            child.kill.assert_called_once()
        children[3].kill.assert_not_called()

    def test_context_watchdog_only_kills_its_own_process(self):
        self.assertIsNotNone(VideoTransfer)
        app = Mock()
        a,b = VideoTransfer(app,0,main.DownloaderApp), VideoTransfer(app,1,main.DownloaderApp)
        a._aria2_process,b._aria2_process = Mock(),Mock()
        a._aria2_process.poll.return_value=None
        a._kill_aria2_processes()
        a._aria2_process.kill.assert_called_once()
        b._aria2_process.kill.assert_not_called()
        app._kill_aria2_processes.assert_not_called()



class BatchControllerTests(unittest.TestCase):
    def test_start_clears_the_previous_batchs_buffered_progress(self):
        from unittest.mock import patch
        app=Mock()
        app.is_downloading=False
        app._validate_ui_config.return_value=True
        app._prepare_queue.return_value=[]
        app.batch_stop_event=threading.Event()
        app.ui_state_lock=threading.Lock()
        app.aria2_watchdog_token=0
        app.suspended_child_pids=set()
        app.pending_progress_ui={'percent':100,'text':'previous batch complete'}
        app.pending_current_video_text='old title'
        app.pending_status_text='old status'
        with patch.object(main.threading,'Thread'):
            main.DownloaderApp._start_download(app,['new-url'])
        self.assertIsNone(app.pending_progress_ui)
        self.assertIsNone(app.pending_current_video_text)
        self.assertIsNone(app.pending_status_text)

    def test_fatal_error_resumes_paused_children_before_waiting_for_workers(self):
        from unittest.mock import patch
        from yt_dlp.utils import DownloadError
        app=Mock()
        app.queue_lock=threading.Lock(); app.batch_lock=threading.Lock()
        app.batch_stop_event=threading.Event(); app.download_gate=threading.Event(); app.download_gate.set()
        app.queue_items=[{'url':str(i),'state':'pending'} for i in range(3)]
        app.active_transfers={}; app.output_locks={}
        app._get_active_config.return_value={'simultaneous_videos':2,'folder':'/tmp','quality':'Best','container':'mp4','auth_browser':'none','cookie_file':'','connections':1}
        app._parallel_job_eligible.side_effect=lambda i:app.queue_items[i]['state'] in {'pending','extracting','downloading'}
        app._queue_update.side_effect=lambda i,**kw:app.queue_items[i].update(kw)
        app._looks_like_antibot.side_effect=main.DownloaderApp._looks_like_antibot
        app._looks_like_cookie_error.return_value=False
        app._looks_like_page_reload.return_value=False
        app._friendly_error.side_effect=str
        released=threading.Event()
        both=threading.Barrier(2)
        app._resume_download_children.side_effect=released.set
        class Transfer:
            def __init__(self,app,index,engine):
                self.index=index; self.job_download_archive=set(); self.current_runtime_skip_state=None
            def _wait_if_paused(self):
                pass
            def _download_url(self,*args):
                both.wait(timeout=2)
                if self.index==0:
                    app.download_gate.clear()
                    raise DownloadError("Sign in to confirm you're not a bot")
                released.wait(3)  # Like a suspended FFmpeg process being waited on.
                self.job_download_archive.add('one')
            def close(self):
                pass
        with patch.object(main,'VideoTransfer',Transfer), patch.object(main.random,'randint',return_value=0):
            thread=threading.Thread(target=main.DownloaderApp._parallel_download_worker,args=(app,[0,1,2]))
            thread.start()
            try:
                thread.join(1)
                self.assertFalse(thread.is_alive(),'coordinator deadlocked waiting for suspended child')
                self.assertEqual(app.queue_items[2]['state'],'not_run')
            finally:
                released.set(); app.download_gate.set(); thread.join(4)

    def test_controller_bounds_transfers_and_accounts_for_each_result(self):
        self.assertTrue(hasattr(main.DownloaderApp,'_parallel_download_worker'), 'batch controller is missing')
        from unittest.mock import patch
        app = Mock()
        app.queue_lock = threading.Lock(); app.batch_lock = threading.Lock()
        app.is_downloading=True; app.closing=False
        app.batch_stop_event = threading.Event(); app.download_gate = threading.Event(); app.download_gate.set()
        app.queue_items = [{'url':str(i),'state':'pending','title':str(i)} for i in range(6)]
        app.active_transfers = {}; app.output_locks = {}; app.batch_completed = 0
        app._get_active_config.return_value = {'simultaneous_videos':2,'folder':'/tmp','quality':'1080','container':'mp4','auth_browser':'none','cookie_file':'','connections':1}
        app._queue_update.side_effect = lambda i,**kw: app.queue_items[i].update(kw)
        app._parallel_job_eligible.side_effect = lambda i: not app.queue_items[i].get('removed')
        app._looks_like_antibot.return_value=False
        app._looks_like_cookie_error.return_value=False
        app._looks_like_page_reload.return_value=False
        active=peak=0
        lock=threading.Lock()
        class Transfer:
            def __init__(self,app,index,engine):
                self.index=index; self.percent=0; self.speed=0
                self.job_download_archive=set(); self.current_runtime_skip_state=None
                self.current_runtime_skip_reason=''
            def _wait_if_paused(self):
                pass
            def _download_url(self,*args):
                nonlocal active,peak
                with lock:
                    active+=1; peak=max(peak,active)
                time.sleep(.04)
                with lock:
                    active-=1
                if self.index==2:
                    raise ValueError('one video failed')
                self.job_download_archive.add(str(self.index))
            def close(self):
                pass
        with patch.object(main,'VideoTransfer',Transfer), patch.object(main.random,'randint',return_value=0):
            main.DownloaderApp._parallel_download_worker(app,list(range(6)))
        self.assertEqual(peak,2)
        self.assertEqual([q['state'] for q in app.queue_items],['done','done','error','done','done','done'])
        self.assertTrue(app.is_downloading, 'guard released before Tk finished resetting controls')
        self.assertEqual(app.active_transfers,{})
        counts=app._queue_ui_action.call_args.args[1]
        reason=app._queue_ui_action.call_args.args[2]
        with patch.object(main.messagebox,'showwarning'):
            main.DownloaderApp._finish_parallel_batch(app,counts,reason)
        self.assertFalse(app.is_downloading)


if __name__ == "__main__":
    unittest.main()
