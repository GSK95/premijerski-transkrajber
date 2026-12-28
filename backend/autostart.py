"""Pokretanje sa Windowsom (HKCU, bez admin prava)."""
from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "PremijerskiTranskrajber"


def autostart_cmd() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --tray'
    return f'"{Path(sys.executable).with_name("pythonw.exe")}" "{Path(__file__).resolve().with_name("tray.py")}" --tray'


def autostart_value() -> str:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return str(winreg.QueryValueEx(k, RUN_VALUE)[0])
    except OSError:
        return ""


def set_autostart(on: bool) -> None:
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, autostart_cmd())
        else:
            try:
                winreg.DeleteValue(k, RUN_VALUE)
            except OSError:
                pass
