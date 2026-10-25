# Tối ưu tốc độ tải qua aria2

## Mục tiêu và phạm vi

Người dùng chọn ưu tiên tốc độ và đồng ý hướng tối ưu aria2 hiện có. Áp dụng nguyên lý tải nhiều vùng HTTP Range và tận dụng bộ lập lịch chia đoạn của aria2; không tuyên bố tái tạo thuật toán độc quyền của IDM. Thành công là giảm chi phí kết nối không cần thiết và chứng minh hành vi tải song song, tính toàn vẹn file, cùng số đo thời gian có thể lặp lại.

Giữ Python/Tkinter, yt-dlp, FFmpeg và bản đóng gói Windows. Không thêm dependency sản phẩm, downloader riêng hoặc chức năng mới vào giao diện. Không thay đổi cơ chế xác thực, định dạng video hay tải DASH/HLS bằng native downloader. Không cam kết một hệ số tăng tốc trên YouTube.

## Các hướng đã cân nhắc

1. **Tối ưu aria2 hiện có (người dùng chọn):** tái sử dụng HTTP headers, cookie, proxy và đường dẫn do yt-dlp tạo; ít thay đổi và dễ kiểm chứng.
2. **Viết bộ tải Range riêng:** kiểm soát bộ lập lịch sâu hơn nhưng cần tự xử lý HTTP Range, resume, URL hết hạn, proxy, cookie và tính toàn vẹn. Không chọn vì chi phí và rủi ro lớn hơn lợi ích đã chứng minh.

## Thiết kế đề xuất

- Giữ lựa chọn 1/2/4/8/16 của người dùng làm giới hạn trên, không tự vượt giới hạn để tăng tốc.
- Tính cấu hình cho từng file HTTP trực tiếp tại điểm khởi chạy aria2, nơi yt-dlp đã có metadata kích thước. Không thêm yêu cầu HEAD để dò kích thước và không thêm lượt trích xuất YouTube.
- Với kích thước chính xác đã biết, giới hạn số kết nối hữu ích theo kích thước file và ngưỡng chia tối thiểu được aria2 hỗ trợ. File nhỏ dùng ít kết nối hơn; file đủ lớn tận dụng giới hạn người dùng. Kích thước ước lượng hoặc không biết không được xem là chính xác: giữ giới hạn người dùng và để aria2 quyết định chia đoạn.
- Giữ kích thước phần cơ sở 1 MiB và bộ chọn phần mặc định của aria2 làm mốc. Chỉ thay chính sách chia phần nếu benchmark cho thấy lợi ích ổn định; không đổi cờ chỉ để có thay đổi. Đây là lựa chọn kỹ thuật đề xuất, chưa phải lựa chọn riêng do người dùng chỉ định.
- Bảo toàn pause/resume, tiến độ, cookie/header/proxy, kiểm tra TLS và fallback native. Phân tích phản hồi máy chủ không hỗ trợ Range hoặc từ chối nhiều kết nối bằng kiểm thử tích hợp.
- Đánh giá timeout và kết nối chậm bằng fixture có kiểm soát; không bật ngưỡng tốc độ tối thiểu tùy tiện vì có thể làm đường truyền chậm liên tục phải kết nối lại.
- Ghi log số kết nối yêu cầu và số kết nối hiệu lực khi có điều chỉnh; dùng thông báo Việt/Anh theo cấu trúc sẵn có. Không ghi URL có token hoặc header xác thực.
- Tách hàm quyết định cấu hình để kiểm thử độc lập. Giữ tích hợp qua điểm chạy aria2 hiện có và thay đúng tùy chọn hiệu lực, tránh để cờ mặc định yt-dlp ghi đè chính sách.

## Kiểm chứng

- Unit test biên kích thước, metadata thiếu/không hợp lệ, giới hạn kết nối và bảo toàn tùy chọn không liên quan.
- Máy chủ HTTP cục bộ có Range thực, kiểm tra phản hồi 206, Content-Range, số request đồng thời và byte/hash đầu ra. Có tình huống máy chủ bỏ qua Range và tình huống lỗi cần fallback.
- Benchmark dùng cùng dữ liệu và điều kiện, so sánh cấu hình hiện tại, cấu hình đề xuất và một kết nối; chạy nhiều lượt, báo trung vị. Mô phỏng giới hạn tốc độ mỗi kết nối và giới hạn tổng để phân biệt lợi ích thực tế với chi phí chia kết nối. Không dùng kết quả localhost làm bằng chứng tốc độ YouTube.
- Kiểm tra tích hợp thực tế qua yt-dlp/aria2 và smoke test GUI trên Xvfb. Xác nhận DASH/HLS giữ native downloader và số fragment theo lựa chọn người dùng.
- Nếu benchmark không cho lợi ích ổn định, báo số đo và giữ cấu hình cơ sở cho trường hợp đó thay vì tuyên bố nhanh hơn.

## Giới hạn và bàn giao

Build .exe cần máy Windows. Kiểm tra tải YouTube thật phụ thuộc mạng/CDN và khả năng xác thực trong phiên chạy; báo riêng phần chưa chạy. Chi tiết công thức giới hạn, cấu trúc test và số lượt benchmark do bước lập kế hoạch quyết định theo hành vi aria2 thực tế.

Chưa triển khai mã sản phẩm. Thiết kế này cần người dùng duyệt trước khi lập kế hoạch và triển khai.
