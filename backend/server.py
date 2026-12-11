"""
Premijerski Transkrajber - lokalni GPU backend.

Pokreće HTTP server na http://127.0.0.1:18765 koji:
  1. prima listu audio segmenata (fajl + source in/out + pozicija na timeline-u),
  2. ffmpeg-om ih izvlači i miksuje u jedan WAV poravnat sa sekvencom,
  3. (opciono) izdvaja samo glas (Demucs) i/ili koristi VAD da nađe samo dijaloge,
  4. transkribuje faster-whisper modelom na CUDA GPU-u (srpski),
  5. pravi single-line titlove (SRT) sa sekvencijalnim vremenima.
"""
from __future__ import annotations

import os
import sys
import json
import time
import uuid
import shutil
import threading
import subprocess
import traceback
from pathlib import Path
from typing import List, Optional

# ---------------------------------------------------------------------------
# Putanje: radi i iz izvornog koda i kao zapakovan exe (PyInstaller)
# ---------------------------------------------------------------------------
FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent
RES_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))          # bundlovani resursi (cuda, ffmpeg)
if os.environ.get("TRANSKRAJBER_HOME"):
    DATA_DIR = Path(os.environ["TRANSKRAJBER_HOME"])
elif FROZEN:
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PremijerskiTranskrajber"
else:
    DATA_DIR = APP_DIR
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR = DATA_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)


# ---------------------------------------------------------------------------
# Windows: CUDA DLL-ovi (bundlovani "cuda" folder ili pip paketi nvidia-*)
# ---------------------------------------------------------------------------
CUDA_DIR = DATA_DIR / "cuda"


def nvidia_pip_present() -> bool:
    """Dev okruženje: CUDA DLL-ovi već dolaze iz pip paketa nvidia-* u venv-u."""
    try:
        import nvidia  # type: ignore
        return any(Path(b, "cublas", "bin", "cublas64_12.dll").exists() for b in getattr(nvidia, "__path__", []))
    except ImportError:
        return False


def add_cuda_dir() -> None:
    _add_dll_dir(CUDA_DIR)


def _add_dll_dir(d: Path) -> None:
    if d.is_dir():
        try:
            os.add_dll_directory(str(d))
        except OSError:
            pass
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")


def _add_nvidia_dll_dirs() -> None:
    if os.name != "nt":
        return
    _add_dll_dir(RES_DIR / "cuda")      # stari build-ovi sa CUDA u paketu
    _add_dll_dir(CUDA_DIR)              # skinuto pri prvom pokretanju (cuda_fetch)
    try:
        import nvidia  # type: ignore
        for base in list(getattr(nvidia, "__path__", [])):
            for sub in Path(base).glob("*/bin"):
                _add_dll_dir(sub)
    except ImportError:
        pass


_add_nvidia_dll_dirs()

