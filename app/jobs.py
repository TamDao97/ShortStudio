"""Hàng đợi công việc: chạy lần lượt từng video ở luồng nền, lưu trạng thái ra đĩa."""
import copy
import json
import queue
import shutil
import threading
import time
import traceback
import uuid
from pathlib import Path

from . import pipeline
from .errors import Cancelled, UserError
from .paths import DATA

JOBS_FILE = DATA / "jobs.json"
STAGE_INDEX = {k: i for i, (k, _, _) in enumerate(pipeline.STAGES)}
STAGE_LABEL = {k: lbl for k, lbl, _ in pipeline.STAGES}
TOTAL_W = sum(w for _, _, w in pipeline.STAGES)

SUMMARY_KEYS = ("id", "created", "status", "stage", "stage_label", "progress", "error", "title",
                "source", "meta", "output", "rev", "has_thumb", "source_info", "await_clips")


class Ctx:
    """Đối tượng pipeline dùng để báo tiến độ / ghi log / cập nhật công việc."""

    def __init__(self, mgr: "JobManager", jid: str, cancel: threading.Event):
        self.mgr, self.jid, self.cancel = mgr, jid, cancel
        self._stage = None
        self._last = 0.0

    def log(self, msg: str):
        self.mgr._log(self.jid, msg)

    def stage(self, key: str):
        self._stage = key
        idx = STAGE_INDEX[key]
        base = sum(w for _, _, w in pipeline.STAGES[:idx])
        self.mgr._set(self.jid, stage=key, stage_label=STAGE_LABEL[key], progress=round(100 * base / TOTAL_W, 1))

    def progress(self, frac: float):
        if not self._stage:
            return
        now = time.time()
        if frac < 1 and now - self._last < 0.4:
            return
        self._last = now
        idx = STAGE_INDEX[self._stage]
        base = sum(w for _, _, w in pipeline.STAGES[:idx])
        w = pipeline.STAGES[idx][2]
        pct = 100 * (base + w * max(0.0, min(1.0, frac))) / TOTAL_W
        self.mgr._set(self.jid, _soft=frac < 1, progress=round(pct, 1),
                      stage_label=f"{STAGE_LABEL[self._stage]} {int(frac * 100)}%" if frac < 1 else STAGE_LABEL[self._stage])

    def update(self, **fields):
        self.mgr._set(self.jid, **fields)


