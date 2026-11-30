"""Генератор чистого Python-скрипта проекта для Anomaly Quest Studio.

Скрипт полностью пересобирается при любом изменении модели или палитры:
сверху выводятся константы ``SMART_*``/``NPC_*``/``SQUAD_*``/``ITEM_*`` и
константа ``PALETTE``, затем определения ``CustomNpc``/``CustomSquad`` и
фабрика :func:`create_project`, возвращающая готовый :class:`aqm.ModProject`.

Модуль не импортирует Dear PyGui и пригоден для юнит-тестов.
"""

from __future__ import annotations

import math
import pprint
import re
from typing import Any, Iterable

from aqm import ModProject

#: Категории палитры проекта в фиксированном порядке (без инфопоршней).
PALETTE_CATEGORIES: tuple[str, ...] = (
    "smarts",
    "npcs",
    "squads",
    "items",
)

#: Префиксы имён констант палитры в генерируемом скрипте.
PALETTE_PREFIXES: dict[str, str] = {
    "smarts": "SMART",
    "npcs": "NPC",
    "squads": "SQUAD",
    "items": "ITEM",
}

#: Префикс констант инфопоршней (не категория палитры).
INFO_PREFIX = "INFO"

#: Типы действий, ссылающиеся на предметы.
_ITEM_TYPES = frozenset(
    {"give_item", "remove_item", "take_item", "spawn_npc_item"}
)

#: Ключи, значения которых являются алиасами смарт-террейнов.
_SMART_KEYS = ("smart_alias", "spawn_smart", "target_smart")

#: Ключи, значения которых являются алиасами отрядов.
_SQUAD_KEYS = (
    "squad_alias",
    "enemy_squad_alias",
    "ally_squad_alias",
    "target_squad_id",
    "template_squad_id",
)

#: Ключи-алиасы предметов (значения и элементы списков).
_ITEM_KEYS = ("item_alias", "reward_item_alias", "supplies")

#: Ключи-инфопоршни (значения и элементы списков).
_INFO_KEYS = (
    "info",
    "taken_info",
    "complete_info",
    "available_info",
    "done_info",
    "cleanup_infos",
    "death_infos",
)

#: Ключи, которые ищутся по всем категориям в заданном порядке.
_NPC_LOOKUP_KEYS = ("npc_id", "giver_npc_id", "target_alias")

#: Порядок поиска для ``npc_id``/``giver_npc_id``/``target_alias``.
_NPC_LOOKUP_ORDER: tuple[str, ...] = ("npcs", "smarts", "squads", "items")

#: Код ошибки нефинитного ``float`` в литерале.
FLOAT_ERROR_CODE = "GRAPH-FLOAT-001"

_IDENTIFIER_CLEAN = re.compile(r"[^A-Za-z0-9_]+")


class PaletteIndex:
    """Индекс констант палитры: ``(category, id) -> CONST_NAME``.

    Инфопоршни индексируются отдельной категорией ``infos``, но в саму
    палитру из четырёх категорий не попадают.

    Attributes:
        by_key (dict[tuple[str, str], str]): Имя константы по паре
            ``(категория, значение)``.
    """

    def __init__(
        self,
        palette: dict[str, Any] | None = None,
        infos: Iterable[Any] | None = None,
    ) -> None:
        """Строит индекс в фиксированном порядке категорий.

        Args:
            palette (dict[str, Any] | None): Палитра редактора.
            infos (Iterable[Any] | None): Инфопоршни проекта.
        """
        self.by_key: dict[tuple[str, str], str] = {}
        used: set[str] = set()
        normalized = palette if isinstance(palette, dict) else {}
        for category in PALETTE_CATEGORIES:
            for entry in _unique(normalized.get(category) or []):
                value = entry["id"]
                self._add(category, value, used)
        for info in infos or []:
            value = str(info or "").strip()
            if value:
                self._add("infos", value, used)

    def _add(self, category: str, value: str, used: set[str]) -> None:
        """Регистрирует значение с разрешением коллизий суффиксом.

        Args:
            category (str): Категория (``infos`` для инфопоршней).
            value (str): ID/алиас/секция.
            used (set[str]): Уже занятые имена констант.
        """
        key = (category, value)
        if key in self.by_key:
            return
        prefix = PALETTE_PREFIXES.get(category, INFO_PREFIX)
        body = _IDENTIFIER_CLEAN.sub("_", value).strip("_").upper()
        name = f"{prefix}_{body or 'VALUE'}"
        if name[0].isdigit():
            name = f"_{name}"
        candidate = name
        index = 2
        while candidate in used:
            candidate = f"{name}_{index}"
            index += 1
        used.add(candidate)
        self.by_key[key] = candidate

    def constant_for(self, category: str, value: str) -> str | None:
        """Возвращает имя константы для значения.

        Args:
            category (str): Категория палитры или ``infos``.
            value (str): ID/алиас/секция.

        Returns:
            str | None: Имя константы или ``None``.
        """
        return self.by_key.get((category, str(value).strip()))


