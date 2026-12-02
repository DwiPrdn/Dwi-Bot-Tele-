#!/usr/bin/env bash
#
# Telegram Bot Universal Installer
# Compatible with: Debian/Ubuntu, Arch/Manjaro, Fedora/RHEL/CentOS, Alpine, openSUSE, Void, Termux, macOS
#

set -e

# --- Colors ---
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

info()    { echo -e "${CYAN}[*]${NC} $*"; }
ok()      { echo -e "${GREEN}[+]${NC} $*"; }
warn()    { echo -e "${YELLOW}[!]${NC} $*"; }
err()     { echo -e "${RED}[-]${NC} $*"; }
header()  { echo -e "\n${BOLD}${BLUE}=== $* ===${NC}\n"; }

# --- Argument Parsing ---
ASSUME_YES=0
NO_VENV=0
START_BOT_FLAG=0
CUSTOM_SERVICE_NAME=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        -y|--yes|--non-interactive)
            ASSUME_YES=1
            shift
            ;;
        --no-venv)
            NO_VENV=1
            shift
            ;;
        --start)
            START_BOT_FLAG=1
            shift
            ;;
        --service-name)
            if [[ $# -lt 2 || -z "${2:-}" || "${2:-}" == -* ]]; then
                err "--service-name membutuhkan argumen nama service."
                exit 1
            fi
            CUSTOM_SERVICE_NAME="$2"
            shift 2
            ;;
        --service-name=*)
            CUSTOM_SERVICE_NAME="${1#*=}"
            if [[ -z "$CUSTOM_SERVICE_NAME" ]]; then
                err "--service-name= tidak boleh kosong."
                exit 1
            fi
            shift
            ;;
        -h|--help)
            echo "Usage: ./install.sh [OPTIONS]"
            echo ""
            echo "Universal installer for Telegram Multifunction Bot."
            echo ""
            echo "Options:"
            echo "  -y, --yes, --non-interactive  Run in unattended mode with defaults"
            echo "  --no-venv                     Skip virtualenv and use system Python"
            echo "  --start                       Start bot immediately after installation"
            echo "  --service-name <name>         Custom systemd/OpenRC service name (auto-detects conflicts)"
            echo "  -h, --help                    Show this help message"
            exit 0
            ;;
        *)
            shift
            ;;
    esac
done

ask() {
    local prompt="$1"
    local default="$2"
    local result
    if [ "$ASSUME_YES" -eq 1 ] || [ ! -t 0 ]; then
        echo "${default:-}"
        return
    fi
    if [ -n "$default" ]; then
        read -r -p "$(echo -e "${BOLD}${prompt}${NC} [${GREEN}${default}${NC}]: ")" result
        echo "${result:-$default}"
    else
        read -r -p "$(echo -e "${BOLD}${prompt}${NC}: ")" result
        echo "$result"
    fi
}

run_as_root() {
    if [ "$(id -u)" -eq 0 ]; then
        "$@"
    elif command -v sudo >/dev/null 2>&1; then
        sudo "$@"
    elif command -v doas >/dev/null 2>&1; then
        doas "$@"
    else
        err "Perintah ini butuh akses root/sudo, tapi sudo/doas tidak ditemukan."
        exit 1
    fi
}

detect_platform() {
    if [ -n "$TERMUX_VERSION" ] || [ -d "/data/data/com.termux" ]; then
        echo "termux"
        return
    fi

    if [ "$(uname -s)" = "Darwin" ]; then
        echo "macos"
        return
    fi

    if [ -f /etc/os-release ]; then
        . /etc/os-release
        case "$ID" in
            ubuntu|debian|linuxmint|pop|kali|elementary|raspbian)
                echo "debian"
                return
                ;;
            arch|manjaro|endeavouros|garuda|artix)
                echo "arch"
                return
                ;;
            fedora|rhel|centos|almalinux|rocky)
                echo "fedora"
                return
                ;;
            alpine)
                echo "alpine"
                return
                ;;
            opensuse*|sles)
                echo "suse"
                return
                ;;
            void)
                echo "void"
                return
                ;;
        esac

        case "${ID_LIKE:-}" in
            *debian*|*ubuntu*) echo "debian"; return ;;
            *arch*)            echo "arch"; return ;;
            *rhel*|*fedora*)   echo "fedora"; return ;;
            *suse*)            echo "suse"; return ;;
        esac
    fi

    echo "unknown"
}

# --- STEP 1: Platform Selection ---
header "Setup Lingkungan Sistem"

DETECTED_PLATFORM="$(detect_platform)"
info "Platform terdeteksi: ${BOLD}${DETECTED_PLATFORM}${NC}"

if [ "$ASSUME_YES" -eq 0 ] && [ -t 0 ]; then
    echo "Pilih jenis sistem operasi / distro target:"
    echo "  1) Debian / Ubuntu / Linux Mint / Pop!_OS"
    echo "  2) Arch Linux / Manjaro / EndeavourOS"
    echo "  3) Fedora / RHEL / CentOS / Rocky / AlmaLinux"
    echo "  4) Alpine Linux"
    echo "  5) openSUSE"
    echo "  6) Void Linux"
    echo "  7) Android Termux"
    echo "  8) macOS (Homebrew)"
    echo "  9) Lewati instalasi paket sistem (Python/venv saja)"
