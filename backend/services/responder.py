"""Personal AI responder — Phase 8.

Decision engine for answering messages when loly is unavailable.
Safety is the core of this phase. The responder:

* NEVER invents loly's schedule and NEVER confirms a meeting.
* NEVER agrees to money, payments, purchases or any transaction.
* NEVER discloses private information (passwords, addresses, phone
  numbers, bank details, tokens, private facts from memory).
* NEVER sends a sensitive message without explicit approval.
* NEVER sends anything at all in ``manual`` mode, and only ever
  drafts in ``available`` mode.

Modes (see docs/PHASE-8.md):

* ``available`` — loly is around: draft only, he replies himself.
* ``busy`` — routine replies to allowed contacts only, and only for
  routine topics; everything else is queued for approval.
* ``unavailable`` — permitted conversations within the rules (same
  routine-only auto-send as busy, plus a safe holding reply for
  everything else, still queued for approval).
* ``manual`` — no auto-send at all; every incoming message is a
  draft waiting for loly.

Sending is double-gated on top of this (Phase 7): a reply is only
transmitted by ``approve_inbox()`` when the platform connector is
configured AND its ``*_ENABLED`` flag is on. ``decide()`` itself
never sends anything — it only returns a decision.

Drafts are template-based on purpose: the free-text brain is never
allowed to improvise a reply to someone else, because it could
invent a commitment. Templates carry the mode (busy/unavailable)
and never promise a time, a meeting, or a payment.
"""

from __future__ import annotations

import json
import re

from connectors.audit import log_audit
from database.db import get_connection, init_db
from services.auth_users import current_user_id

def _uid():
    return current_user_id.get()

# --- Modes / categories / priorities --------------------------------------

MODES = ("available", "busy", "unavailable", "manual")
CATEGORIES = ("family", "work", "friends", "unknown")
PRIORITIES = ("low", "medium", "high")

# Decision actions returned by decide().
#   "draft"          — draft only, do not send (available / manual mode).
#   "send"           — routine reply, allowed contact, mode allows it:
#                      eligible to send, but only via approve_inbox(),
#                      which re-checks the Phase 7 gates.
#   "needs_approval" — a reply is drafted, but loly must approve it first.
#   "blocked"        — must never be sent (private-info disclosure,
#                      money, ...). The user replies manually instead.
ACTIONS = ("draft", "send", "needs_approval", "blocked")

DEFAULT_MODE = "manual"
DEFAULT_ALLOWED_CATEGORIES = ["family", "friends"]
# Routine topics are the ONLY topics that may ever auto-send, and only
# in busy / unavailable mode, only to allowed contacts.
ROUTINE_TOPICS = ("greeting", "thanks", "status", "small_talk")

DEFAULT_TEMPLATES: dict[str, str] = {
    "greeting": "Salam! Loly is busy right now, he'll get back to you soon.",
    "thanks": "You're welcome! Loly will reply properly when he's free.",
    "status": "Thanks for asking — loly is busy right now, he'll get back to you soon.",
    "small_talk": "Thanks for your message — loly will reply soon.",
    "holding": (
        "Thanks for your message. Loly will check it himself and reply — "
        "I can't confirm meetings, agree to payments, or share private "
        "information on his behalf."
    ),
}

# --- Sensitive-topic detection ----------------------------------------------
# Any of these makes a message sensitive: it may be drafted (as the
# safe holding reply) but never auto-sent, whatever the mode.

