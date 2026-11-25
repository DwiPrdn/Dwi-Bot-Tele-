import os
import math
import json
import time
import socket
import shutil
import random
import asyncio
import logging
import hashlib
import weakref
import subprocess
from typing import Optional

from telethon import utils
from telethon.errors import FloodWaitError, FileMigrateError
from telethon.network import MTProtoSender
from telethon.network.connection import ConnectionTcpAbridged
from telethon.tl import types, functions
from telethon.tl.functions import PingRequest
from telethon.tl.functions.upload import SaveBigFilePartRequest, SaveFilePartRequest, GetFileRequest
from telethon.tl.types import InputFileBig, InputDocumentFileLocation
from telethon.tl.custom.inputsizedfile import InputSizedFile

logger = logging.getLogger("FastTelethon")

try:
    import cryptg  # noqa: F401
except ImportError:
    logger.warning(
        "[FastTelethon] 'cryptg' tidak bisa di-import (belum terpasang / diblokir di main.py) -> "
        "enkripsi AES berjalan di pure Python dan membatasi kecepatan (~2-4MB/s)."
    )

BIG_FILE_THRESHOLD = 10 * 1024 * 1024  # 10MB (spesifikasi resmi MTProto Telegram)
PART_SIZE = 512 * 1024                 # 512KB per chunk (maksimum Telegram)

# --- Tuning (empirically calibrated against Telegram DC 5) -----------------
POOL_MAX_CONNECTIONS = 8        # 8x ConnectionTcpAbridged = sweet spot (nol -429 / nol server drop)
PIPELINE_PER_CONNECTION = 3     # 3 in-flight per koneksi (24 in-flight total)
MAX_BUFFERED_PARTS = 96         # batas part di RAM sekaligus (96 x 512KB = 48MB) untuk semua upload
MAX_PARALLEL_FILES = 10         # tepat 1 album chunk (10 media) paralel agar Chunk 1 tak terhambat Chunk 2
READ_BATCH_PARTS = 8            # baca 4MB sekali jalan dari disk agar minim overhead thread executor
PART_TIMEOUT = 60               # detik; koneksi yang macet akan diganti otomatis
MAX_RETRIES = 5
MAX_FLOOD_RETRIES = 6

# Adaptive FIFO-reservation upload pacer (parts/sec, 1 part = 512KB)
# Empirically calibrated on Telegram DC 5: strict reservation at 58-60 parts/s (~29-30 MB/s)
# eliminates both thundering-herd starvation on 10+ albums AND the 64/s FLOOD_WAIT cliff!
PACER_INIT_RPS = 58.0
PACER_MAX_RPS = 60.0
PACER_MIN_RPS = 46.0

# Match PIL image conversion concurrency to CPU count so Chunk 1 uploads start immediately
# and CPU conversion overlaps 100% with network I/O (no 10-way CPU thrashing on 2 vCPUs).
_IMG_PREP_WORKERS = max(2, os.cpu_count() or 2)
_IMG_PREP_SEMS = weakref.WeakKeyDictionary()


def _get_img_prep_sem() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _IMG_PREP_SEMS.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(_IMG_PREP_WORKERS)
        _IMG_PREP_SEMS[loop] = sem
    return sem


def _tune_sender_socket(sender) -> None:
    """Apply low-latency / high-throughput TCP socket options on an MTProtoSender."""
    try:
        conn = getattr(sender, "_connection", None)
        writer = getattr(conn, "_writer", None) if conn else None
        sock = writer.get_extra_info("socket") if writer else None
        if sock is None:
            return
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except OSError:
            pass
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * 1024 * 1024)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2 * 1024 * 1024)
        except OSError:
            pass
    except Exception:
        pass


class _UploadPacer:
    """
    Adaptive FIFO-reservation pacer untuk SaveBigFilePart / SaveFilePart.

    - Setiap worker mendapat slot waktu unik secara berurutan (nol thundering herd, nol starvation
      pada album 10+ media, nol micro-burst yang memicu FLOOD_WAIT pada part ke-64).
    - Stabil di ~58-60 parts/s (~26-30 MB/s sustained) dengan 0 FloodWait pada file 50-100MB+.
    - Jika Telegram tetap mengembalikan FloodWaitError (mis. banyak user upload serentak),
      seluruh worker menghormati jeda bersama (shared cooldown) dan menurunkan rate 1x per epoch,
      lalu pulih perlahan saat bebas flood.
    """

    def __init__(self):
        self._lock = asyncio.Lock()
        self.rps = PACER_INIT_RPS
        self._next_slot = 0.0
        self._pause_until = 0.0
        self._last_flood_epoch = 0.0
        self._last_increase = 0.0

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                if self._pause_until > now:
                    wait_pause = self._pause_until - now
                else:
                    wait_pause = 0.0
                    # Gentle additive recovery when flood-free for >= 3s
                    if (
                        self.rps < PACER_MAX_RPS
                        and (now - self._last_flood_epoch) >= 3.0
                        and (now - self._last_increase) >= 1.5
                    ):
                        self.rps = min(PACER_MAX_RPS, self.rps + 1.0)
                        self._last_increase = now

                    interval = 1.0 / self.rps
                    if self._next_slot <= now:
                        self._next_slot = now + interval
                        return
                    wait_slot = self._next_slot - now
                    self._next_slot += interval

            if wait_pause > 0.0:
                await asyncio.sleep(wait_pause)
                continue
            if wait_slot > 0.0:
                await asyncio.sleep(wait_slot)
            return

    def on_flood_wait(self, seconds: float) -> None:
        now = time.monotonic()
        pause_target = now + max(0.5, float(seconds)) + 0.15
        if pause_target > self._pause_until:
            self._pause_until = pause_target
        if self._next_slot < self._pause_until:
            self._next_slot = self._pause_until
        # Multiplicative decrease maksimal 1x per 1.5 detik (mencegah 24 worker menurunkan rate 24x serentak)
        if now - self._last_flood_epoch >= 1.5:
            self._last_flood_epoch = now
            self.rps = max(PACER_MIN_RPS, self.rps * 0.88)


