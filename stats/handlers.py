"""System telemetry & dashboard command (/stats)."""
import io
import os
import time
import random
import asyncio
import platform
import subprocess
from telethon import events

try:
    import psutil
except ImportError:
    psutil = None

try:
    from PIL import Image
except ImportError:
    Image = None

from core.config import (
    OWNER_ID,
    DBBOT,
    DB_CACHE_DOWNLOAD,
    known_chats,
    cmd_pat,
    logger,
)
from core.db import load_db
from core.formatting import get_pretty_uptime

def _clean_text(s):
    if not isinstance(s, str):
        return s
    return "".join(c for c in s if c.isprintable()).strip()

def get_deno_version():
    try:
        out = subprocess.check_output(["deno", "--version"], stderr=subprocess.DEVNULL, timeout=5).decode().splitlines()[0]
        clean = _clean_text(out.replace("deno", "").strip())
        return clean.split()[0] if clean else "Unknown"
    except Exception:
        return "Not Installed"

def get_ytdlp_version():
    try:
        out = subprocess.check_output(["yt-dlp", "--version"], stderr=subprocess.DEVNULL, timeout=5).decode().strip()
        return _clean_text(out)
    except Exception:
        return "Not Installed"

def get_telethon_version():
    try:
        import telethon as _telethon
        return _telethon.__version__
    except Exception:
        return "Unknown"

def render_dashboard(stats, net_speed, avatar_source=None):
    if not Image:
        return None
    from stats.dashboard import render_aesthetic_dashboard
    return render_aesthetic_dashboard(stats, net_speed, avatar_source=avatar_source)

