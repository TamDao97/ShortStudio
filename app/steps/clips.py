"""Chia video dài thành nhiều video ngắn: AI chọn đoạn hay, hoặc chia đều theo độ dài mong muốn.

Mọi đoạn đều được căn theo ranh giới câu thoại để không cắt ngang câu.
"""
from ..errors import UserError
from . import ollama, translate

CLIPS_SYSTEM = """You are a short-form video editor. You receive the timestamped lines of a long video
(original language plus Vietnamese translation). Pick the best moments to publish as standalone Vietnamese
TikTok / Facebook Reels clips.
Rules for every clip:
- It is a contiguous range of lines, given by the first and last line id.
- It must make sense on its own: starts with a hook (a surprising statement, question, conflict or the
  beginning of a story) and ends at a natural conclusion or punchline, never mid-sentence or mid-story.
- Its duration (end time of the last line minus start time of the first line) must be within the allowed range.
- Clips must not overlap. Order them from best to worst.
For each clip write in Vietnamese:
- title: a short on-screen hook text, at most 45 characters, no emoji, no hashtags.
- reason: one short sentence explaining why this moment works."""

_SCHEMA = {
    "type": "object",
    "properties": {
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start_id": {"type": "integer"},
                    "end_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["start_id", "end_id", "title", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["clips"],
    "additionalProperties": False,
}


def _bounds(segs: list[dict], i: int, j: int, duration: float) -> tuple[float, float]:
    """Thời điểm đầu/cuối của đoạn từ câu i tới câu j, nới ra một chút nhưng không lấn sang câu bên cạnh."""
    prev_end = float(segs[i - 1]["end"]) if i > 0 else 0.0
    next_start = float(segs[j + 1]["start"]) if j + 1 < len(segs) else duration
    a = max(prev_end, float(segs[i]["start"]) - 0.35, 0.0)
    b = min(next_start, float(segs[j]["end"]) + 0.6, duration)
    return round(a, 2), round(b, 2)


def split_even(segs: list[dict], duration: float, target: float) -> list[dict]:
    """Chia đều thành các đoạn dài khoảng `target` giây, ngắt ở khoảng lặng giữa các câu."""
    target = max(10.0, float(target))
    if duration <= target * 1.3:
        return [{"start": 0.0, "end": round(duration, 2), "title": "", "reason": "Cả video"}]
    if not segs:  # không có lời thoại: chia đều theo thời gian
        n = max(1, round(duration / target))
        step = duration / n
        return [{"start": round(k * step, 2), "end": round(min(duration, (k + 1) * step), 2), "title": "",
                 "reason": ""} for k in range(n)]
    clips = []
    i = 0
    while i < len(segs):
        start = float(segs[i]["start"])
        j = i
        while j + 1 < len(segs) and float(segs[j + 1]["end"]) - start <= target * 1.15:
            j += 1
        # tránh để lại đoạn cuối quá ngắn: gộp vào đoạn này
        rest = float(segs[-1]["end"]) - float(segs[j]["end"])
        if 0 < rest < target * 0.4:
            j = len(segs) - 1
        a, b = _bounds(segs, i, j, duration)
        if i == 0:
            a = 0.0
        if j == len(segs) - 1:
            b = round(duration, 2)
        if clips and a < clips[-1]["end"]:
            a = clips[-1]["end"]  # các đoạn nối tiếp nhau, không chồng lên nhau
        clips.append({"start": a, "end": b, "title": "", "reason": ""})
        i = j + 1
    return clips


def suggest(segs: list[dict], duration: float, *, provider: str, s: dict, target: float, count: int,
            title: str, log) -> list[dict]:
    """AI chọn các đoạn hay. Trả về [{start, end, title, reason}] đã sắp xếp theo thời gian."""
    if not segs:
        raise UserError("Video không có lời thoại nên AI không chọn được đoạn hay. Hãy dùng \"Chia đều\".")
    lo, hi = max(8.0, target * 0.5), target * 1.6
    # dạng gọn "id | đầu-cuối | câu" để vừa ngữ cảnh 8K của AI chạy trên máy (video ~10 phút)
    rows = "\n".join(f"{i} | {float(x['start']):.1f}-{float(x['end']):.1f} | "
                     f"{(x.get('text') or x.get('src') or '').strip()[:140]}" for i, x in enumerate(segs))
    user = (f"Original title: {title or '(none)'}\nVideo duration: {duration:.0f}s\n"
            f"Allowed clip duration: {lo:.0f}s to {hi:.0f}s (ideal about {target:.0f}s)\n"
            f"Return at most {count} clips.\n\nLines (id | start-end seconds | text):\n{rows[:18000]}")
    if provider == "claude":
        data = translate._claude_json(s.get("anthropic_api_key", ""), s["claude_model"], CLIPS_SYSTEM, user,
                                      _SCHEMA, effort="medium")
    elif provider == "ollama":
        url, model = s.get("ollama_url") or ollama.DEFAULT_URL, s.get("ollama_model") or "qwen3:8b"
        ollama.ensure_model(url, model, log=log)
        data = ollama.chat_json(url, model, CLIPS_SYSTEM, user, _SCHEMA)
    else:
        raise UserError("Gợi ý đoạn hay cần AI (Ollama miễn phí hoặc Claude). Hãy dùng \"Chia đều\", "
                        "hoặc chọn cách dịch là AI miễn phí / Claude.")

    out, used = [], []
    for c in data.get("clips") or []:
        try:
            i, j = int(c["start_id"]), int(c["end_id"])
        except (KeyError, TypeError, ValueError):
            continue
        if i > j:
            i, j = j, i
        if i < 0 or j >= len(segs):
            continue
        a, b = _bounds(segs, i, j, duration)
        if not (lo * 0.7 <= b - a <= hi * 1.3):
            continue
        if any(a < ub and b > ua for ua, ub in used):
            continue
        used.append((a, b))
        out.append({"start": a, "end": b, "title": translate._CJK.sub("", (c.get("title") or "")).strip()[:60],
                    "reason": (c.get("reason") or "").strip()[:200]})
        if len(out) >= count:
            break
    if not out:
        raise UserError("AI chưa chọn được đoạn nào phù hợp. Thử đổi độ dài mỗi đoạn, hoặc dùng \"Chia đều\".")
    return sorted(out, key=lambda x: x["start"])