fi

case "$DETECTED_PLATFORM" in
    debian) DEFAULT_CHOICE=1 ;;
    arch)   DEFAULT_CHOICE=2 ;;
    fedora) DEFAULT_CHOICE=3 ;;
    alpine) DEFAULT_CHOICE=4 ;;
    suse)   DEFAULT_CHOICE=5 ;;
    void)   DEFAULT_CHOICE=6 ;;
    termux) DEFAULT_CHOICE=7 ;;
    macos)  DEFAULT_CHOICE=8 ;;
    *)      DEFAULT_CHOICE=1 ;;
esac

CHOICE=$(ask "Pilihan Anda" "$DEFAULT_CHOICE")

# --- STEP 2: Install System Packages ---
header "Instalasi Dependensi Sistem"

case "$CHOICE" in
    1)
        info "Menginstall paket via APT (Debian/Ubuntu)..."
        run_as_root env DEBIAN_FRONTEND=noninteractive apt-get update -y
        run_as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y \
            python3 python3-pip python3-venv python3-dev \
            ffmpeg aria2 git curl wget tmux build-essential \
            libffi-dev libssl-dev procps
        run_as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y fonts-wqy-microhei 2>/dev/null || true
        ok "Paket sistem berhasil dipasang."
        TARGET_OS="debian"
        ;;
    2)
        info "Menginstall paket via Pacman (Arch Linux)..."
        run_as_root pacman -Sy --noconfirm \
            python python-pip \
            ffmpeg aria2 git curl wget tmux base-devel \
            libffi openssl procps-ng
        run_as_root pacman -S --noconfirm wqy-microhei 2>/dev/null || true
        ok "Paket sistem berhasil dipasang."
        TARGET_OS="arch"
        ;;
    3)
        info "Menginstall paket via DNF/YUM (Fedora/RHEL/CentOS)..."
        PKG_MGR="dnf"
        command -v dnf >/dev/null 2>&1 || PKG_MGR="yum"

        # Pada RHEL/CentOS/Rocky/Alma, pasang epel-release agar aria2 & ffmpeg tersedia
        if [ -f /etc/os-release ]; then
            . /etc/os-release
            if [ "${ID:-}" != "fedora" ]; then
                run_as_root "$PKG_MGR" install -y epel-release 2>/dev/null || true
            fi
        fi

        run_as_root "$PKG_MGR" install -y \
            python3 python3-pip python3-devel \
            aria2 git curl wget tmux gcc make \
            libffi-devel openssl-devel procps-ng

        # ffmpeg di Fedora / RHEL
        run_as_root "$PKG_MGR" install -y ffmpeg 2>/dev/null || run_as_root "$PKG_MGR" install -y ffmpeg-free 2>/dev/null || true
        run_as_root "$PKG_MGR" install -y wqy-microhei-fonts 2>/dev/null || run_as_root "$PKG_MGR" install -y google-noto-sans-cjk-fonts 2>/dev/null || true
        ok "Paket sistem berhasil dipasang."
        TARGET_OS="fedora"
        ;;
    4)
        info "Menginstall paket via APK (Alpine Linux)..."
        run_as_root apk update
        run_as_root apk add --no-cache \
            bash python3 py3-pip python3-dev py3-virtualenv \
            ffmpeg aria2 git curl wget tmux build-base \
            libffi-dev openssl-dev procps
        ok "Paket sistem berhasil dipasang."
        TARGET_OS="alpine"
        ;;
    5)
        info "Menginstall paket via Zypper (openSUSE)..."
        run_as_root zypper refresh
        run_as_root zypper install -y \
            python3 python3-pip python3-devel \
            ffmpeg aria2 git curl wget tmux gcc make \
            libffi-devel libopenssl-devel procps
        ok "Paket sistem berhasil dipasang."
        TARGET_OS="suse"
        ;;
    6)
        info "Menginstall paket via XBPS (Void Linux)..."
        run_as_root xbps-install -Sy \
            python3 python3-pip python3-devel \
            ffmpeg aria2 git curl wget tmux base-devel \
            libffi-devel openssl-devel procps-ng
        ok "Paket sistem berhasil dipasang."
        TARGET_OS="void"
        ;;
    7)
        info "Menginstall paket di Android Termux..."
        pkg update -y
        pkg install -y \
            python ffmpeg aria2 git curl wget tmux \
            clang make libjpeg-turbo libcrypt libffi openssl
        ok "Paket Termux berhasil dipasang."
        TARGET_OS="termux"
        ;;
    8)
        info "Menginstall paket via Homebrew (macOS)..."
        if ! command -v brew >/dev/null 2>&1; then
            err "Homebrew belum terpasang. Pasang dari https://brew.sh terlebih dahulu."
            exit 1
        fi
        brew install python@3 ffmpeg aria2 tmux git curl wget
        ok "Paket macOS berhasil dipasang."
        TARGET_OS="macos"
        ;;
    9)
        info "Melewati tahap instalasi paket sistem."
        TARGET_OS="$DETECTED_PLATFORM"
        ;;
    *)
        warn "Pilihan tidak valid, melanjutkan dengan Python bawaan sistem."
        TARGET_OS="$DETECTED_PLATFORM"
        ;;
