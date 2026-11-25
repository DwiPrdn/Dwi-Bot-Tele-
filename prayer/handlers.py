"""Prayer time schedule (/praytime) and automatic reminder scheduler."""
import os
import time
import asyncio
import urllib.parse
import aiohttp
from datetime import datetime
from telethon import events, Button

from core.config import (
    app,
    BOT_ID,
    DBBOT,
    DB_PRAYER,
    cmd_pat,
    logger,
)
from core.db import load_db, save_db
from core.permissions import is_user_admin

def _extract_aladhan_coords(meta):
    """Ambil koordinat akurat dari response Aladhan (hindari placeholder dummy 8.8888888, 7.7777777)."""
    try:
        lat_f = float(meta.get("latitude", 0))
        lon_f = float(meta.get("longitude", 0))
        if abs(lat_f - 8.8888888) < 0.001 and abs(lon_f - 7.7777777) < 0.001:
            loc = (meta.get("method") or {}).get("location") or {}
            if "latitude" in loc and "longitude" in loc:
                return f"{float(loc['latitude']):.5f}", f"{float(loc['longitude']):.5f}"
            return None, None
        return f"{lat_f:.5f}", f"{lon_f:.5f}"
    except Exception:
        return None, None


def buat_tampilan_jadwal(city, res_data):
    timings = res_data["data"]["timings"]
    meta = res_data["data"]["meta"]

    lat, lon = _extract_aladhan_coords(meta)
    coord_line = f"🌐 **Kordinat:** `{lat}, {lon}`\n" if (lat and lon) else ""
    timezone = meta.get("timezone", "UTC")
    method_name = meta.get("method", {}).get("name", "Standard")

    text = (
        f"🕌 **JADWAL SHALAT & DATA GEOLOKASI** 🕌\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📍 **Wilayah :** `{city.upper()}`\n"
        f"{coord_line}"
        f"⏳ **Timezone:** `{timezone}`\n"
        f"🧮 **Metode  :** `{method_name}`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🌅 **Subuh   :** `{timings['Fajr']}`\n"
        f"☀️ **Dzuhur  :** `{timings['Dhuhr']}`\n"
        f"🌗 **Ashar   :** `{timings['Asr']}`\n"
        f"🌆 **Maghrib :** `{timings['Maghrib']}`\n"
        f"🌌 **Isya    :** `{timings['Isha']}`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📢 Sistem Auto-Adzan Aktif untuk grup/chat ini! 🫡"
    )
    return text

