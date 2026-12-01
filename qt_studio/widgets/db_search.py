"""Вкладка «БД Anomaly»: поиск ассетов и добавление их в палитру."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from aqm import get_default_db_path
from aqm.db.repository import GameDatabase
from qt_studio.models import PALETTE_CATEGORY_LABELS, WorkspaceProject
from qt_studio.widgets.completion import CompletionHub, get_completion_hub

#: Категории поиска: подпись и внутренний тип репозитория.
SEARCH_CATEGORIES: list[tuple[str, str]] = [
    ("Все", ""),
    ("Смарты", "smart"),
    ("NPC", "npc"),
    ("Отряды", "squad"),
    ("Предметы", "item"),
    ("Фракции", "faction"),
]

#: Русские синонимы и технические префиксы для расширения запроса.
RUSSIAN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "кордон": ("esc_", "escape", "кордон"),
    "свалка": ("garbage", "свалка"),
    "ак": ("ak", "ak74", "автомат", "ак"),
    "оружие": ("wpn_", "weapon", "оруж"),
    "бинт": ("bandage", "бинт"),
    "пда": ("pda", "пда"),
    "волк": ("wolf", "volk", "волк"),
    "наёмники": ("merc", "killer", "наём", "naem"),
    "наемники": ("merc", "killer", "наём", "naem"),
}

#: Соответствие типа сущности категории палитры.
ENTITY_TO_PALETTE = {
    "smart": "smarts",
    "smarts": "smarts",
    "npc": "npcs",
    "npcs": "npcs",
    "squad": "squads",
    "squads": "squads",
    "item": "items",
    "items": "items",
}


class DatabaseSearchWidget(QWidget):
    """Поиск по SQLite-базе Anomaly с добавлением результата в палитру."""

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
        self._results: list[dict[str, Any]] = []
        self.db: GameDatabase | None = None
        self._open_database()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("БД Anomaly", self)
        title.setObjectName("cardTitle")
        layout.addWidget(title)
        hint = QLabel(
            "Поиск по ID, названию и таблице aliases. "
            "Русские синонимы: кордон, свалка, ак, оружие, бинт, ПДА, волк, наёмники.",
            self,
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        filters = QHBoxLayout()
        filters.setSpacing(6)
        self.category_combo = QComboBox(self)
        for label, value in SEARCH_CATEGORIES:
            self.category_combo.addItem(label, value)
        self.category_combo.setMinimumWidth(130)
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Например: ак, кордон, волк...")
        self.search_edit.setClearButtonEnabled(True)
        self.find_button = QPushButton("Найти", self)
        self.search_button = self.find_button
        filters.addWidget(self.category_combo)
        filters.addWidget(self.search_edit, 1)
        filters.addWidget(self.find_button)
        layout.addLayout(filters)

        self.status_label = QLabel("", self)
        self.status_label.setObjectName("mutedLabel")
        layout.addWidget(self.status_label)

        self.results_table = QTableWidget(0, 3, self)
        self.results_table.setHorizontalHeaderLabels(
            ["ID", "Название / Локация", "+ В палитру"]
        )
        self.results_table.verticalHeader().setVisible(False)
        self.results_table.setSelectionBehavior(
            QAbstractItemView.SelectRows
        )
        self.results_table.setEditTriggers(
            QAbstractItemView.NoEditTriggers
        )
        header = self.results_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        layout.addWidget(self.results_table, 1)

        self.find_button.clicked.connect(self.search)
        self.search_edit.returnPressed.connect(self.search)
        self.search_edit.textChanged.connect(self._on_text_changed)

        # Псевдонимы для внешних интеграций.
        self.query_edit = self.search_edit
        self.category_box = self.category_combo
        self.table = self.results_table

    # ------------------------------------------------------------------
    # База данных
    # ------------------------------------------------------------------

    def _open_database(self) -> None:
        """Открывает вшитую БД Anomaly; ошибки не роняют вкладку."""
        try:
            path = Path(get_default_db_path())
            if path.is_file():
                self.db = GameDatabase(path)
        except Exception:  # noqa: BLE001 - UI не должен падать без БД
            self.db = None

    def close(self) -> None:
        """Закрывает соединение с БД."""
        if self.db is not None:
            try:
                self.db.__exit__(None, None, None)
            except Exception:  # noqa: BLE001
                pass
            self.db = None

    def _on_text_changed(self, _text: str) -> None:
        if not self.search_edit.text().strip():
            self.results_table.setRowCount(0)
            self._results = []
            self.status_label.setText("")

    # ------------------------------------------------------------------
    # Поиск
    # ------------------------------------------------------------------

    def _search_terms(self, query: str) -> list[str]:
        """Расширяет русский запрос техническими синонимами."""
        normalized = query.casefold()
        terms = [query]
        for key, synonyms in RUSSIAN_SYNONYMS.items():
            if key in normalized:
                terms.extend(synonyms)
        return list(dict.fromkeys(term for term in terms if term))

    def _repository_type(self) -> str | None:
        value = str(self.category_combo.currentData() or "")
        if value == "faction":
            return "squad"
        return value or None

    def _location_results(self, query: str, wanted: str | None) -> list[dict[str, Any]]:
        """Добавляет к результатам ассеты локации, найденной по имени."""
        if self.db is None:
            return []
        normalized = query.casefold()
        collected: list[dict[str, Any]] = []
        try:
            locations = self.db.get_locations()
        except Exception:  # noqa: BLE001
            return []
        for location in locations:
            name = str(location.get("name_ru") or "").casefold()
            prefix = str(location.get("prefix") or "")
            if not prefix or not name:
                continue
            if normalized not in name and name not in normalized:
                continue
            if wanted in (None, "", "npc"):
                try:
                    collected.extend(self.db.get_npcs_by_location(prefix))
                except Exception:  # noqa: BLE001
                    pass
            if wanted in (None, "", "smart"):
                try:
                    collected.extend(
                        self.db.get_smart_terrains_by_location(prefix)
                    )
                except Exception:  # noqa: BLE001
                    pass
        return collected

    def search(self, query: str | None = None) -> list[dict[str, Any]]:
        """Выполняет поиск и заполняет таблицу результатами."""
        text = (self.search_edit.text() if query is None else query).strip()
        if query is not None:
            self.search_edit.setText(text)
        if not text:
            self._results = []
            self.results_table.setRowCount(0)
            self.status_label.setText("Введите запрос.")
            return []
        if self.db is None:
            self._open_database()
        if self.db is None:
            self._results = []
            self.results_table.setRowCount(0)
            self.status_label.setText("База Anomaly не найдена.")
            return []

        wanted = self._repository_type()
        results: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()

        def add_rows(rows: list[dict[str, Any]]) -> None:
            for row in rows:
                key = (
                    str(row.get("entity_type") or ""),
                    str(row.get("id") or row.get("entity_id") or ""),
                )
                if not key[1] or key in seen:
                    continue
                seen.add(key)
                results.append(row)

        for term in self._search_terms(text):
            try:
                add_rows(self.db.search_assets(term, wanted))
            except Exception:  # noqa: BLE001 - БД может быть неполной
                continue
        add_rows(self._location_results(text, wanted))

        # Для «Фракций» оставляем только отряды с непустой фракцией.
        if str(self.category_combo.currentData() or "") == "faction":
            results = [
                row
                for row in results
                if str(row.get("faction") or "").strip()
            ]

        self._results = results
        self._fill_table()
        self.status_label.setText(f"Найдено: {len(results)}")
        return list(results)

    def perform_search(self, query: str | None = None) -> list[dict[str, Any]]:
        """Совместимый псевдоним :meth:`search`."""
        return self.search(query)

    def _row_title(self, row: dict[str, Any]) -> str:
        name = str(row.get("name_ru") or "").strip()
        if not name:
            members = row.get("npc_members") or row.get("npc_list") or ""
            if isinstance(members, (list, tuple)):
                members = ", ".join(str(item) for item in members)
            name = str(members or row.get("alias") or "").strip()
        if not name:
            name = str(row.get("id") or "—")
        location = str(
            row.get("location_prefix") or row.get("faction") or ""
        ).strip()
        return f"{name} — {location}" if location else name

    def _fill_table(self) -> None:
        self.results_table.setRowCount(0)
        for index, row in enumerate(self._results):
            self.results_table.insertRow(index)
            entity_id = str(row.get("id") or row.get("entity_id") or "")
            id_item = QTableWidgetItem(entity_id)
            id_item.setData(Qt.UserRole, row)
            title_item = QTableWidgetItem(self._row_title(row))
            title_item.setToolTip(
                str(row.get("name_ru") or row.get("alias") or entity_id)
            )
            self.results_table.setItem(index, 0, id_item)
            self.results_table.setItem(index, 1, title_item)

            button = QPushButton("+ В палитру", self.results_table)
            button.setObjectName("secondaryButton")
            if self._already_in_palette(row):
                button.setText("Добавлено [OK]")
                button.setEnabled(False)
            else:
                button.clicked.connect(
                    lambda _checked=False, current=row, widget=button: (
                        self._add_row_to_palette(current, widget)
                    )
                )
            self.results_table.setCellWidget(index, 2, button)

    # ------------------------------------------------------------------
    # Палитра
    # ------------------------------------------------------------------

    def _palette_category(self, row: dict[str, Any]) -> str | None:
        entity = str(row.get("entity_type") or "").casefold()
        return ENTITY_TO_PALETTE.get(entity)

    def _already_in_palette(self, row: dict[str, Any]) -> bool:
        category = self._palette_category(row)
        if category is None:
            return False
        entity_id = str(row.get("id") or row.get("entity_id") or "")
        return any(
            str(record.get("id")) == entity_id
            for record in self.workspace.palette.get(category, [])
        )

    def _add_row_to_palette(
        self, row: dict[str, Any], button: QPushButton | None = None
    ) -> bool:
        category = self._palette_category(row)
        if category is None:
            self.status_label.setText("Этот тип нельзя добавить в палитру.")
            return False
        entity_id = str(row.get("id") or row.get("entity_id") or "").strip()
        if not entity_id:
            return False
        label = str(row.get("name_ru") or "").strip()
        if not label:
            label = str(row.get("alias") or entity_id).strip()
        added = self.workspace.add_to_palette(category, entity_id, label)
        if added:
            self.hub.refresh()
            self.palette_changed.emit()
            self.status_label.setText(
                f"Добавлено в «{PALETTE_CATEGORY_LABELS[category]}»: {entity_id}"
            )
        if button is not None:
            button.setText("Добавлено [OK]")
            button.setEnabled(False)
        return added

    def add_result_to_palette(self, row_index: int) -> bool:
        """Добавляет строку таблицы в палитру по индексу."""
        if not 0 <= row_index < len(self._results):
            return False
        button = self.results_table.cellWidget(row_index, 2)
        return self._add_row_to_palette(
            self._results[row_index],
            button if isinstance(button, QPushButton) else None,
        )


#: Совместимые псевдонимы для тестов и внешних интеграций.
DbSearchWidget = DatabaseSearchWidget
DatabaseSearchPanel = DatabaseSearchWidget


__all__ = [
    "DatabaseSearchPanel",
    "DatabaseSearchWidget",
    "DbSearchWidget",
    "ENTITY_TO_PALETTE",
    "RUSSIAN_SYNONYMS",
    "SEARCH_CATEGORIES",
]
