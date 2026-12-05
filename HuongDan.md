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

## Chỉnh sửa trước khi xuất (bật sẵn)
Kéo video vào là khung **🎨 Xem trước bố cục** hiện video đó ngay. Bấm **▶ Bắt đầu xử lý**: tool nhận dạng, dịch,
viết hook, tìm chữ gốc rồi **dừng lại** — khung xem trước tự mở video đó với phụ đề thật. Sửa hook, sửa phụ đề
(**✍ Sửa phụ đề** → **💾 Lưu, xem trên khung xem trước**), kéo thả bố cục, kéo thanh Thời điểm để xem các câu khác.
Ưng rồi bấm **✅ Xuất video** — lúc này tool mới lồng tiếng và dựng video.
Muốn chạy thẳng không dừng: bỏ chọn **Dừng lại cho tôi chỉnh sửa…** ở mục Dịch & phụ đề.

## Chỉnh bố cục bằng kéo thả
Khung **🎨 Xem trước bố cục** (bên phải, phía trên hàng đợi) hiện đúng hình video sẽ xuất ra. Kéo các khung màu
trên hình: **xanh** = phụ đề, **cam** = vùng làm mờ chữ gốc, **vàng** = tiêu đề hook, **xanh lá** = logo.
Video đã làm xong: **Xem & đăng → 🎨 Chỉnh bố cục video này** → kéo thả → **↻ Xuất lại video này**.

## Video dài → nhiều video ngắn
Bật **✂ Video dài → Dừng lại sau khi dịch để tôi chọn đoạn cắt** rồi thêm video. Khi video báo
"Chờ bạn chọn đoạn cắt", bấm **✂ Chọn đoạn cắt** → **🤖 AI chọn đoạn hay** (hoặc **Chia đều**) → bỏ chọn đoạn
không ưng → **Tạo video**. Mỗi đoạn tự có "Phần 1, 2…" và "Xem tiếp Phần sau".

## Âm thanh
**Tách bỏ giọng nói gốc** (mục Lồng tiếng, bật sẵn): AI xóa giọng tiếng nước ngoài, giữ nhạc nền và tiếng động,
nên giọng Việt nghe sạch như lồng tiếng thật. Tốn thêm khoảng 1,5 lần thời lượng video.

## Video không lời (chỉ có nhạc)
Làm video như bình thường. Xong thì **Xem & đăng → tab Phụ đề**, gõ lời bình (mỗi câu kết thúc bằng dấu chấm),
xem dòng ước lượng thời gian để lời không dài hơn video, rồi bấm **🎙 Lưu lời thoại & lồng tiếng**.
Muốn thay nhạc gốc: mục **Logo & nhạc nền** → chọn nhạc của bạn + bật **Tắt hẳn âm thanh gốc của video**.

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
