"""Local Flask server and background polling cache for AI Usage Monitor."""

from __future__ import annotations

import logging
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, render_template, request

import autostart
import providers
from version import VERSION

APP_DIR = Path(__file__).resolve().parent
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18429


class MonitorState:
    def __init__(self, on_update: Callable[[dict[str, Any]], None] | None = None) -> None:
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._data: dict[str, Any] | None = None
        self._refreshing = False
        self._pending_refresh = False
        self._stop_event = threading.Event()
        self._on_update = on_update
        self.bind_manager = providers.WorkspaceBindManager()

    def _build_snapshot_unlocked(self) -> dict[str, Any]:
        snap = dict(self._data) if self._data else {
            "antigravity": {"ok": False, "error": "正在首次加载…"},
            "codex": {"ok": False, "error": "正在首次加载…", "workspaces": []},
            "settings": providers.load_settings(),
            "updated_at": None,
        }
        snap["refreshing"] = self._refreshing
        snap["version"] = VERSION
        return snap

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            snap = self._build_snapshot_unlocked()
        snap["bind_status"] = self.bind_manager.status()
        snap["autostart"] = autostart.is_autostart_enabled()
        codex = dict(snap.get("codex") or {})
        codex["recommendation"] = providers.recommend_codex_workspace(
            codex.get("workspaces") or [], bool((snap.get("settings") or {}).get("show_personal_workspace")))
        snap["codex"] = codex
        return snap

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        updated = providers.save_settings(updates)
        with self._lock:
            if self._data is not None:
                self._data["settings"] = updated
        return updated

    def refresh_now(self, wait_if_busy: bool = True) -> dict[str, Any]:
        with self._cond:
            if self._refreshing:
                self._pending_refresh = True
                if wait_if_busy:
                    self._cond.wait(timeout=20.0)
                return self.get_snapshot()
            self._refreshing = True

        try:
            while True:
                settings = providers.load_settings()
                fresh = providers.fetch_all(settings)
                with self._cond:
                    self._data = fresh
                    run_again = self._pending_refresh
                    self._pending_refresh = False
                if self._on_update:
                    try:
                        self._on_update(fresh)
                    except Exception:
                        pass
                if not run_again:
                    break
        finally:
            with self._cond:
                self._refreshing = False
                self._pending_refresh = False
                self._cond.notify_all()
        return self.get_snapshot()

    def start_background_loop(self) -> None:
        def _loop() -> None:
            while not self._stop_event.is_set():
                try:
                    self.refresh_now()
                except Exception:
                    pass
                interval = int(providers.load_settings().get("refresh_interval_seconds", 60))
                interval = max(15, min(3600, interval))
                self._stop_event.wait(interval)

        threading.Thread(target=_loop, daemon=True, name="usage-poller").start()

    def stop(self) -> None:
        self._stop_event.set()


def create_app(state: MonitorState) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(APP_DIR / "templates"),
    )
    app.config["JSON_AS_ASCII"] = False
    csrf_token = secrets.token_urlsafe(32)

    @app.before_request
    def protect_local_service():
        # Reject DNS rebinding, cross-origin requests and unauthenticated mutations.
        if request.host != f"{DEFAULT_HOST}:{DEFAULT_PORT}":
            return "Invalid host", 403
        origin = request.headers.get("Origin")
        if origin and origin != f"http://{DEFAULT_HOST}:{DEFAULT_PORT}":
            return "Invalid origin", 403
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if not secrets.compare_digest(request.headers.get("X-Monitor-Token", ""), csrf_token):
                return "Invalid request token", 403

    # Keep Flask request logs quiet for background tray usage
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    @app.route("/")
    def index():
        response = app.make_response(render_template("index.html", csrf_token=csrf_token))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/api/status")
    def api_status():
        return jsonify(state.get_snapshot())

    @app.route("/api/refresh", methods=["POST"])
    def api_refresh():
        return jsonify(state.refresh_now())

    @app.route("/api/codex/bind", methods=["POST"])
    def api_codex_bind():
        payload = request.get_json(silent=True) or {}
        account_id = payload.get("account_id")
        name = payload.get("name")
        try:
            status = state.bind_manager.start_bind(
                target_account_id=account_id,
                target_name=name,
                on_complete=lambda: state.refresh_now(wait_if_busy=True),
            )
            return jsonify({"ok": True, "bind_status": status})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.route("/api/codex/unbind", methods=["POST"])
    def api_codex_unbind():
        payload = request.get_json(silent=True) or {}
        account_id = payload.get("account_id")
        if not account_id:
            return jsonify({"ok": False, "error": "缺少 account_id"}), 400
        removed = providers.unbind_workspace(account_id)
        snap = state.refresh_now()
        return jsonify({"ok": True, "removed": removed, "snapshot": snap})

    @app.route("/api/settings", methods=["POST"])
    def api_settings():
        payload = request.get_json(silent=True) or {}
        updated = state.update_settings(payload)
        return jsonify({"ok": True, "settings": updated})

    @app.route("/api/autostart", methods=["POST"])
    def api_autostart():
        payload = request.get_json(silent=True) or {}
        enabled = bool(payload.get("enabled", False))
        actual = autostart.set_autostart(enabled)
        return jsonify({"ok": True, "autostart": actual})

    return app


def start_server_thread(
    state: MonitorState, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT
) -> threading.Thread:
    app = create_app(state)

    def _serve() -> None:
        app.run(host=host, port=port, debug=False, use_reloader=False, threaded=True)

    t = threading.Thread(target=_serve, daemon=True, name="flask-server")
    t.start()
    return t


if __name__ == "__main__":
    st = MonitorState()
    st.start_background_loop()
    app = create_app(st)
    print(f"AI Usage Monitor running at http://{DEFAULT_HOST}:{DEFAULT_PORT}")
    app.run(host=DEFAULT_HOST, port=DEFAULT_PORT, debug=False, use_reloader=False, threaded=True)
