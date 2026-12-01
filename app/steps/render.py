"""Dựng video cuối: làm mờ phụ đề gốc, chuyển khung 9:16, logo, phụ đề, trộn âm thanh."""
import os
from pathlib import Path

from .. import ffmpeg
from ..paths import FONTS


def output_size(media: dict, frame: str) -> tuple[int, int]:
    if frame in ("fill_blur", "crop"):
        return 1080, 1920
    w, h = media["width"] or 1080, media["height"] or 1920
    mw, mh = (1920, 1080) if w >= h else (1080, 1920)
    f = min(mw / w, mh / h)
    return int(w * f) // 2 * 2, int(h * f) // 2 * 2


def map_y(frac: float, media: dict, frame: str) -> float:
    """Đổi vị trí dọc (tỉ lệ 0..1 trên video gốc) sang pixel trên video xuất ra."""
    W, H = output_size(media, frame)
    w, h = media["width"] or W, media["height"] or H
    if frame == "crop":
        s = max(W / w, H / h)
        return frac * h * s - (h * s - H) / 2
    if frame == "fill_blur":
        s = min(W / w, H / h)
        return (H - h * s) / 2 + frac * h * s
    return frac * H


def source_rect(media: dict, frame: str) -> tuple[float, float, float, float]:
    """Vị trí (x, y, rộng, cao) của hình video gốc trên khung xuất ra."""
    W, H = output_size(media, frame)
    w, h = media["width"] or W, media["height"] or H
    if frame == "keep":
        return 0.0, 0.0, float(W), float(H)
    s = max(W / w, H / h) if frame == "crop" else min(W / w, H / h)
    return (W - w * s) / 2, (H - h * s) / 2, w * s, h * s


def cover_band(o: dict, detected: dict | None) -> dict | None:
    """Dải cần làm mờ (tỉ lệ trên video gốc): tự tìm, hoặc theo thanh trượt nếu chọn chỉnh tay."""
    if not o.get("cover_orig_subs"):
        return None
    if o.get("cover_mode", "auto") == "auto":
        return detected
    h = max(0.02, min(0.5, o.get("cover_h", 14) / 100))
    return {"y": max(0.0, min(1.0 - h, o.get("cover_y", 74) / 100)), "h": h}


def sub_bottom_px(o: dict, cover: dict | None, media: dict) -> float | None:
    """Mép dưới phụ đề Việt khi đặt vào chỗ phụ đề gốc (None = theo "khoảng cách tới đáy")."""
    if cover and o.get("sub_on_cover", True):
        return map_y(cover["y"] + cover["h"], media, o.get("frame", "fill_blur"))
    return None


def _fontsdir_rel(wd: Path) -> str:
    try:
        rel = os.path.relpath(FONTS, wd)
    except ValueError:  # khác ổ đĩa
        rel = str(FONTS).replace(":", "\\:")
    return rel.replace("\\", "/")


def logo_margins(W: int, H: int) -> tuple[int, int, int]:
    return int(W * 0.04), int(H * 0.07), int(H * 0.18)


def logo_xy(o: dict, W: int, H: int) -> str:
    m, top, bottom = logo_margins(W, H)
    return {
        "top_left": f"{m}:{top}",
        "top_right": f"main_w-overlay_w-{m}:{top}",
        "bottom_left": f"{m}:main_h-overlay_h-{bottom}",
        "bottom_right": f"main_w-overlay_w-{m}:main_h-overlay_h-{bottom}",
    }.get(o.get("logo_pos"), f"main_w-overlay_w-{m}:{top}")


