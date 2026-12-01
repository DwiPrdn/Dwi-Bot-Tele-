# Dwi-Bot-Tele-

[![Python](https://img.shields.io/badge/Python-3.12%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Telethon](https://img.shields.io/badge/Telethon-MTProto-blueviolet?logo=telegram&logoColor=white)](https://github.com/LonamiWebs/Telethon)
[![AI](https://img.shields.io/badge/AI-Google%20Gemini-4285F4?logo=google&logoColor=white)](https://aistudio.google.com/)
[![OS](https://img.shields.io/badge/OS-Linux%20%7C%20macOS%20%7C%20Termux-success?logo=linux&logoColor=white)](https://github.com/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

An advanced, asynchronous multifunction Telegram bot powered by **Telethon (MTProto API)**. Built for high performance, reliability, and modern group management, it features social media extraction across 13+ platforms with cookieless scrapers and aria2 acceleration, Quotly-style quotation sticker bubble creation with 2x supersampling, granular group permissions firewall, interactive music suite with Shazam song identification, live Formula 1 and MotoGP telemetry visual cards, AI-driven human verification challenges, cloud mirroring to Gofile, prayer alerts with auto-adzan broadcasts, and a terminal REPL console to control your bot directly from the host server.

---

## Table of Contents

- [Core Highlights](#core-highlights)
- [Key Features](#key-features)
  - [1. Quotation Bubble Generator (`/qu`)](#1-quotation-bubble-generator-qu)
  - [2. Group Permission Firewall (`/perm`)](#2-group-permission-firewall-perm)
  - [3. Universal Media Downloader](#3-universal-media-downloader)
  - [4. Music & Audio Suite (`/msc`)](#4-music--audio-suite-msc)
  - [5. Motorsport Hub (F1 & MotoGP)](#5-motorsport-hub-f1--motogp)
  - [6. Artificial Intelligence & Vision](#6-artificial-intelligence--vision)
  - [7. Group Moderation & AI Join Verification Gate](#7-group-moderation--ai-join-verification-gate)
  - [8. Cloud Storage Mirroring (`/mirror`)](#8-cloud-storage-mirroring-mirror)
  - [9. Automated Prayer Alerts & Adzan](#9-automated-prayer-alerts--adzan)
  - [10. Interactive Terminal REPL Console](#10-interactive-terminal-repl-console)
- [Command Reference Matrix](#command-reference-matrix)
- [Terminal CLI Usage](#terminal-cli-usage)
- [Project Architecture](#project-architecture)
- [System Requirements & Distro Support](#system-requirements--distro-support)
- [Installation & Quick Start](#installation--quick-start)
  - [Automated Installer (`install.sh`)](#automated-installer-installsh)
  - [CLI Flags Reference](#cli-flags-reference)
  - [Managing Bot Background Process](#managing-bot-background-process)
  - [Production Setup via Systemd](#production-setup-via-systemd)
  - [Manual Setup](#manual-setup)
- [Environment Configuration (`.env`)](#environment-configuration-env)
- [License](#license)

---

## Core Highlights

- **High-Throughput MTProto Engine (`uvloop` + `cryptg`)**: Built directly upon Telethon's asynchronous MTProto protocol with a pre-warmed, persistent `ConnectionTcpAbridged` pipelined pool (`uploader/fast_telethon.py`) featuring adaptive FIFO-reservation pacing (up to 28 MB/s), parallel `UploadMediaRequest` resolution (`InvokeWithoutUpdatesRequest`), priority-ordered >10 media album chunking, and parallel MTProto `fast_download`.
- **Modern Python (3.12+)**: Utilizes modern Python features including PEP 701 inline f-string syntax, full type handling, and `audioop-lts` compatibility on Python 3.13 / 3.14+.
- **Native Direct Scrapers & Persistent Aria2 Daemon**: Cookieless direct HTTP/SSR extractions (including a native TikTok SSR scraper with rate-limit-safe TikWM fallback for geo-restricted posts and parallel 16-connection `aria2c` YouTube downloads up to 4K 2160p) paired with a persistent 16-concurrency `aria2c` JSON-RPC daemon and adaptive fallback.
- **Context-Aware Gemini 3.5 AI Helper**: Rich Telegram HTML rendering (headings, code blocks, tables, blockquotes, spoilers) backed by per-chat isolated SQLite WAL memory so the AI can search & assist live group conversations.
- **2x Supersampled Sticker Engine & Telegram-to-WhatsApp Converter (`/stwa`)**: High-fidelity quotation rendering with Lanczos resampling, plus a full Telegram Sticker Pack → WhatsApp converter supporting static `.webp`, video `.webm` (VP9+Alpha), and vector `.tgs` (`librlottie`) with a sharpness-first WebP binary-search optimizer (`compression_level=6`) and optional owner-only localhost Native `stickerPackMessage` bridge to [WA-Ubot](https://github.com/DwiPrdn/WA-Ubot).
- **Enterprise-Grade Terminal REPL**: Manage chats, monitor real-time message streams, reply, upload server files, and execute maintenance commands directly from your server shell.

---

## Key Features

### 1. Quotation Bubble Generator (`/qu`)
Converts Telegram chat messages into QuotLy-style `.webp` stickers (`#31293d → #241e2d` dark plum gradient, plush pill corners, and sweeping curved tail):
- **Single & Multi-Message Quoting**: Quote single replies (`/qu`) or combine up to 10 sequential messages (`/qu 2`, `/qu 3`, etc.) with native sender grouping.
- **Group Role Badges & Member Tags**: Automatically detects Telegram participant roles and custom titles (`rank`) in groups — renders **purple pill badges** for group Owners, **green pill badges** for Admins, and **plain muted text tags** for regular members.
- **Authentic QuotLy Layout**: Subtle dark-plum vertical gradient, generous rounded corners, sweeping bottom-left tail, translucent peer-colored reply preview bars, rounded corners on embedded photos, and prominent circular avatars (with gradient initial fallback).
- **Full Color Emoji & Multilingual Typography**: Uses bold/regular **Roboto** typography with automatic **WenQuanYi Micro Hei** CJK fallback and **Noto Color Emoji** bitmap rendering (zero missing emoji boxes).
- **Ultra-HD Supersampling**: Renders at 2x resolution and downscales cleanly to Telegram's 512px WebP sticker standard via Lanczos resampling.

### 2. Group Permission Firewall (`/perm`)
Granular permission system for bot owners and super users to control which bot capabilities are accessible per group chat:
- **8 Distinct Feature Categories**:
  - `downloader`: Social media extractors (TikTok, IG, YouTube, X, etc.)
  - `mirror`: Gofile cloud uploader and link resolvers
  - `ai`: Google Gemini chat, vision, styles, and drawing
  - `music`: Music track search, downloader, and Shazam recognition
  - `racing`: Formula 1 and MotoGP telemetry dashboards
  - `quote`: `/qu` sticker quotation generator
  - `asupan`: Random curated video clips
  - `tools`: Utilities like `/snatch`, `/praytime`, `/tts`, and system diagnostics
- **Mass Toggle & Exceptions**:
  - Enable with exclusions: `/perm on exc <downloader> <mirror> off`
  - Disable with inclusions: `/perm off exc <ai> <tools> on`
  - Per-feature toggle: `/perm <downloader> off <asupan> on`
- **Global Overview**: `/permlist` displays an overview matrix of permitted groups and disabled modules.

### 3. Universal Media Downloader
Send any supported media URL into the chat, and the bot automatically resolves, downloads, and sends the highest available quality media:
- **Instagram**: Fast cookieless scraper for Reels, single posts, and multi-slide carousels (mix of photos and videos); automatic cookie fallback for private/restricted posts.
- **TikTok**: Native direct SSR scraper (zero `yt-dlp`) supporting watermark-free HD H.264 MP4 videos and parallel full-resolution photo carousel slideshows, with a rate-limit-safe TikWM fallback only for geo-restricted links.
- **YouTube, Shorts & Community**: Parallel 16-connection `aria2c` video+audio downloader with zero-reencode `ffmpeg` remux, auto-detected Deno/Node JS runtime, live progress bar (`Downloading → Merging → Uploading`), configurable `/vidset` (360p → 4K 2160p / Best) + inline resolution override (`4k https://youtu.be/...`), cookieless Community Post multi-image scraping, and direct MP3 audio conversion.
- **Twitter / X**: Best-resolution MP4 downloads and complete multi-image albums.
- **Threads & Facebook**: Cookieless extraction for public videos, Reels, and high-resolution photo posts.
- **Pinterest**: Video pins, animated GIFs, and high-res images.
- **Additional Platforms**: Reddit (muxed audio/video), Bluesky, CapCut templates, and Pixiv illustrations.
- **Persistent Aria2 Daemon & Fast MTProto Engine**: Shared `aria2c` JSON-RPC daemon (16-connection segmented downloads up to 500+ MB/s, 128MB disk cache, adaptive 16→4 step-down) paired with a pre-warmed `ConnectionTcpAbridged` MTProto upload pool (up to 28 MB/s, 10x faster parallel album resolution, >10 media priority chunking).

### 4. Music & Audio Suite (`/msc`)
- **Interactive Multi-Platform Search**: Search by song name or lyrics (`/msc <title>`); switch between YouTube, Spotify, and SoundCloud sources via inline buttons.
- **16-Connection Aria2 Accelerated Downloads**: Paste Spotify track URLs, YouTube music links, or SoundCloud links (`/msc <link>`) for parallel 16-connection `aria2c` downloads — FLAC lossless audio for YouTube and 320kbps / original-stream MP3 for Spotify & SoundCloud.
- **Shazam Song Recognition**: Reply to any voice note, audio file, or video clip with `/msc` or `/shazam` to identify the title, artist, album, and release date.
- **Full ID3 & Telegram Cover Art**: Automatically embeds high-res cover artwork, artist names, track titles, and exact probed durations (`ffprobe`) alongside guaranteed `<200KB` JPEG thumbnails for Telegram's audio player.

### 5. Motorsport Hub (F1 & MotoGP)
- **Central Racing Hub (`/racing`)**: Interactive dashboard with inline buttons to switch between Formula 1 and MotoGP sessions instantly.
- **Formula 1 (`/f1`)**:
  - Live World Championship Driver and Constructor standings.
  - Race, Sprint, Qualifying, and Free Practice classifications with complete vector country flags and constructor color accents.
  - Broadcast-grade telemetry cards generated with official F1 typography (`Formula1-Bold`, `Formula1-Wide`), driver cutouts with dark legibility scrims, and right-aligned timing columns.
- **MotoGP (`/motogp`)**:
  - World Championship Rider standings, Grand Prix Race, Sprint, Qualifying, and Free Practice lap times.
  - Visual broadcast cards with manufacturer branding (Ducati, Yamaha, Honda, Aprilia, KTM, VR46, Trackhouse), event country flags, and rider cutouts.

### 6. Artificial Intelligence, Voice & Image Generation
- **Google Gemini 3.x Engine**: Powered by `gemini-3.5-flash-lite` with automatic 3.x fallback (`gemini-3.1-flash-lite` → `gemini-3.5-flash` → `gemini-3-flash-preview`), stale keep-alive socket auto-retry, and resilient backoff.
- **Live Group & Chat Helper (`admins/chat_memory.py`)**: Per-chat isolated SQLite WAL message archive (`chat_memory.db`, up to 5,000 messages per chat) lets `/aigm` summarize recent discussions, locate past messages/media by keyword or sender, read replied messages, and return clickable Telegram supergroup jump links.
- **Rich Telegram HTML Output**: Automatically converts Gemini output into clean Telegram HTML with headings, bold/italic/underline/strikethrough/spoilers, syntax-highlighted fenced code blocks, aligned monospace tables, short & expandable blockquotes, clickable links, and preserved numbered lists.
- **Multi-Key API Pool**: Automatic API key rotation across multiple configured Gemini tokens to mitigate quota exhaustion.
- **AI Voice Notes (`/aigv`)**: Generates natural spoken replies via **Gemini 3.8 Flash TTS** (`gemini-3.8-flash-tts` → `gemini-3.8-flash-lite-tts` → `gemini-3.1-flash-tts-preview`) encoded to native Telegram Opus `.ogg` voice notes with persona-matched voices (female voice for Alya personas, male voice for Gavin/male personas) and `edge-tts` fallback.
- **AI Image Generation (`/draw <prompt>`)**: Watermark-free `1024×1024` generation via **FLUX.1-schnell / FLUX.1-merged** (with multi-Space + Pollinations fallback), automatic non-English/Indonesian prompt translation & enhancement, delivered as crisp JPEG Telegram photos.
- **Conversational Tone (`/setstyle <style>`)**: Customize the bot's persona (Alya/Gavin, casual, sarcastic, formal, technical, etc.).
- **Diagnostics (`/statusai`)**: View active persona and AI health.

### 7. Group Moderation & AI Join Verification Gate
- **AI Verification Gate (`/verify on|off`)**:
  - Automatically restricts newly joined members from sending messages.
  - Issues a private DM deep-link redirecting the user to complete a verification question.
  - Gemini AI generates dynamic logic/human challenges in Indonesian or English.
  - Answers are evaluated by AI for natural human comprehension.
  - Successfully unmutes the user; auto-kicks spambots after 3 failed attempts or timeout.
- **Precision Keyword Auto-Responders (`/filter`)**:
  - Whole-word Unicode boundary matching (`(?<!\w)...(?!\w)`) prevents false triggers on partial substrings or embedded URLs (e.g., `ampun` will not trigger on `kampung`), with optional `exact:`, `prefix:`, and `contains:` prefixes.
  - Preserves text, stickers, photos, voice notes, video notes, documents, and media albums.
- **Group Notes (`/save`, `/get`, `#notename`)**:
  - Stores text snippets or media triggered by hashtags or commands.
  - Full support for multi-media albums (`grouped_id`) saved to server disk.
- **Welcome Greetings (`/welcome`, `/setwelcome`)**:
  - Customizable member greetings with dynamic template placeholders: `{first}`, `{last}`, `{fullname}`, `{username}`, `{mention}`, `{chatname}`, `{id}`.
- **Multi-Bot Group Safety**: All command handlers strictly bind to `BOT_USERNAME` (`@YourBot`), automatically ignoring commands directed at other bots (`/cmd@OtherBot`) in shared groups.
- **Moderation Actions**: `/ban`, `/unban`, `/mute`, `/unmute`, `/kick`, and user identity card `/info`.

### 8. Cloud Storage Mirroring (`/mirror`)
- **High-Speed Streaming Gofile Uploads**: 4MB async streaming multipart uploader with explicit `Content-Length` and least-loaded regional server selection, mirroring files up to 2GB directly into Gofile.io storage.
- **Multi-Source Ingestion**:
  - Reply to any Telegram file, document, video, or audio with `/mirror` (accelerated via parallel MTProto `fast_download`).
  - Pass direct HTTP/HTTPS download links (accelerated via persistent 16-connection `aria2c`).
  - Automatic link resolution for Google Drive, Mediafire, SourceForge, Pixeldrain (with optional `PIXELDRAIN_API_KEY` Basic Auth), and Mega.nz.
- **Real-Time Visual Telemetry**: ASCII progress bar displaying transferred size, upload/download rate (MB/s), elapsed time, and ETA.
- **Account Integration**: Set `GOFILE_TOKEN` (and optional `PIXELDRAIN_API_KEY`) in `.env` to mirror into your Gofile account folder and authenticate Pixeldrain downloads.

### 9. Automated Prayer Alerts & Adzan
- **Daily Prayer Times (`/praytime [city]`)**: Calculates exact prayer times (Subuh, Terbit, Dzuhur, Ashar, Maghrib, Isya) and shows a countdown to the next prayer.
- **Automated Adzan Scheduler**: Background loop broadcasts visual prayer cards along with adzan audio to registered group chats at exact prayer times.

### 10. Interactive Terminal REPL Console
Built with `prompt-toolkit` to give server administrators full control without opening a Telegram client:
- System performance telemetry header (CPU, RAM, OS, Python version, ping).
- Color-coded log stream for incoming messages and events.
- Switch active chat session with `/openg <chat_id>`.
- Read recent messages (`/read [count]`) and reply to specific IDs (`/r #[msg_id] <text>`).
- Upload server files directly to active chats (`/upload <filepath>`).
- Silent mode toggle (`/mute` and `/unmute`) to suppress message logs during console operations.
- Clean process control with `/restart` and `/exit`.

---

## Command Reference Matrix

### General & Administration
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/start` | Everyone | Display main menu and bot information | `/start` |
| `/help` | Everyone | Complete interactive command documentation | `/help` |
| `/ping` | Everyone | Check bot responsiveness and network latency | `/ping` |
| `/stats` | Everyone | System telemetry (CPU, RAM, disk, bot uptime) | `/stats` |
| `/info` | Everyone | Display Telegram user ID and profile details | `/info` or reply |
| `/changelog` | Everyone | View bot update history and changes | `/changelog` |
| `/addsu <id>` | Owner | Delegate Super User privileges | `/addsu 123456789` |
| `/rmsu <id>` | Owner | Remove Super User privileges | `/rmsu 123456789` |
| `/bl <id>` | Owner / SU | Add user to global bot blacklist | `/bl 123456789` |
| `/unbl <id>` | Owner / SU | Remove user from blacklist | `/unbl 123456789` |
| `/chatowner <text>` | Everyone | Send anonymous proxy message to bot owner | `/chatowner Hello admin` |
| `/stopchat` | Everyone | End active owner proxy conversation | `/stopchat` |

### Permissions Management
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/perm` | Owner / SU | View current group's feature permission status | `/perm` |
| `/perm on` | Owner / SU | Enable all bot features in current group | `/perm on` |
| `/perm off` | Owner / SU | Lock all bot features in current group | `/perm off` |
| `/perm <ft> <on/off>`| Owner / SU | Toggle a specific feature category | `/perm downloader off` |
| `/perm on exc ...` | Owner / SU | Enable all except specified features | `/perm on exc <mirror> <asupan> off` |
| `/perm off exc ...`| Owner / SU | Disable all except specified features | `/perm off exc <ai> <tools> on` |
| `/permlist` | Owner / SU | Display list of all configured groups | `/permlist` |

*Available permission feature categories:* `all`, `downloader`, `mirror`, `ai`, `music`, `racing`, `quote`, `asupan`, `tools`.

### Quotation & Stickers
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/qu` or `/q` | Everyone | Convert replied message to sticker chat bubble | *Reply to message* `/qu` |
| `/qu <count>` | Everyone | Quote up to 10 sequential messages into one sticker | *Reply to 1st message* `/qu 3` |
| `/qu <text>` | Everyone | Quote replied message with custom text replacement | *Reply* `/qu Edited quote` |
| `/qu <text>` (*no reply*) | Everyone | Generate a quote bubble from your own message | `/qu Antigravity was here` |
| `/snatch` or `/kang` | Everyone | Add replied sticker, photo, or document to your sticker pack | *Reply sticker* `/snatch` |

### Media Downloader & Cloud Mirror
| Action / Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| *Send Link* | Everyone | Automatically downloads media from 13+ platforms | Paste TikTok/IG/YT/X link |
| `/mirror <link>` | Everyone | Upload URL straight to Gofile.io cloud storage | `/mirror https://example.com/file.zip` |
| `/mirror` (*reply*) | Everyone | Upload replied Telegram file/media to Gofile.io | *Reply to video* `/mirror` |
| `/vidset` | Everyone | Configure preferred video download resolutions | `/vidset` |
| `/asupan` | Everyone | Fetch random curated short video clip | `/asupan` |

### Music Suite
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/msc <title>` | Everyone | Search music across YouTube, Spotify, SoundCloud | `/msc Bohemian Rhapsody` |
| `/msc <url>` | Everyone | Direct high-speed track download with ID3 tags | `/msc https://open.spotify.com/...` |
| `/msc` or `/shazam` (*reply*) | Everyone | Identify track name, artist, and lyrics from audio/video | *Reply audio* `/msc` |

### Motorsport Hub
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/racing` | Everyone | Central motorsport dashboard with quick buttons | `/racing` |
| `/f1` | Everyone | Formula 1 standings, race schedule, and telemetry | `/f1` or `/f1 standings` |
| `/f1 schedule` | Everyone | Upcoming Grand Prix calendar with session countdowns | `/f1 schedule` |
| `/f1 results` | Everyone | Latest Grand Prix classification and sprint results | `/f1 results` |
| `/motogp` | Everyone | MotoGP rider championship standings and results | `/motogp` |
| `/motogp results` | Everyone | Latest MotoGP race and sprint classification | `/motogp results` |

### AI Assistant & Vision
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/aigm <prompt>` | Everyone | Multi-turn conversation with Google Gemini AI | `/aigm How does async MTProto work?` |
| `/aigv [prompt]` (*reply*) | Everyone | Multimodal vision analysis on replied photo/sticker | *Reply image* `/aigv What is this?` |
| `/draw <prompt>` | Everyone | Generate visual images from textual descriptions | `/draw cyberpunk neon city in rain` |
| `/setstyle <style>`| Everyone | Switch conversational persona (casual, sarcastic, etc.) | `/setstyle technical and concise` |
| `/statusai` | Everyone | Inspect Gemini API keys, latency, and model quota | `/statusai` |

### Group Moderation & Verification
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/verify <on/off>` | Admin | Enable/disable AI-powered join verification gate | `/verify on` |
| `/filter <word> <reply>` | Admin | Set keyword auto-reply (text or replied media) | `/filter rules Read pinned message` |
| `/stop <word>` | Admin | Delete an existing keyword filter | `/stop rules` |
| `/filters` | Admin | List all active group filters | `/filters` |
| `/save <name> <text>` | Admin | Save group note with disk media/album support | *Reply album* `/save price` |
| `/get <name>` or `#name` | Everyone | Retrieve saved group note or album | `#price` or `/get price` |
| `/notes` | Everyone | List all available notes in the group | `/notes` |
| `/clear <name>` | Admin | Delete a group note and its stored media files | `/clear price` |
| `/welcome <on/off>` | Admin | Toggle welcome greeting for new members | `/welcome on` |
| `/setwelcome <text>`| Admin | Set custom welcome greeting (supports `{first}`, etc.) | `/setwelcome Welcome {first}!` |
| `/resetwelcome` | Admin | Reset welcome message to default template | `/resetwelcome` |
| `/ban [reply/id]` | Admin | Ban member from group | `/ban @spammer` |
| `/unban [id]` | Admin | Remove ban from user | `/unban 123456789` |
| `/mute [reply/id]` | Admin | Restrict user from sending messages | `/mute @troll` |
| `/unmute [reply/id]`| Admin | Unmute user in group | `/unmute @troll` |
| `/kick [reply/id]` | Admin | Remove user from group | `/kick @inactive` |

### Prayer Times
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/praytime [city]` | Everyone | Display prayer times schedule and next countdown | `/praytime Jakarta` |

---

## Terminal CLI & Interactive Console

The bot includes an interactive server console powered by `prompt_toolkit`. It can be run directly (foreground/tmux) or attached to a background **systemd service** without interrupting or stopping the bot.

### Safe Attach Mode via Unix Domain Socket (`./attach.sh`)
When running as a background daemon or systemd service (`botwikwik.service` / `telegram-bot.service`):
- **Clean Systemd Journal**: Systemd and `journalctl` receive only clean, structured text logs without raw ANSI cursor movements or prompt pollution (`>`).
- **Interactive Attach via Socket**: Run `./attach.sh` anytime from your server terminal to attach directly to the running bot session via Unix Domain Socket (`/tmp/tgbot_interactive.sock`).
- **Clean Console**: The attached console displays chat interactions, notifications, and commands without being flooded by raw scraper debug traces.
- **Non-Interrupting Input**: Powered by `prompt_toolkit.patch_stdout`, incoming notifications render cleanly above the prompt without scrambling or interrupting what you are currently typing.
- **Safe Detach**: Exit anytime using `/detach`, `Ctrl+C`, or closing your terminal window. The bot continues running in the background with zero interruption!

```text
  ▄██████▄    Radp Bot CLI v2.7.0
  ██    ██    Owner · 1234567890
  ███████▀    gemini-3.5-flash-lite · Telethon
  ██  ▀██▄    ~/bokep
  ██    ██
  ▀▀    ▀▀
────────────────────────────────────────────────────────────────────────────────
```

### Server Console Commands:
- `/list` - List all known group chats, channels, and private conversations with their Telegram IDs.
- `/openg <chat_id>` - Switch active chat session to target chat ID (e.g., `/openg -100123456789`).
- `<text>` - Type any message without command prefix to send it directly into the currently opened chat.
- `/read [count]` - Fetch and display the last `count` messages (default: 10) from the active chat.
- `/r #[msg_id] <text>` - Reply to a specific message ID in the active chat (e.g., `/r #4521 Hello there!`).
- `<filepath> [caption]` - Upload a photo, video, audio, or document directly from the server disk into the active chat.
- `/mute` / `/unmute` - Toggle real-time incoming chat message stream in the console.
- `/detach` - Safely detach and leave the console while the bot keeps running in the background.
- `/restart` - In-place graceful restart of the bot process.
- `/stop` or `/exit` - Stop the bot process (requires confirmation when in attached mode).

---

## Project Architecture

```text
├── main.py                     # Bot entrypoint, command router, events, uvloop & terminal CLI
├── attach.sh                   # Quick attach launcher to bot interactive console
├── attach.py                   # Interactive console client via Unix domain socket (IPC)
├── install.sh                  # Universal system installer script
├── requirements.txt            # Python dependencies
├── .env.example                # Environment configuration template
├── .env                        # Active credentials (chmod 600)
│
├── admins/                     # Group administration, security & AI memory
│   ├── moderation.py           # Word-boundary filters, notes (with album support), welcome, ban/mute/kick
│   ├── verify.py               # AI join verification gate challenge via DM
│   └── chat_memory.py          # Per-chat isolated SQLite WAL message archive & AI group-helper context
│
├── scrapers/                   # Universal media extractors
│   ├── ig.py                   # Instagram scraper (cookieless + cookie fallback)
│   ├── tiktok.py               # Native TikTok SSR video & carousel scraper (rate-limit-safe TikWM fallback)
│   ├── youtube.py              # Parallel 16-conn aria2c YouTube downloader (144p-4K), Shorts & cookieless Community posts
│   ├── twitter.py              # Twitter / X media downloader
│   ├── threads.py              # Cookieless Threads post, carousel & video extractor
│   ├── facebook.py             # Facebook public videos & Reels downloader
│   ├── pinterest.py            # Pinterest image, GIF, and video downloader
│   ├── spotify.py              # Spotify track resolver and audio downloader
│   ├── soundcloud.py           # SoundCloud scraper
│   ├── reddit.py               # Reddit video & muxed audio downloader
│   ├── bluesky.py              # Bluesky media scraper
│   ├── capcut.py               # CapCut template downloader
│   ├── pixiv.py                # Pixiv illustration scraper
│   ├── aria2_dl.py             # Persistent aria2c JSON-RPC daemon (16 concurrent downloads + aiohttp fallback)
│   └── logs/                   # Scraper runtime debug logs
│
├── stickers/                   # Sticker generation suite
│   ├── quote.py                # 2x supersampled Quotly-style sticker bubble renderer
│   ├── snatcher.py             # Telegram sticker pack scraper and kang tool
│   └── fonts/                  # Fallback multilingual fonts (wqy-microhei)
│
├── racing/                     # Motorsport telemetry hub
│   ├── racing_service.py       # F1 & MotoGP API client for standings & schedules
│   ├── renderer.py             # Visual telemetry card graphic generator (Pillow)
│   ├── assets/                 # Team badges, manufacturer logos, and driver headshots
│   └── fonts/                  # Official Formula1 and MotoGP display typography
│
├── mirror/                     # Cloud mirror & link resolvers
│   ├── gofile_upload.py        # 4MB streaming Gofile uploader with live progress bar & regional fallback
│   ├── gofile_api.py           # Gofile API integration client
│   ├── link_resolvers.py       # Direct download resolvers (GDrive, Mediafire, SourceForge, Pixeldrain)
│   └── mega_dl.py              # Mega.nz link extractor & downloader
│
├── uploader/                   # Telethon MTProto transfer acceleration
│   └── fast_telethon.py        # Pre-warmed TcpAbridged MTProto uploader (up to 28 MB/s, >10 album turbo) & parallel downloader
│
└── dbbot/                      # Persistent runtime storage
    ├── db_chat/                # Group permissions, filters, notes, verify settings & chat_memory.db
    ├── db_user/                # AI history, styles, blacklist, special users, chat sessions
    ├── db_prayers/             # Prayer schedules and adzan assets
    ├── cookies/                # Optional browser cookies for fallback scrapers
    ├── saved_media/            # Group notes & filter media assets
    ├── session/                # Telethon MTProto authentication session file
    └── logs/                   # Log file (bot.log)
```

---

## System Requirements & Distro Support

- **Python Version**: Python 3.12 or newer (`3.12`, `3.13`, `3.14+`).
- **External Binaries**: `ffmpeg`, `aria2c`, `tmux`, `git`, `curl`.

### Tested Linux Distributions:
| Distribution | Package Manager | Status | Notes |
| :--- | :--- | :--- | :--- |
| **Ubuntu 24.04+ (Noble)** | `apt` |  Fully Tested | Recommended distribution (ships with Python 3.12+) |
| **Debian 12+ / 13** | `apt` |  Fully Tested | Requires Python >= 3.12 (standard on Debian 13 / backports) |
| **Alpine Linux (latest)** | `apk` |  Fully Tested | Uses musl wheels; automatically sets up `audioop-lts` |
| **Fedora 40+ / Rawhide** | `dnf` |  Fully Tested | Uses official Fedora Python 3.12/3.13+ packages |
| **Arch Linux / Manjaro** | `pacman` |  Fully Tested | Rolling release with latest Python |
| **openSUSE Tumbleweed/Leap**| `zypper` | Not Tested | Try and tell |
| **Void Linux** | `xbps` | Not Tested | Try and tell |
| **Android Termux** | `pkg` | Not Tested | Try and tell |
| **macOS** | `brew` | Not Tested | Requires Homebrew |

---

## Installation & Quick Start

> **Note:** Automated installation (`install.sh`) can still be buggy on some environments — **Manual Setup** below is currently recommended.

### Automated Installer (`install.sh`)

Clone the repository and run the universal installer:

```bash
git clone https://github.com/Whizzky18/bokep.git
cd bokep
chmod +x install.sh
./install.sh
```

The installer automatically detects your operating system, installs required packages (`ffmpeg`, `aria2`, `tmux`, `procps`), sets up an isolated Python virtual environment, installs dependencies from `requirements.txt`, configures `.env`, and generates process runner scripts.

#### Unattended / Non-Interactive Mode (`-y`)
For automated server deployments, Docker containers, or scripts, pass `-y` to run non-interactively:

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
| `-y`, `--yes`, `--non-interactive` | Run installation without prompting; uses environment variables or existing `.env` values as defaults |
| `--no-venv` | Skip creating a Python virtual environment and install dependencies into system Python |
| `--start` | Automatically launch the bot in the background via tmux immediately after installation finishes |
| `-h`, `--help` | Display installer help message and options |

---

### Managing Bot Background Process

The installer creates management scripts in the bot root directory:

```bash
./start.sh                       # Starts the bot in a background tmux session ('bot')
./status.sh                      # Inspects process status, PID, CPU/RAM usage, and recent logs
./attach.sh / python3 attach.py  # Opens interactive terminal console (detach using Ctrl+B then D or /detach)
./restart.sh                     # Restarts the bot process
./stop.sh                        # Safely terminates the bot process and cleans up
```

---

### Production Setup via Systemd

For 24/7 background production on Linux servers, choose **Option 2 (systemd)** during `./install.sh` or create `/etc/systemd/system/telegram-bot.service`:

```ini
[Unit]
Description=Telegram Multifunction Bot
After=network.target network-online.target
Wants=network-online.target

[Service]
Type=simple
User=youruser
WorkingDirectory=/path/to/bokep
ExecStart=/bin/bash -c "tail -f /dev/null | /path/to/bokep/venv/bin/python3 /path/to/bokep/main.py"
Restart=always
RestartSec=5
KillMode=mixed
TimeoutStopSec=10
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
```

Manage the systemd service:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-bot
sudo systemctl status telegram-bot
sudo journalctl -u telegram-bot -f
```

---

### Manual Setup

If you prefer setting up the bot manually:

1. **Install System Dependencies**:
   ```bash
   # Ubuntu/Debian
   sudo apt-get update && sudo apt-get install -y python3 python3-pip python3-venv ffmpeg aria2 git tmux procps fonts-wqy-microhei fonts-roboto-unhinted fonts-noto-color-emoji
   ```

2. **Create Virtual Environment**:
   ```bash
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

Create `.env` in the bot's root directory:

```env
# ==========================================
# Telegram API Credentials
# Dapatkan dari https://my.telegram.org/apps
# ==========================================
API_ID=12345678
API_HASH=your_api_hash_here

# ==========================================
# Telegram Bot Configuration
# Dapatkan dari @BotFather di Telegram
# ==========================================
BOT_TOKEN=123456789:ABCDEF...
BOT_USERNAME=YourBot_Username
BOT_ID=123456789

# ==========================================
# Owner Configuration
# ID numerik akun Telegram pemilik bot (utama & opsional owner kedua)
# ==========================================
OWNER_ID=1234567890
SECOND_OWNER_ID=

# ==========================================
# AI Service Keys (Google Gemini & Optional HuggingFace)
# Dapatkan dari https://aistudio.google.com/app/apikey
# Pisahkan dengan koma untuk multi-key pool rotation
# ==========================================
GEMINI_KEYS=AIzaSyA...,AIzaSyB...
MODEL_NAME=gemini-3.5-flash-lite
HF_TOKEN=

# ==========================================
# Cloud Mirror (Gofile.io & Pixeldrain) - Opsional
# Token akun Gofile & API key Pixeldrain (opsional)
# ==========================================
GOFILE_TOKEN=
PIXELDRAIN_API_KEY=

# ==========================================
# Direktori Basis Bot (Opsional)
# ==========================================
BASE_PATH=
```

---

## Notes

- **Speed Disclaimer**: Peak transfer speeds (up to 28 MB/s MTProto uploads & up to 500+ MB/s `aria2c` downloads) require hosting on a high-bandwidth **VPS** with low latency to your Telegram Data Center (e.g., AWS/GCP/DO Singapore for DC 5). Actual speeds on home networks, mobile/Termux, or lower-tier servers will depend on your connection bandwidth and distance to Telegram's DC.
- Having a permission issue? Use `sudo python3 main.py` to run the bot script (or check `dbbot/` ownership).
- Some features are still WIP.

---

## License

This project is licensed under the [MIT License](LICENSE).
Feel free to contribute, open issues, or submit pull requests on GitHub.
