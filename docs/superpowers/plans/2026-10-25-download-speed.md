# Aria2 Download Speed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Giảm kết nối thừa cho file nhỏ và kiểm chứng hiệu quả tải nhiều đoạn của aria2 bằng số đo có thể lặp lại.

**Architecture:** Tính giới hạn kết nối từ metadata chính xác tại điểm khởi chạy aria2 trong `main.py`. Giữ bộ lập lịch của aria2, đường truyền xác thực/proxy của yt-dlp và downloader native cho DASH/HLS. Test và benchmark dùng HTTP server cục bộ có hỗ trợ Range, không cần truy cập YouTube.

**Tech Stack:** Python 3, unittest, threading/http.server, yt-dlp, aria2, Tkinter/Xvfb; không thêm dependency.

**Spec:** `docs/superpowers/specs/2026-10-25-download-speed-design.md` (người dùng duyệt ngày 2026-10-25).

## Global Constraints

- Giữ Python/Tkinter, yt-dlp, FFmpeg và bản đóng gói Windows.
- Không thêm dependency sản phẩm, downloader riêng hoặc chức năng mới vào giao diện.
- Không thay đổi cơ chế xác thực, định dạng video hay tải DASH/HLS bằng native downloader.
- Giữ lựa chọn 1/2/4/8/16 của người dùng làm giới hạn trên.
- Không thêm yêu cầu HEAD để dò kích thước và không thêm lượt trích xuất YouTube.
- Giữ kích thước phần cơ sở 1 MiB và bộ chọn phần mặc định của aria2 làm mốc.
- Bảo toàn pause/resume, tiến độ, cookie/header/proxy, kiểm tra TLS và fallback native.
- Không cam kết một hệ số tăng tốc trên YouTube; build .exe cần máy Windows.
- Dùng checkout hiện tại của môi trường cloud đã cô lập; không tạo worktree nếu người dùng chưa yêu cầu.

## Review Focus

- Metadata sai hoặc chỉ ước lượng: giữ giới hạn đã chọn, không hạ số kết nối dựa trên dữ liệu không đáng tin.
- Cờ trùng/lồng với header và URL chứa chuỗi giống tùy chọn: chỉ sửa tùy chọn thật trước dấu `--`.
- Máy chủ bỏ qua Range: không ghép sai dữ liệu hoặc lặp retry vô hạn.
- aria2 thất bại: native fallback vẫn được gọi và trạng thái không báo thành công giả.
- Pause, tiến độ và DASH/HLS: chính sách HTTP không làm thay đổi đường chạy sẵn có.

---

### Task 1: Chính sách kết nối theo từng file và tích hợp

**Files:** Modify `main.py`; Create `tests/test_download_policy.py`.

**Interfaces:**
- Produce `aria2_connection_limit(requested: int, info_dict: dict) -> int` trong `main.py`.
- Produce `tune_aria2_command(cmd: list[str], info_dict: dict) -> tuple[list[str], int, int]`, trả command mới, requested và effective; không thay list đầu vào.
- Integrate vào đầu `DownloaderApp._run_aria2_process_with_progress` trước watchdog/Popen.

- [x] Viết unit tests bằng unittest cho công thức: size nguyên dương từ `filesize` là chính xác; size < 2 MiB dùng 1; còn lại `min(requested, size // (1024 * 1024))`. Không biết size giữ requested. Dùng bảng ca `(16,1 MiB)->1`, `(16,2 MiB)->2`, `(16,8 MiB)->8`, `(8,64 MiB)->8`, `(1,64 MiB)->1`.
- [x] Thêm ca `filesize` = None/0/-1/True/chuỗi/float và chỉ có `filesize_approx`: giữ requested. Kiểm tra tất cả giới hạn 1/2/4/8/16 ở biên 2 MiB ±1 byte.
- [x] Thêm tests cho command có cờ mặc định `-x16/-s16`, cờ cấu hình `-x 8/-s 8` hoặc dạng dài `--split=8`, `--max-connection-per-server=8`: đọc giá trị hiệu lực cuối cùng; chuẩn hóa cờ kết nối trước `--`; giữ nguyên executable, header, cookie, proxy, TLS, output và mọi đối số sau `--`. Command không có cấu hình đọc được giữ nguyên, không đoán tăng kết nối.
- [x] Chạy `source /workspace/ytd-setup/activate.sh; python -m unittest discover -s tests -p test_download_policy.py -v`; xác nhận thất bại do thiếu hàm mới.
- [x] Cài hai hàm, dùng `filesize` duy nhất, chỉ xử lý HTTP/HTTPS trực tiếp. Không thay command FTP/manifest. Chuẩn hóa -x/-s khi cần điều chỉnh; không đụng cờ không liên quan.
- [x] Nối command đã điều chỉnh vào watchdog/Popen; thêm khóa log `aria2_connections_adjusted` Việt/Anh với requested/effective, chỉ ghi khi số kết nối đổi; không ghi URL/header. Giữ nguyên các nhánh fallback và cơ chế pause.
- [x] Thêm tests tích hợp bằng mock Popen/watchdog/log: Popen nhận đúng command, watchdog nhận effective, cả hai ngôn ngữ có thông báo, command gốc không bị sửa.
- [x] Chạy lại unit tests cho tới khi pass; commit `feat: adapt aria2 connections to exact file size`.

