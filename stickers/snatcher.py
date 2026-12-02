import os
import re
import json
import time
import shutil
import asyncio
import logging
import aiohttp
from typing import Optional, List, Tuple, Dict, Any

logger = logging.getLogger("StickerSnatcher")

# In-memory storage untuk pemilihan multimedia dari tautan sosial media
# session_id -> { "user_id": int, "user_name": str, "files": [str], "emoji": str, "created_at": float }
SNATCH_SESSIONS: Dict[str, Dict[str, Any]] = {}


class StickerSnatcher:
    """
    Service pembuat dan pengelola sticker pack Telegram (Static & Video WebM).
    Mendukung penambahan media langsung (foto, video, GIF, sticker) maupun
    ekstraksi multimedia dari tautan media sosial.
    """
    def __init__(self, bot_token: str, bot_username: str, temp_dir: str = "downloads/stickers"):
        self.bot_token = bot_token
        self.bot_username = (bot_username or "").lstrip("@")
        self.temp_dir = temp_dir
        self.api_url = f"https://api.telegram.org/bot{self.bot_token}"
        self._session: Optional[aiohttp.ClientSession] = None
        self._user_pack_cache: Dict[int, int] = {}
        os.makedirs(self.temp_dir, exist_ok=True)

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=25)
            self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def upload_sticker_file(self, user_id: int, file_path: str, sticker_format: str) -> Optional[str]:
        """
        Upload file stiker ke Telegram Bot API (uploadStickerFile).
        Returns:
            file_id (str) jika berhasil, None jika gagal.
        """
        url = f"{self.api_url}/uploadStickerFile"
        data = aiohttp.FormData()
        data.add_field('user_id', str(user_id))
        data.add_field('sticker_format', sticker_format)

        content_type = 'image/png' if sticker_format == 'static' else 'video/webm'
        filename = f"sticker.{'png' if sticker_format == 'static' else 'webm'}"

        try:
            with open(file_path, 'rb') as f:
                file_bytes = f.read()
            data.add_field('sticker', file_bytes, filename=filename, content_type=content_type)

            session = await self._get_session()
            async with session.post(url, data=data) as resp:
                res = await resp.json()
                if res.get('ok'):
                    return res['result']['file_id']
                else:
                    logger.error(f"[StickerSnatcher] uploadStickerFile failed: {res}")
                    return None
        except Exception as e:
            logger.error(f"[StickerSnatcher] Exception in uploadStickerFile: {e}", exc_info=True)
            return None

    async def get_sticker_set(self, name: str) -> Tuple[Optional[dict], bool]:
        """
        Ambil info sticker set berdasarkan nama pack.
        Returns:
            (sticker_set: Optional[dict], not_found: bool)
            - Jika pack ditemukan: (dict, False)
            - Jika pack belum pernah dibuat: (None, True)
            - Jika terjadi error API/koneksi: (None, False)
        """
        url = f"{self.api_url}/getStickerSet"
        for attempt in range(2):
            try:
                session = await self._get_session()
                async with session.get(url, params={'name': name}) as resp:
                    res = await resp.json()
                    if res.get('ok'):
                        return res['result'], False
                    desc = str(res.get('description', '')).upper()
                    if 'STICKERSET_INVALID' in desc:
                        return None, True
                    logger.warning(f"[StickerSnatcher] getStickerSet API response: {res}")
                    return None, False
            except Exception as e:
                logger.error(f"[StickerSnatcher] getStickerSet attempt {attempt+1} error: {e}")
                if attempt == 0:
                    await asyncio.sleep(1)
        return None, False

    async def create_new_sticker_set(
        self, user_id: int, name: str, title: str, sticker_file_id: str, emoji: str, sticker_format: str
    ) -> bool:
        """Buat pack stiker baru via createNewStickerSet."""
        url = f"{self.api_url}/createNewStickerSet"
        payload = {
            'user_id': user_id,
            'name': name,
            'title': title,
            'sticker_format': sticker_format,
            'stickers': json.dumps([{
                'sticker': sticker_file_id,
                'emoji_list': [emoji],
                'format': sticker_format
            }])
        }
        try:
            session = await self._get_session()
            async with session.post(url, data=payload) as resp:
                res = await resp.json()
                if res.get('ok'):
                    return True
                logger.error(f"[StickerSnatcher] createNewStickerSet error: {res}")
                return False
        except Exception as e:
            logger.error(f"[StickerSnatcher] Exception createNewStickerSet: {e}")
            return False

    async def add_sticker_to_set(
        self, user_id: int, name: str, sticker_file_id: str, emoji: str, sticker_format: str
    ) -> bool:
        """Tambahkan stiker ke pack yang sudah ada via addStickerToSet."""
        url = f"{self.api_url}/addStickerToSet"
        payload = {
            'user_id': user_id,
            'name': name,
            'sticker': json.dumps({
                'sticker': sticker_file_id,
                'emoji_list': [emoji],
                'format': sticker_format
            })
        }
        try:
            session = await self._get_session()
            async with session.post(url, data=payload) as resp:
                res = await resp.json()
                if res.get('ok'):
                    return True
                logger.error(f"[StickerSnatcher] addStickerToSet error: {res}")
                return False
        except Exception as e:
            logger.error(f"[StickerSnatcher] Exception addStickerToSet: {e}")
            return False

    def generate_pack_title(self, clean_name: str, pack_num: int) -> str:
        """
        Menyusun nama/judul pack stiker yang rapi dengan menyertakan username bot
        sebagai kredit resmi (maksimal 64 karakter sesuai aturan Telegram Bot API).
        Mendukung aksara Unicode penuh (Jawa, Arab, Kanji, Cyrillic, Latin).
        Contoh: "ꦫꦥ ꦮꦺꦴꦤ꧀ꦒ꧀ ꦗꦮꦶ's Stickers #1 by @Plendes_bot"
        """
        type_str = "Stickers"
        credit = f"by @{self.bot_username}" if self.bot_username else ""
        suffix = f"#{pack_num} {credit}".strip()

        overhead = len(f"'s {type_str} {suffix}")
        max_name_len = max(5, 64 - overhead)
        if len(clean_name) > max_name_len:
            clean_name = clean_name[:max_name_len].strip()

        title = f"{clean_name}'s {type_str} {suffix}"
        return title[:64].strip()

    async def set_sticker_set_title(self, name: str, title: str) -> bool:
        """Mengubah judul sticker set via setStickerSetTitle."""
        url = f"{self.api_url}/setStickerSetTitle"
        payload = {'name': name, 'title': title}
        try:
            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, data=payload) as resp:
                    res = await resp.json()
                    return res.get('ok', False)
        except Exception as e:
            logger.error(f"[StickerSnatcher] setStickerSetTitle error: {e}")
            return False

    async def convert_to_sticker(
        self, input_path: str, user_id: int, start_offset: float = 0.0
    ) -> Tuple[Optional[str], str]:
        """
        Konversi media apa pun (foto/gambar/video/GIF/live stiker) ke format WebM VP9 Telegram
        berkualitas tinggi (-deadline good, smart alpha, 1:1 passthrough WebM, & adaptif FPS/CRF):
        - Passthrough 1:1 tanpa re-encode jika input sudah WebM VP9 Telegram valid (<=256KB, <=3.0s, 512px).
        - Hanya memakai yuva420p jika media benar-benar transparan; media opaque memakai yuv420p bersih
          (hemat 15-25% bitrate & mencegah alpha noise VP9).
        - Menggunakan -deadline good -cpu-used 2 (jauh lebih tajam daripada -deadline realtime).
        - Durasi maks 3.0 detik, ukuran <= 256 KB, FPS adaptif sesuai sumber.
        """
        if not os.path.exists(input_path):
            return None, "File input tidak ditemukan."

        w, h = 512, 512
        src_fps = 24.0
        src_dur = 0.0
        src_codec = ""
        src_pix_fmt = ""
        has_audio = False
        is_video = False

        try:
            proc = await asyncio.create_subprocess_exec(
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,r_frame_rate",
                "-of", "json", input_path,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await proc.communicate()
            info = json.loads(stdout.decode() or "{}")
            fmt_dur = (info.get("format") or {}).get("duration")
            if fmt_dur and str(fmt_dur) != "N/A":
                try:
                    src_dur = float(fmt_dur)
                except ValueError:
                    pass
            for st in (info.get("streams") or []):
                ctype = st.get("codec_type")
                if ctype == "audio":
                    has_audio = True
                elif ctype == "video" and not src_codec:
                    src_codec = (st.get("codec_name") or "").lower()
                    src_pix_fmt = (st.get("pix_fmt") or "").lower()
                    w = int(st.get("width") or 512)
                    h = int(st.get("height") or 512)
                    for fk in ("avg_frame_rate", "r_frame_rate"):
                        raw_r = str(st.get(fk) or "").strip()
                        if "/" in raw_r:
                            num, den = raw_r.split("/", 1)
                            if float(den) > 0:
                                v = float(num) / float(den)
                                if 1.0 <= v <= 120.0:
                                    src_fps = v
                                    break
                        elif raw_r:
                            v = float(raw_r)
                            if 1.0 <= v <= 120.0:
                                src_fps = v
                                break
        except Exception:
            pass

        ext = input_path.lower().rsplit('.', 1)[-1] if '.' in input_path else ""
        is_anim_webp_or_png = False
        anim_info = None

        if ext in ['mp4', 'mov', 'webm', 'mkv', 'gif', 'avi', 'flv', 'wmv']:
            is_video = True
        elif ext in ['webp', 'png']:
            try:
                from PIL import Image
                with Image.open(input_path) as im:
                    if getattr(im, 'is_animated', False) and getattr(im, 'n_frames', 1) > 1:
                        is_video = True
                        is_anim_webp_or_png = True
                        dur = im.info.get('duration', 100) or 100
                        fps = max(8, min(24, int(round(1000 / max(10, dur)))))
                        anim_info = (im.n_frames, fps, im.size)
            except Exception as e:
                logger.warning(f"[StickerSnatcher] PIL check animated error: {e}")

        if not is_video and src_dur > 0.1:
            is_video = True

        out_name = f"snatch_{user_id}_{int(time.time() * 1000)}"
        output_file = os.path.join(self.temp_dir, f"{out_name}.webm")
        max_bytes = 256 * 1024

        # 0. True 1:1 Bit-Exact Passthrough for already-compliant Telegram VP9 .webm stickers!
        if (
            ext == "webm"
            and start_offset <= 0.0
            and src_codec == "vp9"
            and not has_audio
            and 0 < os.path.getsize(input_path) <= max_bytes
            and 0.0 < src_dur <= 3.05
            and src_fps <= 30.5
            and max(w, h) == 512
            and min(w, h) <= 512
        ):
            try:
                shutil.copy2(input_path, output_file)
                return output_file, ""
            except Exception:
                pass

        if w >= h:
            tw = 512
            th = int(round(512 * h / max(1, w)))
            if th % 2 != 0:
                th += 1
            th = min(512, max(2, th))
        else:
            th = 512
            tw = int(round(512 * w / max(1, h)))
            if tw % 2 != 0:
                tw += 1
            tw = min(512, max(2, tw))

        # Detect whether input actually has real transparent pixels (avoids wasting 20% bitrate on noisy VP9 alpha!)
        has_alpha = False
        try:
            from PIL import Image
            if not is_video or is_anim_webp_or_png:
                with Image.open(input_path) as im:
                    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
                        a_ext = im.convert("RGBA").getchannel("A").getextrema()
                        has_alpha = bool(a_ext and a_ext[0] < 248)
            elif ext == "gif" or "a" in src_pix_fmt or ext == "webm":
                probe_png = os.path.join(self.temp_dir, f"{out_name}_aprb.png")
                pcmd = ["ffmpeg", "-y", "-loglevel", "error"]
                if ext == "webm":
                    pcmd.extend(["-c:v", "libvpx-vp9"])
                pcmd.extend(["-i", input_path, "-vframes", "1", "-vf", "format=rgba", probe_png])
                p_chk = await asyncio.create_subprocess_exec(*pcmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                await p_chk.communicate()
                if os.path.exists(probe_png):
                    try:
                        with Image.open(probe_png) as pim:
                            a_ext = pim.convert("RGBA").getchannel("A").getextrema()
                            has_alpha = bool(a_ext and a_ext[0] < 246)
                    finally:
                        try:
                            os.remove(probe_png)
                        except OSError:
                            pass
        except Exception:
            has_alpha = False

        out_pix_fmt = "yuva420p" if has_alpha else "yuv420p"
        MAX_STICKER_DURATION = "3.0"

        def _vp9_quality_flags(crf_val: str, target_br: str) -> List[str]:
            flags = [
                "-c:v", "libvpx-vp9",
                "-pix_fmt", out_pix_fmt,
                "-threads", "4",
                "-row-mt", "1",
                "-deadline", "good",
                "-cpu-used", "2",
                "-crf", crf_val,
                "-b:v", target_br,
            ]
            if target_br != "0":
                flags.extend(["-maxrate", target_br, "-bufsize", "512k"])
            if not has_alpha:
                flags.extend(["-auto-alt-ref", "1", "-lag-in-frames", "16"])
            else:
                flags.extend(["-auto-alt-ref", "0"])
            flags.append("-an")
            return flags

        async def _run_encode(target_out: str, fps_val: int, crf_val: str, target_br: str) -> Tuple[bool, str]:
            if is_anim_webp_or_png and anim_info:
                n_frames, a_fps, (src_w, src_h) = anim_info
                eff_fps = min(a_fps, fps_val)
                cmd = [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-f", "rawvideo",
                    "-pix_fmt", "rgba",
                    "-s", f"{src_w}x{src_h}",
                    "-r", str(a_fps),
                    "-i", "-",
                    "-t", MAX_STICKER_DURATION,
                    "-vf", f"scale={tw}:{th}:flags=lanczos,fps={eff_fps}",
                    *_vp9_quality_flags(crf_val, target_br),
                    target_out,
                ]
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                )
                from PIL import Image
                with Image.open(input_path) as im:
                    max_frames = min(im.n_frames, int(float(MAX_STICKER_DURATION) * a_fps) + 5)
                    for i in range(max_frames):
                        im.seek(i)
                        proc.stdin.write(im.convert('RGBA').tobytes())
                        await proc.stdin.drain()
                proc.stdin.close()
                _, stderr = await proc.communicate()
                ok = proc.returncode == 0 and os.path.exists(target_out) and os.path.getsize(target_out) > 0
                return ok, stderr.decode(errors="ignore")[:150]

            if not is_video:
                cmd = [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-loop", "1", "-i", input_path,
                    "-vf", f"scale={tw}:{th}:flags=lanczos",
                    "-r", "4",
                    "-t", "0.5",
                    *_vp9_quality_flags(crf_val, target_br),
                    target_out,
                ]
            else:
                cmd = ["ffmpeg", "-y", "-loglevel", "error"]
                if start_offset > 0:
                    cmd.extend(["-ss", str(start_offset)])
                if ext == "webm" and has_alpha:
                    cmd.extend(["-c:v", "libvpx-vp9"])
                cmd.extend([
                    "-i", input_path,
                    "-t", MAX_STICKER_DURATION,
                    "-vf", f"scale={tw}:{th}:flags=lanczos,fps={fps_val}",
                    *_vp9_quality_flags(crf_val, target_br),
                    target_out,
                ])

            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
            )
            _, stderr = await proc.communicate()
            ok = proc.returncode == 0 and os.path.exists(target_out) and os.path.getsize(target_out) > 0
            return ok, stderr.decode(errors="ignore")[:150]

        try:
            fps_cap = max(8, min(24, int(round(src_fps))))
            if not is_video:
                attempts = [
                    (4, "14", "0"),
                    (4, "22", "0"),
                    (4, "28", "0"),
                    (4, "34", "200k"),
                ]
            else:
                attempts = [
                    (fps_cap, "22", "600k"),
                    (min(fps_cap, 20), "26", "460k"),
                    (min(fps_cap, 15), "30", "360k"),
                    (min(fps_cap, 12), "34", "260k"),
                    (min(fps_cap, 10), "38", "190k"),
                    (min(fps_cap, 8), "42", "140k"),
                ]

            last_err = ""
            best_file = None
            for idx_a, (fps_v, crf_v, br_v) in enumerate(attempts):
                cand = output_file if idx_a == 0 else os.path.join(self.temp_dir, f"{out_name}_try{idx_a}.webm")
                ok, err = await _run_encode(cand, fps_v, crf_v, br_v)
                if not ok:
                    last_err = err
                    if cand != output_file and os.path.exists(cand):
                        try:
                            os.remove(cand)
                        except OSError:
                            pass
                    continue
                sz = os.path.getsize(cand)
                if sz <= max_bytes:
                    if cand != output_file:
                        os.replace(cand, output_file)
                    return output_file, ""
                # Keep smallest over-budget fallback in case all exceed slightly
                if best_file is None or sz < os.path.getsize(best_file):
                    if best_file and best_file != output_file and os.path.exists(best_file):
                        try:
                            os.remove(best_file)
                        except OSError:
                            pass
                    best_file = cand
                elif cand != output_file and os.path.exists(cand):
                    try:
                        os.remove(cand)
                    except OSError:
                        pass

            if best_file and os.path.exists(best_file):
                if best_file != output_file:
                    os.replace(best_file, output_file)
                return output_file, ""
            return None, f"Gagal konversi ke WebM VP9: {last_err}"
        except Exception as e:
            return None, f"Error konversi stiker: {e}"

    async def snatch_to_pack(
        self, user_id: int, user_first_name: str, input_media_path: str, emoji: str = "✨", start_offset: float = 0.0
    ) -> Tuple[bool, str, str, str]:
        """
        Mengonversi media (foto/video/live stiker) dan memasukkannya ke sticker pack tunggal pengguna.
        Durasi stiker disesuaikan dengan maksimum yang ditetapkan Telegram (3.0 detik).
        Returns:
            (success: bool, pack_name_or_error: str, pack_url: str, pack_title: str)
        """
        # 1. Konversi media ke WebM VP9 berkecepatan tinggi
        converted_file, err = await self.convert_to_sticker(input_media_path, user_id, start_offset=start_offset)
        if not converted_file:
            return False, err, "", ""

        sticker_format = "video"
        # Bersihkan karakter kontrol dan newline, tapi pertahankan huruf Unicode (Jawa, Arab, Kanji, dsb)
        clean_name = re.sub(r'[\r\n\t]+', ' ', user_first_name or '').strip()
        clean_name = "".join(ch for ch in clean_name if ch.isprintable()).strip()
        if not clean_name:
            clean_name = "User"

        try:
            # 2. Upload file stiker ke Telegram
            file_id = await self.upload_sticker_file(user_id, converted_file, sticker_format)
            if not file_id:
                return False, "Gagal mengunggah file stiker ke server Telegram.", "", ""

            # 3. Cari pack pengguna yang belum penuh (< 120 stiker), mulai dari pack aktif di cache
            pack_num = self._user_pack_cache.get(user_id, 1)
            chosen_pack_name = ""
            chosen_pack_title = ""
            pack_url = ""

            while pack_num <= 50:
                pack_name = f"pack_{user_id}_p{pack_num}_by_{self.bot_username}"
                expected_title = self.generate_pack_title(clean_name, pack_num)
                sticker_set, not_found = await self.get_sticker_set(pack_name)

                if not_found:
                    ok = await self.create_new_sticker_set(user_id, pack_name, expected_title, file_id, emoji, sticker_format)
                    if ok:
                        chosen_pack_name = pack_name
                        chosen_pack_title = expected_title
                        pack_url = f"https://t.me/addstickers/{pack_name}"
                        self._user_pack_cache[user_id] = pack_num
                        break
                    else:
                        return False, "Gagal membuat sticker pack baru.", "", ""
                elif sticker_set is None:
                    return False, "Gagal menghubungi Telegram untuk memeriksa status sticker pack.", "", ""
                else:
                    curr_title = sticker_set.get('title', '')
                    if curr_title != expected_title:
                        await self.set_sticker_set_title(pack_name, expected_title)
                        chosen_pack_title = expected_title
                    else:
                        chosen_pack_title = curr_title or expected_title

                    stickers = sticker_set.get('stickers', [])
                    if len(stickers) < 120:
                        ok = await self.add_sticker_to_set(user_id, pack_name, file_id, emoji, sticker_format)
                        if ok:
                            chosen_pack_name = pack_name
                            pack_url = f"https://t.me/addstickers/{pack_name}"
                            self._user_pack_cache[user_id] = pack_num
                            break
                        else:
                            return False, "Gagal menambahkan stiker ke pack yang ada.", "", ""
                    else:
                        pack_num += 1
                        self._user_pack_cache[user_id] = pack_num

            if not chosen_pack_name:
                return False, "Semua sticker pack kamu sudah penuh (maks 50 pack).", "", ""

            return True, chosen_pack_name, pack_url, chosen_pack_title

        finally:
            if converted_file and os.path.exists(converted_file):
                try:
                    os.remove(converted_file)
                except Exception:
                    pass
