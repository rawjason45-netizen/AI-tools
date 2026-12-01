"""Unified quota providers for Antigravity (Gemini + Claude/GPT) and Codex multi-workspace."""

from __future__ import annotations

import concurrent.futures
import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
PROFILES_DIR = APP_DIR / "profiles"
SETTINGS_PATH = APP_DIR / "settings.json"
DEFAULT_CODEX_AUTH = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")) / "auth.json"

ANTIGRAVITY_CRED_TARGET = "LegacyGeneric:target=gemini:antigravity"
ANTIGRAVITY_FALLBACK_VERSION = "2.36.0"
CODEX_UA = "codex-cli"
AGY_MISSING_HINT = "未检测到 agy CLI（仅安装 Antigravity 桌面端不够），请先在 PowerShell 执行 `irm https://antigravity.google/cli/install.ps1 | iex` 安装 agy，再运行 `agy` 登录。"


def _detect_antigravity_version() -> str:
    """Read ProductVersion / FileVersion from local Antigravity.exe so UA stays current."""
    exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "antigravity" / "Antigravity.exe"
    if not exe.is_file():
        return ANTIGRAVITY_FALLBACK_VERSION
    try:
        version_dll = ctypes.WinDLL("version", use_last_error=True)
        size = version_dll.GetFileVersionInfoSizeW(str(exe), None)
        if not size:
            return ANTIGRAVITY_FALLBACK_VERSION
        buf = ctypes.create_string_buffer(size)
        if not version_dll.GetFileVersionInfoW(str(exe), 0, size, buf):
            return ANTIGRAVITY_FALLBACK_VERSION

        class VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ("dwSignature", wt.DWORD),
                ("dwStrucVersion", wt.DWORD),
                ("dwFileVersionMS", wt.DWORD),
                ("dwFileVersionLS", wt.DWORD),
                ("dwProductVersionMS", wt.DWORD),
                ("dwProductVersionLS", wt.DWORD),
                ("dwFileFlagsMask", wt.DWORD),
                ("dwFileFlags", wt.DWORD),
                ("dwFileOS", wt.DWORD),
                ("dwFileType", wt.DWORD),
                ("dwFileSubtype", wt.DWORD),
                ("dwFileDateMS", wt.DWORD),
                ("dwFileDateLS", wt.DWORD),
            ]

        p_info = ctypes.c_void_p()
        length = wt.UINT()
        if version_dll.VerQueryValueW(buf, "\\", ctypes.byref(p_info), ctypes.byref(length)) and p_info.value:
            info = ctypes.cast(p_info, ctypes.POINTER(VS_FIXEDFILEINFO)).contents
            major = (info.dwProductVersionMS >> 16) & 0xFFFF
            minor = info.dwProductVersionMS & 0xFFFF
            patch = (info.dwProductVersionLS >> 16) & 0xFFFF
            if major > 0:
                return f"{major}.{minor}.{patch}"
    except Exception:
        pass
    return ANTIGRAVITY_FALLBACK_VERSION


def get_antigravity_user_agent() -> str:
    return f"antigravity/hub/{_detect_antigravity_version()} windows/amd64"

DEFAULT_SETTINGS: dict[str, Any] = {
    "refresh_interval_seconds": 60,
    "show_used_percent": False,
    "show_personal_workspace": False,
    "theme": "dark",
    "hidden_workspaces": [],
}

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULT_SETTINGS)
    if SETTINGS_PATH.exists():
        try:
            saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                data.update(saved)
        except Exception:
            pass
    return data


def save_settings(updates: dict[str, Any]) -> dict[str, Any]:
    data = load_settings()
    for key in DEFAULT_SETTINGS:
        if key in updates:
            data[key] = updates[key]
    SETTINGS_PATH.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return data


def _parse_iso_to_epoch(value: str | None) -> int | None:
    if not value or not isinstance(value, str):
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception:
        return None


