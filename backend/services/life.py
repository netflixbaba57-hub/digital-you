"""Health record, travel plan, Quran/Hadith search, CV/interview,
backup/restore, usage report. Per-user where personal."""
from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path

import httpx

from core.config import settings
from database.db import get_connection, init_db
from services.auth_users import current_user_id


def _uid() -> int:
    return current_user_id.get()


# --- 25 Health record ---------------------------------------------------------
def health_tables() -> None:
    init_db()
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS health_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
            value TEXT NOT NULL, note TEXT DEFAULT '',
            user_id INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        conn.commit()


def add_health(kind: str, value: str, note: str = "") -> dict:
    health_tables()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO health_records (kind, value, note, user_id)"
            " VALUES (?, ?, ?, ?)", (kind, value, note, _uid()))
        conn.commit()
        return dict(conn.execute("SELECT * FROM health_records WHERE id = ?",
                                 (cur.lastrowid,)).fetchone())


def health_summary() -> str:
    health_tables()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM health_records WHERE user_id = ?"
            " ORDER BY id DESC LIMIT 30", (_uid(),)).fetchall()
    if not rows:
        return ("No health record yet. Say: health bp 120/80, "
                "health weight 78 kg, health sugar 110, medicine: name time")
    lines = ["## My health record", ""]
    lines += [f"- **{r['kind']}:** {r['value']} {r['note']} "
              f"({str(r['created_at'])[:10]})" for r in rows]
    lines.append("\n_Record only, not medical advice. For any problem, "
                 "see a doctor._")
    return "\n".join(lines)


# --- 26 Travel planner ----------------------------------------------------------
def travel_plan(destination: str, days: int = 3, budget: str = "") -> str:
    days = max(1, min(days, 14))
    lines = [f"## Travel plan: {destination} ({days} days)", "",
             f"**Summary:** Simple day-wise plan for {destination}."]
    if budget:
        lines.append(f"**Budget:** PKR {budget}")
    plan = ["Arrive, check in, rest, evening walk and dinner near hotel.",
            "Main sights in the morning, local food at lunch, market in evening.",
            "Day trip / nearby place, photos, buy gifts, pack in evening.",
            "Relax, cafe, last shopping, prepare return.",
            "Free day: repeat your favourite place, rest early."]
    for i in range(days):
        lines += ["", f"## Day {i + 1}", f"- {plan[min(i, len(plan) - 1)]}",
                  "- Keep ID, cash, charger and medicines with you."]
    lines += ["", "## Checklist",
              "- ID card / passport and copies",
              "- Hotel and ticket booking saved offline",
              "- Power bank, charger, medicines",
              "- Emergency contact and hotel address in phone",
              "", "**Suggestion:** Tell me dates and budget and I will "
              "make it tighter. Book tickets/hotel early for better price."]
    return "\n".join(lines)


# --- 27 Quran / Hadith ------------------------------------------------------------
def quran_search(query: str) -> str:
    """AlQuran Cloud open API. Urdu translation edition ur.jalandhry."""
    try:
        from urllib.parse import quote as _q
        r = httpx.get(f"https://api.alquran.cloud/v1/search/{_q(query, safe='')}/all/ur.jalandhry",
                      timeout=15)
        data = r.json().get("data", {})
        matches = data.get("matches", [])[:5]
        if not matches:
            # Try English translation search.
            r = httpx.get(f"https://api.alquran.cloud/v1/search/{_q(query, safe='')}/all/en.asad",
                          timeout=15)
            matches = r.json().get("data", {}).get("matches", [])[:5]
        if not matches:
            return (f"No ayat found for '{query}'. Try an Urdu/English word "
                    "like: quran sabar, quran patience")
        lines = [f"## Quran search: {query}", ""]
        for m in matches:
            surah = m.get("surah", {})
            lines.append(
                f"- **Surah {surah.get('englishName', '')} "
                f"({surah.get('number', '')}:{m.get('numberInSurah', '')})** — "
                f"{m.get('text', '')}")
        lines.append("\n_Source: AlQuran Cloud (Urdu translation: "
                     "Fateh Muhammad Jalandhry). Please verify with a "
                     "printed Quran / scholar for important matters._")
        return "\n".join(lines)
    except Exception:
        return "Quran search needs internet and it did not answer. Try again."


