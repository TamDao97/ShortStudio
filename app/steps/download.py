"""Tải video từ link (Douyin, Bilibili, TikTok, YouTube, ...) bằng yt-dlp."""
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests
import yt_dlp

from .. import ffmpeg
from ..errors import Cancelled, UserError

PLATFORMS = {
    "douyin": "Douyin", "bilibili": "Bilibili", "tiktok": "TikTok", "youtube": "YouTube",
    "kuaishou": "Kuaishou", "xiaohongshu": "Xiaohongshu", "weibo": "Weibo", "ixigua": "Xigua",
    "instagram": "Instagram", "facebook": "Facebook", "twitter": "X",
}

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_SKIP_EXT = {".part", ".ytdl", ".json", ".jpg", ".webp", ".png", ".txt"}


def find_source(wd: Path) -> Path | None:
    for p in sorted(wd.glob("source.*")):
        if p.suffix.lower() not in _SKIP_EXT and not p.name.endswith(".part"):
            return p
    return None


_DOUYIN_PATH_ID = re.compile(r"/(?:video|note|share/video)/(\d{8,})")
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
       "Chrome/131.0 Safari/537.36")
NOT_A_VIDEO_MSG = ("Đây là link trang {what} của Douyin, không phải link một video. Hãy bấm mở video cần lấy rồi "
                   "copy link trên thanh địa chỉ (có \"modal_id=\" hoặc \"/video/\"), hoặc bấm Chia sẻ → Sao chép link.")


def normalize_url(url: str, resolve: bool = False) -> str:
    """Đưa link về dạng yt-dlp hiểu được.

    Douyin hay giữ link trang tìm kiếm / trang cá nhân và chỉ gắn mã video vào ?modal_id=...
    → đổi thành https://www.douyin.com/video/<mã>. Link rút gọn v.douyin.com được mở ra khi resolve=True.
    """
    url = url.strip()
    try:
        p = urlparse(url)
    except ValueError:
        return url
    host = (p.hostname or "").lower()
    if not (host.endswith("douyin.com") or host.endswith("iesdouyin.com")):
        return url
    if host == "v.douyin.com":
        if not resolve:
            return url
        try:
            r = requests.get(url, headers={"User-Agent": _UA}, allow_redirects=True, timeout=15, stream=True)
            final = r.url
            r.close()
        except requests.RequestException:
            return url
        if final and "v.douyin.com" not in final:
            return normalize_url(final, resolve=False)
        return url
    q = parse_qs(p.query)
    vid = next((v for k in ("modal_id", "vid", "aweme_id") for v in q.get(k, []) if v.isdigit()), None)
    if not vid:
        m = _DOUYIN_PATH_ID.search(p.path)
        vid = m.group(1) if m else None
    if vid:
        return f"https://www.douyin.com/video/{vid}"
    path = p.path.strip("/").split("/")[0] if p.path else ""
    what = {"search": "tìm kiếm", "user": "cá nhân", "discover": "khám phá", "jingxuan": "tuyển chọn",
            "follow": "đang theo dõi", "hot": "xu hướng", "share": "chia sẻ"}.get(path)
    if what or path in ("", "root"):
        raise UserError(NOT_A_VIDEO_MSG.format(what=what or "chủ"))
    return url


def _platform(info: dict) -> str:
    key = (info.get("extractor_key") or info.get("extractor") or "").lower()
    for k, name in PLATFORMS.items():
        if k in key:
            return name
    return info.get("extractor_key") or ""


def fetch(url: str, wd: Path, *, cookies: str | None, on_progress, cancel, log) -> tuple[Path, dict]:
    def hook(d):
        if cancel.is_set():
            raise Cancelled()
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                on_progress(min(0.99, (d.get("downloaded_bytes") or 0) / total))

    ff = ffmpeg.find("ffmpeg")
    opts = {
        "outtmpl": str(wd / "source.%(ext)s"),
        "format": "bv*+ba/b",
        "format_sort": ["res:1080", "vcodec:h264", "acodec:aac"],
        "merge_output_format": "mp4",
        "noplaylist": True,
        "playlist_items": "1",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 5,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 4,
        "progress_hooks": [hook],
    }
    if ff:
        opts["ffmpeg_location"] = str(Path(ff).parent)
    if cookies and Path(cookies).exists():
        opts["cookiefile"] = cookies
        log("Dùng cookies đăng nhập từ Cài đặt")

    fixed = normalize_url(url, resolve=True)
    if fixed != url:
        log(f"Đã chuẩn hóa link: {fixed}")
        url = fixed
    log(f"Đang tải: {url}")
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Cancelled:
        raise
    except Exception as e:  # DownloadError và các lỗi extractor
        if cancel.is_set():
            raise Cancelled()
        msg = _ANSI.sub("", str(e)).replace("ERROR: ", "").strip()
        msg = re.sub(r"https?://\S{50,}", lambda m: m.group(0)[:50] + "…", msg)
        low = msg.lower()
        hint = ""
        if "douyin.com" in url:
            raise UserError(
                "Douyin đang chặn tải video tự động (công cụ tải yt-dlp hiện không tải được Douyin, kể cả khi có "
                "cookies). Cách làm: mở video trong app Douyin → Chia sẻ → Lưu về máy (保存本地), nếu tác giả cho phép "
                "tải → chép file sang máy tính → kéo thả file vào tool.")
        if any(k in low for k in ("cookie", "login", "fresh", "sign in", "403", "captcha")):
            hint = (" → Nền tảng này cần cookies đăng nhập: vào ⚙ Cài đặt và tải lên file cookies.txt "
                    "(xuất từ trình duyệt bằng tiện ích \"Get cookies.txt LOCALLY\"). "
                    "Hoặc tải video về máy rồi kéo thả file vào tool.")
        elif "unsupported url" in low:
            hint = " → Link này chưa được hỗ trợ. Hãy tải video về máy rồi kéo thả file vào tool."
        raise UserError(f"Không tải được video: {msg[:300]}{hint}")

    if info and info.get("_type") == "playlist" and info.get("entries"):
        info = next((e for e in info["entries"] if e), info)
    path = find_source(wd)
    if not path:
        raise UserError("Tải xong nhưng không thấy file video. Hãy thử lại hoặc tải thủ công rồi kéo thả vào tool.")

    title = (info.get("title") or "").strip()
    desc = (info.get("description") or "").strip()
    if not title or title.lower().startswith(("video by", "douyin video")):
        title = desc[:100] or title
    meta = {
        "title": title[:150],
        "description": desc[:600],
        "uploader": info.get("uploader") or info.get("channel") or info.get("uploader_id") or "",
        "platform": _platform(info),
        "webpage_url": info.get("webpage_url") or url,
        "duration": info.get("duration"),
    }
    log(f"Đã tải xong: {meta['title'][:80]} ({meta['platform']}, {meta['uploader'] or 'không rõ tác giả'})")
    return path, meta
