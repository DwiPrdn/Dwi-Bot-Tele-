"""FLUX AI image generation (/draw) with prompt enhancement."""
import io
import os
import json
import html
import time
import random
import asyncio
import urllib.parse
import aiohttp
from typing import Optional, Tuple
from telethon import events

try:
    from PIL import Image
except ImportError:
    Image = None

from core.config import GEMINI_KEYS, cmd_pat, logger

async def _enhance_draw_prompt(raw_prompt: str) -> str:
    """Translate/enhance short or non-English prompts into rich visual English prompts via Gemini 3.x (Groq fallback)."""
    sys_msg = (
        "You are an expert AI image prompt engineer. Translate (if non-English) and expand the user's request "
        "into a single vivid English image-generation prompt (max 55 words) keeping every key element, subject, "
        "setting, and mood, plus crisp lighting and composition details. Output ONLY the prompt text, no quotes."
    )
    timeout = aiohttp.ClientTimeout(total=6)

    # 1. Try Gemini 3.x models
    keys = [k for k in GEMINI_KEYS if k and k.strip()]
    if keys:
        payload = {
            "contents": [{"role": "user", "parts": [{"text": raw_prompt}]}],
            "systemInstruction": {"parts": [{"text": sys_msg}]},
            "generationConfig": {"temperature": 0.6, "maxOutputTokens": 120},
        }
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                for model in ("gemini-3.1-flash-lite", "gemini-3.5-flash", "gemini-3-flash-preview", "gemini-3.8-flash"):
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={keys[0]}"
                    async with session.post(url, json=payload) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            txt = (
                                data.get("candidates", [{}])[0]
                                .get("content", {})
                                .get("parts", [{}])[0]
                                .get("text", "")
                                .strip()
                            )
                            if txt and len(txt) >= 12:
                                return txt
        except Exception:
            pass

    # 2. Fast Groq fallback (if valid GROQ_KEY is configured)
    groq_key = (os.getenv("GROQ_KEY") or "").strip()
    groq_model = (os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile").strip()
    if groq_key:
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                    json={
                        "model": groq_model,
                        "messages": [
                            {"role": "system", "content": sys_msg},
                            {"role": "user", "content": raw_prompt},
                        ],
                        "temperature": 0.6,
                        "max_tokens": 120,
                    },
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        txt = (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
                        if txt and len(txt) >= 12:
                            return txt
        except Exception:
            pass

    # 3. Ultra-reliable Google Translate auto->en fallback so Indonesian/non-English prompts always match FLUX accurately
    try:
        q = urllib.parse.quote(raw_prompt)
        gt_url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=en&dt=t&q={q}"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
            async with session.get(gt_url) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    if isinstance(data, list) and data and isinstance(data[0], list):
                        translated = "".join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]).strip()
                        if translated:
                            return f"{translated}, highly detailed, crisp lighting, sharp focus, masterpiece quality"
    except Exception:
        pass

    return raw_prompt


