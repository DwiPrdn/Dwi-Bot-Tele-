"""
admins/chat_memory.py

Lightweight persistent SQLite (WAL) per-chat message memory & context builder
so Gemini AI (/aigm & replies) can read recent messages, search older messages,
and act as an intelligent helper inside the current group or private chat.

Privacy & isolation:
- Every query is strictly scoped to a single `chat_id` (never leaks across chats).
- Auto-prunes per chat beyond MAX_MESSAGES_PER_CHAT to keep disk usage small.
"""
import os
import re
import time
import sqlite3
import logging
import threading
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any

logger = logging.getLogger("ChatMemory")

WIB = timezone(timedelta(hours=7))
MAX_MESSAGES_PER_CHAT = 5000
MAX_TEXT_LEN = 1200

_STOPWORDS = {
    "yang", "dan", "di", "ke", "dari", "ini", "itu", "ada", "apa", "siapa",
    "kapan", "dimana", "kenapa", "gimana", "bagaimana", "bisa", "gak", "ga",
    "nggak", "tidak", "iya", "ya", "dong", "nih", "sih", "lah", "kah", "pun",
    "aku", "gue", "gw", "gua", "kamu", "lu", "lo", "dia", "kita", "kami",
    "mereka", "nya", "sama", "buat", "untuk", "dengan", "pada", "dalam",
    "cariin", "cari", "tolong", "coba", "liat", "lihat", "cek", "bantu",
    "tadi", "kemarin", "barusan", "sekarang", "grup", "group", "chat", "pesan",
    "kirim", "ngirim", "dikirim", "bilang", "ngomong", "bahas", "rangkum",
    "ringkas", "summary", "summarize", "about", "what", "when", "where", "who",
    "the", "and", "for", "that", "this", "with", "from", "have", "are", "was",
    "aigm", "bot", "alya", "gavin",
}

_MEDIA_HINTS = {
    "ss": "photo",
    "screenshot": "photo",
    "foto": "photo",
    "gambar": "photo",
    "pic": "photo",
    "photo": "photo",
    "image": "photo",
    "vid": "video",
    "video": "video",
    "vn": "voice",
    "voice": "voice",
    "suara": "voice",
    "file": "document",
    "dokumen": "document",
    "pdf": "document",
    "apk": "document",
    "zip": "document",
    "stiker": "sticker",
    "sticker": "sticker",
    "gif": "gif",
    "lagu": "audio",
    "audio": "audio",
    "musik": "audio",
}


class ChatMemoryStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self._lock = threading.Lock()
        self._insert_counts: Dict[int, int] = {}
        self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn.execute("PRAGMA temp_store=MEMORY;")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_messages (
                    chat_id INTEGER NOT NULL,
                    msg_id INTEGER NOT NULL,
                    sender_id INTEGER,
                    sender_name TEXT,
                    reply_to_msg_id INTEGER,
                    media_type TEXT,
                    text TEXT,
                    ts INTEGER NOT NULL,
                    PRIMARY KEY (chat_id, msg_id)
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_ts ON chat_messages (chat_id, ts DESC, msg_id DESC)"
            )
            self._conn.commit()

    def save_message(
        self,
        chat_id: int,
        msg_id: int,
        sender_id: Optional[int],
        sender_name: str,
        text: str,
        media_type: str = "",
        reply_to_msg_id: Optional[int] = None,
        ts: Optional[int] = None,
    ) -> None:
        clean_text = (text or "").strip()
        if len(clean_text) > MAX_TEXT_LEN:
            clean_text = clean_text[:MAX_TEXT_LEN] + "…"
        if not clean_text and not media_type:
            return
        now_ts = int(ts if ts is not None else time.time())
        try:
            with self._lock:
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO chat_messages
                    (chat_id, msg_id, sender_id, sender_name, reply_to_msg_id, media_type, text, ts)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(chat_id),
                        int(msg_id),
                        int(sender_id) if sender_id is not None else None,
                        (sender_name or "Unknown")[:80],
                        int(reply_to_msg_id) if reply_to_msg_id else None,
                        (media_type or "")[:64],
                        clean_text,
                        now_ts,
                    ),
                )
                cnt = self._insert_counts.get(chat_id, 0) + 1
                if cnt >= 200:
                    self._insert_counts[chat_id] = 0
                    self._conn.execute(
                        """
                        DELETE FROM chat_messages
                        WHERE chat_id = ? AND msg_id NOT IN (
                            SELECT msg_id FROM chat_messages
                            WHERE chat_id = ?
                            ORDER BY ts DESC, msg_id DESC
                            LIMIT ?
                        )
                        """,
                        (int(chat_id), int(chat_id), MAX_MESSAGES_PER_CHAT),
                    )
                else:
                    self._insert_counts[chat_id] = cnt
                self._conn.commit()
        except Exception as e:
            logger.debug(f"[ChatMemory] save_message error: {e}")

    def get_recent(self, chat_id: int, limit: int = 40, exclude_msg_id: Optional[int] = None) -> List[Dict[str, Any]]:
        try:
            with self._lock:
                if exclude_msg_id:
                    cur = self._conn.execute(
                        """
                        SELECT msg_id, sender_id, sender_name, reply_to_msg_id, media_type, text, ts
                        FROM chat_messages
                        WHERE chat_id = ? AND msg_id != ?
                        ORDER BY ts DESC, msg_id DESC
                        LIMIT ?
                        """,
                        (int(chat_id), int(exclude_msg_id), int(limit)),
                    )
                else:
                    cur = self._conn.execute(
                        """
                        SELECT msg_id, sender_id, sender_name, reply_to_msg_id, media_type, text, ts
                        FROM chat_messages
                        WHERE chat_id = ?
                        ORDER BY ts DESC, msg_id DESC
                        LIMIT ?
                        """,
                        (int(chat_id), int(limit)),
                    )
                rows = [dict(r) for r in cur.fetchall()]
            rows.reverse()  # chronological order (oldest -> newest)
            return rows
        except Exception as e:
            logger.debug(f"[ChatMemory] get_recent error: {e}")
            return []

    def search_messages(
        self,
        chat_id: int,
        prompt: str,
        exclude_msg_ids: Optional[set] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        if not prompt:
            return []
        tokens = re.findall(r'[a-zA-Z0-9_@.-]{2,}', prompt.lower())
        keywords = []
        media_filters = []
        for tok in tokens:
            clean = tok.lstrip('@')
            if clean in _MEDIA_HINTS:
                mf = _MEDIA_HINTS[clean]
                if mf not in media_filters:
                    media_filters.append(mf)
            elif len(clean) >= 3 and clean not in _STOPWORDS and clean not in keywords:
                keywords.append(clean)

        if not keywords and not media_filters:
            return []

        keywords = keywords[:6]
        clauses = []
        params: List[Any] = [int(chat_id)]

        for kw in keywords:
            like = f"%{kw}%"
            clauses.append("(LOWER(text) LIKE ? OR LOWER(sender_name) LIKE ? OR LOWER(media_type) LIKE ?)")
            params.extend([like, like, like])

        for mf in media_filters:
            clauses.append("LOWER(media_type) LIKE ?")
            params.append(f"%{mf}%")

        where_match = " OR ".join(clauses)
        params.append(int(limit) * 2)

        try:
            with self._lock:
                cur = self._conn.execute(
                    f"""
                    SELECT msg_id, sender_id, sender_name, reply_to_msg_id, media_type, text, ts
                    FROM chat_messages
                    WHERE chat_id = ? AND ({where_match})
                    ORDER BY ts DESC, msg_id DESC
                    LIMIT ?
                    """,
                    params,
                )
                rows = [dict(r) for r in cur.fetchall()]
        except Exception as e:
            logger.debug(f"[ChatMemory] search_messages error: {e}")
            return []

        exclude = exclude_msg_ids or set()
        # Score by number of keyword/media hits so most relevant older messages come first
        scored = []
        for r in rows:
            if r["msg_id"] in exclude:
                continue
            blob = f"{r.get('sender_name', '')} {r.get('media_type', '')} {r.get('text', '')}".lower()
            score = sum(2 for kw in keywords if kw in blob) + sum(1 for mf in media_filters if mf in (r.get("media_type") or "").lower())
            if score > 0:
                scored.append((score, r["ts"], r))

        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        top = [x[2] for x in scored[:limit]]
        top.sort(key=lambda r: (r["ts"], r["msg_id"]))
        return top

    def count_messages(self, chat_id: int) -> int:
        try:
            with self._lock:
                cur = self._conn.execute("SELECT COUNT(*) FROM chat_messages WHERE chat_id = ?", (int(chat_id),))
                row = cur.fetchone()
                return int(row[0]) if row else 0
        except Exception:
            return 0


def _describe_sender(sender) -> str:
    if sender is None:
        return "Unknown"
    first = (getattr(sender, "first_name", None) or "").strip()
    last = (getattr(sender, "last_name", None) or "").strip()
    title = (getattr(sender, "title", None) or "").strip()
    username = (getattr(sender, "username", None) or "").strip()
    full = f"{first} {last}".strip() or title or (f"@{username}" if username else "Unknown")
    if username and full != f"@{username}":
        return f"{full} (@{username})"
    return full


def _describe_media(msg) -> str:
    if not msg or not getattr(msg, "media", None):
        return ""
    if getattr(msg, "photo", None):
        return "photo"
    if getattr(msg, "voice", None):
        return "voice"
    if getattr(msg, "video_note", None):
        return "video_note"
    if getattr(msg, "sticker", None):
        emoji = getattr(getattr(msg, "file", None), "emoji", "") or ""
        return f"sticker:{emoji}" if emoji else "sticker"
    if getattr(msg, "gif", None):
        return "gif"
    if getattr(msg, "video", None):
        return "video"
    if getattr(msg, "audio", None):
        fname = getattr(getattr(msg, "file", None), "name", "") or ""
        return f"audio:{fname[:35]}" if fname else "audio"
    if getattr(msg, "document", None):
        fname = getattr(getattr(msg, "file", None), "name", "") or ""
        return f"document:{fname[:40]}" if fname else "document"
    return type(msg.media).__name__


def _format_row(row: Dict[str, Any]) -> str:
    dt_str = datetime.fromtimestamp(row["ts"], tz=WIB).strftime("%d %b %H:%M")
    reply_tag = f" ↩#{row['reply_to_msg_id']}" if row.get("reply_to_msg_id") else ""
    media_tag = f" [{row['media_type']}]" if row.get("media_type") else ""
    txt = (row.get("text") or "").replace("\n", " ").strip()
    if len(txt) > 350:
        txt = txt[:350] + "…"
    body = f"{media_tag} {txt}".strip()
    return f"[#{row['msg_id']} | {dt_str} | {row.get('sender_name') or 'Unknown'}{reply_tag}] {body}"


def _supergroup_link_base(chat_id: int) -> Optional[str]:
    """Return https://t.me/c/<internal_id> for Telegram supergroups (-100xxxxxxxxxx)."""
    s = str(chat_id)
    if s.startswith("-100") and len(s) > 4:
        return f"https://t.me/c/{s[4:]}"
    return None


def record_event_message(store: ChatMemoryStore, event, sender=None) -> None:
    """Extract metadata from a Telethon NewMessage event and record it into ChatMemoryStore."""
    if store is None or event is None:
        return
    if not (getattr(event, "is_group", False) or getattr(event, "is_private", False)):
        return
    msg = getattr(event, "message", event)
    msg_id = getattr(msg, "id", None)
    chat_id = getattr(event, "chat_id", None)
    if not msg_id or not chat_id:
        return
    sender_obj = sender or getattr(event, "sender", None)
    sender_id = getattr(event, "sender_id", None)
    sender_name = _describe_sender(sender_obj)
    text = (getattr(msg, "raw_text", None) or getattr(msg, "message", None) or "").strip()
    media_type = _describe_media(msg)
    reply_to_id = getattr(msg, "reply_to_msg_id", None)
    msg_date = getattr(msg, "date", None)
    ts = int(msg_date.timestamp()) if msg_date else int(time.time())
    store.save_message(
        chat_id=chat_id,
        msg_id=msg_id,
        sender_id=sender_id,
        sender_name=sender_name,
        text=text,
        media_type=media_type,
        reply_to_msg_id=reply_to_id,
        ts=ts,
    )


def build_chat_context(
    store: ChatMemoryStore,
    chat_id: int,
    chat_title: str,
    is_group: bool,
    current_sender_name: str,
    current_sender_id: int,
    current_msg_id: Optional[int],
    prompt: str,
    reply_msg=None,
    reply_sender=None,
    recent_limit: int = 35,
    search_limit: int = 15,
) -> str:
    """
    Build a structured <CHAT_CONTEXT> block for Gemini containing:
    - Current chat metadata & WIB timestamp
    - Replied-to message details (if any)
    - Recent messages in this chat (strictly isolated to `chat_id`)
    - Older keyword/media search hits from this chat's memory (if relevant)
    """
    now_wib = datetime.now(WIB).strftime("%A, %d %b %Y %H:%M WIB")
    chat_kind = f"Grup \"{chat_title}\"" if is_group else f"Chat Pribadi dengan {current_sender_name}"
    link_base = _supergroup_link_base(chat_id) if is_group else None
    total_logged = store.count_messages(chat_id) if store else 0

    lines = [
        "<CHAT_CONTEXT>",
        f"Waktu sekarang: {now_wib}",
        f"Lokasi obrolan: {chat_kind} (chat_id={chat_id}, total pesan terekam={total_logged})",
        f"Pengirim pertanyaan saat ini: {current_sender_name} (id={current_sender_id})",
    ]
    if link_base:
        lines.append(
            f"Format link pesan grup ini: {link_base}/<msg_id> "
            "(gunakan markdown [Lihat pesan #<msg_id>](link) jika merujuk pesan tertentu)"
        )

    # Replied-to message context (works even for old messages sent before memory existed)
    if reply_msg is not None:
        r_sender_name = _describe_sender(reply_sender or getattr(reply_msg, "sender", None))
        r_media = _describe_media(reply_msg)
        r_text = (getattr(reply_msg, "raw_text", None) or getattr(reply_msg, "message", None) or "").strip()
        r_date = getattr(reply_msg, "date", None)
        r_ts = int(r_date.timestamp()) if r_date else int(time.time())
        r_dt = datetime.fromtimestamp(r_ts, tz=WIB).strftime("%d %b %Y %H:%M")
        lines.append("\n[Pesan yang sedang di-reply oleh penanya]")
        media_tag = f"[{r_media}] " if r_media else ""
        lines.append(f"[#{reply_msg.id} | {r_dt} | {r_sender_name}] {media_tag}{r_text[:800]}")

    recent_rows = store.get_recent(chat_id, limit=recent_limit, exclude_msg_id=current_msg_id) if store else []
    recent_ids = {r["msg_id"] for r in recent_rows}
    if current_msg_id:
        recent_ids.add(current_msg_id)

    search_rows = (
        store.search_messages(chat_id, prompt, exclude_msg_ids=recent_ids, limit=search_limit)
        if store and prompt
        else []
    )

    if search_rows:
        lines.append(f"\n[Hasil Pencarian Arsip Chat Ini yang Relevan ({len(search_rows)} pesan)]")
        for r in search_rows:
            lines.append(_format_row(r))

    if recent_rows:
        lines.append(f"\n[Obrolan Terbaru di Chat Ini ({len(recent_rows)} pesan terakhir)]")
        for r in recent_rows:
            lines.append(_format_row(r))
    else:
        lines.append("\n[Obrolan Terbaru di Chat Ini: belum ada pesan lain yang terekam]")

    lines.append("</CHAT_CONTEXT>")
    return "\n".join(lines)
