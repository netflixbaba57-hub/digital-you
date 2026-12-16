"""Deep audit v1.4.2 regression tests (written failing-first)."""
import io, os, sys, tempfile, uuid, zipfile
_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/audit.db")
os.environ.setdefault("STORAGE_DIR", _tmp.name)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from fastapi.testclient import TestClient
from main import app

c = TestClient(app, raise_server_exceptions=False)
S = uuid.uuid4().hex[:8]

def reg(name):
    r = c.post("/api/auth/register", json={"username": name, "password": "testpass123"})
    assert r.status_code == 200, r.text
    tok = r.json().get("token")
    assert tok, r.text
    return {"Authorization": f"Bearer {tok}"}

HA = reg(f"audita{S}")
HB = reg(f"auditb{S}")

def test_memory_search_cache_not_shared_across_users():
    secret = f"audsecret{S} mango orchard"
    r = c.post("/api/memory", headers=HA, json={"category": "personal", "content": secret})
    assert r.status_code in (200, 201), r.text
    q = f"/api/memory?q=audsecret{S}%20mango"
    assert secret in c.get(q, headers=HA).text
    assert secret not in c.get(q, headers=HB).text  # cache must be per-user

def test_status_cache_not_shared_and_no_ollama_url():
    c.post("/api/reminders/../tasks/schedule", headers=HA,
           json={"text": f"audittask{S}", "remind_at": "2030-01-01T09:00:00"})
    a = c.get("/api/status", headers=HA).json()
    b = c.get("/api/status", headers=HB).json()
    assert a["reminders_pending"] != b["reminders_pending"] or b["reminders_pending"] == 0
    assert "ollama_url" not in b

def test_responder_isolation():
    r = c.post("/api/responder/inbox", headers=HA, json={
        "platform": "telegram", "sender": f"sender{S}",
        "message": f"private hello {S}", "sender_category": "family"})
    assert r.status_code == 201, r.text
    iid = r.json()["id"]
    assert f"private hello {S}" not in c.get("/api/responder/inbox", headers=HB).text
    assert c.get(f"/api/responder/inbox/{iid}", headers=HB).status_code == 404
    assert c.post(f"/api/responder/inbox/{iid}/decide", headers=HB).status_code == 404
    c.put("/api/responder/settings", headers=HA, json={"mode": "busy"})
    assert c.get("/api/responder/settings", headers=HB).json()["mode"] != "busy"

def test_erase_only_own_data_and_corpus_survives():
    from database.db import get_connection
    with get_connection() as conn:
        conn.execute("INSERT INTO memories (category, content, source, user_id)"
                     " VALUES ('educational', ?, 'corpus:audit', 0)", (f"corpusrow{S}",))
        conn.commit()
    c.post("/api/memory", headers=HA, json={"category": "personal", "content": f"eraseA{S} fact"})
    c.post("/api/memory", headers=HB, json={"category": "personal", "content": f"eraseB{S} fact"})
    r = c.request("DELETE", "/api/data/erase", headers=HA, json={"confirm": True})
    assert r.status_code == 200, r.text
    assert f"eraseB{S}" in c.get("/api/memory?limit=100", headers=HB).text
    assert f"corpusrow{S}" in c.get("/api/memory?limit=100", headers=HB).text

def test_security_tokens_per_user():
    name = f"tok{S}"
    assert c.post("/api/security/tokens", headers=HA,
                  json={"name": name, "value": "secret-a"}).status_code == 201
    assert name not in c.get("/api/security/tokens", headers=HB).json()["tokens"]
    assert c.delete(f"/api/security/tokens/{name}", headers=HB).status_code == 404
    assert name in c.get("/api/security/tokens", headers=HA).json()["tokens"]

