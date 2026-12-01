"""Interactive terminal CLI, chat tracker, and Unix IPC socket server for attach.py."""
import os
import re
import sys
import html
import json
import time
import asyncio
import shutil
from datetime import datetime
from collections import defaultdict, deque
from typing import Optional
from telethon import events

from core import bootstrap
from core.config import (
    app,
    BOT_ID,
    OWNER_ID,
    MODEL_NAME,
    DB_KNOWN_CHATS,
    known_chats,
    logger,
)
from core.db import save_db
from core.formatting import humanize_bytes
from uploader import fast_telethon
from scrapers.aria2_dl import aria2_shutdown

HAS_PROMPT_TOOLKIT = bootstrap.HAS_PROMPT_TOOLKIT
if HAS_PROMPT_TOOLKIT:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.patch_stdout import patch_stdout
    from prompt_toolkit.formatted_text import HTML, ANSI
    from prompt_toolkit.shortcuts import print_formatted_text
    from prompt_toolkit.styles import Style

# --- [ TERMINAL CLI ] ---
current_chat = {
    "entity": None,
    "name": None,
    "id": None,
    "last_msg_id": None,
    "unread": 0
}
terminal_config = {
    "notif_enabled": True,
}
chat_memory_history = defaultdict(lambda: deque(maxlen=100))
dialogs_cache = []


IPC_SOCKET_PATH = os.environ.get("BOT_IPC_SOCKET", "/tmp/tgbot_interactive.sock")
_ipc_clients = set()

def get_systemd_unit_name() -> Optional[str]:
    """Mengambil nama systemd unit secara dinamis dari cgroup proses saat ini."""
    try:
        if os.path.exists("/proc/self/cgroup"):
            with open("/proc/self/cgroup", "r") as f:
                for line in f:
                    line = line.strip()
                    if ".service" in line:
                        for part in line.split("/"):
                            if part.endswith(".service"):
                                return part
    except Exception:
        pass
    return None

def is_systemd_service() -> bool:
    """Deteksi dinamis 100% tanpa hardcode apakah proses berjalan di bawah systemd."""
    if os.environ.get("INVOCATION_ID") or os.environ.get("JOURNAL_STREAM"):
        return True
    if get_systemd_unit_name():
        return True
    return False

def broadcast_ipc_output(ansi_text: str):
    """Kirim output ANSI ke seluruh client konsol attach yang sedang terhubung."""
    global _ipc_clients
    if not _ipc_clients:
        return
    msg_bytes = json.dumps({"type": "output", "ansi": ansi_text}).encode("utf-8") + b"\n"
    dead = set()
    for writer in list(_ipc_clients):
        try:
            writer.write(msg_bytes)
        except Exception:
            dead.add(writer)
    for writer in dead:
        _ipc_clients.discard(writer)

def broadcast_ipc_state():
    """Kirim update status sesi aktif (chat, unread, notif) ke seluruh client attach."""
    global _ipc_clients
    if not _ipc_clients:
        return
    payload = {
        "type": "state",
        "current_chat": {
            "name": current_chat.get("name"),
            "id": current_chat.get("id"),
            "unread": current_chat.get("unread", 0),
            "last_msg_id": current_chat.get("last_msg_id")
        },
        "notif_enabled": terminal_config.get("notif_enabled", True)
    }
    msg_bytes = json.dumps(payload).encode("utf-8") + b"\n"
    dead = set()
    for writer in list(_ipc_clients):
        try:
            writer.write(msg_bytes)
        except Exception:
            dead.add(writer)
    for writer in dead:
        _ipc_clients.discard(writer)

