# Tải đồng thời 1–8 video

Người dùng yêu cầu giới hạn 1–8 video và cho phép tự quyết, triển khai trực tiếp. Chọn ThreadPoolExecutor vì tải chủ yếu chờ mạng và cần dùng lại pipeline yt-dlp/aria2 hiện có. Tính năng nằm trên branch `feat/concurrent-videos`; bản tối ưu aria2 trước đó đã được merge cục bộ vào `master` ở commit `c8acf94`.

## Cấu trúc

- `batch_downloads.run_download_pool`: tối đa N future đang chạy, không đẩy toàn bộ hàng đợi vào executor. Kiểm tra Pause, Stop và hàng bị xóa trước khi cấp việc. Worker vừa rảnh có cooldown 5–10 giây; các worker khác vẫn chạy.
- `VideoTransfer`: adapter với danh sách phương thức download được bind rõ ràng từ DownloaderApp. Các thao tác GUI/queue đi qua buffer và lock của app, còn archive, cursor video, retry/fallback, speed samples, cookie jar và watchdog là riêng từng video.
- Hook aria2 lấy runner từ chính phiên yt-dlp (`_aria2_runner`), không dựa trên một video toàn cục. Watchdog chỉ hủy Popen của video sở hữu nó.
- Bộ điều phối chính dùng cùng đường chạy cho cả 1 và nhiều video; cập nhật control và popup qua hàng đợi được Tk main thread tiêu thụ. Thay luồng tuần tự cũ vốn đăng ký callback GUI trực tiếp từ worker.
- Khóa theo đường dẫn/tên file đã sanitize ngăn hai video ghi cùng đầu ra. Khóa được nhả trong finally, có kiểm tra hủy khi chờ.
- Cookie file được sao chép vào thư mục tạm riêng mỗi phiên; các retry của video dùng lại bản sao đó, rồi xóa khi kết thúc. File người dùng không bị nhiều YoutubeDL cùng ghi khi thoát.
- Pause dừng gate chung và các child downloader; process aria2 khởi chạy đúng lúc Pause cũng được đăng ký vào danh sách suspend/resume. Khi đóng cửa sổ, đánh dấu hủy, đánh thức worker đang Pause và dừng các công cụ tải thuộc tiến trình app.

## Hành vi lỗi

Lỗi thông thường đánh dấu riêng video Error rồi tiếp tục lô. Khi gặp anti-bot/cookie/player error nghiêm trọng, dừng cấp việc mới và dừng aria2 đang hoạt động. Native requests hủy tại hook/check tiếp theo, với socket timeout 15 giây; FFmpeg đang xử lý có thể hoàn tất trước khi trả kết quả. Không hứa dừng ngay mọi thao tác mạng hay post-processing chỉ bằng việc đóng một Python thread.

Metadata oEmbed và quét file có sẵn vẫn hoàn tất trước khi tải. Video trùng URL/ID vẫn được loại từ đầu. Giới hạn kết nối trong từng video, DASH/HLS native và aria2 file-size policy được giữ.

## Kiểm chứng

```bash
source /workspace/ytd-setup/activate.sh
python -m unittest discover -s tests -v
# Cần DISPLAY khả dụng, APPDATA tạm cho smoke GUI:
APPDATA=/tmp/ytd-parallel-settings DISPLAY=:99 python tests/gui_batch_smoke.py 8 8
APPDATA=/tmp/ytd-parallel-settings DISPLAY=:99 python tests/gui_batch_smoke.py 2 4
APPDATA=/tmp/ytd-parallel-settings DISPLAY=:99 python tests/gui_batch_smoke.py 1 2
APPDATA=/tmp/ytd-parallel-settings DISPLAY=:99 python tests/gui_batch_smoke.py 2 2 --same-title
```

Đã chạy GUI thật trên Xvfb với video MP4 tạo bằng FFmpeg và các HTTP Range server cục bộ: đạt peak 8, 2 và 1 tương ứng, Pause/Resume, reset control, lưu lựa chọn, đổi ngôn ngữ và hash đầu ra đều đúng. Trường hợp hai URL khác nhau cùng tên đầu ra cho một file hoàn tất và một Skip-existing, không ghi đè song song. Smoke GUI từng phát hiện chế độ tuần tự cũ không bật lại nút tải trong fixture; dùng coordinator mới cho cả N=1 đã làm kiểm tra đó đạt.

Unit/integration tests bao phủ mọi giới hạn 1–8, giới hạn không hợp lệ, Pause/Stop, bỏ hàng đã xóa, lỗi một video, dừng cấp việc khi lỗi nghiêm trọng, private archive/watchdog, định tuyến runner, bản sao cookie, process mới trong Pause và cleanup khi đóng app. Các kiểm thử download policy/Range/fallback trước đó vẫn được giữ.

Chưa build bản Windows exe hoặc xác minh tải YouTube thật trong thay đổi này. Mô phỏng cục bộ chứng minh tính đồng thời và tính toàn vẹn, không chứng minh mức tăng tốc trên CDN thực.
