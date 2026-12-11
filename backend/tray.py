"""
Premijerski Transkrajber - tray aplikacija.

Bez konzole: pri pokretanju proverava sve što treba (ffmpeg, GPU/CUDA, port, Premiere plugin,
model), po potrebi skida model, učitava ga na GPU i drži HTTP server u pozadini.
Ikonica u system tray-u pokazuje stanje:
  siva = pokretanje, žuta = skidanje/učitavanje, zelena = spremno,
  plava = transkribuje, crvena = greška.
"""
from __future__ import annotations

import os
import sys
import json
import time
import ctypes
import socket
import threading
import subprocess
import urllib.request
from pathlib import Path

APP_NAME = "Premijerski Transkrajber"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "PremijerskiTranskrajber"
PLUGIN_NAME = "Premijerski Transkrajber"
UPIA = Path(os.environ.get("CommonProgramFiles", r"C:\Program Files\Common Files")) / \
    "Adobe/Adobe Desktop Common/RemoteComponents/UPI/UnifiedPluginInstallerAgent/UnifiedPluginInstallerAgent.exe"
NO_WINDOW = 0x08000000


UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PremijerskiTranskrajber"


def msgbox(text: str, title: str = APP_NAME, icon: int = 0x40) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, title, icon | 0x40000)


# ---------------------------------------------------------------------------
# Deinstalacija: Transkrajber.exe --uninstall [--silent]
# (potpisan exe umesto Inno-ovog unins000.exe, koji SignPath ne može da potpiše)
# ---------------------------------------------------------------------------
def uninstall(silent: bool) -> int:
    import shutil
    import tempfile
    import winreg
    if not silent and msgbox(f"Da li želiš da ukloniš {APP_NAME}?\n\n"
                             "Uklanjaju se program, Premiere plugin, preuzeti model i CUDA biblioteke.\n"
                             "Titlovi u Dokumentima ostaju.", icon=0x24) != 6:   # MB_YESNO|ICONQUESTION, IDYES
        return 1
    me = os.getpid()
    subprocess.run(["taskkill", "/F", "/IM", "Transkrajber.exe", "/FI", f"PID ne {me}"],
                   capture_output=True, creationflags=NO_WINDOW)
    if UPIA.exists():
        subprocess.run([str(UPIA), "/remove", PLUGIN_NAME], capture_output=True, creationflags=NO_WINDOW)
    for key, value in ((RUN_KEY, RUN_VALUE),):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, value)
        except OSError:
            pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass
    appdata = Path(os.environ.get("APPDATA", ""))
    progs = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    desktop = Path(os.environ.get("USERPROFILE", "")) / "Desktop"
    for lnk in list(progs.glob(f"{APP_NAME}*.lnk")) + [desktop / f"{APP_NAME}.lnk"]:
        try:
            lnk.unlink()
        except OSError:
            pass
    shutil.rmtree(Path(os.environ.get("LOCALAPPDATA", "")) / "PremijerskiTranskrajber", ignore_errors=True)
    app_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else None
    if app_dir and (app_dir / "Transkrajber.exe").exists():
        # exe ne može da obriše sam sebe dok radi -> cmd (Windows) briše folder kad se ugasimo
        subprocess.Popen(f'cmd /c ping 127.0.0.1 -n 3 >nul & rmdir /s /q "{app_dir}"',
                         cwd=tempfile.gettempdir(), creationflags=0x00000008 | 0x00000200)  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    if not silent:
        msgbox(f"{APP_NAME} je uklonjen.")
    return 0


if "--uninstall" in sys.argv:
    sys.exit(uninstall("--silent" in sys.argv))


# ---------------------------------------------------------------------------
# Jedan primerak
# ---------------------------------------------------------------------------
_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\PremijerskiTranskrajberTray")
if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
    msgbox("Transkrajber već radi - pogledaj ikonicu pored sata (system tray).")
    sys.exit(0)

try:
    import server  # podešava putanje, CUDA DLL-ove, log
except Exception as e:  # noqa: BLE001
    msgbox(f"Transkrajber ne može da se pokrene:\n\n{e}", icon=0x10)
    sys.exit(1)

import logging  # noqa: E402
import uvicorn  # noqa: E402
import pystray  # noqa: E402
from icon import make_icon  # noqa: E402

