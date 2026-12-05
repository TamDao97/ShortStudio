"use strict";
// Hồ sơ kênh, thư viện nhạc và ý tưởng AI cho video.
// Dùng chung các hàm của app.js / editor.js: $, $$, api, toast, esc, readOptions, writeOptions, openJob…

// ======================= HỒ SƠ KÊNH =======================
const CH = { list: [], cur: null };

function fillChannelSelect() {
  const sel = $("#chSelect");
  const val = sel.value;
  const list = SETTINGS?.channels || [];
  sel.innerHTML = `<option value="">— Không chọn kênh —</option>` +
    list.map((c) => `<option value="${esc(c.id)}">${esc(c.name || "Kênh chưa đặt tên")}</option>`).join("");
  sel.value = list.some((c) => c.id === val) ? val : "";
  $("#chHint").hidden = list.length > 0;
}

// Chọn kênh ở cột trái → nạp các tùy chọn riêng của kênh (logo, giọng, kiểu chữ…)
$("#chSelect").addEventListener("change", (e) => {
  const ch = (SETTINGS?.channels || []).find((c) => c.id === e.target.value);
  if (ch && ch.options && Object.keys(ch.options).length) {
    writeOptions({ ...ch.options, channel: ch.id });
    schedulePreview(0);
    toast(`Đã nạp tùy chọn của kênh "${ch.name}"`, "ok");
  }
});

const CH_FIELDS = { name: "#chName", topic: "#chTopic", audience: "#chAudience", tone: "#chTone", persona: "#chPersona",
  hashtags: "#chTags", cta: "#chCta" };

function renderChannels() {
  $("#chList").innerHTML = CH.list.length
    ? CH.list.map((c) => `<button class="ch-item${c.id === CH.cur ? " active" : ""}" data-id="${esc(c.id)}" type="button">
        ${esc(c.name || "Kênh chưa đặt tên")}</button>`).join("")
    : `<p class="hint">Chưa có kênh nào.</p>`;
  const c = CH.list.find((x) => x.id === CH.cur);
  $("#chForm").hidden = !c;
  if (!c) return;
  for (const [k, sel] of Object.entries(CH_FIELDS)) $(sel).value = c[k] || "";
  const n = Object.keys(c.options || {}).length;
  $("#chPresetInfo").textContent = n ? "— đã lưu" : "— chưa có (dùng tùy chọn đang chọn khi thêm video)";
}

function newChannelId() { return "ch" + Math.random().toString(36).slice(2, 9); }

$("#btnChannels").addEventListener("click", () => {
  CH.list = JSON.parse(JSON.stringify(SETTINGS?.channels || []));
  CH.cur = $("#chSelect").value || CH.list[0]?.id || null;
  if (!CH.list.length) {
    const c = { id: newChannelId(), name: "", options: {} };
    CH.list.push(c);
    CH.cur = c.id;
  }
  renderChannels();
  $("#channelModal").hidden = false;
});
$("#chList").addEventListener("click", (e) => {
  const b = e.target.closest(".ch-item");
  if (b) { CH.cur = b.dataset.id; renderChannels(); }
});
$("#chForm").addEventListener("input", () => {
  const c = CH.list.find((x) => x.id === CH.cur);
  if (!c) return;
  for (const [k, sel] of Object.entries(CH_FIELDS)) c[k] = $(sel).value;
  const btn = $(`.ch-item[data-id="${CH.cur}"]`);
  if (btn) btn.textContent = c.name || "Kênh chưa đặt tên";
});
$("#chNew").addEventListener("click", () => {
  const c = { id: newChannelId(), name: "", options: {} };
  CH.list.push(c);
  CH.cur = c.id;
  renderChannels();
  $("#chName").focus();
});
$("#chDelete").addEventListener("click", () => {
  const c = CH.list.find((x) => x.id === CH.cur);
  if (!c || !confirm(`Xóa kênh "${c.name || "chưa đặt tên"}"? (Video đã làm không bị ảnh hưởng)`)) return;
  CH.list = CH.list.filter((x) => x.id !== CH.cur);
  CH.cur = CH.list[0]?.id || null;
  renderChannels();
});
$("#chSavePreset").addEventListener("click", () => {
  const c = CH.list.find((x) => x.id === CH.cur);
  if (!c) return;
  const o = readOptions();
  delete o.channel;
  delete o.pick_clips;
  c.options = o;
  renderChannels();
  toast("Đã lấy tùy chọn ở cột trái — bấm Lưu kênh để lưu lại", "ok");
});
$("#chSave").addEventListener("click", async () => {
  const list = CH.list.filter((c) => (c.name || "").trim() || (c.topic || "").trim());
  try {
    SETTINGS = await api("/api/settings", { method: "POST", json: { channels: list } });
    const keep = $("#chSelect").value;
    fillChannelSelect();
    $("#chSelect").value = list.some((c) => c.id === CH.cur) ? CH.cur : keep;
    $("#chSelect").dispatchEvent(new Event("change", { bubbles: true }));
    toast(`Đã lưu ${list.length} kênh`, "ok");
    closeModals();
  } catch (err) { toast(err.message, "error"); }
});

