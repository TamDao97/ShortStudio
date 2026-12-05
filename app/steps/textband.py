"""Tự tìm vị trí phụ đề có sẵn (chữ in trên hình) bằng OCR chạy trên máy (RapidOCR).

Ý tưởng: lấy ~10 khung hình vào lúc có lời thoại, nhận dạng chữ trên từng khung, rồi tìm dải ngang
có chữ xuất hiện ở nhiều khung VÀ nội dung thay đổi giữa các khung (phụ đề). Chữ đứng yên (tiêu đề,
logo) có nội dung giống nhau ở mọi khung nên bị loại.
"""
import logging
import subprocess
import threading

import numpy as np

from .. import ffmpeg

_engine = None
_lock = threading.Lock()
GRAB_W = 720
BINS = 400


def _get_engine():
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr import RapidOCR

            logging.getLogger("RapidOCR").setLevel(logging.WARNING)
            _engine = RapidOCR()
        return _engine


def release():
    """Nhả mô hình OCR khỏi RAM (chỉ dùng vài giây mỗi video)."""
    global _engine
    with _lock:
        _engine = None


def _grab(src, t: float, W: int = GRAB_W):
    out = subprocess.run(
        [ffmpeg.require("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(src), "-frames:v", "1",
         "-vf", f"scale={W}:-2", "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"],
        capture_output=True, creationflags=ffmpeg.NO_WINDOW,
    ).stdout
    if not out or len(out) % (W * 3):
        return None
    return np.frombuffer(out, np.uint8).reshape(len(out) // (W * 3), W, 3)


def sample_times(duration: float, segments: list[dict], n: int = 12) -> list[float]:
    """Ưu tiên lúc đang có lời thoại (phụ đề thường hiện khi có người nói)."""
    mids = [(float(s["start"]) + float(s["end"])) / 2 for s in segments if float(s["end"]) > float(s["start"])]
    if len(mids) >= 4:
        idx = np.linspace(0, len(mids) - 1, min(n, len(mids))).round().astype(int)
        times = [mids[i] for i in sorted(set(idx.tolist()))]
    else:
        times = mids + list(np.linspace(duration * 0.08, duration * 0.92, n - len(mids)))
    return sorted(t for t in times if 0 <= t < duration)


def find(src, duration: float, segments: list[dict], log, cancel=None) -> dict | None:
    """Trả về {"y": tỉ lệ mép trên, "h": tỉ lệ chiều cao, ...} của dải phụ đề gốc, hoặc None nếu không có."""
    eng = _get_engine()
    times = sample_times(duration, segments)
    frames = []  # mỗi khung: danh sách (y0, y1, text)
    for t in times:
        if cancel is not None and cancel.is_set():
            return None
        img = _grab(src, t)
        if img is None:
            continue
        H = img.shape[0]
        r = eng(img)
        boxes = [] if r.boxes is None else np.asarray(r.boxes)
        items = []
        for b, txt, sc in zip(boxes, r.txts or [], r.scores or []):
            y0, y1 = float(b[:, 1].min()) / H, float(b[:, 1].max()) / H
            x0, x1 = float(b[:, 0].min()) / GRAB_W, float(b[:, 0].max()) / GRAB_W
            hh = y1 - y0
            if sc < 0.6 or not txt.strip() or not (0.012 <= hh <= 0.15) or (x1 - x0) < 0.04:
                continue
            items.append((y0, y1, txt.strip(), (x0 + x1) / 2, x0, x1))  # (trên, dưới, chữ, tâm x, trái, phải)
        frames.append(items)
    n = len(frames)
    if n < 3:
        return None

    # Bỏ phiếu theo hàng: mỗi khung đánh dấu các hàng có chữ
    counts = np.zeros(BINS)
    for items in frames:
        mask = np.zeros(BINS, bool)
        for y0, y1, *_ in items:
            mask[int(y0 * BINS): int(np.ceil(y1 * BINS))] = True
        counts += mask
    hits = counts >= max(2, 0.3 * n)
    if not hits.any():
        return None

    # Gom các đoạn liền nhau (cho phép khe nhỏ giữa 2 dòng phụ đề)
    heights = [y1 - y0 for items in frames for y0, y1, *_ in items]
    gap = int(1.5 * float(np.median(heights)) * BINS) if heights else 4
    runs, start, last = [], None, None
    for i in np.flatnonzero(hits):
        if start is None:
            start = last = i
        elif i - last <= gap:
            last = i
        else:
            runs.append((start, last))
            start = last = i
    runs.append((start, last))

    # Chữ trong lời thoại đã nhận dạng: phụ đề thật chứa chính những chữ được nói ra
    spoken = set("".join(str(s.get("src") or s.get("text") or "") for s in segments).lower())
    spoken = {c for c in spoken if c.isalnum() and not c.isdigit()}

    best, best_score = None, 0.0
    for a, b in runs:
        lo, hi = a / BINS, (b + 1) / BINS
        inside = [[it for it in items if lo <= (it[0] + it[1]) / 2 <= hi] for items in frames]
        present = [it for it in inside if it]
        if len(present) < 2:
            continue
        flat = [it for frame_items in present for it in frame_items]
        centered = sum(0.25 <= it[3] <= 0.75 for it in flat) / len(flat)
        if centered < 0.6:  # phụ đề nằm giữa khung theo chiều ngang (loại đồng hồ, tên kênh ở góc…)
            continue
        texts = {" ".join(x[2] for x in sorted(it)) for it in present}
        variety = len(texts) / len(present)  # phụ đề: nội dung đổi liên tục; tiêu đề/logo: không đổi
        if variety < 0.5:
            continue
        match = 1.0
        if spoken:
            chars = [{c for c in t.lower() if c.isalnum() and not c.isdigit()} for t in texts]
            match = float(np.mean([len(c & spoken) / len(c) if c else 0.0 for c in chars]))
        score = len(present) * variety * (0.3 + match)
        if score > best_score:
            best_score = score
            ys0 = [it[0] for it in flat]
            ys1 = [it[1] for it in flat]
            best = (float(np.percentile(ys0, 5)), float(np.percentile(ys1, 95)),
                    min(it[4] for it in flat), max(it[5] for it in flat), len(present), sorted(texts)[:3])
    if not best:
        return None
    y0, y1, x0, x1, found, sample = best
    pad = 0.4 * float(np.median(heights)) + 0.004
    y0, y1 = max(0.0, y0 - pad), min(1.0, y1 + pad)
    # Phụ đề căn giữa → dải mờ đối xứng quanh tâm + lề, để che cả câu dài hơn các khung đã lấy mẫu
    half = max(0.5 - x0, x1 - 0.5) + 0.05
    x0, x1 = max(0.0, 0.5 - half), min(1.0, 0.5 + half)
    log(f"Tìm thấy phụ đề gốc ở {y0 * 100:.0f}–{y1 * 100:.0f}% chiều cao, {x0 * 100:.0f}–{x1 * 100:.0f}% chiều ngang "
        f"({found}/{n} khung hình), ví dụ: {' | '.join(sample)[:80]}")
    return {"y": round(y0, 4), "h": round(y1 - y0, 4), "x": round(x0, 4), "w": round(x1 - x0, 4),
            "found": found, "samples": n}
