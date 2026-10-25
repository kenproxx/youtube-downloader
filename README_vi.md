# YouTube Downloader Portable

[English](README.md)

Ứng dụng giao diện Windows portable dùng `yt-dlp` để tải video YouTube.

File EXE sau khi build đã tích hợp Python, FFmpeg, FFprobe và Deno, vì vậy người dùng cuối không cần cài riêng các thành phần này.

## Chức năng

- Tải 1 video YouTube.
- Tải nhiều video theo danh sách.
- Nhiều URL có thể cách nhau bằng:
  - dấu cách
  - dấu phẩy
  - dấu xuống dòng
- Chọn chất lượng video:
  - 360p
  - 480p
  - 720p
  - 1080p — mặc định
  - 1440p
  - 2160p
  - Tốt nhất
- Chọn đuôi/container đầu ra:
  - MP4 — mặc định
  - MKV
  - WEBM
- Chọn thư mục tải.
- Nút chuyển giao diện Việt / Anh.
- Tự động lưu ngôn ngữ, chất lượng, đuôi file và thư mục tải.
- Hiển thị tiến trình, tốc độ tải, ETA và log.
- Chọn số luồng song song: 1 / 2 / 4 / 8 / 16 (mặc định 8).
- Luồng HTTP/HTTPS trực tiếp có thể dùng aria2c tích hợp để tải nhiều range song song.
- DASH/HLS vẫn dùng downloader native của yt-dlp và tải nhiều fragment song song.
- Tên file không còn chứa YouTube video ID.
- Video trùng trong cùng lượt tải và file đầu ra đã tồn tại sẽ được bỏ qua.
- Có nút Tạm dừng / Tiếp tục tải.
- Khi đang tải, chất lượng, đuôi file, thư mục tải và nguồn xác thực sẽ bị khóa.
- Hỗ trợ xác thực bằng cookie từ Chrome, Edge, Firefox, Brave hoặc file `cookies.txt` chuẩn Netscape.
- Batch lớn tự nghỉ ngẫu nhiên 5–10 giây giữa các video.
- Tự dừng batch ngay khi phát hiện lỗi YouTube yêu cầu "xác nhận bạn không phải bot".
- Tự động thử phương án dự phòng với một số lỗi HTTP 403 từ URL media YouTube.
- Build thành một file EXE portable cho Windows.

## Yêu cầu đối với người dùng cuối

Bản build hướng tới Windows 64-bit.

Người dùng **không cần cài**:

- Python
- yt-dlp
- FFmpeg
- FFprobe
- Deno
- aria2c
- winget

Chỉ cần chạy:

```text
YouTubeDownloader.exe
```

## Cấu hình

Cấu hình ứng dụng được lưu tại:

```text
%APPDATA%\YouTubeDownloader\config.json
```

Ứng dụng ghi nhớ:

- ngôn ngữ giao diện
- chất lượng video
- loại file đầu ra
- thư mục tải

## Tạm dừng / tiếp tục

Khi dữ liệu đang tải, **Chất lượng**, **Đuôi file**, **Thư mục tải**, **Xác thực** và các nút liên quan sẽ bị khóa. Khi nhấn **Tạm dừng**, các cấu hình này được mở lại để chỉnh sửa. Thay đổi sẽ áp dụng từ **video tiếp theo** trong batch; video hiện tại vẫn giữ cấu hình mà nó đã bắt đầu.

Nhấn **Tạm dừng** để dừng tạm thời và **Tiếp tục** để tải tiếp.
Cơ chế tạm dừng hoạt động theo progress callback của yt-dlp, vì vậy fragment
hoặc chunk mạng hiện tại có thể tải xong trước khi app dừng hẳn. Nếu video đã
chuyển sang giai đoạn FFmpeg ghép/convert thì giai đoạn xử lý đó không bị tạm dừng.

## Tối ưu giao diện khi tải batch dài

Từ v4.12, kiến trúc cập nhật giao diện được thay đổi để tránh tình trạng ứng
dụng bị chậm hoặc **Not Responding** sau khi tải nhiều video.

