"""Bounded batch scheduling and private transfer state for each video."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from collections import deque
import heapq
from pathlib import Path
import threading


class DownloadCancelled(Exception):
    """A batch was closed or stopped after an authentication/player failure."""


def run_download_pool(jobs, limit, worker, gate, stop_event, on_result,
                      *, eligible=lambda index: True, next_delay=lambda: 0):
    """Keep at most `limit` jobs in flight; never enqueue the whole batch.

    Callbacks run in the coordinator. A released slot has an optional cooldown,
    so one completed video doesn't stop other videos from making progress.
    """
    if type(limit) is not int or not 1 <= limit <= 8:
        raise ValueError('simultaneous videos must be an integer from 1 to 8')
    import time
    pending = deque(jobs)
    slots = [0.0] * limit
    active = {}
    with ThreadPoolExecutor(max_workers=limit, thread_name_prefix='video') as pool:
        while pending or active:
            while (pending and slots and slots[0] <= time.monotonic()
                   and gate.is_set() and not stop_event.is_set()):
                index = pending.popleft()
                if not eligible(index):
                    continue
                heapq.heappop(slots)
                active[pool.submit(worker,index)] = index
            if stop_event.is_set():
                pending.clear()
            if not active:
                if pending:
                    stop_event.wait(.05)
                continue
            done, _ = wait(active, timeout=.05, return_when=FIRST_COMPLETED)
            for future in done:
                index = active.pop(future)
                try:
                    value = future.result()
                    error = None
                except Exception as exc:
                    value, error = None, exc
                on_result(index,value,error)
                heapq.heappush(slots,time.monotonic()+max(0,next_delay()) if pending else 0)


class VideoTransfer:
    """Reuse the app's download engine, with explicit per-video method binding.

    GUI/queue operations delegate to the app's thread-safe buffers. Engine
    methods bind to this object, so progress, retries, archive and watchdog
    state cannot accidentally refer to another active video.
    """
    ENGINE_METHODS = frozenset({
        '_download_url', '_download_with_page_reload_retry', '_download_hls_fallback',
        '_progress_hook', '_queue_match_filter', 'handle_ydl_message',
        '_set_current_video_title', '_run_aria2_process_with_progress',
        '_parse_aria2_progress_line', '_reset_speed_estimator',
        '_native_speed_and_eta', '_start_aria2_watchdog', '_stop_aria2_watchdog',
    })

    def __init__(self, app, index, engine_type):
        self.app = app
        self.engine_type = engine_type
        self.current_queue_index = index
        self.current_runtime_skip_state = None
        self.current_runtime_skip_reason = ''
        self.job_download_archive = set()
        self.aria2_disabled_for_job = False
        self.aria2_active = False
        self.aria2_received_data = False
        self.aria2_watchdog_token = 0
        self.aria2_start_timeout_seconds = 10
        self._aria2_process = None
        self.process_lock = threading.Lock()
        self.speed_lock = threading.Lock()
        self.speed_samples = []
        self.speed_transfer_key = None
        self.speed_window_seconds = 4.0
        self.percent = 0
        self.speed = 0
        self.output_lock = None
        self.output_key = None
        self._cookie_directory = None
        self.folder = None
        self.container = None

    def __getattr__(self, name):
        if name in self.ENGINE_METHODS:
            return self.engine_type.__dict__[name].__get__(self, type(self))
        return getattr(self.app,name)

    def _make_options(self, *args, **kwargs):
        options = self.engine_type._make_options(self,*args,**kwargs)
        options['_aria2_runner'] = self._run_aria2_process_with_progress
        options['socket_timeout'] = 15
        # yt-dlp saves its cookie jar on exit. Never let concurrent sessions
        # rewrite the user's source cookies.txt or each other's jar.
        if options.get('cookiefile'):
            if self._cookie_directory is None:
                import tempfile
                import shutil
                self._cookie_directory = tempfile.TemporaryDirectory(prefix='youtube-downloader-cookies-')
                shutil.copyfile(options['cookiefile'], Path(self._cookie_directory.name)/'cookies.txt')
            options['cookiefile'] = str(Path(self._cookie_directory.name)/'cookies.txt')
        return options

    def _wait_if_paused(self):
        while not self.app.download_gate.wait(.1):
            if self.app.batch_stop_event.is_set():
                raise DownloadCancelled()
        if self.app.batch_stop_event.is_set():
            raise DownloadCancelled()

    def log(self, message):
        self.app.log(f'[{self.current_queue_index + 1}] {message}')

    def set_status(self, message):
        self._wait_if_paused()

    def _set_current_video_text(self, text):
        pass  # Titles belong to queue rows; the header describes the batch.

    def _set_progress_ui(self, *, percent=None, text=None):
        if percent is not None:
            with self.app.batch_lock:
                self.percent = max(0,min(100,percent))
        if text:
            self.app._queue_update(self.current_queue_index,reason=text)
        self.app._update_parallel_progress()

    def _update_progress_display(self, **kwargs):
        with self.app.batch_lock:
            self.speed = kwargs.get('speed') or 0
        self.engine_type._update_progress_display(self,**kwargs)

    def _register_aria2_process(self, process):
        import psutil
        with self.process_lock, self.app.batch_lock:
            self._aria2_process = process
            try:
                if self.app.batch_stop_event.is_set():
                    process.kill()
                elif self.app.is_paused and process.pid not in self.app.suspended_child_pids:
                    psutil.Process(process.pid).suspend()
                    self.app.suspended_child_pids.add(process.pid)
            except (OSError, psutil.NoSuchProcess, psutil.AccessDenied):
                pass

    def _kill_aria2_processes(self):
        import psutil
        with self.process_lock:
            process = self._aria2_process
            try:
                if process is not None and process.poll() is None:
                    process.kill()
                    return True
            except (OSError, psutil.NoSuchProcess):
                pass
        return False

    def _queue_match_filter(self, info_dict, *, incomplete=False):
        self._wait_if_paused()
        # Title-only filenames can collide even for distinct video IDs. Reserve
        # the sanitized destination stem before yt-dlp starts writing bytes.
        if not incomplete and self.output_lock is None:
            import yt_dlp
            title = info_dict.get('title') or info_dict.get('id') or 'video'
            with yt_dlp.YoutubeDL({'quiet':True,'outtmpl':'%(title).180B.%(ext)s'}) as formatter:
                filename = formatter.prepare_filename({'title':title,'ext':self.container})
            key = str(Path(self.folder).resolve() / Path(filename).stem).casefold()
            with self.app.batch_lock:
                lock = self.app.output_locks.setdefault(key,threading.Lock())
            while not lock.acquire(timeout=.1):
                self._wait_if_paused()
            self.output_lock, self.output_key = lock, key
            self._wait_if_paused()
        return self.engine_type._queue_match_filter(self,info_dict,incomplete=incomplete)

    def close(self):
        self._stop_aria2_watchdog()
        self._kill_aria2_processes()
        if self.output_lock is not None:
            self.output_lock.release()
            self.output_lock = None
        if self._cookie_directory is not None:
            self._cookie_directory.cleanup()
            self._cookie_directory = None
