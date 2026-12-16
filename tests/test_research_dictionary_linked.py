"""Research paper (university pattern + PDF), dictionary sense fix,
link-apps fix. All network mocked."""
import io
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/test.db")
os.environ.setdefault("STORAGE_DIR", _tmp.name)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
import api.routes as routes  # noqa: E402
from main import app  # noqa: E402
from services import dictionary as ds  # noqa: E402
from services import linked, research as rs  # noqa: E402
from services.dictionary_curated import CURATED  # noqa: E402

client = TestClient(app)

SOURCES = [
    {"title": "Queue management", "snippet": "Queues limit speed fairly.",
     "url": "https://example.com/queue", "source": "Wikipedia",
     "text": "Queues limit speed for each user. They keep the network fair for everyone."},
    {"title": "Router guide", "snippet": "Routers connect networks.",
     "url": "https://example.com/router", "source": "Web",
     "text": "A router connects a home network to the internet. It shares one connection."},
]


def _auth(name):
    client.post("/api/auth/register", json={"username": name, "password": "secret123"})
    r = client.post("/api/auth/login", json={"username": name, "password": "secret123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _mock_sources(monkeypatch):
    monkeypatch.setattr(rs, "search_wikipedia", lambda topic, limit=5: [dict(SOURCES[0])])
    monkeypatch.setattr(rs, "search_duckduckgo", lambda topic, limit=8: [dict(SOURCES[1])])
    monkeypatch.setattr(rs, "fetch_page_text", lambda url, max_chars=4000: "")
    rs._cache.clear()


# --- research paper -------------------------------------------------------

def test_paper_university_structure():
    md = rs.build_paper("MikroTik queue", [dict(s) for s in SOURCES], "quick", [])
    assert "# MikroTik queue" in md
    assert "**Author:** Yasir" in md and "**Date:**" in md
    assert "## Abstract" in md and "## Table of Contents" in md
    for i, chapter in enumerate(
            ["Introduction", "Literature Review", "Methodology",
             "Findings / Results", "Discussion", "Conclusion", "References"], 1):
        assert f"## Chapter {i}: {chapter}" in md, chapter
        assert f"{i}. Chapter {i}: {chapter}" in md  # TOC entry
    assert "https://example.com/queue" in md and "[1]" in md


def test_paper_pdf_cover_and_page_numbers():
    md = rs.build_paper("MikroTik queue", [dict(s) for s in SOURCES], "quick", [])
    pdf = rs.paper_pdf_bytes("MikroTik queue", md)
    assert pdf.startswith(b"%PDF") and len(pdf) > 2000
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf))
    assert len(reader.pages) >= 2
    cover = reader.pages[0].extract_text()
    assert "MikroTik queue" in cover and "Author:" in cover and "Yasir" in cover
    assert "Date:" in cover and "Page 1" in cover
    assert "Page 2" in reader.pages[1].extract_text()
    all_text = "\n".join(p.extract_text() for p in reader.pages)
    assert "Abstract" in all_text and "Table of Contents" in all_text
    assert "Chapter 7: References" in all_text


def test_research_save_pdf_endpoint_isolation(monkeypatch):
    _mock_sources(monkeypatch)
    a, b = _auth("paperusera"), _auth("paperuserb")
    r = client.post("/api/research", headers=a,
                    json={"topic": "MikroTik queue zqx", "depth": "quick"})
    assert r.status_code == 200, r.text
    saved = r.json()["saved"]
    assert saved["has_pdf"] and saved["pdf_url"] == f"/api/research/papers/{saved['id']}/pdf"
    pdf = client.get(saved["pdf_url"], headers=a)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert "application/pdf" in pdf.headers["content-type"]
    # Another user (and no login) must not get this paper.
    assert client.get(saved["pdf_url"], headers=b).status_code == 404
    assert client.get(saved["pdf_url"]).status_code == 404
    papers = client.get("/api/research/papers", headers=a).json()["papers"]
    assert papers and papers[0]["pdf_url"].endswith("/pdf")


