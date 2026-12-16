"""Chat-first router: every tab's work from the chat box.

English + Roman Urdu input triggers, simple English replies in chat.
Returns dict(reply, source, intent, tool, confidence, [image...],
[remembered]) or None to fall through to the normal brain.
Safety: read/status/remember only here; no sending, deleting,
commands or network changes from chat.
"""
from __future__ import annotations
import re

HELP = """I can do everything from this chat box. Try:
- meaning of network / network ka matlab (Dictionary)
- research: MikroTik queue (Research paper + memory)
- network diagram banao / image banao: hospital poster
- remember this: ... / what do you remember about me?
- my memories / search memory: port forward
- what have you learned? (My Brain) / learning on / learning off
- my videos / ask video: queue speed limit?
- linked apps status / test telegram
- server status / tools status / which AI is selected?
- my research papers / show paper 1
- remind me to call bhai tomorrow at 5pm / my reminders / morning briefing
- ping 192.168.1.1 / port check 192.168.1.1 80 / subnet 192.168.1.0/24
- make invoice: Customer, item 1000; item2 500 / letter banao: ... / report banao: ...
- my attachments / my documents
- who is the owner? / what is my name?
Type help any time to see this list."""


def _sender_name() -> str:
    try:
        from services.auth_users import current_user_id, username_for
        return (username_for(current_user_id.get()) or "Yasir").capitalize()
    except Exception:
        return "Yasir"


def _r(reply, intent, tool=None, **kw):
    return {"reply": reply, "source": intent if intent in ("dictionary","research","safety") else "chat-router", "model": "chat-router",
            "intent": intent, "tool": tool or intent, "confidence": 1.0, **kw}