Các thread tải không còn tạo một callback Tk mới cho từng progress event,
fragment, cập nhật tên hoặc từng dòng log.

Thay vào đó:

```text
thread yt-dlp / aria2
        ↓
buffer trạng thái thread-safe
        ↓
Tk main loop refresh mỗi 200 ms
        ↓
giao diện
```

Như vậy phần hiển thị chỉ cập nhật khoảng **5 lần/giây**, kể cả khi yt-dlp tạo
rất nhiều callback trong một giây.

Các tối ưu kèm theo:

- progress, tốc độ và ETA chỉ giữ snapshot mới nhất;
- trạng thái `Đang tải` lặp lại không redraw cùng một dòng trong danh sách;
- summary của danh sách chỉ tính lại khi trạng thái video thực sự thay đổi;
- thao tác focus/scroll tới video hiện tại được gộp lại;
- nhiều dòng log được chèn vào Tk Text theo batch;
- Nhật ký chỉ giữ **2.500 dòng gần nhất**, tránh Text widget tăng kích thước
  liên tục trong batch hàng trăm video.

Mục tiêu của thay đổi này là giữ giao diện phản hồi ổn định khi tải hàng chục
hoặc hàng trăm video mà không ảnh hưởng đến worker download phía sau.

## Hiển thị tốc độ và thời gian còn lại chính xác hơn

Từ v4.10, phần **Tiến trình** thay đổi cách tính tốc độ tải và ETA.

### yt-dlp native / DASH / HLS

Ứng dụng đo lượng byte thực tế tăng lên trong một cửa sổ trượt 4 giây. Vì vậy
tốc độ hiển thị ổn định hơn so với việc lấy một giá trị tức thời của callback.

ETA được tính lại theo:

```text
số byte còn lại / tốc độ trung bình đo được
```

Nếu yt-dlp chỉ biết dung lượng ước tính, ETA sẽ có dấu `~` để người dùng biết đây
là giá trị gần đúng.

Khi Tạm dừng / Tiếp tục, bộ đo tốc độ được reset nên thời gian pause không còn
làm tốc độ hiển thị bị tụt sai.

### aria2 tải nhiều kết nối

Progress hook của yt-dlp đối với external downloader bình thường chỉ được gọi
sau khi aria2 kết thúc, nên không thể dùng nó để hiển thị tốc độ/ETA aria2 theo
thời gian thực.

Từ v4.10, ứng dụng đọc trực tiếp console progress chính thức của aria2 khi
aria2 đang chạy. Ví dụ:

```text
DL:11.5MiB ETA:42s
```

sẽ được đưa lên giao diện ngay trong lúc tải.

Luồng progress này cũng được dùng cho watchdog để xác nhận aria2 thực sự đang
nhận dữ liệu, tránh trường hợp aria2 đang tải bình thường nhưng lại bị hiểu nhầm
là treo.

## Danh sách tải và trạng thái từng video

Từ v4.9 có thêm tab **Danh sách tải**.

Mỗi URL được hiển thị theo từng dòng với:

- số thứ tự
- tên video
- trạng thái hiện tại
- lý do / chi tiết

Tên video được cập nhật ngay khi yt-dlp lấy được metadata của video, không cần
gửi thêm một lượt request riêng chỉ để lấy tên trước khi tải.

Các trạng thái thường gặp:

```text
Chờ tải
Đang lấy thông tin
Đang tải
Đang xử lý
Hoàn tất
Skip - Duplicate
Skip - Đã tồn tại
Lỗi
Chưa tải
Tạm dừng
```

Nếu nhiều URL YouTube khác nhau cùng trỏ tới một video ID, các dòng trùng vẫn
được giữ lại trong danh sách và được đánh dấu `Skip - Duplicate`.

Nếu video tải lỗi, cột **Lý do / Chi tiết** sẽ ghi nguyên nhân. Nếu batch bị dừng
do anti-bot hoặc lỗi đọc cookie, các video còn lại được đánh dấu `Chưa tải` và
ghi rõ lý do.

