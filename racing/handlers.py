"""F1 & MotoGP leaderboard handlers (/racing, /f1, /motogp)."""
import os
import html
import asyncio
from typing import Optional, Tuple
from telethon import events, Button

from core.config import (
    BOT_USERNAME,
    DBBOT,
    cmd_pat,
    logger,
)
from racing.racing_service import RacingService
from racing.renderer import render_racing_card

def get_racing_buttons(active_key: str):
    """
    Menyusun tombol pilihan seri balapan (Formula 1 & MotoGP)
    mencakup Klasemen, Race, Qualifying, Sprint, dan Free Practice.
    """
    # F1 Standings & Race
    f1_d = "• 🏎️ F1 Drivers •" if active_key == "f1_drivers" else "🏎️ F1 Drivers"
    f1_c = "• 🏎️ F1 Teams •" if active_key == "f1_constructors" else "🏎️ F1 Teams"
    f1_r = "• 🏁 F1 Race •" if active_key in ["f1_race", "f1_last"] else "🏁 F1 Race"

    # F1 Sessions
    f1_q = "• ⏱️ F1 Quali •" if active_key == "f1_qualifying" else "⏱️ F1 Quali"
    f1_sp = "• ⚡ F1 Sprint •" if active_key == "f1_sprint" else "⚡ F1 Sprint"
    f1_fp = "• 🛠️ F1 Practice •" if active_key == "f1_practice" else "🛠️ F1 Practice"

    # MotoGP Standings & Race
    mgp_r = "• 🏍️ MotoGP Riders •" if active_key == "motogp_riders" else "🏍️ MotoGP Riders"
    mgp_rc = "• 🏁 MotoGP Race •" if active_key in ["motogp_race", "motogp_last"] else "🏁 MotoGP Race"
    mgp_sp = "• ⚡ MotoGP Sprint •" if active_key == "motogp_sprint" else "⚡ MotoGP Sprint"

    # MotoGP Sessions
    mgp_q = "• ⏱️ MotoGP Quali •" if active_key == "motogp_qualifying" else "⏱️ MotoGP Quali"
    mgp_fp = "• 🛠️ MotoGP Practice •" if active_key == "motogp_practice" else "🛠️ MotoGP Practice"

    return [
        [
            Button.inline(f1_d, data=b"racing:f1_drivers"),
            Button.inline(f1_c, data=b"racing:f1_constructors"),
            Button.inline(f1_r, data=b"racing:f1_race")
        ],
        [
            Button.inline(f1_q, data=b"racing:f1_qualifying"),
            Button.inline(f1_sp, data=b"racing:f1_sprint"),
            Button.inline(f1_fp, data=b"racing:f1_practice")
        ],
        [
            Button.inline(mgp_r, data=b"racing:motogp_riders"),
            Button.inline(mgp_rc, data=b"racing:motogp_race"),
            Button.inline(mgp_sp, data=b"racing:motogp_sprint")
        ],
        [
            Button.inline(mgp_q, data=b"racing:motogp_qualifying"),
            Button.inline(mgp_fp, data=b"racing:motogp_practice")
        ],
        [
            Button.inline("🔄 Refresh Data", data=f"racing:{active_key}".encode("utf-8"))
        ]
    ]


async def fetch_and_render_racing(source_key: str) -> Tuple[Optional[str], Optional[dict]]:
    """
    Mengambil data racing dan me-render broadcast card image resmi
    dengan foto pembalap pemenang dan layout broadcast TV.
    """
    data = None
    if source_key == "f1_drivers":
        data = await RacingService.get_f1_driver_standings()
    elif source_key == "f1_constructors":
        data = await RacingService.get_f1_constructor_standings()
    elif source_key in ["f1_race", "f1_last"]:
        data = await RacingService.get_f1_last_results()
    elif source_key == "f1_qualifying":
        data = await RacingService.get_f1_qualifying_results()
    elif source_key == "f1_sprint":
        data = await RacingService.get_f1_sprint_results()
    elif source_key == "f1_practice":
        data = await RacingService.get_f1_practice_results()
    elif source_key == "motogp_riders":
        data = await RacingService.get_motogp_standings()
    elif source_key in ["motogp_race", "motogp_last"]:
        data = await RacingService.get_motogp_session_results("RAC")
    elif source_key == "motogp_sprint":
        data = await RacingService.get_motogp_session_results("SPR")
    elif source_key == "motogp_qualifying":
        data = await RacingService.get_motogp_session_results("Q")
    elif source_key == "motogp_practice":
        data = await RacingService.get_motogp_session_results("FP")

    if not data or not data.get("items"):
        return None, None

    img_path = render_racing_card(data)
    return img_path, data

