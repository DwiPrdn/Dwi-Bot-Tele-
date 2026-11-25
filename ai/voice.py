"""Gemini TTS voice note synthesis (/aigv)."""
import os
import re
import time
import base64
import shutil
import asyncio
import aiohttp
import edge_tts
from typing import Optional
from telethon import events
from telethon.tl.types import DocumentAttributeAudio

from core.config import (
    GEMINI_KEYS,
    DBBOT,
    DB_STYLES,
    DB_HISTORY,
    active_ai_msgs,
    cmd_pat,
    logger,
)
from core.db import load_db, save_db
from core.formatting import clean_for_voice
from ai.persona import CORE_PERSONA, DEFAULT_STYLE, _build_ai_system_prompt
from ai.gemini import call_gemini, get_image_b64, upload_to_gemini_file_api, delete_gemini_file

async def _synthesize_gemini_tts_ogg(text: str, out_ogg: str, is_female: bool = False) -> Optional[int]:
    """Generate natural voice note via Gemini 3.x TTS -> ffmpeg Opus OGG. Returns duration in seconds."""
    keys = [k for k in GEMINI_KEYS if k and k.strip()]
    if not keys:
        return None
    voice_name = "Aoede" if is_female else "Puck"
    tts_models = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-3.1-flash-tts-preview")
    payload = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice_name}
                }
            }
        }
    }
    raw_audio = None
    mime_type = ""
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        for model in tts_models:
            for key in keys:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
                try:
                    async with session.post(url, json=payload) as resp:
                        if resp.status != 200:
                            continue
                        data = await resp.json()
                        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                        aud_part = next((p for p in parts if "inlineData" in p), None)
                        if aud_part and aud_part["inlineData"].get("data"):
                            raw_audio = base64.b64decode(aud_part["inlineData"]["data"])
                            mime_type = (aud_part["inlineData"].get("mimeType") or "").lower()
                            break
                except Exception as e:
                    logger.warning(f"[GeminiTTS] {model} error: {e}")
            if raw_audio:
                break

    if not raw_audio:
        return None

    tmp_in = out_ogg + (".pcm" if "pcm" in mime_type or "l16" in mime_type else ".wav")
    try:
        with open(tmp_in, "wb") as f:
            f.write(raw_audio)
        if tmp_in.endswith(".pcm"):
            cmd = ["ffmpeg", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", tmp_in, "-c:a", "libopus", "-b:a", "48k", "-vbr", "on", "-application", "voip", out_ogg]
        else:
            cmd = ["ffmpeg", "-y", "-i", tmp_in, "-c:a", "libopus", "-b:a", "48k", "-vbr", "on", "-application", "voip", out_ogg]
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        _, stderr = await proc.communicate()
        if proc.returncode != 0 or not os.path.exists(out_ogg):
            logger.warning(f"[GeminiTTS] ffmpeg failed: {stderr.decode(errors='ignore')[:200]}")
            return None
        # Probe duration
        dur = 0
        try:
            p2 = await asyncio.create_subprocess_exec(
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", out_ogg,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
            )
            out_d, _ = await p2.communicate()
            dur = max(1, int(round(float(out_d.decode().strip()))))
        except Exception:
            dur = 3
        return dur
    finally:
        if os.path.exists(tmp_in):
            try: os.remove(tmp_in)
            except Exception: pass

def register_voice(app):
    @app.on(events.NewMessage(pattern=cmd_pat("aigv", r"(?:\s+([\s\S]*))?")))
    async def aigv_handler(event):
        uid = str(event.sender_id)
        prompt = event.pattern_match.group(1)
        prompt = prompt.strip() if prompt else ""

        image_b64, mime_type, local_file = await get_image_b64(event)
        if not prompt and (image_b64 or local_file): prompt = "Tolong jelasin ini dong bro"
        elif not prompt: return await event.reply("🗣️ Mau nanya apa buat di-voice-in?")

        msg = await event.reply("🎙️ `Mikir sambil rekaman...` ", parse_mode='md')

        styles = load_db(DB_STYLES)
        custom_style = styles.get(uid, DEFAULT_STYLE)

        voice_instruction = f"{CORE_PERSONA}\n\nKEPRIBADIAN KAMU: {custom_style}.\nPENTING: Jawaban ini akan diubah jadi Suara (Voice Note). JAWAB MURNI TEKS LISAN. DILARANG KERAS MENGGUNAKAN EMOJI, BINTANG (*), HASHTAG, ATAU SIMBOL APAPUN. Tulis layaknya naskah orang lagi ngomong langsung."

        file_uri, uploaded_file_name, uploaded_key = None, None, None
        file_name = os.path.join(DBBOT, f"voice_{event.id}.ogg")
        try:
            if local_file:
                file_uri, uploaded_file_name, uploaded_key = await upload_to_gemini_file_api(local_file, mime_type)

            style_lower = custom_style.lower()
            is_explicit_male = any(k in style_lower for k in ["gavin", "cowok", "cowo", "pria", "laki", "bro", "maskulin", "abg cowo", "mas"])
            is_female = (not is_explicit_male) and any(k in style_lower for k in ["alya", "cewek", "cewe", "wanita", "perempuan", "gadis", "imut", "imoet", "cantik", "mama", "waifu", "wibu"])
            voice_model = "id-ID-GadisNeural" if is_female else "id-ID-ArdiNeural"

            response = await call_gemini([{"role": "user", "parts": [{"text": prompt}]}], voice_instruction, image_b64=image_b64, mime_type=mime_type, file_uri=file_uri)
            clean_res = clean_for_voice(response)

            # Primary: Gemini 3.x native TTS -> Opus OGG; Fallback: edge-tts
            dur_sec = await _synthesize_gemini_tts_ogg(clean_res, file_name, is_female=is_female)
            if dur_sec is None:
                communicate = edge_tts.Communicate(clean_res, voice_model, rate="+15%")
                await communicate.save(file_name)
                dur_sec = 0

            from telethon.tl.types import DocumentAttributeAudio
            attrs = [DocumentAttributeAudio(duration=dur_sec, voice=True)] if dur_sec > 0 else None
            await app.send_file(event.chat_id, file=file_name, voice_note=True, attributes=attrs)
            await msg.delete()
            if os.path.exists(file_name):
                os.remove(file_name)

            active_ai_msgs[event.id] = {"uid": event.sender_id, "is_groq": False}
        except Exception as e:
            logger.error(f"Error Voice: {e}", exc_info=True)
            try: await msg.edit(f"❌ Error Voice: `{str(e)[:100]}`")
            except: pass
        finally:
            if os.path.exists(file_name):
                try: os.remove(file_name)
                except Exception: pass
            if local_file and os.path.exists(local_file):
                try: os.remove(local_file)
                except Exception: pass
            if uploaded_file_name and uploaded_key:
                asyncio.create_task(delete_gemini_file(uploaded_file_name, uploaded_key))