esac

# --- STEP 3: Python Environment & Dependencies ---
header "Setup Python & Virtualenv"

PIP_EXTRA_FLAGS=""

# Deteksi interpreter Python host terbaik
HOST_PY=""
for cand in python3.14 python3.13 python3.12 python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        HOST_PY="$(command -v "$cand")"
        break
    fi
done
[ -z "$HOST_PY" ] && HOST_PY="python3"

PY_VER_CHECK=$("$HOST_PY" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null || echo "0.0")
info "Interpreter Python: ${BOLD}${HOST_PY}${NC} (versi ${BOLD}${PY_VER_CHECK}${NC})"

PY_MAJOR="${PY_VER_CHECK%.*}"
PY_MINOR="${PY_VER_CHECK#*.}"
if [ "$PY_MAJOR" -lt 3 ] || [ "$PY_MINOR" -lt 12 ]; then
    warn "Catatan: Bot ini menggunakan sintaks f-string modern yang membutuhkan Python >= 3.12."
    warn "Versi saat ini (${PY_VER_CHECK}) berpotensi menyebabkan SyntaxError pada modul tertentu."
    warn "Direkomendasikan menggunakan sistem berbasis Python 3.12+ (Ubuntu 24.04+, Fedora 40+, Alpine, Arch)."
fi

if [ "$TARGET_OS" = "termux" ]; then
    info "Menggunakan runtime Python native Termux..."
    PYTHON_EXEC="$HOST_PY"
    "$PYTHON_EXEC" -m pip install --upgrade pip setuptools wheel 2>/dev/null || true
else
    if [ "$NO_VENV" -eq 1 ]; then
        USE_VENV="n"
    else
        USE_VENV=$(ask "Gunakan virtual environment terisolasi (venv)? (y/n)" "y")
    fi

    if [[ "$USE_VENV" =~ ^[Yy]$ ]]; then
        # Cek jika folder venv lama rusak atau tidak memiliki modul pip fungsional
        if [ -d "venv" ]; then
            if ! "$ROOT_DIR/venv/bin/python3" -m pip --version >/dev/null 2>&1; then
                warn "Virtualenv lama terdeteksi rusak atau tidak memiliki pip fungsional. Membuat ulang venv..."
                rm -rf "$ROOT_DIR/venv"
            fi
        fi

        if [ ! -d "venv" ]; then
            info "Membuat virtual environment di ./venv ..."
            "$HOST_PY" -m venv venv 2>/dev/null || virtualenv -p "$HOST_PY" venv 2>/dev/null || "$HOST_PY" -m venv --without-pip venv 2>/dev/null || true
            if [ -x "$ROOT_DIR/venv/bin/python3" ] && ! "$ROOT_DIR/venv/bin/python3" -m pip --version >/dev/null 2>&1; then
                info "Mengaktifkan pip pada venv via ensurepip..."
                "$ROOT_DIR/venv/bin/python3" -m ensurepip --upgrade 2>/dev/null || true
            fi
            if [ -x "$ROOT_DIR/venv/bin/python3" ] && ! "$ROOT_DIR/venv/bin/python3" -m pip --version >/dev/null 2>&1; then
                info "Mendownload bootstrap pip untuk virtualenv..."
                if command -v curl >/dev/null 2>&1; then
                    curl -sSL https://bootstrap.pypa.io/get-pip.py | "$ROOT_DIR/venv/bin/python3" 2>/dev/null || true
                elif command -v wget >/dev/null 2>&1; then
                    wget -qO- https://bootstrap.pypa.io/get-pip.py | "$ROOT_DIR/venv/bin/python3" 2>/dev/null || true
                fi
            fi
        fi
        PYTHON_EXEC="$ROOT_DIR/venv/bin/python3"
        ok "Virtualenv siap: $PYTHON_EXEC"
    else
        PYTHON_EXEC="$HOST_PY"
        # Cek apakah pip membutuhkan flag --break-system-packages (PEP 668 pada Debian 12+, Ubuntu 23+, Alpine, Arch)
        if "$PYTHON_EXEC" -m pip install --help 2>&1 | grep -q -- '--break-system-packages'; then
            PIP_EXTRA_FLAGS="--break-system-packages"
        fi
    fi

    "$PYTHON_EXEC" -m pip install $PIP_EXTRA_FLAGS --upgrade pip setuptools wheel 2>/dev/null || true
fi

if [ -f "requirements.txt" ]; then
    info "Menginstall pustaka dari requirements.txt ..."
    "$PYTHON_EXEC" -m pip install $PIP_EXTRA_FLAGS -r requirements.txt

    # Pastikan audioop-lts terpasang jika berjalan di Python 3.13+ (audioop dihapus dari stdlib)
    if "$PYTHON_EXEC" -c "import sys; sys.exit(0 if sys.version_info >= (3, 13) else 1)" 2>/dev/null; then
        info "Python 3.13+ terdeteksi, memastikan audioop-lts terpasang..."
        "$PYTHON_EXEC" -m pip install $PIP_EXTRA_FLAGS audioop-lts 2>/dev/null || true
    fi

    # Pastikan executable yt-dlp dari venv dapat diakses di PATH sistem
    if [ -f "$ROOT_DIR/venv/bin/yt-dlp" ]; then
        run_as_root ln -sf "$ROOT_DIR/venv/bin/yt-dlp" /usr/local/bin/yt-dlp 2>/dev/null || true
    fi
    ok "Semua modul Python berhasil dipasang."
