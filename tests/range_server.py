"""Loopback-only Range fixture and controlled link simulator (not product code)."""
import http.server
import re
import threading
import time


class RangeServer:
    def __init__(self, payload, *, mode='range', per_connection_bps=0, total_bps=0,
                 startup_delay=0, slow_first=False):
        self.payload = payload
        self.mode = mode
        self.per_connection_bps = per_connection_bps
        self.total_bps = total_bps
        self.startup_delay = startup_delay
        self.slow_first = slow_first
        self.requests = []
        self.peak_active = 0
        self.active = 0
        self.lock = threading.Lock()
        self.next_slot = 0
        fixture = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *args):
                pass

            def do_HEAD(self):
                self.serve(False)

            def do_GET(self):
                self.serve(True)

            def serve(self, body):
                start, end, status = 0, len(payload)-1, 200
                raw_range = self.headers.get('Range')
                if fixture.mode == 'reject_all' or (raw_range and fixture.mode == 'reject_range'):
                    status = 403
                elif raw_range and fixture.mode != 'ignore_range':
                    match = re.fullmatch(r'bytes=(\d+)-(\d*)',raw_range)
                    if not match:
                        status = 416
                    else:
                        start = int(match[1])
                        end = min(int(match[2]) if match[2] else end,end)
                        status = 206 if start <= end else 416
                length = end-start+1 if status in (200,206) else 0
                content_range = f'bytes {start}-{end}/{len(payload)}' if status == 206 else None
                record = {'method':self.command, 'range':raw_range, 'status':status,
                          'content_range':content_range, 'bytes':0}
                with fixture.lock:
                    fixture.requests.append(record)
                    ordinal = len([r for r in fixture.requests if r['method']=='GET'])
                    fixture.active += int(body)
                    fixture.peak_active = max(fixture.peak_active,fixture.active)
                try:
                    if fixture.startup_delay:
                        time.sleep(fixture.startup_delay)
                    self.send_response(status)
                    self.send_header('Content-Length',str(length))
                    self.send_header('Content-Type','application/octet-stream')
                    self.send_header('Accept-Ranges','bytes' if fixture.mode != 'ignore_range' else 'none')
                    if content_range:
                        self.send_header('Content-Range',content_range)
                    if status == 416:
                        self.send_header('Content-Range',f'bytes */{len(payload)}')
                    self.end_headers()
                    if not body or not length:
                        return
                    bps = fixture.per_connection_bps
                    if fixture.slow_first and ordinal == 1:
                        bps = min(bps or 512*1024,512*1024)
                    for offset in range(start,end+1,64*1024):
                        chunk = payload[offset:min(end+1,offset+64*1024)]
                        delay = len(chunk)/bps if bps else 0
                        if fixture.total_bps:
                            with fixture.lock:
                                now = time.monotonic()
                                slot = max(now,fixture.next_slot)
                                fixture.next_slot = slot+len(chunk)/fixture.total_bps
                                delay = max(delay,fixture.next_slot-now)
                        if delay:
                            time.sleep(delay)
                        self.wfile.write(chunk)
                        self.wfile.flush()
                        record['bytes'] += len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # aria2 can split/reassign a range before its handler ends
                finally:
                    with fixture.lock:
                        fixture.active -= int(body)

        self.server = http.server.ThreadingHTTPServer(('127.0.0.1',0), Handler)
        self.server.daemon_threads = True
        self.url = f'http://127.0.0.1:{self.server.server_port}/media.bin'
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
