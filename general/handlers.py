"""General commands (/start, /help, /ping, /update, /changelog, /list, /ann, /statusai, /setstyle, /vidset, /ban, /info) and help callbacks."""
import os
import re
import sys
import json
import html
import time
import psutil
import asyncio
import platform
import subprocess
from datetime import datetime
from telethon import events, Button
from telethon.tl.functions.channels import EditBannedRequest
from telethon.tl.types import ChatBannedRights

from core.config import (
    BOT_ID,
    BOT_USERNAME,
    OWNER_ID,
    GEMINI_KEYS,
    MODEL_NAME,
    DB_STYLES,
    DB_HISTORY,
    DB_SETTINGS,
    DB_SPECIAL,
    DB_BLACKLIST,
    DB_KNOWN_CHATS,
    DB_VERIFY_PENDING,
    UPDATE_STATE_FILE,
    CHANGELOG_FILE,
    known_chats,
    start_time,
    cmd_pat,
    is_owner_user,
    logger,
)
from core.db import load_db, save_db, get_saved_chats, save_chat_id, get_user_res
from core.permissions import (
    ALL_FEATURES,
    FEATURE_ICONS,
    is_owner_or_su,
    is_user_admin,
    load_group_perms,
    save_group_perms,
)
from core.formatting import get_pretty_uptime, humanize_bytes
from core.menus import (
    get_start_menu,
    get_main_menu,
    get_help_menu,
    get_back_button,
    get_back_to_help_button,
    get_help_text,
)
from ai.persona import DEFAULT_STYLE
from admins.verify import handle_verify_deeplink
from scrapers.aria2_dl import aria2_shutdown

def register_general_start(app):
    @app.on(events.NewMessage(pattern=cmd_pat("start", r"(?:\s+([\s\S]*))?")))
    async def cmd_start(event):
        payload = event.pattern_match.group(1)
        if payload and payload.strip().startswith("verify_"):
            if await handle_verify_deeplink(event, payload.strip(), app, load_db, save_db, DB_VERIFY_PENDING, GEMINI_KEYS, MODEL_NAME):
                return

        sender = await event.get_sender()
        first_name = getattr(sender, 'first_name', 'Bro') or 'Bro'

        start_text = (
            f"👋 <b>Halo, {html.escape(first_name)}!</b>\n\n"
            "Kenalin, gue <b>Plendes Bot</b>. Bot santai yang bisa nemenin dan bantu-bantu kebutuhan harian lo di Telegram — mulai dari download video medsos, cari & dengerin musik, ngobrol bareng AI, sampai beberapa tools lainnya.\n\n"
            "Ketik <b>/help</b> atau klik tombol di bawah buat lihat daftar perintah lengkap yang bisa lo pake ya!"
        )
        await event.reply(start_text, buttons=get_main_menu(), parse_mode='html')
    @app.on(events.NewMessage(pattern=cmd_pat("help", r"(?:\s+([\s\S]*))?")))
    async def cmd_help(event):
        """
        Panduan lengkap seluruh perintah & fungsi bot @Plendes_bot.
        """
        await event.reply(get_help_text(), buttons=get_help_menu(event.sender_id), parse_mode='html')


