#!/usr/bin/python3

# ============================================================
#  budigui.py — графический интерфейс budi (PySide6)
# ============================================================
#  Общая часть для budi-tray: значок в трее, окна, глобальные
#  клавиши (демон KDE), уведомления. Запускается только через budi-tray.
# ============================================================

import os
import subprocess
import sys
import time
from pathlib import Path

try:
    from PySide6 import QtCore, QtGui, QtWidgets, QtNetwork
except ImportError:
    sys.exit("Не найден PySide6. Установите: sudo dnf install python3-pyside6")

try:
    import gi
    gi.require_version("GLib", "2.0")
    gi.require_version("Gio", "2.0")
    from gi.repository import GLib, Gio
except (ImportError, ValueError):
    GLib = Gio = None

try:
    gi.require_version("Notify", "0.7")
    from gi.repository import Notify
except (ImportError, ValueError, NameError):
    Notify = None

BIN_DIR = Path(__file__).resolve().parent
XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
AUTOSTART_FILE = XDG_CONFIG_HOME / "autostart" / "budi-tray.desktop"
DESKTOP_FILE = XDG_DATA_HOME / "applications" / "budi-tray.desktop"
SERVER_NAME = f"budi-tray-{os.getuid()}"
CONF = XDG_CONFIG_HOME / "budi" / "gui.conf"
REFRESH_SEC = 30
SOON_SEC = 5 * 60            # столько времени до напоминания значок «горит»
MENU_JOBS = 3                # сколько ближайших напоминаний показывать в меню
ICON_NAME = "task-reminder"
APP_ID = "budi-tray"

COMPONENT = "budi"
# имя действия, заголовок
ACTIONS = (("new", "Новое напоминание"), ("list", "Список напоминаний"))
TITLES = dict(ACTIONS)
WINDOWS = ("new", "list", "settings")
COMMANDS = {"--settings": "settings", "--new": "new", "--list": "list",
            "--background": "background", "--quit": "quit"}

DESKTOP_ENTRY = f"""\
[Desktop Entry]
Type=Application
Name=budi
Comment=Напоминания budi: значок в трее и глобальные клавиши
Exec={BIN_DIR / 'budi-tray'}
Icon={ICON_NAME}
Terminal=false
StartupWMClass={APP_ID}
Categories=Utility;Clock;
"""


def debug(msg):
    if os.environ.get("BUDI_DEBUG"):
        print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def usage():
    print(f"""\
Использование: budi-tray [--new|--list|--settings|--background|--quit]
Без аргументов — открыть «Новое напоминание» (и запустить значок в трее, если он не запущен).
  --new         окно «Новое напоминание»
  --list        список напоминаний
  --settings    настройки: горячие клавиши, автозапуск
  --background  только запустить значок в трее (для автозапуска)
  --quit        закрыть запущенный budi-tray""")


def read_argv():
    """Команда из аргументов; без аргументов — «new» (так работает запуск из списка приложений)."""
    argv = sys.argv[1:]
    if not argv:
        return "new"
    if len(argv) == 1 and argv[0] in COMMANDS:
        return COMMANDS[argv[0]]
    if argv in (["-h"], ["--help"]):
        usage()
        sys.exit(0)
    sys.exit(f"Неизвестный аргумент: {' '.join(argv)}\nИспользование: budi-tray "
             "[--new|--list|--settings|--background|--quit]")


def send_to_running(command):
    """True, если экземпляр уже работает — тогда команда передана ему."""
    sock = QtNetwork.QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(400):
        return False
    sock.write(command.encode())
    sock.waitForBytesWritten(400)
    sock.disconnectFromServer()
    return True


def conf_get(key, default):
    try:
        for line in CONF.read_text(encoding="utf-8").splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1] or default
    except OSError:
        pass
    return default


