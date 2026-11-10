"""
stickers/quote.py

Modul pembuat sticker quotation chat ala Quotly (/qu).
Mendukung:
- Render chat tunggal maupun multiple chat bertingkat (/qu 2, /qu 3, dst.)
- Media di dalam quote (Stiker statis WebP, Stiker video WebM, animasi, & Foto)
- Supersampling 2x (Ultra High-Resolution, anti-aliasing tajam, tidak pecah/low-res)
- Font CJK Unicode lengkap (huruf Jepang/Mandarin/Latin/Simbol tidak kotak-kotak)
- Desain bubble native Telegram dark theme dengan proporsi ukuran obrolan nyata
"""

import os
import io
import math
import logging
import subprocess
from typing import Optional, List, Dict, Any
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("QuoteSticker")

# Palet warna nama pengguna resmi Telegram berdasarkan user_id
TELEGRAM_PALETTE = [
    "#fb6169",  # Red
    "#faa357",  # Orange
    "#b380ff",  # Violet
    "#6ec953",  # Green
    "#4fc3f7",  # Cyan
    "#5c9ce6",  # Blue
    "#e17076",  # Pink
]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FONT_CANDIDATES = [
    os.path.join(BASE_DIR, "fonts", "wqy-microhei.ttc"),
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _get_font(size: int = 24) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _truncate_text(draw_ctx: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int) -> str:
    """Memotong teks dengan elipsis (...) jika melebihi lebar maksimum."""
    if not text:
        return ""
    bbox = draw_ctx.textbbox((0, 0), text, font=font)
    if bbox[2] - bbox[0] <= max_w:
        return text
    curr = text
    while curr:
        candidate = curr + "..."
        b = draw_ctx.textbbox((0, 0), candidate, font=font)
        if b[2] - b[0] <= max_w:
            return candidate
        curr = curr[:-1]
    return "..."


def extract_media_image(media_bytes: Optional[bytes]) -> Optional[Image.Image]:
    """
    Mengekstrak gambar dari media bytes (Stiker WebP, PNG, JPEG, GIF,
    atau frame pertama dari stiker video WebM / video MP4 via ffmpeg).
    """
    if not media_bytes:
        return None

    # 1. Coba decode langsung dengan Pillow (WebP, PNG, JPEG, GIF)
    try:
        im = Image.open(io.BytesIO(media_bytes))
        im.load()
        return im.convert("RGBA")
    except Exception:
        pass

    # 2. Jika stiker video (WebM) atau video, ambil frame pertama via ffmpeg
    try:
        cmd = [
            "ffmpeg",
            "-y",
            "-i", "pipe:0",
            "-vframes", "1",
            "-f", "image2pipe",
            "-c:v", "png",
            "pipe:1"
        ]
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL
        )
        stdout_data, _ = proc.communicate(input=media_bytes, timeout=4)
        if stdout_data:
            im = Image.open(io.BytesIO(stdout_data))
            im.load()
            return im.convert("RGBA")
    except Exception as e:
        logger.debug(f"[extract_media_image] ffmpeg error: {e}")

    return None