Phần **Tiến trình** cũng hiển thị rõ tên video hiện đang được xử lý để dễ theo
dõi các batch dài.

### Kiểm tra toàn bộ file đã tồn tại trước khi tải trong v4.14

Thứ tự xử lý batch bây giờ được cố định:

```text
1. Phân tích toàn bộ URL
2. Đánh dấu các YouTube video ID bị trùng
3. Lấy toàn bộ tên video có thể lấy được
4. Quét thư mục tải đã chọn
5. Tên nào đã tồn tại → đánh dấu Skip - Đã tồn tại
6. Đi hết toàn bộ danh sách
7. Sau đó mới bắt đầu tải những video còn lại
```

Việc quét thư mục diễn ra **trước video download thật đầu tiên**.

Tên dùng để so sánh được chuẩn bị bằng chính output template của yt-dlp:

```text
%(title).180B.%(ext)s
```

sau đó so sánh phần tên file không gồm đuôi và không phân biệt hoa/thường.
Vì vậy nếu thư mục đã có:

```text
Tên Video.mp4
```

thì video mới có title `Tên Video` sẽ được đánh dấu Skip ngay cả khi hiện tại
bạn chọn container khác.

Các file `.part`, `.aria2`, thumbnail, subtitle và metadata được bỏ qua.

### Sửa lỗi anti-bot khi lấy tên trước trong v4.13

Các bản trước dùng `yt-dlp.extract_info()` cho từng video để lấy toàn bộ tên
trước khi bắt đầu tải. Với batch lớn, cách này tạo thêm một lượt YouTube
extraction đầy đủ cho mọi video trước lượt tải thật và có thể làm guest session
chạm anti-bot/rate limit rất sớm.

Từ v4.13, bước lấy tên ban đầu đổi thành:

```text
Danh sách URL
   ↓
metadata tên qua YouTube oEmbed
(tối đa 4 request nhẹ song song)
   ↓
hiển thị tên trong Danh sách tải
   ↓
mới bắt đầu yt-dlp extraction/download thật
```

Bước lấy tên không còn gọi webpage/player extractor của yt-dlp.

Không có retry cho bước lấy tên. Nếu oEmbed không lấy được tên (video
private/restricted, mạng lỗi tạm thời...), dòng đó chỉ hiện thông báo ngắn và
downloader yt-dlp chính vẫn được phép thử lại khi tới lượt video.

Nhờ vậy lỗi `Sign in to confirm you're not a bot` từ bước lấy metadata trước
không còn bị ghi hàng loạt vào cột Lý do trước khi download bắt đầu.

### Cải tiến danh sách tải trong v4.11

- Tên video hiện tại chỉ còn hiển thị một lần trong phần **Tiến trình**.
- Bảng danh sách dùng các cột rộng cố định nên thanh cuộn ngang hoạt động rõ
  ràng với tên video dài và nội dung lỗi dài.
- Trước khi bắt đầu tải, ứng dụng lấy tên của toàn bộ video không trùng trong
  danh sách. Các dòng duplicate tự nhận cùng tên video.
- Có nút **✕ Loại bỏ** để xóa video đang chờ khỏi danh sách trong khi video
  khác vẫn đang tải, không cần bấm Tạm dừng.
- Video đang tải hiện tại không thể xóa bằng nút này, nhưng các video phía sau
  có thể được loại bỏ ngay.
- Video đã loại bỏ sẽ không được worker tải và số thứ tự hiển thị được tính lại.

Bước lấy tên ban đầu chỉ lấy metadata. Nếu không lấy được tên trước, ứng dụng
ghi lý do vào dòng tương ứng nhưng vẫn cho downloader chính thử tải video đó.

## Tải nhiều video đồng thời

Trong tab **Nhiều video**, chọn **Video đồng thời** từ **1 đến 8** trước khi
bắt đầu. Mặc định là **1** và ứng dụng nhớ lựa chọn này. Đây là số video xử lý
cùng lúc; **số kết nối** vẫn là giới hạn kết nối/fragment cho từng video.

