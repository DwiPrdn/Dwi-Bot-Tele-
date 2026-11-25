"""Text formatting, progress bars, HTML/Markdown converters, split replies, and system formatters."""
import re
import html
import time
import asyncio

try:
    import psutil
except ImportError:
    psutil = None

from core.config import app, start_time, logger

# --- [ FORMAT CLEANER & HELPERS ] ---
def clean_ai_text(text):
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL)
    text = text.replace("<**>", "**").replace("</**>", "**")
    return text.strip()

def clean_for_voice(text):
    text = clean_ai_text(text)
    text = text.replace("*", "").replace("_", "").replace('"', '')
    return text.strip()

def humanize_bytes(n) -> str:
    try:
        f = float(n)
    except Exception:
        return "N/A"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if f < 1024.0 or unit == "TB":
            return f"{f:.1f} {unit}"
        f /= 1024.0
    return f"{f:.1f} B"

def format_eta(seconds: float) -> str:
    if seconds is None or seconds <= 0 or seconds > 86400 * 7:
        return "--:--"
    total_sec = int(round(seconds))
    if total_sec >= 3600:
        h = total_sec // 3600
        m = (total_sec % 3600) // 60
        s = total_sec % 60
        return f"{h:02d}:{m:02d}:{s:02d}"
    else:
        m = total_sec // 60
        s = total_sec % 60
        return f"{m:02d}:{s:02d}"

def make_progress_bar(percent: float, total_blocks: int = 20) -> str:
    pct = max(0.0, min(100.0, float(percent)))
    filled = int(round((pct / 100.0) * total_blocks))
    filled = max(0, min(total_blocks, filled))
    return "█" * filled + "░" * (total_blocks - filled)

def format_progress_status(
    action: str = "📥 Downloading...",
    speed: str = "-- MB/s",
    eta: str = "--:--",
    percent: float = 0.0,
    bar_len: int = 20,
) -> str:
    bar = make_progress_bar(percent, bar_len)
    pct_str = f"{int(round(max(0.0, min(100.0, percent))))}%"
    return f"{action}\nSpeed: {speed} | ETA: {eta}\nProgress: [{bar}] {pct_str}"

def progress_upload(current, total, msg, start_time, action="📤 Uploading to Telegram..."):
    now = time.time()
    msg_id = getattr(msg, 'id', 0)
    if not hasattr(progress_upload, "last_updates"):
        progress_upload.last_updates = {}
    last_update = progress_upload.last_updates.get(msg_id, 0)

    is_done = (total > 0 and current >= total)
    if not is_done and (now - last_update < 2.5):
        return
    progress_upload.last_updates[msg_id] = now

    elapsed = max(now - start_time, 0.001)
    speed_bps = current / elapsed if elapsed > 0 else 0
    percentage = (current / total) * 100 if total > 0 else 0
    eta_sec = (total - current) / speed_bps if (speed_bps > 0 and total > current) else 0

    spd_str = f"{humanize_bytes(speed_bps)}/s"
    eta_str = format_eta(eta_sec) if (eta_sec > 0 and not is_done) else ("00:00" if is_done else "--:--")

    progress_str = format_progress_status(
        action=action,
        speed=spd_str,
        eta=eta_str,
        percent=percentage,
        bar_len=20
    )

    async def _safe_edit():
        try:
            await msg.client.edit_message(msg.chat_id, msg.id, progress_str, buttons=None)
        except Exception:
            pass

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.get_event_loop()
    loop.create_task(_safe_edit())
    
def balance_html_tags(text: str) -> str:
    """Tutup otomatis semua tag Telegram HTML yang belum tertutup agar tidak error saat dikirim."""
    TAG_REGEX = re.compile(r'<(/?)([a-zA-Z0-9_-]+)(?:\s+[^>]*)?>')
    stack = []
    pos = 0
    while True:
        m = TAG_REGEX.search(text, pos)
        if not m:
            break
        is_closing = bool(m.group(1))
        tag_name = m.group(2).lower()
        if not is_closing:
            stack.append(tag_name)
        else:
            if stack and stack[-1] == tag_name:
                stack.pop()
            elif tag_name in stack:
                while stack and stack[-1] != tag_name:
                    stack.pop()
                if stack:
                    stack.pop()
        pos = m.end()
    for tag_name in reversed(stack):
        text += f'</{tag_name}>'
    return text