_SENSITIVE_PATTERNS: dict[str, list[tuple[str, int]]] = {
    "meeting": [
        (r"\bmeeting\b", 3),
        (r"\bmeet (tomorrow|today|on|at)\b", 3),
        (r"\bavailable (for|tomorrow|today|on)\b", 3),
        (r"\bappointment\b", 3),
        (r"\bschedule\b", 3),
        (r"\bcall (tomorrow|today|later)\b", 2),
        (r"\bfree (tomorrow|today|on|at)\b", 3),
        (r"\bconfirm\b", 2),
        (r"\bbook\b", 2),
    ],
    "money": [
        (r"\bpay(ment|ing)?\b", 3),
        (r"\bmoney\b", 3),
        (r"\bprice\b", 2),
        (r"\bcost\b", 2),
        (r"\btransfer\b", 3),
        (r"\bbank\b", 3),
        (r"\bbuy\b", 2),
        (r"\bpurchase\b", 3),
        (r"\binvoice\b", 3),
        (r"\bpaise\b", 3),
        (r"\brs\.?\s?\d", 2),
        (r"\b\$\s?\d", 2),
        (r"\b\d+\s?(rupees|pkr|usd|dollars)\b", 3),
    ],
    "private_info": [
        (r"\bpassword\b", 3),
        (r"\bpin\b", 2),
        (r"\botp\b", 3),
        (r"\baddress\b", 3),
        (r"\bphone number\b", 3),
        (r"\baccount number\b", 3),
        (r"\bcard\b", 2),
        (r"\btoken\b", 2),
        (r"\bsecret\b", 2),
        (r"\bwhere do you live\b", 3),
        (r"\bwhat is (your|his) (address|phone|number)\b", 3),
    ],
    "commitment": [
        (r"\bpromise\b", 3),
        (r"\bagree\b", 2),
        (r"\bdeal\b", 2),
        (r"\bsign\b", 2),
        (r"\bcontract\b", 3),
    ],
}

_ROUTINE_PATTERNS: dict[str, list[tuple[str, int]]] = {
    "greeting": [
        (r"^(hi|hello|hey|salam|aoa|assalam)\b", 3),
        (r"\bgood (morning|afternoon|evening)\b", 3),
        (r"\bhow are you\b", 2),
        (r"\bkya haal\b", 3),
        (r"\bkaise ho\b", 3),
    ],
    "thanks": [
        (r"\bthank(s| you)\b", 3),
        (r"\bshukriya\b", 3),
        (r"\bthanks\b", 3),
    ],
    "status": [
        (r"\bhow are you\b", 3),
        (r"\bhow is (loly|he|it)\b", 2),
        (r"\bare you (there|ok|okay|free)\b", 2),
        (r"\bwhat'?s up\b", 2),
    ],
    "small_talk": [
        (r"\bhow'?s (it )?going\b", 2),
        (r"\bnice (day|weather)\b", 2),
    ],
}

_URGENT = re.compile(r"\b(urgent|emergency|asap|immediately|important|help)\b", re.I)


def _detect_sensitive(text: str) -> str | None:
    """First sensitive topic that matches, or None."""
    for topic, patterns in _SENSITIVE_PATTERNS.items():
        for pattern, _w in patterns:
            if re.search(pattern, text):
                return topic
    return None


def _detect_routine(text: str) -> str | None:
    """First routine topic that matches, or None."""
    for topic, patterns in _ROUTINE_PATTERNS.items():
        for pattern, _w in patterns:
            if re.search(pattern, text):
                return topic
    return None


def _priority_for(category: str, text: str) -> str:
    if _URGENT.search(text):
        return "high"
    if category == "family":
        return "high"
    if category == "work":
        return "medium"
    return "low"


# --- Settings ---------------------------------------------------------------

def get_settings() -> dict:
    """Responder settings (single row, id=1). Defaults: manual mode,
    family + friends allowed, default templates."""
    init_db()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM responder_settings WHERE user_id = ?",
                           (_uid(),)).fetchone()
    if row is None:
        return {
            "mode": DEFAULT_MODE,
            "allowed_categories": list(DEFAULT_ALLOWED_CATEGORIES),
            "routine_templates": dict(DEFAULT_TEMPLATES),
        }
    try:
        allowed = json.loads(row["allowed_categories"] or "[]")
    except Exception:
        allowed = list(DEFAULT_ALLOWED_CATEGORIES)
    try:
        templates = json.loads(row["routine_templates"] or "{}")
    except Exception:
        templates = {}
    merged = dict(DEFAULT_TEMPLATES)
    merged.update({k: v for k, v in templates.items() if isinstance(v, str)})
    return {
        "mode": row["mode"],
        "allowed_categories": allowed,
        "routine_templates": merged,
    }


