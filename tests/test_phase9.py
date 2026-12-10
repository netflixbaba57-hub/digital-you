"""Backend tests — Phase 9 (advanced intelligence).

Multi-step tasks, follow-ups, multilingual replies, fuzzy search,
documents, scheduling, and ranked notifications. All local, no paid
API, no external call. Ollama is not reachable on this VM, so every
model-backed answer is exercised through the labelled extractive /
fallback path — never a fake model reply.

Run from repo root: python -m pytest tests -v

The test DB is shared across test files in one pytest run (the first
imported file's DATABASE_URL wins), so every test here uses
distinctive content and never assumes an empty database.
"""

import io
import json
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/test9.db")
os.environ["STORAGE_DIR"] = _tmp.name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402
from services.video import create_video_record, ingest_transcript  # noqa: E402

client = TestClient(app)

MARK = "zqx9"
VIDEO_TITLE = f"Business Automation {MARK}"
VIDEO_TRANSCRIPT = (
    "The main strategy for business automation is to automate repetitive "
    "tasks first. Start with email marketing and invoicing. "
    "SEO brings new customers every month. Keep prices simple and clear."
)
NOTES_CONTENT = (
    f"Business notes from last month {MARK}: focus on email marketing "
    "and SEO, keep prices simple."
)


def _seed_video() -> dict:
    record = create_video_record(VIDEO_TITLE, "seed.mp4")
    done = ingest_transcript(record["id"], VIDEO_TRANSCRIPT)
    assert done is not None and done["status"] == "done", done
    return done


def _seed_notes() -> dict:
    r = client.post(
        "/api/memory",
        json={"category": "educational", "content": NOTES_CONTENT, "source": "notes"},
    )
    assert r.status_code in (200, 201), r.text
    return r.json()


def _run(instruction: str, history: list | None = None):
    payload: dict = {"instruction": instruction}
    if history is not None:
        payload["history"] = history
    return client.post("/api/tasks/run", json=payload)


ROADMAP = (
    "Find that video I showed you about business, explain the main strategy, "
    "compare it with the notes I saved last month, and prepare a message explaining it."
)


# --- Status / plan ------------------------------------------------------------


def test_status_is_phase_11_with_task_fields():
    r = client.get("/api/status")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["phase"] == "11"
    assert body["version"] == "1.1.0"
    assert "task_runs" in body
    assert "reminders_pending" in body
    assert "documents_count" in body
    assert "notifications_count" in body


def test_plan_preview_roadmap_example_in_order():
    r = client.get("/api/tasks/plan", params={"instruction": ROADMAP})
    assert r.status_code == 200, r.text
    types = [s["type"] for s in r.json()["plan"]]
    assert types == ["video_search", "video_explain", "memory_search", "draft_message"], types
    assert r.json()["language"] == "english"


def test_plan_preview_empty_422():
    assert client.get("/api/tasks/plan", params={"instruction": ""}).status_code == 422


# --- Multi-step run: the roadmap example --------------------------------------


def test_roadmap_example_end_to_end():
    _seed_video()
    _seed_notes()
    r = _run(ROADMAP)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "done"
    types = [s["type"] for s in body["plan"]]
    assert types == ["video_search", "video_explain", "memory_search", "draft_message"], types
    assert all(s["status"] == "done" for s in body["plan"]), body["plan"]
    final = body["final_answer"]
    assert VIDEO_TITLE in final
    assert "email marketing" in final.lower()
    assert "seo" in final.lower()
    assert "Draft only" in final  # the drafted message is never sent


def test_run_empty_instruction_422():
    r = client.post("/api/tasks/run", json={"instruction": ""})
    assert r.status_code == 422, r.text
    r = client.post("/api/tasks/run", json={"instruction": "   "})
    assert r.status_code == 422, r.text


def test_run_unknown_topic_is_partial_not_a_crash():
    r = _run("Find that video about quantum knitting, explain it, and draft a message")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] in ("done", "partial")
    assert any(s["status"] == "not_found" for s in body["plan"])
    assert "No learned video" in body["final_answer"]