def register_stats(app):
    @app.on(events.NewMessage(pattern=cmd_pat("stats")))
    async def stats_cmd_handler(event):
        if not psutil or not Image:
            return await event.reply("❌ **Library Kurang!**\nJalanin: `pip install Pillow psutil`\n`sudo apt install fonts-dejavu`")

        msg = await event.reply("⏳ `Menghitung resource & merender dashboard...`")

        from stats.dashboard import (
            get_os_pretty_name,
            get_cpu_model,
            get_deno_ver,
            get_ffmpeg_ver,
            get_aria2_ver,
            is_aria2_daemon_online,
            get_dir_size_bytes,
            _fmt_duration,
        )
        from telethon.tl.functions import PingRequest

        # Measure live Telegram DC latency + network delta in parallel with non-blocking snapshots
        t_net1 = time.monotonic()
        net_io_1 = psutil.net_io_counters()

        ping_ms = None
        try:
            t_p = time.monotonic()
            await app(PingRequest(ping_id=random.getrandbits(63)))
            ping_ms = int(round((time.monotonic() - t_p) * 1000))
        except Exception:
            ping_ms = None

        me = await app.get_me()
        try:
            owner_entity = await app.get_entity(OWNER_ID)
            owner_name = f"@{owner_entity.username}" if getattr(owner_entity, 'username', None) else owner_entity.first_name
        except Exception as e:
            logger.debug(f"Gagal ambil entity owner (fresh session): {e}")
            owner_name = "N/A"

        avatar_bio = None
        try:
            avatar_bytes = await app.download_profile_photo(me, file=bytes)
            if avatar_bytes:
                avatar_bio = io.BytesIO(avatar_bytes)
        except Exception as e:
            logger.error(f"Gagal download foto profil bot: {e}", exc_info=True)

        def _collect_sync_stats():
            proc_me = psutil.Process(os.getpid())
            try:
                proc_me.cpu_percent(interval=None)
            except Exception:
                pass
            per_core = psutil.cpu_percent(interval=0.5, percpu=True)
            cpu_total = sum(per_core) / max(len(per_core), 1) if per_core else psutil.cpu_percent(interval=None)
            try:
                bot_cpu = proc_me.cpu_percent(interval=None)
            except Exception:
                bot_cpu = 0.0
            try:
                bot_rss = proc_me.memory_info().rss
                bot_up = _fmt_duration(time.time() - proc_me.create_time())
            except Exception:
                bot_rss, bot_up = 0, "0m"

            ram, swap = psutil.virtual_memory(), psutil.swap_memory()
            disk = psutil.disk_usage('/')
            dio = psutil.disk_io_counters()
            try:
                load_avg = os.getloadavg()
            except Exception:
                load_avg = (0.0, 0.0, 0.0)
            try:
                conns_n = len(psutil.net_connections(kind="inet"))
            except Exception:
                conns_n = 0
            try:
                procs_n = len(psutil.pids())
            except Exception:
                procs_n = 0

            freq_obj = getattr(psutil, "cpu_freq", lambda: None)()
            freq_str = f"{freq_obj.current:.0f} MHz" if (freq_obj and getattr(freq_obj, "current", None)) else "N/A"

            return {
                "per_core": per_core,
                "cpu_total": cpu_total,
                "freq": freq_str,
                "model": get_cpu_model(),
                "load_avg": load_avg,
                "procs": procs_n,
                "ram": ram,
                "swap": swap,
                "disk": disk,
                "dio": dio,
                "bot_rss": bot_rss,
                "bot_cpu": bot_cpu,
                "bot_up": bot_up,
                "conns": conns_n,
                "bot_data_bytes": get_dir_size_bytes(DBBOT),
                "dl_bytes": get_dir_size_bytes(os.path.join(DBBOT, "downloads")),
                "os_pretty": get_os_pretty_name(),
                "deno_ver": get_deno_ver(),
                "ytdlp_ver": get_ytdlp_version(),
                "ffmpeg_ver": get_ffmpeg_ver(),
                "aria2_ver": get_aria2_ver(),
                "aria2_online": is_aria2_daemon_online(6800),
                "cache_count": len(load_db(DB_CACHE_DOWNLOAD)),
            }

        snap = await asyncio.to_thread(_collect_sync_stats)

        # Ensure at least ~0.8s elapsed for accurate live network RX/TX delta
        elapsed_net = time.monotonic() - t_net1
        if elapsed_net < 0.8:
            await asyncio.sleep(0.8 - elapsed_net)
        dt_net = max(time.monotonic() - t_net1, 0.1)
        net_io_2 = psutil.net_io_counters()

        ram, swap, disk, dio = snap["ram"], snap["swap"], snap["disk"], snap["dio"]
        stats_data = {
            "cpu": {
                "cores": os.cpu_count() or len(snap["per_core"]) or 1,
                "load": snap["cpu_total"],
                "per_core": snap["per_core"],
                "freq": snap["freq"],
                "model": snap["model"],
                "load_avg": snap["load_avg"],
                "procs": snap["procs"],
            },
            "ram": {
                "total": ram.total,
                "used": ram.used,
                "avail": ram.available,
                "cached": getattr(ram, "cached", 0),
                "pct": ram.percent,
            },
            "swap": {"total": swap.total, "used": swap.used, "pct": swap.percent},
            "disk": {
                "total": disk.total / (1024**3),
                "used": disk.used / (1024**3),
                "free": disk.free / (1024**3),
                "pct": disk.percent,
                "bot_data_bytes": snap["bot_data_bytes"],
                "dl_bytes": snap["dl_bytes"],
                "read_bytes": getattr(dio, "read_bytes", 0) if dio else 0,
                "write_bytes": getattr(dio, "write_bytes", 0) if dio else 0,
            },
            "sys": {
                "hostname": platform.node(),
                "os": f"{platform.system()} {platform.release()}",
                "os_pretty": snap["os_pretty"],
                "kernel": f"{platform.system()} {platform.release().split('-')[0]}",
                "arch": platform.machine(),
                "uptime": get_pretty_uptime(),
                "python_ver": platform.python_version(),
                "deno_ver": snap["deno_ver"],
                "ytdlp_ver": snap["ytdlp_ver"],
                "telethon_ver": get_telethon_version(),
                "ffmpeg_ver": snap["ffmpeg_ver"],
                "aria2_ver": snap["aria2_ver"],
            },
            "bot": {
                "username": f"@{me.username}" if getattr(me, 'username', None) else me.first_name,
                "id": me.id,
                "owner": owner_name,
                "ping_ms": ping_ms,
                "rss_bytes": snap["bot_rss"],
                "cpu_pct": snap["bot_cpu"],
                "uptime": snap["bot_up"],
                "known_chats": len(known_chats),
                "cache_count": snap["cache_count"],
                "aria2_online": snap["aria2_online"],
            },
        }

        net_speed = {
            "rxps": max(0.0, (net_io_2.bytes_recv - net_io_1.bytes_recv) / dt_net),
            "txps": max(0.0, (net_io_2.bytes_sent - net_io_1.bytes_sent) / dt_net),
            "total_rx": net_io_2.bytes_recv,
            "total_tx": net_io_2.bytes_sent,
            "pkts_rx": net_io_2.packets_recv,
            "pkts_tx": net_io_2.packets_sent,
            "conns": snap["conns"],
        }

        bio = await asyncio.to_thread(render_dashboard, stats_data, net_speed, avatar_bio)
        if bio:
            ping_tag = f"  ·  `{ping_ms}ms`" if ping_ms is not None else ""
            await app.send_file(event.chat_id, file=bio, caption=f"**System Telemetry**{ping_tag}")
            await msg.delete()
        else:
            await msg.edit("❌ Gagal render gambar.")
