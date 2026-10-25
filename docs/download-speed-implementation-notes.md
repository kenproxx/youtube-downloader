# Ghi chú triển khai và rà soát

Đã hoàn thành kế hoạch ngày 2026-10-25. Các commit sản phẩm và kiểm thử được giữ trên branch `work`; chưa push, merge hoặc publish môi trường.

## Quyết định trong quá trình làm

1. Dùng checkout cloud hiện tại trên branch `work` theo kế hoạch đã duyệt; không tạo worktree. Không có chi phí cách ly bổ sung vì task cloud đã cô lập.
2. Skill scripts không có executable trong máy; dùng lệnh Git/test tương đương và ledger ngoài kho mã. Không ảnh hưởng sản phẩm; bằng chứng kiểm thử nằm trong kết quả chạy và các commit.
3. Máy chủ chỉ từ chối các Range phụ vẫn có thể được aria2 tải thành công qua luồng GET đầu tiên. Vì vậy tách test thành từ chối Range phụ nhưng thành công và từ chối toàn bộ để tạo lỗi aria2 thực, sau đó kiểm tra native fallback. Fixture không bao phủ mọi mẫu lỗi CDN.
4. Benchmark/test chuyển dữ liệu dùng bộ nhận GUI headless, giữ mã launch/parser thật và timeout subprocess; GUI đầy đủ được kiểm tra riêng trên Xvfb. Số đo không bao gồm chi phí dựng giao diện, không thay thế việc thử trên desktop Windows.
5. Sửa thêm delimiter CR/LF bị escape kép vì regression test chứng minh tiến độ không tới trước EOF, có thể làm watchdog hủy tải khỏe. Rủi ro là hồi quy parser/watchdog; đã kiểm chứng cả CR và LF.
6. Benchmark chưa chứng minh lợi ích ổn định so với cấu hình nhiều kết nối cũ: giữ bộ chọn phần, kích thước phần cơ sở và timeout cũ. Không hứa tốc độ YouTube tăng theo số đo localhost.

## Bằng chứng và review độc lập

- 15/15 unit/integration tests đạt; reviewer chạy lại độc lập cũng đạt.
- 72/72 lượt benchmark kiểm tra SHA-256 thành công; số đo trong `download-speed-benchmark.md` khớp dữ liệu thô.
- GUI/runtime, hàng đợi trùng, resize, pause/resume và trạng thái control đạt trên Xvfb. Smoke media cục bộ qua FFmpeg/yt-dlp/aria2/FFprobe đạt.
- Review kết luận duyệt, không có lỗi Critical hoặc Important.

## Góp ý nhỏ chưa làm

Hai test `test_server_ignoring_range_still_downloads_correctly` và `test_secondary_range_refusal_can_finish_initial_stream` kiểm tra dữ liệu đầu ra nhưng chưa assert trực tiếp rằng request Range thực sự nhận status 200/403 tương ứng. Reviewer đã xác nhận hai tình huống này xảy ra khi chạy chẩn đoán. Có thể bổ sung assertion và throttle để coverage chặt hơn; hiện một hồi quy sang tải một luồng có thể khiến hai test này vẫn đạt. Test song song riêng vẫn xác nhận có Range 206 và nhiều handler đồng thời.

## Chưa kiểm chứng

Hiệu năng YouTube/CDN thật và đóng gói Windows không được dùng làm tiêu chí khẳng định thành công trong phiên Linux này. Người dùng vẫn cần kiểm tra hai phần đó trước khi phát hành bản Windows; kết quả cục bộ không bảo đảm hành vi mạng thực hoặc bản exe.
