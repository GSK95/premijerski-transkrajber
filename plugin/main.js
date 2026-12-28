/* Premijerski Transkrajber - UXP panel za Premiere Pro 25.6+ / 26.x / 27.x */
const ppro = require("premierepro");
const uxp = require("uxp");

/* Tekstovi panela: [srpski, engleski] */
const TEXTS = {
  tab_main: ["Transkript", "Transcript"], tab_caps: ["Titlovi", "Captions"], tab_src: ["Izvor", "Source"],
  open_app: ["Otvori podešavanja", "Open settings"],
  mode_auto: ["Klip ili In/Out", "Clip or In/Out"], mode_sel: ["Izabrani klipovi", "Selected clips"], mode_io: ["In/Out opseg", "In/Out range"],
  lang_auto: ["Prepoznaj jezik", "Detect language"], lang_sr: ["Srpski", "Serbian"], lang_hr: ["Hrvatski", "Croatian"], lang_en: ["Engleski", "English"],
  lang_mk: ["Makedonski", "Macedonian"], lang_sl: ["Slovenački", "Slovenian"], lang_sq: ["Albanski", "Albanian"], lang_de: ["Nemački", "German"],
  lang_ru: ["Ruski", "Russian"], lang_it: ["Italijanski", "Italian"], lang_es: ["Španski", "Spanish"], lang_fr: ["Francuski", "French"], lang_tr: ["Turski", "Turkish"],
  b_go: ["Transkribuj", "Transcribe"], b_stop: ["Prekini", "Cancel"], b_import: ["Uvezi SRT", "Import SRT"],
  b_copy: ["Kopiraj", "Copy"], b_folder: ["Folder", "Folder"], b_app: ["Modeli i podešavanja programa", "Models and program settings"],
  b_recut: ["Preseci ponovo (briše ručne izmene)", "Cut again (discards manual edits)"], b_more: ["Prikaži još", "Show more"],
  c_preset: ["Preset", "Preset"], p_mine: ["Moj (Create captions)", "Mine (Create captions)"], p_custom: ["Prilagođeno", "Custom"],
  c_lines: ["Linije", "Lines"], c_single: ["Single (1)", "Single (1)"], c_double: ["Double (2)", "Double (2)"],
  c_max: ["Maks. dužina (znakova)", "Maximum length (chars)"], c_min: ["Min. trajanje (s)", "Minimum duration (s)"],
  c_gap: ["Razmak titlova (frejm)", "Gap (frames)"], c_maxdur: ["Maks. trajanje (s)", "Maximum duration (s)"],
  c_pause: ["Pauza = novi titl (s)", "Pause = new caption (s)"], c_lead: ["Ulazi ranije (ms)", "Starts earlier (ms)"],
  c_hold: ["Ostaje posle reči (ms)", "Stays after speech (ms)"], c_fps: ["Frame rate", "Frame rate"], fps_auto: ["Iz sekvence", "From sequence"],
  fps_auto_v: ["Iz sekvence ({v})", "From sequence ({v})"],
  c_script: ["Pismo za srpski", "Script for Serbian"], s_lat: ["Latinica", "Latin"], s_cyr: ["Ćirilica", "Cyrillic"],
  c_upper: ["VELIKA SLOVA", "UPPERCASE"], c_strip: ["Bez tačke/zareza na kraju", "No period/comma at the end"],
  caps_live: ["Promene se odmah vide na gotovim titlovima.", "Changes apply to the finished captions right away."],
  caps_edited: ["Titlovi su ručno menjani, pa se ne seku sami.", "The captions were edited by hand, so they are not cut again automatically."],
  tracks: ["Trake sa dijalogom", "Dialogue tracks"], muted: ["isključena", "muted"],
  words: ["Imena i termini u ovom snimku", "Names and terms in this recording"],
  o_vad: ["Traži samo govor (preskoči tišinu)", "Look for speech only (skip silence)"], o_import: ["Uvezi titlove čim budu gotovi", "Import captions when they are ready"],
  o_click: ["Transkribuj čim kliknem na klip", "Transcribe as soon as I click a clip"],
  n_off: ["Transkrajber nije pokrenut. Pokreni ga iz Start menija.", "Transkrajber is not running. Start it from the Start menu."],
  n_nomodel: ["Još nije izabran model.", "No model has been set up yet."],
  n_old: ["Program i panel nisu iste verzije ({v}). Restartuj Premiere.", "The program and the panel are different versions ({v}). Restart Premiere."],
  no_seq: ["Otvori sekvencu.", "Open a sequence."], nothing: ["Klikni na klip ili obeleži In/Out.", "Click a clip or set In/Out."],
  nested: ["Ugnežđena sekvenca: otvori je, pa transkribuj u njoj.", "Nested sequence: open it and transcribe inside."],
  src_clip: ["{n} × klip: {names}", "{n} × clip: {names}"], src_all: ["Cela sekvenca", "Whole sequence"], src_io: ["In/Out {a} - {b}", "In/Out {a} - {b}"],
  sending: ["Šaljem…", "Sending…"], working: ["Transkripcija je u toku.", "A transcription is running."],
  imported: ["Uvezeno: {f}. Prevuci ga na početak sekvence (00:00).", "Imported: {f}. Drag it to the start of the sequence (00:00)."],
  import_fail: ["Uvoz nije uspeo. Otvori folder i prevuci SRT u projekat.", "The import failed. Open the folder and drag the SRT into the project."],
  copied: ["Tekst je kopiran.", "The text was copied."], meta: ["{lang} · {model}", "{lang} · {model}"], error: ["Greška: {e}", "Error: {e}"],
  about: ["Verzija {v} · Transkribuje se na ovom računaru, snimci ne idu na internet.", "Version {v} · Transcription runs on this computer; recordings stay offline."],
};
let UI = "sr";
function t(key, vars) {
  let s = (TEXTS[key] || [key, key])[UI === "en" ? 1 : 0];
  if (vars) Object.keys(vars).forEach((k) => { s = s.split(`{${k}}`).join(vars[k]); });
  return s;
}

