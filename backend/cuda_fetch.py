"""
NVIDIA CUDA biblioteke (cuBLAS, cuDNN, NVRTC) se ne nalaze u installeru (nisu open-source),
nego se iz prozora programa skidaju sa PyPI-ja - isti zvanični NVIDIA wheel paketi koje
instalira `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12`. Iz wheel-a se vade samo DLL-ovi.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

# Verzije provereno rade sa ctranslate2 4.x / faster-whisper
PACKAGES = {
    "nvidia-cublas-cu12": "12.9.2.10",
    "nvidia-cudnn-cu12": "9.29.0.40",
    "nvidia-cuda-nvrtc-cu12": "12.9.86",
}
SKIP = ("nvblas64", ".alt.dll")
MARKER = ".complete.json"
UA = {"User-Agent": "PremijerskiTranskrajber"}


def is_ready(cuda_dir: Path) -> bool:
    m = cuda_dir / MARKER
    try:
        ok = json.loads(m.read_text(encoding="utf-8")) == PACKAGES
    except (OSError, ValueError):
        return False
    return ok and (cuda_dir / "cublas64_12.dll").exists() and (cuda_dir / "cudnn64_9.dll").exists()


def _wheel_info(name: str, version: str) -> tuple[str, str, int]:
    with urllib.request.urlopen(urllib.request.Request(
            f"https://pypi.org/pypi/{name}/{version}/json", headers=UA), timeout=30) as r:
        data = json.load(r)
    for u in data["urls"]:
        if u["filename"].endswith("win_amd64.whl"):
            return u["url"], u["digests"]["sha256"], int(u["size"])
    raise RuntimeError(f"{name} {version}: nema Windows paketa na PyPI")


TOTAL = 1_330_000_000        # približno, za prikaz pre preuzimanja


class Cancelled(Exception):
    pass


def ensure(cuda_dir: Path, progress: Callable[[int, int], None] | None = None, cancel=None) -> None:
    """Skida i raspakuje DLL-ove u cuda_dir. progress(skinuto_bajtova, ukupno_bajtova)."""
    if is_ready(cuda_dir):
        return
    cuda_dir.mkdir(parents=True, exist_ok=True)
    tmp = cuda_dir / ".download"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    if shutil.disk_usage(tmp).free < 4_000_000_000:
        raise RuntimeError("Nema dovoljno mesta na disku / not enough disk space (4 GB)")
    try:
        infos = [(n, *_wheel_info(n, v)) for n, v in PACKAGES.items()]
        total = sum(i[3] for i in infos)
        done = 0
        for name, url, sha, size in infos:
            whl = tmp / f"{name}.whl"
            h = hashlib.sha256()
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r, open(whl, "wb") as f:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise Cancelled()
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
            if h.hexdigest() != sha:
                raise RuntimeError(f"{name}: pogrešan SHA-256 (oštećeno preuzimanje)")
            with zipfile.ZipFile(whl) as z:
                for m in z.namelist():
                    p = m.replace("\\", "/")
                    if p.startswith("nvidia/") and "/bin/" in p and p.lower().endswith(".dll") \
                            and not any(s in p.lower() for s in SKIP):
                        with z.open(m) as src, open(cuda_dir / Path(p).name, "wb") as dst:
                            shutil.copyfileobj(src, dst, 1 << 20)
            whl.unlink()
        (cuda_dir / MARKER).write_text(json.dumps(PACKAGES), encoding="utf-8")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
