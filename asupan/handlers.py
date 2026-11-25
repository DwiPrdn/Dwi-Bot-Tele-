"""Asupan media fetcher (/asupan, /asupopt) with pagination."""
import os
import re
import html
import time
import random
import shutil
import asyncio
import urllib.parse
import aiohttp
from typing import List, Optional
from telethon import events, Button

from core.config import (
    DBBOT,
    DB_ASUPAN,
    ASUPAN_SESSIONS,
    cmd_pat,
    logger,
)
from core.db import load_db, save_db
from scrapers.aria2_dl import aria2_download_smart

NEKOS_BEST_CATS = {
    "waifu", "neko", "kitsune", "husbando", "hug", "kiss", "pat", "wink",
    "blush", "smile", "happy", "dance", "wave", "cuddle", "poke", "slap",
    "smug", "cry", "laugh", "baka", "bored", "facepalm", "highfive", "nod",
    "nom", "pout", "shrug", "sleep", "stare", "think", "thumbsup", "tickle", "yeet"
}


async def _fetch_asupan_candidates(tag: str, count: int = 5) -> List[dict]:
    """Fetch clean asupan items from reliable public APIs (nekos.best for waifu/anime, meme-api.com for memes/subreddits)."""
    t = tag.strip().lower()
    items: List[dict] = []
    timeout = aiohttp.ClientTimeout(total=12)
    headers = {"User-Agent": "PlendesBot/2.0"}

    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        # 1. Anime / Waifu categories via nekos.best (HD Pixiv art & anime GIFs)
        cat = "waifu" if t in ("anime", "waifu", "wibu") else t
        if cat in NEKOS_BEST_CATS:
            try:
                async with session.get(f"https://nekos.best/api/v2/{cat}?amount={min(10, max(1, count))}") as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        for r in data.get("results", []):
                            media_url = r.get("url")
                            if not media_url:
                                continue
                            author = r.get("artist_name") or r.get("anime_name") or "nekos.best"
                            src = r.get("source_url") or r.get("artist_href") or ""
                            caption = f"Source: {src}" if src else f"Anime: {author}"
                            items.append({
                                "media_url": media_url,
                                "author": author,
                                "caption": caption,
                                "source_label": "nekos.best",
                                "meta_line": f"🎨 <b>Artist/Anime:</b> {html.escape(author)}",
                                "is_gif": media_url.lower().endswith(".gif"),
                            })
            except Exception as e:
                logger.warning(f"[Asupan] nekos.best error: {e}")
            if items:
                return items

        # 2. Memes & custom subreddits via meme-api.com
        sub_map = {
            "meme": random.choice(["memes", "wholesomememes", "dankmemes"]),
            "memes": "memes",
            "funny": "memes",
            "lucu": "indonesia",
            "animeme": "animemes",
            "animemes": "animemes",
        }
        if t.startswith("r/"):
            sub = t[2:].strip("/")
        else:
            sub = sub_map.get(t, re.sub(r"[^a-z0-9_]", "", t) or "memes")

        for try_sub in ([sub] if sub == "memes" else [sub, "memes"]):
            try:
                async with session.get(f"https://meme-api.com/gimme/{try_sub}/{min(10, max(1, count))}") as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        memes = data.get("memes") or ([data] if data.get("url") else [])
                        for m in memes:
                            media_url = m.get("url")
                            if not media_url or m.get("nsfw"):
                                continue
                            author = m.get("author") or "reddit_user"
                            title = m.get("title") or "Reddit Meme"
                            ups = m.get("ups", 0)
                            sub_name = m.get("subreddit") or try_sub
                            items.append({
                                "media_url": media_url,
                                "author": author,
                                "caption": title,
                                "source_label": f"r/{sub_name}",
                                "meta_line": f"👤 <b>u/{html.escape(author)}</b> • 👍 {ups:,}",
                                "is_gif": media_url.lower().endswith(".gif"),
                            })
                        if items:
                            break
            except Exception as e:
                logger.warning(f"[Asupan] meme-api error ({try_sub}): {e}")

    return items


async def _download_asupan_item(cand: dict, download_folder: str) -> Optional[dict]:
    """Download media file for an asupan candidate into download_folder."""
    url = cand.get("media_url")
    if not url:
        return None
    ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4"):
        ext = ".jpg"
    fname = os.path.join(download_folder, f"asupan_{int(time.time()*1000)}_{random.randint(100,999)}{ext}")
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15), headers={"User-Agent": "PlendesBot/2.0"}) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return None
                raw = await resp.read()
                if len(raw) < 1024:
                    return None
                with open(fname, "wb") as f:
                    f.write(raw)
        item = dict(cand)
        item["file"] = fname
        return item
    except Exception as e:
        logger.warning(f"[Asupan] Download item error ({url}): {e}")
        return None

