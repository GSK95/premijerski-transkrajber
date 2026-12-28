"""
Premijerski Transkrajber - lokalni server za Premiere panel (http://127.0.0.1:18765).

Prima listu delova klipova sa timeline-a, izvlači zvuk, transkribuje ga na grafičkoj kartici
(engine.py) i vraća titlove (captions.py) poravnate sa sekvencom. Ništa se ne šalje na internet.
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
from typing import List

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

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import i18n  # noqa: E402
from captions import PRESETS, build_captions, to_srt, transliterate  # noqa: E402
from engine import BIG_VRAM, VOTERS, Engine, JobCancelled, build_mix  # noqa: E402,F401
from i18n import T  # noqa: E402

CONFIG_PATH = DATA_DIR / "config.json"
DEFAULT_CONFIG = {
    "port": 18765,
    "ui_lang": "",                # "sr" | "en"; prazno = po jeziku Windowsa
    "offered": "",                # za koji se preporučeni model prozor već jednom sam otvorio
    "setup_done": False,          # prvo pokretanje: korisnik bira modele u prozoru
    "model": "auto",              # "auto" = najbolji preuzeti model za prepoznat jezik
    "device": "auto",             # "auto" | "cpu"
    "quality": "max",             # "max" | "fast"
    "unload_min": 15,             # oslobodi VRAM posle mirovanja; 0 = nikad
    "words": "",                  # imena i termini koji uvek pomažu
    "output_dir": str(Path.home() / "Documents" / "Premijerski Transkrajber"),
}
HOST = "127.0.0.1"                # namerno nije podesivo: server ne sme na mrežu


def app_version() -> str:
    for p in (RES_DIR / "plugin" / "manifest.json", APP_DIR.parent / "plugin" / "manifest.json"):
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8")).get("version", "")
    return ""


VERSION = app_version()


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if saved.get("device") not in ("auto", "cpu"):
                saved.pop("device", None)               # 1.1 je čuvao "cuda"
            if "setup_done" not in saved:
                saved.pop("model", None)                # 1.1: izbor modela sada je automatski
            cfg.update({k: v for k, v in saved.items() if k in cfg and isinstance(v, type(cfg[k]))})
        except Exception as e:  # noqa: BLE001
            print(f"[config] {e}")
    if cfg["ui_lang"] not in ("sr", "en"):
        cfg["ui_lang"] = i18n.system_lang()
    return cfg


_cfg_lock = threading.Lock()


def save_config(**updates) -> None:
    with _cfg_lock:
        CFG.update(updates)
        tmp = CONFIG_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(CFG, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, CONFIG_PATH)
    i18n.set_lang(CFG["ui_lang"])


CFG = load_config()
i18n.set_lang(CFG["ui_lang"])


def out_dir() -> Path:
    p = Path(CFG["output_dir"])
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise RuntimeError(T("err_output", path=p)) from e
    return p


# ---------------------------------------------------------------------------
# ffmpeg (bundlovan -> PATH -> imageio-ffmpeg)
# ---------------------------------------------------------------------------
def find_ffmpeg() -> str:
    bundled = RES_DIR / "ffmpeg" / "ffmpeg.exe"
    if bundled.exists():
        return str(bundled)
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
    raise RuntimeError("ffmpeg nije pronađen / ffmpeg not found")


FFMPEG = find_ffmpeg()
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
ENGINE = Engine(MODELS_DIR)

_gpu_cache: tuple = (0.0, {})


def gpu_info(fresh: bool = False) -> dict:
    """{"name": ..., "vram": GB} ili {} kad nema NVIDIA kartice. Kešira se - panel pita svake 3 s."""
    global _gpu_cache
    if not fresh and time.time() - _gpu_cache[0] < 300:
        return _gpu_cache[1]
    info: dict = {}
    try:
        import ctranslate2  # type: ignore
        if ctranslate2.get_cuda_device_count() > 0:
            info = {"name": "NVIDIA", "vram": 0.0}
            out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=6, creationflags=NO_WINDOW,
                                 stdin=subprocess.DEVNULL).stdout.strip()
            if out:
                name, mem = out.splitlines()[0].rsplit(",", 1)
                info = {"name": name.strip(), "vram": round(float(mem) / 1024, 1)}
    except Exception as e:  # noqa: BLE001
        print(f"[gpu] {e}")
    _gpu_cache = (time.time(), info)
    return info


def suggested_models() -> list:
    """Šta treba ovom računaru; kartice sa 20+ GB (RTX 5090...) dobijaju i dodatni srpski model za glasanje."""
    g = gpu_info()
    if not g:
        return ["small"]
    return ["large-v3-sr2", "large-v3"] + (["large-v3-sr"] if g["vram"] >= BIG_VRAM else [])


def cuda_ready() -> bool:
    import cuda_fetch
    return nvidia_pip_present() or cuda_fetch.is_ready(CUDA_DIR)


def device() -> str:
    return "cuda" if CFG["device"] == "auto" and gpu_info() and cuda_ready() else "cpu"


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
    model: str = ""                 # prazno = kako je izabrano u tray prozoru
    language: str = Field("auto", pattern=r"^(auto|[a-z]{2,3})$")
    script: str = "latin"           # "latin" | "cyrillic" - samo za srpski
    # titlovi - ista polja kao "Create captions"
    max: int = Field(PRESETS["mine"]["max"], ge=4, le=100)
    lines: int = Field(PRESETS["mine"]["lines"], ge=1, le=2)
    min_dur: float = Field(PRESETS["mine"]["min_dur"], ge=0, le=30)
    gap: int = Field(PRESETS["mine"]["gap"], ge=0, le=60)               # frejmovi
    pause: float = Field(PRESETS["mine"]["pause"], ge=0.05, le=3)
    max_dur: float = Field(PRESETS["mine"]["max_dur"], ge=0.5, le=30)
    lead: int = Field(PRESETS["mine"]["lead"], ge=0, le=500)            # ms
    hold: int = Field(PRESETS["mine"]["hold"], ge=0, le=1000)           # ms
    upper: bool = PRESETS["mine"]["upper"]
    strip_end: bool = PRESETS["mine"]["strip_end"]
    fps: float = 29.97
    vad: bool = True
    prompt: str = ""
    name: str = "Transkript"


class TranscribeRequest(BaseModel):
    segments: List[Segment]
    range_start: float = 0.0        # početak na sekvenci (in point / prvi klip)
    range_end: float = 0.0
    options: Options = Field(default_factory=Options)


class RebuildRequest(BaseModel):
    words: list
    range_end: float = 0.0
    options: Options = Field(default_factory=Options)


class SaveSrtRequest(BaseModel):
    srt: str
    name: str = "Transkript"


class UiLang(BaseModel):
    lang: str = Field(pattern="^(sr|en)$")


# ---------------------------------------------------------------------------
# Poslovi
# ---------------------------------------------------------------------------
JOBS: dict = {}
ENDED = ("done", "error", "cancelled")


def is_busy() -> bool:
    return any(j["status"] not in ENDED for j in list(JOBS.values()))


def active_message() -> str:
    return next((j["message"] for j in list(JOBS.values()) if j["status"] not in ENDED), "")


def _safe_name(name: str) -> str:
    s = "".join(c if c.isalnum() or c in "-_ ." else "_" for c in name).strip(" .")[:80]
    return s or "Transkript"


def _write(name: str, ext: str, text: str, enc: str) -> Path:
    base = out_dir() / f"{_safe_name(name)}_{time.strftime('%Y%m%d_%H%M%S')}"
    p, n = Path(f"{base}{ext}"), 2
    while p.exists():
        p, n = Path(f"{base}_{n}{ext}"), n + 1
    p.write_text(text, encoding=enc)
    return p


def make_captions(words: list, o: Options, range_end: float) -> list:
    """Reči ostaju u izvornom pismu; pismo i preseci se menjaju bez nove transkripcije."""
    out = [{**w, "word": transliterate(w["word"], o.script)} if w.get("lang", "sr") == "sr" else w for w in words]
    return build_captions(out, o.model_dump(), o.fps, range_end or None)


def run_job(job_id: str, req: TranscribeRequest) -> None:
    opt, j = req.options, JOBS[job_id]

    def check() -> None:
        if j["cancel"]:
            raise JobCancelled()

    def report(p: float, msg: str) -> None:
        j.update(status="working", progress=round(p, 3), message=msg)

    t0 = time.time()
    try:
        out_dir()                                       # bolje greška sad nego posle 10 minuta
        mix, total = build_mix(FFMPEG, req.segments, req.range_start, req.range_end, check,
                               lambda p: report(0.1 * p, T("job_extract", pct=int(p * 100))))
        check()
        if not ENGINE.lock.acquire(blocking=False):
            report(0.1, T("job_wait"))
            while not ENGINE.lock.acquire(timeout=0.5):
                check()
        try:
            ENGINE.vram = float(gpu_info().get("vram", 0))
            prompt = ", ".join(x for x in (CFG["words"].strip(), opt.prompt.strip()) if x)
            r = ENGINE.transcribe(mix, wanted=opt.model or CFG["model"], language=opt.language, device=device(),
                                  quality=CFG["quality"], vad=opt.vad, prompt=prompt, check=check,
                                  report=lambda p, m: report(0.1 + 0.88 * p, m))
        finally:
            ENGINE.lock.release()
        words = [{**w, "start": round(w["start"] + req.range_start, 3), "end": round(w["end"] + req.range_start, 3)}
                 for w in r["words"]]
        caps = make_captions(words, opt, req.range_end)
        result = {"captions": caps, "words": words, "language": r["language"], "languages": r["languages"],
                  "confidence": round(r["confidence"], 3), "model": r["model"], "device": ENGINE.device,
                  "audio_duration": total, "elapsed": round(time.time() - t0, 1), "range_end": req.range_end,
                  "warning": ENGINE.error, "srt_path": "", "name": opt.name}
        if caps:
            text = "\n".join(transliterate(s["text"], opt.script) if s["lang"] == "sr" else s["text"]
                             for s in r["segments"])
            result["srt_path"] = str(_write(opt.name, ".srt", to_srt(caps), "utf-8-sig"))
            _write(opt.name, ".txt", text, "utf-8")
        j.update(status="done", progress=1.0, result=result,
                 message=T("job_done", n=len(caps), s=f"{time.time() - t0:.0f}") if caps else T("job_nospeech"))
    except JobCancelled:
        j.update(status="cancelled", progress=0.0, message=T("job_cancelled"))
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        j.update(status="error", progress=0.0, message=str(e) or type(e).__name__)
    finally:
        j["ended"] = time.time()


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
app = FastAPI(title="Premijerski Transkrajber", docs_url=None, redoc_url=None, openapi_url=None)
on_show = None                                          # tray postavlja: otvori prozor


@app.middleware("http")
async def only_local(request: Request, call_next):
    """Server čita fajlove sa diska, pa ga nijedan veb sajt ne sme pozvati (CSRF / DNS rebinding)."""
    host = (request.headers.get("host") or "").rsplit(":", 1)[0]
    origin = (request.headers.get("origin") or "").lower()
    web = origin.startswith(("http://", "https://")) or request.headers.get("sec-fetch-site") in ("cross-site", "same-site")
    # panel šalje sopstveno zaglavlje; sajt ga ne može poslati bez OPTIONS dozvole, koju ovde ne dobija
    if host not in ("127.0.0.1", "localhost") or (web and "x-transkrajber" not in request.headers):
        return JSONResponse({"detail": "forbidden"}, 403)
    if request.method == "OPTIONS":
        res = JSONResponse({})
    else:
        res = await call_next(request)
    if origin:                                          # UXP panel ("null", "file://", "uxp://...")
        res.headers.update({"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "content-type, x-transkrajber",
                            "Access-Control-Allow-Methods": "GET, POST"})
    return res


@app.get("/health")
def health():
    have = ENGINE.installed()
    return {"ok": True, "app": "transkrajber", "version": VERSION, "ui_lang": CFG["ui_lang"], "setup_done": bool(have),
            "model": ENGINE.name, "loading": ENGINE.loading, "models": have, "device": device(), "gpu": gpu_info(),
            "output_dir": CFG["output_dir"], "presets": PRESETS, "busy": is_busy()}


@app.post("/transcribe")
def transcribe(req: TranscribeRequest):
    for s in req.segments:
        if not Path(s.path).is_file():
            raise HTTPException(400, T("err_no_file", path=s.path))
    if not ENGINE.installed():
        raise HTTPException(409, T("err_no_model"))
    for k in [k for k, v in list(JOBS.items()) if v.get("ended") and time.time() - v["ended"] > 900]:
        JOBS.pop(k, None)
    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {"id": job_id, "status": "queued", "progress": 0.0, "message": T("job_queued"), "cancel": False}
    threading.Thread(target=run_job, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id}


@app.get("/jobs/{job_id}")
def job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "?")
    return JOBS[job_id]


@app.post("/jobs/{job_id}/cancel")
def cancel(job_id: str):
    if job_id in JOBS:
        JOBS[job_id]["cancel"] = True
    return {"ok": True}


@app.post("/recaption")
def recaption(req: RebuildRequest):
    return {"captions": make_captions(req.words, req.options, req.range_end)}


@app.post("/save_srt")
def save_srt(req: SaveSrtRequest):
    return {"srt_path": str(_write(req.name, ".srt", req.srt, "utf-8-sig"))}


@app.post("/ui_lang")
def ui_lang(req: UiLang):
    save_config(ui_lang=req.lang)
    return {"ok": True}


@app.post("/show")
def show():
    if on_show:
        on_show()
    return {"ok": bool(on_show)}


@app.exception_handler(RuntimeError)
async def runtime_error(_: Request, e: RuntimeError):
    return JSONResponse({"detail": str(e)}, 500)


if __name__ == "__main__":                              # razvoj, bez tray-a
    import uvicorn
    print(f"Premijerski Transkrajber: http://{HOST}:{CFG['port']}  ->  {CFG['output_dir']}")
    uvicorn.run(app, host=HOST, port=int(CFG["port"]), log_level="warning")
