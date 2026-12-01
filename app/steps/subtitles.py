"""Tạo phụ đề .ass: phụ đề Việt (tĩnh / tô sáng từng từ / bật từng cụm), tiêu đề hook và thẻ "Xem tiếp phần sau"."""
import re
from pathlib import Path

# Màu ASS dạng &HAABBGGRR (AA = độ trong suốt)
STYLES = {
    "white_outline": dict(primary="&H00FFFFFF", outline="&H00000000", back="&H90000000", border=1, ow=0.075, sh=0.03),
    "yellow_outline": dict(primary="&H0000F0FF", outline="&H00000000", back="&H90000000", border=1, ow=0.075, sh=0.03),
    "box": dict(primary="&H00FFFFFF", outline="&H60000000", back="&H00000000", border=3, ow=0.2, sh=0.0),
    "yellow_box": dict(primary="&H00101010", outline="&H0000E1FF", back="&H00000000", border=3, ow=0.2, sh=0.0),
}
# Màu tô sáng từ đang đọc
HIGHLIGHT = {
    "yellow": "&H0000F0FF",
    "green": "&H0050FF50",
    "cyan": "&H00FFE500",
    "pink": "&H00C84FFF",
}
_EMOJI = re.compile("[\U0001F000-\U0001FFFF☀-➿️‍]")
POP_IN = r"{\fscx82\fscy82\t(0,110,\fscx106\fscy106)\t(110,180,\fscx100\fscy100)}"
END_CARD_SECONDS = 3.0