else
    warn "File requirements.txt tidak ditemukan, melewati instalasi pip."
fi

# --- Direktori Data Runtime ---
mkdir -p "$ROOT_DIR/dbbot/logs"
mkdir -p "$ROOT_DIR/dbbot/session"
mkdir -p "$ROOT_DIR/dbbot/db_chat"
mkdir -p "$ROOT_DIR/dbbot/db_user"
mkdir -p "$ROOT_DIR/dbbot/db_prayers"
mkdir -p "$ROOT_DIR/dbbot/cookies"
mkdir -p "$ROOT_DIR/dbbot/saved_media"
mkdir -p "$ROOT_DIR/scrapers/logs"
mkdir -p "$ROOT_DIR/downloads"

# Pastikan kepemilikan direktori data sesuai user yang menjalankan
CURRENT_USER="$(id -un)"
CURRENT_GROUP="$(id -gn)"
if [ "$(id -u)" -eq 0 ] && [ -n "$SUDO_USER" ]; then
    CURRENT_USER="$SUDO_USER"
    CURRENT_GROUP="$(id -gn "$SUDO_USER" 2>/dev/null || id -gn)"
fi
run_as_root chown -R "$CURRENT_USER:$CURRENT_GROUP" "$ROOT_DIR/dbbot" "$ROOT_DIR/scrapers/logs" "$ROOT_DIR/downloads" 2>/dev/null || true

# --- STEP 4: Configuration (.env) ---
header "Konfigurasi Bot (.env)"

# Muat nilai lama dari .env jika sudah ada sebelumnya atau dari env vars
OLD_API_ID="${API_ID:-}"
OLD_API_HASH="${API_HASH:-}"
OLD_BOT_TOKEN="${BOT_TOKEN:-}"
OLD_BOT_USERNAME="${BOT_USERNAME:-Plendes_bot}"
OLD_OWNER_ID="${OWNER_ID:-}"
OLD_BOT_ID="${BOT_ID:-}"
OLD_GEMINI_KEYS="${GEMINI_KEYS:-}"
OLD_MODEL_NAME="${MODEL_NAME:-gemini-3.1-flash-lite}"
OLD_GOFILE_TOKEN="${GOFILE_TOKEN:-}"
OLD_BASE_PATH="${BASE_PATH:-$ROOT_DIR}"

if [ -f ".env" ]; then
    info "Ditemukan file .env sebelumnya. Nilai lama akan dijadikan default."
    while IFS='=' read -r key val || [ -n "$key" ]; do
        [[ "$key" =~ ^#.*$ ]] && continue
        [ -z "$key" ] && continue
        val="$(echo "$val" | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//")"
        case "$key" in
            API_ID)        [ -z "$OLD_API_ID" ] && OLD_API_ID="$val" ;;
            API_HASH)      [ -z "$OLD_API_HASH" ] && OLD_API_HASH="$val" ;;
            BOT_TOKEN)     [ -z "$OLD_BOT_TOKEN" ] && OLD_BOT_TOKEN="$val" ;;
            BOT_USERNAME)  [ -z "$OLD_BOT_USERNAME" ] && OLD_BOT_USERNAME="$val" ;;
            OWNER_ID)      [ -z "$OLD_OWNER_ID" ] && OLD_OWNER_ID="$val" ;;
            BOT_ID)        [ -z "$OLD_BOT_ID" ] && OLD_BOT_ID="$val" ;;
            GEMINI_KEYS)   [ -z "$OLD_GEMINI_KEYS" ] && OLD_GEMINI_KEYS="$val" ;;
            MODEL_NAME)    [ -z "$OLD_MODEL_NAME" ] && OLD_MODEL_NAME="$val" ;;
            GOFILE_TOKEN)  [ -z "$OLD_GOFILE_TOKEN" ] && OLD_GOFILE_TOKEN="$val" ;;
            BASE_PATH)     [ -z "$OLD_BASE_PATH" ] && OLD_BASE_PATH="$val" ;;
        esac
    done < .env
fi

NEW_API_ID=$(ask "Telegram API_ID" "$OLD_API_ID")
NEW_API_HASH=$(ask "Telegram API_HASH" "$OLD_API_HASH")
NEW_BOT_TOKEN=$(ask "Telegram BOT_TOKEN (@BotFather)" "$OLD_BOT_TOKEN")

# Ekstrak default BOT_ID secara otomatis dari token jika belum ada
DERIVED_BOT_ID=""
if [[ "$NEW_BOT_TOKEN" == *":"* ]]; then
    DERIVED_BOT_ID="${NEW_BOT_TOKEN%%:*}"
fi
[ -z "$OLD_BOT_ID" ] && OLD_BOT_ID="$DERIVED_BOT_ID"

