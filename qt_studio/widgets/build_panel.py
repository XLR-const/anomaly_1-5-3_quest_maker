"""Вкладка «Сборка мода»: валидация и компиляция в ``gamedata``."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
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

from qt_studio.compiler import build_mod_project
from qt_studio.models import WorkspaceProject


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


class BuildPanel(QWidget):
    """Проверка проекта и сборка установочной ``gamedata``."""

    build_started = Signal()

    def __init__(
        self, workspace: WorkspaceProject, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.last_build_dir: Path | None = None
        self.last_gamedata_dir: Path | None = None
        self.last_files: list[Path] = []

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

        output_row = QHBoxLayout()
        output_row.setSpacing(6)
        output_row.addWidget(QLabel("Папка вывода", self))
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

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.validate_button = QPushButton("Проверить", self)
        self.build_button = QPushButton("Собрать мод", self)
        for button in (self.validate_button, self.build_button):
            button.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            buttons.addWidget(button, 1)
        layout.addLayout(buttons)

        self.log = QTextEdit(self)
        self.log.setReadOnly(True)
        self.log.setObjectName("codeEditor")
        self.log.setPlaceholderText("Журнал проверки и сборки...")
        self.log_edit = self.log
        self.log_view = self.log
        self.output_path_edit = self.output_edit
        layout.addWidget(self.log, 1)

        self.validate_button.clicked.connect(self.run_validation)
        self.build_button.clicked.connect(self.run_build)
        self.browse_button.clicked.connect(self.choose_output_dir)

    # ------------------------------------------------------------------
    # Пути и журнал
    # ------------------------------------------------------------------

    def default_output_path(self) -> str:
        """Папка вывода по умолчанию: ``output/<workspace_name>``."""
        name = (self.workspace.workspace_name or "mod").strip() or "mod"
        return str(Path("output") / name)

    def choose_output_dir(self) -> None:
        """Диалог выбора папки вывода."""
        selected = QFileDialog.getExistingDirectory(
            self, "Папка вывода сборки", self.output_edit.text()
        )
        if selected:
            self.output_edit.setText(selected)

    def _append(self, text: str, color: str | None = None) -> None:
        """Дописывает строку в журнал (с опциональным цветом)."""
        escaped = html.escape(text).replace("\n", "<br>")
        if color:
            self.log.append(
                f'<span style="color:{color};">{escaped}</span>'
            )
        else:
            self.log.append(escaped)

    def clear_log(self) -> None:
        """Очищает журнал."""
        self.log.clear()

    # ------------------------------------------------------------------
    # Валидация
    # ------------------------------------------------------------------

    def run_validation(self) -> bool:
        """Собирает ModProject и запускает валидатор ``aqm``."""
        self.clear_log()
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
        """Компилирует проект в выбранную папку через ``ModBuilder``."""
        self.build_started.emit()
        self.clear_log()
        self.last_build_dir = None
        self.last_gamedata_dir = None
        self.last_files = []
        try:
            project = build_mod_project(self.workspace)
        except Exception as exc:  # noqa: BLE001
            self._append(
                f"[ERROR] Не удалось собрать ModProject: "
                f"{type(exc).__name__}: {exc}",
                "#ff7b86",
            )
            return False

        output_dir = self._target_dir()
        output_root = output_dir.parent
        try:
            from aqm.compiler.builder import ModBuilder

            builder = ModBuilder(
                output_dir=output_root,
                vanilla_root=None,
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