def _t(t: float) -> str:
    cs = int(round(max(0.0, t) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _esc(text: str) -> str:
    text = _EMOJI.sub("", text or "")
    text = text.replace("\\", "/").replace("{", "(").replace("}", ")")
    return re.sub(r"\s+", " ", text).strip()


def _norm(word: str) -> str:
    return "".join(c for c in word.lower() if c.isalnum())


def _chunk_words(words: list[str], max_chars: int, max_words: int = 0) -> list[list[int]]:
    """Chia câu thành các cụm (chỉ số từ) vừa khung phụ đề; ưu tiên ngắt sau dấu câu."""
    out, cur, cur_len = [], [], 0
    for i, w in enumerate(words):
        add = len(w) + (1 if cur else 0)
        if cur and (cur_len + add > max_chars or (max_words and len(cur) >= max_words)):
            out.append(cur)
            cur, cur_len, add = [], 0, len(w)
        cur.append(i)
        cur_len += add
        if re.search(r"[,.!?;:…，。！？]$", w) and cur_len >= max_chars * 0.55:
            out.append(cur)
            cur, cur_len = [], 0
    if cur:
        out.append(cur)
    # gộp cụm cuối quá ngắn vào cụm trước
    if len(out) > 1:
        last_len = sum(len(words[i]) + 1 for i in out[-1])
        prev_len = sum(len(words[i]) + 1 for i in out[-2])
        if last_len < max_chars * 0.25 and prev_len + last_len <= max_chars * 1.15 and \
                (not max_words or len(out[-2]) + len(out[-1]) <= max_words + 1):
            out[-2] += out.pop()
    return out


def word_starts(words: list[str], a: float, b: float, bounds: list | None) -> list[float]:
    """Thời điểm bắt đầu của từng từ. bounds = mốc từng từ của giọng đọc AI [[t0, t1, chữ], ...] nếu có;
    từ không khớp được thì chia theo độ dài chữ."""
    n = len(words)
    known: list = [None] * n
    if bounds:
        j = 0
        for i, w in enumerate(words):
            nw = _norm(w)
            if not nw:
                continue
            for k in range(j, min(j + 4, len(bounds))):
                if _norm(str(bounds[k][2])) == nw:
                    known[i] = max(a, min(b, float(bounds[k][0])))
                    j = k + 1
                    break
    known[0] = a
    weights = [len(_norm(w)) + 2 for w in words]
    anchors = [(i, known[i]) for i in range(n) if known[i] is not None] + [(n, b)]
    out = [a] * n
    for (i0, t0), (i1, t1) in zip(anchors, anchors[1:]):
        t1 = max(t1, t0)
        tot = sum(weights[i0:i1]) or 1
        acc = 0
        for i in range(i0, i1):
            out[i] = t0 + (t1 - t0) * acc / tot
            acc += weights[i]
    for i in range(1, n):
        out[i] = max(out[i], out[i - 1])
    return out


def _style_line(name, font, size, st, align, ml, mr, mv):
    outline = max(1.0, size * st["ow"])
    shadow = size * st["sh"]
    return (f"Style: {name},{font},{size},{st['primary']},&H000000FF,{st['outline']},{st['back']},-1,0,0,0,100,100,0,0,"
            f"{st['border']},{outline:.1f},{shadow:.1f},{align},{ml},{mr},{mv},1")


def title_layout(o: dict, H: int) -> dict:
    size = max(24, int(o.get("title_size", 76) * H / 1920))
    return {"size": size, "top": int(H * o.get("title_y", 9) / 100)}


def write_ass(path: Path, segs: list[dict], placements: list | None, W: int, H: int, o: dict, total: float,
              bottom_px: float | None = None, words: list | None = None, title: str | None = None,
              next_part: int | None = None) -> int:
    """Ghi file .ass; trả về số dòng sự kiện. words[i] = mốc từng từ của giọng đọc câu i (hoặc None)."""
    st = STYLES.get(o.get("sub_style"), STYLES["white_outline"])
    anim = o.get("sub_anim", "none")
    base_size = max(20, int(o.get("sub_size", 64) * H / 1920))
    size = int(base_size * 1.15) if anim == "pop" else base_size
    margin_v = int(H * o.get("sub_margin", 22) / 100)
    if bottom_px is not None:
        # đặt mép dưới phụ đề Việt trùng mép dưới dải phụ đề gốc đã làm mờ
        margin_v = int(min(max(H - bottom_px, H * 0.03), H * 0.7))
    margin_lr = int(W * 0.08)
    font = (o.get("sub_font") or "Arial").replace(",", " ")
    # ước lượng số ký tự / dòng để chia đoạn tối đa 2 dòng
    per_line = max(12, int((W - 2 * margin_lr) / (size * 0.52)))
    if anim == "pop":
        max_chars, max_words = min(per_line, 18), 4
    else:
        max_chars, max_words = per_line * 2, 0
    hl = HIGHLIGHT.get(o.get("sub_highlight"), HIGHLIGHT["yellow"])
    if hl == st["primary"]:
        hl = HIGHLIGHT["green"] if hl != HIGHLIGHT["green"] else HIGHLIGHT["yellow"]
    primary = st["primary"]

    lines: list[str] = []

    def emit(a, b, text, style="Default", layer=0):
        if b - a >= 0.01:
            lines.append(f"Dialogue: {layer},{_t(a)},{_t(b)},{style},,0,0,0,,{text}")

    # ---------- Phụ đề ----------
    timed = []
    for i, s in enumerate(segs):
        text = _esc(s.get("text", ""))
        if not text:
            continue
        if placements and i < len(placements) and placements[i]:
            a, b = placements[i]
        else:
            a, b = float(s["start"]), float(s["end"])
        bounds = words[i] if words and i < len(words) else None
        timed.append([a, max(b, a + 0.8), text, bounds])
    # không cho phụ đề chồng lên nhau
    for j in range(len(timed) - 1):
        timed[j][1] = min(timed[j][1], timed[j + 1][0] - 0.02)
    for a, b, text, bounds in timed:
        b = min(max(b, a + 0.3), total)
        ws = text.split(" ")
        starts = word_starts(ws, a, b, bounds)
        groups = _chunk_words(ws, max_chars, max_words)
        for gi, g in enumerate(groups):
            c0 = a if gi == 0 else starts[g[0]]
            c1 = starts[groups[gi + 1][0]] if gi + 1 < len(groups) else b
            if anim not in ("karaoke", "pop"):
                emit(c0, c1, " ".join(ws[k] for k in g))
                continue
            for wi, idx in enumerate(g):
                w0 = c0 if wi == 0 else starts[idx]
                w1 = starts[g[wi + 1]] if wi + 1 < len(g) else c1
                body = " ".join(f"{{\\c{hl}&}}{ws[k]}{{\\c{primary}&}}" if k == idx else ws[k] for k in g)
                emit(w0, w1, (POP_IN if anim == "pop" and wi == 0 else "") + body)

    # ---------- Tiêu đề hook / tiêu đề cố định ----------
    mode = o.get("title_mode", "off")
    title = _esc(title or "")
    tl = title_layout(o, H)
    end_card = bool(next_part) and total > END_CARD_SECONDS + 2
    if title and mode in ("hook", "fixed"):
        if mode == "hook":
            t1 = min(total, max(1.5, float(o.get("title_seconds", 3))))
            fx = r"{\fad(120,250)}" + POP_IN
        else:
            t1 = total - END_CARD_SECONDS if end_card else total
            fx = POP_IN
        emit(0, t1, fx + title, "Title", 1)
    if end_card:
        emit(total - END_CARD_SECONDS, total, POP_IN + f"Xem tiếp Phần {next_part} ►", "Title", 1)

    tst = STYLES.get(o.get("title_style"), STYLES["yellow_box"])
    mlr_t = int(W * 0.06)
    content = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{_style_line("Default", font, size, st, 2, margin_lr, margin_lr, margin_v)}
{_style_line("Title", font, tl["size"], tst, 8, mlr_t, mlr_t, tl["top"])}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(lines) + "\n"
    path.write_text(content, encoding="utf-8-sig")
    return len(lines)
