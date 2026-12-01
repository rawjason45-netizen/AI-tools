"""Native Windows system tray host + standalone app window launcher for AI Usage Monitor."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

import autostart
import mini_popup
import server

APP_DIR = Path(__file__).resolve().parent
ICON_PATH = APP_DIR / "app.ico"
RUNTIME_DIR = Path(os.environ.get("LOCALAPPDATA", str(APP_DIR))) / "AIUsageMonitor"
LOG_PATH = RUNTIME_DIR / "tray.log"
EDGE_PROFILE_DIR = RUNTIME_DIR / "edge-profile"
DASHBOARD_URL = f"http://{server.DEFAULT_HOST}:{server.DEFAULT_PORT}"
WINDOW_TITLE_MARKER = "AI 用量监控"
MUTEX_NAME = "Local\\AIUsageMonitorSingletonMutex"

# Win32 constants
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_MOUSEMOVE = 0x0200
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
MF_CHECKED = 0x00000008
TPM_LEFTALIGN = 0x0000
TPM_BOTTOMALIGN = 0x0020
TPM_RIGHTBUTTON = 0x0002
SW_RESTORE = 9

ID_OPEN_APP = 1001
ID_REFRESH = 1002
ID_OPEN_BROWSER = 1003
ID_AUTOSTART = 1004
ID_EXIT = 1005
ID_CONTEXT_MENU = 1006

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = wt.HANDLE
user32.CallNextHookEx.argtypes = [wt.HANDLE, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [wt.HANDLE]
user32.UnhookWindowsHookEx.restype = wt.BOOL

user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.RegisterClassW.argtypes = [ctypes.c_void_p]
user32.RegisterClassW.restype = wt.ATOM
user32.CreateWindowExW.argtypes = [
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
]
user32.CreateWindowExW.restype = wt.HWND
user32.DestroyWindow.argtypes = [wt.HWND]
user32.DestroyWindow.restype = wt.BOOL
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PostMessageW.restype = wt.BOOL
user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.LoadImageW.restype = wt.HANDLE
user32.CreatePopupMenu.argtypes = []
user32.CreatePopupMenu.restype = wt.HMENU
user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
user32.AppendMenuW.restype = wt.BOOL
user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, ctypes.c_void_p]
user32.TrackPopupMenu.restype = wt.BOOL
user32.DestroyMenu.argtypes = [wt.HMENU]
user32.DestroyMenu.restype = wt.BOOL
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.SetForegroundWindow.restype = wt.BOOL
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.ShowWindow.restype = wt.BOOL
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindowVisible.restype = wt.BOOL
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowW.restype = wt.HWND
user32.RegisterWindowMessageW.argtypes = [wt.LPCWSTR]
user32.RegisterWindowMessageW.restype = wt.UINT
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.GetCursorPos.restype = wt.BOOL
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.PostQuitMessage.restype = None
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.GetMessageW.restype = wt.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
user32.TranslateMessage.restype = wt.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
user32.DispatchMessageW.restype = ctypes.c_ssize_t

shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.c_void_p]
shell32.Shell_NotifyIconW.restype = wt.BOOL

kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("hWnd", wt.HWND),
        ("uID", wt.UINT),
        ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON),
        ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256),
        ("uTimeoutOrVersion", wt.UINT),
        ("szInfoTitle", wt.WCHAR * 64),
        ("dwInfoFlags", wt.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wt.HICON),
    ]


def _log(msg: str) -> None:
    try:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def ensure_icon_file() -> Path:
    if ICON_PATH.is_file():
        return ICON_PATH
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Rounded blue-teal badge
    draw.rounded_rectangle([4, 4, 60, 60], radius=14, fill=(37, 99, 235, 255))
    # Two clean gauge bars inside representing Gemini (blue/white) & Codex (green)
    draw.rounded_rectangle([14, 18, 50, 28], radius=5, fill=(255, 255, 255, 245))
    draw.rounded_rectangle([14, 36, 42, 46], radius=5, fill=(52, 211, 153, 255))
    img.save(ICON_PATH, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    return ICON_PATH


def _focus_existing_window() -> bool:
    found_hwnd: list[int] = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if WINDOW_TITLE_MARKER in buf.value:
            found_hwnd.append(hwnd)
            return False
        return True

    user32.EnumWindows(EnumWindowsProc(_cb), 0)
    if found_hwnd:
        hwnd = found_hwnd[0]
        user32.ShowWindow(hwnd, 1)  # SW_SHOWNORMAL
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return True
    return False


def _find_chromium_browser() -> Path | None:
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def open_dashboard_window() -> None:
    if _focus_existing_window():
        return
    browser = _find_chromium_browser()
    if browser:
        EDGE_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 1  # SW_SHOWNORMAL
        subprocess.Popen(
            [
                str(browser),
                f"--app={DASHBOARD_URL}",
                f"--user-data-dir={EDGE_PROFILE_DIR}",
                "--window-size=1020,760",
                "--no-first-run",
                "--no-default-browser-check",
            ],
            startupinfo=si,
        )
    else:
        webbrowser.open(DASHBOARD_URL)


def _format_tooltip(data: dict[str, Any]) -> str:
    parts: list[str] = []
    ag = data.get("antigravity") or {}
    if ag.get("ok"):
        g = ag.get("gemini_5h")
        tp = ag.get("third_party_5h")
        if g and g.get("remaining_percent") is not None:
            parts.append(f"Gemini {round(g['remaining_percent'])}%")
        if tp and tp.get("remaining_percent") is not None:
            parts.append(f"C+G {round(tp['remaining_percent'])}%")

    codex = data.get("codex") or {}
    for ws in codex.get("workspaces") or []:
        if not ws.get("bound"):
            continue
        u = ws.get("usage") or {}
        if not u.get("ok"):
            continue
        s5 = u.get("session_5h") or {}
        wk = u.get("weekly") or {}
        r5 = round(s5["remaining_percent"]) if s5.get("remaining_percent") is not None else "--"
        rw = round(wk["remaining_percent"]) if wk.get("remaining_percent") is not None else "--"
        short_name = (ws.get("name") or "Codex")[:10]
        parts.append(f"{short_name} {r5}%/{rw}%")

    text = " | ".join(parts) if parts else "AI 用量监控（点击打开面板）"
    return text[:126]


def _wait_for_server(timeout: float = 8.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{DASHBOARD_URL}/api/status", timeout=1.5):
                return True
        except Exception:
            time.sleep(0.15)
    return False


class TrayApplication:
    def __init__(self, silent: bool = False) -> None:
        self.silent = silent
        self.hwnd: int = 0
        self.hicon: int = 0
        self.nid: NOTIFYICONDATAW | None = None
        self.wm_taskbar_created: int = user32.RegisterWindowMessageW("TaskbarCreated")
        self.state = server.MonitorState(on_update=self._on_data_updated)
        self._wnd_proc_ref = WNDPROC(self._wnd_proc)
        self.mini_panel: mini_popup.MiniHoverPanel | None = None

    def _on_data_updated(self, _fresh: dict[str, Any]) -> None:
        if self.mini_panel:
            self.mini_panel.notify_data_updated()

    def _show_context_menu(self) -> None:
        if self.mini_panel:
            self.mini_panel.notify_hide()
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, MF_STRING, ID_OPEN_APP, "打开完整面板")
        user32.AppendMenuW(menu, MF_STRING, ID_REFRESH, "立即刷新用量")
        user32.AppendMenuW(menu, MF_STRING, ID_OPEN_BROWSER, "在默认浏览器中打开")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        auto_flags = MF_STRING | (MF_CHECKED if autostart.is_autostart_enabled() else 0)
        user32.AppendMenuW(menu, auto_flags, ID_AUTOSTART, "开机自启")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, ID_EXIT, "退出")

        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)
        user32.TrackPopupMenu(
            menu,
            TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RIGHTBUTTON,
            pt.x,
            pt.y,
            0,
            self.hwnd,
            None,
        )
        user32.DestroyMenu(menu)

    def _wnd_proc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_TRAYICON:
            ev = lparam & 0xFFFF
            if ev == WM_LBUTTONUP:
                if self.mini_panel:
                    pt = wt.POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    self.mini_panel.notify_toggle(pt.x, pt.y)
                return 0
            if ev == WM_RBUTTONUP:
                self._show_context_menu()
                return 0
        elif msg == WM_COMMAND:
            cmd = wparam & 0xFFFF
            if cmd == ID_OPEN_APP:
                threading.Thread(target=open_dashboard_window, daemon=True).start()
            elif cmd == ID_REFRESH:
                threading.Thread(target=self.state.refresh_now, daemon=True).start()
            elif cmd == ID_OPEN_BROWSER:
                webbrowser.open(DASHBOARD_URL)
            elif cmd == ID_AUTOSTART:
                autostart.set_autostart(not autostart.is_autostart_enabled())
            elif cmd == ID_EXIT:
                self.quit()
            elif cmd == ID_CONTEXT_MENU:
                self._show_context_menu()
            return 0
        elif msg == self.wm_taskbar_created and self.wm_taskbar_created != 0:
            if self.nid:
                shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.nid))
            return 0
        elif msg == WM_DESTROY:
            if self.nid:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.nid))
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def quit(self) -> None:
        self.state.stop()
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
        if self.mini_panel:
            self.mini_panel.notify_quit()

    def _run_tray_thread(self) -> None:
        icon_file = ensure_icon_file()
        hinstance = kernel32.GetModuleHandleW(None)
        class_name = "AIUsageMonitorTrayWindow"

        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wnd_proc_ref
        wc.hInstance = hinstance
        wc.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wc))

        self.hwnd = user32.CreateWindowExW(
            0, class_name, "AIUsageMonitorTray", 0, 0, 0, 0, 0, 0, 0, hinstance, None
        )
        self.hicon = user32.LoadImageW(
            0, str(icon_file), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
        )

        self.nid = NOTIFYICONDATAW()
        self.nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        self.nid.hWnd = self.hwnd
        self.nid.uID = 1
        # Omit NIF_TIP so Windows native tooltip doesn't overlap our custom hover mini-panel
        self.nid.uFlags = NIF_MESSAGE | NIF_ICON
        self.nid.uCallbackMessage = WM_TRAYICON
        self.nid.hIcon = self.hicon
        ok = False
        err = 0
        for _ in range(5):
            ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.nid)))
            err = ctypes.get_last_error()
            if ok:
                break
            time.sleep(0.6)
        tray_wnd = user32.FindWindowW("Shell_TrayWnd", None)
        _log(f"Startup: hwnd={self.hwnd}, hicon={self.hicon}, tray_wnd={tray_wnd}, cbSize={self.nid.cbSize}, NIM_ADD={ok}, err={err}")

        def mouse_hook(code: int, event: int, data: int) -> int:
            if code >= 0 and event in (0x0201, 0x0204, 0x0207, 0x020B) and self.mini_panel:
                point = ctypes.cast(data, ctypes.POINTER(wt.POINT)).contents
                self.mini_panel.notify_mouse_down(point.x, point.y)
            return user32.CallNextHookEx(None, code, event, data)

        hook_callback = HOOKPROC(mouse_hook)
        hook = user32.SetWindowsHookExW(14, hook_callback, hinstance, 0)  # WH_MOUSE_LL
        if not hook:
            _log(f"Mouse hook installation failed: {ctypes.get_last_error()}")
        try:
            msg = wt.MSG()
            while user32.GetMessageW(ctypes.byref(msg), 0, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if hook:
                user32.UnhookWindowsHookEx(hook)

    def run(self) -> None:
        server.start_server_thread(self.state)
        self.state.start_background_loop()

        self.mini_panel = mini_popup.MiniHoverPanel(
            get_snapshot=self.state.get_snapshot,
            on_open_full=lambda: threading.Thread(target=open_dashboard_window, daemon=True).start(),
            on_refresh=lambda: threading.Thread(target=self.state.refresh_now, daemon=True).start(),
            on_context_menu=lambda: user32.PostMessageW(self.hwnd, WM_COMMAND, ID_CONTEXT_MENU, 0) if self.hwnd else None,
            on_theme_change=lambda theme: self.state.update_settings({"theme": theme}),
            on_mode_change=lambda show_used: self.state.update_settings({"show_used_percent": show_used}),
        )

        threading.Thread(target=self._run_tray_thread, daemon=True, name="win32-tray").start()

        if not self.silent:
            def _launch_ui() -> None:
                _wait_for_server(6.0)
                open_dashboard_window()
            threading.Thread(target=_launch_ui, daemon=True).start()

        self.mini_panel.run_mainloop()


def main() -> None:
    silent = "--silent" in sys.argv

    # Single-instance guard: if already running, just pop up the window and exit
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    ERROR_ALREADY_EXISTS = 183
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        if not silent:
            open_dashboard_window()
        return

    try:
        app = TrayApplication(silent=silent)
        app.run()
    finally:
        if mutex:
            kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
