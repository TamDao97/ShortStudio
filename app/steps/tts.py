"""Lồng tiếng Việt bằng Edge TTS (miễn phí) và ghép thành một track khớp thời gian."""
import asyncio
import hashlib
import json
import random
import re
import time
import wave
from pathlib import Path

import numpy as np

from .. import ffmpeg
from ..errors import Cancelled, UserError

# Giọng Việt gốc + giọng "đa ngôn ngữ" của Microsoft cũng đọc được tiếng Việt (có thể hơi lơ lớ, nên nghe thử)
VOICES = {
    "vi-VN-HoaiMyNeural": "Hoài My (nữ)",
    "vi-VN-NamMinhNeural": "Nam Minh (nam)",
    "en-US-AvaMultilingualNeural": "Ava (nữ, truyền cảm)",
    "en-US-EmmaMultilingualNeural": "Emma (nữ, vui tươi)",
    "fr-FR-VivienneMultilingualNeural": "Vivienne (nữ, nhẹ nhàng)",
    "pt-BR-ThalitaMultilingualNeural": "Thalita (nữ, thân thiện)",
    "en-US-AndrewMultilingualNeural": "Andrew (nam, ấm áp)",
    "en-US-BrianMultilingualNeural": "Brian (nam, thoải mái)",
    "en-AU-WilliamMultilingualNeural": "William (nam, trầm)",
    "fr-FR-RemyMultilingualNeural": "Rémy (nam, nhanh nhẹn)",
    "it-IT-GiuseppeMultilingualNeural": "Giuseppe (nam, rõ ràng)",
    "ko-KR-HyunsuMultilingualNeural": "Hyunsu (nam, trẻ)",
}
SR = 24000
MAX_TEMPO = 1.45  # tăng tốc tối đa để câu đọc vừa khung thời gian
_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")


def _clean(text: str) -> str:
    text = re.sub(r"[\U0001F000-\U0001FFFF☀-➿]", "", text)  # bỏ emoji
    text = re.sub(r"[\[\]{}<>#*_~|]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _rate_str(rate: int) -> str:
    return f"{int(rate):+d}%"


def _pitch_str(pitch: int) -> str:
    return f"{int(pitch):+d}Hz"


async def _synth(text: str, voice: str, rate: int, out: Path, pitch: int = 0):
    """Tạo giọng đọc + mốc thời gian từng từ (lưu cạnh file mp3, dùng cho phụ đề chạy theo từ)."""
    import edge_tts

    tmp = out.with_suffix(".tmp.mp3")
    comm = edge_tts.Communicate(text, voice, rate=_rate_str(rate), pitch=_pitch_str(pitch), boundary="WordBoundary")
    words = []
    got_audio = False
    with open(tmp, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
                got_audio = True
            elif chunk["type"] == "WordBoundary":
                t0 = chunk["offset"] / 1e7
                words.append([round(t0, 3), round(t0 + chunk["duration"] / 1e7, 3), chunk["text"]])
    if not got_audio:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("không nhận được âm thanh")
    out.with_suffix(".json").write_text(json.dumps(words, ensure_ascii=False), "utf-8")
    tmp.replace(out)


def _load_words(mp3: Path) -> list | None:
    p = mp3.with_suffix(".json")
    try:
        return json.loads(p.read_text("utf-8")) if p.exists() else None
    except (OSError, ValueError):
        return None


async def _try_synth(text, voice, rate, pitch, path, attempts: int, cancel) -> str | None:
    """Thử tạo giọng đọc nhiều lần (dịch vụ Edge TTS hay ngắt kết nối). Trả về lỗi cuối cùng hoặc None."""
    err = None
    for attempt in range(attempts):
        if cancel.is_set():
            return "cancelled"
        try:
            await asyncio.wait_for(_synth(text, voice, rate, path, pitch), timeout=30)
            return None
        except Exception as e:  # mạng chập chờn → chờ lâu dần rồi thử lại
            err = str(e) or type(e).__name__
            await asyncio.sleep(2.0 * (attempt + 1) + random.random())
    return err


async def _synth_many(items, rate, pitch, on_done, cancel, log):
    """items = [(câu, giọng, file)]."""
    sem = asyncio.Semaphore(2)
    failed = []

    async def one(text, voice, path):
        async with sem:
            err = await _try_synth(text, voice, rate, pitch, path, 4, cancel)
            if err:
                failed.append((text, voice, path, err))
            else:
                on_done()

    await asyncio.gather(*(one(t, v, p) for t, v, p in items))
    errors = []
    if failed and not cancel.is_set():
        log(f"Dịch vụ giọng đọc chập chờn — thử lại lần lượt {len(failed)} câu…")
        for text, voice, path, _ in failed:
            await asyncio.sleep(3)
            err = await _try_synth(text, voice, rate, pitch, path, 4, cancel)
            if err:
                errors.append(err)
            else:
                on_done()
    return errors


def synth_preview(text: str, voice: str, rate: int, out: Path, pitch: int = 0):
    for attempt in range(3):
        try:
            asyncio.run(_synth(_clean(text), voice, rate, out, pitch))
            return
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))