// ======================= THƯ VIỆN NHẠC =======================
const MUSIC = { moods: {}, tracks: [], loaded: false, audio: null };

async function loadMusic() {
  const r = await api("/api/music");
  MUSIC.moods = r.moods;
  MUSIC.tracks = r.tracks;
  MUSIC.loaded = true;
  $("#btnMusicLib").textContent = `🎵 Thư viện (${r.tracks.length})`;
  return r;
}

const moodOptions = (sel) => Object.entries(MUSIC.moods)
  .map(([k, v]) => `<option value="${k}"${k === sel ? " selected" : ""}>${esc(v)}</option>`).join("");

function renderMusic() {
  $("#musicMood").innerHTML = moodOptions($("#musicMood").value || "thu_gian");
  $("#musicList").innerHTML = MUSIC.tracks.length ? MUSIC.tracks.map((t) => `
    <div class="music-row" data-id="${esc(t.id)}">
      <button class="btn ghost small" data-m="play" type="button" title="Nghe thử">▶</button>
      <div class="music-name" title="${esc(t.name)}">${esc(t.name)}</div>
      <select data-m="mood">${moodOptions(t.mood)}</select>
      <button class="btn ghost small" data-m="use" type="button" title="Dùng bài này cho video sắp làm">Dùng</button>
      <button class="btn ghost small danger" data-m="del" type="button" title="Xóa khỏi thư viện">🗑</button>
    </div>`).join("") : `<p class="hint">Thư viện trống. Tải nhạc lên ở trên.</p>`;
}

$("#btnMusicLib").addEventListener("click", async () => {
  try { await loadMusic(); renderMusic(); $("#musicModal").hidden = false; }
  catch (err) { toast(err.message, "error"); }
});
$("#musicInput").addEventListener("change", async (e) => {
  const files = [...e.target.files];
  e.target.value = "";
  const mood = $("#musicMood").value;
  for (const [i, f] of files.entries()) {
    toast(`Đang tải nhạc lên ${i + 1}/${files.length}…`);
    const fd = new FormData();
    fd.append("file", f);
    try { await api(`/api/music?mood=${encodeURIComponent(mood)}`, { method: "POST", body: fd }); }
    catch (err) { toast(`${f.name}: ${err.message}`, "error"); }
  }
  await loadMusic();
  renderMusic();
  toast(`Đã thêm ${files.length} bài`, "ok");
});
$("#musicList").addEventListener("click", async (e) => {
  const row = e.target.closest(".music-row");
  const m = e.target.dataset.m;
  if (!row || !m) return;
  const t = MUSIC.tracks.find((x) => x.id === row.dataset.id);
  if (m === "play") {
    const playing = MUSIC.audio && !MUSIC.audio.paused && MUSIC.playing === t.id;
    MUSIC.audio?.pause();
    if (playing) { MUSIC.audio = null; return; }
    MUSIC.audio = new Audio(`/api/music/${t.id}/file`);
    MUSIC.playing = t.id;
    MUSIC.audio.play();
  } else if (m === "use") {
    setOpts({ music: t.path });
    toast(`Đã chọn nhạc nền: ${t.name}`, "ok");
  } else if (m === "del") {
    if (!confirm(`Xóa "${t.name}" khỏi thư viện?`)) return;
    await api(`/api/music/${t.id}`, { method: "DELETE" });
    await loadMusic();
    renderMusic();
  }
});
$("#musicList").addEventListener("change", async (e) => {
  const row = e.target.closest(".music-row");
  if (row && e.target.dataset.m === "mood") {
    await api(`/api/music/${row.dataset.id}`, { method: "POST", json: { mood: e.target.value } });
    const t = MUSIC.tracks.find((x) => x.id === row.dataset.id);
    if (t) t.mood = e.target.value;
  }
});