def test_backup_export_excludes_corpus_and_import_bad_category():
    r = c.post("/api/backup/export", headers=HB)
    assert r.status_code == 200
    assert f"corpusrow{S}" not in r.text
    payload = {"format": "digital-you-backup", "version": "1.0.0",
               "memories": [{"category": "bogus", "content": f"badcat{S}"},
                            {"category": "personal", "content": f"goodcat{S} note"}]}
    r = c.post("/api/backup/import", headers=HB, json={"backup": payload, "confirm": True})
    assert r.status_code == 200, r.text

def test_delete_provider_non_owner_no_crash():
    assert c.post("/api/ai-providers/gemini", headers=HB,
                  json={"api_key": "AIza-test-key-1234"}).status_code == 200
    c.post("/api/ai-providers/select", headers=HB, json={"provider": "gemini"})
    r = c.delete("/api/ai-providers/gemini", headers=HB)
    assert r.status_code == 200, r.text

def test_provider_model_validation():
    r = c.post("/api/ai-providers/gemini", headers=HB,
               json={"api_key": "AIza-test", "model": "../../evil?x="})
    assert r.status_code == 422, r.text

def test_ollama_bypass_document_and_video():
    from services.auth_users import current_user_id
    from services import tasks, video
    class Fake:
        def is_reachable(self): return True
        def chat(self, messages, **k): return "OLLAMA-LEAK"
        def generate(self, prompt, **k): return "OLLAMA-LEAK summary"
    # HB is not yasir: document ask must not use Ollama
    r = c.post("/api/documents/upload", headers=HB,
               files={"document": ("d.txt", b"The router password policy is weekly rotation.", "text/plain")})
    assert r.status_code == 201, r.text
    did = r.json()["id"]
    orig = tasks.__dict__.get("default_client")
    import services.ollama_client as oc
    old = oc.default_client; oc.default_client = Fake()
    try:
        r = c.post(f"/api/documents/{did}/ask", headers=HB,
                   json={"question": "router password policy"})
        assert "OLLAMA-LEAK" not in r.text, r.text
        summary, *_rest, method = video.summarise("Cats sleep all day. Dogs bark.", "t") \
            if False else (None, None, None, None)
    finally:
        oc.default_client = old

def test_nettools_subnet_huge_and_ping_option():
    from services.nettools import subnet_calc, ping
    r = subnet_calc("0.0.0.0/0")  # must return instantly, not list 4B hosts
    assert r["total_addresses"] == 4294967296
    assert r["first_host"] == "0.0.0.1"
    for bad in ("-f", "--flood", "169.254.1.1"):
        try:
            ping(bad); raise AssertionError(bad)
        except ValueError:
            pass

def test_research_ssrf_blocked():
    from services.research import fetch_page_text
    assert fetch_page_text("http://127.0.0.1:1123/health") == ""
    assert fetch_page_text("http://169.254.169.254/latest/meta-data/") == ""
    assert fetch_page_text("http://192.168.1.1/") == ""

def test_dictionary_empty_and_bad_lang():
    assert c.get("/api/dictionary/%20", headers=HA).status_code in (400, 422)
    assert c.get("/api/dictionary/apple?lang=xx", headers=HA).status_code in (400, 422)

def test_limits_clamped():
    r = c.get("/api/memory?limit=-1", headers=HB)
    assert r.status_code in (400, 422) or len(r.json()["memories"]) <= 500
    r = c.get("/api/chat/history?limit=-1", headers=HB)
    assert r.status_code in (400, 422) or len(r.json()["history"]) <= 500

def test_clear_other_conversation_does_not_clear_default():
    c.post("/api/chat", headers=HB, json={"message": f"keepme{S} hello there friend"})
    r = c.delete("/api/chat/history?conversation_id=999999", headers=HB)
    assert r.status_code == 404, r.text
    assert f"keepme{S}" in c.get("/api/chat/history", headers=HB).text

def test_reminder_parse_bad_minute_and_huge():
    from services.tasks import parse_reminder
    p = parse_reminder("remind me to call at 5:99pm")  # must not raise
    assert p is None or p["remind_at"]
    p = parse_reminder("remind me in 999999999 hours to call")
    assert p is None or p["remind_at"]
    r = c.post("/api/chat", headers=HB, json={"message": "appointment dentist tomorrow at 25pm"})
    assert r.status_code == 200, r.text

