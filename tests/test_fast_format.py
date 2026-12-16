"""Fast chat + Gemini-style layout: formatting, corpus fast-path,
per-user cache, SSE streaming, timings."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from fastapi.testclient import TestClient

import api.routes as routes
from main import app
from services.answer_format import format_answer, strip_markdown
from services.memory_service import add_memory

c = TestClient(app)


def chat(msg):
    r = c.post("/api/chat", json={"message": msg})
    assert r.status_code == 200, r.text
    return r.json()


def test_format_summary_steps_suggestion():
    out = format_answer(
        "Port forward is not working. First check the NAT rule in the "
        "router. Then check the firewall allow rule. Then test from "
        "outside the network. If it still fails, check CGNAT with the ISP.")
    assert out.startswith("**Summary:**")
    assert "## Steps" in out and "1. First check" in out
    assert "**Suggestion:**" in out
    # Short answers stay short, no forced headings.
    assert format_answer("The owner is Yasir.") == "The owner is Yasir."
    # Already-structured markdown is kept.
    md = "## Title\n\n- one\n- two"
    assert format_answer(md) == md
    # Comparison table passes through for the app to render.
    table = "| A | B |\n|---|---|\n| 1 | 2 |"
    assert "| A | B |" in format_answer(table)
    assert strip_markdown("## Hi\n**bold** `code`") == "Hi bold code"


def test_dictionary_and_help_formatted():
    d = chat("meaning of network")
    assert "## network" in d["reply"] and "**Summary:**" in d["reply"]
    assert d["timings_ms"]["total"] >= 0
    h = chat("help")
    assert "- meaning of network" in h["reply"]


def test_corpus_fast_path_and_cache():
    add_memory("educational",
               "Zqxrouter queue speed limit kaise lagayen? MikroTik me "
               "Queues kholo. Simple Queue banao. Target IP do. Max limit "
               "set karo. Phir test karo ke speed limit lag gayi hai.",
               source="corpus:100k")
    t0 = time.time()
    r1 = chat("Zqxrouter queue speed limit kaise lagayen?")
    elapsed = time.time() - t0
    assert r1["source"] == "corpus-fast", r1
    assert "**Summary:**" in r1["reply"]
    assert elapsed < 1.0, f"corpus answer took {elapsed:.2f}s"
    # Repeat question: per-user cache, instant.
    t0 = time.time()
    r2 = chat("Zqxrouter queue speed limit kaise lagayen?")
    assert r2["cached"] is True
    assert time.time() - t0 < 1.0


def test_streaming_sse_tokens_then_done():
    with c.stream("POST", "/api/chat/stream",
                  json={"message": "meaning of network"}) as r:
        assert r.status_code == 200
        body = "".join(r.iter_text())
    assert '"type": "token"' in body
    assert '"type": "done"' in body
    assert "## network" in body
    assert "first_token" in body or "timings_ms" in body


def test_streaming_ollama_tokens(monkeypatch):
    class FakeOllama:
        model = "fake:1b"
        def is_reachable(self):
            return True
        def chat_stream(self, messages, model=None, num_predict=None):
            yield "## Answer\n\n"
            yield "First part. "
            yield "Second part."
        def chat(self, messages, model=None, num_predict=None):
            return "## Answer\n\nFirst part. Second part."
    monkeypatch.setattr("services.brain.default_client", FakeOllama())
    routes._chat_cache.clear()
    with c.stream("POST", "/api/chat/stream",
                  json={"message": "explain zqx streaming topic please"}) as r:
        body = "".join(r.iter_text())
    assert body.count('"type": "token"') >= 3
    assert '"source": "ollama"' in body
    assert "first_token" in body
