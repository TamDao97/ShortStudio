"""Nhận dạng giọng nói bằng faster-whisper (chạy trên CPU)."""
import os
import re
import threading

from ..errors import Cancelled
from ..paths import MODELS

_model = None
_model_name = None
_lock = threading.Lock()

# Câu "ảo giác" quen thuộc của Whisper khi gặp nhạc/không có lời
_HALLUCINATION = re.compile(
    r"(字幕|订阅|訂閱|点赞|點贊|点点栏目|打赏|明镜|Amara\.org|索兰娅|中文字幕|"
    r"subtitles by|thanks for watching|thank you for watching|please subscribe|ghiền mì gõ)",
    re.IGNORECASE,
)

PROMPTS = {
    "zh": "以下是普通话的句子，使用简体中文和标点符号。",
    "vi": "Sau đây là lời thoại tiếng Việt có dấu câu.",
}


def _threads(n: int) -> int:
    if n and n > 0:
        return n
    return max(4, (os.cpu_count() or 8) // 2)


def get_model(name: str, threads: int, log):
    global _model, _model_name
    with _lock:
        if _model is None or _model_name != name:
            from faster_whisper import WhisperModel

            log(f"Đang nạp mô hình nhận dạng giọng nói '{name}' (lần đầu sẽ tự tải về, có thể mất vài phút)…")
            _model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=_threads(threads),
                                  download_root=str(MODELS))
            _model_name = name
        return _model


def release():
    """Nhả mô hình nhận dạng giọng nói khỏi RAM (máy ít RAM cần chỗ cho AI dịch / xem hình)."""
    global _model, _model_name
    with _lock:
        _model, _model_name = None, None


def run(wav_path, *, lang: str | None, model_name: str, threads: int, on_progress, cancel, log) -> dict:
    from .. import ffmpeg

    model = get_model(model_name, threads, log)
    # Tự giải mã bằng FFmpeg (16 kHz mono) thay vì để faster-whisper dùng PyAV
    audio = ffmpeg.decode_pcm(wav_path, 16000)
    segments, info = model.transcribe(
        audio,
        language=lang,
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
        condition_on_previous_text=False,
        initial_prompt=PROMPTS.get(lang or ""),
    )
    log(f"Ngôn ngữ nhận dạng: {info.language} (độ tin cậy {info.language_probability:.0%})")
    total = info.duration or 1.0
    out = []
    for seg in segments:
        if cancel.is_set():
            raise Cancelled()
        on_progress(min(0.999, seg.end / total))
        text = (seg.text or "").strip()
        if not text:
            continue
        if _HALLUCINATION.search(text) or (seg.no_speech_prob > 0.7 and seg.avg_logprob < -0.8):
            log(f"Bỏ câu nghi là nhiễu: {text[:60]}")
            continue
        out.append({"id": len(out), "start": round(seg.start, 3), "end": round(seg.end, 3), "text": text})
    return {"language": info.language, "segments": out}