async def _generate_flux_image(prompt: str) -> Optional[Tuple[bytes, str]]:
    """Generate 1024x1024 watermark-free image via FLUX.1 public Gradio Spaces with Pollinations fallback."""
    headers = {"User-Agent": "PlendesBot/2.0"}
    hf_token = (os.getenv("HF_TOKEN") or "").strip()
    if hf_token:
        headers["Authorization"] = f"Bearer {hf_token}"

    flux_spaces = [
        ("https://black-forest-labs-flux-1-schnell.hf.space", [prompt, 0, True, 1024, 1024, 4], "FLUX.1-schnell"),
        ("https://evalstate-flux1-schnell.hf.space", [prompt, 0, True, 1024, 1024, 4], "FLUX.1-schnell"),
        ("https://multimodalart-flux-1-merged.hf.space", [prompt, 0, True, 1024, 1024, 3.5, 8], "FLUX.1-merged"),
    ]
    for base, data_args, label in flux_spaces:
        try:
            timeout = aiohttp.ClientTimeout(total=45)
            async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
                async with session.post(f"{base}/gradio_api/call/infer", json={"data": data_args}) as resp:
                    if resp.status != 200:
                        continue
                    j = await resp.json()
                    event_id = j.get("event_id")
                    if not event_id:
                        continue
                    async with session.get(f"{base}/gradio_api/call/infer/{event_id}") as sse_resp:
                        sse_text = await sse_resp.text()
                        if "event: error" in sse_text:
                            continue
                        data_lines = [ln[5:].strip() for ln in sse_text.splitlines() if ln.startswith("data:")]
                        for dl in reversed(data_lines):
                            try:
                                parsed = json.loads(dl)
                                if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
                                    file_url = parsed[0].get("url")
                                    if file_url:
                                        async with session.get(file_url) as img_resp:
                                            if img_resp.status == 200:
                                                raw = await img_resp.read()
                                                if len(raw) > 5000:
                                                    return raw, label
                            except Exception:
                                continue
        except Exception as e:
            logger.warning(f"[cmd_draw] {label} ({base}) failed: {e}")

    # 2. Fallback: Pollinations (browser UA + multi-model fallback + PIL validation)
    import io
    from PIL import Image
    poll_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    encoded = urllib.parse.quote(prompt[:400])
    poll_variants = [
        (f"https://image.pollinations.ai/prompt/{encoded}?model=flux&width=1024&height=1024&nologo=true&seed={random.randint(1, 999999)}", "Pollinations FLUX"),
        (f"https://image.pollinations.ai/prompt/{encoded}?width=1024&height=1024&nologo=true&seed={random.randint(1, 999999)}", "Pollinations"),
        (f"https://image.pollinations.ai/prompt/{encoded}?model=turbo&width=768&height=768&nologo=true&seed={random.randint(1, 999999)}", "Pollinations Turbo"),
    ]
    for url, p_label in poll_variants:
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=35), headers=poll_headers) as session:
                async with session.get(url) as resp:
                    ct = (resp.headers.get("Content-Type") or "").lower()
                    if resp.status == 200 and ct.startswith("image/"):
                        raw = await resp.read()
                        if len(raw) > 5000:
                            try:
                                with Image.open(io.BytesIO(raw)) as _chk:
                                    _chk.verify()
                                return raw, p_label
                            except Exception:
                                continue
        except Exception as e:
            logger.warning(f"[cmd_draw] {p_label} fallback error: {e}")

    return None

def register_draw(app):
    @app.on(events.NewMessage(pattern=cmd_pat("draw", r"(?:\s+([\s\S]*))?")))
    async def cmd_draw(event):
        prompt = (event.pattern_match.group(1) or "").strip()
        if not prompt:
            return await event.reply("🖼️ Mau gambar apa? Contoh: <code>/draw kucing astronot di bulan</code>", parse_mode='html')

        msg = await event.reply("🎨 <code>Sedang menggambar dengan FLUX HD...</code>", parse_mode='html')
        try:
            enhanced = await _enhance_draw_prompt(prompt)
            result = await _generate_flux_image(enhanced)
            if not result:
                return await msg.edit("❌ Gagal render gambar (server generator sedang sibuk). Coba lagi sebentar ya!")

            raw_bytes, engine_name = result
            # Convert to crisp high-quality JPEG so Telegram renders as Photo (not Document)
            out_bio = io.BytesIO()
            out_bio.name = "draw_hd.jpg"
            try:
                with Image.open(io.BytesIO(raw_bytes)) as im:
                    im.convert("RGB").save(out_bio, format="JPEG", quality=95, subsampling=0, optimize=True)
                out_bio.seek(0)
            except Exception:
                out_bio = io.BytesIO(raw_bytes)
                out_bio.name = "draw_hd.jpg"

            caption = f"🎨 <b>Prompt:</b> {html.escape(prompt)}\n<i>⚡ Engine: {engine_name} • 1024×1024</i>"
            await app.send_file(event.chat_id, file=out_bio, caption=caption, parse_mode='html', force_document=False)
            await msg.delete()
        except Exception as e:
            logger.error(f"Gagal render gambar: {e}", exc_info=True)
            await msg.edit(f"❌ Gagal render gambar: <code>{html.escape(str(e)[:120])}</code>", parse_mode='html')
