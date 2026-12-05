import copy
import json
import threading

from pathlib import Path

from .paths import DATA, OUTPUT_DEFAULT, ROOT

SETTINGS_FILE = DATA / "settings.json"
DEFAULT_COOKIES = DATA / "cookies.txt"

# Tùy chọn xử lý cho từng video (có thể lưu làm mặc định từ giao diện)
DEFAULT_OPTIONS = {
    "source_lang": "auto",       # auto | zh | en | ko | ja | th | vi
    "translate": "ollama",       # ollama (miễn phí, chạy trên máy) | claude | google | none
    "subtitles": True,
    "sub_style": "white_outline",  # white_outline | yellow_outline | box | yellow_box
    "sub_font": "Arial",
    "sub_size": 64,              # cỡ chữ quy đổi theo chiều cao 1920
    "sub_margin": 22,            # % cách đáy
    "sub_anim": "karaoke",       # none = tĩnh | karaoke = tô sáng từ đang đọc | pop = bật từng cụm 2–4 từ
    "sub_highlight": "yellow",   # màu từ đang đọc: yellow | green | cyan | pink
    "title_mode": "hook",        # off | hook = chữ lớn vài giây đầu | fixed = tiêu đề cố định suốt video
    "title_seconds": 3,          # số giây hiện chữ hook
    "title_y": 9,                # % từ trên xuống
    "title_size": 76,            # cỡ chữ quy đổi theo chiều cao 1920
    "title_style": "yellow_box",
    "part_label": True,          # video chia đoạn: ghi "Phần k" trên tiêu đề + "Xem tiếp Phần k+1" ở cuối
    "pick_clips": False,         # dừng sau khi dịch để chọn đoạn cắt / chia nhỏ video dài
    "cover_orig_subs": True,     # làm mờ phụ đề gốc in sẵn trên hình
    "cover_mode": "auto",        # auto = tự tìm bằng OCR | manual = theo cover_y / cover_h
    "cover_style": "erase",      # erase = xóa hẳn (nội suy từ viền) | box = xóa + dải tối | blur = làm mờ
    "cover_y": 74,               # % từ trên xuống (chế độ chỉnh tay)
    "cover_h": 14,               # % chiều cao (chế độ chỉnh tay)
    "sub_on_cover": True,        # đặt phụ đề Việt vào đúng chỗ phụ đề gốc
    "review": True,              # dừng lại cho chỉnh sửa (phụ đề, hook, bố cục) trước khi lồng tiếng & xuất
    "dub": True,
    "voice": "vi-VN-HoaiMyNeural",
    "voice_rate": 10,            # %
    "voice_pitch": 0,            # Hz: âm = trầm hơn, dương = cao / trẻ hơn
    "orig_volume": 15,           # % âm lượng tiếng gốc khi lồng tiếng (khi không tách giọng)
    "remove_vocals": True,       # tách bỏ giọng nói gốc, giữ nhạc nền + tiếng động (khi lồng tiếng)
    "bg_volume": 70,             # % âm lượng nhạc nền gốc sau khi tách giọng
    "duck": True,                # tự hạ nhạc / tiếng nền khi có giọng đọc
    "frame": "fill_blur",        # fill_blur | crop | keep
    "logo": "",
    "logo_pos": "top_right",
    "logo_size": 16,             # % chiều rộng video
    "logo_opacity": 90,
    "music": "",
    "music_volume": 12,
    "mute_orig": False,          # tắt hẳn âm thanh gốc (thay bằng nhạc nền của mình)
    "auto_meta": True,
    "credit_source": True,
    "channel": "",               # id hồ sơ kênh (chủ đề, giọng văn, hashtag… để AI viết đúng chất kênh)
    "auto_ideas": True,          # video không lời: AI xem hình rồi gợi ý sẵn 3 phương án lời bình / hook / caption
}

# Nhãn cảm xúc cho thư viện nhạc (AI chọn nhạc theo nhãn này)
MUSIC_MOODS = {
    "vui_tuoi": "Vui tươi",
    "soi_dong": "Sôi động",
    "hai_huoc": "Hài hước",
    "hoi_hop": "Hồi hộp",
    "bi_an": "Bí ẩn",
    "cam_dong": "Cảm động",
    "thu_gian": "Nhẹ nhàng, thư giãn",
    "hung_trang": "Hùng tráng",
}