def register_racing(app):
    @app.on(events.NewMessage(pattern=cmd_pat("racing", r"(?:\s+([\s\S]*))?")))
    async def cmd_racing(event):
        """
        Perintah utama /racing untuk menampilkan klasemen dan hasil sesi balapan
        (Formula 1 & MotoGP: Race, Qualifying, Sprint, Free Practice).
        """
        arg = (event.pattern_match.group(1) or "").strip().lower()
        source_key = "f1_drivers"

        if "moto" in arg or "mgp" in arg:
            if "sprint" in arg:
                source_key = "motogp_sprint"
            elif any(w in arg for w in ["quali", "q1", "q2"]):
                source_key = "motogp_qualifying"
            elif any(w in arg for w in ["fp", "practice", "latihan"]):
                source_key = "motogp_practice"
            elif any(w in arg for w in ["race", "result", "hasil", "last"]):
                source_key = "motogp_race"
            else:
                source_key = "motogp_riders"
        else:
            if "team" in arg or "constructor" in arg:
                source_key = "f1_constructors"
            elif "sprint" in arg:
                source_key = "f1_sprint"
            elif any(w in arg for w in ["quali", "q1", "q2", "q3"]):
                source_key = "f1_qualifying"
            elif any(w in arg for w in ["practice", "fp", "fp1", "fp2", "fp3", "latihan"]):
                source_key = "f1_practice"
            elif any(w in arg for w in ["race", "result", "hasil", "last"]):
                source_key = "f1_race"

        status_msg = await event.reply("⏱️ `Mengambil data balapan & render siaran...`", parse_mode='md')
        img_path, data = await fetch_and_render_racing(source_key)

        if not img_path or not data:
            await status_msg.edit("❌ Gagal memuat data balapan. Silakan coba beberapa saat lagi.", parse_mode='md')
            return

        caption = (
            f"🏎️ <b>{html.escape(str(data.get('title') or ''))}</b>\n"
            f"📊 <b>{html.escape(str(data.get('subtitle') or ''))}</b>\n\n"
            f"<i>Gunakan tombol di bawah untuk mengganti sesi balapan atau seri secara instan.</i>\n"
            f"🏁 <i>Powered by TeleBot Racing Hub • @{BOT_USERNAME}</i>"
        )
        buttons = get_racing_buttons(source_key)

        try:
            await app.send_file(
                event.chat_id,
                file=img_path,
                caption=caption,
                buttons=buttons,
                parse_mode='html'
            )
            await status_msg.delete()
        except Exception as e:
            logger.error(f"[cmd_racing] Error sending graphic: {e}", exc_info=True)
        finally:
            if img_path and os.path.exists(img_path):
                try:
                    os.remove(img_path)
                except Exception:
                    pass
    @app.on(events.NewMessage(pattern=cmd_pat("f1", r"(?:\s+([\s\S]*))?")))
    async def cmd_f1(event):
        """Shortcut /f1 untuk langsung membuka Formula 1."""
        arg = (event.pattern_match.group(1) or "").strip().lower()
        source_key = "f1_drivers"

        if "team" in arg or "constructor" in arg:
            source_key = "f1_constructors"
        elif "sprint" in arg:
            source_key = "f1_sprint"
        elif any(w in arg for w in ["quali", "q1", "q2", "q3"]):
            source_key = "f1_qualifying"
        elif any(w in arg for w in ["practice", "fp", "fp1", "fp2", "fp3", "latihan"]):
            source_key = "f1_practice"
        elif any(w in arg for w in ["race", "result", "hasil", "last"]):
            source_key = "f1_race"

        status_msg = await event.reply("🏎️ `Rendering siaran Formula 1...`", parse_mode='md')
        img_path, data = await fetch_and_render_racing(source_key)

        if not img_path or not data:
            await status_msg.edit("❌ Gagal memuat data Formula 1.", parse_mode='md')
            return

        caption = (
            f"🏎️ <b>{html.escape(str(data.get('title') or ''))}</b>\n"
            f"📊 <b>{html.escape(str(data.get('subtitle') or ''))}</b>\n\n"
            f"🏁 <i>Powered by TeleBot Racing Hub • @{BOT_USERNAME}</i>"
        )
        buttons = get_racing_buttons(source_key)

        try:
            await app.send_file(
                event.chat_id,
                file=img_path,
                caption=caption,
                buttons=buttons,
                parse_mode='html'
            )
            await status_msg.delete()
        except Exception as e:
            logger.error(f"[cmd_f1] Error sending graphic: {e}", exc_info=True)
        finally:
            if img_path and os.path.exists(img_path):
                try:
                    os.remove(img_path)
                except Exception:
                    pass
    @app.on(events.NewMessage(pattern=cmd_pat("motogp", r"(?:\s+([\s\S]*))?")))
    async def cmd_motogp(event):
        """Shortcut /motogp untuk langsung membuka MotoGP."""
        arg = (event.pattern_match.group(1) or "").strip().lower()
        source_key = "motogp_riders"

        if "sprint" in arg:
            source_key = "motogp_sprint"
        elif any(w in arg for w in ["quali", "q1", "q2"]):
            source_key = "motogp_qualifying"
        elif any(w in arg for w in ["fp", "practice", "latihan"]):
            source_key = "motogp_practice"
        elif any(w in arg for w in ["race", "result", "hasil", "last"]):
            source_key = "motogp_race"

        status_msg = await event.reply("🏍️ `Rendering siaran MotoGP...`", parse_mode='md')
        img_path, data = await fetch_and_render_racing(source_key)

        if not img_path or not data:
            await status_msg.edit("❌ Gagal memuat data MotoGP.", parse_mode='md')
            return

        caption = (
            f"🏍️ <b>{html.escape(str(data.get('title') or ''))}</b>\n"
            f"📊 <b>{html.escape(str(data.get('subtitle') or ''))}</b>\n\n"
            f"🏁 <i>Powered by TeleBot Racing Hub • @{BOT_USERNAME}</i>"
        )
        buttons = get_racing_buttons(source_key)

        try:
            await app.send_file(
                event.chat_id,
                file=img_path,
                caption=caption,
                buttons=buttons,
                parse_mode='html'
            )
            await status_msg.delete()
        except Exception as e:
            logger.error(f"[cmd_motogp] Error sending graphic: {e}", exc_info=True)
        finally:
            if img_path and os.path.exists(img_path):
                try:
                    os.remove(img_path)
                except Exception:
                    pass
    @app.on(events.CallbackQuery(pattern=r"^racing:(f1_drivers|f1_constructors|f1_race|f1_last|f1_qualifying|f1_sprint|f1_practice|motogp_riders|motogp_race|motogp_last|motogp_sprint|motogp_qualifying|motogp_practice)$"))
    async def cb_racing_switch(event):
        """Callback switch untuk mengganti tampilan siaran racing secara instan."""
        source_key = event.pattern_match.group(1).decode('utf-8')
        await event.answer("⏱️ Memperbarui siaran balapan...", alert=False)

        img_path, data = await fetch_and_render_racing(source_key)
        if not img_path or not data:
            await event.answer("❌ Gagal memperbarui data.", alert=True)
            return

        caption = (
            f"🏎️ <b>{html.escape(str(data.get('title') or ''))}</b>\n"
            f"📊 <b>{html.escape(str(data.get('subtitle') or ''))}</b>\n\n"
            f"<i>Gunakan tombol di bawah untuk mengganti sesi balapan atau seri secara instan.</i>\n"
            f"🏁 <i>Powered by TeleBot Racing Hub • @{BOT_USERNAME}</i>"
        )
        buttons = get_racing_buttons(source_key)

        try:
            chat_id = event.chat_id
            await app.send_file(
                chat_id,
                file=img_path,
                caption=caption,
                buttons=buttons,
                parse_mode='html'
            )
            await event.delete()
        except Exception as e:
            logger.error(f"[cb_racing_switch] Error: {e}", exc_info=True)
        finally:
            if img_path and os.path.exists(img_path):
                try:
                    os.remove(img_path)
                except Exception:
                    pass
