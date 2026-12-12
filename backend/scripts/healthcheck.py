"""Digital You — final system healthcheck (Phase 11).

Checks a running backend and prints a PASS / WARN / FAIL table.
Stdlib only (urllib) so it runs with plain ``python`` — no venv, no
pip install needed. It never prints a secret: only booleans, counts
and version strings are shown.

Usage (backend already running on your PC):

    python backend/scripts/healthcheck.py
    python backend/scripts/healthcheck.py --base-url http://192.168.1.10:8000

Exit code: 0 when nothing FAILed, 1 when any check FAILed.
WARN is not a failure — it means an *optional* part is not ready yet
(Ollama not running, no voice tools installed, no integrations
configured). A fresh install is expected to show WARNs; it must show
no FAILs.

Checks (all reuse existing endpoints — no new API was added for this):
    /health, /api/status, /api/models, /api/voice/status,
    /api/integrations, /api/security/status
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

EXPECTED_VERSION = "1.1.0"
EXPECTED_PHASE = "11"

# (label, path, checker) — checker(body) -> (result, detail).
# result is "PASS", "WARN" or "FAIL".


def _check_health(body: dict) -> tuple[str, str]:
    if body.get("status") != "ok":
        return "FAIL", f"unexpected status: {body.get('status')!r}"
    return "PASS", f"version {body.get('version')} — backend up"


def _check_status(body: dict) -> tuple[str, str]:
    version, phase = body.get("version"), body.get("phase")
    if version != EXPECTED_VERSION or str(phase) != EXPECTED_PHASE:
        return "FAIL", f"expected v{EXPECTED_VERSION} phase {EXPECTED_PHASE}, got v{version} phase {phase}"
    ollama = "reachable" if body.get("ollama_reachable") else "not running"
    detail = (
        f"v{version} phase {phase}, Ollama {ollama} "
        f"(model {body.get('ollama_model')}), "
        f"memories via /api/memory, responder mode {body.get('responder_mode')}"
    )
    return "PASS", detail


def _check_models(body: dict) -> tuple[str, str]:
    if not body.get("reachable"):
        return "WARN", "Ollama not running — chat answers with the labelled fallback; run Ollama + pull a model for real AI replies"
    models = body.get("models") or []
    if not models:
        return "WARN", "Ollama is running but no model is pulled yet — run: ollama pull llama3.1:8b"
    names = ", ".join(m.get("name", "?") for m in models if isinstance(m, dict))
    return "PASS", f"{len(models)} model(s): {names or 'listed'}"


def _check_voice(body: dict) -> tuple[str, str]:
    stt, tts, ffmpeg = (
        body.get("stt_available"),
        body.get("tts_available"),
        body.get("ffmpeg_available"),
    )
    if stt and tts:
        return "PASS", "Whisper STT + Piper TTS available" + ("; ffmpeg available" if ffmpeg else "; ffmpeg missing (video learning needs it)")
    missing = []
    if not stt:
        missing.append("Whisper STT")
    if not tts:
        missing.append("Piper TTS")
    if not ffmpeg:
        missing.append("ffmpeg")
    return "WARN", "not installed: " + ", ".join(missing) + " — voice/video fall back honestly; see docs/DEPLOYMENT.md"


def _check_integrations(body: dict) -> tuple[str, str]:
    integrations = body.get("integrations") or []
    configured = sum(1 for i in integrations if isinstance(i, dict) and i.get("configured"))
    if configured == 0:
        return "WARN", f"{len(integrations)} platforms, none configured — set up a platform in .env to use it (Phase 7)"
    return "PASS", f"{configured}/{len(integrations)} platform(s) configured"


def _check_security(body: dict) -> tuple[str, str]:
    if not body.get("encryption_enabled"):
        return "FAIL", "encryption at rest is off — check DIGITAL_YOU_KEY / storage/.digital-you.key"
    counts = body.get("data_counts") or {}
    total = sum(v for v in counts.values() if isinstance(v, int))
    return "PASS", f"encryption on ({body.get('encryption_key_source')}), {total} stored item(s), {body.get('tokens_stored', 0)} token(s) stored (names only)"


CHECKS = [
    ("Backend health", "/health", _check_health),
    ("System status", "/api/status", _check_status),
    ("AI models (Ollama)", "/api/models", _check_models),
    ("Voice", "/api/voice/status", _check_voice),
    ("Integrations", "/api/integrations", _check_integrations),
    ("Security", "/api/security/status", _check_security),
]


def fetch(base_url: str, path: str, timeout: float, token: str = "") -> tuple[int | None, dict | None, str]:
    """Return (http_status, parsed_json_or_None, error_message)."""
    url = base_url.rstrip("/") + path
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8")), ""
    except urllib.error.HTTPError as exc:
        return exc.code, None, f"HTTP {exc.code}"
    except urllib.error.URLError as exc:
        return None, None, f"unreachable: {exc.reason}"
    except (ValueError, TimeoutError, OSError) as exc:
        return None, None, f"error: {exc}"


def _login_token(base_url: str, timeout: float) -> str:
    """Login with HEALTHCHECK_USERNAME/PASSWORD env (multi-user auth)."""
    username = os.environ.get("HEALTHCHECK_USERNAME", "")
    password = os.environ.get("HEALTHCHECK_PASSWORD", "")
    if not username or not password:
        return ""
    req = urllib.request.Request(
        base_url.rstrip("/") + "/api/auth/login",
        data=json.dumps({"username": username, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8")).get("token", "")
    except Exception:
        return ""


def run_checks(base_url: str, timeout: float = 5.0) -> list[dict]:
    """Run every check; each row is {check, endpoint, result, detail}."""
    token = _login_token(base_url, timeout)
    rows: list[dict] = []
    for label, path, checker in CHECKS:
        status, body, error = fetch(base_url, path, timeout, token)
        if status == 401 and not token:
            rows.append({"check": label, "endpoint": path, "result": "WARN",
                         "detail": "login required (AUTH_REQUIRED) — set HEALTHCHECK_USERNAME/PASSWORD to check fully"})
            continue
        if body is None:
            rows.append(
                {
                    "check": label,
                    "endpoint": path,
                    "result": "FAIL",
                    "detail": error or f"HTTP {status} with no JSON body",
                }
            )
            continue
        if status is not None and status >= 400:
            rows.append(
                {"check": label, "endpoint": path, "result": "FAIL", "detail": f"HTTP {status}"}
            )
            continue
        try:
            result, detail = checker(body)
        except Exception as exc:  # checker must never crash the table
            result, detail = "FAIL", f"unexpected response shape: {exc}"
        rows.append({"check": label, "endpoint": path, "result": result, "detail": detail})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Digital You system healthcheck (Phase 11).")
    parser.add_argument("--base-url", default="http://localhost:8000", help="Backend base URL (default: http://localhost:8000)")
    parser.add_argument("--timeout", type=float, default=5.0, help="Seconds per request (default: 5)")
    args = parser.parse_args(argv)

    rows = run_checks(args.base_url, args.timeout)
    width = max(len(r["check"]) for r in rows)
    print(f"Digital You healthcheck — {args.base_url}")
    print(f"{'Check':<{width}}  Result  Detail")
    print("-" * 100)
    for row in rows:
        print(f"{row['check']:<{width}}  {row['result']:<6}  {row['detail']}")
    print("-" * 100)
    failed = sum(1 for r in rows if r["result"] == "FAIL")
    warned = sum(1 for r in rows if r["result"] == "WARN")
    if failed:
        print(f"{failed} FAIL, {warned} WARN — fix the FAIL rows (see docs/DEPLOYMENT.md troubleshooting).")
        return 1
    if warned:
        print(f"All core checks PASS ({warned} WARN — optional parts not set up yet, core works without them).")
    else:
        print("All checks PASS.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