def print_tree_item(icon, action, target, items=None):
    """
    Format output terminal persis seperti antarmuka hi.png & hi2.png:
    🟢 Action(Target)
       └  Detail 1
       └  Detail 2
    """
    lines = [f"{icon} \033[1m{action}\033[0m({target})"]
    if items is not None:
        if isinstance(items, str):
            items = [items]
        for it in items:
            for sub in str(it).splitlines():
                lines.append(f"   \033[90m└\033[0m  {sub}")
    full_text = "\n".join(lines)

    # 1. Selalu broadcast ke client attach IPC
    broadcast_ipc_output(full_text)

    # 2. Output lokal terminal / daemon
    if is_systemd_service():
        # Saat berjalan di systemd service: jangan kirim raw ANSI cursor / prompt '>' ke journald!
        # Cukup cetak format log bersih agar journalctl dan status rapi tanpa blob data
        clean_text = re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', full_text)
        logger.info(clean_text.replace('\n', ' | '))
    else:
        # Saat berjalan langsung di terminal / tmux
        if HAS_PROMPT_TOOLKIT:
            print_formatted_text(ANSI(full_text))
        else:
            sys.stdout.write(f"\r\033[K{full_text}\n\033[1;31m>\033[0m ")
            sys.stdout.flush()

def get_terminal_banner_text(cols=80):
    r_logo = [
        "  ▄██████▄  ",
        "  ██    ██  ",
        "  ███████▀  ",
        "  ██  ▀██▄  ",
        "  ██    ██  ",
        "  ▀▀    ▀▀  "
    ]
    colors = [
        (244, 114, 182), # pink/coral
        (251, 146, 60),  # orange
        (250, 204, 21),  # yellow
        (74, 222, 128),  # green
        (56, 189, 248),  # cyan
        (168, 85, 247),  # purple
    ]
    owner_name = os.getenv("OWNER_NAME", "Owner").strip() or "Owner"
    owner_label = f"{owner_name} (Owner · {OWNER_ID})" if OWNER_ID else f"{owner_name} (Owner)"
    model_label = f"{MODEL_NAME} (Telethon)"
    workdir_label = os.path.basename(os.getcwd()) or "bot"

    info_lines = [
        "\033[1;38;2;56;189;248mRadp Bot CLI v2.7.0\033[0m",
        f"\033[38;2;226;232;240m{owner_label}\033[0m",
        f"\033[38;2;203;213;225m{model_label}\033[0m",
        f"\033[38;2;100;116;139m{workdir_label}\033[0m",
        "",
        ""
    ]
    out = [""]
    for logo, (r, g, b), info in zip(r_logo, colors, info_lines):
        colored_logo = f"\033[38;2;{r};{g};{b}m{logo}\033[0m"
        out.append(f"{colored_logo}  {info}")

    div_len = min(cols, 80)
    out.append("\033[38;2;60;64;70m" + "─" * div_len + "\033[0m")
    return "\n".join(out)

def print_terminal_banner():
    cols = shutil.get_terminal_size((80, 24)).columns
    print(get_terminal_banner_text(cols))

def print_terminal_help():
    print_tree_item("\033[36m▼\033[0m", "Shortcuts", "Terminal Commands", [
        "/list                  Nampilin daftar chat yang tersimpan",
        "/openg <no/nama/id>    Buka chat session aktif",
        "/read [jumlah]         Baca N pesan terakhir di chat saat ini (default: 10)",
        "/r #[id] <teks/file>   Reply pesan (default: pesan terakhir)",
        "/mute / /unmute        Nonaktifkan/aktifkan notifikasi otomatis di terminal",
        "/close                 Keluar dari chat yang sedang dibuka",
        "/restart               Restart bot langsung dari terminal",
        "/exit / /stop          Hentikan bot dan keluar dari terminal",
        "<path file> [caption]  Kirim foto, video, audio, atau dokumen langsung",
        "<teks biasa>           Kirim pesan teks langsung ke chat yang dibuka",
    ])

def get_bottom_toolbar():
    cols = shutil.get_terminal_size((80, 24)).columns
    if current_chat.get("name"):
        left = f"Chat: {current_chat['name']} (/close to exit)"
    elif not terminal_config.get("notif_enabled", True):
        left = "🔕 Muted (/unmute to restore)"
    else:
        left = "? for shortcuts (/help)"

    right = f"{MODEL_NAME} · Telethon"
    pad = max(1, cols - len(left) - len(right) - 2)
    return HTML(f'<style fg="#64748b">{html.escape(left)}{" " * pad}{html.escape(right)}</style>')