def route(message: str, status_fn=None):
    msg = message.strip()
    low = msg.lower().strip(" .!?")
    from services import dictionary as dict_svc
    from services import research as research_svc
    from services import brain_profile as brain_svc
    from services import linked as linked_svc
    from services import conversation as conv_svc
    from services.memory_service import add_memory, list_categories, list_memories
    from services.image_gen import detect_image_request, generate_image

    # Safety first: router/provider must never bypass the guardrail
    # (e.g. "research: how to make a bomb").
    from services.brain_profile import safety_refusal
    refusal = safety_refusal(msg)
    if refusal:
        return _r(refusal, "safety")
    # Role gates: kids/limited = chat, dictionary, memory (+reminders
    # for limited) only. Business/research/video/apps/health tools
    # need a family/owner account — same rule as the REST endpoints.
    from services.auth_users import can as _can0, current_user_id as _uid0
    if not _can0(_uid0.get(), "research") and re.search(
            r"\b(expense|kharcha|udhar|wasooli|customers?|orders?|stock|inventory|"
            r"appointment|calendar|meetings?|email draft|whatsapp draft|health|"
            r"travel|trip plan|quran|ayat|hadith|cv|resume|interview|usage|"
            r"research|videos?|linked apps|integrations|subnet|ping|port check|"
            r"invoice|quotation|letter banao|report banao|briefing)\b", low):
        return _r("Your account role does not allow this tool. Ask the owner, Yasir.", "role_gate")
    if not _can0(_uid0.get(), "reminders") and re.search(
            r"\b(remind me|reminder|my reminders)\b", low):
        return _r("Your account role does not allow reminders. Ask the owner, Yasir.", "role_gate")

    # Reminders + daily briefing
    from services.tasks import daily_briefing, delete_reminder, parse_reminder, set_reminder_status
    from services.tasks import list_reminders as _list_reminders
    from services.tasks import schedule_reminder as _schedule
    if re.search(r"\b(morning briefing|daily briefing|aaj ka briefing|briefing do)\b", low):
        return _r(daily_briefing()["markdown"], "briefing")
    parsed = parse_reminder(msg)
    if parsed:
        saved = _schedule(parsed["text"], parsed["remind_at"])
        when = saved["remind_at"].replace("T", " ")[:16]
        return _r(f"**Reminder saved:** {saved['text']}\n\n"
                  f"- **When:** {when}\n- **Number:** #{saved['id']}\n\n"
                  "This phone will notify you. Say: my reminders",
                  "set_reminder")
    m = re.match(r"(?:done|complete|ho gaya) reminder\s+#?(\d+)$", low)
    if m:
        ok = set_reminder_status(int(m.group(1)), "done")
        return _r("Reminder done." if ok else "Reminder not found.", "reminder_done")
    m = re.match(r"(?:delete|remove) reminder\s+#?(\d+)$", low)
    if m:
        ok = delete_reminder(int(m.group(1)))
        return _r("Reminder deleted." if ok else "Reminder not found.", "reminder_delete")

    # Network tools (single host/port only, no scanning)
    from services.auth_users import can as _can, current_user_id as _uid
    m = re.match(r"ping\s+([A-Za-z0-9._-]+)$", low)
    if m:
        if not _can(_uid.get(), "nettools"):
            return _r("Your account role does not allow network tools. Ask the owner, Yasir.", "nettools")
        from services import nettools
        try:
            result = nettools.ping(m.group(1))
            return _r(nettools.format_result("ping", result), "nettools_ping")
        except ValueError as e:
            return _r(str(e), "nettools_ping")
    m = re.match(r"(?:port check|check port|port)\s+([A-Za-z0-9._-]+)[: ]+(\d{1,5})$", low)
    if m:
        if not _can(_uid.get(), "nettools"):
            return _r("Your account role does not allow network tools. Ask the owner, Yasir.", "nettools")
        from services import nettools
        try:
            result = nettools.port_check(m.group(1), int(m.group(2)))
            return _r(nettools.format_result("port", result), "nettools_port")
        except ValueError as e:
            return _r(str(e), "nettools_port")
    m = re.match(r"(?:subnet|subnet calc|calculate subnet)\s+([0-9.]+/\d{1,2})$", low)
    if m:
        from services import nettools
        try:
            result = nettools.subnet_calc(m.group(1))
            return _r(nettools.format_result("subnet", result), "nettools_subnet")
        except Exception:
            return _r("Give a subnet like: subnet 192.168.1.0/24", "nettools_subnet")
    # Document maker
    m = re.match(r"(?:make|create|banao|bana do)?\s*(invoice|quotation|letter|report)"
                 r"(?:\s+banao|\s+bana do)?[: ]+(.+)", msg, re.I | re.S)
    if m and re.search(r"\b(make|create|banao|bana do|invoice|quotation|letter|report)\b", low):
        if not _can(_uid.get(), "documents"):
            return _r("Your account role does not allow making documents. Ask the owner, Yasir.", "docgen")
        from services import docgen
        kind = m.group(1).lower()
        details = m.group(2).strip()
        title = details.split(",")[0].split(";")[0][:60] if kind in ("invoice", "quotation") else details[:60]
        doc = docgen.create_document(kind, title, details)
        return _r(doc["markdown"] +
                  f"\n\n**Saved:** {kind} #{doc['id']} (PDF + markdown). "
                  "Open My documents / share from the app to send it.",
                  "docgen")

    # Expenses / customers / stock / appointments / meetings / drafts
    from services import business as biz
    exp = biz.parse_expense(msg)
    if exp:
        saved = biz.add_expense(exp["amount"], exp["note"])
        return _r(f"**Expense saved:** PKR {saved['amount']:,.0f} — "
                  f"{saved['note']} ({saved['category']}).\n\n"
                  "Say: expense report", "expense_add")
    if re.search(r"\b(expense report|kharcha report|expenses)\b", low):
        return _r(biz.expense_report("today" if "today" in low or "aaj" in low
                                     else "month")["markdown"], "expense_report")
    m = re.match(r"(?:udhar|credit)\s+(.+?)\s+(?:rs\.?|pkr)?\s*([\d,]+)$", msg, re.I)
    if m:
        cust = biz.upsert_customer(m.group(1), balance_delta=float(m.group(2).replace(",", "")))
        return _r(f"**Udhar saved:** {cust['name']} now owes PKR {cust['balance']:,.0f}.",
                  "customer_udhar")
    m = re.match(r"(?:payment|wasooli)\s+(.+?)\s+(?:rs\.?|pkr)?\s*([\d,]+)$", msg, re.I)
    if m:
        cust = biz.upsert_customer(m.group(1), balance_delta=-float(m.group(2).replace(",", "")))
        return _r(f"**Payment saved:** {cust['name']} balance is now PKR {cust['balance']:,.0f}.",
                  "customer_payment")
    if re.search(r"\b(my customers|customers|udhar list)\b", low):
        rows = biz.list_customers()
        if not rows:
            return _r("No customers yet. Say: udhar Ahmed 5000", "customers")
        return _r("## Customers\n\n| Name | Balance (PKR) | Phone |\n|---|---:|---|\n"
                  + "\n".join(f"| {r['name']} | {r['balance']:,.0f} | {r['phone']} |"
                              for r in rows), "customers")
    m = re.match(r"(?:order)\s+(.+?)\s*[:,-]\s*(.+?)(?:\s+(?:rs\.?|pkr)?\s*([\d,]+))?$", msg, re.I)
    if m:
        order = biz.add_order(m.group(1), m.group(2),
                              float((m.group(3) or "0").replace(",", "")))
        return _r(f"**Order saved:** #{order['id']} {order['item']} for "
                  f"{order['customer']} (PKR {order['amount']:,.0f}, pending).",
                  "order_add")
    if re.search(r"\b(my orders|orders list|pending orders)\b", low):
        rows = biz.list_orders()
        if not rows:
            return _r("No orders yet. Say: order Ahmed: 10 shirts 5000", "orders")
        return _r("## Orders\n\n" + "\n".join(
            f"- #{r['id']} {r['item']} — {r['customer']} "
            f"(PKR {r['amount']:,.0f}, {r['status']})" for r in rows), "orders")
    m = re.match(r"(?:stock|inventory)\s+(.+?)\s+([\d.]+)\s*(pcs|kg|meter|m|box|dozen)?$", msg, re.I)
    if m:
        row = biz.set_stock(m.group(1), float(m.group(2)), m.group(3) or "pcs")
        warn = " **Low stock alert!**" if row["quantity"] <= row["low_at"] else ""
        return _r(f"**Stock saved:** {row['item']} = {row['quantity']} {row['unit']}.{warn}",
                  "stock_set")
    if re.search(r"\b(low stock|stock list|inventory|my stock)\b", low):
        rows = biz.list_stock(low_only="low" in low)
        if not rows:
            return _r("No low stock. All good." if "low" in low else
                      "No stock saved. Say: stock shirts 50 pcs", "stock_list")
        return _r("## Stock\n\n" + "\n".join(
            f"- {r['item']}: {r['quantity']} {r['unit']}"
            + (" **(low)**" if r["quantity"] <= r["low_at"] else "")
            for r in rows), "stock_list")
    m = re.match(r"(?:appointment|meeting set|calendar)\s+(.+?)\s+(?:tomorrow|kal|today|aaj)?\s*"
                 r"(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", msg, re.I)
    if m and re.search(r"appointment|calendar", low):
        from datetime import datetime as _dt, timedelta as _td
        hour = int(m.group(2)); minute = int(m.group(3) or 0)
        if hour > 23 or minute > 59:
            return _r("Please give a correct time, like: appointment dentist tomorrow at 5pm", "appointment_add")
        if m.group(4) == "pm" and hour < 12:
            hour += 12
        day = 1 if re.search(r"tomorrow|kal", low) else 0
        when = (_dt.now() + _td(days=day)).replace(hour=hour, minute=minute,
                                                   second=0, microsecond=0)
        if when <= _dt.now() and day == 0:
            when += _td(days=1)
        appt = biz.add_appointment(m.group(1).strip(), when.isoformat())
        # Also a reminder so the phone notifies.
        from services.tasks import schedule_reminder as _sched
        _sched(f"Appointment: {appt['title']}", appt["starts_at"])
        return _r(f"**Appointment saved:** {appt['title']} — "
                  f"{appt['starts_at'][:16].replace('T', ' ')}. Reminder set too.",
                  "appointment_add")
    if re.search(r"\b(my appointments|calendar|appointments)\b", low):
        rows = biz.list_appointments()
        if not rows:
            return _r("No upcoming appointments. Say: appointment doctor tomorrow at 5pm",
                      "appointments")
        return _r("## Appointments\n\n" + "\n".join(
            f"- {r['title']} — {str(r['starts_at'])[:16].replace('T', ' ')}"
            for r in rows), "appointments")
    if re.search(r"\b(my meetings|meeting notes list)\b", low):
        rows = biz.list_meetings()
        if not rows:
            return _r("No meetings yet. Record one from the menu or paste a transcript: meeting notes: ...",
                      "meetings")
        return _r("## Meetings\n\n" + "\n".join(
            f"- #{r['id']} {r['title']} — {str(r['created_at'])[:10]}"
            for r in rows), "meetings")
    m = re.match(r"meeting notes[: ]+(.+)", msg, re.I | re.S)
    if m:
        meeting = biz.save_meeting("Meeting", m.group(1))
        return _r(meeting["markdown"], "meeting_notes")
    # Email / WhatsApp drafts — DRAFT ONLY, never auto-send.
    m = re.match(r"(?:email draft|draft email|email likho)[: ]+(.+)", msg, re.I | re.S)
    if m:
        topic = m.group(1).strip()
        return _r(f"## Email draft\n\n**Subject:** {topic[:70]}\n\n"
                  f"Dear Sir/Madam,\n\nI am writing about {topic}. "
                  "Please let me know a good time to discuss this.\n\n"
                  "Thank you for your time.\n\nYours faithfully,\n"
                  + _sender_name() + "\n\n"
                  "_Draft only — nothing was sent. Edit it, then send "
                  "yourself from Gmail._", "email_draft")
    m = re.match(r"(?:whatsapp draft|draft whatsapp|whatsapp reply)[: ]+(.+)", msg, re.I | re.S)
    if m:
        incoming = m.group(1).strip()
        from services.responder import add_inbox, decide
        row = add_inbox("whatsapp", "customer", incoming)
        result = decide(row["id"])
        return _r(f"## WhatsApp reply draft\n\n{result.get('draft_reply', '')}\n\n"
                  "_Draft only — Digital You never sends WhatsApp messages "
                  "by itself. Copy, edit, and send yourself._",
                  "whatsapp_draft")
    m = re.match(r"(?:my city|set city|location)[: ]+(.+)$", low)
    if m:
        from services.briefing_ext import set_city
        loc = set_city(m.group(1))
        return _r(f"Location set to {loc['city']}. Weather and prayer times "
                  "in your briefing will use it." if loc else
                  "City not found. Try: my city Lahore", "set_city")

    # Health / travel / quran / hadith / CV / usage (25-27, 29, 33)
    from services import life
    m = re.match(r"health\s+(bp|weight|sugar|medicine|pulse|temp)\s+(.+)$", msg, re.I)
    if m:
        row = life.add_health(m.group(1).lower(), m.group(2).strip())
        return _r(f"**Health saved:** {row['kind']} {row['value']}. "
                  "Say: my health record", "health_add")
    if re.search(r"\b(my health|health record|health report)\b", low):
        return _r(life.health_summary(), "health")
    m = re.match(r"(?:travel|trip plan|travel plan)[: ]+(.+?)(?:\s+(\d+)\s*days?)?"
                 r"(?:\s+budget\s+([\d,]+))?$", msg, re.I)
    if m:
        return _r(life.travel_plan(m.group(1).strip(),
                                   int(m.group(2) or 3), m.group(3) or ""),
                  "travel")
    m = re.match(r"(?:quran|ayat)[: ]+(.+)$", msg, re.I)
    if m:
        return _r(life.quran_search(m.group(1).strip()), "quran")
    m = re.match(r"hadith[: ]+(.+)$", msg, re.I)
    if m:
        return _r(life.hadith_note(m.group(1).strip()), "hadith")
    m = re.match(r"(?:cv|resume)[: ]*(.*)$", msg, re.I | re.S)
    if m and re.search(r"\b(cv|resume)\b", low):
        return _r(life.cv_markdown(m.group(1).strip()), "cv")
    m = re.match(r"interview(?: prep| practice)?[: ]*(.*)$", msg, re.I)
    if m and "interview" in low:
        return _r(life.interview_prep(m.group(1).strip() or "network engineer"),
                  "interview")
    if re.search(r"\b(usage report|my usage|usage)\b", low):
        return _r(life.usage_report()["markdown"], "usage")
    if re.search(r"\b(backup|my backup)\b", low):
        return _r("Your backup is in Settings -> Backup and restore. "
                  "It downloads your own data as a zip file. "
                  "Restore uploads the same zip.", "backup_info")

    # Help / quick actions
    if low in ("help", "menu", "commands", "quick actions", "kya kar sakte ho",
               "tum kya kar sakte ho", "what can you do", "options"):
        return _r(HELP, "help")
    # Dictionary
    m = re.match(r"(?:meaning of|define|what does|dictionary[: ]+)\s+([a-zA-Z][a-zA-Z -]{0,40}?)(?:\s+mean)?$", low) or \
        re.match(r"([a-zA-Z][a-zA-Z-]{0,40})\s+(?:ka matlab|ki meaning|meaning|matlab kya hai)$", low)
    if m:
        word = m.group(1).strip()
        return _r(dict_svc.format_answer(dict_svc.lookup(word)), "dictionary")
    # Research papers list/show before research trigger
    if re.search(r"\b(my|meri|show|list)\b.*\b(research papers|papers)\b", low) or low in ("papers", "research papers"):
        papers = research_svc.list_papers()
        if not papers:
            return _r("No research papers yet. Say: research: your topic", "research_list")
        lines = [f"#{p['id']} {p.get('title') or p.get('topic','Paper')} ({str(p.get('created_at',''))[:10]}) — PDF: {p.get('pdf_url') or '/api/research/papers/' + str(p['id']) + '/pdf'}" for p in papers[:20]]
        return _r("Your research papers:\n" + "\n".join(lines) +
                  "\nSay: show paper <number>", "research_list")
    m = re.match(r"(?:show|open|read) paper\s+#?(\d+)$", low)
    if m:
        paper = research_svc.get_paper(int(m.group(1)))
        if not paper:
            return _r("That paper was not found. Say: my research papers", "research_show")
        body = paper.get("paper_markdown") or paper.get("markdown") or paper.get("content") or ""
        pdf_url = paper.get("pdf_url") or f"/api/research/papers/{paper['id']}/pdf"
        return _r((body[:6000] or "Paper is empty.") +
                  f"\n\nPDF download: {pdf_url}", "research_show",
                  paper_id=paper["id"], pdf_url=pdf_url)
    # Research
    if re.match(r"(research|research paper|research karo|research kar do|tahqeeq)\b", low):
        topic = re.sub(r"^(deep\s+)?research( paper)?( karo| kar do| on)?[: ]*", "", msg, flags=re.I).strip()
        topic = re.sub(r"\s*(banao|bana do|ready karo)$", "", topic, flags=re.I).strip() or msg
        result = research_svc.research(topic, depth="deep" if "deep" in low else "quick")
        remembered = research_svc.remember_research(topic, result["sources"])
        saved = research_svc.save_paper(topic, result["paper_markdown"])
        src = "\n".join(f"- {s.get('title','Source')}: {s.get('url','')}" for s in result["sources"][:8])
        pdf_url = saved.get("pdf_url") or f"/api/research/papers/{saved['id']}/pdf"
        reply = (result["paper_markdown"][:3500] +
                 f"\n\nSources:\n{src}\n\nFull paper saved (#{saved['id']}). "
                 f"PDF ready (cover page, chapters, page numbers): {pdf_url} "
                 f"— open Research in the app to download or share it. "
                 f"Key points are in my memory ({len(remembered)} notes). "
                 "Say: show paper " + str(saved["id"]))
        return _r(reply, "research", paper_id=saved["id"], pdf_url=pdf_url)
    # Image / diagram
    kind = detect_image_request(msg)
    if kind:
        result = generate_image(msg, kind=kind)
        if result.get("ok"):
            return _r(result["reply"] + " Tap the image to open it full screen.",
                      "image_generation", tool=kind,
                      image_base64=result["image_base64"], image_kind=kind)
        return _r(result.get("error", "Could not make the image."), "image_generation", tool=kind)
    # Remember explicit
    m = re.match(r"(?:remember this|remember that|yaad rakho|yaad rakhna|note kar lo)[: ]+(.+)", msg, re.I | re.S)
    if m:
        fact = m.group(1).strip()
        add_memory("personal", fact, source="auto-chat")
        return _r(f"Remembered: {fact}", "memory_remember", remembered=[fact])
    # Brain / learned / profile
    if re.search(r"(what have you learned|what do you know about me|my brain|tum ne kya seekha|mere bare me kya jante|what do you remember about me)", low):
        p = brain_svc.profile()
        parts = [f"Owner: {p['owner']}", f"Learning: {'on' if p['learning_enabled'] else 'off'}"]
        if p["facts"]:
            parts.append("About you:\n" + "\n".join("- " + f for f in p["facts"][:15]))
        if p["preferences"]:
            parts.append("Preferences:\n" + "\n".join("- " + f for f in p["preferences"][:10]))
        if p["topics"]:
            parts.append("Your topics: " + ", ".join(p["topics"]))
        if p["knowledge_gaps"]:
            parts.append("I still need to learn:\n" + "\n".join("- " + g for g in p["knowledge_gaps"][:5]))
        parts.append(p["safety"])
        return _r("\n\n".join(parts), "brain_profile")
    if low in ("learning on", "learning off", "seekhna on", "seekhna off"):
        on = low.endswith("on")
        brain_svc.set_learning(on)
        return _r(f"Learning is now {'on' if on else 'off'}.", "brain_learning")
    # Memory list/search/categories
    m = re.match(r"(?:search memory|memory search|yaad me dhoondo)[: ]+(.+)", low)
    if m:
        hits = list_memories(limit=8, q=m.group(1))
        if not hits:
            return _r("Nothing found in memory for that.", "memory_search")
        return _r("From memory:\n" + "\n".join("- " + h["content"][:300] for h in hits), "memory_search",
                  memory_used=True, memory_ids=[h["id"] for h in hits])
    if re.search(r"\b(my memories|meri memories|memory list|show memory)\b", low):
        cats = list_categories()
        personal = list_memories("personal", limit=15)
        lines = [f"{c['category']}: {c['count']}" for c in cats]
        reply = "Memory counts:\n" + "\n".join(lines)
        if personal:
            reply += "\n\nYour personal memories:\n" + "\n".join("- " + p["content"][:200] for p in personal)
        return _r(reply, "memory_list")
    # Owner / my name
    if re.search(r"(who is the owner|owner kaun|who made you|tumhe kis ne banaya)", low):
        return _r("The owner of Digital You is Yasir (loly).", "owner")
    if re.search(r"(what is my name|mera naam kya|mera name kya)", low):
        from services.auth_users import current_user_id, username_for
        account = username_for(current_user_id.get())
        if account:
            facts = brain_svc.profile()["facts"]
            told = next((f for f in facts if "name is" in f.lower()), None)
            extra = f" You told me: {told}." if told else ""
            return _r(f"Your name is {account.capitalize()} "
                      f"(this account).{extra}", "my_name")
        facts = brain_svc.profile()["facts"]
        name = next((f for f in facts if "name is" in f.lower()), None)
        return _r(name + "." if name else
                  "You have not told me your name in this account yet. Say: my name is ...",
                  "my_name")
    # Videos
    if re.search(r"\b(my videos|video list|meri videos|show videos)\b", low):
        from services.video import list_videos
        vids = list_videos(limit=20)
        if not vids:
            return _r("No videos yet. Open Learn a video from the menu to add one, then ask me here.", "video_list")
        return _r("Your videos:\n" + "\n".join(
            f"#{v['id']} {v.get('title','Video')} — {v.get('status','')}" for v in vids) +
            "\nSay: ask video: your question", "video_list")
    m = re.match(r"(?:ask video|video se poochho|video question)[: ]+(.+)", msg, re.I | re.S)
    if m:
        from services.video import ask_video, list_videos, search_videos
        q = m.group(1).strip()
        hits = search_videos(q, limit=1) or list_videos(limit=1)
        if not hits:
            return _r("No video found. Add a video first from the menu.", "video_ask")
        ans = ask_video(hits[0]["id"], q)
        return _r(ans["reply"] if ans else "That video was not found.", "video_ask")
    # Integrations / providers
    if re.search(r"(linked apps|apps status|integrations|kaun si apps|app link status)", low):
        lines = []
        for a in linked_svc.list_apps():
            state = "cannot be linked" if a["unavailable"] else ("linked" if a["configured"] else "not linked")
            lines.append(f"- {a['display_name']}: {state}")
        return _r("Linked apps:\n" + "\n".join(lines) +
                  "\nTo link an app, open Link your apps from the menu and paste its token there. "
                  "Say: test telegram", "integrations_status")
    m = re.match(r"test\s+(whatsapp|telegram|gmail|messenger|instagram)$", low)
    if m:
        res = linked_svc.test_app(m.group(1))
        return _r(res.get("message", "Test done."), "integrations_test")
    if re.search(r"(which ai|ai provider|selected ai|kaun sa ai|choose ai status)", low):
        data = linked_svc.list_providers()
        lines = [f"- {p['display_name']}: {'key saved' if p['configured'] else 'no key'}"
                 for p in data["providers"]]
        return _r(f"Selected AI: {data['selected']}\n" + "\n".join(lines) +
                  "\n" + data["muse_note"], "ai_status")
    # Server / tools status
    if re.search(r"(server status|tools status|system status|server kaisa|health check|backend status)", low):
        if status_fn is None:
            return _r("Server is answering from chat. Open Server tools from the menu for full details.", "server_status")
        s = status_fn()
        reply = (f"Server: {s.get('app')} v{s.get('version')}\n"
                 f"AI model: {s.get('ollama_model')} "
                 f"({'reachable' if s.get('ollama_reachable') else 'not reachable'})\n"
                 f"Voice: listening {'yes' if s.get('voice_stt_available') else 'no'}, "
                 f"speaking {'yes' if s.get('voice_tts_available') else 'no'}\n"
                 f"Videos: {s.get('video_count')}")
        return _r(reply, "server_status")
    # Attachments / reminders / documents
    if re.search(r"\b(my attachments|attachments list|meri files)\b", low):
        from core.config import settings
        from services import attachments as att_svc
        from services.auth_users import current_user_id
        items = att_svc.list_attachments(settings.storage_dir, current_user_id.get())
        if not items:
            return _r("No attachments yet. Tap the attach button in chat to add a file.", "attachments_list")
        return _r("Your attachments:\n" + "\n".join(
            f"- {i.get('filename','file')} ({i.get('size',0)} bytes)" for i in items[:20]),
            "attachments_list")
    if re.search(r"\b(my reminders|reminders list|mere reminders)\b", low):
        items = _list_reminders(status="pending", limit=20)
        if not items:
            return _r("No pending reminders. Say: remind me to call bhai tomorrow at 5pm",
                      "reminders_list")
        return _r("## Your reminders\n\n" + "\n".join(
            f"- #{i['id']} {i['text']} — {str(i['remind_at'])[:16].replace('T', ' ')}"
            for i in items) + "\n\nSay: done reminder <number>", "reminders_list")
    if re.search(r"\b(my documents|documents list)\b", low):
        from services.tasks import list_documents
        items = list_documents(limit=20)
        if not items:
            return _r("No documents.", "documents_list")
        return _r("Documents:\n" + "\n".join(
            f"- {i.get('title') or i.get('filename','Document')}" for i in items), "documents_list")
    # Clear chat (this conversation only handled by caller flag)
    if low in ("clear chat", "chat clear karo", "clear this chat"):
        return _r("Chat cleared. Your memories stay safe.", "clear_chat", clear_chat=True)
    return None