def hadith_note(query: str) -> str:
    return (f"## Hadith: {query}\n\n"
            "I will not quote a hadith from memory, because a wrong "
            "reference is a serious matter.\n\n"
            "- Search with reference on sunnah.com (Bukhari, Muslim, "
            "Abu Dawud, Tirmidhi collections with numbering).\n"
            "- Check the grade (sahih / hasan) shown there.\n"
            "- For a fatwa or personal ruling, ask a qualified scholar.\n\n"
            f"[Search sunnah.com for '{query}']"
            f"(https://sunnah.com/search?q={__import__('urllib.parse', fromlist=['quote_plus']).quote_plus(query)})")


# --- 29 CV + interview --------------------------------------------------------------
def cv_markdown(details: str) -> str:
    parts = [p.strip() for p in re.split(r"[;\n]", details) if p.strip()]
    if parts:
        name = parts[0]
    else:
        from services.auth_users import username_for
        name = (username_for(_uid()) or "Yasir").capitalize()
    rest = parts[1:] if len(parts) > 1 else [
        "Network and server manager: MikroTik, pfSense, VMware ESXi, "
        "Windows Server, CCTV/NVR, PBX"]
    lines = [f"# {name}", "", "**Summary:** " + rest[0], "", "## Experience"]
    lines += [f"- {p}" for p in rest[1:]] or [
        "- Home/small-office network design, port forwarding, VPN",
        "- Windows/Linux servers, virtualization, backup",
        "- CCTV, PBX/Elastix, hotspot and user management"]
    lines += ["", "## Skills",
              "- MikroTik RouterOS, pfSense, OpenVPN",
              "- VMware ESXi, Windows Server, Ubuntu Linux",
              "- Troubleshooting, documentation, user support",
              "", "## Contact", "- Phone / email: add yours here",
              "", "_Say: make report CV ... to save as PDF, or edit this "
              "text and send. Add your real dates and phone before sending._"]
    return "\n".join(lines)


def interview_prep(role: str) -> str:
    return (f"## Interview prep: {role}\n\n"
            "**Summary:** Practice these answers out loud, 1 minute each.\n\n"
            "## Common questions\n"
            "1. Tell me about yourself. (Name, experience, strongest skill)\n"
            "2. Why should we hire you? (Give one real result with numbers)\n"
            "3. A hard problem you solved? (Problem, steps, result)\n"
            "4. How do you handle a user complaint? (Listen, check, fix, confirm)\n"
            "5. Where do you see yourself in 2 years?\n\n"
            "## Day checklist\n"
            "- CV printed, ID card, certificates copies\n"
            "- Reach 15 minutes early, dress clean and simple\n"
            "- Ask one good question about the job at the end\n\n"
            "**Suggestion:** Say 'interview practice' and answer me; "
            "I will check your answer.")


# --- 31 Backup / restore --------------------------------------------------------------
def backup_zip() -> bytes:
    """Per-user JSON backup (own rows only) as a zip."""
    init_db()
    tables = ["memories", "expenses", "customers", "customer_orders",
              "inventory", "appointments", "meetings", "health_records",
              "scheduled_reminders", "user_settings"]
    health_tables()
    data: dict = {"user_id": _uid(), "exported_at": datetime.now().isoformat(),
                  "tables": {}}
    with get_connection() as conn:
        for table in tables:
            try:
                rows = conn.execute(
                    f"SELECT * FROM {table} WHERE user_id = ?",
                    (_uid(),)).fetchall()
                data["tables"][table] = [dict(r) for r in rows]
            except Exception:
                data["tables"][table] = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("digital-you-backup.json",
                    json.dumps(data, ensure_ascii=False, indent=1, default=str))
    return buf.getvalue()


