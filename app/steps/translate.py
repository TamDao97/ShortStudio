"""Dịch lời thoại và viết tiêu đề / mô tả / hashtag.

Nhà cung cấp:
- Claude (Anthropic API) — dịch tự nhiên nhất, khuyên dùng.
- Google Cloud Translation API (bản chính thức, cần API key của bạn).
"""
import html
import json
import os
import re
import unicodedata

import requests

from ..errors import UserError, run_cancellable
from . import ollama

LANG_NAMES = {
    "zh": "Chinese", "en": "English", "ko": "Korean", "ja": "Japanese", "th": "Thai",
    "vi": "Vietnamese", "yue": "Cantonese", "ru": "Russian", "es": "Spanish", "fr": "French",
}

# Model hỗ trợ tham số fallbacks phía máy chủ (tự chạy lại trên model dự phòng nếu bị từ chối)
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}

TRANSLATE_SYSTEM = """You translate the spoken lines of short social videos (TikTok / Facebook Reels) into Vietnamese.
Each translated line is shown as an on-screen subtitle and also read aloud by a Vietnamese voiceover, so:
- Write natural, everyday spoken Vietnamese that a Vietnamese viewer would actually say, not a word-for-word rendering.
- Keep lines short and punchy; never make a line longer than its meaning needs.
- Keep the meaning, tone and humor; adapt idioms and internet slang to natural Vietnamese equivalents.
- Chinese personal names: use Hán-Việt readings when that is natural; keep brand and product names as-is.
- The source text comes from speech recognition and may contain mistakes; use context to fix obvious ones.
- Return exactly one translated line per input id, keeping the same ids. Never merge or split lines.
- If a line is only noise, filler or meaningless, return an empty string for it."""

META_SYSTEM = """You write the post text for Vietnamese TikTok / Facebook Reels short videos.
Given what the video says and its original title, write in Vietnamese:
- title: a short hook title, at most 80 characters, that makes people curious without misrepresenting the video.
- caption: one or two short, engaging sentences describing the video (emoji allowed, at most 2).
- hashtags: 4 to 7 hashtags relevant to the topic, each starting with # and without spaces; mix topic tags with common Vietnamese short-video tags.
- hook: a very short text shown big on screen during the first seconds, at most 45 characters, no emoji, no hashtags; it must make viewers want to keep watching."""

_LINES_SCHEMA = {
    "type": "object",
    "properties": {
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "integer"}, "text": {"type": "string"}},
                "required": ["id", "text"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["lines"],
    "additionalProperties": False,
}

_META_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "caption": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "hook": {"type": "string"},
    },
    "required": ["title", "caption", "hashtags", "hook"],
    "additionalProperties": False,
}


