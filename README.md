# Dwi-Bot-Tele-

[![Python](https://img.shields.io/badge/Python-3.12%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Telethon](https://img.shields.io/badge/Telethon-MTProto-blueviolet?logo=telegram&logoColor=white)](https://github.com/LonamiWebs/Telethon)
[![AI](https://img.shields.io/badge/AI-Google%20Gemini-4285F4?logo=google&logoColor=white)](https://aistudio.google.com/)
[![OS](https://img.shields.io/badge/OS-Linux%20%7C%20macOS%20%7C%20Termux-success?logo=linux&logoColor=white)](https://github.com/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A modular, asynchronous multifunction Telegram bot built on **Telethon (MTProto API)**. Designed for speed, reliability, and modern group administration, it combines cookieless media extraction across 13 platforms with a persistent `aria2c` JSON-RPC daemon and V8-cached Deno YouTube engine, 2x supersampled QuotLy-style quotation stickers (`/qu`), a sharpness-first Telegram → WhatsApp sticker pack converter (`/stwa`) with an optional native WhatsApp bridge, a 9-category group permission firewall (`/perm`), a multi-platform music suite (`/msc`) with Spotify playlist/album ZIP packs and Shazam identification, live Formula 1 & MotoGP telemetry cards, a visual Bento server telemetry dashboard (`/stats`), Google Gemini 3.x chat/vision/TTS voice notes & FLUX.1 image generation, AI-powered DM join verification, Gofile cloud mirroring, Aladhan prayer alerts, anime/meme pagination feeds (`/asupan`), and a detachable interactive server REPL console.

---

## Table of Contents

- [Core Highlights](#core-highlights)
- [Key Features](#key-features)
  - [1. Quotation Bubble Generator (`/qu`)](#1-quotation-bubble-generator-qu)
  - [2. Telegram → WhatsApp Sticker Pack Converter (`/stwa`) & Snatcher (`/snatch`)](#2-telegram--whatsapp-sticker-pack-converter-stwa--snatcher-snatch)
  - [3. Group Permission Firewall (`/perm`)](#3-group-permission-firewall-perm)
  - [4. Universal Media Downloader](#4-universal-media-downloader)
  - [5. Music & Audio Suite (`/msc`)](#5-music--audio-suite-msc)
  - [6. Motorsport Hub (F1 & MotoGP)](#6-motorsport-hub-f1--motogp)
  - [7. Artificial Intelligence, Voice & Image Generation](#7-artificial-intelligence-voice--image-generation)
  - [8. Group Moderation & AI Join Verification Gate](#8-group-moderation--ai-join-verification-gate)
  - [9. Cloud Storage Mirroring (`/mirror`)](#9-cloud-storage-mirroring-mirror)
  - [10. Bento Telemetry, Prayer Alerts & Media Feeds](#10-bento-telemetry-prayer-alerts--media-feeds)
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

- **High-Throughput MTProto Engine (`uvloop` + `cryptg`)**: Runs on Telethon's async MTProto protocol with 8 pre-warmed persistent `ConnectionTcpAbridged` upload connections (`uploader/fast_telethon.py`) featuring adaptive FIFO-reservation pacing (up to 28 MB/s), parallel `UploadMediaRequest` resolution (`InvokeWithoutUpdatesRequest`), priority-ordered >10 media album chunking, and parallel MTProto `fast_download`.
- **Clean Modular Architecture**: Organized into 15 focused packages (`core/`, `general/`, `ai/`, `admins/`, `downloader/`, `scrapers/`, `music/`, `stickers/`, `mirror/`, `racing/`, `stats/`, `prayer/`, `asupan/`, `terminal/`, `uploader/`) with strict bot-username-bound command matching (`cmd_pat`) for multi-bot group safety.
- **V8-Cached Deno YouTube Engine & Persistent Aria2 Daemon**: `scrapers/yt_engine.py` registers a persistent Deno JS Challenge Provider (`FastDenoJCP`) caching preprocessed YouTube player ASTs inside V8 (~60x faster challenge solving, ~40ms vs ~2.5s), paired with thread-local persistent `YoutubeDL` instances, fast direct Innertube search (~0.4–0.6s), and a persistent `aria2c` JSON-RPC daemon (up to 32 concurrent downloads, 16 connections/split per server, 256 MB disk cache, with `aiohttp` fallback).
- **Sharpness-First Telegram → WhatsApp Sticker Engine (`/stwa`)**: Converts full static `.webp`, video `.webm` (VP9 + Alpha), and vector `.tgs` (`librlottie`) Telegram sticker packs using 1:1 bit-exact static passthrough, Google `cwebp -sharp_yuv`, static-in-WebM auto-detection, BGRA binary search + Google `img2webp -min_size -sharp_yuv` animated mastering, `.wastickers`/ZIP export, and an optional owner-only localhost Native `stickerPackMessage` bridge to [WA-Ubot](https://github.com/DwiPrdn/WA-Ubot).
- **Context-Aware Gemini 3.x AI, Vision, Voice Notes & FLUX.1**: Rich Telegram HTML formatting backed by per-chat isolated SQLite WAL memory (`admins/chat_memory.py`), multimodal photo/sticker/video analysis (up to 2 GB via Gemini Files API) + natural reply continuation on `/aigm`, spoken Opus voice notes via Gemini 3.8 Flash TTS on `/aigv`, and `1024×1024` FLUX.1 image generation on `/draw`.
- **Detachable Server REPL Console**: Monitor live chat streams, switch active conversations, read/reply to specific message IDs, upload local files, and restart/stop the bot over a Unix domain socket (`./attach.sh`) without interrupting systemd execution.

---

## Key Features

### 1. Quotation Bubble Generator (`/qu`)
Converts Telegram chat messages into QuotLy-style `.webp` stickers (`#2f273a → #231d2c` dark plum-indigo gradient, rounded pill corners, and curved bubble tail):
- **Single & Multi-Message Quoting**: Quote a single replied message (`/qu`) or combine 2 to 10 sequential messages (`/qu 2` .. `/qu 10`) with native sender grouping.
- **Custom Text & Standalone Quotes**: Replace the replied message's text (`/qu <custom text>`) or render a quote bubble directly from your own prompt without replying.
- **Group Role Badges & Member Tags**: Detects Telegram group roles and custom titles (`rank`) — renders **purple pill badges** for Owners, **green pill badges** for Admins, and **muted text tags** for regular members.
- **Full Color Emoji & Multilingual Typography**: Uses **Roboto** with bundled **WenQuanYi Micro Hei** CJK fallback and **Noto Color Emoji** bitmap rendering.
- **2x Ultra-HD Supersampling**: Renders at 2x resolution and downscales cleanly to Telegram's 512px WebP sticker canvas via Lanczos resampling.

### 2. Telegram → WhatsApp Sticker Pack Converter (`/stwa`) & Snatcher (`/snatch`)
- **Full Telegram Pack Converter (`/stwa`, `/tele2wa`, `/t2wa`)**: Reply to any Telegram sticker, send a `t.me/addstickers/<name>` link, or pass a pack short name (with an optional custom pack author) to convert entire packs into WhatsApp-ready bundles:
  - **All 3 Telegram Formats**: Static `.webp`, video `.webm` (VP9 + Alpha), and animated vector `.tgs` (rendered via native C++ `librlottie`).
  - **1:1 Bit-Exact Static Passthrough**: Static `512×512` Telegram `.webp` stickers already `≤ 99.5 KB` pass through untouched (zero re-encoding); larger or non-512px static assets use Google `cwebp -sharp_yuv -m 6` binary search.
  - **Static-in-WebM Auto-Detection**: Short `≤ 0.7s` single-frame/static `.webm` stickers (e.g. from `/snatch`) automatically export as sharp static WebP instead of lossy animated WebP.
  - **Animated BGRA + `img2webp` Master Pass**: Fast 4-step `ffmpeg` BGRA binary search across full `512×512` frame-rate tiers (`20 → 15 → 12 → 10 → 8 → 6` fps) followed by a final Google `img2webp -min_size -sharp_yuv -lossy` pass within WhatsApp's `≤ 500 KB` animated (`≤ 100 KB` static) budget.
  - **High-Res Covers & Auto-Splitting**: Generates `256×256` WebP covers and `96×96` tray icons, separates static vs. animated packs automatically, and chunks large packs into 30-sticker groups.
  - **Interactive Delivery & Optional Native WA Bridge**: Export as `.wastickers` (for Sticker Maker / Sticker.ly) or raw WebP `.zip`, or reply to the preview message with custom ranges (e.g. `1-30`, `1, 4, 8-12`). When `WA_BRIDGE_SECRET` is configured alongside a local [WA-Ubot](https://github.com/DwiPrdn/WA-Ubot) instance, bot owners also get one-tap **Send Native Pack to WhatsApp** buttons (and `1-15 wa` reply syntax) delivering a native WhatsApp `stickerPackMessage` directly into WhatsApp.
- **Sticker Pack Snatcher (`/snatch`)**: Reply to any sticker, photo, video, or GIF — or supply a supported social media URL (plus an optional custom emoji) — to add items straight into your personal Telegram sticker pack, complete with interactive multi-item carousel picker buttons.

### 3. Group Permission Firewall (`/perm`)
Granular permission system for bot owners and super users (`core/permissions.py`):
- **Default-Locked New Groups**: When added to a new group, all features start locked (`enabled: False`) and the bot alerts the Owner via DM with a quick-approve command (`/perm <group_id> all on`).
- **9 Distinct Feature Categories**:
  - `downloader`: Universal URL downloader, `/snatch`, and `/stwa` (`/tele2wa`, `/t2wa`)
  - `mirror`: `/mirror` Gofile cloud uploader and link resolvers
  - `ai`: `/aigm`, `/aigv`, `/draw`, `/setstyle`, `/statusai`
  - `music`: `/msc` music search, downloader, Spotify playlists, and Shazam
  - `racing`: `/racing`, `/f1`, `/motogp` motorsport telemetry cards
  - `quote`: `/qu` quotation sticker generator
  - `asupan`: `/asupan`, `/asupopt` anime/meme pagination feeds
  - `tools`: `/ping`, `/praytime`, `/vidset`, `/info`, `/stats`
  - `moderation`: `/filter`, `/filters`, `/stop`, `/stopall`, `/save`, `/get`, `/notes`, `/clear`, `/notereply`, `/welcome`, `/setwelcome`, `/resetwelcome`, `/verify`, `/ban`
- **Flexible Syntax & Remote DM Control**:
  - Enable/disable all: `/perm on` / `/perm off`
  - Exclusions & inclusions: `/perm on exc <downloader> <mirror> off`, `/perm off exc <ai> <tools> on`
  - Multi-feature chaining: `/perm <downloader> off <asupan> on`
  - Remote management from DM: `/perm <group_id> ...` and global overview via `/permlist` (or `/perm list`).

### 4. Universal Media Downloader
Send any supported URL into the chat (or invoke `/dl <url>`) to automatically resolve, download, and upload the highest available quality across **13 supported platforms**:
- **Instagram**: Cookieless Reels, single posts, and mixed photo/video carousels, with optional cookie fallback (`dbbot/cookies/ig.txt`).
- **TikTok**: Native direct SSR scraper (zero `yt-dlp`) supporting watermark-free HD H.264 MP4 videos and parallel full-resolution photo slideshows, with rate-limit-safe TikWM fallback for geo-restricted links.
- **YouTube, Shorts & Community**: Driven by `scrapers/yt_engine.py` (`FastDenoJCP` + thread-local `YoutubeDL`) and 16-connection `aria2c` downloads with zero-reencode `ffmpeg` remux, live progress bar, configurable `/vidset` (`360p` → `2160p 4K` / `Best`), inline resolution override (`4k https://youtu.be/...`), cookieless Community Post multi-image scraping, and audio extraction.
- **Twitter / X**: Best-resolution MP4 downloads and complete multi-image albums.
- **Threads & Facebook**: Cookieless extraction for public videos, Reels, and high-resolution photo posts.
- **Pinterest, Reddit, Bluesky, CapCut, Pixiv, Spotify & SoundCloud**: Full support for Pinterest videos/GIFs/images, muxed Reddit video+audio, Bluesky posts, CapCut templates, Pixiv illustrations, and Spotify/SoundCloud tracks.
- **Smart Group Coexistence**: Automatically ignores commands directed at other bots (`/play`, `/yt`, `/song`, `@OtherBot`) and long conversational group messages (> 15 words) unless explicitly called with `/dl` (or download keywords/mention).

### 5. Music & Audio Suite (`/msc`)
- **Interactive Multi-Platform Search**: Search by song title or lyrics (`/msc <query>`) and switch between YouTube, Spotify, and SoundCloud results via inline buttons.
- **High-Speed Single-Track Downloads**: Paste YouTube, Spotify, or SoundCloud links (`/msc <url>`) for 16-connection `aria2c` downloads — FLAC lossless audio for YouTube and 320kbps MP3 for Spotify & SoundCloud.
- **Spotify Playlists & Albums (Up to 1,000 Tracks)**: Paste any Spotify playlist or album link to open an interactive paginated track picker — grab individual playable 320k MP3s or bundle the full playlist/album into auto-split `≤ 1.85 GB` ZIP archives (configure optional `SPOTIFY_CLIENT_ID` & `SPOTIFY_CLIENT_SECRET` to unlock playlists/albums > 100 tracks).
- **Shazam Song Recognition**: Reply to any voice note, audio file, or video clip with `/msc` to identify the song title and artist automatically.
- **Full ID3 & Telegram Cover Art**: Embeds high-resolution artwork, artist/title metadata, exact `ffprobe` durations, and `< 200 KB` JPEG player thumbnails.

### 6. Motorsport Hub (F1 & MotoGP)
- **Central Racing Hub (`/racing`)**: Opens a visual motorsport telemetry card with inline buttons to switch seamlessly between Formula 1 and MotoGP views.
- **Formula 1 (`/f1`)**: Driver Championship standings (`drivers`), Constructor Championship standings (`constructors`/`team`), Latest Race classification (`race`/`results`/`last`), Qualifying (`quali`), Sprint (`sprint`), and Free Practice (`practice`/`fp`) rendered with official F1 display typography (`Formula1-Bold`, `Formula1-Wide`), vector flags, team color accents, and driver cutouts.
- **MotoGP (`/motogp`)**: Rider Championship standings (`riders`), Latest Race (`race`/`results`/`last`), Sprint (`sprint`), Qualifying (`quali`), and Free Practice (`practice`/`fp`) rendered with manufacturer branding (Ducati, Yamaha, Honda, Aprilia, KTM, VR46, Trackhouse) and rider cutouts.

### 7. Artificial Intelligence, Voice & Image Generation
- **Google Gemini 3.x Engine (`ai/gemini.py`)**: Uses `gemini-3.5-flash-lite` (configurable via `MODEL_NAME`) with automatic 3.x fallback chain (`gemini-3.1-flash-lite` → `gemini-3.5-flash` → `gemini-3-flash-preview`), multi-key API pool rotation (`GEMINI_KEYS`), stale keep-alive retry, and resilient backoff.
- **Multimodal Vision, Group Memory & Natural Replies (`/aigm`)**:
  - Analyzes attached or replied photos, stickers, documents, and videos (up to 2 GB via Gemini Files API).
  - Backed by a per-chat isolated SQLite WAL message archive (`admins/chat_memory.py`) so `/aigm` can summarize recent group discussions, locate past messages by keyword or sender, and generate clickable supergroup jump links.
  - **Seamless Reply Continuation**: Replying directly to the bot's AI answer continues your conversation (locked to the original requester) without retyping `/aigm`.
- **Rich Telegram HTML Output (`core/formatting.py`)**: Automatically formats Gemini responses into clean Telegram HTML with headings, bold/italic/underline/strikethrough/spoilers, fenced code blocks, aligned monospace tables, short & expandable blockquotes, clickable links, and preserved lists.
- **AI Voice Notes (`/aigv`)**: Synthesizes spoken responses via **Gemini 3.8 Flash TTS** (`gemini-3.8-flash-tts` → `gemini-3.8-flash-lite-tts` → `gemini-3.1-flash-tts-preview`) encoded to native Telegram Opus `.ogg` voice notes with persona-matched voices and `edge-tts` fallback.
- **AI Image Generation (`/draw <prompt>`)**: Generates watermark-free `1024×1024` images via **FLUX.1-schnell / FLUX.1-merged** Gradio Spaces (with optional `HF_TOKEN` and Pollinations fallback), enhanced automatically via Gemini → optional Groq (`GROQ_KEY`) → Google Translate for non-English prompts.
- **Custom Persona (`/setstyle`, `/statusai`)**: Customize your personal AI tone/persona (resets your chat history cleanly) and inspect your currently active persona.

### 8. Group Moderation & AI Join Verification Gate
- **AI Join Verification Gate (`/verify on|off`)**: Automatically restricts newly joined members, issues a private DM deep-link, generates dynamic human/logic verification questions via Gemini AI (Indonesian or English), evaluates natural answers, unmutes verified humans, and auto-kicks spambots after failed attempts or timeout.
- **Precision Keyword Auto-Responders (`/filter`, `/stop`, `/stopall`, `/filters`)**: Whole-word Unicode boundary matching (`(?<!\w)...(?!\w)`) prevents false substring triggers (e.g., `ampun` will not trigger on `kampung`), with optional `exact:`, `prefix:`, and `contains:` prefixes; preserves text, stickers, photos, voice/video notes, documents, and media albums.
- **Group Notes (`/save`, `/get`, `#notename`, `/notes`, `/clear`, `/notereply`)**: Stores text snippets, files, and multi-media albums (`grouped_id`) on disk, with configurable `/notereply on|off` behavior to reply directly to quoted users.
- **Welcome Greetings (`/welcome`, `/setwelcome`, `/resetwelcome`)**: Customizable member greetings with dynamic placeholders (`{first}`, `{last}`, `{fullname}`, `{username}`, `{mention}`, `{chatname}`, `{id}`).
- **Group Ban & User Info (`/ban`, `/info`)**: Reply-based member ban (with admin protection) and profile inspection card.

### 9. Cloud Storage Mirroring (`/mirror`)
- **High-Speed Streaming Gofile Uploads**: 4 MB async streaming multipart uploader (`mirror/gofile_upload.py`) with explicit `Content-Length` and least-loaded regional server selection, mirroring files up to 2 GB directly into Gofile.io.
- **Multi-Source Ingestion**:
  - Reply `/mirror` to any Telegram file, document, video, or audio (accelerated via parallel MTProto `fast_download`).
  - Pass direct HTTP/HTTPS URLs (accelerated via persistent `aria2c`).
  - Automatic resolvers for **Google Drive**, **Mediafire**, **SourceForge**, **Pixeldrain** (supports optional `PIXELDRAIN_API_KEY` Basic Auth), and **Mega.nz** (chunked streaming with on-the-fly AES-128-CTR decryption).
- **Live Progress Telemetry**: Real-time ASCII progress bar displaying transfer rate, percentage, and ETA.

### 10. Bento Telemetry, Prayer Alerts & Media Feeds
- **Visual Bento Server Dashboard (`/stats`)**: Renders a dark obsidian/zinc editorial telemetry image (`stats/dashboard.py`) with 4x supersampled radial ring gauges for live CPU, RAM, swap, disk usage, network I/O, bot uptime, and Telegram stats.
- **Prayer Schedules & Auto-Adzan Alerts (`/praytime [city]`)**: Queries the **Aladhan API** (`api.aladhan.com`) for the 5 daily prayers (`Subuh/Fajr`, `Dzuhur/Dhuhr`, `Ashar/Asr`, `Maghrib`, `Isya/Isha`), coordinates, timezone, and calculation method. Admins (and DM users) get an interactive setup panel with popular city shortcuts, reply-to-set any city worldwide, and `ID`/`EN` notification language toggle; a background scheduler (`prayer_reminder_loop`) automatically posts scheduled photo + text alerts and cleans up previous alerts.
- **Paginated Anime & Meme Feeds (`/asupan`, `/asupopt`)**: Fetches HD anime/waifu art & GIFs across 33 categories via **`nekos.best`** (`waifu`, `neko`, `kitsune`, `husbando`, `hug`, `dance`, etc.) and clean Reddit memes or custom subreddits (`r/<subreddit>`) via **`meme-api.com`**, with background pre-fetching, interactive Next/Stop pagination buttons, and `/asupopt` to set your default feed (`Waifu` or `Meme`).

### 11. Interactive Terminal REPL Console
Built with `prompt_toolkit` (`terminal/cli.py`) and paired with a standalone Unix Domain Socket IPC client (`attach.py` / `./attach.sh`) so server administrators can inspect chats, read/reply to messages, upload local files, and control the bot directly over SSH without disturbing background systemd logs.

---

## Command Reference Matrix

> **Prefixes:** Standard commands accept `/` and `!` (e.g., `/help` or `!help`). Quotation & sticker pack commands (`/qu`, `/stwa`, `/tele2wa`, `/t2wa`) also accept `.`. All commands bind strictly to `BOT_USERNAME` (`@YourBot`) so `/cmd@OtherBot` is safely ignored in multi-bot groups.

### General & Administration
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/start` | Everyone | Display main menu and bot overview | `/start` |
| `/help` | Everyone | Interactive categorized command guide | `/help` |
| `/ping` | Everyone | Measure bot responsiveness and latency | `/ping` |
| `/stats` | Everyone | Render visual Bento server & bot telemetry card | `/stats` |
| `/info [user\|id]` | Everyone | Show Telegram user ID, username, and profile link | `/info` or reply |
| `/changelog` | Everyone | Display `CHANGELOG.md` history (`/changelogs`, `/whatsnew`) | `/changelog` |
| `/chatowner` | Everyone (DM) | Request live 1-on-1 relay chat with Owner (`/askowner`, `/tanyaowner`, `/contactowner`) | `/chatowner` |
| `/stopchat` | Everyone (DM) | End active owner relay conversation (`/endchat`) | `/stopchat` |
| `/addsu <id\|reply>` | Owner | Grant Super User privileges | `/addsu 123456789` |
| `/rmsu <id\|reply>` | Owner | Revoke Super User privileges | `/rmsu 123456789` |
| `/bl <id\|reply>` | Owner / SU | Add user to global bot blacklist | `/bl 123456789` |
| `/unbl <id\|reply>` | Owner / SU | Remove user from global blacklist | `/unbl 123456789` |
| `/ann <msg>` | Owner / SU | Broadcast text or attached photo/video/doc to all saved chats | `/ann Scheduled maintenance` |
| `/list` | Owner | List tracked groups and users' custom AI styles | `/list` |
| `/update` / `/restart` | Owner | In-place process restart (`os.execv`) + auto changelog diff | `/restart` |

### Group Permissions Firewall
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/perm` | Owner / SU | View current group's 9-module permission status | `/perm` |
| `/perm on` / `off` | Owner / SU | Enable or lock all bot features in current group | `/perm on` |
| `/perm <ft> <on/off>` | Owner / SU | Toggle one or more feature categories | `/perm downloader off asupan on` |
| `/perm on exc ...` | Owner / SU | Enable all except specified features | `/perm on exc <mirror> <asupan> off` |
| `/perm off exc ...` | Owner / SU | Disable all except specified features | `/perm off exc <ai> <tools> on` |
| `/perm <chat_id> ...` | Owner / SU | Remotely configure a group's permissions from DM | `/perm -100123456789 all on` |
| `/permlist` | Owner / SU | List permission status of all configured groups (or `/perm list`) | `/permlist` |

*Feature categories:* `all`, `downloader`, `mirror`, `ai`, `music`, `racing`, `quote`, `asupan`, `tools`, `moderation` (`mod`).

### Quotation & Stickers
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/qu` | Everyone | Convert replied message into a 2x supersampled quote sticker | *Reply to message* `/qu` |
| `/qu <2-10>` | Everyone | Combine 2–10 sequential messages into one quote sticker | *Reply to 1st message* `/qu 3` |
| `/qu <text>` | Everyone | Quote replied message with custom text (or self-quote without reply) | `/qu Hello from Telethon` |
| `/snatch [emoji\|url]` | Everyone | Add replied media/sticker or social URL to your Telegram pack | *Reply to media* `/snatch 🔥` |
| `/stwa [link\|name] [author]` | Everyone | Convert Telegram sticker pack → WhatsApp `.wastickers` / ZIP / Native WA (`/tele2wa`, `/t2wa`) | *Reply sticker* `/stwa MyPack` |

### Media Downloader, Cloud Mirror & Feeds
| Action / Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| *Send URL* / `/dl <url>` | Everyone | Download media from 13 platforms (`/download`, `/unduh`, `/tarik`, `/sedot`, `/dwn`) | Paste URL or `/dl <url>` |
| `/vidset` | Everyone | Set preferred YouTube video resolution (`360p` – `2160p 4K` / `Best`) | `/vidset` |
| `/mirror <url>` | Everyone | Mirror direct URL, GDrive, Mediafire, SourceForge, Pixeldrain, or Mega.nz to Gofile | `/mirror https://example.com/file.zip` |
| `/mirror` (*reply*) | Everyone | Mirror replied Telegram media/document (up to 2 GB) to Gofile.io | *Reply to video* `/mirror` |
| `/asupan [tag\|r/sub]` | Everyone | Paginated anime/waifu (`nekos.best`) or Reddit meme (`meme-api.com`) feed | `/asupan waifu` or `/asupan r/memes` |
| `/asupopt` | Everyone | Set default `/asupan` category (`Waifu` or `Meme`) | `/asupopt` |

### Music Suite
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/msc <query>` | Everyone | Interactive search across YouTube, Spotify, and SoundCloud | `/msc Bohemian Rhapsody` |
| `/msc <url>` | Everyone | Download YouTube (FLAC), SoundCloud, or Spotify tracks/playlists/albums (ZIP) | `/msc https://open.spotify.com/...` |
| `/msc` (*reply*) | Everyone | Shazam song identification on replied voice note, audio, or video | *Reply to audio* `/msc` |

### Motorsport Hub
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/racing [f1\|motogp] [sub]` | Everyone | Motorsport telemetry dashboard with interactive session switcher | `/racing` or `/racing motogp race` |
| `/f1 [sub]` | Everyone | Formula 1 `drivers`, `constructors`/`team`, `race`/`results`, `quali`, `sprint`, `practice`/`fp` | `/f1 constructors`, `/f1 quali` |
| `/motogp [sub]` | Everyone | MotoGP `riders`, `race`/`results`, `sprint`, `quali`, `practice`/`fp` | `/motogp`, `/motogp sprint` |

### AI Assistant, Voice & Image Generation
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/aigm [prompt]` | Everyone | Gemini 3.x chat, vision (replied photo/sticker/video up to 2 GB) & group memory | `/aigm Summarize the last 20 messages` |
| *Reply to bot's AI msg* | Requester | Continue the active `/aigm` conversation naturally without retyping `/aigm` | *Reply to AI message* `Explain further` |
| `/aigv <prompt>` | Everyone | Generate spoken AI voice note (Gemini 3.8 Flash TTS → Opus `.ogg`) | `/aigv Explain MTProto briefly` |
| `/draw <prompt>` | Everyone | Generate watermark-free `1024×1024` images via FLUX.1 | `/draw cyberpunk neon city in rain` |
| `/setstyle <style>` | Everyone | Set custom AI conversational persona & reset your chat history | `/setstyle concise and technical` |
| `/statusai` | Everyone | Show your currently active AI persona/style | `/statusai` |

### Group Moderation & Verification
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/verify <on/off>` | Admin | Enable/disable AI-powered DM join verification gate | `/verify on` |
| `/filter <word> <reply>` | Admin | Add whole-word keyword auto-reply (text, media, or album; supports `exact:`, `prefix:`, `contains:`) | `/filter rules Read pinned message` |
| `/stop <word>` | Admin | Delete a specific keyword filter | `/stop rules` |
| `/stopall` | Admin | Delete all keyword filters in the current group | `/stopall` |
| `/filters` | Admin | List all active keyword filters in the group | `/filters` |
| `/save <name> [text]` | Admin | Save a group note with optional disk-backed media or album | *Reply album* `/save price` |
| `/get <name>` or `#name` | Everyone | Retrieve a saved group note or album | `#price` or `/get price` |
| `/notes` | Everyone | List all saved notes in the group | `/notes` |
| `/clear <name>` | Admin | Delete a saved group note and its stored media files | `/clear price` |
| `/notereply [on/off]` | Admin | Toggle replying `#note` to the quoted message (`/notesreply`, `/notes reply`) | `/notereply on` |
| `/welcome <on/off/noformat>` | Admin | Toggle welcome greetings for new members | `/welcome on` |
| `/setwelcome <text>` | Admin | Set custom welcome template (`{first}`, `{fullname}`, `{mention}`, `{chatname}`, `{id}`) | `/setwelcome Welcome {mention}!` |
| `/resetwelcome` | Admin | Reset welcome message to default template | `/resetwelcome` |
| `/ban` (*reply*) | Admin | Ban the replied non-admin member from the group | *Reply to user* `/ban` |

### Prayer Times
| Command | Permission | Description | Example |
| :--- | :--- | :--- | :--- |
| `/praytime [city]` | Everyone / Admin | Show 5 daily prayer times (Aladhan API); without args opens Admin/DM city & language setup | `/praytime Jakarta` |

---

## Terminal CLI & Interactive Console

The bot includes an interactive server console (`terminal/cli.py`) powered by `prompt_toolkit`. Run it directly in a foreground shell/tmux session, or attach live to a background **systemd service** without interrupting the bot.

### Safe Attach Mode via Unix Domain Socket (`./attach.sh`)
- **Clean Systemd Journal**: `journalctl` receives only structured logs without raw ANSI cursor pollution.
- **Live Socket Attach**: Run `./attach.sh` (or `python3 attach.py`) anytime over SSH to attach via Unix Domain Socket (`/tmp/tgbot_interactive.sock`, configurable via `BOT_IPC_SOCKET`).
- **Non-Interrupting Input**: `prompt_toolkit.patch_stdout` renders live incoming chat events cleanly above your active input line.
- **Safe Detach**: Leave anytime using `/detach`, `/d`, or `Ctrl+C` while the bot continues running uninterrupted in the background.

```text
  ▄██████▄    Radp Bot CLI v2.7.0
  ██    ██    Owner (Owner · 1234567890)
  ███████▀    gemini-3.5-flash-lite (Telethon)
  ██  ▀██▄    Dwi-Bot-Tele-
  ██    ██
  ▀▀    ▀▀
────────────────────────────────────────────────────────────────────────────────
```

### Server Console Commands
- `/list` — List all tracked groups, channels, and private chats with their index and Telegram ID.
- `/openg <no/name/id>` — Open an active chat session by list number, chat name, or Telegram ID.
- `/close` — Exit the currently opened chat session.
- `<text>` — Send a plain message directly into the currently opened chat.
- `/read [count]` (alias `/baca`) — Display the last `count` messages (default: 10) in the active chat.
- `/r [#[msg_id]] <text|filepath>` (alias `/reply`) — Reply with text or a file to a specific message ID (defaults to the last message if ID is omitted).
- `<filepath> [caption]` (or `/send`, `/file`, `/media <filepath> [caption]`) — Upload a local photo, video, audio, or document directly into the active chat.
- `/mute` / `/unmute` / `/notif [on|off]` — Toggle live incoming chat notifications in the console.
- `/help` or `?` — Display built-in console command shortcuts.
- `/detach` (alias `/d`) — Safely detach when connected via `./attach.sh` (bot stays running).
- `/restart` (alias `/reboot`) — Gracefully restart the bot process in place.
- `/stop` / `/exit` / `/quit` — Terminate the bot process (asks for confirmation when attached via IPC).

---

## Project Architecture

```text
├── main.py                      # Entrypoint: runtime bootstrap, handler wiring & background tasks
├── attach.py                    # Unix domain socket IPC interactive console client
├── attach.sh                    # Quick launcher for attach.py (supports --tmux fallback)
├── install.sh                   # Multi-distro installer (tmux, systemd & OpenRC support)
├── requirements.txt             # Python dependencies
├── .env.example                 # Environment variable template
├── .gitignore                   # Git ignore rules
├── LICENSE                      # MIT License
├── README.md                    # Documentation
│
├── core/                        # Shared framework, bootstrap, permissions & formatting
│   ├── bootstrap.py             # uvloop, cryptg safety probe, Python 3.13+ audioop shim & .env loader
│   ├── config.py                # Env config, strict bot-bound cmd_pat, KNOWN_BOT_COMMANDS, DB paths & client
│   ├── db.py                    # JSON database helpers, user resolution & cookie path resolver
│   ├── fonts.py                 # Cross-distro system font resolver (Ubuntu/Debian/Fedora/Arch/Alpine)
│   ├── formatting.py            # Markdown → Telegram HTML converter, split replies & progress bars
│   ├── menus.py                 # Shared inline keyboard menus (/start, /help)
│   ├── middleware.py            # Global middleware: chat tracking, blacklist, /perm gate & chat memory
│   └── permissions.py           # 9-category group permission parser, storage & admin/owner checks
│
├── general/                     # Core bot commands, owner management & live relay
│   ├── handlers.py              # /start, /help, /ping, /update, /restart, /changelog, /list, /ann, /vidset, /ban, /info, /setstyle, /statusai
│   ├── admin_perms.py           # /addsu, /rmsu, /bl, /unbl, /perm & /permlist
│   ├── chatowner.py             # Live 1-on-1 owner support chat (/chatowner, /stopchat & mirror relay)
│   └── restart_notify.py        # Post-restart confirmation & automatic CHANGELOG.md diff publisher
│
├── ai/                          # Artificial intelligence suite
│   ├── gemini.py                # Gemini 3.x sync/stream client, key rotation, Files API & base64 extractor
│   ├── handlers.py              # /aigm multimodal chat + natural reply continuation handler
│   ├── voice.py                 # /aigv Gemini 3.8 Flash TTS → Opus .ogg synthesis + edge-tts fallback
│   ├── draw.py                  # /draw FLUX.1 1024×1024 image generator + Gemini/Groq/Translate enhancer
│   └── persona.py               # Default persona & chat-memory-aware system prompt builder
│
├── admins/                      # Group moderation, verification & AI chat memory
│   ├── moderation.py            # Whole-word /filter, disk-backed /save notes/albums & /welcome greetings
│   ├── verify.py                # AI-powered DM join verification gate (/verify) & timeout loop
│   └── chat_memory.py           # Per-chat isolated SQLite WAL message archive & context builder
│
├── downloader/                  # Universal URL downloader router
│   └── handlers.py              # Auto-URL detection, /dl command, smart group coexistence & album sender
│
├── scrapers/                    # Cookieless platform extractors & accelerated download engines
│   ├── aria2_dl.py              # Persistent aria2c JSON-RPC daemon (32 concurrent, 16-split, 256MB cache) + aiohttp fallback
│   ├── yt_engine.py             # Persistent V8-cached Deno JS Challenge Provider (FastDenoJCP), thread-local yt-dlp & Innertube search
│   ├── youtube.py               # Parallel aria2c YouTube (144p–4K), Shorts & cookieless Community posts
│   ├── tiktok.py                # Native direct SSR TikTok video & carousel scraper (TikWM fallback)
│   ├── ig.py                    # Instagram Reels, posts & carousels (cookieless + cookie fallback)
│   ├── twitter.py               # Twitter / X video & photo album scraper
│   ├── threads.py               # Cookieless Threads post, carousel & video extractor
│   ├── facebook.py              # Facebook public videos & Reels scraper
│   ├── pinterest.py             # Pinterest image, GIF & video scraper
│   ├── reddit.py                # Reddit muxed video+audio scraper
│   ├── bluesky.py               # Bluesky media scraper
│   ├── capcut.py                # CapCut template scraper
│   ├── pixiv.py                 # Pixiv illustration scraper
│   ├── spotify.py               # Spotify single track, playlist & album resolver (up to 1,000 tracks)
│   └── soundcloud.py            # SoundCloud audio scraper
│
├── music/                       # Music search, playlists & Shazam
│   └── handlers.py              # /msc interactive search, Spotify playlist/album ZIP builder & Shazam recognition
│
├── stickers/                    # Sticker creation, snatching & WhatsApp pack conversion
│   ├── handlers.py              # /snatch, /qu, and /stwa (/tele2wa, /t2wa) handlers & Native WA bridge UI
│   ├── quote.py                 # 2x supersampled QuotLy-style sticker bubble renderer
│   ├── snatcher.py              # Telegram sticker pack snatcher (media & social URLs)
│   ├── tele2wa.py               # Static 1:1 passthrough, cwebp/img2webp sharp_yuv, BGRA & librlottie engine
│   └── fonts/                   # Bundled CJK fallback font (wqy-microhei.ttc)
│
├── mirror/                      # Cloud mirror & direct link resolvers
│   ├── handlers.py              # /mirror Telegram handler
│   ├── gofile_upload.py         # 4 MB async streaming Gofile.io uploader with live progress bar
│   ├── gofile_api.py            # Gofile API regional server selector
│   ├── link_resolvers.py        # Direct download resolvers (GDrive, Mediafire, SourceForge, Pixeldrain)
│   └── mega_dl.py               # Chunked streaming Mega.nz downloader with AES-128-CTR decryption
│
├── racing/                      # Motorsport telemetry hub
│   ├── handlers.py              # /racing, /f1 & /motogp handlers and session switch callbacks
│   ├── racing_service.py        # Live F1 & MotoGP standings and session results API client
│   ├── renderer.py              # Broadcast-grade Pillow telemetry card renderer
│   ├── assets/                  # Driver cutouts, team badges & manufacturer logos
│   └── fonts/                   # Official Formula 1 & MotoGP display typography
│
├── stats/                       # Visual server telemetry
│   ├── handlers.py              # /stats command handler
│   └── dashboard.py             # 4x supersampled Bento telemetry dashboard renderer
│
├── prayer/                      # Prayer schedules & automatic adzan reminders
│   └── handlers.py              # /praytime Aladhan API handler & background prayer_reminder_loop
│
├── asupan/                      # Paginated anime & meme feeds
│   └── handlers.py              # /asupan & /asupopt (nekos.best + meme-api.com with background prefetch)
│
├── terminal/                    # Server REPL console & IPC socket server
│   └── cli.py                   # prompt_toolkit REPL, chat tracker & Unix socket server for attach.py
│
├── uploader/                    # Telethon MTProto transfer acceleration
│   └── fast_telethon.py         # Pre-warmed 8-conn TcpAbridged MTProto uploader/downloader (up to 28 MB/s)
│
└── dbbot/                       # Runtime storage (tracked prayer banner + gitignored runtime data)
    ├── db_prayers/              # Tracked prayer alert image + runtime prayer_settings.json
    ├── db_chat/                 # (runtime) Group perms, filters, notes, verify & chat_memory.db
    ├── db_user/                 # (runtime) AI history, styles, blacklist, super users & download cache
    ├── cookies/                 # (runtime) Optional fallback cookies (cookies.txt, ig.txt, tiktok.txt, etc.)
    ├── saved_media/             # (runtime) Disk-backed group notes & filter media assets
    ├── session/                 # (runtime) Telethon MTProto session & restart state files
    ├── downloads/               # (runtime) Ephemeral working directories for active jobs
    └── logs/                    # (runtime) Rotating bot.log
```

---

## System Requirements & Distro Support

- **Python Version**: Python 3.12 or newer (`3.12`, `3.13`, `3.14+`).
- **Required External Binaries**: `ffmpeg`, `aria2c`, `git`, `curl`, `tmux`.
- **Recommended Binaries for Maximum Quality & Speed**:
  - `webp` (`cwebp`, `img2webp` — enables sharp `-sharp_yuv` WebP encoding for `/stwa`).
  - `deno` (or `node`) — enables the persistent V8-cached `FastDenoJCP` YouTube JS challenge solver (~60x faster extraction).
  - `librlottie` (`librlottie0-1` on Ubuntu/Debian) — enables native C++ rendering of animated `.tgs` vector stickers in `/stwa`.

### Supported Linux Distributions & Platforms
| Distribution | Package Manager | Status | Notes |
| :--- | :--- | :--- | :--- |
| **Ubuntu 24.04+ (Noble)** | `apt` | Fully Tested | Recommended distribution (ships with Python 3.12+) |
| **Debian 12+ / 13** | `apt` | Fully Tested | Requires Python >= 3.12 (standard on Debian 13 / backports) |
| **Alpine Linux (latest)** | `apk` | Fully Tested | Uses musl wheels; installs `audioop-lts` on Python 3.13+ |
| **Fedora 40+ / Rawhide** | `dnf` | Fully Tested | Uses official Fedora Python 3.12/3.13+ packages |
| **Arch Linux / Manjaro** | `pacman` | Fully Tested | Rolling release with latest Python |
| **openSUSE Tumbleweed/Leap** | `zypper` | Supported by installer | Community testing welcome |
| **Void Linux** | `xbps` | Supported by installer | Community testing welcome |
| **Android Termux** | `pkg` | Supported by installer | Community testing welcome |
| **macOS** | `brew` | Supported by installer | Requires Homebrew |

---

## Installation & Quick Start

> **Note:** Automated installation (`install.sh`) supports tmux, systemd, and OpenRC, though **Manual Setup** below is recommended if you want full control over optional binaries (`webp`, `librlottie`, `deno`).

### Automated Installer (`install.sh`)

```bash
git clone https://github.com/DwiPrdn/Dwi-Bot-Tele-.git
cd Dwi-Bot-Tele-
chmod +x install.sh
./install.sh
```

#### Unattended / Non-Interactive Mode (`-y`)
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
| `--start` | Automatically launch the bot immediately after installation finishes |
| `--service-name <name>` | Custom systemd/OpenRC service name (auto-detects existing service conflicts on shared VPS) |
| `-h`, `--help` | Display installer help and available options |

---

### Managing Bot Background Process

When installed in tmux mode, `install.sh` generates helper scripts in the repository root:

```bash
./start.sh                       # Starts the bot in a background tmux session
./status.sh                      # Displays process PID, CPU/RAM usage, and recent logs
./attach.sh / python3 attach.py  # Attaches to the interactive console (/detach or Ctrl+C to leave)
./restart.sh                     # Restarts the bot process
./stop.sh                        # Gracefully stops the bot process
```

---

### Production Setup via Systemd

For 24/7 production servers on Linux, create `/etc/systemd/system/telegram-bot.service` (or select systemd in `./install.sh`):

```ini
[Unit]
Description=Dwi-Bot-Tele Multifunction Telegram Bot
After=network.target network-online.target
Wants=network-online.target

[Service]
Type=simple
User=youruser
WorkingDirectory=/path/to/Dwi-Bot-Tele-
ExecStart=/bin/bash -c "export PATH=\"/path/to/Dwi-Bot-Tele-/venv/bin:$PATH\"; tail -f /dev/null | /path/to/Dwi-Bot-Tele-/venv/bin/python3 /path/to/Dwi-Bot-Tele-/main.py"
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

2. **Clone & Set Up Virtual Environment**:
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
# Telegram API Credentials (Required)
# Get yours at https://my.telegram.org/apps
# ==========================================
API_ID=12345678
API_HASH=your_api_hash_here

# ==========================================
# Telegram Bot Configuration (Required)
# Get your token from @BotFather on Telegram
# ==========================================
BOT_TOKEN=123456789:ABCDEF...
BOT_USERNAME=YourBotUsername
BOT_ID=123456789

# ==========================================
# Owner Configuration
# ==========================================
OWNER_ID=1234567890
SECOND_OWNER_ID=
# Optional comma-separated additional owners & custom CLI display name
OWNER_IDS=
OWNER_NAME=Owner

# ==========================================
# AI Service Keys (Google Gemini, Optional HF & Groq)
# Get Gemini keys at https://aistudio.google.com/app/apikey
# Separate multiple Gemini keys with commas for automatic rotation
# ==========================================
GEMINI_KEYS=AIzaSyA...,AIzaSyB...
MODEL_NAME=gemini-3.5-flash-lite
HF_TOKEN=
GROQ_KEY=
GROQ_MODEL=llama-3.3-70b-versatile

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
# Paths, Concurrency & IPC (Optional)
# ==========================================
BASE_PATH=
SAVED_MEDIA_DIR=
BOT_IPC_SOCKET=/tmp/tgbot_interactive.sock
ARIA2_MAX_CONCURRENT=32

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

- **Speed Disclaimer**: Peak transfer speeds (up to 28 MB/s MTProto uploads & high-concurrency `aria2c` downloads) require hosting on a high-bandwidth **VPS** with low latency to your Telegram Data Center (e.g., Singapore for DC 5). Actual speeds on home networks or mobile/Termux depend on your bandwidth and distance to Telegram's DC.
- **Permissions**: If you encounter file write errors under `dbbot/`, verify directory ownership matches the user running `main.py`.
- Some modules are actively evolving.

---

## License

This project is licensed under the [MIT License](LICENSE).
Feel free to contribute, open issues, or submit pull requests on GitHub.