const SERVER = "http://127.0.0.1:18765";
const DIALOG_RE = /(dijal|dialog|\bdx\b|\bvo\b|voice|govor|glas|\bmic|\blav|boom|intervju|interview)/i;
const TICKS = 254016000000;                 // Premiere tikova u sekundi
const PAGE = 150;                           // koliko titlova se crta odjednom
const NUMS = ["max", "min_dur", "gap", "max_dur", "pause", "lead", "hold"];
const BOOLS = ["upper", "strip_end"];
// Iste vrednosti kao na serveru (captions.PRESETS); server ih osvežava kad se poveže
let PRESETS = { mine: { max: 28, lines: 1, min_dur: 3, gap: 2, pause: 0.45, max_dur: 7, lead: 40, hold: 100, upper: true, strip_end: true } };

const $ = (id) => document.getElementById(id);
const state = { busy: false, job: null, result: null, dirty: false, shown: 0, lines: 1, fps: 0, seqId: "", tracks: {}, trackSig: "", lastSel: "", doneSel: "", audioGuid: null, health: null, polling: false, nested: false, version: "" };

/* ---------------------------------------------------------------- util */
function load(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } }
function store(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* */ } }
const sec = (x) => (x && typeof x.seconds === "number" ? x.seconds : 0);
const show = (el, on) => el.classList[on ? "remove" : "add"]("hide");
const base = (p) => String(p).split(/[\\/]/).pop();
const pad = (n, w = 2) => String(n).padStart(w, "0");
function clock(s) {
  s = Math.max(0, s);
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = Math.floor(s % 60);
  return h ? `${h}:${pad(m)}:${pad(x)}` : `${m}:${pad(x)}`;
}
function status(msg, err = false) { $("status").textContent = msg || ""; $("status").className = err ? "err" : ""; }
function progress(p) { $("bar").style.width = `${Math.round((p || 0) * 100)}%`; }
function onPress(id, fn) {
  $(id).addEventListener("click", fn);
  $(id).addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(); } });
}

async function api(path, body) {
  const headers = { "X-Transkrajber": "1" };
  const opt = body ? { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(body) } : { headers };
  const r = await fetch(SERVER + path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : `HTTP ${r.status}`);
  return j;
}

/* ------------------------------------------------------------ premiere */
async function getSeq() {
  const project = await ppro.Project.getActiveProject();
  return project ? { project, seq: await project.getActiveSequence() } : {};
}