def register_general_utility(app):
    @app.on(events.NewMessage(pattern=cmd_pat("ping")))
    async def cmd_ping(event):
        start_time = datetime.now()
        msg = await event.reply("🏓 `Pinging...`", parse_mode='md')
        ping_time = (datetime.now() - start_time).microseconds / 1000
        await msg.edit(f"🏓 **Pong!**\nLatency: `{ping_time}ms`", parse_mode='md')
    @app.on(events.NewMessage(pattern=cmd_pat("(?:update|restart)")))
    async def cmd_update(event):
        if not is_owner_user(event.sender_id):
            return
        msg = await event.reply("🔄 **Restarting System...**\nBot bakal nyala lagi dalam beberapa detik.", parse_mode='md')
        try:
            os.makedirs(os.path.dirname(UPDATE_STATE_FILE), exist_ok=True)
            data_state = {
                "chat_id": event.chat_id,
                "message_id": msg.id,
                "time": time.time()
            }
            with open(UPDATE_STATE_FILE, "w") as f:
                json.dump(data_state, f)
        except Exception as e:
            logger.error(f"Error saving restart state: {e}")

        try:
            await aria2_shutdown()
        except Exception:
            pass
        await asyncio.sleep(0.5)

        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        main_script = os.path.join(root_dir, "main.py")
        os.chdir(root_dir)
        os.execv(sys.executable, [sys.executable, main_script] + sys.argv[1:])
    @app.on(events.NewMessage(pattern=cmd_pat("(changelog|changelogs|whatsnew)")))
    async def cmd_changelog(event):
        if not os.path.exists(CHANGELOG_FILE):
            return await event.reply("📋 Belum ada file changelog yang tercatat.", parse_mode='md')
        try:
            with open(CHANGELOG_FILE, "r", encoding="utf-8") as f:
                content = f.read().strip()
            if len(content) > 3800:
                content = content[:3800] + "\n\n*(Changelog dipotong karena batas karakter Telegram)*"
            await event.reply(content, parse_mode='md')
        except Exception as e:
            await event.reply(f"❌ Gagal membaca changelog: `{e}`")
    @app.on(events.NewMessage(pattern=cmd_pat("list")))
    async def cmd_list(event):
        if not is_owner_user(event.sender_id): return
        m = await event.reply("⏳ <code>Narik data bentar...</code>", parse_mode='html')

        saved_chats = get_saved_chats()
        groups = [cid for cid in saved_chats if str(cid).startswith('-')]

        group_text = "🏢 <b>DAFTAR GRUP:</b>\n"
        if groups:
            for gid in groups:
                try:
                    chat = await app.get_entity(int(gid))
                    group_title = getattr(chat, 'title', "Grup")
                    if getattr(chat, 'username', None): group_title += f" (@{chat.username})"
                    group_text += f"• {html.escape(group_title)}\n"
                except: group_text += "• Unknown/Kicked\n"
        else: group_text += "• Belum masuk grup mana-mana.\n"

        styles = load_db(DB_STYLES)
        style_text = "\n🎭 <b>STATUS AI USER:</b>\n"
        if styles:
            for uid, style in list(styles.items())[:50]:
                try:
                    chat = await app.get_entity(int(uid))
                    name = getattr(chat, 'first_name', "User")
                    if getattr(chat, 'username', None): name += f" (@{chat.username})"
                except: name = "Unknown"
                style_text += f"• {html.escape(name)}: <code>{html.escape(str(style))}</code>\n"
            if len(styles) > 50: style_text += f"\n<i>...dan {len(styles) - 50} user lainnya.</i>"
        else: style_text += "• Belum ada yang ngeset custom style.\n"

        final_text = f"{group_text}{style_text}"
        if len(final_text) > 4000: final_text = final_text[:4000] + "\n\n<i>...(Teks kepanjangan, terpotong)</i>"
        await m.edit(final_text, parse_mode='html')
    @app.on(events.NewMessage(pattern=cmd_pat("ann", r"(?:\s+([\s\S]*))?")))
    async def broadcast_announcement(event):
        special_users = load_db(DB_SPECIAL, default_type=list)
        if not is_owner_user(event.sender_id) and event.sender_id not in special_users:
            return await event.reply("⛔ Akses ditolak! Cuma Owner/SpecUser yg bisa make.")

        pengumuman = (event.pattern_match.group(1) or "").strip()

        if not pengumuman and not event.photo and not event.video and not event.document: 
            return await event.reply("⚠️ Format salah!\nKirim <code>/ann isi pesan</code> atau kirim gambar/video pakai caption <code>/ann isi pesan</code>", parse_mode='html')

        semua_chat = get_saved_chats()
        if not semua_chat: 
            return await event.reply("Belum ada data user.")

        m = await event.reply(f"⏳ <code>Broadcast ke {len(semua_chat)} chat...</code>", parse_mode='html')
        sukses, gagal = 0, 0

        teks_ann = f"📢 <b>PENGUMUMAN</b>\n\n{pengumuman}" if pengumuman else "📢 <b>PENGUMUMAN</b>"

        for chat_id in semua_chat:
            try:
                if event.media:
                    await app.send_message(
                        chat_id, 
                        teks_ann, 
                        file=event.media,
                        parse_mode='html'
                    )
                else:
                    await app.send_message(
                        chat_id, 
                        teks_ann, 
                        parse_mode='html'
                    )
                sukses += 1
                await asyncio.sleep(0.05)
            except: 
                gagal += 1

        await m.edit(f"✅ <b>Broadcast selesai</b>!\nSukses: {sukses} | Gagal: {gagal}", parse_mode='html')