def _http_json(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any] | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    data = None
    method = "GET"
    req_headers = dict(headers)
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        method = "POST"
        req_headers.setdefault("Content-Type", "application/json")
    req_headers.setdefault("Accept", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# Antigravity (Windows Credential Manager + agy CLI refresh + dual API fetch)
# ---------------------------------------------------------------------------


class _CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wt.DWORD),
        ("Type", wt.DWORD),
        ("TargetName", wt.LPWSTR),
        ("Comment", wt.LPWSTR),
        ("LastWritten", wt.FILETIME),
        ("CredentialBlobSize", wt.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
        ("Persist", wt.DWORD),
        ("AttributeCount", wt.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wt.LPWSTR),
        ("UserName", wt.LPWSTR),
    ]


def find_agy_executable() -> Path | None:
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates = [
        local_app / "agy" / "bin" / "agy.exe",
        APP_DIR.parent / "Antigravity-CLI" / "agy.exe",
    ]
    which = shutil.which("agy")
    if which:
        candidates.insert(0, Path(which))
    for path in candidates:
        if path and path.is_file():
            return path
    return None


def _read_antigravity_credential() -> dict[str, Any]:
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.CredReadW.argtypes = [
        wt.LPCWSTR,
        wt.DWORD,
        wt.DWORD,
        ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)),
    ]
    advapi32.CredReadW.restype = wt.BOOL
    advapi32.CredFree.argtypes = [ctypes.c_void_p]

    pcred = ctypes.POINTER(_CREDENTIALW)()
    ok = advapi32.CredReadW(ANTIGRAVITY_CRED_TARGET, 1, 0, ctypes.byref(pcred))
    if not ok:
        raise RuntimeError(
            f"未找到 Antigravity 凭据（错误码 {ctypes.get_last_error()}），请先登录 Antigravity 或运行 agy。"
        )
    try:
        cred = pcred.contents
        blob = bytes((cred.CredentialBlob[i] & 0xFF) for i in range(cred.CredentialBlobSize))
    finally:
        advapi32.CredFree(pcred)
    return json.loads(blob.decode("utf-8"))