async function readFps(seq) {
  try { const f = TICKS / Number(await seq.getTimebase()); if (f >= 1 && f <= 1000) return f; } catch (e) { /* */ }
  try { const f = Number((await seq.getSettings()).getVideoFrameRate().value); if (f >= 1 && f <= 1000) return f; } catch (e) { /* */ }
  return 0;
}

async function isAudioItem(item, seq) {
  try { if (ppro.AudioClipTrackItem && item instanceof ppro.AudioClipTrackItem) return true; } catch (e) { /* */ }
  try { if (ppro.VideoClipTrackItem && item instanceof ppro.VideoClipTrackItem) return false; } catch (e) { /* */ }
  try {
    if (!state.audioGuid && (await seq.getAudioTrackCount()) > 0) state.audioGuid = String(await (await seq.getAudioTrack(0)).getMediaType());
    return String(await item.getMediaType()) === state.audioGuid;
  } catch (e) { return false; }
}

async function mediaPath(item) {
  const pi = await item.getProjectItem();
  const clip = pi && ppro.ClipProjectItem.cast(pi);
  if (!clip) return null;
  try { if (await clip.isSequence()) { state.nested = true; return null; } } catch (e) { /* */ }
  return (await clip.getMediaFilePath()) || null;
}

/** Deo timeline-a -> segment za server, po želji isečen na [lo, hi]. */
async function toSegment(item, lo = -Infinity, hi = Infinity, track = 0) {
  try { if (await item.isDisabled()) return null; } catch (e) { /* */ }
  const start = sec(await item.getStartTime()), end = sec(await item.getEndTime());
  const a = Math.max(start, lo), b = Math.min(end, hi);
  if (b - a < 0.05) return null;
  const path = await mediaPath(item);
  if (!path) return null;
  let speed = 1, name = "";
  try { speed = Math.abs((await item.getSpeed()) || 1); } catch (e) { /* */ }
  try { name = await item.getName(); } catch (e) { name = base(path); }
  return { path, src_in: sec(await item.getInPoint()) + (a - start) * speed, duration: b - a, seq_start: a, speed, name, track };
}

async function readTracks(seq) {
  const out = [], n = await seq.getAudioTrackCount();
  for (let i = 0; i < n; i++) {
    const track = await seq.getAudioTrack(i);
    let muted = false;
    try { muted = await track.isMuted(); } catch (e) { /* */ }
    out.push({ index: i, name: track.name || "", muted, track });
  }
  return out;
}

/** Izabrane trake se pamte za svaku sekvencu posebno. */
function chosenTracks(tracks) {
  let c = state.tracks[state.seqId];
  if (!c) {
    c = tracks.filter((x) => DIALOG_RE.test(x.name)).map((x) => x.index);
    if (!c.length && tracks.length) c = [0];
  }
  return c.filter((i) => i < tracks.length);
}

function renderTracks(tracks) {
  const chosen = chosenTracks(tracks);
  const sig = UI + state.seqId + tracks.map((x) => `${x.name}:${x.muted}`).join("|") + chosen;
  if (sig === state.trackSig) return;
  state.trackSig = sig;
  const box = $("tracks");
  box.innerHTML = "";
  tracks.forEach((x) => {
    const l = document.createElement("label"), cb = document.createElement("input"), s = document.createElement("span");
    l.className = "chk";
    cb.type = "checkbox";
    cb.checked = chosen.includes(x.index);
    cb.addEventListener("change", () => {
      const set = new Set(chosenTracks(tracks));
      if (cb.checked) set.add(x.index); else set.delete(x.index);
      delete state.tracks[state.seqId];
      state.tracks[state.seqId] = [...set].sort((a, b) => a - b);
      Object.keys(state.tracks).slice(0, -40).forEach((k) => delete state.tracks[k]);
      store("tracksBySeq", state.tracks);
      pollPremiere();
    });
    const generic = !x.name || /^(audio|a)\s*\d+$/i.test(x.name);
    s.textContent = `A${x.index + 1}${generic ? "" : " · " + x.name}${x.muted ? ` (${t("muted")})` : ""}`;
    l.appendChild(cb); l.appendChild(s); box.appendChild(l);
  });
}

