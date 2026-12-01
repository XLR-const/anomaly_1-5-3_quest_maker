"""Правая колонка редактора: БД, палитра и сборка мода."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QTabWidget, QWidget

from qt_studio.models import WorkspaceProject
from qt_studio.widgets.build_panel import BuildPanel
from qt_studio.widgets.completion import CompletionHub, get_completion_hub
from qt_studio.widgets.db_search import DatabaseSearchWidget
from qt_studio.widgets.palette_panel import PalettePanel


class RightStudioPanel(QTabWidget):
    """Три вкладки правой колонки Qt Studio."""

    palette_changed = Signal()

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
        self.setDocumentMode(True)

        self.db_search = DatabaseSearchWidget(
            workspace, self, hub=self.hub
        )
        self.palette_panel = PalettePanel(
            workspace, self, hub=self.hub
        )
        self.build_panel = BuildPanel(workspace, self)

        self.addTab(self.db_search, "БД Anomaly")
        self.addTab(self.palette_panel, "Палитра и Поршни")
        self.addTab(self.build_panel, "Сборка мода")

        # Псевдонимы, удобные для тестов и интеграций.
        self.db_tab = self.db_search
        self.palette_tab = self.palette_panel
        self.build_tab = self.build_panel

        self.db_search.palette_changed.connect(self._on_palette_changed)
        self.palette_panel.changed.connect(self._on_palette_changed)

    def _on_palette_changed(self) -> None:
        self.palette_panel.refresh()
        self.hub.refresh()
        self.palette_changed.emit()

    def set_workspace(self, workspace: WorkspaceProject) -> None:
        """Переключает все вкладки на новую рабочую зону."""
        self.workspace = workspace
        self.db_search.workspace = workspace
        self.palette_panel.workspace = workspace
        self.build_panel.workspace = workspace
        self.build_panel.output_edit.setText(
            self.build_panel.default_output_path()
        )
        self.palette_panel.refresh()

    def close_databases(self) -> None:
        """Закрывает соединение вкладки поиска."""
        self.db_search.close()


__all__ = ["RightStudioPanel"]