async def prayer_reminder_loop():
    from datetime import datetime, timezone, timedelta
    try:
        from zoneinfo import ZoneInfo
    except ImportError:
        ZoneInfo = None

    await asyncio.sleep(10)
    logger.info("⚡ Background Task Pengingat Adzan Aktif & Akurat!")
    
    while True:
        try:
            db = load_db(DB_PRAYER)
            for chat_id, settings in list(db.items()):
                city = settings.get("city")
                lang = settings.get("lang", "id")
                last_notified = settings.get("last_notified", {})
                tz_str = settings.get("timezone", "Asia/Jakarta")
                
                if not city or "Belum Diatur" in city:
                    continue
                
                tz = None
                if ZoneInfo is not None:
                    try:
                        tz = ZoneInfo(tz_str)
                    except Exception:
                        try:
                            tz = ZoneInfo("Asia/Jakarta")
                        except Exception:
                            tz = None
                
                if tz is None:
                    tz = timezone(timedelta(hours=7))
                
                timings = settings.get("timings", {})
                if not timings:
                    continue
                    
                now_local = datetime.now(tz)
                now_str = now_local.strftime("%H:%M")
                today_str = now_local.strftime("%Y-%m-%d")
                
                if "date" not in settings or settings["date"] != today_str:
                    url = f"https://api.aladhan.com/v1/timingsByAddress?address={urllib.parse.quote(city)}"
                    async with aiohttp.ClientSession() as session:
                        async with session.get(url) as resp:
                            if resp.status == 200:
                                res_data = await resp.json()
                                settings["timings"] = res_data["data"]["timings"]
                                settings["timezone"] = res_data["data"]["meta"].get("timezone", "Asia/Jakarta")
                                settings["date"] = today_str
                                db[chat_id] = settings
                                save_db(DB_PRAYER, db)
                                timings = res_data["data"]["timings"] 
                
                sholat_utama = {
                    "Fajr": "SUBUH",
                    "Dhuhr": "DZUHUR",
                    "Asr": "ASHAR",
                    "Maghrib": "MAGHRIB",
                    "Isha": "ISYA"
                }
                
                for key, name in sholat_utama.items():
                    pray_time = timings.get(key)
                    
                    if pray_time == now_str:
                        if last_notified.get(key) != today_str:
                            if lang == "id":
                                text_notif = (
                                    f"🔔 **WAKTU SHALAT BERKUMANDANG!** 🕌\n\n"
                                    f"Saat ini telah masuk waktu sholat **{name}** "
                                    f"untuk wilayah `{city.upper()}` dan sekitarnya.\n\n"
                                    "Selamat menunaikan ibadah shalat, Ngab! Yuk cabut ambil wudhu dulu! 🫡"
                                )
                            else:
                                text_notif = (
                                    f"🔔 **PRAYER TIME ALERT!** 🕌\n\n"
                                    f"It is now time for **{name}** prayer "
                                    f"in `{city.upper()}` and surrounding areas.\n\n"
                                    "Let's take a short break to perform your prayer. 🫡"
                                )
                            foto_lokal=  f"{DBBOT}db_prayers/IMG_20260617_213612_555.jpg"
                            try:
                                if "last_msg_id" in settings:
                                    try:
                                        await app.delete_messages(int(chat_id), settings["last_msg_id"])
                                    except Exception as e:
                                        logger.warning(f"Ga bisa ngehapus pesan adzan lama: {e}", exc_info=True)

                                sent_msg = None
                                if os.path.exists(foto_lokal):
                                    sent_msg = await app.send_message(
                                        int(chat_id),
                                        text_notif,
                                        file=foto_lokal,
                                        parse_mode='md'
                                    )
                                else:
                                    logger.warning(f"⚠️ File {foto_lokal} gak ketemu! Mengirim notif teks saja.")
                                    sent_msg = await app.send_message(
                                        int(chat_id),
                                        text_notif,
                                        parse_mode='md'
                                    )
                                    
                                db[chat_id]["last_notified"][key] = today_str
                                if sent_msg:
                                    db[chat_id]["last_msg_id"] = sent_msg.id
                                save_db(DB_PRAYER, db)
                            except Exception as e:
                                logger.error(f"Gagal kirim adzan ke {chat_id}: {e}", exc_info=True)
                                
        except Exception as e:
            logger.error(f"Error pada loop adzan: {e}", exc_info=True)
            
        await asyncio.sleep(30)

