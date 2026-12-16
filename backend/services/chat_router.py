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
- my attachments / my reminders / my documents
- who is the owner? / what is my name?
Type help any time to see this list."""


def _r(reply, intent, tool=None, **kw):
    return {"reply": reply, "source": intent if intent in ("dictionary","research") else "chat-router", "model": "chat-router",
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
        lines = [f"#{p['id']} {p.get('title') or p.get('topic','Paper')} ({str(p.get('created_at',''))[:10]})" for p in papers[:20]]
        return _r("Your research papers:\n" + "\n".join(lines) +
                  "\nSay: show paper <number>", "research_list")
    m = re.match(r"(?:show|open|read) paper\s+#?(\d+)$", low)
    if m:
        paper = research_svc.get_paper(int(m.group(1)))
        if not paper:
            return _r("That paper was not found. Say: my research papers", "research_show")
        body = paper.get("markdown") or paper.get("content") or ""
        return _r(body[:6000] or "Paper is empty.", "research_show")
    # Research
    if re.match(r"(research|research paper|research karo|research kar do|tahqeeq)\b", low):
        topic = re.sub(r"^(deep\s+)?research( paper)?( karo| kar do| on)?[: ]*", "", msg, flags=re.I).strip()
        topic = re.sub(r"\s*(banao|bana do|ready karo)$", "", topic, flags=re.I).strip() or msg
        result = research_svc.research(topic, depth="deep" if "deep" in low else "quick")
        remembered = research_svc.remember_research(topic, result["sources"])
        saved = research_svc.save_paper(topic, result["paper_markdown"])
        src = "\n".join(f"- {s.get('title','Source')}: {s.get('url','')}" for s in result["sources"][:8])
        reply = (result["paper_markdown"][:3500] +
                 f"\n\nSources:\n{src}\n\nFull paper saved (#{saved['id']}). "
                 f"Key points are in my memory ({len(remembered)} notes). "
                 "Say: show paper " + str(saved["id"]))
        return _r(reply, "research")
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
        from services.tasks import list_reminders
        items = list_reminders(limit=20)
        if not items:
            return _r("No reminders.", "reminders_list")
        return _r("Reminders:\n" + "\n".join(
            f"- {i.get('text') or i.get('title','')} {i.get('due_at','')}" for i in items), "reminders_list")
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
