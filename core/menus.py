"""Shared inline keyboard menus and help text builders."""
from telethon import Button

from core.config import is_owner_user
from core.permissions import is_owner_or_su

def get_start_menu():
    return [
        [Button.inline("📖 Daftar Command (/help)", data=b"help_full")]
    ]

def get_main_menu():
    return get_start_menu()

def get_help_menu(user_id=None):
    menu = [
        [Button.inline("📥 Downloader & Media", data=b"help_dl"), Button.inline("🎵 Musik & Audio", data=b"help_msc")],
        [Button.inline("🤖 Fitur AI", data=b"help_ai"), Button.inline("🛠️ Tools & Utilitas", data=b"help_tools")],
        [Button.inline("🏎️ Racing Hub (WIP)", data=b"help_racing"), Button.inline("💬 Quote Sticker (WIP)", data=b"help_quote")],
        [Button.inline("🔞 Asupan (WIP)", data=b"help_asupan"), Button.inline("🛡️ Grup & Moderasi (WIP)", data=b"help_grup")],
        [Button.inline("💬 Chat Owner", data=b"help_owner"), Button.inline("📊 System Info", data=b"sys_info")]
    ]
    if is_owner_or_su(user_id):
        menu.append([Button.inline("👑 Khusus Owner & SU", data=b"help_admin")])
    menu.append([Button.inline("⬅️ Menu Utama", data=b"back_to_main")])
    return menu

def get_back_button():
    return [[Button.inline("⬅️ Kembali ke /help", data=b"help_full")]]

def get_back_to_help_button():
    return [[Button.inline("⬅️ Kembali ke /help", data=b"help_full")]]

def get_help_text():
    return (
        "📖 <b>Pusat Bantuan & Perintah Bot</b> (@Plendes_bot)\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "Silakan pilih kategori fitur di bawah ini buat melihat daftar command lengkap dan panduan penggunaannya:\n"
    )