class JobManager:
    def __init__(self):
        self.lock = threading.RLock()
        self.jobs: dict[str, dict] = {}
        self.order: list[str] = []
        self.q: "queue.Queue[str]" = queue.Queue()
        self.cancels: dict[str, threading.Event] = {}
        self._dirty = False
        self._soft_dirty = False  # chỉ đổi % tiến độ: không cần ghi đĩa ngay
        self._last_save = 0.0
        self._load()

    # ---------- lưu / nạp ----------
    def _load(self):
        if not JOBS_FILE.exists():
            return
        try:
            data = json.loads(JOBS_FILE.read_text("utf-8"))
        except Exception:
            return
        for j in data:
            self.jobs[j["id"]] = j
            self.order.append(j["id"])
            if j.get("status") in ("queued", "running"):
                j["status"] = "queued"
                j["stage_label"] = "Đang chờ (tiếp tục sau khi mở lại tool)"
                self.q.put(j["id"])

    def _save_loop(self):
        while True:
            time.sleep(1.0)
            if not (self._dirty or (self._soft_dirty and time.time() - self._last_save > 10)):
                continue
            with self.lock:
                self._dirty = self._soft_dirty = False
                self._last_save = time.time()
                data = [self.jobs[i] for i in self.order if i in self.jobs]
                text = json.dumps(data, ensure_ascii=False)
            tmp = JOBS_FILE.with_suffix(".tmp")
            try:
                tmp.write_text(text, "utf-8")
                tmp.replace(JOBS_FILE)
            except OSError:
                self._dirty = True

    def start(self):
        threading.Thread(target=self._save_loop, daemon=True).start()
        threading.Thread(target=self._worker, daemon=True).start()

    # ---------- tiện ích nội bộ ----------
    def _set(self, jid, _soft=False, **fields):
        with self.lock:
            j = self.jobs.get(jid)
            if j:
                j.update(fields)
                if _soft:
                    self._soft_dirty = True
                else:
                    self._dirty = True

    def _log(self, jid, msg):
        with self.lock:
            j = self.jobs.get(jid)
            if j:
                j.setdefault("logs", []).append([time.strftime("%H:%M:%S"), str(msg)])
                j["logs"] = j["logs"][-300:]
                self._dirty = True

    # ---------- API ----------
    def create(self, source: dict, options: dict, *, source_info: dict | None = None, after: str | None = None) -> dict:
        """Tạo công việc. after = id công việc đứng ngay trước nó trong danh sách (dùng cho các đoạn cắt)."""
        jid = uuid.uuid4().hex[:12]
        title = source.get("name") or source.get("url") or "video"
        job = {
            "id": jid, "created": time.time(), "source": source, "options": options,
            "status": "queued", "stage": "", "stage_label": "Đang chờ", "progress": 0, "error": None,
            "title": title, "source_info": copy.deepcopy(source_info or {}), "meta": None, "output": None, "logs": [],
            "rev": 0, "approved": False, "has_thumb": False, "await_clips": False,
        }
        with self.lock:
            self.jobs[jid] = job
            pos = self.order.index(after) if after in self.order else -1
            self.order.insert(pos, jid) if pos >= 0 else self.order.insert(0, jid)
            self._dirty = True
        self.q.put(jid)
        return job

    def seen_url(self, url: str) -> bool:
        with self.lock:
            return any((j.get("source") or {}).get("url") == url for j in self.jobs.values())

    def list(self) -> list[dict]:
        with self.lock:
            return [{k: copy.deepcopy(self.jobs[i].get(k)) for k in SUMMARY_KEYS} for i in self.order if i in self.jobs]

    def get(self, jid) -> dict | None:
        with self.lock:
            j = self.jobs.get(jid)
            return copy.deepcopy(j) if j else None

    def _requeue(self, jid, **fields):
        with self.lock:
            j = self.jobs.get(jid)
            if not j:
                return False
            if j["status"] in ("queued", "running"):
                return True
            j.update(status="queued", error=None, stage="", stage_label="Đang chờ", progress=0, **fields)
            self._dirty = True
        self.q.put(jid)
        return True

    def retry(self, jid):
        return self._requeue(jid)

    def restart(self, jid):
        """Làm lại từ đầu (giữ video gốc đã tải)."""
        self.cancel(jid)
        wd = pipeline.work_dir(jid)
        for name in ("transcript.json", "segments.json", "voice.wav", "subs.ass", "render.mp4", "textband.json"):
            (wd / name).unlink(missing_ok=True)
        return self._requeue(jid, meta=None, approved=False, ideas=None)

    # Tùy chọn chỉ ảnh hưởng tới bước nhận dạng/dịch — không đổi khi xuất lại (phụ đề đã dịch được giữ nguyên)
    _FIXED_ON_RERENDER = ("source_lang", "translate", "auto_meta")

    def rerender(self, jid, options: dict | None = None):
        """Xuất lại video sau khi sửa phụ đề / duyệt; có thể kèm tùy chọn mới (phụ đề, giọng, khung, làm mờ…)."""
        if options:
            with self.lock:
                j = self.jobs.get(jid)
                if j and j["status"] not in ("queued", "running"):
                    new = {k: v for k, v in options.items() if k not in self._FIXED_ON_RERENDER}
                    j["options"] = {**(j.get("options") or {}), **new}
                    self._dirty = True
        return self._requeue(jid, approved=True, await_clips=False)

    def cancel(self, jid):
        with self.lock:
            j = self.jobs.get(jid)
            if not j:
                return False
            if j["status"] == "queued":
                j.update(status="canceled", stage_label="Đã hủy")
                self._dirty = True
            ev = self.cancels.get(jid)
            if ev:
                ev.set()
                if j["status"] == "running":
                    j["stage_label"] = "Đang dừng…"
                    self._dirty = True
        return True

    def delete(self, jid, remove_outputs=False):
        self.cancel(jid)
        with self.lock:
            j = self.jobs.pop(jid, None)
            if jid in self.order:
                self.order.remove(jid)
            self._dirty = True
        if not j:
            return False
        shutil.rmtree(pipeline.work_dir(jid), ignore_errors=True)
        if remove_outputs and j.get("output"):
            for p in j["output"].values():
                try:
                    Path(p).unlink(missing_ok=True)
                except OSError:
                    pass
        src = j.get("source") or {}
        if src.get("type") == "file" and src.get("uploaded"):
            try:
                Path(src["path"]).unlink(missing_ok=True)
            except OSError:
                pass
        return True

    def update_options(self, jid, options: dict) -> bool:
        """Đổi vài tùy chọn của video đang chờ (vd. áp dụng ý tưởng AI: nhạc, tắt tiếng gốc…)."""
        with self.lock:
            j = self.jobs.get(jid)
            if not j or j["status"] in ("queued", "running"):
                return False
            j["options"] = {**(j.get("options") or {}), **options}
            self._dirty = True
            return True

    def update_meta(self, jid, meta: dict):
        with self.lock:
            j = self.jobs.get(jid)
            if not j:
                return None
            j["meta"] = meta
            self._dirty = True
            snapshot = copy.deepcopy(j)
        pipeline.write_outputs_text(snapshot, snapshot.get("options") or {})
        return snapshot

    # ---------- luồng xử lý ----------
    def _worker(self):
        while True:
            jid = self.q.get()
            with self.lock:
                j = self.jobs.get(jid)
                if not j or j["status"] != "queued":
                    continue
                j.update(status="running", error=None)
                ev = threading.Event()
                self.cancels[jid] = ev
                snapshot = copy.deepcopy(j)
                self._dirty = True
            ctx = Ctx(self, jid, ev)
            started = time.time()
            try:
                result = pipeline.run(snapshot, ctx)
                if result == "review":
                    self._set(jid, status="review", stage_label="Chờ bạn chỉnh sửa rồi bấm Xuất video", progress=55)
                elif result == "clips":
                    self._set(jid, status="review", stage_label="Chờ bạn chọn đoạn cắt", progress=55,
                              await_clips=True)
                else:
                    with self.lock:
                        rev = (self.jobs.get(jid) or {}).get("rev", 0) + 1
                    self._set(jid, status="done", stage_label=f"Hoàn tất sau {time.time() - started:.0f}s",
                              progress=100, rev=rev)
            except Cancelled:
                self._set(jid, status="canceled", stage_label="Đã hủy")
                ctx.log("Đã hủy theo yêu cầu")
            except UserError as e:
                self._set(jid, status="error", error=str(e), stage_label="Lỗi")
                ctx.log(f"LỖI: {e}")
            except Exception as e:
                self._set(jid, status="error", error=f"Lỗi không mong muốn: {e}", stage_label="Lỗi")
                ctx.log("LỖI:\n" + traceback.format_exc()[-2500:])
            finally:
                with self.lock:
                    self.cancels.pop(jid, None)