def _unique(values: Iterable[Any]) -> list[dict[str, Any]]:
    """Возвращает уникальные элементы палитры по ``id``.

    Args:
        values (Iterable[Any]): Строки или словари палитры.

    Returns:
        list[dict[str, Any]]: Записи ``{"id", "label", "is_custom"}``.
    """
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for value in values:
        if isinstance(value, str):
            item_id = value.strip()
            label = item_id
            is_custom = False
        elif isinstance(value, dict):
            item_id = str(
                value.get("id")
                or value.get("alias")
                or value.get("section")
                or value.get("value")
                or ""
            ).strip()
            label = str(
                value.get("label")
                or value.get("name")
                or value.get("name_ru")
                or item_id
            ).strip()
            is_custom = bool(value.get("is_custom", False))
        else:
            continue
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        result.append(
            {
                "id": item_id,
                "label": label or item_id,
                "is_custom": is_custom,
            }
        )
    return result


def normalize_palette(
    palette: dict[str, Any] | None,
) -> dict[str, list[dict[str, Any]]]:
    """Приводит палитру к строгому виду с четырьмя категориями.

    Args:
        palette (dict[str, Any] | None): Пользовательская палитра; значения
            категорий — списки строк или словарей. Категория ``infos``
            отбрасывается.

    Returns:
        dict[str, list[dict[str, Any]]]: Категории ``smarts``/``npcs``/
        ``squads``/``items`` с записями ``{"id", "label", "is_custom"}``.

    Raises:
        TypeError: Если ``palette`` не словарь и не ``None``.
    """
    if palette is None:
        return {category: [] for category in PALETTE_CATEGORIES}
    if not isinstance(palette, dict):
        raise TypeError(
            "palette должен быть dict или None, получено "
            f"{type(palette).__name__}."
        )
    normalized: dict[str, list[dict[str, Any]]] = {}
    for category in PALETTE_CATEGORIES:
        raw = palette.get(category) or []
        if isinstance(raw, (str, dict)):
            raw = [raw]
        normalized[category] = _unique(raw)
    return normalized


def _walk_references(
    node: Any,
    smarts: set[str],
    squads: set[str],
    items: set[str],
) -> None:
    """Рекурсивно собирает ссылки палитры из дампа моделей проекта.

    Args:
        node (Any): Текущий узел дампа Pydantic (dict/list/скаляр).
        smarts (set[str]): Накопитель алиасов смарт-террейнов.
        squads (set[str]): Накопитель алиасов отрядов.
        items (set[str]): Накопитель секций предметов.
    """
    if isinstance(node, dict):
        node_type = node.get("type")
        item_alias = node.get("item_alias")
        if node_type in _ITEM_TYPES and item_alias:
            items.add(str(item_alias))
        for key in _SMART_KEYS:
            value = node.get(key)
            if value:
                smarts.add(str(value))
        for key in _SQUAD_KEYS:
            value = node.get(key)
            if value:
                squads.add(str(value))
        for value in node.values():
            _walk_references(value, smarts, squads, items)
    elif isinstance(node, (list, tuple)):
        for value in node:
            _walk_references(value, smarts, squads, items)


def default_palette(project: ModProject) -> dict[str, list[dict[str, Any]]]:
    """Строит палитру по умолчанию из содержимого проекта.

    Args:
        project (ModProject): Проект, для которого нужна палитра.

    Returns:
        dict[str, list[dict[str, Any]]]: Четыре категории с записями
        ``{"id", "label", "is_custom"}``.
    """
    smarts: set[str] = set()
    squads: set[str] = set()
    items: set[str] = set()
    _walk_references(project.model_dump(mode="python"), smarts, squads, items)
    return normalize_palette(
        {
            "smarts": sorted(smarts),
            "npcs": [
                {
                    "id": npc.id,
                    "label": npc.name_ru or npc.name_en or npc.id,
                    "is_custom": True,
                }
                for npc in project.npcs.values()
            ],
            "squads": [
                {
                    "id": squad.id,
                    "label": squad.id,
                    "is_custom": True,
                }
                for squad in project.squads.values()
            ],
            "items": sorted(items),
        }
    )


def _format_literal(value: Any, width: int = 96) -> str:
    """Форматирует Python-литерал для вставки в генерируемый скрипт.

    Args:
        value (Any): Словарь/список/скаляр из ``model_dump``.
        width (int): Желаемая ширина строки для ``pprint``.

    Returns:
        str: Валидный Python-литерал без изменений данных.
    """
    return pprint.pformat(value, width=width, sort_dicts=False)


