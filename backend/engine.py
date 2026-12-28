"""
Motor za transkripciju: izvlačenje zvuka, prepoznavanje jezika, dekodiranje i provera rezultata.

Tok (izmeren na javnim srpskim snimcima, vidi README):
  1. VAD nalazi govor i seče ga na pauzama u isečke do 20 s,
  2. jezik se određuje za svaki isečak posebno pa glasanjem za ceo snimak (hr/bs/sr = isti jezik),
  3. isečci se dekoduju nezavisno (jedan loš ne kvari ostale),
  4. sumnjivi isečci (rupe, ponavljanje, nisko poverenje) dekoduju se još jednom, pažljivije,
  5. srpski, napredno: kad su preuzeta oba srpska i opšti model, sva tri glasaju za svaku reč (fusion.py),
  6. vremena reči se poravnavaju sa stvarnim početkom i krajem govora.
"""
from __future__ import annotations

import gc
import os
import re
import subprocess
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Dict, List, Optional

import captions
import fusion
import models
from i18n import T

SR = 16000
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
CHUNK_S = 20.0
BIG_VRAM = 20.0                                         # RTX 5090/4090/3090 i slične: napredni režim
# Whisper ove jezike stalno meša; za nas je to isti govor i isti model
SOUTH_SLAVIC = {"sr", "hr", "bs", "sh"}
# redosled izbora modela kad je izabrano "auto"
PREFER_SR = ("large-v3-sr2", "large-v3-sr", "large-v3", "large-v3-turbo", "small")
PREFER_OTHER = ("large-v3", "large-v3-turbo", "large-v3-sr", "large-v3-sr2", "small")
VOTERS = ("large-v3-sr2", "large-v3-sr", "large-v3")    # napredni režim; prvi je osnova
SERBIAN = ("large-v3-sr2", "large-v3-sr")               # glavni, dodatni; ne umeju pouzdano da prepoznaju jezik


class JobCancelled(Exception):
    pass


def family(lang: str) -> str:
    return "sr" if lang in SOUTH_SLAVIC else lang


