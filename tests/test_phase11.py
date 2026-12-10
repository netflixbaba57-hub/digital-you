"""Backend tests — Phase 11: final deployment pack.
Run from repo root: python -m pytest tests -v

The healthcheck script (backend/scripts/healthcheck.py) is stdlib-only
and talks real HTTP, so these tests serve canned JSON from a tiny
local HTTP server in a thread — deterministic, no Ollama / voice
tools / real accounts needed. One test also checks the real backend
reports v1.1.0 / phase "11" via TestClient, like the earlier phases.
"""

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Isolated temp DB per test run, so tests never touch real storage.
_tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}/test.db"
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "scripts"))

from fastapi.testclient import TestClient  # noqa: E402

import healthcheck  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)
REPO = Path(__file__).resolve().parents[1]

GOOD_BODIES = {
    "/health": {"status": "ok", "app": "digital-you", "version": "1.1.0"},
    "/api/status": {
        "version": "1.1.0",
        "phase": "11",
        "ollama_reachable": True,
        "ollama_model": "llama3.1:8b",
        "responder_mode": "manual",
    },
    "/api/models": {"reachable": True, "models": [{"name": "llama3.1:8b"}], "model": "llama3.1:8b"},
    "/api/voice/status": {"stt_available": True, "tts_available": True, "ffmpeg_available": True},
    "/api/integrations": {
        "integrations": [
            {"name": "telegram", "configured": True},
            {"name": "whatsapp", "configured": False},
        ]
    },
    "/api/security/status": {
        "encryption_enabled": True,
        "encryption_key_source": "file",
        "data_counts": {"memories": 3},
        "tokens_stored": 0,
    },
}

FRESH_INSTALL_BODIES = dict(GOOD_BODIES)
FRESH_INSTALL_BODIES["/api/models"] = {"reachable": False, "models": [], "model": "llama3.1:8b"}
FRESH_INSTALL_BODIES["/api/voice/status"] = {
    "stt_available": False,
    "tts_available": False,
    "ffmpeg_available": False,
}
FRESH_INSTALL_BODIES["/api/integrations"] = {
    "integrations": [{"name": "telegram", "configured": False}]
}


def _make_server(bodies):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = bodies.get(self.path)
            if body is None:
                self.send_response(404)
                self.end_headers()
                return
            payload = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):  # keep test output clean
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_status_reports_v1_1_0_phase_11():
    body = client.get("/api/status").json()
    assert body["version"] == "1.1.0"
    assert body["phase"] == "11"
    assert client.get("/health").json()["version"] == "1.1.0"


def test_healthcheck_all_pass_on_healthy_backend():
    server, base_url = _make_server(GOOD_BODIES)
    try:
        rows = healthcheck.run_checks(base_url)
        assert len(rows) == 6
        assert all(r["result"] == "PASS" for r in rows), rows
        assert healthcheck.main(["--base-url", base_url]) == 0
    finally:
        server.shutdown()


def test_healthcheck_warns_not_fails_on_fresh_install():
    # No Ollama, no voice tools, no integrations configured: WARNs only,
    # exit 0 — a fresh install is expected to look like this.
    server, base_url = _make_server(FRESH_INSTALL_BODIES)
    try:
        rows = healthcheck.run_checks(base_url)
        by_check = {r["check"]: r for r in rows}
        assert by_check["Backend health"]["result"] == "PASS"
        assert by_check["System status"]["result"] == "PASS"
        assert by_check["AI models (Ollama)"]["result"] == "WARN"
        assert by_check["Voice"]["result"] == "WARN"
        assert by_check["Integrations"]["result"] == "WARN"
        assert by_check["Security"]["result"] == "PASS"
        assert not any(r["result"] == "FAIL" for r in rows)
        assert healthcheck.main(["--base-url", base_url]) == 0
    finally:
        server.shutdown()


def test_healthcheck_fails_when_backend_down():
    rows = healthcheck.run_checks("http://127.0.0.1:9", timeout=1.0)
    assert len(rows) == 6
    assert all(r["result"] == "FAIL" for r in rows), rows
    assert healthcheck.main(["--base-url", "http://127.0.0.1:9", "--timeout", "1"]) == 1


def test_healthcheck_fails_on_wrong_version():
    bodies = dict(GOOD_BODIES)
    bodies["/api/status"] = dict(GOOD_BODIES["/api/status"], version="9.9.9", phase="99")
    server, base_url = _make_server(bodies)
    try:
        rows = healthcheck.run_checks(base_url)
        status_row = next(r for r in rows if r["check"] == "System status")
        assert status_row["result"] == "FAIL"
        assert "9.9.9" in status_row["detail"]
        assert healthcheck.main(["--base-url", base_url]) == 1
    finally:
        server.shutdown()


def test_healthcheck_never_prints_secrets():
    # Even if a response carried a token value, no check detail may echo it.
    bodies = dict(GOOD_BODIES)
    bodies["/api/integrations"] = {
        "integrations": [{"name": "telegram", "configured": True, "note": "tok-secret-123"}]
    }
    server, base_url = _make_server(bodies)
    try:
        rows = healthcheck.run_checks(base_url)
        assert not any("tok-secret-123" in r["detail"] for r in rows)
    finally:
        server.shutdown()


def test_deployment_pack_exists_and_has_no_secrets():
    for name in ("install-backend.bat", "start-backend.bat", "stop-backend.bat"):
        path = REPO / "scripts" / name
        assert path.exists(), f"missing {name}"
        text = path.read_text()
        assert "digital-you" in text.lower() or "Digital You" in text
        assert "api_key" not in text.lower() and "password" not in text.lower()
    assert (REPO / "backend" / "scripts" / "healthcheck.py").exists()
    assert (REPO / "docs" / "DEPLOYMENT.md").exists()
    assert (REPO / "docs" / "FINAL-SYSTEM.md").exists()
    assert (REPO / "docs" / "PHASE-11.md").exists()