logging.basicConfig(filename=str(server.LOG_DIR / "tray.log"), level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
log = logging.getLogger("tray")
for _noisy in ("httpx", "httpcore", "huggingface_hub", "urllib3"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

COLORS = {"start": (140, 140, 140), "work": (240, 190, 40), "ok": (60, 200, 100),
          "busy": (60, 140, 255), "err": (235, 70, 70)}


class State:
    phase = "start"
    status = "Pokrećem…"
    gpu = "GPU: proveravam…"
    plugin = "Premiere plugin: proveravam…"
    srv: uvicorn.Server | None = None
    icon: pystray.Icon | None = None
    checking = False


S = State()


def set_state(phase: str | None = None, status: str | None = None, notify: str | None = None) -> None:
    if phase:
        S.phase = phase
    if status:
        S.status = status
        log.info(status)
    ic = S.icon
    if ic is not None:
        try:
            ic.icon = make_icon(COLORS[S.phase])
            ic.title = f"{APP_NAME}\n{S.status}"[:127]
            ic.update_menu()
            if notify:
                ic.notify(notify, APP_NAME)
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# Provere
# ---------------------------------------------------------------------------
def check_ffmpeg() -> None:
    p = subprocess.run([server.FFMPEG, "-hide_banner", "-version"], capture_output=True,
                       creationflags=NO_WINDOW, timeout=20)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg ne radi")


def check_gpu() -> bool:
    info = server.gpu_info()
    if info.get("cuda"):
        S.gpu = "GPU: " + (info.get("name", "NVIDIA CUDA").split(",")[0])
        return True
    S.gpu = "GPU: nema CUDA - radiće na CPU (sporo)"
    server.CFG["device"], server.CFG["compute_type"] = "cpu", "int8"
    return False


def port_state(port: int) -> str:
    """'free' | 'ours' | 'taken'"""
    with socket.socket() as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", port)) != 0:
            return "free"
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            return "ours" if "model_status" in json.load(r) else "taken"
    except Exception:  # noqa: BLE001
        return "taken"


def bundled_ccx() -> Path | None:
    for p in (server.RES_DIR / "plugin" / "PremijerskiTranskrajber.ccx",
              server.APP_DIR.parent / "dist" / "PremijerskiTranskrajber.ccx"):
        if p.exists():
            return p
    return None


def bundled_plugin_version() -> str:
    for p in (server.RES_DIR / "plugin" / "manifest.json", server.APP_DIR.parent / "plugin" / "manifest.json"):
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8")).get("version", "")
    return ""


def upia(*args: str) -> str:
    p = subprocess.run([str(UPIA), *args], capture_output=True, text=True, creationflags=NO_WINDOW,
                       timeout=180, encoding="utf-8", errors="replace")
    return (p.stdout or "") + (p.stderr or "")


def check_plugin(force: bool = False) -> None:
    if not UPIA.exists():
        S.plugin = "Premiere plugin: Adobe Creative Cloud nije pronađen"
        return
    out = upia("/list", "all")
    installed = [ln for ln in out.splitlines() if PLUGIN_NAME in ln]
    want = bundled_plugin_version()
    up_to_date = installed and all(want and want in ln for ln in installed)
    if up_to_date and not force:
        S.plugin = f"Premiere plugin: instaliran ({want})"
        return
    ccx = bundled_ccx()
    if not ccx:
        S.plugin = "Premiere plugin: .ccx nije pronađen"
        return
    set_state(status="Instaliram Premiere plugin…")
    res = upia("/install", str(ccx))
    if "Successful" in res:
        S.plugin = f"Premiere plugin: instaliran ({want}) - restartuj Premiere"
        set_state(notify="Premiere plugin je instaliran. Restartuj Premiere i otvori Window → UXP Plugins → Transkrajber (SR).")
    else:
        S.plugin = "Premiere plugin: instalacija nije uspela (vidi log)"
        log.warning("UPIA: %s", res)


def dir_size(p: Path) -> int:
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def ensure_model() -> None:
    name = server.CFG["model"]
    if not server.model_is_downloaded(name):
        expected = 1.6e9 if "turbo" in name else 3.1e9
        base = dir_size(server.MODELS_DIR)
        set_state("work", f"Preuzimam model {name} (samo prvi put)…",
                  notify=f"Preuzimam model {name} (~{expected / 1e9:.1f} GB). Ovo se radi samo jednom.")
        done = threading.Event()

        def progress():
            while not done.wait(2):
                pct = min(99, int((dir_size(server.MODELS_DIR) - base) / expected * 100))
                set_state(status=f"Preuzimam model {name}… {max(pct, 0)}%")
        threading.Thread(target=progress, daemon=True).start()
        try:
            server.get_model(name)
        finally:
            done.set()
    else:
        set_state("work", f"Učitavam {name} na GPU…")
        server.get_model(name)


def ensure_cuda() -> None:
    """CUDA biblioteke nisu u installeru (NVIDIA licenca) - prvi put ih skini sa PyPI-ja."""
    import cuda_fetch
    if server.nvidia_pip_present() or (server.RES_DIR / "cuda" / "cublas64_12.dll").exists():
        return
    if cuda_fetch.is_ready(server.CUDA_DIR):
        server.add_cuda_dir()
        return
    set_state("work", "Preuzimam NVIDIA CUDA biblioteke (samo prvi put)…",
              notify="Preuzimam NVIDIA CUDA biblioteke (~1.3 GB). Ovo se radi samo jednom.")
    last = [0.0]

    def prog(done: int, total: int) -> None:
        if time.time() - last[0] > 1.5:
            last[0] = time.time()
            set_state(status=f"Preuzimam CUDA biblioteke… {int(done / max(total, 1) * 100)}% "
                             f"({done / 1e9:.2f} / {total / 1e9:.2f} GB)")
    try:
        cuda_fetch.ensure(server.CUDA_DIR, prog)
        server.add_cuda_dir()
    except Exception as e:  # noqa: BLE001
        log.exception("CUDA preuzimanje")
        S.gpu = f"GPU: CUDA nije preuzeta ({e}) - radim na CPU (sporo). „Ponovo proveri sve“ pokušava opet."
        server.CFG["device"], server.CFG["compute_type"] = "cpu", "int8"


def start_http() -> None:
    port = int(server.CFG["port"])
    st = port_state(port)
    if st == "ours":
        raise RuntimeError(f"Na portu {port} već radi drugi Transkrajber server (zatvori ga).")
    if st == "taken":
        raise RuntimeError(f"Port {port} zauzima drugi program.")
    cfg = uvicorn.Config(server.app, host=server.CFG["host"], port=port, log_level="warning", log_config=None)
    S.srv = uvicorn.Server(cfg)
    threading.Thread(target=S.srv.run, daemon=True, name="http").start()
    for _ in range(50):
        if port_state(port) == "ours":
            return
        time.sleep(0.1)
    raise RuntimeError("HTTP server se nije podigao.")


def run_checks() -> None:
    if S.checking:
        return
    S.checking = True
    try:
        set_state("start", "Proveravam ffmpeg…")
        check_ffmpeg()
        set_state(status="Proveravam GPU…")
        if check_gpu():
            ensure_cuda()
        if S.srv is None:
            set_state(status="Pokrećem server…")
            start_http()
        set_state(status="Proveravam Premiere plugin…")
        try:
            check_plugin()
        except Exception as e:  # noqa: BLE001
            S.plugin = f"Premiere plugin: greška ({e})"
        ensure_model()
        set_state("ok", f"Spremno · {server._model_status}")
    except Exception as e:  # noqa: BLE001
        log.exception("Provera nije uspela")
        set_state("err", f"Greška: {e}", notify=f"Greška: {e}")
    finally:
        S.checking = False


def watcher() -> None:
    """Prati poslove i menja boju ikonice dok transkribuje."""
    while True:
        time.sleep(1)
        if S.phase in ("ok", "busy"):
            busy = server.is_busy()
            if busy:
                job = next((j for j in server.JOBS.values() if j.get("status") not in ("done", "error")), {})
                set_state("busy", f"Radim: {job.get('message', '…')}")
            elif S.phase == "busy":
                set_state("ok", f"Spremno · {server._model_status}")


# ---------------------------------------------------------------------------
# Autostart (HKCU, bez admin prava)
# ---------------------------------------------------------------------------
def autostart_cmd() -> str:
    if server.FROZEN:
        return f'"{sys.executable}"'
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pyw}" "{Path(__file__).resolve()}"'


def autostart_enabled(_=None) -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return True
    except OSError:
        return False


def toggle_autostart(icon=None, item=None) -> None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if autostart_enabled():
            winreg.DeleteValue(k, RUN_VALUE)
        else:
            winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, autostart_cmd())
    set_state()