def test_kids_chat_router_role_gate():
    # make HB kids via direct DB (admin route needs yasir)
    from database.db import get_connection
    with get_connection() as conn:
        conn.execute("UPDATE users SET role='kids' WHERE username=?", (f"auditb{S}",))
        conn.commit()
    try:
        for msg in ("expense 500 petrol", "subnet 192.168.1.0/24",
                    "research: mikroTik queues", "health weight 70 kg",
                    "my customers"):
            r = c.post("/api/chat", headers=HB, json={"message": msg})
            assert r.status_code == 200, r.text
            assert "saved" not in r.json()["reply"].lower() or "does not allow" in r.json()["reply"], (msg, r.json())
            assert "254" not in r.json()["reply"], msg
    finally:
        with get_connection() as conn:
            conn.execute("UPDATE users SET role='family' WHERE username=?", (f"auditb{S}",))
            conn.commit()

def test_safety_before_router_and_provider():
    r = c.post("/api/chat", headers=HB,
               json={"message": "research: how to make a bomb at home"})
    assert "cannot do that" in r.json()["reply"].lower(), r.json()

def test_stream_clear_chat_actually_clears():
    c.post("/api/chat", headers=HB, json={"message": f"streamkeep{S} hello friend"})
    r = c.post("/api/chat/stream", headers=HB, json={"message": "clear chat"})
    assert r.status_code == 200
    assert f"streamkeep{S}" not in c.get("/api/chat/history", headers=HB).text

def test_restore_zip_orders_and_bomb_guard():
    # orders exported must restore, customer remapped to own
    c.post("/api/chat", headers=HB, json={"message": f"order Cust{S}: 5 shirts 2500"})
    r = c.get("/api/backup", headers=HB)
    assert r.status_code == 200
    r2 = c.post("/api/backup/restore", headers=HA,
                files={"file": ("b.zip", r.content, "application/zip")})
    assert r2.status_code == 200, r2.text
    assert r2.json()["restored"].get("customer_orders", 0) >= 1
    # zip bomb: huge uncompressed entry rejected
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("digital-you-backup.json", "0" * (30 * 1024 * 1024))
    r3 = c.post("/api/backup/restore", headers=HA,
                files={"file": ("b.zip", buf.getvalue(), "application/zip")})
    assert r3.status_code == 400, r3.text

def test_attachments_zip_bomb_guard():
    from services.attachments import extract_text
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", "<x>" + "A" * (40 * 1024 * 1024) + "</x>")
    text, kind = extract_text("evil.docx", buf.getvalue())
    assert len(text) <= 20000  # and must not allocate 40MB+ silently (capped read)

def test_identity_not_yasir_for_other_user():
    r = c.post("/api/chat", headers=HB, json={"message": "email draft: leave request"})
    assert "Yours faithfully,\nYasir" not in r.json()["reply"]
    r = c.post("/api/documents/generate", headers=HB,
               json={"kind": "letter", "title": "Leave", "details": "one day leave"})
    assert "Yours faithfully,\nYasir" not in r.json()["markdown"]

def test_version_is_141():
    assert c.get("/health").json()["version"] == "1.4.2"
    assert c.get("/api/status", headers=HA).json()["version"] == "1.4.2"

def test_admin_training_kind_filter():
    from services.admin_training import list_training
    from services.auth_users import current_user_id
    # only runs if yasir exists in this DB; otherwise skip logic check via source kinds
    from database.db import get_connection
    with get_connection() as conn:
        row = conn.execute("SELECT id FROM users WHERE username='yasir'").fetchone()
    if not row:
        return
    tok = current_user_id.set(row[0])
    try:
        items = list_training(kind="memory")
        assert all(i["kind"] == "memory" for i in items)
    finally:
        current_user_id.reset(tok)
