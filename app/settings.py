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
    "cover_y": 74,               # % từ trên xuống (chế độ chỉnh tay)
    "cover_h": 14,               # % chiều cao (chế độ chỉnh tay)
    "sub_on_cover": True,        # đặt phụ đề Việt vào đúng chỗ phụ đề gốc
    "review": False,             # dừng lại để duyệt phụ đề trước khi xuất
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
}

SECRET_KEYS = ("anthropic_api_key", "google_api_key")

DEFAULT_SETTINGS = {
    "anthropic_api_key": "",
    "google_api_key": "",
    "claude_model": "claude-opus-5-5",
    "ollama_model": "qwen3:8b",
    "ollama_url": "http://127.0.0.1:11434",
    "whisper_model": "large-v3-turbo",
    "cpu_threads": 0,
    "output_dir": "",            # để trống = thư mục output\ trong tool
    "cookies_file": "",          # để trống = data\cookies.txt (nếu có)
    "ffmpeg_path": "",
    "x264_preset": "medium",
    "crf": 20,
    "default_hashtags": "#xuhuong #fyp",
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
