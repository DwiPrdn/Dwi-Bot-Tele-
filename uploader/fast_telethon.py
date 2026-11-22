import os
import math
import json
import socket
import shutil
import random
import asyncio
import logging
import hashlib
import weakref
import subprocess

from telethon import utils
from telethon.errors import FloodWaitError
from telethon.network import MTProtoSender
from telethon.tl import types, functions
from telethon.tl.functions.upload import SaveBigFilePartRequest, SaveFilePartRequest
from telethon.tl.types import InputFileBig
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

# --- Tuning ---------------------------------------------------------------
POOL_MAX_CONNECTIONS = 16       # koneksi MTProto persisten yang dibagi SEMUA upload (VPS high-bandwidth)
PIPELINE_PER_CONNECTION = 3     # request yang boleh in-flight per koneksi (48 part in-flight maks)
MAX_BUFFERED_PARTS = 64         # batas part di RAM sekaligus (64 x 512KB = 32MB) untuk semua upload
MAX_PARALLEL_FILES = 16         # file album yang di-upload bersamaan
READ_BATCH_PARTS = 8            # baca 4MB sekali jalan dari disk agar minim overhead thread executor
PART_TIMEOUT = 90               # detik; koneksi yang macet akan diganti otomatis
MAX_RETRIES = 5
MAX_FLOOD_RETRIES = 5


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


# =====================================================================
# --- [ CONNECTION POOL (dipakai bersama oleh semua upload) ] ---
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
    Pool koneksi MTProto persisten per client.

    Sebelumnya setiap fast_upload() membuka & menutup koneksi sendiri, jadi album
    10 foto = 10x setup koneksi. Sekarang koneksi dibuat sekali, dipakai ulang, dan
    part dari SEMUA file (album) lewat slot yang sama sehingga bandwidth terbagi rata.
    """

    def __init__(self, client):
        self.client = client
        self.conns = []
        self.slots = asyncio.Queue()
        self.buffer = asyncio.Semaphore(MAX_BUFFERED_PARTS)
        self._grow_lock = asyncio.Lock()

    def _owned_count(self):
        return sum(1 for c in self.conns if c.owned)

    def _add(self, conn):
        self.conns.append(conn)
        for _ in range(PIPELINE_PER_CONNECTION):
            self.slots.put_nowait(conn)

    async def _make_sender(self):
        client = self.client
        dc = await client._get_dc(client.session.dc_id)
        sender = MTProtoSender(client.session.auth_key, loggers=client._log)
        await sender.connect(
            client._connection(
                dc.ip_address, dc.port, dc.id,
                loggers=client._log, proxy=client._proxy,
            )
        )
        _tune_sender_socket(sender)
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

    async def call(self, request):
        """Kirim satu request lewat slot yang bebas (menunggu bila semua slot sibuk)."""
        conn = await self.slots.get()
        sender = conn.sender
        try:
            return await asyncio.wait_for(self.client._call(sender, request), PART_TIMEOUT)
        except (ConnectionError, OSError, asyncio.TimeoutError):
            await self._replace(conn, sender)
            raise
        finally:
            self.slots.put_nowait(conn)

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


async def warmup_upload_pool(client, connections: int = 8):
    """Pre-warm koneksi MTProto upload saat startup supaya upload pertama langsung 0ms handshake."""
    try:
        _tune_sender_socket(getattr(client, "_sender", None))
        pool = _get_pool(client)
        target = max(1, min(int(connections), POOL_MAX_CONNECTIONS))
        await pool._grow_to(target)
        logger.info(f"[FastTelethon] Upload pool pre-warmed ({pool._owned_count()} MTProto connections ready)")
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

async def fast_upload(client, file_path: str, progress_callback=None, workers: int = 12):
    """
    High-throughput Telegram file upload di atas pool koneksi bersama.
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

    # Gunakan paralelisme penuh sesuai jumlah part agar file 1-10MB pun terkirim dalam ~1 RTT
    effective_workers = max(workers, POOL_MAX_CONNECTIONS) if is_big else max(workers, 12)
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
        if (now - last_callback_time >= 0.5) or (uploaded_bytes >= file_size):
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
        while True:
            if is_big:
                request = SaveBigFilePartRequest(file_id, part_num, total_parts, chunk)
            else:
                request = SaveFilePartRequest(file_id, part_num, chunk)
            try:
                await pool.call(request)
                return
            except FloodWaitError as e:
                flood_hits += 1
                if flood_hits > MAX_FLOOD_RETRIES:
                    raise
                logger.warning(f"[FastTelethon] FloodWait {e.seconds}s pada part {part_num}, menunggu...")
                await asyncio.sleep(e.seconds + 1)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                attempt += 1
                if attempt >= MAX_RETRIES:
                    raise
                logger.warning(f"[FastTelethon] Part {part_num} percobaan {attempt} gagal: {e!r}. Retry...")
                await asyncio.sleep(min(attempt, 3))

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
        f"[FastTelethon] {filename}: {file_size / 1048576:.1f}MB dalam {elapsed:.1f}s = "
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


def prepare_image_file(file_path: str):
    """
    Pastikan dimensi gambar <= 2560px dan size <= 10MB serta format kompatibel dengan Telegram photo.
    Jika perlu di-resize / dikonversi, buat file JPEG temporary yang valid.
    BLOCKING (PIL): panggil lewat thread.
    """
    try:
        from PIL import Image
        with Image.open(file_path) as im:
            needs_convert = (im.format not in ('JPEG', 'PNG') or im.mode not in ('RGB', 'L'))
            needs_resize = (im.width > 2560 or im.height > 2560 or os.path.getsize(file_path) > 10 * 1024 * 1024)
            if needs_convert or needs_resize:
                rgb_im = im.convert('RGB')
                if im.width > 2560 or im.height > 2560:
                    rgb_im.thumbnail((2560, 2560), Image.LANCZOS)
                temp_path = f"{file_path}_opt_{random.getrandbits(32)}.jpg"
                rgb_im.save(temp_path, "JPEG", quality=92, progressive=True)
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


