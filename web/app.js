"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const STATUS = {
  queued: ["Đang chờ", ""], running: ["Đang xử lý", "running"], review: ["Chờ duyệt", "review"],
  done: ["Hoàn tất", "done"], error: ["Lỗi", "error"], canceled: ["Đã hủy", ""],
};

let SETTINGS = null;
let HEALTH = null;
let pendingFiles = [];
let openJobId = null;
let openJobRev = null;
let openJobData = null;
let lastJobs = [];
const cards = new Map();

// ---------------- Tiện ích ----------------
async function api(path, opts = {}) {
  const init = { ...opts };
  if (opts.json !== undefined) {
    init.body = JSON.stringify(opts.json);
    init.headers = { "Content-Type": "application/json" };
    delete init.json;
  }
  const res = await fetch(path, init);
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = j.detail || msg; } catch { /* bỏ qua */ }
    throw new Error(msg);
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("json") ? res.json() : res;
}

let toastTimer;
function toast(msg, kind = "") {
  const t = $("#toast");
  t.textContent = msg;
  t.className = `toast show ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = "toast"), kind === "error" ? 6000 : 3000);
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTime = (t) => { const m = Math.floor(t / 60), s = (t % 60).toFixed(1).padStart(4, "0"); return `${m}:${s}`; };
const baseName = (p) => String(p || "").split(/[\\/]/).pop().replace(/^(logo|music)_[0-9a-f]{8}_/, "");

// ---------------- Tùy chọn ----------------
function readOptions() {
  const o = {};
  for (const el of $$("[data-opt]")) {
    const k = el.dataset.opt;
    if (el.type === "radio") { if (el.checked) o[k] = el.value; }
    else if (el.type === "checkbox") o[k] = el.checked;
    else if (el.type === "range" || el.type === "number") o[k] = Number(el.value);
    else o[k] = el.value;
  }
  return o;
}

function writeOptions(o) {
  for (const el of $$("[data-opt]")) {
    const k = el.dataset.opt;
    if (!(k in o)) continue;
    if (el.type === "radio") el.checked = el.value === o[k];
    else if (el.type === "checkbox") el.checked = !!o[k];
    else el.value = o[k];
  }
  refreshForm();
}

function refreshForm() {
  const o = readOptions();
  for (const out of $$("output[data-for]")) {
    const v = o[out.dataset.for];
    out.textContent = `${out.dataset.sign && v > 0 ? "+" : ""}${v}${out.dataset.unit || ""}`;
  }
  for (const el of $$("[data-show-if]")) {
    const cond = el.dataset.showIf;
    if (cond.includes("!=")) {
      const [key, want] = cond.split("!=");
      el.hidden = String(o[key]) === want;
    } else {
      const [key, want] = cond.split("=");
      el.hidden = want === undefined ? !o[key] : String(o[key]) !== want;
    }
  }
  for (const kind of ["logo", "music"]) {
    const name = $(`#${kind}Name`);
    name.textContent = o[kind] ? baseName(o[kind]) : kind === "logo" ? "Chưa có logo" : "Chưa có nhạc nền";
    name.classList.toggle("has", !!o[kind]);
  }
  const band = $("#coverPreview .cover-band");
  band.style.top = `${o.cover_y}%`;
  band.style.height = `${o.cover_h}%`;
}

// ---------------- Trạng thái hệ thống ----------------
async function loadHealth() {
  try {
    const h = await api("/api/health");
    HEALTH = h;
    const want = readOptions().translate;
    const ol = h.ollama || {};
    const olPill = ol.model_ready ? ["ok", `Dịch: AI miễn phí (${ol.model})`]
      : ol.installed ? ["warn", `AI miễn phí: sẽ tải ${ol.model} ở lần chạy đầu`] : ["err", "Chưa cài Ollama — chạy CaiDat.bat"];
    const tPill = want === "ollama" ? olPill
      : want === "claude" && h.claude ? ["ok", "Dịch: Claude AI"]
      : want === "google" && h.google ? ["ok", "Dịch: Google Cloud"]
      : want === "none" ? ["ok", "Không dịch"]
      : ["warn", "Chưa có key cho cách dịch đã chọn"];
    const pills = [
      [h.ffmpeg ? "ok" : "err", h.ffmpeg ? "FFmpeg sẵn sàng" : "Thiếu FFmpeg"],
      tPill,
      [h.whisper_downloaded ? "ok" : "warn", h.whisper_downloaded ? `Whisper ${h.whisper_model}` : "Whisper sẽ tải ở lần chạy đầu"],
    ];
    $("#health").innerHTML = pills.map(([k, t]) => `<span class="pill ${k}">${esc(t)}</span>`).join("");
  } catch { /* bỏ qua */ }
}

