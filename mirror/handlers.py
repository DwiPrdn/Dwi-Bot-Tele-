"""Mirror command handler (/mirror -> Gofile)."""
import os
import re
import html
import time
import shutil
import asyncio
import aiohttp
import urllib.parse
from telethon import events

from core.config import (
    DBBOT,
    GOFILE_TOKEN,
    cmd_pat,
    logger,
)
from core.formatting import humanize_bytes, format_eta, format_progress_status
from uploader import fast_telethon
from scrapers.aria2_dl import aria2_download_smart
from mirror.gofile_upload import upload_to_gofile
from mirror.link_resolvers import resolve_direct_url, is_mega_url
from mirror.mega_dl import download_mega

def register_mirror(app):
    @app.on(events.NewMessage(pattern=cmd_pat("mirror", r"(?:\s+([\s\S]*))?")))
    async def cmd_mirror(event):
        arg = (event.pattern_match.group(1) or "").strip()
        reply = await event.get_reply_message()

        if not arg and not (reply and reply.media):
            await event.reply(
                "⚠️ Pake salah satu:\n"
                "`/mirror <link>` - mirror dari URL langsung\n"
                "`/mirror` (reply ke file) - mirror file yang di-reply",
                parse_mode='md'
            )
            return

        status = await event.reply(
            format_progress_status(
                action="📥 Downloading...",
                speed="-- MB/s",
                eta="--:--",
                percent=0.0
            )
        )
        local_dir = f"{DBBOT}downloads/mirror_{event.sender_id}_{int(time.time())}"
        os.makedirs(local_dir, exist_ok=True)
        local_path = None

        edit_lock = asyncio.Lock()
        last_dl_edit = [0.0]
        async def on_download_progress(*args, **kwargs):
            now = time.time()
            percent = kwargs.get("percent") if "percent" in kwargs else (args[0] if args else 0.0)
            speed = kwargs.get("speed", "-- MB/s")
            eta = kwargs.get("eta", "--:--")

            if isinstance(speed, (int, float)):
                speed_str = f"{humanize_bytes(speed)}/s"
            else:
                speed_str = str(speed)

            if isinstance(eta, (int, float)):
                eta_str = format_eta(eta)
            else:
                eta_str = str(eta)

            is_done = float(percent) >= 100.0
            if not is_done and (now - last_dl_edit[0] < 2.5):
                return
            last_dl_edit[0] = now

            text = format_progress_status(
                action="📥 Downloading...",
                speed=speed_str,
                eta=eta_str,
                percent=float(percent)
            )
            if edit_lock.locked():
                return
            async with edit_lock:
                try:
                    await status.edit(text)
                except Exception:
                    pass

        last_up_edit = [0.0]
        async def on_upload_progress(*args, **kwargs):
            now = time.time()
            percent = kwargs.get("percent") if "percent" in kwargs else (args[0] if args else 0.0)
            speed = kwargs.get("speed", "-- MB/s")
            eta = kwargs.get("eta", "--:--")
            action = kwargs.get("action", "📤 Uploading ke Gofile...")

            if isinstance(speed, (int, float)):
                speed_str = f"{humanize_bytes(speed)}/s" if speed > 0 else "-- MB/s"
            else:
                speed_str = str(speed)

            if isinstance(eta, (int, float)):
                eta_str = format_eta(eta) if eta > 0 else "00:00"
            else:
                eta_str = str(eta)

            is_done = float(percent) >= 100.0
            if not is_done and (now - last_up_edit[0] < 2.5):
                return
            last_up_edit[0] = now

            text = format_progress_status(
                action=action,
                speed=speed_str,
                eta=eta_str,
                percent=float(percent)
            )
            if edit_lock.locked():
                return
            async with edit_lock:
                try:
                    await status.edit(text)
                except Exception:
                    pass

        try:
            if arg:
                req_headers = {}
                if is_mega_url(arg):
                    dl_result = await download_mega(arg, local_dir, progress_callback=on_download_progress)
                else:
                    async with aiohttp.ClientSession() as resolver_session:
                        res = await resolve_direct_url(resolver_session, arg)
                        if isinstance(res, tuple):
                            resolved_url, req_headers = res
                        else:
                            resolved_url, req_headers = res, {}

                    dl_result = await aria2_download_smart(resolved_url, local_dir, headers=req_headers, progress_callback=on_download_progress)

                if dl_result.get("looks_like_html") and dl_result.get("file_path") and os.path.exists(dl_result["file_path"]):
                    recovered_url = None
                    try:
                        with open(dl_result["file_path"], "r", encoding="utf-8", errors="ignore") as f:
                            downloaded_html = f.read()
                        async with aiohttp.ClientSession() as resolver_session:
                            from mirror.link_resolvers import _resolve_from_html_content
                            rec_res = await _resolve_from_html_content(resolver_session, downloaded_html, resolved_url)
                            if isinstance(rec_res, tuple):
                                rec_url, rec_headers = rec_res
                            else:
                                rec_url, rec_headers = rec_res, req_headers
                            if rec_url and rec_url != resolved_url:
                                recovered_url = rec_url
                                req_headers = rec_headers
                    except Exception as rec_err:
                        logger.debug(f"HTML recovery error: {rec_err}")

                    if recovered_url:
                        try:
                            os.remove(dl_result["file_path"])
                        except Exception:
                            pass
                        dl_result = await aria2_download_smart(recovered_url, local_dir, headers=req_headers, progress_callback=on_download_progress)

                if not dl_result["success"]:
                    await status.edit(f"❌ Gagal ngedownload dari link itu:\n`{(dl_result['error'] or '')[:300]}`", parse_mode='md')
                    return

                if dl_result["looks_like_html"]:
                    await status.edit(
                        "⚠️ Yang kedownload kayaknya cuma halaman \"klik buat download\" doang, "
                        "bukan file aslinya - link ini kemungkinan butuh diklik/redirect manual "
                        "dulu di browser buat dapet link download beneran, dan itu gak bisa "
                        "diakalin otomatis dari sini."
                    )
                    return

                local_path = dl_result["file_path"]
            else:
                tg_dl_start = time.monotonic()

                def _tg_dl_cb(current, total):
                    elapsed = max(time.monotonic() - tg_dl_start, 0.001)
                    spd = current / elapsed
                    pct = (current / total * 100.0) if total > 0 else 0.0
                    eta = (total - current) / spd if (spd > 0 and total > current) else 0.0
                    asyncio.ensure_future(
                        on_download_progress(percent=pct, speed=spd, eta=eta)
                    )

                local_path = await fast_telethon.fast_download(
                    app, reply, local_dir, progress_callback=_tg_dl_cb, workers=16
                )
                if not local_path:
                    await status.edit("❌ Gagal ngedownload file dari Telegram.")
                    return

            await status.edit(
                format_progress_status(
                    action="📤 Uploading ke Gofile...",
                    speed="-- MB/s",
                    eta="--:--",
                    percent=0.0
                )
            )
            result = await upload_to_gofile(local_path, token=GOFILE_TOKEN or None, progress_callback=on_upload_progress)
            link = result.get("downloadPage", "(link gak ketemu di respons)")
            async with edit_lock:
                await status.edit(f"✅ **Berhasil di-mirror ke Gofile!**\n\n📄 `{os.path.basename(local_path)}`\n🔗 {link}", parse_mode='md')

        except Exception as e:
            logger.error(f"Mirror gagal: {e}", exc_info=True)
            await status.edit(f"❌ Mirror gagal: {str(e)[:300]}")

        finally:
            if os.path.exists(local_dir):
                shutil.rmtree(local_dir, ignore_errors=True)
