/* Premijerski Transkrajber - UXP panel za Premiere Pro 25.6+ / 26.x / 27.x */
const ppro = require("premierepro");
const uxp = require("uxp");

const SERVER = "http://127.0.0.1:18765";
const DIALOG_RE = /(dijal|dialog|dx|\bvo\b|voice|govor|glas|mic|lav|boom|intervju|interview)/i;

const $ = (id) => document.getElementById(id);
const state = {
  busy: false,
  lastResult: null,
  lastSelKey: "",
  lastDoneKey: "",
  trackSig: "",
  checkedTracks: loadJSON("checkedTracks", null),
  audioGuid: null,
};

/* ---------------------------------------------------------------- util */
function loadJSON(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } }
function saveJSON(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* */ } }
const sec = (t) => (t && typeof t.seconds === "number" ? t.seconds : 0);
function fmt(s) {
  s = Math.max(0, s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return `${h > 0 ? String(h).padStart(2, "0") + ":" : ""}${String(m).padStart(2, "0")}:${x.toFixed(2).padStart(5, "0")}`;
}
function setStatus(msg, err = false) { const el = $("status"); el.textContent = msg || ""; el.className = "status" + (err ? " err" : ""); }
function setProgress(p) { $("bar").style.width = `${Math.round((p || 0) * 100)}%`; }
function baseName(p) { return String(p).split(/[\\/]/).pop(); }

async function api(path, body) {
  const opt = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const r = await fetch(SERVER + path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || `HTTP ${r.status}`);
  return j;
}

/* ------------------------------------------------------------ premiere */
async function getCtx() {
  const project = await ppro.Project.getActiveProject();
  if (!project) return {};
  const seq = await project.getActiveSequence();
  return { project, seq };
}

async function isAudioItem(item, seq) {
  try { if (ppro.AudioClipTrackItem && item instanceof ppro.AudioClipTrackItem) return true; } catch (e) { /* */ }
  try { if (ppro.VideoClipTrackItem && item instanceof ppro.VideoClipTrackItem) return false; } catch (e) { /* */ }
  try {
    if (!state.audioGuid && (await seq.getAudioTrackCount()) > 0) {
      state.audioGuid = String(await (await seq.getAudioTrack(0)).getMediaType());
    }
    return String(await item.getMediaType()) === state.audioGuid;
  } catch (e) { return false; }
}

async function mediaPath(item) {
  const pi = await item.getProjectItem();
  if (!pi) return null;
  const clip = ppro.ClipProjectItem.cast(pi);
  if (!clip) return null;
  try { if (await clip.isSequence()) return null; } catch (e) { /* */ }
  const p = await clip.getMediaFilePath();
  return p || null;
}

/** Pretvara track item u segment za backend (po želji isečen na [lo, hi] sekvence). */
async function itemToSegment(item, lo = -Infinity, hi = Infinity, trackIdx = 0) {
  try { if (await item.isDisabled()) return null; } catch (e) { /* */ }
  const start = sec(await item.getStartTime());
  const end = sec(await item.getEndTime());
  const a = Math.max(start, lo), b = Math.min(end, hi);
  if (b - a < 0.05) return null;
  const path = await mediaPath(item);
  if (!path) return null;
  let speed = 1;
  try { speed = Math.abs((await item.getSpeed()) || 1); } catch (e) { /* */ }
  const srcIn = sec(await item.getInPoint()) + (a - start) * speed;
  let name = "";
  try { name = await item.getName(); } catch (e) { name = baseName(path); }
  return { path, src_in: srcIn, duration: b - a, seq_start: a, speed, name, track: trackIdx };
}

async function readTracks(seq) {
  const n = await seq.getAudioTrackCount();
  const tracks = [];
  for (let i = 0; i < n; i++) {
    const t = await seq.getAudioTrack(i);
    let muted = false;
    try { muted = await t.isMuted(); } catch (e) { /* */ }
    tracks.push({ index: i, name: t.name || `A${i + 1}`, muted, track: t });
  }
  return tracks;
}

function renderTracks(tracks) {
  const sig = tracks.map((t) => `${t.index}:${t.name}`).join("|");
  if (sig === state.trackSig) return;
  state.trackSig = sig;
  let checked = state.checkedTracks;
  if (!checked || !checked.some((i) => i < tracks.length)) {
    checked = tracks.filter((t) => DIALOG_RE.test(t.name)).map((t) => t.index);
    if (!checked.length && tracks.length) checked = [0];
    state.checkedTracks = checked;
  }
  const box = $("tracks");
  box.innerHTML = "";
  tracks.forEach((t) => {
    const l = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = checked.includes(t.index);
    cb.addEventListener("change", () => {
      const set = new Set(state.checkedTracks || []);
      cb.checked ? set.add(t.index) : set.delete(t.index);
      state.checkedTracks = [...set].sort((a, b) => a - b);
      saveJSON("checkedTracks", state.checkedTracks);
    });
    l.appendChild(cb);
    l.appendChild(document.createTextNode(` A${t.index + 1}${t.name && t.name !== `A${t.index + 1}` ? " · " + t.name : ""}${t.muted ? " (mute)" : ""}`));
    box.appendChild(l);
  });
}

/** Skuplja segmente iz selekcije. */
async function collectSelection(seq) {
  const sel = await seq.getSelection();
  const items = sel ? await sel.getTrackItems() : [];
  if (!items || !items.length) return null;
  const audio = [], video = [];
  for (const it of items) ((await isAudioItem(it, seq)) ? audio : video).push(it);

  const segs = [];
  if (audio.length) {
    // Ako je bar jedan selektovani audio na dijalog traci - uzmi samo dijalog trake
    const withIdx = [];
    for (const it of audio) withIdx.push({ it, idx: await it.getTrackIndex() });
    const dlg = new Set(state.checkedTracks || []);
    const onDlg = withIdx.filter((x) => dlg.has(x.idx));
    for (const x of (onDlg.length ? onDlg : withIdx)) {
      const s = await itemToSegment(x.it, -Infinity, Infinity, x.idx);
      if (s) segs.push(s);
    }
  } else {
    for (const it of video) {
      const s = await itemToSegment(it);
      if (s) segs.push(s);
    }
  }
  // dedupe (isti fajl + isti početak)
  const seen = new Set();
  const out = segs.filter((s) => { const k = `${s.path}@${s.seq_start.toFixed(3)}@${s.src_in.toFixed(3)}`; if (seen.has(k)) return false; seen.add(k); return true; });
  if (!out.length) return null;
  const lo = Math.min(...out.map((s) => s.seq_start));
  const hi = Math.max(...out.map((s) => s.seq_start + s.duration));
  return { kind: "selection", segments: out, range_start: lo, range_end: hi, label: `${out.length} klip(a): ${[...new Set(out.map((s) => s.name))].slice(0, 3).join(", ")}` };
}

/** Skuplja segmente sa dijalog traka između In i Out tačke. */
async function collectInOut(seq) {
  let lo = sec(await seq.getInPoint());
  let hi = sec(await seq.getOutPoint());
  const endT = sec(await seq.getEndTime());
  if (!(hi > lo)) { lo = 0; hi = endT; }
  const tracks = await readTracks(seq);
  const want = new Set(state.checkedTracks || [0]);
  const segs = [];
  for (const t of tracks) {
    if (!want.has(t.index) || t.muted) continue;
    const items = t.track.getTrackItems(ppro.Constants.TrackItemType.CLIP, false) || [];
    for (const it of items) {
      const s = await itemToSegment(it, lo, hi, t.index);
      if (s) segs.push(s);
    }
  }
  if (!segs.length) return null;
  const whole = lo <= 0.001 && Math.abs(hi - endT) < 0.05;
  return { kind: "inout", segments: segs, range_start: lo, range_end: hi,
    label: `${whole ? "Cela sekvenca" : "In/Out"} ${fmt(lo)} → ${fmt(hi)} · ${segs.length} seg. sa A${[...want].map((i) => i + 1).join(",A")}` };
}

async function collectSource() {
  const { seq } = await getCtx();
  if (!seq) throw new Error("Nema aktivne sekvence.");
  const mode = $("mode").value;
  if (mode === "selection") return collectSelection(seq);
  if (mode === "inout") return collectInOut(seq);
  return (await collectSelection(seq)) || (await collectInOut(seq));
}

/* --------------------------------------------------------------- polling */
async function pollPremiere() {
  try {
    const { seq } = await getCtx();
    if (!seq) { $("sourceInfo").textContent = "Nema aktivne sekvence."; return; }
    renderTracks(await readTracks(seq));
    const src = await collectSource();
    $("sourceInfo").textContent = src ? `${src.kind === "selection" ? "● Klip" : "◆ Opseg"}: ${src.label}\nTrajanje: ${fmt(src.range_end - src.range_start)}` : "Ništa nije izabrano (selektuj klip ili postavi In/Out).";
    const key = src ? src.segments.map((s) => `${s.path}|${s.seq_start.toFixed(2)}|${s.duration.toFixed(2)}`).join(";") : "";
    if (src && src.kind === "selection" && $("autoClick").checked && !state.busy && key !== state.lastDoneKey) {
      if (key === state.lastSelKey) { state.lastDoneKey = key; startTranscription(src); }
    }
    state.lastSelKey = key;
  } catch (e) {
    $("sourceInfo").textContent = "Premiere: " + e.message;
  }
}

async function pollServer() {
  const pill = $("server");
  try {
    const h = await api("/health");
    const gpu = h.gpu && h.gpu.cuda ? "GPU" : "CPU";
    pill.textContent = `${gpu} · ${h.model || "model…"}`;
    pill.title = `${h.model_status}\n${(h.gpu && h.gpu.name) || ""}\nIzlaz: ${h.output_dir}`;
    pill.className = "pill " + (h.model ? "on" : "busy");
    state.outputDir = h.output_dir;
  } catch (e) {
    pill.textContent = "server ugašen";
    setStatus("GPU server ne radi: pokreni \"Premijerski Transkrajber\" iz Start menija (ikonica pored sata).", true);
    pill.title = "Pokreni Premijerski Transkrajber iz Start menija";
    pill.className = "pill off";
  }
}

/* ---------------------------------------------------------- transcription */
function options() {
  const m = $("model").value;
  return {
    model: m === "custom" ? ($("customModel").value.trim() || null) : m,
    language: "sr",
    script: $("script").value,
    max_chars: +$("maxChars").value || 42,
    max_duration: +$("maxDur").value || 6,
    min_duration: +$("minDur").value || 0.7,
    vad: $("vad").checked,
    isolate_voice: $("isolate").checked,
    uppercase: $("upper").checked,
    strip_end_period: $("stripDot").checked,
    initial_prompt: $("prompt").value.trim(),
    name: "Transkript",
  };
}

async function startTranscription(src) {
  if (state.busy) return;
  state.busy = true;
  $("go").disabled = true;
  setProgress(0);
  try {
    src = src || (await collectSource());
    if (!src) throw new Error("Ništa za transkripciju: selektuj klip ili postavi In/Out.");
    const { seq } = await getCtx();
    const opts = options();
    opts.name = (seq && seq.name ? seq.name : "Sekvenca") + (src.kind === "selection" ? "_klip" : "_inout");
    setStatus("Šaljem na GPU server…");
    const { job_id } = await api("/transcribe", { segments: src.segments, range_start: src.range_start, range_end: src.range_end, options: opts });
    let job;
    for (;;) {
      await new Promise((r) => setTimeout(r, 400));
      job = await api(`/jobs/${job_id}`);
      setProgress(job.progress);
      setStatus(job.message + (job.warning ? `  ⚠ ${job.warning}` : ""));
      if (job.status === "done" || job.status === "error") break;
    }
    if (job.status === "error") throw new Error(job.message);
    state.lastResult = job.result;
    renderResult(job.result);
    setStatus(job.message);
    if ($("autoImport").checked) await importSrt(job.result.srt_path);
  } catch (e) {
    setStatus("Greška: " + e.message, true);
  } finally {
    state.busy = false;
    $("go").disabled = false;
  }
}

function renderResult(res) {
  $("resultBox").style.display = "";
  $("resultMeta").textContent = `${res.captions.length} titlova · ${res.model || ""} · ${res.elapsed ? res.elapsed.toFixed(1) + "s" : ""}`;
  const box = $("captions");
  box.innerHTML = "";
  const maxC = +$("maxChars").value || 42;
  res.captions.forEach((c, i) => {
    const row = document.createElement("div");
    row.className = "cap";
    const tc = document.createElement("span");
    tc.className = "tc";
    tc.textContent = fmt(c.start);
    tc.title = `${fmt(c.start)} → ${fmt(c.end)} (klik = skoči)`;
    tc.addEventListener("click", () => jumpTo(c.start));
    const inp = document.createElement("input");
    inp.type = "text";
    inp.value = c.text;
    const len = document.createElement("span");
    const upd = () => { len.textContent = inp.value.length; len.className = "len" + (inp.value.length > maxC ? " over" : ""); };
    inp.addEventListener("input", () => { res.captions[i].text = inp.value; res.dirty = true; upd(); });
    upd();
    row.append(tc, inp, len);
    box.appendChild(row);
  });
}

async function jumpTo(t) {
  try { const { seq } = await getCtx(); await seq.setPlayerPosition(ppro.TickTime.createWithSeconds(t)); } catch (e) { setStatus("Skok nije uspeo: " + e.message, true); }
}

function captionsToSrt(caps) {
  const ts = (s) => { const ms = Math.round(Math.max(0, s) * 1000); const h = Math.floor(ms / 3600000), m = Math.floor(ms / 60000) % 60, x = Math.floor(ms / 1000) % 60; return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")},${String(ms % 1000).padStart(3, "0")}`; };
  return caps.filter((c) => c.text.trim()).map((c, i) => `${i + 1}\n${ts(c.start)} --> ${ts(c.end)}\n${c.text.trim()}\n`).join("\n");
}

async function currentSrtPath() {
  const r = state.lastResult;
  if (!r) throw new Error("Nema rezultata.");
  if (r.dirty) {
    const saved = await api("/save_srt", { srt: captionsToSrt(r.captions), name: baseName(r.srt_path).replace(/\.srt$/i, "") });
    r.srt_path = saved.srt_path;
    r.dirty = false;
  }
  return r.srt_path;
}

/** Uvozi SRT u projekat (kao caption stavku). Prevuci je na početak sekvence (00:00) - vremena su već poravnata. */
async function importSrt(path) {
  try {
    path = path || (await currentSrtPath());
    const { project } = await getCtx();
    let bin = null;
    try { bin = await project.getInsertionBin(); } catch (e) { /* */ }
    if (!bin) bin = await project.getRootItem();
    const ok = await project.importFiles([path], true, bin, false);
    setStatus(ok ? `SRT uvezen: ${baseName(path)} → prevuci ga na timeline na 00:00:00:00 (vremena su poravnata sa sekvencom).`
                 : "Uvoz SRT-a nije uspeo - otvori folder i prevuci SRT ručno.", !ok);
  } catch (e) {
    setStatus("Uvoz: " + e.message, true);
  }
}

async function resegment() {
  const r = state.lastResult;
  if (!r || !r.words) return;
  try {
    const out = await api("/recaption", { words: r.words, options: options() });
    r.captions = out.captions;
    r.dirty = true;
    renderResult(r);
    setStatus(`Ponovo isečeno: ${out.captions.length} titlova (klikni Uvezi SRT).`);
  } catch (e) { setStatus("Greška: " + e.message, true); }
}

async function copyText() {
  const r = state.lastResult;
  if (!r) return;
  const text = r.captions.map((c) => c.text).join("\n");
  try {
    if (navigator.clipboard && navigator.clipboard.setContent) await navigator.clipboard.setContent({ "text/plain": text });
    else await navigator.clipboard.writeText(text);
    setStatus("Tekst kopiran.");
  } catch (e) { setStatus("Kopiranje nije uspelo: " + e.message, true); }
}

async function openFolder() {
  try { await uxp.shell.openPath(state.outputDir || (state.lastResult && state.lastResult.srt_path.replace(/[\\/][^\\/]+$/, ""))); }
  catch (e) { setStatus("Folder: " + (state.outputDir || "") + " (" + e.message + ")", true); }
}

/* ------------------------------------------------------------------ init */
const PREFS = ["mode", "model", "customModel", "script", "maxChars", "maxDur", "minDur", "vad", "isolate", "upper", "stripDot", "autoImport", "prompt", "autoClick"];
function restorePrefs() {
  const p = loadJSON("prefs", {});
  PREFS.forEach((id) => { if (p[id] === undefined) return; const el = $(id); el.type === "checkbox" ? (el.checked = p[id]) : (el.value = p[id]); });
  $("customRow").style.display = $("model").value === "custom" ? "" : "none";
}
function savePrefs() {
  const p = {};
  PREFS.forEach((id) => { const el = $(id); p[id] = el.type === "checkbox" ? el.checked : el.value; });
  saveJSON("prefs", p);
  $("customRow").style.display = $("model").value === "custom" ? "" : "none";
}

function init() {
  restorePrefs();
  PREFS.forEach((id) => $(id).addEventListener("change", savePrefs));
  $("model").addEventListener("change", () => { const m = options().model; if (m) api(`/preload?model=${encodeURIComponent(m)}`, {}).catch(() => {}); });
  $("go").addEventListener("click", () => startTranscription());
  $("importBtn").addEventListener("click", () => importSrt());
  $("resegment").addEventListener("click", resegment);
  $("copyBtn").addEventListener("click", copyText);
  $("folderBtn").addEventListener("click", openFolder);
  pollServer();
  pollPremiere();
  setInterval(pollServer, 3000);
  setInterval(() => { if (!state.busy) pollPremiere(); }, 900);
}

try {
  uxp.entrypoints.setup({ panels: { transkrajberPanel: { show() { /* */ } } } });
} catch (e) { /* već podešeno */ }
let started = false;
const boot = () => { if (!started) { started = true; init(); } };
document.addEventListener("DOMContentLoaded", boot);
if (document.readyState !== "loading") boot();