def restore_zip(raw: bytes) -> dict:
    """Restore own backup. Rows are re-owned to the current user.
    Zip-bomb guard: entry count + total uncompressed size capped.
    customer_orders restore with customer_id remapped to the newly
    inserted customer rows (never pointing at another user's row)."""
    init_db()
    health_tables()
    if len(raw) > 25 * 1024 * 1024:
        raise ValueError("backup file too large")
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        infos = zf.infolist()
        if not infos or len(infos) > 20:
            raise ValueError("not a Digital You backup")
        if sum(i.file_size for i in infos) > 20 * 1024 * 1024:
            raise ValueError("backup too large when opened")
        data = json.loads(zf.read(infos[0].filename).decode("utf-8"))
    counts: dict[str, int] = {}
    allowed = ["customers", "memories", "expenses", "inventory",
               "appointments", "meetings", "health_records",
               "scheduled_reminders", "user_settings", "customer_orders"]
    tables = data.get("tables") or {}
    customer_map: dict = {}
    with get_connection() as conn:
        for table in allowed:
            rows = tables.get(table)
            if not isinstance(rows, list):
                continue
            added = 0
            valid_cols = {r[1] for r in conn.execute(
                f"PRAGMA table_info({table})").fetchall()}
            for row in rows[:10000]:
                if not isinstance(row, dict):
                    continue
                old_id = row.get("id")
                row = {k: v for k, v in row.items() if k != "id"}
                row["user_id"] = _uid()
                if table == "memories" and str(row.get("source") or "").startswith("corpus:"):
                    row["source"] = "restored"
                if table == "customer_orders":
                    if row.get("customer_id") not in customer_map:
                        continue
                    row["customer_id"] = customer_map[row["customer_id"]]
                cols = [c for c in row if c in valid_cols]
                if not cols:
                    continue
                try:
                    cur = conn.execute(
                        f"INSERT INTO {table} ({', '.join(cols)})"
                        f" VALUES ({', '.join('?' * len(cols))})",
                        [row[c] for c in cols])
                    added += 1
                    if table == "customers" and old_id is not None:
                        customer_map[old_id] = cur.lastrowid
                except Exception:
                    continue
            counts[table] = added
        conn.commit()
    from services.memory_service import _invalidate_index
    _invalidate_index()
    return counts


# --- 33 Usage report ---------------------------------------------------------------------
def usage_report() -> dict:
    init_db()
    with get_connection() as conn:
        def count(sql: str, args=(_uid(),)) -> int:
            try:
                return conn.execute(sql, args).fetchone()[0]
            except Exception:
                return 0
        report = {
            "chats": count("SELECT COUNT(*) FROM conversations WHERE user_id = ?"),
            "memories": count("SELECT COUNT(*) FROM memories WHERE user_id = ?"),
            "corpus": count("SELECT COUNT(*) FROM memories WHERE user_id = 0"
                            " AND source LIKE 'corpus:%'", ()),
            "expenses": count("SELECT COUNT(*) FROM expenses WHERE user_id = ?"),
            "reminders": count("SELECT COUNT(*) FROM scheduled_reminders"
                               " WHERE user_id = ?"),
            "meetings": count("SELECT COUNT(*) FROM meetings WHERE user_id = ?"),
            "customers": count("SELECT COUNT(*) FROM customers WHERE user_id = ?"),
        }
    md = ("## Usage report\n\n| Item | Count |\n|---|---:|\n" +
          "\n".join(f"| {k} | {v} |" for k, v in report.items()) +
          "\n\n_Ollama is free and local. Paid AI keys, if you added any, "
          "are billed by that provider._")
    return {**report, "markdown": md}