// ---------------- Hàng đợi ----------------
function jobActions(j) {
  const b = [];
  if (j.status === "done") {
    b.push(`<button class="btn primary small" data-act="open">▶ Xem &amp; đăng</button>`);
    b.push(`<button class="btn ghost small" data-act="reveal">📂 Thư mục</button>`);
  }
  if (j.status === "review" && j.await_clips) b.push(`<button class="btn primary small" data-act="clips">✂ Chọn đoạn cắt</button>`);
  else if (j.status === "review") {
    b.push(`<button class="btn primary small" data-act="edit">🎨 Chỉnh sửa &amp; xuất</button>`);
    b.push(`<button class="btn ghost small" data-act="subs">✍ Sửa phụ đề</button>`);
  }
  if (j.status === "running" || j.status === "queued") b.push(`<button class="btn ghost small danger" data-act="cancel">■ Hủy</button>`);
  if (j.status === "error" || j.status === "canceled") b.push(`<button class="btn ghost small" data-act="retry">↻ Thử lại</button>`);
  if (!["running", "queued"].includes(j.status)) {
    if (j.status !== "done") b.push(`<button class="btn ghost small" data-act="open">Chi tiết</button>`);
    b.push(`<button class="btn ghost small danger" data-act="delete">🗑 Xóa</button>`);
  }
  return b.join("");
}

function jobSub(j) {
  const info = j.source_info || {};
  const parts = [];
  if (info.platform) parts.push(info.platform);
  if (info.uploader) parts.push(info.uploader);
  if (!parts.length) parts.push(j.source?.type === "url" ? j.source.url : "File trên máy");
  return parts.join(" · ");
}

function renderJobs(list) {
  $("#jobCount").textContent = list.length ? `(${list.length})` : "";
  $("#emptyState").hidden = list.length > 0;
  const box = $("#jobs");
  const seen = new Set();
  list.forEach((j, idx) => {
    seen.add(j.id);
    let el = cards.get(j.id);
    if (!el) {
      el = document.createElement("div");
      el.className = "job";
      el.dataset.id = j.id;
      el.innerHTML = `
        <img class="thumb" alt="">
        <div class="job-body">
          <div class="job-title"></div>
          <div class="job-sub"></div>
          <div class="job-status"><span class="badge"></span><span class="stage"></span></div>
          <div class="bar"><div></div></div>
          <div class="job-error" hidden></div>
        </div>
        <div class="job-actions"></div>`;
      cards.set(j.id, el);
    }
    if (box.children[idx + 1] !== el) box.insertBefore(el, box.children[idx + 1] || null);
    const title = j.meta?.title || j.source_info?.title || j.title;
    const key = JSON.stringify([j.status, j.stage_label, j.progress, title, j.error, j.has_thumb, j.rev, j.source_info, j.await_clips]);
    if (el.dataset.key === key) return;
    el.dataset.key = key;
    el.className = `job st-${j.status}`;
    const img = $(".thumb", el);
    if (j.has_thumb && !img.dataset.loaded) { img.src = `/api/jobs/${j.id}/thumb`; img.dataset.loaded = "1"; }
    $(".job-title", el).textContent = title;
    $(".job-title", el).title = title;
    $(".job-sub", el).textContent = jobSub(j);
    const [lbl, cls] = STATUS[j.status] || [j.status, ""];
    const badge = $(".badge", el);
    badge.textContent = lbl;
    badge.className = `badge ${cls}`;
    $(".stage", el).textContent = j.status === "running" || j.status === "done" || j.status === "review" ? j.stage_label || "" : "";
    $(".bar > div", el).style.width = `${j.status === "done" ? 100 : j.progress || 0}%`;
    const err = $(".job-error", el);
    err.hidden = !j.error;
    err.textContent = j.error || "";
    $(".job-actions", el).innerHTML = jobActions(j);
  });
  for (const [id, el] of cards) if (!seen.has(id)) { el.remove(); cards.delete(id); }
}