def _refresh_antigravity_via_agy() -> bool:
    agy = find_agy_executable()
    if not agy:
        return False
    env = dict(os.environ)
    env["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"
    try:
        res = subprocess.run(
            [str(agy), "models"],
            capture_output=True,
            text=True,
            timeout=25,
            env=env,
            creationflags=_CREATE_NO_WINDOW,
        )
        return res.returncode == 0
    except Exception:
        return False


def _normalize_plan_name(code_assist: dict[str, Any]) -> str:
    paid = code_assist.get("paidTier") or {}
    paid_name = paid.get("name")
    if isinstance(paid_name, str) and paid_name.strip():
        return paid_name.strip()
    paid_id = paid.get("id") or ""
    if "ultra" in paid_id:
        return "Google AI Ultra"
    if "pro" in paid_id:
        return "Google AI Pro"
    if "plus" in paid_id:
        return "Google AI Plus"
    current = code_assist.get("currentTier") or {}
    return current.get("name") or "Antigravity"


def _fraction_to_bucket(
    remaining_fraction: float | None,
    reset_time: str | None,
    duration_minutes: int | None,
    source: str,
) -> dict[str, Any] | None:
    if remaining_fraction is None:
        return None
    clamped = max(0.0, min(1.0, float(remaining_fraction)))
    remaining_pct = round(clamped * 100.0, 1)
    used_pct = round((1.0 - clamped) * 100.0, 1)
    return {
        "remaining_percent": remaining_pct,
        "used_percent": used_pct,
        "reset_at": _parse_iso_to_epoch(reset_time),
        "reset_iso": reset_time,
        "duration_minutes": duration_minutes,
        "source": source,
    }


def _fetch_antigravity_once(access_token: str, email: str | None) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "User-Agent": get_antigravity_user_agent(),
    }
    code_assist = _http_json(
        "https://cloudcode-pa.googleapis.com/v1internal:loadCodeAssist",
        headers=headers,
        body={
            "metadata": {
                "ideType": "ANTIGRAVITY",
                "platform": "PLATFORM_UNSPECIFIED",
                "pluginType": "GEMINI",
            }
        },
    )
    proj = code_assist.get("cloudaicompanionProject")
    if isinstance(proj, dict):
        proj = proj.get("id") or proj.get("projectId")
    req_body = {"project": proj} if proj else {}

    errors = []
    def optional_fetch(endpoint: str) -> dict[str, Any]:
        try:
            return _http_json(
                f"https://daily-cloudcode-pa.googleapis.com/v1internal:{endpoint}",
                headers=headers, body=req_body,
            )
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise
            errors.append(f"{endpoint}: HTTP {exc.code}")
            return {}
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            errors.append(f"{endpoint}: {type(exc).__name__}")
            return {}

    summary = optional_fetch("retrieveUserQuotaSummary")
    models_resp = optional_fetch("fetchAvailableModels")
    if errors and not summary and not models_resp:
        raise RuntimeError("Antigravity 配额查询失败：" + "; ".join(errors))

    # Parse summary groups
    gemini_5h = None
    gemini_weekly = None
    third_party_5h = None
    third_party_weekly = None

    groups = (summary.get("response") or summary).get("groups") or []
    for grp in groups:
        if not isinstance(grp, dict):
            continue
        disp = (grp.get("displayName") or "").lower()
        for b in grp.get("buckets") or []:
            if not isinstance(b, dict) or b.get("disabled") is True:
                continue
            bid = (b.get("bucketId") or "").lower()
            window = (b.get("window") or "").lower()
            frac = b.get("remainingFraction")
            if frac is None and isinstance(b.get("remaining"), dict):
                frac = b["remaining"].get("remainingFraction")
            reset_t = b.get("resetTime")
            identity = f"{bid} {disp}"
            is_weekly = window == "weekly" or bid.endswith("-weekly")
            dur = 10080 if is_weekly else 300
            bucket_obj = _fraction_to_bucket(frac, reset_t, dur, "summary")
            if bucket_obj is None:
                continue

            if "gemini" in identity:
                if is_weekly:
                    if gemini_weekly is None or bucket_obj["remaining_percent"] < gemini_weekly["remaining_percent"]:
                        gemini_weekly = bucket_obj
                else:
                    if gemini_5h is None or bucket_obj["remaining_percent"] < gemini_5h["remaining_percent"]:
                        gemini_5h = bucket_obj
            elif bid.startswith("3p-") or "claude" in identity or "gpt" in identity:
                if is_weekly:
                    if third_party_weekly is None or bucket_obj["remaining_percent"] < third_party_weekly["remaining_percent"]:
                        third_party_weekly = bucket_obj
                else:
                    if third_party_5h is None or bucket_obj["remaining_percent"] < third_party_5h["remaining_percent"]:
                        third_party_5h = bucket_obj

    # Parse per-model quotaInfo from fetchAvailableModels
    model_details: list[dict[str, Any]] = []
    gemini_model_candidates: list[dict[str, Any]] = []
    third_party_model_candidates: list[dict[str, Any]] = []

    for model_id, info in sorted((models_resp.get("models") or {}).items()):
        if not isinstance(info, dict):
            continue
        qi = info.get("quotaInfo")
        if not isinstance(qi, dict) or qi.get("remainingFraction") is None:
            continue
        frac = float(qi["remainingFraction"])
        reset_t = qi.get("resetTime")
        mid_lower = model_id.lower()
        if mid_lower.startswith("tab_"):
            continue
        family = "gemini" if "gemini" in mid_lower else (
            "claude_gpt" if ("claude" in mid_lower or "gpt" in mid_lower) else "other"
        )
        item = {
            "id": model_id,
            "display_name": info.get("displayName") or model_id,
            "family": family,
            "remaining_percent": round(max(0.0, min(1.0, frac)) * 100.0, 1),
            "used_percent": round((1.0 - max(0.0, min(1.0, frac))) * 100.0, 1),
            "reset_at": _parse_iso_to_epoch(reset_t),
            "reset_iso": reset_t,
        }
        model_details.append(item)
        if family == "gemini":
            gemini_model_candidates.append(item)
        elif family == "claude_gpt":
            third_party_model_candidates.append(item)

    # Fallback: if summary did not return Gemini group, pick the tightest Gemini model quota
    if gemini_5h is None and gemini_model_candidates:
        tightest = min(gemini_model_candidates, key=lambda x: x["remaining_percent"])
        gemini_5h = _fraction_to_bucket(
            tightest["remaining_percent"] / 100.0,
            tightest["reset_iso"],
            None,
            "models_fallback",
        )
    if third_party_5h is None and third_party_model_candidates:
        tightest = min(third_party_model_candidates, key=lambda x: x["remaining_percent"])
        third_party_5h = _fraction_to_bucket(
            tightest["remaining_percent"] / 100.0,
            tightest["reset_iso"],
            None,
            "models_fallback",
        )

    if not any((gemini_5h, gemini_weekly, third_party_5h, third_party_weekly, model_details)):
        raise RuntimeError("Antigravity 未返回可识别的配额；请确认账户权限，或检查接口是否已变化。")

    # Deduplicate model display by picking representative models cleanly
    return {
        "ok": True,
        "error": None,
        "email": email,
        "plan": _normalize_plan_name(code_assist),
        "project": proj,
        "gemini_5h": gemini_5h,
        "gemini_weekly": gemini_weekly,
        "third_party_5h": third_party_5h,
        "third_party_weekly": third_party_weekly,
        "models": model_details,
        "warnings": errors,
        "fetched_at": int(time.time()),
    }


