"""Ollama: chạy mô hình AI miễn phí ngay trên máy (mặc định Qwen3 — giỏi tiếng Trung, giấy phép Apache 2.0)."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import threading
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
    # Tiết kiệm RAM: chỉ 1 mô hình, 1 yêu cầu một lúc (mỗi yêu cầu song song nhân thêm một bộ nhớ ngữ cảnh),
    # nén bộ nhớ ngữ cảnh 8 bit (giảm ~nửa, gần như không ảnh hưởng chất lượng dịch)
    env = {**os.environ}
    for k, v in (("OLLAMA_NUM_PARALLEL", "1"), ("OLLAMA_MAX_LOADED_MODELS", "1"),
                 ("OLLAMA_FLASH_ATTENTION", "1"), ("OLLAMA_KV_CACHE_TYPE", "q8_0")):
        env.setdefault(k, v)
    subprocess.Popen([e, "serve"], creationflags=_FLAGS, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL, close_fds=True, env=env)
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


LOW_RAM_GB = 12  # dưới mức này Qwen3 8B (~5,7 GB khi chạy) không vừa RAM cùng Windows + trình duyệt


def text_model(s: dict) -> str:
    """Mô hình viết chữ (dịch, tiêu đề, chọn đoạn, ý tưởng): máy ít RAM tự dùng Qwen3 4B nếu bật tùy chọn."""
    chosen = s.get("ollama_model") or "qwen3:8b"
    if s.get("ollama_fit_ram", True) and chosen in ("qwen3:8b", "qwen3:14b") and 0 < total_ram_gb() < LOW_RAM_GB:
        return "qwen3:4b"
    return chosen


# ---------- Hạ ưu tiên tiến trình chạy mô hình ----------
# Ollama tự đặt tiến trình chạy mô hình ở mức "trên bình thường" → chiếm CPU hơn cả trình duyệt, máy bị đơ.
_RUNNER_NAMES = {"llama-server.exe", "ollama_llama_server.exe", "ollama.exe"}


def lower_runner_priority() -> None:
    """Đặt các tiến trình của Ollama về mức "dưới bình thường" (chỉ Windows; lỗi thì bỏ qua)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                        ("szExeFile", wintypes.WCHAR * 260)]

        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
        k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetPriorityClass.argtypes = (wintypes.HANDLE,)
        k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        BELOW_NORMAL, ACCESS = 0x4000, 0x0200 | 0x1000  # PROCESS_SET_INFORMATION | QUERY_LIMITED_INFORMATION

        snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
        if not snap or snap == wintypes.HANDLE(-1).value:
            return
        pids = []
        try:
            e = PROCESSENTRY32W()
            e.dwSize = ctypes.sizeof(e)
            ok = k32.Process32FirstW(snap, ctypes.byref(e))
            while ok:
                if e.szExeFile.lower() in _RUNNER_NAMES:
                    pids.append(e.th32ProcessID)
                ok = k32.Process32NextW(snap, ctypes.byref(e))
        finally:
            k32.CloseHandle(snap)
        for pid in pids:
            h = k32.OpenProcess(ACCESS, False, pid)
            if not h:
                continue
            try:
                if k32.GetPriorityClass(h) not in (BELOW_NORMAL, 0x40):  # 0x40 = IDLE: đã thấp sẵn
                    k32.SetPriorityClass(h, BELOW_NORMAL)
            finally:
                k32.CloseHandle(h)
    except Exception:
        pass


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


def unload_all(url: str) -> None:
    """Nhả mọi mô hình Ollama khỏi RAM (trước các bước nặng: Whisper, tách giọng, xuất video)."""
    unload_others(url, "")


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

    # Trong lúc chờ: hạ ưu tiên tiến trình chạy mô hình (Ollama tạo mới mỗi lần nạp mô hình, ở mức "trên bình thường")
    done = threading.Event()

    def watch():
        while True:
            lower_runner_priority()
            if done.wait(2.0):
                return

    threading.Thread(target=watch, daemon=True).start()
    try:
        return run_cancellable(call, cancel, on_cancel=abort)
    except (OSError, http.client.HTTPException) as e:
        raise UserError(f"Không kết nối được Ollama: {e}")
    finally:
        done.set()
        if not (cancel is not None and cancel.is_set()):
            conn.close()


def chat_json(url: str, model: str, system: str, user: str, schema: dict, *, num_ctx: int = 8192,
              cancel=None, images: list[str] | None = None, keep_alive="2m", temperature: float = 0.2) -> dict:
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
