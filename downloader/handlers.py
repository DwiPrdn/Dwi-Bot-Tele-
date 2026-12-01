"""Universal social media & URL downloader handler."""
import os
import re
import glob
import json
import html
import time
import shutil
import asyncio
from telethon import events
from telethon.tl.types import DocumentAttributeAudio

try:
    from PIL import Image
except ImportError:
    Image = None

from core.config import (
    OWNER_ID,
    DBBOT,
    DB_BLACKLIST,
    DB_SPECIAL,
    DB_ASUPAN_POOL,
    DB_CACHE_DOWNLOAD,
    BOT_USERNAME,
    user_downloading,
    is_owner_user,
    logger,
)
from core.db import load_db, save_db, get_user_res, get_yt_cookies_args
from core.permissions import check_group_permission, should_notify_perm_block
from core.formatting import format_progress_status, progress_upload
from uploader import fast_telethon
from scrapers.threads import ThreadsScraper
from scrapers.ig import InstagramScraper
from scrapers.reddit import RedditScraper
from scrapers.tiktok import TikTokScraper
from scrapers.twitter import TwitterScraper
from scrapers.youtube import YouTubeScraper
from scrapers.pinterest import PinterestScraper
from scrapers.bluesky import BlueskyScraper
from scrapers.facebook import FacebookScraper
from scrapers.capcut import CapCutScraper
from scrapers.soundcloud import SoundCloudScraper
from scrapers.spotify import SpotifyScraper
from scrapers.pixiv import PixivScraper

#--- [ DOWNLOADER ] ---
def get_url_platform_info(url: str) -> tuple[str, str]:
    u = url.lower()
    if any(k in u for k in ["tiktok.com", "vm.tiktok", "vt.tiktok"]):
        return "TikTok", "🎵"
    elif any(k in u for k in ["instagram.com", "instagr.am"]):
        return "Instagram", "📸"
    elif any(k in u for k in ["youtube.com", "youtu.be"]):
        return "YouTube", "▶️"
    elif any(k in u for k in ["x.com", "twitter.com"]):
        return "X/Twitter", "🐦"
    elif any(k in u for k in ["threads.net", "threads.com"]):
        return "Threads", "🧵"
    elif any(k in u for k in ["pinterest.com", "pin.it"]):
        return "Pinterest", "📌"
    elif any(k in u for k in ["reddit.com", "redd.it"]):
        return "Reddit", "🤖"
    elif any(k in u for k in ["facebook.com", "fb.watch"]):
        return "Facebook", "👥"
    elif any(k in u for k in ["capcut.com", "capcutshare.com"]):
        return "CapCut", "🎬"
    elif any(k in u for k in ["spotify.com", "spotify.link", "spoti.fi"]):
        return "Spotify", "🎧"
    elif any(k in u for k in ["soundcloud.com", "snd.sc"]):
        return "SoundCloud", "☁️"
    elif any(k in u for k in ["pixiv.net", "pximg.net"]):
        return "Pixiv", "🎨"
    elif "bsky.app" in u:
        return "Bluesky", "🦋"
    return "Media", "⚡"


# Karakter prefix perintah yang lazim digunakan bot Telegram
_DL_PREFIX_CHARS = ('/', '!', '.', '#', '?', '$', ',', '>', '~', ';', '%', '^', '&', '*', '+', '=')

# Perintah bot lain (misal VC music player, YouTube bots, search, utility) yang tidak boleh dibajak downloader
_FOREIGN_COMMANDS = {
    # YouTube & Music Player bots (VC players / Rose / Yukki / GroupMusic / Victoria dll)
    "yt", "youtube", "ytdl", "play", "vplay", "cplay", "stream", "song", "music",
    "audio", "lirik", "lyrics", "queue", "playlist", "search", "spotify", "sp",
    "soundcloud", "sc", "radio", "pause", "resume", "skip",
    # Platform prefixes yang sering dijadikan trigger bot lain
    "tt", "tiktok", "ig", "insta", "instagram", "reels", "fb", "facebook",
    "tw", "twitter", "threads", "pin", "pinterest", "reddit", "bsky",
    # Utility bot commands
    "qr", "scan", "check", "short", "shorten", "bitly", "tinyurl", "vt",
    "virustotal", "whois", "ping", "info", "help", "start",
    # Perintah internal bot sendiri yang mengonsumsi link/teks
    "mirror", "kang", "snatch", "stwa", "tele2wa", "t2wa", "qu", "quote", "aigm", "aigv", "draw",
    "asupan", "filter", "racing", "f1", "motogp", "msc", "gemini", "ai", "gpt"
}

_EXPLICIT_DL_COMMANDS = {
    "dl", "download", "unduh", "tarik", "sedot", "save", "ambil", "get", "dwn"
}