def _palette_constants(
    palette: dict[str, list[dict[str, Any]]],
    infos: Iterable[Any] | None = None,
) -> str:
    """Создаёт блок констант ``SMART_``/``NPC_``/``SQUAD_``/``ITEM_``/``INFO_``.

    Args:
        palette (dict[str, list[dict[str, Any]]]): Нормализованная палитра.
        infos (Iterable[Any] | None): Инфопоршни проекта.

    Returns:
        str: Строки вида ``SMART_ESC_SMART: str = "esc.smart"``.
    """
    index = PaletteIndex(palette, infos)
    values = {
        (category, str(entry.get("id") or "").strip())
        for category in PALETTE_CATEGORIES
        for entry in palette.get(category, [])
    }
    values.update(("infos", str(info or "").strip()) for info in infos or [])
    lines: list[str] = []
    for key, name in index.by_key.items():
        if key in values:
            lines.append(f"{name}: str = {key[1]!r}")
    return "\n".join(lines) if lines else "# Палитра пуста."


def _render_string(
    value: str,
    key_path: tuple[str, ...],
    index: PaletteIndex | None,
) -> str:
    """Подставляет константу палитры для строкового значения или ``repr``.

    Args:
        value (str): Строковое значение из модели.
        key_path (tuple[str, ...]): Путь ключей до значения.
        index (PaletteIndex | None): Индекс констант.

    Returns:
        str: Имя константы или строковый литерал.
    """
    if index is None or not key_path:
        return repr(value)
    key = key_path[-1]
    if key in _INFO_KEYS:
        name = index.constant_for("infos", value)
    elif key in _ITEM_KEYS:
        name = index.constant_for("items", value)
    elif key in _SMART_KEYS:
        name = index.constant_for("smarts", value)
    elif key in _SQUAD_KEYS:
        name = index.constant_for("squads", value)
    elif key in _NPC_LOOKUP_KEYS:
        name = next(
            (
                index.constant_for(category, value)
                for category in _NPC_LOOKUP_ORDER
                if index.constant_for(category, value)
            ),
            None,
        )
    else:
        name = None
    return name or repr(value)