TERMINAL_HELP = """
=== TERMINAL COMMANDS ===
/list                  - Nampilin daftar chat yang tersimpan
/openg <no/nama/id>    - Buka chat
/read [jumlah]         - Baca N pesan terakhir di chat saat ini
/r #[id] <teks/file>   - Reply pesan
/mute / /unmute        - Toggle notifikasi otomatis
/close                 - Keluar dari chat yang sedang dibuka
/restart               - Restart bot langsung dari terminal
/exit / /stop          - Hentikan bot dan keluar dari terminal
/help                  - Tampilkan bantuan ini
=========================
"""

def _format_media_summary(msg_obj):
    if getattr(msg_obj, 'photo', None):
        return "📷 [Foto]"
    elif getattr(msg_obj, 'video_note', None):
        return "📹 [Video Note]"
    elif getattr(msg_obj, 'video', None):
        return "🎬 [Video]"
    elif getattr(msg_obj, 'voice', None):
        return "🎤 [Voice Note]"
    elif getattr(msg_obj, 'audio', None):
        return "🎵 [Audio]"
    elif getattr(msg_obj, 'sticker', None):
        emoji = getattr(msg_obj.file, 'emoji', '') or ''
        return f"🎨 [Stiker {emoji}]".strip()
    elif getattr(msg_obj, 'gif', None):
        return "🎞️ [GIF]"
    elif getattr(msg_obj, 'document', None):
        doc_name = getattr(msg_obj.file, 'name', None) or "Dokumen"
        return f"📄 [Dokumen: {doc_name}]"
    return "📎 [Media]"

async def list_dialogs():
    global dialogs_cache
    dialogs_cache = list(known_chats.items())
    items = []
    for i, (cid, info) in enumerate(dialogs_cache):
        kind = info.get('kind', '?')
        name = info.get('name', cid)
        items.append(f"[{i:>3}] ({kind:<7}) {name} (id: {cid})")
    if not items:
        items = ["(Belum ada chat yang pernah mengirim pesan ke bot)"]
    print_tree_item("\033[32m🟢\033[0m", "Dialogs", f"{len(dialogs_cache)} active chats", items)

async def open_group(target):
    global dialogs_cache
    if not dialogs_cache:
        await list_dialogs()

    picked = None
    target_clean = target.strip()

    is_num = False
    try:
        val = int(target_clean)
        is_num = True
    except ValueError:
        pass

    if is_num:
        idx = int(target_clean)
        if 0 <= idx < len(dialogs_cache):
            picked = dialogs_cache[idx]
        else:
            for cid, info in dialogs_cache:
                if cid == str(idx):
                    picked = (cid, info)
                    break
    else:
        target_l = target_clean.lower()
        for cid, info in dialogs_cache:
            if target_l in (info.get('name') or "").lower():
                picked = (cid, info)
                break

    if picked:
        cid, info = picked
        try:
            entity = await app.get_entity(int(cid))
            cname = info.get('name', cid)
        except Exception as e:
            print_tree_item("\033[31m🔴\033[0m", "Error", f"Open chat {cid}", str(e))
            return
    else:
        try:
            entity = await app.get_entity(int(target_clean) if is_num else target_clean)
            cid = str(getattr(entity, 'id', target_clean))
            cname = getattr(entity, 'title', None) or getattr(entity, 'first_name', None) or cid
        except Exception as e:
            print_tree_item("\033[31m🔴\033[0m", "Error", "Chat not found", f"{e}. Gunakan /list untuk melihat daftar chat.")
            return

    current_chat["entity"] = entity
    current_chat["name"] = cname
    current_chat["id"] = int(cid)
    current_chat["last_msg_id"] = None
    current_chat["unread"] = 0
    broadcast_ipc_state()
    print_tree_item("\033[32m🟢\033[0m", "Open", f"{cname} · {cid}", "Connected. Ketik pesan untuk kirim, /read untuk riwayat, /close untuk keluar.")

    cid_str = str(cid)
    preview_shown = False
    try:
        messages = await app.get_messages(entity, limit=3)
        if messages:
            preview_shown = True
            preview_items = []
            for m in reversed(messages):
                s = await m.get_sender()
                sname = getattr(s, 'first_name', '') or getattr(s, 'title', '') or str(m.sender_id)
                summary_parts = []
                if m.media:
                    summary_parts.append(_format_media_summary(m))
                if m.raw_text:
                    summary_parts.append(m.raw_text)
                body = " ".join(summary_parts) if summary_parts else "[Pesan Kosong]"
                body = (body[:75] + '...') if len(body) > 75 else body
                preview_items.append(f"[#{m.id}] {sname}: {body}")
                current_chat["last_msg_id"] = m.id
            if preview_items:
                print_tree_item("\033[32m🟢\033[0m", "Read", f"{cname} · Recent Messages", preview_items)
    except Exception:
        preview_shown = False

    if not preview_shown:
        stored = list(chat_memory_history.get(cid_str, []))
        if stored:
            preview_items = []
            for m in stored[-3:]:
                body = (m["content"][:75] + '...') if len(m["content"]) > 75 else m["content"]
                preview_items.append(f"[{m['date']}] [#{m['id']}] {m['sender']}: {body}")
                current_chat["last_msg_id"] = m["id"]
            if preview_items:
                print_tree_item("\033[32m🟢\033[0m", "Read", f"{cname} · Recent Messages", preview_items)