def fetch_antigravity() -> dict[str, Any]:
    try:
        cred = _read_antigravity_credential()
    except Exception as exc:
        hint = f" {AGY_MISSING_HINT}" if find_agy_executable() is None else " 请运行 agy 登录。"
        return {"ok": False, "error": str(exc) + hint, "fetched_at": int(time.time())}

    token_obj = cred.get("token") if isinstance(cred.get("token"), dict) else cred
    access_token = token_obj.get("access_token")
    expiry_epoch = _parse_iso_to_epoch(token_obj.get("expiry"))
    email = cred.get("id_token_email")

    if (not access_token or (expiry_epoch is not None and expiry_epoch <= time.time())) and find_agy_executable() is None:
        return {"ok": False, "error": AGY_MISSING_HINT, "fetched_at": int(time.time())}

    if not access_token or (expiry_epoch is not None and expiry_epoch - time.time() < 120):
        if _refresh_antigravity_via_agy():
            try:
                cred = _read_antigravity_credential()
                token_obj = cred.get("token") if isinstance(cred.get("token"), dict) else cred
                access_token = token_obj.get("access_token")
                email = cred.get("id_token_email")
            except Exception:
                pass

    if not access_token:
        return {
            "ok": False,
            "error": "Antigravity 访问令牌为空，请重新登录 Antigravity。",
            "fetched_at": int(time.time()),
        }

    try:
        return _fetch_antigravity_once(access_token, email)
    except urllib.error.HTTPError as err:
        if err.code == 401 and _refresh_antigravity_via_agy():
            try:
                cred = _read_antigravity_credential()
                token_obj = cred.get("token") if isinstance(cred.get("token"), dict) else cred
                return _fetch_antigravity_once(token_obj.get("access_token", ""), cred.get("id_token_email"))
            except Exception as retry_exc:
                return {"ok": False, "error": f"重试仍失败: {retry_exc}", "fetched_at": int(time.time())}
        hint = (AGY_MISSING_HINT if find_agy_executable() is None else "请在本机运行 agy 并登录，然后刷新；确认使用与 Antigravity 相同的 Windows 用户。") if err.code in (401, 403) else "请检查网络或稍后重试。"
        return {"ok": False, "error": f"Antigravity HTTP {err.code}。{hint}", "fetched_at": int(time.time())}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "fetched_at": int(time.time())}


# ---------------------------------------------------------------------------
# Codex multi-workspace discovery, credential matching, and quota fetching
# ---------------------------------------------------------------------------