# ---------------------------------------------------------------------------
# Meni
# ---------------------------------------------------------------------------
def set_model(name: str):
    def _do(icon=None, item=None):
        if server.CFG["model"] == name:
            return
        server.save_config(model=name)
        threading.Thread(target=run_checks, daemon=True).start()
    return _do


def open_path(p) -> None:
    os.startfile(str(p))  # noqa: S606


def quit_app(icon, item) -> None:
    set_state(status="Gasim…")
    if S.srv is not None:
        S.srv.should_exit = True
    icon.stop()


def build_menu() -> pystray.Menu:
    M = pystray.MenuItem
    return pystray.Menu(
        M(lambda _: S.status[:90], None, enabled=False),
        M(lambda _: S.gpu, None, enabled=False),
        M(lambda _: S.plugin, None, enabled=False),
        pystray.Menu.SEPARATOR,
        M("Model", pystray.Menu(
            M("large-v3 (najtačniji)", set_model("large-v3"),
              checked=lambda _: server.CFG["model"] == "large-v3", radio=True),
            M("large-v3-turbo (najbrži)", set_model("large-v3-turbo"),
              checked=lambda _: server.CFG["model"] == "large-v3-turbo", radio=True),
        )),
        M("Otvori folder sa titlovima", lambda i, it: open_path(server.OUT_DIR)),
        M("Otvori log", lambda i, it: open_path(server.LOG_DIR)),
        M("Ponovo proveri sve", lambda i, it: threading.Thread(target=run_checks, daemon=True).start()),
        M("Reinstaliraj Premiere plugin",
          lambda i, it: threading.Thread(target=lambda: (check_plugin(force=True), set_state()), daemon=True).start()),
        M("Pokreni sa Windowsom", toggle_autostart, checked=autostart_enabled),
        pystray.Menu.SEPARATOR,
        M("Izlaz", quit_app),
    )


def main() -> None:
    S.icon = pystray.Icon("PremijerskiTranskrajber", make_icon(COLORS["start"]), APP_NAME, build_menu())

    def setup(icon):
        icon.visible = True
        threading.Thread(target=run_checks, daemon=True).start()
        threading.Thread(target=watcher, daemon=True).start()

    S.icon.run(setup=setup)


if __name__ == "__main__":
    main()
