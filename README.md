# ShortStudio — Xưởng video ngắn tự động

Công cụ chạy trên máy tính (Windows) giúp biến video nước ngoài (tiếng Trung, Anh, Hàn…) thành video ngắn
tiếng Việt cho **TikTok / Facebook Reels**: tự nhận dạng lời thoại, dịch, lồng tiếng, chèn phụ đề, chuyển khung
9:16 và viết sẵn tiêu đề, mô tả, hashtag. Thao tác qua giao diện web trong trình duyệt.

Toàn bộ chạy miễn phí: AI dịch (Qwen3) và nhận dạng giọng nói (Whisper) đều chạy ngay trên máy. Claude và
Google Cloud Translation là tùy chọn trả phí, không bắt buộc.

---

## Mục lục
1. [Tính năng](#1-tính-năng)
2. [Cài đặt](#2-cài-đặt)
3. [Cách dùng](#3-cách-dùng)
4. [Tùy chọn xử lý](#4-tùy-chọn-xử-lý)
5. [Cài đặt nâng cao](#5-cài-đặt-nâng-cao)
6. [Công nghệ sử dụng](#6-công-nghệ-sử-dụng)
7. [Cấu trúc thư mục](#7-cấu-trúc-thư-mục)
8. [Cách tool hoạt động](#8-cách-tool-hoạt-động)
9. [Hiệu năng](#9-hiệu-năng)
10. [Xử lý sự cố](#10-xử-lý-sự-cố)
11. [Giới hạn & những gì tool cố ý không làm](#11-giới-hạn--những-gì-tool-cố-ý-không-làm)
12. [Dành cho người phát triển](#12-dành-cho-người-phát-triển)

---

## 1. Tính năng

| Nhóm | Chi tiết |
|---|---|
| **Nguồn video** | Dán link (Bilibili, TikTok, YouTube…, nhiều link một lúc) hoặc kéo thả file từ máy. Link Douyin dạng `?modal_id=` được tự chuẩn hóa, nhưng Douyin chặn tải tự động — xem [mục 11](#11-giới-hạn--những-gì-tool-cố-ý-không-làm). |
| **Nhận dạng giọng nói** | Whisper `large-v3-turbo` chạy trên CPU, tự nhận diện ngôn ngữ, tự lọc câu "ảo giác" khi gặp nhạc nền. |
| **Dịch sang tiếng Việt** | Mặc định **AI miễn phí Qwen3 8B** (qua Ollama). Tùy chọn: Claude AI, Google Cloud Translation, hoặc không dịch. Câu dịch còn sót chữ Trung/Nhật/Hàn được tự dịch lại. |
| **Lồng tiếng** | 12 giọng AI: Hoài My, Nam Minh (giọng Việt) + 10 giọng đa ngôn ngữ của Microsoft đọc được tiếng Việt; chỉnh tốc độ và cao độ; **chọn giọng riêng cho từng câu** (phim nhiều nhân vật) ở tab Phụ đề; tự khớp thời gian với lời gốc, tự tăng tốc nhẹ câu dài. **Tách bỏ giọng nói gốc bằng AI chạy trên máy** (mô hình MDX-Net), giữ nguyên nhạc nền & tiếng động; tự hạ nhạc khi giọng đọc cất lên. |
| **Phụ đề** | 4 kiểu chữ, chỉnh cỡ chữ / vị trí, tự ngắt câu dài thành tối đa 2 dòng. Hiệu ứng kiểu CapCut: **tô sáng từ đang đọc** (khớp đúng từng từ của giọng AI) hoặc **bật từng cụm 2–4 từ**. |
| **Tiêu đề hook** | AI viết một câu hook ngắn, hiện chữ lớn vài giây đầu video hoặc cố định ở vùng trống phía trên. |
| **Xem trước bố cục** | Ảnh xem trước dựng đúng như video xuất ra; **kéo thả trực tiếp** phụ đề, vùng làm mờ, tiêu đề, logo trên hình. |
| **Cắt & chia video dài** | Chọn đoạn bằng tay, **AI chọn các đoạn hay**, hoặc chia đều; mỗi đoạn thành một video ngắn riêng, dùng lại phụ đề đã dịch, tự ghi "Phần k" và "Xem tiếp Phần k+1". |
| **Che chữ gốc** | **Tự tìm vị trí phụ đề in sẵn trên hình** bằng nhận dạng chữ (OCR, chạy trên máy), **xóa hẳn** vùng chữ (tô lại bằng màu nội suy từ nền ngay trên/dưới, không lộ bóng chữ; hoặc thêm dải tối, hoặc làm mờ kiểu cũ) rồi đặt phụ đề Việt đè lên đúng chỗ đó. Phân biệt được phụ đề (chữ đổi theo lời nói) với tiêu đề/logo/đồng hồ (chữ đứng yên hoặc nằm ở góc). Có chế độ chỉnh tay bằng thanh trượt. |
| **Khung hình** | 9:16 nền mờ (khuyên dùng cho video ngang), 9:16 cắt giữa, hoặc giữ nguyên. |
| **Thương hiệu** | Chèn logo (vị trí, kích thước, độ trong) và nhạc nền lặp lại; có thể tắt hẳn âm thanh gốc để thay bằng nhạc của mình. |
| **Video không lời** | Tự viết lời bình ở tab **Phụ đề**: tool lồng giọng AI, chạy phụ đề theo từng từ, nhạc gốc giữ làm nhạc nền. |
| **Âm thanh** | Chuẩn hóa âm lượng −14 LUFS (mức khuyến nghị cho mạng xã hội). |
| **Nội dung đăng** | AI viết tiêu đề, mô tả, hashtag (hashtag không dấu) + dòng ghi nguồn video gốc. Sao chép 1 chạm. |
| **Duyệt & sửa** | Mặc định dừng lại trước khi lồng tiếng & xuất để bạn chỉnh phụ đề, hook, bố cục trên khung xem trước (đã có phụ đề thật và vùng chữ gốc), rồi mới bấm Xuất video; sửa xong xuất lại chỉ mất vài giây. Video đã làm có thể **xuất lại với tùy chọn mới** (kiểu phụ đề, làm mờ, giọng, khung hình, logo…) mà không phải dịch lại. |
| **Hàng đợi** | Xử lý lần lượt nhiều video, có tiến độ %, hủy, thử lại, nhật ký chi tiết. Tắt tool mở lại vẫn chạy tiếp. Cảnh báo link đã từng làm. |

**Đầu ra** (thư mục `output\<ngày>\`): video MP4 1080×1920, H.264 + AAC 192 kbps, ảnh bìa `.jpg`,
file nội dung đăng `.txt`.

---

## 2. Cài đặt

**Yêu cầu:** Windows 10/11, khoảng 10 GB ổ trống (mô hình Whisper 1,5 GB + Qwen3 8B 5,2 GB), RAM từ 16 GB
(khuyên 32 GB), có Internet ở lần cài đầu.

0. Tải mã nguồn về máy:
   ```powershell
   git clone https://github.com/TamDao97/ShortStudio.git
   ```
   (hoặc tải file ZIP trên GitHub rồi giải nén).
1. Nhấp đúp **`CaiDat.bat`**. File này tự động:
   - cài **Python 3.12** (nếu chưa có) và tạo môi trường riêng `.venv`;
   - cài các thư viện trong `requirements.txt`;
   - cài **FFmpeg** (qua winget) nếu chưa có;
   - cài **Ollama** và tải mô hình **qwen3:8b** (~5 GB, chỉ tải một lần).
2. Mô hình nhận dạng giọng nói Whisper (~1,5 GB) sẽ tự tải ở video đầu tiên.

Cài lại / sửa lỗi thư viện: chạy lại `CaiDat.bat`.

---

## 3. Cách dùng

### Mở tool
Nhấp đúp **`ChayTool.bat`** hoặc biểu tượng **ShortStudio** ngoài Desktop. Trình duyệt tự mở
`http://127.0.0.1:8765`. **Giữ cửa sổ đen mở** trong lúc dùng — đóng nó là tắt tool.

### Làm video
1. **Thêm video:** dán link vào ô bên trái (mỗi dòng một link), hoặc kéo thả file video vào khung bên dưới.
2. **Chọn tùy chọn** (phụ đề, giọng đọc, khung hình, logo, nhạc nền…). Bấm **💾 Lưu làm mặc định** để lần sau
   không phải chỉnh lại.
3. Bấm **▶ Bắt đầu xử lý**. Video vào hàng đợi bên phải và chạy lần lượt.
4. Xong, bấm **▶ Xem & đăng**:
   - xem lại video;
   - sửa tiêu đề / mô tả / hashtag → **💾 Lưu nội dung**;
   - **📋 Sao chép nội dung đăng** rồi dán khi đăng TikTok / Facebook;
   - **📂 Mở thư mục** để lấy file video.
5. Muốn chỉnh vị trí phụ đề / tiêu đề / vùng làm mờ / logo: nhìn khung **🎨 Xem trước bố cục** và kéo thả trực tiếp.
   Với video đã làm xong: mở video → **🎨 Chỉnh bố cục video này** → kéo thả → **↻ Xuất lại video này**.
6. Video dài: bật **✂ Dừng lại sau khi dịch để tôi chọn đoạn cắt** → khi video báo "Chờ bạn chọn đoạn cắt", bấm
   **✂ Chọn đoạn cắt** → **🤖 AI chọn đoạn hay** (hoặc **Chia đều**, hoặc tự đặt điểm đầu/cuối) → **Tạo video**.
7. Câu dịch chưa ưng: tab **Phụ đề** → sửa câu tiếng Việt (xóa trắng = bỏ câu) → **Lưu & xuất lại video**.
8. Muốn đổi kiểu phụ đề, làm mờ, giọng đọc, khung hình… cho video **đã làm xong**: chỉnh tùy chọn ở cột trái →
   mở video → **↻ Xuất lại với tùy chọn đang chọn bên trái** (không dịch lại, chỉ mất vài giây).

### Mẹo
- Bật **"Dừng lại cho tôi duyệt / sửa phụ đề"** khi cần chất lượng cao nhất: tool dịch xong sẽ chờ bạn duyệt
  rồi mới lồng tiếng và xuất.
- **Thử lại** chạy tiếp từ bước bị lỗi, không làm lại các bước đã xong.
- **🧹 Dọn video đã xong** chỉ xóa khỏi danh sách, file video vẫn được giữ.

---

## 4. Tùy chọn xử lý

| Nhóm | Tùy chọn | Mặc định |
|---|---|---|
| Dịch & phụ đề | Ngôn ngữ gốc | Tự nhận diện |
| | Dịch bằng | AI miễn phí (Ollama) |
| | Chèn phụ đề / kiểu chữ / font / cỡ chữ / cách đáy | Bật / Trắng viền đen / Arial / 64 / 22% |
| | Làm mờ phụ đề gốc | Bật |
| | Vị trí phụ đề gốc: tự tìm bằng nhận dạng chữ · tự chỉnh bằng thanh trượt (vị trí, chiều cao) | Tự tìm |
| | Đặt phụ đề Việt vào đúng chỗ phụ đề gốc (khi bật, bỏ qua "khoảng cách tới đáy") | Bật |
| | Hiệu ứng chữ: tô sáng từ đang đọc · bật từng cụm · tĩnh / màu tô sáng | Tô sáng từ / Vàng |
| | Dừng lại để duyệt phụ đề | Tắt |
| Tiêu đề hook | Vài giây đầu · cố định · tắt / số giây / kiểu chữ / cỡ chữ / cách mép trên | Vài giây đầu / 3 s / đen nền vàng / 76 / 9% |
| Lồng tiếng | Lồng tiếng / giọng / tốc độ đọc | Bật / Hoài My / +10% |
| | Tách bỏ giọng nói gốc (giữ nhạc nền) / âm lượng nhạc nền gốc | Bật / 70% |
| | Âm lượng tiếng gốc khi lồng tiếng (khi không tách giọng) | 15% |
| | Tự hạ nhạc nền khi có giọng đọc | Bật |
| Video dài | Dừng lại để chọn đoạn cắt · ghi "Phần k" / "Xem tiếp" | Tắt · Bật |
| Khung hình | 9:16 nền mờ · 9:16 cắt giữa · giữ nguyên | 9:16 nền mờ |
| Logo & nhạc | Logo PNG (vị trí, kích thước, độ rõ) · nhạc nền (âm lượng) | Không có |
| Nội dung đăng | Tự viết tiêu đề/mô tả/hashtag · ghi nguồn video gốc | Bật · Bật |

Mỗi video giữ nguyên tùy chọn lúc được thêm vào hàng đợi.

---

## 5. Cài đặt nâng cao

Bấm **⚙ Cài đặt** trên thanh trên cùng:

| Mục | Ý nghĩa |
|---|---|
| **AI miễn phí — mô hình** | `qwen3:8b` (khuyên dùng, ~5 GB) · `qwen3:4b` (nhanh, kém hơn, ~2,5 GB) · `qwen3:14b` (hay hơn, chậm, ~9 GB). Đổi mô hình thì lần chạy tới tự tải. |
| **API key Claude** + model | Tùy chọn, trả phí, dịch tự nhiên nhất. Lấy key tại console.anthropic.com. Model: Opus 5.5 (hay nhất), Sonnet 5.5 (cân bằng), Haiku 5.5 (rẻ nhất). |
| **API key Google Cloud** | Tùy chọn. Bật "Cloud Translation API" trong Google Cloud Console; miễn phí 500.000 ký tự/tháng. Chỉ dịch, không viết tiêu đề. |
| **Mô hình nhận dạng giọng nói** | `large-v3-turbo` (chính xác) · `medium` · `small` (nhanh). |
| **cookies.txt** | Đăng nhập cho trang web cần tài khoản (vd. Bilibili 1080p). Xuất bằng tiện ích trình duyệt "Get cookies.txt LOCALLY". Lưu tại `data\cookies.txt`. |
| **Nén video** | Tốc độ (Nhanh / Cân bằng / Đẹp nhất) và chất lượng CRF (16 = đẹp nhất, 26 = nhẹ nhất; mặc định 20). |
| **Thư mục lưu video** | Mặc định `output\` trong thư mục tool. |
| **Hashtag luôn thêm vào** | Mặc định `#xuhuong #fyp`. |

Nếu cách dịch đã chọn chưa sẵn sàng (vd. chọn Claude nhưng chưa có key), tool tự chuyển sang cách khác đang có.

API key được lưu trong `data\settings.json` trên máy bạn — **đừng chia sẻ file này**. Cả thư mục `data\`
(API key, cookies, mô hình, file tạm) và `output\` đã được loại khỏi git qua `.gitignore`.

---

## 6. Công nghệ sử dụng

| Thành phần | Công nghệ | Chạy ở đâu |
|---|---|---|
| Ngôn ngữ | Python 3.12 (môi trường `.venv`) | Máy |
| Máy chủ web | FastAPI + Uvicorn (chỉ nghe `127.0.0.1:8765`) | Máy |
| Giao diện | HTML + CSS + JavaScript thuần | Trình duyệt |
| Tải video | yt-dlp | Internet |
| Nhận dạng giọng nói | faster-whisper (CTranslate2), mô hình Whisper `large-v3-turbo`, int8 trên CPU | Máy |
| Dịch & viết nội dung | Ollama + Qwen3 8B (Apache 2.0) · tùy chọn Claude API (SDK `anthropic`) · Google Cloud Translation v2 | Máy / Internet |
| Lồng tiếng | edge-tts (giọng `vi-VN-HoaiMyNeural`, `vi-VN-NamMinhNeural`) | Internet |
| Ghép track giọng đọc | NumPy | Máy |
| Tách giọng nói khỏi nhạc nền | Mô hình UVR MDX-Net `Inst_HQ_3` (ONNX Runtime, tự tải ~65 MB lần đầu vào `data\models\uvr\`) | Máy |
| Tìm phụ đề in sẵn trên hình | RapidOCR (mô hình PP-OCR, chạy bằng ONNX Runtime) | Máy |
| Phụ đề | Định dạng ASS, dựng bằng libass trong FFmpeg | Máy |
| Dựng & nén video | FFmpeg 9.1 (libx264, AAC, loudnorm, gblur, overlay…) | Máy |
| Cài đặt tự động | winget (Python, FFmpeg, Ollama) | Máy |

---

## 7. Cấu trúc thư mục

```
ShortStudio\
├─ .gitignore            loại .venv, data\, output\ khỏi git
├─ .gitattributes        giữ .bat ở dạng xuống dòng Windows
├─ CaiDat.bat            cài đặt tự động
├─ ChayTool.bat          mở tool
├─ requirements.txt      thư viện Python
├─ README.md             tài liệu này
├─ HuongDan.md           hướng dẫn nhanh
├─ app\
│  ├─ __main__.py        khởi động máy chủ + mở trình duyệt
│  ├─ server.py          các API cho giao diện
│  ├─ jobs.py            hàng đợi, luồng xử lý nền, lưu trạng thái
│  ├─ pipeline.py        chuỗi các bước cho một video
│  ├─ preview.py        ảnh xem trước bố cục (kéo thả)
│  ├─ settings.py        cài đặt & tùy chọn mặc định
│  ├─ ffmpeg.py          tìm & gọi FFmpeg/FFprobe
│  ├─ paths.py, errors.py
│  └─ steps\
│     ├─ download.py     tải video, chuẩn hóa link
│     ├─ transcribe.py   nhận dạng giọng nói
│     ├─ translate.py    dịch + viết tiêu đề/mô tả/hashtag
│     ├─ ollama.py       kết nối AI miễn phí trên máy
│     ├─ tts.py          lồng tiếng, ghép track giọng đọc
│     ├─ textband.py     tự tìm vị trí phụ đề in sẵn trên hình (OCR)
│     ├─ separate.py     tách giọng nói gốc khỏi nhạc nền (MDX-Net, ONNX)
│     ├─ clips.py        AI chọn đoạn hay / chia đều video dài
│     ├─ subtitles.py    tạo phụ đề .ass
│     └─ render.py       dựng video cuối bằng FFmpeg
├─ web\                  giao diện: index.html, style.css, app.js, editor.js (xem trước + cắt đoạn)
├─ fonts\                đặt thêm font .ttf/.otf cho phụ đề vào đây
├─ data\
│  ├─ settings.json      cài đặt (có API key — không chia sẻ)
│  ├─ jobs.json          hàng đợi
│  ├─ cookies.txt        cookies đăng nhập (nếu có)
│  ├─ models\            mô hình Whisper
│  ├─ work\<mã video>\   file trung gian từng video
│  ├─ uploads\           file kéo thả vào tool
│  └─ assets\            logo, nhạc nền
└─ output\<ngày>\        video đã xuất (.mp4, .jpg, .txt)
```

Mô hình Qwen3 do Ollama quản lý, lưu trong thư mục của Ollama (`%USERPROFILE%\.ollama`).

---

## 8. Cách tool hoạt động

```
Link / file
   │
   ▼
1. Tải video (yt-dlp) ─────────────────────────────► source.mp4
2. Tách âm thanh 16 kHz → Whisper ─────────────────► transcript.json
3. Dịch theo lô (Qwen3 / Claude / Google) ─────────► segments.json
   + viết tiêu đề, mô tả, hashtag
   ── (dừng ở đây nếu bật "duyệt phụ đề") ──
4. Edge TTS từng câu → ghép khớp thời gian ────────► tts\*.mp3, voice.wav
5. OCR ~12 khung hình lúc có lời thoại → tìm dải phụ đề gốc ► textband.json
6. Tạo phụ đề Việt theo thời điểm giọng đọc,
   đặt đè lên dải phụ đề gốc ─────────────────────► subs.ass
7. FFmpeg: làm mờ dải phụ đề gốc → khung 9:16 → logo → phụ đề Việt
          trộn tiếng gốc + giọng đọc + nhạc nền → loudnorm −14 LUFS
          → H.264 / AAC ───────────────────────────► output\<ngày>\<tiêu đề>.mp4 (+ .jpg, .txt)
```

- Mỗi bước lưu kết quả vào `data\work\<mã video>\`. Khi chạy lại, bước nào đã có kết quả thì bỏ qua — nhờ vậy
  **Thử lại** và **Xuất lại** rất nhanh.
- Giọng đọc được lưu đệm theo nội dung câu: sửa 1 câu thì chỉ tạo lại giọng cho câu đó.
- Câu nào giọng đọc dài hơn khoảng trống cho phép thì được tăng tốc tối đa 1,45 lần; phụ đề chạy theo đúng thời
  điểm giọng đọc.

---

## 9. Hiệu năng

Đo trên máy Ryzen 7 5700G, 32 GB RAM, chạy bằng CPU, với video tiếng Trung khoảng 17 giây:

| Bước | Thời gian |
|---|---|
| Nhận dạng giọng nói (lần đầu có nạp mô hình ~10 s) | ~8–20 s |
| Dịch bằng Qwen3 8B (lần đầu có nạp mô hình) | ~35 s |
| Viết tiêu đề, mô tả, hashtag | ~20 s |
| Lồng tiếng (phụ thuộc mạng) | ~6–45 s |
| Tìm phụ đề gốc trên hình (OCR) | ~3–5 s |
| Dựng & xuất video | ~5–10 s |
| **Tổng** | **~1,5–2 phút** |

Video dài hơn thì thời gian tăng gần tỉ lệ thuận. Dùng Claude thay Qwen3 thì bước dịch nhanh hơn.

---

## 10. Xử lý sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| Không biết lỗi ở đâu | Bấm **Chi tiết → Nhật ký** để xem tool đã làm tới bước nào. |
| "Chưa có công cụ dịch" / "Chưa cài Ollama" | Chạy `CaiDat.bat`, hoặc cài Ollama tại ollama.com. Nếu đã cài: mở ứng dụng Ollama từ menu Start rồi bấm **Thử lại**. |
| "Dịch vụ giọng đọc đang chập chờn" | Dịch vụ Edge TTS đôi khi ngắt kết nối. Đợi 1–2 phút rồi bấm **Thử lại** (các câu đã xong được giữ lại). |
| Không tải được link Douyin | Douyin chặn tải tự động. Lưu video trong app Douyin (Chia sẻ → Lưu về máy) rồi kéo thả file vào tool. |
| Không tải được link khác | Thêm cookies.txt trong Cài đặt, hoặc tải video về máy rồi kéo thả. |
| "AI chọn đoạn hay" / viết tiêu đề rất lâu | AI miễn phí Qwen3 8B cần khoảng 8 GB RAM trống. Máy 8 GB RAM sẽ rất chậm: đổi sang **Qwen3 4B** trong ⚙ Cài đặt, đóng bớt chương trình, hoặc dùng **Chia đều**. |
| Tách giọng chậm | Tách giọng chạy trên CPU, mất khoảng 1,5–2 lần thời lượng video. Tắt **Tách bỏ giọng nói gốc** nếu cần nhanh. |
| Câu dịch chưa sát nghĩa | Sửa ở tab **Phụ đề** → **Lưu & xuất lại**; hoặc bật chế độ duyệt; hoặc đổi sang Qwen3 14B / Claude. |
| Phụ đề lỗi font | Chọn font có sẵn trong Windows (Arial, Segoe UI, Tahoma…) hoặc chép file font vào thư mục `fonts\`. |
| Chữ gốc vẫn lộ ra / làm mờ sai chỗ | Xem **Nhật ký**: dòng "Tìm thấy phụ đề gốc ở …%" cho biết vùng tool tìm được. Nếu sai, chọn **Vị trí phụ đề gốc → Tự chỉnh**, kéo thanh trượt, rồi **↻ Xuất lại với tùy chọn đang chọn bên trái**. |
| "Không thấy phụ đề in sẵn trên hình" | Video không có phụ đề gốc, hoặc chữ quá nhỏ / nằm lệch góc. Dùng chế độ **Tự chỉnh** nếu thật sự có chữ cần che. |
| Sửa code xong mà tool vẫn chạy như cũ | Đóng cửa sổ đen và mở lại tool (máy chủ chỉ nạp code lúc khởi động). |
| "ShortStudio đang chạy sẵn" | Tool đã mở ở cửa sổ khác; trình duyệt sẽ tự mở trang của tool. |
| Thiếu FFmpeg | Chạy `CaiDat.bat`, hoặc khai báo đường dẫn FFmpeg trong `data\settings.json` (`ffmpeg_path`). |

---

## 11. Giới hạn & những gì tool cố ý không làm

**Giới hạn hiện tại**
- **Douyin:** yt-dlp không còn tải được Douyin (API của Douyin cần chữ ký chống bot), kể cả khi có cookies hợp lệ.
  Tool không vượt qua lớp bảo vệ này — hãy lưu video bằng tính năng tải của Douyin rồi kéo thả vào tool.
- Video **không có lời thoại** (chỉ có chữ trên hình) sẽ không có phụ đề/lồng tiếng — tool mới dùng OCR để tìm
  và che chữ gốc, chưa dịch chữ trên hình.
- Tự tìm phụ đề gốc giả định phụ đề **nằm ngang, căn giữa** — phụ đề đặt lệch góc hoặc chạy dọc cần chỉnh tay.
- Bản dịch của Qwen3 dùng tốt nhưng đôi khi chưa sát nghĩa; nên xem lại phụ đề với nội dung quan trọng.
- Video được xử lý **lần lượt từng cái** (CPU là nút thắt).
- Lồng tiếng cần Internet (Edge TTS).

**Cố ý không làm**
- Các thủ thuật lách hệ thống nhận diện bản quyền (lật hình, đổi tốc độ/cao độ để "qua mặt" Content ID…).
- Xóa logo / watermark của tác giả gốc.
- Vượt cơ chế chống tải tự động của nền tảng.

**Lưu ý bản quyền:** đăng lại video của người khác có thể bị gậy bản quyền hoặc không được bật kiếm tiền
(YouTube "nội dung sử dụng lại", TikTok Creator Rewards yêu cầu nội dung gốc, Facebook hạn chế nội dung không
nguyên bản). Nên ưu tiên nguồn được phép (xin phép tác giả, chương trình clipping, video Creative Commons) và
giữ tùy chọn **ghi nguồn video gốc**.

---

## 12. Dành cho người phát triển

**Chạy thủ công**
```powershell
cd <thư mục ShortStudio>
.\.venv\Scripts\python.exe -m app               # mở máy chủ + trình duyệt
.\.venv\Scripts\python.exe -m app --no-browser  # chỉ mở máy chủ
```

**API chính** (tất cả dưới `http://127.0.0.1:8765`)

| Phương thức | Đường dẫn | Việc |
|---|---|---|
| GET | `/api/health` | Trạng thái FFmpeg, key dịch, Ollama, Whisper, cookies |
| GET / POST | `/api/settings` | Đọc / lưu cài đặt (API key được ẩn khi đọc) |
| POST | `/api/upload` | Tải file video lên |
| POST | `/api/assets/{logo\|music\|cookies}` | Tải logo / nhạc nền / cookies.txt |
| GET | `/api/tts-preview` | Nghe thử giọng đọc |
| GET / POST | `/api/jobs` | Danh sách / tạo công việc (`{sources, options}`) |
| GET | `/api/jobs/{id}` | Chi tiết: phụ đề, nhật ký, nội dung đăng |
| POST | `/api/jobs/{id}/cancel` · `retry` · `restart` · `rerender` | Hủy · thử lại · làm lại từ đầu · xuất lại (`rerender` nhận thêm `{"options": {...}}` để đổi tùy chọn) |
| POST | `/api/jobs/{id}/segments` · `meta` | Lưu phụ đề đã sửa · lưu tiêu đề/mô tả/hashtag |
| GET | `/api/jobs/{id}/video` · `thumb` · `cover` | File video / ảnh xem trước / ảnh bìa |
| DELETE | `/api/jobs/{id}?files=true` | Xóa công việc (và file đã xuất) |

**Ghi chú kỹ thuật**
- faster-whisper 1.2.1 không tương thích PyAV 19 → âm thanh được giải mã bằng FFmpeg thành mảng NumPy rồi mới
  đưa vào Whisper.
- Gọi Ollama qua `POST /api/chat` với `format` = JSON Schema (kết quả luôn đúng định dạng) và `think: false`.
- Gọi Claude với structured output (`output_config.format`), effort `medium` cho dịch / `low` cho tiêu đề; với
  Opus 5.5 và Sonnet 5.5 có bật `fallbacks: "default"` (beta `server-side-fallback-2026-07-01`).
- Không dùng các cổng dịch không chính thức (scrape Google Translate…) — chỉ API chính thức hoặc mô hình chạy trên máy.
