"""Owner/SU user management (/addsu, /rmsu, /bl, /unbl) and group permissions (/perm, /permlist)."""
import html
from telethon import events

from core.config import (
    OWNER_ID,
    DB_SPECIAL,
    DB_BLACKLIST,
    DB_KNOWN_CHATS,
    known_chats,
    bl_notified_users,
    cmd_pat,
    is_owner_user,
    logger,
)
from core.db import load_db, save_db
from core.permissions import (
    ALL_FEATURES,
    FEATURE_ICONS,
    parse_perm_tokens,
    load_group_perms,
    save_group_perms,
    reset_perm_notifications,
)

def register_admin_perms(app):
    @app.on(events.NewMessage(pattern=cmd_pat("(addsu|rmsu|bl|unbl)", r"(?:\s+([\s\S]*))?")))
    async def manage_users(event):
        uid = event.sender_id
        args = event.text.split()
        cmd = event.pattern_match.group(1).lower()

        target_id = None
        reply = await event.get_reply_message()

        if reply:
            target_id = reply.sender_id
        elif len(args) > 1:
            try: target_id = int(args[1])
            except: return await event.reply("⚠️ ID harus berupa angka!")
        else:
            return await event.reply(f"⚠️ Format: <code>/{cmd} ID</code> atau reply pesan pengguna.", parse_mode='html')

        special_users = load_db(DB_SPECIAL, default_type=list)
        bl_users = load_db(DB_BLACKLIST, default_type=list)

        is_owner = is_owner_user(uid)
        is_special = (uid in special_users)

        if cmd in ["addsu", "rmsu"] and not is_owner:
            return await event.reply("⛔ Cuma Owner sejati yang bisa atur Super User!")
        if cmd in ["bl", "unbl"] and not (is_owner or is_special):
            return await event.reply("⛔ Cuma Owner/Super User yang bisa kelola blacklist!")

        if cmd == "addsu":
            if target_id not in special_users:
                special_users.append(target_id)
                save_db(DB_SPECIAL, special_users)
                await event.reply(f"👑 User <code>{target_id}</code> resmi diangkat jadi Super User!", parse_mode='html')
            else: await event.reply("Sudah menjadi Super User.")

        elif cmd == "rmsu":
            if target_id in special_users:
                special_users.remove(target_id)
                save_db(DB_SPECIAL, special_users)
                await event.reply(f"🗑️ User <code>{target_id}</code> dicopot dari jabatan Super User.", parse_mode='html')
            else: await event.reply("User bukan Super User.")

        elif cmd == "bl":
            if is_owner_user(target_id) or target_id in special_users:
                return await event.reply("⛔ Tidak bisa mem-blacklist Owner atau Super User!")
            if target_id not in bl_users:
                bl_users.append(target_id)
                save_db(DB_BLACKLIST, bl_users)
                bl_notified_users.discard(target_id)
                await event.reply(f"🚫 User <code>{target_id}</code> dimasukkan ke Blacklist!", parse_mode='html')
            else: await event.reply("Sudah di-blacklist.")

        elif cmd == "unbl":
            if target_id in bl_users:
                bl_users.remove(target_id)
                save_db(DB_BLACKLIST, bl_users)
                bl_notified_users.discard(target_id)
                await event.reply(f"✅ User <code>{target_id}</code> dihapus dari Blacklist.", parse_mode='html')
            else: await event.reply("User tidak ada di daftar Blacklist.")
    @app.on(events.NewMessage(pattern=cmd_pat("(perm|permlist)", r"(?:\s+([\s\S]*))?")))
    async def cmd_perm(event):
        uid = event.sender_id
        special_users = load_db(DB_SPECIAL, default_type=list)
        is_owner = is_owner_user(uid)
        is_special = (uid in special_users)

        if not (is_owner or is_special):
            return await event.reply("⛔ Cuma Owner/Super User yang bisa mengatur perizinan bot!")

        cmd_matched = (event.pattern_match.group(1) or "perm").lower()
        raw_args = (event.pattern_match.group(2) or "").strip()

        if cmd_matched == "permlist":
            raw_args = f"list {raw_args}".strip()

        tokens = [t.strip("<>[] \t") for t in raw_args.split() if t.strip("<>[] \t")]

        perms = load_group_perms()

        # 1. Jika argumen adalah 'list': Tampilkan daftar status grup
        if tokens and tokens[0].lower() == "list":
            if not perms:
                return await event.reply("Belum ada grup yang tersimpan di sistem perizinan.")
            lines = [
                "📋 **DAFTAR PERIZINAN GRUP**",
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            ]
            for i, (cid_str, data) in enumerate(perms.items(), 1):
                enabled = data.get("enabled", False)
                status_emoji = "🟢" if enabled else "🔴"
                g_name = known_chats.get(cid_str, {}).get("name") or cid_str
                lines.append(f"{i}. {status_emoji} **{g_name}** (`{cid_str}`)")
                fts = data.get("features", {})
                disabled_fts = [k for k, v in fts.items() if v is False]
                if disabled_fts:
                    lines.append(f"   └ 🚫 Off: `{', '.join(disabled_fts)}`")
            lines.append("\n💡 *Gunakan `/perm <id_grup> <fitur/all> <on/off>` untuk mengubah izin.*")
            return await event.reply("\n".join(lines), parse_mode='md')

        # 2. Tentukan target_chat_id
        target_chat_id = None
        if tokens and (tokens[0].startswith("-") or tokens[0].isdigit()):
            try:
                target_chat_id = int(tokens[0])
                tokens = tokens[1:]
            except ValueError:
                target_chat_id = None

        if not target_chat_id:
            if event.is_group:
                target_chat_id = event.chat_id
            else:
                return await event.reply(
                    "⚙️ **PENGGUNAAN PERINTAH /perm**\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "• **Perizinan Massal / Pengecualian:**\n"
                    "  - `/perm on exc <downloader> <asupan> off`\n"
                    "  - `/perm off exc <ai> <tools> on`\n"
                    "  - `/perm <downloader> off <asupan> on`\n"
                    "  - `/perm <ai> <tools> on`\n\n"
                    "• **Perizinan Standar:**\n"
                    "  - `/perm` : Cek status perizinan grup ini\n"
                    "  - `/perm on` / `/perm all on` : Buka akses bot di grup ini\n"
                    "  - `/perm off` / `/perm all off` : Kunci akses bot di grup ini\n"
                    "  - `/perm <fitur> <on/off>` : Atur status 1 fitur\n\n"
                    "• **Dari Chat Pribadi (PM):**\n"
                    "  - Awali perintah dengan ID grup, contoh:\n"
                    "    `/perm <id_grup> on exc <downloader> off`\n"
                    "  - `/permlist` : Lihat status perizinan semua grup\n\n"
                    "📋 **Pilihan Fitur:** `all`, `downloader`, `mirror`, `ai`, `music`, `racing`, `quote`, `asupan`, `tools`, `moderation` (`mod`)",
                    parse_mode='md'
                )

        cid_str = str(target_chat_id)
        group_cfg = perms.get(cid_str, {"enabled": False, "features": {f: False for f in ALL_FEATURES}})

        # Ambil nama grup
        chat_name = known_chats.get(cid_str, {}).get("name")
        if not chat_name:
            try:
                ch_ent = await app.get_entity(target_chat_id)
                chat_name = getattr(ch_ent, 'title', str(target_chat_id))
            except Exception:
                chat_name = str(target_chat_id)

        # 3. Parsing token dengan helper parse_perm_tokens
        tokens_lower = [t.lower() for t in tokens]
        parsed = parse_perm_tokens(tokens_lower)

        if "error" in parsed:
            return await event.reply(
                f"⚠️ {parsed['error']}\n\n"
                "💡 **Contoh Format:**\n"
                "• `/perm on exc <downloader> <asupan> off`\n"
                "• `/perm off exc <ai> <tools> on`\n"
                "• `/perm <downloader> off <asupan> on`\n"
                "• `/perm <ai> <tools> on`\n"
                "• `/perm on` / `/perm off`",
                parse_mode='md'
            )

        action = parsed.get("action")

        # 4. Status grup saat ini
        if action == "status":
            is_active = group_cfg.get("enabled", False)
            fts = group_cfg.get("features", {})
            status_bot = "🟢 **AKTIF (DIIZINKAN)**" if is_active else "🔴 **NONAKTIF (TERKUNCI)**"

            feature_lines = []
            for ft in ALL_FEATURES:
                icon = FEATURE_ICONS.get(ft, "🔹")
                ft_on = bool(is_active and fts.get(ft, True))
                st_text = "✅ ON" if ft_on else "❌ OFF"
                feature_lines.append(f"• {icon} **{ft.capitalize()}:** {st_text}")
            status_fts_str = "\n".join(feature_lines)

            status_text = (
                "🛡️ **STATUS PERIZINAN GRUP**\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• **Grup:** {chat_name}\n"
                f"• **ID Grup:** `{target_chat_id}`\n"
                f"• **Akses Bot:** {status_bot}\n\n"
                "📋 **Status Per Fitur:**\n"
                f"{status_fts_str}\n\n"
                "⚙️ **Contoh Pengaturan:**\n"
                "• `/perm on exc <downloader> <mirror> off`\n"
                "• `/perm off exc <ai> <tools> on`\n"
                "• `/perm <mirror> off <asupan> on`\n"
                "• `/perm <ai> <tools> on`\n"
                "• `/perm on` / `/perm off`"
            )
            return await event.reply(status_text, parse_mode='md')

        if cid_str not in perms:
            perms[cid_str] = {"enabled": False, "features": {f: False for f in ALL_FEATURES}}

        # 5. Aksi: all
        if action == "all":
            new_state = parsed["state"]
            perms[cid_str]["enabled"] = new_state
            if new_state:
                perms[cid_str]["features"] = {f: True for f in ALL_FEATURES}
            else:
                perms[cid_str]["features"] = {f: False for f in ALL_FEATURES}
            reset_perm_notifications(perms, cid_str)
            save_group_perms(perms)

            status_icon = "🟢 **AKTIF (ON)**" if new_state else "🔴 **NONAKTIF (OFF)**"
            desc_str = (
                "Seluruh fitur bot dapat digunakan di grup ini." if new_state else
                "Seluruh fitur bot dikunci untuk grup ini (harus kontak Owner)."
            )
            return await event.reply(
                "✅ **PERIZINAN GRUP DIPERBARUI**\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• **Grup:** {chat_name} (`{target_chat_id}`)\n"
                f"• **Target:** `SEMUA FITUR (ALL)`\n"
                f"• **Status:** {status_icon}\n\n"
                f"ℹ️ {desc_str}",
                parse_mode='md'
            )

        # 6. Aksi: exc (Pengecualian)
        if action == "exc":
            base_state = parsed["base_state"]
            exc_map = parsed["exc_map"]

            perms[cid_str]["enabled"] = True
            if base_state:
                perms[cid_str]["features"] = {}
                for ft, st in exc_map.items():
                    perms[cid_str]["features"][ft] = st
            else:
                perms[cid_str]["features"] = {f: False for f in ALL_FEATURES}
                for ft, st in exc_map.items():
                    perms[cid_str]["features"][ft] = st

            reset_perm_notifications(perms, cid_str)
            save_group_perms(perms)

            lines = [
                "✅ **PERIZINAN GRUP DIPERBARUI**",
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
                f"• **Grup:** {chat_name} (`{target_chat_id}`)",
                f"• **Mode:** Base `{'ON (AKTIF)' if base_state else 'OFF (NONAKTIF)'}` dengan Pengecualian:\n",
                "📋 **Daftar Pengecualian:**"
            ]
            for ft, st in exc_map.items():
                st_icon = "🟢 ON" if st else "🔴 OFF"
                icon = FEATURE_ICONS.get(ft, "🔹")
                lines.append(f"  └ {icon} **{ft.capitalize()}:** {st_icon}")

            lines.append(f"\nℹ️ *Fitur lainnya default ke {'ON (Aktif)' if base_state else 'OFF (Nonaktif)'}.*")
            return await event.reply("\n".join(lines), parse_mode='md')

        # 7. Aksi: multi (Fitur Jamak / Berantai)
        if action == "multi":
            feat_map = parsed["feat_map"]
            was_enabled = bool(perms[cid_str].get("enabled", False))
            if not was_enabled:
                # Jika grup sebelumnya terkunci/baru, pastikan fitur yang TIDAK disebut tetap OFF
                perms[cid_str]["features"] = {f: False for f in ALL_FEATURES}
            elif "features" not in perms[cid_str] or not isinstance(perms[cid_str]["features"], dict):
                perms[cid_str]["features"] = {}

            if any(st for st in feat_map.values()):
                perms[cid_str]["enabled"] = True

            for ft, st in feat_map.items():
                perms[cid_str]["features"][ft] = st

            reset_perm_notifications(perms, cid_str)
            save_group_perms(perms)

            if len(feat_map) == 1:
                ft, st = next(iter(feat_map.items()))
                status_icon = "🟢 **AKTIF (ON)**" if st else "🔴 **NONAKTIF (OFF)**"
                desc_str = f"Fitur {ft.upper()} kini {'diaktifkan' if st else 'dinonaktifkan'} di grup ini."
                return await event.reply(
                    "✅ **PERIZINAN GRUP DIPERBARUI**\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"• **Grup:** {chat_name} (`{target_chat_id}`)\n"
                    f"• **Target:** `{ft.upper()}`\n"
                    f"• **Status:** {status_icon}\n\n"
                    f"ℹ️ {desc_str}",
                    parse_mode='md'
                )
            else:
                lines = [
                    "✅ **PERIZINAN GRUP DIPERBARUI**",
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
                    f"• **Grup:** {chat_name} (`{target_chat_id}`)\n",
                    "📋 **Perubahan Fitur:**"
                ]
                for ft, st in feat_map.items():
                    st_icon = "🟢 ON" if st else "🔴 OFF"
                    icon = FEATURE_ICONS.get(ft, "🔹")
                    lines.append(f"  • {icon} **{ft.capitalize()}:** {st_icon}")
                return await event.reply("\n".join(lines), parse_mode='md')