NEW_BOT_ID=$(ask "Telegram BOT_ID" "$OLD_BOT_ID")
NEW_BOT_USERNAME=$(ask "Telegram BOT_USERNAME" "$OLD_BOT_USERNAME")
NEW_OWNER_ID=$(ask "Telegram OWNER_ID" "$OLD_OWNER_ID")

if [ "$ASSUME_YES" -eq 0 ] && [ -t 0 ]; then
    echo ""
    info "Konfigurasi AI Services (Google Gemini):"
fi
NEW_GEMINI_KEYS=$(ask "Gemini API Keys (pisahkan dengan koma jika multi-key)" "$OLD_GEMINI_KEYS")
NEW_MODEL_NAME=$(ask "Gemini Model" "$OLD_MODEL_NAME")

if [ "$ASSUME_YES" -eq 0 ] && [ -t 0 ]; then
    echo ""
    info "Pengaturan Opsional:"
fi
NEW_GOFILE_TOKEN=$(ask "Gofile Token (kosongkan jika tanpa akun)" "$OLD_GOFILE_TOKEN")
NEW_BASE_PATH=$(ask "Base Path Direktori Bot" "$OLD_BASE_PATH")

cat <<EOF > .env
# ==========================================
# Telegram API Credentials
# ==========================================
API_ID=${NEW_API_ID}
API_HASH=${NEW_API_HASH}

# ==========================================
# Telegram Bot Configuration
# ==========================================
BOT_TOKEN=${NEW_BOT_TOKEN}
BOT_USERNAME=${NEW_BOT_USERNAME}
BOT_ID=${NEW_BOT_ID}

# ==========================================
# Owner Configuration
# ==========================================
OWNER_ID=${NEW_OWNER_ID}

# ==========================================
# AI Service Keys
# ==========================================
GEMINI_KEYS=${NEW_GEMINI_KEYS}
MODEL_NAME=${NEW_MODEL_NAME}

# ==========================================
# Storage & Mirror (Opsional)
# ==========================================
GOFILE_TOKEN=${NEW_GOFILE_TOKEN}
BASE_PATH=${NEW_BASE_PATH}
EOF

chmod 600 .env
ok "File .env berhasil disimpan dengan izin akses aman (600)."

# --- STEP 5: Service / Execution Manager ---
header "Manajemen Eksekusi Bot"