def test_task_history_records_runs_newest_first():
    a = _run(f"Find the video about business {MARK}")
    assert a.status_code == 201, a.text
    b = _run(f"What do you remember about business notes {MARK}?")
    assert b.status_code == 201, b.text
    r = client.get("/api/tasks/history?limit=50")
    assert r.status_code == 200, r.text
    ids = [t["id"] for t in r.json()["tasks"]]
    assert ids.index(b.json()["id"]) < ids.index(a.json()["id"])
    assert any(t["instruction"] == ROADMAP for t in r.json()["tasks"])


# --- Follow-ups -----------------------------------------------------------------


def test_followup_us_video_resolves_from_history():
    _seed_video()
    history = [
        {"role": "user", "content": f"Find the video about business {MARK}"},
        {"role": "assistant", "content": f"Video '{VIDEO_TITLE}': the main strategy is to automate repetitive tasks first."},
    ]
    r = _run("us video ke baare me aur batao", history=history)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["plan"][0]["type"] == "video_explain", body["plan"]
    assert VIDEO_TITLE in body["final_answer"]


def test_followup_what_about_the_notes():
    _seed_notes()
    history = [
        {"role": "user", "content": f"Find the video about business {MARK}"},
        {"role": "assistant", "content": f"Video '{VIDEO_TITLE}': automate repetitive tasks first."},
    ]
    r = _run("and what about the notes?", history=history)
    assert r.status_code == 201, r.text
    assert "email marketing" in r.json()["final_answer"].lower()


def test_search_history_endpoint():
    history = json.dumps([
        {"role": "user", "content": f"Tell me about business automation {MARK}"},
        {"role": "assistant", "content": "Sure, automation first."},
        {"role": "user", "content": "What is the weather today?"},
    ])
    r = client.get("/api/tasks/search-history", params={"q": "business automation", "history": history})
    assert r.status_code == 200, r.text
    matches = r.json()["matches"]
    assert len(matches) >= 1
    assert MARK in matches[0]["content"]


def test_search_history_bad_json_422():
    r = client.get("/api/tasks/search-history", params={"q": "business", "history": "not json"})
    assert r.status_code == 422, r.text


# --- Multilingual ---------------------------------------------------------------


def test_roman_urdu_instruction_answers_in_roman_urdu():
    _seed_video()
    r = _run("video dhoondo business ke baare me, aur uski strategy samjhao")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["language"] == "roman_urdu", body
    assert "Theek hai" in body["final_answer"]
    assert VIDEO_TITLE in body["final_answer"]


def test_english_instruction_answers_in_english():
    r = _run("What do you remember about business notes?")
    assert r.status_code == 201, r.text
    assert r.json()["language"] == "english"
    assert r.json()["final_answer"].startswith("Done")


# --- Fuzzy search -----------------------------------------------------------------


def test_fuzzy_search_typo_colur_finds_colour():
    content = f"My favourite colour is blue {MARK}"
    r = client.post("/api/memory", json={"category": "personal", "content": content})
    assert r.status_code in (200, 201), r.text
    r = client.get("/api/tasks/fuzzy-search", params={"q": "colur"})
    assert r.status_code == 200, r.text
    hits = r.json()["memories"]
    assert any(MARK in h["content"] for h in hits), hits
    mine = [h for h in hits if MARK in h["content"]][0]
    assert mine["match"] == "fuzzy"
    assert mine["score"] >= 0.75


def test_fuzzy_search_exact_still_semantic():
    r = client.get("/api/tasks/fuzzy-search", params={"q": "email marketing"})
    assert r.status_code == 200, r.text
    assert any("email marketing" in h["content"].lower() for h in r.json()["memories"])


# --- Documents ----------------------------------------------------------------------


def _upload_doc(text: str, filename: str = "policy.txt", title: str | None = None):
    files = {"document": (filename, io.BytesIO(text.encode()), "text/plain")}
    data = {"title": title} if title else {}
    return client.post("/api/documents/upload", files=files, data=data)


