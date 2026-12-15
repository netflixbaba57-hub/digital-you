"""v1.2.1: chat image/diagram triggers + task-mode image + attachments."""
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp.name}/test.db")
os.environ.setdefault("STORAGE_DIR", _tmp.name)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from services.image_gen import detect_image_request, generate_image  # noqa: E402

client = TestClient(app)


def test_triggers():
    assert detect_image_request("network diagram banao") == "flowchart"
    assert detect_image_request("image create karo") == "image"
    assert detect_image_request("tasveer bana do") == "image"
    assert detect_image_request("network topology design karo") == "flowchart"
    assert detect_image_request("poster generate karo") == "image"
    assert detect_image_request("chart draw karo") == "flowchart"
    assert detect_image_request("image kya hoti hai?") is None
    assert detect_image_request("hello kaisa hai") is None


def test_network_diagram_default_nodes():
    r = generate_image("network diagram banao")
    assert r["ok"] and r["kind"] == "flowchart"
    assert r["steps"] == ["Internet", "MikroTik Router", "pfSense Firewall",
                          "Switch", "Wi-Fi AP", "Users / PCs"]
    assert r["size_bytes"] > 5000


def test_chat_image_and_diagram():
    r = client.post("/api/chat", json={"message": "network diagram banao"})
    assert r.status_code == 200 and r.json()["image_base64"]
    r = client.post("/api/chat", json={"message": "image create karo hospital"})
    assert r.status_code == 200 and r.json()["image_kind"] == "image"


def test_task_mode_returns_image():
    r = client.post("/api/tasks/run", json={"instruction": "network diagram banao"})
    assert r.status_code == 201
    assert r.json()["image_base64"] and r.json()["image_kind"] == "flowchart"


def _register(name):
    r = client.post("/api/auth/register",
                    json={"username": name, "password": "secret123"})
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_attachment_upload_extract_isolation_delete():
    ha = _register("attachusera")
    hb = _register("attachuserb")
    r = client.post("/api/attachments", headers=ha,
                    files={"file": ("../../notes.txt", b"Router IP 192.168.10.1 hai",
                                    "text/plain")})
    assert r.status_code == 201, r.text
    att = r.json()
    assert att["filename"] == "notes.txt" and att["kind"] == "text"
    assert "192.168.10.1" in att["summary"]
    # isolation: B ko A ki attachment nahi dikhti
    assert client.get("/api/attachments", headers=hb).json()["attachments"] == []
    assert len(client.get("/api/attachments", headers=ha).json()["attachments"]) == 1
    # chat context
    r = client.post("/api/chat", headers=ha, json={
        "message": "attached file me router IP kya hai?",
        "attachment_ids": [att["id"]]})
    assert r.status_code == 200
    # zip listing extract
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "hello zip")
    r = client.post("/api/attachments", headers=ha,
                    files={"file": ("pack.zip", buf.getvalue(), "application/zip")})
    assert r.status_code == 201 and r.json()["kind"] == "zip"
    assert "readme.txt" in r.json()["summary"]
    # delete + 404 dobara
    assert client.delete(f"/api/attachments/{att['id']}", headers=ha).status_code == 200
    assert client.delete(f"/api/attachments/{att['id']}", headers=ha).status_code == 404
