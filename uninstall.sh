#!/bin/bash

# ============================================================
#  uninstall.sh — удаление budi (симлинки, сервис budiwatch, трей)
#  Лог ~/.budi.log, конфиги и сам проект не трогаются.
# ============================================================

BIN_DIR="/usr/local/bin"
UNIT_DIR="$HOME/.config/systemd/user"
UNIT="$UNIT_DIR/budiwatch.service"
SCRIPTS=(budi budi-fire budilist budilist-tg budidel budiinfo budiwatch
          budi-gui budi-gui-list budi-tray)
PROJECT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"

# Трей: остановить и убрать автозапуск, если он указывает на этот проект
if [ -x "$PROJECT_DIR/bin/budi-tray" ]; then
    "$PROJECT_DIR/bin/budi-tray" --quit 2> /dev/null || true
fi
for f in "$HOME/.config/autostart/budi-tray.desktop" "$HOME/.local/share/applications/budi-tray.desktop"; do
    if [ -e "$f" ] && grep -q "$PROJECT_DIR/bin/budi-tray" "$f"; then
        rm -f "$f"
        echo "Удалён: $f"
    fi
done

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
