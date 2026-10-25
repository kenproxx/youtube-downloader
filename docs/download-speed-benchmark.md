# Đo tốc độ tải aria2

Đo ngày 2026-10-25 trên Linux cloud, Python 3.12, aria2 version 1.37.0, yt-dlp 2026.10.21.

## Kết quả

**Chưa có bằng chứng tăng tốc ổn định so với cấu hình nhiều kết nối cũ.** Aria2 vốn đã tự tránh chia file quá nhỏ. Chính sách mới làm rõ giới hạn hữu ích theo file, không thay bộ lập lịch aria2 hoặc tăng số kết nối vượt lựa chọn người dùng.

Số đo dưới đây là trung vị của 3 lượt, đơn vị giây. Khoảng trong ngoặc là min–max.

| File | Mô phỏng | Một kết nối | Cấu hình cũ (8) | Theo kích thước (tối đa 8) |
|---|---|---:|---:|---:|
| 1 MiB | per_connection | 0.570 (0.570–0.591) | 0.575 (0.574–0.577) | 0.571 (0.570–0.573) |
| 1 MiB | total_cap | 0.195 (0.194–0.214) | 0.193 (0.192–0.199) | 0.194 (0.191–0.196) |
| 1 MiB | slow_connection | 2.075 (2.070–2.083) | 2.075 (2.069–2.078) | 2.069 (2.067–2.081) |
| 1 MiB | startup_latency | 0.718 (0.717–0.723) | 0.720 (0.720–0.721) | 0.719 (0.719–0.720) |
| 16 MiB | per_connection | 8.104 (8.103–8.108) | 1.074 (1.074–1.079) | 1.076 (1.071–1.081) |
| 16 MiB | total_cap | 2.099 (2.095–2.100) | 2.068 (2.067–2.083) | 2.081 (2.074–2.084) |
| 16 MiB | slow_connection | 32.119 (32.111–32.150) | 2.070 (2.069–2.079) | 2.073 (2.070–2.073) |
| 16 MiB | startup_latency | 8.254 (8.251–8.260) | 1.375 (1.374–1.389) | 1.380 (1.373–1.381) |

Tải nhiều kết nối có lợi rõ khi mỗi kết nối bị giới hạn: file 16 MiB mất khoảng 8,1 giây với một kết nối và 1,1 giây với 8 kết nối. Đây là khả năng đã có của aria2 trong project. Khi băng thông tổng bị giới hạn, cả ba cấu hình mất khoảng 2,1 giây. Không lấy những con số này làm cam kết trên YouTube.

Một lỗi độc lập đã được sửa: bộ đọc stdout trước đây so sánh với chuỗi `\\r`/`\\n` thay vì byte CR/LF. Vì vậy tiến độ có thể bị giữ tới khi tiến trình kết thúc, khiến watchdog tưởng chưa có dữ liệu và hủy một lượt tải tốt sau 10 giây. Regression test xác nhận tiến độ nay được gửi trước EOF với cả CR và LF.

## Phương pháp và giới hạn

- 72 lượt tải qua yt-dlp và aria2 thật, mỗi lượt tải vào thư mục tạm mới; kiểm tra SHA-256 của mọi file.
- `single` là aria2 một kết nối để cô lập tác động chia đoạn; lựa chọn 1 trong GUI vẫn dùng native yt-dlp như trước.
- `baseline` dùng cờ kết nối cũ nhưng cũng áp dụng bản sửa đọc tiến độ, để chỉ so sánh chính sách kết nối. Benchmark không định lượng phần tránh watchdog hủy nhầm.
- `per_connection`: mỗi kết nối 2 MiB/s. `total_cap`: tổng 8 MiB/s chia sẻ giữa các handler.
- `slow_connection`: như per_connection nhưng kết nối GET đầu tiên giới hạn 512 KiB/s. `startup_latency`: thêm 150 ms trước phản hồi mỗi request.
- Fixture HTTP Range chạy trên loopback, điều tiết ở tầng ứng dụng bằng Python, không mô phỏng đầy đủ TCP/TLS/CDN. Các lượt chạy đổi thứ tự cấu hình và ghi trung vị cùng độ phân tán.
- Giữ piece size 1 MiB, bộ chọn phần mặc định và timeout cũ vì không có bằng chứng đủ mạnh để thay.
- Kiểm thử chuyển dữ liệu thay phần hiển thị GUI bằng bộ nhận headless; điểm khởi chạy aria2 và parser là mã thật. GUI/runtime/pause/resume được chạy riêng trên Xvfb.
- Tải YouTube thật và build Windows .exe chưa được kiểm chứng trong thay đổi này.

## Chạy kiểm thử

Cài dependencies từ `requirements.txt`; cần aria2 trên PATH và FFmpeg/FFprobe/Deno cho GUI smoke. Trong cloud hiện tại:

```bash
cd /workspace/youtube-downloader
source /workspace/ytd-setup/activate.sh
python -m unittest discover -s tests -v
python tools/benchmark_downloads.py --runs 3 --output /tmp/download-benchmark.json
```

Benchmark mất vài phút vì cố ý làm chậm từng kết nối. JSON ghi phiên bản công cụ, từng lượt, hash, Range count, số handler hoạt động đồng thời và thống kê. Exit khác 0 nếu tải lỗi hoặc hash sai; dữ liệu đã hoàn tất vẫn được giữ nếu bị gián đoạn.

Chạy GUI smoke với một DISPLAY X11 khả dụng (ví dụ Xvfb), dùng APPDATA tạm để tránh sửa settings cá nhân:

```bash
APPDATA=/tmp/ytd-gui-smoke-settings DISPLAY=:99 python tests/gui_smoke.py
```

Nguồn tham khảo: [aria2 manual — split, min-split-size và stream-piece-selector](https://aria2.github.io/manual/en/html/aria2c.html). Không sao chép mã hoặc tuyên bố tái tạo thuật toán độc quyền của IDM.