create_tmux_scripts() {
    info "Membuat script runner tmux (start.sh, stop.sh, restart.sh, status.sh, attach.sh)..."

    cat <<'EOF' > start.sh
#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

SESSION="bot"

if tmux has-session -t "$SESSION" 2>/dev/null; then
    echo -e "\033[1;33m[!] Sesi tmux '$SESSION' sudah berjalan.\033[0m"
    echo -e "Gunakan \033[1;36m./attach.sh\033[0m untuk melihat konsol atau \033[1;31m./stop.sh\033[0m untuk mematikan."
    exit 0
fi

# Prioritas pencarian interpreter Python:
PY=""
if [ -x "$DIR/venv/bin/python3" ]; then
    PY="$DIR/venv/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
    PY="$(command -v python3)"
else
    PY="$(command -v python || true)"
fi

if [ -z "$PY" ] || ! command -v "$PY" >/dev/null 2>&1; then
    echo -e "\033[1;31m[-] Interpreter Python tidak ditemukan di sistem!\033[0m"
    exit 1
fi

# Tambahkan direktori bin venv ke PATH agar binary pendukung (yt-dlp) selalu ditemukan
if [ -d "$DIR/venv/bin" ]; then
    export PATH="$DIR/venv/bin:$PATH"
fi

mkdir -p "$DIR/dbbot/logs" "$DIR/scrapers/logs"

# Jalankan bot di dalam sesi tmux dengan penahan error agar traceback tidak hilang
tmux new-session -d -s "$SESSION" -c "$DIR" "bash -c 'export PATH=\"$DIR/venv/bin:\$PATH\"; $PY main.py; EXIT_CODE=\$?; if [ \$EXIT_CODE -ne 0 ]; then echo -e \"\n\033[1;31m[!] Bot berhenti dengan error (exit code: \$EXIT_CODE).\033[0m\"; echo \"Tekan Enter untuk menutup sesi...\"; read -r; fi'"

sleep 2

if tmux has-session -t "$SESSION" 2>/dev/null; then
    echo -e "\033[1;32m[+] Bot berhasil dijalankan di background (tmux session: '$SESSION')\033[0m"
    echo -e "Perintah kontrol:"
    echo -e "  \033[1;36m./attach.sh\033[0m  - Buka konsol interaktif bot"
    echo -e "  \033[1;36m./status.sh\033[0m  - Cek status & log terbaru"
    echo -e "  \033[1;36m./restart.sh\033[0m - Restart bot"
    echo -e "  \033[1;36m./stop.sh\033[0m    - Hentikan bot"
else
    echo -e "\033[1;31m[-] Gagal membuat sesi tmux '$SESSION'. Pastikan paket tmux terpasang.\033[0m"
    exit 1
fi
EOF

    cat <<'EOF' > stop.sh
#!/usr/bin/env bash
SESSION="bot"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if tmux has-session -t "$SESSION" 2>/dev/null; then
    tmux kill-session -t "$SESSION"
    echo -e "\033[1;32m[+] Sesi bot '$SESSION' telah dihentikan.\033[0m"
else
    echo -e "\033[1;33m[!] Sesi '$SESSION' tidak sedang berjalan.\033[0m"
fi

# Hentikan sisa proses python main.py jika ada
if command -v pkill >/dev/null 2>&1; then
    pkill -f "$DIR/main.py" 2>/dev/null || true
else
    REMAIN_PID=$(ps aux 2>/dev/null | grep -F "main.py" | grep -v "grep" | awk '{print $2}' || true)
    if [ -n "$REMAIN_PID" ]; then
        kill $REMAIN_PID 2>/dev/null || true
    fi
fi
EOF

    cat <<'EOF' > restart.sh
#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
"$DIR/stop.sh"
sleep 1
"$DIR/start.sh"
EOF

    cat <<'EOF' > attach.sh
#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

PY=""
if [ -x "$DIR/venv/bin/python3" ]; then
    PY="$DIR/venv/bin/python3"
elif [ -x "$DIR/venv/bin/python" ]; then
    PY="$DIR/venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    PY="$(command -v python3)"
else
    echo -e "\033[1;31m[-] Interpreter Python tidak ditemukan!\033[0m"
    exit 1
fi

if [ "$1" = "--tmux" ]; then
    if command -v tmux >/dev/null 2>&1 && tmux has-session -t bot 2>/dev/null; then
        exec tmux attach-session -t bot
    fi
fi

exec "$PY" "$DIR/attach.py" "$@"
EOF

    cat <<'EOF' > status.sh
#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SESSION="bot"

if tmux has-session -t "$SESSION" 2>/dev/null; then
    PID=""
    if command -v pgrep >/dev/null 2>&1; then
        PID=$(pgrep -u "$(id -u)" -f "main.py" | head -n 1 || true)
        [ -z "$PID" ] && PID=$(pgrep -f "main.py" | head -n 1 || true)
    fi
    if [ -z "$PID" ] && command -v ps >/dev/null 2>&1; then
        PID=$(ps aux 2>/dev/null | grep -F "main.py" | grep -v "grep" | awk '{print $2}' | head -n 1 || true)
    fi
    if [ -n "$PID" ] && ps -p "$PID" >/dev/null 2>&1; then
        echo -e "\033[1;32m● Status: AKTIF (tmux session '$SESSION')\033[0m"
        echo "  PID: $PID"
        if command -v ps >/dev/null 2>&1; then
            ps -p "$PID" -o %cpu,%mem,etime,cmd --headers 2>/dev/null || true
        fi
    else
        echo -e "\033[1;33m● Status: Sesi tmux aktif, tetapi proses bot terhenti.\033[0m"
        echo "  Gunakan ./attach.sh untuk memeriksa error di konsol."
    fi
else
    echo -e "\033[1;31m○ Status: NONAKTIF\033[0m"
fi

echo ""
LOG_FILE="$DIR/dbbot/logs/bot.log"
if [ -f "$LOG_FILE" ]; then
    echo -e "\033[1;36m--- Log Terbaru (15 baris terakhir) ---\033[0m"
    tail -n 15 "$LOG_FILE"
fi
EOF

    chmod +x start.sh stop.sh restart.sh attach.sh status.sh
    ok "Script tmux runner siap digunakan."
}

