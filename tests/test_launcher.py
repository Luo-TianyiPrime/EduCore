from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from launcher.launcher import _is_healthy, _read_instance

ROOT = Path(__file__).resolve().parents[1]


def _unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_read_instance_returns_json_object(tmp_path: Path) -> None:
    path = tmp_path / "instance.json"
    path.write_text(json.dumps({"pid": 4321, "port": 8765}), encoding="utf-8")
    assert _read_instance(path) == {"pid": 4321, "port": 8765}


def test_read_instance_returns_none_for_missing_invalid_or_non_object(tmp_path: Path) -> None:
    assert _read_instance(tmp_path / "missing.json") is None

    invalid = tmp_path / "invalid.json"
    invalid.write_text("{not valid json", encoding="utf-8")
    assert _read_instance(invalid) is None

    non_object = tmp_path / "non-object.json"
    non_object.write_text("[1, 2, 3]", encoding="utf-8")
    assert _read_instance(non_object) is None


def test_is_healthy_false_for_invalid_port() -> None:
    assert _is_healthy(0) is False
    assert _is_healthy(-1) is False


def test_is_healthy_false_for_closed_port() -> None:
    assert _is_healthy(_unused_port()) is False


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if self.path == "/api/health":
            body = b'{"status": "ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - http.server API
        pass


def test_is_healthy_true_for_local_health_endpoint() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert _is_healthy(int(server.server_address[1])) is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_logging_without_stderr_writes_file(tmp_path: Path) -> None:
    code = f"""
import sys
sys.stderr = None
sys.stdout = None
from pathlib import Path
from backend.core.logging import setup_logging
import logging
setup_logging(Path(r'{tmp_path}'))
logging.getLogger('windowed-probe').warning('windowed-ok')
"""
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, timeout=60)
    log = tmp_path / "educore.log"
    assert log.is_file()
    assert "windowed-ok" in log.read_text(encoding="utf-8")


def test_uvicorn_config_without_stderr_does_not_crash() -> None:
    code = """
import sys
sys.stderr = None
sys.stdout = None
import uvicorn
uvicorn.Config(lambda: None, log_config=None)
raise SystemExit(0)
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, timeout=60
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