def _start_video_probe(file_path: str, supports_streaming: bool):
    """Jalankan ffprobe di thread, bersamaan dengan proses upload."""
    return asyncio.ensure_future(asyncio.to_thread(get_video_attributes, file_path, supports_streaming))


async def _upload_and_resolve(client, input_peer, f_path, supports_streaming, progress_cb, workers):
    """Upload satu file lalu resolve ke InputMediaPhoto / InputMediaDocument."""
    if is_video_file(f_path):
        probe = _start_video_probe(f_path, supports_streaming)  # ffprobe paralel dengan upload
        try:
            handle = await fast_upload(client, f_path, workers=workers, progress_callback=progress_cb)
            attrs, mime = await probe
        except BaseException:
            probe.cancel()
            raise
        uploaded_media = types.InputMediaUploadedDocument(
            file=handle,
            mime_type=mime or "video/mp4",
            attributes=attrs
        )
        r = await client(functions.messages.UploadMediaRequest(peer=input_peer, media=uploaded_media))
        return utils.get_input_media(r.document, supports_streaming=supports_streaming)

    target, is_temp = await asyncio.to_thread(prepare_image_file, f_path)  # PIL tidak memblokir loop
    try:
        handle = await fast_upload(client, target, workers=workers, progress_callback=progress_cb)
    finally:
        if is_temp:
            _remove_quietly(target)
    uploaded_media = types.InputMediaUploadedPhoto(file=handle)
    r = await client(functions.messages.UploadMediaRequest(peer=input_peer, media=uploaded_media))
    return utils.get_input_media(r.photo)


async def _send_multi_media(client, input_peer, resolved_medias, caption, parse_mode, reply_to, silent):
    """Kirim satu grup (maks 10) media yang sudah ter-upload sebagai satu album."""
    multi_media = []
    for idx, media_item in enumerate(resolved_medias):
        text, entities = "", None
        if idx == 0 and caption:
            text, entities = await client._parse_message_text(caption, parse_mode)
        multi_media.append(types.InputSingleMedia(media=media_item, message=text, entities=entities))

    reply_to_id = utils.get_message_id(reply_to) if reply_to else None
    reply_header = types.InputReplyToMessage(reply_to_msg_id=reply_to_id) if reply_to_id else None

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


async def fast_send_media_group(
    client,
    entity,
    files: list,
    caption: str = None,
    parse_mode: str = 'html',
    supports_streaming: bool = True,
    reply_to=None,
    silent: bool = False,
    workers: int = 12,
    progress_callback=None
):
    """
    Kirim media tunggal atau album (gambar, video, atau campuran) dengan cepat.

    - Semua file di-upload bersamaan lewat satu pool koneksi persisten.
    - Album > 10 media dipecah per 10; chunk berikutnya sudah ter-upload
      saat chunk sebelumnya dikirim.
    """
    if not files:
        return []

    # 1. Kasus single file
    if len(files) == 1:
        f = files[0]
        if is_video_file(f):
            probe = _start_video_probe(f, supports_streaming)
            try:
                up_handle = await fast_upload(client, f, workers=workers, progress_callback=progress_callback)
                attrs, mime = await probe
            except BaseException:
                probe.cancel()
                raise
            sent = await client.send_file(
                entity, file=up_handle, caption=caption, parse_mode=parse_mode,
                attributes=attrs, mime_type=mime, supports_streaming=supports_streaming,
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

    # 2. Album / carousel (2+ media)
    input_peer = await client.get_input_entity(entity)

    sizes = [os.path.getsize(f) for f in files if os.path.exists(f)]
    overall_total_bytes = sum(sizes)
    total_parts_all = sum(max(1, math.ceil(s / PART_SIZE)) for s in sizes)
    # Buka koneksi sekali di awal, paralel, sesuai total ukuran album
    await _get_pool(client).ensure(min(POOL_MAX_CONNECTIONS, max(2, total_parts_all)))

    uploaded_bytes_map = {f: 0 for f in files}

    def make_file_cb(f_path):
        if not progress_callback or overall_total_bytes <= 0:
            return None

        def _cb(current, total):
            uploaded_bytes_map[f_path] = current
            agg = sum(uploaded_bytes_map.values())
            try:
                res = progress_callback(agg, overall_total_bytes)
                if asyncio.iscoroutine(res):
                    asyncio.ensure_future(res)
            except Exception:
                pass
        return _cb

    file_sem = asyncio.Semaphore(MAX_PARALLEL_FILES)

    async def prepare(f_path):
        async with file_sem:  # FIFO: file di album awal mulai upload lebih dulu
            return await _upload_and_resolve(
                client, input_peer, f_path, supports_streaming, make_file_cb(f_path), workers
            )

    chunks = [files[i:i + 10] for i in range(0, len(files), 10)]
    # Semua chunk mulai di-upload sekarang; pengiriman tetap berurutan di bawah
    chunk_tasks = [
        asyncio.ensure_future(asyncio.gather(*[prepare(f) for f in chunk])) for chunk in chunks
    ]

    sent_all = []
    try:
        for chunk_idx, (chunk, task) in enumerate(zip(chunks, chunk_tasks)):
            chunk_caption = caption if chunk_idx == 0 else None
            chunk_reply = reply_to if chunk_idx == 0 else None
            try:
                resolved = await task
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
        for t in chunk_tasks:
            if not t.done():
                t.cancel()

    return sent_all
