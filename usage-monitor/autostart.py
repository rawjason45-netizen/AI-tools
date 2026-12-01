"""Windows HKCU Run registry helper for AI Usage Monitor autostart."""

from __future__ import annotations

import winreg
from pathlib import Path

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REG_NAME = "AIUsageMonitor"
APP_DIR = Path(__file__).resolve().parent


def launcher_vbs_path() -> Path:
    return APP_DIR / "启动用量监控.vbs"


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_REG_NAME)
            return bool(val and ("tray_app" in val.lower() or "启动用量监控.vbs" in val))
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_autostart(enabled: bool) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                vbs = launcher_vbs_path()
                cmd = f'wscript.exe "{vbs}" --silent'
                winreg.SetValueEx(key, APP_REG_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_REG_NAME)
                except FileNotFoundError:
                    pass
        return is_autostart_enabled()
    except Exception:
        return is_autostart_enabled()