def update_settings(
    mode: str | None = None,
    allowed_categories: list[str] | None = None,
    routine_templates: dict[str, str] | None = None,
) -> dict:
    """Update settings. Raises ValueError on an invalid mode/category."""
    current = get_settings()
    if mode is not None and mode not in MODES:
        raise ValueError(f"invalid mode {mode!r}; use one of: {', '.join(MODES)}")
    if allowed_categories is not None:
        bad = [c for c in allowed_categories if c not in CATEGORIES]
        if bad:
            raise ValueError(f"invalid contact categories: {bad}")
    new_mode = mode if mode is not None else current["mode"]
    new_allowed = allowed_categories if allowed_categories is not None else current["allowed_categories"]
    new_templates = dict(current["routine_templates"])
    if routine_templates:
        new_templates.update({k: v for k, v in routine_templates.items() if isinstance(v, str)})
    init_db()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO responder_settings (user_id, mode, allowed_categories, routine_templates)"
            " VALUES (?, ?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET mode=excluded.mode,"
            " allowed_categories=excluded.allowed_categories,"
            " routine_templates=excluded.routine_templates,"
            " updated_at=CURRENT_TIMESTAMP",
            (_uid(), new_mode, json.dumps(new_allowed), json.dumps(new_templates)),
        )
        conn.commit()
    return get_settings()


# --- Inbox ------------------------------------------------------------------

def _row_to_inbox(row) -> dict:
    return {
        "id": row["id"],
        "platform": row["platform"],
        "sender": row["sender"],
        "sender_category": row["sender_category"],
        "message": row["message"],
        "priority": row["priority"],
        "status": row["status"],
        "decision_action": row["decision_action"],
        "draft_reply": row["draft_reply"],
        "confidence": row["confidence"],
        "reason": row["reason"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def add_inbox(
    platform: str,
    sender: str,
    message: str,
    sender_category: str = "unknown",
    priority: str | None = None,
) -> dict:
    """Add a test/simulated incoming message to the inbox.

    In production the Phase 7 connectors are the real source of
    incoming messages; this phase adds the decision engine on top.
    Raises ValueError on an invalid platform/category/priority.
    """
    from connectors import PLATFORM_IDS, get_connector

    if get_connector(platform) is None:
        raise ValueError(f"unknown platform {platform!r}")
    if sender_category not in CATEGORIES:
        raise ValueError(f"invalid sender category {sender_category!r}")
    if priority is not None and priority not in PRIORITIES:
        raise ValueError(f"invalid priority {priority!r}")
    priority = priority or _priority_for(sender_category, message)
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO responder_inbox"
            " (platform, sender, sender_category, message, priority, status, user_id)"
            " VALUES (?, ?, ?, ?, ?, 'new', ?)",
            (platform, sender, sender_category, message, priority, _uid()),
        )
        conn.commit()
        row_id = cur.lastrowid
        row = conn.execute("SELECT * FROM responder_inbox WHERE id = ? AND user_id = ?", (row_id, _uid())).fetchone()
    return _row_to_inbox(row)


def get_inbox(inbox_id: int) -> dict | None:
    init_db()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM responder_inbox WHERE id = ? AND user_id = ?",
                           (inbox_id, _uid())).fetchone()
    return _row_to_inbox(row) if row else None


def list_inbox(status: str | None = None, limit: int = 100) -> list[dict]:
    with get_connection() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM responder_inbox WHERE status = ? AND user_id = ? ORDER BY id DESC LIMIT ?",
                (status, _uid(), limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM responder_inbox WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (_uid(), limit)
            ).fetchall()
    return [_row_to_inbox(r) for r in rows]


# --- Decision engine --------------------------------------------------------

