"""Tiện ích gọi FFmpeg / FFprobe."""
import glob
import json
import os
import shutil
import subprocess
import threading
from collections import deque
from pathlib import Path

import numpy as np

from . import settings
from .errors import Cancelled, UserError
from .paths import ROOT

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find(name: str) -> str | None:
    """Tìm ffmpeg.exe / ffprobe.exe: cài đặt riêng → PATH → thư mục tools → WinGet."""
    exe = f"{name}.exe" if os.name == "nt" else name
    cands: list[Path] = []
    custom = settings.load().get("ffmpeg_path") or ""
    if custom:
        p = Path(custom)
        cands.append((p.parent if p.is_file() else p) / exe)
    w = shutil.which(name)
    if w:
        cands.append(Path(w))
    cands.append(ROOT / "tools" / "ffmpeg" / "bin" / exe)
    la = os.environ.get("LOCALAPPDATA", "")
    if la:
        cands.append(Path(la) / "Microsoft" / "WinGet" / "Links" / exe)
        cands += [Path(x) for x in glob.glob(os.path.join(la, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin", exe))]
    for c in cands:
        try:
            if c.exists():
                return str(c)
        except OSError:
            continue
    return None


def require(name: str) -> str:
    p = find(name)
    if not p:
        raise UserError("Không tìm thấy FFmpeg. Hãy chạy CaiDat.bat hoặc khai báo đường dẫn FFmpeg trong ⚙ Cài đặt.")
    return p


_version_cache: dict[str, str] = {}


def version() -> str | None:
    """Giao diện hỏi 30 giây/lần → nhớ kết quả theo đường dẫn, không chạy lại ffmpeg mỗi lần."""
    p = find("ffmpeg")
    if not p:
        return None
    if p in _version_cache:
        return _version_cache[p]
    try:
        out = subprocess.run([p, "-version"], capture_output=True, text=True, creationflags=NO_WINDOW, timeout=10).stdout
        v = out.splitlines()[0].split(" Copyright")[0] if out else None
    except Exception:
        return None
    if v:
        _version_cache[p] = v
    return v


def probe(path) -> dict:
    out = subprocess.run(
        [require("ffprobe"), "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
    )
    try:
        data = json.loads(out.stdout or "{}")
    except json.JSONDecodeError:
        data = {}
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v:
        raise UserError("File không có hình ảnh video hoặc bị hỏng.")
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    rot = 0
    try:
        rot = int(float((v.get("tags") or {}).get("rotate", 0)))
    except ValueError:
        pass
    for sd in v.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                rot = int(float(sd["rotation"]))
            except ValueError:
                pass
    if abs(rot) % 180 == 90:
        w, h = h, w

    def _rate(r):
        try:
            a, b = str(r).split("/")
            return float(a) / float(b) if float(b) else 0.0
        except Exception:
            return 0.0

    fps = _rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate"))
    dur = 0.0
    for d in ((data.get("format") or {}).get("duration"), v.get("duration")):
        try:
            dur = float(d)
            if dur > 0:
                break
        except (TypeError, ValueError):
            continue
    return {
        "width": w,
        "height": h,
        "fps": fps,
        "duration": dur,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


def run(args, *, duration: float | None = None, on_progress=None, cancel: threading.Event | None = None, cwd=None):
    """Chạy ffmpeg, báo tiến độ (0..1) và cho phép hủy giữa chừng."""
    cmd = [require("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats", *map(str, args)]
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
        text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
    )
    tail: deque[str] = deque(maxlen=30)
    t = threading.Thread(target=lambda: [tail.append(line) for line in proc.stderr], daemon=True)
    t.start()
    try:
        for line in proc.stdout:
            if cancel is not None and cancel.is_set():
                proc.kill()
                raise Cancelled()
            if on_progress and duration and line.startswith("out_time_us="):
                try:
                    us = int(line.split("=", 1)[1])
                    on_progress(max(0.0, min(0.999, us / 1e6 / duration)))
                except ValueError:
                    pass
        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
    t.join(timeout=3)
    if cancel is not None and cancel.is_set():
        raise Cancelled()
    if proc.returncode != 0:
        msg = "".join(tail).strip()
        raise RuntimeError(f"FFmpeg lỗi (mã {proc.returncode}):\n{msg[-1500:]}")


def snapshot(src, out, at: float = 1.0, width: int | None = None):
    vf = ["-vf", f"scale={width}:-2"] if width else []
    try:
        subprocess.run(
            [require("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-ss", f"{max(0.0, at):.2f}", "-i", str(src),
             "-frames:v", "1", *vf, "-q:v", "3", str(out)],
            capture_output=True, creationflags=NO_WINDOW, timeout=60,
        )
    except Exception:
        pass


def decode_pcm(path, sr: int = 24000, tempo: float | None = None) -> np.ndarray:
    """Giải mã âm thanh thành mảng float32 mono; tùy chọn tăng tốc độ đọc (atempo)."""
    af = []
    if tempo and abs(tempo - 1.0) > 0.01:
        af = ["-af", f"atempo={tempo:.4f}"]
    out = subprocess.run(
        [require("ffmpeg"), "-hide_banner", "-nostdin", "-v", "error", "-i", str(path), *af,
         "-f", "s16le", "-ac", "1", "-ar", str(sr), "pipe:1"],
        capture_output=True, creationflags=NO_WINDOW,
    )
    if out.returncode != 0:
        raise RuntimeError(f"Không giải mã được âm thanh {path}: {out.stderr.decode('utf-8', 'replace')[-300:]}")
    return np.frombuffer(out.stdout, dtype=np.int16).astype(np.float32) / 32768.0