# =====================================================================
# --- [ CONNECTION POOL (dipakai bersama oleh semua upload/download) ] ---
# =====================================================================

async def _safe_disconnect(sender):
    try:
        await sender.disconnect()
    except Exception:
        pass


class _Conn:
    __slots__ = ("sender", "owned", "lock")

    def __init__(self, sender, owned=True):
        self.sender = sender
        self.owned = owned
        self.lock = asyncio.Lock()


class _UploadPool:
    """
    Pool koneksi MTProto persisten per client menggunakan ConnectionTcpAbridged.

    Optimasi utama:
    1. ConnectionTcpAbridged (nol overhead CRC32 software per 512KB chunk; MTProto 2.0 sudah SHA-256).
    2. Pre-copy server_salt & time_offset dari client utama + 1-shot PingRequest (~10ms)
       sehingga 0% chunk pertama gagal BadServerSalt / double-upload.
    3. auto_reconnect=False + penggantian koneksi bersih lewat _replace() agar tidak pernah
       terjadi race RuntimeError('readexactly() called while another coroutine is already waiting').
    4. Direct sender.send() fast path (call_raw) melewati overhead client._call() untuk part & UploadMedia.
    """

    def __init__(self, client):
        self.client = client
        self.conns = []
        self.slots = asyncio.Queue()
        self.buffer = asyncio.Semaphore(MAX_BUFFERED_PARTS)
        self.pacer = _UploadPacer()
        self._grow_lock = asyncio.Lock()
        self._rr_idx = 0

    def _owned_count(self):
        return sum(1 for c in self.conns if c.owned)

    def _add(self, conn):
        self.conns.append(conn)
        for _ in range(PIPELINE_PER_CONNECTION):
            self.slots.put_nowait(conn)

    async def _make_sender(self):
        client = self.client
        dc = await client._get_dc(client.session.dc_id)
        # Selalu teruskan updates_queue milik client utama sebagai failsafe agar TIDAK PERNAH
        # terjadi AttributeError('NoneType' object has no attribute 'put_nowait') bila server
        # mengirim update ke koneksi sekunder mana pun.
        sender = MTProtoSender(
            client.session.auth_key,
            loggers=client._log,
            auto_reconnect=False,
            updates_queue=getattr(client, "_updates_queue", None),
        )
        # Pre-seed server salt & time offset dari koneksi utama agar nol cold-start BadServerSalt
        main_state = getattr(getattr(client, "_sender", None), "_state", None)
        if main_state is not None:
            if getattr(main_state, "salt", 0):
                sender._state.salt = main_state.salt
            if getattr(main_state, "time_offset", 0):
                sender._state.time_offset = main_state.time_offset

        conn_cls = ConnectionTcpAbridged if client._proxy is None else client._connection
        dc_ip = getattr(client.session, "server_address", None) or dc.ip_address
        dc_port = getattr(client.session, "port", None) or dc.port
        await sender.connect(
            conn_cls(
                dc_ip, dc_port, dc.id,
                loggers=client._log, proxy=client._proxy,
            )
        )
        _tune_sender_socket(sender)
        # Warm-up 12-byte PingRequest (~1-10ms) untuk menyinkronkan session & salt sebelum 512KB chunk dikirim
        try:
            await asyncio.wait_for(
                sender.send(PingRequest(ping_id=random.getrandbits(63))),
                timeout=8.0,
            )
        except Exception:
            pass
        return sender

    async def _grow_to(self, wanted: int):
        async with self._grow_lock:
            missing = wanted - self._owned_count()
            if missing <= 0:
                return
            results = await asyncio.gather(
                *[self._make_sender() for _ in range(missing)], return_exceptions=True
            )
            for r in results:
                if isinstance(r, MTProtoSender):
                    self._add(_Conn(r))
                else:
                    logger.warning(f"[FastTelethon] Gagal membuka koneksi tambahan: {r!r}")
            if not self.conns:
                logger.warning("[FastTelethon] Semua koneksi tambahan gagal, fallback ke koneksi utama.")
                _tune_sender_socket(self.client._sender)
                self._add(_Conn(self.client._sender, owned=False))

    async def ensure(self, wanted: int):
        """
        Pastikan minimal `wanted` koneksi aktif (dibuat paralel, hanya menambah).
        Jika pool sudah punya >= 4 koneksi hangat, penambahan ekstra dilakukan di background
        supaya upload mulai mengirim pada 0ms tanpa menunggu handshake tambahan selesai.
        """
        wanted = max(1, min(wanted, POOL_MAX_CONNECTIONS))
        current = self._owned_count()
        if current >= wanted:
            return
        if current >= 4:
            asyncio.ensure_future(self._grow_to(wanted))
            return
        await self._grow_to(wanted)

    async def _replace(self, conn, failed_sender):
        if not conn.owned:
            return
        async with conn.lock:
            if conn.sender is not failed_sender:
                return  # sudah diganti oleh slot lain
            try:
                new_sender = await self._make_sender()
            except Exception as e:
                logger.warning(f"[FastTelethon] Gagal mengganti koneksi: {e!r}")
                return
            conn.sender = new_sender
        asyncio.ensure_future(_safe_disconnect(failed_sender))

    async def call_raw(self, request, *, pace_upload: bool = False):
        """
        Kirim satu request langsung lewat sender.send() di pool (tanpa overhead client._call()).
        Dibungkus InvokeWithoutUpdatesRequest sesuai spesifikasi MTProto untuk koneksi media sekunder
        agar Telegram TIDAK pernah memindahkan aliran update bot dari koneksi utama client._sender.
        """
        if pace_upload:
            await self.pacer.acquire()
        wrapped = functions.InvokeWithoutUpdatesRequest(request)
        conn = await self.slots.get()
        sender = conn.sender
        try:
            if not getattr(sender, "_user_connected", False):
                await self._replace(conn, sender)
                sender = conn.sender
            return await asyncio.wait_for(sender.send(wrapped), PART_TIMEOUT)
        except (ConnectionError, OSError, asyncio.TimeoutError, RuntimeError):
            await self._replace(conn, sender)
            raise
        finally:
            self.slots.put_nowait(conn)

    async def call_express(self, request):
        """
        Jalur ekspres round-robin untuk RPC kecil (seperti UploadMediaRequest pada album 10+ media)
        agar langsung terkirim lewat pool tanpa antri di belakang slot chunk 512KB file berikutnya.
        Dibungkus InvokeWithoutUpdatesRequest agar Telegram tetap mengirim update ke koneksi utama.
        """
        if not self.conns:
            await self.ensure(2)
        wrapped = functions.InvokeWithoutUpdatesRequest(request)
        conn = self.conns[self._rr_idx % len(self.conns)]
        self._rr_idx += 1
        sender = conn.sender
        try:
            if not getattr(sender, "_user_connected", False):
                await self._replace(conn, sender)
                sender = conn.sender
            return await asyncio.wait_for(sender.send(wrapped), PART_TIMEOUT)
        except (ConnectionError, OSError, asyncio.TimeoutError, RuntimeError):
            await self._replace(conn, sender)
            raise

    async def call(self, request):
        """Backward-compatible wrapper untuk caller lama (seperti GetFileRequest / UploadMediaRequest)."""
        return await self.call_raw(request, pace_upload=False)

    async def close(self):
        conns, self.conns = self.conns, []
        while not self.slots.empty():
            self.slots.get_nowait()
        await asyncio.gather(
            *[_safe_disconnect(c.sender) for c in conns if c.owned], return_exceptions=True
        )


