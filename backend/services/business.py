"""Expenses, customers/udhar/orders, inventory, appointments,
meetings — per-user business + life tools for chat. Isolation:
every query scoped to current_user_id."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

from database.db import get_connection, init_db
from services.auth_users import current_user_id

CATEGORIES = {
    "petrol": "transport", "diesel": "transport", "fuel": "transport",
    "chai": "food", "khana": "food", "lunch": "food", "dinner": "food",
    "grocery": "food", "bijli": "bills", "electricity": "bills",
    "internet": "bills", "mobile": "bills", "rent": "rent",
    "kiraya": "rent", "salary": "salary", "tankhwah": "salary",
    "kapra": "textile", "fabric": "textile", "yarn": "textile",
    "dawai": "health", "medicine": "health", "doctor": "health",
}


def _uid() -> int:
    return current_user_id.get()


def add_expense(amount: float, note: str, category: str | None = None) -> dict:
    init_db()
    cat = category or next((v for k, v in CATEGORIES.items()
                            if k in note.lower()), "general")
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO expenses (amount, category, note, spent_at, user_id)"
            " VALUES (?, ?, ?, ?, ?)",
            (amount, cat, note, datetime.now().isoformat(timespec="seconds"), _uid()))
        conn.commit()
        row = conn.execute("SELECT * FROM expenses WHERE id = ?",
                           (cur.lastrowid,)).fetchone()
    return dict(row)


def parse_expense(message: str) -> dict | None:
    m = re.match(r"(?:expense|kharcha|kharch|spent|spend)\s+(?:rs\.?|pkr)?\s*"
                 r"([\d,]+(?:\.\d+)?)\s*(.*)$", message.strip(), re.I)
    if not m:
        m = re.match(r"(?:expense|kharcha)\s+(.+?)\s+(?:rs\.?|pkr)?\s*"
                     r"([\d,]+(?:\.\d+)?)$", message.strip(), re.I)
        if m:
            return {"amount": float(m.group(2).replace(",", "")),
                    "note": m.group(1).strip()}
        return None
    return {"amount": float(m.group(1).replace(",", "")),
            "note": (m.group(2) or "expense").strip()}


def expense_report(period: str = "month") -> dict:
    init_db()
    since = (datetime.now() - timedelta(days=30 if period == "month" else 1)
             ).isoformat()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT category, SUM(amount) total, COUNT(*) n FROM expenses"
            " WHERE user_id = ? AND spent_at >= ? GROUP BY category"
            " ORDER BY total DESC", (_uid(), since)).fetchall()
        recent = conn.execute(
            "SELECT * FROM expenses WHERE user_id = ? ORDER BY id DESC LIMIT 10",
            (_uid(),)).fetchall()
    total = sum(r["total"] for r in rows)
    lines = [f"## Expense report ({period})", "",
             f"**Summary:** Total PKR {total:,.0f}.", ""]
    if rows:
        lines += ["| Category | Amount (PKR) | Items |", "|---|---:|---:|"]
        lines += [f"| {r['category']} | {r['total']:,.0f} | {r['n']} |" for r in rows]
        lines.append("")
    if recent:
        lines.append("## Recent")
        lines += [f"- PKR {r['amount']:,.0f} — {r['note']} ({r['category']})"
                  for r in recent]
    return {"total": total, "by_category": [dict(r) for r in rows],
            "markdown": "\n".join(lines)}


# --- Customers / udhar / orders ---------------------------------------------
def upsert_customer(name: str, phone: str = "", balance_delta: float = 0,
                    note: str = "") -> dict:
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM customers WHERE user_id = ? AND lower(name) = lower(?)",
            (_uid(), name.strip())).fetchone()
        if row:
            conn.execute(
                "UPDATE customers SET balance = balance + ?,"
                " phone = CASE WHEN ? != '' THEN ? ELSE phone END,"
                " notes = CASE WHEN ? != '' THEN ? ELSE notes END WHERE id = ?",
                (balance_delta, phone, phone, note, note, row["id"]))
            cid = row["id"]
        else:
            cur = conn.execute(
                "INSERT INTO customers (name, phone, balance, notes, user_id)"
                " VALUES (?, ?, ?, ?, ?)",
                (name.strip(), phone, balance_delta, note, _uid()))
            cid = cur.lastrowid
        conn.commit()
        return dict(conn.execute("SELECT * FROM customers WHERE id = ?",
                                 (cid,)).fetchone())


def list_customers() -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM customers WHERE user_id = ? ORDER BY balance DESC",
            (_uid(),)).fetchall()
    return [dict(r) for r in rows]


def add_order(customer_name: str, item: str, amount: float = 0) -> dict:
    cust = upsert_customer(customer_name)
    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO customer_orders (customer_id, item, amount, user_id)"
            " VALUES (?, ?, ?, ?)", (cust["id"], item, amount, _uid()))
        conn.commit()
        row = conn.execute("SELECT * FROM customer_orders WHERE id = ?",
                           (cur.lastrowid,)).fetchone()
    return {**dict(row), "customer": cust["name"]}


def list_orders(status: str | None = None) -> list[dict]:
    init_db()
    q = ("SELECT o.*, c.name customer FROM customer_orders o"
         " JOIN customers c ON c.id = o.customer_id WHERE o.user_id = ?")
    args: list = [_uid()]
    if status:
        q += " AND o.status = ?"
        args.append(status)
    with get_connection() as conn:
        return [dict(r) for r in conn.execute(q + " ORDER BY o.id DESC", args)]


# --- Inventory ----------------------------------------------------------------
def set_stock(item: str, quantity: float, unit: str = "pcs",
              low_at: float = 5) -> dict:
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM inventory WHERE user_id = ? AND lower(item) = lower(?)",
            (_uid(), item.strip())).fetchone()
        if row:
            conn.execute("UPDATE inventory SET quantity = ?, unit = ?, low_at = ?"
                         " WHERE id = ?", (quantity, unit, low_at, row["id"]))
            iid = row["id"]
        else:
            cur = conn.execute(
                "INSERT INTO inventory (item, quantity, unit, low_at, user_id)"
                " VALUES (?, ?, ?, ?, ?)", (item.strip(), quantity, unit, low_at, _uid()))
            iid = cur.lastrowid
        conn.commit()
        return dict(conn.execute("SELECT * FROM inventory WHERE id = ?",
                                 (iid,)).fetchone())


def list_stock(low_only: bool = False) -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM inventory WHERE user_id = ? ORDER BY quantity ASC",
            (_uid(),)).fetchall()
    out = [dict(r) for r in rows]
    return [r for r in out if r["quantity"] <= r["low_at"]] if low_only else out


# --- Appointments ---------------------------------------------------------------
def add_appointment(title: str, starts_at: str, note: str = "") -> dict:
    init_db()
    when = datetime.fromisoformat(starts_at)
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO appointments (title, starts_at, note, user_id)"
            " VALUES (?, ?, ?, ?)", (title, when.isoformat(timespec="seconds"),
                                     note, _uid()))
        conn.commit()
        return dict(conn.execute("SELECT * FROM appointments WHERE id = ?",
                                 (cur.lastrowid,)).fetchone())


def list_appointments(upcoming_only: bool = True) -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM appointments WHERE user_id = ? ORDER BY starts_at ASC",
            (_uid(),)).fetchall()
    out = [dict(r) for r in rows]
    if upcoming_only:
        now = datetime.now().isoformat()
        out = [r for r in out if r["starts_at"] >= now]
    return out


# --- Meetings -------------------------------------------------------------------
def save_meeting(title: str, transcript: str) -> dict:
    """Extractive summary + action items from a transcript (local)."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", transcript)
                 if len(s.strip()) > 15]
    summary = " ".join(sentences[:4]) or transcript[:500]
    actions = [s for s in sentences
               if re.search(r"\b(will|karna|karenge|send|bhejna|check|follow|"
                            r"deadline|tomorrow|kal|assign|task)\b", s, re.I)][:10]
    init_db()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO meetings (title, transcript, summary, action_items, user_id)"
            " VALUES (?, ?, ?, ?, ?)",
            (title or "Meeting", transcript, summary, json.dumps(actions), _uid()))
        conn.commit()
        row = conn.execute("SELECT * FROM meetings WHERE id = ?",
                           (cur.lastrowid,)).fetchone()
    d = dict(row)
    d["action_items"] = json.loads(d["action_items"] or "[]")
    d["markdown"] = (f"## Meeting notes: {d['title']}\n\n"
                     f"**Summary:** {summary}\n\n## Action items\n"
                     + ("\n".join(f"- [ ] {a}" for a in actions)
                        or "- None found."))
    return d


def list_meetings() -> list[dict]:
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, title, summary, created_at FROM meetings"
            " WHERE user_id = ? ORDER BY id DESC LIMIT 20", (_uid(),)).fetchall()
    return [dict(r) for r in rows]
