"""Suggestions 1-33 (except 12, 28, 30) local tests."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from fastapi.testclient import TestClient
from main import app

c = TestClient(app)

def chat(msg):
    r = c.post("/api/chat", json={"message": msg})
    assert r.status_code == 200, r.text
    return r.json()["reply"]

def test_expense_and_report():
    assert "Expense saved" in chat("expense 700 petrol")
    assert "Expense report" in chat("expense report")

def test_customers_stock_appointments():
    assert "Udhar saved" in chat("udhar Bilal 3000")
    assert "Bilal" in chat("my customers")
    assert "Low stock" in chat("stock cables 2 pcs")
    assert "Appointment saved" in chat("appointment dentist tomorrow at 4pm")

def test_drafts_never_send():
    assert "Draft only" in chat("email draft: quotation request")
    reply = chat("whatsapp draft: rate kya hai")
    assert "Draft only" in reply and "never sends" in reply

def test_health_travel_cv_usage():
    assert "Health saved" in chat("health weight 78 kg")
    assert "Travel plan" in chat("travel Hunza 4 days")
    assert "Interview prep" in chat("interview prep")
    assert "Usage report" in chat("usage report")

def test_hadith_careful():
    reply = chat("hadith sabar")
    assert "sunnah.com" in reply and "will not quote" in reply

def test_backup_restore_roundtrip():
    r = c.get("/api/backup")
    assert r.status_code == 200 and len(r.content) > 100
    r2 = c.post("/api/backup/restore",
                files={"file": ("b.zip", r.content, "application/zip")})
    assert r2.status_code == 200 and "expenses" in r2.json()["restored"]

def test_kids_role_permissions():
    from services.auth_users import ROLE_PERMISSIONS as PERMISSIONS
    assert PERMISSIONS["kids"] == {"chat", "dictionary", "memory"}
    assert "nettools" not in PERMISSIONS["limited"]

def test_reminder_and_briefing():
    assert "Reminder saved" in chat("remind me to call bhai tomorrow at 5pm")
    assert "briefing" in chat("morning briefing").lower()

def test_nettools_subnet_and_safety():
    assert "254" in chat("subnet 192.168.1.0/24")
    from services.nettools import ping
    try:
        ping("169.254.169.254")
        raise AssertionError("metadata host must be blocked")
    except ValueError:
        pass

def test_docgen_invoice():
    reply = chat("make invoice: Ahmed, cable 1000; switch 5000")
    assert "6,000" in reply

def test_greeting_name_per_user():
    """Yasir sees Yasir, Ahad sees Ahad — never a fixed name."""
    import uuid
    suffix = uuid.uuid4().hex[:6]
    tokens = {}
    for name in (f"yasir{suffix}", f"ahad{suffix}"):
        r = c.post("/api/auth/register",
                   json={"username": name, "password": "testpass123"})
        assert r.status_code in (200, 201), r.text
        tokens[name] = r.json().get("token")
    # Invite mode may pend later users; approve via first/owner if needed.
    for name, token in tokens.items():
        if token:
            r = c.post("/api/chat", json={"message": "what is my name?"},
                       headers={"Authorization": f"Bearer {token}"})
            assert name.capitalize() in r.json()["reply"], r.json()
            r = c.get("/api/auth/me",
                      headers={"Authorization": f"Bearer {token}"})
            assert r.json()["user"]["username"] == name

def test_super_admin_yasir_only():
    """Only username yasir is super admin; ahad denied; training visible."""
    def reg(name):
        r = c.post("/api/auth/register",
                   json={"username": name, "password": "testpass123"})
        return r.json().get("token")
    # yasir may already exist from earlier runs in this DB; login then.
    yasir_token = reg("yasir")
    if not yasir_token:
        r = c.post("/api/auth/login",
                   json={"username": "yasir", "password": "testpass123"})
        yasir_token = r.json().get("token")
    ahad_token = reg("ahad_admin_test")
    if not ahad_token:
        r = c.post("/api/auth/login",
                   json={"username": "ahad_admin_test",
                         "password": "testpass123"})
        ahad_token = r.json().get("token")
    assert yasir_token and ahad_token
    hy = {"Authorization": f"Bearer {yasir_token}"}
    ha = {"Authorization": f"Bearer {ahad_token}"}
    # Ahad gives training.
    c.post("/api/chat", headers=ha,
           json={"message": "remember this: AhadTrainingZqx router note"})
    # Ahad cannot see admin data.
    assert c.get("/api/admin/training", headers=ha).status_code == 403
    # Yasir sees Ahad's training with user/type/content.
    r = c.get("/api/admin/training?q=AhadTrainingZqx", headers=hy)
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert any(i["user"] == "ahad_admin_test" for i in items), items
    # Registering can never create another super admin.
    from services.auth_users import is_super_admin, set_role
    me = c.get("/api/auth/me", headers=ha).json()["user"]
    assert not is_super_admin(me["id"])
    assert set_role(me["id"], "owner") is False

def test_ollama_only_for_yasir():
    """Normal user: no Ollama, corpus/dictionary ok, own key allowed."""
    def token_for(name):
        r = c.post("/api/auth/login",
                   json={"username": name, "password": "testpass123"})
        if r.json().get("token"):
            return r.json()["token"]
        r = c.post("/api/auth/register",
                   json={"username": name, "password": "testpass123"})
        return r.json().get("token")
    hy = {"Authorization": f"Bearer {token_for('yasir')}"}
    ha = {"Authorization": f"Bearer {token_for('ahad_admin_test')}"}
    # Ahad cannot select Ollama.
    r = c.post("/api/ai-providers/select", headers=ha,
               json={"provider": "ollama"})
    assert r.status_code in (400, 403, 422), r.text
    # Ahad chat without key: locked note, not Ollama source.
    r = c.post("/api/chat", headers=ha,
               json={"message": "explain quantum gravity in detail please"})
    assert "only for the owner, Yasir" in r.json()["reply"]
    assert r.json().get("source") != "ollama"
    # Corpus/dictionary still work for Ahad.
    r = c.post("/api/chat", headers=ha, json={"message": "meaning of network"})
    assert "network" in r.json()["reply"].lower()
    # Ahad can save + select own key.
    r = c.post("/api/ai-providers/gemini", headers=ha,
               json={"api_key": "test-key-1234", "model": "gemini-2.0-flash"})
    assert r.status_code == 200, r.text
    r = c.post("/api/ai-providers/select", headers=ha,
               json={"provider": "gemini"})
    assert r.status_code == 200, r.text
    # Yasir can select Ollama.
    r = c.post("/api/ai-providers/select", headers=hy,
               json={"provider": "ollama"})
    assert r.status_code == 200, r.text
    from services.brain import ollama_allowed
    from services.auth_users import current_user_id
    # uid 0 local dev allowed; real check is via endpoints above.
    assert ollama_allowed() is True
