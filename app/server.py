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

from . import ffmpeg, pipeline, preview
from . import settings as settings_mod
from .jobs import JobManager
from .errors import UserError
from .paths import ASSETS, DATA, MODELS, UPLOADS, WEB
from .steps import clips as clips_mod
from .steps import download, ideas, ollama, translate, tts

manager = JobManager()


def _clean_uploads(max_age_h: float = 24):
    """Xóa file đã kéo thả nhưng không bao giờ bấm xử lý (quá 1 ngày, không thuộc công việc nào)."""
    import time

    used = {(j.get("source") or {}).get("path") for j in manager.list()}
    for p in UPLOADS.glob("*"):
        try:
            if p.is_file() and str(p) not in used and time.time() - p.stat().st_mtime > max_age_h * 3600:
                p.unlink()
        except OSError:
            pass


@asynccontextmanager
async def lifespan(_app):
    _clean_uploads()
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
        "ollama": ollama.status(s.get("ollama_url") or ollama.DEFAULT_URL, ollama.text_model(s)),
        "ram_gb": round(ollama.total_ram_gb(), 1),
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


def _upload_path(path: str | None) -> Path | None:
    """Chỉ chấp nhận file nằm trong thư mục uploads (file người dùng vừa kéo thả)."""
    if not path:
        return None
    p = Path(path).resolve()
    return p if p.parent == UPLOADS.resolve() and p.is_file() else None


@app.delete("/api/upload")
def delete_upload(path: str):
    """Bỏ file đã kéo thả nhưng chưa bấm xử lý."""
    p = _upload_path(path)
    if p and not any((j.get("source") or {}).get("path") == str(p) for j in manager.list()):
        p.unlink(missing_ok=True)
    return {"ok": True}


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
def tts_preview(voice: str = "vi-VN-HoaiMyNeural", rate: int = 10, pitch: int = 0,
                text: str = "Xin chào các bạn, đây là giọng đọc thử cho video của mình."):
    if voice not in tts.VOICES:
        raise HTTPException(400, "Giọng đọc không hợp lệ")
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "preview.mp3"
        try:
            tts.synth_preview(text[:300], voice, rate, out, max(-30, min(30, pitch)))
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
    src = download.find_source(pipeline.work_dir(jid))
    try:
        j["duration"] = preview._probe(src)["duration"] if src else None
    except UserError:
        j["duration"] = None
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
    edits = {int(x["id"]): x for x in body.get("segments") or []}
    for s in segs:
        e = edits.get(s["id"])
        if not e:
            continue
        if "text" in e:
            s["text"] = str(e.get("text", "")).strip()
        if "voice" in e:  # giọng riêng cho câu này ("" = giọng chính)
            v = str(e.get("voice") or "")
            if v in tts.VOICES:
                s["voice"] = v
            else:
                s.pop("voice", None)
    pipeline.save_segments(jid, segs)
    return {"ok": True, "count": len(segs)}


@app.post("/api/jobs/{jid}/script")
def job_script(jid: str, body: dict = Body(...)):
    """Lời thoại tự viết cho video không lời: chia câu, lưu thành phụ đề để lồng tiếng + chạy chữ theo từ."""
    j = _job_or_404(jid)
    if j["status"] in ("running", "queued"):
        raise HTTPException(409, "Video đang xử lý, hãy đợi xong rồi sửa")
    segs = pipeline.load_segments(jid)
    if segs and not pipeline.is_narration(segs):
        raise HTTPException(400, "Video này đã có lời thoại gốc — hãy sửa phụ đề ở bảng bên dưới")
    if not download.find_source(pipeline.work_dir(jid)):
        raise HTTPException(400, "Video gốc chưa tải xong")
    text = str(body.get("text") or "").strip()[:5000]
    rate = int((j.get("options") or {}).get("voice_rate", 10))
    new = pipeline.script_segments(text, rate)
    pipeline.save_segments(jid, new)
    # bước nhận dạng giọng nói coi như đã xong (video không lời) để lần xuất sau không chạy lại
    tr = pipeline.work_dir(jid) / "transcript.json"
    if not tr.exists():
        tr.write_text('{"language": "vi", "segments": []}', "utf-8")
    manager._set(jid, script=text)
    return {"ok": True, "segments": new}


@app.post("/api/jobs/{jid}/meta")
def job_meta(jid: str, body: dict = Body(...)):
    _job_or_404(jid)
    tags = body.get("hashtags") or []
    if isinstance(tags, str):
        tags = tags.split()
    meta = {"title": str(body.get("title", "")).strip(), "caption": str(body.get("caption", "")).strip(),
            "hashtags": [t if t.startswith("#") else "#" + t for t in tags if t.strip()],
            "hook": str(body.get("hook", "")).strip()}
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


