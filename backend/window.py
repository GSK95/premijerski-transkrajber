"""Prozor iz tray-a: modeli (prvo podešavanje), podešavanja i stanje. tkinter, bez dodatnih zavisnosti."""
from __future__ import annotations

import ctypes
import io
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import autostart
import cuda_fetch
import i18n
import models
import server
from i18n import T
from icon import make_icon

BG, CARD, FIELD, LINE = "#1d1f24", "#272a31", "#17191d", "#3a3e48"
TEXT, MUTED, ACCENT, ACCENT_HI = "#eceef2", "#a3a9b6", "#3f7cf4", "#5a90ff"
GREEN, RED, AMBER = "#5fd38a", "#ff8080", "#f0be3c"
FONT = "Segoe UI"


def gb(n: float) -> str:
    return f"{n / 1e9:.1f}" if n >= 95e6 else "0.1"


def _png(img) -> tk.PhotoImage:
    b = io.BytesIO()
    img.save(b, "PNG")
    return tk.PhotoImage(data=b.getvalue())


class Window:
    def __init__(self, app) -> None:
        self.app = app
        for f in (lambda: ctypes.windll.shcore.SetProcessDpiAwareness(1), lambda: ctypes.windll.user32.SetProcessDPIAware()):
            try:
                f()
                break
            except (OSError, AttributeError):
                continue
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(T("w_title"))
        self.root.configure(bg=BG)
        self.k = self.root.winfo_fpixels("1i") / 96.0
        self.img = {"icon": _png(make_icon((60, 200, 100), 64))}
        self.root.iconphoto(True, self.img["icon"])
        self.root.protocol("WM_DELETE_WINDOW", self.hide)
        self.root.bind("<Escape>", lambda e: self.hide())
        self.tab = "engine"
        self.picked: dict = {}
        self.preselected = False
        self.snap: tuple = ()
        self.lang = i18n.LANG
        self._styles()
        self._build()

    # ------------------------------------------------------------------ izgled
    def px(self, n: float) -> int:
        return int(round(n * self.k))

    def _check_img(self, on: bool, focus: bool, off: bool = False):
        from PIL import Image, ImageDraw
        n = self.px(17)
        im = Image.new("RGBA", (n * 4, n * 4), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((4, 4, n * 4 - 5, n * 4 - 5), radius=n, fill=(ACCENT if on else FIELD),
                            outline=(TEXT if focus else ACCENT if on else "#6a7080"), width=max(5, n // 3))
        if on:
            s = n * 4
            d.line([(s * .27, s * .52), (s * .44, s * .69), (s * .74, s * .33)], fill="white", width=int(s * .11), joint="curve")
        if off:
            im.putalpha(im.getchannel("A").point(lambda v: v // 3))
        return _png(im.resize((n, n), Image.LANCZOS))

    def _styles(self) -> None:
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=TEXT, font=(FONT, 10), borderwidth=0, focuscolor=TEXT)
        for name, bg in (("TFrame", BG), ("Card.TFrame", CARD)):
            st.configure(name, background=bg)
        for name, bg, fg, font in (("TLabel", BG, TEXT, (FONT, 10)), ("Card.TLabel", CARD, TEXT, (FONT, 10)),
                                   ("H.TLabel", BG, TEXT, (FONT + " Semibold", 14)), ("Sub.TLabel", BG, MUTED, (FONT, 10)),
                                   ("Name.TLabel", CARD, TEXT, (FONT + " Semibold", 10)), ("CardSub.TLabel", CARD, MUTED, (FONT, 9)),
                                   ("Ok.TLabel", CARD, GREEN, (FONT, 9))):
            st.configure(name, background=bg, foreground=fg, font=font)
        pad = (self.px(12), self.px(6))
        st.configure("TButton", background="#363a44", foreground=TEXT, padding=pad, relief="flat", bordercolor="#363a44",
                     lightcolor="#363a44", darkcolor="#363a44")
        st.map("TButton", background=[("disabled", "#2a2d34"), ("active", "#434854")], foreground=[("disabled", "#7c8290")],
               bordercolor=[("focus", TEXT)])
        st.configure("Go.TButton", background=ACCENT, foreground="white", font=(FONT + " Semibold", 10), padding=(self.px(18), self.px(8)),
                     bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT)
        st.map("Go.TButton", background=[("disabled", "#2a2d34"), ("active", ACCENT_HI)], bordercolor=[("focus", TEXT), ("disabled", "#2a2d34")],
               lightcolor=[("disabled", "#2a2d34")], darkcolor=[("disabled", "#2a2d34")])
        st.configure("Link.TButton", background=CARD, foreground="#8fb4ff", padding=(self.px(6), self.px(2)), bordercolor=CARD, lightcolor=CARD,
                     darkcolor=CARD, font=(FONT, 9))
        st.map("Link.TButton", background=[("active", "#323640")], foreground=[("disabled", "#7c8290")])
        for name, fg, bg in (("Tab.TButton", MUTED, BG), ("TabOn.TButton", TEXT, CARD)):
            st.configure(name, background=bg, foreground=fg, padding=(self.px(14), self.px(6)), bordercolor=bg, lightcolor=bg, darkcolor=bg,
                         font=(FONT + (" Semibold" if "On" in name else ""), 10))
            st.map(name, background=[("active", CARD)], foreground=[("active", TEXT)])
        st.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=FIELD, bordercolor=FIELD, lightcolor=ACCENT, darkcolor=ACCENT,
                     thickness=self.px(8))
        for w in ("TCombobox", "TEntry"):
            st.configure(w, fieldbackground=FIELD, background=FIELD, foreground=TEXT, bordercolor=LINE, lightcolor=FIELD, darkcolor=FIELD,
                         arrowcolor=MUTED, insertcolor=TEXT, padding=self.px(5), selectbackground=ACCENT, selectforeground="white")
            st.map(w, bordercolor=[("focus", ACCENT)], fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
                   selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
        for o, v in (("background", FIELD), ("foreground", TEXT), ("selectBackground", ACCENT), ("selectForeground", "white"),
                     ("font", (FONT, 10)), ("borderWidth", 0)):
            self.root.option_add(f"*TCombobox*Listbox.{o}", v)
        im = self.img
        im.update(off=self._check_img(False, False), on=self._check_img(True, False), offf=self._check_img(False, True),
                  onf=self._check_img(True, True), dis=self._check_img(False, False, True), ond=self._check_img(True, False, True))
        st.element_create("Box.indicator", "image", im["off"], ("disabled", "selected", im["ond"]), ("disabled", im["dis"]),
                          ("selected", "focus", im["onf"]), ("selected", im["on"]), ("focus", im["offf"]), sticky="w")
        for name, bg in (("TCheckbutton", BG), ("Card.TCheckbutton", CARD)):
            st.layout(name, [("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("Box.indicator", {"side": "left", "sticky": ""}), ("Checkbutton.label", {"side": "left", "sticky": "w"})]})])
            st.configure(name, background=bg, foreground=TEXT, padding=(0, self.px(2)))
            st.map(name, background=[("active", bg)], foreground=[("disabled", "#7c8290")])

    # ------------------------------------------------------------------ okvir
    def _build(self) -> None:
        for w in self.root.winfo_children():
            w.destroy()
        p = self.px
        self.root.title(T("w_title"))
        main = ttk.Frame(self.root, padding=(p(18), p(14), p(18), p(16)))
        main.pack(fill="both", expand=True)
        bar = ttk.Frame(main)
        bar.pack(fill="x", pady=(0, p(12)))
        for key in ("engine", "options", "status"):
            ttk.Button(bar, text=T("tab_" + key), style="TabOn.TButton" if key == self.tab else "Tab.TButton",
                       command=lambda k=key: self._go(k)).pack(side="left", padx=(0, p(4)))
        self.ui = ttk.Combobox(bar, state="readonly", width=8, values=["Srpski", "English"])
        self.ui.current(1 if i18n.LANG == "en" else 0)
        self.ui.bind("<<ComboboxSelected>>", lambda e: self._set_lang(["sr", "en"][self.ui.current()]))
        self.ui.pack(side="right")
        self.body = ttk.Frame(main)
        self.body.pack(fill="both", expand=True)
        self.live: list = []
        getattr(self, "_tab_" + self.tab)()
        self._fit()

    def _fit(self) -> None:
        self.root.update_idletasks()
        w, h = self.px(580), max(self.root.winfo_reqheight(), self.px(430))
        self.root.minsize(w, h)
        self.root.geometry(f"{w}x{h}")
        self.root.resizable(True, False)

    def _go(self, tab: str) -> None:
        self.tab = tab
        self._build()

    def _set_lang(self, lang: str) -> None:
        server.save_config(ui_lang=lang)
        self.lang = i18n.LANG
        self._build()

    def _card(self, parent=None) -> ttk.Frame:
        c = ttk.Frame(parent or self.body, style="Card.TFrame", padding=(self.px(14), self.px(10)))
        c.pack(fill="x", pady=(0, self.px(8)))
        return c

    # ------------------------------------------------------------------ modeli
    def _tab_engine(self) -> None:
        p, eng = self.px, server.ENGINE
        have = eng.installed()
        gpu, cuda_ok = server.gpu_info(), server.cuda_ready()
        if not self.preselected and not self.app.starting:
            self.preselected = True
            if not have:
                self.picked = {m: True for m in server.suggested_models()}
            elif self.app.missing_sr():
                self.picked = {m: True for m in server.suggested_models() if m not in have and m != "large-v3"}
            if gpu and not cuda_ok:
                self.picked["cuda"] = True
        ttk.Label(self.body, text=T("tab_engine") if have else T("hello"), style="H.TLabel").pack(anchor="w")
        ttk.Label(self.body, text=T("models_sub") if have else T("hello_sub"), style="Sub.TLabel", wraplength=p(540),
                  justify="left").pack(anchor="w", pady=(p(2), p(10)))
        busy = self.app.dl["active"]
        card = self._card()
        rows = [(m, T("md_" + m), T("ms_" + m), models.size_of(m)) for m in models.CATALOG]
        rows += [(m, m.replace("\\", "/").rsplit("/", 1)[-1], m, 0) for m in have if m not in models.CATALOG]
        for i, (m, name, sub, size) in enumerate(rows):
            self._row(card, m, name, sub, size, m in have, busy, i)
        if gpu:
            self._row(card, "cuda", T("cuda_row"), T("cuda_sub"), cuda_fetch.TOTAL, cuda_ok, busy, len(rows))

        foot = ttk.Frame(self.body)
        foot.pack(fill="x", pady=(p(4), 0))
        if busy:
            self.bar = ttk.Progressbar(foot, maximum=1000)
            self.bar.pack(fill="x", pady=(p(2), p(8)))
            line = ttk.Label(foot, style="Sub.TLabel")
            line.pack(side="left")
            ttk.Button(foot, text=T("b_cancel"), command=self.app.cancel.set).pack(side="right")

            def tick():
                d = self.app.dl
                if not d.get("total"):
                    return
                self.bar["value"] = 1000 * d["done"] / d["total"]
                left = (d["total"] - d["done"]) / d["speed"] if d["speed"] > 1 else 0
                eta = f"{int(left // 60)}:{int(left % 60):02d}" if left else "…"
                what = T("md_" + d["what"]) if d["what"] in models.CATALOG else d["what"]
                line["text"] = T("dl_line", what=what, done=f"{d['done'] / 1e9:.2f}", total=f"{d['total'] / 1e9:.2f}",
                                 speed=f"{d['speed'] / 1e6:.0f}", eta=eta)
            self.live.append(tick)
            tick()
            return
        if self.app.dl["result"]:
            ttk.Label(foot, text=self.app.dl["result"], wraplength=p(540), justify="left",
                      foreground=GREEN if self.app.dl.get("ok") else AMBER).pack(anchor="w", pady=(0, p(8)))
        self.sum = ttk.Label(foot, style="Sub.TLabel")
        self.sum.pack(side="left")
        self.go = ttk.Button(foot, style="Go.TButton", text=T("b_download") if have else T("b_setup"), command=self._download)
        self.go.pack(side="right")
        self._sum()
        if have:
            ttk.Label(self.body, text=T("custom"), style="Sub.TLabel").pack(anchor="w", pady=(p(12), p(4)))
            r = ttk.Frame(self.body)
            r.pack(fill="x")
            e = ttk.Entry(r)
            e.pack(side="left", fill="x", expand=True, padx=(0, p(8)))
            e.bind("<Return>", lambda ev: self._custom(e.get()))
            ttk.Button(r, text=T("b_add"), command=lambda: self._custom(e.get())).pack(side="right")

    def _row(self, card, mid: str, name: str, sub: str, size: int, done: bool, busy: bool, i: int) -> None:
        p = self.px
        r = ttk.Frame(card, style="Card.TFrame")
        r.pack(fill="x", pady=(p(9) if i else 0, 0))
        v = tk.BooleanVar(value=done or bool(self.picked.get(mid)))

        def flip():
            self.picked[mid] = v.get()
            self._sum()
        cb = ttk.Checkbutton(r, style="Card.TCheckbutton", variable=v, command=flip)
        cb.pack(side="left", padx=(0, p(10)))
        cb.var = v
        if done or busy:
            cb.state(["disabled"])
        if done:
            if mid != "cuda":
                b = ttk.Button(r, text=T("b_delete"), style="Link.TButton", command=lambda: self._delete(mid, name))
                b.pack(side="right")
                if busy:
                    b.state(["disabled"])
            ttk.Label(r, text=T("downloaded"), style="Ok.TLabel").pack(side="right", padx=(0, p(4)))
        else:
            ttk.Label(r, text=f"{gb(size)} GB", style="CardSub.TLabel").pack(side="right")
        t = ttk.Frame(r, style="Card.TFrame")
        t.pack(side="left", fill="x", expand=True)
        a = ttk.Label(t, text=name, style="Name.TLabel")
        a.pack(anchor="w")
        b = ttk.Label(t, text=sub, style="CardSub.TLabel")
        b.pack(anchor="w")
        if not done and not busy:
            for w in (t, a, b):
                w.bind("<Button-1>", lambda e: cb.invoke())

    def _wanted(self) -> tuple:
        have = server.ENGINE.installed()
        ids = [m for m in models.CATALOG if self.picked.get(m) and m not in have]
        return ids, bool(self.picked.get("cuda")) and not server.cuda_ready()

    def _sum(self) -> None:
        ids, cuda = self._wanted()
        n = sum(models.size_of(m) for m in ids) + (cuda_fetch.TOTAL if cuda else 0)
        nothing = not server.ENGINE.installed() and not ids
        self.sum["text"] = T("nothing_sel") if nothing else T("total", gb=gb(n)) if n else ""
        self.go.state(["disabled" if nothing or not n else "!disabled"])

    def _download(self) -> None:
        ids, cuda = self._wanted()
        self.app.download(ids, cuda)

    def _custom(self, mid: str) -> None:
        mid = mid.strip().strip('"').removeprefix("https://huggingface.co/").strip("/")
        if not models.valid_id(mid):
            messagebox.showinfo(T("w_title"), T("custom_bad"), parent=self.root)
            return
        if os.path.isabs(mid):
            server.save_config(model=mid)
            self._go("options")
        else:
            self.app.download([mid], False)

    def _delete(self, mid: str, name: str) -> None:
        path = models.local_path(server.MODELS_DIR, mid)
        size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path else 0
        if not messagebox.askyesno(T("w_title"), T("ask_delete", model=name, gb=gb(size)), parent=self.root, icon="warning"):
            return
        try:
            if server.ENGINE.name == mid:
                if server.is_busy():
                    raise RuntimeError(server.active_message())
                server.ENGINE.unload()
            models.delete(server.MODELS_DIR, mid)
        except (OSError, RuntimeError) as e:
            messagebox.showerror(T("w_title"), T("err_prefix", e=e), parent=self.root)
        if server.CFG["model"] == mid:
            server.save_config(model="auto")
        self._build()

    # ------------------------------------------------------------------ podešavanja
    def _tab_options(self) -> None:
        p, C = self.px, server.CFG
        card = self._card()
        card.columnconfigure(1, weight=1)
        self.saved = ttk.Label(self.body, text="", style="Sub.TLabel")

        def row(i: int, label: str, w, sub: str = "") -> None:
            ttk.Label(card, text=label, style="Card.TLabel").grid(row=i * 2, column=0, sticky="w", padx=(0, p(16)), pady=(p(5), p(5)))
            w.grid(row=i * 2, column=1, sticky="ew", pady=(p(5), p(5)))
            if sub:
                ttk.Label(card, text=sub, style="CardSub.TLabel", wraplength=p(340), justify="left").grid(row=i * 2 + 1, column=1, sticky="w")

        def combo(key: str, opts: list, after=None):
            c = ttk.Combobox(card, state="readonly", values=[t for _, t in opts])
            vals = [v for v, _ in opts]
            c.current(vals.index(C[key]) if C[key] in vals else 0)

            def pick(_):
                self._save(**{key: vals[c.current()]})
                c.selection_clear()
                if after:
                    after()
            c.bind("<<ComboboxSelected>>", pick)
            c.bind("<MouseWheel>", lambda e: "break")   # točkić ne sme slučajno da promeni podešavanje
            return c
        have = server.ENGINE.installed()
        if os.path.isabs(C["model"]) and C["model"] not in have:
            have.append(C["model"])
        names = [("auto", T("o_auto"))] + [(m, f"{T('md_' + m)} ({m})" if m in models.CATALOG else m) for m in have]
        row(0, T("o_model"), combo("model", names))
        row(1, T("o_quality"), combo("quality", [("max", T("o_q_max")), ("fast", T("o_q_fast"))]))
        row(2, T("o_device"), combo("device", [("auto", T("o_dev_auto")), ("cpu", T("o_dev_cpu"))], server.ENGINE.reset))
        row(3, T("o_unload"), combo("unload_min", [(5, T("o_min", n=5)), (15, T("o_min", n=15)), (60, T("o_min", n=60)), (0, T("o_never"))]))
        words = ttk.Entry(card)
        words.insert(0, C["words"])
        for ev in ("<FocusOut>", "<Return>"):
            words.bind(ev, lambda e: words.get() != C["words"] and self._save(words=words.get()))
        row(4, T("o_words"), words, T("o_words_sub"))
        f = ttk.Frame(card, style="Card.TFrame")
        lab = ttk.Label(f, text=self._short(C["output_dir"]), style="Card.TLabel")
        ttk.Button(f, text=T("b_change"), command=self._folder).pack(side="right")
        lab.pack(side="left", fill="x", expand=True)
        row(5, T("o_folder"), f)
        v = tk.BooleanVar(value=bool(autostart.autostart_value()))
        cb = ttk.Checkbutton(card, style="Card.TCheckbutton", variable=v, command=lambda: (autostart.set_autostart(v.get()), self._flash()))
        cb.var = v
        row(6, T("o_autostart"), cb)
        self.saved.pack(anchor="e")

    @staticmethod
    def _short(path: str, n: int = 38) -> str:
        return path if len(path) <= n else "…" + path[-n:]

    def _save(self, **kw) -> None:
        server.save_config(**kw)
        self._flash()

    def _flash(self) -> None:
        lab = self.saved
        lab["text"] = T("o_saved")
        self.root.after(1500, lambda: lab.winfo_exists() and lab.configure(text=""))

    def _folder(self) -> None:
        d = filedialog.askdirectory(parent=self.root, initialdir=server.CFG["output_dir"], title=T("o_folder"))
        if not d:
            return
        try:
            t = Path(d) / ".transkrajber"
            t.write_text("")
            t.unlink()
        except OSError:
            messagebox.showerror(T("w_title"), T("err_output", path=d), parent=self.root)
            return
        server.save_config(output_dir=str(Path(d)))
        self._build()
        self._flash()

    # ------------------------------------------------------------------ stanje
    def _tab_status(self) -> None:
        p = self.px
        card = self._card()
        card.columnconfigure(1, weight=1)

        def row(i: int, label: str, get, btn: str = "", cmd=None) -> None:
            ttk.Label(card, text=label, style="CardSub.TLabel").grid(row=i, column=0, sticky="nw", padx=(0, p(18)), pady=p(7))
            v = ttk.Label(card, text=get(), style="Card.TLabel", wraplength=p(290 if btn else 410), justify="left")
            v.grid(row=i, column=1, sticky="w", pady=p(5))
            self.live.append(lambda: v.configure(text=get()))
            if btn:
                ttk.Button(card, text=btn, style="Link.TButton", command=cmd).grid(row=i, column=2, sticky="e")
        import threading
        bg = lambda f, *a: lambda: threading.Thread(target=f, args=a, daemon=True).start()  # noqa: E731
        row(0, T("s_engine"), lambda: self.app.state()[1], T("b_check"), bg(self.app.startup))
        row(1, T("s_gpu"), lambda: self.app.gpu_text() + (f"\n{server.ENGINE.error}" if server.ENGINE.error else ""))
        row(2, T("s_plugin"), lambda: self.app.plugin(), T("b_reinstall"), bg(self.app.check_plugin, True))
        row(3, T("o_folder"), lambda: server.CFG["output_dir"], T("b_open"), self.app.open_folder)
        row(4, T("s_log"), lambda: str(server.LOG_DIR), T("b_open"), lambda: os.startfile(str(server.LOG_DIR)))  # noqa: S606
        row(5, T("s_version"), lambda: server.VERSION)

    # ------------------------------------------------------------------ život prozora
    def show(self) -> None:
        self._build()
        r = self.root
        if not r.winfo_viewable():
            w, h = self.px(580), r.winfo_height()
            r.geometry(f"+{(r.winfo_screenwidth() - w) // 2}+{max(20, (r.winfo_screenheight() - max(h, self.px(430))) // 3)}")
        r.deiconify()
        try:                                            # tamna naslovna linija
            hwnd = ctypes.windll.user32.GetParent(r.winfo_id())
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        except (OSError, AttributeError):
            pass
        r.lift()
        r.attributes("-topmost", True)
        r.after(200, lambda: r.attributes("-topmost", False))
        r.focus_force()

    def hide(self) -> None:
        f = self.root.focus_get()
        if isinstance(f, ttk.Entry):                    # sačuvaj ono što se upravo kuca
            self.body.focus_set()
            self.root.update()
        self.root.withdraw()

    def _poll(self) -> None:
        a = self.app
        try:
            if a.want_quit.is_set():
                if (server.is_busy() or a.dl["active"]) and not messagebox.askyesno(T("w_title"), T("quit_busy")):
                    a.want_quit.clear()
                else:
                    self.root.destroy()
                    return
            if a.want_show.is_set():
                a.want_show.clear()
                if not server.ENGINE.installed():
                    self.tab = "engine"
                self.show()
            if self.root.winfo_viewable():
                snap = (a.dl["active"], a.starting, tuple(server.ENGINE.installed()), server.cuda_ready())
                if self.lang != i18n.LANG or (self.tab == "engine" and snap != self.snap):
                    self.snap, self.lang = snap, i18n.LANG
                    self._build()
                for f in self.live:
                    f()
        except tk.TclError:
            server.traceback.print_exc()
        self.root.after(400, self._poll)

    def run(self) -> None:
        self.root.after(50, self._poll)
        self.root.mainloop()
