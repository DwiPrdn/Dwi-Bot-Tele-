"""Live 1-on-1 owner support chat (/chatowner, /stopchat, mirror relay)."""
import re
import html
import time
from datetime import datetime
from telethon import events, Button

from core.config import (
    OWNER_ID,
    DB_CHAT_SESSIONS,
    relay_msg_map_u2o,
    relay_msg_map_o2u,
    cmd_pat,
    is_owner_user,
    logger,
)
from core.db import load_db, save_db

def register_chatowner(app):
    @app.on(events.NewMessage(pattern=cmd_pat("(chatowner|askowner|tanyaowner|contactowner)")))
    async def cmd_chatowner(event):
        if not event.is_private:
            return await event.reply("⚠️ Perintah ini cuma bisa dipakai di Private Chat (PC) dengan bot ya!")

        uid = event.sender_id
        if uid == OWNER_ID:
            return await event.reply("👑 Kamu adalah Owner bot ini! Perintah ini untuk pengguna lain yang ingin mengobrol denganmu.")

        sessions = load_db(DB_CHAT_SESSIONS, default_type=dict)
        active_user = sessions.get("active_user")
        pending_requests = sessions.get("pending_requests", {})

        if active_user == uid:
            return await event.reply(
                "💬 <b>Sesi Obrolan Sedang Aktif!</b>\n\n"
                "Semua pesan teks, media, atau stiker yang kamu kirim saat ini langsung terkirim ke Owner.\n"
                "Gunakan <code>/stopchat</code> untuk menghentikan obrolan.",
                parse_mode='html'
            )

        if str(uid) in pending_requests:
            return await event.reply(
                "⏳ <b>Menunggu Konfirmasi Owner</b>\n\n"
                "Permintaan chat kamu sebelumnya masih menunggu respon dari Owner. Mohon bersabar ya!\n"
                "Gunakan <code>/stopchat</code> jika ingin membatalkan permintaan.",
                parse_mode='html'
            )

        if active_user and active_user != uid:
            return await event.reply(
                "⏳ <b>Owner Sedang Sibuk</b>\n\n"
                "Saat ini Owner sedang dalam sesi obrolan dengan pengguna lain. Silakan coba lagi beberapa saat lagi ya!",
                parse_mode='html'
            )

        sender = await event.get_sender()
        first_name = getattr(sender, 'first_name', '') or 'Pengguna'
        last_name = getattr(sender, 'last_name', '') or ''
        full_name = f"{first_name} {last_name}".strip()
        username = getattr(sender, 'username', '') or ''

        pending_requests[str(uid)] = {
            "user_name": full_name,
            "username": username,
            "time": time.time()
        }
        sessions["pending_requests"] = pending_requests
        save_db(DB_CHAT_SESSIONS, sessions)

        await event.reply(
            "📨 <b>Permintaan Chat Terkirim ke Owner!</b>\n\n"
            "Pesan yang kamu kirim saat ini akan terkirim ke Owner setelah disetujui.\n"
            "Gunakan <code>/stopchat</code> untuk membatalkan atau menghentikan chat dengan Owner.\n\n"
            "⏳ <i>Mohon tunggu persetujuan dari Owner...</i>",
            parse_mode='html'
        )

        user_link = f"<a href='tg://user?id={uid}'>{html.escape(full_name)}</a>"
        u_info = f"@{username}" if username else "Tidak ada username"
        owner_text = (
            "🔔 <b>PERMINTAAN CHAT BARU DARI USER!</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>User:</b> {user_link}\n"
            f"🆔 <b>ID:</b> <code>{uid}</code>\n"
            f"🌐 <b>Username:</b> {u_info}\n"
            f"⏰ <b>Waktu:</b> <code>{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</code>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "User ini ingin mengobrol denganmu melalui bot.\n"
            "Apakah kamu ingin menerima obrolan ini?"
        )
        buttons = [
            [
                Button.inline("✅ Terima Chat", data=f"co_acc:{uid}"),
                Button.inline("❌ Tolak", data=f"co_rej:{uid}")
            ]
        ]
        try:
            await app.send_message(OWNER_ID, owner_text, parse_mode='html', buttons=buttons)
        except Exception as e:
            logger.error(f"Gagal mengirim notif chatowner ke owner: {e}")
    @app.on(events.CallbackQuery(pattern=r'^co_(acc|rej|end):(\d+)'))
    async def cb_chatowner(event):
        if event.sender_id != OWNER_ID:
            return await event.answer("⛔ Cuma Owner yang bisa menekan tombol ini!", alert=True)

        action = event.pattern_match.group(1).decode() if isinstance(event.pattern_match.group(1), bytes) else event.pattern_match.group(1)
        target_uid = int(event.pattern_match.group(2))

        sessions = load_db(DB_CHAT_SESSIONS, default_type=dict)
        active_user = sessions.get("active_user")
        pending_requests = sessions.get("pending_requests", {})

        if action == "acc":
            if active_user and active_user != target_uid:
                return await event.answer("⚠️ Masih ada sesi chat yang aktif dengan user lain! Selesaikan dulu dengan /stopchat.", alert=True)

            pending_requests.pop(str(target_uid), None)
            sessions["active_user"] = target_uid
            sessions["pending_requests"] = pending_requests
            save_db(DB_CHAT_SESSIONS, sessions)

            try:
                target_entity = await app.get_entity(target_uid)
                t_name = getattr(target_entity, 'first_name', str(target_uid))
            except Exception:
                t_name = str(target_uid)

            await event.edit(
                f"✅ <b>Obrolan Diterima!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>Terhubung dengan:</b> {html.escape(t_name)} (<code>{target_uid}</code>)\n\n"
                f"💬 Sekarang bot akan me-mirror apa saja yang kamu kirim:\n"
                f"• Kirim pesan teks biasa atau media untuk mengirim langsung ke user.\n"
                f"• Reply pesan spesifik dari bot untuk membalas pesan user tersebut.\n"
                f"• Ketik <code>/stopchat</code> atau klik tombol di bawah untuk mengakhiri sesi.",
                parse_mode='html',
                buttons=[[Button.inline("🔴 Akhiri Chat", data=f"co_end:{target_uid}")]]
            )

            try:
                await app.send_message(
                    target_uid,
                    "🎉 <b>Permintaan Chat Diterima oleh Owner!</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━\n"
                    "Sekarang kamu sudah terhubung langsung dengan Owner.\n"
                    "Semua pesan teks, media (foto/video/suara/dokumen), atau stiker yang kamu kirim di sini akan otomatis diteruskan ke Owner!\n\n"
                    "💡 <i>Gunakan</i> <code>/stopchat</code> <i>kapan saja untuk mengakhiri sesi obrolan.</i>",
                    parse_mode='html'
                )
            except Exception as e:
                logger.error(f"Gagal mengirim notif terima ke user {target_uid}: {e}")

            await event.answer("Sesi chat berhasil dimulai!")

        elif action == "rej":
            pending_requests.pop(str(target_uid), None)
            sessions["pending_requests"] = pending_requests
            save_db(DB_CHAT_SESSIONS, sessions)

            await event.edit(f"❌ <b>Permintaan chat dari ID <code>{target_uid}</code> telah ditolak.</b>", parse_mode='html')

            try:
                await app.send_message(
                    target_uid,
                    "❌ <b>Permintaan Chat Ditolak</b>\n\n"
                    "Maaf, Owner sedang sibuk atau belum dapat menerima obrolan saat ini.\n"
                    "Silakan coba lagi di lain kesempatan ya!",
                    parse_mode='html'
                )
            except Exception as e:
                logger.error(f"Gagal mengirim notif tolak ke user {target_uid}: {e}")

            await event.answer("Permintaan ditolak.")

        elif action == "end":
            if sessions.get("active_user") == target_uid:
                sessions["active_user"] = None
                save_db(DB_CHAT_SESSIONS, sessions)

                await event.edit(f"🔴 <b>Sesi chat dengan ID <code>{target_uid}</code> telah diakhiri.</b>", parse_mode='html')

                try:
                    await app.send_message(
                        target_uid,
                        "🔴 <b>Sesi Obrolan Telah Diakhiri oleh Owner.</b>\n\n"
                        "Terima kasih telah menghubungi Owner! Gunakan <code>/chatowner</code> jika ingin mengobrol kembali di lain waktu.",
                        parse_mode='html'
                    )
                except Exception as e:
                    logger.error(f"Gagal mengirim notif akhiri ke user {target_uid}: {e}")

                await event.answer("Sesi chat diakhiri.")
            else:
                await event.answer("Sesi chat ini sudah tidak aktif.", alert=True)
    @app.on(events.NewMessage(pattern=cmd_pat("(stopchat|endchat)")))
    async def cmd_stopchat(event):
        if not event.is_private:
            return
        uid = event.sender_id
        sessions = load_db(DB_CHAT_SESSIONS, default_type=dict)
        active_user = sessions.get("active_user")
        pending_requests = sessions.get("pending_requests", {})

        if str(uid) in pending_requests:
            pending_requests.pop(str(uid), None)
            sessions["pending_requests"] = pending_requests
            save_db(DB_CHAT_SESSIONS, sessions)
            return await event.reply("✅ Permintaan chat dengan Owner telah dibatalkan.")

        if uid == OWNER_ID:
            if not active_user:
                return await event.reply("ℹ️ Tidak ada sesi chat yang sedang aktif saat ini.")
            target_uid = active_user
            sessions["active_user"] = None
            save_db(DB_CHAT_SESSIONS, sessions)

            await event.reply(f"🔴 Sesi chat dengan ID <code>{target_uid}</code> telah kamu akhiri.", parse_mode='html')
            try:
                await app.send_message(
                    target_uid,
                    "🔴 <b>Sesi Obrolan Telah Diakhiri oleh Owner.</b>\n\n"
                    "Terima kasih telah menghubungi Owner! Gunakan <code>/chatowner</code> jika ingin mengobrol kembali di lain waktu.",
                    parse_mode='html'
                )
            except Exception:
                pass
            return

        if active_user == uid:
            sessions["active_user"] = None
            save_db(DB_CHAT_SESSIONS, sessions)

            await event.reply(
                "🔴 <b>Sesi chat telah dihentikan.</b>\n\n"
                "Terima kasih telah mengobrol dengan Owner! Gunakan <code>/chatowner</code> jika ingin mengobrol kembali.",
                parse_mode='html'
            )
            try:
                sender = await event.get_sender()
                u_name = getattr(sender, 'first_name', str(uid))
                await app.send_message(
                    OWNER_ID,
                    f"🔴 <b>Sesi chat telah diakhiri oleh user:</b> {html.escape(u_name)} (<code>{uid}</code>).",
                    parse_mode='html'
                )
            except Exception:
                pass
            return

        await event.reply("ℹ️ Kamu sedang tidak dalam sesi chat dengan Owner. Gunakan <code>/chatowner</code> untuk memulai.", parse_mode='html')
    @app.on(events.NewMessage(func=lambda e: e.is_private))
    async def chatowner_mirror_relay(event):
        sessions = load_db(DB_CHAT_SESSIONS, default_type=dict)
        active_user = sessions.get("active_user")
        if not active_user:
            return

        uid = event.sender_id

        if uid == active_user:
            text_raw = (event.raw_text or "").strip()
            if cmd_pat("(stopchat|endchat)").match(text_raw):
                return

            replied = await event.get_reply_message() if event.is_reply else None
            reply_to_owner = relay_msg_map_u2o.get(replied.id) if replied else None

            sender = await event.get_sender()
            uname = getattr(sender, 'first_name', str(uid))

            try:
                if getattr(event, 'sticker', None):
                    sent = await app.send_file(OWNER_ID, file=event.media, reply_to=reply_to_owner)
                elif event.media:
                    caption = f"👤 <b>[{html.escape(uname)}]:</b> {html.escape(event.text)}" if event.text else f"👤 <b>[{html.escape(uname)}]</b>"
                    sent = await app.send_file(OWNER_ID, file=event.media, caption=caption, parse_mode='html', reply_to=reply_to_owner)
                else:
                    msg_text = f"👤 <b>[{html.escape(uname)}]:</b>\n{html.escape(event.text)}"
                    sent = await app.send_message(OWNER_ID, msg_text, parse_mode='html', reply_to=reply_to_owner)

                if sent:
                    relay_msg_map_u2o[event.id] = sent.id
                    relay_msg_map_o2u[sent.id] = event.id
            except Exception as e:
                logger.error(f"Gagal meneruskan pesan dari user ke owner: {e}")

            raise events.StopPropagation

        elif uid == OWNER_ID:
            text_raw = (event.raw_text or "").strip()
            if text_raw.startswith(('/', '.', '!')):
                first_word = text_raw.split()[0].lower()
                if first_word in ["/stopchat", "/endchat", ".stopchat", ".endchat"]:
                    return  
                return  

            replied = await event.get_reply_message() if event.is_reply else None
            reply_to_user = relay_msg_map_o2u.get(replied.id) if replied else None

            try:
                if getattr(event, 'sticker', None):
                    sent = await app.send_file(active_user, file=event.media, reply_to=reply_to_user)
                elif event.media:
                    sent = await app.send_file(active_user, file=event.media, caption=event.text or None, reply_to=reply_to_user)
                else:
                    sent = await app.send_message(active_user, event.text, reply_to=reply_to_user, parse_mode=None)

                if sent:
                    relay_msg_map_o2u[event.id] = sent.id
                    relay_msg_map_u2o[sent.id] = event.id
            except Exception as e:
                logger.error(f"Gagal meneruskan pesan dari owner ke user: {e}")
                await event.reply(f"❌ Gagal meneruskan ke user: `{e}`")

            raise events.StopPropagation
