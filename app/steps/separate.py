"""Tách giọng nói gốc khỏi nhạc nền / tiếng động bằng mô hình MDX-Net (UVR) chạy trên máy qua ONNX Runtime.

Kết quả là track "nhạc nền + tiếng động" không còn giọng nói, dùng thay cho tiếng gốc khi lồng tiếng.
"""
import threading
import time
import wave
from pathlib import Path

import numpy as np
import requests

from .. import ffmpeg
from ..errors import Cancelled, UserError
from ..paths import MODELS

MODEL_NAME = "UVR-MDX-NET-Inst_HQ_3.onnx"
MODEL_URL = "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/" + MODEL_NAME
MODEL_DIR = MODELS / "uvr"
SR = 44100
N_FFT = 6144
HOP = 1024
DIM_F = 3072
DIM_T = 256

_session = None
_lock = threading.Lock()


def model_path() -> Path:
    return MODEL_DIR / MODEL_NAME


def model_ready() -> bool:
    p = model_path()
    return p.exists() and p.stat().st_size > 50_000_000


def _download(log, on_progress, cancel):
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    dest = model_path()
    tmp = dest.with_suffix(".part")
    log("Đang tải mô hình tách giọng (~65 MB, chỉ tải một lần)…")
    try:
        with requests.get(MODEL_URL, stream=True, timeout=30) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or 0)
            got = 0
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    if cancel.is_set():
                        raise Cancelled()
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        on_progress(0.3 * got / total)
    except requests.RequestException as e:
        tmp.unlink(missing_ok=True)
        raise UserError(f"Không tải được mô hình tách giọng (kiểm tra mạng rồi bấm Thử lại): {e}")
    tmp.replace(dest)


def _get_session(log):
    global _session
    with _lock:
        if _session is None:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            _session = ort.InferenceSession(str(model_path()), opts, providers=["CPUExecutionProvider"])
        return _session


def release():
    """Giải phóng mô hình khỏi RAM (máy ít RAM cần chỗ cho AI dịch / Whisper)."""
    global _session
    with _lock:
        _session = None


# ---------- STFT giống torch.stft(center=True, window=hann tuần hoàn) ----------
_WINDOW = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)


def _stft(x: np.ndarray) -> np.ndarray:
    """x: [kênh, mẫu] → [kênh, bin, khung] số phức."""
    pad = N_FFT // 2
    xp = np.pad(x, ((0, 0), (pad, pad)), mode="reflect")
    n_frames = 1 + (xp.shape[1] - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n_frames)[:, None]
    frames = xp[:, idx] * _WINDOW  # [kênh, khung, N_FFT]
    return np.fft.rfft(frames, axis=-1).transpose(0, 2, 1)


def _istft(spec: np.ndarray, length: int) -> np.ndarray:
    """spec: [kênh, bin, khung] → [kênh, length]."""
    frames = np.fft.irfft(spec.transpose(0, 2, 1), n=N_FFT, axis=-1) * _WINDOW
    n_frames = frames.shape[1]
    total = N_FFT + HOP * (n_frames - 1)
    out = np.zeros((spec.shape[0], total), dtype=np.float32)
    norm = np.zeros(total, dtype=np.float32)
    w2 = _WINDOW ** 2
    for i in range(n_frames):
        a = i * HOP
        out[:, a:a + N_FFT] += frames[:, i]
        norm[a:a + N_FFT] += w2
    pad = N_FFT // 2
    out = out[:, pad:pad + length]
    norm = norm[pad:pad + length]
    return out / np.maximum(norm, 1e-8)


def _run_chunk(sess, wav: np.ndarray) -> np.ndarray:
    """wav: [2, chunk] → nhạc nền [2, chunk]."""
    spec = _stft(wav)[:, :DIM_F]  # [2, DIM_F, DIM_T]
    x = np.stack([spec[0].real, spec[0].imag, spec[1].real, spec[1].imag])[None].astype(np.float32)
    y = sess.run(None, {"input": x})[0][0]
    n_bins = N_FFT // 2 + 1
    full = np.zeros((2, n_bins, DIM_T), dtype=np.complex64)
    full[0, :DIM_F] = y[0] + 1j * y[1]
    full[1, :DIM_F] = y[2] + 1j * y[3]
    return _istft(full, wav.shape[1])


def _decode_stereo(path) -> np.ndarray:
    import subprocess

    out = subprocess.run(
        [ffmpeg.require("ffmpeg"), "-hide_banner", "-nostdin", "-v", "error", "-i", str(path), "-vn",
         "-f", "f32le", "-ac", "2", "-ar", str(SR), "pipe:1"],
        capture_output=True, creationflags=ffmpeg.NO_WINDOW,
    )
    if out.returncode != 0:
        raise RuntimeError(f"Không đọc được âm thanh: {out.stderr.decode('utf-8', 'replace')[-300:]}")
    return np.frombuffer(out.stdout, dtype=np.float32).reshape(-1, 2).T.copy()


def run(src: Path, out: Path, *, on_progress, cancel, log) -> Path:
    """Tạo file WAV nhạc nền (không giọng nói) từ âm thanh của src."""
    if not model_ready():
        _download(log, on_progress, cancel)
    sess = _get_session(log)
    mix = _decode_stereo(src)
    n = mix.shape[1]
    if n == 0:
        raise UserError("Video không có âm thanh để tách giọng.")
    peak = float(np.abs(mix).max()) or 1.0

    chunk = HOP * (DIM_T - 1)
    trim = N_FFT // 2
    gen = chunk - 2 * trim
    pad = (gen - n % gen) % gen
    # ghi thẳng vào mảng đã đệm rồi bỏ bản gốc (video 10 phút: mỗi bản ~200 MB)
    mixp = np.zeros((2, trim + n + pad + trim), np.float32)
    np.divide(mix, peak, out=mixp[:, trim:trim + n])
    del mix
    result = np.zeros((2, n + pad), dtype=np.float32)
    steps = list(range(0, n + pad, gen))
    log(f"Đang tách giọng gốc khỏi nhạc nền ({n / SR:.0f}s âm thanh)…")
    t0 = time.time()
    for k, i in enumerate(steps):
        if cancel.is_set():
            raise Cancelled()
        part = _run_chunk(sess, mixp[:, i:i + chunk])
        result[:, i:i + gen] = part[:, trim:trim + gen]
        on_progress(0.3 + 0.7 * (k + 1) / len(steps))
    del mixp
    inst = result[:, :n]
    inst *= peak * 32767
    np.clip(inst, -32767, 32767, out=inst)
    log(f"Tách giọng xong sau {time.time() - t0:.0f}s")
    release()

    pcm = inst.T.astype(np.int16)
    del result, inst
    tmp = out.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    tmp.replace(out)
    return out
