"""Tạo phụ đề .ass có kiểu chữ đẹp, tự ngắt câu dài thành nhiều đoạn."""
import re
from pathlib import Path

# Màu ASS dạng &HAABBGGRR (AA = độ trong suốt)
STYLES = {
    "white_outline": dict(primary="&H00FFFFFF", outline="&H00000000", back="&H90000000", border=1, ow=0.075, sh=0.03),
    "yellow_outline": dict(primary="&H0000F0FF", outline="&H00000000", back="&H90000000", border=1, ow=0.075, sh=0.03),
    "box": dict(primary="&H00FFFFFF", outline="&H60000000", back="&H00000000", border=3, ow=0.2, sh=0.0),
    "yellow_box": dict(primary="&H00101010", outline="&H0000E1FF", back="&H00000000", border=3, ow=0.2, sh=0.0),
}


def _t(t: float) -> str:
    cs = int(round(max(0.0, t) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _esc(text: str) -> str:
    text = text.replace("\\", "/").replace("{", "(").replace("}", ")")
    return re.sub(r"\s+", " ", text).strip()


def _chunks(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    words = text.split(" ")
    out, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if len(cand) > max_chars and cur:
            out.append(cur)
            cur = w
        else:
            cur = cand
            if re.search(r"[,.!?;:…，。！？]$", w) and len(cur) >= max_chars * 0.55:
                out.append(cur)
                cur = ""
    if cur:
        out.append(cur)
    # gộp đoạn cuối quá ngắn vào đoạn trước
    if len(out) > 1 and len(out[-1]) < max_chars * 0.25:
        last = out.pop()
        out[-1] = f"{out[-1]} {last}"
    return out


def write_ass(path: Path, segs: list[dict], placements: list | None, W: int, H: int, o: dict, total: float,
              bottom_px: float | None = None):
    st = STYLES.get(o.get("sub_style"), STYLES["white_outline"])
    size = max(20, int(o.get("sub_size", 64) * H / 1920))
    margin_v = int(H * o.get("sub_margin", 22) / 100)
    if bottom_px is not None:
        # đặt mép dưới phụ đề Việt trùng mép dưới dải phụ đề gốc đã làm mờ
        margin_v = int(min(max(H - bottom_px, H * 0.03), H * 0.7))
    margin_lr = int(W * 0.08)
    font = (o.get("sub_font") or "Arial").replace(",", " ")
    outline = max(1.0, size * st["ow"])
    shadow = size * st["sh"]
    # ước lượng số ký tự / dòng để chia đoạn tối đa 2 dòng
    per_line = max(12, int((W - 2 * margin_lr) / (size * 0.52)))
    max_chars = per_line * 2

    timed = []
    for i, s in enumerate(segs):
        text = _esc(s.get("text", ""))
        if not text:
            continue
        if placements and i < len(placements) and placements[i]:
            a, b = placements[i]
        else:
            a, b = float(s["start"]), float(s["end"])
        timed.append([a, max(b, a + 0.8), text])
    # không cho phụ đề chồng lên nhau
    for j in range(len(timed) - 1):
        timed[j][1] = min(timed[j][1], timed[j + 1][0] - 0.02)
    lines = []
    for a, b, text in timed:
        b = min(max(b, a + 0.3), total)
        parts = _chunks(text, max_chars)
        n_chars = sum(len(p) for p in parts) or 1
        t = a
        for p in parts:
            d = (b - a) * len(p) / n_chars
            lines.append(f"Dialogue: 0,{_t(t)},{_t(t + d)},Default,,0,0,0,,{p}")
            t += d

    content = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},{st['primary']},&H000000FF,{st['outline']},{st['back']},-1,0,0,0,100,100,0,0,{st['border']},{outline:.1f},{shadow:.1f},2,{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(lines) + "\n"
    path.write_text(content, encoding="utf-8-sig")
    return len(lines)