def _format_markdown_table(table_text: str) -> str:
    """Konversi tabel Markdown sederhana menjadi blok <pre> yang rapi dan sejajar di Telegram."""
    raw_lines = [l.strip() for l in table_text.strip().splitlines() if l.strip()]
    if len(raw_lines) < 2:
        return table_text
    rows = []
    for idx, line in enumerate(raw_lines):
        # Skip separator row (|---|---|)
        if idx == 1 and re.match(r'^\|?[\s:\-|]+\|?$', line):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        # Hapus markdown sederhana di dalam sel tabel agar lebar kolom akurat
        clean_cells = [re.sub(r'\*\*(.+?)\*\*|`([^`]+)`|\*(.+?)\*', lambda m: m.group(1) or m.group(2) or m.group(3), c) for c in cells]
        rows.append(clean_cells)
    if not rows:
        return table_text
    num_cols = max(len(r) for r in rows)
    widths = [0] * num_cols
    for r in rows:
        for i in range(num_cols):
            val = r[i] if i < len(r) else ""
            widths[i] = max(widths[i], len(val))
    formatted = []
    for r_idx, r in enumerate(rows):
        padded = [(r[i] if i < len(r) else "").ljust(widths[i]) for i in range(num_cols)]
        formatted.append(" | ".join(padded))
        if r_idx == 0 and len(rows) > 1:
            formatted.append("-+-".join("-" * w for w in widths))
    return f"<pre>{html.escape(chr(10).join(formatted))}</pre>"


def _strip_html_tags(text: str) -> str:
    """Fallback bersih tanpa tag mentah jika Telegram menolak HTML."""
    return html.unescape(re.sub(r'</?(?:b|strong|i|em|u|ins|s|strike|del|code|pre|blockquote|tg-spoiler|a)(?:\s+[^>]*)?>', '', text, flags=re.IGNORECASE))