// ======================= Ý TƯỞNG AI =======================
const hasSpeech = (j) => (j?.segments || []).some((x) => !x.narr && (x.text || "").trim());

function musicSelect(mood, chosen) {
  const same = MUSIC.tracks.filter((t) => t.mood === mood);
  const other = MUSIC.tracks.filter((t) => t.mood !== mood);
  const opt = (t) => `<option value="${esc(t.path)}"${t.path === chosen ? " selected" : ""}>${esc(t.name)} — ${esc(MUSIC.moods[t.mood] || "")}</option>`;
  return `<option value="">— Không thêm nhạc —</option>` +
    (same.length ? `<optgroup label="Hợp với phương án này">${same.map(opt).join("")}</optgroup>` : "") +
    (other.length ? `<optgroup label="Bài khác trong thư viện">${other.map(opt).join("")}</optgroup>` : "");
}

async function renderIdeas(j) {
  if (!j) return;
  if (!MUSIC.loaded) { try { await loadMusic(); } catch { /* bỏ qua */ } }
  const r = j.ideas;
  const speech = hasSpeech(j);
  const busy = ["queued", "running"].includes(j.status);
  $("#ideaGen").disabled = busy;
  $("#ideaGen").textContent = r?.ideas?.length ? "↻ Gợi ý lại" : "💡 Gợi ý ý tưởng";
  const ch = (SETTINGS?.channels || []).find((c) => c.id === j.options?.channel);
  $("#ideaInfo").innerHTML = (busy ? "Video đang xử lý — đợi tới bước chỉnh sửa rồi gợi ý. " : "") +
    (ch ? `Viết theo kênh <b>${esc(ch.name)}</b>. ` : "Chưa chọn kênh — AI viết theo phong cách chung (chọn kênh ở cột trái rồi Gợi ý lại để đúng chất kênh). ") +
    (speech ? "Video có lời thoại gốc: áp dụng sẽ đổi hook, tiêu đề, caption, nhạc (giữ phụ đề gốc)." : "");
  $("#ideaSeen").hidden = !r?.seen;
  $("#ideaSeen").innerHTML = r?.seen ? `👁 <b>AI thấy:</b> ${esc(r.seen)} <small>(${esc(r.engine || "")})</small>` : "";
  if (!r?.ideas?.length) {
    $("#ideaList").innerHTML = `<p class="hint">Chưa có ý tưởng. Bấm <b>💡 Gợi ý ý tưởng</b>: AI xem các khung hình của video rồi viết 3 phương án lời bình, hook, tiêu đề, caption và chọn nhạc.</p>`;
    return;
  }
  const budget = r.budget || 0;
  $("#ideaList").innerHTML = r.ideas.map((it, i) => {
    const pick = MUSIC.tracks.find((t) => t.mood === it.music_mood);
    return `
    <div class="idea-card" data-i="${i}">
      <div class="idea-top"><b>Phương án ${i + 1}: ${esc(it.angle)}</b>
        <span class="idea-mood">🎵 ${esc(MUSIC.moods[it.music_mood] || it.music_mood)}</span></div>
      <label class="field"><span>Hook (chữ lớn đầu video)</span><input type="text" data-f="hook" value="${esc(it.hook)}" maxlength="80"></label>
      <label class="field"><span>Lời bình (giọng AI đọc + phụ đề) <small class="idea-words"></small></span>
        <textarea data-f="script" rows="5" ${speech ? "disabled" : ""}>${esc(it.script)}</textarea></label>
      <label class="field"><span>Tiêu đề bài đăng</span><input type="text" data-f="title" value="${esc(it.title)}"></label>
      <label class="field"><span>Caption</span><textarea data-f="caption" rows="2">${esc(it.caption)}</textarea></label>
      <label class="field"><span>Hashtag</span><input type="text" data-f="hashtags" value="${esc((it.hashtags || []).join(" "))}"></label>
      <div class="grid2">
        <label class="field"><span>Nhạc nền</span><select data-f="music">${musicSelect(it.music_mood, pick?.path || "")}</select></label>
        <label class="check idea-mute"><input type="checkbox" data-f="mute_orig" ${pick && !speech ? "checked" : ""}> Tắt âm thanh gốc</label>
      </div>
      ${MUSIC.tracks.length ? "" : `<p class="hint">Thư viện nhạc trống — mở <b>🎵 Thư viện</b> (mục Logo &amp; nhạc nền) để thêm nhạc cho AI chọn.</p>`}
      <button class="btn primary small" data-f="apply" type="button">✅ Dùng phương án này</button>
    </div>`;
  }).join("");
  for (const card of $$(".idea-card")) updateWords(card, budget);
}

