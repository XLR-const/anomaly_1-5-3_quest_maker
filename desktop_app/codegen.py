"""Генератор чистого Python-скрипта проекта для Anomaly Quest Studio.

Скрипт полностью пересобирается при любом изменении модели или палитры:
сверху выводятся константы ``SMART_*``/``NPC_*``/``SQUAD_*``/``ITEM_*`` и
константа ``PALETTE``, затем определения ``CustomNpc``/``CustomSquad`` и
фабрика :func:`create_project`, возвращающая готовый :class:`aqm.ModProject`.

Модуль не импортирует Dear PyGui и пригоден для юнит-тестов.
"""

from __future__ import annotations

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

#: Типы действий, ссылающиеся на предметы.
_ITEM_TYPES = frozenset(
    {"give_item", "remove_item", "take_item", "spawn_npc_item"}
)

#: Ключи, значения которых являются алиасами смарт-террейнов.
_SMART_KEYS = ("smart_alias", "spawn_smart", "target_smart")

#: Ключи, значения которых являются алиасами отрядов.
_SQUAD_KEYS = ("squad_alias", "enemy_squad_alias", "ally_squad_alias")

_IDENTIFIER_CLEAN = re.compile(r"[^A-Za-z0-9_]+")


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


def _palette_constants(palette: dict[str, list[dict[str, Any]]]) -> str:
    """Создаёт блок констант ``SMART_...``/``NPC_...``/``SQUAD_...``/``ITEM_...``.

    Args:
        palette (dict[str, list[dict[str, Any]]]): Нормализованная палитра.

    Returns:
        str: Строки вида ``SMART_ESC_SMART: str = "esc.smart"``.
    """
    lines: list[str] = []
    used: set[str] = set()
    for category in PALETTE_CATEGORIES:
        prefix = PALETTE_PREFIXES[category]
        for entry in palette.get(category, []):
            item_id = str(entry.get("id") or "").strip()
            if not item_id:
                continue
            body = _IDENTIFIER_CLEAN.sub("_", item_id).strip("_").upper()
            name = f"{prefix}_{body or 'VALUE'}"
            if name[0].isdigit():
                name = f"_{name}"
            candidate = name
            index = 2
            while candidate in used:
                candidate = f"{name}_{index}"
                index += 1
            used.add(candidate)
            lines.append(f"{candidate}: str = {item_id!r}")
    return "\n".join(lines) if lines else "# Палитра пуста."


def _render_model_calls(
    class_name: str,
    models: dict[str, Any],
) -> str:
    """Рендерит словарь Pydantic-моделей вызовами конструктора.

    Args:
        class_name (str): ``CustomNpc`` или ``CustomSquad``.
        models (dict[str, Any]): Модели проекта по ключам.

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
            lines.append(f"        {field}={_format_literal(value, 84)},")
        lines.append("    ),")
    lines.append("}")
    return "\n".join(lines)


def generate_python_script(
    project: ModProject,
    palette: dict[str, Any] | None = None,
) -> str:
    """Полностью перегенерирует исполняемый Python-скрипт проекта.

    Args:
        project (ModProject): Текущая модель проекта.
        palette (dict[str, Any] | None): Палитра редактора из четырёх
            категорий. ``None`` — палитра выводится автоматически.

    Returns:
        str: Исходник с константами палитры, определениями
        ``CustomNpc``/``CustomSquad``, данными проекта и функцией
        ``create_project()``.

    Raises:
        TypeError: Если ``project`` не является :class:`aqm.ModProject`.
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
    project_data = project.model_dump(mode="python")
    project_data.pop("npcs", None)
    project_data.pop("squads", None)
    project_name = " ".join(str(project.name).split()) or "Без имени"
    title = project_name.replace('"""', "'''")
    palette_literal = _format_literal(resolved_palette, width=88)
    project_literal = _format_literal(project_data, width=100)
    constants = _palette_constants(resolved_palette)
    npc_literal = _render_model_calls("CustomNpc", project.npcs)
    squad_literal = _render_model_calls("CustomSquad", project.squads)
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
