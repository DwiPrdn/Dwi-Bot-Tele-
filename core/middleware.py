"""Global incoming message middleware: chat tracking, blacklist, group permissions, and chat memory."""
import re
import asyncio
from telethon import events

from core.config import (
    OWNER_ID,
    DB_FILE,
    DB_BLACKLIST,
    DB_SPECIAL,
    BOT_USERNAME,
    KNOWN_BOT_COMMANDS,
    bl_notified_users,
    chat_memory,
    is_owner_user,
    logger,
)
from core.db import load_db, save_db, get_saved_chats
from core.permissions import COMMAND_TO_FEATURE, check_group_permission, should_notify_perm_block
from admins.chat_memory import record_event_message

def register_middleware(app):
    @app.on(events.NewMessage())
    async def general_middleware(event):
        if event.is_group or event.is_private:
            chats = get_saved_chats()
            if event.chat_id not in chats:
                SAVED_CHATS_CACHE = set(get_saved_chats())
                SAVED_CHATS_CACHE.add(event.chat_id)
                await asyncio.to_thread(save_db, DB_FILE, list(SAVED_CHATS_CACHE))

        if not event.sender:
            return

        text = event.raw_text or ""
        stripped_text = text.strip()
        uid = event.sender_id
        name = getattr(event.sender, 'first_name', 'Unknown') or "Unknown"

        # Deteksi perintah + target @bot (misal /help@AnotherBot -> bukan buat bot ini!)
        m_cmd_any = re.match(r'^[/!.]([a-zA-Z0-9_]+)(?:@([a-zA-Z0-9_]+))?(?:\s|$)', stripped_text)
        cmd_root = m_cmd_any.group(1).lower() if m_cmd_any else ""
        cmd_target_bot = (m_cmd_any.group(2) or "").lower() if m_cmd_any else ""
        is_for_other_bot = bool(cmd_target_bot and cmd_target_bot != BOT_USERNAME.lower())
        is_own_cmd = bool(cmd_root and not is_for_other_bot and cmd_root in KNOWN_BOT_COMMANDS)

        if is_for_other_bot:
            # Perintah ditujukan ke bot lain (@AnotherBot): abaikan total agar tidak nimbrung/spam!
            raise events.StopPropagation

        special_users = load_db(DB_SPECIAL, default_type=list)
        is_owner = is_owner_user(uid)
        is_special = (uid in special_users)

        # 1. CEK BLACKLIST
        bl_users = load_db(DB_BLACKLIST, default_type=list)
        if uid in bl_users:
            # User sedang di-blacklist!
            has_url = bool(re.search(r'https?://[^\s]+', text))

            # Jika user menggunakan downloader (kirim link), bot reply nothing / silent
            if has_url:
                raise events.StopPropagation

            # Jika user menjalankan perintah milik bot ini:
            if is_own_cmd:
                # Peringatan hanya ditampilkan 1 kali agar tidak spamming
                if uid not in bl_notified_users:
                    bl_notified_users.add(uid)
                    try:
                        await event.reply(
                            "🚫 **AKSES DIBLOKIR (BLACKLIST)**\n"
                            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            "Akun Anda telah dimasukkan ke dalam daftar hitam (blacklist) bot karena melanggar aturan.\n\n"
                            "Silakan hubungi Owner bot untuk pengajuan banding (unblacklist):\n"
                            f"👤 **Owner:** [Hubungi Owner](tg://user?id={OWNER_ID})",
                            parse_mode='md'
                        )
                    except Exception:
                        pass
            raise events.StopPropagation

        # 2. CEK PERIZINAN GRUP (GROUP PERMISSIONS)
        # Owner & Super User bebas dari batasan izin grup
        if event.is_group and not (is_owner or is_special):
            has_url = bool(re.search(r'https?://[^\s]+', text))
            own_cmd_root = cmd_root if is_own_cmd else ""

            target_feature = COMMAND_TO_FEATURE.get(own_cmd_root, "all") if own_cmd_root else "all"
            allowed, reason = check_group_permission(event.chat_id, target_feature)

            if not allowed:
                if reason == "group_disabled":
                    # Jika seluruh bot belum diizinkan di grup ini (balas 1x per grup agar tidak spam)
                    if own_cmd_root:
                        if should_notify_perm_block(event.chat_id, "__group__"):
                            try:
                                await event.reply(
                                    "⚠️ **AKSES GRUP BELUM DIIZINKAN**\n"
                                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                    f"Grup ini belum memiliki izin dari Owner untuk menggunakan bot **@{BOT_USERNAME}**.\n\n"
                                    "Silakan hubungi Owner bot untuk meminta perizinan penggunaan:\n"
                                    f"👤 **Owner:** [Hubungi Owner](tg://user?id={OWNER_ID})",
                                    parse_mode='md'
                                )
                            except Exception:
                                pass
                        raise events.StopPropagation
                    elif has_url:
                        # Link media di grup yang belum disetujui, abaikan secara diam-diam
                        raise events.StopPropagation

                elif reason == "feature_disabled":
                    # Fitur spesifik ini dimatikan di grup ini (balas 1x per grup/fitur agar tidak spam)
                    feature_name = target_feature if target_feature != "all" else "Fitur ini"
                    if own_cmd_root:
                        if should_notify_perm_block(event.chat_id, target_feature or "all"):
                            try:
                                await event.reply(
                                    "⚠️ **FITUR DINONAKTIFKAN**\n"
                                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                    f"Fitur **{feature_name.upper()}** sedang dinonaktifkan di grup ini oleh pengelola bot.\n\n"
                                    "Silakan hubungi Owner bot jika membutuhkan akses fitur ini:\n"
                                    f"👤 **Owner:** [Hubungi Owner](tg://user?id={OWNER_ID})",
                                    parse_mode='md'
                                )
                            except Exception:
                                pass
                        raise events.StopPropagation
                    elif has_url:
                        raise events.StopPropagation

        # Rekam pesan chat ke memori SQLite per-chat (untuk konteks helper AI di grup/chat ini)
        try:
            record_event_message(chat_memory, event, sender=event.sender)
        except Exception:
            pass

        # Logging perintah aktif
        if text.startswith(('/', '.', '!')):
            logger.info(f"👤 [{name} | {uid}] ➡️ {text[:50]}")
