#!/usr/bin/env python3
"""Windowless native desktop app launcher & Windows shortcut installer for AI Team Hub."""

from __future__ import annotations

import ctypes
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import traceback
import webbrowser
from pathlib import Path
from typing import Any

from ai_team_hub import __version__, core

DEFAULT_APP_PORT = 8765
DEFAULT_SHORTCUT_NAME = "AI Team Hub.lnk"


def ensure_stdio_for_windowless() -> None:
    """Bind missing stdio handles to os.devnull when running under Windows pythonw.exe."""
    if sys.stdin is None:
        sys.stdin = open(os.devnull, "r", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def icon_ico_path() -> Path:
    return core.resource_path("ui") / "app_icon.ico"


def find_app_browser() -> str | None:
    """Locate a Chromium-based browser supporting standalone --app mode (Chrome preferred, then Edge)."""
    candidates = [
        os.environ.get("AI_TEAM_HUB_BROWSER"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        shutil.which("msedge"),
        shutil.which("chromium"),
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return str(Path(path))
    return None


def build_app_browser_cmd(
    browser_exe: str,
    url: str,
    profile_dir: Path,
    *,
    width: int = 1440,
    height: int = 920,
) -> list[str]:
    return [
        browser_exe,
        f"--app={url}",
        f"--user-data-dir={profile_dir}",
        f"--window-size={width},{height}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=TranslateUI",
    ]


def _state_file() -> Path:
    core.HUB_DATA_ROOT.mkdir(parents=True, exist_ok=True)
    return core.HUB_DATA_ROOT / "desktop_app.json"


def _profile_dir() -> Path:
    p = core.HUB_DATA_ROOT / "desktop_profile"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _port_in_use(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.2):
            return True
    except OSError:
        return False


def is_hub_server_alive(port: int, *, host: str = "127.0.0.1", timeout: float = 0.6) -> bool:
    """Reuse only this version of the cockpit, directly on the probed port."""
    if not 0 < port <= 65535:
        return False
    # Bypass system proxies and redirects so another listener cannot be mistaken for the Hub.
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request("GET", "/api/health")
        with conn.getresponse() as resp:
            if resp.status != 200:
                return False
            payload = resp.read(4097)
            if len(payload) > 4096:
                return False
            doc = json.loads(payload.decode("utf-8"))
            return (
                isinstance(doc, dict)
                and doc.get("ok") is True
                and doc.get("app") == "ai-team-hub"
                and doc.get("version") == __version__
            )
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        conn.close()


def _detect_running_port(preferred_port: int, *, host: str = "127.0.0.1") -> int | None:
    st_path = _state_file()
    try:
        st = json.loads(st_path.read_text(encoding="utf-8"))
        saved_port = int(st.get("port") or 0) if isinstance(st, dict) else 0
    except (OSError, ValueError, TypeError, OverflowError):
        saved_port = 0  # Discovery is still possible if the previous launch left no usable port.
    for port in dict.fromkeys((saved_port, preferred_port)):
        if port > 0 and is_hub_server_alive(port, host=host):
            return port
    return None


def _bind_app_server(*, host: str = "127.0.0.1", preferred_port: int = DEFAULT_APP_PORT):
    from ai_team_hub import server

    if preferred_port > 0 and not _port_in_use(host, preferred_port):
        try:
            return server.build_server(host=host, port=preferred_port)
        except OSError:
            pass
    return server.build_server(host=host, port=0)


def _spawn_app_window(url: str, profile_dir: Path, *, width: int = 1440, height: int = 920) -> subprocess.Popen | None:
    browser = find_app_browser()
    if not browser:
        webbrowser.open(url)
        return None
    profile_dir.mkdir(parents=True, exist_ok=True)
    cmd = build_app_browser_cmd(browser, url, profile_dir, width=width, height=height)
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return subprocess.Popen(cmd, **kwargs)


def _show_error_dialog(title: str, message: str) -> None:
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
            return
        except Exception:
            pass
    try:
        sys.stderr.write(f"{title}: {message}\n")
    except Exception:
        pass


def launch_desktop_app(
    *,
    host: str = "127.0.0.1",
    port: int = DEFAULT_APP_PORT,
    idle_seconds: int = 3600,
    width: int = 1440,
    height: int = 920,
) -> int:
    """Launch AI Team Hub Web Cockpit as a standalone windowless desktop application."""
    ensure_stdio_for_windowless()
    preferred_port = int(port) if int(port or 0) > 0 else DEFAULT_APP_PORT
    profile_dir = _profile_dir()

    try:
        live_port = _detect_running_port(preferred_port, host=host)
        if live_port is not None:
            _spawn_app_window(f"http://{host}:{live_port}/", profile_dir, width=width, height=height)
            return 0

        httpd = _bind_app_server(host=host, preferred_port=preferred_port)
        st_path = _state_file()
        try:
            httpd.timeout = 0.5
            url = f"http://{host}:{httpd.server_port}/"
            core.atomic_write_json(
                st_path,
                {
                    "schema_version": "ai_team_hub_desktop_v1",
                    "pid": os.getpid(),
                    "host": host,
                    "port": httpd.server_port,
                    "url": url,
                    "started_at": core.utc_now(),
                },
            )
            proc = _spawn_app_window(url, profile_dir, width=width, height=height)
            launched_at = time.monotonic()
            last_active = launched_at
            browser_handed_off = False
            try:
                while True:
                    httpd.handle_request()
                    now = time.monotonic()
                    if getattr(httpd, "last_active", 0.0) > last_active:
                        last_active = httpd.last_active
                    if proc is not None and not browser_handed_off:
                        if proc.poll() is not None:
                            if now - launched_at < 6.0:
                                browser_handed_off = True
                            else:
                                grace_end = time.monotonic() + 1.5
                                while time.monotonic() < grace_end:
                                    httpd.handle_request()
                                break
                    else:
                        if now - last_active >= idle_seconds:
                            break
            except KeyboardInterrupt:
                pass
            finally:
                try:
                    if st_path.is_file():
                        cur = json.loads(st_path.read_text(encoding="utf-8"))
                        if int(cur.get("pid") or 0) == os.getpid():
                            st_path.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            httpd.server_close()
        return 0
    except Exception as exc:
        err_log = core.HUB_DATA_ROOT / "launcher_error.log"
        try:
            core.HUB_DATA_ROOT.mkdir(parents=True, exist_ok=True)
            err_log.write_text(f"[{core.utc_now()}]\n{traceback.format_exc()}", encoding="utf-8")
        except OSError:
            pass
        _show_error_dialog("AI Team Hub Launch Failed", f"Failed to launch AI Team Hub: {exc}\n\nLog: {err_log}")
        return 1


def install_windows_desktop_shortcut(
    *,
    desktop_dir: Path | str | None = None,
    shortcut_name: str = DEFAULT_SHORTCUT_NAME,
    port: int = DEFAULT_APP_PORT,
) -> dict[str, Any]:
    """Create a Windows Desktop .lnk shortcut with custom icon launching windowless desktop app mode."""
    if os.name != "nt":
        raise RuntimeError("Windows .lnk desktop shortcut installation requires Windows")

    ico = icon_ico_path()
    if not ico.is_file():
        raise FileNotFoundError(f"App icon not found: {ico}")

    cur_py = Path(sys.executable)
    pythonw = cur_py.with_name("pythonw.exe")
    frozen = core.is_frozen()
    target_exe = pythonw if not frozen and pythonw.is_file() else cur_py

    repo_root = Path(__file__).resolve().parents[1]
    cli_shim = repo_root / "cli.py"
    if frozen:
        # The one-file bundle unpacks into a temporary directory removed at exit.
        core.HUB_DATA_ROOT.mkdir(parents=True, exist_ok=True)
        ico = Path(shutil.copyfile(ico, core.HUB_DATA_ROOT / "app_icon.ico"))
        args_str = f"serve --app --port {int(port)}"
        workdir = str(target_exe.parent)
    elif cli_shim.is_file():
        args_str = f'-B "{cli_shim}" serve --app --port {int(port)}'
        workdir = str(repo_root)
    else:
        args_str = f"-B -m ai_team_hub.cli serve --app --port {int(port)}"
        workdir = str(Path.home())

    if desktop_dir is None:
        cp_desk = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); [Environment]::GetFolderPath('Desktop')",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
            check=True,
        )
        dest_dir = Path(cp_desk.stdout.strip())
    else:
        dest_dir = Path(desktop_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    lnk_path = dest_dir / shortcut_name

    payload = {
        "lnk": str(lnk_path),
        "target": str(target_exe),
        "arguments": args_str,
        "workdir": workdir,
        "icon": f"{ico},0",
        "description": f"AI Team Hub v{__version__} · Cross-Project Multi-Agent Cockpit",
    }
    ps_script = (
        "$ErrorActionPreference='Stop'; "
        "$cfg = [Console]::In.ReadToEnd() | ConvertFrom-Json; "
        "$ws = New-Object -ComObject WScript.Shell; "
        "$sc = $ws.CreateShortcut($cfg.lnk); "
        "$sc.TargetPath = $cfg.target; "
        "$sc.Arguments = $cfg.arguments; "
        "$sc.WorkingDirectory = $cfg.workdir; "
        "$sc.IconLocation = $cfg.icon; "
        "$sc.Description = $cfg.description; "
        "$sc.WindowStyle = 1; "
        "$sc.Save()"
    )
    cp = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        input=json.dumps(payload, ensure_ascii=True),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        check=False,
    )
    if cp.returncode != 0 or not lnk_path.is_file():
        raise RuntimeError(f"Failed to create desktop shortcut: {cp.stderr.strip() or cp.stdout.strip()}")

    return {
        "ok": True,
        "shortcut_path": str(lnk_path),
        "target_exe": str(target_exe),
        "windowless": target_exe.name.lower() == "pythonw.exe",
        "arguments": args_str,
        "icon_path": str(ico),
        "browser_exe": find_app_browser(),
        "preferred_port": int(port),
    }