def register_general_settings(app):
    @app.on(events.ChatAction())
    async def on_bot_group_join_event(event):
        if not (event.user_joined or event.user_added):
            return
        try:
            me = await app.get_me()
            users = await event.get_users()
        except Exception:
            return

        bot_added = False
        if event.user_id == me.id:
            bot_added = True
        elif users and any(u.id == me.id for u in users):
            bot_added = True

        if bot_added:
            chat = await event.get_chat()
            chat_id = event.chat_id
            chat_title = getattr(chat, 'title', str(chat_id)) or str(chat_id)

            save_chat_id(chat_id)
            known_chats[str(chat_id)] = {"name": chat_title, "kind": "Group"}
            save_db(DB_KNOWN_CHATS, known_chats)

            # Inisialisasi perizinan default: False (Semua fitur terkunci sampai disetujui Owner)
            perms = load_group_perms()
            cid_str = str(chat_id)
            if cid_str not in perms:
                perms[cid_str] = {
                    "enabled": False,
                    "features": {f: False for f in ALL_FEATURES},
                    "added_at": datetime.now().isoformat()
                }
                save_group_perms(perms)

            # Kirim pemberitahuan di grup
            try:
                await event.reply(
                    "👋 **Halo semuanya!**\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Terima kasih telah menambahkan **@{BOT_USERNAME}** ke grup ini.\n\n"
                    "⚠️ **Status Perizinan: Menunggu Persetujuan**\n"
                    "Penggunaan fitur bot di grup ini memerlukan perizinan dari Owner bot.\n\n"
                    "Silakan hubungi Owner bot untuk mengaktifkan bot di grup ini:\n"
                    f"👤 **Owner:** [Hubungi Owner](tg://user?id={OWNER_ID})",
                    parse_mode='md'
                )
            except Exception:
                pass

            # Beri tahu Owner via PM
            if OWNER_ID:
                try:
                    adder = await event.get_sender()
                    adder_name = getattr(adder, 'first_name', 'Seseorang') if adder else 'Seseorang'
                    adder_id = adder.id if adder else 'Unknown'
                    await app.send_message(
                        OWNER_ID,
                        "🔔 **Bot Ditambahkan ke Grup Baru!**\n"
                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Grup:** {chat_title}\n"
                        f"• **ID Grup:** `{chat_id}`\n"
                        f"• **Oleh:** {adder_name} (`{adder_id}`)\n\n"
                        "Status saat ini: 🔴 **NONAKTIF (Menunggu Izin)**\n"
                        "Gunakan perintah berikut untuk memberi izin:\n"
                        f"`/perm {chat_id} all on`",
                        parse_mode='md'
                    )
                except Exception:
                    pass
    @app.on(events.NewMessage(pattern=cmd_pat("statusai")))
    async def cmd_status_ai(event):
        uid = str(event.sender_id)
        styles = load_db(DB_STYLES)
        st_now = styles.get(uid, DEFAULT_STYLE)
        await event.reply(f"🎭 <b>Kepribadian AI Aktif:</b>\n<code>{html.escape(st_now)}</code>", parse_mode='html')
    @app.on(events.NewMessage(pattern=cmd_pat("setstyle", r"(?:\s+([\s\S]*))?")))
    async def cmd_set_style(event):
        uid = str(event.sender_id)
        st_in = (event.pattern_match.group(1) or "").strip()
        if not st_in:
            return await event.reply("❌ <b>Cara Pakai</b>:\n<code>/setstyle [gaya bahasa persona]</code>\n\nContoh: <code>/setstyle cewek tsundere imut yang perhatian tapi gengsi</code>", parse_mode='html')

        styles = load_db(DB_STYLES)
        styles[uid] = st_in
        save_db(DB_STYLES, styles)

        history = load_db(DB_HISTORY)
        history[uid] = []
        save_db(DB_HISTORY, history)

        await event.reply(f"✅ <b>Kepribadian Berhasil Diubah!</b>\nSekarang AI akan merespons dengan gaya:\n<code>{html.escape(st_in)}</code>", parse_mode='html')
    @app.on(events.NewMessage(pattern=cmd_pat("vidset")))
    async def cmd_resolusi(event):
        cur = get_user_res(event.sender_id)
        cur_label = "Best (Max)" if cur == "best" else f"{cur}p"
        kb = [
            [Button.inline("360p (Hemat)", b"setres_360"), Button.inline("480p", b"setres_480")],
            [Button.inline("720p (HD)", b"setres_720"), Button.inline("1080p (Full HD)", b"setres_1080")],
            [Button.inline("1440p (2K)", b"setres_1440"), Button.inline("2160p (4K)", b"setres_2160")],
            [Button.inline("🔥 Best / Max", b"setres_best")],
        ]
        await event.reply(
            f"⚙️ <b>Pilih Resolusi Unduhan Video YouTube:</b>\n"
            f"📌 Resolusi saat ini: <code>{cur_label}</code>\n\n"
            f"💡 Kamu juga bisa ketik resolusi langsung bareng link, misal: <code>4k https://youtu.be/...</code> atau <code>720p https://youtu.be/...</code>",
            buttons=kb,
            parse_mode='html',
        )
    @app.on(events.CallbackQuery(pattern=rb"^setres_([a-z0-9]+)$"))
    async def cb_set_resolution(event):
        res = event.pattern_match.group(1).decode("utf-8").lower()
        if res not in ("144", "240", "360", "480", "720", "1080", "1440", "2160", "best"):
            return await event.answer("❌ Resolusi tidak valid.", alert=True)
        settings = load_db(DB_SETTINGS)
        settings[str(event.sender_id)] = res
        save_db(DB_SETTINGS, settings)
        label = "🔥 Best / Max" if res == "best" else f"{res}p"
        await event.answer(f"✅ Resolusi diset ke {label}!", alert=False)
        try:
            await event.edit(
                f"✅ <b>Resolusi Unduhan Disimpan!</b>\n📌 Resolusi default kamu sekarang: <code>{label}</code>",
                parse_mode='html',
            )
        except Exception:
            pass


