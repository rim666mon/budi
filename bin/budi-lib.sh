#!/bin/bash
# ============================================================
#  budi-lib.sh — общие функции budi
#  Подключается через source, отдельно не запускается.
# ============================================================

BUDI_BIN_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
LOG="$HOME/.budi.log"
TG_CONF="$HOME/.budi-telegram.conf"

budi_log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') | $*" >> "$LOG"
}

# budi_job_msg N — текст задачи N из очереди at.
# Новый формат: budi-fire ... -- 'текст' (апостроф экранирован как '\'').
# Старый формат (задачи, созданные до v1.3.0): notify-send 'Будильник' 'текст' / text='🔔 текст'.
budi_job_msg() {
    local out line
    out=$(at -c "$1" 2>/dev/null) || return 1

    if [[ $out == *" -- '"* ]]; then
        line=$(grep -m1 -F -- " -- '" <<<"$out")
        line=${line#*" -- '"}
        line=${line%\'}
        line=${line//"'\\''"/$'\x01'}
        line=${line//$'\x01'/"'"}
        printf '%s\n' "$line"
        return 0
    fi

    line=$(grep -oP 'notify-send\s+.*?\x27Будильник[^\x27]*\x27\s+\x27\K[^\x27]*' <<<"$out" | head -n1)
    [ -n "$line" ] || line=$(grep -oP "text='🔔 \K[^']*" <<<"$out" | head -n1)
    printf '%s\n' "${line:-(без описания)}"
}
