"""Máy chủ web cục bộ cho giao diện ShortStudio."""
import re
import subprocess
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import ffmpeg, pipeline
from . import settings as settings_mod
from .jobs import JobManager
from .errors import UserError
from .paths import ASSETS, DATA, MODELS, UPLOADS, WEB
from .steps import download, ollama, translate, tts

manager = JobManager()


@asynccontextmanager
async def lifespan(_app):
    manager.start()
    yield


app = FastAPI(title="ShortStudio", lifespan=lifespan)
URL_RE = re.compile(r"https?://[^\s，。、“”\"'<>]+")


def _job_or_404(jid: str) -> dict:
    j = manager.get(jid)
    if not j:
        raise HTTPException(404, "Không tìm thấy công việc")
    return j


def _save_upload(f: UploadFile, folder: Path, prefix: str = "") -> Path:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(f.filename or "file").name)[-120:]
    dest = folder / f"{prefix}{uuid.uuid4().hex[:8]}_{name}"
    with open(dest, "wb") as out:
        while chunk := f.file.read(1024 * 1024):
            out.write(chunk)
    return dest


# ---------------- Hệ thống & cài đặt ----------------
@app.get("/api/health")
def health():
    s = settings_mod.load()
    model = s.get("whisper_model", "")
    downloaded = any(model in p.name for p in MODELS.glob("*")) if model else False
    return {
        "ffmpeg": ffmpeg.version(),
        "claude": translate.claude_available(s.get("anthropic_api_key", "")),
        "google": bool(s.get("google_api_key")),
        "ollama": ollama.status(s.get("ollama_url") or ollama.DEFAULT_URL, s.get("ollama_model") or "qwen3:8b"),
        "whisper_model": model,
        "whisper_downloaded": downloaded,
        "cookies": settings_mod.cookies_path(s) is not None,
    }


@app.get("/api/settings")
def get_settings():
    return settings_mod.public(settings_mod.load())


@app.post("/api/settings")
def post_settings(body: dict = Body(...)):
    for name in settings_mod.SECRET_KEYS:
        body.pop(f"{name}_set", None)
        body.pop(f"{name}_hint", None)
    if "crf" in body:
        body["crf"] = max(14, min(30, int(body["crf"])))
    if "cpu_threads" in body:
        body["cpu_threads"] = max(0, int(body["cpu_threads"] or 0))
    return settings_mod.public(settings_mod.save(body))


@app.post("/api/upload")
def upload(file: UploadFile = File(...)):
    p = _save_upload(file, UPLOADS)
    return {"path": str(p), "name": file.filename}


@app.post("/api/assets/{kind}")
def upload_asset(kind: str, file: UploadFile = File(...)):
    if kind not in ("logo", "music", "cookies"):
        raise HTTPException(400, "Loại tệp không hợp lệ")
    if kind == "cookies":
        dest = settings_mod.DEFAULT_COOKIES
        with open(dest, "wb") as out:
            out.write(file.file.read())
        settings_mod.save({"cookies_file": ""})  # dùng vị trí mặc định data\cookies.txt
        return {"path": str(dest), "name": file.filename}
    p = _save_upload(file, ASSETS, prefix=f"{kind}_")
    return {"path": str(p), "name": file.filename}


@app.get("/api/tts-preview")
def tts_preview(voice: str = "vi-VN-HoaiMyNeural", rate: int = 10,
                text: str = "Xin chào các bạn, đây là giọng đọc thử cho video của mình."):
    if voice not in tts.VOICES:
        raise HTTPException(400, "Giọng đọc không hợp lệ")
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "preview.mp3"
        try:
            tts.synth_preview(text[:300], voice, rate, out)
        except Exception as e:
            raise HTTPException(502, f"Không tạo được giọng đọc (kiểm tra mạng): {e}")
        return Response(out.read_bytes(), media_type="audio/mpeg")


@app.post("/api/open-output")
def open_output():
    p = settings_mod.output_dir(settings_mod.load())
    p.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(["explorer", str(p)])
    return {"ok": True}


# ---------------- Công việc ----------------
@app.get("/api/jobs")
def list_jobs():
    return manager.list()