async function fromSelection(seq, tracks) {
  const sel = await seq.getSelection();
  const items = sel ? await sel.getTrackItems() : [];
  if (!items || !items.length) return null;
  const audio = [], video = [];
  for (const it of items) ((await isAudioItem(it, seq)) ? audio : video).push(it);
  let use = [];
  if (audio.length) {
    for (const it of audio) use.push({ it, idx: await it.getTrackIndex() });
    const dlg = new Set(chosenTracks(tracks));
    const on = use.filter((x) => dlg.has(x.idx));   // muzika i efekti u selekciji se preskaču
    if (on.length) use = on;
  } else use = video.map((it) => ({ it, idx: 0 }));
  const seen = new Set(), segs = [];
  for (const x of use) {
    const s = await toSegment(x.it, -Infinity, Infinity, x.idx);
    const k = s && `${s.path}@${s.seq_start.toFixed(3)}@${s.src_in.toFixed(3)}`;
    if (s && !seen.has(k)) { seen.add(k); segs.push(s); }
  }
  if (!segs.length) return null;
  const names = [...new Set(segs.map((s) => s.name))];
  return { kind: "selection", segments: segs, range_start: Math.min(...segs.map((s) => s.seq_start)),
    range_end: Math.max(...segs.map((s) => s.seq_start + s.duration)), label: t("src_clip", { n: segs.length, names: names.slice(0, 3).join(", ") }) };
}

async function fromInOut(seq, tracks) {
  const endT = sec(await seq.getEndTime());
  let lo = sec(await seq.getInPoint()), hi = sec(await seq.getOutPoint());
  if (!(hi > lo)) { lo = 0; hi = endT; }
  hi = Math.min(hi, endT || hi);
  const want = new Set(chosenTracks(tracks)), segs = [];
  for (const x of tracks) {
    if (!want.has(x.index) || x.muted) continue;
    for (const it of x.track.getTrackItems(ppro.Constants.TrackItemType.CLIP, false) || []) {
      const s = await toSegment(it, lo, hi, x.index);
      if (s) segs.push(s);
    }
  }
  if (!segs.length) return null;
  const whole = lo <= 0.001 && Math.abs(hi - endT) < 0.05;
  const range = whole ? t("src_all") : t("src_io", { a: clock(lo), b: clock(hi) });
  return { kind: "inout", segments: segs, range_start: lo, range_end: hi, label: `${range} · A${[...want].map((i) => i + 1).join(", A")}` };
}

async function collect(seq, tracks) {
  const mode = $("mode").value;
  state.nested = false;
  const src = mode !== "inout" ? await fromSelection(seq, tracks) : null;
  if (src || mode === "selection" || state.nested) return src;
  return fromInOut(seq, tracks);
}

async function pollPremiere() {
  if (state.polling || state.busy) return;     // prethodno čitanje još traje
  state.polling = true;
  const info = $("sourceInfo");
  try {
    const { seq } = await getSeq();
    if (!seq) { info.textContent = t("no_seq"); return; }
    state.seqId = String(seq.guid || seq.name || "");
    const fps = await readFps(seq);
    if (fps !== state.fps) { state.fps = fps; fpsLabel(); }
    const tracks = await readTracks(seq);
    renderTracks(tracks);
    const src = await collect(seq, tracks);
    info.textContent = src ? `${src.label} · ${clock(src.range_end - src.range_start)}` : t(state.nested ? "nested" : "nothing");
    info.title = info.textContent;
    const key = src && src.kind === "selection" ? src.segments.map((s) => `${s.path}|${s.seq_start.toFixed(2)}|${s.duration.toFixed(2)}`).join(";") : "";
    if (key && $("autoClick").checked && key !== state.doneSel && key === state.lastSel && state.health && state.health.setup_done) {
      state.doneSel = key;
      state.polling = false;
      transcribe();
    }
    state.lastSel = key;
  } catch (e) {
    info.textContent = `Premiere: ${e.message}`;
  } finally { state.polling = false; }
}