@app.get("/api/jobs/{jid}/source")
def job_source(jid: str):
    """Video gốc (đã tải) — dùng để xem và chọn đoạn cắt."""
    _job_or_404(jid)
    p = download.find_source(pipeline.work_dir(jid))
    if not p:
        raise HTTPException(404, "Chưa có video gốc")
    return FileResponse(p, media_type="video/mp4")


# ---------------- Xem trước bố cục ----------------
@app.post("/api/preview")
def make_preview(body: dict = Body(...)):
    jid = body.get("job_id")
    job = manager.get(jid) if jid else None
    t = body.get("t")
    try:
        return preview.make(job, body.get("options") or {}, float(t) if t is not None else None,
                            upload=_upload_path(body.get("upload_path")))
    except UserError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(500, f"Không dựng được ảnh xem trước: {str(e)[-300:]}")


# ---------------- Cắt / chia video dài ----------------
def _duration(jid: str) -> float:
    src = download.find_source(pipeline.work_dir(jid))
    if not src:
        raise HTTPException(400, "Video gốc chưa tải xong")
    return float(ffmpeg.probe(src)["duration"])


@app.post("/api/jobs/{jid}/suggest-clips")
def suggest_clips(jid: str, body: dict = Body(...)):
    j = _job_or_404(jid)
    dur = _duration(jid)
    segs = pipeline.load_segments(jid)
    target = max(10.0, min(180.0, float(body.get("target") or 60)))
    if body.get("mode") == "even":
        return {"clips": clips_mod.split_even(segs, dur, target), "duration": dur}
    s = settings_mod.load()
    o = {**settings_mod.DEFAULT_OPTIONS, **(j.get("options") or {})}
    provider = translate.pick_provider(o.get("translate", "ollama"), s)
    if provider in ("google", "none", "missing"):
        provider = translate.pick_provider("ollama", s)
    title = (j.get("source_info") or {}).get("title") or j.get("title") or ""
    count = max(1, min(10, int(body.get("count") or 5)))
    try:
        found = clips_mod.suggest(segs, dur, provider=provider, s=s, target=target, count=count, title=title,
                                  log=lambda *_: None)
    except UserError as e:
        raise HTTPException(400, str(e))
    return {"clips": found, "duration": dur}