Mỗi video có phiên yt-dlp, bộ đo tiến độ, archive và watchdog aria2 riêng. Hàng
đợi hiển thị trạng thái, tiến độ từng video; phần Progress hiển thị tiến độ lô
và tổng tốc độ tải. **Pause/Resume** áp dụng toàn bộ video đang chạy. Số video
đồng thời bị khóa đến khi hết lô; các cấu hình được phép đổi lúc Pause áp dụng
cho video tiếp theo.

Có thể xóa video đang chờ, không xóa video đang xử lý. Các video có tên file
đầu ra trùng nhau được xử lý lần lượt để tránh cùng ghi một file. Lỗi thông
thường của một video không ngăn các video khác. Lỗi đăng nhập, chống bot hoặc
player lặp lại sẽ dừng cấp việc mới; các lượt đang chạy dừng ở điểm kiểm tra
hủy tiếp theo, còn aria2 được dừng ngay. Mỗi worker nghỉ 5–10 giây trước khi
nhận video kế tiếp, không chặn worker khác. Mỗi phiên dùng bản sao cookies.txt
tạm riêng để không cùng ghi lại file cookie của người dùng.

Xem [chi tiết triển khai và kiểm chứng](docs/concurrent-videos.md).

## Tải nhiều video

Trong tab **Tải nhiều video**, bạn có thể nhập URL theo các cách sau.

Cách nhau bằng dấu cách:

```text
https://youtube.com/watch?v=AAA https://youtube.com/watch?v=BBB
```

Cách nhau bằng dấu phẩy:

```text
https://youtube.com/watch?v=AAA, https://youtube.com/watch?v=BBB
```

Mỗi URL một dòng:

```text
https://youtube.com/watch?v=AAA
https://youtube.com/watch?v=BBB
```

## Định dạng đầu ra

### MP4

Khuyến nghị nếu cần khả năng tương thích cao với Windows, điện thoại, TV và các trình phát thông dụng.

### MKV

Phù hợp khi codec video/audio được YouTube cung cấp không thích hợp để ghép trực tiếp vào MP4.

### WEBM

Dùng khi bạn cần file WebM.

Nếu ứng dụng phải chuyển sang phương án HLS dự phòng và codec nguồn không phù hợp với WebM, FFmpeg có thể phải convert lại video. Khi đó thời gian xử lý sẽ lâu hơn remux thông thường.

## Tải song song

Mục **Luồng song song** có các lựa chọn:

```text
1
2
4
8
16
```

Mặc định là **8**.

- `1` tắt đường tăng tốc aria2 và dùng downloader native của yt-dlp.
- Với media HTTP/HTTPS trực tiếp, giá trị lớn hơn `1` dùng `aria2c.exe` tích hợp
  để chia file thành nhiều range/kết nối tải song song.
- Với DASH/HLS, ứng dụng vẫn dùng downloader native của yt-dlp và đặt
  `concurrent_fragment_downloads` theo số luồng đã chọn.

Thiết kế lai này là chủ ý. Các bản yt-dlp hiện tại không còn dùng aria2c cho
manifest HLS/DASH; các loại này nên dùng native concurrent fragments.

Tăng số luồng không phải lúc nào cũng tăng tốc. Nếu một kết nối đã dùng gần hết
băng thông Internet thì chuyển từ 8 lên 16 có thể không nhanh hơn.


### Số kết nối theo kích thước file

Lựa chọn số kết nối là **giới hạn trên cho từng file**, không phải số kết nối
luôn được mở. Với HTTP/HTTPS có kích thước chính xác, file dưới 2 MiB dùng một
kết nối aria2; file lớn hơn dùng tối đa một kết nối cho mỗi MiB nguyên và không
vượt lựa chọn của bạn. Nếu chỉ có kích thước ước lượng hoặc chưa biết kích thước,
aria2 giữ giới hạn đã chọn và tự phân chia vùng tải. File video và audio được
xét riêng. Cơ chế này dùng metadata sẵn có từ yt-dlp, không gửi thêm yêu cầu dò
kích thước.

