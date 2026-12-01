# Dwi-Bot-Tele-

[![Python](https://img.shields.io/badge/Python-3.12%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Telethon](https://img.shields.io/badge/Telethon-MTProto-blueviolet?logo=telegram&logoColor=white)](https://github.com/LonamiWebs/Telethon)
[![AI](https://img.shields.io/badge/AI-Google%20Gemini-4285F4?logo=google&logoColor=white)](https://aistudio.google.com/)
[![OS](https://img.shields.io/badge/OS-Linux%20%7C%20macOS%20%7C%20Termux-success?logo=linux&logoColor=white)](https://github.com/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A modular, asynchronous multifunction Telegram bot powered by **Telethon (MTProto API)**. Engineered for speed, visual craft, and modern group administration, it combines cookieless media extraction across 13+ platforms with a persistent `aria2c` daemon and V8-cached Deno YouTube engine, QuotLy-style 2x supersampled quotation stickers, a high-fidelity Telegram-to-WhatsApp sticker pack converter (`/stwa`) with an optional native WhatsApp bridge, a granular group permission firewall, a multi-platform music suite (including Spotify playlist/album ZIP packs and Shazam recognition), live Formula 1 & MotoGP telemetry cards, a visual Bento server telemetry dashboard (`/stats`), Google Gemini 3.x chat/vision/TTS voice notes & FLUX.1 image generation, AI join verification, Gofile cloud mirroring, automated prayer alerts, and a detachable interactive server REPL console.

---

## Table of Contents

- [Core Highlights](#core-highlights)
- [Key Features](#key-features)
  - [1. Quotation Bubble Generator (`/qu`)](#1-quotation-bubble-generator-qu)
  - [2. Telegram → WhatsApp Sticker Pack Converter (`/stwa`)](#2-telegram--whatsapp-sticker-pack-converter-stwa)
  - [3. Group Permission Firewall (`/perm`)](#3-group-permission-firewall-perm)
  - [4. Universal Media Downloader](#4-universal-media-downloader)
  - [5. Music & Audio Suite (`/msc`)](#5-music--audio-suite-msc)
  - [6. Motorsport Hub (F1 & MotoGP)](#6-motorsport-hub-f1--motogp)
  - [7. Artificial Intelligence, Voice & Image Generation](#7-artificial-intelligence-voice--image-generation)
  - [8. Group Moderation & AI Join Verification Gate](#8-group-moderation--ai-join-verification-gate)
  - [9. Cloud Storage Mirroring (`/mirror`)](#9-cloud-storage-mirroring-mirror)
  - [10. Bento Server Telemetry & Prayer Alerts](#10-bento-server-telemetry--prayer-alerts)
  - [11. Interactive Terminal REPL Console](#11-interactive-terminal-repl-console)
- [Command Reference Matrix](#command-reference-matrix)
- [Terminal CLI & Interactive Console](#terminal-cli--interactive-console)
- [Project Architecture](#project-architecture)
- [System Requirements & Distro Support](#system-requirements--distro-support)
- [Installation & Quick Start](#installation--quick-start)
  - [Automated Installer (`install.sh`)](#automated-installer-installsh)
  - [CLI Flags Reference](#cli-flags-reference)
  - [Managing Bot Background Process](#managing-bot-background-process)
  - [Production Setup via Systemd](#production-setup-via-systemd)
  - [Manual Setup](#manual-setup)
- [Environment Configuration (`.env`)](#environment-configuration-env)
- [Companion Ecosystem](#companion-ecosystem)
- [Notes](#notes)
- [License](#license)

---

## Core Highlights

- **High-Throughput MTProto Engine (`uvloop` + `cryptg`)**: Built directly on Telethon's async MTProto protocol with a pre-warmed, persistent `ConnectionTcpAbridged` pipelined pool (`uploader/fast_telethon.py`) featuring adaptive FIFO-reservation pacing (up to 28 MB/s), parallel `UploadMediaRequest` resolution (`InvokeWithoutUpdatesRequest`), priority-ordered >10 media album chunking, and parallel MTProto `fast_download`.
- **Clean Modular Package Architecture**: Split into focused feature packages (`core/`, `ai/`, `admins/`, `asupan/`, `downloader/`, `general/`, `mirror/`, `music/`, `prayer/`, `racing/`, `scrapers/`, `stats/`, `stickers/`, `terminal/`, `uploader/`) with strict bot-username-bound command routing (`cmd_pat`) for multi-bot group safety.
- **Persistent V8-Cached YouTube Engine & Aria2 Daemon**: `scrapers/yt_engine.py` registers a persistent Deno JS Challenge Provider (`FastDenoJCP`) that caches preprocessed YouTube player ASTs inside V8 (~60x faster JS challenge solving, ~40ms vs ~2.5s), combined with thread-local persistent `YoutubeDL` instances, fast direct Innertube search, and a shared 16-connection `aria2c` JSON-RPC daemon.
- **Sharpness-First Telegram → WhatsApp Sticker Engine (`/stwa`)**: Converts full static `.webp`, video `.webm` (VP9+Alpha), and vector `.tgs` (`librlottie`) Telegram sticker packs using 1:1 bit-exact static passthrough, Google `cwebp -sharp_yuv`, fast BGRA + Google `img2webp -min_size -sharp_yuv` animated mastering, static-in-WebM auto-detection, `.wastickers`/ZIP export, and an optional owner-only localhost Native `stickerPackMessage` bridge to [WA-Ubot](https://github.com/DwiPrdn/WA-Ubot).
- **Context-Aware Gemini 3.x AI, Voice Notes & FLUX.1**: Rich Telegram HTML formatting backed by per-chat isolated SQLite WAL memory (`admins/chat_memory.py`), multimodal vision on `/aigm`, natural Opus voice notes via Gemini 3.8 Flash TTS on `/aigv`, and `1024×1024` FLUX.1 image generation on `/draw`.
- **Detachable Server REPL Console**: Monitor live chat streams, switch active conversations, reply to specific message IDs, upload local files, and run maintenance commands directly over a Unix domain socket (`./attach.sh`) without interrupting background systemd operation.

---

## Key Features

### 1. Quotation Bubble Generator (`/qu`)
Converts Telegram chat messages into QuotLy-style `.webp` stickers (`#31293d → #241e2d` dark plum gradient, rounded pill corners, and sweeping curved tail):
- **Single & Multi-Message Quoting**: Quote a single replied message (`/qu`) or combine up to 10 sequential messages (`/qu 2` .. `/qu 10`) with native sender grouping.
- **Custom Text & Standalone Quotes**: Override quoted text (`/qu <custom text>` on reply) or render a bubble directly from your own prompt.
- **Group Role Badges & Member Tags**: Automatically detects Telegram participant roles and custom titles (`rank`) — renders **purple pill badges** for Owners, **green pill badges** for Admins, and **muted text tags** for regular members.
- **Full Color Emoji & Multilingual Typography**: Bold/regular **Roboto** typography with automatic **WenQuanYi Micro Hei** CJK fallback and **Noto Color Emoji** bitmap rendering.
- **2x Ultra-HD Supersampling**: Renders at 2x resolution and downscales cleanly to Telegram's 512px WebP sticker canvas via Lanczos resampling.

### 2. Telegram → WhatsApp Sticker Pack Converter (`/stwa`)
Converts any Telegram sticker pack — via replying to a sticker, sending a `t.me/addstickers/<name>` link, or passing a pack short name (`/stwa`, `/tele2wa`, `/t2wa`) — into WhatsApp-ready packs:
- **All Telegram Sticker Formats Supported**: Handles static `.webp`, video `.webm` (VP9 + Alpha transparency), and animated Lottie vector `.tgs` (rendered via native C++ `librlottie`).
- **Sharpness-First Encoding Pipeline (`stickers/tele2wa.py`)**:
  - **1:1 Bit-Exact Static Passthrough**: Static `512×512` Telegram `.webp` stickers already `≤ 99.5 KB` are passed through directly with zero re-encoding; larger/non-512px static images use Google `cwebp -sharp_yuv -m 6` binary search.
  - **Static-in-WebM Auto-Detection**: Short `≤ 0.7s` single-frame/static `.webm` stickers (e.g. from `/snatch`) are automatically converted into crisp static WebP stickers instead of lossy animated WebP.
  - **Animated BGRA + `img2webp` Master Pass**: Runs a fast 4-step `ffmpeg` BGRA binary search across full `512×512` frame-rate tiers (`20 → 15 → 12 → 10 → 8 → 6` fps) followed by a final Google `img2webp -min_size -sharp_yuv -lossy` master pass for noticeably cleaner edges and alpha within WhatsApp's strict `≤ 500 KB` animated (`≤ 100 KB` static) budget.
  - **High-Res Pack Covers & Smart Splitting**: Generates `256×256` WebP covers + `96×96` tray icons, automatically separates static vs. animated stickers, and chunks large packs into WhatsApp's 30-sticker maximum per pack.
- **Flexible Delivery Options**:
  - Interactive inline buttons & range replies (e.g. `1-30`, `31-60`) with optional custom pack author name.
  - Export as `.wastickers` (ready to import in Sticker Maker / Sticker.ly) or raw WebP `.zip` archive.
  - **Optional Owner-Only Native WhatsApp Bridge**: When configured with `WA_BRIDGE_SECRET` pointing to a local [WA-Ubot](https://github.com/DwiPrdn/WA-Ubot) instance (`127.0.0.1:18766`), bot owners unlock one-tap **Send Native Pack to WhatsApp** buttons (and `1-15 wa` range replies) that deliver a native WhatsApp `stickerPackMessage` directly into WhatsApp with zero third-party importer app needed.
- **Sticker Pack Snatcher (`/snatch`)**: Reply to any sticker, photo, video, or GIF — or supply a supported media URL — to add it directly to your personal Telegram sticker pack.

### 3. Group Permission Firewall (`/perm`)
Granular permission system for bot owners and super users to control which modules are active per group chat:
- **8 Distinct Feature Categories**:
  - `downloader`: Social media extractors (TikTok, IG, YouTube, X, etc.)
  - `mirror`: Gofile cloud uploader and link resolvers
  - `ai`: Google Gemini chat, vision, voice notes, styles, and FLUX.1 drawing
  - `music`: Music search, downloader, Spotify playlists, and Shazam recognition
  - `racing`: Formula 1 and MotoGP telemetry dashboards
  - `quote`: `/qu` sticker quotation generator
  - `asupan`: Random curated video clips
  - `tools`: Utilities like `/snatch`, `/stwa`, `/praytime`, and diagnostics
- **Mass Toggle & Exceptions**:
  - Enable with exclusions: `/perm on exc <downloader> <mirror> off`
  - Disable with inclusions: `/perm off exc <ai> <tools> on`
  - Per-feature toggle: `/perm <downloader> off <asupan> on`
- **Global Overview**: `/permlist` displays an overview matrix of all configured groups and disabled modules.

### 4. Universal Media Downloader
Paste any supported URL into the chat (or call `/dl <url>`) and the bot automatically resolves, downloads, and uploads the best available quality:
- **Instagram**: Cookieless scraper for Reels, single posts, and multi-slide photo/video carousels, with automatic cookie fallback for restricted posts.
- **TikTok**: Native direct SSR scraper (zero `yt-dlp`) supporting watermark-free HD H.264 MP4 videos and parallel full-resolution photo carousels, with rate-limit-safe TikWM fallback for geo-restricted links.
- **YouTube, Shorts & Community**: Backed by `scrapers/yt_engine.py` (`FastDenoJCP` V8-cached Deno JS challenge solver + thread-local `YoutubeDL`) and parallel 16-connection `aria2c` downloads with zero-reencode `ffmpeg` remux, live progress bar (`Downloading → Merging → Uploading`), configurable `/vidset` (`360p` → `4K 2160p` / Best), inline resolution override (`4k https://youtu.be/...`), cookieless Community Post multi-image scraping, and direct MP3 extraction.
- **Twitter / X**: Best-resolution MP4 downloads and complete multi-image albums.
- **Threads & Facebook**: Cookieless extraction for public videos, Reels, and high-resolution photo posts.
- **Pinterest**: Video pins, animated GIFs, and high-resolution images.
- **Additional Platforms**: Reddit (muxed audio/video), Bluesky, CapCut templates, and Pixiv illustrations.
- **Smart Group Coexistence**: Automatically ignores foreign bot commands (`/play`, `/yt`, `/song`, etc.) and long conversational messages in groups unless explicitly invoked via `/dl` or mentioning the bot.

### 5. Music & Audio Suite (`/msc`)
- **Interactive Multi-Platform Search**: Search by song title or lyrics (`/msc <query>`) and switch between YouTube, Spotify, and SoundCloud results via inline buttons.
- **High-Speed Single-Track Downloads**: Paste YouTube, Spotify, or SoundCloud links (`/msc <url>`) for 16-connection `aria2c` accelerated downloads — FLAC lossless audio for YouTube and 320kbps MP3 for Spotify & SoundCloud.
- **Spotify Playlists & Albums (Up to 1,000 Tracks)**: Paste any Spotify playlist or album URL to open an interactive paginated track picker — download individual playable 320k MP3s or bundle the entire playlist/album into auto-split `≤ 1.85 GB` ZIP archives (configure optional `SPOTIFY_CLIENT_ID` & `SPOTIFY_CLIENT_SECRET` to unlock playlists/albums over 100 tracks).
- **Shazam Song Recognition**: Reply to any voice note, audio file, or video clip with `/msc` to identify the song title and artist automatically.
- **Full ID3 & Telegram Cover Art**: Embeds high-resolution artwork, artist/title tags, exact probed durations (`ffprobe`), and `< 200 KB` JPEG player thumbnails.

### 6. Motorsport Hub (F1 & MotoGP)
- **Central Racing Hub (`/racing`)**: Interactive dashboard with inline buttons to jump between Formula 1 and MotoGP sessions instantly.
- **Formula 1 (`/f1`)**: Live World Championship Driver & Constructor standings, upcoming Grand Prix calendar, and Race / Sprint / Qualifying / Free Practice classifications rendered into broadcast-grade telemetry cards with official F1 display typography (`Formula1-Bold`, `Formula1-Wide`), vector flags, constructor accents, and driver cutouts.
- **MotoGP (`/motogp`)**: World Championship Rider standings and Grand Prix Race / Sprint / Qualifying / Free Practice classifications rendered with manufacturer branding (Ducati, Yamaha, Honda, Aprilia, KTM, VR46, Trackhouse) and rider cutouts.

### 7. Artificial Intelligence, Voice & Image Generation
- **Google Gemini 3.x Engine (`ai/gemini.py`)**: Powered by `gemini-3.5-flash-lite` with automatic 3.x fallback chain (`gemini-3.1-flash-lite` → `gemini-3.5-flash` → `gemini-3-flash-preview`), multi-key API pool rotation (`GEMINI_KEYS`), stale keep-alive socket retry, and resilient backoff.
- **Multimodal Vision & Group Memory (`/aigm`)**: Supports multi-turn text conversations, multimodal vision analysis on attached/replied photos, stickers, and media, plus a per-chat isolated SQLite WAL message archive (`admins/chat_memory.py`, up to 5,000 messages per chat) so the AI can summarize recent discussions, search past messages by keyword or sender, and generate clickable supergroup jump links.
- **Rich Telegram HTML Output (`core/formatting.py`)**: Converts Markdown responses into clean Telegram HTML with headings, bold/italic/underline/strikethrough/spoilers, fenced code blocks, aligned monospace tables, short & expandable blockquotes, clickable links, and preserved lists.
- **AI Voice Notes (`/aigv`)**: Generates natural spoken replies via **Gemini 3.8 Flash TTS** (`gemini-3.8-flash-tts` → `gemini-3.8-flash-lite-tts` → `gemini-3.1-flash-tts-preview`) encoded to native Telegram Opus `.ogg` voice notes with persona-matched voices and `edge-tts` fallback.
- **AI Image Generation (`/draw <prompt>`)**: Watermark-free `1024×1024` generation via **FLUX.1-schnell / FLUX.1-merged** (with multi-Space + Pollinations fallback) and automatic non-English prompt translation & enhancement.
- **Personas & Diagnostics (`/setstyle`, `/statusai`)**: Customize conversational tone/persona (e.g., Alya, Gavin, casual, technical, formal) and inspect active model/API pool health.

### 8. Group Moderation & AI Join Verification Gate
- **AI Join Verification Gate (`/verify on|off`)**: Automatically restricts newly joined members, issues a private DM deep-link, generates dynamic human/logic verification questions via Gemini AI (Indonesian or English), evaluates natural answers, unmutes verified humans, and auto-kicks spambots on failed attempts or timeout.
- **Precision Keyword Auto-Responders (`/filter`, `/stop`, `/stopall`, `/filters`)**: Whole-word Unicode boundary matching (`(?<!\w)...(?!\w)`) prevents false substring triggers (e.g., `ampun` will not trigger on `kampung`), with optional `exact:`, `prefix:`, and `contains:` prefixes; preserves text, stickers, photos, voice/video notes, documents, and media albums.
- **Group Notes (`/save`, `/get`, `#notename`, `/notes`, `/clear`, `/notereply`)**: Stores text snippets, files, and multi-media albums (`grouped_id`) on disk, with configurable `/notereply on|off` behavior for replying to quoted targets.
- **Welcome Greetings (`/welcome`, `/setwelcome`, `/resetwelcome`)**: Customizable member greetings with template placeholders (`{first}`, `{last}`, `{fullname}`, `{username}`, `{mention}`, `{chatname}`, `{id}`).
- **Group Ban & User Info (`/ban`, `/info`)**: Reply-based member ban (with admin protection) and user identity lookup card.

### 9. Cloud Storage Mirroring (`/mirror`)
- **High-Speed Streaming Gofile Uploads**: 4 MB async streaming multipart uploader with explicit `Content-Length` and least-loaded regional server selection, mirroring files up to 2 GB directly to Gofile.io.
- **Multi-Source Ingestion**:
  - Reply to any Telegram file, document, video, or audio with `/mirror` (accelerated via parallel MTProto `fast_download`).
  - Pass direct HTTP/HTTPS URLs (accelerated via persistent 16-connection `aria2c`).
  - Automatic link resolvers for Google Drive, Mediafire, SourceForge, Pixeldrain (supports optional `PIXELDRAIN_API_KEY` Basic Auth), and Mega.nz.
- **Real-Time Telemetry**: Live ASCII progress bar displaying transferred size, speed (MB/s), elapsed time, and ETA.

### 10. Bento Server Telemetry & Prayer Alerts
- **Bento Telemetry Dashboard (`/stats`)**: Renders a dark obsidian/zinc visual telemetry card (`stats/dashboard.py`) with 4x supersampled radial ring gauges for live CPU, RAM, swap, disk usage, network I/O, bot uptime, and Telegram chat metrics.
- **Daily Prayer Times & Auto-Adzan (`/praytime [city]`)**: Calculates exact daily prayer times (Subuh, Terbit, Dzuhur, Ashar, Maghrib, Isya) with next-prayer countdown and a background scheduler that broadcasts visual prayer cards and adzan notifications to configured chats.

### 11. Interactive Terminal REPL Console
Built with `prompt-toolkit` (`terminal/cli.py`) to give server administrators full control directly from SSH without opening a Telegram client:
- Live system telemetry banner (CPU, RAM, OS, Python version, active AI model).
- Color-coded incoming chat event stream with non-interrupting `patch_stdout` prompt rendering.
- Detachable Unix Domain Socket IPC (`./attach.sh`) for 24/7 systemd deployments.

---

## Command Reference Matrix

### General & Administration
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/start` | Everyone | Display main menu and bot overview | `/start` |
| `/help` | Everyone | Complete interactive command guide | `/help` |
| `/ping` | Everyone | Check bot responsiveness and network latency | `/ping` |
| `/stats` | Everyone | Render visual Bento server & bot telemetry card | `/stats` |
| `/info` | Everyone | Display Telegram user ID and profile details | `/info` or reply |
| `/changelog` | Everyone | View bot update history (`/changelogs`, `/whatsnew`) | `/changelog` |
| `/chatowner` | Everyone | Start anonymous relay chat with the bot owner (`/askowner`) | `/chatowner` |
| `/stopchat` | Everyone | End active owner relay conversation (`/endchat`) | `/stopchat` |
| `/addsu <id>` | Owner | Grant Super User privileges | `/addsu 123456789` |
| `/rmsu <id>` | Owner | Revoke Super User privileges | `/rmsu 123456789` |
| `/bl <id>` | Owner / SU | Add user to global bot blacklist | `/bl 123456789` |
| `/unbl <id>` | Owner / SU | Remove user from global blacklist | `/unbl 123456789` |
| `/list` | Owner | List all known chats/groups tracked by the bot | `/list` |
| `/ann <msg>` | Owner | Broadcast announcement (text or replied media) to known chats | `/ann Maintenance at 02:00` |
| `/update` / `/restart` | Owner | Pull latest updates / gracefully restart the bot process | `/restart` |

### Permissions Management
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/perm` | Owner / SU | View current group's feature permission status | `/perm` |
| `/perm on` | Owner / SU | Enable all bot features in the current group | `/perm on` |
| `/perm off` | Owner / SU | Lock all bot features in the current group | `/perm off` |
| `/perm <ft> <on/off>` | Owner / SU | Toggle specific feature categories | `/perm downloader off` |
| `/perm on exc ...` | Owner / SU | Enable all except specified features | `/perm on exc <mirror> <asupan> off` |
| `/perm off exc ...` | Owner / SU | Disable all except specified features | `/perm off exc <ai> <tools> on` |
| `/permlist` | Owner / SU | Display permission matrix of all configured groups | `/permlist` |

*Available permission categories:* `all`, `downloader`, `mirror`, `ai`, `music`, `racing`, `quote`, `asupan`, `tools`.

### Quotation & Stickers
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/qu` | Everyone | Convert replied message to a 2x supersampled quote sticker | *Reply to message* `/qu` |
| `/qu <count>` | Everyone | Combine up to 10 sequential messages into one quote sticker | *Reply to 1st message* `/qu 3` |
| `/qu <text>` | Everyone | Quote replied message with custom text (or self-quote without reply) | `/qu Hello from Telethon` |
| `/snatch` | Everyone | Add replied sticker/photo/video/GIF (or URL) to your Telegram pack | *Reply to media* `/snatch` |
| `/stwa [link\|name] [author]` | Everyone | Convert Telegram sticker pack → WhatsApp `.wastickers` / ZIP / Native WA (`/tele2wa`, `/t2wa`) | *Reply sticker* `/stwa MyPack` |

### Media Downloader & Cloud Mirror
| Action / Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| *Send Link* / `/dl <url>` | Everyone | Download media from 13+ platforms (`/download`, `/unduh`) | Paste TikTok/IG/YT/X link or `/dl <url>` |
| `/vidset` | Everyone | Configure preferred YouTube video resolution (360p – 4K / Best) | `/vidset` |
| `/mirror <link>` | Everyone | Upload direct/cloud URL straight to Gofile.io | `/mirror https://example.com/file.zip` |
| `/mirror` (*reply*) | Everyone | Mirror replied Telegram file/media to Gofile.io (up to 2 GB) | *Reply to video* `/mirror` |
| `/asupan` | Everyone | Fetch random curated short video clip | `/asupan` |
| `/asupopt` | Everyone | Configure curated video clip feed preferences | `/asupopt` |

### Music Suite
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/msc <title>` | Everyone | Interactive search across YouTube, Spotify, and SoundCloud | `/msc Bohemian Rhapsody` |
| `/msc <url>` | Everyone | Download YouTube (FLAC), SoundCloud, or Spotify tracks/playlists/albums | `/msc https://open.spotify.com/...` |
| `/msc` (*reply*) | Everyone | Shazam song identification on replied voice note, audio, or video | *Reply to audio* `/msc` |

### Motorsport Hub
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/racing` | Everyone | Central motorsport dashboard with quick navigation buttons | `/racing` |
| `/f1 [sub]` | Everyone | Formula 1 standings, schedule, and session telemetry cards | `/f1`, `/f1 schedule`, `/f1 results` |
| `/motogp [sub]` | Everyone | MotoGP rider standings, schedule, and race/sprint classifications | `/motogp`, `/motogp results` |

### AI Assistant, Voice & Image Generation
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/aigm <prompt>` | Everyone | Multi-turn Gemini 3.x chat, vision (on replied media), & group memory helper | `/aigm Summarize the last 20 messages` |
| `/aigv <prompt>` | Everyone | Generate spoken AI voice note (Gemini 3.8 Flash TTS → Opus `.ogg`) | `/aigv Explain MTProto in 30 seconds` |
| `/draw <prompt>` | Everyone | Generate watermark-free `1024×1024` images via FLUX.1 | `/draw cyberpunk neon city in rain` |
| `/setstyle <style>` | Everyone | Switch AI conversational persona/style | `/setstyle technical and concise` |
| `/statusai` | Everyone | Inspect active Gemini model, persona, and API key pool status | `/statusai` |

### Group Moderation & Verification
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/verify <on/off>` | Admin | Enable/disable AI-powered DM join verification gate | `/verify on` |
| `/filter <word> <reply>` | Admin | Set whole-word keyword auto-reply (text or replied media/album) | `/filter rules Read pinned message` |
| `/stop <word>` | Admin | Remove a specific keyword filter | `/stop rules` |
| `/stopall` | Admin | Clear all keyword filters in the current group | `/stopall` |
| `/filters` | Admin | List all active keyword filters in the group | `/filters` |
| `/save <name> [text]` | Admin | Save a group note with optional disk-backed media/album support | *Reply album* `/save price` |
| `/get <name>` or `#name` | Everyone | Retrieve a saved group note or album | `#price` or `/get price` |
| `/notes` | Everyone | List all saved notes in the group | `/notes` |
| `/clear <name>` | Admin | Delete a group note and its stored media files | `/clear price` |
| `/notereply <on/off>` | Admin | Toggle whether `#note` replies to the quoted user (`/notesreply`) | `/notereply on` |
| `/welcome <on/off/noformat>` | Admin | Toggle welcome greetings for new members | `/welcome on` |
| `/setwelcome <text>` | Admin | Set custom welcome greeting (supports `{first}`, `{mention}`, etc.) | `/setwelcome Welcome {first}!` |
| `/resetwelcome` | Admin | Reset welcome greeting to default template | `/resetwelcome` |
| `/ban` (*reply*) | Admin | Ban the replied member from the group | *Reply to user* `/ban` |

### Prayer Times
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/praytime [city]` | Everyone | Display daily prayer times schedule, countdown, and adzan controls | `/praytime Jakarta` |

---

## Terminal CLI & Interactive Console

The bot includes an interactive server console powered by `prompt_toolkit`. It can run directly in a foreground shell/tmux session or attach live to a background **systemd service** without interrupting the bot.

### Safe Attach Mode via Unix Domain Socket (`./attach.sh`)
When running as a background daemon or systemd service:
- **Clean Systemd Journal**: `journalctl` receives only clean structured logs without raw ANSI cursor movements or prompt pollution.
- **Live Socket Attach**: Run `./attach.sh` anytime from SSH to attach to the running bot over Unix Domain Socket (`/tmp/tgbot_interactive.sock`).
- **Non-Interrupting Input**: Powered by `prompt_toolkit.patch_stdout`, incoming chat notifications print cleanly above your input prompt without scrambling active typing.
- **Safe Detach**: Leave anytime with `/detach` or `Ctrl+C` while the bot keeps running uninterrupted in the background.

```text
  ▄██████▄    Radp Bot CLI v2.7.0
  ██    ██    Owner · 1234567890
  ███████▀    gemini-3.5-flash-lite · Telethon
  ██  ▀██▄    ~/Dwi-Bot-Tele-
  ██    ██
  ▀▀    ▀▀
────────────────────────────────────────────────────────────────────────────────
```

### Server Console Commands
- `/list` — List all tracked groups, channels, and private chats with their Telegram IDs.
- `/openg <chat_id>` — Switch active chat session to the target chat ID (e.g. `/openg -100123456789`).
- `<text>` — Send a plain message directly into the currently opened chat.
- `/read [count]` — Display the last `count` messages (default: 10) from the active chat.
- `/r #[msg_id] <text>` — Reply to a specific message ID in the active chat (e.g. `/r #4521 Hello!`).
- `<filepath> [caption]` — Upload a local photo, video, audio, or document directly into the active chat.
- `/mute` / `/unmute` — Toggle live incoming message streaming in the console.
- `/detach` — Safely detach from the console while leaving the bot running in the background.
- `/restart` — Gracefully restart the bot process in place.
- `/stop` or `/exit` — Stop the bot process (prompts for confirmation when attached).

---

## Project Architecture

```text
├── main.py                      # Entrypoint: uvloop bootstrap, module registration & background tasks
├── attach.sh                    # Quick launcher to attach to the interactive console
├── attach.py                    # Unix domain socket IPC console client
├── install.sh                   # Universal multi-distro system installer
├── requirements.txt             # Python dependencies
├── .env.example                 # Environment configuration template
├── .env                         # Active credentials (chmod 600, gitignored)
│
├── core/                        # Core framework, config, permissions & formatting
│   ├── bootstrap.py             # Async loop, optional dependency checks & service startup
│   ├── config.py                # Env loading, strict bot-bound command regex (cmd_pat), DB paths & client
│   ├── db.py                    # Safe atomic JSON storage helpers
│   ├── fonts.py                 # Cross-distro system font resolver
│   ├── formatting.py            # Markdown → rich Telegram HTML renderer
│   ├── menus.py                 # Interactive /start & /help menus
│   ├── middleware.py            # Blacklist enforcement & chat memory ingestion middleware
│   └── permissions.py           # Granular 8-category group permission firewall (/perm)
│
├── ai/                          # Artificial intelligence suite
│   ├── gemini.py                # Gemini 3.x HTTP client, multi-key pool rotation & fallback chain
│   ├── handlers.py              # /aigm chat, multimodal vision & group memory query handler
│   ├── voice.py                 # /aigv Gemini 3.8 Flash TTS → Opus .ogg voice notes + edge-tts fallback
│   ├── draw.py                  # /draw FLUX.1 1024×1024 image generator with prompt translation
│   └── persona.py               # Customizable conversational personas & system prompts
│
├── admins/                      # Group administration, security & AI memory
│   ├── moderation.py            # Whole-word filters, disk-backed notes/albums, welcome messages
│   ├── verify.py                # AI-powered DM join verification gate (/verify)
│   └── chat_memory.py           # Per-chat isolated SQLite WAL message archive for AI context
│
├── stickers/                    # Sticker creation, snatching & WhatsApp conversion
│   ├── handlers.py              # /qu, /snatch, and /stwa (/tele2wa) Telegram handlers & native bridge UI
│   ├── quote.py                 # 2x supersampled QuotLy-style sticker bubble renderer
│   ├── snatcher.py              # Telegram sticker pack snatcher (media & social URLs)
│   ├── tele2wa.py               # Static 1:1 passthrough, cwebp/img2webp sharp_yuv, BGRA & librlottie engine
│   └── fonts/                   # Bundled CJK fallback font (wqy-microhei)
│
├── downloader/                  # Universal social media download router
│   └── handlers.py              # Auto-URL detection, /dl command, smart group coexistence & album sending
│
├── scrapers/                    # Cookieless platform extractors & download engines
│   ├── yt_engine.py             # Persistent V8-cached Deno JS Challenge Provider (FastDenoJCP) + Innertube
│   ├── aria2_dl.py              # Persistent 16-connection aria2c JSON-RPC daemon + aiohttp fallback
│   ├── youtube.py               # Parallel aria2c YouTube (144p–4K), Shorts & Community post scraper
│   ├── tiktok.py                # Native direct SSR TikTok video & carousel scraper (TikWM fallback)
│   ├── ig.py                    # Instagram Reels, posts & carousels (cookieless + cookie fallback)
│   ├── spotify.py               # Spotify single track, playlist & album resolver (up to 1,000 tracks)
│   ├── soundcloud.py            # SoundCloud audio scraper
│   ├── twitter.py               # Twitter / X video & album scraper
│   ├── threads.py               # Cookieless Threads post, carousel & video extractor
│   ├── facebook.py              # Facebook public videos & Reels downloader
│   ├── pinterest.py             # Pinterest image, GIF & video scraper
│   ├── reddit.py                # Reddit muxed audio/video downloader
│   ├── bluesky.py               # Bluesky media scraper
│   ├── capcut.py                # CapCut template downloader
│   └── pixiv.py                 # Pixiv illustration scraper
│
├── music/                       # Interactive music search, playlists & Shazam
│   └── handlers.py              # /msc search, Spotify playlist/album ZIP builder & Shazam recognition
│
├── mirror/                      # Cloud mirror & direct link resolvers
│   ├── handlers.py              # /mirror Telegram command handler
│   ├── gofile_upload.py         # 4 MB async streaming Gofile uploader with live progress bar
│   ├── gofile_api.py            # Gofile API regional server client
│   ├── link_resolvers.py        # Direct link resolvers (GDrive, Mediafire, SourceForge, Pixeldrain)
│   └── mega_dl.py               # Mega.nz downloader
│
├── racing/                      # Motorsport telemetry hub
│   ├── handlers.py              # /racing, /f1, and /motogp interactive handlers
│   ├── racing_service.py        # F1 & MotoGP live standings, calendar & session API client
│   ├── renderer.py              # Broadcast-grade Pillow telemetry card renderer
│   ├── assets/                  # Driver cutouts, team badges & manufacturer logos
│   └── fonts/                   # Official Formula 1 & MotoGP display typography
│
├── stats/                       # Server telemetry card generator
│   ├── handlers.py              # /stats command handler
│   └── dashboard.py             # 4x supersampled Bento telemetry dashboard renderer
│
├── prayer/                      # Prayer times & automated adzan
│   └── handlers.py              # /praytime schedules, visual cards & background adzan scheduler
│
├── asupan/                      # Curated short video feed
│   └── handlers.py              # /asupan & /asupopt handlers
│
├── general/                     # Core bot utilities & owner relay
│   ├── handlers.py              # /start, /help, /ping, /info, /ban, /vidset, /ann, /list, /update, /restart
│   ├── admin_perms.py           # /addsu, /rmsu, /bl, /unbl, /perm, /permlist
│   ├── chatowner.py             # /chatowner anonymous bidirectional owner relay
│   └── restart_notify.py        # Post-restart/update status notification helper
│
├── terminal/                    # Server REPL console
│   └── cli.py                   # prompt_toolkit REPL & Unix domain socket IPC server
│
├── uploader/                    # Telethon MTProto transfer acceleration
│   └── fast_telethon.py         # Pre-warmed TcpAbridged MTProto upload/download pool (up to 28 MB/s)
│
└── dbbot/                       # Persistent runtime storage (gitignored runtime data)
    ├── db_chat/                 # Group permissions, filters, notes, verify settings & chat_memory.db
    ├── db_user/                 # AI history, styles, blacklist, super users, download cache
    ├── db_prayers/              # Prayer schedules & card assets
    ├── cookies/                 # Optional browser cookies for fallback scrapers
    ├── saved_media/             # Disk-backed group notes & filter media assets
    ├── session/                 # Telethon MTProto session file
    └── logs/                    # Rotating runtime log (bot.log)
```

---

## System Requirements & Distro Support

- **Python Version**: Python 3.12 or newer (`3.12`, `3.13`, `3.14+`).
- **Required External Binaries**: `ffmpeg`, `aria2c`, `git`, `curl`, `tmux`.
- **Recommended Binaries for Full Performance & Sticker Quality**:
  - `webp` (`cwebp`, `img2webp` — enables sharp `-sharp_yuv` WebP encoding for `/stwa`).
  - `deno` (or `node`) — enables the persistent V8-cached `FastDenoJCP` YouTube JS challenge solver (~60x faster extraction).
  - `librlottie` (`librlottie0-1` on Ubuntu/Debian) — enables native C++ rendering of animated `.tgs` vector stickers in `/stwa`.

### Tested Linux Distributions
| Distribution | Package Manager | Status | Notes |
| :--- | :--- | :--- | :--- |
| **Ubuntu 24.04+ (Noble)** | `apt` | Fully Tested | Recommended distribution (ships with Python 3.12+) |
| **Debian 12+ / 13** | `apt` | Fully Tested | Requires Python >= 3.12 (standard on Debian 13 / backports) |
| **Alpine Linux (latest)** | `apk` | Fully Tested | Uses musl wheels; automatically installs `audioop-lts` |
| **Fedora 40+ / Rawhide** | `dnf` | Fully Tested | Uses official Fedora Python 3.12/3.13+ packages |
| **Arch Linux / Manjaro** | `pacman` | Fully Tested | Rolling release with latest Python |
| **openSUSE Tumbleweed/Leap** | `zypper` | Not Tested | Try and report |
| **Void Linux** | `xbps` | Not Tested | Try and report |
| **Android Termux** | `pkg` | Not Tested | Try and report |
| **macOS** | `brew` | Not Tested | Requires Homebrew |

---

## Installation & Quick Start

> **Note:** Automated installation (`install.sh`) may vary across distros — **Manual Setup** below is recommended for production servers.

### Automated Installer (`install.sh`)

Clone the repository and run the universal installer:

```bash
git clone https://github.com/DwiPrdn/Dwi-Bot-Tele-.git
cd Dwi-Bot-Tele-
chmod +x install.sh
./install.sh
```

The installer detects your operating system, installs required system packages, creates an isolated Python virtual environment, installs `requirements.txt`, configures `.env`, and generates process runner scripts.

#### Unattended / Non-Interactive Mode (`-y`)
For automated deployments or containers, pass `-y` with environment variables:

```bash
API_ID=12345678 \
API_HASH="your_api_hash" \
BOT_TOKEN="123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11" \
BOT_USERNAME="YourBotUsername" \
OWNER_ID=1234567890 \
./install.sh -y
```

### CLI Flags Reference

| Flag | Description |
| :--- | :--- |
| `-y`, `--yes`, `--non-interactive` | Run installation without prompting; uses env vars or existing `.env` defaults |
| `--no-venv` | Skip creating a Python virtual environment and install into system Python |
| `--start` | Automatically launch the bot in a background tmux session after setup |
| `-h`, `--help` | Display installer help and options |

---

### Managing Bot Background Process

The installer creates management scripts in the repository root:

```bash
./start.sh                       # Starts the bot in a background tmux session
./status.sh                      # Shows process status, PID, CPU/RAM usage, and recent logs
./attach.sh / python3 attach.py  # Attaches to the interactive console (/detach or Ctrl+C to leave)
./restart.sh                     # Restarts the bot process
./stop.sh                        # Gracefully terminates the bot process
```

---

### Production Setup via Systemd

For 24/7 background production on Linux servers, create `/etc/systemd/system/telegram-bot.service`:

```ini
[Unit]
Description=Dwi-Bot-Tele Multifunction Telegram Bot
After=network.target network-online.target
Wants=network-online.target

[Service]
Type=simple
User=youruser
WorkingDirectory=/path/to/Dwi-Bot-Tele-
ExecStart=/bin/bash -c "tail -f /dev/null | /path/to/Dwi-Bot-Tele-/venv/bin/python3 /path/to/Dwi-Bot-Tele-/main.py"
Restart=always
RestartSec=5
KillMode=mixed
TimeoutStopSec=10
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
```

Manage the service:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-bot
sudo systemctl status telegram-bot
sudo journalctl -u telegram-bot -f
```

---

### Manual Setup

1. **Install System Dependencies**:
   ```bash
   # Ubuntu / Debian
   sudo apt-get update && sudo apt-get install -y \
     python3 python3-pip python3-venv ffmpeg aria2 webp librlottie0-1 \
     git curl tmux procps \
     fonts-wqy-microhei fonts-roboto-unhinted fonts-noto-color-emoji

   # Optional (Recommended for ~60x faster YouTube JS challenge solving):
   curl -fsSL https://deno.land/install.sh | sh
   ```

2. **Create Virtual Environment**:
   ```bash
   git clone https://github.com/DwiPrdn/Dwi-Bot-Tele-.git
   cd Dwi-Bot-Tele-
   python3 -m venv venv
   source venv/bin/activate
   pip install --upgrade pip setuptools wheel
   pip install -r requirements.txt
   ```

3. **Configure Environment**:
   ```bash
   cp .env.example .env
   chmod 600 .env
   nano .env
   ```

4. **Launch Bot**:
   ```bash
   python3 main.py
   ```

---

## Environment Configuration (`.env`)

Create `.env` in the repository root (see [`.env.example`](.env.example)):

```env
# ==========================================
# Telegram API Credentials
# Get yours at https://my.telegram.org/apps
# ==========================================
API_ID=12345678
API_HASH=your_api_hash_here

# ==========================================
# Telegram Bot Configuration
# Get your token from @BotFather on Telegram
# ==========================================
BOT_TOKEN=123456789:ABCDEF...
BOT_USERNAME=YourBotUsername
BOT_ID=123456789

# ==========================================
# Owner Configuration
# Numeric Telegram User ID (primary & optional secondary owner)
# ==========================================
OWNER_ID=1234567890
SECOND_OWNER_ID=

# ==========================================
# AI Service Keys (Google Gemini & Optional HuggingFace)
# Get Gemini keys at https://aistudio.google.com/app/apikey
# Separate multiple keys with commas for automatic rotation
# ==========================================
GEMINI_KEYS=AIzaSyA...,AIzaSyB...
MODEL_NAME=gemini-3.5-flash-lite
HF_TOKEN=

# ==========================================
# Cloud Mirror & Music Integrations (Optional)
# ==========================================
GOFILE_TOKEN=
PIXELDRAIN_API_KEY=

# Optional: Spotify Web API (https://developer.spotify.com/dashboard)
# Unlocks full playlists & albums > 100 tracks (up to 1,000 tracks)
SPOTIFY_CLIENT_ID=
SPOTIFY_CLIENT_SECRET=

# ==========================================
# Project Root Path (Optional — auto-detected if blank)
# ==========================================
BASE_PATH=

# ==========================================
# Optional: Localhost Bridge to WA-Ubot
# Enables owner-only one-tap Native WhatsApp Sticker Pack delivery from /stwa
# ==========================================
WA_BRIDGE_HOST=127.0.0.1
WA_BRIDGE_PORT=18766
WA_BRIDGE_SECRET=
```

---

## Companion Ecosystem

This repository is part of a 4-bot personal automation ecosystem:

- **[Dwi-Bot-Tele-](https://github.com/DwiPrdn/Dwi-Bot-Tele-)** *(this repo)* — Multifunction Telegram Bot (Telethon MTProto).
- **[Plendes-WA-Bot](https://github.com/DwiPrdn/Plendes-WA-Bot)** — Standalone WhatsApp Bot (Baileys + Python media/sticker/AI sidecar).
- **[WA-Ubot](https://github.com/DwiPrdn/WA-Ubot)** — Hardened Personal WhatsApp Userbot (HD 4K120 Story uploader, Story revoke sync, and optional localhost Native Sticker Pack bridge receiver for `/stwa`).
- **[Tele-Ubot](https://github.com/DwiPrdn/Tele-Ubot)** — Hardened Cython-compiled Personal Telegram Userbot.

---

## Notes

- **Speed Disclaimer**: Peak transfer speeds (up to 28 MB/s MTProto uploads & up to 500+ MB/s `aria2c` downloads) require hosting on a high-bandwidth **VPS** with low latency to your Telegram Data Center (e.g. Singapore for DC 5). Actual speeds on home networks or mobile/Termux depend on your bandwidth and distance to Telegram's DC.
- **Permissions**: If you encounter file write errors in `dbbot/`, verify directory ownership matches the user running `main.py`.
- Some features are actively evolving.

---

## License

This project is licensed under the [MIT License](LICENSE).
Feel free to contribute, open issues, or submit pull requests on GitHub.