def test_document_upload_and_ask():
    text = (
        f"The company refund policy {MARK}: refunds are given within 30 days. "
        "Support hours are 9am to 5pm. Delivery takes three working days."
    )
    r = _upload_doc(text, title=f"Refund Policy {MARK}")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["word_count"] > 10
    r = client.post(f"/api/documents/{doc['id']}/ask", json={"question": "What is the refund policy?"})
    assert r.status_code == 200, r.text
    assert "30 days" in r.json()["reply"]
    assert r.json()["source"] == "extractive"  # no Ollama on this VM
    # Detail + list endpoints agree.
    assert client.get(f"/api/documents/{doc['id']}").json()["title"] == doc["title"]
    assert any(d["id"] == doc["id"] for d in client.get("/api/documents").json()["documents"])


def test_document_ask_unknown_404():
    assert client.post("/api/documents/999999/ask", json={"question": "hi"}).status_code == 404
    assert client.get("/api/documents/999999").status_code == 404


def test_document_pdf_refused_honestly_400():
    files = {"document": ("notes.pdf", io.BytesIO(b"%PDF-1.4 fake"), "application/pdf")}
    r = client.post("/api/documents/upload", files=files)
    assert r.status_code == 400, r.text
    assert "PDF" in r.json()["detail"]


def test_document_unsupported_and_empty_400():
    files = {"document": ("run.exe", io.BytesIO(b"MZ"), "application/octet-stream")}
    assert client.post("/api/documents/upload", files=files).status_code == 400
    files = {"document": ("empty.txt", io.BytesIO(b""), "text/plain")}
    assert client.post("/api/documents/upload", files=files).status_code == 400


# --- Scheduling + notifications ------------------------------------------------------


def test_schedule_reminder_stores_with_honest_note():
    r = client.post(
        "/api/tasks/schedule",
        json={"text": f"call bhai {MARK}", "remind_at": "2026-12-11T09:00:00"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["text"].endswith(MARK)
    assert body["status"] == "pending"
    assert "No background daemon" in body["note"]
    listed = client.get("/api/tasks/scheduled").json()["reminders"]
    assert any(x["id"] == body["id"] for x in listed)


def test_schedule_invalid_time_text_priority_422():
    base = {"text": "call bhai", "remind_at": "2026-12-11T09:00:00"}
    assert client.post("/api/tasks/schedule", json={**base, "remind_at": "tomorrow-ish"}).status_code == 422
    assert client.post("/api/tasks/schedule", json={**base, "text": ""}).status_code == 422
    assert client.post("/api/tasks/schedule", json={**base, "priority": "urgent"}).status_code == 422
    assert client.get("/api/tasks/scheduled?status=bogus").status_code == 422


def test_notifications_rank_overdue_first():
    # An overdue reminder must outrank a future one.
    client.post("/api/tasks/schedule", json={"text": f"overdue task {MARK}", "remind_at": "2020-01-01T09:00:00"})
    client.post("/api/tasks/schedule", json={"text": f"future task {MARK}", "remind_at": "2030-01-01T09:00:00"})
    r = client.get("/api/notifications")
    assert r.status_code == 200, r.text
    notes = r.json()["notifications"]
    mine = [n for n in notes if MARK in n["title"]]
    assert len(mine) >= 2, notes
    assert mine[0]["title"].startswith("overdue task")
    assert mine[0]["score"] > mine[-1]["score"]
    assert mine[0]["priority"] == "high"


def test_notifications_include_responder_queue():
    r = client.post(
        "/api/responder/inbox",
        json={"platform": "telegram", "sender": f"bhai-{MARK}", "message": "urgent help needed please", "sender_category": "family"},
    )
    assert r.status_code == 201, r.text
    notes = client.get("/api/notifications").json()["notifications"]
    assert any(n["kind"] == "responder" and MARK in n["title"] for n in notes), notes


# --- Regression: older endpoints still work -------------------------------------------


def test_chat_and_memory_still_work():
    r = client.post("/api/chat", json={"message": f"What do you remember about business notes {MARK}?"})
    assert r.status_code == 200, r.text
    assert r.json()["reply"]
    r = client.get("/api/memory", params={"q": "business notes"})
    assert r.status_code == 200, r.text
    assert r.json()["memories"]
