"""Sticker Snatcher (/snatch) and Quote-to-Sticker (/qu) handlers."""
import os
import re
import io
import html
import time
import shutil
import asyncio
import aiohttp
from datetime import datetime, timezone, timedelta
from typing import List
from telethon import events, Button
from telethon.tl.types import DocumentAttributeSticker, InputStickerSetEmpty
from telethon.tl.functions.channels import GetParticipantRequest

from core.config import (
    BOT_USERNAME,
    DBBOT,
    sticker_snatcher,
    cmd_pat,
    is_owner_user,
    logger,
)
from core.db import get_user_res
from core.formatting import humanize_bytes, progress_upload
from uploader import fast_telethon
from stickers.snatcher import SNATCH_SESSIONS
from stickers.quote import render_quote_bubble, render_multi_quote_bubble
from stickers.tele2wa import (
    TELE2WA_SESSIONS,
    WA_MAX_PER_PACK,
    cleanup_old_tele2wa_sessions,
    extract_pack_short_name,
    fetch_telegram_sticker_set,
    convert_sticker_pack_to_wa,
)
from scrapers.tiktok import TikTokScraper
from scrapers.ig import InstagramScraper
from scrapers.twitter import TwitterScraper
from scrapers.threads import ThreadsScraper
from scrapers.pinterest import PinterestScraper
from scrapers.reddit import RedditScraper
from scrapers.facebook import FacebookScraper
from scrapers.youtube import YouTubeScraper
from scrapers.bluesky import BlueskyScraper
from scrapers.capcut import CapCutScraper
from scrapers.pixiv import PixivScraper

async def download_social_media_for_snatch(url: str, download_folder: str) -> List[str]:
    """
    Mengunduh konten dari tautan media sosial (Threads, Instagram, Reddit, TikTok, X/Twitter, YouTube)
    untuk diproses ke dalam Sticker Pack Telegram.
    """
    os.makedirs(download_folder, exist_ok=True)
    files = []
    try:
        if "threads.net" in url or "threads.com" in url:
            scraper = ThreadsScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/threads.json")
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif any(k in url.lower() for k in ["instagram.com", "instagr.am", "ig.me", "ddinstagram.com"]):
            scraper = InstagramScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/ig.txt")
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif "reddit.com" in url or "redd.it" in url:
            scraper = RedditScraper(download_dir=download_folder)
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif any(d in url.lower() for d in ["tiktok.com", "vt.tiktok", "vm.tiktok"]):
            scraper = TikTokScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/tiktok.txt")
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif any(d in url.lower() for d in ["x.com", "twitter.com"]):
            scraper = TwitterScraper(download_dir=download_folder)
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif any(d in url.lower() for d in ["youtube.com", "youtu.be"]):
            scraper = YouTubeScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/cookies.txt")
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif any(d in url.lower() for d in ["pin.it", "pinterest.com"]):
            scraper = PinterestScraper(download_dir=download_folder)
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif "bsky.app" in url.lower():
            scraper = BlueskyScraper(download_dir=download_folder)
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif any(d in url.lower() for d in ["facebook.com", "fb.watch"]):
            scraper = FacebookScraper(download_dir=download_folder)
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif any(d in url.lower() for d in ["capcut.com", "capcutshare.com"]):
            scraper = CapCutScraper(download_dir=download_folder)
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
        elif any(d in url.lower() for d in ["pixiv.net", "pximg.net"]):
            scraper = PixivScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/pixiv.txt")
            res = await scraper.download_post(url)
            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                files = res["data"]["downloaded_files"]
    except Exception as e:
        logger.error(f"[SnatchDL] Gagal scrape tautan {url}: {e}", exc_info=True)

    valid_files = [f for f in files if os.path.exists(f) and os.path.getsize(f) > 0]
    return valid_files