def register_general_admin_info(app):
    @app.on(events.NewMessage(pattern=cmd_pat("ban", r"(?:\s+[\s\S]*)?")))
    async def cmd_ban(event):
        if not event.is_group: return
        if not await is_user_admin(app, event.chat_id, event.sender_id):
            return await event.reply("⛔ Perintah ini hanya dapat dijalankan oleh Admin grup.")

        reply = await event.get_reply_message()
        if not reply:
            return await event.reply("⚠️ Balas (reply) pesan anggota yang ingin di-ban!")

        target = await reply.get_sender()
        if await is_user_admin(app, event.chat_id, target.id):
            return await event.reply("⚠️ Kamu tidak dapat memblokir sesama Admin!")

        try:
            await app.edit_permissions(event.chat_id, target.id, view_messages=False)
            first_name = getattr(target, 'first_name', 'User') or 'User'
            await event.reply(f"🔨 <b>BANNED!</b>\nPengguna <a href=\"tg://user?id={target.id}\">{html.escape(first_name)}</a> resmi dikeluarkan dari grup.", parse_mode='html')
        except Exception as e:
            await event.reply(f"❌ Gagal ban member: {html.escape(str(e))}")
    @app.on(events.NewMessage(pattern=cmd_pat("info", r"(?:\s+([\s\S]*))?")))
    async def cmd_info(event):
        target = await event.get_sender()
        reply = await event.get_reply_message()

        if reply:
            target = await reply.get_sender()
        elif event.pattern_match.group(1):
            try:
                target = await app.get_entity(event.pattern_match.group(1).strip())
            except: pass

        if not target:
            return await event.reply("❌ Pengguna tidak ditemukan.")

        fname = getattr(target, 'first_name', '') or ''
        lname = getattr(target, 'last_name', '') or ''
        full_user_name = f"{fname} {lname}".strip() or "User"
        username = getattr(target, 'username', None)
        is_bot = getattr(target, 'bot', False)

        text = (
            f"👤 <b>INFORMASI PENGGUNA</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Nama:</b> {html.escape(full_user_name)}\n"
            f"• <b>ID:</b> <code>{target.id}</code>\n"
            f"• <b>Username:</b> {'@' + html.escape(username) if username else 'Tidak ada'}\n"
            f"• <b>Tipe Akun:</b> {'Bot' if is_bot else 'Pengguna'}\n"
            f"• <b>Profil:</b> <a href=\"tg://user?id={target.id}\">Kunjungi Profil</a>"
        )
        await event.reply(text, parse_mode='html')