function updateWords(card, budget) {
  const ta = $('[data-f="script"]', card);
  const n = ta.value.trim() ? ta.value.trim().split(/\s+/).length : 0;
  const el = $(".idea-words", card);
  el.textContent = `${n}/${budget} chữ${n > budget * 1.1 ? " — hơi dài so với video, nên rút gọn" : ""}`;
  el.classList.toggle("over", n > budget * 1.1);
}

$("#ideaList").addEventListener("input", (e) => {
  const card = e.target.closest(".idea-card");
  if (card && e.target.dataset.f === "script") updateWords(card, openJobData?.ideas?.budget || 0);
});

$("#ideaList").addEventListener("click", async (e) => {
  if (e.target.dataset.f !== "apply") return;
  const card = e.target.closest(".idea-card");
  const f = (k) => $(`[data-f="${k}"]`, card);
  const id = openJobId;
  const body = {
    hook: f("hook").value, title: f("title").value, caption: f("caption").value,
    hashtags: f("hashtags").value, music: f("music").value, mute_orig: f("mute_orig").checked,
  };
  if (!f("script").disabled) body.script = f("script").value;
  e.target.disabled = true;
  try {
    const r = await api(`/api/jobs/${id}/apply-idea`, { method: "POST", json: body });
    closeModals();
    await openLayoutEdit(id, { quiet: true });
    toast(r.notes?.length ? r.notes[0] : "Đã áp dụng phương án — xem trước rồi bấm ✅ Xuất video", "ok");
  } catch (err) { toast(err.message, "error"); e.target.disabled = false; }
});

$("#ideaGen").addEventListener("click", async () => {
  const id = openJobId;
  const btn = $("#ideaGen");
  btn.disabled = true;
  btn.textContent = "AI đang xem video…";
  $("#ideaList").innerHTML = `<p class="hint">AI đang xem các khung hình và nghĩ ý tưởng. Với Claude mất khoảng 1 phút; với AI miễn phí trên máy có thể mất 3–6 phút. Bạn có thể đóng cửa sổ này, quay lại sau.</p>`;
  try {
    const res = await api(`/api/jobs/${id}/ideas`, { method: "POST", json: { options: { channel: $("#chSelect").value || openJobData?.options?.channel || "" } } });
    if (openJobId === id && openJobData) { openJobData.ideas = res; renderIdeas(openJobData); }
    toast("AI đã gợi ý xong", "ok");
  } catch (err) {
    toast(err.message, "error");
    if (openJobId === id) renderIdeas(openJobData);
  } finally { btn.disabled = false; }
});

// tải sẵn thư viện nhạc để hiện số bài trên nút
loadMusic().catch(() => {});
