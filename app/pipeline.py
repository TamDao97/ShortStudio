"""Chuỗi xử lý cho một video. Mỗi bước lưu kết quả vào thư mục làm việc nên có thể chạy tiếp/xuất lại."""
import json
import re
import shutil
import time
from pathlib import Path

from . import ffmpeg
from . import settings as settings_mod
from .errors import Cancelled, UserError
from .paths import WORK
from .steps import download, ideas, ollama, render, separate, subtitles, textband, transcribe, translate, tts

# (khóa, nhãn, trọng số tiến độ)
STAGES = [
    ("download", "Tải video", 12),
    ("transcribe", "Nhận dạng giọng nói", 28),
    ("translate", "Dịch & viết nội dung", 10),
    ("tts", "Lồng tiếng", 15),
    ("separate", "Tách giọng gốc", 10),
    ("render", "Xuất video", 30),
]


def work_dir(job_id: str) -> Path:
    return WORK / job_id


def load_segments(job_id: str) -> list[dict]:
    p = work_dir(job_id) / "segments.json"
    return json.loads(p.read_text("utf-8")) if p.exists() else []


def save_segments(job_id: str, segs: list[dict]):
    p = work_dir(job_id) / "segments.json"
    p.write_text(json.dumps(segs, ensure_ascii=False, indent=1), "utf-8")


def safe_name(text: str, limit: int = 70) -> str:
    text = re.sub(r"#\S+", "", text or "")
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:limit].strip(" .") or "video"


def compose_post(meta: dict | None, job: dict, o: dict) -> str:
    meta = meta or {}
    parts = []
    if meta.get("title"):
        parts.append(meta["title"])
    if meta.get("caption") and meta.get("caption") != meta.get("title"):
        parts.append(meta["caption"])
    if meta.get("hashtags"):
        parts.append(" ".join(meta["hashtags"]))
    info = job.get("source_info") or {}
    if o.get("credit_source") and (info.get("uploader") or info.get("platform")):
        who = info.get("uploader") or ""
        where = info.get("platform") or ""
        parts.append(f"🎬 Nguồn: {who}{' – ' if who and where else ''}{where}")
    return "\n\n".join(parts)


def write_outputs_text(job: dict, o: dict):
    out = job.get("output") or {}
    if out.get("txt"):
        Path(out["txt"]).write_text(compose_post(job.get("meta"), job, o) + "\n", "utf-8")


SYLLABLES_PER_SEC = 3.0  # tốc độ đọc của giọng AI tiếng Việt ở tốc độ +0%


def script_segments(text: str, rate: int = 10, start: float = 0.4) -> list[dict]:
    """Chia lời thoại tự viết thành câu (theo dấu câu / xuống dòng), ước lượng thời điểm đọc nối tiếp nhau."""
    parts = []
    for line in re.split(r"\n+", text or ""):
        for sent in re.split(r"(?<=[.!?…])\s+", line.strip()):
            sent = sent.strip()
            # câu quá dài → ngắt ở dấu phẩy để phụ đề không quá nhiều dòng
            while len(sent) > 110 and "," in sent[30:100]:
                cut = sent.rfind(",", 30, 100) + 1
                parts.append(sent[:cut].strip())
                sent = sent[cut:].strip()
            if sent:
                parts.append(sent)
    speed = SYLLABLES_PER_SEC * (1 + rate / 100)
    segs, t = [], start
    for k, sent in enumerate(parts):
        dur = max(0.8, len(sent.split()) / speed + 0.2)
        segs.append({"id": k, "start": round(t, 3), "end": round(t + dur, 3), "src": "", "text": sent, "narr": True})
        t += dur + 0.25
    return segs


def is_narration(segs: list[dict]) -> bool:
    return bool(segs) and all(x.get("narr") for x in segs)


def overlay_title(job: dict, o: dict) -> str:
    """Chữ tiêu đề hiện trên video (hook do AI viết, hoặc tiêu đề) + "Phần k" nếu là đoạn cắt từ video dài."""
    meta = job.get("meta") or {}
    text = (meta.get("hook") or meta.get("title") or "").strip()
    part = (job.get("source") or {}).get("part")
    if part and o.get("part_label", True):
        text = f"{text} (Phần {part})" if text else f"Phần {part}"
    return text