async function refreshJobs() {
  try {
    const list = await api("/api/jobs");
    renderJobs(list);
    lastJobs = list;
    fillPreviewJobs(list);
    if (openJobId) {
      const j = list.find((x) => x.id === openJobId);
      if (j && (j.rev !== openJobRev || j.status === "running")) refreshModalLight(j);
    }
  } catch { /* máy chủ tạm thời không phản hồi */ }
}

$("#jobs").addEventListener("click", async (e) => {
  const card = e.target.closest(".job");
  if (!card) return;
  const id = card.dataset.id;
  const act = e.target.closest("[data-act]")?.dataset.act || (e.target.matches(".thumb, .job-title") ? "open" : null);
  if (!act) return;
  try {
    if (act === "open") openJob(id, "result");
    else if (act === "subs") openJob(id, "subs");
    else if (act === "edit") openLayoutEdit(id);
    else if (act === "clips") openJob(id, "clips");
    else if (act === "reveal") await api(`/api/jobs/${id}/reveal`, { method: "POST" });
    else if (act === "cancel") { await api(`/api/jobs/${id}/cancel`, { method: "POST" }); toast("Đang dừng video này…"); }
    else if (act === "retry") { await api(`/api/jobs/${id}/retry`, { method: "POST" }); toast("Đã đưa lại vào hàng đợi"); }
    else if (act === "delete") {
      const delFiles = confirm("Xóa công việc này khỏi danh sách?\n\nBấm OK = xóa cả file video đã xuất.\nBấm Cancel = chỉ xóa khỏi danh sách (giữ file video).");
      await api(`/api/jobs/${id}?files=${delFiles}`, { method: "DELETE" });
    }
    refreshJobs();
  } catch (err) { toast(err.message, "error"); }
});

// ---------------- Tạo công việc ----------------
// File kéo thả được tải lên máy chủ ngay (chạy nền) để xem trước được liền và bấm Bắt đầu nhanh hơn.
function addFiles(files) {
  for (const file of files) {
    const item = { file, name: file.name, size: file.size, path: null, error: null };
    const fd = new FormData();
    fd.append("file", file);
    item.promise = api("/api/upload", { method: "POST", body: fd })
      .then((r) => {
        item.path = r.path;
        if (!pendingFiles.includes(item)) { api(`/api/upload?path=${encodeURIComponent(r.path)}`, { method: "DELETE" }); return; }
        renderFiles();
        fillPreviewJobs(lastJobs);
      })
      .catch((err) => { item.error = err.message; renderFiles(); });
    pendingFiles.push(item);
  }
  renderFiles();
}

