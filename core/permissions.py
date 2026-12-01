"""Group permission parsing, storage, and owner/admin checks."""
import os
import re
from typing import Tuple
from telethon.tl.types import ChannelParticipantsAdmins
from telethon.tl.functions.channels import GetParticipantRequest

from core.config import (
    OWNER_IDS,
    DB_GROUP_PERMS,
    DB_SPECIAL,
    is_owner_user,
    logger,
)
from core.db import load_db, save_db, get_saved_chats

# --- [ GROUP PERMISSIONS HELPERS ] ---
ALL_FEATURES = ["downloader", "mirror", "ai", "music", "racing", "quote", "asupan", "tools", "moderation"]

FEATURE_ICONS = {
    "downloader": "📥",
    "mirror": "🪞",
    "ai": "🤖",
    "music": "🎵",
    "racing": "🏎️",
    "quote": "💬",
    "asupan": "🎁",
    "tools": "🛠️",
    "moderation": "🛡️",
}

FEATURE_ALIASES = {
    "all": "all",
    "semua": "all",
    "bot": "all",
    "downloader": "downloader",
    "download": "downloader",
    "dl": "downloader",
    "mirror": "mirror",
    "mir": "mirror",
    "gofile": "mirror",
    "ai": "ai",
    "gemini": "ai",
    "aigm": "ai",
    "aigv": "ai",
    "draw": "ai",
    "music": "music",
    "msc": "music",
    "lagu": "music",
    "racing": "racing",
    "balap": "racing",
    "f1": "racing",
    "motogp": "racing",
    "quote": "quote",
    "qu": "quote",
    "quotly": "quote",
    "asupan": "asupan",
    "tools": "tools",
    "utility": "tools",
    "util": "tools",
    "moderation": "moderation",
    "mod": "moderation",
    "moderasi": "moderation",
    "admin": "moderation",
    "filter": "moderation",
    "filters": "moderation",
    "note": "moderation",
    "notes": "moderation",
    "welcome": "moderation",
    "verify": "moderation",
}

ON_STATES = {"on", "enable", "aktif", "true", "1"}
OFF_STATES = {"off", "disable", "mati", "false", "0"}
EXC_KEYWORDS = {"exc", "except", "kecuali"}

def parse_perm_tokens(tokens: list) -> dict:
    if not tokens or tokens[0] in ["help", "status", "info"]:
        return {"action": "status"}

    # Check for 'exc' / 'except' / 'kecuali'
    exc_idx = -1
    for i, t in enumerate(tokens):
        if t in EXC_KEYWORDS:
            exc_idx = i
            break

    if exc_idx != -1:
        before = tokens[:exc_idx]
        after = tokens[exc_idx + 1:]

        if not after:
            return {"error": "Format pengecualian salah. Tentukan fitur setelah 'exc'."}

        base_state = True
        if any(t in OFF_STATES for t in before):
            base_state = False
        elif any(t in ON_STATES for t in before):
            base_state = True

        has_state_in_after = any(t in ON_STATES or t in OFF_STATES for t in after)

        exc_map = {}
        if not has_state_in_after:
            exc_state = not base_state
            for t in after:
                canon = FEATURE_ALIASES.get(t)
                if canon and canon != "all":
                    exc_map[canon] = exc_state
                elif not canon:
                    return {"error": f"Fitur '{t}' tidak dikenal."}
        else:
            curr_feats = []
            for t in after:
                if t in ON_STATES or t in OFF_STATES:
                    st = (t in ON_STATES)
                    if not curr_feats:
                        return {"error": f"Status '{t}' tanpa fitur sebelumnya."}
                    for f in curr_feats:
                        exc_map[f] = st
                    curr_feats = []
                else:
                    canon = FEATURE_ALIASES.get(t)
                    if not canon or canon == "all":
                        return {"error": f"Fitur '{t}' tidak dikenal."}
                    curr_feats.append(canon)
            if curr_feats:
                for f in curr_feats:
                    exc_map[f] = not base_state

        return {
            "action": "exc",
            "base_state": base_state,
            "exc_map": exc_map
        }

    # Kasus tanpa 'exc'
    if len(tokens) == 1:
        if tokens[0] in ON_STATES:
            return {"action": "all", "state": True}
        elif tokens[0] in OFF_STATES:
            return {"action": "all", "state": False}
        else:
            return {"error": f"Argumen '{tokens[0]}' tidak valid."}

    if len(tokens) == 2 and (tokens[0] in FEATURE_ALIASES and FEATURE_ALIASES[tokens[0]] == "all"):
        if tokens[1] in ON_STATES:
            return {"action": "all", "state": True}
        elif tokens[1] in OFF_STATES:
            return {"action": "all", "state": False}

    if len(tokens) == 2 and (tokens[1] in FEATURE_ALIASES and FEATURE_ALIASES[tokens[1]] == "all"):
        if tokens[0] in ON_STATES:
            return {"action": "all", "state": True}
        elif tokens[0] in OFF_STATES:
            return {"action": "all", "state": False}

    if tokens[0] in ON_STATES or tokens[0] in OFF_STATES:
        st = (tokens[0] in ON_STATES)
        feats = tokens[1:]
        if not any(t in ON_STATES or t in OFF_STATES for t in feats):
            feat_map = {}
            for f in feats:
                canon = FEATURE_ALIASES.get(f)
                if not canon or canon == "all":
                    return {"error": f"Fitur '{f}' tidak dikenal."}
                feat_map[canon] = st
            return {"action": "multi", "feat_map": feat_map}

    feat_map = {}
    curr_feats = []
    for t in tokens:
        if t in ON_STATES or t in OFF_STATES:
            st = (t in ON_STATES)
            if not curr_feats:
                return {"error": f"Status '{t}' tanpa fitur sebelumnya."}
            for f in curr_feats:
                if f == "all":
                    return {"action": "all", "state": st}
                feat_map[f] = st
            curr_feats = []
        else:
            canon = FEATURE_ALIASES.get(t)
            if not canon:
                return {"error": f"Fitur '{t}' tidak dikenal."}
            curr_feats.append(canon)

    if curr_feats:
        return {"error": f"Fitur `{', '.join(curr_feats)}` belum ditentukan statusnya (on/off)."}

    return {"action": "multi", "feat_map": feat_map}