/* -------------------------------------------------------------- server */
async function pollServer() {
  let h = null;
  try { h = await api("/health"); } catch (e) { /* ugašen */ }
  state.health = h;
  const n = $("notice");
  if (!h) $("noticeText").textContent = t("n_off");
  else if (!h.setup_done) $("noticeText").textContent = t("n_nomodel");
  else if (h.version && state.version && h.version !== state.version) $("noticeText").textContent = t("n_old", { v: `${h.version} / ${state.version}` });
  show(n, !h || !h.setup_done || (h.version && state.version && h.version !== state.version));
  show($("noticeBtn"), h && !h.setup_done);
  $("dot").className = !h ? "off" : h.busy || h.loading || !h.setup_done ? "busy" : "on";
  $("dot").title = h ? `${h.device === "cuda" ? "GPU" : "CPU"} · ${h.models.join(", ")}` : t("n_off");
  if (h) {
    if (h.presets) PRESETS = h.presets;
    if (h.ui_lang !== UI) setUi(h.ui_lang);
  }
  goState();
}

function goState() {
  $("go").textContent = t(state.busy ? "b_stop" : "b_go");
  $("go").className = "btn primary" + (state.busy ? " stop" : !state.health || !state.health.setup_done ? " off" : "");
}

/* ------------------------------------------------------- podešavanja titla */
function num(id) {
  const el = $(id), def = PRESETS.mine[id];
  const v = parseFloat(String(el.value).replace(",", "."));
  return isNaN(v) ? def : Math.min(+el.max, Math.max(+el.min, ["max", "gap", "lead", "hold"].includes(id) ? Math.round(v) : v));
}
function options() {
  const o = { language: $("language").value, script: $("script").value, lines: state.lines, vad: $("vad").checked, prompt: $("prompt").value.trim(), name: "Transkript",
    fps: $("fps").value === "auto" ? (state.fps || 29.97) : +$("fps").value };
  NUMS.forEach((k) => { o[k] = num(k); });
  BOOLS.forEach((k) => { o[k] = $(k).checked; });
  return o;
}
function setLines(n) {
  state.lines = n;
  $("lines1").className = "btn" + (n === 1 ? " on" : "");
  $("lines2").className = "btn last" + (n === 2 ? " on" : "");
}
function applyPreset(name) {
  const p = PRESETS[name];
  if (!p) return;
  NUMS.forEach((k) => { $(k).value = p[k]; });
  BOOLS.forEach((k) => { $(k).checked = p[k]; });
  setLines(p.lines);
}
function matchPreset() {
  const o = options();
  const hit = Object.keys(PRESETS).find((n) => [...NUMS, ...BOOLS, "lines"].every((k) => PRESETS[n][k] === o[k]));
  $("preset").value = hit || "custom";
}
function fpsLabel() {
  const o = $("fps").querySelector ? $("fps").querySelector("option") : null;
  if (o) o.textContent = state.fps ? t("fps_auto_v", { v: String(Math.round(state.fps * 1000) / 1000) }) : t("fps_auto");
}
function capsHint() {
  $("capsHint").textContent = !state.result ? "" : t(state.dirty ? "caps_edited" : "caps_live");
  show($("recut"), !!state.result && state.dirty);
}
let recutTimer = null;
function capsChanged() {
  matchPreset();
  savePrefs();
  if (state.result && !state.dirty) { clearTimeout(recutTimer); recutTimer = setTimeout(recut, 250); }
}
async function recut() {
  const r = state.result;
  if (!r) return;
  try {
    const out = await api("/recaption", { words: r.words, range_end: r.range_end, options: options() });
    if (r !== state.result) return;
    r.captions = out.captions;
    r.srt_path = "";                           // sledeći uvoz pravi nov fajl
    state.dirty = false;
    renderResult();
  } catch (e) { status(t("error", { e: e.message }), true); }
}

