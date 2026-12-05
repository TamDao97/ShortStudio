"use strict";
// Xem trước bố cục (kéo thả) và cắt / chia đoạn video dài.
// Dùng chung các hàm của app.js: $, $$, api, toast, esc, fmtTime, readOptions, writeOptions, refreshForm…

// ======================= XEM TRƯỚC BỐ CỤC =======================
const PV = { jobId: "", userPicked: false, t: null, data: null, busy: false, again: false, timer: null,
  editing: null, collapsed: false };

function fillPreviewJobs(list) {
  if (typeof autoOpenReview === "function") autoOpenReview(list);
  // Nguồn xem trước: file vừa kéo thả (chưa xử lý) trước, rồi tới các video trong hàng đợi đã tải xong
  const uploads = pendingFiles.filter((f) => f.path).reverse()
    .map((f) => [`upload:${f.path}`, `📁 ${f.name} (vừa thêm)`]);
  const jobs = list.filter((j) => j.has_thumb)
    .map((j) => [j.id, j.meta?.title || j.source_info?.title || j.title || "video"]);
  const cands = [...uploads, ...jobs];
  if (PV.editing && !list.some((j) => j.id === PV.editing)) stopLayoutEdit();
  if (PV.jobId && !cands.some(([v]) => v === PV.jobId)) { PV.jobId = ""; PV.userPicked = false; PV.t = null; schedulePreview(0); }
  if (!PV.userPicked && !PV.editing) {
    const first = cands[0]?.[0] || "";
    if (first !== PV.jobId) { PV.jobId = first; PV.t = null; schedulePreview(0); }
  }
  const opts = [["", "Khung mẫu (chưa có video)"], ...cands];
  const sel = $("#pvJob");
  const key = JSON.stringify(opts) + "|" + PV.jobId;
  if (sel.dataset.key === key) return;
  sel.dataset.key = key;
  sel.innerHTML = opts.map(([v, t]) => `<option value="${esc(v)}">${esc(t.length > 48 ? t.slice(0, 48) + "…" : t)}</option>`).join("");
  sel.value = PV.jobId;
}

function schedulePreview(delay = 350) {
  if (PV.collapsed) return;
  clearTimeout(PV.timer);
  PV.timer = setTimeout(runPreview, delay);
}

async function runPreview() {
  if (PV.busy) { PV.again = true; return; }
  PV.busy = true;
  $("#pvBusy").hidden = false;
  try {
    const up = PV.jobId.startsWith("upload:") ? PV.jobId.slice(7) : null;
    const d = await api("/api/preview", { method: "POST", json: {
      job_id: up ? null : PV.jobId || null, upload_path: up, options: readOptions(), t: PV.t } });
    PV.data = d;
    PV.t = d.t;
    $("#pvImg").src = d.image;
    const tr = $("#pvTime");
    tr.max = d.duration;
    tr.value = d.t;
    tr.disabled = !d.has_source;
    $("#pvTimeOut").textContent = fmtTime(d.t);
    $("#pvNote").textContent = !d.has_source
      ? "Chưa có video nào nên đang dùng khung mẫu. Thêm video vào hàng đợi để xem trên hình thật."
      : d.cover_auto ? "Vùng che chữ gốc (cam) đang do tool tự tìm. Kéo nó là chuyển sang chỉnh tay."
      : PV.jobId.startsWith("upload:") ? "Video vừa thêm, chưa xử lý: phụ đề đang là chữ mẫu; vị trí chữ gốc sẽ được tự tìm khi xử lý." : "";
    drawHandles();
  } catch (err) {
    $("#pvNote").textContent = "Không dựng được ảnh xem trước: " + err.message;
  } finally {
    PV.busy = false;
    $("#pvBusy").hidden = true;
    if (PV.again) { PV.again = false; runPreview(); }
  }
}