_resolve_unique_service_name() {
    local base_name="$1"
    local unit_dir="$2"
    local ext="$3" # ".service" or ""
    local run_user="$4"
    local canon_root
    canon_root="$(cd "$ROOT_DIR" && pwd -P)"

    _strip_service_ext() {
        local n="$1"
        while [[ "$n" == *.service ]]; do
            n="${n%.service}"
        done
        echo "$n"
    }

    _is_same_unit() {
        local f="$1"
        [ -f "$f" ] && [ ! -L "$f" ] || return 1
        [ "$(dirname "$f")" = "$unit_dir" ] || return 1
        local wd exec_line unit_user
        wd="$(grep -E '^(WorkingDirectory|directory)=' "$f" 2>/dev/null | head -n 1 | cut -d= -f2- | tr -d '"[:space:]')"
        if [ -n "$wd" ] && [ -d "$wd" ]; then
            wd="$(cd "$wd" 2>/dev/null && pwd -P || echo "$wd")"
        fi
        [ -n "$wd" ] && [ "$wd" = "$canon_root" ] || return 1

        exec_line="$(grep -E '^(ExecStart|command_args)=' "$f" 2>/dev/null | head -n 1 | cut -d= -f2- || true)"
        [[ "$exec_line" == *"$canon_root"* ]] || return 1

        unit_user="$(grep -E '^(User|command_user)=' "$f" 2>/dev/null | head -n 1 | cut -d= -f2- | tr -d '"[:space:]' || true)"
        if [ -n "$unit_user" ] && [ "$unit_user" != "$run_user" ]; then
            return 1
        fi
        return 0
    }

    _is_other_unit() {
        local name="$1"
        local target_file="${unit_dir}/${name}${ext}"
        local lower_target dir f base
        lower_target="$(echo "${name}${ext}" | tr '[:upper:]' '[:lower:]')"

        if [ -e "$target_file" ] || [ -L "$target_file" ]; then
            if ! _is_same_unit "$target_file"; then
                return 0
            fi
        fi

        local search_dirs=("$unit_dir")
        if [ "$ext" = ".service" ]; then
            search_dirs+=(
                "/etc/systemd/system"
                "/run/systemd/system"
                "/usr/local/lib/systemd/system"
                "/usr/lib/systemd/system"
                "/lib/systemd/system"
            )
        fi

        for dir in "${search_dirs[@]}"; do
            [ -d "$dir" ] || continue
            while IFS= read -r base; do
                [ -n "$base" ] || continue
                f="${dir}/${base}"
                if [ "$f" = "$target_file" ] && _is_same_unit "$f"; then
                    continue
                fi
                return 0
            done < <(ls -A "$dir" 2>/dev/null | grep -ixF "${name}${ext}" || true)
        done

        if [ "$ext" = ".service" ] && command -v systemctl >/dev/null 2>&1; then
            local load_state
            load_state="$(systemctl show -p LoadState --value "${name}.service" 2>/dev/null || true)"
            if [ -n "$load_state" ] && [ "$load_state" != "not-found" ]; then
                if ! _is_same_unit "$target_file"; then
                    return 0
                fi
            fi
        fi

        return 1
    }

    local user_slug dir_slug default_name cand n
    user_slug="$(echo "$run_user" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9_-]+/-/g; s/^-+//; s/-+$//')"
    dir_slug="$(basename "$canon_root" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9_-]+/-/g; s/^-+//; s/-+$//')"

    if ! _is_other_unit "$base_name"; then
        default_name="$base_name"
    else
        warn "Conflict detected: '${base_name}${ext}' already belongs to another service on this server!"
        default_name=""
        for cand in "${base_name}-${user_slug}" "${base_name}-${dir_slug}"; do
            if [ -n "$cand" ] && [ "$cand" != "${base_name}-" ] && ! _is_other_unit "$cand"; then
                default_name="$cand"
                break
            fi
        done
        if [ -z "$default_name" ]; then
            n=2
            while _is_other_unit "${base_name}-${user_slug}-${n}"; do
                n=$((n + 1))
            done
            default_name="${base_name}-${user_slug}-${n}"
        fi
        info "Auto-suggested unique service name: '${default_name}'"
    fi

    local chosen
    chosen="$(_strip_service_ext "$CUSTOM_SERVICE_NAME")"
    if [ -z "$chosen" ]; then
        chosen="$(ask "Nama service systemd/OpenRC" "$default_name")"
        chosen="$(_strip_service_ext "$chosen")"
    fi
    if [[ ! "$chosen" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$ ]] || [[ "$chosen" == *".."* ]]; then
        err "Nama service tidak valid: '$chosen' (harus diawali huruf/angka, maks 64 karakter, tanpa '..')"
        exit 1
    fi
    if _is_other_unit "$chosen"; then
        err "Protected: Service '${chosen}${ext}' sudah dipakai oleh service/instalasi lain di server ini!"
        err "Menimpa service lain diblokir. Gunakan nama unik, misal: --service-name ${default_name}"
        exit 1
    fi
    RESOLVED_SERVICE_NAME="$chosen"
}

create_systemd_service() {
    local run_user svc_name service_file
    run_user="$(id -un)"
    _resolve_unique_service_name "telegram-bot" "/etc/systemd/system" ".service" "$run_user"
    svc_name="$RESOLVED_SERVICE_NAME"
    service_file="/etc/systemd/system/${svc_name}.service"

    info "Menyiapkan file systemd service di $service_file ..."

    # Perhatikan: stdin dialirkan dari tail -f /dev/null agar prompt_toolkit tidak langsung exit EOF
    cat <<EOF | run_as_root tee "$service_file" >/dev/null
[Unit]
Description=Telegram Multifunction Bot (${svc_name})
After=network.target network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${run_user}
WorkingDirectory=${ROOT_DIR}
ExecStart=/bin/bash -c "export PATH=\"${ROOT_DIR}/venv/bin:\$PATH\"; tail -f /dev/null | ${PYTHON_EXEC} ${ROOT_DIR}/main.py"
Restart=always
RestartSec=5
KillMode=mixed
TimeoutStopSec=10
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
EOF

    run_as_root systemctl daemon-reload
    ok "Systemd service '${svc_name}.service' berhasil dibuat."

    START_NOW=$(ask "Aktifkan dan jalankan service sekarang? (y/n)" "y")
    if [[ "$START_NOW" =~ ^[Yy]$ ]]; then
        run_as_root systemctl enable --now "${svc_name}"
        ok "Service ${svc_name} telah berjalan via systemd."
        echo "Perintah kontrol:"
        echo "  sudo systemctl status ${svc_name}"
        echo "  sudo journalctl -u ${svc_name} -f"
        echo "  sudo systemctl restart ${svc_name}"
        echo "  sudo systemctl stop ${svc_name}"
    fi
}

