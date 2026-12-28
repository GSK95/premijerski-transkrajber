"""
Premijerski Transkrajber - tray aplikacija.

Drži lokalni server za Premiere panel i prozor sa podešavanjima. Ništa se ne preuzima samo od
sebe: pri prvom pokretanju otvara se prozor u kom korisnik bira modele.
Boja ikonice: siva = pokretanje, žuta = preuzimanje ili čeka podešavanje, zelena = spremno,
plava = transkribuje, crvena = greška.

  Transkrajber.exe              otvara prozor (ili prozor programa koji već radi)
  Transkrajber.exe --tray       tiho pokretanje sa Windowsom
  Transkrajber.exe --lang=en    jezik programa (šalje ga installer)
  Transkrajber.exe --uninstall  deinstalacija [--silent]
"""
from __future__ import annotations

import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import i18n
from autostart import RUN_KEY, RUN_VALUE, autostart_value, set_autostart
from i18n import T

APP_NAME = "Premijerski Transkrajber"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PremijerskiTranskrajber"
PLUGIN_NAME = "Premijerski Transkrajber"
UPIA = Path(os.environ.get("CommonProgramFiles", r"C:\Program Files\Common Files")) / \
    "Adobe/Adobe Desktop Common/RemoteComponents/UPI/UnifiedPluginInstallerAgent/UnifiedPluginInstallerAgent.exe"
NO_WINDOW = 0x08000000

try:                                                    # jezik poruka pre nego što se server učita
    _home = Path(os.environ.get("TRANSKRAJBER_HOME") or Path(os.environ["LOCALAPPDATA"]) / "PremijerskiTranskrajber")
    i18n.set_lang(json.loads((_home / "config.json").read_text(encoding="utf-8")).get("ui_lang") or i18n.system_lang())
except (OSError, ValueError, KeyError):
    i18n.set_lang(i18n.system_lang())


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
    if not silent and msgbox(T("un_ask", app=APP_NAME), icon=0x24) != 6:   # MB_YESNO|ICONQUESTION, IDYES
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
        # (samo naše fajlove; folder nestaje jedino ako je ostao prazan - korisnik je mogao da izabere svoj)
        subprocess.Popen(f'cmd /c ping 127.0.0.1 -n 3 >nul & rmdir /s /q "{app_dir}\\_internal" & '
                         f'del /q "{app_dir}\\Transkrajber.exe" & rmdir "{app_dir}"',
                         cwd=tempfile.gettempdir(), creationflags=0x00000008 | 0x00000200)  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    if not silent:
        msgbox(T("un_done", app=APP_NAME))
    return 0


if "--uninstall" in sys.argv:
    sys.exit(uninstall("--silent" in sys.argv))


# ---------------------------------------------------------------------------
# Jedan primerak: drugo pokretanje samo otvara prozor prvog
# ---------------------------------------------------------------------------
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateEventW.restype = _k32.CreateMutexW.restype = ctypes.c_void_p
_show_event = ctypes.c_void_p(_k32.CreateEventW(None, False, False, "Local\\PremijerskiTranskrajberShow"))
_mutex = ctypes.c_void_p(_k32.CreateMutexW(None, False, "Local\\PremijerskiTranskrajberTray"))
if ctypes.get_last_error() == 183:                      # ERROR_ALREADY_EXISTS
    if "--tray" not in sys.argv:
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        _k32.SetEvent(_show_event)
    sys.exit(0)

try:
    import server  # podešava putanje, CUDA DLL-ove, log
except Exception as e:  # noqa: BLE001
    msgbox(T("cannot_start", e=e), icon=0x10)
    sys.exit(1)

_lang = next((a[7:] for a in sys.argv if a.startswith("--lang=")), "")
if _lang in ("sr", "en"):                               # jezik izabran u installeru
    server.save_config(ui_lang=_lang)

import logging  # noqa: E402
import pystray  # noqa: E402
import uvicorn  # noqa: E402