async def fetch_asupan_batch(uid: int, tag: str, session: dict, count: int = 4) -> int:
    """Pre-download next batch of asupan items in background."""
    if session.get("is_fetching"):
        return 0
    session["is_fetching"] = True
    try:
        download_folder = session.get("download_folder")
        if not download_folder:
            download_folder = f"{DBBOT}downloads/asupan_{uid}_{int(time.time())}"
            session["download_folder"] = download_folder
        os.makedirs(download_folder, exist_ok=True)

        seen = session.setdefault("seen_urls", set())
        pool = [c for c in session.get("candidate_posts", []) if c["media_url"] not in seen]
        if len(pool) < count:
            fresh = await _fetch_asupan_candidates(tag, count=count + 3)
            pool.extend([c for c in fresh if c["media_url"] not in seen])
            session["candidate_posts"] = pool

        added = 0
        for cand in pool[:count + 2]:
            if cand["media_url"] in seen:
                continue
            seen.add(cand["media_url"])
            item = await _download_asupan_item(cand, download_folder)
            if item:
                session["queue"].append(item)
                added += 1
                if added >= count:
                    break
        return added
    finally:
        session["is_fetching"] = False

def register_asupan(app):
    @app.on(events.NewMessage(pattern=cmd_pat("asupopt")))
    async def cmd_asupopt(event):
        uid = event.sender_id
        db = load_db(DB_ASUPAN)
        current = db.get(str(uid), "waifu") 

        text = (
            "🎭 **PENGATURAN ASUPAN LU**\n\n"
            f"📌 **Current Asupan Sekarang:** `{current.upper()}`\n\n"
            "Silakan pilih jenis asupan random yang mau lu tampilin pas ngetik `/asupan` polosan:"
        )

        buttons = [
            [
                Button.inline("✨ Waifu", data=b"set_asupan_waifu"),
                Button.inline("🤣 Meme", data=b"set_asupan_meme")
            ]
        ]
        await event.reply(text, buttons=buttons, parse_mode='md')
    @app.on(events.CallbackQuery(pattern=b"^set_asupan_(.*)"))
    async def cb_set_asupan(event):
        uid = event.sender_id
        pilihan = event.pattern_match.group(1).decode()

        db = load_db(DB_ASUPAN)
        db[str(uid)] = pilihan
        save_db(DB_ASUPAN, db)

        await event.answer(f"✅ Asupan default lu berhasil diganti ke: {pilihan.upper()}!", alert=True)

        text = (
            "🎭 **PENGATURAN ASUPAN LU**\n\n"
            f"📌 **Current Asupan Sekarang:** `{pilihan.upper()}`\n\n"
            "Silakan pilih jenis asupan random yang mau lu tampilin pas ngetik `/asupan` polosan:"
        )
        buttons = [
            [
                Button.inline("✨ Waifu", data=b"set_asupan_waifu"),
                Button.inline("🤣 Meme", data=b"set_asupan_meme")
            ]
        ]
        try:
            await event.edit(text, buttons=buttons, parse_mode='md')
        except: pass
    @app.on(events.NewMessage(pattern=cmd_pat("asupan", r"(?:\s+([\s\S]*))?")))
    async def cmd_asupan(event):
        uid = event.sender_id
        query = event.pattern_match.group(1)
        query = query.strip() if query else ""

        db = load_db(DB_ASUPAN)
        tag = query.lower() if query else db.get(str(uid), "waifu")

        if uid in ASUPAN_SESSIONS:
            old_session = ASUPAN_SESSIONS[uid]
            old_folder = old_session.get("download_folder")
            if old_folder and os.path.exists(old_folder):
                shutil.rmtree(old_folder, ignore_errors=True)

        download_folder = f"{DBBOT}downloads/asupan_{uid}_{int(time.time())}"
        os.makedirs(download_folder, exist_ok=True)

        session = {
            "tag": tag,
            "queue": [],
            "seen_urls": set(),
            "candidate_posts": [],
            "current_idx": 0,
            "last_next_time": time.time(),
            "is_fetching": False,
            "download_folder": download_folder,
            "next_count": 0,
            "last_msg_id": None
        }
        ASUPAN_SESSIONS[uid] = session

        status_msg = await event.reply(f"⏳ `Nyari asupan ({tag})...`", parse_mode='md')

        try:
            candidates = await _fetch_asupan_candidates(tag, count=6)
            if not candidates:
                await status_msg.edit(f"❌ Tidak ditemukan asupan untuk tag `{tag}`. Coba `waifu`, `neko`, `meme`, atau `animemes` ya!", parse_mode='md')
                return

            first_item = None
            for cand in candidates:
                if cand["media_url"] in session["seen_urls"]:
                    continue
                session["seen_urls"].add(cand["media_url"])
                dl = await _download_asupan_item(cand, download_folder)
                if dl:
                    first_item = dl
                    session["queue"].append(first_item)
                    break

            if not first_item:
                await status_msg.edit(f"❌ Gagal memuat media untuk tag `{tag}`. Coba lagi sebentar ya!", parse_mode='md')
                return

            # Pre-queue remaining candidates in background
            rem = [c for c in candidates if c["media_url"] not in session["seen_urls"]]
            session["candidate_posts"] = rem

            total_display = max(5, len(candidates))
            caption_text = (
                f"✨ <b>Asupan {html.escape(tag.capitalize())}</b> [1/{total_display}]\n\n"
                f"{first_item['meta_line']}\n"
                f"<blockquote expandable>{html.escape(first_item['caption'][:400])}</blockquote>\n\n"
                f"📡 Source: {html.escape(first_item['source_label'])} • @Plendes_bot"
            )
            buttons = [
                [Button.inline("⏭️ Next", data=f"asupan_next_{uid}".encode('utf-8'))]
            ]

            sent_msg = await app.send_file(
                event.chat_id,
                file=first_item["file"],
                caption=caption_text,
                parse_mode='html',
                buttons=buttons,
                supports_streaming=True,
                force_document=False
            )
            session["last_msg_id"] = sent_msg.id
            await status_msg.delete()
            try:
                if os.path.exists(first_item["file"]):
                    os.remove(first_item["file"])
            except Exception:
                pass

            asyncio.create_task(fetch_asupan_batch(uid, tag, session, count=4))

        except Exception as e:
            logger.error(f"Error asupan: {e}", exc_info=True)
            await status_msg.edit(f"❌ Error nyari asupan: {str(e)[:80]}")
    @app.on(events.CallbackQuery(pattern=rb"^asupan_next_(\d+)"))
    async def cb_asupan_next(event):
        owner_uid = int(event.pattern_match.group(1).decode())
        if event.sender_id != owner_uid:
            return await event.answer("⚠️ Tombol ini khusus buat yang manggil /asupan!", alert=True)

        session = ASUPAN_SESSIONS.get(owner_uid)
        if not session:
            return await event.answer("⚠️ Sesi asupan sudah berakhir. Ketik /asupan lagi ya!", alert=True)

        now = time.time()
        elapsed = now - session.get("last_next_time", 0)
        if elapsed < 3.0:
            remaining = int(3.0 - elapsed) + 1
            return await event.answer(f"⏳ Sabar Ngab, cooldown {remaining} detik lagi...", alert=True)

        session["last_next_time"] = now
        session["next_count"] = session.get("next_count", 0) + 1

        if len(session["queue"]) - session["current_idx"] <= 2 and not session.get("is_fetching"):
            asyncio.create_task(fetch_asupan_batch(owner_uid, session["tag"], session, count=4))

        next_idx = session["current_idx"] + 1
        if next_idx >= len(session["queue"]):
            if session.get("is_fetching"):
                await event.answer("⏳ Menyiapkan asupan berikutnya...", alert=False)
                for _ in range(12):
                    await asyncio.sleep(0.5)
                    if next_idx < len(session["queue"]):
                        break
            if next_idx >= len(session["queue"]):
                await fetch_asupan_batch(owner_uid, session["tag"], session, count=3)
            if next_idx >= len(session["queue"]):
                return await event.answer("⚠️ Antrean asupan habis! Ketik /asupan lagi ya.", alert=True)

        session["current_idx"] = next_idx
        item = session["queue"][next_idx]
        total_display = max(5, len(session["queue"]))

        caption_text = (
            f"✨ <b>Asupan {html.escape(session['tag'].capitalize())}</b> [{next_idx + 1}/{total_display}]\n\n"
            f"{item['meta_line']}\n"
            f"<blockquote expandable>{html.escape(item['caption'][:400])}</blockquote>\n\n"
            f"📡 Source: {html.escape(item['source_label'])} • @Plendes_bot"
        )
        buttons = [
            [Button.inline("⏭️ Next", data=f"asupan_next_{owner_uid}".encode('utf-8'))]
        ]

        sent_msg = await app.send_file(
            event.chat_id,
            file=item["file"],
            caption=caption_text,
            parse_mode='html',
            buttons=buttons,
            supports_streaming=True,
            force_document=False
        )

        try:
            await event.delete()
        except Exception:
            try:
                if session.get("last_msg_id") and session["last_msg_id"] != sent_msg.id:
                    await app.delete_messages(event.chat_id, [session["last_msg_id"]])
            except Exception:
                pass

        session["last_msg_id"] = sent_msg.id
        try:
            if item.get("file") and os.path.exists(item["file"]):
                os.remove(item["file"])
        except Exception:
            pass