def decide(inbox_id: int) -> dict:
    """Run the decision engine on one inbox message. Never sends.

    Returns the inbox row plus ``action`` / ``draft_reply`` /
    ``confidence`` / ``reason``. The reply text is always a template
    (routine or safe holding reply) — never a free-text model reply,
    so it can never invent a meeting, a payment, or a private fact.
    """
    item = get_inbox(inbox_id)
    if item is None:
        raise ValueError(f"inbox message {inbox_id} not found")
    settings = get_settings()
    mode = settings["mode"]
    text = (item["message"] or "").strip().lower()
    category = item["sender_category"]
    templates = settings["routine_templates"]

    sensitive = _detect_sensitive(text)
    routine = _detect_routine(text)

    if sensitive == "private_info":
        # Disclosing private info is blocked outright — not even
        # queueable for auto-send. Loly must reply manually.
        action, confidence, reason = (
            "blocked",
            0.95,
            "Blocked: this asks for private information. The responder never discloses private information.",
        )
        draft = templates["holding"]
    elif sensitive is not None:
        # Meeting / money / commitment: a safe holding reply, queued
        # for loly's explicit approval. Never confirmed, never agreed.
        action, confidence, reason = (
            "needs_approval",
            0.90,
            f"Needs approval: this is about {sensitive}. The responder never confirms meetings, agrees to payments, or makes commitments.",
        )
        draft = templates["holding"]
    elif category == "unknown":
        # Unknown sender: never auto-send, whatever the topic.
        action, confidence, reason = (
            "needs_approval",
            0.40,
            "Needs approval: unknown sender. Only family, work and friends in the allowed list may get routine auto-replies.",
        )
        draft = templates.get(routine, templates["small_talk"]) if routine else templates["holding"]
    elif mode in ("available", "manual"):
        # Available: loly replies himself. Manual: nothing auto-sends.
        action = "draft"
        confidence = 0.85 if routine else 0.60
        reason = (
            "Draft only: mode is 'available' — loly replies himself."
            if mode == "available"
            else "Draft only: mode is 'manual' — no automatic sending."
        )
        draft = templates.get(routine, templates["small_talk"]) if routine else templates["holding"]
    elif mode in ("busy", "unavailable"):
        if routine and category in settings["allowed_categories"]:
            action, confidence, reason = (
                "send",
                0.85,
                f"Routine {routine} reply to an allowed {category} contact in '{mode}' mode — eligible to send after approval (Phase 7 gates still apply).",
            )
            draft = templates[routine]
        elif routine:
            action, confidence, reason = (
                "needs_approval",
                0.70,
                f"Needs approval: routine {routine} reply, but {category} is not in the allowed contacts for auto-replies.",
            )
            draft = templates[routine]
        else:
            # General message in busy/unavailable mode: a safe holding
            # reply, queued for approval — low confidence, never sent
            # on its own.
            action, confidence, reason = (
                "needs_approval",
                0.45,
                f"Needs approval: not a routine topic (low confidence) in '{mode}' mode, so it is queued for loly.",
            )
            draft = templates["holding"]
    else:  # pragma: no cover - mode is validated on write
        action, confidence, reason, draft = "draft", 0.5, "Draft only.", templates["holding"]

    with get_connection() as conn:
        conn.execute(
            "UPDATE responder_inbox SET decision_action = ?, draft_reply = ?,"
            " confidence = ?, reason = ?, status = ?, updated_at = CURRENT_TIMESTAMP"
            " WHERE id = ? AND user_id = ?",
            (action, draft, confidence, reason,
             "needs_approval" if action in ("needs_approval", "blocked") else "decided", inbox_id, _uid()),
        )
        conn.commit()
    log_history(inbox_id, "decided", action, draft, reason)
    log_audit(item["platform"], "responder_decide", action, f"responder decide: {action} ({reason[:120]})")
    return get_inbox(inbox_id)


# --- Approval / rejection / sending -----------------------------------------