# ---------------------------------------------------------------------------
# Zvuk
# ---------------------------------------------------------------------------
def _pcm(ffmpeg: str, seg, stream: int):
    import numpy as np
    sp = abs(seg.speed or 1.0)
    af = []
    if abs(sp - 1.0) > 0.001:
        r = sp
        while r < 0.5:
            af.append("atempo=0.5")
            r /= 0.5
        af.append(f"atempo={r:.5f}")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
           "-ss", f"{max(seg.src_in, 0):.4f}", "-t", f"{seg.duration * sp:.4f}", "-i", seg.path,
           "-map", f"0:a:{stream}", "-vn", *(["-af", ",".join(af)] if af else []),
           "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    p = subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    if p.returncode != 0 and not p.stdout:
        return None, p.stderr.decode("utf-8", "replace").strip()
    return np.frombuffer(p.stdout[: len(p.stdout) // 2 * 2], np.int16), ""


def extract_segment(ffmpeg: str, seg):
    """PCM jednog dela klipa. Ako je prva audio traka fajla nema (kamera sa više kanala), proba sledeće."""
    first, err = _pcm(ffmpeg, seg, 0)
    if first is None:
        if "matches no streams" in err:
            return None                                 # video bez zvuka
        raise RuntimeError(T("err_ffmpeg", name=Path(seg.path).name, err=err[:400]))
    if len(first) and int(abs(first.astype("int32")).max()) > 60:
        return first
    for i in range(1, 8):
        x, _ = _pcm(ffmpeg, seg, i)
        if x is None:
            break
        if len(x) and int(abs(x.astype("int32")).max()) > 60:
            return x
    return first


def build_mix(ffmpeg: str, segs: list, start: float, end: float, check: Callable[[], None],
              progress: Callable[[float], None]):
    """Svi delovi u jedan mono 16 kHz signal poravnat sa `start` na sekvenci."""
    import numpy as np
    segs = [s for s in segs if s.duration > 0.01]
    if not segs:
        raise RuntimeError(T("err_no_audio"))
    total = max(end, max(s.seq_start + s.duration for s in segs)) - start
    mix = np.zeros(int(total * SR) + 1, "float32")
    got = 0
    with ThreadPoolExecutor(4) as ex:
        for i, (s, x) in enumerate(zip(segs, ex.map(lambda s: (check(), extract_segment(ffmpeg, s))[1], segs))):
            check()
            progress((i + 1) / len(segs))
            if x is None:
                continue
            got += 1
            a = int(round((s.seq_start - start) * SR))
            if a < 0:
                x, a = x[-a:], 0
            n = min(len(x), len(mix) - a, int(s.duration * SR) + 1)
            if n > 0:
                mix[a:a + n] += x[:n].astype("float32") / 32768.0
    if not got:
        raise RuntimeError(T("err_no_audio_stream"))
    return mix, total


def condition(x):
    """Uklanja DC i pojačava tihe snimke (do 8x) - VAD promašuje tih govor."""
    import numpy as np
    if not len(x):
        return x
    x = x - float(x.mean())
    loud = float(np.percentile(np.abs(x[::7]), 99.5)) + 1e-9
    return np.clip(x * min(8.0, max(1.0, 0.5 / loud)), -1.0, 1.0).astype("float32")


# ---------------------------------------------------------------------------
# Učitani modeli (koliko ih staje zavisi od VRAM-a; posle mirovanja se oslobađaju zbog Premiere-a)
# ---------------------------------------------------------------------------
class Engine:
    def __init__(self, models_dir: Path):
        self.dir = models_dir
        self.lock = threading.RLock()                   # drži ga posao dok koristi model
        self.pool: Dict[str, tuple] = {}                # ime -> (model, batched, uređaj, tip), najstariji prvi
        self.vram = 0.0                                 # GB; upisuje server
        self.model = None
        self.batched = None
        self.name: Optional[str] = None
        self.device = ""
        self.compute = ""
        self.loading = ""
        self.error = ""
        self.last_used = time.time()

    # -- izbor -------------------------------------------------------------
    def installed(self) -> List[str]:
        return models.installed(self.dir)

    def choose(self, wanted: str, lang: Optional[str]) -> str:
        if wanted and wanted != "auto":
            if models.local_path(self.dir, wanted):
                return wanted
            raise RuntimeError(T("err_model_missing", model=wanted))
        have = self.installed()
        order = PREFER_SR if lang != "hr" and family(lang or "sr") == "sr" else PREFER_OTHER
        for m in (*order, *have):
            if m in have:
                return m
        raise RuntimeError(T("err_no_model"))

    @property
    def slots(self) -> int:
        """Koliko velikih modela sme istovremeno u VRAM (~3.2 GB po modelu + rad + mesto za Premiere)."""
        return 3 if self.vram >= BIG_VRAM else 2 if self.vram >= 14 else 1

    def _drop_others(self) -> bool:
        """Oslobodi modele koji se trenutno ne koriste."""
        gone = [n for n in self.pool if n != self.name]
        for n in gone:
            del self.pool[n]
        gc.collect()
        return bool(gone)

    def _use(self, name: str) -> None:
        self.pool[name] = self.pool.pop(name)           # na kraj: poslednji korišćen
        self.model, self.batched, self.device, self.compute = self.pool[name]
        self.name = name

    # -- učitavanje --------------------------------------------------------
    def load(self, name: str, device: str):
        with self.lock:
            self.last_used = time.time()
            if name in self.pool:
                self._use(name)
                return
            path = models.local_path(self.dir, name)
            if not path:
                raise RuntimeError(T("err_model_missing", model=name))
            self.model = self.batched = self.name = None
            while self.pool and (device != "cuda" or len(self.pool) >= self.slots):
                del self.pool[next(iter(self.pool))]
            gc.collect()
            from faster_whisper import BatchedInferencePipeline, WhisperModel  # type: ignore
            self.loading, self.error = name, ""
            tries = [("cuda", t) for t in cuda_types()] if device == "cuda" else []
            errors = []
            try:
                for dev, ct in (*tries, ("cpu", "int8")):
                    try:
                        kw = {"cpu_threads": max(4, (os.cpu_count() or 8) // 2)} if dev == "cpu" else {}
                        try:
                            m = WhisperModel(str(path), device=dev, compute_type=ct, **kw)
                        except RuntimeError as e:
                            if "out of memory" not in str(e).lower() or not self.pool:
                                raise
                            self._drop_others()
                            m = WhisperModel(str(path), device=dev, compute_type=ct, **kw)
                        break
                    except Exception as e:  # noqa: BLE001
                        print(f"[model] {name} {dev}/{ct}: {e}")
                        errors.append(str(e))
                        gc.collect()
                else:
                    raise RuntimeError(errors[0])
                self.pool[name] = (m, BatchedInferencePipeline(model=m), dev, ct)
                self._use(name)
                if device == "cuda" and dev == "cpu":
                    self.error = T("warn_cpu_fallback", err=errors[0][:200])
                print(f"[model] {name} {dev}/{ct}")
            except Exception as e:
                self.error = str(e)
                raise
            finally:
                self.loading = ""

    def unload(self) -> None:
        with self.lock:
            self.pool.clear()
            self.model = self.batched = None
            self.name = None
            gc.collect()

    def reset(self) -> None:
        """Promenjen uređaj ili biblioteke: izbaci model čim ga posao pusti."""
        threading.Thread(target=self.unload, daemon=True).start()

    def unload_if_idle(self, minutes: float) -> bool:
        if minutes <= 0 or self.model is None or time.time() - self.last_used < minutes * 60:
            return False
        if not self.lock.acquire(blocking=False):
            return False
        try:
            self.unload()
            return True
        finally:
            self.lock.release()

    # -- jezik -------------------------------------------------------------
    def _lang_probs(self, x) -> Dict[str, float]:
        import numpy as np
        f = self.model.feature_extractor(x)
        n = self.model.feature_extractor.nb_max_frames
        f = np.pad(f, ((0, 0), (0, max(0, n - f.shape[-1]))))[:, :n]
        out: Dict[str, float] = {}
        for tok, p in self.model.model.detect_language(self.model.encode(f))[0]:
            k = family(tok[2:-2])
            out[k] = out.get(k, 0.0) + float(p)
        return out

    def detect(self, x, chunks: List[dict], check: Callable[[], None]) -> tuple:
        """(jezik celine, sigurnost, isečci sa "lang"). Glasanje je ponderisano trajanjem govora."""
        def probe(c: dict) -> dict:
            check()
            p = self._lang_probs(x[int(c["start"] * SR):int(c["end"] * SR)])
            return {**c, "probs": p, "top": max(p, key=p.get)}

        def length(c: dict) -> float:
            return c["end"] - c["start"]

        done = [probe(c) for c in chunks]
        score: Dict[str, float] = {}
        for c in done:
            for k, v in c["probs"].items():
                score[k] = score.get(k, 0.0) + length(c) * v
        main = max(score, key=score.get)
        conf = score[main] / max(sum(map(length, done)), 1e-6)

        # Isečak koji nije čist (promena jezika usred njega) deli se na delove do 8 s
        fine: List[dict] = []
        for i, c in enumerate(done):
            edge = any(0 <= j < len(done) and done[j]["top"] != c["top"] and length(done[j]) >= 3 for j in (i - 1, i + 1))
            if len(c["parts"]) > 1 and (c["top"] != main or edge or c["probs"].get(main, 0.0) < 0.85):
                fine += [probe(g) for g in join_parts(c["parts"], 8.0)]
            else:
                fine.append(c)
        # drugi jezik važi samo kad je siguran i dovoljno dug
        for c in fine:
            sure = 0.75 if length(c) >= 5 else 0.93
            c["lang"] = c["top"] if c["top"] != main and length(c) >= 2.0 and c["probs"][c["top"]] >= sure else main
        total = sum(map(length, fine)) or 1.0
        for k in {c["lang"] for c in fine} - {main, "sr", "en"}:    # "egzotičan" jezik u par sekundi je šum
            if sum(length(c) for c in fine if c["lang"] == k) / total < 0.15:
                for c in fine:
                    c["lang"] = main if c["lang"] == k else c["lang"]
        out: List[dict] = []
        for c in fine:                                  # nazad u duže celine, ali samo unutar istog jezika
            last = out[-1] if out else None
            if last and last["lang"] == c["lang"] and c["end"] - last["start"] <= CHUNK_S and c["start"] - last["end"] <= 1.0:
                last["end"] = c["end"]
                last["parts"] = last["parts"] + c["parts"]
            else:
                out.append({k: c[k] for k in ("start", "end", "parts", "lang")})
        return main, min(conf, 1.0), out

    # -- transkripcija -----------------------------------------------------
    def _decode(self, x, clips: List[dict], lang: str, beam: int, batch: int, prompt: str,
                on_seg: Callable[[float], None], check: Callable[[], None]) -> List[dict]:
        kw = dict(language=lang, beam_size=beam, word_timestamps=True, vad_filter=False)
        if prompt:
            kw["hotwords"] = prompt
        b = batch if self.device == "cuda" else min(batch, 4)
        while True:
            out: List[dict] = []
            try:
                it, _ = self.batched.transcribe(x, batch_size=b, clip_timestamps=[{"start": c["start"], "end": c["end"]} for c in clips], **kw)
                for s in it:                            # greške stižu tek ovde (lenj generator)
                    check()
                    out.append(_seg(s))
                    on_seg(s.end)
                return out
            except RuntimeError as e:
                if "out of memory" not in str(e).lower():
                    raise
                if self._drop_others():
                    continue
                if b == 1:
                    raise
                b = max(1, b // 2)                      # Premiere je zauzeo VRAM - manji zalogaji
                print(f"[gpu] nema memorije, batch -> {b}")
                gc.collect()

    def _redo(self, x, c: dict, lang: str, prompt: str) -> List[dict]:
        """Pažljivo dekodiranje jednog isečka, sa promenom temperature kad model zapne."""
        a, b = max(0.0, c["start"] - 0.1), c["end"] + 0.1
        kw = dict(language=lang, beam_size=5, best_of=5, word_timestamps=True, vad_filter=False,
                  condition_on_previous_text=False, temperature=[0.0, 0.2, 0.4, 0.6, 0.8],
                  compression_ratio_threshold=2.2, log_prob_threshold=-0.9)
        if prompt:
            kw["hotwords"] = prompt
        it, _ = self.model.transcribe(x[int(a * SR):int(b * SR)], **kw)
        out = [_seg(s) for s in it]
        for s in out:
            s["start"] += a
            s["end"] += a
            for w in s["words"]:
                w["start"] += a
                w["end"] += a
        return out

    def transcribe(self, x, *, wanted: str, language: str, device: str, quality: str, vad: bool, prompt: str,
                   check: Callable[[], None], report: Callable[[float, str], None]) -> dict:
        """language: "auto", "sr", "en"... Vraća reči, segmente i prepoznate jezike."""
        with self.lock:
            raw, x = x, condition(x)
            dur = len(x) / SR
            chunks = split_speech(x, vad)
            res = dict(words=[], segments=[], language=language if language != "auto" else "", confidence=1.0,
                       languages=[], model="", redone=0, fused=0)
            if not chunks:
                return res
            # hrvatski izabran rukom ide na opšti model: 9.9% pogrešnih reči, srpski model 18% (FLEURS hr)
            lang = "hr" if language == "hr" else family(language)
            if language == "auto":
                # Jezik određuje samo opšti model. Srpski model je na srpskom govoru u 45% isečaka rekao "engleski"
                # (izmereno), pa kad nema opšteg, podrazumeva se srpski.
                have = self.installed()
                if wanted not in ("", "auto"):
                    lid = self.choose(wanted, None)
                elif self.name and self.name not in SERBIAN:
                    lid = self.name
                else:
                    lid = next((m for m in (*PREFER_OTHER, *have) if m in have and m not in SERBIAN), "large-v3-sr")
                if lid in SERBIAN:
                    lang = "sr"
                else:
                    report(0.02, T("job_loading", model=lid))
                    self.load(lid, device)
                    report(0.06, T("job_language"))
                    lang, res["confidence"], chunks = self.detect(x, chunks, check)
            if "lang" not in chunks[0]:
                chunks = [{**c, "lang": lang} for c in chunks]
            res["language"] = lang
            order = sorted({c["lang"] for c in chunks}, key=lambda k: (k != lang, k))
            res["languages"] = order
            total = sum(c["end"] - c["start"] for c in chunks)
            finished, used, out = 0.0, [], []
            batch = 16 if quality != "max" or self.vram >= BIG_VRAM else 8
            vote = quality == "max" and wanted in ("", "auto") and all(m in self.installed() for m in VOTERS)
            for k in order:
                mine = [c for c in chunks if c["lang"] == k]
                name = self.choose(wanted, k)
                report(0.08 + 0.9 * finished / total, T("job_loading", model=name))
                self.load(name, device)
                if name not in used:
                    used.append(name)
                span = sum(c["end"] - c["start"] for c in mine)

                def on_seg(t, base=finished, mine=mine):
                    d = sum(min(c["end"], t) - c["start"] for c in mine if c["start"] < t)
                    report(0.08 + 0.82 * (base + d) / total, T("job_running", t=_mmss(t), total=_mmss(dur)))
                segs = self._decode(x, mine, k, 5, batch, prompt, on_seg, check)
                if quality == "max":
                    runs = captions.speech_runs(x)
                    for c in suspicious(segs, mine, runs):
                        check()
                        report(0.08 + 0.82 * (finished + span) / total, T("job_verify", t=_mmss(c["start"])))
                        old = [s for s in segs if _inside(s, c)]
                        new = self._redo(x, c, k, prompt)
                        if _score(new, c, runs) > _score(old, c, runs) + 0.02:
                            segs = [s for s in segs if not _inside(s, c)] + new
                            res["redone"] += 1
                if vote and name == VOTERS[0]:
                    heard = []
                    for i, m in enumerate(VOTERS[1:], 2):
                        report(0.08 + 0.82 * (finished + span) / total, T("job_vote", i=i, n=len(VOTERS)))
                        self.load(m, device)
                        if m not in used:
                            used.append(m)
                        heard.append([s for s in self._decode(x, mine, k, 5, batch, prompt, lambda t: None, check)
                                      if not is_hallucination(s)])
                    res["fused"] = merge_votes(segs, heard, mine)
                for s in segs:
                    s["lang"] = k
                    for w in s["words"]:
                        w["lang"] = k
                out += [s for s in segs if not is_hallucination(s)]
                finished += span
            out.sort(key=lambda s: s["start"])
            words = [w for s in out for w in s["words"]]
            words.sort(key=lambda w: w["start"])
            report(0.96, T("job_align"))
            captions.refine(words, captions.speech_runs(raw))
            res.update(words=words, model=" + ".join(used),
                       segments=[{"start": s["start"], "end": s["end"], "text": s["text"], "lang": s["lang"]} for s in out])
            self.last_used = time.time()
            return res


def cuda_types() -> List[str]:
    """float16, pa štedljiviji INT8 ako ga kartica podržava (CTranslate2 ga na RTX 50 isključuje)."""
    try:
        import ctranslate2  # type: ignore
        ok = ctranslate2.get_supported_compute_types("cuda")
    except Exception:  # noqa: BLE001
        return ["float16"]
    return ["float16"] + [t for t in ("int8_float16",) if t in ok]


def merge_votes(segs: List[dict], others: List[List[dict]], clips: List[dict]) -> int:
    """Ubacuje glasove ostalih modela u segmente prvog (menja ih na mestu). Vraća broj promenjenih reči."""
    n = 0
    for c in clips:
        mine = [s for s in segs if _inside(s, c)]
        theirs = [[w for s in o if _inside(s, c) for w in s["words"]] for o in others]
        if not mine or not all(theirs):
            continue
        flat = [{**w, "seg": i} for i, s in enumerate(mine) for w in s["words"]]
        done, k = fusion.fuse(flat, theirs)
        if not k:
            continue
        n += k
        for i, s in enumerate(mine):
            s["words"] = [{q: v for q, v in w.items() if q != "seg"} for w in done if w["seg"] == i]
            s["text"] = "".join(w["word"] for w in s["words"]).strip()
    return n


def _seg(s) -> dict:
    return {"start": float(s.start), "end": float(s.end), "text": s.text.strip(), "logprob": float(s.avg_logprob),
            "nospeech": float(s.no_speech_prob),
            "words": [{"start": float(w.start), "end": float(w.end), "word": w.word, "p": round(float(w.probability), 3)}
                      for w in (s.words or [])]}


def _mmss(t: float) -> str:
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def _inside(s: dict, c: dict) -> bool:
    return c["start"] - 0.05 <= (s["start"] + s["end"]) / 2 <= c["end"] + 0.05


# ---------------------------------------------------------------------------
# Sečenje i provera
# ---------------------------------------------------------------------------
def join_parts(parts: List[tuple], limit: float) -> List[dict]:
    """Spaja delove govora preko kratkih pauza u isečke do `limit` sekundi."""
    out: List[dict] = []
    for a, b in parts:
        if out and b - out[-1]["start"] <= limit and a - out[-1]["end"] <= 1.0:
            out[-1]["end"] = b
            out[-1]["parts"].append((a, b))
        else:
            out.append({"start": a, "end": b, "parts": [(a, b)]})
    return out


def split_speech(x, vad: bool, limit: float = CHUNK_S) -> List[dict]:
    dur = len(x) / SR
    if dur < 0.1:
        return []
    if not vad:                                         # sve, bez izbacivanja tišine
        n = max(1, int(-(-dur // limit)))
        return [{"start": i * dur / n, "end": (i + 1) * dur / n, "parts": [(i * dur / n, (i + 1) * dur / n)]} for i in range(n)]
    from faster_whisper.vad import VadOptions, get_speech_timestamps  # type: ignore
    sp = get_speech_timestamps(x, VadOptions(threshold=0.2, min_silence_duration_ms=300, speech_pad_ms=200,
                                             min_speech_duration_ms=60, max_speech_duration_s=limit))
    return join_parts([(s["start"] / SR, s["end"] / SR) for s in sp], limit)


def _voiced(c: dict, runs: List[list]) -> float:
    return sum(max(0.0, min(b, c["end"]) - max(a, c["start"])) for a, b in runs)


def _hole(segs: List[dict], c: dict, runs: List[list]) -> float:
    """Najduži komad govora u isečku bez ijedne reči (izgubljena rečenica)."""
    pts = [c["start"]]
    for w in sorted((w for s in segs for w in s["words"]), key=lambda w: w["start"]):
        pts += [w["start"], w["end"]]
    pts.append(c["end"])
    return max((_voiced({"start": pts[i], "end": pts[i + 1]}, runs) for i in range(0, len(pts) - 1, 2)), default=0.0)


def _ratio(text: str) -> float:
    b = text.encode("utf-8")
    return len(b) / len(zlib.compress(b)) if b else 0.0


def suspicious(segs: List[dict], chunks: List[dict], runs: List[list]) -> List[dict]:
    bad = []
    for c in chunks:
        mine = [s for s in segs if _inside(s, c)]
        text = " ".join(s["text"] for s in mine)
        if (not mine and _voiced(c, runs) > 0.8) or (mine and (
                min(s["logprob"] for s in mine) < -0.75 or _ratio(text) > 2.2 or _hole(mine, c, runs) > 1.6)):
            bad.append(c)
    return bad


def _score(segs: List[dict], c: dict, runs: List[list]) -> float:
    if not segs:
        return -2.0
    text = " ".join(s["text"] for s in segs)
    n = sum(len(s["words"]) for s in segs) or 1
    lp = sum(s["logprob"] * len(s["words"]) for s in segs) / n
    return lp - 0.25 * _hole(segs, c, runs) - (1.5 if _ratio(text) > 2.4 else 0.0)


# Rečenice koje Whisper izmišlja u tišini i muzici (naučio ih iz titlova sa interneta)
_GHOST = re.compile(
    r"^\W*(?:(?:titl\w*|prevod\w*|prijevod\w*|obrada)\s*(?::|by|i obrada|od strane|uradi\w*).{0,60}|.*(?:amara\.org|opensubtitles|podnapisi\.net).*|"
    r"hvala (?:vam )?(?:što|sto) (?:ste )?(?:pratili|gledali|gledate).{0,40}|"
    r"(?:thanks|thank you)(?: so much)? for watching.{0,20}|(?:please )?subscribe(?: to (?:my|the|our) channel)?|"
    r"\[?(?:muzika|music|applause|aplauz)\]?)\W*$", re.I)


def is_hallucination(s: dict) -> bool:
    if not s["words"]:
        return True
    p = sum(w["p"] for w in s["words"]) / len(s["words"])
    text = captions.to_latin(s["text"])
    if _GHOST.match(text) and (p < 0.75 or s["nospeech"] > 0.3 or "amara" in text.lower()):
        return True
    return s["nospeech"] > 0.85 and s["logprob"] < -1.0