def format_ai_response_to_html(text: str) -> str:
    """
    Format output Gemini AI ke Telegram HTML yang aman dan kaya format (rich message):
    - Heading (# / ## / ###) -> header tebal yang rapi
    - Bold (**), Italic (*), Underline (__), Strike (~~), Spoiler (||...||)
    - Inline code (`code`) & Fenced code block (```lang ... ```) dengan syntax highlight
    - Blockquote (> ...) -> <blockquote> / <blockquote expandable> (otomatis untuk kutipan panjang)
    - Tabel Markdown (| a | b |) -> tabel monospace <pre> sejajar
    - Horizontal rule (---) -> garis pemisah rapi
    - Link Markdown ([label](url)) -> <a href="url">label</a>
    - Bullet list (- / *) -> • , Numbered list (1., 2.) tetap dipertahankan rapi
    """
    if not text:
        return ""

    placeholders = {}
    counter = 0

    def _stash(html_val: str) -> str:
        nonlocal counter
        counter += 1
        # Pakai null-byte marker supaya TIDAK pernah bertabrakan dengan regex Markdown (_, *, ~, dsb)
        key = f"\x00PH{counter}\x00"
        placeholders[key] = html_val
        return key

    # 1. Proteksi dan format blok kode (```lang\n...```)
    def code_block_sub(match):
        lang = (match.group(1) or "").strip()
        code = match.group(2).strip('\n')
        escaped_code = html.escape(code)
        if lang:
            safe_lang = re.sub(r'[^a-zA-Z0-9_+-]', '', lang)
            return _stash(f'<pre><code class="language-{safe_lang}">{escaped_code}</code></pre>')
        return _stash(f'<pre>{escaped_code}</pre>')

    text = re.sub(r'```([a-zA-Z0-9_+-]*)[ \t]*\n?(.*?)```', code_block_sub, text, flags=re.DOTALL)

    # 2. Proteksi dan format inline code (`code`)
    def inline_code_sub(match):
        return _stash(f'<code>{html.escape(match.group(1))}</code>')

    text = re.sub(r'`([^`\n]+)`', inline_code_sub, text)

    # 3. Konversi Tabel Markdown (header + |---| separator + rows) menjadi <pre> sejajar
    table_pattern = re.compile(
        r'(?m)(?:^\|?.+\|.+\n^\|?[\s:\-]+\|[\s:\-|]+\n(?:^\|?.+\|.+(?:\n|$))+)'
    )
    text = table_pattern.sub(lambda m: _stash(_format_markdown_table(m.group(0))) + "\n", text)

    # 4. Format blockquote Markdown (> teks) dengan mempertahankan newline sebelumnya
    def blockquote_sub(match):
        raw_block = match.group(0)
        leading_nl = "\n" if raw_block.startswith("\n") else ""
        lines = raw_block.strip().split('\n')
        cleaned_lines = [re.sub(r'^\s*>\s?', '', l) for l in lines]
        content = '\n'.join(cleaned_lines).strip()
        rendered_inner = format_ai_response_to_html(content)
        # Quote pendek (<=3 baris & <=220 char) pakai <blockquote> biasa, yang panjang expandable
        if len(cleaned_lines) >= 4 or len(content) > 220:
            return leading_nl + _stash(f'<blockquote expandable>{rendered_inner}</blockquote>')
        return leading_nl + _stash(f'<blockquote>{rendered_inner}</blockquote>')

    text = re.sub(r'(?:^|\n)(?:>[ \t]?[^\n]*(?:\n[ \t]*>[ \t]?[^\n]*)*)', blockquote_sub, text)

    # 5. Proteksi tag HTML Telegram yang sudah valid
    VALID_TAG_PATTERN = re.compile(
        r'(</?(?:b|strong|i|em|u|ins|s|strike|del|code|pre|blockquote|tg-spoiler)(?:\s+expandable)?\s*>|<a\s+href=[\"\']https?://[^\"\']+[\"\']\s*>|</a>)',
        re.IGNORECASE
    )
    text = VALID_TAG_PATTERN.sub(lambda m: _stash(m.group(1)), text)

    # 6. Escape karakter raw HTML yang tersisa
    text = html.escape(text, quote=False)

    # 7. Konversi sintaks Markdown kaya format
    # Horizontal divider (--- / ***)
    text = re.sub(r'(?m)^[ \t]*(?:---+|\*\*\*+|___+)[ \t]*$', '───────────────', text)
    # Headings (# / ## / ###) -> header tebal (hapus ** ganda jika model menulis ### **Judul**)
    def heading_sub(match):
        hashes = len(match.group(1))
        title = match.group(2).strip()
        title = re.sub(r'^\*\*(.+)\*\*$', r'\1', title)
        if hashes == 1:
            return f'<b>📌 {title}</b>'
        elif hashes == 2:
            return f'<b>▸ {title}</b>'
        return f'<b>{title}</b>'
    text = re.sub(r'(?m)^(#{1,6})\s+(.+)$', heading_sub, text)

    # Links [label](https://...) -> proteksi href agar tidak kena regex italic/underline
    def link_sub(match):
        label = match.group(1)
        url = match.group(2)
        return _stash(f'<a href="{url}">{label}</a>')
    text = re.sub(r'\[([^\]]+)\]\((https?://[^\s\)]+)\)', link_sub, text)

    # Bullet list rapi (HARUS sebelum regex italic *...* supaya bullet `* item` tidak tertukar dengan italic!)
    text = re.sub(r'(?m)^([ \t]*)[\*\-][ \t]+', lambda m: ('  ◦ ' if m.group(1) else '• '), text)

    # Inline formatting (urutan penting: *** sebelum ** sebelum *)
    text = re.sub(r'\*\*\*(.+?)\*\*\*', r'<b><i>\1</i></b>', text)
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = re.sub(r'__(.+?)__', r'<u>\1</u>', text)
    text = re.sub(r'~~(.+?)~~', r'<s>\1</s>', text)
    text = re.sub(r'\|\|(.+?)\|\|', r'<tg-spoiler>\1</tg-spoiler>', text)
    text = re.sub(r'(?<!\*)\*([^\*\n]+)\*(?!\*)', r'<i>\1</i>', text)
    text = re.sub(r'(?<!\w)_([^_\n]+)_(?!\w)', r'<i>\1</i>', text)

    # 8. Kembalikan semua placeholder (hingga nested 4 level)
    for _ in range(4):
        changed = False
        for k, v in list(placeholders.items()):
            if k in text:
                text = text.replace(k, v)
                changed = True
        if not changed:
            break

    # Rapikan newline berlebih (>3 newline berturut)
    text = re.sub(r'\n{3,}', '\n\n', text)

    # 9. Seimbangkan tag HTML yang belum tertutup
    return balance_html_tags(text.strip())


def markdown_to_html(text):
    """Backward-compatible wrapper menggunakan format_ai_response_to_html."""
    return format_ai_response_to_html(text)


TELEGRAM_MSG_LIMIT = 3800


