#!/bin/bash
# ============================================================
#  budi-lib.sh — общие функции budi
#  Подключается через source, отдельно не запускается.
# ============================================================

BUDI_BIN_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
LOG="$HOME/.budi.log"
TG_CONF="$HOME/.budi-telegram.conf"
CONF="$HOME/.config/budi/gui.conf"   # общие настройки budi-gui и budi-tray (ключ=значение)

budi_log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') | $*" >> "$LOG"
}

# budi_conf_get КЛЮЧ [ПО_УМОЛЧАНИЮ]
budi_conf_get() {
    local v
    v=$(grep -s "^$1=" "$CONF" | tail -n1 | cut -d= -f2-)
    echo "${v:-$2}"
}

# budi_conf_set КЛЮЧ ЗНАЧЕНИЕ
budi_conf_set() {
    local tmp
    mkdir -p "$(dirname "$CONF")" || return 1
    tmp=$(mktemp "$(dirname "$CONF")/.gui.conf.XXXXXX") || return 1
    grep -v "^$1=" "$CONF" 2>/dev/null > "$tmp"
    echo "$1=$2" >> "$tmp"
    mv "$tmp" "$CONF"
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

# budi_when_human TIMESTAMP [СЕЙЧАС] — «Сегодня 14:05 (через 5 мин)», «Завтра 09:30», «3 января 12:00»
budi_when_human() {
    local ts="$1" now="${2:-$(date '+%s')}" day diff rel
    if [ "$ts" -le "$now" ]; then
        echo "⚠ просрочено"
        return
    fi
    case "$(date -d "@$ts" '+%F')" in
        "$(date -d "@$now" '+%F')")                day="Сегодня" ;;
        "$(date -d "@$((now + 86400))" '+%F')")    day="Завтра" ;;
        *)                                         day=$(date -d "@$ts" '+%-d %b') ;;
    esac
    diff=$((ts - now))
    if [ "$diff" -lt 3600 ]; then
        rel="через $(((diff + 59) / 60)) мин"
    elif [ "$diff" -lt 86400 ]; then
        rel="через $((diff / 3600)) ч $(((diff % 3600) / 60)) мин"
    fi
    echo "$day $(date -d "@$ts" '+%H:%M')${rel:+  ($rel)}"
}

# budi_jobs_tsv — все задачи очереди по возрастанию времени:
#   номер TAB время(unix) TAB «когда» TAB текст
budi_jobs_tsv() {
    local now J REST ts msg
    now=$(date '+%s')
    while read -r J REST; do
        read -r -a F <<<"$REST"
        ts=$(date -d "${F[*]:0:${#F[@]}-2}" '+%s' 2>/dev/null) || continue
        msg=$(budi_job_msg "$J")
        msg=${msg//$'\t'/ }
        printf '%s\t%s\t%s\t%s\n' "$J" "$ts" "$(budi_when_human "$ts" "$now")" "$msg"
    done < <(atq) | sort -t "$(printf '\t')" -k2,2n
}

# Запуск напрямую: budi-lib.sh list — машинный список задач для GUI
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    case "${1:-}" in
        list) budi_jobs_tsv ;;
        *)  echo "Использование: budi-lib.sh list" >&2; exit 1 ;;
    esac
fi