def _render_node(
    value: Any,
    key_path: tuple[str, ...],
    index: PaletteIndex | None,
    level: int,
) -> str:
    """Рекурсивно рендерит Python-литерал с отступами.

    Args:
        value (Any): Узел данных.
        key_path (tuple[str, ...]): Путь ключей до узла.
        index (PaletteIndex | None): Индекс констант.
        level (int): Текущий уровень отступа.

    Returns:
        str: Валидный Python-литерал.

    Raises:
        ValueError: Для нефинитного ``float`` (``GRAPH-FLOAT-001``).
    """
    pad = "    " * level
    inner = "    " * (level + 1)
    if isinstance(value, dict):
        if not value:
            return "{}"
        lines = ["{"]
        for key, item in value.items():
            rendered = _render_node(
                item, key_path + (str(key),), index, level + 1
            )
            lines.append(f"{inner}{key!r}: {rendered},")
        lines.append(f"{pad}}}")
        return "\n".join(lines)
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]" if isinstance(value, list) else "()"
        closing = "]" if isinstance(value, list) else ")"
        opening = "[" if isinstance(value, list) else "("
        lines = [opening]
        for item in value:
            rendered = _render_node(item, key_path, index, level + 1)
            lines.append(f"{inner}{rendered},")
        lines.append(f"{pad}{closing}")
        return "\n".join(lines)
    if isinstance(value, str):
        return _render_string(value, key_path, index)
    if isinstance(value, bool):
        return repr(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(
                f"{FLOAT_ERROR_CODE}: нефинитное значение float "
                f"в поле {'/'.join(key_path) or '<root>'}."
            )
        return repr(value)
    return repr(value)


def render_literal(
    value: Any,
    key_path: Iterable[str] = (),
    index: PaletteIndex | None = None,
) -> str:
    """Возвращает детерминированный Python-литерал значения.

    Args:
        value (Any): Словарь/список/скаляр из ``model_dump``.
        key_path (Iterable[str]): Путь ключей до значения для подстановки
            констант палитры.
        index (PaletteIndex | None): Индекс констант палитры.

    Returns:
        str: Python-литерал без изменений данных.

    Raises:
        ValueError: Для ``NaN``/``inf`` с кодом ``GRAPH-FLOAT-001``.
    """
    return _render_node(value, tuple(key_path), index, 0)


def _render_model_calls(
    class_name: str,
    models: dict[str, Any],
    index: PaletteIndex | None = None,
) -> str:
    """Рендерит словарь Pydantic-моделей вызовами конструктора.

    Args:
        class_name (str): ``CustomNpc`` или ``CustomSquad``.
        models (dict[str, Any]): Модели проекта по ключам.
        index (PaletteIndex | None): Индекс констант палитры.

    Returns:
        str: Python-литерал словаря вида ``{'id': CustomNpc(...)}``.
    """
    if not models:
        return "{}"
    lines = ["{"]
    for key, model in models.items():
        data = model.model_dump(mode="python")
        lines.append(f"    {key!r}: {class_name}(")
        for field, value in data.items():
            rendered = render_literal(value, (field,), index)
            lines.append(f"        {field}={rendered},")
        lines.append("    ),")
    lines.append("}")
    return "\n".join(lines)


def generate_python_script(
    project: ModProject,
    palette: dict[str, Any] | None = None,
    info_portions: Iterable[str] | None = None,
) -> str:
    """Полностью перегенерирует исполняемый Python-скрипт проекта.

    Args:
        project (ModProject): Текущая модель проекта.
        palette (dict[str, Any] | None): Палитра редактора из четырёх
            категорий. ``None`` — палитра выводится автоматически.
        info_portions (Iterable[str] | None): Инфопоршни проекта; ``None`` —
            собираются из модели проекта.

    Returns:
        str: Исходник с константами палитры, определениями
        ``CustomNpc``/``CustomSquad``, данными проекта и функцией
        ``create_project()``.

    Raises:
        TypeError: Если ``project`` не является :class:`aqm.ModProject`.
        ValueError: Для нефинитного ``float`` (``GRAPH-FLOAT-001``).
    """
    if not isinstance(project, ModProject):
        raise TypeError(
            "project должен быть ModProject, получено "
            f"{type(project).__name__}."
        )
    resolved_palette = (
        normalize_palette(palette)
        if palette is not None
        else default_palette(project)
    )
    if info_portions is None:
        from desktop_app.graph_model import collect_info_portions

        infos = collect_info_portions(project)
    else:
        infos = []
        for value in info_portions:
            name = str(value or "").strip()
            if name and name not in infos:
                infos.append(name)
    index = PaletteIndex(resolved_palette, infos)
    project_data = project.model_dump(mode="python")
    project_data.pop("npcs", None)
    project_data.pop("squads", None)
    project_name = " ".join(str(project.name).split()) or "Без имени"
    title = project_name.replace('"""', "'''")
    palette_literal = render_literal(resolved_palette)
    project_literal = render_literal(project_data, (), index)
    constants = _palette_constants(resolved_palette, infos)
    infos_literal = render_literal(infos)
    npc_literal = _render_model_calls("CustomNpc", project.npcs, index)
    squad_literal = _render_model_calls("CustomSquad", project.squads, index)
    return (
        '"""Сгенерировано Anomaly Quest Studio.\n'
        "\n"
        f"Проект: {title}\n"
        "Файл пересоздаётся целиком при изменении модели или палитры.\n"
        '"""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        "from aqm import CustomNpc, CustomSquad, ModProject\n"
        "\n"
        "#: Константы палитры проекта.\n"
        f"{constants}\n"
        "\n"
        "#: Актуальная палитра редактора (4 категории).\n"
        f"PALETTE: dict[str, list[dict]] = {palette_literal}\n"
        "\n"
        "#: Инфопоршни проекта.\n"
        f"INFO_PORTIONS: list[str] = {infos_literal}\n"
        "\n"
        "#: Кастомные NPC проекта.\n"
        f"NPC_DEFINITIONS: dict[str, CustomNpc] = {npc_literal}\n"
        "\n"
        "#: Кастомные отряды проекта.\n"
        f"SQUAD_DEFINITIONS: dict[str, CustomSquad] = {squad_literal}\n"
        "\n"
        "#: Полный дамп проекта (без npcs/squads), пригодный для валидации.\n"
        f"PROJECT_DATA: dict = {project_literal}\n"
        "\n"
        "\n"
        "def create_project() -> ModProject:\n"
        '    """Собирает модель проекта из данных этого файла."""\n'
        "    data = dict(PROJECT_DATA)\n"
        '    data["npcs"] = {\n'
        "        key: npc.model_dump() for key, npc in NPC_DEFINITIONS.items()\n"
        "    }\n"
        '    data["squads"] = {\n'
        "        key: squad.model_dump()\n"
        "        for key, squad in SQUAD_DEFINITIONS.items()\n"
        "    }\n"
        "    return ModProject.model_validate(data)\n"
        "\n"
        "\n"
        'if __name__ == "__main__":\n'
        "    create_project()\n"
    )