DASH/HLS tiếp tục tải fragment song song bằng yt-dlp. Bộ lập lịch chia phần và
timeout của aria2 được giữ nguyên. Tiến độ aria2 được đọc ngay khi phát sinh để
watchdog nhận biết lượt tải vẫn đang hoạt động.

Xem [kết quả đo và cách kiểm thử](docs/download-speed-benchmark.md). Mô phỏng cục
bộ không chứng minh mức tăng tốc trên YouTube; nhiều kết nối không khắc phục
được giới hạn băng thông, giới hạn CDN hoặc yêu cầu đăng nhập.

### Fallback nhanh khi aria2 bị treo/chờ lâu

Từ v4.7, đường tăng tốc aria2 có thêm watchdog khi bắt đầu tải.

Khi dùng aria2:

- timeout kết nối: 8 giây
- timeout truyền dữ liệu: 15 giây
- số lần thử tối đa: 2
- thời gian chờ retry: 1 giây
- nếu trong 10 giây đầu chưa thấy tiến trình tải dữ liệu, ứng dụng sẽ dừng
  aria2 và tự thử lại video bằng downloader native của yt-dlp.

Nhờ vậy giao diện không còn có cảm giác bị đứng lâu ngay sau lúc yt-dlp chuẩn bị
file cookie tạm cho external downloader.

Dòng log kỹ thuật:

```text
Writing temporary cookies file to ...
```

được ẩn khỏi phần Nhật ký vì đây chỉ là chi tiết nội bộ giữa yt-dlp và aria2,
không phải tiến trình có ý nghĩa đối với người dùng.

### Tự động fallback khi aria2 lỗi

Một số URL media/CDN của YouTube có thể từ chối yêu cầu HTTP nhiều kết nối của
aria2 và yt-dlp sẽ báo:

```text
ERROR: aria2c exited with code 22
```

Theo tài liệu aria2, mã thoát `22` nghĩa là HTTP response header không hợp lệ
hoặc không như mong đợi.

Từ v4.6, ứng dụng tự xử lý:

1. thử tải nhiều kết nối bằng aria2 theo cấu hình đã chọn;
2. nếu aria2 lỗi, tự tải lại video đó bằng downloader native của yt-dlp;
3. tắt aria2 cho phần còn lại của lượt tải hiện tại để không lặp lỗi liên tục;
4. nếu downloader native tiếp tục gặp HTTP 403 thì dùng cơ chế HLS fallback đã có.

DASH/HLS vẫn có thể tải nhiều fragment song song bằng downloader native, vì vậy
việc tắt aria2 không đồng nghĩa với tắt toàn bộ cơ chế tải song song.

### Thay đổi HLS fallback trong v4.8

YouTube hiện có tình trạng `web_safari` đôi lúc không trả về `hlsManifestUrl`.
Khi đó yt-dlp có thể báo:

```text
WARNING: Only images are available for download.
ERROR: Requested format is not available.
```

Từ v4.8.1, ứng dụng không còn retry HLS 3 lần; chỉ thử một lần với `default + web_safari` rồi một lần với client mặc định.

Cơ chế fallback mới:

1. dùng kết hợp client `default + web_safari` theo hướng xử lý hiện tại của yt-dlp;
2. dùng format selector HLS rộng hơn, hỗ trợ cả HLS đã ghép sẵn và HLS
   video/audio tách riêng;
3. nếu fallback trên vẫn không có format phù hợp, thử thêm đúng một lần bằng
   client mặc định;
4. nếu cuối cùng vẫn không có video HLS, ứng dụng báo rõ nên thử xác thực
   bằng trình duyệt thay vì chỉ hiện lỗi `Requested format is not available`.

Nếu lỗi này lặp lại khi **Xác thực = Không dùng**, hãy đăng nhập YouTube trên
Chrome/Edge/Firefox/Brave rồi chọn trình duyệt đó trong mục Xác thực.

## Tên file và xử lý trùng lặp

Tên file bây giờ là:

```text
Tên video.mp4
```

thay vì:

```text
Tên video [YouTubeID].mp4
```