@app.post("/api/jobs/{jid}/clips")
def create_clips(jid: str, body: dict = Body(...)):
    j = _job_or_404(jid)
    dur = _duration(jid)
    wanted = []
    for c in body.get("clips") or []:
        try:
            a, b = max(0.0, float(c["start"])), min(dur, float(c["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if b - a >= 1.0:
            wanted.append((a, b, str(c.get("title") or "").strip()))
    if not wanted:
        raise HTTPException(400, "Chưa chọn đoạn nào (mỗi đoạn cần dài ít nhất 1 giây)")
    wanted.sort()
    options = {**(j.get("options") or {}), **(body.get("options") or {}), "pick_clips": False}
    base = (j.get("meta") or {}).get("title") or (j.get("source_info") or {}).get("title") or j.get("title") or "video"
    n = len(wanted)
    created = []
    for k, (a, b, hook) in enumerate(wanted, 1):
        src = {"type": "clip", "parent": jid, "start": round(a, 3), "end": round(b, 3),
               "name": f"{base} – Phần {k}" if n > 1 else f"{base} (đoạn cắt)",
               "part": k if n > 1 else None, "parts": n if n > 1 else None, "hook": hook}
        child = manager.create(src, options, source_info=j.get("source_info"), after=jid)
        created.append(child["id"])
    if j["status"] == "review" and j.get("await_clips"):
        manager._set(jid, stage_label=f"Đã tạo {n} đoạn cắt — có thể xóa video gốc khi các đoạn đã xong")
    return {"created": created}



# ---------------- Ý tưởng AI cho video (lời bình, hook, caption, nhạc theo kênh) ----------------
@app.post("/api/jobs/{jid}/ideas")
def job_ideas(jid: str, body: dict | None = Body(None)):
    """AI xem video và gợi ý 3 phương án (chạy ngay, có thể mất vài phút với AI miễn phí trên máy)."""
    j = _job_or_404(jid)
    if j["status"] in ("queued", "running"):
        raise HTTPException(409, "Video đang xử lý, hãy đợi tới bước chỉnh sửa rồi bấm gợi ý")
    src = download.find_source(pipeline.work_dir(jid))
    if not src:
        raise HTTPException(400, "Video gốc chưa tải xong")
    s = settings_mod.load()
    o = {**settings_mod.DEFAULT_OPTIONS, **(j.get("options") or {}), **((body or {}).get("options") or {})}
    try:
        res = ideas.generate(src=src, media=preview._probe(src), o=o, s=s, segs=pipeline.load_segments(jid),
                             title=(j.get("source_info") or {}).get("title") or j.get("title") or "",
                             log=lambda m: manager._log(jid, m))
    except UserError as e:
        raise HTTPException(400, str(e))
    manager._set(jid, ideas=res)
    return res


@app.post("/api/jobs/{jid}/apply-idea")
def job_apply_idea(jid: str, body: dict = Body(...)):
    """Áp dụng một phương án: lời bình → lồng tiếng + phụ đề; hook / tiêu đề / caption / hashtag; nhạc nền."""
    j = _job_or_404(jid)
    if j["status"] in ("queued", "running"):
        raise HTTPException(409, "Video đang xử lý, hãy đợi xong rồi áp dụng")
    notes = []
    script = str(body.get("script") or "").strip()[:5000]
    segs = pipeline.load_segments(jid)
    opts = {}
    if script:
        if segs and not pipeline.is_narration(segs):
            notes.append("Video có lời thoại gốc nên giữ phụ đề gốc, không thay bằng lời bình")
        else:
            rate = int((j.get("options") or {}).get("voice_rate", 10))
            pipeline.save_segments(jid, pipeline.script_segments(script, rate))
            tr = pipeline.work_dir(jid) / "transcript.json"
            if not tr.exists():
                tr.write_text('{"language": "vi", "segments": []}', "utf-8")
            manager._set(jid, script=script)
            opts.update(dub=True, subtitles=True)
    tags = body.get("hashtags") or []
    if isinstance(tags, str):
        tags = tags.split()
    meta = {**(j.get("meta") or {}),
            "title": str(body.get("title") or (j.get("meta") or {}).get("title") or "").strip(),
            "caption": str(body.get("caption") or "").strip(),
            "hashtags": [t if t.startswith("#") else "#" + t for t in map(str, tags) if t.strip()],
            "hook": str(body.get("hook") or "").strip()}
    manager.update_meta(jid, meta)
    if "music" in body:
        music = str(body.get("music") or "")
        if music and not Path(music).exists():
            raise HTTPException(400, "Không tìm thấy file nhạc đã chọn")
        opts["music"] = music
    if "mute_orig" in body:
        opts["mute_orig"] = bool(body.get("mute_orig"))
    if opts and not manager.update_options(jid, opts):
        raise HTTPException(409, "Không đổi được tùy chọn lúc này")
    return {"ok": True, "notes": notes, "options": opts}


# ---------------- Thư viện nhạc (nhạc bạn có quyền dùng, gắn nhãn cảm xúc để AI chọn) ----------------
MUSIC_DIR = ASSETS / "music"


@app.get("/api/music")
def music_list():
    s = settings_mod.load()
    tracks = [t for t in s.get("music_library") or [] if Path(t.get("path", "")).exists()]
    return {"moods": settings_mod.MUSIC_MOODS, "tracks": tracks}


@app.post("/api/music")
def music_add(file: UploadFile = File(...), mood: str = "thu_gian"):
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    p = _save_upload(file, MUSIC_DIR)
    s = settings_mod.load()
    lib = list(s.get("music_library") or [])
    item = {"id": uuid.uuid4().hex[:10], "path": str(p), "name": Path(file.filename or p.name).stem,
            "mood": mood if mood in settings_mod.MUSIC_MOODS else "thu_gian"}
    lib.append(item)
    settings_mod.save({"music_library": lib})
    return item


@app.post("/api/music/{mid}")
def music_update(mid: str, body: dict = Body(...)):
    s = settings_mod.load()
    lib = list(s.get("music_library") or [])
    for t in lib:
        if t.get("id") == mid:
            if body.get("mood") in settings_mod.MUSIC_MOODS:
                t["mood"] = body["mood"]
            if str(body.get("name") or "").strip():
                t["name"] = str(body["name"]).strip()[:120]
    settings_mod.save({"music_library": lib})
    return {"ok": True}


@app.delete("/api/music/{mid}")
def music_delete(mid: str):
    s = settings_mod.load()
    lib = list(s.get("music_library") or [])
    keep = [t for t in lib if t.get("id") != mid]
    for t in lib:
        if t.get("id") == mid:
            p = Path(t.get("path", ""))
            if p.parent.resolve() == MUSIC_DIR.resolve():
                p.unlink(missing_ok=True)
    settings_mod.save({"music_library": keep})
    return {"ok": True}


@app.get("/api/music/{mid}/file")
def music_file(mid: str):
    t = next((t for t in settings_mod.load().get("music_library") or [] if t.get("id") == mid), None)
    if not t or not Path(t["path"]).exists():
        raise HTTPException(404)
    return FileResponse(t["path"])


@app.get("/api/music-pick")
def music_pick(mood: str, avoid: str = ""):
    """Chọn một bài trong thư viện theo nhãn cảm xúc."""
    t = ideas.pick_music(settings_mod.load(), mood, avoid)
    return t or {}


class _NoCacheStatic(StaticFiles):
    """Giao diện luôn được tải bản mới nhất (tránh trình duyệt dùng file JS/CSS cũ sau khi cập nhật tool)."""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/", _NoCacheStatic(directory=str(WEB), html=True), name="web")