def register_downloader(app):
    @app.on(events.NewMessage())
    async def universal_downloader_handler(event):
        if not event.text or "http" not in event.text.lower():
            return
        raw_urls = re.findall(r'(https?://[^\s]+)', event.text)
        if not raw_urls:
            return

        me = await app.get_me()
        reply = await event.get_reply_message()
        if reply and reply.sender_id == me.id: return

        raw_text = event.text.strip()
        words = raw_text.split()
        if not words: return

        bot_username = (me.username or "plendes_bot").lower()
        first_token = words[0].lower()

        # 1. Jika pesan memanggil bot lain secara spesifik (@other_bot atau /cmd@other_bot), jangan bajak request-nya
        if first_token.startswith('@'):
            mentioned = first_token.lstrip('@').split(':')[0]
            if mentioned != bot_username:
                return
        if '@' in first_token and any(first_token.startswith(p) for p in _DL_PREFIX_CHARS):
            target_bot = first_token.split('@', 1)[1].split(':')[0]
            if target_bot and target_bot != bot_username:
                return

        # Bersihkan prefix simbol dan postfix @bot
        cmd_name = re.sub(r'^[/' + re.escape(''.join(_DL_PREFIX_CHARS)) + r']+', '', first_token).split('@')[0]
        is_explicit_dl = cmd_name in _EXPLICIT_DL_COMMANDS

        # 2. Jika pesan diawali simbol prefix perintah (misal /yt, !play, .check, /aigm) dan bukan perintah download eksplisit
        has_prefix = any(first_token.startswith(p) for p in _DL_PREFIX_CHARS)
        if has_prefix and not is_explicit_dl:
            return

        # 3. Jika token pertama adalah perintah luar tanpa prefix (misal: "yt <link>", "play <link>", "song <link>")
        if cmd_name in _FOREIGN_COMMANDS and not is_explicit_dl:
            return

        uid = event.sender_id

        # Cek blacklist di level downloader: user blacklist diabaikan secara silent
        bl_users = load_db(DB_BLACKLIST, default_type=list)
        if uid in bl_users:
            return

        # 4. Cek kata sebelum URL pertama (misal: "@Plendes_bot yt https://...", "tolong play https://...")
        first_url_pos = event.text.find(raw_urls[0])
        text_before_url = event.text[:first_url_pos].strip().split()
        if text_before_url:
            prev_word = re.sub(r'^[/' + re.escape(''.join(_DL_PREFIX_CHARS)) + r']+', '', text_before_url[-1].lower()).split('@')[0]
            if prev_word in _FOREIGN_COMMANDS and prev_word not in _EXPLICIT_DL_COMMANDS:
                return

        valid_urls = []
        supported_pattern = re.compile(
            r'(tiktok\.com|instagram\.com|instagr\.am|ig\.me|ddinstagram\.com|youtube\.com|youtu\.be|x\.com|twitter\.com|'
            r'facebook\.com|fb\.watch|threads\.(?:com|net)|pin\.it|pinterest\.com|'
            r'vm\.tiktok|vt\.tiktok|reddit\.com|redd\.it|bsky\.app|capcut\.com|'
            r'capcutshare\.com|soundcloud\.com|snd\.sc|spotify\.com|spotify\.link|spoti\.fi|pixiv\.net|pximg\.net)',
            re.I
        )

        for url in raw_urls:
            # Bersihkan tanda baca di akhir link (seperti '.', ',', '!', '?', ')', dll)
            cleaned_url = re.sub(r'[\.,!?:;)\"\'>\]]+$', '', url)
            if supported_pattern.search(cleaned_url):
                valid_urls.append(cleaned_url)

        # Hilangkan duplikat sembari menjaga urutan kemunculan
        seen = set()
        valid_urls = [u for u in valid_urls if not (u in seen or seen.add(u))]
        if not valid_urls:
            return

        # Cek izin grup untuk downloader (HANYA setelah dipastikan ada link media yang didukung!)
        if event.is_group:
            special_users = load_db(DB_SPECIAL, default_type=list)
            is_owner = is_owner_user(uid)
            is_special = (uid in special_users)
            if not (is_owner or is_special):
                allowed, reason = check_group_permission(event.chat_id, "downloader")
                if not allowed:
                    # Hanya beri tahu jika user secara eksplisit memanggil perintah download / mention bot;
                    # jika sekadar share link biasa saat fitur nonaktif, abaikan secara diam-diam agar tidak spam.
                    bot_mention = f"@{bot_username}"
                    if is_explicit_dl or (bot_mention in raw_text.lower()):
                        notify_key = "__group__" if reason == "group_disabled" else "downloader"
                        if should_notify_perm_block(event.chat_id, notify_key):
                            try:
                                await event.reply(
                                    "⚠️ **FITUR DINONAKTIFKAN**\n"
                                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                    "Fitur **DOWNLOADER** sedang dinonaktifkan di grup ini oleh pengelola bot.\n\n"
                                    "Silakan hubungi Owner bot jika membutuhkan akses fitur ini:\n"
                                    f"👤 **Owner:** [Hubungi Owner](tg://user?id={OWNER_ID})",
                                    parse_mode='md'
                                )
                            except Exception:
                                pass
                    return

        # Filter obrolan santai di Grup:
        # Jika di grup/supergroup dan pesan panjang (> 15 kata) tanpa mention bot atau kata kunci download,
        # jangan unduh sembarangan (user hanya berbagi link dalam konteks diskusi).
        is_private = event.is_private
        if not is_private and not is_explicit_dl:
            lower_text = raw_text.lower()
            bot_mention = f"@{me.username.lower()}" if me.username else "@plendes_bot"
            has_bot_mention = (bot_mention in lower_text) or (reply and reply.sender_id == me.id)
            dl_intent_keywords = [
                "dl", "download", "unduh", "save", "bot", "tarik", "sedot", "ambil",
                "convert", "puter", "putar", "play", "dwn", "mp4", "mp3", "vid", "video", "lagu"
            ]
            has_dl_intent = any(re.search(r'\b' + re.escape(kw) + r'\b', lower_text) for kw in dl_intent_keywords)

            if len(words) > 15 and not has_bot_mention and not has_dl_intent:
                return

        user_res = get_user_res(uid)
        download_folder = f"{DBBOT}/downloads/univ_{uid}_{int(time.time())}"
        threads_downloader = ThreadsScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/threads.json")
        ig_downloader = InstagramScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/ig.txt")
        reddit_downloader = RedditScraper(download_dir=download_folder)
        tiktok_downloader = TikTokScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/tiktok.txt")
        twitter_downloader = TwitterScraper(download_dir=download_folder)
        youtube_downloader = YouTubeScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/cookies.txt")
        pinterest_downloader = PinterestScraper(download_dir=download_folder)
        bluesky_downloader = BlueskyScraper(download_dir=download_folder)
        facebook_downloader = FacebookScraper(download_dir=download_folder)
        capcut_downloader = CapCutScraper(download_dir=download_folder)
        soundcloud_downloader = SoundCloudScraper(download_dir=download_folder)
        spotify_downloader = SpotifyScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/cookies.txt")
        pixiv_downloader = PixivScraper(download_dir=download_folder, cookie_file=f"{DBBOT}cookies/pixiv.txt")
        os.makedirs(download_folder, exist_ok=True)

        if len(valid_urls) == 1:
            p_name, p_icon = get_url_platform_info(valid_urls[0])
            status_msg = await event.reply(f"{p_icon} **[{p_name}]** `Nemu Link, mrosses...`", parse_mode='md')
        else:
            platforms = list(dict.fromkeys([get_url_platform_info(u)[0] for u in valid_urls]))
            status_msg = await event.reply(
                f"🎯 Nemu **[Multi-Downloader]** {len(valid_urls)} link ({', '.join(platforms)})\n"
                f"⏳ ` Otw Download...`",
                parse_mode='md'
            )

        try:
            cache_db = load_db(DB_CACHE_DOWNLOAD)
            keep_status_msg = False

            for idx, url in enumerate(valid_urls, 1):
                keep_status_msg = False
                file_path = f"{download_folder}/{event.id}_vid{idx}.mp4"

                if "threads.net" in url or "threads.com" in url:
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)

                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (mungkin file asli dihapus): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping threads...`", parse_mode='md')

                    result = await threads_downloader.download_post(url)

                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil postingan Threads:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]

                    caption_final = f"✨ <b>@{post_data['username']}</b>\n\n<blockquote expandable>{html.escape(post_data['caption'][:800])}</blockquote>\n\n❤️ {post_data['like_count']} Likes | 💬 {post_data['reply_count']} Replies\nDownloaded By @Plendes_bot"

                    if not post_data.get("downloaded_files"):
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        thread_files = post_data["downloaded_files"]
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=thread_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)

                    except Exception as e:
                        logger.error(f"Gagal ngirim media Threads: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media Threads: {str(e)[:50]}")

                    continue

                if any(k in url.lower() for k in ["instagram.com", "instagr.am", "ig.me", "ddinstagram.com"]):
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)

                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (mungkin file asli dihapus): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping Instagram...`", parse_mode='md')

                    result = await ig_downloader.download_post(url)

                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil postingan Instagram:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    if "stories" in url:
                        caption_final = f"✨ <b>@{post_data['username']}</b> (Instagram Story)\n\nDownloaded By @Plendes_bot"
                    else:
                        caption_final = f"✨ <b>@{post_data['username']}</b>\n\n<blockquote expandable>{html.escape(post_data['caption'][:800])}</blockquote>\n\n❤️ {post_data['like_count']} Likes | 💬 {post_data['reply_count']} Comments\nDownloaded By @Plendes_bot"

                    ig_files = post_data.get("downloaded_files") or []
                    if not ig_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=ig_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)

                            try:
                                if "/reel/" in url or "/p/" in url:
                                    pool_data = load_db(DB_ASUPAN_POOL)
                                    clean_u = url.split("?")[0].rstrip("/") + "/"
                                    def_list = pool_data.setdefault("default", [])
                                    if clean_u not in def_list:
                                        def_list.append(clean_u)
                                        save_db(DB_ASUPAN_POOL, pool_data)
                            except Exception:
                                pass

                    except Exception as e:
                        logger.error(f"Gagal ngirim media Instagram: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media Instagram: {str(e)[:50]}")

                    continue

                if "reddit.com" in url or "redd.it" in url:
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)

                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (mungkin file asli dihapus): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping Reddit...`", parse_mode='md')

                    result = await reddit_downloader.download_post(url)

                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil postingan Reddit:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    caption_final = f"✨ <b>@{post_data['username']}</b>\n\n<blockquote expandable>{html.escape(post_data['caption'][:800])}</blockquote>\n\n⬆️ {post_data['like_count']} Upvotes | 💬 {post_data['reply_count']} Comments\nDownloaded By @Plendes_bot"

                    reddit_files = post_data.get("downloaded_files") or []
                    if not reddit_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=reddit_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)

                    except Exception as e:
                        logger.error(f"Gagal ngirim media Reddit: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media Reddit: {str(e)[:50]}")

                    continue

                if any(d in url.lower() for d in ["tiktok.com", "vt.tiktok", "vm.tiktok"]):
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)

                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (mungkin file asli dihapus): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping TikTok...`", parse_mode='md')

                    result = await tiktok_downloader.download_post(url)

                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil postingan TikTok:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    cap_text = (post_data.get('caption') or '').strip()
                    quote_part = f"\n\n<blockquote expandable>{html.escape(cap_text[:800])}</blockquote>" if cap_text else ""
                    caption_final = f"✨ <b>@{post_data.get('username', 'tiktok')}</b>{quote_part}\n\n❤️ {post_data.get('like_count', 0)} Likes | 💬 {post_data.get('reply_count', 0)} Comments\nDownloaded By @Plendes_bot"

                    tt_files = post_data.get("downloaded_files") or []
                    if not tt_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=tt_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)

                    except Exception as e:
                        logger.error(f"Gagal ngirim media TikTok: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media TikTok: {str(e)[:50]}")

                    continue

                if any(d in url.lower() for d in ["x.com", "twitter.com"]):
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)

                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (mungkin file asli dihapus): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping Twitter/X...`", parse_mode='md')

                    result = await twitter_downloader.download_post(url)

                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil postingan Twitter/X:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    caption_final = f"✨ <b>@{post_data['username']}</b>\n\n<blockquote expandable>{html.escape(post_data['caption'][:800])}</blockquote>\n\n❤️ {post_data['like_count']} Likes | 💬 {post_data['reply_count']} Replies\nDownloaded By @Plendes_bot"

                    tw_files = post_data.get("downloaded_files") or []
                    if not tw_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=tw_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)

                    except Exception as e:
                        logger.error(f"Gagal ngirim media Twitter/X: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media Twitter/X: {str(e)[:50]}")

                    continue

                if any(d in url.lower() for d in ["youtube.com", "youtu.be"]):
                    is_comm = YouTubeScraper.is_community_url(url)
                    # Cek override resolusi inline di pesan (misal "4k https://youtu.be/...", "1440p ...", "720p ...")
                    inline_res_m = re.search(r'\b(2160p?|4k|1440p?|2k|1080p?|720p?|480p?|360p?|240p?|144p?)\b', raw_text, re.I)
                    target_res = inline_res_m.group(1).lower() if inline_res_m else user_res
                    cache_key = url if is_comm else f"{url}#res={target_res}"

                    if cache_key in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[cache_key]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)

                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (YouTube): {cache_err}", exc_info=True)

                    res_tag = "Community Post" if is_comm else (target_res.upper() if target_res in ("4k", "2k", "best") else f"{target_res.rstrip('p')}p")
                    if is_comm:
                        await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping YouTube Community...`", parse_mode='md')
                        result = await youtube_downloader.download_post(url, resolution=target_res)
                    else:
                        await status_msg.edit(
                            format_progress_status(
                                action=f"📥 Downloading YouTube ({res_tag}) [{idx}/{len(valid_urls)}]...",
                                speed="-- MB/s",
                                eta="--:--",
                                percent=0.0,
                            )
                        )
                        yt_last_edit = [0.0]
                        yt_last_stage = [""]
                        yt_edit_lock = asyncio.Lock()

                        def on_yt_progress(percent=0.0, speed="-- MB/s", eta="--:--", stage="downloading", resolution=None, **_kw):
                            now_p = time.time()
                            stage_changed = (stage != yt_last_stage[0])
                            is_done = float(percent) >= 100.0
                            if not stage_changed and not is_done and (now_p - yt_last_edit[0] < 1.5):
                                return
                            yt_last_edit[0] = now_p
                            yt_last_stage[0] = stage
                            lbl = resolution or res_tag
                            act = (
                                f"🎬 Merging YouTube ({lbl}) [{idx}/{len(valid_urls)}]..."
                                if stage == "merging"
                                else f"📥 Downloading YouTube ({lbl}) [{idx}/{len(valid_urls)}]..."
                            )
                            prog_txt = format_progress_status(
                                action=act,
                                speed=str(speed or "-- MB/s"),
                                eta=str(eta or "--:--"),
                                percent=float(percent),
                            )

                            async def _do_yt_edit(force: bool = stage_changed or is_done):
                                if not force and yt_edit_lock.locked():
                                    return
                                async with yt_edit_lock:
                                    try:
                                        await status_msg.edit(prog_txt)
                                    except Exception:
                                        pass

                            asyncio.ensure_future(_do_yt_edit())

                        result = await youtube_downloader.download_post(
                            url, resolution=target_res, progress_callback=on_yt_progress
                        )

                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil konten YouTube:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    author_esc = html.escape(post_data.get('username') or 'YouTube Creator')
                    caption_esc = html.escape(post_data.get('caption', '')[:800])
                    actual_res = post_data.get('resolution')
                    header_suffix = " (YouTube Community)" if is_comm else (f" ({actual_res})" if actual_res else "")
                    caption_final = f"✨ <b>{author_esc}</b>{header_suffix}\n\n<blockquote expandable>{caption_esc}</blockquote>\n\n❤️ {post_data.get('like_count', 0)} Likes | 💬 {post_data.get('reply_count', 0)} Comments\nDownloaded By @Plendes_bot"

                    yt_files = post_data.get("downloaded_files") or []
                    if not yt_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        if hasattr(progress_upload, "last_updates"):
                            progress_upload.last_updates.pop(getattr(status_msg, 'id', 0), None)
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=yt_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        for f in yt_files:
                            try:
                                if os.path.exists(f):
                                    os.remove(f)
                            except Exception:
                                pass

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[cache_key] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)

                    except Exception as e:
                        logger.error(f"Gagal ngirim media YouTube: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media YouTube: {str(e)[:50]}")

                    continue

                if any(d in url.lower() for d in ["pin.it", "pinterest.com"]):
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)
                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (Pinterest): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping Pinterest...`", parse_mode='md')
                    result = await pinterest_downloader.download_post(url)
                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil postingan Pinterest:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    user_pin = html.escape((post_data.get('username') or 'Pinterest').lstrip('@'))
                    cap_pin = html.escape(post_data.get('caption', '')[:800])
                    quote_part = f"\n\n<blockquote expandable>{cap_pin}</blockquote>" if cap_pin else ""
                    caption_final = f"✨ <b>@{user_pin}</b>{quote_part}\n\nDownloaded By @Plendes_bot"

                    pin_files = post_data.get("downloaded_files") or []
                    if not pin_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=pin_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)
                    except Exception as e:
                        logger.error(f"Gagal ngirim media Pinterest: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media Pinterest: {str(e)[:50]}")
                    continue

                if "bsky.app" in url.lower():
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)
                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (Bluesky): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping Bluesky...`", parse_mode='md')
                    result = await bluesky_downloader.download_post(url)
                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil postingan Bluesky:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    user_bsky = html.escape(post_data.get('username') or 'Bluesky User')
                    cap_bsky = html.escape(post_data.get('caption', '')[:800])
                    caption_final = f"✨ <b>@{user_bsky}</b>\n\n<blockquote expandable>{cap_bsky}</blockquote>\n\n❤️ {post_data.get('like_count', 0)} Likes | 💬 {post_data.get('reply_count', 0)} Replies\nDownloaded By @Plendes_bot"

                    bsky_files = post_data.get("downloaded_files") or []
                    if not bsky_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=bsky_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)
                    except Exception as e:
                        logger.error(f"Gagal ngirim media Bluesky: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media Bluesky: {str(e)[:50]}")
                    continue

                if any(d in url.lower() for d in ["facebook.com", "fb.watch"]):
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)
                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (Facebook): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping Facebook...`", parse_mode='md')
                    result = await facebook_downloader.download_post(url)
                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil postingan Facebook:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    user_fb = html.escape(post_data.get('username') or 'Facebook Creator')
                    cap_fb = html.escape(post_data.get('caption', '')[:800])
                    caption_final = f"✨ <b>{user_fb}</b>\n\n<blockquote expandable>{cap_fb}</blockquote>\n\nDownloaded By @Plendes_bot"

                    fb_files = post_data.get("downloaded_files") or []
                    if not fb_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=fb_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)
                    except Exception as e:
                        logger.error(f"Gagal ngirim media Facebook: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media Facebook: {str(e)[:50]}")
                    continue

                if any(d in url.lower() for d in ["capcut.com", "capcutshare.com"]):
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)
                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (CapCut): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping CapCut...`", parse_mode='md')
                    result = await capcut_downloader.download_post(url)
                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil CapCut:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    user_cc = html.escape(post_data.get('username') or 'CapCut Creator')
                    cap_cc = html.escape(post_data.get('caption', '')[:800])
                    caption_final = f"✨ <b>CapCut Template</b> (@{user_cc})\n\n<blockquote expandable>{cap_cc}</blockquote>\n\n❤️ {post_data.get('like_count', 0)} Likes\nDownloaded By @Plendes_bot"

                    cc_files = post_data.get("downloaded_files") or []
                    if not cc_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=cc_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)
                    except Exception as e:
                        logger.error(f"Gagal ngirim media CapCut: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media CapCut: {str(e)[:50]}")
                    continue

                if any(d in url.lower() for d in ["soundcloud.com", "snd.sc"]):
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)
                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities
                                    )
                                    continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (SoundCloud): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping SoundCloud...`", parse_mode='md')
                    result = await soundcloud_downloader.download_post(url)
                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil audio SoundCloud:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    raw_user_sc = post_data.get('username') or 'SoundCloud Artist'
                    title_line = post_data.get('caption', '').splitlines()[0] if post_data.get('caption') else 'SoundCloud Track'
                    raw_title_sc = title_line.replace('🎵', '').strip() or 'SoundCloud Track'
                    caption_final = f"🎵 <b>{html.escape(raw_title_sc)}</b>\n👤 <b>@{html.escape(raw_user_sc)}</b>\n\nDownloaded By @Plendes_bot"

                    sc_files = post_data.get("downloaded_files") or []
                    if not sc_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        audio_file = sc_files[0]
                        thumb_file = post_data.get("thumb") or post_data.get("user_pic")
                        if thumb_file and not os.path.exists(thumb_file):
                            thumb_file = None
                        duration_sec = int(post_data.get('duration') or 0)
                        uploaded_sc = await fast_telethon.fast_upload(
                            app,
                            audio_file,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )
                        sent_msg = await app.send_file(
                            event.chat_id,
                            file=uploaded_sc,
                            thumb=thumb_file,
                            caption=caption_final,
                            parse_mode='html',
                            attributes=[
                                DocumentAttributeAudio(
                                    duration=duration_sec,
                                    title=raw_title_sc,
                                    performer=raw_user_sc
                                )
                            ],
                        )
                        for tmp_p in (audio_file, thumb_file):
                            if tmp_p and os.path.exists(tmp_p):
                                try: os.remove(tmp_p)
                                except OSError: pass

                        if sent_msg:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [sent_msg.id]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)
                    except Exception as e:
                        logger.error(f"Gagal ngirim audio SoundCloud: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim audio SoundCloud: {str(e)[:50]}")
                    continue

                if any(d in url.lower() for d in ["spotify.com", "spotify.link", "spoti.fi"]):
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)
                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities
                                    )
                                    continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (Spotify): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping Spotify...`", parse_mode='md')
                    sp_kind, _sp_id, sp_resolved = await spotify_downloader.detect_url_type(url)
                    if sp_kind in ("playlist", "album"):
                        from music.handlers import send_spotify_collection_menu
                        pl_msg = await event.reply(f"⏳ `Membaca daftar lagu {sp_kind} Spotify...`", parse_mode='md')
                        await send_spotify_collection_menu(event, pl_msg, uid, sp_resolved, source_tag="Spotify")
                        continue
                    result = await spotify_downloader.download_post(sp_resolved)
                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil audio Spotify:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    raw_title_spot = post_data.get('title') or 'Spotify Track'
                    raw_artist_spot = post_data.get('artist') or 'Spotify Artist'
                    caption_final = f"🎵 <b>{html.escape(raw_title_spot)}</b>\n👤 <b>@{html.escape(raw_artist_spot)}</b>\n\nDownloaded By @Plendes_bot"

                    sp_files = post_data.get("downloaded_files") or []
                    if not sp_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        audio_file = sp_files[0]
                        thumb_file = post_data.get("thumb") or post_data.get("user_pic")
                        if thumb_file and not os.path.exists(thumb_file):
                            thumb_file = None
                        duration_sec = int(post_data.get('duration') or 0)
                        uploaded_sp = await fast_telethon.fast_upload(
                            app,
                            audio_file,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )
                        sent_msg = await app.send_file(
                            event.chat_id,
                            file=uploaded_sp,
                            thumb=thumb_file,
                            caption=caption_final,
                            parse_mode='html',
                            attributes=[
                                DocumentAttributeAudio(
                                    duration=duration_sec,
                                    title=raw_title_spot,
                                    performer=raw_artist_spot
                                )
                            ],
                        )
                        for tmp_p in (audio_file, thumb_file):
                            if tmp_p and os.path.exists(tmp_p):
                                try: os.remove(tmp_p)
                                except OSError: pass

                        if sent_msg:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [sent_msg.id]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)
                    except Exception as e:
                        logger.error(f"Gagal ngirim audio Spotify: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim audio Spotify: {str(e)[:50]}")
                    continue

                if any(d in url.lower() for d in ["pixiv.net", "pximg.net"]):
                    if url in cache_db:
                        try:
                            await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                            cached_data = cache_db[url]
                            stored_chat_id = cached_data["chat_id"]
                            stored_msg_ids = cached_data["msg_ids"]
                            if isinstance(stored_msg_ids, int):
                                stored_msg_ids = [stored_msg_ids]

                            cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)
                            if cached_msgs:
                                if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                    is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                    await app.send_file(
                                        event.chat_id,
                                        file=cached_msgs[0].media,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities,
                                        supports_streaming=is_mp4
                                    )
                                    continue
                                elif len(cached_msgs) > 1:
                                    media_list = [m.media for m in cached_msgs if m and m.media]
                                    if media_list:
                                        await app.send_file(
                                            event.chat_id,
                                            file=media_list,
                                            caption=cached_msgs[0].message,
                                            formatting_entities=cached_msgs[0].entities
                                        )
                                        continue
                        except Exception as cache_err:
                            logger.error(f"Cache miss/error (Pixiv): {cache_err}", exc_info=True)

                    await status_msg.edit(f"⏳ `[Link {idx}/{len(valid_urls)}] Scrapping Pixiv...`", parse_mode='md')
                    result = await pixiv_downloader.download_post(url)
                    if not result.get("success"):
                        keep_status_msg = True
                        await status_msg.edit(f"❌ **Gagal mengambil karya Pixiv:**\n`{result.get('error')}`", parse_mode='md')
                        continue

                    post_data = result["data"]
                    title_pix = html.escape(post_data.get('title') or 'Pixiv Illust')
                    author_pix = html.escape(post_data.get('username') or 'Pixiv Artist')
                    caption_final = f"✨ <b>{title_pix}</b>\n👤 <b>@{author_pix}</b>\n\n❤️ {post_data.get('like_count', 0)} Likes | ⭐ {post_data.get('reply_count', 0)} Bookmarks\nDownloaded By @Plendes_bot"

                    pix_files = post_data.get("downloaded_files") or []
                    if not pix_files:
                        await app.send_message(event.chat_id, caption_final, parse_mode='html')
                        continue

                    try:
                        upload_start = time.time()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=pix_files,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )

                        if sent_msgs_all:
                            cache_db = load_db(DB_CACHE_DOWNLOAD)
                            cache_db[url] = {
                                "chat_id": event.chat_id,
                                "msg_ids": [m.id for m in sent_msgs_all]
                            }
                            save_db(DB_CACHE_DOWNLOAD, cache_db)
                    except Exception as e:
                        logger.error(f"Gagal ngirim media Pixiv: {e}", exc_info=True)
                        await event.reply(f"❌ Error saat ngirim media Pixiv: {str(e)[:50]}")
                    continue

                if url in cache_db:
                    try:
                        await status_msg.edit(f"⚡ `[Link {idx}/{len(valid_urls)}] Caching...`", parse_mode='md')
                        cached_data = cache_db[url]
                        stored_chat_id = cached_data["chat_id"]
                        stored_msg_ids = cached_data["msg_ids"]

                        if isinstance(stored_msg_ids, int):
                            stored_msg_ids = [stored_msg_ids]


                        cached_msgs = await app.get_messages(stored_chat_id, ids=stored_msg_ids)

                        if cached_msgs:

                            if len(cached_msgs) == 1 and cached_msgs[0] and cached_msgs[0].media:
                                is_mp4 = url.lower().endswith('.mp4') or 'video' in str(type(cached_msgs[0].media)).lower()
                                await app.send_file(
                                    event.chat_id,
                                    file=cached_msgs[0].media,
                                    caption=cached_msgs[0].message,       
                                    formatting_entities=cached_msgs[0].entities,
                                    supports_streaming=is_mp4
                                )
                                continue 

                            elif len(cached_msgs) > 1:
                                media_list = [m.media for m in cached_msgs if m and m.media]
                                if media_list:
                                    await app.send_file(
                                        event.chat_id,
                                        file=media_list,
                                        caption=cached_msgs[0].message,
                                        formatting_entities=cached_msgs[0].entities
                                    )
                                    continue 
                    except Exception as cache_err:
                        logger.error(f"Cache miss/error (mungkin file asli dihapus): {cache_err}", exc_info=True)

                        pass

                from scrapers.youtube import _find_js_runtime
                js_rt_dl = _find_js_runtime()
                yt_args = [
                    "yt-dlp", 
                    "--no-playlist", "--newline", "--no-colors",
                    "-N", "8", "--http-chunk-size", "10M",
                    "-S", "res:1080,ext:mp4:m4a", 
                    "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best", 
                    "--merge-output-format", "mp4",
                    "--write-info-json",             
                    "--remote-components", "ejs:github",
                    *(["--js-runtimes", js_rt_dl] if js_rt_dl else []),
                    *get_yt_cookies_args(),
                    "-o", file_path, url
                ]

                process = await asyncio.create_subprocess_exec(*yt_args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
                last_edit_time = 0
                error_log = []

                while True:
                    line = await process.stdout.readline()
                    if not line: break
                    text_line = line.decode('utf-8', errors='ignore').strip()

                    if text_line: error_log.append(text_line)
                    if len(error_log) > 5: error_log.pop(0) 

                    percent_match = re.search(r'([\d\.]+)%', text_line)
                    if percent_match:
                        percent_str = percent_match.group(1)
                        now = time.time()
                        if now - last_edit_time > 2.0: 
                            spd_m = re.search(r'at\s+([\d\.]+\w+/s)', text_line)
                            eta_m = re.search(r'ETA\s+([\d:]+)', text_line)
                            spd = spd_m.group(1) if spd_m else "-- MB/s"
                            eta = eta_m.group(1) if eta_m else "--:--"
                            text_progress = format_progress_status(
                                action=f"📥 Downloading Video [{idx}/{len(valid_urls)}]...",
                                speed=spd,
                                eta=eta,
                                percent=float(percent_str)
                            )
                            try:
                                await status_msg.edit(text_progress)
                                last_edit_time = now
                            except: pass

                await process.wait()

                downloaded_files = glob.glob(f"{download_folder}/{event.id}_vid{idx}.*")
                actual_file = next((f for f in downloaded_files if not f.endswith((".part", ".ytdl", ".json"))), None)

                judul_postingan = "Media berhasil diunduh!"
                nama_creator = "Unknown"
                info_json_file = file_path.replace(".mp4", ".info.json")

                if not os.path.exists(info_json_file):
                    json_files = glob.glob(f"{download_folder}/**/*.json", recursive=True)
                    if json_files:
                        info_json_file = json_files[0]

                if os.path.exists(info_json_file):
                    try:
                        with open(info_json_file, 'r', encoding='utf-8') as f:
                            meta = json.load(f)

                            if isinstance(meta, list) and len(meta) > 1:
                                meta = meta[1]

                            nama_creator = meta.get('uploader') or meta.get('creator') or meta.get('channel') or meta.get('author') or meta.get('user') or meta.get('username') or "Unknown"

                            if isinstance(nama_creator, dict):
                                nama_creator = nama_creator.get('username') or nama_creator.get('name') or "Unknown"

                            is_social_media = any(domain in url.lower() for domain in ["instagram.com", "tiktok.com", "x.com", "twitter.com", "threads.net", "facebook.com", "fb.watch", "pin.it", "pinterest.com", "bsky.app", "capcut.com", "capcutshare.com", "soundcloud.com", "snd.sc", "spotify.com", "spotify.link", "spoti.fi", "pixiv.net", "pximg.net"])

                            judul = None
                            if is_social_media:
                                judul = meta.get('description') or meta.get('title') or meta.get('content') or meta.get('text')
                            else:
                                judul = meta.get('title') or meta.get('description') or meta.get('content') or meta.get('text')

                            if judul:
                                judul = str(judul).strip()
                                judul_postingan = judul[:800] + "..." if len(judul) > 800 else judul
                    except Exception as e:
                        logger.error(f"Gagal baca JSON judul: {e}", exc_info=True)

                safe_judul = html.escape(judul_postingan)
                safe_creator = html.escape(nama_creator)
                caption_final = f"✨ @{safe_creator}\n\n<blockquote expandable>{safe_judul}</blockquote>\n\nDownloaded By @Plendes_bot"

                semua_file_raw = glob.glob(f"{download_folder}/**/*.*", recursive=True)
                for f in semua_file_raw:
                    if f.lower().endswith('.webp'):
                        try:

                            im = Image.open(f).convert("RGB")
                            new_name = f.rsplit('.', 1)[0] + '.jpg'
                            im.save(new_name, "jpeg")
                            os.remove(f) 
                        except Exception as e:
                            logger.error(f"Gagal convert webp: {e}", exc_info=True)

                semua_file = glob.glob(f"{download_folder}/**/*.*", recursive=True)
                list_video = [f for f in semua_file if f.lower().endswith(('.mp4', '.mkv', '.mov', '.webm')) and os.path.getsize(f) > 1024]

                list_foto = [f for f in semua_file if f.lower().endswith(('.jpg', '.jpeg', '.png')) and os.path.getsize(f) > 1024]

                for f in semua_file:
                    if f not in list_video and f not in list_foto:
                        try: os.remove(f)
                        except: pass

                try:
                    upload_start = time.time()
                    sent_msgs_all = []

                    if list_video:
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=list_video,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )
                    elif list_foto:
                        list_foto.sort()
                        sent_msgs_all = await fast_telethon.fast_send_media_group(
                            app,
                            event.chat_id,
                            files=list_foto,
                            caption=caption_final,
                            parse_mode='html',
                            supports_streaming=True,
                            progress_callback=lambda c, t: progress_upload(c, t, status_msg, upload_start)
                        )
                    else:
                        await event.reply("❌Gagal mendownload media. Link mungkin rusak atau file gagal ditarik.")

                    if sent_msgs_all:
                        cache_db = load_db(DB_CACHE_DOWNLOAD)

                        msg_ids = [m.id for m in sent_msgs_all]

                        cache_db[url] = {
                            "chat_id": event.chat_id,
                            "msg_ids": msg_ids
                        }
                        save_db(DB_CACHE_DOWNLOAD, cache_db)

                except Exception as e:
                    logger.error(f"Error ngirim: {e}", exc_info=True)
                    await event.reply(f"❌ Error saat ngirim media: {str(e)[:50]}")
            if not keep_status_msg:
                try: await status_msg.delete()
                except: pass

        except Exception as e:
            logger.error(f"Error downloader: {e}", exc_info=True)
            await event.reply(f"❌ Terjadi kesalahan sistem: {str(e)[:50]}")

        finally:
            user_downloading.pop(uid, None)
            if os.path.exists(download_folder):
                shutil.rmtree(download_folder, ignore_errors=True)
