"""Restart notification and automatic CHANGELOG.md diff publisher."""
import os
import json
import time
import hashlib
import asyncio
from typing import Optional

from core.config import (
    app,
    UPDATE_STATE_FILE,
    CHANGELOG_FILE,
    PENDING_CHANGELOG_FILE,
    LAST_CHANGELOG_HASH_FILE,
    logger,
)

def get_latest_changelog_for_restart() -> Optional[str]:
    """Mengambil changelog pembaruan fitur baru untuk ditampilkan saat restart."""
    if os.path.exists(PENDING_CHANGELOG_FILE):
        try:
            with open(PENDING_CHANGELOG_FILE, "r", encoding="utf-8") as f:
                changelog = f.read().strip()
            try: os.remove(PENDING_CHANGELOG_FILE)
            except Exception: pass

            if os.path.exists(CHANGELOG_FILE):
                try:
                    with open(CHANGELOG_FILE, "rb") as cf:
                        chash = hashlib.sha256(cf.read()).hexdigest()
                    with open(LAST_CHANGELOG_HASH_FILE, "w", encoding="utf-8") as hf:
                        hf.write(chash)
                except Exception: pass

            if changelog:
                return changelog
        except Exception as e:
            logger.warning(f"Error reading PENDING_CHANGELOG_FILE: {e}")

    if os.path.exists(CHANGELOG_FILE):
        try:
            with open(CHANGELOG_FILE, "rb") as cf:
                content_bytes = cf.read()
            current_hash = hashlib.sha256(content_bytes).hexdigest()

            last_hash = ""
            if os.path.exists(LAST_CHANGELOG_HASH_FILE):
                with open(LAST_CHANGELOG_HASH_FILE, "r", encoding="utf-8") as hf:
                    last_hash = hf.read().strip()

            if current_hash != last_hash:
                with open(LAST_CHANGELOG_HASH_FILE, "w", encoding="utf-8") as hf:
                    hf.write(current_hash)

                content_text = content_bytes.decode("utf-8", errors="ignore")
                lines = content_text.splitlines()
                latest_section = []
                started = False
                for line in lines:
                    if line.startswith("## "):
                        if not started:
                            started = True
                            latest_section.append(line)
                        else:
                            break
                    elif started:
                        latest_section.append(line)
                if latest_section:
                    return "\n".join(latest_section).strip()
        except Exception as e:
            logger.warning(f"Error checking CHANGELOG_FILE hash: {e}")

    return None


async def check_restart_notification():
    """Mengecek apakah bot baru saja direstart via /restart, lalu mengirim notifikasi sukses dan changelog."""
    if not os.path.exists(UPDATE_STATE_FILE):
        return

    try:
        content = ""
        with open(UPDATE_STATE_FILE, "r") as f:
            content = f.read().strip()

        try:
            os.remove(UPDATE_STATE_FILE)
        except Exception:
            pass

        if not content:
            return

        await asyncio.sleep(2)

        chat_id = None
        msg_id = None
        elapsed_str = ""

        if content.startswith("{"):
            try:
                data = json.loads(content)
                chat_id = data.get("chat_id")
                msg_id = data.get("message_id")
                if "time" in data:
                    diff = time.time() - float(data["time"])
                    elapsed_str = f" dalam `{diff:.2f}s`"
            except Exception:
                pass
        else:
            try:
                chat_id = int(content)
            except Exception:
                pass

        if not chat_id:
            return

        base_text = f"✅ **Restarted Successfully!**\nBot sudah aktif kembali{elapsed_str} dan siap digunakan."
        changelog = get_latest_changelog_for_restart()
        if changelog:
            full_text = f"{base_text}\n\n📢 **Changelog Pembaruan Fitur:**\n━━━━━━━━━━━━━━━━━━━━\n{changelog}"
        else:
            full_text = base_text

        if msg_id:
            try:
                msg = await app.get_messages(chat_id, ids=msg_id)
                if msg:
                    if len(full_text) <= 4000:
                        await msg.edit(full_text, parse_mode='md')
                    else:
                        await msg.edit(base_text, parse_mode='md')
                        await app.send_message(chat_id, f"📢 **Changelog Pembaruan Fitur:**\n━━━━━━━━━━━━━━━━━━━━\n{changelog}", parse_mode='md')
                    return
            except Exception as e:
                logger.warning(f"Gagal edit pesan restart: {e}")

        if len(full_text) <= 4000:
            await app.send_message(chat_id, full_text, parse_mode='md')
        else:
            await app.send_message(chat_id, base_text, parse_mode='md')
            await app.send_message(chat_id, f"📢 **Changelog Pembaruan Fitur:**\n━━━━━━━━━━━━━━━━━━━━\n{changelog}", parse_mode='md')
    except Exception as e:
        logger.error(f"[check_restart_notification] Error: {e}", exc_info=True)
