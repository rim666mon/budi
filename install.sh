#!/bin/bash

# ============================================================
#  install.sh — установка budi на новую машину
# ============================================================
#  ./install.sh             симлинки в /usr/local/bin + atd
#  ./install.sh --service   ещё и systemd-юнит budiwatch (установка/обновление, перезапуск)
#
#  Графическая часть (budi-gui, budi-tray) требует python3-pyside6;
#  глобальные клавиши и значок в трее — KDE Plasma.
# ============================================================

set -e

PROJECT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
BIN_DIR="/usr/local/bin"
UNIT_DIR="$HOME/.config/systemd/user"
UNIT="$UNIT_DIR/budiwatch.service"
SCRIPTS=(budi budi-fire budilist budilist-tg budidel budiinfo budiwatch
          budi-gui budi-gui-list budi-tray)
WITH_SERVICE=0

case "${1:-}" in
    "") ;;
    --service) WITH_SERVICE=1 ;;
    -h|--help) sed -n '3,8p' "$(readlink -f "${BASH_SOURCE[0]}")"; exit 0 ;;
    *) echo "install.sh: неизвестный аргумент: $1 (нужен --service)" >&2; exit 1 ;;
esac

echo "Проект: $PROJECT_DIR"

# Проверка зависимостей
for DEP in at notify-send curl python3; do
    command -v "$DEP" > /dev/null 2>&1 || { echo "Установите $DEP: sudo dnf install $DEP"; exit 1; }
done

# Запуск atd
if ! systemctl is-active --quiet atd; then
    sudo systemctl enable --now atd
fi

command -v python3 > /dev/null && python3 -c 'import PySide6' 2> /dev/null \
    || echo "⚠ Нет PySide6 (окна и значок в трее не заработают): sudo dnf install python3-pyside6"

# Права на скрипты — файлы пользователя, sudo не нужен
for f in "${SCRIPTS[@]}" budi-lib.sh; do
    chmod +x "$PROJECT_DIR/bin/$f"
done

# Симлинки (только команды; budi-fire и библиотека вызываются по полному пути)
for f in "${SCRIPTS[@]}"; do
    sudo ln -sf "$PROJECT_DIR/bin/$f" "$BIN_DIR/$f"
    echo "Установлено: $BIN_DIR/$f -> $PROJECT_DIR/bin/$f"
done

if [ "$WITH_SERVICE" -eq 1 ]; then
    mkdir -p "$UNIT_DIR"
    # В примере путь к проекту — %h/projects/budi_project; подставляем реальный
    sed "s|%h/projects/budi_project|$PROJECT_DIR|g" \
        "$PROJECT_DIR/conf/budiwatch.service.example" > "$UNIT"
    systemctl --user daemon-reload
    systemctl --user restart budiwatch.service
    echo "Сервис budiwatch перезапущен: systemctl --user status budiwatch"
fi

echo
echo "Готово. Проверьте: budiinfo"
echo "Значок в трее и горячие клавиши: budi-tray   (настройки: budi-tray --settings)"