Ứng dụng không ghi đè file đầu ra đã tồn tại. Trong mỗi lượt tải, ứng dụng cũng
dùng download archive trong bộ nhớ của yt-dlp để bỏ qua cùng một video ID nếu
video đó xuất hiện lại trong danh sách.

## Xác thực YouTube

Mặc định mục **Xác thực** là **Không dùng**.

Nếu YouTube báo lỗi tương tự:

```text
Sign in to confirm you're not a bot.
Use --cookies-from-browser or --cookies for the authentication.
```

hãy đăng nhập YouTube trên một trong các trình duyệt được hỗ trợ rồi chọn trình duyệt đó trong ứng dụng:

```text
Không dùng
Chrome
Edge
Firefox
Brave
```

Ứng dụng truyền lựa chọn này cho yt-dlp thông qua `cookiesfrombrowser`.

Ứng dụng ghi nhớ trình duyệt xác thực đã chọn, nhưng bản thân project không tự xuất file `cookies.txt`.

Nếu đang tải nhiều video và phát hiện lỗi anti-bot nói trên, ứng dụng sẽ **dừng batch ngay lập tức** thay vì tiếp tục gửi request cho các video còn lại.

Với batch lớn, ứng dụng cũng tự chờ ngẫu nhiên **5–10 giây** giữa hai video để giảm việc gửi request liên tục.

Nếu yt-dlp không đọc được cookie của trình duyệt Chromium, có thể thử đóng hoàn toàn trình duyệt rồi chạy lại.

### Lỗi không tìm thấy cơ sở dữ liệu cookie trình duyệt

Với các trình duyệt Chromium, app giờ tự dò các profile Windows thường gặp và truyền chính
xác thư mục profile cho yt-dlp thay vì chỉ dựa vào đường dẫn mặc định của trình duyệt.

App dò các vị trí Stable/Beta/Dev/Canary phổ biến của Chrome và Edge, cùng các vị trí
Stable/Beta/Nightly của Brave.

Nếu không tìm thấy database cookie, app **dừng batch ngay** thay vì để toàn bộ các URL còn
lại tiếp tục lỗi. Khi đó bạn có thể:

1. kiểm tra trình duyệt đã đăng nhập YouTube;
2. đóng hoàn toàn trình duyệt rồi thử lại nếu database đang bị khóa;
3. thử Firefox; hoặc
4. chọn **Cookies.txt** và chọn file cookie chuẩn Netscape/Mozilla.

App chỉ lưu **đường dẫn** đến file cookie trong config, không lưu nội dung cookie vào config.

## Xử lý lỗi HTTP 403

Cơ chế phân phối video của YouTube thay đổi theo thời gian và một số URL media trực tiếp có thể trả về:

```text
HTTP Error 403: Forbidden
```

Ứng dụng sẽ thử tải bằng cơ chế yt-dlp thông thường trước.

Nếu gặp đúng lỗi này, ứng dụng tự thử lại video đó bằng HLS / `web_safari`.

Cơ chế này giúp tăng độ ổn định nhưng không thể đảm bảo xử lý được mọi thay đổi hoặc hạn chế mới của YouTube trong tương lai. Nên build lại project định kỳ với phiên bản yt-dlp mới.

## Lưu ý build với PyInstaller 6.22+

Từ v4.4, project dùng file `YouTubeDownloader.spec` cố định để đóng gói
FFmpeg, FFprobe và Deno. Cách này tránh lỗi phân tách đường dẫn và dấu nháy
của `--add-binary` trên các phiên bản PyInstaller mới.

`build.bat` vẫn tạo:

```text
build/
dist/
```

cùng cấp với `build.bat`.

## Build từ source

### Máy dùng để build cần

- Windows 64-bit
- Python
- Internet

### Build

Chạy:

```text
build.bat
```

Script sẽ tự:

1. tạo virtual environment
2. cập nhật pip
3. cài phiên bản mới nhất của `yt-dlp[default]`
4. cài PyInstaller
5. tải FFmpeg và FFprobe portable
6. tải Deno và aria2 portable
7. đóng gói các thành phần cần thiết
8. build file EXE Windows

File kết quả nằm tại:

```text
dist\YouTubeDownloader.exe
```

