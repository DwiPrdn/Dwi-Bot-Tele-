import os
import math
import random
import asyncio
import logging
import hashlib
import subprocess
import json

from telethon import utils
from telethon.tl import types, functions
from telethon.errors import FloodWaitError
from telethon.network import MTProtoSender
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

# Batasi jumlah upload file simultan. Total koneksi = upload simultan x workers.
_GLOBAL_UPLOAD_SEMAPHORE = asyncio.Semaphore(8)

BIG_FILE_THRESHOLD = 10 * 1024 * 1024  # 10MB (spesifikasi resmi MTProto Telegram)
PART_SIZE = 512 * 1024                 # 512KB per chunk (maksimum Telegram)
PIPELINE_PER_CONNECTION = 2            # request yang boleh "in-flight" per koneksi
MAX_RETRIES = 5
MAX_FLOOD_RETRIES = 5


async def _create_senders(client, count: int):
    """
    Buka `count` koneksi MTProto terpisah ke DC akun yang sama.
    Koneksi baru memakai auth_key session yang sudah ada, jadi tidak perlu
    ExportAuthorization/ImportAuthorization (itu hanya dibutuhkan untuk DC lain).

    Return: (senders_yang_dipakai, senders_yang_harus_ditutup)
    """
    dc = await client._get_dc(client.session.dc_id)
    auth_key = client.session.auth_key

    async def make():
        sender = MTProtoSender(auth_key, loggers=client._log)
        await sender.connect(
            client._connection(
                dc.ip_address,
                dc.port,
                dc.id,
                loggers=client._log,
                proxy=client._proxy,
            )
        )
        return sender

    results = await asyncio.gather(*[make() for _ in range(count)], return_exceptions=True)
    owned = [r for r in results if isinstance(r, MTProtoSender)]
    for r in results:
        if not isinstance(r, MTProtoSender):
            logger.warning(f"[FastTelethon] Gagal membuka koneksi tambahan: {r!r}")

    if owned:
        return owned, owned

    # Fallback: pakai koneksi utama client (tidak boleh ditutup oleh kita)
    logger.warning("[FastTelethon] Semua koneksi tambahan gagal, fallback ke koneksi utama.")
    return [client._sender], []


