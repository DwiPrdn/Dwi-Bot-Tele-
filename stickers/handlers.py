"""Sticker Snatcher (/snatch) and Quote-to-Sticker (/qu) handlers."""
import os
import re
import io
import html
import time
import shutil
import asyncio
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
    logger,
)
from core.db import get_user_res
from stickers.snatcher import SNATCH_SESSIONS
from stickers.quote import render_quote_bubble, render_multi_quote_bubble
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
