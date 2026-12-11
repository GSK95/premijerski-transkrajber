r"""
Potpisivanje koda (Authenticode) za build.

Podešava se fajlom signing.json u korenu projekta (ne ide u git; vidi signing.example.json)
ili putanjom u env promenljivoj TRANSKRAJBER_SIGNING_CONFIG. Ako konfiguracije nema,
build radi kao i do sada, bez potpisa.

Podržani načini ("mode"):
  store  - sertifikat u Windows store-u po thumbprint-u (Certum SimplySign, USB token, ...)
  pfx    - .pfx fajl; lozinka se čita iz env promenljive (nikad iz fajla)
  azure  - Azure Artifact Signing (Trusted Signing) preko dlib-a
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "build" / "tools"
NUGET_BUILDTOOLS = "https://www.nuget.org/api/v2/package/Microsoft.Windows.SDK.BuildTools"

DEFAULT_TIMESTAMP = {
    "store": "http://time.certum.pl",
    "pfx": "http://timestamp.digicert.com",
    "azure": "http://timestamp.acs.microsoft.com",
}


class SigningError(RuntimeError):
    pass


def load_config() -> dict | None:
    path = os.environ.get("TRANSKRAJBER_SIGNING_CONFIG") or str(ROOT / "signing.json")
    p = Path(path)
    if not p.exists():
        return None
    cfg = json.loads(p.read_text(encoding="utf-8-sig"))
    if not cfg.get("enabled", True):
        return None
    mode = cfg.get("mode")
    if mode not in DEFAULT_TIMESTAMP:
        raise SigningError(f"signing.json: nepoznat mode '{mode}' (store | pfx | azure)")
    base = p.parent
    for key in ("pfx", "azure_dlib", "azure_metadata"):
        if cfg.get(key):
            cfg[key] = str((base / cfg[key]).resolve()) if not Path(cfg[key]).is_absolute() else cfg[key]
    cfg.setdefault("timestamp_url", DEFAULT_TIMESTAMP[mode])
    cfg.setdefault("description", "Premijerski Transkrajber")
    return cfg


def find_signtool() -> Path:
    """Windows SDK -> ranije skinut -> NuGet (bez admin prava)."""
    env = os.environ.get("SIGNTOOL")
    if env and Path(env).exists():
        return Path(env)
    kits = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Windows Kits" / "10" / "bin"
    found = sorted(kits.glob("10.*/x64/signtool.exe"), key=lambda p: [int(x) for x in p.parts[-3].split(".")])
    if found:
        return found[-1]
    cached = sorted(TOOLS.glob("buildtools/bin/*/x64/signtool.exe"))
    if cached:
        return cached[-1]
    print("signtool nije pronađen - skidam Microsoft.Windows.SDK.BuildTools sa NuGet-a…", flush=True)
    TOOLS.mkdir(parents=True, exist_ok=True)
    pkg = TOOLS / "buildtools.zip"
    urllib.request.urlretrieve(NUGET_BUILDTOOLS, pkg)
    dest = TOOLS / "buildtools"
    shutil.rmtree(dest, ignore_errors=True)
    with zipfile.ZipFile(pkg) as z:
        z.extractall(dest)
    pkg.unlink()
    cached = sorted(dest.glob("bin/*/x64/signtool.exe"))
    if not cached:
        raise SigningError("signtool nije pronađen ni u NuGet paketu.")
    return cached[-1]


def _secret_args(cfg: dict) -> list[str]:
    mode = cfg["mode"]
    if mode == "store":
        if not cfg.get("thumbprint"):
            raise SigningError("signing.json: za mode 'store' treba 'thumbprint'.")
        args = ["/sha1", cfg["thumbprint"].replace(" ", "")]
        if cfg.get("machine_store"):
            args.append("/sm")
        return args
    if mode == "pfx":
        env = cfg.get("pfx_password_env", "SIGN_PFX_PASSWORD")
        pw = os.environ.get(env)
        if not cfg.get("pfx") or not Path(cfg["pfx"]).exists():
            raise SigningError(f"PFX ne postoji: {cfg.get('pfx')}")
        if pw is None:
            raise SigningError(f"Postavi lozinku za PFX u env promenljivoj {env}.")
        return ["/f", cfg["pfx"], "/p", pw]
    # azure
    for k in ("azure_dlib", "azure_metadata"):
        if not cfg.get(k) or not Path(cfg[k]).exists():
            raise SigningError(f"signing.json: '{k}' ne postoji: {cfg.get(k)}")
    return ["/dlib", cfg["azure_dlib"], "/dmdf", cfg["azure_metadata"]]


def signtool_args(cfg: dict) -> list[str]:
    """Argumenti posle 'signtool' (bez putanje fajla)."""
    return ["sign", "/fd", "sha256", "/tr", cfg["timestamp_url"], "/td", "sha256",
            "/d", cfg["description"], *_secret_args(cfg)]


PE_EXT = (".exe", ".dll", ".pyd")


def signature_status(files: list[Path]) -> dict[Path, str]:
    """Authenticode status svakog fajla (Valid, NotSigned, HashMismatch, ...) jednim PowerShell pozivom."""
    if not files:
        return {}
    lst = ROOT / "build" / "_sigcheck.txt"
    lst.parent.mkdir(parents=True, exist_ok=True)
    lst.write_text("\n".join(str(f) for f in files), encoding="utf-8")
    ps = ("$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
          f"Get-Content -LiteralPath '{lst}' -Encoding UTF8 | ForEach-Object {{ "
          "$s=Get-AuthenticodeSignature -LiteralPath $_; \"$($s.Status)`t$_\" }")
    p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8")
    lst.unlink(missing_ok=True)
    out = {}
    for line in p.stdout.splitlines():
        if "\t" in line:
            st, path = line.split("\t", 1)
            out[Path(path.strip())] = st.strip()
    return out


def unsigned_binaries(root: Path) -> tuple[list[Path], dict[Path, str]]:
    """Svi exe/dll/pyd ispod root-a bez potpisa. Tuđe potpise (NVIDIA, Python, Microsoft) ne diramo.
    Vraća (za potpis, ostali problematični statusi)."""
    files = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in PE_EXT]
    st = signature_status(files)
    todo = [f for f in files if st.get(f) == "NotSigned"]
    odd = {f: s for f, s in st.items() if s not in ("Valid", "NotSigned")}
    return todo, odd


def sign_files(cfg: dict, files: list[Path], batch: int = 25) -> None:
    """Potpisuje fajlove u grupama (jedan signtool poziv po grupi), pa proverava sve."""
    tool = find_signtool()
    secret = os.environ.get(cfg.get("pfx_password_env", "SIGN_PFX_PASSWORD"))
    files = list(files)
    for i in range(0, len(files), batch):
        group = files[i:i + batch]
        names = group[0].name if len(group) == 1 else f"{len(group)} fajlova ({i + 1}–{i + len(group)} od {len(files)})"
        print(f"Potpisujem {names}…", flush=True)
        for attempt in range(3):  # timestamp serveri ponekad padnu
            p = subprocess.run([str(tool), *signtool_args(cfg), *map(str, group)], capture_output=True, text=True)
            if p.returncode == 0:
                break
            # posle delimičnog uspeha ponovo potpisuj samo one koji su ostali nepotpisani
            st = signature_status(group)
            group = [f for f in group if st.get(f) == "NotSigned"] or group
        else:
            msg = p.stdout + p.stderr
            if secret:
                msg = msg.replace(secret, "***")
            raise SigningError(f"Potpisivanje nije uspelo ({', '.join(f.name for f in group[:5])}…):\n{msg}")
    bad = {f: s for f, s in signature_status(files).items() if s == "NotSigned"}
    if bad:
        raise SigningError("Ostali nepotpisani: " + ", ".join(f.name for f in bad))
    if len(files) == 1:
        verify(files[0], tool)
    else:
        print(f"  OK: potpisano {len(files)} fajlova.", flush=True)


def verify(f: Path, tool: Path | None = None) -> bool:
    tool = tool or find_signtool()
    p = subprocess.run([str(tool), "verify", "/pa", str(f)], capture_output=True, text=True)
    if p.returncode == 0:
        print(f"  OK: {f.name} je potpisan i Windows mu veruje.")
        return True
    print(f"  UPOZORENJE: {f.name} je potpisan, ali 'signtool verify' kaže:\n  "
          + (p.stdout + p.stderr).strip().replace("\n", "\n  "))
    return False


def inno_signtool_command(cfg: dict) -> str:
    """Komanda za ISCC /S (Inno potpisuje setup i uninstaller; $f = fajl, $q = navodnik)."""
    def q(s: str) -> str:
        return f"$q{s}$q" if (" " in s or not s) else s
    parts = [q(str(find_signtool()))] + [q(a) for a in signtool_args(cfg)] + ["$f"]
    return " ".join(parts)