def find_codex_executable() -> Path | None:
    local_bin = Path(os.environ.get("LOCALAPPDATA", "")) / "OpenAI" / "Codex" / "bin"
    found: list[Path] = []
    if local_bin.is_dir():
        for exe in local_bin.rglob("codex.exe"):
            if exe.is_file():
                found.append(exe)
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    which = shutil.which("codex")
    if which:
        found.append(Path(which))
    return found[0] if found else None


def _read_codex_auth_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        tokens = data.get("tokens")
        if isinstance(tokens, dict) and tokens.get("access_token"):
            return {
                "auth_path": str(path),
                "codex_home": str(path.parent),
                "access_token": tokens["access_token"],
                "account_id": tokens.get("account_id"),
                "refresh_token": tokens.get("refresh_token"),
                "last_refresh": data.get("last_refresh"),
                "is_primary": path.resolve() == DEFAULT_CODEX_AUTH.resolve(),
            }
    except Exception:
        return None
    return None


def _collect_all_codex_credentials() -> dict[str, dict[str, Any]]:
    """Return mapping account_id -> credential metadata across ~/.codex and profiles/."""
    creds_by_account: dict[str, dict[str, Any]] = {}

    # 1. Profile directories managed by Usage-Monitor
    if PROFILES_DIR.is_dir():
        for sub in sorted(PROFILES_DIR.iterdir()):
            if not sub.is_dir():
                continue
            cred = _read_codex_auth_file(sub / "auth.json")
            if cred and cred.get("account_id"):
                cred["profile_dir_name"] = sub.name
                creds_by_account[cred["account_id"]] = cred

    # 2. Primary ~/.codex/auth.json always takes precedence for its active workspace
    primary = _read_codex_auth_file(DEFAULT_CODEX_AUTH)
    if primary and primary.get("account_id"):
        primary["profile_dir_name"] = None
        creds_by_account[primary["account_id"]] = primary

    return creds_by_account


def _refresh_codex_home(codex_home: str) -> bool:
    exe = find_codex_executable()
    if not exe:
        return False
    env = dict(os.environ)
    env["CODEX_HOME"] = codex_home
    try:
        res = subprocess.run(
            [str(exe), "login", "status"],
            capture_output=True,
            text=True,
            timeout=20,
            env=env,
            creationflags=_CREATE_NO_WINDOW,
        )
        return res.returncode == 0
    except Exception:
        return False


def _discover_codex_workspaces(any_token: str) -> list[dict[str, Any]]:
    headers = {
        "Authorization": f"Bearer {any_token}",
        "User-Agent": CODEX_UA,
    }
    data = _http_json(
        "https://chatgpt.com/backend-api/accounts/check/v4-2023-04-27",
        headers=headers,
    )
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    accounts = data.get("accounts") or {}
    for aid, entry in accounts.items():
        if aid == "default" or aid in seen or not isinstance(entry, dict):
            continue
        acct = entry.get("account") or {}
        if acct.get("is_deactivated"):
            continue
        seen.add(aid)
        structure = acct.get("structure") or "workspace"
        plan = acct.get("plan_type") or "free"
        name = acct.get("name") or ("个人空间 (Personal)" if structure == "personal" else f"Workspace {aid[:8]}")
        results.append(
            {
                "account_id": aid,
                "name": name,
                "plan_type": plan,
                "structure": structure,
            }
        )
    # Sort team workspaces before personal, alphabetically by name
    results.sort(key=lambda x: (0 if x["structure"] != "personal" else 1, x["name"].lower()))
    return results


