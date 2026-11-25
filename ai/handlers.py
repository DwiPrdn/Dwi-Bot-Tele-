"""Gemini chat handlers: /aigm and natural reply/mention handler."""
import os
import re
import html
import time
import asyncio
from telethon import events
from telethon.tl.types import DocumentAttributeSticker

from core.config import (
    BOT_ID,
    BOT_USERNAME,
    DB_STYLES,
    DB_HISTORY,
    active_ai_msgs,
    chat_memory,
    cmd_pat,
    logger,
)
from core.db import load_db, save_db
from core.permissions import check_group_permission
from core.formatting import (
    format_ai_response_to_html,
    send_split_reply,
    split_html_message,
)
from ai.persona import _build_ai_system_prompt
from ai.gemini import (
    call_gemini,
    call_gemini_stream,
    get_image_b64,
    upload_to_gemini_file_api,
    delete_gemini_file,
)

def register_ai_chat(app):
    @app.on(events.NewMessage(pattern=cmd_pat("aigm", r"(?:\s+([\s\S]*))?")))
    async def cmd_aigm(event):
        prompt = event.pattern_match.group(1)
        prompt = prompt.strip() if prompt else ""

        has_media = bool(event.photo or event.document or getattr(event, 'video', None) or getattr(event, 'gif', None) or getattr(event, 'video_note', None))
        if not prompt and not has_media and not event.is_reply:
            return await event.reply("❌ Kasih pertanyaan atau reply gambar/video Ngab!")

        msg = await event.reply("🔄 `Lagi mikir Ngab...`", parse_mode='md')

        image_b64, mime_type, local_file = await get_image_b64(event, status_msg=msg)

        reply_msg = await event.get_reply_message() if event.is_reply else None
        target_msg = event if (event.photo or event.document) else reply_msg
        is_sticker = False
        sticker_emoji = ""
        if target_msg:
            is_sticker = bool(getattr(target_msg, 'sticker', None))
            if not is_sticker and getattr(target_msg, 'document', None):
                is_sticker = any(isinstance(a, DocumentAttributeSticker) for a in getattr(target_msg.document, 'attributes', []))
            if is_sticker:
                sticker_emoji = getattr(target_msg.file, 'emoji', '') or ""
                if not sticker_emoji and target_msg.document:
                    for a in getattr(target_msg.document, 'attributes', []):
                        if isinstance(a, DocumentAttributeSticker):
                            sticker_emoji = getattr(a, 'alt', '') or ""
                            break

        if is_sticker and image_b64 == "TGS_UNSUPPORTED":
            image_b64 = None
            mime_type = None
        elif image_b64 == "TOO_LARGE":
            return await msg.edit("❌ Ukuran media kegedean Ngab! Maksimal 2GB.")
        elif image_b64 == "TGS_UNSUPPORTED":
            return await msg.edit("❌ Stiker ini formatnya animasi lama (.tgs). Gemini cuma bisa baca stiker video (.webm) atau media biasa.")

        if not prompt and not image_b64 and not local_file and not is_sticker:
            return await msg.edit("❌ Kasih pertanyaan atau reply gambar/video Ngab!")

        file_uri, uploaded_file_name, uploaded_key = None, None, None
        uid = str(event.sender_id)

        try:
            if local_file and not is_sticker:
                try:
                    await msg.edit("☁️ `Mengunggah video ke server AI...`", parse_mode='md')
                except Exception:
                    pass
                file_uri, uploaded_file_name, uploaded_key = await upload_to_gemini_file_api(local_file, mime_type, status_msg=msg)
                if not file_uri:
                    return await msg.edit("❌ Gagal mengunggah media ke server Gemini. Coba lagi nanti.")
                try:
                    await msg.edit("🔄 `Menganalisis video Ngab...`", parse_mode='md')
                except Exception:
                    pass

            history_db = load_db(DB_HISTORY)
            if uid not in history_db or not isinstance(history_db[uid], list):
                history_db[uid] = []

            if is_sticker and not prompt:
                emoji_info = f" ({sticker_emoji})" if sticker_emoji else ""
                user_text = (
                    f"*[PENTING: User menunjukkan reaksi emosional/ekspresi visual berikut{emoji_info}]\n"
                    "INSTRUKSI KHUSUS:\n"
                    "- Lawan bicaramu menunjukkan ekspresi/reaksi ini kepadamu.\n"
                    "- Tanggapi reaksi emosi user secara santai, akrab, dan asik untuk membuka obrolan.\n"
                    "- MUTLAK DILARANG KERAS: Jangan pernah menyebut kata 'stiker', 'meme', 'gambar', 'foto', atau mengulas fisik medianya! "
                    "Jangan bilang 'stikernya lucu', 'meme lawas', dsb. Respons langsung emosinya!*"
                )
                history_user_text = f"[Reaksi Emosi: {sticker_emoji}]" if sticker_emoji else "[Reaksi Emosi]"
            elif is_sticker and prompt:
                emoji_info = f" ({sticker_emoji})" if sticker_emoji else ""
                user_text = (
                    f"*[PENTING: User menunjukkan ekspresi reaksi{emoji_info} dan pesan: \"{prompt}\"]\n"
                    "INSTRUKSI KHUSUS:\n"
                    "- Tanggapi pesan user dan ekspresi reaksinya secara akrab dan santai layaknya teman mengobrol.\n"
                    "- MUTLAK DILARANG KERAS: Jangan sebut kata 'stiker', 'meme', 'gambar', 'foto', atau mengomentari medianya! Langsung respons pesan dan emosinya!*"
                )
                history_user_text = f"[Ekspresi: {sticker_emoji}] {prompt}" if sticker_emoji else f"[Ekspresi] {prompt}"
            else:
                user_text = prompt if prompt else ("Jelaskan video ini" if file_uri else "Jelaskan media ini")
                history_user_text = user_text

            history_db[uid].append({"role": "user", "parts": [{"text": history_user_text}]})

            if len(history_db[uid]) > 15:
                history_db[uid] = history_db[uid][-15:]

            import copy
            current_history_query = copy.deepcopy(history_db[uid])
            current_history_query[-1]["parts"] = [{"text": user_text}]

            system_prompt = await _build_ai_system_prompt(event, uid, prompt or user_text, reply_msg=reply_msg)

            jawaban = await call_gemini(current_history_query, system_prompt, image_b64=image_b64, mime_type=mime_type, file_uri=file_uri)
            jawaban_bersih = format_ai_response_to_html(jawaban)
            bot_reply = await send_split_reply(msg, event, jawaban_bersih, parse_mode='html', html_aware=True)

            history_db[uid].append({"role": "model", "parts": [{"text": jawaban}]})
            save_db(DB_HISTORY, history_db)

            if bot_reply:
                active_ai_msgs[bot_reply.id] = event.sender_id
                try:
                    chat_memory.save_message(
                        chat_id=event.chat_id,
                        msg_id=bot_reply.id,
                        sender_id=BOT_ID,
                        sender_name=f"Bot (@{BOT_USERNAME})",
                        text=jawaban,
                        reply_to_msg_id=event.id,
                    )
                except Exception:
                    pass

        except Exception as e:
            logger.error(f"Error Gemini: {e}", exc_info=True)
            history_db = load_db(DB_HISTORY)
            if uid in history_db and history_db[uid]:
                history_db[uid].pop() 
                save_db(DB_HISTORY, history_db)
            await msg.edit(f"❌ Error Gemini: {e}")
        finally:
            if local_file and os.path.exists(local_file):
                try: os.remove(local_file)
                except Exception: pass
            if uploaded_file_name and uploaded_key:
                asyncio.create_task(delete_gemini_file(uploaded_file_name, uploaded_key))
    @app.on(events.NewMessage())
    async def ai_simple_reply(event):
        if not event.is_reply: return
        replied_msg = await event.get_reply_message()

        if replied_msg and replied_msg.sender_id == BOT_ID:
            if replied_msg.id not in active_ai_msgs:
                return

            prompt = (event.text or "").strip()
            if prompt.startswith("/") or prompt.startswith("."):
                return

            owner_id = active_ai_msgs[replied_msg.id]
            if event.sender_id != owner_id:
                teks_ejekan = f"⚠️ <b>Lu sok asik bangsat</b>\nJangan nimbrung obrolan AI orang ajg."
                kocak = await event.reply(teks_ejekan, parse_mode='html')
                await asyncio.sleep(4)
                try: await kocak.delete()
                except: pass
                return

            is_sticker = bool(getattr(event, 'sticker', None))
            if not is_sticker and event.document:
                is_sticker = any(isinstance(a, DocumentAttributeSticker) for a in getattr(event.document, 'attributes', []))

            sticker_emoji = getattr(event.file, 'emoji', '') or ""
            if not sticker_emoji and event.document:
                for a in getattr(event.document, 'attributes', []):
                    if isinstance(a, DocumentAttributeSticker):
                        sticker_emoji = getattr(a, 'alt', '') or ""
                        break

            msg = await event.reply("🔄 `Lagi mikir Ngab...`", parse_mode='md')

            image_b64, mime_type, local_file = await get_image_b64(event, status_msg=msg)

            if is_sticker and image_b64 == "TGS_UNSUPPORTED":
                image_b64 = None
                mime_type = None
            elif image_b64 == "TOO_LARGE":
                return await msg.edit("❌ Ukuran media kegedean Ngab! Maksimal 2GB.")
            elif image_b64 == "TGS_UNSUPPORTED":
                return await msg.edit("❌ Format stiker ini (.tgs) ga didukung.")

            uid = str(event.sender_id)

            history_db = load_db(DB_HISTORY)
            if uid not in history_db or not isinstance(history_db[uid], list):
                history_db[uid] = []

            file_uri, uploaded_file_name, uploaded_key = None, None, None
            try:
                if local_file and not is_sticker:
                    try:
                        await msg.edit("☁️ `Mengunggah video ke server AI...`", parse_mode='md')
                    except Exception:
                        pass
                    file_uri, uploaded_file_name, uploaded_key = await upload_to_gemini_file_api(local_file, mime_type, status_msg=msg)
                    if not file_uri:
                        return await msg.edit("❌ Gagal mengunggah media ke server Gemini.")
                    try:
                        await msg.edit("🔄 `Menganalisis video Ngab...`", parse_mode='md')
                    except Exception:
                        pass

                if is_sticker:
                    if prompt:
                        history_user_text = f"[Ekspresi: {sticker_emoji}] {prompt}" if sticker_emoji else f"[Ekspresi] {prompt}"
                        gemini_turn_text = (
                            f"*[PENTING: User merespons percakapanmu dengan ekspresi reaksi ({sticker_emoji}) dan pesan: \"{prompt}\".]\n"
                            "INSTRUKSI KHUSUS:\n"
                            "- User sedang berbicara dan menunjukkan ekspresi reaksinya langsung kepadamu untuk merespons apa yang kalian bicarakan sebelumnya.\n"
                            "- Lanjutkan percakapan dengan merespons pesan dan reaksi emosi user secara santai dan natural layaknya teman mengobrol.\n"
                            "- MUTLAK DILARANG KERAS: Jangan pernah menyebut kata 'stiker', 'meme', 'gambar', 'foto', atau 'karakter'! "
                            "Jangan pernah mengomentari, menganalisis, atau mendeskripsikan medianya (misal: dilarang bilang 'stikernya lucu', 'meme lawas', 'ekspresi mukanya', dsb). "
                            "Langsung respons isi obrolan dan emosinya!*"
                        )
                    else:
                        history_user_text = f"[Reaksi Emosi: {sticker_emoji}]" if sticker_emoji else "[Reaksi Emosi]"
                        emoji_info = f" ({sticker_emoji})" if sticker_emoji else ""
                        gemini_turn_text = (
                            f"*[PENTING: User baru saja merespons apa yang kamu katakan dengan reaksi emosional/ekspresi visual terlampir{emoji_info}]\n"
                            "INSTRUKSI KHUSUS:\n"
                            "- Gambar yang terlampir adalah ekspresi reaksi lawan bicara menanggapi apa yang baru saja kamu bicarakan.\n"
                            "- Tangkap suasana hati/emosi dari ekspresi tersebut (misal: tertawa jika senang/kocak, kesal/ngambek jika marah, bingung jika heran, tersenyum jika manis, dsb) lalu lanjutkan percakapan dengan merespons emosi user tersebut secara akrab dan santai sesuai konteks topik obrolan kita saat ini.\n"
                            "- MUTLAK DILARANG KERAS: Jangan pernah menyebut kata 'stiker', 'meme', 'gambar', 'foto', atau 'karakter'! "
                            "Jangan pernah mengomentari, menganalisis, atau mendeskripsikan medianya (misal: dilarang bilang 'stikernya lucu', 'meme lawas', 'stikernya galak', 'bisa aja dapet meme', 'ekspresi mukanya', dsb)! "
                            "ANGGAP lawan bicara mengekspresikan emosi tersebut secara langsung di hadapanmu. Langsung balas emosinya dan lanjutkan alur topik obrolan!*"
                        )
                else:
                    history_user_text = prompt if prompt else ("Jelaskan video ini" if file_uri else "Jelaskan gambar ini")
                    gemini_turn_text = history_user_text

                history_db[uid].append({"role": "user", "parts": [{"text": history_user_text}]})

                if len(history_db[uid]) > 15:
                    history_db[uid] = history_db[uid][-15:]

                import copy
                current_history_query = copy.deepcopy(history_db[uid])
                current_history_query[-1]["parts"] = [{"text": gemini_turn_text}]

                system_prompt = await _build_ai_system_prompt(event, uid, prompt or history_user_text, reply_msg=replied_msg)

                jawaban = await call_gemini(current_history_query, system_prompt, image_b64=image_b64, mime_type=mime_type, file_uri=file_uri)
                jawaban_bersih = format_ai_response_to_html(jawaban)
                bot_reply = await send_split_reply(msg, event, jawaban_bersih, parse_mode='html', html_aware=True)

                history_db[uid].append({"role": "model", "parts": [{"text": jawaban}]})
                save_db(DB_HISTORY, history_db)

                if bot_reply:
                    active_ai_msgs[bot_reply.id] = event.sender_id
                    try:
                        chat_memory.save_message(
                            chat_id=event.chat_id,
                            msg_id=bot_reply.id,
                            sender_id=BOT_ID,
                            sender_name=f"Bot (@{BOT_USERNAME})",
                            text=jawaban,
                            reply_to_msg_id=event.id,
                        )
                    except Exception:
                        pass
            except Exception as e:
                logger.error(f"Error ngelanjutin AI: {e}", exc_info=True)
                history_db = load_db(DB_HISTORY)
                if uid in history_db and history_db[uid]:
                    history_db[uid].pop()
                    save_db(DB_HISTORY, history_db)
                await msg.edit(f"❌ Error ngelanjutin AI: {e}")
            finally:
                if local_file and os.path.exists(local_file):
                    try: os.remove(local_file)
                    except Exception: pass
                if uploaded_file_name and uploaded_key:
                    asyncio.create_task(delete_gemini_file(uploaded_file_name, uploaded_key))