def render_multi_quote_bubble(messages: List[Dict[str, Any]]) -> bytes:
    """
    Merender daftar pesan obrolan (satu atau banyak pesan sekaligus) menjadi
    stiker WebP resmi Telegram dengan supersampling 2x (Ultra Crisp HD).
    Mendukung stiker/foto di dalam pesan obrolan.
    """
    if not messages:
        raise ValueError("messages list tidak boleh kosong")

    # Supersampling factor = 2 (rendering resolusi ganda lalu di-downsample agar font dan kurva halus)
    SCALE = 2

    font_name = _get_font(28 * SCALE)
    font_text = _get_font(34 * SCALE)
    font_reply_name = _get_font(22 * SCALE)
    font_reply_text = _get_font(20 * SCALE)

    pad_x = 22 * SCALE
    pad_y = 16 * SCALE
    avatar_size = 72 * SCALE
    max_bubble_w = 440 * SCALE
    min_bubble_w = 260 * SCALE
    line_h = 44 * SCALE
    bubble_bg = "#212d3b"   # Telegram native dark theme incoming message bubble
    reply_bg = "#18222d"    # Translucent dark reply block
    text_color = "#ffffff"

    dummy_img = Image.new("RGBA", (1, 1))
    draw_d = ImageDraw.Draw(dummy_img)

    computed_bubbles = []
    max_total_w = 0

    for i, m in enumerate(messages):
        sender_name = (m.get("sender_name") or "Telegram User").strip()
        user_id = m.get("user_id", 0)
        name_color = TELEGRAM_PALETTE[abs(user_id) % len(TELEGRAM_PALETTE)]
        text = (m.get("text") or "").strip()
        reply_sender = m.get("reply_sender")
        reply_text = m.get("reply_text")

        # Ekstrak gambar media (stiker/foto) jika ada
        media_bytes = m.get("media_bytes")
        media_img = extract_media_image(media_bytes) if media_bytes else None

        # Pengelompokan pesan jika pengirim sama berurutan
        is_same = (i > 0 and messages[i - 1].get("user_id") == user_id)
        show_name = not is_same

        # Ukur nama pengirim
        name_w, name_h = 0, 0
        if show_name:
            nb = draw_d.textbbox((0, 0), sender_name, font=font_name)
            name_w = nb[2] - nb[0]
            name_h = nb[3] - nb[1]

        # Ukur balasan (reply)
        has_reply = bool(reply_sender and reply_text)
        reply_h = 58 * SCALE if has_reply else 0

        # Ukur media (stiker atau foto)
        media_w, media_h = 0, 0
        if media_img:
            mw, mh = media_img.size
            fit_side = 220 * SCALE
            s_fit = min(fit_side / mw, fit_side / mh, 1.0)
            media_w = max(10, int(mw * s_fit))
            media_h = max(10, int(mh * s_fit))

        # Wrap teks pesan utama
        words = text.split() if text else []
        lines = []
        curr = []
        line_w_limit = max_bubble_w - pad_x * 2 - 10 * SCALE
        for w in words:
            test = " ".join(curr + [w])
            bw = draw_d.textbbox((0, 0), test, font=font_text)
            if bw[2] - bw[0] <= line_w_limit:
                curr.append(w)
            else:
                if curr:
                    lines.append(" ".join(curr))
                    curr = [w]
                else:
                    lines.append(w)
                    curr = []
        if curr:
            lines.append(" ".join(curr))

        # Batasi maksimal baris jika multi-chat agar tidak terlalu panjang
        max_lines_allowed = 12 if len(messages) > 1 else 16
        if len(lines) > max_lines_allowed:
            lines = lines[:max_lines_allowed]
            lines[-1] += "..."

        text_block_h = len(lines) * line_h
        max_line_w = max([draw_d.textbbox((0, 0), l, font=font_text)[2] - draw_d.textbbox((0, 0), l, font=font_text)[0] for l in lines] or [0])

        # Hitung lebar bubble
        content_w = max(name_w, max_line_w, media_w, 140 * SCALE)
        if has_reply:
            content_w = max(content_w, 240 * SCALE)
        bubble_w = min(max_bubble_w, max(min_bubble_w, content_w + pad_x * 2 + 10 * SCALE))

        # Hitung tinggi bubble
        h_calc = pad_y
        if show_name:
            h_calc += name_h + 10 * SCALE
        if has_reply:
            h_calc += reply_h + 10 * SCALE
        if media_img:
            h_calc += media_h + (10 * SCALE if lines else 0)
        if lines:
            h_calc += text_block_h
        h_calc += pad_y + 4 * SCALE
        bubble_h = h_calc

        msg_total_w = avatar_size + 10 * SCALE + bubble_w + 14 * SCALE
        max_total_w = max(max_total_w, msg_total_w)

        computed_bubbles.append({
            "msg": m,
            "show_name": show_name,
            "name_color": name_color,
            "name_h": name_h,
            "has_reply": has_reply,
            "reply_h": reply_h,
            "media_img": media_img,
            "media_w": media_w,
            "media_h": media_h,
            "lines": lines,
            "bubble_w": bubble_w,
            "bubble_h": bubble_h,
            "is_same": is_same,
        })

    # Hitung tinggi kanvas total
    total_canvas_h = 16 * SCALE
    for cb in computed_bubbles:
        gap = 8 * SCALE if cb["is_same"] else 16 * SCALE
        total_canvas_h += cb["bubble_h"] + gap
    total_canvas_h += 16 * SCALE
    total_canvas_w = max_total_w

    canvas = Image.new("RGBA", (total_canvas_w, total_canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    cur_y = 16 * SCALE
    radius = 24 * SCALE

    for cb in computed_bubbles:
        m = cb["msg"]
        show_name = cb["show_name"]
        bubble_w = cb["bubble_w"]
        bubble_h = cb["bubble_h"]
        name_color = cb["name_color"]
        is_same = cb["is_same"]

        bx = 4 * SCALE + avatar_size + 10 * SCALE
        by = cur_y

        # Avatar pengirim (digambar jika bukan pengirim yang sama berurutan)
        if not is_same:
            av_x = 4 * SCALE
            av_y = by + bubble_h - avatar_size
            avatar_bytes = m.get("avatar_bytes")
            av_loaded = None
            if avatar_bytes:
                try:
                    raw_av = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
                    side = min(raw_av.width, raw_av.height)
                    left = (raw_av.width - side) // 2
                    top = (raw_av.height - side) // 2
                    raw_av = raw_av.crop((left, top, left + side, top + side))
                    av_loaded = raw_av.resize((avatar_size, avatar_size), Image.Resampling.LANCZOS)
                except Exception as e:
                    logger.debug(f"[QuoteSticker] Avatar load error: {e}")
                    av_loaded = None

            if not av_loaded:
                av_loaded = Image.new("RGBA", (avatar_size, avatar_size), name_color)
                av_d = ImageDraw.Draw(av_loaded)
                sender_name = (m.get("sender_name") or "User").strip()
                inits = "".join([p[0].upper() for p in sender_name.split()[:2] if p]) or "?"
                if_font = _get_font(34 * SCALE)
                ib = av_d.textbbox((0, 0), inits, font=if_font)
                av_d.text(
                    ((avatar_size - (ib[2] - ib[0])) // 2, (avatar_size - (ib[3] - ib[1])) // 2),
                    inits,
                    fill="#ffffff",
                    font=if_font
                )

            mask = Image.new("L", (avatar_size, avatar_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, avatar_size, avatar_size), fill=255)
            canvas.paste(av_loaded, (av_x, av_y), mask)

            # Ekor bubble lancip native Telegram di sudut kiri bawah
            tail_pts = [
                (bx - 8 * SCALE, by + bubble_h),
                (bx + 14 * SCALE, by + bubble_h),
                (bx, by + bubble_h - 14 * SCALE)
            ]
            draw.polygon(tail_pts, fill=bubble_bg)

        # Gambar bubble chat
        draw.rounded_rectangle((bx, by, bx + bubble_w, by + bubble_h), radius=radius, fill=bubble_bg)

        # Gambar konten di dalam bubble
        inner_y = by + pad_y - 2 * SCALE
        if show_name:
            t_name = _truncate_text(draw, m.get("sender_name", ""), font_name, bubble_w - pad_x * 2)
            draw.text((bx + pad_x, inner_y), t_name, fill=name_color, font=font_name)
            inner_y += cb["name_h"] + 10 * SCALE

        if cb["has_reply"]:
            rx = bx + pad_x
            rw = bubble_w - pad_x * 2
            rh = cb["reply_h"]
            draw.rounded_rectangle((rx, inner_y, rx + rw, inner_y + rh), radius=8 * SCALE, fill=reply_bg)
            draw.rounded_rectangle((rx, inner_y, rx + 4 * SCALE, inner_y + rh), radius=2 * SCALE, fill=name_color)
            inner_w = rw - (14 + 10) * SCALE
            r_name = _truncate_text(draw, str(m.get("reply_sender", "")), font_reply_name, inner_w)
            r_text = _truncate_text(draw, str(m.get("reply_text", "")), font_reply_text, inner_w)
            draw.text((rx + 12 * SCALE, inner_y + 6 * SCALE), r_name, fill=name_color, font=font_reply_name)
            draw.text((rx + 12 * SCALE, inner_y + 30 * SCALE), r_text, fill="#b8c7d9", font=font_reply_text)
            inner_y += rh + 10 * SCALE

        # Gambar media (stiker atau foto) jika ada
        if cb["media_img"]:
            mw, mh = cb["media_w"], cb["media_h"]
            resized_media = cb["media_img"].resize((mw, mh), Image.Resampling.LANCZOS)
            canvas.paste(resized_media, (bx + pad_x, inner_y), resized_media if resized_media.mode == "RGBA" else None)
            inner_y += mh + (10 * SCALE if cb["lines"] else 0)

        # Gambar teks pesan
        for l in cb["lines"]:
            draw.text((bx + pad_x, inner_y), l, fill=text_color, font=font_text)
            inner_y += line_h

        cur_y += bubble_h + (8 * SCALE if is_same else 16 * SCALE)

    # Downsample kanvas ke standar stiker Telegram (sisi terpanjang tepat 512px)
    max_d = max(total_canvas_w, total_canvas_h)
    s_512 = 512.0 / max_d
    new_w = int(round(total_canvas_w * s_512))
    new_h = int(round(total_canvas_h * s_512))
    if new_w % 2 != 0:
        new_w += 1
    if new_h % 2 != 0:
        new_h += 1
    new_w = min(512, max(2, new_w))
    new_h = min(512, max(2, new_h))

    final_sticker = canvas.resize((new_w, new_h), Image.Resampling.LANCZOS)

    out = io.BytesIO()
    final_sticker.save(out, format="WEBP", quality=95, method=6)
    return out.getvalue()


def render_quote_bubble(
    sender_name: str,
    text: str,
    avatar_bytes: Optional[bytes] = None,
    reply_sender: Optional[str] = None,
    reply_text: Optional[str] = None,
    time_str: str = "",
    user_id: int = 0,
    media_bytes: Optional[bytes] = None
) -> bytes:
    """
    Wrapper fungsi tunggal yang kompatibel dengan versi sebelumnya.
    """
    msg = {
        "sender_name": sender_name,
        "text": text,
        "avatar_bytes": avatar_bytes,
        "reply_sender": reply_sender,
        "reply_text": reply_text,
        "user_id": user_id,
        "media_bytes": media_bytes,
    }
    return render_multi_quote_bubble([msg])
