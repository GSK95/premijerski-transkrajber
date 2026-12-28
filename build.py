r"""
Build: Premiere plugin (.ccx) -> ikonica -> PyInstaller (Transkrajber.exe) -> Inno Setup installer.

Pokretanje:  backend\.venv\Scripts\python.exe build.py [all|exe|installer] [--no-sign]
Izlaz:       dist\PremijerskiTranskrajber_Setup_<verzija>.exe
Potpis:      ako postoji signing.json (vidi signing.example.json), potpisuju se
             Transkrajber.exe (+ nepotpisani dll/pyd) i installer.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import signing

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
PLUGIN = ROOT / "plugin"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
VERSION = json.loads((PLUGIN / "manifest.json").read_text(encoding="utf-8"))["version"]
SITE = BACKEND / ".venv" / "Lib" / "site-packages"
ISCC_CANDIDATES = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Inno Setup 6/ISCC.exe",
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
]


def step(msg: str) -> None:
    print(f"\n=== {msg} ===", flush=True)


def pack_ccx() -> Path:
    step("Pakujem Premiere plugin (.ccx)")
    DIST.mkdir(exist_ok=True)
    out = DIST / "PremijerskiTranskrajber.ccx"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in PLUGIN.rglob("*"):
            if p.is_file():
                z.write(p, p.relative_to(PLUGIN).as_posix())
    print(out)
    return out


def make_icon() -> Path:
    step("Pravim ikonicu")
    BUILD.mkdir(exist_ok=True)
    sys.path.insert(0, str(BACKEND))
    from icon import save_ico  # noqa: PLC0415
    ico = BUILD / "icon.ico"
    save_ico(ico)
    return ico


APP_NAME = "Premijerski Transkrajber"


def version_file() -> Path:
    """Windows version resource za Transkrajber.exe (SignPath proverava ProductName/ProductVersion)."""
    nums = [int(x) for x in (VERSION.split(".") + ["0", "0", "0"])[:4]]
    t = tuple(nums)
    vf = BUILD / "version_info.txt"
    vf.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{APP_NAME}'),
      StringStruct('FileDescription', '{APP_NAME} - tray server'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'Transkrajber'),
      StringStruct('LegalCopyright', 'MIT License'),
      StringStruct('OriginalFilename', 'Transkrajber.exe'),
      StringStruct('ProductName', '{APP_NAME}'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""", encoding="utf-8")
    return vf


def pyinstaller(ico: Path, ccx: Path) -> Path:
    step("PyInstaller: Transkrajber.exe")
    import imageio_ffmpeg  # noqa: PLC0415
    ffmpeg = Path(imageio_ffmpeg.get_ffmpeg_exe())
    stage = BUILD / "stage"
    shutil.rmtree(stage, ignore_errors=True)
    (stage / "ffmpeg").mkdir(parents=True)
    shutil.copy2(ffmpeg, stage / "ffmpeg" / "ffmpeg.exe")

    sep = os.pathsep
    args = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", "Transkrajber", "--icon", str(ico), "--version-file", str(version_file()),
        "--distpath", str(BUILD / "dist"), "--workpath", str(BUILD / "work"), "--specpath", str(BUILD),
        "--paths", str(BACKEND),
        "--collect-data", "faster_whisper",
        "--collect-binaries", "ctranslate2",
        "--collect-binaries", "onnxruntime",
        "--hidden-import", "pystray._win32",
        "--hidden-import", "server", "--hidden-import", "captions", "--hidden-import", "icon",
        "--hidden-import", "cuda_fetch", "--hidden-import", "engine", "--hidden-import", "fusion", "--hidden-import", "models",
        "--hidden-import", "window", "--hidden-import", "autostart", "--hidden-import", "i18n",
        "--exclude-module", "nvidia", "--exclude-module", "torch", "--exclude-module", "hf_xet", "--exclude-module", "PIL._avif",
        "--exclude-module", "matplotlib", "--exclude-module", "demucs", "--exclude-module", "imageio_ffmpeg",
        "--add-binary", f"{stage / 'ffmpeg' / 'ffmpeg.exe'}{sep}ffmpeg",
        "--add-data", f"{ccx}{sep}plugin",
        "--add-data", f"{PLUGIN / 'manifest.json'}{sep}plugin",
    ]
    # NVIDIA CUDA (nije open-source) NE ide u paket - korisnik je preuzima iz prozora programa (cuda_fetch.py)
    args.append(str(BACKEND / "tray.py"))
    subprocess.run(args, check=True, cwd=BACKEND)
    out = BUILD / "dist" / "Transkrajber"
    # PyInstaller ume da povuče CUDA DLL-ove iz pip paketa - ne smeju u paket
    for dup in ("nvidia", "imageio_ffmpeg"):
        shutil.rmtree(out / "_internal" / dup, ignore_errors=True)
    # izuzetak: mali cudnn64_9.dll koji dolazi u samom ctranslate2 wheel-u sa PyPI (NVIDIA ga potpisuje)
    leaked = [str(f.relative_to(out)) for f in out.rglob("*.dll")
              if f.name.lower().startswith(("cublas", "cudnn", "nvrtc")) and f.parent.name != "ctranslate2"]
    if leaked:
        sys.exit(f"NVIDIA DLL-ovi su upali u paket (ne smeju zbog licence): {leaked}")
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"{out}  ({size / 1e9:.2f} GB)")
    return out