create_openrc_service() {
    local run_user svc_name init_file
    run_user="$(id -un)"
    _resolve_unique_service_name "telegram-bot" "/etc/init.d" "" "$run_user"
    svc_name="$RESOLVED_SERVICE_NAME"
    init_file="/etc/init.d/${svc_name}"

    info "Menyiapkan OpenRC service di $init_file ..."

    cat <<EOF | run_as_root tee "$init_file" >/dev/null
#!/sbin/openrc-run

name="${svc_name}"
description="Telegram Multifunction Bot (${svc_name})"
directory="${ROOT_DIR}"
command="/bin/sh"
command_args="-c 'export PATH=\"${ROOT_DIR}/venv/bin:\$PATH\"; tail -f /dev/null | ${PYTHON_EXEC} ${ROOT_DIR}/main.py'"
command_user="${run_user}"
command_background="yes"
pidfile="/run/\${RC_SVCNAME}.pid"

depend() {
    need net
    after firewall
}
EOF

    run_as_root chmod +x "$init_file"
    ok "OpenRC service '${svc_name}' berhasil dibuat."

    START_NOW=$(ask "Tambahkan ke runlevel default dan jalankan sekarang? (y/n)" "y")
    if [[ "$START_NOW" =~ ^[Yy]$ ]]; then
        run_as_root rc-update add "${svc_name}" default
        run_as_root rc-service "${svc_name}" start
        ok "Service ${svc_name} telah berjalan via OpenRC."
    fi
}

# Pemilihan mode eksekusi
if [ "$TARGET_OS" = "termux" ]; then
    info "Platform Termux terdeteksi: Otomatis menggunakan runner tmux."
    create_tmux_scripts
    EXEC_MODE="tmux"
else
    if [ "$ASSUME_YES" -eq 0 ] && [ -t 0 ]; then
        echo "Pilih metode menjalankan bot:"
        echo "  1) tmux session runner (Disarankan - konsol interaktif & mudah di-attach)"
        echo "  2) systemd service (Otomatis start saat boot server)"
        echo "  3) OpenRC service (Khusus Alpine / non-systemd init)"
        echo "  4) Manual (Saya akan jalankan sendiri)"
    fi

    DEFAULT_MGR=1
    if [ -d /run/systemd/system ] || command -v systemctl >/dev/null 2>&1; then
        DEFAULT_MGR=1
    elif [ -f /sbin/openrc-run ] || command -v rc-service >/dev/null 2>&1; then
        DEFAULT_MGR=3
    fi

    MGR_CHOICE=$(ask "Pilihan Anda" "$DEFAULT_MGR")

    case "$MGR_CHOICE" in
        1)
            create_tmux_scripts
            EXEC_MODE="tmux"
            ;;
        2)
            create_systemd_service
            EXEC_MODE="systemd"
            ;;
        3)
            create_openrc_service
            EXEC_MODE="openrc"
            ;;
        *)
            create_tmux_scripts
            EXEC_MODE="manual"
            ;;
    esac
fi

# Tanyakan start bot jika menggunakan mode tmux
if [ "$EXEC_MODE" = "tmux" ]; then
    if [ "$START_BOT_FLAG" -eq 1 ]; then
        START_TMUX="y"
    else
        START_TMUX=$(ask "Jalankan bot sekarang via ./start.sh? (y/n)" "y")
    fi
    if [[ "$START_TMUX" =~ ^[Yy]$ ]]; then
        ./start.sh
    fi
fi

# Pastikan script konsol attach selalu executable
chmod +x attach.sh attach.py 2>/dev/null || true

header "Instalasi Selesai!"
ok "Semua komponen telah berhasil dipasang dan dikonfigurasi."
echo -e "Direktori Bot : ${BOLD}${ROOT_DIR}${NC}"
echo -e "File Config   : ${BOLD}${ROOT_DIR}/.env${NC}"
echo -e "Python Binary : ${BOLD}${PYTHON_EXEC}${NC}"
echo ""
echo "Untuk mengelola bot di masa mendatang:"
if [ "$EXEC_MODE" = "systemd" ]; then
    echo "  • Status : sudo systemctl status telegram-bot"
    echo "  • Konsol : ./attach.sh (Buka konsol interaktif tanpa mematikan service)"
    echo "  • Log    : sudo journalctl -u telegram-bot -f"
    echo "  • Restart: sudo systemctl restart telegram-bot"
    echo "  • Stop   : sudo systemctl stop telegram-bot"
elif [ "$EXEC_MODE" = "openrc" ]; then
    echo "  • Status : sudo rc-service telegram-bot status"
    echo "  • Konsol : ./attach.sh (Buka konsol interaktif tanpa mematikan service)"
    echo "  • Log    : tail -f /var/log/telegram-bot.log"
    echo "  • Restart: sudo rc-service telegram-bot restart"
    echo "  • Stop   : sudo rc-service telegram-bot stop"
else
    echo "  • Start  : ./start.sh"
    echo "  • Attach : ./attach.sh"
    echo "  • Status : ./status.sh"
    echo "  • Restart: ./restart.sh"
    echo "  • Stop   : ./stop.sh"
fi
echo ""