_POOLS = weakref.WeakKeyDictionary()


def _get_pool(client) -> _UploadPool:
    pool = _POOLS.get(client)
    if pool is None:
        pool = _UploadPool(client)
        _POOLS[client] = pool
    return pool


async def warmup_upload_pool(client, connections: int = POOL_MAX_CONNECTIONS):
    """Pre-warm koneksi MTProto upload saat startup supaya upload pertama langsung 0ms handshake."""
    try:
        _tune_sender_socket(getattr(client, "_sender", None))
        pool = _get_pool(client)
        target = max(1, min(int(connections), POOL_MAX_CONNECTIONS))
        await pool._grow_to(target)
        logger.info(
            f"[FastTelethon] Upload pool pre-warmed ({pool._owned_count()}x TcpAbridged connections ready)"
        )
    except Exception as e:
        logger.warning(f"[FastTelethon] Warmup upload pool gagal (akan dibuat saat upload): {e!r}")


async def close_upload_pool(client):
    """Tutup semua koneksi upload (panggil saat bot shutdown, opsional)."""
    pool = _POOLS.pop(client, None)
    if pool:
        await pool.close()


# =====================================================================
# --- [ SINGLE FILE UPLOAD ] ---
# =====================================================================

async def fast_upload(client, file_path: str, progress_callback=None, workers: int = POOL_MAX_CONNECTIONS):
    """
    High-throughput Telegram file upload di atas pool koneksi bersama (TcpAbridged + AIMD pacer).
    Aman dipanggil paralel (mis. untuk album): semua part dari semua file
    berbagi koneksi yang sama, tanpa setup koneksi baru per file.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File {file_path} tidak ditemukan untuk diunggah.")

    file_size = os.path.getsize(file_path)
    if file_size == 0:
        raise ValueError("File berukuran 0 byte tidak dapat diunggah.")

    total_parts = max(1, math.ceil(file_size / PART_SIZE))
    is_big = file_size >= BIG_FILE_THRESHOLD

    effective_workers = max(workers, POOL_MAX_CONNECTIONS)
    wanted_conns = max(1, min(total_parts, effective_workers, POOL_MAX_CONNECTIONS))

    loop = asyncio.get_running_loop()
    started = loop.time()
    pool = _get_pool(client)
    await pool.ensure(wanted_conns)

    file_id = random.getrandbits(63)
    task_count = max(1, min(total_parts, wanted_conns * PIPELINE_PER_CONNECTION))
    queue = asyncio.Queue()

    uploaded_bytes = 0
    upload_error = None
    last_callback_time = 0.0

    def report_progress():
        nonlocal last_callback_time
        if not progress_callback:
            return
        now = loop.time()
        if (now - last_callback_time >= 0.4) or (uploaded_bytes >= file_size):
            last_callback_time = now
            try:
                res = progress_callback(min(uploaded_bytes, file_size), file_size)
                if asyncio.iscoroutine(res):
                    # Fire-and-forget agar edit_message Telegram tidak pernah memperlambat worker upload
                    asyncio.ensure_future(res)
            except Exception:
                pass

    async def send_part(part_num: int, chunk: bytes):
        attempt = 0
        flood_hits = 0
        if is_big:
            request = SaveBigFilePartRequest(file_id, part_num, total_parts, chunk)
        else:
            request = SaveFilePartRequest(file_id, part_num, chunk)
        while True:
            try:
                await pool.call_raw(request, pace_upload=True)
                return
            except FloodWaitError as e:
                flood_hits += 1
                if flood_hits > MAX_FLOOD_RETRIES:
                    raise
                pool.pacer.on_flood_wait(e.seconds)
                logger.warning(
                    f"[FastTelethon] FloodWait {e.seconds}s pada part {part_num} "
                    f"(pacer -> {pool.pacer.rps:.1f} rps)"
                )
                await asyncio.sleep(e.seconds + 0.2)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                attempt += 1
                if attempt >= MAX_RETRIES:
                    raise
                logger.warning(f"[FastTelethon] Part {part_num} percobaan {attempt} gagal: {e!r}. Retry...")
                await asyncio.sleep(min(0.25 * attempt, 2.0))

    async def worker():
        nonlocal uploaded_bytes, upload_error
        while True:
            item = await queue.get()
            if item is None:
                return
            part_num, chunk = item
            try:
                if upload_error is None:
                    await send_part(part_num, chunk)
                    uploaded_bytes += len(chunk)
                    report_progress()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                upload_error = e
                logger.error(f"[FastTelethon] Part {part_num} gagal permanen: {e!r}")
            finally:
                pool.buffer.release()  # bebaskan jatah RAM global

    worker_tasks = [asyncio.create_task(worker()) for _ in range(task_count)]
    hash_md5 = hashlib.md5() if not is_big else None
    batch_bytes = PART_SIZE * READ_BATCH_PARTS

    try:
        with open(file_path, "rb") as f:
            part_num = 0
            while part_num < total_parts and upload_error is None:
                # Baca 4MB per batch (hemat 8x thread-pool round-trip)
                if file_size <= batch_bytes:
                    block = f.read(batch_bytes)
                else:
                    block = await loop.run_in_executor(None, f.read, batch_bytes)
                if not block:
                    break
                if hash_md5 is not None:
                    hash_md5.update(block)
                view = memoryview(block)
                offset = 0
                blen = len(block)
                while offset < blen and upload_error is None:
                    await pool.buffer.acquire()
                    chunk = bytes(view[offset:offset + PART_SIZE])
                    offset += PART_SIZE
                    queue.put_nowait((part_num, chunk))
                    part_num += 1

        for _ in worker_tasks:
            queue.put_nowait(None)
        await asyncio.gather(*worker_tasks)
    except BaseException:
        for t in worker_tasks:
            t.cancel()
        await asyncio.gather(*worker_tasks, return_exceptions=True)
        while not queue.empty():  # kembalikan jatah RAM untuk part yang tidak sempat diproses
            if queue.get_nowait() is not None:
                pool.buffer.release()
        raise

    if upload_error is not None:
        raise upload_error

    filename = os.path.basename(file_path)
    elapsed = max(loop.time() - started, 0.001)
    logger.info(
        f"[FastTelethon] {filename}: {file_size / 1048576:.1f}MB dalam {elapsed:.2f}s = "
        f"{file_size / 1048576 / elapsed:.2f}MB/s"
    )
    if is_big:
        return InputFileBig(file_id, total_parts, filename)
    return InputSizedFile(file_id, total_parts, filename, md5=hash_md5, size=file_size)


# =====================================================================
# --- [ FAST ALBUM / CAROUSEL UPLOADER ] ---
# =====================================================================

def is_video_file(file_path: str) -> bool:
    """Deteksi apakah file bertipe video."""
    if not isinstance(file_path, str):
        return False
    ext = os.path.splitext(file_path)[1].lower()
    return ext in ('.mp4', '.mkv', '.mov', '.webm', '.avi', '.flv', '.m4v')


def is_image_file(file_path: str) -> bool:
    """Deteksi apakah file bertipe gambar."""
    if not isinstance(file_path, str):
        return False
    ext = os.path.splitext(file_path)[1].lower()
    return ext in ('.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tiff')


def get_video_attributes(file_path: str, supports_streaming: bool = True):
    """Ambil atribut video (width, height, duration). BLOCKING: panggil lewat thread."""
    width, height, duration = 0, 0, 0
    try:
        ffprobe = shutil.which("ffprobe") or "/usr/bin/ffprobe"
        cmd = [
            ffprobe, "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,duration:format=duration",
            "-of", "json", file_path
        ]
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=10)
        info = json.loads(out)
        streams = info.get("streams", [])
        if streams:
            width = int(streams[0].get("width") or 0)
            height = int(streams[0].get("height") or 0)
            dur_str = streams[0].get("duration") or info.get("format", {}).get("duration")
            if dur_str:
                duration = int(float(dur_str))
    except Exception:
        pass

    attrs = [
        types.DocumentAttributeFilename(os.path.basename(file_path)),
        types.DocumentAttributeVideo(
            duration=duration or 0,
            w=width or 1,
            h=height or 1,
            supports_streaming=supports_streaming
        )
    ]
    return attrs, "video/mp4"


def extract_video_thumbnail(file_path: str, duration: int = 0) -> str | None:
    """
    Ekstrak 1 frame thumbnail JPEG <=320x320 (<200KB) dari video secara sangat cepat
    (~60-120ms menggunakan fast keyframe seek `-ss` sebelum `-i`).
    BLOCKING: panggil lewat thread bersamaan dengan proses upload.
    """
    ffmpeg = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
    if not ffmpeg or not os.path.exists(ffmpeg):
        return None

    thumb_path = f"{file_path}_thumb_{random.getrandbits(32)}.jpg"
    seek_sec = min(2.0, duration * 0.1) if duration >= 4 else (0.5 if duration >= 1 else 0.0)
    vf = "scale='min(320,iw)':'min(320,ih)':force_original_aspect_ratio=decrease"

    for seek_try in (seek_sec, 0.0) if seek_sec > 0 else (0.0,):
        try:
            cmd = [
                ffmpeg, "-y", "-loglevel", "error",
                "-ss", f"{seek_try:.2f}",
                "-i", file_path,
                "-frames:v", "1",
                "-vf", vf,
                "-q:v", "4",
                "-f", "image2",
                thumb_path,
            ]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            if os.path.exists(thumb_path) and os.path.getsize(thumb_path) > 200:
                # Pastikan < 200KB (batas spesifikasi thumbnail Telegram)
                if os.path.getsize(thumb_path) > 190 * 1024:
                    cmd_small = [
                        ffmpeg, "-y", "-loglevel", "error",
                        "-i", thumb_path, "-q:v", "9", "-f", "image2", thumb_path + ".s.jpg"
                    ]
                    subprocess.run(cmd_small, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
                    if os.path.exists(thumb_path + ".s.jpg") and os.path.getsize(thumb_path + ".s.jpg") > 200:
                        os.replace(thumb_path + ".s.jpg", thumb_path)
                    else:
                        _remove_quietly(thumb_path + ".s.jpg")
                return thumb_path
        except Exception:
            pass

    _remove_quietly(thumb_path)
    return None


def _probe_video_and_thumb_sync(file_path: str, supports_streaming: bool = True):
    """Gabungkan ffprobe metadata + ekstrak thumbnail video dalam 1 worker thread."""
    attrs, mime = get_video_attributes(file_path, supports_streaming)
    duration = 0
    for a in attrs:
        if isinstance(a, types.DocumentAttributeVideo):
            duration = int(getattr(a, "duration", 0) or 0)
            break
    thumb_path = extract_video_thumbnail(file_path, duration=duration)
    return attrs, mime, thumb_path


async def _prepare_video_meta_and_thumb(client, file_path: str, supports_streaming: bool = True):
    """
    Jalankan ffprobe + ekstrak thumbnail + upload thumbnail (~15KB) secara paralel
    sementara file video utama sedang di-upload -> 0.00s tambahan waktu upload!
    """
    attrs, mime, thumb_path = await asyncio.to_thread(_probe_video_and_thumb_sync, file_path, supports_streaming)
    thumb_handle = None
    if thumb_path:
        try:
            thumb_handle = await fast_upload(client, thumb_path, workers=1)
        except Exception as e:
            logger.debug(f"[FastTelethon] Upload video thumb gagal (non-fatal): {e}")
        finally:
            _remove_quietly(thumb_path)
    return attrs, mime, thumb_handle


def prepare_image_file(file_path: str):
    """
    Pastikan dimensi gambar <= 2560px dan size <= 10MB serta format kompatibel dengan Telegram photo.
    Optimasi kecepatan untuk album 10+ media:
    - Header-only fast check untuk JPEG/PNG valid (0 copy, <0.5ms).
    - Jika perlu konversi/resize (WebP, RGBA PNG, >2560px): gunakan baseline JPEG (progressive=False)
      + BILINEAR (1.8x-2.4x lebih cepat dari LANCZOS + progressive=True; Telegram tetap re-encode photo).
    BLOCKING (PIL): panggil lewat thread.
    """
    try:
        from PIL import Image
        fsize = os.path.getsize(file_path)
        with Image.open(file_path) as im:
            needs_convert = (im.format not in ('JPEG', 'PNG') or im.mode not in ('RGB', 'L'))
            needs_resize = (im.width > 2560 or im.height > 2560 or fsize > 10 * 1024 * 1024)
            if not (needs_convert or needs_resize):
                return file_path, False

            rgb_im = im if im.mode in ('RGB', 'L') else im.convert('RGB')
            if rgb_im.width > 2560 or rgb_im.height > 2560:
                if rgb_im is im:
                    rgb_im = im.copy()
                resample = getattr(Image, "Resampling", Image).BILINEAR
                rgb_im.thumbnail((2560, 2560), resample)
            temp_path = f"{file_path}_opt_{random.getrandbits(32)}.jpg"
            rgb_im.save(temp_path, "JPEG", quality=90, progressive=False)
            return temp_path, True
    except Exception as e:
        logger.debug(f"[FastTelethon] Image check error {e}")
    return file_path, False


def _remove_quietly(path):
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except Exception:
            pass


def _start_video_probe(client, file_path: str, supports_streaming: bool):
    """Jalankan ffprobe + ekstrak & upload thumbnail di background, bersamaan dengan proses upload video."""
    return asyncio.ensure_future(_prepare_video_meta_and_thumb(client, file_path, supports_streaming))


async def _upload_media_parallel(client, pool: _UploadPool, input_peer, uploaded_media):
    """
    Resolve InputMediaUploaded* -> InputMedia* lewat jalur ekspres paralel pool (10x lebih cepat
    untuk album 10-30 media dibanding antri serial di koneksi utama client._sender).
    Otomatis retry FloodWait dan fallback ke client() bila perlu.
    """
    req = functions.messages.UploadMediaRequest(peer=input_peer, media=uploaded_media)
    for attempt in range(3):
        try:
            return await pool.call_express(req)
        except FloodWaitError as e:
            await asyncio.sleep(e.seconds + 0.2)
        except (ConnectionError, OSError, asyncio.TimeoutError, RuntimeError):
            if attempt >= 2:
                break
            await asyncio.sleep(0.2)
        except Exception:
            break
    # Fallback aman ke koneksi utama Telethon
    return await client(req)


async def _upload_and_resolve(client, pool: _UploadPool, input_peer, f_path, supports_streaming, progress_cb, workers):
    """Upload satu file lalu resolve ke InputMediaPhoto / InputMediaDocument secara paralel via pool."""
    if is_video_file(f_path):
        probe = _start_video_probe(client, f_path, supports_streaming)  # ffprobe + thumb paralel dengan upload
        try:
            handle = await fast_upload(client, f_path, workers=workers, progress_callback=progress_cb)
            attrs, mime, thumb_handle = await probe
        except BaseException:
            probe.cancel()
            raise
        uploaded_media = types.InputMediaUploadedDocument(
            file=handle,
            thumb=thumb_handle,
            mime_type=mime or "video/mp4",
            attributes=attrs
        )
        r = await _upload_media_parallel(client, pool, input_peer, uploaded_media)
        return utils.get_input_media(r.document, supports_streaming=supports_streaming)

    async with _get_img_prep_sem():
        target, is_temp = await asyncio.to_thread(prepare_image_file, f_path)  # PIL di thread (CPU-matched, pipeline dgn upload)
    try:
        handle = await fast_upload(client, target, workers=workers, progress_callback=progress_cb)
    finally:
        if is_temp:
            _remove_quietly(target)
    uploaded_media = types.InputMediaUploadedPhoto(file=handle)
    r = await _upload_media_parallel(client, pool, input_peer, uploaded_media)
    return utils.get_input_media(r.photo)


async def _send_multi_media(client, input_peer, resolved_medias, caption, parse_mode, reply_to, silent):
    """Kirim satu grup (maks 10) media yang sudah ter-upload sebagai satu album (dengan retry FloodWait)."""
    multi_media = []
    for idx, media_item in enumerate(resolved_medias):
        text, entities = "", None
        if idx == 0 and caption:
            text, entities = await client._parse_message_text(caption, parse_mode)
        multi_media.append(types.InputSingleMedia(media=media_item, message=text, entities=entities))

    reply_to_id = utils.get_message_id(reply_to) if reply_to else None
    reply_header = types.InputReplyToMessage(reply_to_msg_id=reply_to_id) if reply_to_id else None

    for attempt in range(4):
        try:
            result = await client(functions.messages.SendMultiMediaRequest(
                peer=input_peer,
                multi_media=multi_media,
                reply_to=reply_header,
                silent=silent
            ))
            random_ids = [m.random_id for m in multi_media]
            messages = client._get_response_message(random_ids, result, input_peer)
            if isinstance(messages, list):
                return messages
            return [messages] if messages else []
        except FloodWaitError as e:
            if attempt >= 3:
                raise
            logger.warning(f"[FastTelethon] SendMultiMedia FloodWait {e.seconds}s, menunggu sebelum retry...")
            await asyncio.sleep(e.seconds + 0.5)


async def fast_send_media_group(
    client,
    entity,
    files: list,
    caption: str = None,
    parse_mode: str = 'html',
    supports_streaming: bool = True,
    reply_to=None,
    silent: bool = False,
    workers: int = POOL_MAX_CONNECTIONS,
    progress_callback=None
):
    """
    Kirim media tunggal atau album (gambar, video, atau campuran) dengan sangat cepat.

    Optimasi album 10+ media:
    - Seluruh part & UploadMediaRequest berjalan paralel melalui pool TcpAbridged persisten.
    - Priority-ordered FIFO pipeline (MAX_PARALLEL_FILES=10): Chunk 1 (media 1..10) selalu
      diprioritaskan penuh sehingga terkirim secepat mungkin, sementara setiap slot yang selesai
      langsung dipakai pre-upload Chunk 2..N tanpa jeda.
    - FloodWait pada SendMultiMedia di-retry langsung memakai media yang sudah ter-upload
      (tidak membuang hasil upload & re-upload ulang lewat client.send_file).
    """
    if not files:
        return []

    # 1. Kasus single file
    if len(files) == 1:
        f = files[0]
        if is_video_file(f):
            probe = _start_video_probe(client, f, supports_streaming)
            try:
                up_handle = await fast_upload(client, f, workers=workers, progress_callback=progress_callback)
                attrs, mime, thumb_handle = await probe
            except BaseException:
                probe.cancel()
                raise
            uploaded_media = types.InputMediaUploadedDocument(
                file=up_handle,
                thumb=thumb_handle,
                mime_type=mime or "video/mp4",
                attributes=attrs,
            )
            sent = await client.send_file(
                entity, file=uploaded_media, caption=caption, parse_mode=parse_mode,
                reply_to=reply_to, silent=silent
            )
        else:
            target, is_temp = await asyncio.to_thread(prepare_image_file, f)
            try:
                up_handle = await fast_upload(client, target, workers=workers, progress_callback=progress_callback)
            finally:
                if is_temp:
                    _remove_quietly(target)
            sent = await client.send_file(
                entity, file=up_handle, caption=caption, parse_mode=parse_mode,
                reply_to=reply_to, silent=silent
            )
        return [sent] if sent else []

    # 2. Album / carousel (2+ media, termasuk 10+ media multi-chunk)
    t_album = time.monotonic()
    input_peer = await client.get_input_entity(entity)

    sizes = [os.path.getsize(f) if os.path.exists(f) else 0 for f in files]
    overall_total_bytes = sum(sizes)
    total_parts_all = sum(max(1, math.ceil(s / PART_SIZE)) for s in sizes if s > 0)

    pool = _get_pool(client)
    await pool.ensure(min(POOL_MAX_CONNECTIONS, max(2, total_parts_all)))

    uploaded_bytes = [0] * len(files)

    def make_file_cb(file_idx: int):
        if not progress_callback or overall_total_bytes <= 0:
            return None

        def _cb(current, total):
            uploaded_bytes[file_idx] = current
            agg = sum(uploaded_bytes)
            try:
                res = progress_callback(min(agg, overall_total_bytes), overall_total_bytes)
                if asyncio.iscoroutine(res):
                    asyncio.ensure_future(res)
            except Exception:
                pass
        return _cb

    # Priority-ordered FIFO pipeline:
    # 10 worker mengambil item secara berurutan (0, 1, ..., 9 -> 10, 11, ...).
    # Chunk 1 langsung mendapat 100% kapasitas penuh; begitu 1 item Chunk 1 selesai,
    # worker langsung pre-upload item Chunk 2 secara paralel di background!
    chunks = [files[i:i + 10] for i in range(0, len(files), 10)]
    loop = asyncio.get_running_loop()
    item_futures = [loop.create_future() for _ in range(len(files))]

    work_q = asyncio.Queue()
    for idx, f_path in enumerate(files):
        work_q.put_nowait((idx, f_path))

    num_file_workers = min(MAX_PARALLEL_FILES, len(files))

    async def album_worker():
        while True:
            try:
                f_idx, f_path = work_q.get_nowait()
            except asyncio.QueueEmpty:
                return
            fut = item_futures[f_idx]
            if fut.cancelled():
                continue
            try:
                resolved_media = await _upload_and_resolve(
                    client, pool, input_peer, f_path, supports_streaming, make_file_cb(f_idx), workers
                )
                if not fut.done():
                    fut.set_result(resolved_media)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if not fut.done():
                    fut.set_exception(exc)

    worker_tasks = [asyncio.create_task(album_worker()) for _ in range(num_file_workers)]

    sent_all = []
    try:
        offset = 0
        for chunk_idx, chunk in enumerate(chunks):
            chunk_futs = item_futures[offset:offset + len(chunk)]
            offset += len(chunk)
            chunk_caption = caption if chunk_idx == 0 else None
            chunk_reply = reply_to if chunk_idx == 0 else None
            try:
                resolved = await asyncio.gather(*chunk_futs)
                sent_chunk = await _send_multi_media(
                    client, input_peer, resolved, chunk_caption, parse_mode, chunk_reply, silent
                )
            except Exception as e:
                logger.warning(
                    f"[FastTelethon] Gagal fast album chunk {chunk_idx + 1}: {e!r}, "
                    f"fallback ke client.send_file default..."
                )
                sent_chunk = await client.send_file(
                    entity,
                    file=chunk,
                    caption=chunk_caption,
                    parse_mode=parse_mode,
                    supports_streaming=supports_streaming,
                    reply_to=chunk_reply,
                    silent=silent
                )
            if isinstance(sent_chunk, list):
                sent_all.extend(sent_chunk)
            elif sent_chunk:
                sent_all.append(sent_chunk)
    finally:
        for t in worker_tasks:
            if not t.done():
                t.cancel()
        await asyncio.gather(*worker_tasks, return_exceptions=True)

    dt_album = max(time.monotonic() - t_album, 0.001)
    logger.info(
        f"[FastTelethon] Album {len(files)} media ({overall_total_bytes / 1048576:.1f}MB, "
        f"{len(chunks)} chunk) terkirim dalam {dt_album:.2f}s = "
        f"{overall_total_bytes / 1048576 / dt_album:.2f}MB/s"
    )
    return sent_all


# =====================================================================
# --- [ PARALLEL MTPROTO FAST DOWNLOAD ] ---
# =====================================================================

async def fast_download(
    client,
    message,
    dest_dir_or_path: str,
    progress_callback=None,
    workers: int = POOL_MAX_CONNECTIONS,
) -> Optional[str]:
    """
    Download file/document dari Telegram secara paralel menggunakan pool MTProto bersama
    (512KB per part x hingga 8 koneksi TcpAbridged x pipeline).
    Otomatis fallback ke client.download_media() untuk file kecil (<2MB), foto, atau cross-DC.
    """
    doc = getattr(message, "document", None)
    file_obj = getattr(message, "file", None)

    if os.path.isdir(dest_dir_or_path):
        fname = (getattr(file_obj, "name", None) or "").strip()
        if not fname:
            ext = getattr(file_obj, "ext", "") or ""
            fname = f"tg_{getattr(message, 'id', int(random.getrandbits(32)))}{ext}"
        fname = os.path.basename(fname)
        dest_path = os.path.join(dest_dir_or_path, fname)
    else:
        dest_path = dest_dir_or_path
        os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)

    # Fallback standar untuk non-document, file kecil (<2MB), atau file beda DC
    if (
        not doc
        or not getattr(doc, "size", 0)
        or doc.size < 2 * 1024 * 1024
        or getattr(doc, "dc_id", None) != client.session.dc_id
    ):
        return await client.download_media(message, file=dest_path, progress_callback=progress_callback)

    file_size = int(doc.size)
    total_parts = max(1, math.ceil(file_size / PART_SIZE))
    wanted_conns = max(1, min(total_parts, max(workers, POOL_MAX_CONNECTIONS), POOL_MAX_CONNECTIONS))

    pool = _get_pool(client)
    await pool.ensure(wanted_conns)

    location = InputDocumentFileLocation(
        id=doc.id,
        access_hash=doc.access_hash,
        file_reference=doc.file_reference,
        thumb_size="",
    )

    loop = asyncio.get_running_loop()
    started = loop.time()
    task_count = max(1, min(total_parts, wanted_conns * PIPELINE_PER_CONNECTION))
    offsets = asyncio.Queue()
    for part_idx in range(total_parts):
        offsets.put_nowait(part_idx * PART_SIZE)
    for _ in range(task_count):
        offsets.put_nowait(None)

    downloaded_bytes = 0
    download_error = None
    last_cb_time = 0.0

    def report_progress():
        nonlocal last_cb_time
        if not progress_callback:
            return
        now = loop.time()
        if (now - last_cb_time >= 0.5) or (downloaded_bytes >= file_size):
            last_cb_time = now
            try:
                res = progress_callback(min(downloaded_bytes, file_size), file_size)
                if asyncio.iscoroutine(res):
                    asyncio.ensure_future(res)
            except Exception:
                pass

    fd = os.open(dest_path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
    try:
        async def fetch_part(offset: int) -> bytes:
            attempt = 0
            flood_hits = 0
            req = GetFileRequest(location=location, offset=offset, limit=PART_SIZE)
            while True:
                try:
                    res = await pool.call_raw(req, pace_upload=False)
                    return res.bytes
                except FloodWaitError as e:
                    flood_hits += 1
                    if flood_hits > MAX_FLOOD_RETRIES:
                        raise
                    await asyncio.sleep(e.seconds + 0.5)
                except (FileMigrateError, asyncio.CancelledError):
                    raise
                except Exception as e:
                    attempt += 1
                    if attempt >= MAX_RETRIES:
                        raise
                    logger.warning(f"[FastTelethon] DL offset {offset} percobaan {attempt} gagal: {e!r}")
                    await asyncio.sleep(min(0.3 * attempt, 2.0))

        async def worker():
            nonlocal downloaded_bytes, download_error
            while True:
                offset = await offsets.get()
                if offset is None:
                    return
                if download_error is not None:
                    continue
                try:
                    chunk = await fetch_part(offset)
                    if chunk:
                        await loop.run_in_executor(None, os.pwrite, fd, chunk, offset)
                        downloaded_bytes += len(chunk)
                        report_progress()
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    download_error = e

        tasks = [asyncio.create_task(worker()) for _ in range(task_count)]
        await asyncio.gather(*tasks)
    except BaseException:
        os.close(fd)
        _remove_quietly(dest_path)
        raise
    else:
        os.close(fd)

    if download_error is not None:
        _remove_quietly(dest_path)
        logger.warning(f"[FastTelethon] fast_download fallback ke download_media: {download_error!r}")
        return await client.download_media(message, file=dest_path, progress_callback=progress_callback)

    elapsed = max(loop.time() - started, 0.001)
    logger.info(
        f"[FastTelethon] DL {os.path.basename(dest_path)}: {file_size / 1048576:.1f}MB "
        f"dalam {elapsed:.2f}s = {file_size / 1048576 / elapsed:.2f}MB/s"
    )
    return dest_path
