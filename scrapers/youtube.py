import os
import re
import json
import asyncio
import logging
import urllib.parse
from typing import Dict, Any, List, Optional, Tuple
import aiohttp
from .aria2_dl import aria2_download

logger = logging.getLogger(__name__)

class YouTubeScraper:
    """
    Scraper YouTube khusus untuk mengekstrak dan mengunduh:
    1. Postingan Komunitas (Community Posts) - baik foto tunggal maupun carousel/multi-image.
    2. Postingan Teks & Poll Komunitas.
    3. Video YouTube / Shorts reguler maupun video lampiran di postingan komunitas via yt-dlp.
    """
    def __init__(self, download_dir: str, cookie_file: Optional[str] = None):
        self.download_dir = download_dir
        self.cookie_file = cookie_file
        if not os.path.exists(self.download_dir):
            os.makedirs(self.download_dir, exist_ok=True)

    @staticmethod
    def extract_post_id(url: str) -> Optional[str]:
        """Ekstrak ID postingan komunitas YouTube (dimulai dengan 'Ug')."""
        # Format 1: youtube.com/post/Ugkx...
        m1 = re.search(r'/post/(Ug[a-zA-Z0-9_-]+)', url)
        if m1:
            return m1.group(1)
        # Format 2: youtube.com/.../community?lb=Ugkx...
        m2 = re.search(r'[?&]lb=(Ug[a-zA-Z0-9_-]+)', url)
        if m2:
            return m2.group(1)
        # Format 3: any Ug... token in URL
        m3 = re.search(r'(Ug[a-zA-Z0-9_-]{20,})', url)
        if m3:
            return m3.group(1)
        return None

    @staticmethod
    def is_community_url(url: str) -> bool:
        """Cek apakah URL adalah link postingan komunitas."""
        return bool(re.search(r'(/post/Ug|[?&]lb=Ug|/posts|/community)', url))

    @staticmethod
    def _parse_vote_count(text: Optional[str]) -> int:
        """Konversi teks vote/like YouTube seperti '12K' atau '1.5M' ke integer."""
        if not text:
            return 0
        text = text.strip().replace(',', '')
        try:
            if text.endswith('K') or text.endswith('k'):
                return int(float(text[:-1]) * 1000)
            elif text.endswith('M') or text.endswith('m'):
                return int(float(text[:-1]) * 1000000)
            return int(text)
        except Exception:
            return 0

    async def _fetch_community_post_html(self, post_id: str) -> Optional[str]:
        """Ambil HTML halaman postingan komunitas dari YouTube."""
        url = f"https://www.youtube.com/post/{post_id}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        }
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        return await resp.text()
        except Exception as e:
            logger.error(f"[YouTube] Gagal fetch HTML untuk post {post_id}: {e}")
        return None

    def _extract_post_renderer(self, html_data: str) -> Optional[dict]:
        """Cari objek backstagePostRenderer dari ytInitialData di HTML secara tangguh."""
        data = None
        # 1. Cari via raw_decode JSON modern
        for marker in ['ytInitialData = {', 'ytInitialData={']:
            idx = html_data.find(marker)
            if idx != -1:
                start = html_data.find('{', idx)
                try:
                    decoder = json.JSONDecoder()
                    data, _ = decoder.raw_decode(html_data, start)
                    break
                except Exception as e:
                    logger.debug(f"[YouTube] raw_decode failed at marker {marker}: {e}")

        # 2. Fallback regex jika belum ketemu
        if not data:
            m = re.search(r'ytInitialData\s*=\s*({.+?});</script>', html_data, re.DOTALL)
            if m:
                try:
                    data = json.loads(m.group(1))
                except Exception:
                    pass

        if not data:
            return None

        try:
            posts = []

            def find_posts(o):
                if isinstance(o, dict):
                    if 'backstagePostRenderer' in o:
                        posts.append(o['backstagePostRenderer'])
                    elif 'sharedPostRenderer' in o:
                        orig = o['sharedPostRenderer'].get('originalPost', {})
                        if 'backstagePostRenderer' in orig:
                            posts.append(orig['backstagePostRenderer'])
                        else:
                            posts.append(o['sharedPostRenderer'])
                    elif 'postRenderer' in o:
                        posts.append(o['postRenderer'])
                    for v in o.values():
                        find_posts(v)
                elif isinstance(o, list):
                    for it in o:
                        find_posts(it)

            find_posts(data)
            if posts:
                return posts[0]
        except Exception as e:
            logger.error(f"[YouTube] Gagal parse ytInitialData: {e}")

        return None

    @staticmethod
    def _get_best_image_url(thumbs: List[dict]) -> Optional[str]:
        """Ekstrak URL gambar/media beresolusi penuh asli YouTube (=s0 tanpa crop dan tanpa kill-animation -k)."""
        if not thumbs:
            return None
        best_url = thumbs[-1].get('url', '')
        if not best_url:
            return None

        # Hilangkan scaling, crop (-c-fcrop64 dll), dan flag kill-animation (-k), minta resolusi penuh uncropped via =s0
        clean_u = re.sub(r'=[^/?#]+', '=s0', best_url)
        # Hapus flag -k jika masih ada di URL
        clean_u = re.sub(r'-k(?=[&=/?#]|$)', '', clean_u)

        if '=s0' not in clean_u:
            if '?' in clean_u:
                clean_u = clean_u.replace('?', '=s0?')
            else:
                clean_u += '=s0'

        if clean_u.startswith('//'):
            clean_u = 'https:' + clean_u
        return clean_u

    async def _extract_reply_count(self, post: dict, html_data: str) -> int:
        """Ekstrak jumlah komentar/balasan dari postingan komunitas YouTube."""
        # 1. Cek langsung di tombol reply pada actionButtons jika ada
        try:
            action_buttons = post.get('actionButtons', {})
            reply_btn = action_buttons.get('commentActionButtonsRenderer', {}).get('replyButton', {}).get('buttonRenderer', {})
            reply_text = reply_btn.get('text', {}).get('simpleText')
            if not reply_text:
                label = (
                    reply_btn.get('accessibility', {}).get('label')
                    or reply_btn.get('accessibilityData', {}).get('accessibilityData', {}).get('label', '')
                    or reply_btn.get('accessibility', {}).get('accessibilityData', {}).get('label', '')
                )
                if label:
                    m_rep = re.search(r'([\d,\.]+[KkMm]?)', label)
                    if m_rep:
                        reply_text = m_rep.group(1)
            if reply_text:
                count = self._parse_vote_count(reply_text)
                if count > 0:
                    return count
        except Exception as e:
            logger.debug(f"[YouTube] Gagal ekstrak reply_count dari actionButtons: {e}")

        # 2. Cari token kelanjutan (continuation token) komentar untuk fetch data count dari youtubei browse API
        try:
            token = None
            for marker in ['ytInitialData = {', 'ytInitialData={']:
                idx = html_data.find(marker)
                if idx != -1:
                    start = html_data.find('{', idx)
                    decoder = json.JSONDecoder()
                    data, _ = decoder.raw_decode(html_data, start)

                    def find_token(o):
                        if isinstance(o, dict):
                            if 'continuationItemRenderer' in o:
                                cmd = o['continuationItemRenderer'].get('continuationEndpoint', {}).get('continuationCommand', {})
                                tok = cmd.get('token')
                                if tok:
                                    return tok
                            for v in o.values():
                                res = find_token(v)
                                if res:
                                    return res
                        elif isinstance(o, list):
                            for it in o:
                                res = find_token(it)
                                if res:
                                    return res
                        return None

                    token = find_token(data)
                    break

            if token:
                url = 'https://www.youtube.com/youtubei/v1/browse'
                payload = {
                    'context': {'client': {'clientName': 'WEB', 'clientVersion': '2.20240410.01.00'}},
                    'continuation': token
                }
                timeout = aiohttp.ClientTimeout(total=6)
                async with aiohttp.ClientSession(timeout=timeout) as sess:
                    async with sess.post(url, json=payload) as resp:
                        if resp.status == 200:
                            res_json = await resp.json()

                            def find_count(o):
                                if isinstance(o, dict):
                                    if 'commentsHeaderRenderer' in o:
                                        ct = o['commentsHeaderRenderer'].get('countText', {})
                                        runs = ct.get('runs', [])
                                        if runs:
                                            return runs[0].get('text')
                                    for v in o.values():
                                        ret = find_count(v)
                                        if ret:
                                            return ret
                                elif isinstance(o, list):
                                    for it in o:
                                        ret = find_count(it)
                                        if ret:
                                            return ret
                                return None

                            c_text = find_count(res_json)
                            if c_text:
                                return self._parse_vote_count(c_text)
        except Exception as e:
            logger.debug(f"[YouTube] Gagal ambil reply_count via continuation: {e}")

        # 3. Fallback regex dari seluruh html
        try:
            m = re.search(r'(\d+[\d,.]*)\s*(?:comments?|replies|komentar)', html_data, re.IGNORECASE)
            if m:
                return self._parse_vote_count(m.group(1))
        except Exception:
            pass

        return 0

    async def _download_community_post(self, post_id: str) -> dict:
        """Download postingan komunitas YouTube (gambar atau teks)."""
        html_data = await self._fetch_community_post_html(post_id)
        if not html_data:
            return {"success": False, "error": "Gagal mengambil data halaman postingan komunitas YouTube."}

        post = self._extract_post_renderer(html_data)
        if not post:
            return {"success": False, "error": "Gagal menemukan data konten postingan di halaman YouTube."}

        author = "youtube_creator"
        author_runs = post.get('authorText', {}).get('runs', [])
        if author_runs and author_runs[0].get('text'):
            author = author_runs[0]['text']

        content_runs = post.get('contentText', {}).get('runs', [])
        caption = ''.join(r.get('text', '') for r in content_runs).strip()

        vote_text = post.get('voteCount', {}).get('simpleText')
        like_count = self._parse_vote_count(vote_text)
        reply_count = await self._extract_reply_count(post, html_data)

        # Ambil media attachments (cek langsung maupun dalam nested attachment)
        attachment = post.get('backstageAttachment', {})
        image_urls: List[str] = []
        video_id = None

        # 1. Multi-image carousel
        if 'postMultiImageRenderer' in attachment:
            images = attachment['postMultiImageRenderer'].get('images', [])
            for item in images:
                b_img = item.get('backstageImageRenderer') or item.get('imageRenderer', {})
                thumbs = b_img.get('image', {}).get('thumbnails', [])
                u = self._get_best_image_url(thumbs)
                if u:
                    image_urls.append(u)

        # 2. Single image
        elif 'backstageImageRenderer' in attachment or 'imageRenderer' in attachment:
            b_img = attachment.get('backstageImageRenderer') or attachment.get('imageRenderer', {})
            thumbs = b_img.get('image', {}).get('thumbnails', [])
            u = self._get_best_image_url(thumbs)
            if u:
                image_urls.append(u)

        # 3. Video attachment
        elif 'videoRenderer' in attachment:
            video_id = attachment['videoRenderer'].get('videoId')

        downloaded_files: List[str] = []

        # Download semua gambar/media original berkualitas penuh
        if image_urls:
            dl_headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "Accept": "image/gif,image/png,image/jpeg,image/webp,image/*,*/*;q=0.8"
            }
            for idx, img_url in enumerate(image_urls):
                temp_path = f"{self.download_dir}/tmp_{post_id}_{idx}"
                ok = await aria2_download(img_url, temp_path, headers=dl_headers)
                if not (ok and os.path.exists(temp_path) and os.path.getsize(temp_path) > 0):
                    # Fallback direct aiohttp
                    try:
                        timeout = aiohttp.ClientTimeout(total=20)
                        async with aiohttp.ClientSession(headers=dl_headers, timeout=timeout) as sess:
                            async with sess.get(img_url) as resp:
                                if resp.status == 200:
                                    with open(temp_path, "wb") as f:
                                        f.write(await resp.read())
                    except Exception as dl_err:
                        logger.error(f"[YouTube] Direct aiohttp image dl failed: {dl_err}")

                if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                    # Deteksi format file sebenarnya dari magic bytes (GIF, PNG, WEBP, JPG, atau MP4)
                    ext = ".jpg"
                    try:
                        with open(temp_path, "rb") as f:
                            header = f.read(16)
                            if header.startswith(b"GIF87a") or header.startswith(b"GIF89a"):
                                ext = ".gif"
                            elif header.startswith(b"\x89PNG\r\n\x1a\n"):
                                ext = ".png"
                            elif header.startswith(b"RIFF") and len(header) >= 12 and header[8:12] == b"WEBP":
                                ext = ".webp"
                            elif header.startswith(b"\xff\xd8\xff"):
                                ext = ".jpg"
                            elif len(header) >= 8 and (header[4:8] == b"ftyp" or header.startswith(b"\x00\x00\x00")):
                                ext = ".mp4"
                    except Exception:
                        pass

                    # Jika format adalah GIF, konversi ke MP4 (animasi) atau JPG (statis) agar bisa masuk album Telegram
                    if ext == ".gif":
                        is_anim = False
                        try:
                            from PIL import Image
                            with Image.open(temp_path) as im:
                                is_anim = getattr(im, 'is_animated', False) and getattr(im, 'n_frames', 1) > 1
                        except Exception:
                            is_anim = True

                        if is_anim:
                            mp4_out = f"{self.download_dir}/{post_id}_{idx}.mp4"
                            ret = os.system(f'ffmpeg -y -i "{temp_path}" -movflags faststart -pix_fmt yuv420p -vf "pad=ceil(iw/2)*2:ceil(ih/2)*2" "{mp4_out}" -loglevel error')
                            if ret == 0 and os.path.exists(mp4_out) and os.path.getsize(mp4_out) > 0:
                                try: os.remove(temp_path)
                                except Exception: pass
                                downloaded_files.append(mp4_out)
                                continue
                        else:
                            jpg_out = f"{self.download_dir}/{post_id}_{idx}.jpg"
                            ret = os.system(f'ffmpeg -y -i "{temp_path}" "{jpg_out}" -loglevel error')
                            if ret == 0 and os.path.exists(jpg_out) and os.path.getsize(jpg_out) > 0:
                                try: os.remove(temp_path)
                                except Exception: pass
                                downloaded_files.append(jpg_out)
                                continue

                    # Jika format adalah animated WebP, konversi ke MP4 agar Telegram memutarnya sebagai video dalam album
                    elif ext == ".webp":
                        try:
                            from PIL import Image
                            with Image.open(temp_path) as im:
                                if getattr(im, 'is_animated', False) and getattr(im, 'n_frames', 1) > 1:
                                    mp4_out = f"{self.download_dir}/{post_id}_{idx}.mp4"
                                    ret = os.system(f'ffmpeg -y -i "{temp_path}" -movflags faststart -pix_fmt yuv420p -vf "pad=ceil(iw/2)*2:ceil(ih/2)*2" "{mp4_out}" -loglevel error')
                                    if ret == 0 and os.path.exists(mp4_out) and os.path.getsize(mp4_out) > 0:
                                        try: os.remove(temp_path)
                                        except Exception: pass
                                        downloaded_files.append(mp4_out)
                                        continue
                        except Exception as anim_e:
                            logger.debug(f"[YouTube] Cek animasi media: {anim_e}")

                    final_path = f"{self.download_dir}/{post_id}_{idx}{ext}"
                    try:
                        os.replace(temp_path, final_path)
                    except Exception:
                        final_path = temp_path
                    downloaded_files.append(final_path)

        # Jika postingan ini melampirkan video, download videonya via yt-dlp
        elif video_id:
            vid_url = f"https://www.youtube.com/watch?v=v_temp_{video_id}"
            vid_result = await self._download_video_ytdlp(f"https://www.youtube.com/watch?v={video_id}", prefix=post_id)
            if vid_result.get("success") and vid_result.get("data", {}).get("downloaded_files"):
                downloaded_files.extend(vid_result["data"]["downloaded_files"])

        # Jika postingan murni teks/poll tanpa media, tetap kembalikan data caption
        return {
            "success": True,
            "data": {
                "username": author,
                "caption": caption,
                "like_count": like_count,
                "reply_count": reply_count,
                "downloaded_files": downloaded_files
            }
        }

    async def _download_video_ytdlp(self, url: str, prefix: str = "yt") -> dict:
        """Download video / shorts YouTube menggunakan yt-dlp."""
        out_template = f"{self.download_dir}/{prefix}_%(id)s.%(ext)s"
        cmd = [
            "yt-dlp",
            "--no-playlist",
            "-N", "8", "--http-chunk-size", "10M",
            "--no-colors",
            "-S", "res:1080,ext:mp4:m4a",
            "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
            "--merge-output-format", "mp4",
            "--write-info-json",
            "-o", out_template,
        ]
        if self.cookie_file and os.path.exists(self.cookie_file):
            cmd.extend(["--cookies", self.cookie_file])
        cmd.append(url)

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await proc.communicate()
            if proc.returncode != 0:
                err_msg = stderr.decode('utf-8', errors='ignore')[-300:] if stderr else "Gagal download video via yt-dlp."
                logger.error(f"[YouTube] yt-dlp failed: {err_msg}")
                return {"success": False, "error": err_msg}

            # Cari file video hasil download
            vid_files = []
            author = "youtube_creator"
            caption = ""
            like_count = 0
            reply_count = 0

            for fname in os.listdir(self.download_dir):
                if fname.startswith(f"{prefix}_") and fname.endswith(".mp4"):
                    full_p = os.path.join(self.download_dir, fname)
                    if os.path.getsize(full_p) > 1024:
                        vid_files.append(full_p)
                elif fname.startswith(f"{prefix}_") and fname.endswith(".info.json"):
                    try:
                        with open(os.path.join(self.download_dir, fname), "r", encoding="utf-8") as f:
                            meta = json.load(f)
                            author = meta.get("uploader") or meta.get("channel") or author
                            caption = meta.get("title") or meta.get("description") or caption
                            like_count = meta.get("like_count") or 0
                            reply_count = meta.get("comment_count") or 0
                    except Exception:
                        pass

            if not vid_files:
                return {"success": False, "error": "File video tidak ditemukan setelah proses yt-dlp."}

            return {
                "success": True,
                "data": {
                    "username": author,
                    "caption": caption,
                    "like_count": like_count,
                    "reply_count": reply_count,
                    "downloaded_files": vid_files
                }
            }
        except Exception as e:
            return {"success": False, "error": f"Exception saat menjalankan yt-dlp: {e}"}

    async def download_post(self, url: str) -> dict:
        """
        Download postingan YouTube (Community post gambar/teks, atau Video/Shorts).
        Returns:
            dict: { "success": bool, "data": {...}, "error": str }
        """
        post_id = self.extract_post_id(url)
        if post_id:
            logger.info(f"[YouTube] Mengunduh postingan komunitas {post_id}...")
            return await self._download_community_post(post_id)

        # Jika bukan link post komunitas langsung, cek apakah link video/shorts
        logger.info(f"[YouTube] Mengunduh video/shorts dari {url}...")
        return await self._download_video_ytdlp(url, prefix="yt_vid")