def _try_extract_file_path(line):
    """
    Deteksi jika input diawali path file yang valid di disk.
    Mendukung path berkuotasi, tilde (~), serta awalan /send atau /file.
    """
    clean_line = line.strip()
    if clean_line.startswith(("/send ", "/file ", "/media ")):
        clean_line = clean_line.split(" ", 1)[1].strip()

    if clean_line.startswith(('"', "'")):
        q = clean_line[0]
        end_q = clean_line.find(q, 1)
        if end_q != -1:
            raw_path = clean_line[1:end_q].strip()
            exp_path = os.path.expanduser(raw_path)
            if os.path.isfile(exp_path):
                caption = clean_line[end_q + 1:].strip()
                return os.path.abspath(exp_path), caption

    tokens = clean_line.split(' ')
    for i in range(len(tokens), 0, -1):
        candidate = ' '.join(tokens[:i]).strip('\'"')
        exp_cand = os.path.expanduser(candidate)
        if os.path.isfile(exp_cand):
            caption = ' '.join(tokens[i:]).strip()
            return os.path.abspath(exp_cand), caption

    return None, None

async def _terminal_send_file(entity, file_path, caption_text=None, reply_to=None):
    is_video = file_path.lower().endswith(('.mp4', '.mkv', '.mov', '.webm', '.avi'))
    file_size = os.path.getsize(file_path)
    print_tree_item("\033[36m⠇\033[0m", "Uploading", f"{os.path.basename(file_path)} · {humanize_bytes(file_size)}", "Sending media file...")

    if is_video or file_size > 20 * 1024 * 1024:
        try:
            sent_list = await fast_telethon.fast_send_media_group(
                app,
                entity,
                files=[file_path],
                caption=caption_text or None,
                parse_mode=None,
                supports_streaming=is_video,
                reply_to=reply_to,
            )
            if sent_list:
                return sent_list[0]
        except Exception as e:
            logger.warning(f"Fast upload gagal ({e}), beralih ke upload standar...")

    sent = await app.send_file(
        entity,
        file=file_path,
        caption=caption_text or None,
        reply_to=reply_to,
        supports_streaming=is_video
    )
    return sent