def split_html_message(text, limit=TELEGRAM_MSG_LIMIT):
    """Pecah teks HTML jadi beberapa bagian yang masing-masing muat di limit karakter Telegram.
    Tag HTML yang terpotong otomatis ditutup di akhir chunk dan dibuka kembali di chunk lanjutan."""
    if len(text) <= limit:
        return [text]

    chunks = []
    remaining = text
    TAG_REGEX = re.compile(r'<(/?)([a-zA-Z0-9_-]+)(?:\s+[^>]*)?>')
    carried_tags = []

    while remaining:
        prefix = ''.join(f'<{t}>' for t in carried_tags)
        suffix = ''.join(f'</{t}>' for t in reversed(carried_tags))
        budget = limit - len(prefix) - len(suffix)
        if budget <= 100:
            budget = limit // 2

        if len(remaining) <= budget:
            piece = remaining
            remaining = ''
        else:
            cut = budget
            for sep in ('\n\n', '\n', '. ', ' '):
                idx = remaining.rfind(sep, 0, budget)
                if idx > budget * 0.4:
                    cut = min(idx + len(sep), budget)
                    break
            piece = remaining[:cut]
            remaining = remaining[cut:]

        current_piece = prefix + piece
        stack = []
        pos = 0
        while True:
            m = TAG_REGEX.search(current_piece, pos)
            if not m:
                break
            is_closing = bool(m.group(1))
            tag_name = m.group(2).lower()
            if not is_closing:
                stack.append(tag_name)
            else:
                if stack and stack[-1] == tag_name:
                    stack.pop()
                elif tag_name in stack:
                    while stack and stack[-1] != tag_name:
                        stack.pop()
                    if stack:
                        stack.pop()
            pos = m.end()

        for t in reversed(stack):
            current_piece += f'</{t}>'
        carried_tags = stack
        chunks.append(current_piece)

    return chunks


def split_plain_message(text, limit=TELEGRAM_MSG_LIMIT):
    """Pecah teks polos/markdown jadi beberapa bagian yang masing-masing muat di limit Telegram."""
    if len(text) <= limit:
        return [text]

    chunks = []
    remaining = text
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        cut = limit
        for sep in ('\n\n', '\n', '. ', ' '):
            idx = remaining.rfind(sep, 0, limit)
            if idx > limit * 0.4:
                cut = min(idx + len(sep), limit)
                break
        chunks.append(remaining[:cut])
        remaining = remaining[cut:]
    return chunks


async def send_split_reply(status_msg, event, text, parse_mode='html', html_aware=False):
    """
    Edit status_msg jadi bagian pertama. Jika teks melebihi limit karakter Telegram,
    sisanya otomatis dikirimkan sebagai pesan lanjutan bersambung di chat baru.
    """
    splitter = split_html_message if html_aware else split_plain_message
    chunks = splitter(text)

    last_msg = None
    try:
        last_msg = await status_msg.edit(chunks[0], parse_mode=parse_mode, link_preview=False)
    except Exception as e:
        logger.warning(f"[send_split_reply] Gagal edit chunk 0 dengan parse_mode={parse_mode}: {e}, mencoba teks biasa...")
        try:
            fallback_txt = _strip_html_tags(chunks[0]) if parse_mode == 'html' else chunks[0]
            last_msg = await status_msg.edit(fallback_txt, parse_mode=None, link_preview=False)
        except Exception as e2:
            logger.error(f"[send_split_reply] Gagal edit chunk 0: {e2}")
            last_msg = status_msg

    for chunk in chunks[1:]:
        try:
            last_msg = await app.send_message(event.chat_id, chunk, parse_mode=parse_mode, reply_to=last_msg.id, link_preview=False)
        except Exception as e:
            logger.warning(f"[send_split_reply] Gagal kirim lanjutan dengan parse_mode={parse_mode}: {e}, mencoba teks biasa...")
            try:
                fallback_txt = _strip_html_tags(chunk) if parse_mode == 'html' else chunk
                last_msg = await app.send_message(event.chat_id, fallback_txt, parse_mode=None, reply_to=last_msg.id, link_preview=False)
            except Exception as e2:
                logger.error(f"[send_split_reply] Gagal kirim chunk lanjutan: {e2}")

    return last_msg

def clamp_percent(x):
    try: val = float(x)
    except: return 0.0
    return max(0.0, min(100.0, val))

def get_pretty_uptime():
    if not psutil: return "N/A"
    secs = int(time.time() - psutil.boot_time())
    d, rem = divmod(secs, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    return f"{d}d {h}h {m}m" if d else f"{h}h {m}m {s}s"
