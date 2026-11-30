"""EduCore desktop launcher.

The launcher runs the FastAPI app in-process, picks an available local port,
opens the browser and provides a graceful exit path through a sentinel file.
It also implements the native path picker mode used by the settings UI when the
application is packaged (``EduCore.exe --pick-path directory``).
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path


def find_free_port(preferred: int = 8765) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return sock.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("没有可用的本地端口")


def _log_crash(traceback_text: str) -> None:
    try:
        from backend.platform.paths import resolve_data_dir

        directory = resolve_data_dir() / "logs"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "launcher-error.log").write_text(traceback_text, encoding="utf-8")
    except Exception:
        import tempfile

        Path(tempfile.gettempdir(), "educore-launcher-error.log").write_text(
            traceback_text, encoding="utf-8"
        )


def _show_error(message: str) -> None:
    _log_crash(message)
    if os.environ.get("EDUCORE_NO_DIALOG") == "1":
        print(message, file=sys.stderr)
        return
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("EduCore 启动失败", message)
        root.destroy()
    except Exception:
        print(message, file=sys.stderr)


def _open_browser(url: str) -> None:
    try:
        if os.environ.get("EDUCORE_NO_BROWSER") != "1":
            webbrowser.open(url)
    except Exception:
        pass


def _is_healthy(port: int) -> bool:
    if port <= 0:
        return False
    import urllib.request

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=1.5) as response:
            return response.status == 200
    except Exception:
        return False


def _read_instance(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


_INSTANCE_WAIT_SECONDS = 10.0
_INSTANCE_POLL_INTERVAL = 0.2
_INSTANCE_STALE_SECONDS = 30.0


def _as_pid(value: object) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _as_port(value: object) -> int:
    try:
        port = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return port if 0 < port < 65536 else 0


def _pid_alive(pid: int) -> bool:
    """Best-effort liveness check that is safe on Windows."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        synchronize = 0x00100000
        handle = kernel32.OpenProcess(synchronize, False, pid)
        if handle:
            kernel32.CloseHandle(handle)
            return True
        # ERROR_ACCESS_DENIED (5) still means the process exists.
        return ctypes.get_last_error() == 5
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _instance_snapshot(path: Path) -> tuple[dict | None, float | None]:
    data = _read_instance(path)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = None
    return data, mtime


def _wait_for_healthy_instance(
    path: Path, timeout: float | None = None
) -> int | None:
    """Wait for a lock owner to publish a healthy port.

    Returns the port when healthy, otherwise ``None`` (lock gone, owner dead or
    the startup window elapsed).
    """
    if timeout is None:
        timeout = _INSTANCE_WAIT_SECONDS
    deadline = time.monotonic() + timeout
    while True:
        data, mtime = _instance_snapshot(path)
        if mtime is None:
            return None
        if data is not None:
            port = _as_port(data.get("port"))
            if port and _is_healthy(port):
                return port
            pid = _as_pid(data.get("pid"))
            if pid and not _pid_alive(pid):
                return None
        if time.time() - mtime > _INSTANCE_STALE_SECONDS:
            # A stale lock is eligible for takeover, no need to burn the
            # full startup window; the caller re-checks it before deletion.
            return None
        if time.monotonic() >= deadline:
            return None
        time.sleep(_INSTANCE_POLL_INTERVAL)


def _try_take_over_stale_lock(path: Path) -> bool:
    """Remove a stale instance lock, confirming the snapshot right before unlink."""
    data, mtime = _instance_snapshot(path)
    if mtime is None:
        return True
    payload = data or {}
    pid = _as_pid(payload.get("pid"))
    age = time.time() - mtime
    if pid:
        if _pid_alive(pid) and age <= _INSTANCE_STALE_SECONDS:
            return False
    elif age <= _INSTANCE_STALE_SECONDS:
        return False

    current_data, current_mtime = _instance_snapshot(path)
    if current_mtime is None:
        return True
    if current_data != data or current_mtime != mtime:
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def _write_instance_atomic(path: Path, payload: dict) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


def run_server() -> int:
    import uvicorn

    from backend.api.app import create_app
    from backend.platform.paths import resolve_data_dir

    os.environ["EDUCORE_LAUNCHER"] = "1"
    data_dir = resolve_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    runtime_dir = data_dir / "runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    sentinel = runtime_dir / "shutdown.request"
    instance_file = runtime_dir / "instance.json"

    # Reuse an existing healthy instance instead of starting a second server.
    if instance_file.exists():
        port = _wait_for_healthy_instance(instance_file)
        if port is not None:
            _open_browser(f"http://127.0.0.1:{port}")
            return 0
        if not _try_take_over_stale_lock(instance_file):
            _show_error("另一个 EduCore 实例正在启动，请稍后重试。")
            return 1

    try:
        fd = os.open(instance_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        # Lost the creation race; give the winner the same startup window.
        port = _wait_for_healthy_instance(instance_file)
        if port is not None:
            _open_browser(f"http://127.0.0.1:{port}")
            return 0
        if not _try_take_over_stale_lock(instance_file):
            _show_error("另一个 EduCore 实例正在启动，请稍后重试。")
            return 1
        try:
            fd = os.open(instance_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            _show_error("另一个 EduCore 实例正在启动，请稍后重试。")
            return 1

    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump({"pid": os.getpid()}, handle)

    try:
        # Lock ownership is confirmed: only now may the shutdown sentinel be cleared.
        sentinel.unlink(missing_ok=True)
        port = find_free_port()
        url = f"http://127.0.0.1:{port}"
        _write_instance_atomic(instance_file, {"pid": os.getpid(), "port": port})

        config = uvicorn.Config(
            create_app(),
            host="127.0.0.1",
            port=port,
            log_level="info",
            access_log=False,
            # Windowed builds have sys.stderr == None; uvicorn's default
            # dictConfig would crash on stderr.isatty().  Application logging
            # is configured by the runtime with a file handler.
            log_config=None,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, name="educore-server", daemon=True)
        thread.start()

        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        else:
            _show_error("本地服务启动超时，请查看数据目录下的 logs/educore.log。")
            return 1

        _open_browser(url)

        try:
            while not server.should_exit:
                if sentinel.exists():
                    sentinel.unlink(missing_ok=True)
                    server.should_exit = True
                    break
                time.sleep(0.4)
        except KeyboardInterrupt:
            server.should_exit = True
        finally:
            thread.join(timeout=15)
        return 0
    finally:
        current = _read_instance(instance_file) or {}
        if _as_pid(current.get("pid")) == os.getpid():
            instance_file.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "--pick-path":
        from backend.platform.dialogs import main as picker_main

        return picker_main(args[1:])
    try:
        return run_server()
    except Exception:
        _show_error(traceback.format_exc()[-1500:])
        return 1


if __name__ == "__main__":
    sys.exit(main())