@app.post("/api/jobs")
def create_jobs(body: dict = Body(...)):
    options = {**settings_mod.load()["defaults"], **(body.get("options") or {})}
    created, duplicates, invalid = [], [], []
    for src in body.get("sources") or []:
        if src.get("type") == "url":
            urls = URL_RE.findall(src.get("url") or "")
            for u in urls:
                u = u.rstrip(".,;)")
                try:
                    u = download.normalize_url(u)
                except UserError as e:
                    invalid.append(str(e))
                    continue
                if manager.seen_url(u):
                    duplicates.append(u)
                created.append(manager.create({"type": "url", "url": u}, options)["id"])
        elif src.get("type") == "file" and src.get("path"):
            created.append(manager.create({"type": "file", "path": src["path"], "name": src.get("name") or Path(src["path"]).name,
                                           "uploaded": True}, options)["id"])
    if not created:
        raise HTTPException(400, invalid[0] if invalid else "Không có link hoặc file hợp lệ")
    return {"created": created, "duplicates": duplicates, "invalid": invalid}


@app.post("/api/jobs/clear-done")
def clear_done():
    n = 0
    for j in manager.list():
        if j["status"] in ("done", "canceled"):
            manager.delete(j["id"], remove_outputs=False)
            n += 1
    return {"removed": n}


@app.get("/api/jobs/{jid}")
def job_detail(jid: str):
    j = _job_or_404(jid)
    j["segments"] = pipeline.load_segments(jid)
    j["post_text"] = pipeline.compose_post(j.get("meta"), j, j.get("options") or {})
    return j


@app.post("/api/jobs/{jid}/cancel")
def job_cancel(jid: str):
    _job_or_404(jid)
    return {"ok": manager.cancel(jid)}


@app.post("/api/jobs/{jid}/retry")
def job_retry(jid: str):
    _job_or_404(jid)
    return {"ok": manager.retry(jid)}


@app.post("/api/jobs/{jid}/restart")
def job_restart(jid: str):
    _job_or_404(jid)
    return {"ok": manager.restart(jid)}


@app.post("/api/jobs/{jid}/rerender")
def job_rerender(jid: str, body: dict | None = Body(None)):
    _job_or_404(jid)
    return {"ok": manager.rerender(jid, options=(body or {}).get("options"))}


@app.post("/api/jobs/{jid}/segments")
def job_segments(jid: str, body: dict = Body(...)):
    j = _job_or_404(jid)
    if j["status"] == "running":
        raise HTTPException(409, "Video đang xử lý, hãy đợi xong rồi sửa")
    segs = pipeline.load_segments(jid)
    edits = {int(x["id"]): str(x.get("text", "")) for x in body.get("segments") or []}
    for s in segs:
        if s["id"] in edits:
            s["text"] = edits[s["id"]].strip()
    pipeline.save_segments(jid, segs)
    return {"ok": True, "count": len(segs)}


@app.post("/api/jobs/{jid}/meta")
def job_meta(jid: str, body: dict = Body(...)):
    _job_or_404(jid)
    tags = body.get("hashtags") or []
    if isinstance(tags, str):
        tags = tags.split()
    meta = {"title": str(body.get("title", "")).strip(), "caption": str(body.get("caption", "")).strip(),
            "hashtags": [t if t.startswith("#") else "#" + t for t in tags if t.strip()]}
    j = manager.update_meta(jid, meta)
    return {"ok": True, "post_text": pipeline.compose_post(j.get("meta"), j, j.get("options") or {})}


@app.post("/api/jobs/{jid}/reveal")
def job_reveal(jid: str):
    j = _job_or_404(jid)
    target = (j.get("output") or {}).get("video")
    if target and Path(target).exists():
        subprocess.Popen(["explorer", "/select,", str(Path(target))])
    else:
        subprocess.Popen(["explorer", str(settings_mod.output_dir(settings_mod.load()))])
    return {"ok": True}


@app.delete("/api/jobs/{jid}")
def job_delete(jid: str, files: bool = False):
    _job_or_404(jid)
    return {"ok": manager.delete(jid, remove_outputs=files)}


@app.get("/api/jobs/{jid}/thumb")
def job_thumb(jid: str):
    p = pipeline.work_dir(jid) / "thumb.jpg"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "max-age=3600"})


@app.get("/api/jobs/{jid}/video")
def job_video(jid: str):
    j = _job_or_404(jid)
    p = (j.get("output") or {}).get("video")
    if not p or not Path(p).exists():
        raise HTTPException(404, "Chưa có video")
    return FileResponse(p, media_type="video/mp4")


@app.get("/api/jobs/{jid}/cover")
def job_cover(jid: str):
    j = _job_or_404(jid)
    p = (j.get("output") or {}).get("cover")
    if not p or not Path(p).exists():
        raise HTTPException(404)
    return FileResponse(p)


app.mount("/", StaticFiles(directory=str(WEB), html=True), name="web")