def _parse_codex_window(win: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(win, dict) or win.get("used_percent") is None:
        return None
    used = max(0.0, min(100.0, float(win["used_percent"])))
    remaining = round(100.0 - used, 1)
    reset_at = win.get("reset_at")
    if reset_at is None and win.get("reset_after_seconds") is not None:
        reset_at = int(time.time()) + int(win["reset_after_seconds"])
    dur_sec = win.get("limit_window_seconds")
    return {
        "used_percent": round(used, 1),
        "remaining_percent": remaining,
        "reset_at": int(reset_at) if reset_at is not None else None,
        "duration_minutes": int(dur_sec // 60) if dur_sec else None,
    }


def _fetch_single_codex_usage(cred: dict[str, Any]) -> dict[str, Any]:
    def _do_req(token: str, acc_id: str) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {token}",
            "ChatGPT-Account-Id": acc_id,
            "User-Agent": CODEX_UA,
        }
        return _http_json("https://chatgpt.com/backend-api/wham/usage", headers=headers)

    try:
        raw = _do_req(cred["access_token"], cred["account_id"])
    except urllib.error.HTTPError as err:
        if err.code == 401 and _refresh_codex_home(cred["codex_home"]):
            reloaded = _read_codex_auth_file(Path(cred["auth_path"]))
            if reloaded:
                raw = _do_req(reloaded["access_token"], reloaded["account_id"])
                cred = reloaded
            else:
                raise
        else:
            raise

    rl = raw.get("rate_limit") or {}
    reset_credits = raw.get("rate_limit_reset_credits") or {}
    count = reset_credits.get("available_count", 0)
    details = None
    details_error = None
    if count > 0:
        try:
            response = _http_json(
                "https://chatgpt.com/backend-api/wham/rate-limit-reset-credits",
                headers={"Authorization": f"Bearer {cred['access_token']}",
                         "ChatGPT-Account-Id": cred["account_id"], "User-Agent": CODEX_UA},
            )
            if not isinstance(response.get("credits"), list):
                raise ValueError("接口未返回重置券明细")
            details = []
            for item in response["credits"]:
                if not isinstance(item, dict) or item.get("status") != "available":
                    continue
                value = item.get("expires_at")
                expiry = _parse_iso_to_epoch(value) if isinstance(value, str) else value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
                details.append({"title": item.get("title") or "重置券",
                                "expires_at": expiry,
                                "expiry_known": "expires_at" in item and (value is None or expiry is not None)})
            details.sort(key=lambda x: (x["expires_at"] is None, x["expires_at"] or 0))
        except Exception:
            details_error = "无法获取重置券明细，请稍后刷新"
    return {
        "ok": True,
        "error": None,
        "returned_account_id": raw.get("account_id"),
        "email": raw.get("email"),
        "plan_type": raw.get("plan_type"),
        "allowed": rl.get("allowed", True),
        "limit_reached": rl.get("limit_reached", False),
        "session_5h": _parse_codex_window(rl.get("primary_window")),
        "weekly": _parse_codex_window(rl.get("secondary_window")),
        "reset_credits": count,
        "reset_credit_details": details,
        "reset_credit_details_error": details_error,
        "fetched_at": int(time.time()),
    }


def recommend_codex_workspace(workspaces: list[dict[str, Any]], show_personal: bool = False,
                              now: float | None = None) -> dict[str, Any] | None:
    """Rank comparable workspaces by their tightest remaining percent per hour to reset."""
    now = time.time() if now is None else now
    candidates = []
    for ws in workspaces:
        if not ws.get("bound") or (not show_personal and ws.get("structure") == "personal"):
            continue
        usage = ws.get("usage") or {}
        plan = str(usage.get("plan_type") or ws.get("plan_type") or "").strip().lower()
        if plan == "free":
            continue
        if not usage.get("ok") or usage.get("limit_reached") or usage.get("allowed") is False:
            continue
        scores, remaining = [], []
        for key in ("session_5h", "weekly"):
            window = usage.get(key) or {}
            pct, reset = window.get("remaining_percent"), window.get("reset_at")
            if not isinstance(pct, (int, float)) or not isinstance(reset, (int, float)) or pct <= 0 or reset <= now:
                break
            remaining.append(pct)
            scores.append(pct / max(1.0, (reset - now) / 3600.0))
        else:
            candidates.append((min(scores), min(remaining), ws))
    if not candidates:
        return None
    best = max(candidates, key=lambda x: (x[0], x[1]))[2]
    return {"account_id": best.get("account_id"), "name": best.get("name") or "Codex"}


def fetch_codex_workspaces(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = settings or load_settings()
    creds_by_account = _collect_all_codex_credentials()
    if not creds_by_account:
        return {
            "ok": False,
            "error": "未找到 ~/.codex/auth.json，请先登录 Codex CLI。",
            "workspaces": [],
            "fetched_at": int(time.time()),
        }

    # Pick primary token (or any available) to discover all joined workspaces
    primary_cred = next((c for c in creds_by_account.values() if c["is_primary"]), None)
    seed_cred = primary_cred or next(iter(creds_by_account.values()))

    discovered: list[dict[str, Any]] = []
    discovery_error: str | None = None
    try:
        discovered = _discover_codex_workspaces(seed_cred["access_token"])
    except urllib.error.HTTPError as err:
        if err.code == 401 and _refresh_codex_home(seed_cred["codex_home"]):
            creds_by_account = _collect_all_codex_credentials()
            seed_cred = next((c for c in creds_by_account.values() if c["is_primary"]), None) or next(iter(creds_by_account.values()))
            try:
                discovered = _discover_codex_workspaces(seed_cred["access_token"])
            except Exception as exc2:
                discovery_error = str(exc2)
        else:
            discovery_error = f"HTTP {err.code}: {err.reason}"
    except Exception as exc:
        discovery_error = str(exc)

    # Ensure any locally bound account_id not in discovery is still shown
    known_ids = {w["account_id"] for w in discovered}
    for aid, cred in creds_by_account.items():
        if aid not in known_ids:
            discovered.append(
                {
                    "account_id": aid,
                    "name": f"Workspace {aid[:8]}",
                    "plan_type": "team",
                    "structure": "workspace",
                }
            )

    # Concurrently query usage for every workspace that has its own token
    usage_results: dict[str, dict[str, Any]] = {}
    bound_ids = [w["account_id"] for w in discovered if w["account_id"] in creds_by_account]

    def _worker(aid: str) -> tuple[str, dict[str, Any]]:
        try:
            return aid, _fetch_single_codex_usage(creds_by_account[aid])
        except Exception as exc:
            return aid, {"ok": False, "error": str(exc), "fetched_at": int(time.time())}

    if bound_ids:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(bound_ids))) as pool:
            for aid, res in pool.map(_worker, bound_ids):
                usage_results[aid] = res

    workspaces_out: list[dict[str, Any]] = []
    for ws in discovered:
        aid = ws["account_id"]
        cred = creds_by_account.get(aid)
        usage = usage_results.get(aid)
        item = {
            "account_id": aid,
            "name": ws["name"],
            "plan_type": (usage.get("plan_type") if usage and usage.get("ok") else ws["plan_type"]),
            "structure": ws["structure"],
            "bound": cred is not None,
            "is_primary": bool(cred["is_primary"]) if cred else False,
            "profile_dir_name": cred.get("profile_dir_name") if cred else None,
            "usage": usage,
        }
        workspaces_out.append(item)

    # Order: primary first, then other bound team workspaces, then unbound team, then personal
    workspaces_out.sort(
        key=lambda w: (
            0 if w["is_primary"] else (1 if (w["bound"] and w["structure"] != "personal") else (2 if w["structure"] != "personal" else 3)),
            w["name"].lower(),
        )
    )

    return {
        "ok": True,
        "error": discovery_error,
        "codex_cli_available": find_codex_executable() is not None,
        "workspaces": workspaces_out,
        "fetched_at": int(time.time()),
    }


