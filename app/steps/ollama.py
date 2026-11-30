"""Ollama: chạy mô hình AI miễn phí ngay trên máy (mặc định Qwen3 — giỏi tiếng Trung, giấy phép Apache 2.0)."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import requests

from ..errors import Cancelled, UserError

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


def chat_json(url: str, model: str, system: str, user: str, schema: dict, *, num_ctx: int = 8192) -> dict:
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "stream": False,
        "format": schema,
        "think": False,
        "keep_alive": "15m",
        "options": {"temperature": 0.2, "num_ctx": num_ctx},
    }
    try:
        r = requests.post(f"{url}/api/chat", json=body, timeout=1800)
        if r.status_code == 400 and "think" in r.text.lower():
            body.pop("think")  # mô hình không có chế độ suy nghĩ
            r = requests.post(f"{url}/api/chat", json=body, timeout=1800)
    except requests.RequestException as e:
        raise UserError(f"Không kết nối được Ollama: {e}")
    if r.status_code != 200:
        raise UserError(f"Ollama lỗi ({r.status_code}): {r.text[:200]}")
    content = (r.json().get("message") or {}).get("content", "")
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        raise UserError("Mô hình AI trả kết quả không đúng định dạng. Bấm Thử lại.")