def register_general_callbacks(app):
    @app.on(events.CallbackQuery(pattern=b"^back_to_main$"))
    async def back_to_main(event):
        try:
            await event.answer()
        except Exception:
            pass
        try:
            first_name = "Bro"
            try:
                sender = await event.get_sender()
                if sender and getattr(sender, 'first_name', None):
                    first_name = sender.first_name
            except Exception:
                pass

            start_text = (
                f"👋 <b>Halo, {html.escape(first_name)}!</b>\n\n"
                "Kenalin, gue <b>Plendes Bot</b>. Bot santai yang bisa nemenin dan bantu-bantu kebutuhan harian lo di Telegram — mulai dari download video medsos, cari & dengerin musik, ngobrol bareng AI, sampai beberapa tools lainnya.\n\n"
                "Ketik <b>/help</b> atau klik tombol di bawah buat lihat daftar perintah lengkap yang bisa lo pake ya!"
            )
            await event.edit(start_text, buttons=get_start_menu(), parse_mode='html')
        except Exception as e:
            logger.error(f"[back_to_main] Error: {e}", exc_info=True)
    @app.on(events.CallbackQuery(pattern=b"^help_full$"))
    async def callback_help_full(event):
        try:
            await event.answer()
        except Exception:
            pass
        try:
            await event.edit(get_help_text(), buttons=get_help_menu(event.sender_id), parse_mode='html')
        except Exception as e:
            logger.error(f"[callback_help_full] Error edit: {e}", exc_info=True)
            try:
                await event.reply(get_help_text(), buttons=get_help_menu(event.sender_id), parse_mode='html')
            except Exception as e2:
                logger.error(f"[callback_help_full] Fallback reply error: {e2}", exc_info=True)
    @app.on(events.CallbackQuery(pattern=b"^help_dl$"))
    async def callback_help_dl(event):
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>📥 DOWNLOADER & MEDIA</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "• <b>Auto-Downloader:</b> Tinggal kirim link sosmed langsung ke chat!\n"
            "  └ Support: TikTok (tanpa watermark), Instagram (Reels/Carousel/Story), YouTube/Shorts, X/Twitter, FB, Threads, Pinterest, Reddit, Spotify, SoundCloud, CapCut, Bluesky, Pixiv.\n"
            "• <code>/snatch [emoji]</code> - Ambil/ekstrak foto, video, GIF, atau stiker jadi Sticker Pack Telegram.\n"
            "• <code>/stwa [link pack / reply stiker]</code> - Convert Sticker Pack Telegram (statis, video, animasi TGS) ke WhatsApp (<code>.wastickers</code> / ZIP).\n"
            "• <code>/mirror &lt;link / reply file&gt;</code> - Mirror & upload file/link ke cloud storage Gofile.\n"
            "• <code>/vidset</code> - Ganti format pengiriman video (streaming MP4 atau dokumen file)."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^help_msc$"))
    async def callback_help_msc(event):
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>🎵 MUSIK & AUDIO</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "• <code>/msc &lt;judul lagu&gt;</code> - Cari lagu di YouTube, Spotify, atau SoundCloud dengan tombol pemilih platform.\n"
            "• <code>/msc &lt;link lagu&gt;</code> - Download audio MP3 dari Spotify, YouTube, atau SoundCloud lengkap dengan cover art & tags.\n"
            "• <b>Deteksi Lagu:</b> Reply audio, video, atau voice note apa aja pake <code>/msc</code> buat deteksi judul lagu & artisnya otomatis (Shazam)."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^help_ai$"))
    async def callback_help_ai(event):
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>🤖 FITUR ARTIFICIAL INTELLIGENCE (AI)</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "• <code>/aigm &lt;pertanyaan&gt;</code> - Ngobrol & tanya Gemini AI (bisa juga sambil reply foto atau dokumen).\n"
            "• <code>/aigv &lt;pertanyaan&gt;</code> - Tanya AI dengan balasan pesan suara (Voice Note).\n"
            "• <code>/draw &lt;prompt&gt;</code> - Bikin gambar ilustrasi AI dari teks deskripsi.\n"
            "• <code>/setstyle &lt;gaya&gt;</code> - Ubah gaya/kepribadian ngobrol AI (santai, wibu, sarkas, tsundere, dll).\n"
            "• <code>/statusai</code> - Cek gaya ngobrol AI yang lagi aktif di akunmu."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^help_tools$"))
    async def callback_help_tools(event):
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>🛠️ TOOLS & UTILITAS</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "• <code>/ping</code> - Cek latency dan respon bot (bisa untuk semua user).\n"
            "• <code>/stats</code> - Cek statistik & server bot (bisa untuk semua user).\n"
            "• <code>/praytime [kota]</code> - Jadwal sholat harian 5 waktu & hitung mundur adzan berikutnya.\n"
            "• <code>/info</code> (reply / id) - Cek detail informasi profil akun Telegram.\n"
            "• <code>/changelog</code> - Catatan riwayat pembaruan & update fitur bot."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^help_racing$"))
    async def callback_help_racing(event):
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>🏎️ RACING HUB (WIP)</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "<i>⚠️ Fitur ini masih tahap pengembangan (WIP), belum begitu stabil ya.</i>\n\n"
            "• <code>/racing</code> - Buka dashboard navigasi siaran balap F1 & MotoGP.\n"
            "• <code>/f1 [drivers|constructors|schedule|race]</code> - Klasemen & jadwal balapan Formula 1.\n"
            "• <code>/motogp [riders|schedule|race]</code> - Klasemen & jadwal balapan MotoGP."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^help_quote$"))
    async def callback_help_quote(event):
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>💬 QUOTE STICKER (WIP)</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "<i>⚠️ Fitur ini masih tahap pengembangan (WIP), belum begitu stabil ya.</i>\n\n"
            "• <code>/qu</code> (reply pesan) - Ubah pesan yang dibalas jadi stiker gelembung ucapan Telegram ala Quotly.\n"
            "• <code>/qu &lt;2-10&gt;</code> - Gabungin 2 sampai 10 pesan berurutan jadi satu stiker.\n"
            "• <code>/qu &lt;teks custom&gt;</code> - Buat stiker kutipan pake teks yang ditentukan."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^help_asupan$"))
    async def callback_help_asupan(event):
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>🔞 ASUPAN (WIP)</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "<i>⚠️ Fitur ini masih tahap pengembangan (WIP), belum begitu stabil ya.</i>\n\n"
            "• <code>/asupan [tag]</code> - Kirim video asupan acak dari database dengan tombol Next.\n"
            "• <code>/asupopt</code> - Menu pengaturan opsi & kategori video asupan."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^help_grup$"))
    async def callback_help_grup(event):
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>🛡️ GRUP & MODERASI (WIP)</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "<i>⚠️ Fitur ini masih tahap pengembangan (WIP), belum begitu stabil ya.</i>\n\n"
            "<b>Keamanan & Anti-Bot:</b>\n"
            "• <code>/verify [on/off]</code> - Gerbang verifikasi AI anti-bot untuk member baru via DM.\n\n"
            "<b>Filter Kata & Pesan:</b>\n"
            "• <code>/filter &lt;kata&gt; &lt;balasan&gt;</code> - Pasang balasan otomatis saat kata disebut.\n"
            "• <code>/filters</code> | <code>/stop &lt;kata&gt;</code> | <code>/stopall</code> - Kelola filter kata.\n\n"
            "<b>Catatan (Notes):</b>\n"
            "• <code>/save &lt;nama&gt; &lt;balasan&gt;</code> - Simpan catatan di grup.\n"
            "• <code>/get &lt;nama&gt;</code> atau <code>#nama</code> - Panggil catatan yang tersimpan.\n"
            "• <code>/notes</code> | <code>/clear &lt;nama&gt;</code> - Daftar dan hapus catatan.\n"
            "• <code>/notereply [on/off]</code> - Atur balasan reply saat note dipanggil.\n\n"
            "<b>Sambutan & Moderasi:</b>\n"
            "• <code>/welcome [on/off]</code> | <code>/setwelcome &lt;pesan&gt;</code> - Sambutan member baru.\n"
            "• <code>/ban</code> | <code>/unban</code> (reply) - Banned / unbanned member.\n"
            "• <code>/mute</code> | <code>/unmute</code> (reply) - Mute / unmute member.\n"
            "• <code>/kick</code> (reply) - Kick member keluar dari grup."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^help_admin$"))
    async def callback_help_admin(event):
        if not is_owner_or_su(event.sender_id):
            try:
                return await event.answer("⛔ Menu ini khusus Owner & Super User ya!", alert=True)
            except Exception:
                return
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>👑 KHUSUS OWNER & SUPER USER</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "• <code>/perm [fitur] [on/off]</code> - Atur izin firewall modul bot di grup (downloader, ai, music, racing, tools, dll).\n"
            "• <code>/permlist</code> - Cek status izin seluruh modul di grup saat ini.\n"
            "• <code>/ann &lt;pesan&gt;</code> - Broadcast pengumuman global ke seluruh pengguna & grup.\n"
            "• <code>/addsu &lt;id&gt;</code> | <code>/rmsu &lt;id&gt;</code> - Tambah / hapus Super User.\n"
            "• <code>/bl &lt;id&gt;</code> | <code>/unbl &lt;id&gt;</code> - Blacklist / unblacklist pengguna atau chat.\n"
            "• <code>/restart</code> atau <code>/update</code> - Restart bot in-place di server."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^help_owner$"))
    async def callback_help_owner(event):
        try:
            await event.answer()
        except Exception:
            pass
        text = (
            "<b>💬 CHAT DENGAN OWNER</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "Kamu bisa ngobrol langsung secara privat sama Owner bot:\n\n"
            "• Ketik <code>/chatowner</code> di PC (Private Chat) dengan bot buat mulai sesi obrolan.\n"
            "• Setelah Owner nerima permintaanmu, pesan yang kamu kirim bakal langsung diterusin ke Owner.\n"
            "• Ketik <code>/stopchat</code> kapan aja buat mengakhiri sesi chat."
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
    @app.on(events.CallbackQuery(pattern=b"^sys_info$"))
    async def callback_sys_info(event):
        try:
            await event.answer()
        except Exception:
            pass
        uptime_sec = int(time.time() - start_time)
        hours, remainder = divmod(uptime_sec, 3600)
        minutes, seconds = divmod(remainder, 60)
        cpu_usage = psutil.cpu_percent() if psutil else "N/A"
        ram = psutil.virtual_memory() if psutil else None
        ram_usage = f"{ram.percent}%" if ram else "N/A"
        text = (
            "<b>📊 SYSTEM INFORMATION</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>OS:</b> {platform.system()} {platform.release()}\n"
            f"• <b>Uptime:</b> {hours}h {minutes}m {seconds}s\n"
            f"• <b>CPU:</b> {cpu_usage}%\n"
            f"• <b>RAM:</b> {ram_usage}\n"
            f"• <b>Bot:</b> @Plendes_bot"
        )
        await event.edit(text, buttons=get_back_to_help_button(), parse_mode='html')