def next_part(job: dict, o: dict) -> int | None:
    src = job.get("source") or {}
    part, parts = src.get("part"), src.get("parts")
    if o.get("part_label", True) and part and parts and part < parts:
        return part + 1
    return None


def _cut_clip(job: dict, wd: Path, ctx) -> Path:
    """Đoạn cắt từ video dài: cắt chính xác từ video gốc, lấy luôn phụ đề đã dịch + vị trí chữ gốc."""
    info = job["source"]
    parent = info["parent"]
    psrc = download.find_source(work_dir(parent))
    if psrc is None:
        raise UserError("Video gốc của đoạn này đã bị xóa khỏi danh sách nên không cắt được nữa.")
    a, b = float(info["start"]), float(info["end"])
    ctx.update(stage_label="Cắt đoạn từ video gốc")
    ctx.log(f"Đang cắt đoạn {a:.1f}s – {b:.1f}s từ video gốc…")
    tmp = wd / "clip_tmp.mp4"
    ffmpeg.run(["-ss", f"{a:.3f}", "-i", str(psrc), "-t", f"{b - a:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "256k", str(tmp)],
               duration=b - a, on_progress=ctx.progress, cancel=ctx.cancel)
    src = wd / "source.mp4"
    tmp.replace(src)
    pwd = work_dir(parent)
    if (pwd / "segments.json").exists():
        segs = []
        for x in load_segments(parent):
            s0, s1 = float(x["start"]), float(x["end"])
            overlap = min(s1, b) - max(s0, a)
            if overlap <= 0 or overlap < 0.5 * (s1 - s0):
                continue
            segs.append({"id": len(segs), "start": round(max(0.0, s0 - a), 3), "end": round(min(b, s1) - a, 3),
                         "src": x.get("src", ""), "text": x.get("text", "")})
        if segs:
            save_segments(job["id"], segs)
            ctx.log(f"Dùng lại {len(segs)} câu đã dịch của video gốc")
        else:
            (wd / "transcript.json").write_text(json.dumps({"language": None, "segments": []}), "utf-8")
    if (pwd / "textband.json").exists():
        shutil.copy2(pwd / "textband.json", wd / "textband.json")
    return src


def _free_ai_ram(s: dict):
    """Nhả AI dịch (Qwen3 ~5–6 GB) khỏi RAM trước các bước nặng, tránh máy ít RAM phải dùng ổ cứng làm RAM."""
    ollama.unload_all(s.get("ollama_url") or ollama.DEFAULT_URL)


def _find_band(src: Path, media: dict, segs: list[dict], wd: Path, o: dict, ctx) -> dict | None:
    """Vị trí phụ đề gốc in sẵn trên hình (OCR), lưu đệm ở textband.json."""
    if not (o.get("cover_orig_subs") and o.get("cover_mode", "auto") == "auto"):
        return None
    tb_file = wd / "textband.json"
    if tb_file.exists():
        return json.loads(tb_file.read_text("utf-8"))
    detected = None
    ctx.update(stage_label="Tìm phụ đề gốc trên hình")
    ctx.log("Đang tìm vị trí phụ đề gốc trên hình (OCR)…")
    try:
        detected = textband.find(src, media["duration"], segs, ctx.log, cancel=ctx.cancel)
        tb_file.write_text(json.dumps(detected), "utf-8")
    except Cancelled:
        raise
    except Exception as e:  # OCR lỗi thì vẫn xuất video, chỉ không làm mờ
        ctx.log(f"Không tìm được vị trí phụ đề gốc: {e}")
    finally:
        textband.release()  # nhả mô hình OCR khỏi RAM
    if not detected:
        ctx.log("Không thấy phụ đề in sẵn trên hình → không làm mờ")
    return detected


def run(job: dict, ctx) -> str:
    s = settings_mod.load()
    o = {**settings_mod.DEFAULT_OPTIONS, **(job.get("options") or {})}
    wd = work_dir(job["id"])
    wd.mkdir(parents=True, exist_ok=True)

    # ---------- 1. Nguồn video ----------
    ctx.stage("download")
    src = download.find_source(wd)
    if src is None:
        source = job["source"]
        if source["type"] == "clip":
            src = _cut_clip(job, wd, ctx)
        elif source["type"] == "url":
            cookies = settings_mod.cookies_path(s)
            src, info = download.fetch(source["url"], wd, cookies=str(cookies) if cookies else None,
                                       on_progress=ctx.progress, cancel=ctx.cancel, log=ctx.log)
            ctx.update(source_info=info, title=info.get("title") or job.get("title"))
            job["source_info"] = info
        else:
            p = Path(source["path"])
            if not p.exists():
                raise UserError("Không tìm thấy file video đã chọn.")
            src = wd / ("source" + (p.suffix.lower() or ".mp4"))
            ctx.log(f"Đang chép file: {p.name}")
            shutil.copy2(p, src)
            info = {"title": Path(source.get("name") or p.name).stem, "uploader": "", "platform": "", "webpage_url": ""}
            ctx.update(source_info=info)
            job["source_info"] = info
    ctx.progress(1)
    media = ffmpeg.probe(src)
    if media["duration"] <= 0:
        raise UserError("Không đọc được thời lượng video (file có thể bị hỏng).")
    ctx.log(f"Video gốc: {media['width']}x{media['height']}, {media['duration']:.1f}s, "
            f"{'có' if media['has_audio'] else 'KHÔNG có'} âm thanh")
    if media["duration"] > 600:
        ctx.log("Lưu ý: video dài hơn 10 phút, xử lý sẽ lâu hơn")
    thumb = wd / "thumb.jpg"
    if not thumb.exists():
        ffmpeg.snapshot(src, thumb, at=min(1.0, media["duration"] / 2), width=360)
        ctx.update(has_thumb=thumb.exists())

    info = job.get("source_info") or {}
    src_title = info.get("title") or job.get("title") or ""
    provider = translate.pick_provider(o["translate"], s)
    if provider not in (o["translate"], "missing"):
        names = {"claude": "Claude", "google": "Google Cloud", "ollama": "Ollama (miễn phí)"}
        ctx.log(f"Cách dịch đã chọn chưa sẵn sàng → dùng {names.get(provider, provider)}")

    # ---------- 2. Nhận dạng giọng nói ----------
    need_text = bool(o["subtitles"] or o["dub"])
    segs = load_segments(job["id"])
    if not segs and job.get("script"):  # lời thoại tự viết (vd. sau khi bấm "làm lại từ đầu")
        segs = script_segments(job["script"], int(o["voice_rate"]))
        save_segments(job["id"], segs)
    src_lang = None
    if need_text and not segs and media["has_audio"]:
        ctx.stage("transcribe")
        tr_file = wd / "transcript.json"
        if tr_file.exists():
            tr = json.loads(tr_file.read_text("utf-8"))
        else:
            wav = wd / "audio16k.wav"
            ctx.log("Đang tách âm thanh…")
            ffmpeg.run(["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)],
                       cancel=ctx.cancel)
            lang = None if o["source_lang"] == "auto" else o["source_lang"]
            _free_ai_ram(s)  # AI dịch của video trước có thể còn nằm trong RAM
            tr = transcribe.run(wav, lang=lang, model_name=s.get("whisper_model", "large-v3-turbo"),
                                threads=int(s.get("cpu_threads") or 0), on_progress=ctx.progress,
                                cancel=ctx.cancel, log=ctx.log)
            tr_file.write_text(json.dumps(tr, ensure_ascii=False, indent=1), "utf-8")
            wav.unlink(missing_ok=True)
            transcribe.release()  # nhả ~1,5 GB RAM cho AI dịch / xem hình
        src_lang = tr.get("language")
        ctx.log(f"Nhận dạng được {len(tr['segments'])} câu thoại")

        # ---------- 3. Dịch ----------
        ctx.stage("translate")
        lines = [x["text"] for x in tr["segments"]]
        if not lines:
            ctx.log("Không có lời thoại → bỏ qua phụ đề và lồng tiếng")
            texts = []
        elif provider == "none" or src_lang == "vi":
            texts = lines
        elif provider == "claude":
            texts = translate.claude_lines(lines, api_key=s.get("anthropic_api_key", ""), model=s["claude_model"],
                                           src_lang=src_lang, title=src_title, log=ctx.log, cancel=ctx.cancel)
        elif provider == "google":
            texts = translate.google_lines(lines, api_key=s.get("google_api_key", ""), src_lang=src_lang, log=ctx.log)
        elif provider == "ollama":
            url, model = s.get("ollama_url") or ollama.DEFAULT_URL, ollama.text_model(s)
            if model != (s.get("ollama_model") or "qwen3:8b"):
                ctx.log(f"Máy có {ollama.total_ram_gb():.0f} GB RAM → dùng {model} cho nhẹ "
                        f"(tắt được trong ⚙ Cài đặt)")
            ollama.ensure_model(url, model, log=ctx.log, on_progress=ctx.progress, cancel=ctx.cancel)
            t0 = time.time()
            texts = translate.ollama_lines(lines, url=url, model=model, src_lang=src_lang, title=src_title,
                                           log=ctx.log, on_progress=ctx.progress, cancel=ctx.cancel)
            ctx.log(f"Dịch xong sau {time.time() - t0:.0f}s")
        else:
            raise UserError(translate.MISSING_KEY_MSG)
        segs = [{"id": i, "start": x["start"], "end": x["end"], "src": x["text"], "text": t}
                for i, (x, t) in enumerate(zip(tr["segments"], texts))]
        save_segments(job["id"], segs)
        ctx.progress(0.7)
    elif need_text and not media["has_audio"]:
        ctx.log("Video không có âm thanh → bỏ qua phụ đề và lồng tiếng")

    # ---------- Nội dung đăng (tiêu đề / mô tả / hashtag) ----------
    if not job.get("meta"):
        ctx.stage("translate")
        if o.get("auto_meta", True):
            meta = translate.make_meta(provider=provider, s=s, source_title=src_title,
                                       lines=[x["text"] for x in segs], log=ctx.log, cancel=ctx.cancel,
                                       channel=settings_mod.channel(s, o.get("channel")))
        else:
            meta = {"title": safe_name(src_title, 100), "caption": "", "hashtags": []}
        hook = (job.get("source") or {}).get("hook")
        if hook:  # đoạn do AI chọn đã có sẵn câu hook
            meta["hook"] = hook
        ctx.update(meta=meta)
        job["meta"] = meta
        ctx.progress(1)

    # ---------- Video không lời: AI xem hình, gợi ý sẵn 3 phương án (lời bình, hook, caption, nhạc) ----------
    has_speech = any(not x.get("narr") and (x.get("text") or "").strip() for x in segs)
    if o.get("review") and o.get("auto_ideas", True) and not has_speech and not job.get("ideas") \
            and not job.get("approved") and not o.get("pick_clips"):
        ctx.update(stage_label="AI đang xem video & nghĩ ý tưởng")
        try:
            res = ideas.generate(src=src, media=media, o=o, s=s, segs=segs, title=src_title, log=ctx.log,
                                 cancel=ctx.cancel)
            ctx.update(ideas=res)
            job["ideas"] = res
        except Cancelled:
            raise
        except Exception as e:  # gợi ý lỗi thì vẫn cho chỉnh sửa / xuất bình thường
            ctx.log(f"Chưa gợi ý được ý tưởng: {e}")

    if provider == "ollama" or o.get("auto_ideas", True):
        _free_ai_ram(s)  # dịch / viết nội dung xong → nhả AI cho xem trước, tách giọng, xuất video

    # ---------- Dừng để chọn đoạn cắt (video dài) ----------
    if o.get("pick_clips") and not job.get("approved") and job["source"]["type"] != "clip":
        ctx.log("Đã dịch xong. Đang chờ bạn chọn đoạn cần cắt (nút \"✂ Chọn đoạn cắt\")")
        return "clips"

    # ---------- Dừng để duyệt ----------
    if o.get("review") and not job.get("approved"):
        # tìm sẵn vùng chữ gốc để khung xem trước hiện đúng như video sẽ xuất
        _find_band(src, media, segs, wd, o, ctx)
        ctx.log("Đã chuẩn bị xong. Chỉnh phụ đề, hook, bố cục trên khung xem trước rồi bấm \"✅ Xuất video\"")
        return "review"

    # ---------- 4. Lồng tiếng ----------
    voice_wav, placements, word_times = None, None, None
    if o["dub"] and any((x.get("text") or "").strip() for x in segs):
        ctx.stage("tts")
        voice_wav, placements, word_times = tts.build_voice_track(segs, voice=o["voice"], rate=int(o["voice_rate"]),
                                                      total=media["duration"], wd=wd, on_progress=ctx.progress,
                                                      cancel=ctx.cancel, log=ctx.log,
                                                      pitch=int(o.get("voice_pitch", 0)))

    # ---------- Tách giọng gốc, giữ nhạc nền + tiếng động ----------
    bg_wav = None
    narration = is_narration(segs)
    if narration:
        # lời thoại tự viết trên video không lời: tiếng gốc chỉ là nhạc → giữ ở mức nhạc nền, không cần tách giọng
        o = {**o, "orig_volume": o.get("bg_volume", 70)}
        if voice_wav:
            ctx.log("Lồng tiếng theo lời thoại bạn tự viết")
    if voice_wav and o.get("remove_vocals") and not narration and not o.get("mute_orig") \
            and media["has_audio"] and o.get("bg_volume", 70) > 0:
        inst = wd / "instrumental.wav"
        if not inst.exists():
            ctx.stage("separate")
            try:
                separate.run(src, inst, on_progress=ctx.progress, cancel=ctx.cancel, log=ctx.log)
            except Cancelled:
                raise
            except Exception as e:  # tách lỗi thì vẫn xuất video với tiếng gốc để nhỏ
                ctx.log(f"Không tách được giọng gốc ({e}) → dùng tiếng gốc ở mức {o.get('orig_volume', 15)}%")
        if inst.exists():
            bg_wav = inst

    # ---------- 5. Tìm phụ đề gốc trên hình + phụ đề Việt + xuất video ----------
    ctx.stage("render")
    detected = _find_band(src, media, segs, wd, o, ctx)
    cover = render.cover_band(o, detected)

    ass_name = None
    title_text = overlay_title(job, o) if o.get("title_mode", "off") != "off" else ""
    nxt = next_part(job, o)
    if (o["subtitles"] and segs) or title_text or nxt:
        W, H = render.output_size(media, o["frame"])
        n = subtitles.write_ass(wd / "subs.ass", segs if o["subtitles"] else [], placements, W, H, o,
                                total=media["duration"], bottom_px=render.sub_bottom_px(o, cover, media),
                                words=word_times, title=title_text, next_part=nxt)
        ass_name = "subs.ass" if n else None
    tmp = wd / "render.mp4"
    render.render(src, media, o, s, wd, voice_wav, ass_name, tmp, cover=cover, bg_wav=bg_wav,
                  on_progress=ctx.progress, cancel=ctx.cancel, log=ctx.log)

    prev = (job.get("output") or {}).get("video")
    if prev and Path(prev).parent.exists():
        final = Path(prev)
    else:
        out_dir = settings_mod.output_dir(s) / time.strftime("%Y-%m-%d")
        out_dir.mkdir(parents=True, exist_ok=True)
        title = (job.get("meta") or {}).get("title") or src_title
        final = out_dir / f"{safe_name(title)}_{job['id'][:6]}.mp4"
    if final.exists():
        final.unlink()
    shutil.move(str(tmp), str(final))
    cover = final.with_suffix(".jpg")
    ffmpeg.snapshot(final, cover, at=media["duration"] * 0.3)
    output = {"video": str(final), "cover": str(cover), "txt": str(final.with_suffix(".txt"))}
    job["output"] = output
    ctx.update(output=output)
    write_outputs_text(job, o)
    ctx.log(f"Hoàn tất: {final}")
    return "done"
