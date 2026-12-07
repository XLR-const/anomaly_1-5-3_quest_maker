"""Вкладка «Сборка мода»: валидация и компиляция в ``gamedata``."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from qt_studio.compiler import build_mod_project, build_single_item_mod_project
from qt_studio.models import WorkspaceProject
from qt_studio.widgets.merge_panel import MergePanel


def _validator():
    """Возвращает доступный валидатор ``aqm`` и его режим вызова.

    В установленном SDK класс называется ``ProjectValidator`` и имеет метод
    ``validate_project``; в новых сборках встречается фасад ``ModValidator``
    с методом ``validate``. Поддерживаются оба варианта.
    """
    from aqm.core.validator import ProjectValidator

    try:
        import aqm

        candidate = getattr(aqm, "ModValidator", None)
        if isinstance(candidate, type):
            return candidate, "validate"
    except Exception:  # noqa: BLE001
        pass
    return ProjectValidator, "validate_project"


class _BuildLogHandler(logging.Handler):
    """Пишет сообщения компилятора прямо в окно логов панели «Сборка»."""

    COLORS = {
        "INFO": "#9cdcfe",
        "WARNING": "#e5c07b",
        "ERROR": "#f14c4c",
        "CRITICAL": "#f14c4c",
        "DEBUG": "#9aa4b2",
        "OK": "#4ec9b0",
    }

    def __init__(self, panel: "BuildPanel") -> None:
        super().__init__(level=logging.INFO)
        self._panel = panel

    def emit(self, record: logging.LogRecord) -> None:
        """Форматирует запись и передаёт её в QTextEdit панели."""
        try:
            message = record.getMessage()
            if record.exc_info:
                formatter = logging.Formatter()
                message = (
                    f"{message}\n"
                    f"{formatter.formatException(record.exc_info)}"
                )
            self._panel._append(
                message,
                self.COLORS.get(record.levelname),
                level=record.levelname,
            )
        except Exception:  # noqa: BLE001 - логирование не должно ломать сборку
            self.handleError(record)


class BuildPanel(QWidget):
    """Проверка проекта и сборка установочной ``gamedata``."""

    build_started = Signal()
    workspace_changed = Signal()

    def __init__(
        self, workspace: WorkspaceProject, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.last_build_dir: Path | None = None
        self.last_gamedata_dir: Path | None = None
        self.last_files: list[Path] = []
        self.last_single_project = None
        self.last_single_kind: str | None = None
        self.last_single_index: int | None = None
        self.last_visited: tuple[str, int] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("Сборка мода", self)
        title.setObjectName("cardTitle")
        layout.addWidget(title)
        hint = QLabel(
            "Сначала проверьте проект, затем соберите его в папку gamedata. "
            "Сборка выполняется ядром aqm.",
            self,
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        whole_caption = QLabel("Сборка всего проекта", self)
        whole_caption.setObjectName("fieldCaption")
        layout.addWidget(whole_caption)

        layout.addWidget(QLabel("Папка вывода:", self))
        output_row = QHBoxLayout()
        output_row.setSpacing(6)
        self.output_edit = QLineEdit(self)
        self.output_edit.setText(self.default_output_path())
        self.browse_button = QPushButton("Папка...", self)
        self.browse_button.setToolTip("Выбрать папку вывода")
        self.browse_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(self.browse_button)
        layout.addLayout(output_row)

        layout.addWidget(QLabel("Свои конфиги (необязательно):", self))
        vanilla_row = QHBoxLayout()
        vanilla_row.setSpacing(6)
        self.vanilla_edit = QLineEdit(self)
        self.vanilla_edit.setPlaceholderText(
            "Используются встроенные конфиги Anomaly 1.5.3 "
            "(свой путь — только для GAMMA/EFP/модпаков)"
        )
        self.vanilla_edit.setText("")
        self.vanilla_browse_button = QPushButton("Обзор...", self)
        self.vanilla_browse_button.setToolTip(
            "Выбрать папку распакованных конфигов"
        )
        self.vanilla_browse_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        vanilla_row.addWidget(self.vanilla_edit, 1)
        vanilla_row.addWidget(self.vanilla_browse_button)
        layout.addLayout(vanilla_row)
        self.vanilla_root_edit = self.vanilla_edit
        self.vanilla_root_button = self.vanilla_browse_button

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.validate_button = QPushButton("Проверить", self)
        self.build_button = QPushButton("Собрать весь проект", self)
        for button in (self.validate_button, self.build_button):
            button.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            buttons.addWidget(button, 1)
        layout.addLayout(buttons)

        single_caption = QLabel(
            "Выборочная сборка (отдельный квест / СД)", self
        )
        single_caption.setObjectName("fieldCaption")
        layout.addWidget(single_caption)
        self.single_combo = QComboBox(self)
        self.single_combo.setToolTip(
            "Последний посещённый квест или свободный диалог выбирается "
            "автоматически; можно выбрать вручную."
        )
        layout.addWidget(self.single_combo)
        self.single_build_button = QPushButton("Собрать выбранное", self)
        self.single_build_button.setObjectName("accentButton")
        self.single_build_button.setSizePolicy(
            QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
        )
        layout.addWidget(self.single_build_button)

        merge_caption = QLabel(
            "Слияние с внешними проектами (Merge)", self
        )
        merge_caption.setObjectName("fieldCaption")
        layout.addWidget(merge_caption)
        self.merge_panel = MergePanel(workspace, self, compact=True)
        self.merge_panel.set_log_sink(self._append_merge_log)
        layout.addWidget(self.merge_panel)

        log_header = QHBoxLayout()
        log_header.setSpacing(6)
        log_caption = QLabel("Журнал сборки", self)
        log_caption.setObjectName("fieldCaption")
        self.clear_log_button = QPushButton("Очистить лог", self)
        self.clear_log_button.setObjectName("secondaryButton")
        self.clear_log_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        log_header.addWidget(log_caption)
        log_header.addStretch(1)
        log_header.addWidget(self.clear_log_button)
        layout.addLayout(log_header)

        self.log = QTextEdit(self)
        self.log.setReadOnly(True)
        self.log.setObjectName("buildLog")
        self.log.setPlaceholderText("Журнал проверки и сборки...")
        self.log.setStyleSheet(
            "QTextEdit#buildLog {"
            " background-color: #18181b;"
            " color: #d4d4d4;"
            " border: 1px solid #2b2b31;"
            " border-radius: 6px;"
            " padding: 8px;"
            " selection-background-color: #264f78;"
            "}"
        )
        log_font = QFont("Consolas", 10)
        log_font.setFamilies(
            ["Cascadia Code", "Consolas", "Courier New", "monospace"]
        )
        log_font.setStyleHint(QFont.Monospace)
        log_font.setFixedPitch(True)
        self.log.setFont(log_font)
        self._log_font = log_font
        self.log_edit = self.log
        self.log_view = self.log
        self.output_path_edit = self.output_edit
        layout.addWidget(self.log, 1)

        self.validate_button.clicked.connect(self.run_validation)
        self.build_button.clicked.connect(self.run_build)
        self.browse_button.clicked.connect(self.choose_output_dir)
        self.vanilla_browse_button.clicked.connect(self.choose_vanilla_dir)
        self.clear_log_button.clicked.connect(self.clear_log)
        self.single_build_button.clicked.connect(self.run_single_build)
        self.single_combo.currentIndexChanged.connect(
            self._on_single_combo_changed
        )
        self.merge_panel.changed.connect(self._on_merge_changed)
        self.merge_panel.merged.connect(self._on_merge_changed)
        self.refresh_single_items()

    # ------------------------------------------------------------------
    # Пути и журнал
    # ------------------------------------------------------------------

    def default_output_path(self) -> str:
        """Папка вывода по умолчанию: ``output/<workspace_name>``."""
        name = (self.workspace.workspace_name or "mod").strip() or "mod"
        return str(Path("output") / name)

    def default_vanilla_root(self) -> str:
        """Возвращает пустую строку: SDK сам использует встроенные конфиги."""
        return ""

    # ------------------------------------------------------------------
    # Выборочная сборка и слияние
    # ------------------------------------------------------------------

    def _append_merge_log(self, level: str, message: str) -> None:
        """Пишет сообщение Merge в единый терминальный журнал сборки."""
        self._append(message, level=level)

    def _on_merge_changed(self, *_args) -> None:
        """После слияния обновляет список элементов и сообщает окну."""
        self.refresh_single_items()
        self.workspace_changed.emit()

    def set_workspace(self, workspace: WorkspaceProject) -> None:
        """Переключает панель на новую рабочую зону."""
        self.workspace = workspace
        self.merge_panel.set_workspace(workspace)
        self.output_edit.setText(self.default_output_path())
        self.refresh_single_items()

    def _single_entries(self) -> list[tuple[str, str, int]]:
        """Возвращает подписи и индексы всех квестов и свободных диалогов."""
        entries: list[tuple[str, str, int]] = []
        for index, quest in enumerate(self.workspace.quests):
            title = (quest.title_ru or "").strip() or quest.id or "Без названия"
            entries.append((f"[Квест] {title}", "quest", index))
        for index, dialog in enumerate(self.workspace.free_dialogs or []):
            name = (getattr(dialog, "task_title_ru", "") or "").strip()
            if not name:
                name = "Свободный диалог"
            entries.append((f"[СД] {dialog.id} / {name}", "free_dialog", index))
        return entries

    def refresh_single_items(
        self, selected: tuple[str, int] | None = None
    ) -> None:
        """Пересобирает выпадающий список, сохраняя последний выбор."""
        target = selected or self.last_visited
        entries = self._single_entries()
        self.single_combo.blockSignals(True)
        try:
            self.single_combo.clear()
            for label, kind, index in entries:
                self.single_combo.addItem(label, (kind, index))
            position = -1
            if target is not None:
                for row in range(self.single_combo.count()):
                    if self.single_combo.itemData(row) == target:
                        position = row
                        break
            if position < 0 and self.single_combo.count():
                position = 0
            if position >= 0:
                self.single_combo.setCurrentIndex(position)
                self.last_visited = self.single_combo.itemData(position)
        finally:
            self.single_combo.blockSignals(False)

    def set_selected_item(self, kind: str, index: int) -> None:
        """Программно выбирает квест/СД (последний посещённый)."""
        target = (kind, index)
        self.last_visited = target
        for row in range(self.single_combo.count()):
            if self.single_combo.itemData(row) == target:
                self.single_combo.blockSignals(True)
                try:
                    self.single_combo.setCurrentIndex(row)
                finally:
                    self.single_combo.blockSignals(False)
                return

    def current_selection(self) -> tuple[str, int] | None:
        """Текущий выбранный элемент ``(kind, index)``."""
        data = self.single_combo.currentData()
        if isinstance(data, (tuple, list)) and len(data) == 2:
            return (str(data[0]), int(data[1]))
        return None

    def _on_single_combo_changed(self, _index: int) -> None:
        data = self.current_selection()
        if data is not None:
            self.last_visited = data

    def choose_output_dir(self) -> None:
        """Диалог выбора папки вывода."""
        selected = QFileDialog.getExistingDirectory(
            self, "Папка вывода сборки", self.output_edit.text()
        )
        if selected:
            self.output_edit.setText(selected)

    def choose_vanilla_dir(self) -> None:
        """Диалог выбора папки распакованных конфигов."""
        selected = QFileDialog.getExistingDirectory(
            self, "Папка распакованных конфигов", self.vanilla_edit.text()
        )
        if selected:
            self.vanilla_edit.setText(selected)

    @contextmanager
    def capture_logs(self) -> Iterator[None]:
        """Ловит ``INFO``/``WARNING``/``ERROR`` корневого логгера в журнал."""
        handler = _BuildLogHandler(self)
        root = logging.getLogger()
        aqm_logger = logging.getLogger("aqm")
        old_root_level = root.level
        old_aqm_level = aqm_logger.level
        if root.level == logging.NOTSET or root.level > logging.INFO:
            root.setLevel(logging.INFO)
        if aqm_logger.level == logging.NOTSET or aqm_logger.level > logging.INFO:
            aqm_logger.setLevel(logging.INFO)
        root.addHandler(handler)
        try:
            yield
        finally:
            root.removeHandler(handler)
            root.setLevel(old_root_level)
            aqm_logger.setLevel(old_aqm_level)
            handler.close()

    _LEVEL_TOKENS = (
        ("[CRITICAL]", "CRITICAL"),
        ("[WARNING]", "WARNING"),
        ("[ERROR]", "ERROR"),
        ("[DEBUG]", "DEBUG"),
        ("[INFO]", "INFO"),
        ("[OK]", "OK"),
    )

    def _append(
        self,
        text: str,
        color: str | None = None,
        level: str | None = None,
    ) -> None:
        """Дописывает plain-text строку в журнал в стиле терминала VS Code."""
        raw = str(text)
        if level is None:
            for token, name in self._LEVEL_TOKENS:
                if raw.startswith(token):
                    level = name
                    raw = raw[len(token):].lstrip()
                    break
        level = (level or "INFO").upper()
        if level == "WARN":
            level = "WARNING"
        color = color or _BuildLogHandler.COLORS.get(level, "#d4d4d4")
        stamp = datetime.now().strftime("%H:%M:%S")
        display = "[OK]" if level == "OK" else level
        prefix = f"[{stamp}] {display} "

        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        fmt.setFont(self._log_font)
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.log.setTextCursor(cursor)
        self.log.setCurrentCharFormat(fmt)
        for index, line in enumerate(raw.splitlines() or [""]):
            if index == 0:
                self.log.insertPlainText(f"{prefix}{line}\n")
            else:
                self.log.insertPlainText(f"{' ' * len(prefix)}{line}\n")

    def clear_log(self) -> None:
        """Очищает журнал."""
        self.log.clear()

    # ------------------------------------------------------------------
    # Валидация
    # ------------------------------------------------------------------

    def run_validation(self) -> bool:
        """Собирает ModProject и запускает валидатор ``aqm``."""
        self.clear_log()
        with self.capture_logs():
            try:
                project = build_mod_project(self.workspace)
            except Exception as exc:  # noqa: BLE001 - ошибки показываем в лог
                self._append(
                    f"[ERROR] Не удалось собрать ModProject: "
                    f"{type(exc).__name__}: {exc}",
                    "#ff7b86",
                )
                return False

            try:
                validator_cls, method_name = _validator()
                try:
                    validator = validator_cls(None)  # type: ignore[arg-type]
                except TypeError:
                    validator = validator_cls()
                method = getattr(validator, method_name)
                result = method(project)
            except Exception as exc:  # noqa: BLE001
                self._append(
                    f"[ERROR] Валидатор недоступен: "
                    f"{type(exc).__name__}: {exc}",
                    "#ff7b86",
                )
                return False

            if isinstance(result, bool):
                if result:
                    self._append("[OK] Ошибок не обнаружено", "#6fe3a2")
                else:
                    self._append(
                        "[ERROR] Валидатор нашёл ошибки. "
                        "Подробности в logs/app.log.",
                        "#ff7b86",
                    )
                return result

            errors = list(getattr(result, "errors", []) or [])
            warnings = list(getattr(result, "warnings", []) or [])
            for issue in errors:
                self._append(
                    f"[ERROR] {getattr(issue, 'code', '')}: "
                    f"{getattr(issue, 'message', issue)}",
                    "#ff7b86",
                )
            for issue in warnings:
                self._append(
                    f"[WARNING] {getattr(issue, 'code', '')}: "
                    f"{getattr(issue, 'message', issue)}",
                    "#f4c66a",
                )
            if errors:
                self._append(f"[ERROR] Ошибок: {len(errors)}", "#ff7b86")
                return False
            self._append("[OK] Ошибок не обнаружено", "#6fe3a2")
            return True

    # ------------------------------------------------------------------
    # Сборка
    # ------------------------------------------------------------------

    def _target_dir(self) -> Path:
        raw = self.output_edit.text().strip() or self.default_output_path()
        target = Path(raw)
        target.mkdir(parents=True, exist_ok=True)
        return target

    def run_build(self) -> bool:
        """Компилирует весь проект в выбранную папку через ``ModBuilder``."""
        self.build_started.emit()
        self.clear_log()
        self.last_build_dir = None
        self.last_gamedata_dir = None
        self.last_files = []
        with self.capture_logs():
            try:
                project = build_mod_project(self.workspace)
            except Exception as exc:  # noqa: BLE001
                self._append(
                    f"[ERROR] Не удалось собрать ModProject: "
                    f"{type(exc).__name__}: {exc}",
                    "#ff7b86",
                )
                return False
            return self._compile_project(project)

    def run_single_build(self) -> bool:
        """Собирает в ``gamedata`` только выбранный квест или СД."""
        selection = self.current_selection()
        if selection is None:
            self._append(
                "[ERROR] Не выбран квест или свободный диалог",
                "#ff7b86",
            )
            return False
        kind, index = selection
        self.build_started.emit()
        self.clear_log()
        self.last_build_dir = None
        self.last_gamedata_dir = None
        self.last_files = []
        self.last_single_project = None
        self.last_single_kind = kind
        self.last_single_index = index
        with self.capture_logs():
            try:
                project = build_single_item_mod_project(
                    self.workspace, kind, index
                )
            except Exception as exc:  # noqa: BLE001
                self._append(
                    f"[ERROR] Не удалось собрать выбранный элемент: "
                    f"{type(exc).__name__}: {exc}",
                    "#ff7b86",
                )
                return False
            self.last_single_project = project
            label = "квест" if kind == "quest" else "свободный диалог"
            self._append(f"[INFO] Выборочная сборка: {label} #{index}")
            return self._compile_project(project)

    def _compile_project(self, project) -> bool:
        """Выполняет сборку готового ``ModProject`` в ``gamedata``."""
        output_dir = self._target_dir()
        output_root = output_dir.parent
        vanilla_text = self.vanilla_edit.text().strip()
        vanilla_root = (
            Path(vanilla_text).expanduser().resolve()
            if vanilla_text
            else None
        )
        try:
            from aqm.compiler.builder import ModBuilder

            builder = ModBuilder(
                output_dir=output_root,
                vanilla_root=vanilla_root,
            )
            try:
                success = builder.build_project(project, validate=False)
            finally:
                builder.close()
        except Exception as exc:  # noqa: BLE001
            self._append(
                f"[ERROR] Сборка не удалась: {type(exc).__name__}: {exc}",
                "#ff7b86",
            )
            return False

        if not success:
            self._append(
                "[ERROR] Сборка не удалась. Подробности в logs/app.log.",
                "#ff7b86",
            )
            return False

        gamedata_candidates = [
            path for path in output_root.rglob("gamedata") if path.is_dir()
        ]
        if not gamedata_candidates:
            self._append(
                f"[ERROR] Папка gamedata не создана в {output_dir}",
                "#ff7b86",
            )
            return False

        newest = max(
            gamedata_candidates,
            key=lambda path: path.stat().st_mtime,
        )
        built_project_dir = newest.parent
        if built_project_dir.resolve() != output_dir.resolve():
            import shutil

            output_dir.mkdir(parents=True, exist_ok=True)
            for item in list(built_project_dir.iterdir()):
                destination = output_dir / item.name
                if destination.exists():
                    if destination.is_dir():
                        shutil.rmtree(destination)
                    else:
                        destination.unlink()
                shutil.move(str(item), str(destination))
            built_project_dir.rmdir()

        gamedata = output_dir / "gamedata"
        self.last_gamedata_dir = gamedata
        self.last_build_dir = gamedata.parent
        self.last_files = sorted(
            path for path in gamedata.rglob("*") if path.is_file()
        )
        self._append(f"[OK] Сборка завершена: {gamedata}", "#6fe3a2")
        for path in self.last_files:
            self._append(f"  {path.relative_to(gamedata)}")
        return True

    # Совместимые псевдонимы.
    def validate(self) -> bool:
        """Псевдоним :meth:`run_validation`."""
        return self.run_validation()

    def build(self) -> bool:
        """Псевдоним :meth:`run_build`."""
        return self.run_build()

    validate_clicked = run_validation
    build_clicked = run_build


__all__ = ["BuildPanel"]