def register_stickers(app):
    @app.on(events.NewMessage(pattern=cmd_pat("snatch", r"(?:\s+([\s\S]*))?")))
    async def cmd_snatch(event):
        """
        Perintah /snatch untuk menambahkan foto/video/GIF/stiker ke sticker pack Telegram,
        baik melalui reply pesan langsung maupun lewat tautan media sosial.
        """
        uid = event.sender_id
        sender = await event.get_sender()
        first_name = (getattr(sender, 'first_name', '') or "").strip()
        last_name = (getattr(sender, 'last_name', '') or "").strip()
        full_name = f"{first_name} {last_name}".strip()
        user_name = full_name or getattr(sender, 'username', '') or "User"
        clean_display_user = user_name.replace('[', '').replace(']', '').replace('`', '').strip() or "User"
        arg = (event.pattern_match.group(1) or "").strip()
        reply = await event.get_reply_message()

        emoji = "✨"
        url_candidate = ""
        start_offset = 0.0

        tokens = arg.split()
        for tok in tokens:
            if re.search(r'https?://[^\s]+', tok):
                url_candidate = tok
            elif re.match(r'^(?:(?:\d+:)?\d+:)?\d+(?:\.\d+)?s?$', tok):
                try:
                    t = tok.lower().rstrip('s')
                    parts = t.split(':')
                    if len(parts) == 1:
                        start_offset = max(0.0, float(parts[0]))
                    elif len(parts) == 2:
                        start_offset = max(0.0, float(parts[0]) * 60 + float(parts[1]))
                    elif len(parts) == 3:
                        start_offset = max(0.0, float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2]))
                except Exception:
                    pass
            elif any(ord(char) > 127 for char in tok):
                emoji = tok

        if not url_candidate and reply and reply.text:
            m_url = re.search(r'(https?://[^\s]+)', reply.text)
            if m_url:
                candidate = m_url.group(1)
                if any(d in candidate.lower() for d in [
                    "instagram.com", "tiktok.com", "twitter.com", "x.com",
                    "threads.", "reddit.com", "redd.it", "youtube.com", "youtu.be",
                    "pin.it", "pinterest.com", "bsky.app", "facebook.com", "fb.watch",
                    "capcut.com", "capcutshare.com", "pixiv.net", "pximg.net"
                ]):
                    url_candidate = candidate

        download_folder = f"{DBBOT}downloads/snatch_{uid}_{int(time.time() * 1000)}"

        # -------------------------------------------------------------
        # KASUS A: Deteksi Tautan Media Sosial
        # -------------------------------------------------------------
        if url_candidate:
            status_msg = await event.reply("🔍 `Mendeteksi dan mengunduh konten dari tautan...`", parse_mode='md')
            files = await download_social_media_for_snatch(url_candidate, download_folder)

            if not files:
                await status_msg.edit("❌ **Gagal mengambil media dari tautan ini.** Pastikan link bersifat publik dan dapat diakses.", parse_mode='md')
                shutil.rmtree(download_folder, ignore_errors=True)
                return

            if len(files) == 1:
                await status_msg.edit("🎨 `Mengonversi media ke format stiker Telegram...`", parse_mode='md')
                ok, pack_name, pack_url, pack_title = await sticker_snatcher.snatch_to_pack(uid, user_name, files[0], emoji=emoji, start_offset=start_offset)
                shutil.rmtree(download_folder, ignore_errors=True)
                if ok:
                    caption = (
                        "✨ <b>Stiker Berhasil Ditambahkan ke Pack!</b>\n\n"
                        f"📦 <b>Pack:</b> <a href=\"{pack_url}\">{html.escape(pack_title)}</a>\n"
                        f"🎭 <b>Emoji:</b> {emoji}\n"
                        f"👤 <b>Pemilik:</b> <a href=\"tg://user?id={uid}\">{html.escape(clean_display_user)}</a>\n"
                        f"🤖 <b>Credit:</b> @{BOT_USERNAME}\n\n"
                        "Stiker siap langsung kamu gunakan di Telegram!"
                    )
                    buttons = [[Button.url(f"➕ Buka Pack (@{BOT_USERNAME})", pack_url)]]
                    await status_msg.edit(caption, buttons=buttons, parse_mode='html')
                else:
                    await status_msg.edit(f"❌ <b>Gagal menambahkan stiker:</b>\n<code>{html.escape(pack_name)}</code>", parse_mode='html')
                return

            session_id = f"{uid}_{int(time.time())}"
            SNATCH_SESSIONS[session_id] = {
                "user_id": uid,
                "user_name": user_name,
                "files": files,
                "emoji": emoji,
                "start_offset": start_offset,
                "folder": download_folder,
                "chat_id": event.chat_id,
                "created_at": time.time()
            }

            item_buttons = []
            row = []
            for i in range(len(files)):
                ext = os.path.splitext(files[i])[1].lower()
                icon = "🎬" if ext in [".mp4", ".mov", ".webm"] else "🖼️"
                row.append(Button.inline(f"{icon} Media {i + 1}", data=f"snatch_item:{session_id}:{i}"))
                if len(row) == 3 or i == len(files) - 1:
                    item_buttons.append(row)
                    row = []

            item_buttons.append([Button.inline(f"🌟 Tambah Semua ({len(files)} Media)", data=f"snatch_all:{session_id}")])
            item_buttons.append([Button.inline("❌ Batal", data=f"snatch_cancel:{session_id}")])

            caption_multi = (
                f"🖼️ <b>Multimedia Terdeteksi ({len(files)} Item)!</b>\n\n"
                f"Tautan ini memiliki beberapa media (album/carousel).\n"
                f"Silakan pilih tombol media di bawah untuk menambahkannya ke Sticker Pack kamu:"
            )
            await status_msg.edit(caption_multi, buttons=item_buttons, parse_mode='html')
            return

        # -------------------------------------------------------------
        # KASUS B: Balas (Reply) Media Telegram Langsung
        # -------------------------------------------------------------
        media_source = None
        if reply and reply.media:
            media_source = reply
        elif event.media:
            media_source = event

        if media_source:
            status_msg = await event.reply("⏳ `Mengunduh media dari Telegram...`", parse_mode='md')
            os.makedirs(download_folder, exist_ok=True)
            try:
                downloaded_file = await media_source.download_media(file=download_folder)
                if not downloaded_file or not os.path.exists(downloaded_file):
                    await status_msg.edit("❌ Gagal mengunduh media dari pesan Telegram.", parse_mode='md')
                    return

                await status_msg.edit("🎨 `Mengonversi media ke format stiker Telegram...`", parse_mode='md')
                ok, pack_name, pack_url, pack_title = await sticker_snatcher.snatch_to_pack(uid, user_name, downloaded_file, emoji=emoji, start_offset=start_offset)
                if ok:
                    caption = (
                        "✨ <b>Stiker Berhasil Ditambahkan ke Pack!</b>\n\n"
                        f"📦 <b>Pack:</b> <a href=\"{pack_url}\">{html.escape(pack_title)}</a>\n"
                        f"🎭 <b>Emoji:</b> {emoji}\n"
                        f"👤 <b>Pemilik:</b> <a href=\"tg://user?id={uid}\">{html.escape(clean_display_user)}</a>\n"
                        f"🤖 <b>Credit:</b> @{BOT_USERNAME}\n\n"
                        "Stiker siap langsung kamu gunakan di Telegram!"
                    )
                    buttons = [[Button.url(f"➕ Buka Pack (@{BOT_USERNAME})", pack_url)]]
                    await status_msg.edit(caption, buttons=buttons, parse_mode='html')
                else:
                    await status_msg.edit(f"❌ <b>Gagal menambahkan stiker:</b>\n<code>{html.escape(pack_name)}</code>", parse_mode='html')
            except Exception as e:
                logger.error(f"[cmd_snatch] Error: {e}", exc_info=True)
                await status_msg.edit(f"❌ Error saat memproses stiker: {str(e)[:200]}", parse_mode='md')
            finally:
                shutil.rmtree(download_folder, ignore_errors=True)
            return

        # -------------------------------------------------------------
        # KASUS C: Panduan Bantuan jika tidak ada media
        # -------------------------------------------------------------
        help_text = (
            "🤌 <b>Panduan Fitur Sticker Snatcher (/snatch)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "Fitur ini berfungsi untuk mengambil (snatch) media apa saja menjadi <b>Sticker Pack Telegram resmi</b> kamu!\n\n"
            "<b>📌 Fitur Unggulan:</b>\n"
            "• Durasi live stiker video dibuat maksimal sesuai standar Telegram (<b>3.0 detik</b>).\n"
            "• Mendukung foto, video, animasi GIF, stiker WebP animasi, dan album multimedia.\n\n"
            "<b>📌 Cara Penggunaan:</b>\n"
            "1. <b>Reply Media Telegram:</b>\n"
            "   Balas foto, video, GIF, atau stiker dengan <code>/snatch [emoji]</code>\n"
            "   Contoh: <code>/snatch 🔥</code>\n\n"
            "2. <b>Pilih Detik Mulai (Video):</b>\n"
            "   Kamu bisa menentukan awal klip stiker (maks 3 detik):\n"
            "   Contoh: <code>/snatch 5 🔥</code> (mulai detik ke-5) atau <code>/snatch 00:15</code>\n\n"
            "3. <b>Tautan Media Sosial:</b>\n"
            "   Kirim atau reply link IG, TikTok, X/Twitter, Threads, Reddit, atau YouTube:\n"
            "   Contoh: <code>/snatch https://www.instagram.com/p/... ❤️</code>\n\n"
            "✨ <i>Jika tautan memiliki banyak foto/video (carousel/album), bot otomatis menyediakan tombol pilihan media mana yang ingin dimasukkan ke pack!</i>"
        )
        await event.reply(help_text, parse_mode='html')
    @app.on(events.CallbackQuery(pattern=r"^snatch_item:([^:]+):(\d+)$"))
    async def cb_snatch_item(event):
        match = re.match(r"^snatch_item:([^:]+):(\d+)$", event.data.decode('utf-8'))
        if not match:
            return
        session_id, idx_str = match.group(1), match.group(2)
        session = SNATCH_SESSIONS.get(session_id)
        if not session:
            await event.answer("⚠️ Sesi pemilihan media sudah kedaluwarsa.", alert=True)
            return

        if event.sender_id != session["user_id"]:
            await event.answer("⚠️ Hanya pengguna yang menjalankan perintah yang bisa memilih.", alert=True)
            return

        idx = int(idx_str)
        if idx >= len(session["files"]):
            await event.answer("⚠️ Indeks media tidak valid.", alert=True)
            return

        target_file = session["files"][idx]
        start_offset = session.get("start_offset", 0.0)
        await event.answer(f"⏳ Memproses Media #{idx + 1}...")
        await event.edit(f"🎨 `Mengonversi & menambahkan Media #{idx + 1} ke Sticker Pack...`", parse_mode='md')

        ok, pack_name, pack_url, pack_title = await sticker_snatcher.snatch_to_pack(
            session["user_id"], session["user_name"], target_file, emoji=session["emoji"], start_offset=start_offset
        )
        if ok:
            caption = (
                f"✅ <b>Media #{idx + 1} Berhasil Ditambahkan!</b>\n\n"
                f"📦 <b>Pack:</b> <a href=\"{pack_url}\">{html.escape(pack_title)}</a>\n"
                f"🎭 <b>Emoji:</b> {session['emoji']}\n"
                f"🤖 <b>Credit:</b> @{BOT_USERNAME}\n\n"
                "Kamu bisa menambahkan media lain atau buka pack langsung."
            )
            buttons = [[Button.url(f"➕ Buka Pack (@{BOT_USERNAME})", pack_url)]]
            await event.edit(caption, buttons=buttons, parse_mode='html')
        else:
            await event.edit(f"❌ <b>Gagal menambahkan Media #{idx + 1}:</b>\n<code>{html.escape(pack_name)}</code>", parse_mode='html')
    @app.on(events.CallbackQuery(pattern=r"^snatch_all:([^:]+)$"))
    async def cb_snatch_all(event):
        match = re.match(r"^snatch_all:([^:]+)$", event.data.decode('utf-8'))
        if not match:
            return
        session_id = match.group(1)
        session = SNATCH_SESSIONS.get(session_id)
        if not session:
            await event.answer("⚠️ Sesi pemilihan media sudah kedaluwarsa.", alert=True)
            return

        if event.sender_id != session["user_id"]:
            await event.answer("⚠️ Hanya pengguna yang menjalankan perintah yang bisa memilih.", alert=True)
            return

        files = session["files"]
        total = len(files)
        start_offset = session.get("start_offset", 0.0)
        await event.answer(f"⏳ Menambahkan {total} media...")

        success_count = 0
        last_pack_name = ""
        last_pack_title = ""
        last_pack_url = ""

        for i, file_p in enumerate(files):
            try:
                await event.edit(f"🎨 `Menambahkan media ({i + 1}/{total}) ke Sticker Pack...`", parse_mode='md')
            except Exception:
                pass

            ok, pack_name, pack_url, pack_title = await sticker_snatcher.snatch_to_pack(
                session["user_id"], session["user_name"], file_p, emoji=session["emoji"], start_offset=start_offset
            )
            if ok:
                success_count += 1
                last_pack_name = pack_name
                last_pack_url = pack_url
                last_pack_title = pack_title

        if os.path.exists(session["folder"]):
            shutil.rmtree(session["folder"], ignore_errors=True)
        SNATCH_SESSIONS.pop(session_id, None)

        caption = (
            f"🎉 <b>Selesai! {success_count}/{total} Media Berhasil Ditambahkan!</b>\n\n"
            f"📦 <b>Pack:</b> <a href=\"{pack_url}\">{html.escape(last_pack_title or last_pack_name)}</a>\n"
            f"🎭 <b>Emoji:</b> {session['emoji']}\n"
            f"🤖 <b>Credit:</b> @{BOT_USERNAME}\n\n"
            "Semua stiker sudah aktif dan dapat langsung digunakan!"
        )
        buttons = [[Button.url(f"➕ Buka Pack (@{BOT_USERNAME})", last_pack_url)]]
        await event.edit(caption, buttons=buttons, parse_mode='html')
    @app.on(events.CallbackQuery(pattern=r"^snatch_cancel:([^:]+)$"))
    async def cb_snatch_cancel(event):
        match = re.match(r"^snatch_cancel:([^:]+)$", event.data.decode('utf-8'))
        if not match:
            return
        session_id = match.group(1)
        session = SNATCH_SESSIONS.get(session_id)
        if session and event.sender_id != session["user_id"]:
            await event.answer("⚠️ Hanya pemilik perintah yang bisa membatalkan.", alert=True)
            return

        if session and os.path.exists(session["folder"]):
            shutil.rmtree(session["folder"], ignore_errors=True)
        SNATCH_SESSIONS.pop(session_id, None)

        await event.edit("❌ **Pemilihan stiker dibatalkan.**", buttons=None, parse_mode='md')
    @app.on(events.NewMessage(pattern=cmd_pat("qu", r"(?:\s+([\s\S]*))?", prefixes="/!.")))
    async def cmd_qu(event):
        """
        Perintah /qu untuk mengubah pesan obrolan (teks, stiker, balasan quote, avatar pengirim)
        menjadi stiker WebP Telegram resmi ala Quotly dengan supersampling 2x (Ultra HD).
        Mendukung:
        - /qu (quote 1 pesan yang dibalas)
        - /qu <jumlah> (quote 2 hingga 10 pesan sekaligus)
        - /qu <teks> (quote dengan teks kustom)
        - Quote stiker atau foto langsung (bukan sekadar teks [Stiker])
        """
        raw_arg = (event.pattern_match.group(1) or "").strip()
        reply = await event.get_reply_message()

        if not reply and not raw_arg:
            guide = (
                "💡 <b>Panduan Fitur Quote Chat ke Stiker (/qu)</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Ubah pesan obrolan Telegram menjadi <b>stiker chat bubble keren</b> langsung di chat!\n\n"
                "<b>📌 Cara Penggunaan:</b>\n"
                "1. <b>Balas (reply) pesan siapa saja:</b>\n"
                "   Balas chat dengan <code>/qu</code>\n"
                "   (Mendukung teks, stiker langsung, dan foto di dalam bubble)\n\n"
                "2. <b>Quote Banyak Pesan Sekaligus:</b>\n"
                "   Balas pesan pertama dengan <code>/qu 2</code>, <code>/qu 3</code>, dst. (maksimal 10 pesan)\n\n"
                "3. <b>Balas dengan teks kustom:</b>\n"
                "   Balas pesan dengan <code>/qu &lt;teks baru&gt;</code>\n\n"
                "4. <b>Quote pesan sendiri:</b>\n"
                "   Ketik langsung <code>/qu &lt;teks&gt;</code> tanpa reply."
            )
            return await event.reply(guide, parse_mode='html')

        status_msg = await event.reply("🎨 `Membuat stiker quotation HD...`", parse_mode='md')

        try:
            count = 1
            custom_text = ""
            parts = raw_arg.split(maxsplit=1)
            if parts and parts[0].isdigit():
                count = min(10, max(1, int(parts[0])))
                if len(parts) > 1:
                    custom_text = parts[1].strip()
            elif raw_arg:
                custom_text = raw_arg

            # Ambil pesan-pesan yang akan di-quote (gunakan get_messages by IDs agar tidak memicu GetHistoryRequest bot restriction)
            raw_msgs = []
            if reply and count > 1:
                raw_msgs = [reply]
                try:
                    candidate_ids = list(range(reply.id + 1, min(event.id, reply.id + count + 35)))
                    if candidate_ids:
                        fetched = await app.get_messages(event.chat_id, ids=candidate_ids)
                        if fetched:
                            if not isinstance(fetched, list):
                                fetched = [fetched]
                            following = [m for m in fetched if m and m.id > reply.id and m.id < event.id and not getattr(m, 'action', None)]
                            raw_msgs.extend(following[:count - 1])
                except Exception as fetch_err:
                    logger.warning(f"[cmd_qu] Gagal get_messages by IDs: {fetch_err}, fallback ke reply")
            elif reply:
                raw_msgs = [reply]
            else:
                raw_msgs = [event]

            quote_msgs = []
            avatar_cache = {}
            role_title_cache = {}

            async def _get_sender_role_title(chat_id, uid):
                if not uid or not (event.is_group or event.is_channel):
                    return None, None
                if uid in role_title_cache:
                    return role_title_cache[uid]
                role, title = None, None
                try:
                    from telethon.tl.types import (
                        ChannelParticipantCreator, ChannelParticipantAdmin,
                        ChatParticipantCreator, ChatParticipantAdmin,
                    )
                    part_res = await app(GetParticipantRequest(chat_id, uid))
                    p = getattr(part_res, "participant", part_res)
                    rank = (getattr(p, "rank", None) or "").strip()
                    if isinstance(p, (ChannelParticipantCreator, ChatParticipantCreator)):
                        role = "owner"
                        title = rank or "owner"
                    elif isinstance(p, (ChannelParticipantAdmin, ChatParticipantAdmin)):
                        role = "admin"
                        title = rank or "admin"
                    elif rank:
                        role = "member"
                        title = rank
                except Exception:
                    pass
                role_title_cache[uid] = (role, title)
                return role, title

            for idx, m in enumerate(raw_msgs):
                sender = await m.get_sender()
                first_name = (getattr(sender, 'first_name', '') or "").strip()
                last_name = (getattr(sender, 'last_name', '') or "").strip()
                full_name = f"{first_name} {last_name}".strip()
                sender_name = full_name or getattr(sender, 'title', '') or getattr(sender, 'username', '') or "Telegram User"
                user_id = m.sender_id or 0

                # Ambil avatar pengirim (gunakan cache agar efisien)
                if user_id not in avatar_cache:
                    try:
                        av_out = io.BytesIO()
                        dl_res = await app.download_profile_photo(sender, file=av_out)
                        avatar_cache[user_id] = av_out.getvalue() if dl_res else None
                    except Exception:
                        avatar_cache[user_id] = None
                avatar_bytes = avatar_cache.get(user_id)

                # Ambil media jika pesan berisi stiker atau foto
                media_bytes = None
                is_media_msg = bool(m.sticker or getattr(m, 'photo', None))
                if is_media_msg:
                    try:
                        med_buf = io.BytesIO()
                        if (getattr(m, 'file', None) and getattr(m.file, 'ext', '') == '.tgs' or
                                getattr(m, 'sticker', None) and getattr(m.document, 'mime_type', '') == 'application/x-tgsticker'):
                            dl_res = await app.download_media(m, file=med_buf, thumb=-1)
                        else:
                            dl_res = await app.download_media(m, file=med_buf)
                        if dl_res:
                            media_bytes = med_buf.getvalue()
                    except Exception as med_err:
                        logger.debug(f"[cmd_qu] Gagal download media: {med_err}")

                # Teks pesan (gunakan raw_text agar simbol markdown seperti ` atau ** tidak bocor)
                if custom_text and len(raw_msgs) == 1:
                    text = custom_text
                else:
                    text = m.raw_text or getattr(m, 'message', '') or ""

                # Balasan pesan (reply quote preview)
                reply_sender_name = None
                reply_snippet = None
                reply_user_id = None
                if m.is_reply:
                    try:
                        inner_reply = await m.get_reply_message()
                        if inner_reply:
                            inner_sender = await inner_reply.get_sender()
                            reply_user_id = getattr(inner_reply, 'sender_id', None)
                            if inner_sender:
                                i_first = getattr(inner_sender, 'first_name', '') or ''
                                i_last = getattr(inner_sender, 'last_name', '') or ''
                                reply_sender_name = f"{i_first} {i_last}".strip() or getattr(inner_sender, 'title', '') or getattr(inner_sender, 'username', '') or "User"
                            reply_snippet = inner_reply.raw_text or getattr(inner_reply, 'message', '') or ("[Stiker]" if getattr(inner_reply, 'sticker', None) else "[Media]")
                    except Exception:
                        pass

                # Format waktu lokal (WIB / UTC+7) untuk timestamp authentic di sudut kanan bawah bubble
                time_str = ""
                try:
                    if getattr(m, "date", None):
                        local_dt = m.date.astimezone(timezone(timedelta(hours=7)))
                        time_str = local_dt.strftime("%H:%M")
                except Exception:
                    pass

                sender_role, sender_title = await _get_sender_role_title(event.chat_id, user_id)

                quote_msgs.append({
                    "sender_name": sender_name,
                    "user_id": user_id,
                    "sender_role": sender_role,
                    "sender_title": sender_title,
                    "text": text,
                    "avatar_bytes": avatar_bytes,
                    "media_bytes": media_bytes,
                    "reply_sender": reply_sender_name,
                    "reply_text": reply_snippet,
                    "reply_user_id": reply_user_id,
                    "time_str": time_str,
                })

            # Render stiker quotation HD dengan supersampling 2x
            sticker_webp = render_multi_quote_bubble(quote_msgs)

            sticker_file = io.BytesIO(sticker_webp)
            sticker_file.name = "quote.webp"

            await app.send_file(
                event.chat_id,
                file=sticker_file,
                attributes=[DocumentAttributeSticker(alt="💬", stickerset=InputStickerSetEmpty())],
                reply_to=raw_msgs[0].id
            )
            await status_msg.delete()

        except Exception as e:
            logger.error(f"[cmd_qu] Error: {e}", exc_info=True)
            await status_msg.edit(f"❌ **Gagal membuat stiker quotation:**\n`{str(e)[:200]}`", parse_mode='md')

    # =========================================================================
    # --- [ TELEGRAM STICKER PACK -> WHATSAPP CONVERTER (/stwa, /tele2wa) ] ---
    # =========================================================================

    def _parse_sticker_range(raw_text: str, total: int) -> list:
        """Parse selection strings like '1-30', '1, 2, 7', '1-5 and 10' into sorted 0-based indices."""
        if not raw_text:
            return []
        cleaned = raw_text.strip().lower()
        cleaned = re.sub(r'\b(?:and|dan)\b|[&+;]', ',', cleaned)
        cleaned = re.sub(r'\b(?:to|sampai|sd)\b|~', '-', cleaned)
        if not re.fullmatch(r'[\d,\-\s]+', cleaned):
            return []
        out = set()
        for tok in re.split(r'[\s,]+', cleaned):
            tok = tok.strip()
            if not tok:
                continue
            if '-' in tok:
                pts = tok.split('-')
                if len(pts) != 2 or not pts[0].isdigit() or not pts[1].isdigit():
                    continue
                a, b = int(pts[0]), int(pts[1])
                if a > b:
                    a, b = b, a
                for n in range(max(1, a), min(total, b) + 1):
                    out.add(n - 1)
            elif tok.isdigit():
                n = int(tok)
                if 1 <= n <= total:
                    out.add(n - 1)
        return sorted(out)

    async def _run_tele2wa_job(
        msg,
        sid: str,
        sess: dict,
        indices: list,
        export_format: str = "wastickers",
        force_static: bool = False,
    ):
        sess["running"] = True
        sess["cancelled"] = False
        chat_id = sess["chat_id"]
        uid = sess["uid"]
        pack_data = sess["pack_data"]
        author = sess["author"]
        work_dir = f"{DBBOT}downloads/tele2wa_{uid}_{int(time.time() * 1000)}"
        os.makedirs(work_dir, exist_ok=True)

        stop_btn = [[Button.inline("🛑 Stop & Kemas Sekarang", data=f"t2wa_stop:{sid}".encode())]]
        mode_lbl = (
            "Native WA Pack (via Ubot)"
            if export_format == "wa_native"
            else ("ZIP WebP 512×512" if export_format == "zip" else ("Statis .wastickers" if force_static else ".wastickers"))
        )
        ui_lock = asyncio.Lock()
        last_ui = [0.0]

        async def _on_prog(done=0, total=1, ok=0, fail=0, elapsed=0.0):
            now = time.monotonic()
            force = (done == 0 or done >= total)
            if not force and (now - last_ui[0] < 1.6 or ui_lock.locked()):
                return
            async with ui_lock:
                last_ui[0] = time.monotonic()
                pct = (done / max(total, 1)) * 100.0
                filled = int(round(pct / 10.0))
                bar = "█" * filled + "░" * (10 - filled)
                try:
                    await msg.edit(
                        f"🔄 <b>Mengonversi Stiker ke WhatsApp ({mode_lbl})</b>\n"
                        f"📦 <b>{html.escape(pack_data['title'])}</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"<code>[{bar}] {done}/{total} ({pct:.0f}%)</code>  ·  ⏱ <code>{elapsed:.0f}s</code>\n"
                        f"✅ Berhasil: <b>{ok}</b>  |  ❌ Gagal: <b>{fail}</b>",
                        buttons=stop_btn if done < total else None,
                        parse_mode='html',
                    )
                except Exception:
                    pass

        try:
            res = await convert_sticker_pack_to_wa(
                app,
                pack_data=pack_data,
                work_dir=work_dir,
                indices=indices,
                author=author,
                export_format=export_format,
                force_static=force_static,
                progress_callback=_on_prog,
                cancel_check=lambda: bool(sess.get("cancelled")),
            )

            if not res.get("success") or not res.get("data", {}).get("outputs"):
                err = res.get("error", "Konversi gagal.")
                await msg.edit(
                    f"❌ <b>Gagal mengonversi Sticker Pack ke WhatsApp:</b>\n<code>{html.escape(str(err)[:200])}</code>",
                    buttons=None,
                    parse_mode='html',
                )
                return

            data = res["data"]
            outputs = data["outputs"]
            elapsed = data["elapsed"]
            ok_total = data["ok_count"]
            fail_total = data["fail_count"]
            req_total = data["total_requested"]

            if export_format == "wa_native":
                wa_host = os.getenv("WA_BRIDGE_HOST", "127.0.0.1").strip() or "127.0.0.1"
                wa_port = os.getenv("WA_BRIDGE_PORT", "18766").strip() or "18766"
                wa_secret = os.getenv("WA_BRIDGE_SECRET", "").strip()
                if not wa_secret:
                    await msg.edit("❌ <b>WA Bridge belum dikonfigurasi (`WA_BRIDGE_SECRET` kosong).</b>", buttons=None, parse_mode='html')
                    return

                await msg.edit(
                    f"📲 <b>Mengirim {len(outputs)} Native Sticker Pack ke WhatsApp...</b>\n"
                    f"📦 <b>{html.escape(pack_data['title'])}</b> ({ok_total} stiker)",
                    buttons=None,
                    parse_mode='html',
                )
                sent_summary = []
                total_zip_bytes = 0
                dest_jid = ""
                timeout = aiohttp.ClientTimeout(total=120)
                async with aiohttp.ClientSession(timeout=timeout) as http_sess:
                    for idx_o, out in enumerate(outputs):
                        payload = {
                            "name": out["title"],
                            "publisher": out.get("author") or author,
                            "description": f"Converted from Telegram ({pack_data['short_name']}) via @{BOT_USERNAME}",
                            "coverPath": out.get("cover_path", ""),
                            "thumbPath": out.get("thumb_path", ""),
                            "stickers": out.get("stickers", []),
                        }
                        async with http_sess.post(
                            f"http://{wa_host}:{wa_port}/send-sticker-pack",
                            json=payload,
                            headers={"X-Bridge-Secret": wa_secret},
                        ) as resp:
                            rj = await resp.json(content_type=None)
                            if resp.status != 200 or not rj.get("ok"):
                                raise RuntimeError(rj.get("error") or f"WA Bridge HTTP {resp.status}")
                            dest_jid = rj.get("destJid", dest_jid)
                            zbytes = int(rj.get("zipBytes", 0))
                            total_zip_bytes += zbytes
                            sent_summary.append(
                                f"• <b>{html.escape(out['title'])}</b> — {out['count']} stiker ({out['kind_label']}, <code>{humanize_bytes(zbytes)}</code>)"
                            )
                        if idx_o + 1 < len(outputs):
                            await asyncio.sleep(1.2)

                done_txt = (
                    f"✅ <b>Native Sticker Pack Terkirim ke WhatsApp!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    + "\n".join(sent_summary[:8])
                    + f"\n\n📊 <b>Total:</b> <b>{ok_total}/{req_total}</b> stiker  ·  💾 <code>{humanize_bytes(total_zip_bytes)}</code>  ·  ⏱ <code>{elapsed:.1f}s</code>"
                    + (f"\n📱 <b>Tujuan:</b> Chat Sendiri (<code>{html.escape(dest_jid.split('@')[0])}</code>)" if dest_jid else "")
                    + "\n\n📲 <b>Cara Simpan di WA HP:</b>\n"
                    "Buka <b>Chat Sendiri (Anda / Message Yourself)</b> → ketuk kartu Sticker Pack → tap <b>Tambah / Simpan</b>!\n"
                    "✨ <i>Tanpa APK ketiga & otomatis nge-sync ke WA Web/Desktop.</i>"
                )
                await msg.edit(done_txt, buttons=None, parse_mode='html')
                return

            for out in outputs:
                fpath = out["file_path"]
                fsize = os.path.getsize(fpath)
                thumb_p = out.get("thumb") if (out.get("thumb") and os.path.exists(out.get("thumb"))) else None
                part_lbl = f" [{out['part_index']}/{out['part_total']}]" if out["part_total"] > 1 else ""

                up_start = time.time()
                if hasattr(progress_upload, "last_updates"):
                    progress_upload.last_updates.pop(getattr(msg, "id", 0), None)
                uploaded = await fast_telethon.fast_upload(
                    app,
                    fpath,
                    progress_callback=lambda c, t, pl=part_lbl, st=up_start: progress_upload(
                        c, t, msg, st, action=f"📤 Uploading WhatsApp Pack{pl}..."
                    ),
                )

                min_warn = (
                    "\n⚠️ <i>Catatan: WhatsApp mensyaratkan minimal 3 stiker dalam 1 pack.</i>"
                    if (export_format == "wastickers" and out["count"] < 3)
                    else ""
                )
                howto = (
                    "\n📲 <b>Cara Import ke WhatsApp:</b>\n"
                    "Buka file <code>.wastickers</code> ini dengan <b>Sticker Maker</b> / <b>WStickers</b> / <b>Personal Stickers</b> → ketuk <b>Add to WhatsApp</b>."
                    if export_format == "wastickers"
                    else "\n📁 <i>Ekstrak ZIP untuk mendapatkan file WebP 512×512 siap pakai WhatsApp.</i>"
                )
                caption = (
                    f"💚 <b>WhatsApp Sticker Pack{part_lbl}</b>\n"
                    f"📦 <b>{html.escape(out['title'])}</b>\n"
                    f"👤 <b>Author:</b> <code>{html.escape(author)}</code>\n"
                    f"🎨 <b>Tipe:</b> {out['kind_label']}  ·  <b>{out['count']}</b> stiker"
                    + (f" (Total: {ok_total}/{req_total})" if out["part_total"] > 1 else "")
                    + f"\n💾 <b>Ukuran:</b> <code>{humanize_bytes(fsize)}</code>  ·  ⏱ <code>{elapsed:.1f}s</code>"
                    + (f"  |  ❌ Gagal: {fail_total}" if (fail_total and out["part_index"] == out["part_total"]) else "")
                    + min_warn
                    + howto
                    + f"\n\nConverted via /stwa @{BOT_USERNAME}"
                )

                await app.send_file(
                    chat_id,
                    file=uploaded,
                    thumb=thumb_p,
                    caption=caption,
                    parse_mode='html',
                    force_document=True,
                    part_size_kb=512,
                )

            try:
                await msg.delete()
            except Exception:
                pass
        except Exception as e:
            logger.error(f"[Tele2WA] Job error: {e}", exc_info=True)
            try:
                await msg.edit(
                    f"❌ <b>Error saat mengonversi ke WhatsApp:</b>\n<code>{html.escape(str(e)[:150])}</code>",
                    buttons=None,
                    parse_mode='html',
                )
            except Exception:
                pass
        finally:
            sess["running"] = False
            TELE2WA_SESSIONS.pop(sid, None)
            shutil.rmtree(work_dir, ignore_errors=True)

    @app.on(events.NewMessage(pattern=cmd_pat(r"(?:stwa|tele2wa|t2wa)", r"(?:\s+([\s\S]*))?", prefixes="/!.")))
    async def cmd_tele2wa(event):
        """Convert Telegram Sticker Pack (static/video/animated TGS) to WhatsApp (.wastickers / WebP ZIP)."""
        cleanup_old_tele2wa_sessions()
        uid = event.sender_id
        raw_arg = (event.pattern_match.group(1) or "").strip()
        reply = await event.get_reply_message()

        # Check if replying to a Telegram sticker
        has_reply_sticker = bool(reply and getattr(reply, "document", None) and any(
            isinstance(a, DocumentAttributeSticker) for a in (getattr(reply.document, "attributes", None) or [])
        ))

        short_name = None
        custom_author = ""

        if has_reply_sticker:
            # All argument text becomes optional custom author name
            custom_author = raw_arg.strip()
        elif raw_arg:
            # First token may be link t.me/addstickers/<name> or pack short_name; remainder is optional custom author
            parts = raw_arg.split(maxsplit=1)
            short_name = extract_pack_short_name(parts[0])
            if short_name:
                custom_author = parts[1].strip() if len(parts) > 1 else ""
        elif reply and reply.text:
            short_name = extract_pack_short_name(reply.text)

        if not has_reply_sticker and not short_name:
            guide = (
                "💚 <b>Converter Sticker Pack Telegram → WhatsApp (/stwa)</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Ubah seluruh Sticker Pack Telegram (<b>Statis, Video WEBM, & Animasi TGS</b>) menjadi file <code>.wastickers</code> siap import ke WhatsApp!\n\n"
                "<b>📌 Cara Pakai:</b>\n"
                "1. <b>Reply Stiker Telegram:</b>\n"
                "   Balas stiker apa saja dengan <code>/stwa</code>\n"
                "   Atau dengan nama pembuat custom: <code>/stwa NamaKamu</code>\n\n"
                "2. <b>Kirim Link Sticker Pack:</b>\n"
                "   <code>/stwa https://t.me/addstickers/NamaPack</code>\n"
                "   <code>/stwa https://t.me/addstickers/NamaPack NamaKamu</code>\n\n"
                "3. <b>Kirim Short Name Pack:</b>\n"
                "   <code>/stwa NamaPack</code>\n\n"
                "✨ <i>Otomatis 512×512 transparan, ukuran sesuai batas WA (≤100KB statis / ≤500KB animasi), pisah otomatis statis vs animasi, dan split per 30 stiker!</i>"
            )
            return await event.reply(guide, parse_mode='html')

        status_msg = await event.reply("🔍 <code>Membaca Sticker Pack Telegram...</code>", parse_mode='html')
        fetched = await fetch_telegram_sticker_set(
            app,
            short_name=short_name,
            reply_msg=reply if has_reply_sticker else None,
        )
        if not fetched.get("success"):
            return await status_msg.edit(
                f"❌ <b>Gagal membaca Sticker Pack:</b>\n<code>{html.escape(fetched.get('error', 'Error'))}</code>",
                parse_mode='html',
            )

        pdata = fetched["data"]
        counts = pdata["counts"]
        total = pdata["total"]
        author = custom_author[:64] if custom_author else f"@{BOT_USERNAME}"

        # Estimate .wastickers part count (respecting static/anim separation & 30-per-pack WA limit)
        n_stat = counts["static"]
        n_anim = counts["webm"] + counts["tgs"]
        est_parts = (
            ((n_stat + WA_MAX_PER_PACK - 1) // WA_MAX_PER_PACK if n_stat else 0)
            + ((n_anim + WA_MAX_PER_PACK - 1) // WA_MAX_PER_PACK if n_anim else 0)
        )

        breakdown = []
        if counts["static"]:
            breakdown.append(f"🖼️ Statis: <b>{counts['static']}</b>")
        if counts["webm"]:
            breakdown.append(f"🎬 Video: <b>{counts['webm']}</b>")
        if counts["tgs"]:
            breakdown.append(f"✨ Animasi TGS: <b>{counts['tgs']}</b>")

        sid = f"{uid}_{int(time.time() * 1000) % 1000000}"
        sess = {
            "uid": uid,
            "chat_id": status_msg.chat_id,
            "msg_id": status_msg.id,
            "pack_data": pdata,
            "author": author,
            "created_at": time.time(),
            "running": False,
            "cancelled": False,
        }
        TELE2WA_SESSIONS[sid] = sess

        owner_wa_ready = is_owner_user(uid) and bool(os.getenv("WA_BRIDGE_SECRET", "").strip())

        preview_txt = (
            f"💚 <b>Telegram → WhatsApp Sticker Converter</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>Pack:</b> <a href=\"https://t.me/addstickers/{pdata['short_name']}\">{html.escape(pdata['title'])}</a>\n"
            f"📊 <b>Total:</b> <b>{total}</b> stiker  ({', '.join(breakdown)})\n"
            f"👤 <b>Author WA:</b> <code>{html.escape(author)}</code>\n"
            f"🗂️ <b>Output:</b> ~<b>{est_parts}</b> pack (maks 30/pack)"
            + ("\n⚠️ <i>Pack campuran (Statis + Animasi) akan dipisah otomatis agar diterima WhatsApp.</i>" if (n_stat and n_anim) else "")
            + ("\n📲 <i>Owner Mode: tekan <b>Kirim Native Pack ke WA</b> untuk kirim langsung ke Chat Sendiri WA (tinggal 1× tap Tambah, tanpa APK ketiga!).</i>" if owner_wa_ready else "")
            + "\n\n<i>💡 Pilih tombol di bawah, atau reply pesan ini dengan rentang nomor (misal:</i> <code>1-30</code> · <code>1, 5, 10-20</code>"
            + (" · <code>1-15 wa</code>" if owner_wa_ready else "")
            + "<i>)</i>"
        )

        buttons = []
        if owner_wa_ready:
            buttons.append([Button.inline(f"📲 Kirim Native Pack ke WA ({total} stiker)", data=f"t2wa_wanat:{sid}".encode())])
            if total > WA_MAX_PER_PACK:
                buttons.append([Button.inline(f"📲 1-{WA_MAX_PER_PACK} Langsung ke WA (Native)", data=f"t2wa_wanat30:{sid}".encode())])
        buttons.append([Button.inline(f"📦 Convert Semua ({total} stiker · .wastickers)", data=f"t2wa_all:{sid}".encode())])
        row2 = []
        if total > WA_MAX_PER_PACK:
            row2.append(Button.inline(f"⚡ 1-{WA_MAX_PER_PACK} Saja (.wastickers)", data=f"t2wa_30:{sid}".encode()))
        if n_anim > 0:
            row2.append(Button.inline("🖼️ Versi Statis Saja", data=f"t2wa_static:{sid}".encode()))
        if row2:
            buttons.append(row2)
        buttons.append([
            Button.inline("📁 Export ZIP WebP", data=f"t2wa_zip:{sid}".encode()),
            Button.inline("❌ Batal", data=f"t2wa_cancel:{sid}".encode()),
        ])

        await status_msg.edit(preview_txt, buttons=buttons, parse_mode='html', link_preview=False)

    @app.on(events.CallbackQuery(pattern=rb"^t2wa_(wanat30|wanat|all|30|static|zip|cancel|stop):(.+)$"))
    async def cb_tele2wa(event):
        m = re.match(r"^t2wa_(wanat30|wanat|all|30|static|zip|cancel|stop):(.+)$", event.data.decode("utf-8"))
        if not m:
            return
        action, sid = m.group(1), m.group(2)
        sess = TELE2WA_SESSIONS.get(sid)
        if not sess:
            return await event.answer("⚠️ Sesi konversi sudah kedaluwarsa. Jalankan /stwa lagi.", alert=True)
        if event.sender_id != sess["uid"]:
            return await event.answer("⚠️ Hanya pengguna yang menjalankan /stwa yang bisa memilih.", alert=True)

        if action in ("wanat", "wanat30") and not is_owner_user(event.sender_id):
            return await event.answer("🚫 Fitur kirim langsung ke WA khusus Owner!", alert=True)

        if action == "stop":
            sess["cancelled"] = True
            return await event.answer("🛑 Menghentikan & mengemas stiker yang sudah selesai...")

        if action == "cancel":
            TELE2WA_SESSIONS.pop(sid, None)
            await event.answer("Dibatalkan.")
            return await event.edit("❌ <b>Konversi stiker ke WhatsApp dibatalkan.</b>", buttons=None, parse_mode='html')

        if sess.get("running"):
            return await event.answer("⏳ Konversi sedang berjalan, harap tunggu...", alert=True)

        total = sess["pack_data"]["total"]
        msg = await event.get_message()
        if action == "wanat":
            await event.answer("📲 Mengonversi & mengirim Native Pack ke WA kamu...")
            asyncio.create_task(_run_tele2wa_job(msg, sid, sess, list(range(total)), export_format="wa_native", force_static=False))
        elif action == "wanat30":
            await event.answer(f"📲 Mengonversi 1-{min(WA_MAX_PER_PACK, total)} ke Native Pack WA...")
            asyncio.create_task(_run_tele2wa_job(msg, sid, sess, list(range(min(WA_MAX_PER_PACK, total))), export_format="wa_native", force_static=False))
        elif action == "all":
            await event.answer("🚀 Memulai konversi semua stiker...")
            asyncio.create_task(_run_tele2wa_job(msg, sid, sess, list(range(total)), export_format="wastickers", force_static=False))
        elif action == "30":
            await event.answer(f"🚀 Mengonversi 1-{min(WA_MAX_PER_PACK, total)} stiker...")
            asyncio.create_task(_run_tele2wa_job(msg, sid, sess, list(range(min(WA_MAX_PER_PACK, total))), export_format="wastickers", force_static=False))
        elif action == "static":
            await event.answer("🖼️ Mengonversi ke versi statis (.wastickers)...")
            asyncio.create_task(_run_tele2wa_job(msg, sid, sess, list(range(total)), export_format="wastickers", force_static=True))
        elif action == "zip":
            await event.answer("📁 Mengonversi ke ZIP WebP 512×512...")
            asyncio.create_task(_run_tele2wa_job(msg, sid, sess, list(range(total)), export_format="zip", force_static=False))

    @app.on(events.NewMessage())
    async def tele2wa_range_reply_handler(event):
        """Allow replying directly to the /stwa preview message with sticker numbers like '1-30' or '1, 4, 8-12' (append 'wa' for Native WA Pack)."""
        if not TELE2WA_SESSIONS or not event.is_reply or not event.raw_text:
            return
        reply_id = event.reply_to_msg_id
        if not reply_id:
            return

        matched_sid, matched_sess = None, None
        for sid, sess in list(TELE2WA_SESSIONS.items()):
            if (
                sess.get("chat_id") == event.chat_id
                and sess.get("msg_id") == reply_id
                and sess.get("uid") == event.sender_id
                and not sess.get("running")
            ):
                matched_sid, matched_sess = sid, sess
                break
        if not matched_sess:
            return

        raw_sel = event.raw_text.strip()
        want_wa_native = False
        if (
            is_owner_user(event.sender_id)
            and bool(os.getenv("WA_BRIDGE_SECRET", "").strip())
            and re.search(r"(?:^|\s)wa$", raw_sel, re.I)
        ):
            want_wa_native = True
            raw_sel = re.sub(r"(?:^|\s)wa$", "", raw_sel, flags=re.I).strip() or "all"

        indices = _parse_sticker_range(raw_sel, matched_sess["pack_data"]["total"])
        if not indices:
            return

        try:
            menu_msg = await app.get_messages(event.chat_id, ids=reply_id)
        except Exception:
            menu_msg = None
        if not menu_msg:
            return

        asyncio.create_task(
            _run_tele2wa_job(
                menu_msg,
                matched_sid,
                matched_sess,
                indices,
                export_format="wa_native" if want_wa_native else "wastickers",
                force_static=False,
            )
        )
        raise events.StopPropagation
