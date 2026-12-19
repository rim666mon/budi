#!/bin/bash

# ============================================================
#  uninstall.sh — удаление budi (симлинки и сервис budiwatch)
#  Лог ~/.budi.log, конфиг ~/.budi-telegram.conf и сам проект не трогаются.
# ============================================================

BIN_DIR="/usr/local/bin"
UNIT_DIR="$HOME/.config/systemd/user"
UNIT="$UNIT_DIR/budiwatch.service"
SCRIPTS=(budi budi-fire budilist budilist-tg budidel budiinfo budiwatch)

# Сервис — только если он указывает на этот проект
if [ -e "$UNIT" ] && grep -q "$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)/bin/" "$UNIT"; then
    systemctl --user disable --now budiwatch.service 2> /dev/null || true
    rm -f "$UNIT"
    systemctl --user daemon-reload
    echo "Удалён сервис budiwatch"
fi

for f in "${SCRIPTS[@]}"; do
    if [ -L "$BIN_DIR/$f" ]; then
        sudo rm "$BIN_DIR/$f"
        echo "Удалено: $BIN_DIR/$f"
    fi
done

echo "Готово."