function setOpts(values) {
  for (const [k, v] of Object.entries(values)) {
    for (const el of $$(`[data-opt="${k}"]`)) {
      if (el.type === "checkbox") el.checked = !!v;
      else if (el.type === "radio") el.checked = el.value === v;
      else el.value = v;
    }
  }
  refreshForm();
  schedulePreview(0);
}

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// Một khung kéo thả. g = {x, y, w, h} theo pixel của video xuất ra (1080×1920).
function addHandle(cls, label, g, onMove, onEnd, grip = false) {
  const d = PV.data;
  const el = document.createElement("div");
  el.className = `pv-h ${cls}`;
  el.innerHTML = `<b>${label}</b>${grip ? '<div class="pv-grip" title="Kéo để đổi độ cao"></div>' : ""}`;
  const place = (r) => Object.assign(el.style, {
    left: `${(r.x / d.W) * 100}%`, top: `${(r.y / d.H) * 100}%`, width: `${(r.w / d.W) * 100}%`, height: `${(r.h / d.H) * 100}%`,
  });
  place(g);
  $("#pvLayer").appendChild(el);
  el.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const st = $("#pvStage");
    const kx = d.W / st.clientWidth, ky = d.H / st.clientHeight;
    const mode = e.target.classList.contains("pv-grip") ? "resize" : "move";
    const x0 = e.clientX, y0 = e.clientY;
    let cur = g;
    el.setPointerCapture(e.pointerId);
    el.classList.add("drag");
    const mv = (ev) => { cur = onMove(g, (ev.clientX - x0) * kx, (ev.clientY - y0) * ky, mode); place(cur); };
    const up = (ev) => {
      el.removeEventListener("pointermove", mv);
      el.removeEventListener("pointerup", up);
      el.classList.remove("drag");
      if (Math.abs(ev.clientX - x0) + Math.abs(ev.clientY - y0) > 2) onEnd(cur, mode);
    };
    el.addEventListener("pointermove", mv);
    el.addEventListener("pointerup", up);
  });
}

function drawHandles() {
  const d = PV.data;
  $("#pvLayer").innerHTML = "";
  if (!d) return;
  const o = readOptions();
  const { W, H } = d;

  // Vùng làm mờ phụ đề gốc (tọa độ theo hình video gốc)
  if (d.cover) {
    const [sx, sy, sw, sh] = d.src_rect;
    const c = d.cover;
    const x0 = Math.max(0, sx + (c.x ?? 0) * sw), x1 = Math.min(W, sx + ((c.x ?? 0) + (c.w ?? 1)) * sw);
    addHandle("cover", "Vùng che chữ gốc", { x: x0, y: sy + c.y * sh, w: x1 - x0, h: c.h * sh },
      (g, dx, dy, mode) => mode === "resize"
        ? { ...g, h: clamp(g.h + dy, sh * 0.02, sh * 0.4) }
        : { ...g, y: clamp(g.y + dy, sy, sy + sh - g.h) },
      (r) => setOpts({
        cover_mode: "manual",
        cover_y: clamp(Math.round(((r.y - sy) / sh) * 100), 0, 95),
        cover_h: clamp(Math.round((r.h / sh) * 100), 2, 40),
      }), true);
  }

  // Phụ đề Việt
  if (o.subtitles) {
    const h = d.sub_size * (o.sub_anim === "pop" ? 1.5 : 2.6);
    addHandle("sub", "Phụ đề", { x: W * 0.06, y: d.sub_bottom - h, w: W * 0.88, h },
      (g, dx, dy) => ({ ...g, y: clamp(g.y + dy, 0, H - g.h) }),
      (r) => {
        const wasOnCover = d.sub_on_cover;
        setOpts({ sub_margin: clamp(Math.round(((H - (r.y + r.h)) / H) * 100), 4, 70), sub_on_cover: false });
        if (wasOnCover) toast("Đã tắt \"Đặt phụ đề Việt vào đúng chỗ phụ đề gốc\" để dùng vị trí bạn vừa kéo");
      });
  }

  // Tiêu đề hook
  if (d.title_on) {
    addHandle("title", "Tiêu đề hook", { x: W * 0.05, y: d.title_top, w: W * 0.9, h: d.title_size * 2.5 },
      (g, dx, dy) => ({ ...g, y: clamp(g.y + dy, 0, H * 0.6) }),
      (r) => setOpts({ title_y: clamp(Math.round((r.y / H) * 100), 1, 60) }));
  }

  // Logo: kéo sang góc nào thì đặt ở góc đó
  if (d.logo) {
    const lg = d.logo, s = lg.w;
    const right = String(lg.pos).endsWith("right"), bottom = String(lg.pos).startsWith("bottom");
    const g = { x: right ? W - lg.margin - s : lg.margin, y: bottom ? H - lg.bottom - s : lg.top, w: s, h: s };
    addHandle("logo", "Logo", g,
      (g0, dx, dy) => ({ ...g0, x: clamp(g0.x + dx, 0, W - g0.w), y: clamp(g0.y + dy, 0, H - g0.h) }),
      (r) => {
        const cx = r.x + r.w / 2, cy = r.y + r.h / 2;
        setOpts({ logo_pos: `${cy < H / 2 ? "top" : "bottom"}_${cx < W / 2 ? "left" : "right"}` });
      });
  }
}