# ======================= Chọn nhà cung cấp =======================
def claude_available(api_key: str) -> bool:
    return bool(api_key or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def pick_provider(wanted: str, s: dict) -> str:
    """Trả về 'claude' | 'google' | 'ollama' | 'none' | 'missing' (ưu tiên lựa chọn của người dùng)."""
    if wanted == "none":
        return "none"
    available = {
        "claude": claude_available(s.get("anthropic_api_key", "")),
        "google": bool(s.get("google_api_key")),
        "ollama": ollama.installed(s.get("ollama_url") or ollama.DEFAULT_URL),
    }
    order = [wanted] + [p for p in ("claude", "google", "ollama") if p != wanted]
    return next((p for p in order if available.get(p)), "missing")


MISSING_KEY_MSG = ("Chưa có công cụ dịch. Cách miễn phí: chạy CaiDat.bat để cài Ollama (AI dịch chạy trên máy). "
                   "Hoặc vào ⚙ Cài đặt nhập API key Claude / Google Cloud, rồi bấm Thử lại. "
                   "Nếu video đã là tiếng Việt, chọn \"Không dịch\".")


# ======================= Claude =======================
def _claude_json(api_key: str, model: str, system: str, user: str, schema: dict, effort: str) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    kwargs = dict(
        model=model,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
    )
    try:
        if model in _FALLBACK_MODELS:
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        else:
            resp = client.messages.create(**kwargs)
    except anthropic.AuthenticationError:
        raise UserError("API key Claude không hợp lệ. Kiểm tra lại trong ⚙ Cài đặt.")
    except anthropic.PermissionDeniedError:
        raise UserError("API key Claude không có quyền dùng model này. Đổi model trong ⚙ Cài đặt.")
    except anthropic.NotFoundError:
        raise UserError(f"Không tìm thấy model '{model}'. Đổi model trong ⚙ Cài đặt.")
    except anthropic.RateLimitError:
        raise UserError("Claude đang giới hạn tốc độ hoặc tài khoản hết hạn mức. Thử lại sau ít phút.")
    except anthropic.BadRequestError as e:
        msg = getattr(e, "message", str(e))
        if "credit" in msg.lower() or "balance" in msg.lower():
            raise UserError("Tài khoản Claude hết tiền (credit). Nạp thêm tại console.anthropic.com → Billing.")
        raise UserError(f"Claude từ chối yêu cầu: {msg}")
    except anthropic.APIConnectionError:
        raise UserError("Không kết nối được tới Claude. Kiểm tra mạng Internet.")
    except anthropic.APIStatusError as e:
        raise UserError(f"Claude lỗi máy chủ ({e.status_code}). Thử lại sau.")
    except TypeError as e:
        if "auth" in str(e).lower() or "api_key" in str(e).lower():
            raise UserError(MISSING_KEY_MSG)
        raise

    if resp.stop_reason == "refusal":
        raise UserError("Claude từ chối xử lý nội dung video này.")
    if resp.stop_reason == "max_tokens":
        raise UserError("Lời thoại quá dài cho một lần dịch. Hãy cắt video ngắn hơn.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    return json.loads(text)


_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")


def _translate_batches(lines: list[str], *, json_fn, label: str, batch: int, src_lang: str, title: str, log,
                       on_progress=None) -> list[str]:
    """Dịch theo lô; json_fn(system, user, schema) -> dict. Câu còn sót chữ Trung/Nhật/Hàn được dịch lại một lần."""
    lang = LANG_NAMES.get(src_lang, src_lang or "auto-detect")

    def run(ids: list[int], prev: list[str]) -> dict[int, str]:
        ctx = ""
        if prev:
            ctx = "Previous translated lines, for continuity (do not translate again):\n" + "\n".join(prev[-5:]) + "\n\n"
        payload = json.dumps([{"id": k, "text": lines[k]} for k in ids], ensure_ascii=False)
        user = (f"Original video title: {title or '(none)'}\nSource language: {lang}\nTarget language: Vietnamese\n\n"
                f"{ctx}Lines to translate (JSON):\n{payload}")
        data = json_fn(TRANSLATE_SYSTEM, user, _LINES_SCHEMA)
        got = {}
        for x in data.get("lines", []):
            try:
                k = int(x["id"])
            except (KeyError, TypeError, ValueError):
                continue
            if k in ids:
                got[k] = (x.get("text") or "").strip()
        return got

    out: list[str] = []
    for i in range(0, len(lines), batch):
        ids = list(range(i, min(i + batch, len(lines))))
        log(f"{label} đang dịch câu {i + 1}–{ids[-1] + 1}/{len(lines)}…")
        got = run(ids, out)
        bad = [k for k in ids if k not in got or _CJK.search(got[k])]
        if bad:
            log(f"Dịch lại {len(bad)} câu chưa đạt…")
            got.update({k: v for k, v in run(bad, out).items() if not _CJK.search(v)})
        still = [k for k in ids if k not in got or _CJK.search(got[k])]
        if still:
            log(f"Cảnh báo: {len(still)} câu chưa dịch được (để trống, bạn có thể tự điền ở tab Phụ đề)")
        out += [got.get(k, "") if k not in still else "" for k in ids]
        if on_progress:
            on_progress(min(0.95, len(out) / len(lines)))
    return out


def claude_lines(lines: list[str], *, api_key: str, model: str, src_lang: str, title: str, log, on_progress=None,
                 cancel=None) -> list[str]:
    fn = lambda system, user, schema: run_cancellable(  # noqa: E731
        lambda: _claude_json(api_key, model, system, user, schema, effort="medium"), cancel)
    return _translate_batches(lines, json_fn=fn, label="Claude", batch=60, src_lang=src_lang, title=title, log=log,
                              on_progress=on_progress)


def ollama_lines(lines: list[str], *, url: str, model: str, src_lang: str, title: str, log, on_progress=None,
                 cancel=None) -> list[str]:
    fn = lambda system, user, schema: ollama.chat_json(url, model, system, user, schema, cancel=cancel)  # noqa: E731
    return _translate_batches(lines, json_fn=fn, label=f"AI miễn phí ({model})", batch=20, src_lang=src_lang,
                              title=title, log=log, on_progress=on_progress)


# ======================= Google Cloud Translation (API chính thức) =======================
_GOOGLE_URL = "https://translation.googleapis.com/language/translate/v2"


def google_lines(lines: list[str], *, api_key: str, src_lang: str | None, log) -> list[str]:
    src = {"zh": "zh-CN", "yue": "zh-TW"}.get(src_lang or "", src_lang or "")
    out: list[str] = []
    for i in range(0, len(lines), 100):
        chunk = lines[i:i + 100]
        data = {"q": chunk, "target": "vi", "format": "text"}
        if src:
            data["source"] = src
        try:
            r = requests.post(_GOOGLE_URL, params={"key": api_key}, data=data, timeout=30)
        except requests.RequestException as e:
            raise UserError(f"Không kết nối được Google Translation: {e}")
        if r.status_code != 200:
            try:
                msg = r.json()["error"]["message"]
            except Exception:
                msg = r.text[:200]
            hint = ""
            if r.status_code in (400, 403):
                hint = (" → Kiểm tra API key Google trong ⚙ Cài đặt, và bật \"Cloud Translation API\" "
                        "trong Google Cloud Console cho dự án của key.")
            raise UserError(f"Google Translation lỗi ({r.status_code}): {msg}{hint}")
        out += [html.unescape(t["translatedText"]).strip() for t in r.json()["data"]["translations"]]
    log(f"Đã dịch {len(out)} câu bằng Google Cloud Translation")
    return out


# ======================= Tiêu đề / mô tả / hashtag =======================
def _no_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def _clean_tags(tags) -> list[str]:
    """Hashtag không dấu, không khoảng trắng, không trùng."""
    res = []
    for t in tags or []:
        t = _no_accents(re.sub(r"[\s,.;:!?'\"]+", "", str(t)))
        if not t or t == "#":
            continue
        if not t.startswith("#"):
            t = "#" + t
        if t.lower() not in (x.lower() for x in res):
            res.append(t)
    return res[:8]


def make_meta(*, provider: str, s: dict, source_title: str, lines: list[str], log, cancel=None,
              channel: dict | None = None) -> dict:
    from .. import settings as settings_mod

    tags_default = _clean_tags(((channel or {}).get("hashtags") or s.get("default_hashtags") or "").split())
    if provider in ("claude", "ollama"):
        transcript = "\n".join(t for t in lines if t)[:6000] or "(no speech)"
        user = f"Original title: {source_title or '(none)'}\n\nWhat the video says (Vietnamese):\n{transcript}"
        brief = settings_mod.channel_brief(channel)
        if brief:  # viết đúng chủ đề, giọng văn của kênh
            user = f"The post is for this channel - match its topic and tone:\n{brief}\n\n" + user
        name = "Claude" if provider == "claude" else "AI miễn phí"
        try:
            log(f"{name} đang viết tiêu đề, mô tả, hashtag…")
            if provider == "claude":
                d = run_cancellable(lambda: _claude_json(s.get("anthropic_api_key", ""), s["claude_model"], META_SYSTEM,
                                                         user, _META_SCHEMA, effort="low"), cancel)
            else:
                d = ollama.chat_json(s.get("ollama_url") or ollama.DEFAULT_URL, s.get("ollama_model") or "qwen3:8b",
                                     META_SYSTEM, user, _META_SCHEMA, cancel=cancel)
            if _CJK.search(d.get("title", "") + d.get("caption", "")):
                raise UserError("kết quả còn chữ nước ngoài")
            tags = [t for t in _clean_tags(d.get("hashtags")) if not _CJK.search(t)]
            for t in tags_default:
                if t.lower() not in (x.lower() for x in tags):
                    tags.append(t)
            title = d.get("title", "").strip()[:100]
            hook = d.get("hook", "").strip()
            if not hook or _CJK.search(hook):
                hook = title
            return {"title": title, "caption": d.get("caption", "").strip(), "hashtags": tags, "hook": hook[:70]}
        except UserError as e:
            log(f"Không viết được tiêu đề bằng {name}: {e}")
    # Cách đơn giản: lấy tiêu đề gốc (dịch bằng Google nếu có key)
    clean = re.sub(r"#\S+", "", source_title or "").strip()
    title = clean
    if clean and provider == "google":
        try:
            title = google_lines([clean[:300]], api_key=s.get("google_api_key", ""), src_lang=None, log=lambda *_: None)[0]
        except UserError:
            pass
    if _CJK.search(title or ""):
        title = ""  # tiêu đề gốc chưa dịch được → dùng câu thoại đầu tiên
    first = next((t for t in lines if t), "")
    title = title or first
    return {"title": title[:100], "caption": first[:150] if first != title else "", "hashtags": tags_default,
            "hook": title[:70]}