COMMAND_TO_FEATURE = {
    # Downloader
    "snatch": "downloader",
    "kang": "downloader",
    "stwa": "downloader",
    "tele2wa": "downloader",
    "t2wa": "downloader",
    "yt": "downloader",
    "tt": "downloader",
    "tiktok": "downloader",
    "ig": "downloader",
    # Mirror
    "mirror": "mirror",
    # Music
    "msc": "music",
    "music": "music",
    # AI
    "aigm": "ai",
    "aigv": "ai",
    "draw": "ai",
    "setstyle": "ai",
    "statusai": "ai",
    # Racing
    "racing": "racing",
    "f1": "racing",
    "motogp": "racing",
    # Quote
    "qu": "quote",
    "quote": "quote",
    # Asupan
    "asupan": "asupan",
    "asupopt": "asupan",
    # Tools
    "ping": "tools",
    "praytime": "tools",
    "vidset": "tools",
    "info": "tools",
    "stats": "tools",
    # Moderation
    "filter": "moderation",
    "filters": "moderation",
    "stop": "moderation",
    "stopall": "moderation",
    "save": "moderation",
    "get": "moderation",
    "notes": "moderation",
    "clear": "moderation",
    "notereply": "moderation",
    "notesreply": "moderation",
    "welcome": "moderation",
    "setwelcome": "moderation",
    "resetwelcome": "moderation",
    "verify": "moderation",
    "ban": "moderation",
}

def load_group_perms() -> dict:
    """Muat data perizinan grup. Menginisialisasi grup yang sudah ada saat pertama kali."""
    perms = load_db(DB_GROUP_PERMS, default_type=dict)
    if not perms:
        saved = get_saved_chats()
        for cid in saved:
            if str(cid).startswith("-"):
                perms[str(cid)] = {"enabled": True, "features": {}}
        if perms:
            save_db(DB_GROUP_PERMS, perms)
    return perms

def save_group_perms(perms: dict):
    save_db(DB_GROUP_PERMS, perms)


def should_notify_perm_block(chat_id: int, key: str = "__group__") -> bool:
    """
    Pastikan peringatan izin grup / fitur nonaktif hanya dikirim 1x per grup (persisten).
    Returns True hanya pada percobaan pertama, lalu False seterusnya sampai owner mengubah /perm.
    """
    perms = load_group_perms()
    cid_str = str(chat_id)
    entry = perms.setdefault(cid_str, {"enabled": False, "features": {}})
    notified = entry.get("notified")
    if not isinstance(notified, list):
        notified = []
    if key in notified:
        return False
    notified.append(key)
    entry["notified"] = notified
    save_group_perms(perms)
    return True


def reset_perm_notifications(perms: dict, cid_str: str):
    """Reset status notifikasi izin grup setiap kali owner memperbarui /perm untuk grup tersebut."""
    if cid_str in perms and isinstance(perms[cid_str], dict):
        perms[cid_str].pop("notified", None)

def check_group_permission(chat_id: int, feature: str = "all") -> Tuple[bool, str]:
    """
    Cek perizinan bot di grup.
    Returns: (is_allowed: bool, reason: 'ok' | 'group_disabled' | 'feature_disabled')
    """
    perms = load_group_perms()
    cid_str = str(chat_id)
    group_cfg = perms.get(cid_str)

    # Default jika grup belum disetujui owner: NONAKTIF (harus hubungi owner)
    if not group_cfg or not group_cfg.get("enabled", False):
        return False, "group_disabled"

    if feature and feature != "all":
        ft_cfg = group_cfg.get("features", {})
        if ft_cfg.get(feature, True) is False:
            return False, "feature_disabled"

    return True, "ok"

def is_owner_or_su(user_id):
    if not user_id:
        return False
    try:
        uid = int(user_id)
    except (ValueError, TypeError):
        return False
    if is_owner_user(uid):
        return True
    special_users = load_db(DB_SPECIAL, default_type=list)
    return uid in special_users

async def is_user_admin(client, chat_id, user_id):
    if is_owner_user(user_id):
        return True
    try:
        perms = await client.get_permissions(chat_id, user_id)
        if perms and (perms.is_admin or perms.is_creator):
            return True
    except Exception:
        pass
    try:
        participant = await client(GetParticipantRequest(chat_id, user_id))
        p = getattr(participant, 'participant', participant)
        from telethon.tl.types import ChannelParticipantAdmin, ChannelParticipantCreator
        if isinstance(p, (ChannelParticipantAdmin, ChannelParticipantCreator)):
            return True
        if hasattr(p, 'admin_rights') and p.admin_rights is not None:
            return True
    except Exception:
        pass
    return False