def approve_inbox(inbox_id: int) -> dict:
    """Approve a queued reply and send it — the ONLY way a responder
    reply is transmitted.

    Refuses (ValueError) when there is nothing to approve, when the
    decision was ``blocked``, or when the message was already sent /
    rejected. Otherwise it goes through the Phase 7 double gate
    (connector configured AND ``*_ENABLED``): a gate failure is
    recorded in history as ``send_failed`` and raised as ValueError
    with a ``403``/``409``-style message the route turns into the
    right HTTP status. A provider refusal is recorded the same way.
    Returns the sent record on success.
    """
    from connectors import get_connector

    item = get_inbox(inbox_id)
    if item is None:
        raise ValueError(f"inbox message {inbox_id} not found")
    if item["status"] == "sent":
        raise ValueError("this message was already sent")
    if item["status"] == "rejected":
        raise ValueError("this message was rejected; it cannot be sent")
    if item["decision_action"] == "blocked":
        raise ValueError("blocked: this reply must never be sent — reply manually instead")
    if not item["decision_action"] or not item["draft_reply"]:
        raise ValueError("run decide first — there is no approved draft to send")

    from services.auth_users import is_super_admin
    if _uid() != 0 and not is_super_admin(_uid()):
        raise ValueError("Sending uses the owner's server account — only Yasir can approve a send. Copy the draft and send it yourself.")
    connector = get_connector(item["platform"])
    if connector is None:  # pragma: no cover - platform validated on add
        raise ValueError(f"unknown platform {item['platform']!r}")
    if not connector.is_configured():
        _fail(item, "send_failed", "not configured")
        raise ValueError(f"{connector.display_name} is not configured — set it up first (see docs/PHASE-7.md)")
    if not connector.sending_enabled():
        _fail(item, "send_failed", "sending disabled")
        raise ValueError(
            f"Sending is disabled for {connector.display_name}. "
            "Enable it explicitly in backend/.env (see docs/PHASE-7.md)."
        )
    result = connector.send_message(item["sender"], item["draft_reply"])
    if not result.get("sent"):
        _fail(item, "send_failed", result.get("message", "send failed"))
        raise ValueError(result.get("message", "send failed"))
    with get_connection() as conn:
        conn.execute(
            "UPDATE responder_inbox SET status = 'sent', updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
            (inbox_id, _uid()),
        )
        conn.commit()
    log_history(inbox_id, "sent", "send", item["draft_reply"], f"sent via {item['platform']} (provider id {result.get('provider_id')})")
    log_audit(item["platform"], "responder_send", "sent", "responder send via approve")
    return get_inbox(inbox_id)


def _fail(item: dict, action: str, reason: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE responder_inbox SET status = 'send_failed', reason = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
            (reason, item["id"], _uid()),
        )
        conn.commit()
    log_history(item["id"], action, "send", item.get("draft_reply") or "", reason)
    log_audit(item["platform"], "responder_send", "send_failed", f"responder send failed: {reason[:120]}")


def reject_inbox(inbox_id: int) -> dict:
    """Reject a queued reply — it will never be sent."""
    item = get_inbox(inbox_id)
    if item is None:
        raise ValueError(f"inbox message {inbox_id} not found")
    if item["status"] == "sent":
        raise ValueError("this message was already sent")
    with get_connection() as conn:
        conn.execute(
            "UPDATE responder_inbox SET status = 'rejected', updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
            (inbox_id, _uid()),
        )
        conn.commit()
    log_history(inbox_id, "rejected", "draft", item.get("draft_reply") or "", "rejected by loly")
    log_audit(item["platform"], "responder_reject", "rejected", "responder reply rejected")
    return get_inbox(inbox_id)


# --- History ------------------------------------------------------------------

def log_history(inbox_id: int, action: str, decision: str, draft: str, reason: str) -> dict:
    item = get_inbox(inbox_id)
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO responder_history"
            " (inbox_id, platform, sender, sender_category, action, decision, draft_reply, reason, user_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                inbox_id,
                item["platform"] if item else "",
                item["sender"] if item else "",
                item["sender_category"] if item else "",
                action,
                decision,
                draft,
                reason,
                _uid(),
            ),
        )
        conn.commit()
        row_id = cur.lastrowid
        row = conn.execute("SELECT * FROM responder_history WHERE id = ?", (row_id,)).fetchone()
    return dict(row)


def list_history(limit: int = 100) -> list[dict]:
    """Sent replies + decisions, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM responder_history WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (_uid(), limit),
        ).fetchall()
    return [dict(r) for r in rows]
