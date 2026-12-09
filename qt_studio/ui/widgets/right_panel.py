"""Правая колонка редактора: БД, палитра и сборка мода.

``RightStudioPanel`` переключает три полноразмерные страницы
(``MODE_DB``, ``MODE_PALETTE``, ``MODE_BUILD``) и синхронизирует палитру
между поиском по БД, кастомными сущностями и сборкой.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from qt_studio.core.models import WorkspaceProject
from qt_studio.ui.widgets.build_panel import BuildPanel
from qt_studio.ui.widgets.completion import CompletionHub, get_completion_hub
from qt_studio.ui.widgets.db_search import DatabaseSearchWidget
from qt_studio.ui.widgets.palette_panel import PalettePanel


class RightStudioPanel(QWidget):
    """Три полноразмерные вкладки: поиск по БД, палитра и сборка."""

    palette_changed = Signal()
    mode_changed = Signal(str)

    MODE_DB = "db"
    MODE_PALETTE = "palette"
    MODE_BUILD = "build"
    #: Совместимый псевдоним прежнего режима «Ресурсы».
    MODE_RESOURCES = MODE_DB

    def __init__(
        self,
        workspace: WorkspaceProject,
        parent: QWidget | None = None,
        hub: CompletionHub | None = None,
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.hub = hub or get_completion_hub()
        self.setObjectName("rightStudioPanel")
        self._mode = self.MODE_DB

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        switch = QHBoxLayout()
        switch.setSpacing(6)
        self.db_button = QPushButton("БД", self)
        self.db_button.setToolTip("Поиск по базе Anomaly")
        self.palette_button = QPushButton("Палитра", self)
        self.palette_button.setToolTip("Палитра и инфопоршни проекта")
        self.build_button = QPushButton("Сборка", self)
        self.build_button.setToolTip("Проверка и сборка мода")
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        for button, mode in (
            (self.db_button, self.MODE_DB),
            (self.palette_button, self.MODE_PALETTE),
            (self.build_button, self.MODE_BUILD),
        ):
            button.setCheckable(True)
            button.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            button.setProperty("mode", mode)
            button.setObjectName("modeButton")
            self.mode_group.addButton(button)
            switch.addWidget(button, 1)
        root.addLayout(switch)

        self.stack = QStackedWidget(self)
        self.stack.setObjectName("rightModeStack")
        root.addWidget(self.stack, 1)

        # Каждая секция занимает всю высоту правой колонки.
        self.db_page = QWidget(self.stack)
        db_layout = QVBoxLayout(self.db_page)
        db_layout.setContentsMargins(0, 0, 0, 0)
        db_layout.setSpacing(0)
        self.db_search = DatabaseSearchWidget(
            workspace, self.db_page, hub=self.hub
        )
        db_layout.addWidget(self.db_search, 1)

        self.palette_page = QWidget(self.stack)
        palette_layout = QVBoxLayout(self.palette_page)
        palette_layout.setContentsMargins(0, 0, 0, 0)
        palette_layout.setSpacing(0)
        self.palette_panel = PalettePanel(
            workspace, self.palette_page, hub=self.hub
        )
        self._compact_custom_labels()
        self.palette_panel.refresh()
        palette_layout.addWidget(self.palette_panel, 1)

        self.build_page = QWidget(self.stack)
        build_layout = QVBoxLayout(self.build_page)
        build_layout.setContentsMargins(0, 0, 0, 0)
        build_layout.setSpacing(0)
        self.build_panel = BuildPanel(workspace, self.build_page)
        build_layout.addWidget(self.build_panel, 1)

        self.stack.addWidget(self.db_page)
        self.stack.addWidget(self.palette_page)
        self.stack.addWidget(self.build_page)

        # Псевдонимы, удобные для тестов и внешних интеграций.
        self.resources_page = self.db_page
        self.db_tab = self.db_search
        self.palette_tab = self.palette_panel
        self.build_tab = self.build_panel
        self.resources_mode_button = self.db_button
        self.resources_button = self.db_button
        self.db_mode_button = self.db_button
        self.palette_mode_button = self.palette_button
        self.build_mode_button = self.build_button

        self.db_button.clicked.connect(self.show_db)
        self.palette_button.clicked.connect(self.show_palette)
        self.build_button.clicked.connect(self.show_build)
        self.build_panel.build_started.connect(self.show_build)
        self.db_search.palette_changed.connect(self._on_palette_changed)
        self.palette_panel.changed.connect(self._on_palette_changed)
        self.palette_panel.palette_changed.connect(
            self.db_search.sync_palette_buttons
        )
        self.show_db()

    # ------------------------------------------------------------------
    # Режимы
    # ------------------------------------------------------------------

    @property
    def current_mode(self) -> str:
        """Текущий режим: ``db``, ``palette`` или ``build``."""
        return self._mode

    def _set_mode(self, mode: str, page: QWidget, button: QPushButton) -> None:
        self._mode = mode
        self.stack.setCurrentWidget(page)
        for candidate in (
            self.db_button,
            self.palette_button,
            self.build_button,
        ):
            candidate.setChecked(candidate is button)
        self.mode_changed.emit(mode)

    def show_db(self) -> None:
        """Показывает поиск по БД на всю высоту."""
        self._set_mode(self.MODE_DB, self.db_page, self.db_button)

    def show_palette(self) -> None:
        """Показывает палитру и инфопоршни на всю высоту."""
        self._set_mode(self.MODE_PALETTE, self.palette_page, self.palette_button)

    def show_build(self) -> None:
        """Показывает валидацию, сборку и большой лог."""
        self._set_mode(self.MODE_BUILD, self.build_page, self.build_button)

    def show_resources(self) -> None:
        """Совместимый псевдоним: открывает вкладку поиска по БД."""
        self.show_db()

    def set_mode(self, mode: str) -> None:
        """Переключает режим по строковому имени."""
        normalized = str(mode or "").strip().casefold()
        if normalized == self.MODE_BUILD:
            self.show_build()
        elif normalized == self.MODE_PALETTE:
            self.show_palette()
        else:
            self.show_db()

    # ------------------------------------------------------------------
    # Рабочая зона
    # ------------------------------------------------------------------

    def _compact_custom_labels(self) -> None:
        """Заменяет ``[Custom] `` на компактную звезду в Палитре."""
        for category in ("npcs", "squads"):
            for record in self.workspace.palette.get(category, []) or []:
                label = str(record.get("label") or "")
                if label.startswith("[Custom] "):
                    record["label"] = (
                        "★ " + label[len("[Custom] "):].strip()
                    )

    def _on_palette_changed(self) -> None:
        self.workspace.sync_custom_palette()
        self._compact_custom_labels()
        self.palette_panel.refresh()
        self.db_search.sync_palette_buttons()
        self.hub.refresh()
        self.palette_changed.emit()

    def set_workspace(self, workspace: WorkspaceProject) -> None:
        """Переключает все блоки на новую рабочую зону."""
        self.workspace = workspace
        self.db_search.workspace = workspace
        self.palette_panel.workspace = workspace
        self.build_panel.set_workspace(workspace)
        self.workspace.sync_custom_palette()
        self._compact_custom_labels()
        self.palette_panel.refresh()

    def close_databases(self) -> None:
        """Закрывает соединение поиска по БД."""
        self.db_search.close()


#: Совместимый псевдоним старого имени.
RightPanel = RightStudioPanel


__all__ = ["RightPanel", "RightStudioPanel"]