def test_chat_research_reply_includes_pdf(monkeypatch):
    _mock_sources(monkeypatch)
    a = _auth("paperusera")
    r = client.post("/api/chat", headers=a,
                    json={"message": "research: MikroTik queue zqx2"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["intent"] == "research"
    assert body["pdf_url"] and body["pdf_url"].endswith("/pdf")
    assert body["pdf_url"] in body["reply"] and "PDF" in body["reply"]


# --- dictionary -----------------------------------------------------------

def test_curated_common_words_count_and_senses():
    assert len(CURATED) >= 150
    checks = {
        "basic": ("simple", "commodity"),
        "network": ("connected", "fabric"),
        "computer": ("machine", "person who computes"),
        "school": ("learn", "fish"),
        "right": ("correct", "straight"),
        "happy": ("pleased", None),
        "book": ("read", None),
    }
    for word, (want, unwanted) in checks.items():
        entry = ds.lookup(word)
        definition = entry["meanings"][0]["definition"].lower()
        assert want in definition, (word, definition)
        if unwanted:
            assert unwanted not in definition, (word, definition)
        assert entry["urdu_meaning"], word


def test_old_wrong_cache_invalidated():
    from database.db import get_connection, init_db
    init_db()
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS dictionary_cache (
            word TEXT, lang TEXT, payload TEXT, PRIMARY KEY(word, lang))""")
        conn.execute("INSERT OR REPLACE INTO dictionary_cache VALUES (?,?,?)",
                     ("basic", "en",
                      '{"word": "basic", "meanings": [{"part_of_speech": "noun",'
                      ' "definition": "A commodity."}], "source": "old"}'))
        conn.commit()
    entry = ds.lookup("basic")
    assert "commodity" not in entry["meanings"][0]["definition"].lower()
    assert entry["cache_version"] == ds.CACHE_VERSION


def test_sense_ranking_and_online_before_wordnet(monkeypatch):
    ranked = ds.rank_meanings("school", [
        {"part_of_speech": "noun", "definition": "A group of fish swimming together."},
        {"part_of_speech": "noun", "definition": "A place where children learn."},
    ])
    assert "learn" in ranked[0]["definition"]
    monkeypatch.setattr(ds, "_online", lambda w: {
        "meanings": ranked, "synonyms": [], "antonyms": [], "examples": [],
        "source": "mock-online"})
    monkeypatch.setattr(ds, "_wordnet", lambda w: (_ for _ in ()).throw(
        AssertionError("wordnet must not run when online answered")))
    entry = ds.lookup("zqxnotaword")
    assert entry["source"] == "mock-online"


def test_seed_urdu_reverse_still_works():
    assert ds.lookup("kitab")["english_meaning"] == "book"


# --- link apps ------------------------------------------------------------

class FakeResp:
    def __init__(self, code, data):
        self.status_code, self._data, self.text = code, data, str(data)

    def json(self):
        return self._data


APP_FIELDS = {
    "whatsapp": {"phone_number_id": "111", "access_token": "wa-token-9999"},
    "telegram": {"bot_token": "123:tg-token-8888"},
    "gmail": {"client_id": "cid", "client_secret": "gsecret-7777",
              "refresh_token": "grefresh-6666"},  # no email: optional
    "messenger": {"page_id": "222", "page_access_token": "ms-token-5555"},
    "instagram": {"account_id": "333", "access_token": "ig-token-4444"},
}


def test_each_app_save_test_delete_mocked():
    a = _auth("linkfixuser")
    ok = FakeResp(200, {"ok": True, "result": {"username": "mybot"},
                        "display_phone_number": "123", "verified_name": "Shop",
                        "name": "My Page", "access_token": "at"})
    for app_name, fields in APP_FIELDS.items():
        r = client.post(f"/api/integrations/{app_name}", headers=a,
                        json={"fields": fields})
        assert r.status_code == 200, (app_name, r.text)
        assert r.json()["configured"] and r.json()["source"] == "your saved key"
        with patch.object(linked, "_http_get", return_value=ok), \
                patch.object(linked, "_http_post", return_value=ok):
            t = client.post(f"/api/integrations/{app_name}/test", headers=a)
        assert t.json()["reachable"], (app_name, t.text)
        d = client.delete(f"/api/integrations/{app_name}", headers=a)
        assert d.json()["disconnected"], app_name


def test_gmail_email_optional_flag_and_partial_save_keeps_secret():
    a = _auth("linkfixuser")
    items = client.get("/api/integrations", headers=a).json()["integrations"]
    gmail = [i for i in items if i["platform"] == "gmail"][0]
    email_field = [f for f in gmail["fields"] if f["key"] == "email"][0]
    assert email_field["optional"] is True
    # Save without email, then partial update with blanks: secrets kept.
    r = client.post("/api/integrations/gmail", headers=a,
                    json={"fields": APP_FIELDS["gmail"]})
    assert r.status_code == 200, r.text
    r = client.post("/api/integrations/gmail", headers=a, json={"fields": {
        "client_id": "", "client_secret": "", "refresh_token": "",
        "email": "yasir@example.com"}})
    assert r.status_code == 200, r.text
    assert r.json()["values"]["email"] == "yasir@example.com"
    assert r.json()["values"]["client_secret"].endswith("7777")
    client.delete("/api/integrations/gmail", headers=a)


def test_test_before_save_and_friendly_errors():
    a = _auth("linkfixuser2")
    t = client.post("/api/integrations/telegram/test", headers=a)
    assert t.json()["status"] == "not_configured"
    assert "Save first" in t.json()["message"]
    # Missing-field save error names the label in simple English.
    r = client.post("/api/integrations/telegram", headers=a,
                    json={"fields": {"bot_token": ""}})
    assert r.status_code == 422 and "Bot Token" in r.json()["detail"]
    # Bad token: backend detail surfaces in simple English.
    client.post("/api/integrations/telegram", headers=a,
                json={"fields": {"bot_token": "bad-token-0000"}})
    with patch.object(linked, "_http_get",
                      return_value=FakeResp(401, {"description": "Unauthorized"})):
        t = client.post("/api/integrations/telegram/test", headers=a)
    assert "did not accept" in t.json()["message"]
    assert "Unauthorized" in t.json()["message"]
    client.delete("/api/integrations/telegram", headers=a)


def test_env_key_not_shown_as_own_configured(monkeypatch):
    from core.config import settings
    monkeypatch.setattr(settings, "telegram_bot_token", "env-token")
    a = _auth("linkfixuser3")
    items = client.get("/api/integrations", headers=a).json()["integrations"]
    tg = [i for i in items if i["platform"] == "telegram"][0]
    assert tg["configured"] is False and tg["env_configured"] is True
    assert tg["source"] == "server settings (.env)"
    assert "your own key" in tg["source_label"]


def test_hot_indexes_exist():
    from database.db import get_connection, init_db
    init_db()
    with get_connection() as conn:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_memories_user" in names
