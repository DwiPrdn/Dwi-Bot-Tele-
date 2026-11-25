"""Database JSON read/write helpers and cookie path resolver."""
import os
import json

from core.config import (
    DBBOT,
    DB_SETTINGS,
    DB_FILE,
    logger,
)

def get_yt_cookies_args():
    cookie_file = f"{DBBOT}cookies/cookies.txt"
    if os.path.exists(cookie_file) and os.path.getsize(cookie_file) > 0:
        return ["--cookies", cookie_file]
    return []

# --- [ DB HELPERS ] ---
def load_db(p, default_type=dict):
    if os.path.exists(p):
        try:
            with open(p, 'r') as f: return json.load(f)
        except Exception as e:
            logger.error(f"load_db gagal baca '{p}': {e}", exc_info=True)
    return default_type()

def save_db(p, d):
    try:
        with open(p, 'w') as f: json.dump(d, f)
    except Exception as e:
        logger.error(f"save_db gagal nulis '{p}': {e}", exc_info=True)

def get_user_res(uid):
    settings = load_db(DB_SETTINGS)
    return str(settings.get(str(uid), "1080"))

def get_saved_chats():
    if not os.path.exists(DB_FILE): return []
    try:
        with open(DB_FILE, "r") as f: return json.load(f)
    except Exception as e:
        logger.error(f"get_saved_chats gagal baca '{DB_FILE}': {e}", exc_info=True)
        return []

def save_chat_id(chat_id):
    chats = get_saved_chats()
    if chat_id not in chats:
        chats.append(chat_id)
        try:
            with open(DB_FILE, "w") as f: json.dump(chats, f)
        except Exception as e:
            logger.error(f"save_chat_id gagal nulis '{DB_FILE}': {e}", exc_info=True)
