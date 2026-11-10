#!/usr/bin/env python3
"""
attach.py - Client Konsol Interaktif Universal untuk Telegram Multifunction Bot.

Menghubungkan terminal secara aman ke proses bot yang berjalan di background
(baik via systemd service, tmux session, atau background daemon) melalui
Unix Domain Socket (IPC).

Fitur:
- Detach aman (Ctrl+C, Ctrl+D, atau /detach) tanpa mematikan proses bot di systemd.
- Output bersih: Tidak ada spamming debug logs atau stacktrace scraper yang mengganggu.
- Non-interrupting input: Menggunakan prompt_toolkit patch_stdout agar ketikan teks
  tidak tertimpa atau terganggu saat ada notifikasi pesan masuk.
- Bottom toolbar dinamis: Menampilkan status chat aktif, unread count, dan shortcut.
"""

import os
import sys
import asyncio
import json
import shutil
import html
import subprocess

# Pastikan environment Python lokal / venv termuat jika ada
try:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.patch_stdout import patch_stdout
    from prompt_toolkit.formatted_text import HTML, ANSI
    from prompt_toolkit.shortcuts import print_formatted_text
    from prompt_toolkit.styles import Style
    HAS_PROMPT_TOOLKIT = True
except ImportError:
    HAS_PROMPT_TOOLKIT = False

IPC_SOCKET_PATH = os.environ.get("BOT_IPC_SOCKET", "/tmp/tgbot_interactive.sock")

client_state = {
    "current_chat": {"name": None, "id": None, "unread": 0, "last_msg_id": None},
    "notif_enabled": True,
    "connected": False
}

def get_bottom_toolbar():
    cols = shutil.get_terminal_size((80, 24)).columns
    chat_info = client_state.get("current_chat", {})
    cname = chat_info.get("name")
    unread = chat_info.get("unread", 0)
    notif = client_state.get("notif_enabled", True)

    if cname:
        un_txt = f" ({unread} unread)" if unread > 0 else ""
        left = f"Chat: {cname}{un_txt} · /close untuk keluar · /detach untuk detach"
    elif not notif:
        left = "🔕 Muted · /unmute untuk restore · /detach untuk detach"
    else:
        left = "Ketik /help untuk bantuan · /detach untuk keluar konsol"

    right = "Attached Mode (Service Aman)"
    pad = max(1, cols - len(left) - len(right) - 2)
    return HTML(f'<style fg="#64748b">{html.escape(left)}{" " * pad}{html.escape(right)}</style>')