# Sopstveni folder za modele; ne zavisi od globalnog HF_HOME/tokena drugih alata
MODELS_DIR = DATA_DIR / "models"
MODELS_DIR.mkdir(exist_ok=True)
os.environ["HF_HOME"] = str(MODELS_DIR / "hf_home")
os.environ["HF_XET_CACHE"] = str(MODELS_DIR / "hf_home" / "xet")
os.environ["HF_TOKEN_PATH"] = str(MODELS_DIR / ".hf_token")
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# Bez konzole (exe / pythonw) -> loguj u fajl; inače forsiraj UTF-8
if sys.stdout is None or sys.stderr is None:
    _log = open(LOG_DIR / "server.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log
else:
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402
import uvicorn  # noqa: E402

from captions import build_single_line_captions, to_srt, transliterate  # noqa: E402

ROOT = APP_DIR
CONFIG_PATH = DATA_DIR / "config.json"
DEFAULT_CONFIG = {
    "host": "127.0.0.1",
    "port": 18765,
    "model": "large-v3",          # najtačniji za srpski; "large-v3-turbo" je ~3x brži
    "compute_type": "float16",
    "device": "cuda",
    "output_dir": str(Path.home() / "Documents" / "Premijerski Transkrajber"),
    "preload": True,
}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except Exception as e:  # noqa: BLE001
            print(f"[config] Greška u config.json: {e}")
    return cfg


def save_config(**updates) -> None:
    CFG.update(updates)
    saved = {}
    if CONFIG_PATH.exists():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            saved = {}
    saved.update(updates)
    CONFIG_PATH.write_text(json.dumps(saved, indent=2, ensure_ascii=False), encoding="utf-8")


CFG = load_config()
OUT_DIR = Path(CFG["output_dir"])
OUT_DIR.mkdir(parents=True, exist_ok=True)
TMP_DIR = OUT_DIR / "_tmp"
TMP_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# ffmpeg (bundlovan -> PATH -> imageio-ffmpeg)
# ---------------------------------------------------------------------------
def find_ffmpeg() -> str:
    bundled = RES_DIR / "ffmpeg" / "ffmpeg.exe"
    if bundled.exists():
        return str(bundled)
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        pass
    raise RuntimeError("ffmpeg nije pronađen.")


FFMPEG = find_ffmpeg()
SAMPLE_RATE = 16000


def run_ffmpeg(args: List[str]) -> None:
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg greška: {p.stderr.strip()[:800]}")


# ---------------------------------------------------------------------------
# Model (drži se u memoriji GPU-a između poziva)
# ---------------------------------------------------------------------------
_model_lock = threading.Lock()
_model = None
_batched = None
_model_name = None
_model_status = "nije učitan"


def get_model(name: Optional[str] = None):
    global _model, _batched, _model_name, _model_status
    name = name or CFG["model"]
    with _model_lock:
        if _model is not None and _model_name == name:
            return _model, _batched
        from faster_whisper import WhisperModel, BatchedInferencePipeline  # type: ignore
        from faster_whisper.utils import download_model  # type: ignore
        t0 = time.time()
        try:
            if Path(name).is_dir():
                path = name
            else:
                try:
                    path = download_model(name, local_files_only=True, cache_dir=str(MODELS_DIR))
                except Exception:  # noqa: BLE001 - nije skinut, idi online
                    _model_status = f"preuzimam {name} (samo prvi put)..."
                    path = download_model(name, cache_dir=str(MODELS_DIR))
        except Exception as e:  # noqa: BLE001
            _model_status = f"greška pri preuzimanju {name}: {e}"
            print(f"[model] {_model_status}")
            raise
        _model_status = f"učitavam {name} na GPU..."
        device = CFG["device"]
        compute = CFG["compute_type"]
        try:
            m = WhisperModel(path, device=device, compute_type=compute)
        except Exception as e:  # noqa: BLE001
            print(f"[model] CUDA nije uspela ({e}); prelazim na CPU int8.")
            device, compute = "cpu", "int8"
            m = WhisperModel(path, device=device, compute_type=compute)
        _model = m
        _batched = BatchedInferencePipeline(model=m)
        _model_name = name
        _model_status = f"{name} spreman ({device}/{compute}, {time.time() - t0:.1f}s)"
        print(f"[model] {_model_status}")
        return _model, _batched


def gpu_info() -> dict:
    info = {"cuda": False, "devices": 0}
    try:
        import ctranslate2  # type: ignore
        n = ctranslate2.get_cuda_device_count()
        info.update(cuda=n > 0, devices=n)
    except Exception:  # noqa: BLE001
        pass
    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=3, creationflags=flags,
        ).stdout.strip()
        if out:
            info["name"] = out.splitlines()[0]
    except Exception:  # noqa: BLE001
        pass
    return info