function renderFiles() {
  $("#fileList").innerHTML = pendingFiles.map((f, i) => {
    const st = f.error ? `<small class="err">lỗi tải lên</small>` : f.path ? `<small class="ok">✓ sẵn sàng</small>` : `<small>đang tải lên…</small>`;
    return `<div class="file-chip"><span>🎞 ${esc(f.name)} <small>(${(f.size / 1048576).toFixed(1)} MB)</small> ${st}</span><button data-rm="${i}" title="Bỏ">✕</button></div>`;
  }).join("");
}
$("#fileList").addEventListener("click", (e) => {
  const i = e.target.dataset.rm;
  if (i === undefined) return;
  const [item] = pendingFiles.splice(Number(i), 1);
  if (item?.path) api(`/api/upload?path=${encodeURIComponent(item.path)}`, { method: "DELETE" }).catch(() => {});
  renderFiles();
  fillPreviewJobs(lastJobs);
});
$("#fileInput").addEventListener("change", (e) => { addFiles([...e.target.files]); e.target.value = ""; });
const dz = $("#dropzone");
["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag"); }));
["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("drag"); }));
dz.addEventListener("drop", (e) => {
  const files = [...e.dataTransfer.files].filter((f) => f.type.startsWith("video/") || /\.(mp4|mov|mkv|webm|flv|avi|m4v)$/i.test(f.name));
  if (!files.length) return toast("Chỉ nhận file video", "error");
  addFiles(files);
});

$("#btnStart").addEventListener("click", async () => {
  const text = $("#links").value;
  const hasLink = /https?:\/\//i.test(text);
  if (!hasLink && !pendingFiles.length) return toast("Hãy dán link hoặc chọn file video trước", "error");
  const btn = $("#btnStart");
  btn.disabled = true;
  try {
    const sources = hasLink ? [{ type: "url", url: text }] : [];
    const items = [...pendingFiles];
    if (items.some((f) => !f.path && !f.error)) btn.textContent = "Đang tải file lên…";
    await Promise.all(items.map((f) => f.promise));
    const bad = items.filter((f) => !f.path);
    if (bad.length) throw new Error(`Không tải lên được: ${bad.map((f) => f.name).join(", ")}. Bấm ✕ bỏ file đó rồi thử lại.`);
    for (const f of items) sources.push({ type: "file", path: f.path, name: f.name });
    const r = await api("/api/jobs", { method: "POST", json: { sources, options: readOptions() } });
    $("#links").value = "";
    pendingFiles = [];
    renderFiles();
    toast(`Đã thêm ${r.created.length} video vào hàng đợi`, "ok");
    if (r.invalid?.length) setTimeout(() => toast(`Bỏ qua ${r.invalid.length} link không phải video: ${r.invalid[0]}`, "error"), 1500);
    else if (r.duplicates?.length) setTimeout(() => toast(`Lưu ý: ${r.duplicates.length} link bạn đã từng làm trước đây`, "error"), 1500);
    refreshJobs();
  } catch (err) { toast(err.message, "error"); }
  finally { btn.disabled = false; btn.textContent = "▶ Bắt đầu xử lý"; }
});

$("#btnSaveDefaults").addEventListener("click", async () => {
  try { await api("/api/settings", { method: "POST", json: { defaults: readOptions() } }); toast("Đã lưu làm mặc định", "ok"); }
  catch (err) { toast(err.message, "error"); }
});

document.addEventListener("input", (e) => { if (e.target.matches("[data-opt]")) { refreshForm(); schedulePreview(); } });
document.addEventListener("change", (e) => {
  if (e.target.matches("[data-opt]")) { refreshForm(); schedulePreview(); }
  if (e.target.matches('[data-opt="translate"]')) loadHealth();
});

for (const inp of $$("[data-asset]")) {
  inp.addEventListener("change", async () => {
    const f = inp.files[0];
    if (!f) return;
    const kind = inp.dataset.asset;
    const fd = new FormData();
    fd.append("file", f);
    try {
      const r = await api(`/api/assets/${kind}`, { method: "POST", body: fd });
      $(`[data-opt="${kind}"]`).value = r.path;
      refreshForm();
      schedulePreview();
      toast(`Đã chọn ${kind === "logo" ? "logo" : "nhạc nền"}: ${f.name}`, "ok");
    } catch (err) { toast(err.message, "error"); }
    inp.value = "";
  });
}
for (const b of $$("[data-clear]")) b.addEventListener("click", () => { $(`[data-opt="${b.dataset.clear}"]`).value = ""; refreshForm(); schedulePreview(); });

let previewAudio;
$("#btnVoicePreview").addEventListener("click", async () => {
  const o = readOptions();
  const btn = $("#btnVoicePreview");
  btn.disabled = true;
  try {
    const res = await api(`/api/tts-preview?voice=${encodeURIComponent(o.voice)}&rate=${o.voice_rate}&pitch=${o.voice_pitch || 0}`);
    const blob = await res.blob();
    previewAudio?.pause();
    previewAudio = new Audio(URL.createObjectURL(blob));
    previewAudio.play();
  } catch (err) { toast(err.message, "error"); }
  finally { btn.disabled = false; }
});

$("#btnClearDone").addEventListener("click", async () => {
  const r = await api("/api/jobs/clear-done", { method: "POST" });
  toast(r.removed ? `Đã dọn ${r.removed} mục (file video vẫn được giữ)` : "Không có mục nào để dọn");
  refreshJobs();
});
$("#btnOpenOutput").addEventListener("click", () => api("/api/open-output", { method: "POST" }).catch(() =>
  toast(`Thư mục video: ${SETTINGS?.output_dir_effective || ""}`)));

// ---------------- Chi tiết công việc ----------------
function showTab(name) {
  for (const t of $$("#jobModal .tab")) t.classList.toggle("active", t.dataset.tab === name);
  for (const p of $$("#jobModal [data-pane]")) p.hidden = p.dataset.pane !== name;
  if (name === "ideas") renderIdeas(openJobData);
  if (name === "clips") initClips();
  else $("#clipVideo").pause();
}
$$("#jobModal .tab").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));

function fillMeta(j) {
  const m = j.meta || {};
  $("#jmMetaTitle").value = m.title || "";
  $("#jmMetaCaption").value = m.caption || "";
  $("#jmMetaTags").value = (m.hashtags || []).join(" ");
  $("#jmMetaHook").value = m.hook || "";
}