async def terminal_read_messages(limit_str="10"):
    if not current_chat["entity"]:
        print_tree_item("\033[33m⚠️\033[0m", "Warning", "No active chat", "Belum ada chat yang dibuka. Gunakan /openg <no/nama/id> terlebih dahulu.")
        return
    try:
        limit = int(limit_str)
        limit = max(1, min(limit, 50))
    except ValueError:
        limit = 10

    cid_str = str(current_chat["id"])
    fetched_any = False
    messages_out = []
    try:
        messages = await app.get_messages(current_chat["entity"], limit=limit)
        if messages:
            fetched_any = True
            for m in reversed(messages):
                s = await m.get_sender()
                sname = getattr(s, 'first_name', '') or getattr(s, 'title', '') or str(m.sender_id)
                summary_parts = []
                if m.media:
                    summary_parts.append(_format_media_summary(m))
                if m.raw_text:
                    summary_parts.append(m.raw_text)
                content = " ".join(summary_parts) if summary_parts else "[Pesan Kosong]"
                date_str = m.date.strftime("%H:%M") if getattr(m, 'date', None) else "--:--"
                messages_out.append(f"[{date_str}] [#{m.id}] {sname}: {content}")
                current_chat["last_msg_id"] = m.id
                existing_ids = {item["id"] for item in chat_memory_history[cid_str]}
                if m.id not in existing_ids:
                    chat_memory_history[cid_str].append({
                        "id": m.id,
                        "sender": sname,
                        "content": content,
                        "date": date_str
                    })
    except Exception:
        fetched_any = False

    if not fetched_any:
        stored = list(chat_memory_history.get(cid_str, []))
        if stored:
            for m in stored[-limit:]:
                messages_out.append(f"[{m['date']}] [#{m['id']}] {m['sender']}: {m['content']}")
                current_chat["last_msg_id"] = m["id"]
        else:
            messages_out.append("(Belum ada pesan yang tercatat di memori sesi ini)")

    print_tree_item("\033[32m🟢\033[0m", "Read", f"{current_chat['name']} · {len(messages_out)} messages", messages_out)

async def terminal_handle_reply(args_str):
    if not current_chat["entity"]:
        print_tree_item("\033[33m⚠️\033[0m", "Warning", "No active chat", "Belum ada chat yang dibuka. Gunakan /openg <no/nama/id> terlebih dahulu.")
        return
    args_str = args_str.strip()
    if not args_str:
        print_tree_item("\033[33m⚠️\033[0m", "Usage", "/r #[msg_id] <pesan atau file_path>", "Contoh: /r #105 halo bro")
        return

    parts = args_str.split(" ", 1)
    target_msg_id = None
    content_to_send = args_str

    token0 = parts[0].strip()
    if token0.startswith("#") and token0[1:].isdigit():
        target_msg_id = int(token0[1:])
        content_to_send = parts[1].strip() if len(parts) > 1 else ""
    elif token0.isdigit():
        target_msg_id = int(token0)
        content_to_send = parts[1].strip() if len(parts) > 1 else ""
    elif current_chat.get("last_msg_id"):
        target_msg_id = current_chat["last_msg_id"]
        content_to_send = args_str

    if not target_msg_id:
        print_tree_item("\033[33m⚠️\033[0m", "Warning", "Target missing", "Cantumkan ID pesan: /r #[msg_id] <pesan>")
        return
    if not content_to_send:
        print_tree_item("\033[33m⚠️\033[0m", "Warning", "Content missing", "Masukkan teks atau path file yang ingin dibalas")
        return

    file_path, caption = _try_extract_file_path(content_to_send)
    sent_msg = None
    if file_path:
        try:
            sent_msg = await _terminal_send_file(current_chat["entity"], file_path, caption_text=caption, reply_to=target_msg_id)
            print_tree_item("\033[34m📤\033[0m", "Reply", f"#{target_msg_id} in {current_chat['name']}", f"File terkirim: {os.path.basename(file_path)}")
        except Exception as e:
            print_tree_item("\033[31m🔴\033[0m", "Error", f"Reply #{target_msg_id}", str(e))
    else:
        try:
            sent_msg = await app.send_message(current_chat["entity"], content_to_send, reply_to=target_msg_id, parse_mode=None)
            print_tree_item("\033[34m📤\033[0m", "Reply", f"#{target_msg_id} in {current_chat['name']}", content_to_send)
        except Exception as e:
            try:
                sent_msg = await app.send_message(current_chat["entity"], content_to_send, reply_to=target_msg_id)
                print_tree_item("\033[34m📤\033[0m", "Reply", f"#{target_msg_id} in {current_chat['name']}", content_to_send)
            except Exception as e2:
                print_tree_item("\033[31m🔴\033[0m", "Error", f"Reply #{target_msg_id}", str(e2))

    if sent_msg and current_chat.get("id"):
        chat_memory_history[str(current_chat["id"])].append({
            "id": sent_msg.id,
            "sender": "Owner",
            "content": f"[Reply #{target_msg_id}] {caption or content_to_send}",
            "date": datetime.now().strftime("%H:%M")
        })
        current_chat["last_msg_id"] = sent_msg.id