def register_prayer(app):
    @app.on(events.NewMessage(pattern=cmd_pat("praytime", r"(?:\s+([\s\S]*))?")))
    async def cmd_praytime(event):
        chat_id = event.chat_id
        user_id = event.sender_id
        city_arg = (event.pattern_match.group(1) or "").strip()
        db = load_db(DB_PRAYER)

        current_data = db.get(str(chat_id), {})
        current_city = current_data.get("city", "Belum Diatur ⚠️")
        current_lang = current_data.get("lang", "id")

        is_group = event.is_group
        admin_status = await is_user_admin(app, chat_id, user_id) if is_group else True

        # Direct city lookup when user passes `/praytime <kota>`
        if city_arg:
            status = await event.reply(f"⏳ `Mengecek jadwal shalat untuk {city_arg}...`", parse_mode='md')
            url = f"https://api.aladhan.com/v1/timingsByAddress?address={urllib.parse.quote(city_arg)}"
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as session:
                    async with session.get(url) as resp:
                        if resp.status == 200:
                            res_data = await resp.json()
                            if admin_status:
                                db[str(chat_id)] = {
                                    "city": city_arg,
                                    "lang": current_lang,
                                    "timings": res_data["data"]["timings"],
                                    "timezone": res_data["data"]["meta"].get("timezone", "Asia/Jakarta"),
                                    "date": datetime.now().strftime("%Y-%m-%d"),
                                    "last_notified": {}
                                }
                                save_db(DB_PRAYER, db)
                            text_jadwal = buat_tampilan_jadwal(city_arg, res_data)
                            return await status.edit(text_jadwal, parse_mode='md')
                        else:
                            return await status.edit(f"❌ Kota `{city_arg}` tidak ditemukan di API Aladhan.", parse_mode='md')
            except Exception as e:
                return await status.edit(f"❌ Gagal mengambil jadwal shalat: `{str(e)[:80]}`", parse_mode='md')

        if not admin_status:
            if current_city == "Belum Diatur ⚠️":
                return await event.reply("⚠️ _Wilayah adzan belum diatur oleh Admin di grup ini._", parse_mode='md')

            status = await event.reply("⏳ `Mengecek jadwal shalat...`", parse_mode='md')
            url = f"https://api.aladhan.com/v1/timingsByAddress?address={urllib.parse.quote(current_city)}"

            async with aiohttp.ClientSession() as session:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        res_data = await resp.json()
                        timings = res_data["data"]["timings"]
                        meta = res_data["data"]["meta"]

                        try:
                            lat = f"{float(meta.get('latitude', 0)):.5f}"
                            lon = f"{float(meta.get('longitude', 0)):.5f}"
                        except:
                            lat = str(meta.get("latitude", "Tidak diketahui"))
                            lon = str(meta.get("longitude", "Tidak diketahui"))

                        timezone = meta.get("timezone", "UTC")
                        method_name = meta.get("method", {}).get("name", "Standard")

                        text_member = (
                            f"🕌 **JADWAL SHALAT & DATA GEOLOKASI** 🕌\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"📍 **Wilayah :** `{current_city.upper()}`\n"
                            f"🌐 **Kordinat:** `{lat}, {lon}`\n"
                            f"⏳ **Timezone:** `{timezone}`\n"
                            f"🧮 **Metode  :** `{method_name}`\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"🌅 **Subuh   :** `{timings['Fajr']}`\n"
                            f"☀️ **Dzuhur  :** `{timings['Dhuhr']}`\n"
                            f"🌗 **Ashar   :** `{timings['Asr']}`\n"
                            f"🌆 **Maghrib :** `{timings['Maghrib']}`\n"
                            f"🌌 **Isya    :** `{timings['Isha']}`\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"⚠️ Hanya Admin Grup yang dapat mengatur atau mengubah wilayah jadwal shalat."
                        )
                        return await status.edit(text_member, parse_mode='md')
                    else:
                        return await status.edit("❌ Gagal mengambil data dari server API Aladhan.", parse_mode='md')

        text_admin = (
            "🕌 **SISTEM PENGINGAT WAKTU SHALAT GLOBAL**\n\n"
            f"📍 **Wilayah Saat Ini:** `{current_city.upper()}`\n"
            f"🌐 **Bahasa Notifikasi:** `{current_lang.upper()}`\n\n"
            "👉 **Cara Atur Kota Bebas:**\n"
            "Silakan **REPLY/BALAS pesan ini** lalu ketik nama kota lu di mana saja seluruh dunia! (Contoh: `Jakarta`, `London`, `Makkah`)\n\n"
            "Atau bisa klik tombol shortcut kota populer di bawah:"
        )

        buttons = [
            [
                Button.inline("🇮🇩 Jakarta", data=b"setpray_Jakarta"),
                Button.inline("🇮🇩 Semarang", data=b"setpray_Semarang"),
                Button.inline("🇮🇩 Surabaya", data=b"setpray_Surabaya")
            ],
            [
                Button.inline("🌐 Bahasa: Indo", data=b"praylang_id"),
                Button.inline("🌐 Language: Eng", data=b"praylang_en")
            ]
        ]
        await event.reply(text_admin, buttons=buttons, parse_mode='md')
    @app.on(events.CallbackQuery(pattern=b"^(setpray_|praylang_)"))
    async def cb_prayer_settings(event):
        chat_id = event.chat_id
        user_id = event.sender_id

        is_group = event.is_group
        admin_status = await is_user_admin(app, chat_id, user_id) if is_group else True

        if not admin_status:
            return await event.answer("⚠️ Maaf Ngab, cuma Admin yang bisa ngubah setingan ini!", alert=True)

        callback_data = event.data.decode()
        db = load_db(DB_PRAYER)

        if str(chat_id) not in db:
            db[str(chat_id)] = {"city": "Belum Diatur", "lang": "id", "last_notified": {}}

        if callback_data.startswith("setpray_"):
            city = callback_data.replace("setpray_", "")
            url = f"https://api.aladhan.com/v1/timingsByAddress?address={urllib.parse.quote(city)}"
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        res_data = await resp.json()

                        db[str(chat_id)] = {
                            "city": city,
                            "lang": db.get(str(chat_id), {}).get("lang", "id"),
                            "timings": res_data["data"]["timings"],
                            "timezone": res_data["data"]["meta"].get("timezone", "Asia/Jakarta"),
                            "date": datetime.now().strftime("%Y-%m-%d"),
                            "last_notified": {}
                        }
                        save_db(DB_PRAYER, db)

                        text_jadwal = buat_tampilan_jadwal(city, res_data)
                        await event.edit(text_jadwal, parse_mode='md')
                        return
                    else:
                        await event.answer("❌ Gagal mengambil data!", alert=True)
                        return

        elif callback_data.startswith("praylang_"):
            lang = callback_data.replace("praylang_", "")
            db[str(chat_id)]["lang"] = lang
            save_db(DB_PRAYER, db)
            await event.answer(f"✅ Bahasa berhasil diubah ke {lang.upper()}!", alert=True)

        current_data = db.get(str(chat_id), {})
        current_city = current_data.get("city", "Belum Diatur")
        current_lang = current_data.get("lang", "id")

        text = (
            "🕌 **SISTEM PENGINGAT WAKTU SHALAT GLOBAL**\n\n"
            f"📍 **Wilayah Saat Ini:** `{current_city.upper()}`\n"
            f"🌐 **Bahasa Notifikasi:** `{current_lang.upper()}`\n\n"
            "👉 **Cara Atur Kota Bebas:**\n"
            "Silakan **REPLY/BALAS pesan ini** lalu ketik nama kota lu di mana saja seluruh dunia!\n\n"
            "Atau bisa klik tombol shortcut kota populer di bawah:"
        )
        buttons = [
            [
                Button.inline("🇮🇩 Jakarta", data=b"setpray_Jakarta"),
                Button.inline("🇮🇩 Semarang", data=b"setpray_Semarang"),
                Button.inline("🇮🇩 Surabaya", data=b"setpray_Surabaya")
            ],
            [
                Button.inline("🌐 Bahasa: Indo", data=b"praylang_id"),
                Button.inline("🌐 Language: Eng", data=b"praylang_en")
            ]
        ]
        try: await event.edit(text, buttons=buttons, parse_mode='md')
        except: pass
    @app.on(events.NewMessage())
    async def handle_prayer_city_reply(event):
        if not event.is_reply or not event.text: return
        replied = await event.get_reply_message()

        if replied and replied.sender_id == BOT_ID and "SISTEM PENGINGAT WAKTU SHALAT" in replied.text:

            is_group = event.is_group
            admin_status = await is_user_admin(app, event.chat_id, event.sender_id) if is_group else True

            if not admin_status:
                return await event.reply("⚠️ Akses ditolak! Hanya Admin Grup yang bisa mengatur nama kota.")

            city = event.text.strip()
            chat_id = event.chat_id

            status = await event.reply("⏳ `Menghubungkan ke Geolocation Server...`", parse_mode='md')

            url = f"https://api.aladhan.com/v1/timingsByAddress?address={urllib.parse.quote(city)}"
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        res_data = await resp.json()

                        db = load_db(DB_PRAYER)
                        db[str(chat_id)] = {
                            "city": city,
                            "lang": db.get(str(chat_id), {}).get("lang", "id"),
                            "timings": res_data["data"]["timings"],
                            "date": datetime.now().strftime("%Y-%m-%d"),
                            "last_notified": {}
                        }
                        save_db(DB_PRAYER, db)

                        text_jadwal = buat_tampilan_jadwal(city, res_data)
                        await status.edit(text_jadwal, parse_mode='md')
                    else:
                        await status.edit("❌ **Kota tidak ditemukan!** Pastikan ejaan nama kota sedunia bener (Contoh: `Tokyo`, `Cairo`, `Bandung`).")
