"""AI xem video rồi gợi ý ý tưởng nội dung (lời bình, hook, tiêu đề, caption, hashtag, nhạc) đúng chủ đề kênh.

- Có key Claude: Claude xem thẳng các khung hình và viết ý tưởng (nhanh, hiểu cảnh tốt).
- Không có: mô hình xem hình miễn phí trên máy (Ollama, mặc định moondream) mô tả từng khung hình,
  rồi AI viết chữ (Qwen3; máy ít RAM dùng bản 4B) viết ý tưởng từ mô tả đó. Mỗi lúc chỉ nạp 1 mô hình.
"""
import base64
import random
import subprocess
import time
from pathlib import Path

from .. import ffmpeg
from .. import settings as settings_mod
from ..errors import UserError, run_cancellable
from . import ollama, translate

SYLLABLES_PER_SEC = 3.0  # tốc độ giọng AI tiếng Việt ở tốc độ +0% (đo thực tế)

IDEAS_SYSTEM = """You are a creative scriptwriter for a Vietnamese short-video channel (TikTok, Facebook Reels,
YouTube Shorts). You get what a video shows (and its speech, if any) plus the channel profile. Propose exactly 3
clearly DIFFERENT ideas (different storytelling angles) that turn this video into a post that fits the channel.
For each idea write in Vietnamese:
- angle: short name of the storytelling angle (max 8 words).
- hook: very short on-screen hook text for the first seconds, max 45 characters, no emoji, no hashtags.
- script: voice-over narration read by a Vietnamese AI voice while the video plays. Natural spoken Vietnamese in
  the channel's tone and way of addressing viewers. Follow what is actually visible, in the same order. Short
  sentences, each ending with punctuation. Never exceed the word budget. Do not say "trong video này" or describe
  the camera. End with the channel's call to action if one is given.
- title: post title, max 80 characters.
- caption: 1-2 engaging sentences for the post description (at most 2 emoji).
- hashtags: 4-7 relevant hashtags, no spaces.
- music_mood: the background music mood that fits best (one of the allowed values).
Also write "seen": one or two Vietnamese sentences saying what the video shows, so the user can check that you
understood it. Never invent facts that contradict the video. Keep it family-friendly."""


def _ideas_schema() -> dict:
    moods = list(settings_mod.MUSIC_MOODS)
    item = {
        "type": "object",
        "properties": {
            "angle": {"type": "string"}, "hook": {"type": "string"}, "script": {"type": "string"},
            "title": {"type": "string"}, "caption": {"type": "string"},
            "hashtags": {"type": "array", "items": {"type": "string"}},
            "music_mood": {"type": "string", "enum": moods},
        },
        "required": ["angle", "hook", "script", "title", "caption", "hashtags", "music_mood"],
        "additionalProperties": False,
    }
    return {"type": "object", "properties": {"seen": {"type": "string"}, "ideas": {"type": "array", "items": item}},
            "required": ["seen", "ideas"], "additionalProperties": False}


def word_budget(duration: float, rate: int) -> int:
    """Số chữ (âm tiết) lời bình đọc vừa độ dài video, chừa khoảng nghỉ."""
    return max(8, int((duration - 1.2) * SYLLABLES_PER_SEC * (1 + rate / 100) * 0.85))


def sample_frames(src: Path, duration: float, n: int, width: int) -> list[tuple[float, bytes]]:
    """Lấy n khung hình rải đều (bỏ 4% đầu/cuối), JPEG rộng `width` px."""
    times = [duration / 2] if duration < 2 or n == 1 else [duration * (0.04 + 0.92 * k / (n - 1)) for k in range(n)]
    out = []
    for t in times:
        r = subprocess.run(
            [ffmpeg.require("ffmpeg"), "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{t:.2f}", "-i", str(src),
             "-frames:v", "1", "-vf", f"scale={width}:-2", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "4",
             "pipe:1"], capture_output=True, creationflags=ffmpeg.NO_WINDOW, timeout=60)
        if r.returncode == 0 and r.stdout:
            out.append((round(t, 1), r.stdout))
    if not out:
        raise UserError("Không lấy được khung hình từ video để AI xem.")
    return out


def _context(o: dict, s: dict, duration: float, segs: list[dict], title: str) -> tuple[str, int]:
    ch = settings_mod.channel(s, o.get("channel"))
    budget = word_budget(duration, int(o.get("voice_rate", 10)))
    speech = "\n".join(x.get("text") or "" for x in segs if not x.get("narr") and (x.get("text") or "").strip())
    moods = ", ".join(f"{k} ({v})" for k, v in settings_mod.MUSIC_MOODS.items())
    text = (f"Channel profile:\n{settings_mod.channel_brief(ch) or '- (no channel profile: general entertainment)'}\n\n"
            f"Video duration: {duration:.0f} seconds. Word budget for each script: at most {budget} Vietnamese words.\n"
            f"Original video title: {title or '(none)'}\n"
            f"Speech in the video (Vietnamese): {speech[:3000] if speech else '(none - the video has no speech)'}\n"
            f"Allowed music_mood values: {moods}")
    return text, budget


FRAME_PROMPT = ("Describe this video frame in one or two short, factual sentences: the main subject, objects, "
                "people, action and setting. Mention readable text if any. Do not guess.")


