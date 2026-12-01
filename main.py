"""
Plendes Bot — Clean Modular Entrypoint.
Initializes runtime, wires every feature's handlers in exact priority order,
and launches background services.
"""
# 1. Runtime bootstrap MUST run before importing Telethon
from core.bootstrap import init_runtime
init_runtime()

import os
import signal

from core.config import (
    app,
    OWNER_IDS,
    BOT_USERNAME,
    GEMINI_KEYS,
    MODEL_NAME,
    DB_FILTERS,
    DB_NOTES,
    DB_WELCOME,
    DB_VERIFY_SETTINGS,
    DB_VERIFY_PENDING,
    logger,
)
from core.db import load_db, save_db
from core.permissions import is_user_admin
from core.middleware import register_middleware

from general.handlers import (
    register_general_start,
    register_general_utility,
    register_general_settings,
    register_general_admin_info,
    register_general_callbacks,
)
from general.chatowner import register_chatowner
from general.admin_perms import register_admin_perms
from general.restart_notify import check_restart_notification

from ai.draw import register_draw
from ai.voice import register_voice
from ai.handlers import register_ai_chat
from music.handlers import register_music
from downloader.handlers import register_downloader
from asupan.handlers import register_asupan
from prayer.handlers import register_prayer, prayer_reminder_loop
from stats.handlers import register_stats
from terminal.cli import register_terminal, ipc_terminal_server, terminal_loop
from mirror.handlers import register_mirror
from stickers.handlers import register_stickers
from racing.handlers import register_racing

from admins.moderation import register_moderation
from admins.verify import register_verify, verify_timeout_loop
from scrapers.aria2_dl import aria2_warmup
from scrapers.yt_engine import warmup_yt_engine
from uploader import fast_telethon


def register_all_handlers():
    """Register all feature handlers in the EXACT priority order of the original monolith."""
    # Global middleware (chat recording, blacklist, group permissions, chat memory)
    register_middleware(app)

    # Core commands & owner support relay
    register_general_start(app)
    register_chatowner(app)
    register_general_utility(app)
    register_admin_perms(app)
    register_general_settings(app)

    # Media & AI features
    register_draw(app)
    register_music(app)
    register_downloader(app)
    register_voice(app)
    register_ai_chat(app)
    register_asupan(app)

    # Admin info, prayer, general help callbacks, telemetry, CLI, mirror, stickers, racing
    register_general_admin_info(app)
    register_prayer(app)
    register_general_callbacks(app)
    register_stats(app)
    register_terminal(app)
    register_mirror(app)
    register_stickers(app)
    register_racing(app)

    # Group moderation & verification
    register_moderation(
        app, load_db, save_db, is_user_admin, OWNER_IDS,
        DB_FILTERS, DB_NOTES, DB_WELCOME, bot_username=BOT_USERNAME,
    )
    register_verify(
        app, load_db, save_db, is_user_admin, OWNER_IDS,
        GEMINI_KEYS, MODEL_NAME,
        DB_VERIFY_SETTINGS, DB_VERIFY_PENDING, DB_WELCOME, bot_username=BOT_USERNAME,
    )


register_all_handlers()


if __name__ == "__main__":
    def _sigint_handler(sig, frame):
        print("\n🛑 Menghentikan bot (Ctrl+C)...")
        os._exit(0)
    try:
        signal.signal(signal.SIGINT, _sigint_handler)
    except Exception:
        pass

    # Keep strong references to all background tasks (Python 3.12+ asyncio GC destroys unreferenced tasks!)
    _background_tasks = []
    for _coro in (
        aria2_warmup(),
        warmup_yt_engine(),
        fast_telethon.warmup_upload_pool(app, connections=8),
        prayer_reminder_loop(),
        ipc_terminal_server(),
        terminal_loop(),
        check_restart_notification(),
        verify_timeout_loop(app, load_db, save_db, DB_VERIFY_PENDING),
    ):
        _background_tasks.append(app.loop.create_task(_coro))
    logger.info("⚡ Bot Telethon is running...")
    app.run_until_disconnected()