function setCollapsed(on) {
  PV.collapsed = on;
  $("#previewPanel").classList.toggle("collapsed", on);
  $("#pvToggle").textContent = on ? "Mở ra" : "Thu gọn";
  localStorage.setItem("pvCollapsed", on ? "1" : "");
  if (!on) schedulePreview(0);
}

function startLayoutEdit(j, { quiet = false } = {}) {
  writeOptions({ ...(j.options || {}) });
  PV.editing = j.id;
  PV.editingJob = j;
  PV.jobId = j.id;
  PV.userPicked = true;
  PV.t = null;
  const firstTime = j.status === "review";
  $("#pvEditing").hidden = false;
  $("#pvEditingTitle").textContent = j.meta?.title || j.title;
  $("#pvSteps").hidden = !firstTime;
  $("#pvRerender").textContent = firstTime ? "✅ Xuất video" : "↻ Xuất lại video này";
  $("#pvHook").value = j.meta?.hook || "";
  $("#pvHook").placeholder = j.meta?.title ? `Để trống = "${j.meta.title}"` : "Để trống = dùng tiêu đề";
  fillPreviewJobs(lastJobs);
  if (PV.collapsed) setCollapsed(false);
  schedulePreview(0);
  if (!quiet) toast(firstTime ? "Video đã sẵn sàng để chỉnh — sửa xong bấm ✅ Xuất video"
    : "Đã nạp tùy chọn của video này vào cột trái — kéo thả trên hình rồi bấm Xuất lại", "ok");
  $("#previewPanel").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function openLayoutEdit(id, opts) {
  try { startLayoutEdit(await api(`/api/jobs/${id}`), opts); }
  catch (err) { toast(err.message, "error"); }
}

// Video vừa dừng ở bước chỉnh sửa → tự mở trên khung xem trước (mỗi video một lần)
const autoOpened = new Set();
function autoOpenReview(list) {
  for (const j of list) {
    if (j.status !== "review") autoOpened.delete(j.id);
  }
  if (PV.editing) return;
  const j = list.find((x) => x.status === "review" && !x.await_clips && !autoOpened.has(x.id));
  if (!j) return;
  autoOpened.add(j.id);
  api(`/api/jobs/${j.id}`).then((d) => {
    const speech = (d.segments || []).some((x) => !x.narr && (x.text || "").trim());
    if (d.ideas?.ideas?.length && !d.script && !speech) {
      openJob(d.id, "ideas");
      toast("Video không lời: AI đã gợi ý 3 phương án — chọn một phương án để lồng tiếng & phụ đề", "ok");
    } else startLayoutEdit(d);
  }).catch(() => {});
}

function stopLayoutEdit() {
  if (PV.editing) autoOpened.add(PV.editing);
  PV.editing = null;
  PV.editingJob = null;
  $("#pvEditing").hidden = true;
}

// Lưu chữ hook đang sửa trong thanh chỉnh sửa (giữ nguyên tiêu đề / mô tả / hashtag)
async function saveHook(notify = false) {
  const j = PV.editingJob;
  if (!j) return;
  const hook = $("#pvHook").value.trim();
  if (hook === (j.meta?.hook || "")) { if (notify) toast("Chữ hook không đổi"); return; }
  const m = j.meta || {};
  await api(`/api/jobs/${j.id}/meta`, { method: "POST", json: {
    title: m.title || "", caption: m.caption || "", hashtags: m.hashtags || [], hook } });
  j.meta = { ...m, hook };
  schedulePreview(0);
  if (notify) toast("Đã lưu chữ hook", "ok");
}

function initPreview() {
  $("#pvJob").addEventListener("change", (e) => {
    PV.jobId = e.target.value;
    PV.userPicked = true;
    PV.t = null;
    if (PV.editing && PV.editing !== PV.jobId) stopLayoutEdit();
    schedulePreview(0);
  });
  $("#pvTime").addEventListener("input", (e) => ($("#pvTimeOut").textContent = fmtTime(Number(e.target.value))));
  $("#pvTime").addEventListener("change", (e) => { PV.t = Number(e.target.value); schedulePreview(0); });
  $("#pvToggle").addEventListener("click", () => setCollapsed(!PV.collapsed));
  $("#pvStopEdit").addEventListener("click", stopLayoutEdit);
  $("#pvRerender").addEventListener("click", async () => {
    if (!PV.editing) return;
    try {
      await saveHook();
      await api(`/api/jobs/${PV.editing}/rerender`, { method: "POST", json: { options: readOptions() } });
      toast(PV.editingJob?.status === "review" ? "Đang lồng tiếng & xuất video…" : "Đang xuất lại video với bố cục mới…", "ok");
      stopLayoutEdit();
      refreshJobs();
    } catch (err) { toast(err.message, "error"); }
  });
  $("#pvHookSave").addEventListener("click", () => saveHook(true));
  $("#pvHook").addEventListener("keydown", (e) => { if (e.key === "Enter") saveHook(true); });
  $("#pvEditSubs").addEventListener("click", () => PV.editing && openJob(PV.editing, "subs"));
  $("#pvIdeas").addEventListener("click", () => PV.editing && openJob(PV.editing, "ideas"));
  $("#jmLayout").addEventListener("click", () => {
    const j = openJobData;
    if (!j) return;
    closeModals();
    startLayoutEdit(j);
  });
  window.addEventListener("resize", () => PV.data && drawHandles());
  setCollapsed(localStorage.getItem("pvCollapsed") === "1");
  schedulePreview(0);
}

// ======================= CẮT / CHIA ĐOẠN =======================
const CL = { job: null, clips: [], a: null, b: null, dur: 0, loaded: false, stopAt: null };

function resetClips(j) {
  CL.job = j;
  CL.clips = [];
  CL.a = CL.b = null;
  CL.dur = 0;
  CL.loaded = false;
  CL.stopAt = null;
  const v = $("#clipVideo");
  v.removeAttribute("src");
  v.load();
  $("#clipWhole").hidden = !(j.status === "review" && j.await_clips);
  renderClips();
}

function initClips() {
  if (!CL.job || CL.loaded) return;
  CL.loaded = true;
  $("#clipVideo").src = `/api/jobs/${CL.job.id}/source`;
}

const clipLen = (c) => Math.max(0, c.end - c.start);

function renderClips() {
  // Thanh thời gian
  const tl = $("#clipTimeline");
  $$(".blk", tl).forEach((x) => x.remove());
  if (CL.dur > 0) {
    const add = (a, b, cls, label) => {
      const el = document.createElement("div");
      el.className = `blk ${cls}`;
      el.style.left = `${(a / CL.dur) * 100}%`;
      el.style.width = `${Math.max(0.4, ((b - a) / CL.dur) * 100)}%`;
      el.textContent = label;
      tl.appendChild(el);
    };
    CL.clips.forEach((c, i) => add(c.start, c.end, c.on ? "" : "off", String(i + 1)));
    if (CL.a !== null && CL.b !== null && CL.b > CL.a) add(CL.a, CL.b, "ab", "mới");
  }
  // Điểm đầu / cuối đang chọn
  const ab = [];
  if (CL.a !== null) ab.push(`đầu ${fmtTime(CL.a)}`);
  if (CL.b !== null) ab.push(`cuối ${fmtTime(CL.b)}`);
  if (CL.a !== null && CL.b !== null) ab.push(CL.b > CL.a ? `(${(CL.b - CL.a).toFixed(1)}s)` : "(điểm cuối phải sau điểm đầu)");
  $("#clipAB").textContent = ab.length ? ab.join(" · ") : "Chưa đặt điểm đầu / cuối";
  // Danh sách đoạn
  const box = $("#clipList");
  if (!CL.clips.length) {
    box.innerHTML = `<div class="clip-empty">Chưa có đoạn nào. Bấm <b>AI chọn đoạn hay</b>, <b>Chia đều</b>, hoặc tự đặt điểm đầu/cuối.</div>`;
  } else {
    box.innerHTML = CL.clips.map((c, i) => `
      <div class="clip-row" data-i="${i}">
        <input type="checkbox" data-k="on" ${c.on ? "checked" : ""} title="Chọn đoạn này">
        <div>
          <div class="ct"><b>Đoạn ${i + 1}</b> · ${fmtTime(c.start)} – ${fmtTime(c.end)} <small>(${clipLen(c).toFixed(0)}s)</small></div>
          <input type="text" data-k="title" value="${esc(c.title || "")}" placeholder="Chữ hook cho đoạn này (để trống = AI tự viết)">
          ${c.reason ? `<div class="why">${esc(c.reason)}</div>` : ""}
        </div>
        <button class="btn ghost small" data-k="play" type="button" title="Xem đoạn này">▶</button>
        <button class="btn ghost small danger" data-k="rm" type="button" title="Bỏ đoạn này">✕</button>
      </div>`).join("");
  }
  const n = CL.clips.filter((c) => c.on).length;
  $("#clipCreate").textContent = n ? `✂ Tạo ${n} video từ các đoạn đã chọn` : "✂ Tạo video từ các đoạn đã chọn";
  $("#clipCreate").disabled = !n;
}

async function fetchClips(mode, btn) {
  if (!CL.job) return;
  const target = Number($("#clipTarget").value);
  const count = CL.dur ? clamp(Math.round(CL.dur / target), 1, 8) : 5;
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = mode === "ai" ? "AI đang đọc lời thoại (có thể mất 1–2 phút)…" : "Đang chia…";
  try {
    const r = await api(`/api/jobs/${CL.job.id}/suggest-clips`, { method: "POST", json: { mode, target, count } });
    if (!CL.dur) CL.dur = r.duration;
    CL.clips = r.clips.map((c) => ({ ...c, on: true }));
    renderClips();
    toast(`Đã có ${CL.clips.length} đoạn — xem lại, bỏ chọn đoạn không ưng rồi bấm Tạo video`, "ok");
  } catch (err) { toast(err.message, "error"); }
  finally { btn.disabled = false; btn.textContent = old; }
}

(function bindClips() {
  const v = $("#clipVideo");
  v.addEventListener("loadedmetadata", () => { CL.dur = v.duration || CL.dur; renderClips(); });
  v.addEventListener("error", () => {
    if (CL.loaded && v.getAttribute("src")) toast("Trình duyệt không phát được video gốc này. Bạn vẫn có thể dùng AI chọn đoạn hoặc Chia đều.", "error");
  });
  v.addEventListener("timeupdate", () => {
    if (CL.dur) $("#clipHead").style.left = `${(v.currentTime / CL.dur) * 100}%`;
    if (CL.stopAt !== null && v.currentTime >= CL.stopAt) { v.pause(); CL.stopAt = null; }
  });
  $("#clipTimeline").addEventListener("click", (e) => {
    if (!CL.dur) return;
    const r = e.currentTarget.getBoundingClientRect();
    v.currentTime = clamp((e.clientX - r.left) / r.width, 0, 1) * CL.dur;
  });
  $("#clipAI").addEventListener("click", (e) => fetchClips("ai", e.currentTarget));
  $("#clipEven").addEventListener("click", (e) => fetchClips("even", e.currentTarget));
  $("#clipMarkA").addEventListener("click", () => { CL.a = v.currentTime; renderClips(); });
  $("#clipMarkB").addEventListener("click", () => { CL.b = v.currentTime; renderClips(); });
  $("#clipAdd").addEventListener("click", () => {
    if (CL.a === null || CL.b === null || CL.b - CL.a < 1) return toast("Hãy đặt điểm đầu và điểm cuối (cách nhau ít nhất 1 giây)", "error");
    CL.clips.push({ start: CL.a, end: CL.b, title: "", reason: "", on: true });
    CL.clips.sort((x, y) => x.start - y.start);
    CL.a = CL.b = null;
    renderClips();
  });
  $("#clipList").addEventListener("click", (e) => {
    const row = e.target.closest(".clip-row");
    const k = e.target.dataset.k;
    if (!row || !k) return;
    const c = CL.clips[Number(row.dataset.i)];
    if (k === "on") { c.on = e.target.checked; renderClips(); }
    else if (k === "play") { v.currentTime = c.start; CL.stopAt = c.end; v.play(); }
    else if (k === "rm") { CL.clips.splice(Number(row.dataset.i), 1); renderClips(); }
  });
  $("#clipList").addEventListener("input", (e) => {
    const row = e.target.closest(".clip-row");
    if (row && e.target.dataset.k === "title") CL.clips[Number(row.dataset.i)].title = e.target.value;
  });
  $("#clipCreate").addEventListener("click", async () => {
    const chosen = CL.clips.filter((c) => c.on).map(({ start, end, title }) => ({ start, end, title }));
    if (!chosen.length) return;
    try {
      const r = await api(`/api/jobs/${CL.job.id}/clips`, { method: "POST", json: { clips: chosen, options: readOptions() } });
      toast(`Đã tạo ${r.created.length} video, đang xếp hàng xử lý`, "ok");
      closeModals();
      refreshJobs();
    } catch (err) { toast(err.message, "error"); }
  });
  $("#clipWhole").addEventListener("click", async () => {
    try {
      await api(`/api/jobs/${CL.job.id}/rerender`, { method: "POST" });
      toast("Đang xuất cả video…", "ok");
      closeModals();
      refreshJobs();
    } catch (err) { toast(err.message, "error"); }
  });
})();