function fillVideo(j) {
  const v = $("#jmVideo");
  const has = j.status === "done" && j.output?.video;
  $("#jmNoVideo").hidden = !!has;
  v.hidden = !has;
  if (has) {
    const src = `/api/jobs/${j.id}/video?rev=${j.rev}`;
    if (!v.src.endsWith(src)) v.src = src;
  } else { v.removeAttribute("src"); v.load(); }
}

// Video không lời: cho tự viết lời thoại (tool lồng tiếng + chạy phụ đề theo từ)
let scriptMode = false;
function scriptEstimate() {
  const text = $("#jmScript").value.trim();
  const box = $("#jmScriptEst");
  if (!text) { box.textContent = ""; box.className = "script-est"; return; }
  const rate = Number(openJobData?.options?.voice_rate ?? 10);
  const words = text.split(/\s+/).length;
  const sentences = text.split(/[.!?…\n]+/).filter((x) => x.trim()).length;
  const secs = words / (3 * (1 + rate / 100)) + sentences * 0.45 + 0.4;
  const dur = openJobData?.duration || 0;
  const over = dur && secs > dur;
  box.className = `script-est${over ? " over" : ""}`;
  box.textContent = `Giọng AI đọc khoảng ${secs.toFixed(0)} giây · video dài ${dur.toFixed(0)} giây` +
    (over ? " — lời thoại dài hơn video, phần cuối sẽ bị cắt. Hãy rút gọn." : "");
}
$("#jmScript").addEventListener("input", scriptEstimate);

function fillSegments(j) {
  const box = $("#jmSegs");
  const narr = j.segments?.length > 0 && j.segments.every((x) => x.narr);
  scriptMode = !!j.duration && !["running", "queued"].includes(j.status) && (!j.segments?.length || narr);
  $("#jmScriptBox").hidden = !scriptMode;
  $("#jmSubsHint").hidden = scriptMode;
  if (scriptMode) {
    $("#jmScript").value = j.script ?? (narr ? j.segments.map((x) => x.text).join("\n") : "");
    scriptEstimate();
    box.innerHTML = "";
    return;
  }
  if (!j.segments?.length) {
    box.innerHTML = `<p class="hint">Chưa có phụ đề (video chưa xử lý tới bước dịch, hoặc không có lời thoại).</p>`;
    return;
  }
  const voiceOpts = `<option value="">Giọng chính</option>` + $('[data-opt="voice"]').innerHTML.replace(/ selected(="")?/g, "");
  box.innerHTML = j.segments.map((s) => `
    <div class="seg" data-id="${s.id}">
      <div class="seg-time">${fmtTime(s.start)}<br>${fmtTime(s.end)}</div>
      <div class="seg-src">${esc(s.src)}</div>
      <div class="seg-edit">
        <textarea rows="1">${esc(s.text)}</textarea>
        <select class="seg-voice${s.voice ? " set" : ""}" title="Giọng đọc cho câu này">${voiceOpts}</select>
      </div>
    </div>`).join("");
  for (const el of $$(".seg", box)) {
    const s = j.segments.find((x) => String(x.id) === el.dataset.id);
    $(".seg-voice", el).value = s?.voice || "";
  }
  for (const ta of $$("textarea", box)) { ta.style.height = "auto"; ta.style.height = `${ta.scrollHeight + 2}px`; }
}

async function openJob(id, tab = "result") {
  try {
    const j = await api(`/api/jobs/${id}`);
    openJobId = id;
    openJobRev = j.rev;
    openJobData = j;
    resetClips(j);
    $("#jmTitle").textContent = j.meta?.title || j.title;
    fillVideo(j);
    fillMeta(j);
    $("#jmPost").value = j.post_text || "";
    fillSegments(j);
    $("#jmLogs").textContent = (j.logs || []).map(([t, m]) => `[${t}] ${m}`).join("\n");
    const info = j.source_info || {};
    const url = info.webpage_url || j.source?.url;
    $("#jmSource").innerHTML = url ? `Nguồn: <a href="${esc(url)}" target="_blank" rel="noopener">${esc(url)}</a>` : "";
    $("#jmSaveSegs").hidden = !(j.status === "review" && !scriptMode && j.segments?.length);
    $("#jmRerender").textContent = scriptMode ? "🎙 Lưu lời thoại & lồng tiếng"
      : j.status === "review" ? "✅ Lưu & xuất video" : "✅ Lưu & xuất lại video";
    showTab(tab);
    $("#jobModal").hidden = false;
  } catch (err) { toast(err.message, "error"); }
}