def find_running_bot_info():
    """
    Deteksi dinamis tanpa hardcode apakah proses bot sedang berjalan di sistem:
    - Memeriksa proses yang menjalankan main.py pada direktori bot ini
    - Mengekstrak nama unit systemd secara dinamis dari /proc/<pid>/cgroup
    - Mengecek apakah berjalan di dalam sesi tmux atau standalone
    """
    current_dir = os.path.dirname(os.path.abspath(__file__))
    pids = [p for p in os.listdir("/proc") if p.isdigit()]
    for pid in pids:
        try:
            cmdline_path = f"/proc/{pid}/cmdline"
            if not os.path.exists(cmdline_path):
                continue
            with open(cmdline_path, "rb") as f:
                cmdline = f.read().decode("utf-8", errors="ignore")

            if "main.py" in cmdline and current_dir in cmdline:
                # Cek apakah proses ini berjalan di bawah systemd service
                cgroup_path = f"/proc/{pid}/cgroup"
                svc_name = None
                if os.path.exists(cgroup_path):
                    with open(cgroup_path, "r") as f:
                        for line in f:
                            if ".service" in line:
                                for part in line.strip().split("/"):
                                    if part.endswith(".service"):
                                        svc_name = part
                                        break
                if svc_name:
                    return True, f"systemd service '{svc_name}' (PID: {pid})"

                # Cek apakah ada sesi tmux
                try:
                    res = subprocess.run(
                        ["tmux", "list-sessions"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
                    )
                    if res.returncode == 0 and res.stdout.strip():
                        return True, f"sesi tmux (PID: {pid})"
                except Exception:
                    pass

                return True, f"proses background (PID: {pid})"
        except Exception:
            continue

    return False, None

async def receive_loop(reader: asyncio.StreamReader, session=None):
    """Membaca pesan stream dari bot via Unix Socket."""
    while True:
        try:
            line_bytes = await reader.readline()
            if not line_bytes:
                if client_state["connected"]:
                    print("\n\033[1;33m[!] Koneksi ke bot terputus (socket ditutup).\033[0m")
                break

            data = json.loads(line_bytes.decode("utf-8", errors="replace").strip())
            msg_type = data.get("type")

            if msg_type == "init":
                client_state["connected"] = True
                banner = data.get("banner", "")
                if banner:
                    if HAS_PROMPT_TOOLKIT:
                        print_formatted_text(ANSI(banner))
                    else:
                        print(banner)
                if "current_chat" in data:
                    client_state["current_chat"] = data["current_chat"]
                if "notif_enabled" in data:
                    client_state["notif_enabled"] = data["notif_enabled"]

            elif msg_type == "output":
                ansi_text = data.get("ansi", "")
                if ansi_text:
                    if HAS_PROMPT_TOOLKIT:
                        print_formatted_text(ANSI(ansi_text))
                    else:
                        print(ansi_text)

            elif msg_type == "state":
                if "current_chat" in data:
                    client_state["current_chat"] = data["current_chat"]
                if "notif_enabled" in data:
                    client_state["notif_enabled"] = data["notif_enabled"]

        except (asyncio.CancelledError, ConnectionResetError):
            break
        except Exception:
            continue

async def main():
    if not os.path.exists(IPC_SOCKET_PATH):
        is_running, reason = find_running_bot_info()
        print(f"\033[1;31m[-] Socket bot tidak ditemukan di: {IPC_SOCKET_PATH}\033[0m")
        if is_running:
            print(f"\033[1;33m[!] Bot sedang berjalan ({reason}), tetapi socket belum siap atau bot sedang startup.\033[0m")
            print("    Tunggu beberapa detik lalu coba jalankan ./attach.sh kembali.")
        else:
            print("\033[1;33m[!] Bot tidak sedang berjalan di sistem.\033[0m")
            print("    Jalankan bot terlebih dahulu:")
            print("      • sudo systemctl start <nama-service>  (jika menggunakan systemd)")
            print("      • ./start.sh                          (jika menggunakan tmux)")
        sys.exit(1)

    try:
        reader, writer = await asyncio.open_unix_connection(IPC_SOCKET_PATH)
    except Exception as e:
        print(f"\033[1;31m[-] Gagal terhubung ke socket ({e})\033[0m")
        sys.exit(1)

    recv_task = asyncio.create_task(receive_loop(reader))

    if HAS_PROMPT_TOOLKIT:
        ui_style = Style.from_dict({
            'bottom-toolbar': '#64748b bg:default',
        })
        session = PromptSession(style=ui_style)
        prompt_msg = HTML('<style fg="#ef4444"><b>&gt;</b></style> ')

        with patch_stdout():
            try:
                while True:
                    try:
                        line = await session.prompt_async(prompt_msg, bottom_toolbar=get_bottom_toolbar)
                    except KeyboardInterrupt:
                        print("\n\033[1;36m🔌 Detached dari konsol bot. Bot service tetap aktif di background.\033[0m")
                        break
                    except EOFError:
                        print("\n\033[1;36m🔌 Detached dari konsol bot. Bot service tetap aktif di background.\033[0m")
                        break

                    line = line.strip()
                    if not line:
                        continue

                    # Perintah lokal client
                    if line in ("/detach", "/d"):
                        print("\033[1;36m🔌 Detached dari konsol bot. Bot service tetap berjalan di background!\033[0m")
                        break

                    if line == "/clear":
                        os.system("clear" if os.name == "posix" else "cls")
                        continue

                    # Konfirmasi khusus jika ingin mematikan bot
                    if line in ("/stop", "/exit", "/quit"):
                        try:
                            confirm = await session.prompt_async(
                                HTML('<style fg="#ef4444"><b>⚠️ PERINGATAN: Ini akan MEMATIKAN bot service di background! Lanjutkan? (y/N): </b></style>')
                            )
                        except (KeyboardInterrupt, EOFError):
                            print("Dibatalkan.")
                            continue

                        if confirm.strip().lower() in ("y", "yes"):
                            writer.write(json.dumps({"type": "cmd", "line": line}).encode("utf-8") + b"\n")
                            await writer.drain()
                            print("\033[1;31m🛑 Perintah stop dikirim ke bot. Menutup konsol...\033[0m")
                            await asyncio.sleep(0.5)
                            break
                        else:
                            print("\033[1;32m[+] Dibatalkan. Ketik /detach jika hanya ingin keluar dari konsol tanpa mematikan bot.\033[0m")
                            continue

                    # Kirim perintah ke bot via socket
                    writer.write(json.dumps({"type": "cmd", "line": line}).encode("utf-8") + b"\n")
                    await writer.drain()

            finally:
                recv_task.cancel()
                try:
                    writer.close()
                    await writer.wait_closed()
                except Exception:
                    pass
    else:
        # Fallback loop jika prompt_toolkit tidak tersedia
        loop = asyncio.get_event_loop()
        prompt_str = "\033[1;31m>\033[0m "
        try:
            while True:
                try:
                    line = await loop.run_in_executor(None, input, prompt_str)
                except (KeyboardInterrupt, EOFError):
                    print("\n\033[1;36m🔌 Detached dari konsol bot. Bot service tetap aktif di background.\033[0m")
                    break

                line = line.strip()
                if not line:
                    continue

                if line in ("/detach", "/d"):
                    print("\033[1;36m🔌 Detached dari konsol bot. Bot service tetap berjalan di background!\033[0m")
                    break

                if line in ("/stop", "/exit", "/quit"):
                    ans = input("\033[1;31m⚠️ Yakin ingin mematikan bot service di background? (y/N): \033[0m")
                    if ans.strip().lower() in ("y", "yes"):
                        writer.write(json.dumps({"type": "cmd", "line": line}).encode("utf-8") + b"\n")
                        await writer.drain()
                        break
                    else:
                        print("Dibatalkan. Ketik /detach untuk keluar konsol.")
                        continue

                writer.write(json.dumps({"type": "cmd", "line": line}).encode("utf-8") + b"\n")
                await writer.drain()
        finally:
            recv_task.cancel()
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\033[1;36m🔌 Detached dari konsol bot.\033[0m")
