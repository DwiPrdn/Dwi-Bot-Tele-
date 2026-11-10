#!/usr/bin/env bash
#
# Script untuk menghubungkan terminal interaktif ke bot yang sedang berjalan
# di background (systemd, tmux, atau daemon).
#

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

# Prioritas interpreter Python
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

# Jika flag --tmux diberikan dan sesi tmux ada, attach ke tmux langsung
if [ "$1" = "--tmux" ]; then
    if command -v tmux >/dev/null 2>&1 && tmux has-session -t bot 2>/dev/null; then
        exec tmux attach-session -t bot
    fi
fi

# Jalankan attach.py interaktif via IPC socket
exec "$PY" "$DIR/attach.py" "$@"