### Task 2: Kiểm thử Range thực và fallback

**Files:** Create `tests/range_server.py`, `tests/test_download_integration.py`.

**Interfaces:**
- Produce `RangeServer(payload: bytes, *, mode: str = 'range', per_connection_bps: int = 0, total_bps: int = 0)` dạng context manager; expose `.url`, `.requests`, `.peak_active`; bind duy nhất 127.0.0.1 với port tự cấp.
- Mỗi request record gồm method, Range, status, Content-Range và byte count; server hỗ trợ HEAD, GET 200, GET Range 206, Range ngoài file 416, mode `ignore_range` và `reject_range`.
- Consume hai hàm Task 1 và đường chạy yt-dlp/aria2 thực; lưu outputs trong TemporaryDirectory.

- [x] Viết tests xác nhận fixture trả đúng byte với 206/Content-Range và 416; chạy bằng unittest để xác nhận thiếu fixture trước khi cài.
- [x] Cài fixture, shutdown/join trong finally; giới hạn tổng dùng bộ điều tiết chia sẻ giữa các handler, không nhân tốc độ tổng theo số kết nối.
- [x] Viết integration tests: tải file 16 MiB với 1 và 8 kết nối bằng yt-dlp và aria2 thật qua điểm launch của app, kiểm tra SHA-256, hoàn tất exit 0, có Range 206 và peak_active > 1 ở lượt nhiều kết nối. Dùng per-connection throttle để bảo đảm có thời gian quan sát song song.
- [x] Thêm tests mode ignore_range kiểm tra file đúng và không treo; reject_range kiểm tra lỗi aria2 thực, rồi dùng lỗi này kiểm tra `_download_url` gọi native fallback bằng mock, không báo thành công khi native cũng lỗi. Đặt timeout subprocess hữu hạn và dọn tiến trình con do test tạo.
- [x] Pin options DASH/HLS: `_make_options` vẫn chọn native và giữ `concurrent_fragment_downloads` theo lựa chọn; kiểm tra force_native/hls_fallback không dùng aria2.
- [x] Chạy `python -m unittest discover -s tests -v`, sửa vấn đề phát hiện theo phạm vi; chạy GUI smoke trên Xvfb với runtime đã cài. Test yêu cầu aria2 phải chạy khi xác minh trong cloud, không dùng kết quả skipped để tuyên bố pass tích hợp.
- [x] Commit `test: verify ranged downloads and native fallback`.

### Task 3: Benchmark và tài liệu kết quả

**Files:** Create `tools/benchmark_downloads.py`, `docs/download-speed-benchmark.md`; Modify `README.md`, `README_vi.md`.

**Interfaces:** `python tools/benchmark_downloads.py --runs 3 --output <json-path>` dùng RangeServer, Task 1 và pipeline yt-dlp/aria2; xuất từng lượt, trung vị, SHA-256, connection peak, số Range requests, phiên bản công cụ và tham số fixture.

- [x] Viết script benchmark ba cấu hình: một kết nối, cấu hình cũ, cấu hình mới; cùng payload 1 MiB và 16 MiB. Hai môi trường mô phỏng: giới hạn mỗi kết nối 2 MiB/s và giới hạn tổng 8 MiB/s. Chạy 3 lượt/cấu hình/tình huống, đổi thứ tự cấu hình giữa các lượt để giảm thiên lệch; toàn bộ output đặt ngoài checkout.
- [x] Thêm trường hợp một kết nối chậm và độ trễ khởi tạo cố định; báo thời gian cùng lỗi nếu có, không che lỗi bằng retry vô hạn. Giữ timeout và ngưỡng tốc độ hiện có nếu chưa có bằng chứng đủ mạnh để thay.
- [x] Chạy benchmark bằng runtime đã kích hoạt; xác nhận mọi output có hash đúng. So sánh trung vị và độ phân tán, phân biệt tăng tốc so với 1 kết nối và tăng tốc so với cấu hình cũ. Không gọi tối ưu nhanh hơn nếu số liệu không chứng minh được.
- [x] Ghi bảng kết quả thực vào tài liệu, kèm cách chạy và giới hạn mô phỏng; cập nhật README hai ngôn ngữ về connections là giới hạn trên và nguyên nhân nhiều kết nối không luôn nhanh hơn.
- [x] Chạy toàn bộ tests và GUI smoke sau thay đổi cuối; kiểm tra git diff không có token, output media hoặc cache; commit `docs: document measured aria2 download performance`.

## Self-review

Đã đối chiếu phạm vi thiết kế với ba task: chính sách và log ở Task 1; Range, lỗi và native fallback ở Task 2; các điều kiện mạng, số đo và tài liệu ở Task 3. Năm failure modes ở Review Focus đều có kiểm thử hoặc xác minh riêng. Đã hoàn thành ba task. Benchmark không chứng minh tăng tốc ổn định so với cấu hình cũ; giữ bộ chia phần và timeout cơ sở.