def _describe_local(frames, s: dict, log, cancel) -> str:
    """Mô hình xem hình miễn phí mô tả lần lượt từng khung (mỗi lần 1 hình → nhẹ RAM, hợp mọi mô hình)."""
    url = s.get("ollama_url") or ollama.DEFAULT_URL
    model = s.get("vision_model") or "moondream"
    ollama.ensure_model(url, model, log=log, cancel=cancel)
    ollama.unload_others(url, model)  # máy ít RAM: nhả AI dịch trước khi nạp AI xem hình
    log(f"AI miễn phí ({model}) đang xem {len(frames)} khung hình…")
    rows = []
    for t, b in frames:
        txt = ollama.chat_text(url, model, FRAME_PROMPT, images=[base64.b64encode(b).decode("ascii")], cancel=cancel)
        rows.append(f"- {t:.0f}s: {' '.join(txt.split())[:400]}")
    return "\n".join(rows)


def writer_model(s: dict) -> str:
    """AI viết ý tưởng: máy dưới 12 GB RAM dùng Qwen3 4B (vừa RAM, nhanh); còn lại theo mô hình đã chọn."""
    chosen = s.get("ollama_model") or "qwen3:8b"
    ram = ollama.total_ram_gb()
    return "qwen3:4b" if 0 < ram < 12 and chosen in ("qwen3:8b", "qwen3:14b") else chosen


def _clean(data: dict, ch: dict | None, budget: int) -> dict:
    tags_extra = translate._clean_tags(((ch or {}).get("hashtags") or "").split())
    out = []
    for it in data.get("ideas") or []:
        script = " ".join((it.get("script") or "").split())
        if not script:
            continue
        tags = [t for t in translate._clean_tags(it.get("hashtags")) if not translate._CJK.search(t)]
        for t in tags_extra:
            if t.lower() not in (x.lower() for x in tags):
                tags.append(t)
        hook = translate._CJK.sub("", (it.get("hook") or "").strip())[:60]
        mood = it.get("music_mood") if it.get("music_mood") in settings_mod.MUSIC_MOODS else "thu_gian"
        out.append({"angle": (it.get("angle") or "").strip()[:80], "hook": hook, "script": script,
                    "words": len(script.split()), "title": (it.get("title") or "").strip()[:100],
                    "caption": (it.get("caption") or "").strip(), "hashtags": tags[:10], "music_mood": mood})
    if not out:
        raise UserError("AI chưa viết được ý tưởng nào. Bấm \"Gợi ý lại\" để thử lần nữa.")
    return {"seen": (data.get("seen") or "").strip(), "ideas": out[:3], "budget": budget}


def generate(*, src: Path, media: dict, o: dict, s: dict, segs: list[dict], title: str, log, cancel=None) -> dict:
    """Trả về {"seen", "ideas": [...3 phương án], "budget", "engine", "created"}."""
    duration = float(media["duration"])
    ctx, budget = _context(o, s, duration, segs, title)
    ch = settings_mod.channel(s, o.get("channel"))
    schema = _ideas_schema()
    t0 = time.time()
    if translate.claude_available(s.get("anthropic_api_key", "")):
        frames = sample_frames(src, duration, 8, 512)
        log(f"Claude đang xem {len(frames)} khung hình và nghĩ ý tưởng…")
        content: list = [{"type": "text", "text": ctx + "\n\nFrames sampled from the video, in order:"}]
        for t, b in frames:
            content.append({"type": "text", "text": f"Frame at {t:.0f}s:"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                        "data": base64.b64encode(b).decode("ascii")}})
        data = run_cancellable(lambda: translate._claude_json(s.get("anthropic_api_key", ""), s["claude_model"],
                                                              IDEAS_SYSTEM, content, schema, effort="medium"), cancel)
        engine = "Claude"
    else:
        if not ollama.installed(s.get("ollama_url") or ollama.DEFAULT_URL):
            raise UserError("Gợi ý ý tưởng cần AI: cài Ollama (chạy CaiDat.bat) hoặc nhập API key Claude trong ⚙ Cài đặt.")
        frames = sample_frames(src, duration, 6, 448)
        seen = "What the video shows, frame by frame (from an image model):\n" + _describe_local(frames, s, log, cancel)
        url, model = s.get("ollama_url") or ollama.DEFAULT_URL, writer_model(s)
        ollama.ensure_model(url, model, log=log, cancel=cancel)
        ollama.unload_others(url, model)
        log(f"AI miễn phí ({model}) đang viết 3 phương án…")
        data = ollama.chat_json(url, model, IDEAS_SYSTEM, ctx + "\n\n" + seen, schema, cancel=cancel,
                                temperature=0.7)
        engine = "AI miễn phí"
    res = _clean(data, ch, budget)
    res.update(engine=engine, created=time.time())
    log(f"{engine} đã gợi ý {len(res['ideas'])} phương án sau {time.time() - t0:.0f}s")
    return res


def pick_music(s: dict, mood: str, avoid: str = "") -> dict | None:
    """Chọn ngẫu nhiên một bài trong thư viện nhạc có đúng nhãn cảm xúc (tránh lặp bài vừa dùng nếu được)."""
    tracks = [t for t in s.get("music_library") or [] if t.get("mood") == mood and Path(t.get("path", "")).exists()]
    if len(tracks) > 1 and avoid:
        tracks = [t for t in tracks if t.get("path") != avoid] or tracks
    return random.choice(tracks) if tracks else None