/* -------------------------------------------------------- transkripcija */
async function transcribe() {
  if (state.busy || !state.health || !state.health.setup_done) return;
  state.busy = true;
  goState();
  progress(0);
  status(t("sending"));
  try {
    const { seq } = await getSeq();
    if (!seq) throw new Error(t("no_seq"));
    state.seqId = String(seq.guid || seq.name || "");
    state.fps = (await readFps(seq)) || state.fps;
    const src = await collect(seq, await readTracks(seq));
    if (!src) throw new Error(t(state.nested ? "nested" : "nothing"));
    const o = options();
    o.name = (seq.name || "Sekvenca") + (src.kind === "selection" ? "_klip" : "");
    state.job = (await api("/transcribe", { segments: src.segments, range_start: src.range_start, range_end: src.range_end, options: o })).job_id;
    let j, fails = 0;
    for (;;) {
      await new Promise((r) => setTimeout(r, 400));
      try { j = await api(`/jobs/${state.job}`); fails = 0; } catch (e) { if (++fails > 8) throw e; continue; }
      progress(j.progress);
      status(j.message);
      if (["done", "error", "cancelled"].includes(j.status)) break;
    }
    if (j.status === "error") throw new Error(j.message);
    if (j.status === "done") {
      const r = j.result;
      state.result = r.captions.length ? r : null;
      state.dirty = false;
      renderResult();
      const langs = r.languages.map((l) => (TEXTS["lang_" + l] ? t("lang_" + l) : l)).join(" + ");
      status(j.message + (r.captions.length ? ` · ${langs}` : "") + (r.warning ? ` · ${r.warning}` : ""), !!r.warning);
      if (r.captions.length && $("autoImport").checked) await importSrt();
    }
  } catch (e) {
    progress(0);
    status(t("error", { e: e.message }), true);
  } finally {
    state.busy = false;
    state.job = null;
    goState();
  }
}
function goPressed() {
  if (!state.busy) transcribe();
  else if (state.job) api(`/jobs/${state.job}/cancel`, {}).catch(() => {});
}

/* ------------------------------------------------------------- rezultat */
function capRow(i) {
  const c = state.result.captions[i], two = state.lines === 2 || c.text.includes("\n");
  const row = document.createElement("div"), tc = document.createElement("div"), len = document.createElement("div");
  const inp = document.createElement(two ? "textarea" : "input");
  row.className = "cap";
  tc.className = "tc";
  tc.textContent = clock(c.start);
  tc.addEventListener("click", () => jump(c.start));
  if (!two) inp.type = "text";
  inp.value = c.text;
  const upd = () => {
    const n = Math.max(...inp.value.split("\n").map((l) => l.length));
    len.textContent = n;
    len.className = "len" + (n > num("max") ? " over" : "");
  };
  inp.addEventListener("input", () => { c.text = inp.value; if (!state.dirty) { state.dirty = true; capsHint(); } state.result.srt_path = ""; upd(); });
  upd();
  row.appendChild(tc); row.appendChild(inp); row.appendChild(len);
  return row;
}
function renderMore() {
  const box = $("captions"), n = state.result.captions.length, to = Math.min(n, state.shown + PAGE);
  const old = $("more");
  if (old) box.removeChild(old);
  for (let i = state.shown; i < to; i++) box.appendChild(capRow(i));
  state.shown = to;
  if (to < n) {
    const m = document.createElement("div");
    m.id = "more";
    m.className = "more link";
    m.textContent = `${t("b_more")} (${n - to})`;
    m.addEventListener("click", renderMore);
    box.appendChild(m);
  }
}
function renderResult() {
  $("captions").innerHTML = "";
  state.shown = 0;
  show($("tools"), !!state.result);
  if (state.result) renderMore();
  capsHint();
}

async function jump(s) {
  try { const { seq } = await getSeq(); await seq.setPlayerPosition(ppro.TickTime.createWithSeconds(s)); } catch (e) { status(t("error", { e: e.message }), true); }
}
function toSrt(caps) {
  const ts = (s) => { const ms = Math.round(Math.max(0, s) * 1000); return `${pad(Math.floor(ms / 3600000))}:${pad(Math.floor(ms / 60000) % 60)}:${pad(Math.floor(ms / 1000) % 60)},${pad(ms % 1000, 3)}`; };
  return caps.filter((c) => c.text.trim()).map((c, i) => `${i + 1}\n${ts(c.start)} --> ${ts(c.end)}\n${c.text.trim().replace(/\n\s*\n/g, "\n")}\n`).join("\n");
}
async function importSrt() {
  const r = state.result;
  if (!r) return;
  try {
    if (!r.srt_path) r.srt_path = (await api("/save_srt", { srt: toSrt(r.captions), name: r.name || "Transkript" })).srt_path;
    const { project } = await getSeq();
    let bin = null;
    try { bin = await project.getInsertionBin(); } catch (e) { /* */ }
    if (!bin) bin = await project.getRootItem();
    const ok = await project.importFiles([r.srt_path], true, bin, false);
    status(ok ? t("imported", { f: base(r.srt_path) }) : t("import_fail"), !ok);
  } catch (e) { status(t("error", { e: e.message }), true); }
}
async function copyText() {
  if (!state.result) return;
  const text = state.result.captions.map((c) => c.text).join("\n");
  try {
    if (navigator.clipboard.setContent) await navigator.clipboard.setContent({ "text/plain": text });
    else await navigator.clipboard.writeText(text);
    status(t("copied"));
  } catch (e) { status(t("error", { e: e.message }), true); }
}
async function openFolder() {
  try { await uxp.shell.openPath(state.health.output_dir); } catch (e) { status(t("error", { e: e.message }), true); }
}
const openApp = () => api("/show", {}).catch(() => status(t("n_off"), true));

