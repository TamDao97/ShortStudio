"""Ảnh xem trước bố cục: dựng đúng một khung hình bằng chính chuỗi lọc lúc xuất video, kèm tọa độ các thành phần
(phụ đề, vùng làm mờ, tiêu đề, logo) để giao diện vẽ khung kéo thả lên trên."""
import base64
import json
import threading
from pathlib import Path

from . import ffmpeg, pipeline
from . import settings as settings_mod
from .paths import WORK
from .steps import download, render, subtitles

PLACEHOLDER_MEDIA = {"width": 1920, "height": 1080, "duration": 10.0, "fps": 30, "has_audio": False}
SAMPLE_TEXT = "Đây là phụ đề mẫu để bạn xem trước vị trí và kiểu chữ"
SAMPLE_TITLE = "Tiêu đề hook hiện ở đầu video"
_lock = threading.Lock()  # mỗi lần chỉ dựng một ảnh xem trước
_probe_cache: dict = {}


def _probe(src: Path) -> dict:
    key = (str(src), src.stat().st_mtime)
    if key not in _probe_cache:
        _probe_cache[key] = ffmpeg.probe(src)
    return _probe_cache[key]


def _pick_text(segs: list[dict], t: float) -> str:
    live = [x for x in segs if (x.get("text") or "").strip()]
    if not live:
        return SAMPLE_TEXT
    cur = next((x for x in live if float(x["start"]) <= t <= float(x["end"])), None)
    if cur is None:
        cur = min(live, key=lambda x: abs((float(x["start"]) + float(x["end"])) / 2 - t))
    return cur["text"]


def make(job: dict | None, o: dict, t: float | None, upload: Path | None = None) -> dict:
    """upload = file vừa kéo thả vào (chưa bấm xử lý) để xem trước ngay."""
    o = {**settings_mod.DEFAULT_OPTIONS, **o}
    src = None
    if job:
        wd = pipeline.work_dir(job["id"])
        src = download.find_source(wd)
    elif upload is not None and upload.exists():
        wd = WORK / "_preview"
        wd.mkdir(parents=True, exist_ok=True)
        src = upload
    if src is None:
        wd = WORK / "_preview"
        wd.mkdir(parents=True, exist_ok=True)
        media = PLACEHOLDER_MEDIA
    else:
        media = _probe(src)
    dur = float(media["duration"] or 1.0)
    segs = pipeline.load_segments(job["id"]) if job and src else []

    if t is None:  # mặc định: giữa câu thoại đầu tiên, hoặc 30% video
        first = next((x for x in segs if (x.get("text") or "").strip()), None)
        t = (float(first["start"]) + float(first["end"])) / 2 if first else dur * 0.3
    t = max(0.0, min(float(t), max(0.0, dur - 0.05)))

    detected = None
    if o.get("cover_orig_subs") and o.get("cover_mode", "auto") == "auto" and src is not None:
        tb = wd / "textband.json"
        if tb.exists():
            try:
                detected = json.loads(tb.read_text("utf-8"))
            except ValueError:
                detected = None
    cover = render.cover_band(o, detected)

    frame = o.get("frame", "fill_blur")
    W, H = render.output_size(media, frame)
    bottom_px = render.sub_bottom_px(o, cover, media)
    title = ""
    if o.get("title_mode", "off") != "off":
        title = pipeline.overlay_title(job, o) if job and job.get("meta") else ""
        title = title or SAMPLE_TITLE
    sample = [{"id": 0, "start": 0.0, "end": 4.0, "text": _pick_text(segs, t) if o.get("subtitles") else ""}]
    ass = wd / "preview.ass"
    n = subtitles.write_ass(ass, sample, None, W, H, o, total=4.0, bottom_px=bottom_px, title=title)

    with _lock:
        out = wd / "preview.jpg"
        render.preview_frame(src, media, o, wd, "preview.ass" if n else None, cover, out, at=t)
        data = out.read_bytes()

    sx, sy, sw, sh = render.source_rect(media, frame)
    margin_v = H * o.get("sub_margin", 22) / 100
    sub_bottom = bottom_px if bottom_px is not None else H - margin_v
    sub_bottom = min(max(sub_bottom, H * 0.3), H * 0.97) if bottom_px is not None else sub_bottom
    lm, ltop, lbottom = render.logo_margins(W, H)
    tl = subtitles.title_layout(o, H)
    return {
        "image": "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii"),
        "W": W, "H": H, "t": round(t, 2), "duration": round(dur, 2), "has_source": src is not None,
        "src_rect": [sx, sy, sw, sh],
        "cover": cover,
        "cover_auto": bool(detected) and o.get("cover_mode", "auto") == "auto",
        "sub_bottom": sub_bottom, "sub_size": max(20, int(o.get("sub_size", 64) * H / 1920)),
        "sub_on_cover": bottom_px is not None,
        "title_top": tl["top"], "title_size": tl["size"], "title_on": bool(title),
        "logo": {"w": int(W * o.get("logo_size", 16) / 100), "margin": lm, "top": ltop, "bottom": lbottom,
                 "pos": o.get("logo_pos", "top_right")} if o.get("logo") and Path(o["logo"]).exists() else None,
    }