# ---------------------------------------------------------------------------
# API šeme
# ---------------------------------------------------------------------------
class Segment(BaseModel):
    path: str                       # putanja media fajla
    src_in: float                   # sekunde u source fajlu gde počinje deo
    duration: float                 # trajanje na timeline-u (sekunde)
    seq_start: float                # gde počinje na sekvenci (sekunde)
    speed: float = 1.0
    name: str = ""
    track: int = 0


class Options(BaseModel):
    model: Optional[str] = None
    language: str = "sr"
    script: str = "latin"           # "latin" | "cyrillic" | "auto"
    max_chars: int = 42             # max karaktera u jednoj liniji
    max_duration: float = 6.0
    min_duration: float = 0.7
    min_gap: float = 0.08           # minimalni razmak između titlova
    vad: bool = True                # samo delovi gde se priča
    isolate_voice: bool = False     # Demucs izdvajanje glasa (sporije)
    beam_size: int = 5
    batch_size: int = 16
    initial_prompt: str = ""
    uppercase: bool = False
    strip_end_period: bool = True
    name: str = "Transkript"


class TranscribeRequest(BaseModel):
    segments: List[Segment]
    range_start: float = 0.0        # sekvencijalno vreme početka (in point / prvi klip)
    range_end: float = 0.0
    options: Options = Field(default_factory=Options)


# ---------------------------------------------------------------------------
# Poslovi (jobs)
# ---------------------------------------------------------------------------
JOBS: dict = {}
_gpu_job_lock = threading.Lock()


def _set(job_id: str, **kw) -> None:
    JOBS[job_id].update(kw)


def build_mix(req: TranscribeRequest, wav_out: Path) -> float:
    """Izvlači i miksuje sve segmente u jedan mono 16 kHz WAV, poravnat sa range_start."""
    segs = [s for s in req.segments if s.duration > 0.01]
    if not segs:
        raise RuntimeError("Nema audio segmenata za transkripciju.")
    rs = req.range_start
    total = max(req.range_end - rs, max(s.seq_start + s.duration for s in segs) - rs)

    args: List[str] = []
    filters: List[str] = []
    for i, s in enumerate(segs):
        src_len = s.duration * abs(s.speed or 1.0)
        args += ["-ss", f"{max(s.src_in, 0):.4f}", "-t", f"{src_len:.4f}", "-i", s.path]
        chain = f"[{i}:a:0]aresample={SAMPLE_RATE},aformat=channel_layouts=mono"
        sp = abs(s.speed or 1.0)
        if abs(sp - 1.0) > 0.001:
            # atempo podržava 0.5-100, lančamo za manje vrednosti
            while sp < 0.5:
                chain += ",atempo=0.5"
                sp /= 0.5
            chain += f",atempo={sp:.5f}"
        delay_ms = max(0, int(round((s.seq_start - rs) * 1000)))
        chain += f",adelay={delay_ms}:all=1[a{i}]"
        filters.append(chain)

    n = len(segs)
    mix_inputs = "".join(f"[a{i}]" for i in range(n))
    if n == 1:
        filters.append(f"[a0]apad,atrim=0:{total:.4f}[out]")
    else:
        filters.append(f"{mix_inputs}amix=inputs={n}:normalize=0:dropout_transition=0,"
                       f"alimiter=limit=0.95,apad,atrim=0:{total:.4f}[out]")
    args += ["-filter_complex", ";".join(filters), "-map", "[out]",
             "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(wav_out)]
    run_ffmpeg(args)
    return total


def load_wav(path: Path):
    """Čita 16 kHz mono PCM WAV u float32 numpy (bez PyAV-a)."""
    import wave
    import numpy as np
    with wave.open(str(path), "rb") as w:
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


def isolate_voice(wav_in: Path, job_id: str) -> Path:
    """Demucs (htdemucs) izdvaja vokal; ako nije instaliran, vraća original."""
    if FROZEN:
        _set(job_id, warning="Demucs nije deo instalirane verzije - preskačem izdvajanje glasa.")
        return wav_in
    try:
        import demucs.separate  # type: ignore  # noqa: F401
    except ImportError:
        _set(job_id, warning="Demucs nije instaliran - preskačem izdvajanje glasa.")
        return wav_in
    out = TMP_DIR / f"demucs_{job_id}"
    cmd = [sys.executable, "-m", "demucs", "--two-stems", "vocals", "-n", "htdemucs",
           "-o", str(out), str(wav_in)]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)
    vocals = next(out.rglob("vocals.wav"), None)
    if p.returncode != 0 or vocals is None:
        _set(job_id, warning="Demucs nije uspeo - koristim originalni zvuk.")
        return wav_in
    clean = TMP_DIR / f"{job_id}_vocals16k.wav"
    run_ffmpeg(["-i", str(vocals), "-ac", "1", "-ar", str(SAMPLE_RATE), str(clean)])
    return clean