async def _terminal_process_command(line):
    if line in ("/exit", "/quit", "/stop"):
        print_tree_item("\033[31m🛑\033[0m", "Stop", "Bot CLI", "Menghentikan proses bot...")
        os._exit(0)
    elif line in ("/restart", "/reboot"):
        print_tree_item("\033[36m🔄\033[0m", "Restart", "Bot CLI", "Memulai ulang bot secara in-place...")
        try:
            await aria2_shutdown()
        except Exception:
            pass
        script_path = os.path.abspath(__file__)
        os.chdir(os.path.dirname(script_path))
        os.execv(sys.executable, [sys.executable, script_path] + sys.argv[1:])
    elif line == "/list":
        await list_dialogs()
    elif line.startswith("/openg"):
        parts = line.split(" ", 1)
        if len(parts) < 2 or not parts[1].strip():
            print_tree_item("\033[33m⚠️\033[0m", "Usage", "/openg <nomor / nama / id>", "Gunakan /list untuk melihat nomor chat")
        else:
            await open_group(parts[1])
    elif line == "/close":
        old_name = current_chat["name"] or "None"
        current_chat["entity"] = None
        current_chat["name"] = None
        current_chat["id"] = None
        current_chat["last_msg_id"] = None
        current_chat["unread"] = 0
        broadcast_ipc_state()
        print_tree_item("\033[33m🚪\033[0m", "Close", old_name, "Keluar dari chat aktif.")
    elif line.startswith(("/read", "/baca")):
        parts = line.split(" ", 1)
        limit_str = parts[1].strip() if len(parts) > 1 else "10"
        await terminal_read_messages(limit_str)
        current_chat["unread"] = 0
        broadcast_ipc_state()
    elif line.startswith("/reply") or line.startswith(("/r ", "/r#")) or line == "/r":
        prefix_len = 6 if line.startswith("/reply") else 2
        await terminal_handle_reply(line[prefix_len:].strip())
        broadcast_ipc_state()
    elif line.startswith(("/notif", "/mute", "/unmute")):
        parts = line.split()
        cmd = parts[0].lower()
        sub = parts[1].lower() if len(parts) > 1 else ""

        if cmd == "/mute" or sub == "off":
            terminal_config["notif_enabled"] = False
            broadcast_ipc_state()
            print_tree_item("\033[33m🔕\033[0m", "Config", "Notifications", [
                "Mode hening DIAKTIFKAN.",
                "Ketik /read untuk membaca pesan kapan saja, atau /unmute untuk menyalakan kembali."
            ])
        elif cmd == "/unmute" or sub == "on":
            terminal_config["notif_enabled"] = True
            broadcast_ipc_state()
            print_tree_item("\033[32m🔔\033[0m", "Config", "Notifications", "Notifikasi otomatis di terminal DIAKTIFKAN.")
        else:
            status_text = "AKTIF (Otomatis)" if terminal_config["notif_enabled"] else "NONAKTIF (Hening)"
            print_tree_item("\033[36m▼\033[0m", "Config", "Notifications", f"Status: {status_text} · Gunakan /notif on atau /notif off")
    elif line in ("/help", "?"):
        print_terminal_help()
    else:
        if not current_chat["entity"]:
            print_tree_item("\033[33m⚠️\033[0m", "Warning", "No active chat", "Belum ada chat yang dibuka. Gunakan /list lalu /openg <no/nama/id> terlebih dahulu.")
            return

        file_path, caption_text = _try_extract_file_path(line)
        sent_msg = None
        if file_path:
            try:
                sent_msg = await _terminal_send_file(current_chat["entity"], file_path, caption_text=caption_text)
                print_tree_item("\033[34m📤\033[0m", "Send", f"{current_chat['name']} · #{sent_msg.id}", f"File terkirim: {os.path.basename(file_path)}")
            except Exception as e:
                print_tree_item("\033[31m🔴\033[0m", "Error", "Upload file", str(e))
        else:
            try:
                sent_msg = await app.send_message(current_chat["entity"], line, parse_mode=None)
                print_tree_item("\033[34m📤\033[0m", "Send", f"{current_chat['name']} · #{sent_msg.id}", line)
            except Exception as e:
                try:
                    sent_msg = await app.send_message(current_chat["entity"], line)
                    print_tree_item("\033[34m📤\033[0m", "Send", f"{current_chat['name']} · #{sent_msg.id}", line)
                except Exception as e2:
                    print_tree_item("\033[31m🔴\033[0m", "Error", "Send message", str(e2))

        if sent_msg and current_chat.get("id"):
            chat_memory_history[str(current_chat["id"])].append({
                "id": sent_msg.id,
                "sender": "Owner",
                "content": f"📎 {os.path.basename(file_path)} {caption_text or ''}".strip() if file_path else line,
                "date": datetime.now().strftime("%H:%M")
            })
            current_chat["last_msg_id"] = sent_msg.id