async function refreshModalLight(summary) {
  try {
    const j = await api(`/api/jobs/${summary.id}`);
    $("#jmLogs").textContent = (j.logs || []).map(([t, m]) => `[${t}] ${m}`).join("\n");
    if (j.rev !== openJobRev) {
      openJobRev = j.rev;
      fillVideo(j);
      fillMeta(j);
      $("#jmPost").value = j.post_text || "";
    }
  } catch { /* bỏ qua */ }
}

$("#jmSaveMeta").addEventListener("click", async () => {
  try {
    const r = await api(`/api/jobs/${openJobId}/meta`, { method: "POST", json: {
      title: $("#jmMetaTitle").value, caption: $("#jmMetaCaption").value, hashtags: $("#jmMetaTags").value,
      hook: $("#jmMetaHook").value } });
    if (PV.jobId === openJobId) schedulePreview();
    $("#jmPost").value = r.post_text;
    toast("Đã lưu nội dung đăng", "ok");
    refreshJobs();
  } catch (err) { toast(err.message, "error"); }
});

$("#jmCopyPost").addEventListener("click", async () => {
  const text = $("#jmPost").value;
  try { await navigator.clipboard.writeText(text); }
  catch { $("#jmPost").select(); document.execCommand("copy"); }
  toast("Đã sao chép — dán vào TikTok / Facebook khi đăng", "ok");
});
$("#jmReveal").addEventListener("click", () => api(`/api/jobs/${openJobId}/reveal`, { method: "POST" }));

$("#jmRerenderOpts").addEventListener("click", async () => {
  try {
    await api(`/api/jobs/${openJobId}/rerender`, { method: "POST", json: { options: readOptions() } });
    toast("Đang xuất lại với tùy chọn mới…", "ok");
    closeModals();
    refreshJobs();
  } catch (err) { toast(err.message, "error"); }
});

$("#jmRerender").addEventListener("click", async () => {
  if (scriptMode) {
    try {
      const text = $("#jmScript").value;
      await api(`/api/jobs/${openJobId}/script`, { method: "POST", json: { text } });
      await api(`/api/jobs/${openJobId}/rerender`, { method: "POST", json: text.trim() ? { options: { dub: true } } : null });
      toast(text.trim() ? "Đang lồng tiếng theo lời thoại của bạn…" : "Đã bỏ lời thoại, đang xuất lại…", "ok");
      closeModals();
      refreshJobs();
    } catch (err) { toast(err.message, "error"); }
    return;
  }
  const segments = $$("#jmSegs .seg").map((el) => ({ id: Number(el.dataset.id), text: $("textarea", el).value,
    voice: $(".seg-voice", el).value }));
  try {
    if (segments.length) await api(`/api/jobs/${openJobId}/segments`, { method: "POST", json: { segments } });
    await api(`/api/jobs/${openJobId}/rerender`, { method: "POST" });
    toast("Đang xuất lại video…", "ok");
    closeModals();
    refreshJobs();
  } catch (err) { toast(err.message, "error"); }
});

// ---------------- Cài đặt ----------------
async function loadSettings() {
  SETTINGS = await api("/api/settings");
  if (typeof fillChannelSelect === "function") fillChannelSelect();
  writeOptions(SETTINGS.defaults || {});
}

function fillSettingsForm() {
  const s = SETTINGS;
  $("#setKey").value = "";
  $("#keyHint").textContent = s.anthropic_api_key_set ? `(đã lưu ${s.anthropic_api_key_hint} — để trống nếu giữ nguyên)` : "(chưa có)";
  $("#setGKey").value = "";
  $("#gKeyHint").textContent = s.google_api_key_set ? `(đã lưu ${s.google_api_key_hint} — để trống nếu giữ nguyên)` : "(chưa có)";
  $("#setModel").value = s.claude_model;
  $("#setOllamaModel").value = s.ollama_model;
  $("#setOllamaFit").checked = s.ollama_fit_ram !== false;
  $("#ramInfo").textContent = HEALTH?.ram_gb ? `(máy này: ${HEALTH.ram_gb} GB)` : "";
  const ol = HEALTH?.ollama || {};
  $("#ollamaState").textContent = ol.model_ready ? "(đã sẵn sàng)" : ol.running ? "(Ollama đang chạy, chưa tải mô hình)"
    : ol.installed ? "(đã cài)" : "(chưa cài — chạy CaiDat.bat)";
  $("#setWhisper").value = s.whisper_model;
  $("#setPreset").value = s.x264_preset;
  $("#setCrf").value = s.crf;
  $("#crfOut").textContent = s.crf;
  $("#setOutput").value = s.output_dir;
  $("#setOutput").placeholder = `Để trống = mặc định (${s.output_dir_effective})`;
  $("#setTags").value = s.default_hashtags;
  const c = $("#cookieName");
  c.textContent = s.cookies_present ? "Đã có cookies.txt" : "Chưa có cookies";
  c.classList.toggle("has", !!s.cookies_present);
}
$("#setCrf").addEventListener("input", (e) => ($("#crfOut").textContent = e.target.value));

