# ShortStudio — Hướng dẫn nhanh

## Mở tool
Nhấp đúp **ChayTool.bat** (hoặc biểu tượng **ShortStudio** ngoài Desktop). Trình duyệt sẽ tự mở trang `http://127.0.0.1:8765`.
Giữ cửa sổ đen mở trong lúc dùng; đóng nó là tắt tool.

## Lần đầu dùng
1. Dịch & viết tiêu đề mặc định dùng **AI miễn phí (Ollama + Qwen3)** chạy ngay trên máy — không cần key,
   không tốn tiền. Muốn dịch mượt hơn: **⚙ Cài đặt** → dán **API key Claude** (trả phí) rồi chọn "Claude AI"
   ở mục Dịch. Hoặc dùng key **Google Cloud Translation** (miễn phí 500.000 ký tự/tháng).
2. **Douyin** chặn tải tự động, nên không dán link Douyin được. Mở video trong app Douyin → Chia sẻ →
   Lưu về máy (保存本地, nếu tác giả cho phép tải) → chép file sang máy tính → kéo thả vào tool.
   **Bilibili** muốn tải bản 1080p: cài tiện ích trình duyệt "Get cookies.txt LOCALLY", mở bilibili.com khi đã
   đăng nhập, xuất file cookies.txt rồi tải lên ở mục **Tải video** trong Cài đặt.
3. Chỉnh các tùy chọn bên trái (phụ đề, giọng đọc, khung hình, logo, nhạc nền) → bấm **💾 Lưu làm mặc định**.

## Làm video
1. Dán link (Bilibili, TikTok, YouTube… nhiều link một lúc được) hoặc kéo thả file video (video Douyin đã lưu).
2. Bấm **▶ Bắt đầu xử lý**. Các video chạy lần lượt trong hàng đợi.
3. Xong thì bấm **▶ Xem & đăng**: xem lại video, sửa tiêu đề/mô tả/hashtag, bấm **📋 Sao chép nội dung đăng**.
4. Câu dịch chưa ưng? Tab **Phụ đề** → sửa → **Lưu & xuất lại video** (chỉ mất vài giây).

Video xuất ra nằm trong thư mục `output\<ngày>\` (kèm ảnh bìa .jpg và nội dung đăng .txt).

## Các bước tool làm tự động
Tải video → nhận dạng giọng nói (Whisper, chạy trên máy) → dịch sang tiếng Việt (Qwen3 trên máy, hoặc Claude) → lồng tiếng AI
(Edge TTS) → phụ đề → làm mờ chữ gốc → chuyển khung 9:16 → logo, nhạc nền → chuẩn âm lượng −14 LUFS →
xuất MP4 1080×1920 → viết tiêu đề, mô tả, hashtag.

## Gặp lỗi?
- Bấm **Chi tiết → Nhật ký** để xem tool đã làm tới đâu.
- **Thử lại** sẽ chạy tiếp từ bước bị lỗi (không làm lại các bước đã xong).
- Không tải được link: thử cookies (xem trên) hoặc tải video về máy rồi kéo thả vào tool.
- Cài lại thư viện: chạy **CaiDat.bat**.