async def _handle_ipc_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    global _ipc_clients
    _ipc_clients.add(writer)
    try:
        banner_text = get_terminal_banner_text()
        init_payload = {
            "type": "init",
            "banner": banner_text,
            "current_chat": {
                "name": current_chat.get("name"),
                "id": current_chat.get("id"),
                "unread": current_chat.get("unread", 0),
                "last_msg_id": current_chat.get("last_msg_id")
            },
            "notif_enabled": terminal_config.get("notif_enabled", True)
        }
        writer.write(json.dumps(init_payload).encode("utf-8") + b"\n")
        await writer.drain()

        while True:
            line_bytes = await reader.readline()
            if not line_bytes:
                break
            try:
                data = json.loads(line_bytes.decode("utf-8", errors="replace").strip())
            except Exception:
                continue

            msg_type = data.get("type")
            if msg_type == "cmd":
                cmd_line = data.get("line", "").strip()
                if cmd_line:
                    await _terminal_process_command(cmd_line)
                    broadcast_ipc_state()
            elif msg_type == "ping":
                writer.write(json.dumps({"type": "pong"}).encode("utf-8") + b"\n")
                await writer.drain()
    except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError):
        pass
    finally:
        _ipc_clients.discard(writer)
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass

async def ipc_terminal_server():
    """Menjalankan Unix Domain Socket Server agar konsol interaktif bisa di-attach kapan saja."""
    if os.path.exists(IPC_SOCKET_PATH):
        try:
            os.remove(IPC_SOCKET_PATH)
        except Exception:
            pass

    try:
        server = await asyncio.start_unix_server(_handle_ipc_client, path=IPC_SOCKET_PATH)
        try:
            os.chmod(IPC_SOCKET_PATH, 0o666)
        except Exception:
            pass
        logger.info(f"🔌 IPC Terminal Socket aktif di: {IPC_SOCKET_PATH}")
        async with server:
            await server.serve_forever()
    except Exception as e:
        logger.error(f"Gagal menjalankan IPC Terminal Socket di {IPC_SOCKET_PATH}: {e}")

