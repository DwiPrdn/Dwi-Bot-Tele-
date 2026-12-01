"""Music downloader, search & Shazam identification (/msc)."""
import os
import re
import json
import html
import time
import shutil
import asyncio
import zipfile
import aiohttp
from typing import Dict, Any
from telethon import events, Button
from telethon.tl.types import DocumentAttributeAudio

from core import bootstrap
from core.config import (
    app,
    DBBOT,
    user_downloading,
    user_searches,
    user_msc_queries,
    cmd_pat,
    logger,
)
from core.db import get_yt_cookies_args
from core.formatting import format_progress_status, progress_upload, humanize_bytes
from uploader import fast_telethon
from scrapers.youtube import YouTubeScraper, prepare_audio_cover
from scrapers.aria2_dl import aria2_download, fast_http_download
from scrapers.soundcloud import SoundCloudScraper
from scrapers.spotify import SpotifyScraper

HAS_SHAZAM = bootstrap.HAS_SHAZAM
Shazam = bootstrap.Shazam

# Active interactive Spotify playlist / album sessions: {sid: {...}}
SPOTIFY_PLAYLIST_SESSIONS: Dict[str, Dict[str, Any]] = {}
_SP_PAGE_SIZE = 10
_SP_MAX_BATCH_ALL = 1000
_SP_MAX_ZIP_BYTES = 1850 * 1024 * 1024  # 1.85 GB per ZIP part (strictly under Telegram's 2 GB limit)


def _cleanup_old_sp_sessions(max_age: int = 1800):
    now = time.time()
    stale = [k for k, v in SPOTIFY_PLAYLIST_SESSIONS.items() if now - v.get("created_at", 0) > max_age and not v.get("running")]
    for k in stale:
        SPOTIFY_PLAYLIST_SESSIONS.pop(k, None)


def _fmt_dur_mmss(sec: float) -> str:
    s = max(0, int(round(sec or 0)))
    m, r = divmod(s, 60)
    return f"{m}:{r:02d}"


def _parse_track_selection(raw_text: str, total: int) -> list:
    """
    Parse user track selection strings into sorted unique 0-based indices.
    Supports: '1-5', '1,2,7', '1 2 7', '1-3, 7, 10-12', '1 and 2 and 7', '1 dan 3'.
    Returns empty list if text does not look like a valid selection.
    """
    if not raw_text:
        return []
    cleaned = raw_text.strip().lower()
    # Normalize natural connectors ('and', 'dan', '&', '+') to commas
    cleaned = re.sub(r'\b(?:and|dan)\b|[&+;]', ',', cleaned)
    # Must contain only digits, ranges (- / ~ / to / sampai), commas, and spaces
    cleaned = re.sub(r'\b(?:to|sampai|sd)\b|~', '-', cleaned)
    if not re.fullmatch(r'[\d,\-\s]+', cleaned):
        return []
    indices = set()
    for token in re.split(r'[\s,]+', cleaned):
        token = token.strip()
        if not token:
            continue
        if '-' in token:
            parts = token.split('-')
            if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
                continue
            a, b = int(parts[0]), int(parts[1])
            if a > b:
                a, b = b, a
            for n in range(max(1, a), min(total, b) + 1):
                indices.add(n - 1)
        elif token.isdigit():
            n = int(token)
            if 1 <= n <= total:
                indices.add(n - 1)
    return sorted(indices)[:_SP_MAX_BATCH_ALL]