async def fast_upload(client, file_path: str, progress_callback=None, workers: int = 6):
    """
    High-throughput multi-connection Telegram file upload.

    Setiap worker memakai koneksi MTProto sendiri (bukan satu koneksi yang dibagi),
    dan tiap koneksi memproses beberapa request sekaligus (pipelining).
    Ada auto-retry, penanganan FloodWait, dan error pada satu part akan
    menggagalkan upload (tidak ada part yang terlewat diam-diam).
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File {file_path} tidak ditemukan untuk diunggah.")

    file_size = os.path.getsize(file_path)
    if file_size == 0:
        raise ValueError("File berukuran 0 byte tidak dapat diunggah.")

    total_parts = max(1, math.ceil(file_size / PART_SIZE))
    is_big = file_size >= BIG_FILE_THRESHOLD

    # Jumlah koneksi berdasarkan ukuran file
    if file_size < 2 * 1024 * 1024:
        connections = 1
    elif not is_big:
        connections = min(4, total_parts)
    else:
        connections = max(1, min(workers, total_parts, 8))

    file_id = random.getrandbits(63)
    loop = asyncio.get_running_loop()

    uploaded_bytes = 0
    upload_error = None
    last_callback_time = 0.0

    async with _GLOBAL_UPLOAD_SEMAPHORE:
        started = loop.time()
        senders, owned_senders = await _create_senders(client, connections)

        pipeline = PIPELINE_PER_CONNECTION if is_big else 1
        task_count = max(1, min(len(senders) * pipeline, total_parts))
        queue = asyncio.Queue(maxsize=task_count * 2)

        async def report_progress():
            nonlocal last_callback_time
            if not progress_callback:
                return
            now = loop.time()
            if (now - last_callback_time >= 0.5) or (uploaded_bytes >= file_size):
                last_callback_time = now
                try:
                    res = progress_callback(min(uploaded_bytes, file_size), file_size)
                    if asyncio.iscoroutine(res):
                        await res
                except Exception:
                    pass

        async def send_part(sender, part_num: int, chunk: bytes):
            attempt = 0
            flood_hits = 0
            while True:
                if is_big:
                    request = SaveBigFilePartRequest(file_id, part_num, total_parts, chunk)
                else:
                    request = SaveFilePartRequest(file_id, part_num, chunk)
                try:
                    await client._call(sender, request)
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

        async def worker(sender):
            nonlocal uploaded_bytes, upload_error
            while True:
                item = await queue.get()
                try:
                    if item is None:
                        return
                    if upload_error is not None:
                        continue  # kuras queue saja
                    part_num, chunk = item
                    try:
                        await send_part(sender, part_num, chunk)
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        upload_error = e
                        logger.error(f"[FastTelethon] Part {part_num} gagal permanen: {e!r}")
                        continue
                    uploaded_bytes += len(chunk)
                    await report_progress()
                finally:
                    queue.task_done()

        worker_tasks = [
            asyncio.create_task(worker(senders[i % len(senders)])) for i in range(task_count)
        ]

        hash_md5 = hashlib.md5() if not is_big else None
        try:
            with open(file_path, "rb") as f:
                for part_num in range(total_parts):
                    if upload_error is not None:
                        break
                    # Baca di thread terpisah supaya event loop tidak terblokir
                    chunk = await loop.run_in_executor(None, f.read, PART_SIZE)
                    if not chunk:
                        break
                    if hash_md5 is not None:
                        hash_md5.update(chunk)
                    await queue.put((part_num, chunk))

            for _ in worker_tasks:
                await queue.put(None)
            await asyncio.gather(*worker_tasks)
        except BaseException:
            for t in worker_tasks:
                t.cancel()
            await asyncio.gather(*worker_tasks, return_exceptions=True)
            raise
        finally:
            if owned_senders:
                await asyncio.gather(
                    *[s.disconnect() for s in owned_senders], return_exceptions=True
                )

    if upload_error is not None:
        raise upload_error

    filename = os.path.basename(file_path)
    elapsed = max(loop.time() - started, 0.001)
    logger.info(
        f"[FastTelethon] {filename}: {file_size / 1048576:.1f}MB dalam {elapsed:.1f}s = "
        f"{file_size / 1048576 / elapsed:.2f}MB/s ({len(senders)} koneksi)"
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
    """Ambil atribut video (width, height, duration) untuk MTProto document attribute."""
    width, height, duration = 0, 0, 0
    try:
        cmd = [
            "/usr/bin/ffprobe", "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,duration",
            "-of", "json", file_path
        ]
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=5)
        info = json.loads(out)
        streams = info.get("streams", [])
        if streams:
            width = int(streams[0].get("width") or 0)
            height = int(streams[0].get("height") or 0)
            dur_str = streams[0].get("duration")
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


async def _fast_send_single_album_chunk(
    client,
    input_peer,
    files: list,
    caption: str = None,
    parse_mode: str = 'html',
    reply_to=None,
    supports_streaming: bool = True,
    silent: bool = False,
    workers: int = 6,
    progress_cb_factory=None
):
    """
    Mengirim satu batch album (maksimal 10 media sesuai limit Telegram MTProto).
    Semua media di-upload paralel dan di-resolve via UploadMediaRequest sebelum dikirim bersama.
    """
    async def upload_and_resolve_single(f_path):
        is_vid = is_video_file(f_path)
        temp_path = None
        try:
            target_file = f_path
            if not is_vid:
                target_file, is_temp = prepare_image_file(f_path)
                if is_temp:
                    temp_path = target_file

            file_cb = progress_cb_factory(f_path) if progress_cb_factory else None
            handle = await fast_upload(client, target_file, workers=workers, progress_callback=file_cb)

            if is_vid:
                attrs, mime = get_video_attributes(f_path, supports_streaming=supports_streaming)
                uploaded_media = types.InputMediaUploadedDocument(
                    file=handle,
                    mime_type=mime or "video/mp4",
                    attributes=attrs,
                    nosound_video=True
                )
            else:
                uploaded_media = types.InputMediaUploadedPhoto(file=handle)

            # Resolusi ke InputMediaPhoto / InputMediaDocument yang siap dipakai di SendMultiMediaRequest
            r = await client(functions.messages.UploadMediaRequest(peer=input_peer, media=uploaded_media))
            if isinstance(uploaded_media, types.InputMediaUploadedPhoto):
                return utils.get_input_media(r.photo)
            else:
                return utils.get_input_media(r.document, supports_streaming=supports_streaming)
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass

    # Upload semua media di chunk ini secara PARALEL
    resolved_medias = await asyncio.gather(*[upload_and_resolve_single(f) for f in files])

    # Susun payload InputSingleMedia (caption hanya ditaruh di item pertama)
    multi_media = []
    for idx, media_item in enumerate(resolved_medias):
        text, entities = "", None
        if idx == 0 and caption:
            text, entities = await client._parse_message_text(caption, parse_mode)
        multi_media.append(types.InputSingleMedia(
            media=media_item,
            message=text,
            entities=entities
        ))

    reply_to_id = utils.get_message_id(reply_to) if reply_to else None
    reply_header = types.InputReplyToMessage(reply_to_msg_id=reply_to_id) if reply_to_id else None

    req = functions.messages.SendMultiMediaRequest(
        peer=input_peer,
        multi_media=multi_media,
        reply_to=reply_header,
        silent=silent
    )
    result = await client(req)
    random_ids = [m.random_id for m in multi_media]
    messages = client._get_response_message(random_ids, result, input_peer)
    if isinstance(messages, list):
        return messages
    elif messages:
        return [messages]
    return []


async def fast_send_media_group(
    client,
    entity,
    files: list,
    caption: str = None,
    parse_mode: str = 'html',
    supports_streaming: bool = True,
    reply_to=None,
    silent: bool = False,
    workers: int = 6,
    progress_callback=None
):
    """
    Kirim media tunggal atau album (gambar, video, atau campuran gambar + video)
    secara paralel berkecepatan tinggi dengan MTProto.

    Mendukung > 10 media (otomatis dipecah per 10 media sesuai batas resmi Telegram).
    """
    if not files:
        return []

    input_peer = await client.get_input_entity(entity)

    # 1. Kasus single file
    if len(files) == 1:
        f = files[0]
        is_vid = is_video_file(f)
        temp_path = None
        try:
            target_f = f
            if not is_vid:
                target_f, is_temp = prepare_image_file(f)
                if is_temp:
                    temp_path = target_f

            up_handle = await fast_upload(client, target_f, workers=workers, progress_callback=progress_callback)
            if is_vid:
                attrs, mime = get_video_attributes(f, supports_streaming=supports_streaming)
                sent = await client.send_file(
                    entity,
                    file=up_handle,
                    caption=caption,
                    parse_mode=parse_mode,
                    attributes=attrs,
                    mime_type=mime,
                    supports_streaming=supports_streaming,
                    reply_to=reply_to,
                    silent=silent
                )
            else:
                sent = await client.send_file(
                    entity,
                    file=up_handle,
                    caption=caption,
                    parse_mode=parse_mode,
                    reply_to=reply_to,
                    silent=silent
                )
            return [sent] if sent else []
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass

    # 2. Kasus album / carousel (2 atau lebih media, mendukung > 10 dengan chunking)
    overall_total_bytes = sum(os.path.getsize(f) for f in files if os.path.exists(f))
    uploaded_bytes_map = {f: 0 for f in files}

    def make_file_cb(f_path):
        if not progress_callback or overall_total_bytes <= 0:
            return None
        def _cb(current, total):
            uploaded_bytes_map[f_path] = current
            agg = sum(uploaded_bytes_map.values())
            try:
                progress_callback(agg, overall_total_bytes)
            except Exception:
                pass
        return _cb

    chunks = [files[i:i + 10] for i in range(0, len(files), 10)]
    sent_all = []

    for chunk_idx, chunk in enumerate(chunks):
        chunk_caption = caption if chunk_idx == 0 else None
        try:
            sent_chunk = await _fast_send_single_album_chunk(
                client=client,
                input_peer=input_peer,
                files=chunk,
                caption=chunk_caption,
                parse_mode=parse_mode,
                reply_to=reply_to if chunk_idx == 0 else None,
                supports_streaming=supports_streaming,
                silent=silent,
                workers=workers,
                progress_cb_factory=make_file_cb
            )
            if isinstance(sent_chunk, list):
                sent_all.extend(sent_chunk)
            elif sent_chunk:
                sent_all.append(sent_chunk)
        except Exception as e:
            logger.warning(
                f"[FastTelethon] Gagal fast album chunk {chunk_idx + 1}: {e}, "
                f"melakukan fallback ke client.send_file default..."
            )
            sent_chunk = await client.send_file(
                entity,
                file=chunk,
                caption=chunk_caption,
                parse_mode=parse_mode,
                supports_streaming=supports_streaming,
                reply_to=reply_to if chunk_idx == 0 else None,
                silent=silent
            )
            if isinstance(sent_chunk, list):
                sent_all.extend(sent_chunk)
            elif sent_chunk:
                sent_all.append(sent_chunk)

    return sent_all