SECRET_KEYS = ("anthropic_api_key", "google_api_key")

DEFAULT_SETTINGS = {
    "anthropic_api_key": "",
    "google_api_key": "",
    "claude_model": "claude-opus-5-5",
    "ollama_model": "qwen3:8b",
    "ollama_fit_ram": True,      # máy dưới 12 GB RAM: tự dùng Qwen3 4B (8B không vừa RAM → chậm, máy đơ)
    "ollama_url": "http://127.0.0.1:11434",
    "whisper_model": "large-v3-turbo",
    "cpu_threads": 0,
    "output_dir": "",            # để trống = thư mục output\ trong tool
    "cookies_file": "",          # để trống = data\cookies.txt (nếu có)
    "ffmpeg_path": "",
    "x264_preset": "medium",
    "crf": 20,
    "default_hashtags": "#xuhuong #fyp",
    "vision_model": "moondream",  # AI miễn phí xem hình (Ollama, ~1,7 GB) — dùng khi không có key Claude
    # Hồ sơ kênh: [{id, name, topic, audience, tone, persona, cta, hashtags, options: {...tùy chọn riêng}}]
    "channels": [],
    # Thư viện nhạc: [{id, path, name, mood}]
    "music_library": [],
    "defaults": DEFAULT_OPTIONS,
}

_lock = threading.Lock()


def load() -> dict:
    data = copy.deepcopy(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            saved = json.loads(SETTINGS_FILE.read_text("utf-8"))
        except Exception:
            saved = {}
        for k, v in saved.items():
            if k == "defaults" and isinstance(v, dict):
                data["defaults"].update({kk: vv for kk, vv in v.items() if kk in DEFAULT_OPTIONS})
            elif k in data:
                data[k] = v
    return data


def save(changes: dict) -> dict:
    with _lock:
        cur = load()
        for k, v in changes.items():
            if k == "defaults" and isinstance(v, dict):
                cur["defaults"].update({kk: vv for kk, vv in v.items() if kk in DEFAULT_OPTIONS})
            elif k in SECRET_KEYS:
                if v is None:
                    continue  # giữ nguyên key cũ
                cur[k] = str(v).strip()
            elif k in cur:
                cur[k] = v
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(SETTINGS_FILE)
        return cur


def _resolve(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else ROOT / path


def output_dir(s: dict) -> Path:
    """Thư mục lưu video; để trống = output\\ trong thư mục tool. Đường dẫn tương đối tính từ thư mục tool."""
    return _resolve(s["output_dir"]) if s.get("output_dir") else OUTPUT_DEFAULT


def cookies_path(s: dict) -> Path | None:
    """File cookies.txt; để trống = data\\cookies.txt nếu có."""
    p = _resolve(s["cookies_file"]) if s.get("cookies_file") else DEFAULT_COOKIES
    return p if p.exists() else None


def public(s: dict) -> dict:
    """Bản cài đặt gửi cho giao diện (ẩn API key)."""
    out = copy.deepcopy(s)
    for name in SECRET_KEYS:
        key = out.pop(name, "") or ""
        out[f"{name}_set"] = bool(key)
        out[f"{name}_hint"] = ("…" + key[-4:]) if key else ""
    out["output_dir_effective"] = str(output_dir(s))
    out["cookies_present"] = cookies_path(s) is not None
    return out


def channel(s: dict, cid: str | None) -> dict | None:
    """Hồ sơ kênh theo id (None nếu không chọn kênh)."""
    if not cid:
        return None
    return next((c for c in s.get("channels") or [] if c.get("id") == cid), None)


def channel_brief(ch: dict | None) -> str:
    """Mô tả kênh gửi kèm cho AI (để viết đúng chủ đề, giọng văn của kênh)."""
    if not ch:
        return ""
    rows = [("Channel name", ch.get("name")), ("Channel topic", ch.get("topic")), ("Target audience", ch.get("audience")),
            ("Tone / style", ch.get("tone")), ("How the narrator addresses viewers", ch.get("persona")),
            ("Call to action to end videos with", ch.get("cta"))]
    return "\n".join(f"- {k}: {v}" for k, v in rows if (v or "").strip())