def _build_sp_collection_view(sid: str, sess: Dict[str, Any], page: int):
    tracks = sess["tracks"]
    total = len(tracks)
    total_pages = max(1, (total + _SP_PAGE_SIZE - 1) // _SP_PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    sess["page"] = page
    start_i = page * _SP_PAGE_SIZE
    end_i = min(total, start_i + _SP_PAGE_SIZE)
    selected = sess.setdefault("selected", set())

    kind_label = "Playlist Spotify" if sess["kind"] == "playlist" else "Album Spotify"
    lines = [
        f"🟢 <b>{kind_label}: {html.escape(sess['name'])}</b>",
        f"👤 {html.escape(sess['owner'])}  |  🎵 <b>{total}</b> lagu (Hal {page + 1}/{total_pages})",
        "━━━━━━━━━━━━━━━━━━━━",
    ]
    for i in range(start_i, end_i):
        tr = tracks[i]
        mark = "✅ " if i in selected else ""
        dur_s = f" <code>({_fmt_dur_mmss(tr['duration'])})</code>" if tr.get("duration") else ""
        lines.append(f"{mark}<b>{i + 1}.</b> {html.escape(tr['title'][:46])} — <i>{html.escape(tr['artist'][:28])}</i>{dur_s}")

    if selected:
        sel_sorted = sorted(selected)
        sel_preview = ", ".join(f"#{x + 1}" for x in sel_sorted[:12])
        if len(sel_sorted) > 12:
            sel_preview += f" (+{len(sel_sorted) - 12})"
        lines.append(f"\n☑️ <b>Terpilih ({len(sel_sorted)}):</b> <code>{sel_preview}</code>")
    lines.append("\n<i>💡 Tap nomor untuk pilih (bisa multi-pilih), atau reply pesan ini dengan rentang:</i> <code>1-5</code> · <code>1,2,7</code> · <code>1-3, 8</code>")

    buttons = []
    # Toggle number buttons in rows of 5
    page_indices = list(range(start_i, end_i))
    for r_off in range(0, len(page_indices), 5):
        row = [
            Button.inline(
                f"✅ {idx + 1}" if idx in selected else str(idx + 1),
                data=f"sppl_tog_{sid}_{idx}".encode(),
            )
            for idx in page_indices[r_off:r_off + 5]
        ]
        buttons.append(row)

    # Dynamic Download Selected / Clear row when user has picked >= 1 tracks
    if selected:
        cnt = len(selected)
        if cnt == 1:
            only_num = next(iter(selected)) + 1
            go_lbl = f"📥 Download #{only_num} (MP3 320k)"
        else:
            go_lbl = f"📦 ZIP Terpilih ({cnt} lagu)"
        buttons.append([
            Button.inline(go_lbl, data=f"sppl_go_{sid}".encode()),
            Button.inline("🧹 Reset", data=f"sppl_clr_{sid}".encode()),
        ])

    # Pagination row
    nav_row = []
    if page > 0:
        nav_row.append(Button.inline("⬅️ Prev", data=f"sppl_pg_{sid}_{page - 1}".encode()))
    if page + 1 < total_pages:
        nav_row.append(Button.inline("Next ➡️", data=f"sppl_pg_{sid}_{page + 1}".encode()))
    if nav_row:
        buttons.append(nav_row)

    # Batch download row (ZIP output for multi-track downloads)
    page_cnt = end_i - start_i
    batch_row = []
    if total_pages > 1:
        batch_row.append(Button.inline(f"📦 ZIP Halaman ({page_cnt})", data=f"sppl_page_{sid}_{page}".encode()))
    all_cnt = min(total, _SP_MAX_BATCH_ALL)
    all_lbl = f"📦 ZIP Semua ({all_cnt})" if total <= _SP_MAX_BATCH_ALL else f"📦 ZIP Top {all_cnt}/{total}"
    batch_row.append(Button.inline(all_lbl, data=f"sppl_all_{sid}".encode()))
    buttons.append(batch_row)

    buttons.append([Button.inline("❌ Tutup", data=f"sppl_close_{sid}".encode())])
    return "\n".join(lines), buttons


async def send_spotify_collection_menu(event, msg, uid: int, url: str, source_tag: str = "/msc (Spotify)"):
    """Scrape a Spotify playlist/album and present an interactive paginated download picker."""
    _cleanup_old_sp_sessions()
    dl_dir = f"{DBBOT}downloads/msc_sp_meta_{uid}_{int(time.time() * 1000)}"
    scraper = SpotifyScraper(download_dir=dl_dir, cookie_file=f"{DBBOT}cookies/cookies.txt")
    try:
        info = await scraper.get_collection_info(url)
    finally:
        shutil.rmtree(dl_dir, ignore_errors=True)

    if not info.get("success"):
        return await msg.edit(f"❌ **Gagal membaca Spotify:**\n`{info.get('error', 'Error tidak diketahui')}`", parse_mode='md')

    data = info["data"]
    sid = f"{uid}_{int(time.time() * 1000) % 1000000}"
    sess = {
        "uid": uid,
        "chat_id": msg.chat_id,
        "msg_id": msg.id,
        "kind": data["kind"],
        "name": data["name"],
        "owner": data["owner"],
        "cover_url": data.get("cover_url") or "",
        "tracks": data["tracks"],
        "source_tag": source_tag,
        "page": 0,
        "selected": set(),
        "created_at": time.time(),
        "running": False,
        "cancelled": False,
    }
    SPOTIFY_PLAYLIST_SESSIONS[sid] = sess
    text, buttons = _build_sp_collection_view(sid, sess, 0)
    await msg.edit(text, buttons=buttons, parse_mode='html')
    return True


async def _download_single_collection_track(msg, sess: Dict[str, Any], tr_idx: int):
    """Download and send a single track from a Spotify playlist/album as a playable 320k MP3."""
    tr = sess["tracks"][tr_idx]
    sess["running"] = True
    tr_dir = f"{DBBOT}downloads/msc_sp_one_{sess['uid']}_{int(time.time() * 1000)}"
    os.makedirs(tr_dir, exist_ok=True)
    status_tr = await app.send_message(
        msg.chat_id,
        f"⏳ <code>Mengunduh #{tr_idx + 1}: {html.escape(tr['title'][:50])} (320k MP3)...</code>",
        parse_mode='html',
    )
    try:
        scraper = SpotifyScraper(download_dir=tr_dir, cookie_file=f"{DBBOT}cookies/cookies.txt")
        res = await scraper.download_collection_track(
            tr, dest_dir=tr_dir, fallback_cover=sess.get("cover_url") or "", index=tr_idx
        )
        if res.get("success") and res.get("data", {}).get("downloaded_files"):
            await _send_downloaded_spotify_track(msg.chat_id, res["data"], source_tag=sess.get("source_tag", "/msc (Spotify)"))
            await status_tr.delete()
        else:
            await status_tr.edit(f"❌ Gagal mengunduh `{tr['title']}`: `{res.get('error', '')[:80]}`", parse_mode='md')
    except Exception as e:
        logger.error(f"[Spotify Playlist Single] Error: {e}", exc_info=True)
        await status_tr.edit(f"❌ Error mengunduh lagu: `{str(e)[:80]}`", parse_mode='md')
    finally:
        sess["running"] = False
        shutil.rmtree(tr_dir, ignore_errors=True)


async def _send_downloaded_spotify_track(chat_id: int, track_data: Dict[str, Any], source_tag: str = "/msc (Spotify)"):
    audio_file = track_data["downloaded_files"][0]
    title_spot = track_data.get("title") or "Spotify Track"
    artist_spot = track_data.get("artist") or "Spotify Artist"
    duration_sec = int(track_data.get("duration") or 0)
    thumb_file = track_data.get("thumb")
    if thumb_file and not os.path.exists(thumb_file):
        thumb_file = None

    caption_final = f"🎵 <b>{html.escape(title_spot)}</b>\n👤 <b>@{html.escape(artist_spot)}</b>\n\nDownloaded via {source_tag} @Plendes_bot"
    uploaded = await fast_telethon.fast_upload(app, audio_file)
    await app.send_file(
        chat_id,
        file=uploaded,
        thumb=thumb_file,
        caption=caption_final,
        parse_mode='html',
        attributes=[
            DocumentAttributeAudio(
                duration=duration_sec,
                title=title_spot,
                performer=artist_spot,
            )
        ],
    )


async def _run_spotify_batch_download(msg, sid: str, sess: Dict[str, Any], indices: list):
    sess["running"] = True
    sess["cancelled"] = False
    chat_id = msg.chat_id
    uid = sess["uid"]
    total = len(indices)
    t_start = time.monotonic()
    batch_dir = f"{DBBOT}downloads/msc_sp_batch_{uid}_{int(time.time() * 1000)}"
    os.makedirs(batch_dir, exist_ok=True)
    scraper = SpotifyScraper(download_dir=batch_dir, cookie_file=f"{DBBOT}cookies/cookies.txt")

    cancel_btn = [[Button.inline("🛑 Stop & ZIP Sekarang", data=f"sppl_stop_{sid}".encode())]]
    kind_lbl = "Playlist" if sess["kind"] == "playlist" else "Album"

    # Pre-download playlist/album cover ONCE (reused for ZIP thumbnail + shared cover on Albums!)
    zip_full_cover, zip_thumb = None, None
    raw_pl_cover = os.path.join(batch_dir, "pl_cover.img")
    if sess.get("cover_url"):
        try:
            cov_ok = await fast_http_download(sess["cover_url"], raw_pl_cover, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
            if cov_ok and os.path.exists(raw_pl_cover):
                zip_full_cover, zip_thumb = await asyncio.to_thread(prepare_audio_cover, raw_pl_cover, batch_dir, "zip_cov")
        except Exception:
            pass
        finally:
            if os.path.exists(raw_pl_cover):
                try: os.remove(raw_pl_cover)
                except OSError: pass

    # Albums share the exact same cover art for every track -> zero redundant cover downloads!
    shared_track_cover = zip_full_cover if (sess["kind"] == "album" and zip_full_cover) else None

    try:
        # High-throughput continuous worker pool:
        # - Up to 10 concurrent I/O workers (Innertube + persistent V8-cached Deno JCP + oEmbed + aria2c)
        # - CPU-matched FFmpeg encode semaphore (2 slots on 2 vCPUs -> 100% encode saturation, zero thrash!)
        num_workers = min(10, total)
        encode_sem = asyncio.Semaphore(max(2, os.cpu_count() or 2))
        work_q: asyncio.Queue = asyncio.Queue()
        for pos, tr_idx in enumerate(indices):
            work_q.put_nowait((pos, tr_idx))

        results_map: Dict[int, tuple] = {}  # pos -> (tr_num, mp3_path)
        done_cnt = 0
        ok_cnt = 0
        fail_cnt = 0
        last_title = sess["tracks"][indices[0]]["title"]
        last_ui_edit = [0.0]
        ui_lock = asyncio.Lock()

        async def _update_ui(force: bool = False):
            now = time.monotonic()
            if not force and (now - last_ui_edit[0] < 1.8):
                return
            if ui_lock.locked() and not force:
                return
            async with ui_lock:
                last_ui_edit[0] = time.monotonic()
                elapsed = max(0.1, time.monotonic() - t_start)
                pct = (done_cnt / max(total, 1)) * 100.0
                bar_filled = int(round(pct / 10.0))
                bar = "█" * bar_filled + "░" * (10 - bar_filled)
                try:
                    await msg.edit(
                        f"📥 <b>Downloading {kind_lbl} (320k MP3 ZIP):</b> {html.escape(sess['name'])}\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"<code>[{bar}] {done_cnt}/{total} ({pct:.0f}%)</code>  ·  ⏱ <code>{elapsed:.0f}s</code>\n"
                        f"🎵 Terakhir: <code>{html.escape(last_title[:42])}</code>\n"
                        f"✅ Sukses: <b>{ok_cnt}</b> | ❌ Gagal: <b>{fail_cnt}</b>",
                        buttons=cancel_btn,
                        parse_mode='html',
                    )
                except Exception:
                    pass

        await _update_ui(force=True)

        connector = aiohttp.TCPConnector(limit=32, limit_per_host=16, ttl_dns_cache=300)
        async with aiohttp.ClientSession(connector=connector) as shared_http:
            async def _worker():
                nonlocal done_cnt, ok_cnt, fail_cnt, last_title
                while not sess.get("cancelled"):
                    try:
                        pos, tr_idx = work_q.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    tr_meta = sess["tracks"][tr_idx]
                    sub_dir = os.path.join(batch_dir, f"t_{pos}")
                    try:
                        res = await scraper.download_collection_track(
                            tr_meta,
                            dest_dir=sub_dir,
                            fallback_cover=sess.get("cover_url") or "",
                            index=tr_idx,
                            prepped_cover_path=shared_track_cover,
                            need_thumb=False,
                            encode_sem=encode_sem,
                            http_session=shared_http,
                        )
                        if isinstance(res, dict) and res.get("success") and res.get("data", {}).get("downloaded_files"):
                            mp3_path = res["data"]["downloaded_files"][0]
                            if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 4096:
                                results_map[pos] = (tr_idx + 1, mp3_path)
                                ok_cnt += 1
                                last_title = tr_meta["title"]
                            else:
                                fail_cnt += 1
                        else:
                            fail_cnt += 1
                    except Exception as we:
                        logger.warning(f"[Spotify Batch Worker] Track #{tr_idx + 1} error: {we}")
                        fail_cnt += 1
                    finally:
                        done_cnt += 1
                        asyncio.ensure_future(_update_ui())

            workers = [asyncio.create_task(_worker()) for _ in range(num_workers)]
            await asyncio.gather(*workers, return_exceptions=True)

        # Assemble ordered list of files for ZIP
        ok_files = []
        used_names = set()
        for pos in sorted(results_map.keys()):
            tr_num, mp3_path = results_map[pos]
            base_fn = os.path.basename(mp3_path)
            arcname = f"{tr_num:02d} - {base_fn}"
            if arcname.lower() in used_names:
                stem, ext = os.path.splitext(arcname)
                arcname = f"{stem}_{pos}{ext}"
            used_names.add(arcname.lower())
            ok_files.append((arcname, mp3_path))

        if not ok_files:
            return await msg.edit(
                f"❌ <b>Gagal mengunduh lagu dari {kind_lbl}:</b> {html.escape(sess['name'])}\n"
                f"Tidak ada file audio yang berhasil diunduh.",
                buttons=None,
                parse_mode='html',
            )

        # Build ZIP archive(s) — auto-split into <=1.85GB parts so even 1,000-track playlists
        # stay cleanly under Telegram's 2 GB single-file cap!
        safe_pl = re.sub(r'[\\/*?:"<>|]', '', sess["name"]).strip()[:60] or f"Spotify_{kind_lbl}"
        parts = []
        cur_part = []
        cur_bytes = 0
        for arcname, fpath in ok_files:
            fsize = os.path.getsize(fpath) if os.path.exists(fpath) else 0
            if cur_part and (cur_bytes + fsize > _SP_MAX_ZIP_BYTES):
                parts.append(cur_part)
                cur_part = []
                cur_bytes = 0
            cur_part.append((arcname, fpath))
            cur_bytes += fsize
        if cur_part:
            parts.append(cur_part)

        total_parts = len(parts)
        stopped_note = " (parsial)" if sess.get("cancelled") else ""
        total_dt = time.monotonic() - t_start

        for p_idx, part_files in enumerate(parts, start=1):
            part_suffix = f" - Part {p_idx}_{total_parts}" if total_parts > 1 else ""
            zip_path = os.path.join(batch_dir, f"{safe_pl}{part_suffix}.zip")
            try:
                await msg.edit(
                    f"📦 <b>Mengemas {len(part_files)} lagu (320k MP3) ke ZIP"
                    + (f" [{p_idx}/{total_parts}]" if total_parts > 1 else "")
                    + f"...</b>\n🎧 {html.escape(sess['name'])}",
                    buttons=None,
                    parse_mode='html',
                )
            except Exception:
                pass

            def _create_zip(z_out=zip_path, flist=part_files):
                with zipfile.ZipFile(z_out, "w", compression=zipfile.ZIP_STORED) as zf:
                    for arc, fp in flist:
                        zf.write(fp, arcname=arc)

            await asyncio.to_thread(_create_zip)

            # Free packed MP3s immediately so disk stays low on huge 1,000-track playlists
            for _, fp in part_files:
                try:
                    if os.path.exists(fp):
                        os.remove(fp)
                except OSError:
                    pass

            zip_size = os.path.getsize(zip_path)
            upload_start = time.time()
            if hasattr(progress_upload, "last_updates"):
                progress_upload.last_updates.pop(getattr(msg, 'id', 0), None)

            up_action = f"📤 Uploading ZIP [{p_idx}/{total_parts}]..." if total_parts > 1 else "📤 Uploading ZIP to Telegram..."
            uploaded_zip = await fast_telethon.fast_upload(
                app,
                zip_path,
                progress_callback=lambda c, t, act=up_action, st=upload_start: progress_upload(c, t, msg, st, action=act),
            )

            part_label = f" [Part {p_idx}/{total_parts}]" if total_parts > 1 else ""
            caption_zip = (
                f"📦 <b>{kind_lbl} Spotify{stopped_note}{part_label}: {html.escape(sess['name'])}</b>\n"
                f"👤 <b>{html.escape(sess['owner'])}</b>\n"
                f"🎵 <b>{len(part_files)}</b> lagu di file ini (Total: <b>{len(ok_files)}/{total}</b>, MP3 320k + Cover & Tags)\n"
                f"💾 Ukuran: <code>{humanize_bytes(zip_size)}</code>  ·  ⏱ <code>{total_dt:.1f}s</code>"
                + (f"  |  ❌ Gagal: {fail_cnt}" if (fail_cnt and p_idx == total_parts) else "")
                + f"\n\nDownloaded via {sess.get('source_tag', '/msc (Spotify)')} @Plendes_bot"
            )

            await app.send_file(
                chat_id,
                file=uploaded_zip,
                thumb=zip_thumb if (zip_thumb and os.path.exists(zip_thumb)) else None,
                caption=caption_zip,
                parse_mode='html',
                force_document=True,
                part_size_kb=512,
            )
            try:
                os.remove(zip_path)
            except OSError:
                pass

        try:
            await msg.delete()
        except Exception:
            pass
    except Exception as e:
        logger.error(f"[Spotify Batch ZIP] Error: {e}", exc_info=True)
        try:
            await msg.edit(f"❌ Error saat membuat ZIP Spotify: `{str(e)[:100]}`", buttons=None, parse_mode='md')
        except Exception:
            pass
    finally:
        sess["running"] = False
        shutil.rmtree(batch_dir, ignore_errors=True)


async def download_and_send_spotify_audio(event, msg, uid, url):
    dl_dir = f"{DBBOT}downloads/msc_spot_{uid}_{int(time.time() * 1000)}"
    os.makedirs(dl_dir, exist_ok=True)
    scraper = SpotifyScraper(download_dir=dl_dir, cookie_file=f"{DBBOT}cookies/cookies.txt")
    try:
        kind, _item_id, resolved_url = await scraper.detect_url_type(url)
        if kind in ("playlist", "album"):
            shutil.rmtree(dl_dir, ignore_errors=True)
            await msg.edit(f"⏳ `Membaca daftar lagu {kind} Spotify...`", parse_mode='md')
            return await send_spotify_collection_menu(event, msg, uid, resolved_url, source_tag="/msc (Spotify)")

        res = await scraper.download_post(resolved_url)
        if not res.get("success") or not res.get("data", {}).get("downloaded_files"):
            err = res.get("error", "Gagal mengunduh audio Spotify.")
            return await msg.edit(f"❌ **Gagal download Spotify:**\n`{err}`", parse_mode='md')

        post_data = res["data"]
        audio_file = post_data["downloaded_files"][0]
        title_spot = post_data.get("title") or "Spotify Track"
        artist_spot = post_data.get("artist") or "Spotify Artist"
        duration_sec = int(post_data.get("duration") or 0)
        caption_final = f"🎵 <b>{html.escape(title_spot)}</b>\n👤 <b>@{html.escape(artist_spot)}</b>\n\nDownloaded via /msc (Spotify) @Plendes_bot"

        thumb_file = post_data.get("thumb") or post_data.get("user_pic")
        if thumb_file and not os.path.exists(thumb_file):
            thumb_file = None

        upload_start = time.time()
        uploaded_audio = await fast_telethon.fast_upload(
            app,
            audio_file,
            progress_callback=lambda c, t: progress_upload(c, t, msg, upload_start)
        )
        await app.send_file(
            msg.chat_id,
            file=uploaded_audio,
            thumb=thumb_file,
            caption=caption_final,
            parse_mode='html',
            attributes=[
                DocumentAttributeAudio(
                    duration=duration_sec,
                    title=title_spot,
                    performer=artist_spot
                )
            ]
        )
        await msg.delete()
    except Exception as e:
        logger.error(f"[MSC Spotify] Error: {e}", exc_info=True)
        await msg.edit(f"❌ Error sistem MSC Spotify: `{str(e)[:80]}`")
    finally:
        shutil.rmtree(dl_dir, ignore_errors=True)

async def download_and_send_soundcloud_audio(event, msg, uid, url):
    dl_dir = f"{DBBOT}downloads/msc_sc_{uid}_{int(time.time() * 1000)}"
    os.makedirs(dl_dir, exist_ok=True)
    scraper = SoundCloudScraper(download_dir=dl_dir)
    try:
        res = await scraper.download_post(url)
        if not res.get("success") or not res.get("data", {}).get("downloaded_files"):
            err = res.get("error", "Gagal mengunduh audio SoundCloud.")
            return await msg.edit(f"❌ **Gagal download SoundCloud:**\n`{err}`", parse_mode='md')

        post_data = res["data"]
        audio_file = post_data["downloaded_files"][0]
        title_line = post_data.get('caption', '').splitlines()[0] if post_data.get('caption') else 'SoundCloud Track'
        title_sc = title_line.replace('🎵', '').strip() or "SoundCloud Track"
        artist_sc = post_data.get('username') or "SoundCloud Artist"
        duration_sec = int(post_data.get("duration") or 0)
        caption_final = f"🎵 <b>{html.escape(title_sc)}</b>\n👤 <b>@{html.escape(artist_sc)}</b>\n\nDownloaded via /msc (SoundCloud) @Plendes_bot"

        thumb_file = post_data.get("thumb") or post_data.get("user_pic")
        if thumb_file and not os.path.exists(thumb_file):
            thumb_file = None

        upload_start = time.time()
        uploaded_audio = await fast_telethon.fast_upload(
            app,
            audio_file,
            progress_callback=lambda c, t: progress_upload(c, t, msg, upload_start)
        )
        await app.send_file(
            msg.chat_id,
            file=uploaded_audio,
            thumb=thumb_file,
            caption=caption_final,
            parse_mode='html',
            attributes=[
                DocumentAttributeAudio(
                    duration=duration_sec,
                    title=title_sc,
                    performer=artist_sc
                )
            ]
        )
        await msg.delete()
    except Exception as e:
        logger.error(f"[MSC SoundCloud] Error: {e}", exc_info=True)
        await msg.edit(f"❌ Error sistem MSC SoundCloud: `{str(e)[:80]}`")
    finally:
        shutil.rmtree(dl_dir, ignore_errors=True)

def _make_msc_audio_progress_cb(msg, action_dl: str = "📥 Downloading YouTube Audio...", action_conv: str = "⏳ `Download Selesai!`\n\n🎧 **SEKARANG LAGI CONVERT KE FLAC...**"):
    """Non-blocking progress callback helper for aria2c /msc audio downloads."""
    last_edit = [0.0]
    last_stage = [""]
    edit_lock = asyncio.Lock()

    def _on_prog(percent=0.0, speed="-- MB/s", eta="--:--", stage="downloading", **_kw):
        now = time.time()
        stage_changed = (stage != last_stage[0])
        is_done = float(percent) >= 100.0
        if not stage_changed and not is_done and (now - last_edit[0] < 1.8):
            return
        last_edit[0] = now
        last_stage[0] = stage
        if stage == "converting":
            txt, pm = action_conv, "md"
        else:
            txt = format_progress_status(
                action=action_dl,
                speed=str(speed or "-- MB/s"),
                eta=str(eta or "--:--"),
                percent=float(percent),
            )
            pm = None

        async def _do_edit(force: bool = stage_changed or is_done):
            if not force and edit_lock.locked():
                return
            async with edit_lock:
                try:
                    if pm:
                        await msg.edit(txt, parse_mode=pm, buttons=None)
                    else:
                        await msg.edit(txt, buttons=None)
                except Exception:
                    pass

        asyncio.ensure_future(_do_edit())

    return _on_prog

async def download_and_send_youtube_audio(event, msg, uid, url):
    dl_dir = f"{DBBOT}downloads/msc_yt_{uid}_{int(time.time() * 1000)}"
    os.makedirs(dl_dir, exist_ok=True)
    try:
        await msg.edit(
            format_progress_status(action="📥 Downloading YouTube Audio...", speed="-- MB/s", eta="--:--", percent=0.0),
            buttons=None,
        )
        yt_cookie = f"{DBBOT}cookies/cookies.txt"
        sc = YouTubeScraper(download_dir=dl_dir, cookie_file=yt_cookie if os.path.exists(yt_cookie) else None)
        res = await sc.download_audio_fast(
            url,
            out_dir=dl_dir,
            audio_format="flac",
            progress_callback=_make_msc_audio_progress_cb(msg),
        )

        if res.get("success") and res.get("data", {}).get("downloaded_files"):
            post_data = res["data"]
            actual_flac = post_data["downloaded_files"][0]
            actual_thumb = post_data.get("thumb")
            if actual_thumb and not os.path.exists(actual_thumb):
                actual_thumb = None

            title_clean = post_data.get("title") or "YouTube Track"
            artist_clean = post_data.get("artist") or "YouTube Artist"
            duration_sec = int(post_data.get("duration") or 0)

            upload_start = time.time()
            if hasattr(progress_upload, "last_updates"):
                progress_upload.last_updates.pop(getattr(msg, 'id', 0), None)
            uploaded_turbo = await fast_telethon.fast_upload(
                app,
                actual_flac,
                progress_callback=lambda c, t: progress_upload(c, t, msg, upload_start)
            )

            caption_final = f"🎵 <b>{html.escape(title_clean)}</b>\n👤 <b>@{html.escape(artist_clean)}</b>\n\nDownloaded via /msc (YouTube) @Plendes_bot"

            await app.send_file(
                msg.chat_id,
                file=uploaded_turbo,
                thumb=actual_thumb,
                caption=caption_final,
                parse_mode='html',
                attributes=[
                    DocumentAttributeAudio(
                        duration=duration_sec,
                        title=title_clean,
                        performer=artist_clean
                    )
                ],
                part_size_kb=512,
            )
            await msg.delete()
        else:
            reason = res.get("error") or "Gagal mengambil audio YouTube."
            await msg.edit(f"❌ **Gagal convert ke FLAC!**\nCek log:\n`{str(reason)[-500:]}`", parse_mode='md')

    except Exception as e:
        logger.error(f"[MSC YouTube] Error: {e}", exc_info=True)
        await msg.edit(f"❌ Error sistem MSC YouTube: `{str(e)[:80]}`")
    finally:
        shutil.rmtree(dl_dir, ignore_errors=True)

async def search_and_download_soundcloud(query: str, dl_dir: str) -> Dict[str, Any]:
    """Cari lagu di SoundCloud dan download sebagai MP3 via aria2c dengan cover art dan metadata."""
    os.makedirs(dl_dir, exist_ok=True)
    sc = SoundCloudScraper(download_dir=dl_dir)
    return await sc.search_and_download(query)

async def search_and_download_youtube(query: str, dl_dir: str, msg=None) -> Dict[str, Any]:
    """Cari lagu di YouTube (top 1) dan download sebagai FLAC via aria2c dengan thumbnail dan metadata."""
    os.makedirs(dl_dir, exist_ok=True)
    yt_cookie = f"{DBBOT}cookies/cookies.txt"
    sc = YouTubeScraper(download_dir=dl_dir, cookie_file=yt_cookie if os.path.exists(yt_cookie) else None)
    cb = _make_msc_audio_progress_cb(msg) if msg else None
    return await sc.download_audio_fast(f"ytsearch1:{query}", out_dir=dl_dir, audio_format="flac", progress_callback=cb)

async def execute_music_download_with_fallback(msg, uid: int, query: str, start_platform: str = "spotify"):
    """
    Eksekusi pencarian & download musik dengan multi-tier fallback:
    - spotify -> soundcloud -> youtube
    - soundcloud -> youtube
    """
    chat_id = msg.chat_id
    dl_dir = f"{DBBOT}downloads/msc_auto_{uid}_{int(time.time() * 1000)}"
    os.makedirs(dl_dir, exist_ok=True)

    try:
        if start_platform == "spotify":
            try:
                await msg.edit(f"🟢 `Mencari & mengunduh '{query}' via Spotify...`", buttons=None, parse_mode='md')
            except Exception: pass

            scraper = SpotifyScraper(download_dir=dl_dir, cookie_file=f"{DBBOT}cookies/cookies.txt")
            res_spot = await scraper.search_and_download(query)
            if res_spot.get("success") and res_spot.get("data", {}).get("downloaded_files"):
                post_data = res_spot["data"]
                audio_file = post_data["downloaded_files"][0]
                thumb_file = post_data.get("thumb")
                if thumb_file and not os.path.exists(thumb_file):
                    thumb_file = None
                title_spot = post_data.get("title") or "Spotify Track"
                artist_spot = post_data.get("artist") or "Spotify Artist"
                duration_sec = int(post_data.get("duration") or 0)
                caption_final = f"🎵 <b>{html.escape(title_spot)}</b>\n👤 <b>@{html.escape(artist_spot)}</b>\n\nDownloaded via /msc (Spotify) @Plendes_bot"

                upload_start = time.time()
                uploaded_audio = await fast_telethon.fast_upload(
                    app,
                    audio_file,
                    progress_callback=lambda c, t: progress_upload(c, t, msg, upload_start)
                )
                await app.send_file(
                    chat_id,
                    file=uploaded_audio,
                    thumb=thumb_file,
                    caption=caption_final,
                    parse_mode='html',
                    attributes=[
                        DocumentAttributeAudio(
                            duration=duration_sec,
                            title=title_spot,
                            performer=artist_spot
                        )
                    ]
                )
                await msg.delete()
                return

            try:
                await msg.edit(f"⚠️ `Spotify gagal menemukan lagu. Mencoba SoundCloud...`", buttons=None, parse_mode='md')
            except Exception: pass
            start_platform = "soundcloud"

        if start_platform == "soundcloud":
            try:
                await msg.edit(f"🟠 `Mencari & mengunduh '{query}' via SoundCloud...`", buttons=None, parse_mode='md')
            except Exception: pass

            res_sc = await search_and_download_soundcloud(query, dl_dir)
            if res_sc.get("success") and res_sc.get("data", {}).get("downloaded_files"):
                post_data = res_sc["data"]
                audio_file = post_data["downloaded_files"][0]
                thumb_file = post_data.get("thumb")
                if thumb_file and not os.path.exists(thumb_file):
                    thumb_file = None
                title_sc = post_data.get("title") or "SoundCloud Track"
                artist_sc = post_data.get("artist") or "SoundCloud Artist"
                duration_sec = int(post_data.get("duration") or 0)
                caption_final = f"🎵 <b>{html.escape(title_sc)}</b>\n👤 <b>@{html.escape(artist_sc)}</b>\n\nDownloaded via /msc (SoundCloud) @Plendes_bot"

                upload_start = time.time()
                uploaded_audio = await fast_telethon.fast_upload(
                    app,
                    audio_file,
                    progress_callback=lambda c, t: progress_upload(c, t, msg, upload_start)
                )
                await app.send_file(
                    chat_id,
                    file=uploaded_audio,
                    thumb=thumb_file,
                    caption=caption_final,
                    parse_mode='html',
                    attributes=[
                        DocumentAttributeAudio(
                            duration=duration_sec,
                            title=title_sc,
                            performer=artist_sc
                        )
                    ]
                )
                await msg.delete()
                return

            try:
                await msg.edit(f"⚠️ `SoundCloud gagal menemukan lagu. Mencoba YouTube...`", buttons=None, parse_mode='md')
            except Exception: pass
            start_platform = "youtube"

        if start_platform == "youtube":
            try:
                await msg.edit(f"🔴 `Mencari & mengunduh '{query}' via YouTube...`", buttons=None, parse_mode='md')
            except Exception: pass

            res_yt = await search_and_download_youtube(query, dl_dir, msg=msg)
            if res_yt.get("success") and res_yt.get("data", {}).get("downloaded_files"):
                post_data = res_yt["data"]
                audio_file = post_data["downloaded_files"][0]
                thumb_file = post_data.get("thumb")
                if thumb_file and not os.path.exists(thumb_file):
                    thumb_file = None
                title_yt = post_data.get("title") or "YouTube Track"
                artist_yt = post_data.get("artist") or "YouTube"
                duration_sec = int(post_data.get("duration") or 0)
                caption_final = f"🎵 <b>{html.escape(title_yt)}</b>\n👤 <b>@{html.escape(artist_yt)}</b>\n\nDownloaded via /msc (YouTube) @Plendes_bot"

                upload_start = time.time()
                uploaded_audio = await fast_telethon.fast_upload(
                    app,
                    audio_file,
                    progress_callback=lambda c, t: progress_upload(c, t, msg, upload_start)
                )
                await app.send_file(
                    chat_id,
                    file=uploaded_audio,
                    thumb=thumb_file,
                    caption=caption_final,
                    parse_mode='html',
                    attributes=[
                        DocumentAttributeAudio(
                            duration=duration_sec,
                            title=title_yt,
                            performer=artist_yt
                        )
                    ]
                )
                await msg.delete()
                return
            else:
                await msg.edit(f"❌ **Gagal download musik:**\n`Semua platform (Spotify, SoundCloud, YouTube) gagal menemukan lagu '{query}'.`", buttons=None)

    except Exception as e:
        logger.error(f"[MSC Fallback] Error: {e}", exc_info=True)
        await msg.edit(f"❌ Error sistem MSC: `{str(e)[:100]}`", buttons=None)
    finally:
        shutil.rmtree(dl_dir, ignore_errors=True)

async def process_music_search(event, msg, uid, query):
    from scrapers.youtube import _find_js_runtime
    js_rt = _find_js_runtime()
    yt_args = [
        "yt-dlp", f"ytsearch10:{query}", "--flat-playlist", "--dump-json", "--ignore-errors",
        "--remote-components", "ejs:github",
        *(["--js-runtimes", js_rt] if js_rt else []),
        *get_yt_cookies_args()
    ]
    
    try:
        proc = await asyncio.create_subprocess_exec(*yt_args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        stdout, _ = await proc.communicate()

        results = []
        for line in stdout.decode('utf-8', errors='ignore').splitlines():
            if not line.strip() or not line.startswith('{'): continue
            try:
                info = json.loads(line)
                dur = info.get("duration")
                duration_sec = 0
                if isinstance(dur, (int, float)):
                    duration_sec = int(dur)
                    mins, secs = divmod(duration_sec, 60)
                    dur_str = f"{mins}:{secs:02d}"
                else:
                    dur_str = info.get("duration_string", "??:??")

                results.append({
                    "id": info.get("id"), 
                    "title": info.get("title", "Judul Ga Jelas"), 
                    "duration": dur_str,
                    "duration_sec": duration_sec,
                    "uploader": info.get("uploader", "Unknown Artist")
                })
            except: pass

        if not results:
            return await msg.edit("❌ Waduh, lagunya nggak ketemu Ngab.")

        user_searches[uid] = {"query": query, "results": results}
        await render_search_page(msg, uid, 0)

    except Exception as e:
        logger.error(f"Error pencarian: {e}", exc_info=True)
        await msg.edit(f"❌ Error pencarian: `{str(e)[:100]}`")

async def render_search_page(msg, uid, page):
    data = user_searches.get(uid)
    if not data:
        return await msg.edit("❌ Sesi pencarian kedaluwarsa, cari ulang ya Ngab.")
    
    results = data["results"]
    query = data["query"]
    
    start_idx = page * 5
    end_idx = start_idx + 5
    current_results = results[start_idx:end_idx]
    
    text_msg = f"🎵 **Hasil pencarian:** `{query}`\n\n"
    for i, res in enumerate(current_results, start=start_idx + 1):
        text_msg += f"**{i}. {res['title']}**\n"
        text_msg += f"👤 Artist: `{res['uploader']}` | ⏱ `{res['duration']}`\n\n"
    
    text_msg += f"*(Halaman {page + 1}/{(len(results)-1)//5 + 1}) - Pilih nomor lagunya:*"

    buttons = []
    row = []
    for i, res in enumerate(current_results, start=start_idx + 1):
        row.append(Button.inline(str(i), data=f"dlmusic_{uid}_{res['id']}"))
    buttons.append(row)
    
    nav_row = []
    if page > 0: nav_row.append(Button.inline("⬅️ Prev", data=f"mscpage_{uid}_{page-1}"))
    if end_idx < len(results): nav_row.append(Button.inline("Next ➡️", data=f"mscpage_{uid}_{page+1}"))
    if nav_row: buttons.append(nav_row)

    await msg.edit(text_msg, buttons=buttons, parse_mode='md')

def register_music(app):
    @app.on(events.NewMessage(pattern=cmd_pat("msc", r"(?:\s+([\s\S]*))?")))
    async def cmd_music(event):
        uid = event.sender_id
        raw_arg = (event.pattern_match.group(1) or "").strip()
        args = event.text.split()
        reply = await event.get_reply_message()

        is_media_reply = False
        if reply and not raw_arg:
            if reply.video or reply.audio or reply.voice or getattr(reply, 'video_note', None) or getattr(reply, 'gif', None):
                is_media_reply = True
            elif getattr(reply, 'document', None) and getattr(reply, 'file', None) and getattr(reply.file, 'mime_type', None):
                m_type = reply.file.mime_type.lower()
                if any(t in m_type for t in ['audio', 'video', 'ogg']):
                    is_media_reply = True

        if is_media_reply:
            msg = await event.reply("🧠 `Lagi nyari dan nyocokin...`", parse_mode='md')
            temp_dir = f"{DBBOT}downloads/msc_{uid}_{int(time.time() * 1000)}"
            os.makedirs(temp_dir, exist_ok=True)
            raw_media = os.path.join(temp_dir, f"raw_{uid}")
            temp_audio = os.path.join(temp_dir, f"audio_{uid}.mp3")

            try:
                raw_media_path = await reply.download_media(file=raw_media)
                if not raw_media_path or not os.path.exists(raw_media_path):
                    shutil.rmtree(temp_dir, ignore_errors=True)
                    return await msg.edit("❌ `Gagal mengunduh media dari pesan Telegram.`")

                conv_proc = await asyncio.create_subprocess_exec(
                    "ffmpeg", "-y", "-i", raw_media_path,
                    "-t", "30", "-vn", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                    temp_audio,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL
                )
                await conv_proc.communicate()

                if not os.path.exists(temp_audio) or os.path.getsize(temp_audio) == 0:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                    return await msg.edit("❌ `Media ini tidak memiliki trek audio atau file audio kosong.`")

                if not HAS_SHAZAM or not Shazam:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                    return await msg.edit("❌ `Modul Shazam tidak aktif di sistem bot.`", parse_mode='md')

                shazam_inst = None
                shazam_answer = None
                try:
                    shazam_inst = Shazam()
                    hasil_shazam = await asyncio.wait_for(shazam_inst.recognize(temp_audio), timeout=25.0)

                    if hasil_shazam and isinstance(hasil_shazam, dict):
                        track = hasil_shazam.get('track')
                        if track:
                            judul = track.get('title', '').strip()
                            artis = track.get('subtitle', '').strip()
                            shazam_answer = f"{judul} {artis}".strip()
                except Exception as e:
                    logger.error(f"[Shazam] Error saat mengenali audio: {e}", exc_info=True)
                finally:
                    if shazam_inst and hasattr(shazam_inst, 'close'):
                        try:
                            await shazam_inst.close()
                        except Exception:
                            pass
                    shutil.rmtree(temp_dir, ignore_errors=True)

                if not shazam_answer:
                    return await msg.edit("❌ `Shazam tidak dapat mengenali lagu dari audio ini. Pastikan audionya jelas tanpa banyak noise/obrolan!`", parse_mode='md')

                await msg.edit(f"💡 **Shazam:** `\"{shazam_answer}\"`\n🔍 `Lanjut nyari ke YouTube...`", parse_mode='md')
                return await process_music_search(event, msg, uid, shazam_answer)

            except Exception as e:
                logger.error(f"Error sistem MSC: {e}", exc_info=True)
                shutil.rmtree(temp_dir, ignore_errors=True)
                return await msg.edit(f"❌ `Error sistem Ngab: {str(e)}`")

        url_candidate = ""
        m_url = re.search(r'((?:https?://)?(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}(?:/[^\s]*)?)', raw_arg)
        if m_url:
            cand = m_url.group(1)
            if any(d in cand.lower() for d in ["spotify.com", "spotify.link", "spoti.fi", "soundcloud.com", "snd.sc", "youtube.com", "youtu.be", "music.youtube.com"]) or cand.startswith("http://") or cand.startswith("https://"):
                url_candidate = cand
        elif reply and reply.text:
            m_url_reply = re.search(r'((?:https?://)?(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}(?:/[^\s]*)?)', reply.text)
            if m_url_reply:
                cand = m_url_reply.group(1)
                if any(d in cand.lower() for d in ["spotify.com", "spotify.link", "spoti.fi", "soundcloud.com", "snd.sc", "youtube.com", "youtu.be", "music.youtube.com"]) or cand.startswith("http://") or cand.startswith("https://"):
                    url_candidate = cand

        if url_candidate:
            if not url_candidate.startswith("http://") and not url_candidate.startswith("https://"):
                url_candidate = "https://" + url_candidate

            u_lower = url_candidate.lower()
            if any(d in u_lower for d in ["spotify.com", "spotify.link", "spoti.fi"]):
                msg = await event.reply("⏳ `Nyari dan download lagu dari Spotify...`", parse_mode='md')
                return await download_and_send_spotify_audio(event, msg, uid, url_candidate)

            if any(d in u_lower for d in ["soundcloud.com", "on.soundcloud.com", "snd.sc"]):
                msg = await event.reply("⏳ `Nyari dan download audio dari SoundCloud...`", parse_mode='md')
                return await download_and_send_soundcloud_audio(event, msg, uid, url_candidate)

            if any(d in u_lower for d in ["youtube.com", "youtu.be"]):
                msg = await event.reply("⏳ `Nyari dan download audio dari YouTube...`", parse_mode='md')
                return await download_and_send_youtube_audio(event, msg, uid, url_candidate)

            msg = await event.reply("⏳ `Mengunduh audio dari link...`", parse_mode='md')
            return await download_and_send_youtube_audio(event, msg, uid, url_candidate)

        if not raw_arg:
            return await event.reply(
                "🎧 **Fitur Download & Pencarian Musik /msc**\n━━━━━━━━━━━━━━━━━━━━\n"
                "• **Cari lagu:** `/msc bernadya untungnya`\n"
                "• **Download link:** `/msc <link Spotify / YouTube / SoundCloud>`\n"
                "• **Deteksi audio:** Balas audio/video dengan `/msc`",
                parse_mode='md'
            )

        query = raw_arg
        user_msc_queries[uid] = query
        kb = [
            [
                Button.inline("🟢 Spotify", data=f"mscplat_{uid}_spotify"),
                Button.inline("🟠 SoundCloud", data=f"mscplat_{uid}_soundcloud")
            ],
            [
                Button.inline("🔴 YouTube", data=f"mscplat_{uid}_youtube"),
                Button.inline("❌ Batal", data=f"mscplat_{uid}_cancel")
            ]
        ]
        await event.reply(
            f"🎧 **Pilih Platform Download Musik:**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🔍 **Lagu:** `{query}`\n\n"
            f"Silakan pilih sumber platform audio yang diinginkan:\n"
            f"• *Spotify & SoundCloud otomatis fallback ke platform berikutnya jika lagu tidak ditemukan.*",
            buttons=kb,
            parse_mode='md'
        )
    @app.on(events.CallbackQuery(pattern=rb"^mscplat_(\d+)_(.*)"))
    async def cb_msc_platform(event):
        uid_owner = int(event.pattern_match.group(1).decode())
        action = event.pattern_match.group(2).decode()

        if event.sender_id != uid_owner:
            return await event.answer("⚠️ Lu siapa anjir, jangan sok asik! Cari lagu sendiri sana.", alert=True)

        if action == "cancel":
            user_msc_queries.pop(uid_owner, None)
            await event.answer("Dibatalkan.")
            msg = await event.get_message()
            return await msg.edit("❌ **Pencarian musik dibatalkan.**", buttons=None, parse_mode='md')

        query = user_msc_queries.get(uid_owner)
        if not query:
            return await event.answer("⚠️ Sesi pencarian telah kedaluwarsa, silakan cari ulang dengan /msc <judul>", alert=True)

        msg = await event.get_message()

        if action == "youtube":
            await event.answer("Mencari di YouTube...")
            await msg.edit(f"🔍 `Nyari 10 hasil di YouTube buat '{query}'...`", buttons=None, parse_mode='md')
            return await process_music_search(event, msg, uid_owner, query)

        if action in ("spotify", "soundcloud"):
            await event.answer(f"Memproses {action.title()}...")
            return await execute_music_download_with_fallback(msg, uid_owner, query, start_platform=action)
    @app.on(events.CallbackQuery(pattern=rb"^mscpage_(\d+)_(\d+)"))
    async def cb_mscpage(event):
        uid_pemilik = int(event.pattern_match.group(1).decode())
        page = int(event.pattern_match.group(2).decode())

        if event.sender_id != uid_pemilik:
            return await event.answer("⚠️ Lu siapa anjir, jangan sok asik! Suruh botnya nyari sendiri sana.", alert=True)

        msg = await event.get_message()   
        await render_search_page(msg, uid_pemilik, page)
        await event.answer()
    @app.on(events.CallbackQuery(pattern=rb"^dlmusic_(\d+)_(.*)"))
    async def cb_dlmusic(event):
        uid = int(event.pattern_match.group(1).decode())
        video_id = event.pattern_match.group(2).decode()

        if event.sender_id != uid:
            return await event.answer("⚠️ Bikin pencarian sendiri Ngab, ini punya orang!", alert=True)

        try:
            await event.answer("STARTING DOWNLOADING...")
            url = f"https://youtu.be/{video_id}"
            dl_dir = f"{DBBOT}downloads/{uid}/{video_id}"
            if not os.path.exists(dl_dir): os.makedirs(dl_dir, exist_ok=True)

            msg = await event.get_message()
            await msg.edit(
                format_progress_status(action="📥 Downloading Audio...", speed="-- MB/s", eta="--:--", percent=0.0),
                buttons=None,
            )

            yt_cookie = f"{DBBOT}cookies/cookies.txt"
            sc = YouTubeScraper(download_dir=dl_dir, cookie_file=yt_cookie if os.path.exists(yt_cookie) else None)
            res = await sc.download_audio_fast(
                url,
                out_dir=dl_dir,
                audio_format="flac",
                progress_callback=_make_msc_audio_progress_cb(msg, action_dl="📥 Downloading Audio..."),
            )

            if res.get("success") and res.get("data", {}).get("downloaded_files"):
                post_data = res["data"]
                actual_flac = post_data["downloaded_files"][0]
                actual_thumb = post_data.get("thumb")
                if actual_thumb and not os.path.exists(actual_thumb):
                    actual_thumb = None
                msg.last_edit = 0

                data_pencarian = user_searches.get(uid, {}).get("results", [])
                info_lagu = next((lagu for lagu in data_pencarian if lagu["id"] == video_id), None)
                artis_tele = info_lagu["uploader"] if info_lagu else "YouTube"
                judul_tele = info_lagu["title"] if info_lagu else "Unknown Title"
                dur_sec = info_lagu.get("duration_sec", 0) if info_lagu else 0

                title_clean = post_data.get("title") or judul_tele
                artist_clean = post_data.get("artist") or artis_tele
                duration_sec = int(post_data.get("duration") or dur_sec or 0)

                upload_start = time.time()
                if hasattr(progress_upload, "last_updates"):
                    progress_upload.last_updates.pop(getattr(msg, 'id', 0), None)

                uploaded_audio_turbo = await fast_telethon.fast_upload(
                    app,
                    actual_flac,
                    progress_callback=lambda c, t: progress_upload(c, t, msg, upload_start)
                )

                caption_final = f"🎵 <b>{html.escape(title_clean)}</b>\n👤 <b>@{html.escape(artist_clean)}</b>\n\nDownloaded via /msc (YouTube) @Plendes_bot"

                await app.send_file(
                    msg.chat_id,
                    file=uploaded_audio_turbo,
                    thumb=actual_thumb,
                    caption=caption_final,
                    parse_mode='html',
                    buttons=None,
                    attributes=[
                        DocumentAttributeAudio(duration=duration_sec, title=title_clean, performer=artist_clean)
                    ],
                    part_size_kb=512,
                )
                await msg.delete()
            else:
                reason = res.get("error") or "Gagal mengunduh audio YouTube."
                await msg.edit(f"❌ **Gagal convert ke FLAC!**\nCek log ini:\n`{str(reason)[-500:]}`", parse_mode='md')

        except Exception as e:
            logger.error(f"Error Sistem Music: {e}", exc_info=True)
            await event.edit(f"❌ Error Sistem Music: `{str(e)[:100]}`")
        finally:
            user_downloading.pop(uid, None)
            if os.path.exists(dl_dir):
                shutil.rmtree(dl_dir, ignore_errors=True)

    @app.on(events.CallbackQuery(pattern=rb"^sppl_(pg|tog|tr|go|clr|page|all|stop|close)_([0-9]+_[0-9]+)(?:_(\d+))?$"))
    async def cb_spotify_playlist(event):
        action = event.pattern_match.group(1).decode()
        sid = event.pattern_match.group(2).decode()
        arg_b = event.pattern_match.group(3)
        arg_num = int(arg_b.decode()) if arg_b else 0

        sess = SPOTIFY_PLAYLIST_SESSIONS.get(sid)
        if not sess:
            return await event.answer("⚠️ Sesi playlist Spotify kedaluwarsa, kirim ulang link-nya ya!", alert=True)

        if event.sender_id != sess["uid"]:
            return await event.answer("⚠️ Ini menu playlist milik orang lain Ngab!", alert=True)

        msg = await event.get_message()

        if action == "close":
            sess["cancelled"] = True
            SPOTIFY_PLAYLIST_SESSIONS.pop(sid, None)
            await event.answer("Ditutup.")
            return await msg.edit("❌ **Menu playlist Spotify ditutup.**", buttons=None, parse_mode='md')

        if action == "stop":
            sess["cancelled"] = True
            return await event.answer("🛑 Menghentikan download & mengemas ZIP...")

        if action == "pg":
            text, buttons = _build_sp_collection_view(sid, sess, arg_num)
            await event.answer()
            return await msg.edit(text, buttons=buttons, parse_mode='html')

        if sess.get("running"):
            return await event.answer("⏳ Masih ada download playlist yang sedang berjalan, tunggu selesai atau tekan Stop!", alert=True)

        if action == "tog":
            tracks = sess["tracks"]
            if arg_num < 0 or arg_num >= len(tracks):
                return await event.answer("⚠️ Nomor lagu tidak valid.", alert=True)
            sel = sess.setdefault("selected", set())
            if arg_num in sel:
                sel.remove(arg_num)
                await event.answer(f"Batal pilih #{arg_num + 1}")
            else:
                if len(sel) >= _SP_MAX_BATCH_ALL:
                    return await event.answer(f"⚠️ Maksimal pilih {_SP_MAX_BATCH_ALL} lagu sekaligus.", alert=True)
                sel.add(arg_num)
                await event.answer(f"✅ Pilih #{arg_num + 1} ({len(sel)} terpilih)")
            text, buttons = _build_sp_collection_view(sid, sess, sess.get("page", 0))
            return await msg.edit(text, buttons=buttons, parse_mode='html')

        if action == "clr":
            sess["selected"] = set()
            text, buttons = _build_sp_collection_view(sid, sess, sess.get("page", 0))
            await event.answer("🧹 Pilihan direset.")
            return await msg.edit(text, buttons=buttons, parse_mode='html')

        if action == "go":
            sel = sorted(sess.get("selected") or [])
            if not sel:
                return await event.answer("⚠️ Belum ada lagu yang dipilih.", alert=True)
            sess["selected"] = set()
            if len(sel) == 1:
                tr = sess["tracks"][sel[0]]
                await event.answer(f"📥 Mengunduh: {tr['title'][:35]}...")
                return await _download_single_collection_track(msg, sess, sel[0])
            await event.answer(f"📦 Mulai download {len(sel)} lagu terpilih (ZIP 320k)...")
            return await _run_spotify_batch_download(msg, sid, sess, sel)

        if action == "tr":
            tracks = sess["tracks"]
            if arg_num < 0 or arg_num >= len(tracks):
                return await event.answer("⚠️ Nomor lagu tidak valid.", alert=True)
            tr = tracks[arg_num]
            await event.answer(f"📥 Mengunduh: {tr['title'][:35]}...")
            return await _download_single_collection_track(msg, sess, arg_num)

        if action == "page":
            start_i = arg_num * _SP_PAGE_SIZE
            end_i = min(len(sess["tracks"]), start_i + _SP_PAGE_SIZE)
            indices = list(range(start_i, end_i))
            if not indices:
                return await event.answer("⚠️ Halaman kosong.", alert=True)
            await event.answer(f"📦 Mulai download {len(indices)} lagu di halaman {arg_num + 1}...")
            return await _run_spotify_batch_download(msg, sid, sess, indices)

        if action == "all":
            limit = min(len(sess["tracks"]), _SP_MAX_BATCH_ALL)
            indices = list(range(limit))
            await event.answer(f"📦 Mulai download {limit} lagu...")
            return await _run_spotify_batch_download(msg, sid, sess, indices)

    @app.on(events.NewMessage())
    async def handle_spotify_playlist_reply(event):
        """Allow replying directly to a Spotify playlist/album panel with ranges like '1-5' or '1, 2, 7'."""
        if event.out or not event.is_reply or not event.raw_text or not SPOTIFY_PLAYLIST_SESSIONS:
            return
        reply_id = event.reply_to_msg_id
        if not reply_id:
            return

        matched_sid = None
        matched_sess = None
        for sid, sess in list(SPOTIFY_PLAYLIST_SESSIONS.items()):
            if sess.get("chat_id") == event.chat_id and sess.get("msg_id") == reply_id:
                matched_sid = sid
                matched_sess = sess
                break

        if not matched_sess:
            return

        if event.sender_id != matched_sess["uid"]:
            return

        indices = _parse_track_selection(event.raw_text, len(matched_sess["tracks"]))
        if not indices:
            return

        if matched_sess.get("running"):
            await event.reply("⏳ Masih ada download playlist yang sedang berjalan, tunggu selesai atau tekan Stop dulu ya.")
            raise events.StopPropagation

        try:
            menu_msg = await app.get_messages(event.chat_id, ids=reply_id)
        except Exception:
            menu_msg = None

        if len(indices) == 1:
            await _download_single_collection_track(menu_msg or event, matched_sess, indices[0])
        else:
            status_m = menu_msg if menu_msg else await event.reply(f"📦 `Menyiapkan ZIP untuk {len(indices)} lagu...`", parse_mode='md')
            await _run_spotify_batch_download(status_m, matched_sid, matched_sess, indices)
        raise events.StopPropagation