/* ------------------------------------------------------------ jezik, start */
function setUi(lang) {
  UI = lang === "en" ? "en" : "sr";
  store("ui", UI);
  const all = document.querySelectorAll("[data-i]");
  for (let i = 0; i < all.length; i++) all[i].textContent = t(all[i].getAttribute("data-i"));
  $("uiLang").textContent = UI === "en" ? "SR" : "EN";
  $("uiLang").title = UI === "en" ? "Srpski" : "English";
  $("about").textContent = t("about", { v: state.version });
  state.trackSig = "";
  fpsLabel(); capsHint(); goState();
}
function openTab(name) {
  ["main", "caps", "src"].forEach((n) => { show($("page-" + n), n === name); $("tab-" + n).className = "tab" + (n === name ? " on" : ""); });
}
const PREFS = ["mode", "language", "fps", "script", "prompt", "vad", "autoImport", "autoClick", ...NUMS, ...BOOLS];
function savePrefs() {
  const p = { lines: state.lines };
  PREFS.forEach((id) => { const el = $(id); p[id] = el.type === "checkbox" ? el.checked : NUMS.includes(id) ? num(id) : el.value; });
  store("prefs2", p);
}
function restorePrefs() {
  applyPreset("mine");
  const p = load("prefs2", null);
  if (p) {
    PREFS.forEach((id) => { if (p[id] === undefined) return; const el = $(id); if (el.type === "checkbox") el.checked = p[id]; else el.value = p[id]; });
    setLines(p.lines === 2 ? 2 : 1);
  }
  ["mode:auto", "language:auto", "fps:auto", "script:latin"].forEach((x) => { const [id, d] = x.split(":"); if (!$(id).value) $(id).value = d; });
  matchPreset();
}

function init() {
  try { state.version = uxp.versions.plugin || ""; } catch (e) { /* */ }
  state.tracks = load("tracksBySeq", {});
  setUi(load("ui", "sr"));
  restorePrefs();
  ["main", "caps", "src"].forEach((n) => $("tab-" + n).addEventListener("click", () => openTab(n)));
  ["mode", "language", "prompt", "vad", "autoImport", "autoClick"].forEach((id) => $(id).addEventListener("change", () => { savePrefs(); if (id === "mode") pollPremiere(); }));
  [...NUMS, ...BOOLS, "fps", "script"].forEach((id) => $(id).addEventListener("change", () => { if (NUMS.includes(id)) $(id).value = num(id); capsChanged(); }));
  $("preset").addEventListener("change", () => { applyPreset($("preset").value); capsChanged(); });
  onPress("lines1", () => { setLines(1); capsChanged(); });
  onPress("lines2", () => { setLines(2); capsChanged(); });
  onPress("go", goPressed); onPress("importBtn", importSrt); onPress("copyBtn", copyText); onPress("folderBtn", openFolder);
  onPress("recut", recut); onPress("appBtn", openApp);
  $("noticeBtn").addEventListener("click", openApp);
  $("uiLang").addEventListener("click", () => { const l = UI === "en" ? "sr" : "en"; setUi(l); if (state.health) state.health.ui_lang = l; api("/ui_lang", { lang: l }).catch(() => {}); });
  pollServer();
  pollPremiere();
  setInterval(pollServer, 3000);
  setInterval(pollPremiere, 1500);
}

try { uxp.entrypoints.setup({ panels: { transkrajberPanel: { show() { /* */ } } } }); } catch (e) { /* već podešeno */ }
let started = false;
const boot = () => { if (!started) { started = true; init(); } };
document.addEventListener("DOMContentLoaded", boot);
if (document.readyState !== "loading") boot();