## Cấu trúc project

Sau khi build:

```text
YouTubeDownloaderPortable/
├── build.bat
├── main.py
├── prepare_runtime.ps1
├── YouTubeDownloader.spec
├── requirements.txt
├── README.md
├── README_vi.md
├── runtime/
├── build/
└── dist/
    └── YouTubeDownloader.exe
```

`build/` và `dist/` luôn nằm cùng cấp với `build.bat`.

## Chạy source

Sau khi dependencies và runtime portable đã được chuẩn bị, chạy:

```text
run_source.bat
```

hoặc:

```bat
.venv\Scripts\activate
python main.py
```

## Phần mềm bên thứ ba

Project sử dụng hoặc đóng gói các phần mềm bên thứ ba, bao gồm:

- yt-dlp
- yt-dlp-ejs
- FFmpeg / FFprobe
- Deno
- aria2c

Xem `THIRD_PARTY_NOTICES.txt` và license của từng project gốc trước khi phát hành lại.

## Sử dụng có trách nhiệm

Chỉ tải những nội dung mà bạn có quyền tải và sử dụng. Người dùng tự chịu trách nhiệm tuân thủ pháp luật, quy định bản quyền, điều khoản nền tảng và quyền của chủ sở hữu nội dung.


### Sửa lỗi regex aria2 trong v4.13.1

Sửa lỗi runtime:

```text
missing ), unterminated subpattern at position 62
```

Nguyên nhân là biểu thức chính quy dùng để đọc dòng tiến trình aria2 bị escape
dư dấu `\`, làm pattern cuối cùng không hợp lệ. Các regex đọc phần trăm, tốc độ,
ETA và dung lượng aria2 đã được sửa về đúng cú pháp.


## Sửa lỗi "The page needs to be reloaded" trong v4.14.1

Phiên bản này tiếp tục trực tiếp từ **v4.14**.

yt-dlp đã ghi nhận lỗi YouTube player response:

```text
[youtube] ...: The page needs to be reloaded.
```

và upstream cho biết lỗi liên quan tới yt-dlp/EJS đã được sửa; người dùng pip
được yêu cầu cập nhật `yt-dlp[default]` và sử dụng JavaScript runtime được hỗ
trợ.

V4.14.1 xử lý thêm ở cấp ứng dụng:

```text
lần tải/extract đầu
    ↓
The page needs to be reloaded
    ↓
chờ 2 giây
    ↓
tạo YoutubeDL session mới
    ↓
thử lại đúng 1 lần
    ↓
nếu vẫn cùng lỗi → dừng batch
```

Không retry vô hạn và không tiếp tục gửi cùng loại request lỗi cho hàng trăm
video phía sau. Các video còn lại được đánh dấu **Chưa tải** với lý do batch đã
dừng do YouTube player reload error.

`build.bat` dùng:

```text
--upgrade-strategy eager "yt-dlp[default]"
```

để yt-dlp và dependency EJS tương thích được nâng cấp cùng nhau khi build.

Watchdog aria2 cũng được sửa: nó chỉ bắt đầu khi `aria2c.exe` thực sự chạy,
không còn tính thời gian yt-dlp đang extract YouTube metadata/player response.

## Responsive UI trong v4.14.1

Cửa sổ khởi động theo kích thước màn hình và tự căn giữa, thay vì cố định
880×700.

- Rộng từ khoảng 980 px: Cấu hình dùng bố cục ngang.
- Hẹp hơn 980 px: Chất lượng/Đuôi file/Luồng, Thư mục, Xác thực và Cookie tự
  xuống hàng.
- Tên video hiện tại tự thay đổi wrap theo chiều rộng.
- Cột **Tên video** và **Lý do / Chi tiết** tự giãn ở cửa sổ rộng.
- Khi cửa sổ hẹp, bảng vẫn giữ chiều rộng nội dung và dùng thanh cuộn ngang.
- Khi chiều cao màn hình thấp, số hàng gợi ý của Danh sách tải/Nhật ký tự giảm
  để không đẩy các control ra ngoài cửa sổ.
