"""Super-admin training view. ONLY username == OWNER_USERNAME (yasir)
can see training other users gave: memory/brain/research/video/
document/corpus additions. Personal chat history is NEVER included.
Approve = mark reviewed (kept), reject/delete = remove the training
row. Server-side check on every call."""
from __future__ import annotations

from database.db import get_connection, init_db
from services.auth_users import current_user_id, is_super_admin


def require_super_admin() -> None:
    if not is_super_admin(current_user_id.get()):
        raise PermissionError("Only the super admin (Yasir) can see this.")


def _table_exists(conn, name: str) -> bool:
    return conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (name,)).fetchone() is not None


def list_training(query: str = "", kind: str = "", limit: int = 200) -> list[dict]:
    require_super_admin()
    init_db()
    items: list[dict] = []
    with get_connection() as conn:
        # Memories incl. brain facts, research saves, corpus additions.
        rows = conn.execute(
            "SELECT m.id, m.content, m.category, m.source, m.created_at,"
            " m.user_id, u.username FROM memories m"
            " LEFT JOIN users u ON u.id = m.user_id"
            " WHERE m.user_id != 0 OR m.source LIKE 'corpus:%'"
            " ORDER BY m.id DESC LIMIT ?", (limit,)).fetchall()
        for r in rows:
            source = r["source"] or ""
            item_kind = ("research" if source.startswith("research:")
                         else "corpus" if source.startswith("corpus:")
                         else "brain" if r["category"] in ("personal", "preferences",
                                                           "decisions")
                         and (source in ("auto-chat", "correction", "feedback"))
                         else "memory")
            items.append({
                "id": r["id"], "table": "memories", "kind": item_kind,
                "user": r["username"] or ("corpus" if r["user_id"] == 0 else "?"),
                "content": (r["content"] or "")[:500],
                "date": str(r["created_at"] or "")[:19],
            })
        if _table_exists(conn, "videos"):
            for r in conn.execute(
                    "SELECT v.id, v.title, v.summary, v.created_at, v.user_id,"
                    " u.username FROM videos v LEFT JOIN users u"
                    " ON u.id = v.user_id ORDER BY v.id DESC LIMIT 50"):
                items.append({
                    "id": r["id"], "table": "videos", "kind": "video",
                    "user": r["username"] or "?",
                    "content": f"{r['title']}: {(r['summary'] or '')[:400]}",
                    "date": str(r["created_at"] or "")[:19]})
        if _table_exists(conn, "documents"):
            for r in conn.execute(
                    "SELECT d.id, d.title, d.created_at, d.user_id, u.username"
                    " FROM documents d LEFT JOIN users u ON u.id = d.user_id"
                    " ORDER BY d.id DESC LIMIT 50"):
                items.append({
                    "id": r["id"], "table": "documents", "kind": "document",
                    "user": r["username"] or "?",
                    "content": r["title"] or "",
                    "date": str(r["created_at"] or "")[:19]})
    if kind:
        items = [i for i in items if i["kind"] == kind]
    if query:
        q = query.lower()
        items = [i for i in items
                 if q in i["content"].lower() or q in i["user"].lower()]
    items.sort(key=lambda i: i["date"], reverse=True)
    return items[:limit]


def delete_training(table: str, item_id: int) -> bool:
    """Reject/delete one training item (super admin only)."""
    require_super_admin()
    if table not in ("memories", "videos", "documents"):
        return False
    init_db()
    with get_connection() as conn:
        cur = conn.execute(f"DELETE FROM {table} WHERE id = ?", (item_id,))
        conn.commit()
        if table == "memories":
            from services.memory_service import _invalidate_index
            _invalidate_index()
        return cur.rowcount > 0
