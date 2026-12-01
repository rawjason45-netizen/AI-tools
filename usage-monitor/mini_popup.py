"""Compact hover flyout mini-panel for Windows system tray (zero extra dependencies)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import queue
import time
import tkinter as tk
from datetime import datetime
from typing import Any, Callable
from version import VERSION

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.GetCursorPos.restype = wt.BOOL
user32.GetParent.argtypes = [wt.HWND]
user32.GetParent.restype = wt.HWND
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.SetWindowPos.restype = wt.BOOL
user32.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT]
user32.SystemParametersInfoW.restype = wt.BOOL

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
SPI_GETWORKAREA = 0x0030

THEMES = {
    "dark": {
        "bg": "#151821",
        "header_bg": "#1a1f2b",
        "row_alt": "#191e29",
        "row_current": "#202f4a",
        "row_recommended": "#19382d",
        "row_current_recommended": "#263d44",
        "border": "#2e3648",
        "divider": "#262d3d",
        "bar_track": "#343b4a",
        "text": "#eef1f7",
        "sub": "#98a2b3",
        "muted": "#667085",
        "ok": "#22c55e",
        "gemini": "#60a5fa",
        "warn": "#f59e0b",
        "danger": "#ef4444",
        "btn_bg": "#232938",
        "btn_fg": "#dbe3f2",
        "btn_hover": "#2f384d",
    },
    "light": {
        "bg": "#ffffff",
        "header_bg": "#f4f6fa",
        "row_alt": "#f8fafc",
        "row_current": "#e3edff",
        "row_recommended": "#e1f4e8",
        "row_current_recommended": "#dcefee",
        "border": "#cbd5e1",
        "divider": "#e2e8f0",
        "bar_track": "#d8dee8",
        "text": "#0f172a",
        "sub": "#475569",
        "muted": "#94a3b8",
        "ok": "#16a34a",
        "gemini": "#2563eb",
        "warn": "#d97706",
        "danger": "#dc2626",
        "btn_bg": "#e2e8f0",
        "btn_fg": "#1e293b",
        "btn_hover": "#cbd5e1",
    },
}

THEMES["navy"] = {**THEMES["dark"], "bg": "#101d30", "header_bg": "#172b45", "row_alt": "#16263b", "border": "#34516e", "divider": "#29435e", "btn_bg": "#274360", "btn_hover": "#365878"}
THEMES["forest"] = {**THEMES["dark"], "bg": "#14231e", "header_bg": "#1d342b", "row_alt": "#192d25", "border": "#3b5b4c", "divider": "#304b3e", "btn_bg": "#29463a", "btn_hover": "#385d4d"}
THEMES["sepia"] = {**THEMES["light"], "bg": "#f7f0e3", "header_bg": "#ebe0cd", "row_alt": "#efe6d6", "border": "#c8b69d", "divider": "#ded1bc", "bar_track": "#d5c9b7", "btn_bg": "#e4d5bd", "btn_hover": "#d9c7a8"}
THEMES["violet"] = {**THEMES["dark"], "bg": "#241b34", "header_bg": "#342645", "row_alt": "#2c223b", "border": "#665377", "divider": "#4e3c60", "btn_bg": "#4a385e", "btn_hover": "#5d4972"}
THEMES["rose"] = {**THEMES["light"], "bg": "#fbebed", "header_bg": "#f5d9dc", "row_alt": "#f8e3e6", "border": "#d3adb3", "divider": "#e7cbd0", "bar_track": "#e5c5cb", "btn_bg": "#efd0d4", "btn_hover": "#e5bfc6"}
THEMES["slate"] = {**THEMES["dark"], "bg": "#22272d", "header_bg": "#303741", "row_alt": "#292f37", "border": "#596574", "divider": "#424c59", "btn_bg": "#404b58", "btn_hover": "#526172"}
THEMES["burgundy"] = {**THEMES["dark"], "bg": "#332027", "header_bg": "#482b34", "row_alt": "#3b252d", "border": "#79525d", "divider": "#62434c", "btn_bg": "#62404b", "btn_hover": "#78515d"}
THEMES["teal"] = {**THEMES["dark"], "bg": "#112d31", "header_bg": "#1a4146", "row_alt": "#18373b", "border": "#416a6e", "divider": "#31565a", "btn_bg": "#2b5156", "btn_hover": "#39666b"}
THEMES["brown"] = {**THEMES["dark"], "bg": "#30271e", "header_bg": "#453729", "row_alt": "#392d23", "border": "#75624d", "divider": "#60503e", "btn_bg": "#5a4937", "btn_hover": "#725c45"}
THEMES["blue_light"] = {**THEMES["light"], "bg": "#e7f0fc", "header_bg": "#d9e8fa", "row_alt": "#deebfb", "border": "#aec6e4"}
THEMES["mint_light"] = {**THEMES["light"], "bg": "#e7f5eb", "header_bg": "#d7eedc", "row_alt": "#ddf1e2", "border": "#aed4b7"}
THEMES["lavender_light"] = {**THEMES["light"], "bg": "#f0eafa", "header_bg": "#e6dcf6", "row_alt": "#ebe2f8", "border": "#c5b5de"}
THEMES["neutral_light"] = {**THEMES["light"], "bg": "#eceff2", "header_bg": "#dfe4e9", "row_alt": "#e5e9ed", "border": "#b8c1ca"}
THEMES["sky_light"] = {**THEMES["light"], "bg": "#e2f3f4", "header_bg": "#d1ebed", "row_alt": "#d9eff0", "border": "#aacfd2"}
THEME_PAIRS = [("dark", "light"), ("navy", "blue_light"), ("forest", "mint_light"),
               ("violet", "lavender_light"), ("slate", "neutral_light"),
               ("burgundy", "rose"), ("teal", "sky_light"), ("brown", "sepia")]
THEME_SWATCHES = {
    "dark": "#20252f", "light": "#d5dae1", "navy": "#254c7c", "blue_light": "#9fc5f2",
    "forest": "#27633f", "mint_light": "#9cd5aa", "violet": "#5a3a78", "lavender_light": "#c3aae8",
    "slate": "#526172", "neutral_light": "#aeb9c3", "burgundy": "#773847", "rose": "#e4a0ae",
    "teal": "#246a71", "sky_light": "#8ccfd4", "brown": "#705034", "sepia": "#d9bc8e",
}
THEME_NAMES = {"dark": "深色", "light": "浅色", "navy": "海军蓝", "blue_light": "浅蓝", "forest": "森林绿", "mint_light": "浅绿", "violet": "紫色", "lavender_light": "浅紫", "slate": "石板灰", "neutral_light": "浅灰", "burgundy": "酒红", "rose": "玫瑰粉", "teal": "深青", "sky_light": "浅青", "brown": "深棕", "sepia": "暖米色"}


def enable_dpi_awareness() -> None:
    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI aware
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def _get_cursor_pos() -> tuple[int, int]:
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def _get_work_area(x: int, y: int) -> tuple[int, int, int, int]:
    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
    try:
        user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
        user32.MonitorFromPoint.restype = wt.HANDLE
        user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MonitorInfo)]
        user32.GetMonitorInfoW.restype = wt.BOOL
        monitor = user32.MonitorFromPoint(wt.POINT(x, y), 2)
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(info)
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            r = info.rcWork
            return r.left, r.top, r.right, r.bottom
    except (OSError, AttributeError):
        pass
    rect = wt.RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, 1920, 1040


def _dpi_for_point(x: int, y: int) -> int:
    """Get the effective Windows DPI of the display containing the tray icon."""
    try:
        user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
        user32.MonitorFromPoint.restype = wt.HANDLE
        monitor = user32.MonitorFromPoint(wt.POINT(x, y), 2)
        shcore = ctypes.WinDLL("shcore")
        shcore.GetDpiForMonitor.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.POINTER(wt.UINT), ctypes.POINTER(wt.UINT)]
        shcore.GetDpiForMonitor.restype = ctypes.c_long
        dpi_x, dpi_y = wt.UINT(), wt.UINT()
        if monitor and shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0 and dpi_x.value:
            return dpi_x.value
    except (OSError, AttributeError):
        pass
    return 96


def _scaled_px(value: int, dpi: int) -> int:
    return max(1, round(value * dpi / 96)) if value else 0


def _panel_position(x: int, y: int, width: int, height: int,
                    area: tuple[int, int, int, int], dpi: int = 96) -> tuple[int, int]:
    left, top, right, bottom = area
    margin, gap = _scaled_px(8, dpi), _scaled_px(24, dpi)
    px = max(left + margin, min(x - width // 2, right - width - margin))
    above = min(y - height - gap, bottom - height - margin)
    below = max(y + gap, top + margin)
    if above >= top + margin:
        return px, above
    if below + height <= bottom - margin:
        return px, below
    py = max(top + margin, min(y - height // 2, bottom - height - margin))
    if x - width - gap >= left + margin:
        return x - width - gap, py
    if x + gap + width <= right - margin:
        return x + gap, py
    return px, py


def _format_reset_short(reset_epoch: int | None, has_bucket: bool, empty_label: str = "--", no_timer_label: str = "未计时") -> str:
    if not has_bucket:
        return empty_label
    if not reset_epoch:
        return no_timer_label
    now = datetime.now()
    dt = datetime.fromtimestamp(reset_epoch)
    diff = reset_epoch - int(time.time())
    if diff <= 0:
        return "即将重置"
    hhmm = dt.strftime("%H:%M")
    if dt.date() == now.date():
        return f"今天 {hhmm}"
    return f"{dt.month}/{dt.day} {hhmm}"


def _format_pct(bucket: dict[str, Any] | None, show_used: bool) -> str:
    if not bucket or bucket.get("remaining_percent") is None:
        return "--"
    val = bucket["used_percent"] if show_used else bucket["remaining_percent"]
    if abs(val - round(val)) < 0.05:
        return f"{round(val)}%"
    return f"{val:.1f}%"


def _remaining_bar(bucket: dict[str, Any] | None) -> tuple[float, str] | None:
    if not bucket or bucket.get("remaining_percent") is None:
        return None
    pct = max(0.0, min(100.0, float(bucket["remaining_percent"])))
    red, amber, green = (223, 86, 88), (224, 168, 73), (58, 174, 101)
    start, end, fraction = (red, amber, pct / 50) if pct <= 50 else (amber, green, (pct - 50) / 50)
    rgb = [int(a + (b - a) * fraction + 0.5) for a, b in zip(start, end)]
    return pct, "#" + "".join(f"{channel:02x}" for channel in rgb)


def _display_bar(bucket: dict[str, Any] | None, show_used: bool) -> tuple[float, str] | None:
    remaining = _remaining_bar(bucket)
    if remaining is None:
        return None
    pct, color = remaining
    return (100 - pct if show_used else pct), color


def _build_rows(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    settings = snapshot.get("settings") or {}
    show_used = bool(settings.get("show_used_percent", False))
    show_personal = bool(settings.get("show_personal_workspace", False))

    rows: list[dict[str, Any]] = []

    ag = snapshot.get("antigravity") or {}
    if ag.get("ok"):
        g5 = ag.get("gemini_5h")
        gw = ag.get("gemini_weekly")
        rows.append(
            {
                "name": "Antigravity · Gemini" + (" (模型)" if g5 and g5.get("source") == "models_fallback" else ""),
                "is_gemini": True,
                "s5_pct": _format_pct(g5, show_used),
                "s5_reset": _format_reset_short(g5.get("reset_at") if g5 else None, g5 is not None),
                "s5_bucket": g5,
                "wk_pct": _format_pct(gw, show_used),
                "wk_reset": _format_reset_short(
                    gw.get("reset_at") if gw else None, gw is not None, empty_label="未下发"
                ),
                "wk_bucket": gw,
            }
        )
        t5 = ag.get("third_party_5h")
        tw = ag.get("third_party_weekly")
        rows.append(
            {
                "name": "Antigravity · C+G" + (" (模型)" if t5 and t5.get("source") == "models_fallback" else ""),
                "is_gemini": False,
                "s5_pct": _format_pct(t5, show_used),
                "s5_reset": _format_reset_short(t5.get("reset_at") if t5 else None, t5 is not None, no_timer_label="计时未开始"),
                "s5_bucket": t5,
                "wk_pct": _format_pct(tw, show_used),
                "wk_reset": _format_reset_short(tw.get("reset_at") if tw else None, tw is not None, no_timer_label="计时未开始"),
                "wk_bucket": tw,
            }
        )
    else:
        rows.append(
            {
                "name": "Antigravity",
                "is_gemini": True,
                "s5_pct": "异常",
                "s5_reset": "--",
                "s5_bucket": None,
                "wk_pct": "--",
                "wk_reset": "--",
                "wk_bucket": None,
            }
        )

    codex = snapshot.get("codex") or {}
    recommended_id = (codex.get("recommendation") or {}).get("account_id")
    for ws in codex.get("workspaces") or []:
        if not show_personal and ws.get("structure") == "personal":
            continue
        name = ws.get("name") or "Codex"
        is_current = bool(ws.get("is_primary"))
        is_recommended = bool(recommended_id and ws.get("account_id") == recommended_id)
        tags = ("[当前]" if is_current else "") + ("[推荐]" if is_recommended else "")
        if tags:
            name = f"{tags} {name}"
        if not ws.get("bound"):
            rows.append(
                {
                    "name": name,
                    "is_current": is_current,
                    "is_recommended": is_recommended,
                    "is_gemini": False,
                    "s5_pct": "未绑定",
                    "s5_reset": "--",
                    "s5_bucket": None,
                    "wk_pct": "--",
                    "wk_reset": "--",
                    "wk_bucket": None,
                }
            )
            continue
        u = ws.get("usage") or {}
        if not u.get("ok"):
            rows.append(
                {
                    "name": name,
                    "is_current": is_current,
                    "is_recommended": is_recommended,
                    "is_gemini": False,
                    "s5_pct": "失败",
                    "s5_reset": "--",
                    "s5_bucket": None,
                    "wk_pct": "--",
                    "wk_reset": "--",
                    "wk_bucket": None,
                }
            )
            continue
        s5 = u.get("session_5h")
        wk = u.get("weekly")
        details = u.get("reset_credit_details")
        count = u.get("reset_credits") or 0
        expiries = [c["expires_at"] for c in details or [] if isinstance(c.get("expires_at"), (int, float)) and c["expires_at"] > time.time()]
        if expiries:
            credit_expiry = _format_reset_short(min(expiries), True)
            if len(details) < count or any(not c.get("expiry_known") for c in details):
                credit_expiry += "*"
        elif count and details is None:
            credit_expiry = "明细未知"
        elif count and len(details) < count:
            credit_expiry = "明细不全"
        elif count and any(not c.get("expiry_known") for c in details):
            credit_expiry = "有效期未知"
        elif count and details and all(c.get("expiry_known") and c.get("expires_at") is None for c in details):
            credit_expiry = "无期限"
        else:
            credit_expiry = "--"
        rows.append(
            {
                "name": name,
                "is_current": is_current,
                "is_recommended": is_recommended,
                "is_gemini": False,
                "s5_pct": _format_pct(s5, show_used),
                "s5_reset": _format_reset_short(s5.get("reset_at") if s5 else None, s5 is not None),
                "s5_bucket": s5,
                "wk_pct": _format_pct(wk, show_used),
                "wk_reset": _format_reset_short(wk.get("reset_at") if wk else None, wk is not None),
                "wk_bucket": wk,
                "credit_expiry": credit_expiry,
            }
        )

    return rows


class MiniHoverPanel:
    """Thread-safe borderless Tk hover card driven via an event queue."""

    def __init__(
        self,
        get_snapshot: Callable[[], dict[str, Any]],
        on_open_full: Callable[[], None],
        on_refresh: Callable[[], None],
        on_context_menu: Callable[[], None],
        on_theme_change: Callable[[str], Any],
        on_mode_change: Callable[[bool], Any],
    ) -> None:
        self._get_snapshot = get_snapshot
        self._on_open_full = on_open_full
        self._on_refresh = on_refresh
        self._on_context_menu = on_context_menu
        self._on_theme_change = on_theme_change
        self._on_mode_change = on_mode_change
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()

        self._visible = False
        self._anchor_pos: tuple[int, int] = (0, 0)
        self._last_hover_ts: float = 0.0
        self._pending_show_job: str | None = None
        self._leave_since: float | None = None
        self._theme_choices_open = False
        self._theme_menu = None
        self._theme_menu_rect = None
        self._theme_menu_closed_at = 0.0
        self._dpi = 96

        enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.title("AI 用量速览")
        self.root.bind_all("<Button-3>", lambda _event: self._on_context_menu())

        self._apply_noactivate_style()

        self._outer = tk.Frame(self.root, bd=1, relief="solid")
        self._outer.pack(fill="both", expand=True)

        self._content_frame = tk.Frame(self._outer)
        self._content_frame.pack(fill="both", expand=True)

        self.root.after(40, self._poll_queue)

    def _apply_noactivate_style(self) -> None:
        try:
            self.root.update_idletasks()
            hwnd = self.root.winfo_id()
            # Walk up to top-level HWND
            parent = ctypes.windll.user32.GetParent(hwnd)
            target = parent if parent else hwnd
            style = ctypes.windll.user32.GetWindowLongW(target, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                target, GWL_EXSTYLE, style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            )
        except Exception:
            pass

    # --- Thread-safe external API ---

    def notify_tray_hover(self, x: int, y: int) -> None:
        self._queue.put(("hover", (x, y)))

    def notify_toggle(self, x: int, y: int) -> None:
        self._queue.put(("toggle", (x, y)))

    def notify_mouse_down(self, x: int, y: int) -> None:
        self._queue.put(("mouse_down", (x, y)))

    def notify_hide(self) -> None:
        self._queue.put(("hide", None))

    def notify_data_updated(self) -> None:
        self._queue.put(("refresh_view", None))

    def notify_quit(self) -> None:
        self._queue.put(("quit", None))

    def run_mainloop(self) -> None:
        self.root.mainloop()

    # --- Tk-thread internals ---

    def _poll_queue(self) -> None:
        try:
            while True:
                event, payload = self._queue.get_nowait()
                if event == "hover":
                    x, y = payload
                    self._anchor_pos = (x, y)
                    self._last_hover_ts = time.time()
                    self._leave_since = None
                    if not self._visible and self._pending_show_job is None:
                        self._pending_show_job = self.root.after(160, self._maybe_show)
                elif event == "toggle":
                    self._cancel_pending_show()
                    if self._visible:
                        self._hide_now()
                    else:
                        self._anchor_pos = payload
                        self._show_at(*payload)
                elif event == "hide":
                    self._cancel_pending_show()
                    self._hide_now()
                elif event == "mouse_down" and self._visible:
                    x, y = payload
                    left, top = self.root.winfo_rootx(), self.root.winfo_rooty()
                    inside = left <= x < left + self.root.winfo_width() and top <= y < top + self.root.winfo_height()
                    menu_rect = getattr(self, "_theme_menu_rect", None)
                    menu_open = bool(getattr(self, "_theme_choices_open", False))
                    recent_close = time.monotonic() - getattr(self, "_theme_menu_closed_at", 0.0) < 0.5
                    inside_menu = bool(menu_rect and (menu_open or recent_close) and menu_rect[0] <= x < menu_rect[2] and menu_rect[1] <= y < menu_rect[3])
                    ax, ay = self._anchor_pos
                    tolerance = _scaled_px(12, getattr(self, "_dpi", 96))
                    on_tray_icon = abs(x - ax) <= tolerance and abs(y - ay) <= tolerance
                    if not inside and not inside_menu and not on_tray_icon:
                        self._hide_now()
                elif event == "refresh_view":
                    if self._visible:
                        self._render()
                elif event == "quit":
                    self.root.destroy()
                    return
        except queue.Empty:
            pass
        self.root.after(40, self._poll_queue)

    def _cancel_pending_show(self) -> None:
        if self._pending_show_job is not None:
            try:
                self.root.after_cancel(self._pending_show_job)
            except Exception:
                pass
            self._pending_show_job = None

    def _maybe_show(self) -> None:
        self._pending_show_job = None
        cx, cy = _get_cursor_pos()
        ax, ay = self._anchor_pos
        if abs(cx - ax) <= 36 and abs(cy - ay) <= 36:
            self._show_at(ax, ay)

    def _show_at(self, anchor_x: int, anchor_y: int) -> None:
        self._dpi = _dpi_for_point(anchor_x, anchor_y)
        self.root.tk.call("tk", "scaling", self._dpi / 72.0)
        self._render()
        self.root.update_idletasks()
        w = self.root.winfo_reqwidth()
        h = self.root.winfo_reqheight()
        x, y = _panel_position(anchor_x, anchor_y, w, h, _get_work_area(anchor_x, anchor_y), self._dpi)
        self.root.geometry(f"{w}x{h}{x:+d}{y:+d}")
        self.root.deiconify()
        self._apply_noactivate_style()
        self.root.update_idletasks()
        hwnd = self.root.winfo_id()
        parent = user32.GetParent(hwnd)
        user32.SetWindowPos(parent or hwnd, wt.HWND(-1), x, y, 0, 0, 0x0001 | 0x0010)
        self.root.lift()
        self._visible = True
        self._leave_since = None

    def _hide_now(self) -> None:
        if self._visible:
            self._close_theme_menu()
            self.root.withdraw()
            self._visible = False
            self._leave_since = None
            self._theme_choices_open = False

    def _close_theme_menu(self) -> None:
        if self._theme_menu is not None:
            self._theme_menu.destroy()
            self._theme_menu = None
            self._theme_menu_closed_at = time.monotonic()
        self._theme_choices_open = False

    def _open_theme_menu(self, button: tk.Widget, current: str, palette: dict[str, str]) -> None:
        if self._theme_choices_open:
            self._close_theme_menu()
            return
        px = lambda value: _scaled_px(value, self._dpi)
        menu = tk.Toplevel(self.root)
        menu.withdraw()
        menu.overrideredirect(True)
        menu.attributes("-topmost", True)
        menu.configure(bg=palette["border"])
        container = tk.Frame(menu, bg=palette["header_bg"], padx=px(6), pady=px(6))
        container.pack(padx=px(1), pady=px(1))
        for row, pair in enumerate(THEME_PAIRS):
            for col, theme_id in enumerate(pair):
                colors = THEMES[theme_id]
                square = tk.Canvas(container, width=px(28), height=px(28), bg=palette["header_bg"],
                                   highlightthickness=0, bd=0, cursor="hand2", takefocus=True)
                square.grid(row=col, column=row, padx=px(3), pady=px(3))
                square.create_oval(px(2), px(2), px(26), px(26), fill=THEME_SWATCHES[theme_id],
                                        outline=palette["text"] if theme_id == current else colors["border"],
                                        width=px(3) if theme_id == current else px(1))
                def choose(_event: Any, selected: str = theme_id) -> None:
                    self._close_theme_menu()
                    self._on_theme_change(selected)
                    self._show_at(*self._anchor_pos)
                square.bind("<Button-1>", choose)
                square.bind("<Return>", choose)
        menu.bind("<Escape>", lambda _event: self._close_theme_menu())
        menu.update_idletasks()
        w, h = menu.winfo_reqwidth(), menu.winfo_reqheight()
        left, top, right, bottom = _get_work_area(*self._anchor_pos)
        x = max(left, min(button.winfo_rootx(), right - w))
        y = button.winfo_rooty() + button.winfo_height()
        if y + h > bottom:
            y = max(top, button.winfo_rooty() - h)
        menu.geometry(f"{w}x{h}{x:+d}{y:+d}")
        menu.deiconify()
        menu.update_idletasks()
        hwnd = menu.winfo_id()
        parent = user32.GetParent(hwnd)
        user32.SetWindowPos(parent or hwnd, wt.HWND(-1), x, y, 0, 0, 0x0001 | 0x0010)
        menu.lift()
        self._theme_menu, self._theme_choices_open = menu, True
        self._theme_menu_rect = (x, y, x + w, y + h)

    def _render(self) -> None:
        px = lambda value: _scaled_px(value, self._dpi)
        snap = self._get_snapshot()
        settings = snap.get("settings") or {}
        theme_name = settings.get("theme") if settings.get("theme") in THEMES else "dark"
        pal = THEMES[theme_name]

        self.root.configure(bg=pal["border"])
        self._outer.configure(bg=pal["border"], bd=1)
        self._content_frame.configure(bg=pal["bg"])

        for child in self._content_frame.winfo_children():
            child.destroy()

        # Header bar
        header = tk.Frame(self._content_frame, bg=pal["header_bg"], padx=px(12), pady=px(8))
        header.pack(fill="x")

        updated_at = snap.get("updated_at")
        ts_str = datetime.fromtimestamp(updated_at).strftime("%Y-%m-%d %H:%M:%S") if updated_at else "加载中…"
        title_lbl = tk.Label(
            header,
            text=f"AI 用量速览 v{VERSION}",
            bg=pal["header_bg"],
            fg=pal["text"],
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        title_lbl.pack(side="left")

        time_lbl = tk.Label(
            header,
            text=f"  {ts_str}",
            bg=pal["header_bg"],
            fg=pal["muted"],
            font=("Consolas", 8),
        )
        time_lbl.pack(side="left")

        def _make_btn(parent: tk.Widget, text: str, cmd: Callable[[], None]) -> tk.Label:
            lbl = tk.Label(
                parent,
                text=text,
                bg=pal["btn_bg"],
                fg=pal["btn_fg"],
                font=("Microsoft YaHei UI", 8),
                padx=px(7),
                pady=px(2),
                cursor="hand2",
            )
            lbl.bind("<Enter>", lambda _e: lbl.configure(bg=pal["btn_hover"]))
            lbl.bind("<Leave>", lambda _e: lbl.configure(bg=pal["btn_bg"]))
            lbl.bind("<Button-1>", lambda _e: cmd())
            return lbl

        def _open_full() -> None:
            self._hide_now()
            self._on_open_full()

        btn_full = _make_btn(header, "完整面板", _open_full)
        btn_full.pack(side="right", padx=(px(6), 0))

        btn_ref = _make_btn(header, "刷新", self._on_refresh)
        btn_ref.pack(side="right")

        btn_theme = _make_btn(header, "主题 ▾", lambda: self._open_theme_menu(btn_theme, theme_name, pal))
        btn_theme.pack(side="right", padx=(0, px(6)))

        def _toggle_mode() -> None:
            self._on_mode_change(not bool(settings.get("show_used_percent")))
            self._show_at(*self._anchor_pos)

        btn_mode = _make_btn(header, "显示：已用 ↻" if settings.get("show_used_percent") else "显示：剩余 ↻", _toggle_mode)
        btn_mode.pack(side="right", padx=(0, px(6)))

        # Divider
        tk.Frame(self._content_frame, bg=pal["divider"], height=px(1)).pack(fill="x")

        # Table container
        table = tk.Frame(self._content_frame, bg=pal["bg"], padx=px(12), pady=px(8))
        table.pack(fill="both", expand=True)

        headers = [
            ("账号 / 空间", "w", 0, (0, 14)),
            ("5h/模型·已用" if settings.get("show_used_percent") else "5h/模型·剩余", "e", 1, (0, 6)),
            ("重置", "w", 2, (0, 16)),
            ("周限额·已用" if settings.get("show_used_percent") else "周限额·剩余", "e", 3, (0, 6)),
            ("周重置", "w", 4, (0, 0)),
            ("最近券到期", "w", 5, (12, 0)),
        ]
        for text, anchor, col, pad in headers:
            tk.Label(
                table,
                text=text,
                bg=pal["bg"],
                fg=pal["muted"],
                font=("Microsoft YaHei UI", 8),
                anchor=anchor,
            ).grid(row=0, column=col, sticky="ew", padx=tuple(px(v) for v in pad), pady=(0, px(5)))

        rows = _build_rows(snap)
        for idx, r in enumerate(rows, start=1):
            row_bg = pal["row_alt"] if idx % 2 == 0 else pal["bg"]
            if r.get("is_current") and r.get("is_recommended"):
                row_bg = pal["row_current_recommended"]
            elif r.get("is_current"):
                row_bg = pal["row_current"]
            elif r.get("is_recommended"):
                row_bg = pal["row_recommended"]
            name_text = r["name"]
            if len(name_text) > 20:
                name_text = name_text[:19] + "…"

            c5 = (_remaining_bar(r["s5_bucket"]) or (None, pal["muted"]))[1]
            cw = (_remaining_bar(r["wk_bucket"]) or (None, pal["muted"]))[1]

            cells = [
                (name_text, pal["text"], ("Microsoft YaHei UI", 9, "bold"), "w", (0, 14)),
                (r["s5_pct"], c5, ("Consolas", 9, "bold"), "e", (0, 6)),
                (r["s5_reset"], pal["sub"], ("Microsoft YaHei UI", 8), "w", (0, 16)),
                (r["wk_pct"], cw, ("Consolas", 9, "bold"), "e", (0, 6)),
                (r["wk_reset"], pal["sub"], ("Microsoft YaHei UI", 8), "w", (0, 0)),
                (r.get("credit_expiry", "--"), pal["sub"], ("Microsoft YaHei UI", 8), "w", (12, 0)),
            ]
            for col, (txt, fg, fnt, anc, pad) in enumerate(cells):
                if col in (1, 3):
                    cell = tk.Frame(table, bg=row_bg, padx=px(2), pady=px(3))
                    cell.grid(row=idx, column=col, sticky="ew", padx=tuple(px(v) for v in pad))
                    value = _display_bar(r["s5_bucket"] if col == 1 else r["wk_bucket"], bool(settings.get("show_used_percent")))
                    tk.Label(cell, text=txt, bg=row_bg, fg=fg, font=fnt, anchor="e").pack(fill="x")
                    bar_width, bar_height = px(60), px(5)
                    bar = tk.Canvas(cell, width=bar_width, height=bar_height, bg=row_bg, highlightthickness=0, bd=0)
                    bar.pack(anchor="e")
                    bar.create_rectangle(0, 0, bar_width, bar_height, fill=pal["bar_track"], outline="")
                    if value and value[0] > 0:
                        bar.create_rectangle(0, 0, bar_width * value[0] / 100, bar_height, fill=value[1], outline="")
                    continue
                tk.Label(
                    table,
                    text=txt,
                    bg=row_bg,
                    fg=fg,
                    font=fnt,
                    anchor=anc,
                    pady=px(4),
                    padx=px(3 if col == 0 else 2),
                ).grid(row=idx, column=col, sticky="ew", padx=tuple(px(v) for v in pad))
        if any(str(row.get("credit_expiry", "")).endswith("*") for row in rows):
            tk.Label(table, text="* 仅为已知券中最早到期时间，部分有效期未知", bg=pal["bg"],
                     fg=pal["muted"], font=("Microsoft YaHei UI", 8), anchor="w").grid(
                         row=len(rows) + 1, column=0, columnspan=6, sticky="w", pady=(px(5), 0))