$("#btnSettings").addEventListener("click", () => { fillSettingsForm(); $("#settingsModal").hidden = false; });
$("#btnSaveSettings").addEventListener("click", async () => {
  const body = {
    claude_model: $("#setModel").value, ollama_model: $("#setOllamaModel").value,
    ollama_fit_ram: $("#setOllamaFit").checked,
    whisper_model: $("#setWhisper").value, x264_preset: $("#setPreset").value,
    crf: Number($("#setCrf").value), output_dir: $("#setOutput").value.trim(), default_hashtags: $("#setTags").value.trim(),
  };
  const key = $("#setKey").value.trim();
  if (key) body.anthropic_api_key = key;
  const gkey = $("#setGKey").value.trim();
  if (gkey) body.google_api_key = gkey;
  try {
    SETTINGS = await api("/api/settings", { method: "POST", json: body });
    toast("Đã lưu cài đặt", "ok");
    closeModals();
    loadHealth();
  } catch (err) { toast(err.message, "error"); }
});
$("#cookieInput").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  const fd = new FormData();
  fd.append("file", f);
  try {
    await api("/api/assets/cookies", { method: "POST", body: fd });
    SETTINGS = await api("/api/settings");
    fillSettingsForm();
    toast("Đã lưu cookies", "ok");
    loadHealth();
  } catch (err) { toast(err.message, "error"); }
  e.target.value = "";
});

// ---------------- Modal chung ----------------
function closeModals() {
  for (const m of $$(".modal")) m.hidden = true;
  $("#jmVideo").pause();
  $("#clipVideo").pause();
  if (typeof MUSIC !== "undefined" && MUSIC.audio) MUSIC.audio.pause();
  openJobId = null;
  openJobData = null;
}
for (const b of $$("[data-close]")) b.addEventListener("click", closeModals);
for (const m of $$(".modal")) m.addEventListener("mousedown", (e) => { if (e.target === m) closeModals(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModals(); });

// ---------------- Khởi động ----------------
(async function init() {
  try { await loadSettings(); } catch (err) { toast("Không kết nối được tool: " + err.message, "error"); }
  loadHealth();
  await refreshJobs();
  initPreview();
  // Tab bị ẩn / thu nhỏ: ngừng hỏi trạng thái (đỡ CPU cho cả trình duyệt lẫn tool), mở lại thì cập nhật ngay
  setInterval(() => { if (!document.hidden) refreshJobs(); }, 1500);
  setInterval(() => { if (!document.hidden) loadHealth(); }, 30000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshJobs(); });
})();

// Đánh dấu câu đã chọn giọng riêng
$("#jmSegs").addEventListener("change", (e) => {
  if (e.target.matches(".seg-voice")) e.target.classList.toggle("set", !!e.target.value);
});

// Đang ở bước chỉnh sửa: lưu phụ đề rồi quay lại khung xem trước, chưa xuất video
$("#jmSaveSegs").addEventListener("click", async () => {
  const segments = $$("#jmSegs .seg").map((el) => ({ id: Number(el.dataset.id), text: $("textarea", el).value,
    voice: $(".seg-voice", el).value }));
  try {
    const id = openJobId;
    await api(`/api/jobs/${id}/segments`, { method: "POST", json: { segments } });
    toast("Đã lưu phụ đề — xem lại trên khung xem trước", "ok");
    closeModals();
    if (PV.editing !== id) openLayoutEdit(id, { quiet: true });
    else schedulePreview(0);
  } catch (err) { toast(err.message, "error"); }
});