async def terminal_loop():
    # Jika berjalan sebagai systemd service atau non-interactive shell, jangan jalankan input terminal lokal
    if is_systemd_service() or not sys.stdin or not hasattr(sys.stdin, "isatty") or not sys.stdin.isatty():
        return

    loop = asyncio.get_event_loop()
    print_terminal_banner()

    if HAS_PROMPT_TOOLKIT:
        ui_style = Style.from_dict({
            'bottom-toolbar': '#64748b bg:default',
        })
        session = PromptSession(style=ui_style)
        prompt_msg = HTML('<style fg="#ef4444"><b>&gt;</b></style> ')
        with patch_stdout():
            while True:
                try:
                    line = await session.prompt_async(prompt_msg, bottom_toolbar=get_bottom_toolbar)
                except (KeyboardInterrupt, EOFError):
                    print("\n🛑 Menghentikan bot (Ctrl+C)...")
                    os._exit(0)
                except Exception as e:
                    print(f"⚠️ Input error: {e}")
                    await asyncio.sleep(0.5)
                    continue

                line = line.strip()
                if not line:
                    continue
                await _terminal_process_command(line)
                broadcast_ipc_state()
    else:
        prompt_str = "\033[1;31m>\033[0m "
        while True:
            try:
                line = await loop.run_in_executor(None, input, prompt_str)
            except (EOFError, KeyboardInterrupt):
                print("\n🛑 Menghentikan bot (Ctrl+C)...")
                os._exit(0)
            except Exception as e:
                print(f"⚠️ Input error: {e}")
                await asyncio.sleep(0.5)
                continue

            line = line.strip()
            if not line:
                continue
            await _terminal_process_command(line)
            broadcast_ipc_state()

def register_terminal(app):
    @app.on(events.NewMessage())
    async def _track_known_chats(event):
        try:
            cid = str(event.chat_id)
            chat = await event.get_chat()

            if event.is_private:
                kind = "User"
                name = getattr(chat, 'first_name', None) or getattr(chat, 'username', None) or cid
            elif event.is_group:
                kind = "Group"
                name = getattr(chat, 'title', None) or cid
            else:
                kind = "Channel"
                name = getattr(chat, 'title', None) or cid

            if known_chats.get(cid, {}).get("name") != name or known_chats.get(cid, {}).get("kind") != kind:
                known_chats[cid] = {"name": name, "kind": kind}
                save_db(DB_KNOWN_CHATS, known_chats)
        except Exception as e:
            logger.error(f"[chat-tracker] Gagal nyatet chat: {e}")
    @app.on(events.NewMessage())
    async def _terminal_incoming_tracker(event):
        if event.sender_id == BOT_ID:
            return

        try:
            cid = event.chat_id
            is_in_current = (current_chat.get("id") is not None and cid == current_chat["id"])

            sender = await event.get_sender()
            sname = getattr(sender, 'first_name', None) or getattr(sender, 'title', None) or str(event.sender_id or 'Unknown')

            summary_parts = []
            if event.media:
                summary_parts.append(_format_media_summary(event))
            if event.raw_text:
                summary_parts.append(event.raw_text)
            content = " ".join(summary_parts) if summary_parts else "[Pesan Tanpa Teks]"
            date_str = event.date.strftime("%H:%M") if getattr(event, 'date', None) else datetime.now().strftime("%H:%M")

            chat_memory_history[str(cid)].append({
                "id": event.id,
                "sender": sname,
                "content": content,
                "date": date_str
            })

            if is_in_current:
                current_chat["last_msg_id"] = event.id
                if terminal_config.get("notif_enabled", True):
                    print_tree_item("\033[32m🟢\033[0m", "Message", f"#{event.id} · {sname}", content)
                else:
                    current_chat["unread"] = current_chat.get("unread", 0) + 1
            elif terminal_config.get("notif_enabled", True):
                if event.is_private:
                    print_tree_item("\033[32m🟢\033[0m", "Message", f"PM · {sname} #{event.id}", content)
                else:
                    chat = await event.get_chat()
                    gname = getattr(chat, 'title', None) or str(cid)
                    print_tree_item("\033[32m🟢\033[0m", "Message", f"{gname} · {sname} #{event.id}", content)
        except Exception:
            pass
