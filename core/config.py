"""Shared configuration, Telethon client, database paths, logging, and runtime state."""
import os
import re
import sys
import json
import time
import logging
from logging.handlers import RotatingFileHandler
from telethon import TelegramClient

from stickers.snatcher import StickerSnatcher
from admins.chat_memory import ChatMemoryStore

# Project root (parent of core/)
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# --- [CONFIG] ---
API_ID = int(os.getenv("API_ID") or 0)
API_HASH = os.getenv("API_HASH", "")
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
_default_bot_id = int(BOT_TOKEN.split(":")[0]) if ":" in BOT_TOKEN else 0
BOT_ID = int(os.getenv("BOT_ID") or str(_default_bot_id))
BOT_USERNAME = (os.getenv("BOT_USERNAME", "Plendes_bot") or "Plendes_bot").lstrip("@").strip() or "Plendes_bot"
BOT_MENTION_RE = rf"(?:@{re.escape(BOT_USERNAME)})?"

def cmd_pat(cmd_expr: str, args_expr: str = r"\s*", prefixes: str = "/!") -> re.Pattern:
    """
    Build a strict, case-insensitive command regex bound ONLY to this bot's username.
    Matches /cmd, !cmd, /cmd@<BOT_USERNAME> (any case), and strictly rejects
    /cmd@AnotherBot or prefix collisions like /helpme, /banner, /drawing, /quote.
    """
    return re.compile(rf"^[{re.escape(prefixes)}]{cmd_expr}{BOT_MENTION_RE}{args_expr}$", re.I)

KNOWN_BOT_COMMANDS = frozenset({
    "start", "help", "chatowner", "askowner", "tanyaowner", "contactowner",
    "stopchat", "endchat", "ping", "update", "restart",
    "changelog", "changelogs", "whatsnew", "list", "ann",
    "addsu", "rmsu", "bl", "unbl", "perm", "permlist",
    "statusai", "setstyle", "vidset", "draw", "msc",
    "aigv", "aigm", "asupopt", "asupan", "ban", "info",
    "praytime", "stats", "mirror", "snatch", "stwa", "tele2wa", "t2wa", "qu",
    "racing", "f1", "motogp",
    "filter", "stopall", "stop", "filters",
    "save", "get", "notes", "clear", "notereply", "notesreply",
    "welcome", "setwelcome", "resetwelcome", "verify",
    "dl", "download", "unduh",
})

OWNER_ID = int(os.getenv("OWNER_ID") or 0)
OWNER_IDS = {OWNER_ID} if OWNER_ID else set()
for _extra_raw in (os.getenv("SECOND_OWNER_ID", ""), os.getenv("OWNER_IDS", "")):
    for _tok in _extra_raw.split(","):
        _tok = _tok.strip()
        if _tok.isdigit():
            OWNER_IDS.add(int(_tok))


def is_owner_user(user_id) -> bool:
    if not user_id:
        return False
    try:
        return int(user_id) in OWNER_IDS
    except (ValueError, TypeError):
        return False
sticker_snatcher = StickerSnatcher(bot_token=BOT_TOKEN, bot_username=BOT_USERNAME)

_raw_gemini_keys = os.getenv("GEMINI_KEYS", "")
GEMINI_KEYS = [k.strip() for k in _raw_gemini_keys.split(",") if k.strip()]

MODEL_NAME = os.getenv("MODEL_NAME", "gemini-3.5-flash-lite")

# --- [ MIRROR (Gofile) ] ---
GOFILE_TOKEN = os.getenv("GOFILE_TOKEN", "")