def ensure_desktop_file():
    """Чтобы Plasma знала имя и значок приложения."""
    try:
        DESKTOP_FILE.parent.mkdir(parents=True, exist_ok=True)
        if not DESKTOP_FILE.exists() or DESKTOP_FILE.read_text(encoding="utf-8") != DESKTOP_ENTRY:
            DESKTOP_FILE.write_text(DESKTOP_ENTRY, encoding="utf-8")
    except OSError as e:
        debug(f"не удалось записать {DESKTOP_FILE}: {e}")


def autostart_enabled():
    return AUTOSTART_FILE.exists()


def set_autostart(enabled):
    if not enabled:
        AUTOSTART_FILE.unlink(missing_ok=True)
        return
    entry = DESKTOP_ENTRY.replace(f"Exec={BIN_DIR / 'budi-tray'}\n",
                                  f"Exec={BIN_DIR / 'budi-tray'} --background\n")
    AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
    AUTOSTART_FILE.write_text(entry, encoding="utf-8")


def load_jobs():
    """[(номер, unix-время, «когда», текст)] — из `budi-lib.sh list`."""
    try:
        out = subprocess.run([str(BIN_DIR / "budi-lib.sh"), "list"],
                             capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [tuple(parts) for parts in (line.split("\t") for line in out.splitlines()) if len(parts) == 4]


def run_tool(name, *args):
    """Запустить скрипт budi из bin и вернуть (код, вывод)."""
    try:
        proc = subprocess.run([str(BIN_DIR / name), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def parse_created(out, text):
    """Разбор вывода budi после создания: номер, когда, текст, предупреждения."""
    lines = out.splitlines()
    info = {"id": "", "when": "создано", "text": text, "notes": ""}
    last = lines[-1] if lines else ""
    if last.startswith("job ") and " at " in last:
        info["id"] = last[4:].split(" ", 1)[0]
        try:
            ts = subprocess.run(["date", "-d", last.split(" at ", 1)[1], "+%s"],
                                capture_output=True, text=True, timeout=5).stdout.strip()
            if ts.isdigit():
                info["when"] = when_human(int(ts))
        except (OSError, subprocess.SubprocessError):
            pass
    notes = [ln for ln in lines if ln.startswith(("⚠", "ℹ"))]
    if notes:
        info["notes"] = "\n".join(notes)
    return info


def when_human(ts, now=None):
    """«Сегодня 14:05 (через 5 мин)», «Завтра 09:30», «3 января 12:00» — как в budilist."""
    now = int(time.time()) if now is None else now
    if ts <= now:
        return "⚠ просрочено"
    day = time.strftime("%Y-%m-%d", time.localtime(ts))
    if day == time.strftime("%Y-%m-%d", time.localtime(now)):
        title = "Сегодня"
    elif day == time.strftime("%Y-%m-%d", time.localtime(now + 86400)):
        title = "Завтра"
    else:
        title = time.strftime("%-d %b", time.localtime(ts))
    diff = ts - now
    rel = ""
    if diff < 3600:
        rel = f"через {(diff + 59) // 60} мин"
    elif diff < 86400:
        rel = f"через {diff // 3600} ч {(diff % 3600) // 60} мин"
    return f"{title} {time.strftime('%H:%M', time.localtime(ts))}" + (f"  ({rel})" if rel else "")


# --- глобальные клавиши -----------------------------------------------------

def key_sequence(key):
    return QtGui.QKeySequence(QtCore.QKeyCombination.fromCombined(int(key)))


def key_text(key):
    return key_sequence(key).toString(QtGui.QKeySequence.SequenceFormat.NativeText)


def key_problem(key):
    """None, если комбинацию можно использовать, иначе текст запрета."""
    comb = key_sequence(key)[0]
    mods = comb.keyboardModifiers()
    has_mod = any(mods & m for m in (QtCore.Qt.KeyboardModifier.ControlModifier,
                                     QtCore.Qt.KeyboardModifier.AltModifier,
                                     QtCore.Qt.KeyboardModifier.MetaModifier))
    code = int(comb.key().value)
    if has_mod or QtCore.Qt.Key.Key_F1.value <= code <= QtCore.Qt.Key.Key_F35.value or code >= 0x01000000:
        return None
    return ("Комбинация должна содержать Ctrl, Alt или Meta — "
            "иначе она будет срабатывать во время набора текста.")


class Accel:
    """Глобальные клавиши через демон KDE. Протокол — как у библиотеки KGlobalAccel."""

    SERVICE = "org.kde.kglobalaccel"
    IFACE = "org.kde.KGlobalAccel"
    COMP_IFACE = "org.kde.kglobalaccel.Component"
    SET_PRESENT = 2      # действие живое: нажатия надо доставлять
    NO_AUTOLOAD = 4      # назначить именно эту комбинацию, а не брать сохранённую

    def __init__(self):
        self.bus = None
        self.ok = False
        self.keys = {name: [] for name in TITLES}
        if Gio is None:
            return
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            has_owner = self.bus.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                "NameHasOwner", GLib.Variant("(s)", (self.SERVICE,)), None,
                Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
            self.ok = bool(has_owner)
            for name in TITLES:      # текущие комбинации из демона
                self.keys[name] = self.keys_now(name)
        except GLib.Error:
            self.ok = False

    def _call(self, method, signature, args=(), *, path="/kglobalaccel", iface=IFACE, timeout=3000):
        return self.bus.call_sync(self.SERVICE, path, iface, method,
                                  GLib.Variant(signature, args) if signature else None, None,
                                  Gio.DBusCallFlags.NONE, timeout, None).unpack()

    @staticmethod
    def _keys_arg(keys):
        # a(ai): список последовательностей, каждая — до 4 клавиш
        return [((list(keys[:1]) + [0, 0, 0, 0])[:4],)] if keys else [([],)]

    @staticmethod
    def _keys_out(reply):
        return [seq[0][0] for seq in reply[0] if seq and seq[0] and seq[0][0]]   # первая клавиша каждой последовательности

    @staticmethod
    def action_id(name):
        return [COMPONENT, name, "budi", TITLES[name]]

    def register(self, name):
        """Отметить действие как живое и вернуть его текущую комбинацию."""
        reply = self._call("setShortcutKeys", "(asa(ai)u)",
                           (self.action_id(name), [([],)], self.SET_PRESENT))
        self.keys[name] = self._keys_out(reply)
        return self.keys[name]

    def set_keys(self, name, keys):
        reply = self._call("setShortcutKeys", "(asa(ai)u)",
                           (self.action_id(name), self._keys_arg(keys), self.NO_AUTOLOAD | self.SET_PRESENT))
        self.keys[name] = self._keys_out(reply)
        return self.keys[name]

    def keys_now(self, name):
        return self._keys_out(self._call("shortcutKeys", "(as)", (self.action_id(name),)))

    def is_free(self, key):
        return self._call("isGlobalShortcutAvailable", "(is)", (key, COMPONENT))[0]

    def owner(self, key):
        """[компонент, действие, имя компонента, имя действия] или None."""
        found = self._call("action", "(i)", (key,))[0]
        return list(found) if found else None

    def keys_of(self, action_id):
        return self._keys_out(self._call("shortcutKeys", "(as)", (action_id,)))

    def clear_foreign(self, action_id, keys):
        self._call("setForeignShortcutKeys", "(asa(ai))", (action_id, self._keys_arg(keys)))

    def set_inactive(self, name):
        """При выходе: комбинация остаётся в настройках, но не срабатывает."""
        try:
            self._call("setInactive", "(as)", (self.action_id(name),), timeout=1000)
        except GLib.Error:
            pass

    def subscribe(self, callback):
        self.bus.signal_subscribe(self.SERVICE, self.COMP_IFACE, "globalShortcutPressed",
                                  f"/component/{COMPONENT}", None, Gio.DBusSignalFlags.NONE, callback)


# --- уведомления ------------------------------------------------------------

class Notifier:
    """Уведомления рабочего стола. Кнопка-действие есть только через libnotify:
    пока процесс жив, демон уведомлений присылает нажатие в наш цикл событий."""

    def __init__(self):
        self._live = []
        self.lib = None
        if Notify is not None:
            try:
                if not Notify.is_initted():
                    Notify.init("budi")
                self.lib = Notify
            except Exception:      # noqa: BLE001 - библиотека необязательна
                self.lib = None

    def show(self, summary, body, action=None):
        """action = (подпись кнопки, функция без аргументов) или None."""
        if self.lib is not None:
            try:
                note = self.lib.Notification.new(summary, body, ICON_NAME)
                note.set_timeout(10000)
                note.set_hint("desktop-entry", GLib.Variant("s", APP_ID))
                if action:
                    note.add_action("act", action[0], lambda *_args, func=action[1]: func())
                note.connect("closed", self._closed)
                self._live.append(note)
                note.show()
                return
            except GLib.Error as e:
                debug(f"уведомление через libnotify не ушло: {e}")
        try:
            subprocess.Popen(["notify-send", "-t", "8000", "-i", ICON_NAME, "-a", "budi", summary, body],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def _closed(self, note):
        if note in self._live:
            self._live.remove(note)


# --- окна -------------------------------------------------------------------

class NewReminderDialog(QtWidgets.QDialog):
    """«Новое напоминание». Ошибка budi показывается здесь же — введённое не теряется."""

    created = QtCore.Signal(dict)

    def __init__(self):
        super().__init__()
        self.when_default = conf_get("when_default", "+1")
        self.setWindowTitle("budi — новое напоминание")
        self.setMinimumWidth(420)
        root = QtWidgets.QVBoxLayout(self)

        form = QtWidgets.QFormLayout()
        self.when = QtWidgets.QLineEdit(self.when_default)
        self.when.setToolTip("ЧЧ:ММ, ГГГГ-ММ-ДД ЧЧ:ММ или +N минут")
        self.text = QtWidgets.QLineEdit()
        form.addRow("Когда", self.when)
        form.addRow("Что напомнить", self.text)
        root.addLayout(form)

        self.urgent = QtWidgets.QCheckBox("Срочное — окно не исчезает само")
        self.pc = QtWidgets.QCheckBox("Только рабочий стол, без Telegram")
        root.addWidget(self.urgent)
        root.addWidget(self.pc)

        self.error = QtWidgets.QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #ef6b6b;")
        self.error.hide()
        root.addWidget(self.error)

        buttons = QtWidgets.QDialogButtonBox()
        self.btn_ok = buttons.addButton("Создать", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_ok.setDefault(True)
        buttons.addButton("Отмена", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._create)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def reset(self):
        self.when.setText(self.when_default)
        self.text.clear()
        self.urgent.setChecked(False)
        self.pc.setChecked(False)
        self.error.hide()
        self.text.setFocus()

    def _show_error(self, message):
        self.error.setText(message)
        self.error.show()

    def _create(self):
        text = self.text.text().strip()
        if not text:
            self._show_error("Не указан текст напоминания.")
            self.text.setFocus()
            return
        when = self.when.text().strip() or self.when_default
        args = []
        if self.urgent.isChecked():
            args.append("-u")
        if self.pc.isChecked():
            args.append("-pc")
        args += ["--", *when.split(), *text.split()]
        rc, out = run_tool("budi", *args)
        if rc != 0:
            self._show_error(out)
            if "время" in out or "дату" in out:      # опечатка в «Когда» — правим его
                self.when.selectAll()
                self.when.setFocus()
            else:
                self.text.setFocus()
            return
        self.error.hide()
        self.created.emit(parse_created(out, text))
        self.accept()


class ListDialog(QtWidgets.QDialog):
    """Список напоминаний с удалением отмеченных."""

    changed = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("budi — напоминания")
        self.resize(660, 380)
        root = QtWidgets.QVBoxLayout(self)
        hint = QtWidgets.QLabel("Отметьте напоминания и нажмите «Удалить».\n"
                                "Пробел или Delete — отметить текущую строку, двойной клик — строку под курсором.")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["", "№", "Когда", "Что"])
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for col, width in ((0, 34), (1, 48), (2, 230)):
            header.setSectionResizeMode(col, QtWidgets.QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        self.table.itemChanged.connect(lambda *_: self._update_buttons())
        self.table.cellDoubleClicked.connect(self._toggle_row)
        root.addWidget(self.table)

        for key in ("Space", "Delete"):
            sc = QtGui.QShortcut(QtGui.QKeySequence(key), self)
            sc.activated.connect(self._toggle_current)

        buttons = QtWidgets.QDialogButtonBox()
        self.btn_all = buttons.addButton("Отметить всё", QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_del = buttons.addButton("Удалить отмеченные", QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_del.setStyleSheet("font-weight: bold;")
        buttons.addButton("Закрыть", QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        self.btn_all.clicked.connect(self._check_all)
        self.btn_del.clicked.connect(self._delete_checked)
        buttons.rejected.connect(self.reject)
        # Enter всегда означает «Удалить отмеченные» (когда есть что удалять), а не «Закрыть»
        for btn in (self.btn_all, self.btn_del):
            btn.setAutoDefault(False)
        self.btn_del.setDefault(True)
        for btn in buttons.buttons():
            if btn not in (self.btn_all, self.btn_del):
                btn.setAutoDefault(False)
        self.table.setFocus()
        root.addWidget(buttons)
        self._update_buttons()

    def refresh(self, check_id=None):
        """Перечитать очередь; check_id — номер напоминания, которое отметить."""
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for job_id, ts, when, text in load_jobs():
            row = self.table.rowCount()
            self.table.insertRow(row)
            cell = QtWidgets.QTableWidgetItem("")
            cell.setFlags((QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable
                           | QtCore.Qt.ItemFlag.ItemIsUserCheckable))
            cell.setCheckState(QtCore.Qt.CheckState.Unchecked if job_id != check_id
                               else QtCore.Qt.CheckState.Checked)
            cells = (cell, QtWidgets.QTableWidgetItem(job_id), QtWidgets.QTableWidgetItem(when),
                     QtWidgets.QTableWidgetItem(text))
            if ts.isdigit() and int(ts) <= int(time.time()):      # просроченное — как в budilist
                for c in cells:
                    c.setForeground(QtGui.QColor("#ef6b6b"))
            for col, c in enumerate(cells):
                self.table.setItem(row, col, c)
            if job_id == check_id:
                self.table.selectRow(row)
        self.table.blockSignals(False)
        self._update_buttons()

    def _checked(self):
        return [self.table.item(r, 1).text() for r in range(self.table.rowCount())
                if self.table.item(r, 0).checkState() == QtCore.Qt.CheckState.Checked]

    def _update_buttons(self):
        n = len(self._checked())
        self.btn_del.setText(f"Удалить отмеченные ({n})" if n else "Удалить отмеченные")
        self.btn_del.setEnabled(n > 0)
        self.btn_all.setEnabled(self.table.rowCount() > 0)

    def _toggle_row(self, row, _column=0):
        cell = self.table.item(row, 0)
        if cell is not None:
            cell.setCheckState(QtCore.Qt.CheckState.Unchecked
                               if cell.checkState() == QtCore.Qt.CheckState.Checked
                               else QtCore.Qt.CheckState.Checked)

    def _toggle_current(self):
        row = self.table.currentRow()
        if row >= 0:
            self._toggle_row(row)

    def _check_all(self):
        everything = self.table.rowCount() > 0 and len(self._checked()) == self.table.rowCount()
        state = QtCore.Qt.CheckState.Unchecked if everything else QtCore.Qt.CheckState.Checked
        for row in range(self.table.rowCount()):
            self.table.item(row, 0).setCheckState(state)

    def _delete_checked(self):
        ids = self._checked()
        if not ids:
            return
        run_tool("budidel", *ids)
        self.refresh()
        self.changed.emit()


class ShortcutDialog(QtWidgets.QDialog):
    """«Нажмите комбинацию»: закрывается сам, как только комбинация нажата."""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle("budi — горячая клавиша")
        self.setMinimumWidth(380)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QtWidgets.QLabel(f"Нажмите новую комбинацию клавиш для «{title}».\nEsc — отмена."))
        self.edit = QtWidgets.QKeySequenceEdit()
        self.edit.setMaximumSequenceLength(1)
        self.edit.keySequenceChanged.connect(self._changed)
        layout.addWidget(self.edit)
        # События клавиш получает внутреннее поле QKeySequenceEdit — фильтр ставим на него
        self.edit.findChild(QtWidgets.QLineEdit).installEventFilter(self)
        self.edit.setFocus()

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Type.KeyPress:
            if event.key() == QtCore.Qt.Key.Key_Escape:
                self.reject()
                return True
            if event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter) and self.key() is None:
                self.reject()      # Enter без комбинации — отмена, а не «Return» в роли клавиши
                return True
        return super().eventFilter(watched, event)

    def _changed(self, sequence):
        if sequence.count():
            self.accept()

    def key(self):
        seq = self.edit.keySequence()
        return int(seq[0].toCombined()) if seq.count() else None


class SettingsDialog(QtWidgets.QDialog):
    def __init__(self, accel, parent=None):
        super().__init__(parent)
        self.accel = accel
        self.setWindowTitle("budi — настройки")
        self.setMinimumWidth(480)
        root = QtWidgets.QVBoxLayout(self)

        box = QtWidgets.QGroupBox("Горячие клавиши")
        form = QtWidgets.QFormLayout(box)
        self.buttons = {}
        for name, title in TITLES.items():
            btn = QtWidgets.QPushButton()
            btn.setMinimumWidth(170)
            btn.setToolTip("Нажмите, чтобы назначить или изменить комбинацию")
            btn.clicked.connect(lambda _=False, n=name: self.change(n))
            clear = QtWidgets.QToolButton()
            clear.setText("✕")
            clear.setToolTip("Убрать комбинацию")
            clear.clicked.connect(lambda _=False, n=name: self.clear(n))
            row = QtWidgets.QWidget()
            row_layout = QtWidgets.QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(btn)
            row_layout.addWidget(clear)
            self.buttons[name] = btn
            form.addRow(title, row)
        root.addWidget(box)

        if accel.ok:
            hint_text = ("Комбинации хранятся средствами KDE и видны в «Параметры системы → Клавиатура → "
                         "Комбинации клавиш».\nЕсли комбинация занята, budi предложит её переназначить.")
        else:
            hint_text = ("Глобальные клавиши работают только в KDE (демон kglobalaccel не найден).\n"
                         "В другом окружении назначьте клавишу на команду budi-gui в настройках системы.")
        hint = QtWidgets.QLabel(hint_text)
        hint.setWordWrap(True)
        root.addWidget(hint)

        run_box = QtWidgets.QGroupBox("Запуск")
        run_layout = QtWidgets.QVBoxLayout(run_box)
        self.autostart = QtWidgets.QCheckBox("Запускать budi при входе в систему")
        self.autostart.setChecked(autostart_enabled())
        self.autostart.toggled.connect(self._set_autostart)
        run_layout.addWidget(self.autostart)
        root.addWidget(run_box)

        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        root.addWidget(close)
        self.refresh()

    def refresh(self):
        for name, btn in self.buttons.items():
            keys = self.accel.keys.get(name) or []
            btn.setText(key_text(keys[0]) if keys else "не назначена")
            btn.setEnabled(self.accel.ok)

    def change(self, name):
        dlg = ShortcutDialog(TITLES[name], self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted and dlg.key() is not None:
            if self.assign(name, dlg.key()):
                self.refresh()

    def clear(self, name):
        if self.accel.ok:
            self.accel.set_keys(name, [])
            self.refresh()

    def assign(self, name, key):
        """Назначить комбинацию; при конфликте спросить, забирать ли её. False — не назначено."""
        problem = key_problem(key)
        if problem:
            QtWidgets.QMessageBox.warning(self, "budi", problem)
            return False
        if not self.accel.is_free(key):
            owner = self.accel.owner(key)
            if owner and owner[0] == COMPONENT:
                if owner[1] != name:
                    self.accel.set_keys(owner[1], [])   # наше другое действие — просто освобождаем
            elif owner:
                ret = QtWidgets.QMessageBox.question(
                    self, "Комбинация занята",
                    f"«{key_text(key)}» уже используется:\n{owner[2]} — {owner[3]}\n\nПереназначить её на budi?",
                    QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                    QtWidgets.QMessageBox.StandardButton.No)
                if ret != QtWidgets.QMessageBox.StandardButton.Yes:
                    return False
                self.accel.clear_foreign(owner, [k for k in self.accel.keys_of(owner) if k != key])
        if key not in self.accel.set_keys(name, [key]):
            QtWidgets.QMessageBox.warning(self, "budi", f"Не удалось назначить «{key_text(key)}».")
            return False
        return True

    def _set_autostart(self, enabled):
        try:
            set_autostart(enabled)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "budi", f"Не удалось изменить автозапуск: {e}")
            self.autostart.blockSignals(True)
            self.autostart.setChecked(not enabled)
            self.autostart.blockSignals(False)


# --- значок в трее ----------------------------------------------------------

def make_icon(attention):
    """Иконка темы; при attention — с красной меткой в углу."""
    base = QtGui.QIcon.fromTheme(ICON_NAME)
    if base.isNull():
        base = QtGui.QIcon.fromTheme("notifications")
    icon = QtGui.QIcon()
    for size in (16, 22, 24, 32, 48, 64):
        pm = base.pixmap(QtCore.QSize(size, size))
        if pm.isNull():
            continue
        if attention:
            pm = pm.copy()
            painter = QtGui.QPainter(pm)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            r = max(3.0, size * 0.21)
            painter.setPen(QtGui.QPen(QtGui.QColor("#1b1b1b"), max(1.0, size * 0.06)))
            painter.setBrush(QtGui.QColor("#ed1515"))
            painter.drawEllipse(QtCore.QPointF(size - r * 1.15, size - r * 1.15), r, r)
            painter.end()
        icon.addPixmap(pm)
    return icon


class Tray(QtCore.QObject):
    pressed = QtCore.Signal(str)     # сигнал демона KDE приходит из GLib-цикла

    def __init__(self):
        super().__init__()
        self.accel = Accel()
        self.notifier = Notifier()
        self.windows = {}
        self.attention = False

        self.icon_normal = make_icon(False)
        self.icon_attention = make_icon(True)

        self.menu = QtWidgets.QMenu()
        self.menu.aboutToShow.connect(self._build_menu)
        self.icon = QtWidgets.QSystemTrayIcon(self.icon_normal)
        # Меню должно быть привязано к значку: тогда Plasma показывает его сама (через DBusMenu)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)

        self.server = QtNetwork.QLocalServer()
        QtNetwork.QLocalServer.removeServer(SERVER_NAME)
        self.server.listen(SERVER_NAME)
        self.server.newConnection.connect(self._command)

        self.pressed.connect(self._shortcut)
        if self.accel.ok:
            for name in TITLES:
                self.accel.register(name)
            self.accel.subscribe(lambda c, s, p, i, sig, params: self.pressed.emit(params.unpack()[1]))

        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REFRESH_SEC * 1000)
        self.refresh()

    # --- окна: у каждого вида одно окно; повторный запрос поднимает его же ---
    def show_window(self, kind, **kwargs):
        win = self.windows.get(kind)
        if win is None:
            if kind == "new":
                win = NewReminderDialog()
                win.created.connect(self._created)
            elif kind == "list":
                win = ListDialog()
                win.changed.connect(self.refresh)
            else:
                win = SettingsDialog(self.accel)
            self.windows[kind] = win
        if kind == "new":
            win.reset()
        elif kind == "list":
            win.refresh(check_id=kwargs.get("check_id"))
        else:
            win.refresh()
        if win.isMinimized():
            win.showNormal()
        win.show()
        win.raise_()
        win.activateWindow()
        debug(f"окно {kind}: показано")
        QtCore.QTimer.singleShot(1500, lambda w=win, k=kind: debug(f"окно {k}: активно={w.isActiveWindow()}"))

    def _created(self, info):
        body = info["text"] + (f"\n{info['notes']}" if info["notes"] else "")
        action = ("Удалить", lambda: self.delete_job(info["id"], info["text"])) if info["id"] else None
        self.notifier.show(f"budi: {info['when']}", body, action)
        self.refresh()

    def delete_job(self, job_id, text=""):
        run_tool("budidel", job_id)
        if text:
            self.notifier.show("budi", f"Удалено напоминание: {text}")
        self.refresh()

    def _activated(self, reason):
        R = QtWidgets.QSystemTrayIcon.ActivationReason
        if reason == R.Trigger:
            self.show_window("new")
        elif reason in (R.MiddleClick, R.DoubleClick):
            self.show_window("list")

    def _shortcut(self, action):
        if action in TITLES:
            self.show_window(action)

    def _build_menu(self):
        if self.accel.ok:       # комбинации могли смениться в системных настройках
            for name in TITLES:
                self.accel.keys[name] = self.accel.keys_now(name)
        shortcut = lambda name: "\t" + key_text(self.accel.keys[name][0]) if self.accel.keys.get(name) else ""
        jobs = load_jobs()

        menu = self.menu
        menu.clear()
        menu.addAction(TITLES["new"] + shortcut("new"), lambda: self.show_window("new"))
        menu.addAction(f"{TITLES['list']} ({len(jobs)})" + shortcut("list"), lambda: self.show_window("list"))
        menu.addSeparator()
        if not jobs:
            menu.addAction("Напоминаний нет").setEnabled(False)
        for job_id, _ts, when, text in jobs[:MENU_JOBS]:
            text = text if len(text) <= 48 else text[:47] + "…"
            row = menu.addMenu(f"{when}   ·   {text}")
            row.addAction("Удалить это напоминание", lambda _=False, j=job_id, t=text: self.delete_job(j, t))
        if len(jobs) > MENU_JOBS:
            menu.addAction(f"Ещё {len(jobs) - MENU_JOBS} — в списке").setEnabled(False)
        menu.addSeparator()
        menu.addAction("Настройки…", lambda: self.show_window("settings"))
        menu.addSeparator()
        menu.addAction("Выход", self.quit)

    def refresh(self):
        jobs = load_jobs()
        attention = bool(jobs) and int(jobs[0][1]) - int(time.time()) <= SOON_SEC
        if jobs:
            nearest = ("⚠ Скоро: " if attention else "Ближайшее: ") + f"{jobs[0][2]}\n{jobs[0][3]}"
            self.icon.setToolTip(f"budi\nНапоминаний: {len(jobs)}\n{nearest}")
        else:
            self.icon.setToolTip("budi\nНапоминаний нет")
        if attention != self.attention:      # меньше SOON_SEC до ближайшего (или просрочено)
            self.attention = attention
            self.icon.setIcon(self.icon_attention if attention else self.icon_normal)
            debug(f"значок: attention={attention}")

    def _command(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.waitForReadyRead(300)
            cmd = bytes(sock.readAll()).decode(errors="replace").strip()
            sock.disconnectFromServer()
            if cmd in WINDOWS:
                self.show_window(cmd)
            elif cmd == "quit":
                self.quit()

    def quit(self):
        try:
            if self.accel.ok:       # комбинации остаются в настройках, но не срабатывают
                for name in TITLES:
                    self.accel.set_inactive(name)
            self.server.close()
            self.icon.hide()
        except Exception as e:      # noqa: BLE001 - выйти надо при любой ошибке
            debug(f"выход: {e!r}")
        finally:
            QtWidgets.QApplication.quit()

