"""
Katalog modela i preuzimanje.

Svaki model iz kataloga ima zaključanu verziju i SHA-256, pa se posle preuzimanja proverava da je
fajl ispravan. Prekinuto preuzimanje se nastavlja od istog mesta. Modeli koje je skinula verzija
1.1 (Hugging Face keš) i dalje važe - ne skidaju se ponovo.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Dict, List, Optional

HF = "https://huggingface.co"
UA = {"User-Agent": "PremijerskiTranskrajber"}
MARKER = ".complete.json"

# zajednički mali fajlovi: ime -> (veličina, git blob sha1)
_CFG_V3 = {"config.json": (2394, "75336feae814999bae6ccccdecf177639ffc6f9d"),
           "preprocessor_config.json": (340, "931c77a740890c46365c7ae0c9d350ba3cca908f"),
           "tokenizer.json": (2480617, "3a5e2ba63acdcac9a19ba56cf9bd27f185bfff61"),
           "vocabulary.json": (1068114, "0adcd01e7c237205d593b707e66dd5d7bc785d2d")}

CATALOG: Dict[str, dict] = {
    "large-v3-sr2": dict(
        repo="Sagicc/faster-whisper-large-sr-v2", rev="1e1bab6dd089811da64469f30751e5f0d50786e9",
        files={**_CFG_V3, "model.bin": (3087284237, "09b6d18f5f706090d36fa9c794d979e63057e43a6c1c6246b54acb893b3fbeaf")}),
    "large-v3-sr": dict(
        repo="Sagicc/faster-whisper-large-v3-sr", rev="348712e2a4faa1dd6ab52b357801565522ef18b5",
        files={**_CFG_V3, "model.bin": (3087284237, "fb5140432b0fccd3906df3d834b3a5e90f26beb5680525cc304af1b6a403395c")}),
    "large-v3": dict(
        repo="Systran/faster-whisper-large-v3", rev="edaa852ec7e145841d8ffdb056a99866b5f0a478",
        files={**_CFG_V3, "model.bin": (3087284237, "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1")}),
    "large-v3-turbo": dict(
        repo="mobiuslabsgmbh/faster-whisper-large-v3-turbo", rev="0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
        files={"config.json": (2263, "0351d1d6870005e865747b781b5d7c23ea0459cd"),
               "preprocessor_config.json": (340, "931c77a740890c46365c7ae0c9d350ba3cca908f"),
               "tokenizer.json": (2710337, "17456db595adc78a973f97d69d8cb50bc87c0b1c"),
               "vocabulary.json": (1068114, "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
               "model.bin": (1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da")}),
    "small": dict(
        repo="Systran/faster-whisper-small", rev="536b0662742c02347bc0e980a01041f333bce120",
        files={"config.json": (2370, "e5047537059bd8f182d9ca64c470201585015187"),
               "tokenizer.json": (2203239, "7818adb6de9fa3064d3ff81226fdd675be1f6344"),
               "vocabulary.txt": (459861, "c9074644d9d1205686f16d411564729461324b75"),
               "model.bin": (483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671")}),
}
_CUSTOM_OK = ("config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json", "vocabulary.txt", "model.bin")


class Cancelled(Exception):
    pass


def size_of(mid: str) -> int:
    m = CATALOG.get(mid)
    return sum(s for s, _ in m["files"].values()) if m else 0


def valid_id(mid: str) -> bool:
    """Ime iz kataloga, "org/ime" sa Hugging Face-a ili folder na disku."""
    mid = (mid or "").strip()
    return mid in CATALOG or bool(re.fullmatch(r"[\w.-]+/[\w.-]+", mid)) or (os.path.isabs(mid) and Path(mid, "model.bin").exists())


def _dir(root: Path, mid: str) -> Path:
    return root / mid.replace("/", "--")


def _hf_cache(root: Path, mid: str) -> Optional[Path]:
    """Model koji je skinula verzija 1.1 (models--org--ime/snapshots/<rev>)."""
    repo = CATALOG[mid]["repo"] if mid in CATALOG else mid
    base = root / ("models--" + repo.replace("/", "--")) / "snapshots"
    if not base.is_dir():
        return None
    for s in base.iterdir():
        try:
            size = (s / "model.bin").stat().st_size
        except OSError:
            continue
        want = CATALOG[mid]["files"]["model.bin"][0] if mid in CATALOG else size
        if size == want and size > 1 << 20 and (s / "config.json").exists() and (s / "tokenizer.json").exists():
            return s
    return None


def local_path(root: Path, mid: str) -> Optional[Path]:
    if os.path.isabs(mid):
        return Path(mid) if Path(mid, "model.bin").exists() else None
    d = _dir(root, mid)
    if (d / MARKER).exists() and (d / "model.bin").exists():
        return d
    return _hf_cache(root, mid)


def installed(root: Path) -> List[str]:
    """Svi preuzeti modeli, uključujući sopstvene."""
    out = [m for m in CATALOG if local_path(root, m)]
    if root.is_dir():
        for d in root.iterdir():
            if (d / MARKER).exists() and d.name not in CATALOG:
                try:
                    out.append(json.loads((d / MARKER).read_text(encoding="utf-8"))["id"])
                except (OSError, ValueError, KeyError):
                    pass
    return out


def delete(root: Path, mid: str) -> None:
    if os.path.isabs(mid):
        return                                          # tuđi folder nikad ne brišemo
    repo = CATALOG[mid]["repo"] if mid in CATALOG else mid
    for d in (_dir(root, mid), root / ("models--" + repo.replace("/", "--"))):
        if d.is_dir() and d.parent == root:
            shutil.rmtree(d)


def _open(url: str, headers: Optional[dict] = None):
    return urllib.request.urlopen(urllib.request.Request(url, headers={**UA, **(headers or {})}), timeout=60)


def _custom_spec(mid: str) -> dict:
    q = urllib.parse.quote(mid)
    try:
        with _open(f"{HF}/api/models/{q}") as r:
            rev = json.load(r)["sha"]
        with _open(f"{HF}/api/models/{q}/tree/{rev}") as r:
            tree = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Hugging Face: {mid} ({e.code})") from e
    files = {f["path"]: (int(f["size"]), (f.get("lfs") or {}).get("oid") or f["oid"])
             for f in tree if f["path"] in _CUSTOM_OK}
    if "model.bin" not in files or "config.json" not in files:
        raise RuntimeError(f"{mid}: nije CTranslate2 / faster-whisper model (nema model.bin)")
    return dict(repo=mid, rev=rev, files=files)


def _hash_ok(p: Path, size: int, digest: str, cancel: threading.Event) -> bool:
    if p.stat().st_size != size:
        return False
    if len(digest) == 64:
        h = hashlib.sha256()
    else:                                               # mali fajlovi: git blob sha1
        h = hashlib.sha1(b"blob %d\0" % size)
    with open(p, "rb") as f:
        while chunk := f.read(1 << 22):
            if cancel.is_set():
                raise Cancelled()
            h.update(chunk)
    return h.hexdigest() == digest


def download(root: Path, mid: str, progress: Callable[[int, int], None], cancel: threading.Event) -> Path:
    """Skida model u root/<id>. progress(skinuto, ukupno). Baca Cancelled ako korisnik prekine."""
    have = local_path(root, mid)
    if have:
        return have
    if os.path.isabs(mid):
        raise RuntimeError(f"{mid}: nema model.bin")
    spec = CATALOG.get(mid) or _custom_spec(mid)
    d = _dir(root, mid)
    d.mkdir(parents=True, exist_ok=True)
    total = sum(s for s, _ in spec["files"].values())
    left = total - sum(p.stat().st_size for p in d.iterdir() if p.is_file())
    if shutil.disk_usage(d).free < left + 300_000_000:
        raise RuntimeError(f"Nema dovoljno mesta na disku / not enough disk space ({left / 1e9:.1f} GB)")
    done = 0
    for name, (size, digest) in spec["files"].items():
        out, part = d / name, d / (name + ".part")
        if out.exists() and out.stat().st_size == size:
            done += size
            progress(done, total)
            continue
        url = f"{HF}/{spec['repo']}/resolve/{spec['rev']}/{urllib.parse.quote(name)}"
        for attempt in range(6):
            pos = part.stat().st_size if part.exists() else 0
            if pos > size:
                part.unlink()
                pos = 0
            try:
                if pos < size:
                    with _open(url, {"Range": f"bytes={pos}-"} if pos else None) as r:
                        if pos and r.status != 206:     # server ne podržava nastavak
                            pos = 0
                        with open(part, "ab" if pos else "wb") as f:
                            while chunk := r.read(1 << 20):
                                if cancel.is_set():
                                    raise Cancelled()
                                f.write(chunk)
                                pos += len(chunk)
                                progress(done + pos, total)
                if _hash_ok(part, size, digest, cancel):
                    break
                if part.stat().st_size >= size:         # ceo, ali pogrešan: iz početka
                    part.unlink()
                raise OSError(f"{name}: oštećeno preuzimanje / corrupt download")
            except Cancelled:
                raise
            except OSError as e:                        # mreža pukla - nastavi odakle je stalo
                if attempt == 5 or (isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404)):
                    raise RuntimeError(f"{name}: {e}") from e
                if cancel.wait(min(2 ** attempt, 15)):
                    raise Cancelled() from e
        os.replace(part, out)
        done += size
    (d / MARKER).write_text(json.dumps({"id": mid, "repo": spec["repo"], "rev": spec["rev"],
                                        "time": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")
    return d