# --- [ DATABASE & CACHE ] --- 
BASE_PATH = os.getenv("BASE_PATH") or _PROJECT_ROOT
IMAGE_DIR = f"{BASE_PATH}/google"
DBBOT = f"{BASE_PATH}/dbbot/"
DB_STYLES = f"{DBBOT}db_user/user_styles.json"
DB_HISTORY = f"{DBBOT}db_user/ai_history.json"
DB_FILE = f"{DBBOT}db_chat/database_chat.json"
UPDATE_STATE_FILE = f"{DBBOT}session/update_state.txt"
CHANGELOG_FILE = f"{BASE_PATH}/CHANGELOG.md"
PENDING_CHANGELOG_FILE = f"{DBBOT}session/pending_changelog.txt"
LAST_CHANGELOG_HASH_FILE = f"{DBBOT}session/last_changelog.hash"
DB_SETTINGS = f"{DBBOT}db_user/user_settings.json"
DB_SPECIAL = f"{DBBOT}db_user/special_users.json"
DB_BLACKLIST = f"{DBBOT}db_user/blacklist.json"
DB_ASUPAN = f"{DBBOT}db_user/user_asupan.json"
DB_ASUPAN_POOL = f"{DBBOT}db_user/asupan_pool.json"
ASUPAN_SESSIONS = {}
DB_PRAYER = f"{DBBOT}db_prayers/prayer_settings.json"
DB_NOTES = f"{DBBOT}db_chat/group_notes.json"
DB_RULES = f"{DBBOT}db_chat/group_rules.json"
DB_FILTERS = f"{DBBOT}db_chat/group_filters.json"
DB_WELCOME = f"{DBBOT}db_chat/group_welcome.json"
DB_VERIFY_SETTINGS = f"{DBBOT}db_chat/verify_settings.json"
DB_VERIFY_PENDING = f"{DBBOT}db_chat/verify_pending.json"
DB_CACHE_DOWNLOAD = f"{DBBOT}db_user/cache_download.json"
DB_KNOWN_CHATS = f"{DBBOT}db_user/known_chats.json"
DB_CHAT_SESSIONS = f"{DBBOT}db_user/chat_sessions.json"
DB_GROUP_PERMS = f"{DBBOT}db_chat/group_permissions.json"
chat_memory = ChatMemoryStore(f"{DBBOT}db_chat/chat_memory.db")
bl_notified_users = set()
relay_msg_map_u2o = {}  
relay_msg_map_o2u = {}  

LOG_DIR = f"{BASE_PATH}/dbbot/logs"
os.makedirs(LOG_DIR, exist_ok=True)

class DynamicStdoutStream:
    """Stream wrapper yang selalu merujuk ke sys.stdout aktif (agar kompatibel dengan patch_stdout prompt_toolkit)."""
    def write(self, s):
        return sys.stdout.write(s)
    def flush(self):
        return sys.stdout.flush()
    def isatty(self):
        return getattr(sys.stdout, 'isatty', lambda: False)()

_console_handler = logging.StreamHandler(DynamicStdoutStream())
_console_handler.setLevel(logging.ERROR)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - [%(name)s:%(funcName)s:%(lineno)d] - %(message)s",
    handlers=[
        _console_handler,
        RotatingFileHandler(f"{LOG_DIR}/bot.log", maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
    ]
)
logger = logging.getLogger(__name__)

if not os.path.exists(IMAGE_DIR): os.makedirs(IMAGE_DIR)
if not os.path.exists(DBBOT): os.makedirs(DBBOT)

user_downloading = {}
user_searches = {} 
user_msc_queries = {}

def get_yt_cookies_args():
    cookie_file = f"{DBBOT}cookies/cookies.txt"
    if os.path.exists(cookie_file) and os.path.getsize(cookie_file) > 0:
        return ["--cookies", cookie_file]
    return []

app = TelegramClient(f"{DBBOT}session/bot_session", API_ID, API_HASH).start(bot_token=BOT_TOKEN)

active_ai_msgs = {} 
ai_session = None

start_time = time.time()

# Load known_chats once as single shared dict across terminal, stats, and general modules
known_chats = {}
if os.path.exists(DB_KNOWN_CHATS):
    try:
        with open(DB_KNOWN_CHATS, "r", encoding="utf-8") as _kf:
            _kd = json.load(_kf)
            if isinstance(_kd, dict):
                known_chats.update(_kd)
    except Exception as _ke:
        logger.error(f"Gagal load known_chats: {_ke}")