def run_job(job_id: str, req: TranscribeRequest) -> None:
    opt = req.options
    wav = TMP_DIR / f"{job_id}.wav"
    try:
        _set(job_id, status="extracting", progress=0.02, message="Izvlačim audio...")
        total = build_mix(req, wav)

        audio_path = wav
        if opt.isolate_voice:
            _set(job_id, status="isolating", progress=0.06, message="Izdvajam glas (Demucs)...")
            audio_path = isolate_voice(wav, job_id)

        _set(job_id, status="waiting_gpu", progress=0.08, message="Čekam GPU...")
        with _gpu_job_lock:
            _set(job_id, status="loading_model", progress=0.1, message="Učitavam model...")
            model, batched = get_model(opt.model)
            _set(job_id, status="transcribing", progress=0.12, message="Transkribujem na GPU...")
            t0 = time.time()
            audio_np = load_wav(audio_path)
            kw = dict(
                language=opt.language or None,
                word_timestamps=True,
                beam_size=opt.beam_size,
                vad_filter=opt.vad,
                condition_on_previous_text=False,
                initial_prompt=opt.initial_prompt or None,
            )
            if opt.vad:
                kw["vad_parameters"] = dict(min_silence_duration_ms=400, speech_pad_ms=200)
            try:
                segments_iter, info = batched.transcribe(audio_np, batch_size=opt.batch_size, **kw)
            except Exception:  # noqa: BLE001 - fallback na sekvencijalni mod
                kw.pop("condition_on_previous_text", None)
                segments_iter, info = model.transcribe(audio_np, **kw)

            words, raw_segments = [], []
            dur = max(info.duration or total, 0.001)
            for seg in segments_iter:
                raw_segments.append({"start": seg.start, "end": seg.end, "text": seg.text.strip()})
                for w in (seg.words or []):
                    words.append({"start": w.start, "end": w.end, "word": w.word,
                                  "p": round(w.probability, 3)})
                _set(job_id, progress=min(0.12 + 0.83 * (seg.end / dur), 0.95),
                     message=f"Transkribujem... {seg.end:6.1f}s / {dur:.1f}s")
            elapsed = time.time() - t0

        # skripta (latinica/ćirilica)
        if opt.script in ("latin", "cyrillic"):
            for w in words:
                w["word"] = transliterate(w["word"], opt.script)
            for s in raw_segments:
                s["text"] = transliterate(s["text"], opt.script)

        # pomeri na vreme sekvence
        off = req.range_start
        for w in words:
            w["start"] += off
            w["end"] += off
        for s in raw_segments:
            s["start"] += off
            s["end"] += off

        caps = build_single_line_captions(
            words, max_chars=opt.max_chars, max_duration=opt.max_duration,
            min_duration=opt.min_duration, min_gap=opt.min_gap,
            uppercase=opt.uppercase, strip_end_period=opt.strip_end_period,
        )
        srt = to_srt(caps)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in opt.name).strip() or "Transkript"
        srt_path = OUT_DIR / f"{safe}_{stamp}.srt"
        srt_path.write_text(srt, encoding="utf-8-sig")
        txt_path = OUT_DIR / f"{safe}_{stamp}.txt"
        txt_path.write_text("\n".join(s["text"] for s in raw_segments), encoding="utf-8")

        _set(job_id, status="done", progress=1.0,
             message=f"Gotovo: {len(caps)} titlova za {elapsed:.1f}s "
                     f"({total / max(elapsed, 0.01):.1f}x realtime)",
             result={
                 "captions": caps, "segments": raw_segments, "words": words, "srt": srt,
                 "srt_path": str(srt_path), "txt_path": str(txt_path),
                 "language": info.language, "language_probability": info.language_probability,
                 "audio_duration": total, "elapsed": elapsed, "model": _model_name,
             })
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        _set(job_id, status="error", message=str(e), progress=1.0)
    finally:
        for p in (wav, TMP_DIR / f"{job_id}_vocals16k.wav"):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        shutil.rmtree(TMP_DIR / f"demucs_{job_id}", ignore_errors=True)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