def build_voice_track(segs: list[dict], *, voice: str, rate: int, total: float, wd: Path,
                      on_progress, cancel, log, pitch: int = 0) -> tuple[Path, list, list]:
    """Trả về (file giọng đọc, vị trí [đầu, cuối] từng câu, mốc từng từ của từng câu).
    Câu nào có "voice" riêng (chọn ở tab Phụ đề) thì đọc bằng giọng đó, còn lại dùng giọng chính."""
    cache = wd / "tts"
    cache.mkdir(exist_ok=True)
    jobs, files = [], []
    skipped_cjk = 0
    for s in segs:
        text = _clean(s.get("text", ""))
        if text and _CJK.search(text):
            skipped_cjk += 1
            text = ""
        if not text:
            files.append(None)
            continue
        v = s.get("voice") if s.get("voice") in VOICES else voice
        key = f"{v}|{rate}|{text}" if not pitch else f"{v}|{rate}|{pitch}|{text}"
        h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
        p = cache / f"{h}.mp3"
        files.append(p)
        # giọng đọc tạo từ bản cũ chưa có mốc từng từ (.json) → tạo lại để chữ chạy khớp giọng
        if not p.exists() or not p.with_suffix(".json").exists():
            jobs.append((text, v, p))

    if skipped_cjk:
        log(f"Bỏ qua lồng tiếng {skipped_cjk} câu vì vẫn còn chữ Trung/Nhật/Hàn (chưa được dịch)")
    if not any(files):
        raise UserError("Không có câu tiếng Việt nào để lồng tiếng. Hãy chọn cách dịch sang tiếng Việt, "
                        "hoặc tắt \"Lồng tiếng\".")
    if jobs:
        used = sorted({VOICES.get(v, v) for _, v, _ in jobs})
        log(f"Đang tạo giọng đọc cho {len(jobs)} câu ({', '.join(used)})…")
        done = [0]

        def tick():
            done[0] += 1
            on_progress(0.8 * done[0] / len(jobs))

        t0 = time.time()
        errors = asyncio.run(_synth_many(jobs, rate, pitch, tick, cancel, log))
        log(f"Tạo giọng đọc mất {time.time() - t0:.0f}s")
        if cancel.is_set():
            raise Cancelled()
        if errors:
            # Không xuất video thiếu tiếng: báo lỗi để bấm Thử lại (các câu đã tạo được giữ trong bộ nhớ đệm)
            raise UserError(f"Dịch vụ giọng đọc đang chập chờn, còn {len(errors)} câu chưa tạo được giọng. "
                            f"Đợi 1–2 phút rồi bấm Thử lại (các câu đã xong không phải làm lại). Chi tiết: {errors[0][:120]}")

    buf = np.zeros(int((total + 1.0) * SR), dtype=np.float32)
    placements: list = []
    word_times: list = []
    cursor = 0.0
    sped = 0
    for i, (s, p) in enumerate(zip(segs, files)):
        if cancel.is_set():
            raise Cancelled()
        if p is None or not p.exists():
            placements.append(None)
            word_times.append(None)
            continue
        audio = ffmpeg.decode_pcm(p, SR)
        dur = len(audio) / SR
        raw_dur = dur
        start = max(float(s["start"]), cursor)
        if s.get("narr"):
            # lời thoại tự viết: đọc nối tiếp nhau với nhịp tự nhiên, chỉ tăng tốc khi vượt quá độ dài video
            nxt = total
            start = max(float(s["start"]), cursor + (0.25 if i else 0.0))
        else:
            nxt = next((float(x["start"]) for x in segs[i + 1:] if (x.get("text") or "").strip()), total)
        avail = max(nxt - start, 0.4)
        if dur > avail:
            tempo = min(dur / avail, MAX_TEMPO)
            audio = ffmpeg.decode_pcm(p, SR, tempo=tempo)
            dur = len(audio) / SR
            sped += 1
        a = int(start * SR)
        b = a + len(audio)
        if b > len(buf):
            buf = np.concatenate([buf, np.zeros(b - len(buf), dtype=np.float32)])
        buf[a:b] += audio
        placements.append([round(start, 3), round(start + dur, 3)])
        bounds = _load_words(p)
        k = dur / raw_dur if raw_dur else 1.0  # câu bị tăng tốc → mốc từ co lại theo
        word_times.append([[start + a * k, start + b * k, w] for a, b, w in bounds] if bounds else None)
        cursor = start + dur + 0.08
        on_progress(0.8 + 0.2 * (i + 1) / len(segs))
    if sped:
        log(f"Đã tăng tốc nhẹ {sped} câu để giọng đọc khớp thời gian")

    buf = buf[: int(total * SR)]
    pcm = (np.clip(buf, -1.0, 1.0) * 32767).astype(np.int16)
    out = wd / "voice.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return out, placements, word_times