import cuda_fetch  # noqa: E402
import models  # noqa: E402
from icon import make_icon  # noqa: E402

logging.basicConfig(filename=str(server.LOG_DIR / "tray.log"), level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
log = logging.getLogger("tray")
for _noisy in ("httpx", "httpcore", "huggingface_hub", "urllib3", "faster_whisper", "PIL"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

COLORS = {"start": (140, 140, 140), "work": (240, 190, 40), "ok": (60, 200, 100),
          "busy": (60, 140, 255), "err": (235, 70, 70)}


# ---------------------------------------------------------------------------
# Aplikacija: stanje i pozadinski poslovi. Prozor samo čita stanje (tkinter nije thread-safe).
# ---------------------------------------------------------------------------
class App:
    def __init__(self) -> None:
        self.error = ""
        self.starting = True
        self.plugin = lambda: T("pl_checking")          # tekst se pravi pri prikazu, zbog promene jezika
        self.plugin_busy = False
        self.want_show = threading.Event()
        self.want_quit = threading.Event()
        self.cancel = threading.Event()
        self.dl: dict = {"active": False, "result": ""}
        self.srv: uvicorn.Server | None = None
        self._last = ()
        self.icon = pystray.Icon("PremijerskiTranskrajber", make_icon(COLORS["start"]), APP_NAME, self._menu())
        server.on_show = self.want_show.set

    # -- stanje ------------------------------------------------------------
    @staticmethod
    def missing_sr() -> str:
        """Srpski model koji ovom računaru nedostaje (posle nadogradnje ili nove grafičke), ili ""."""
        if "sr" not in (server.CFG["ui_lang"], i18n.system_lang()) or server.CFG["model"] != "auto" or not server.gpu_info():
            return ""
        have = server.ENGINE.installed()
        return next((m for m in ("large-v3-sr2", "large-v3-sr") if m in server.suggested_models() and m not in have), "")

    def state(self) -> tuple:
        """(boja, tekst)"""
        if self.dl["active"]:
            return "work", self.dl["short"]
        if self.error:
            return "err", T("err_prefix", e=self.error)
        if self.starting:
            return "start", T("st_checking")
        if server.is_busy():
            return "busy", T("st_busy", msg=server.active_message())
        if not server.ENGINE.installed():
            return "work", T("st_setup")
        e = server.ENGINE
        if e.name:
            return "ok", T("st_ready_on", model=e.name, device="GPU" if e.device == "cuda" else "CPU")
        miss = self.missing_sr()
        if miss:
            return "ok", T("st_no_sr2" if miss == "large-v3-sr" else "st_no_sr")
        return "ok", T("st_idle")

    def gpu_text(self) -> str:
        if server.CFG["device"] == "cpu":
            return T("gpu_cpu_forced")
        g = server.gpu_info()
        if not g:
            return T("gpu_none")
        name = g["name"] + (f" · {g['vram']:.0f} GB" if g.get("vram") else "")
        if not server.cuda_ready():
            return T("gpu_cuda_missing", name=name)
        pro = g.get("vram", 0) >= server.BIG_VRAM and set(server.VOTERS) <= set(server.ENGINE.installed())
        return T("gpu_pro", name=name) if pro and server.CFG["quality"] == "max" else name

    def refresh_icon(self) -> None:
        phase, text = self.state()
        if (phase, text, i18n.LANG) == self._last:
            return
        if phase != (self._last[0] if self._last else None):
            log.info("%s: %s", phase, text)
            self.icon.icon = make_icon(COLORS[phase])
        self._last = (phase, text, i18n.LANG)
        self.icon.title = f"{APP_NAME}\n{text}"[:127]
        self.icon.update_menu()

    def _menu(self) -> pystray.Menu:
        M = pystray.MenuItem
        return pystray.Menu(
            M(lambda _: self.state()[1][:80], None, enabled=False),
            pystray.Menu.SEPARATOR,
            M(lambda _: T("m_open"), lambda i, it: self.want_show.set(), default=True),
            M(lambda _: T("m_folder"), lambda i, it: self.open_folder()),
            M(lambda _: T("m_autostart"), lambda i, it: set_autostart(not autostart_value()),
              checked=lambda _: bool(autostart_value())),
            pystray.Menu.SEPARATOR,
            M(lambda _: T("m_quit"), lambda i, it: self.want_quit.set()),
        )

    @staticmethod
    def open_folder() -> None:
        try:
            os.startfile(str(server.out_dir()))  # noqa: S606
        except (OSError, RuntimeError) as e:
            log.warning("folder: %s", e)

    # -- pokretanje --------------------------------------------------------
    def startup(self) -> None:
        self.error, self.starting = "", True
        try:
            p = subprocess.run([server.FFMPEG, "-hide_banner", "-version"], capture_output=True, creationflags=NO_WINDOW,
                               timeout=30, stdin=subprocess.DEVNULL)
            if p.returncode != 0:
                raise RuntimeError(T("err_ffmpeg_dead"))
            server.gpu_info(fresh=True)
            if self.srv is None:
                self.start_http()
            run = autostart_value()
            if server.FROZEN and sys.executable.lower() in run.lower() and "--tray" not in run:
                set_autostart(True)                     # 1.1 je upisivao komandu bez --tray
        except Exception as e:  # noqa: BLE001
            log.exception("pokretanje")
            self.error = str(e)
        self.starting = False
        self.check_plugin()

    @staticmethod
    def port_state(port: int) -> str:
        """'free' | 'ours' | 'taken'"""
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex((server.HOST, port)) != 0:
                return "free"
        try:
            with urllib.request.urlopen(f"http://{server.HOST}:{port}/health", timeout=8) as r:
                return "ours" if "output_dir" in json.load(r) else "taken"
        except Exception:  # noqa: BLE001
            return "taken"

    def start_http(self) -> None:
        port = int(server.CFG["port"])
        st = self.port_state(port)
        if st != "free":
            raise RuntimeError(T("err_port_ours" if st == "ours" else "err_port_taken", port=port))
        srv = uvicorn.Server(uvicorn.Config(server.app, host=server.HOST, port=port, log_level="warning", log_config=None))
        t = threading.Thread(target=srv.run, daemon=True, name="http")
        t.start()
        for _ in range(100):
            if srv.started:
                self.srv = srv
                return
            if not t.is_alive():
                break
            time.sleep(0.1)
        raise RuntimeError(T("err_http"))

    # -- Premiere panel ----------------------------------------------------
    def check_plugin(self, force: bool = False) -> None:
        if self.plugin_busy:
            return
        self.plugin_busy = True
        try:
            self._check_plugin(force)
        except Exception as e:  # noqa: BLE001
            log.exception("plugin")
            self.plugin = lambda e=e: T("err_prefix", e=e)
        finally:
            self.plugin_busy = False

    def _check_plugin(self, force: bool) -> None:
        def upia(*args: str) -> str:
            p = subprocess.run([str(UPIA), *args], capture_output=True, text=True, creationflags=NO_WINDOW, timeout=180,
                               encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
            return (p.stdout or "") + (p.stderr or "")

        if not UPIA.exists():
            self.plugin = lambda: T("pl_none")
            return
        self.plugin = lambda: T("pl_checking")
        want = server.VERSION
        installed = [ln for ln in upia("/list", "all").splitlines() if PLUGIN_NAME in ln]
        if installed and not force and all(want and want in ln for ln in installed):
            self.plugin = lambda: T("pl_ok", v=want)
            return
        ccx = next((p for p in (server.RES_DIR / "plugin" / "PremijerskiTranskrajber.ccx",
                                server.APP_DIR.parent / "dist" / "PremijerskiTranskrajber.ccx") if p.exists()), None)
        if not ccx:
            self.plugin = lambda: T("pl_no_ccx")
            return
        self.plugin = lambda: T("pl_installing")
        out = upia("/install", str(ccx))
        if "Successful" in out:
            self.plugin = lambda: T("pl_ok_restart", v=want)
            self.notify(T("pl_notify"))
        else:
            self.plugin = lambda: T("pl_failed")
            log.warning("UPIA: %s", out)

    def notify(self, text: str) -> None:
        try:
            self.icon.notify(text, APP_NAME)
        except Exception:  # noqa: BLE001
            log.exception("notify")

    # -- preuzimanje -------------------------------------------------------
    def download(self, ids: list, cuda: bool) -> None:
        if self.dl["active"]:
            return
        self.cancel.clear()
        self.dl = {"active": True, "result": "", "what": "", "done": 0, "total": 0, "speed": 0.0,
                   "short": T("st_checking"), "ok": False}
        threading.Thread(target=self._download, args=(list(ids), cuda), daemon=True).start()

    def _download(self, ids: list, cuda: bool) -> None:
        marks: list = []

        def prog(what: str, key: str):
            marks.clear()

            def f(done: int, total: int) -> None:
                now = time.time()
                if marks and now - marks[-1][0] < 0.25 and done < total:
                    return
                marks.append((now, done))
                while len(marks) > 2 and now - marks[0][0] > 6:
                    marks.pop(0)
                dt = marks[-1][0] - marks[0][0]
                self.dl.update(what=what, done=done, total=total, speed=(marks[-1][1] - marks[0][1]) / dt if dt > 0.5 else 0.0,
                               short=T(key, model=what, pct=int(100 * done / max(total, 1))))
            return f
        ok, msg = False, ""
        try:
            if cuda and not server.cuda_ready():
                cuda_fetch.ensure(server.CUDA_DIR, prog("NVIDIA CUDA", "st_dl_cuda"), self.cancel)
                server.add_cuda_dir()
                server.ENGINE.reset()                   # sledeće učitavanje ide na grafičku
            for m in ids:
                models.download(server.MODELS_DIR, m, prog(m, "st_dl_model"), self.cancel)
            ok, msg = True, T("dl_ok")
            server.save_config(setup_done=True)
            self.notify(msg)
        except (models.Cancelled, cuda_fetch.Cancelled):
            msg = T("dl_cancelled")
        except Exception as e:  # noqa: BLE001
            log.exception("preuzimanje")
            msg = T("dl_failed", e=e)
        self.dl = {"active": False, "result": msg, "ok": ok}

    # -- petlja ------------------------------------------------------------
    def watch(self) -> None:
        while not self.want_quit.is_set():
            if _k32.WaitForSingleObject(_show_event, 700) == 0:
                self.want_show.set()
            try:
                self.refresh_icon()
                if not server.is_busy():
                    server.ENGINE.unload_if_idle(float(server.CFG["unload_min"]))
            except Exception:  # noqa: BLE001
                log.exception("watch")

    def quit(self) -> None:
        log.info("quit: korisnik je izabrao Izlaz")
        self.cancel.set()
        if self.srv is not None:
            self.srv.should_exit = True
        self.icon.stop()


def main() -> None:
    from window import Window
    app = App()
    app.icon.run_detached()
    threading.Thread(target=app.startup, daemon=True).start()
    threading.Thread(target=app.watch, daemon=True).start()
    need_setup = not server.ENGINE.installed()
    miss = app.missing_sr()
    if miss and server.CFG["offered"] != miss:
        need_setup = True
        server.save_config(offered=miss)
    if need_setup or "--tray" not in sys.argv:
        app.want_show.set()
    Window(app).run()                                   # glavni thread; vraća se kad korisnik izabere Izlaz
    app.quit()
    time.sleep(0.3)
    os._exit(0)                                         # ne čekaj niti u ctranslate2/ffmpeg


if __name__ == "__main__":
    main()
