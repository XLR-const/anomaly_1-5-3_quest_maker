"""Вкладка «Слияние (Merge)»: проверка совместимости и вливание проектов.

``MergePanel`` загружает несколько ``.json``/``.py`` проектов, проверяет
конфликты ID и ``MergeValidator`` из ``aqm.validation``, затем добавляет
уникальные квесты, палитру и кастомные сущности в текущую рабочую зону.
"""

from __future__ import annotations

import copy
import time
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt

from aqm.core.models import ModProject
from aqm.validation import MergeValidator, ValidationReport

from qt_studio.core.compiler import build_mod_project
from qt_studio.core.importer import import_python_script
from qt_studio.core.io_project import get_default_projects_dir, load_workspace_json
from qt_studio.core.models import WorkspaceProject, make_identifier


class MergePanel(QWidget):
    """Список проектов, проверка конфликтов и слияние в рабочую зону."""

    changed = Signal()
    merged = Signal(int)

    def __init__(
        self,
        workspace: WorkspaceProject,
        parent: QWidget | None = None,
        compact: bool = False,
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.files: list[str] = []
        self.compact = compact
        self._log_sink = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        if not compact:
            root.setContentsMargins(0, 6, 0, 0)
            title = QLabel("Слияние проектов (Merge)", self)
            title.setObjectName("cardTitle")
            hint = QLabel(
                "Добавьте .json рабочей зоны или готовый .py-скрипт и "
                "проверьте конфликты ID перед объединением.",
                self,
            )
            hint.setObjectName("mutedLabel")
            root.addWidget(title)
            root.addWidget(hint)

            splitter = QSplitter(Qt.Horizontal, self)
            splitter.setChildrenCollapsible(False)
            root.addWidget(splitter, 1)

            left = QWidget(self)
            left_layout = QVBoxLayout(left)
            left_layout.setContentsMargins(0, 0, 8, 0)
            left_layout.setSpacing(7)
            self.files_list = QListWidget(left)
            self.files_list.setObjectName("mergeFilesList")
            left_layout.addWidget(self.files_list, 1)
            self._build_file_controls(left_layout)
            splitter.addWidget(left)

            right = QWidget(self)
            right_layout = QVBoxLayout(right)
            right_layout.setContentsMargins(0, 0, 0, 0)
            right_layout.setSpacing(7)
            self._build_action_controls(right_layout)
            self.log = QPlainTextEdit(right)
            self.log.setObjectName("mergeLog")
            self.log.setReadOnly(True)
            self.log.setLineWrapMode(QPlainTextEdit.NoWrap)
            right_layout.addWidget(self.log, 1)
            splitter.addWidget(right)
            splitter.setStretchFactor(0, 0)
            splitter.setStretchFactor(1, 1)
        else:
            self.files_list = QListWidget(self)
            self.files_list.setObjectName("mergeFilesList")
            self.files_list.setMinimumHeight(56)
            self.files_list.setMaximumHeight(68)
            root.addWidget(self.files_list)
            self._build_file_controls(root)
            self._build_action_controls(root)
            # Скрытый лог сохраняет совместимость API; сообщения уходят
            # в единый журнал панели «Сборка» через ``set_log_sink``.
            self.log = QPlainTextEdit(self)
            self.log.setObjectName("mergeLog")
            self.log.setReadOnly(True)
            self.log.setVisible(False)
            root.addWidget(self.log)

        self.add_file_button.clicked.connect(self.add_files_dialog)
        self.remove_file_button.clicked.connect(self.remove_selected_file)
        self.check_button.clicked.connect(self.check_compatibility)
        self.merge_button.clicked.connect(self.merge_into_workspace)
        self.set_log_sink(self._log_sink)
        self._log("INFO", "Готово к слиянию проектов.")

    def _build_file_controls(self, layout) -> None:
        """Список файлов, авто-префикс и кнопки добавления/удаления."""
        self.files_list.setObjectName("mergeFilesList")
        self.files_list.setMinimumHeight(56)
        self.files_list.setMaximumHeight(68)

        self.auto_prefix_check = QCheckBox(
            "Авто-префикс при конфликте ID", self
        )
        self.auto_prefix_check.setChecked(True)
        layout.addWidget(self.auto_prefix_check)

        file_buttons = QHBoxLayout()
        file_buttons.setSpacing(5)
        self.add_file_button = QPushButton("+ Добавить файл...", self)
        self.add_file_button.setObjectName("secondaryButton")
        self.remove_file_button = QPushButton("Удалить", self)
        self.remove_file_button.setObjectName("dangerButton")
        for button in (self.add_file_button, self.remove_file_button):
            button.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            file_buttons.addWidget(button)
        layout.addLayout(file_buttons)

    def _build_action_controls(self, layout) -> None:
        """Кнопки проверки совместимости и слияния."""
        actions = QHBoxLayout()
        actions.setSpacing(5)
        self.check_button = QPushButton("Проверить совместимость", self)
        self.check_button.setObjectName("secondaryButton")
        self.merge_button = QPushButton("Объединить в текущий проект", self)
        self.merge_button.setObjectName("accentButton")
        for button in (self.check_button, self.merge_button):
            button.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            actions.addWidget(button)
        layout.addLayout(actions)

    def set_log_sink(self, sink) -> None:
        """Направляет сообщения слияния во внешний журнал."""
        self._log_sink = sink

    # ------------------------------------------------------------------
    # Файлы
    # ------------------------------------------------------------------

    def set_workspace(self, workspace: WorkspaceProject) -> None:
        """Подключает новую рабочую зону."""
        self.workspace = workspace

    def add_files_dialog(self) -> None:
        """Открывает диалог выбора .json/.py файлов."""
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Добавить проекты для слияния",
            str(get_default_projects_dir()),
            "Проекты (*.json *.py);;JSON (*.json);;Python (*.py)",
        )
        for path in paths:
            self.add_file(path)

    def add_file(self, path: str | Path) -> bool:
        """Добавляет путь к проекту в список слияния."""
        target = Path(path).resolve()
        if not target.is_file():
            self._log("ERROR", f"Файл не найден: {target}")
            return False
        if target.suffix.lower() not in {".json", ".py"}:
            self._log("ERROR", f"Неподдерживаемый формат: {target.suffix}")
            return False
        text = str(target)
        if text in self.files:
            return False
        self.files.append(text)
        self.files_list.addItem(text)
        self._log("INFO", f"Добавлен файл: {target.name}")
        return True

    def remove_selected_file(self) -> bool:
        """Удаляет выбранный файл из списка слияния."""
        row = self.files_list.currentRow()
        if not 0 <= row < len(self.files):
            return False
        self.files.pop(row)
        self.files_list.takeItem(row)
        return True

    def clear_log(self) -> None:
        """Очищает терминальный лог."""
        self.log.clear()

    def _log(self, level: str, message: str) -> None:
        """Пишет строку в лог в стиле VS Code (или во внешний журнал)."""
        if self._log_sink is not None:
            self._log_sink(level, message)
            return
        stamp = time.strftime("%H:%M:%S")
        self.log.appendPlainText(f"[{stamp}] {level} {message}")

    # ------------------------------------------------------------------
    # Загрузка проектов
    # ------------------------------------------------------------------

    def _load_workspace(self, path: str | Path) -> WorkspaceProject:
        """Загружает рабочую зону из .json или .py."""
        source = Path(path)
        if source.suffix.lower() == ".py":
            return import_python_script(source)
        return load_workspace_json(source)

    def load_projects(self) -> list[WorkspaceProject]:
        """Загружает все выбранные файлы в черновики рабочей зоны."""
        result: list[WorkspaceProject] = []
        for path in self.files:
            try:
                result.append(self._load_workspace(path))
            except Exception as exc:  # noqa: BLE001 - показываем в логе
                self._log(
                    "ERROR",
                    f"{Path(path).name}: {type(exc).__name__}: {exc}",
                )
        return result

    # ------------------------------------------------------------------
    # Проверка совместимости
    # ------------------------------------------------------------------

    def compatibility_report(
        self, include_current: bool = True
    ) -> ValidationReport:
        """Прогоняет выбранные проекты через ``MergeValidator``."""
        report = ValidationReport()
        chapters: list[ModProject] = []
        if include_current:
            chapters.append(build_mod_project(self.workspace))
        for source in self.load_projects():
            try:
                chapters.append(build_mod_project(source))
            except Exception as exc:  # noqa: BLE001
                self._log(
                    "ERROR",
                    f"Компиляция проекта: {type(exc).__name__}: {exc}",
                )
        if len(chapters) < 2:
            self._log(
                "WARNING",
                "Нужны минимум два проекта для проверки конфликтов.",
            )
            return report

        MergeValidator(report).validate_chapters(chapters)
        self._check_raw_conflicts(chapters)

        if not report.issues:
            self._log("OK", "Конфликтов ID не обнаружено.")
        else:
            self._log(
                "WARNING",
                f"Найдено замечаний совместимости: {len(report.issues)}.",
            )
        for issue in report.issues:
            level = str(issue.severity).split(".")[-1]
            marker = "КОНФЛИКТ " if issue.code.startswith("MERGE-") else ""
            self._log(
                level,
                f"{marker}{issue.code} {issue.target_id}: {issue.message}",
            )
        return report

    def _check_raw_conflicts(self, chapters: list[ModProject]) -> None:
        """Дополнительно сообщает о пересечениях инфопоршней и story_id."""
        info_owners: dict[str, set[int]] = {}
        for index, chapter in enumerate(chapters):
            for quest in chapter.quests.values():
                for info in (
                    quest.available_info,
                    quest.complete_info,
                    quest.taken_info,
                    quest.done_info,
                ):
                    if info:
                        info_owners.setdefault(str(info), set()).add(index)
            for dialog in chapter.dialogs.values():
                for phrase in dialog.phrases.values():
                    for action in phrase.actions:
                        info = getattr(action, "info", None)
                        if info:
                            info_owners.setdefault(str(info), set()).add(index)
        for info, origins in info_owners.items():
            if len(origins) > 1:
                self._log(
                    "WARNING",
                    f"INFO {info}: инфопоршень используется в проектах "
                    f"{sorted(origins)}.",
                )

    def check_compatibility(self) -> ValidationReport:
        """Кнопка «Проверить совместимость»."""
        self._log("INFO", "Проверка совместимости...")
        return self.compatibility_report()

    # ------------------------------------------------------------------
    # Слияние
    # ------------------------------------------------------------------

    @staticmethod
    def _unique_id(base: str, used: set[str]) -> str:
        candidate = base
        index = 2
        while candidate in used:
            candidate = f"{base}_{index}"
            index += 1
        used.add(candidate)
        return candidate

    def merge_into_current_project(self) -> int:
        """Псевдоним :meth:`merge_into_workspace` для внешних интеграций."""
        return self.merge_into_workspace()

    def merge_projects(self) -> int:
        """Псевдоним :meth:`merge_into_workspace` для внешних интеграций."""
        return self.merge_into_workspace()

    def merge_into_workspace(self) -> int:
        """Вливает выбранные проекты в активную рабочую зону."""
        auto_prefix = self.auto_prefix_check.isChecked()
        added = 0
        for source in self.load_projects():
            added += self._merge_workspace(source, auto_prefix)
        if added:
            self._log("OK", f"Объединено сущностей: {added}.")
            self.changed.emit()
            self.merged.emit(added)
        else:
            self._log("WARNING", "Нечего объединять.")
        return added

    def _merge_workspace(
        self, source: WorkspaceProject, auto_prefix: bool
    ) -> int:
        """Переносит квесты, диалоги, NPC/отряды, палитру и поршни."""
        existing_quests = {quest.id for quest in self.workspace.quests}
        existing_dialogs = {dialog.id for dialog in self.workspace.free_dialogs}
        for quest in self.workspace.quests:
            existing_dialogs.add(quest.take_dialog.id)
            for stage in quest.stages:
                existing_dialogs.update(dialog.id for dialog in stage.dialogs)
        existing_npcs = {
            str(record.get("id")) for record in self.workspace.custom_npcs
        }
        existing_squads = {
            str(record.get("id")) for record in self.workspace.custom_squads
        }
        added = 0
        slug = make_identifier(source.workspace_name, fallback="merged")

        for quest in source.quests:
            draft = copy.deepcopy(quest)
            if draft.id in existing_quests:
                if not auto_prefix:
                    self._log(
                        "ERROR",
                        f"Квест '{draft.id}' уже существует — пропущен.",
                    )
                    continue
                old_id = draft.id
                draft.id = self._unique_id(f"{slug}_{old_id}", existing_quests)
                draft.take_dialog.id = self._unique_id(
                    f"{draft.id}_take", existing_dialogs
                )
                for stage in draft.stages:
                    for dialog in stage.dialogs:
                        dialog.id = self._unique_id(
                            dialog.id, existing_dialogs
                        )
                self._log(
                    "WARNING",
                    f"Квест '{old_id}' переименован в '{draft.id}'.",
                )
            else:
                existing_quests.add(draft.id)
                existing_dialogs.add(draft.take_dialog.id)
                for stage in draft.stages:
                    existing_dialogs.update(
                        dialog.id for dialog in stage.dialogs
                    )
            self.workspace.quests.append(draft)
            added += 1

        for dialog in source.free_dialogs:
            draft = copy.deepcopy(dialog)
            if draft.id in existing_dialogs:
                if not auto_prefix:
                    self._log(
                        "ERROR",
                        f"Диалог '{draft.id}' уже существует — пропущен.",
                    )
                    continue
                draft.id = self._unique_id(
                    f"{slug}_{draft.id}", existing_dialogs
                )
            else:
                existing_dialogs.add(draft.id)
            self.workspace.free_dialogs.append(draft)
            added += 1

        for record in source.custom_npcs:
            data = copy.deepcopy(record)
            entity_id = str(data.get("id") or "")
            if not entity_id:
                continue
            if entity_id in existing_npcs:
                if not auto_prefix:
                    continue
                data["id"] = self._unique_id(
                    f"{slug}_{entity_id}", existing_npcs
                )
            else:
                existing_npcs.add(entity_id)
            if self.workspace.add_custom_npc(data):
                added += 1

        for record in source.custom_squads:
            data = copy.deepcopy(record)
            entity_id = str(data.get("id") or "")
            if not entity_id:
                continue
            if entity_id in existing_squads:
                if not auto_prefix:
                    continue
                data["id"] = self._unique_id(
                    f"{slug}_{entity_id}", existing_squads
                )
            else:
                existing_squads.add(entity_id)
            if self.workspace.add_custom_squad(data):
                added += 1

        for category, records in (source.palette or {}).items():
            for record in records:
                self.workspace.add_to_palette(
                    category,
                    str(record.get("id") or ""),
                    str(record.get("label") or ""),
                )
        for info in source.info_portions:
            self.workspace.add_info_portion(info)
        self.workspace.sync_custom_palette()
        return added


__all__ = ["MergePanel"]
