"""Вкладка «Сборка мода»: валидация и компиляция в ``gamedata``.

``BuildPanel`` запускает ``ProjectValidator`` и ``ModBuilder`` из SDK ``aqm``,
захватывает логи в окно сборки и предлагает каталог экспорта через проводник.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QTextCharFormat,
    QTextCursor,
    QTextOption,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from qt_studio.core.compiler import (
    build_mod_project,
    format_validation_message,
    strip_standard_squads,
    studio_log_path,
)
from qt_studio.core.models import WorkspaceProject
from qt_studio.ui.widgets.merge_panel import MergePanel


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
        "WARN": "#e5c07b",
        "ERROR": "#f14c4c",
        "CRITICAL": "#f14c4c",
        "DEBUG": "#9aa4b2",
        "OK": "#6fe3a2",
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
        self.project_path: Path | None = None
        self.last_build_dir: Path | None = None
        self.last_gamedata_dir: Path | None = None
        self.last_files: list[Path] = []
        self._last_export_dir: Path = Path.home()

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(0)

        self.splitter = QSplitter(Qt.Horizontal, self)
        self.splitter.setObjectName("buildSplitter")
        self.splitter.setChildrenCollapsible(False)
        outer.addWidget(self.splitter, 1)

        # ------------------------------------------------------------------
        # Левая колонка: настройки сборки и слияние.
        # ------------------------------------------------------------------
        self.scroll = QScrollArea(self.splitter)
        self.scroll.setObjectName("buildScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setMinimumWidth(450)
        self.splitter.addWidget(self.scroll)

        content = QWidget(self.scroll)
        content.setObjectName("buildContent")
        self.content = content
        self.scroll.setWidget(content)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(4, 4, 10, 4)
        layout.setSpacing(10)

        build_card = QFrame(content)
        build_card.setObjectName("buildCard")
        build_card.setFrameShape(QFrame.StyledPanel)
        build_layout = QVBoxLayout(build_card)
        build_layout.setContentsMargins(10, 8, 10, 8)
        build_layout.setSpacing(6)

        title = QLabel("Сборка мода (gamedata)", build_card)
        title.setObjectName("cardTitle")
        build_layout.addWidget(title)
        hint = QLabel(
            "Кнопка «Проверить проект» прогоняет все квесты через "
            "валидатор aqm и показывает ошибки в терминале справа. "
            "Кнопка «Собрать весь проект» просит папку через "
            "«Сохранить как...», собирает туда мод и создаёт "
            "подпапку gamedata. Готовую папку gamedata скопируйте в "
            "корень Anomaly 1.5.3.",
            build_card,
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        build_layout.addWidget(hint)

        config_caption = QLabel(
            "Свои конфиги (необязательно):", build_card
        )
        config_caption.setObjectName("fieldCaption")
        config_tooltip = (
            "Необязательно. По умолчанию студия использует встроенные "
            "шаблоны конфигов Anomaly 1.5.3. Укажите путь к распакованной "
            "папке configs только если используете собственные "
            "модифицированные базовые конфиги"
        )
        config_caption.setToolTip(config_tooltip)
        build_layout.addWidget(config_caption)
        vanilla_row = QHBoxLayout()
        vanilla_row.setSpacing(6)
        self.vanilla_edit = QLineEdit(build_card)
        self.vanilla_edit.setPlaceholderText(
            "По умолчанию: встроенные конфиги Anomaly 1.5.3"
        )
        self.vanilla_edit.setText("")
        self.vanilla_edit.setToolTip(config_tooltip)
        self.vanilla_browse_button = QPushButton("Обзор...", build_card)
        self.vanilla_browse_button.setToolTip(config_tooltip)
        self.vanilla_browse_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        vanilla_row.addWidget(self.vanilla_edit, 1)
        vanilla_row.addWidget(self.vanilla_browse_button)
        build_layout.addLayout(vanilla_row)
        self.vanilla_root_edit = self.vanilla_edit
        self.vanilla_root_button = self.vanilla_browse_button

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.validate_button = QPushButton("Проверить проект", build_card)
        self.build_button = QPushButton("Собрать весь проект", build_card)
        for button in (self.validate_button, self.build_button):
            button.setMinimumHeight(38)
            button.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            buttons.addWidget(button, 1)
        build_layout.addLayout(buttons)
        layout.addWidget(build_card)

        merge_card = QFrame(content)
        merge_card.setObjectName("buildCard")
        merge_card.setFrameShape(QFrame.StyledPanel)
        merge_layout = QVBoxLayout(merge_card)
        merge_layout.setContentsMargins(10, 8, 10, 8)
        merge_layout.setSpacing(6)

        merge_caption = QLabel(
            "Слияние с внешними проектами (Merge)", merge_card
        )
        merge_caption.setObjectName("cardTitle")
        merge_layout.addWidget(merge_caption)
        merge_hint = QLabel(
            "Добавьте .json рабочей зоны или готовый .py-скрипт, "
            "проверьте конфликты ID и объедините проекты в текущую "
            "рабочую зону. Подробности выводятся в терминал справа.",
            merge_card,
        )
        merge_hint.setObjectName("mutedLabel")
        merge_hint.setWordWrap(True)
        merge_layout.addWidget(merge_hint)
        self.merge_panel = MergePanel(workspace, merge_card, compact=True)
        self.merge_panel.set_log_sink(self._append_merge_log)
        merge_layout.addWidget(self.merge_panel)
        layout.addWidget(merge_card)
        layout.addStretch(1)

        # Пояснения не должны распирать карточку вправо.
        for label in content.findChildren(QLabel):
            label.setWordWrap(True)

        # ------------------------------------------------------------------
        # Правая колонка: просторный терминал проверки и сборки.
        # ------------------------------------------------------------------
        terminal = QWidget(self.splitter)
        terminal.setObjectName("buildTerminal")
        terminal_layout = QVBoxLayout(terminal)
        terminal_layout.setContentsMargins(12, 4, 4, 4)
        terminal_layout.setSpacing(8)

        log_header = QHBoxLayout()
        log_header.setSpacing(8)
        log_caption = QLabel("Терминал проверки и сборки", terminal)
        log_caption.setObjectName("cardTitle")
        self.clear_log_button = QPushButton("Очистить лог", terminal)
        self.clear_log_button.setObjectName("secondaryButton")
        self.clear_log_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        log_header.addWidget(log_caption)
        log_header.addStretch(1)
        log_header.addWidget(self.clear_log_button)
        terminal_layout.addLayout(log_header)

        self.log = QPlainTextEdit(terminal)
        self.log.setReadOnly(True)
        self.log.setObjectName("buildLog")
        self.log.setPlaceholderText(
            "Здесь появятся отчёт валидации и список собранных файлов..."
        )
        self.log.setMinimumHeight(320)
        self.log.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.log.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.log.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Expanding
        )
        log_font = QFont("Consolas", 11)
        log_font.setFamilies(
            ["Cascadia Code", "Consolas", "Courier New", "monospace"]
        )
        log_font.setStyleHint(QFont.Monospace)
        log_font.setFixedPitch(True)
        self.log.setFont(log_font)
        self._log_font = log_font
        self.log_edit = self.log
        self.log_view = self.log
        terminal_layout.addWidget(self.log, 1)
        self.splitter.addWidget(terminal)
        self.splitter.setStretchFactor(0, 45)
        self.splitter.setStretchFactor(1, 55)
        self._apply_splitter_ratio()

        self.validate_button.clicked.connect(self.run_validation)
        self.build_button.clicked.connect(
            lambda _checked=False: self.run_build()
        )
        self.vanilla_browse_button.clicked.connect(self.choose_vanilla_dir)
        self.clear_log_button.clicked.connect(self.clear_log)
        self.merge_panel.changed.connect(self._on_merge_changed)
        self.merge_panel.merged.connect(self._on_merge_changed)

    # ------------------------------------------------------------------
    # Пропорции и пути
    # ------------------------------------------------------------------

    def _apply_splitter_ratio(self) -> None:
        """Держит левую и правую колонки в пропорции 45:55."""
        if not hasattr(self, "splitter"):
            return
        total = max(self.splitter.width(), self.width(), 1)
        left = max(450, int(total * 0.45))
        left = min(left, total)
        self.splitter.setSizes([left, max(0, total - left)])

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self._apply_splitter_ratio()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._apply_splitter_ratio()

    def default_output_path(self) -> str:
        """Нейтральная стартовая папка для диалога «Сохранить как...»."""
        return str(self._last_export_dir)

    def default_vanilla_root(self) -> str:
        """Возвращает пустую строку: SDK сам использует встроенные конфиги."""
        return ""

    # ------------------------------------------------------------------
    # Слияние
    # ------------------------------------------------------------------

    def _append_merge_log(self, level: str, message: str) -> None:
        """Пишет сообщение Merge в единый терминальный журнал сборки."""
        self._append(message, level=level)

    def _on_merge_changed(self, *_args) -> None:
        """После слияния сообщает окну о новом состоянии проекта."""
        self.workspace_changed.emit()

    def set_workspace(
        self,
        workspace: WorkspaceProject,
        project_path: str | Path | None = None,
    ) -> None:
        """Переключает панель на новую рабочую зону и путь проекта."""
        self.workspace = workspace
        self.project_path = (
            Path(project_path) if project_path is not None else None
        )
        self.merge_panel.set_workspace(workspace)

    def set_project_path(self, project_path: str | Path | None) -> None:
        """Запоминает актуальный путь проекта для страницы сборки."""
        self.project_path = (
            Path(project_path) if project_path is not None else None
        )

    def choose_export_dir(self) -> Path | None:
        """Диалог «Сохранить как...»; ``None`` при отмене пользователем."""
        selected = QFileDialog.getExistingDirectory(
            self,
            "Выберите папку для сборки мода",
            str(self._last_export_dir),
        )
        if not selected:
            return None
        self._last_export_dir = Path(selected)
        return self._last_export_dir

    def choose_vanilla_dir(self) -> None:
        """Диалог выбора папки распакованных конфигов."""
        selected = QFileDialog.getExistingDirectory(
            self, "Папка распакованных конфигов", self.vanilla_edit.text()
        )
        if selected:
            self.vanilla_edit.setText(selected)

    @contextmanager
    def capture_logs(self) -> Iterator[None]:
        """Пишет логи студии в ``qt_studio/logs/studio.log`` и в терминал."""
        handler = _BuildLogHandler(self)
        root = logging.getLogger()
        aqm_logger = logging.getLogger("aqm")
        old_root_level = root.level
        old_aqm_level = aqm_logger.level
        if root.level == logging.NOTSET or root.level > logging.INFO:
            root.setLevel(logging.INFO)
        if aqm_logger.level == logging.NOTSET or aqm_logger.level > logging.INFO:
            aqm_logger.setLevel(logging.INFO)

        file_handler = logging.FileHandler(
            studio_log_path(), encoding="utf-8"
        )
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s: %(message)s"
            )
        )
        detached: list[tuple[logging.Logger, logging.Handler]] = []
        for logger in (root, aqm_logger):
            for existing in list(logger.handlers):
                if not isinstance(existing, logging.FileHandler):
                    continue
                if Path(existing.baseFilename).name != "app.log":
                    continue
                logger.removeHandler(existing)
                detached.append((logger, existing))

        root.addHandler(handler)
        root.addHandler(file_handler)
        try:
            yield
        finally:
            root.removeHandler(file_handler)
            file_handler.close()
            root.removeHandler(handler)
            for logger, existing in detached:
                logger.addHandler(existing)
            root.setLevel(old_root_level)
            aqm_logger.setLevel(old_aqm_level)
            handler.close()

    _LEVEL_TOKENS = (
        ("[CRITICAL]", "CRITICAL"),
        ("[WARNING]", "WARNING"),
        ("[WARN]", "WARNING"),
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
        raw = format_validation_message(self.workspace, str(text))
        if level is None:
            for token, name in self._LEVEL_TOKENS:
                if raw.startswith(token):
                    level = name
                    raw = raw[len(token):].lstrip()
                    break
            else:
                lowered = raw.casefold()
                if "успешно" in lowered:
                    level = "OK"
                elif "ошибк" in lowered:
                    level = "ERROR"
                elif "предупрежд" in lowered or "warning" in lowered:
                    level = "WARNING"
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
                        "Подробности в qt_studio/logs/studio.log.",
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

    def _target_dir(self, target: Path | None = None) -> Path:
        target = Path(target or self._last_export_dir).expanduser()
        target.mkdir(parents=True, exist_ok=True)
        return target

    def run_build(
        self, export_dir: str | Path | None = None
    ) -> bool:
        """Компилирует проект в папку, выбранную через «Сохранить как...»."""
        self.build_started.emit()
        self.clear_log()
        self.last_build_dir = None
        self.last_gamedata_dir = None
        self.last_files = []
        if isinstance(export_dir, bool):
            export_dir = None
        if export_dir is not None:
            selected: Path | None = Path(export_dir)
        else:
            selected = self.choose_export_dir()
        if selected is None:
            self._append("[INFO] Сборка отменена пользователем.")
            return False
        self._last_export_dir = Path(selected).expanduser()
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

    def _compile_project(self, project) -> bool:
        """Выполняет сборку готового ``ModProject`` в ``gamedata``."""
        project = strip_standard_squads(project)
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