# ---------------------------------------------------------------------------
# Workspace interactive login manager (codex login in isolated CODEX_HOME)
# ---------------------------------------------------------------------------


class WorkspaceBindManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: dict[str, Any] | None = None

    def status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._active) if self._active else {"state": "idle"}

    def start_bind(self, target_account_id: str | None, target_name: str | None, on_complete=None) -> dict[str, Any]:
        exe = find_codex_executable()
        if not exe:
            raise RuntimeError("未找到本机 codex.exe，无法发起登录授权。")

        with self._lock:
            if self._active and self._active.get("state") == "running":
                return dict(self._active)

            PROFILES_DIR.mkdir(parents=True, exist_ok=True)
            slot = f"ws_{target_account_id[:8]}" if target_account_id else f"ws_{int(time.time())}"
            profile_dir = PROFILES_DIR / slot
            profile_dir.mkdir(parents=True, exist_ok=True)
            # Force file-based auth storage so multiple workspaces never collide in OS keyring
            (profile_dir / "config.toml").write_text(
                'cli_auth_credentials_store = "file"\n', encoding="utf-8"
            )
            auth_file = profile_dir / "auth.json"
            if auth_file.exists():
                try:
                    auth_file.unlink()
                except Exception:
                    pass

            state = {
                "state": "running",
                "target_account_id": target_account_id,
                "target_name": target_name or "新工作空间",
                "profile_dir": str(profile_dir),
                "started_at": int(time.time()),
                "message": f"已在浏览器打开登录页，请选择工作空间「{target_name or '目标工作空间'}」并完成授权…",
            }
            self._active = state

        def _run() -> None:
            env = dict(os.environ)
            env["CODEX_HOME"] = str(profile_dir)
            try:
                proc = subprocess.run(
                    [str(exe), "login"],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    env=env,
                    creationflags=_CREATE_NO_WINDOW,
                )
                cred = _read_codex_auth_file(profile_dir / "auth.json")
                if proc.returncode == 0 and cred and cred.get("account_id"):
                    actual_id = cred["account_id"]
                    # Rename directory to match actual account_id so re-binding never leaves duplicates
                    canonical_dir = PROFILES_DIR / f"ws_{actual_id[:12]}"
                    if canonical_dir.resolve() != profile_dir.resolve():
                        if canonical_dir.exists():
                            shutil.rmtree(canonical_dir, ignore_errors=True)
                        try:
                            profile_dir.rename(canonical_dir)
                        except Exception:
                            pass

                    msg = "工作空间授权成功！"
                    if target_account_id and actual_id != target_account_id:
                        msg = "授权成功！检测到你在浏览器选择了另一个工作空间，已自动匹配到对应卡片。"
                    if on_complete:
                        try:
                            on_complete()
                        except Exception:
                            pass
                    with self._lock:
                        self._active = {
                            "state": "success",
                            "target_account_id": target_account_id,
                            "actual_account_id": actual_id,
                            "target_name": target_name,
                            "message": msg,
                            "finished_at": int(time.time()),
                        }
                else:
                    err_text = (proc.stderr or proc.stdout or "登录未完成或已取消").strip()
                    with self._lock:
                        self._active = {
                            "state": "error",
                            "target_account_id": target_account_id,
                            "target_name": target_name,
                            "message": f"授权失败：{err_text[:200]}",
                            "finished_at": int(time.time()),
                        }
            except subprocess.TimeoutExpired:
                with self._lock:
                    self._active = {
                        "state": "error",
                        "target_account_id": target_account_id,
                        "target_name": target_name,
                        "message": "登录等待超时（5分钟），请重试。",
                        "finished_at": int(time.time()),
                    }
            except Exception as exc:
                with self._lock:
                    self._active = {
                        "state": "error",
                        "target_account_id": target_account_id,
                        "target_name": target_name,
                        "message": f"启动登录失败：{exc}",
                        "finished_at": int(time.time()),
                    }

        threading.Thread(target=_run, daemon=True).start()
        return dict(state)


def unbind_workspace(account_id: str) -> bool:
    if not PROFILES_DIR.is_dir():
        return False
    removed = False
    for sub in list(PROFILES_DIR.iterdir()):
        if not sub.is_dir():
            continue
        cred = _read_codex_auth_file(sub / "auth.json")
        if cred and cred.get("account_id") == account_id:
            shutil.rmtree(sub, ignore_errors=True)
            removed = True
    return removed


def fetch_all(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = settings or load_settings()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f_ag = pool.submit(fetch_antigravity)
        f_cx = pool.submit(fetch_codex_workspaces, settings)
        antigravity = f_ag.result()
        codex = f_cx.result()
    return {
        "antigravity": antigravity,
        "codex": codex,
        "settings": settings,
        "updated_at": int(time.time()),
    }