app = FastAPI(title="Premijerski Transkrajber")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def is_busy() -> bool:
    return any(j.get("status") not in ("done", "error") for j in JOBS.values())


def model_is_downloaded(name: Optional[str] = None) -> bool:
    name = name or CFG["model"]
    if Path(name).is_dir():
        return True
    try:
        from faster_whisper.utils import download_model  # type: ignore
        download_model(name, local_files_only=True, cache_dir=str(MODELS_DIR))
        return True
    except Exception:  # noqa: BLE001
        return False


@app.get("/health")
def health():
    return {"ok": True, "model": _model_name, "model_status": _model_status,
            "default_model": CFG["model"], "gpu": gpu_info(), "output_dir": str(OUT_DIR),
            "ffmpeg": FFMPEG}


@app.post("/transcribe")
def transcribe(req: TranscribeRequest):
    for s in req.segments:
        if not Path(s.path).exists():
            raise HTTPException(400, f"Fajl ne postoji: {s.path}")
    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {"id": job_id, "status": "queued", "progress": 0.0, "message": "U redu čekanja..."}
    threading.Thread(target=run_job, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id}


@app.get("/jobs/{job_id}")
def job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "Nepoznat posao")
    return JOBS[job_id]


class RebuildRequest(BaseModel):
    words: list
    options: Options = Field(default_factory=Options)


@app.post("/recaption")
def recaption(req: RebuildRequest):
    """Ponovo pravi titlove iz postojećih reči sa drugim podešavanjima (bez ponovne transkripcije)."""
    o = req.options
    caps = build_single_line_captions(req.words, max_chars=o.max_chars, max_duration=o.max_duration,
                                      min_duration=o.min_duration, min_gap=o.min_gap,
                                      uppercase=o.uppercase, strip_end_period=o.strip_end_period)
    return {"captions": caps, "srt": to_srt(caps)}


class SaveSrtRequest(BaseModel):
    srt: str
    name: str = "Transkript"


@app.post("/save_srt")
def save_srt(req: SaveSrtRequest):
    stamp = time.strftime("%Y%m%d_%H%M%S")
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in req.name).strip() or "Transkript"
    p = OUT_DIR / f"{safe}_{stamp}_edit.srt"
    p.write_text(req.srt, encoding="utf-8-sig")
    return {"srt_path": str(p)}


@app.post("/preload")
def preload(model: Optional[str] = None):
    threading.Thread(target=get_model, args=(model,), daemon=True).start()
    return {"ok": True}


if __name__ == "__main__":
    if CFG.get("preload"):
        threading.Thread(target=get_model, daemon=True).start()
    print(f"Premijerski Transkrajber backend: http://{CFG['host']}:{CFG['port']}  (izlaz: {OUT_DIR})")
    uvicorn.run(app, host=CFG["host"], port=int(CFG["port"]), log_level="warning")
