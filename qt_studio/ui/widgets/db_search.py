"""Вкладка «БД Anomaly»: мягкий поиск ассетов и добавление в палитру.

``DatabaseSearchWidget`` читает ``aqm/data/anomaly_db.sqlite``, ищет по
алиасам и названиям с нормализацией регистра/дефисов, показывает карточки
с кнопкой «+» и синхронизирует состояние с палитрой проекта.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from aqm import get_default_db_path
from aqm.db.repository import GameDatabase
from qt_studio.core.models import PALETTE_CATEGORY_LABELS, WorkspaceProject
from qt_studio.ui.widgets.completion import CompletionHub, get_completion_hub

#: Категории поиска: подпись и внутренний тип репозитория.
SEARCH_CATEGORIES: list[tuple[str, str]] = [
    ("Все", "all"),
    ("Смарты", "smarts"),
    ("NPC", "npcs"),
    ("Отряды", "squads"),
    ("Предметы", "items"),
    ("Фракции", "factions"),
]

#: Код категории фильтра -> значение ``entity_type`` в ассетах.
CATEGORY_ENTITY_TYPES: dict[str, str] = {
    "smarts": "smart",
    "npcs": "npc",
    "squads": "squad",
    "items": "item",
    "factions": "faction",
}

#: Русские ключевые слова категорий и их технические префиксы.
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "оружие": ("wpn",),
    "ствол": ("wpn",),
    "броня": ("outfit",),
    "костюм": ("outfit",),
    "патроны": ("ammo",),
    "артефакт": ("af",),
    "кордон": ("esc",),
    "свалка": ("gar", "garbage"),
    "ак": ("ak",),
    "волк": ("wolf", "volk"),
    "бинт": ("bandage",),
    "пда": ("pda",),
    "наёмники": ("merc", "killer"),
    "наемники": ("merc", "killer"),
}

#: Совместимый псевдоним прежнего словаря.
RUSSIAN_SYNONYMS = CATEGORY_KEYWORDS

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

#: Таблицы ассетов и поля для поиска.
_ASSET_TABLES: list[tuple[str, str]] = [
    ("smart", "smarts"),
    ("npc", "npcs"),
    ("squad", "squads"),
    ("item", "items"),
]


def normalize_text(value: Any) -> str:
    """Нормализует строку: casefold и удаление дефисов/пробелов/подчёркиваний."""
    return re.sub(r"[-_\s]+", "", str(value or "").casefold())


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
        self._assets: list[dict[str, Any]] | None = None
        self.db: GameDatabase | None = None
        self._open_database()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("Поиск по БД Anomaly", self)
        title.setObjectName("cardTitle")
        layout.addWidget(title)
        hint = QLabel(
            "Мягкий подстрочный поиск по ID, названиям, локациям, фракциям "
            "и всем алиасам. Ключевые слова: оружие, броня, патроны, "
            "артефакт, кордон, свалка.",
            self,
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        filters = QHBoxLayout()
        filters.setSpacing(6)
        self.category_combo = QComboBox(self)
        for label, value in SEARCH_CATEGORIES:
            self.category_combo.addItem(label, userData=value)
        self.category_combo.setMinimumWidth(120)
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Например: ак, кордон, волк, оружие...")
        self.search_edit.setClearButtonEnabled(True)
        self.find_button = QPushButton("Найти", self)
        self.find_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        self.search_button = self.find_button
        filters.addWidget(self.category_combo)
        filters.addWidget(self.search_edit, 1)
        filters.addWidget(self.find_button)
        layout.addLayout(filters)

        self.status_label = QLabel("", self)
        self.status_label.setObjectName("mutedLabel")
        layout.addWidget(self.status_label)

        self.results_list = QListWidget(self)
        self.results_list.setObjectName("dbResultsList")
        self.results_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff
        )
        self.results_list.setSelectionMode(
            QAbstractItemView.NoSelection
        )
        self.results_list.setFocusPolicy(Qt.NoFocus)
        self.results_list.setSpacing(2)
        layout.addWidget(self.results_list, 1)

        self.find_button.clicked.connect(self.search)
        self.search_edit.returnPressed.connect(self.search)
        self.search_edit.textChanged.connect(self._on_text_changed)
        self.category_combo.currentIndexChanged.connect(
            self._on_category_changed
        )

        # Псевдонимы для внешних интеграций.
        self.query_edit = self.search_edit
        self.category_box = self.category_combo
        self.results_table = self.results_list
        self.table = self.results_list

    # ------------------------------------------------------------------
    # База данных и кэш ассетов
    # ------------------------------------------------------------------

    def _open_database(self) -> None:
        """Открывает вшитую БД Anomaly; ошибки не роняют вкладку."""
        self._assets = None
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
        self._assets = None

    def _fetch(
        self, sql: str, params: tuple[Any, ...] = ()
    ) -> list[dict[str, Any]]:
        """Выполняет SQL и возвращает строки как словари."""
        if self.db is None:
            return []
        cursor = None
        try:
            cursor = self.db.conn.cursor()
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]
        except Exception:  # noqa: BLE001 - неполная схема не должна ронять UI
            return []
        finally:
            if cursor is not None:
                cursor.close()

    def _table_exists(self, name: str) -> bool:
        rows = self._fetch(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
            (name,),
        )
        return bool(rows)

    def _load_aliases(self) -> dict[tuple[str, str], list[str]]:
        """Загружает все алиасы, привязанные к объектам БД."""
        result: dict[tuple[str, str], list[str]] = {}
        for row in self._fetch(
            "SELECT alias, entity_type, entity_id FROM aliases"
        ):
            alias = str(row.get("alias") or "").strip()
            entity_type = str(row.get("entity_type") or "").casefold()
            entity_id = str(row.get("entity_id") or "").strip()
            if not alias or not entity_id:
                continue
            entity_type = {
                "npcs": "npc",
                "smarts": "smart",
                "squads": "squad",
                "items": "item",
            }.get(entity_type, entity_type)
            result.setdefault((entity_type, entity_id), []).append(alias)
        return result

    def _load_locations(self) -> dict[str, str]:
        """Возвращает карту ``prefix -> русское имя локации``."""
        result: dict[str, str] = {}
        for row in self._fetch("SELECT prefix, name_ru FROM locations"):
            prefix = str(row.get("prefix") or "").strip()
            name = str(row.get("name_ru") or "").strip()
            if prefix and name:
                result[prefix] = name
        return result

    def _load_assets(self) -> list[dict[str, Any]]:
        """Загружает все ассеты с алиасами, локациями и фракциями."""
        if self._assets is not None:
            return self._assets
        if self.db is None:
            self._open_database()
        if self.db is None:
            return []

        aliases = self._load_aliases()
        locations = self._load_locations()
        assets: list[dict[str, Any]] = []

        for entity_type, table in _ASSET_TABLES:
            if not self._table_exists(table):
                continue
            for raw in self._fetch(f"SELECT * FROM {table}"):
                data = dict(raw)
                entity_id = str(
                    data.get("id")
                    or data.get("section")
                    or data.get("entity_id")
                    or ""
                ).strip()
                if not entity_id:
                    continue
                object_aliases = aliases.get((entity_type, entity_id), [])
                data["id"] = entity_id
                data["entity_type"] = entity_type
                data["aliases"] = object_aliases
                data["alias"] = object_aliases[0] if object_aliases else None
                location_prefix = str(
                    data.get("location_prefix")
                    or data.get("location")
                    or ""
                ).strip()
                data["location_prefix"] = location_prefix
                data["location_name"] = locations.get(location_prefix, "")
                assets.append(data)

        # Таблица factions в некоторых сборках отсутствует; если есть — ищем и её.
        if self._table_exists("factions"):
            for raw in self._fetch("SELECT * FROM factions"):
                data = dict(raw)
                entity_id = str(
                    data.get("id")
                    or data.get("name")
                    or data.get("name_ru")
                    or ""
                ).strip()
                if not entity_id:
                    continue
                data["id"] = entity_id
                data["entity_type"] = "faction"
                data["aliases"] = aliases.get(("faction", entity_id), [])
                data["alias"] = (
                    data["aliases"][0] if data["aliases"] else None
                )
                data["location_prefix"] = ""
                data["location_name"] = ""
                assets.append(data)
        else:
            # Если отдельной таблицы нет, собираем фракции из NPC и отрядов.
            faction_ids = sorted(
                {
                    str(row.get("faction") or "").strip()
                    for row in assets
                    if str(row.get("faction") or "").strip()
                }
            )
            for entity_id in faction_ids:
                object_aliases = aliases.get(("faction", entity_id), [])
                assets.append(
                    {
                        "id": entity_id,
                        "entity_type": "faction",
                        "aliases": object_aliases,
                        "alias": (
                            object_aliases[0] if object_aliases else None
                        ),
                        "location_prefix": "",
                        "location_name": "",
                        "faction": entity_id,
                        "name_ru": entity_id,
                    }
                )

        self._assets = assets
        return assets

    # ------------------------------------------------------------------
    # Поиск
    # ------------------------------------------------------------------

    def _on_text_changed(self, _text: str) -> None:
        if not self.search_edit.text().strip():
            self.search()

    def _on_category_changed(self, _index: int) -> None:
        """Смена категории сразу перезапускает поиск."""
        self.search()

    def _search_terms(self, query: str) -> list[str]:
        """Собирает нормализованный запрос и расширения категорий."""
        base = normalize_text(query)
        terms = [base] if base else []
        folded = query.casefold()
        for key, expansions in CATEGORY_KEYWORDS.items():
            if normalize_text(key) in base or key in folded:
                terms.extend(normalize_text(item) for item in expansions)
        return list(dict.fromkeys(term for term in terms if term))

    def _category_type(self) -> str:
        return str(self.category_combo.currentData() or "")

    def _score_row(
        self, row: dict[str, Any], terms: list[str]
    ) -> int:
        """Оценивает релевантность: точное/префикс, алиасы, затем ID."""
        id_value = normalize_text(
            row.get("id") or row.get("section") or row.get("entity_id")
        )
        name_value = normalize_text(
            row.get("name_ru") or row.get("name") or row.get("label")
        )
        location = normalize_text(
            row.get("location_prefix") or row.get("location")
        )
        location_name = normalize_text(row.get("location_name"))
        faction = normalize_text(row.get("faction"))
        category = normalize_text(row.get("category"))
        aliases = [
            normalize_text(alias)
            for alias in row.get("aliases") or []
            if str(alias).strip()
        ]

        best = 0
        for term in terms:
            if not term:
                continue
            if id_value == term:
                best = max(best, 1200)
            elif id_value.startswith(term):
                best = max(best, 1050)

            if name_value == term:
                best = max(best, 1150)
            elif name_value.startswith(term):
                best = max(best, 980)
            elif term in name_value:
                best = max(best, 620)

            for alias in aliases:
                if alias == term:
                    best = max(best, 920)
                elif alias.startswith(term):
                    best = max(best, 860)
                elif term in alias:
                    best = max(best, 800)

            for value, exact, prefix, contains in (
                (location, 760, 700, 560),
                (location_name, 760, 700, 560),
                (faction, 740, 680, 540),
                (category, 600, 560, 480),
            ):
                if value == term:
                    best = max(best, exact)
                elif value.startswith(term):
                    best = max(best, prefix)
                elif term in value:
                    best = max(best, contains)

            if term in id_value:
                best = max(best, 400)
        return best

    def search(self, query: str | None = None) -> list[dict[str, Any]]:
        """Ищет по БД; при пустом запросе показывает первые 50 записей."""
        raw = query if isinstance(query, str) else self.search_edit.text()
        text = raw.strip()
        if query is not None:
            self.search_edit.setText(text)
        assets = self._load_assets()
        if not assets:
            self._results = []
            self.results_list.clear()
            self.status_label.setText("База Anomaly не найдена или пуста.")
            return []

        wanted = self._category_type()
        entity_type = CATEGORY_ENTITY_TYPES.get(wanted)
        filtered = [
            row
            for row in assets
            if entity_type is None
            or str(row.get("entity_type") or "") == entity_type
        ]

        if not text:
            results = [dict(row) for row in filtered[:50]]
            for row in results:
                row["score"] = 0
        else:
            terms = self._search_terms(text)
            scored: list[tuple[int, dict[str, Any]]] = []
            for row in filtered:
                score = self._score_row(row, terms)
                if score <= 0:
                    continue
                enriched = dict(row)
                enriched["score"] = score
                scored.append((score, enriched))
            scored.sort(
                key=lambda item: (
                    -item[0],
                    str(item[1].get("entity_type") or ""),
                    str(item[1].get("id") or ""),
                )
            )
            results = [row for _score, row in scored[:500]]

        self._results = results
        self._fill_table()
        self.status_label.setText(f"Найдено: {len(results)}")
        return list(results)

    def perform_search(self, query: str | None = None) -> list[dict[str, Any]]:
        """Совместимый псевдоним :meth:`search`."""
        return self.search(query)

    # ------------------------------------------------------------------
    # Таблица
    # ------------------------------------------------------------------

    def _display_name(self, row: dict[str, Any]) -> str:
        name = str(
            row.get("name_ru") or row.get("name") or ""
        ).strip()
        if name:
            return name
        members = row.get("npc_members") or row.get("npc_list") or ""
        if isinstance(members, (list, tuple)):
            members = ", ".join(str(item) for item in members)
        if str(members).strip():
            return str(members).strip()
        aliases = row.get("aliases") or []
        if aliases:
            return str(aliases[0])
        return str(row.get("id") or "—")

    def _row_title(self, row: dict[str, Any]) -> str:
        name = self._display_name(row)
        location = str(
            row.get("location_name")
            or row.get("location_prefix")
            or row.get("faction")
            or ""
        ).strip()
        return f"{name} ({location})" if location else name

    def _tooltip(self, row: dict[str, Any]) -> str:
        entity_id = str(row.get("id") or row.get("entity_id") or "")
        name = self._display_name(row)
        location = str(
            row.get("location_name")
            or row.get("location_prefix")
            or row.get("faction")
            or "—"
        ).strip()
        aliases = ", ".join(str(item) for item in row.get("aliases") or [])
        return (
            f"ID: {entity_id}\n"
            f"Название: {name}\n"
            f"Локация: {location or '—'}\n"
            f"Алиасы: {aliases or '—'}"
        )

    def _make_card(self, row: dict[str, Any]) -> QWidget:
        """Строит двухстрочную карточку результата с кнопкой «+»."""
        card = QWidget(self.results_list)
        card.setObjectName("dbResultCard")
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(10, 7, 8, 7)
        card_layout.setSpacing(8)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        title = QLabel(self._row_title(row), card)
        title.setObjectName("dbCardTitle")
        title.setToolTip(self._tooltip(row))
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        entity_id = str(row.get("id") or row.get("entity_id") or "")
        subtitle = QLabel(entity_id, card)
        subtitle.setObjectName("dbCardId")
        subtitle.setToolTip(self._tooltip(row))
        subtitle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        text_layout.addWidget(title)
        text_layout.addWidget(subtitle)
        card_layout.addLayout(text_layout, 1)

        button = QPushButton("+", card)
        button.setObjectName("iconActionBtn")
        button.setFixedSize(44, 32)
        added = self._already_in_palette(row)
        button.setText("ОК" if added else "+")
        button.setEnabled(not added)
        button.setToolTip(
            "Уже в палитре" if added else "Добавить в палитру"
        )
        if not added:
            button.clicked.connect(
                lambda _checked=False, current=row, widget=button: (
                    self._add_row_to_palette(current, widget)
                )
            )
        card_layout.addWidget(button, 0, Qt.AlignVCenter)
        card.add_button = button  # type: ignore[attr-defined]
        card.setToolTip(self._tooltip(row))
        return card

    def _fill_table(self) -> None:
        """Заполняет список компактными карточками результатов."""
        self.results_list.clear()
        for row in self._results:
            item = QListWidgetItem(self.results_list)
            item.setData(Qt.UserRole, row)
            item.setToolTip(self._tooltip(row))
            card = self._make_card(row)
            item.setSizeHint(
                QSize(0, max(46, card.sizeHint().height() + 6))
            )
            self.results_list.addItem(item)
            self.results_list.setItemWidget(item, card)

    # ------------------------------------------------------------------
    # Палитра
    # ------------------------------------------------------------------

    def _card_button(self, index: int) -> QPushButton | None:
        """Возвращает кнопку карточки результата по индексу."""
        item = self.results_list.item(index)
        if item is None:
            return None
        card = self.results_list.itemWidget(item)
        button = getattr(card, "add_button", None) if card else None
        return button if isinstance(button, QPushButton) else None

    def sync_palette_buttons(self) -> None:
        """Синхронизирует кнопки «+»/«ОК» с текущим содержимым палитры."""
        for index in range(self.results_list.count()):
            item = self.results_list.item(index)
            row = item.data(Qt.UserRole) if item is not None else None
            button = self._card_button(index)
            if not isinstance(row, dict) or button is None:
                continue
            if self._already_in_palette(row):
                button.setText("ОК")
                button.setEnabled(False)
                button.setToolTip("Уже в палитре")
            else:
                button.setText("+")
                button.setEnabled(True)
                button.setToolTip("Добавить в палитру")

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
        label = self._display_name(row)
        added = self.workspace.add_to_palette(category, entity_id, label)
        if added:
            self.hub.refresh()
            self.palette_changed.emit()
            self.status_label.setText(
                f"Добавлено в «{PALETTE_CATEGORY_LABELS[category]}»: {entity_id}"
            )
        if button is not None:
            button.setText("ОК")
            button.setEnabled(False)
            button.setToolTip("Уже в палитре")
        return added

    def add_result_to_palette(self, row_index: int) -> bool:
        """Добавляет строку списка в палитру по индексу."""
        if not 0 <= row_index < len(self._results):
            return False
        return self._add_row_to_palette(
            self._results[row_index], self._card_button(row_index)
        )


#: Совместимые псевдонимы для тестов и внешних интеграций.
DbSearchWidget = DatabaseSearchWidget
DatabaseSearchPanel = DatabaseSearchWidget


__all__ = [
    "CATEGORY_ENTITY_TYPES",
    "CATEGORY_KEYWORDS",
    "DatabaseSearchPanel",
    "DatabaseSearchWidget",
    "DbSearchWidget",
    "ENTITY_TO_PALETTE",
    "RUSSIAN_SYNONYMS",
    "SEARCH_CATEGORIES",
    "normalize_text",
]