def video_graph(media: dict, o: dict, wd: Path, ass_name: str | None, cover: dict | None, *, n_in: int = 1,
                time_offset: float | None = None, log=None) -> tuple[list, list, int]:
    """Chuỗi lọc hình (nguồn là [0:v]) → nhãn [vout]. Trả về (input thêm, chuỗi lọc, số input)."""
    W, H = output_size(media, o.get("frame", "fill_blur"))
    inputs: list = []
    chains = []
    cur = "[0:v]"
    if time_offset is not None:
        # xem trước: coi khung hình đang lấy là giây thứ time_offset để phụ đề / tiêu đề hiện đúng
        chains.append(f"{cur}setpts=PTS-STARTPTS+{time_offset:.3f}/TB[vts]")
        cur = "[vts]"

    # 1) Làm mờ dải phụ đề gốc (tọa độ theo video nguồn). Thu nhỏ 12 lần rồi phóng lại → chữ không thể đọc được.
    if cover:
        sw, sh = int(media["width"]) // 2 * 2, int(media["height"]) // 2 * 2
        by = int(sh * cover["y"]) // 2 * 2
        bh = min(max(8, int(sh * cover["h"]) // 2 * 2), sh - by)
        bx = int(sw * cover.get("x", 0.0)) // 2 * 2
        bw = min(max(16, int(sw * cover.get("w", 1.0)) // 2 * 2), sw - bx)
        chains.append(
            f"{cur}split=2[cv0][cv1];"
            f"[cv1]crop={bw}:{bh}:{bx}:{by},scale={max(2, bw // 12)}:{max(2, bh // 12)}:flags=area,"
            f"scale={bw}:{bh}:flags=bicubic,gblur=sigma=6[cvb];"
            f"[cv0][cvb]overlay={bx}:{by}[vcov]"
        )
        cur = "[vcov]"
        if log:
            log(f"Làm mờ phụ đề gốc ở {cover['y'] * 100:.0f}–{(cover['y'] + cover['h']) * 100:.0f}% chiều cao")

    # 2) Khung hình
    frame = o.get("frame", "fill_blur")
    if frame == "crop":
        chains.append(f"{cur}scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1[vfr]")
    elif frame == "keep":
        chains.append(f"{cur}scale={W}:{H}:flags=lanczos,setsar=1[vfr]")
    else:
        chains.append(
            f"{cur}split=2[bg0][fg0];"
            f"[bg0]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,gblur=sigma=10,"
            f"scale={W}:{H},eq=brightness=-0.08:saturation=1.15[bg1];"
            f"[fg0]scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos[fg1];"
            f"[bg1][fg1]overlay=(W-w)/2:(H-h)/2,setsar=1[vfr]"
        )
    cur = "[vfr]"

    # 3) Logo
    logo = o.get("logo") or ""
    if logo and Path(logo).exists():
        inputs += ["-i", logo]
        lw = max(16, int(W * o.get("logo_size", 16) / 100) // 2 * 2)
        op = max(0.05, min(1.0, o.get("logo_opacity", 90) / 100))
        chains.append(f"[{n_in}:v]scale={lw}:-1,format=rgba,colorchannelmixer=aa={op:.2f}[lg]")
        chains.append(f"{cur}[lg]overlay={logo_xy(o, W, H)}[vlg]")
        cur = "[vlg]"
        n_in += 1

    # 4) Phụ đề + tiêu đề
    if ass_name:
        chains.append(f"{cur}subtitles=filename={ass_name}:fontsdir={_fontsdir_rel(wd)}[vsub]")
        cur = "[vsub]"
    chains.append(f"{cur}format=yuv420p[vout]")
    return inputs, chains, n_in


def render(src: Path, media: dict, o: dict, s: dict, wd: Path, voice_wav: Path | None, ass_name: str | None,
           out: Path, *, cover: dict | None = None, bg_wav: Path | None = None, on_progress, cancel, log):
    """Xuất video cuối. bg_wav = nhạc nền gốc đã tách bỏ giọng nói (dùng thay tiếng gốc khi lồng tiếng)."""
    W, H = output_size(media, o.get("frame", "fill_blur"))
    dur = media["duration"]
    fps = media.get("fps") or 30
    out_fps = 30 if fps < 20 else min(int(round(fps)), 60)

    extra, chains, n_in = video_graph(media, o, wd, ass_name, cover, log=log)
    inputs = ["-i", str(src), *extra]

    # 5) Âm thanh
    fmt = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    bg = []  # nền: tiếng gốc (hoặc nhạc nền gốc đã tách giọng) + nhạc nền chèn thêm
    if o.get("mute_orig"):
        log("Tắt âm thanh gốc của video")
    elif bg_wav and voice_wav:
        inputs += ["-i", str(bg_wav)]
        vol = o.get("bg_volume", 70) / 100
        if vol > 0:
            chains.append(f"[{n_in}:a]{fmt},volume={vol:.3f}[a_orig]")
            bg.append("[a_orig]")
        n_in += 1
    elif media.get("has_audio"):
        vol = (o.get("orig_volume", 15) / 100) if voice_wav else 1.0
        if vol > 0:
            chains.append(f"[0:a]{fmt},volume={vol:.3f}[a_orig]")
            bg.append("[a_orig]")
    music = o.get("music") or ""
    if music and Path(music).exists() and o.get("music_volume", 12) > 0:
        inputs += ["-stream_loop", "-1", "-i", music]
        chains.append(f"[{n_in}:a]{fmt},volume={o.get('music_volume', 12) / 100:.3f}[a_bgm]")
        bg.append("[a_bgm]")
        n_in += 1
    voice = None
    if voice_wav:
        inputs += ["-i", str(voice_wav)]
        chains.append(f"[{n_in}:a]{fmt},volume=1.0[a_voice]")
        voice = "[a_voice]"
        n_in += 1

    if len(bg) > 1:
        chains.append(f"{''.join(bg)}amix=inputs={len(bg)}:duration=longest:normalize=0[a_bg]")
        bg = ["[a_bg]"]
    if voice and bg and o.get("duck", True):
        # Tự hạ nền khi giọng đọc cất lên, nâng lại khi im lặng
        chains.append(f"{voice}asplit=2[av1][av2]")
        chains.append(f"{bg[0]}[av2]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=400[a_duck]")
        bg, voice = ["[a_duck]"], "[av1]"
    alabels = bg + ([voice] if voice else [])
    if not alabels:
        inputs += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        chains.append(f"[{n_in}:a]anull[aout]")
        n_in += 1
    else:
        if len(alabels) > 1:
            chains.append(f"{''.join(alabels)}amix=inputs={len(alabels)}:duration=longest:normalize=0[amix]")
            amain = "[amix]"
        else:
            amain = alabels[0]
        chains.append(f"{amain}loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")

    args = [
        *inputs,
        "-filter_complex", ";".join(chains),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", s.get("x264_preset", "medium"), "-crf", str(s.get("crf", 20)),
        "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(out_fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        "-t", f"{dur:.3f}",
        str(out),
    ]
    log(f"Đang xuất video {W}x{H} @ {out_fps}fps…")
    ffmpeg.run(args, duration=dur, on_progress=on_progress, cancel=cancel, cwd=str(wd))


def preview_frame(src: Path | None, media: dict, o: dict, wd: Path, ass_name: str | None, cover: dict | None,
                  out: Path, *, at: float, time_offset: float = 1.0, width: int = 540):
    """Một khung hình xem trước với đầy đủ làm mờ, khung, logo, phụ đề, tiêu đề."""
    extra, chains, _ = video_graph(media, o, wd, ass_name, cover, time_offset=time_offset)
    chains.append(f"[vout]scale={width}:-2[vprev]")
    if src is None:
        w, h = media["width"], media["height"]
        first = ["-f", "lavfi", "-i", f"gradients=s={w}x{h}:c0=0x39415a:c1=0x1c2130:x0=0:y0=0:x1={w}:y1={h}:d=1"]
    else:
        first = ["-ss", f"{max(0.0, at):.3f}", "-i", str(src)]
    ffmpeg.run([*first, *extra, "-filter_complex", ";".join(chains), "-map", "[vprev]", "-frames:v", "1",
                "-q:v", "3", str(out)], cwd=str(wd))