def sign_app(cfg: dict | None) -> None:
    """Potpisuje Transkrajber.exe i SVE nepotpisane exe/dll/pyd u paketu.
    Smart App Control proverava svaki DLL koji program učita, ne samo exe."""
    app = BUILD / "dist" / "Transkrajber"
    if not cfg or not (app / "Transkrajber.exe").exists():
        return
    step("Potpisujem aplikaciju (exe + nepotpisani dll/pyd)")
    todo, odd = signing.unsigned_binaries(app)
    for f, s in odd.items():
        print(f"  PAŽNJA: {f.relative_to(app)} ima status {s} - ne diram ga.")
    print(f"  Za potpis: {len(todo)} fajlova (već potpisane od drugih, npr. NVIDIA/Python, preskačem).")
    if todo:
        signing.sign_files(cfg, todo)


def inno(cfg: dict | None) -> Path:
    step("Inno Setup: installer" + (" (potpisan)" if cfg else " (NIJE potpisan)"))
    iscc = next((p for p in ISCC_CANDIDATES if p.exists()), None)
    if not iscc:
        sys.exit("Inno Setup 6 nije pronađen (winget install JRSoftware.InnoSetup).")
    cmd = [str(iscc), f"/DAppVersion={VERSION}"]
    if cfg:
        cmd += ["/DSIGN", f"/Ssigntool={signing.inno_signtool_command(cfg)}"]
    p = subprocess.run(cmd + [str(ROOT / "installer" / "installer.iss")], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    secret = os.environ.get((cfg or {}).get("pfx_password_env", "SIGN_PFX_PASSWORD"))
    log = (p.stdout + p.stderr)
    if secret:
        log = log.replace(secret, "***")
    if p.returncode != 0:
        print(log[-4000:])
        sys.exit("Inno Setup nije uspeo.")
    out = DIST / f"PremijerskiTranskrajber_Setup_{VERSION}.exe"
    print(f"{out}  ({out.stat().st_size / 1e9:.2f} GB)")
    if cfg:
        signing.verify(out)
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    only = args[0] if args else "all"
    try:
        sign_cfg = None if "--no-sign" in sys.argv else signing.load_config()
    except signing.SigningError as e:
        sys.exit(str(e))
    print(f"Potpisivanje: {'DA (' + sign_cfg['mode'] + ')' if sign_cfg else 'NE (nema signing.json)'}")
    ccx = pack_ccx()
    ico = make_icon()
    try:
        if only in ("all", "exe"):
            pyinstaller(ico, ccx)
            sign_app(sign_cfg)
        if only == "installer":
            sign_app(sign_cfg)
        if only in ("all", "installer"):
            inno(sign_cfg)
    except signing.SigningError as e:
        sys.exit(f"GREŠKA pri potpisivanju: {e}")
    print("\nGotovo.")
