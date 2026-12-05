"""Ollama: chạy mô hình AI miễn phí ngay trên máy (mặc định Qwen3 — giỏi tiếng Trung, giấy phép Apache 2.0)."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

from ..errors import Cancelled, UserError, run_cancellable

DEFAULT_URL = "http://127.0.0.1:11434"
MODELS = {
    "qwen3:8b": "Qwen3 8B — khuyên dùng (~5 GB)",
    "qwen3:4b": "Qwen3 4B — nhanh hơn, dịch kém hơn (~2,5 GB)",
    "qwen3:14b": "Qwen3 14B — dịch hay hơn, chậm (~9 GB)",
}
_FLAGS = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def exe() -> str | None:
    w = shutil.which("ollama")
    if w:
        return w
    p = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(p) if p.exists() else None


def is_up(url: str) -> bool:
    try:
        return requests.get(f"{url}/api/version", timeout=2).ok
    except requests.RequestException:
        return False


def installed(url: str) -> bool:
    return bool(exe()) or is_up(url)


def models(url: str) -> list[str]:
    try:
        r = requests.get(f"{url}/api/tags", timeout=3)
        return [m.get("name", "") for m in r.json().get("models", [])]
    except (requests.RequestException, ValueError):
        return []


def has_model(url: str, model: str) -> bool:
    names = models(url)
    return model in names or f"{model}:latest" in names


def status(url: str, model: str) -> dict:
    up = is_up(url)
    return {"installed": installed(url), "running": up, "model_ready": up and has_model(url, model), "model": model}


def ensure_running(url: str, log) -> None:
    if is_up(url):
        return
    e = exe()
    if not e:
        raise UserError("Chưa cài Ollama (AI dịch miễn phí). Chạy CaiDat.bat, hoặc tải tại ollama.com, rồi bấm Thử lại.")
    log("Đang khởi động Ollama…")
    subprocess.Popen([e, "serve"], creationflags=_FLAGS, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL, close_fds=True)
    for _ in range(40):
        time.sleep(0.5)
        if is_up(url):
            return
    raise UserError("Không khởi động được Ollama. Mở ứng dụng Ollama từ menu Start rồi bấm Thử lại.")


def ensure_model(url: str, model: str, *, log, on_progress=None, cancel=None) -> None:
    ensure_running(url, log)
    if has_model(url, model):
        return
    log(f"Đang tải mô hình AI {model} lần đầu ({MODELS.get(model, '').split('(')[-1].rstrip(')') or 'vài GB'}), "
        f"chỉ tải một lần…")
    last = 0.0
    try:
        with requests.post(f"{url}/api/pull", json={"model": model, "stream": True}, stream=True, timeout=(10, 600)) as r:
            if r.status_code != 200:
                raise UserError(f"Không tải được mô hình {model}: {r.text[:200]}")
            for line in r.iter_lines():
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                if not line:
                    continue
                d = json.loads(line)
                if d.get("error"):
                    raise UserError(f"Không tải được mô hình {model}: {d['error']}")
                total, done = d.get("total"), d.get("completed")
                if total and done and on_progress:
                    on_progress(min(0.99, done / total))
                    if time.time() - last > 15:
                        last = time.time()
                        log(f"  đã tải {done / 1e9:.1f}/{total / 1e9:.1f} GB")
    except requests.RequestException as e:
        raise UserError(f"Mất kết nối khi tải mô hình {model}: {e}. Bấm Thử lại để tải tiếp.")
    if not has_model(url, model):
        raise UserError(f"Tải mô hình {model} chưa xong. Bấm Thử lại để tải tiếp.")
    log(f"Đã tải xong mô hình {model}")


def total_ram_gb() -> float:
    """Tổng RAM của máy (GB); 0 nếu không đọc được."""
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
        return st.ullTotalPhys / 1024 ** 3
    except Exception:
        return 0.0


def chat_text(url: str, model: str, prompt: str, *, images: list[str] | None = None, cancel=None,
              keep_alive="5m", num_ctx: int = 2048) -> str:
    """Hỏi đáp dạng chữ thường (dùng cho mô hình xem hình mô tả từng khung)."""
    msg = {"role": "user", "content": prompt}
    if images:
        msg["images"] = images
    body = {"model": model, "messages": [msg], "stream": False, "keep_alive": keep_alive,
            "options": {"temperature": 0.1, "num_ctx": num_ctx}}
    status, text = _post(url, body, cancel)
    if status != 200:
        raise UserError(f"Ollama lỗi ({status}): {text[:200]}")
    try:
        return ((json.loads(text).get("message") or {}).get("content") or "").strip()
    except json.JSONDecodeError:
        raise UserError("Ollama trả kết quả không đọc được. Bấm Thử lại.")


def unload_others(url: str, keep: str) -> None:
    """Nhả các mô hình khác khỏi RAM trước khi nạp `keep` (máy ít RAM không chứa nổi 2 mô hình cùng lúc)."""
    try:
        loaded = requests.get(f"{url}/api/ps", timeout=3).json().get("models", [])
    except (requests.RequestException, ValueError):
        return
    for m in loaded:
        name = m.get("name") or m.get("model") or ""
        if name and name not in (keep, f"{keep}:latest"):
            try:
                requests.post(f"{url}/api/generate", json={"model": name, "keep_alive": 0}, timeout=30)
            except requests.RequestException:
                pass


def _post(url: str, body: dict, cancel) -> tuple[int, str]:
    """POST /api/chat; bấm Hủy thì cắt kết nối ngay → Ollama cũng dừng tính, nhả máy cho việc khác."""
    u = urlparse(url)
    conn = http.client.HTTPConnection(u.hostname or "127.0.0.1", u.port or 80, timeout=1800)

    def call():
        conn.request("POST", "/api/chat", json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
        r = conn.getresponse()
        return r.status, r.read().decode("utf-8", "replace")

    def abort():
        if conn.sock is not None:
            conn.sock.shutdown(socket.SHUT_RDWR)
        conn.close()

    try:
        return run_cancellable(call, cancel, on_cancel=abort)
    except (OSError, http.client.HTTPException) as e:
        raise UserError(f"Không kết nối được Ollama: {e}")
    finally:
        if not (cancel is not None and cancel.is_set()):
            conn.close()


def chat_json(url: str, model: str, system: str, user: str, schema: dict, *, num_ctx: int = 8192,
              cancel=None, images: list[str] | None = None, keep_alive="15m", temperature: float = 0.2) -> dict:
    """images = ảnh JPEG mã hóa base64 (cho mô hình xem hình); keep_alive=0 → nhả RAM ngay sau khi trả lời."""
    msg = {"role": "user", "content": user}
    if images:
        msg["images"] = images
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, msg],
        "stream": False,
        "format": schema,
        "think": False,
        "keep_alive": keep_alive,
        "options": {"temperature": temperature, "num_ctx": num_ctx},
    }
    status, text = _post(url, body, cancel)
    if status == 400 and "think" in text.lower():
        body.pop("think")  # mô hình không có chế độ suy nghĩ
        status, text = _post(url, body, cancel)
    if status != 200:
        raise UserError(f"Ollama lỗi ({status}): {text[:200]}")
    try:
        content = (json.loads(text).get("message") or {}).get("content", "")
    except json.JSONDecodeError:
        raise UserError("Ollama trả kết quả không đọc được. Bấm Thử lại.")
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        raise UserError("Mô hình AI trả kết quả không đúng định dạng. Bấm Thử lại.")
