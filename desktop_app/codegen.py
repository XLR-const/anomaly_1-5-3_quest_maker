"""Генератор чистого Python-скрипта проекта для Anomaly Quest Studio.

Скрипт полностью пересобирается при любом изменении модели или палитры:
сверху выводится актуальная константа ``PALETTE``, затем данные проекта и
фабрика :func:`create_project`, возвращающая готовый :class:`aqm.ModProject`.

Модуль не импортирует Dear PyGui и пригоден для юнит-тестов.
"""

from __future__ import annotations

import pprint
from typing import Any, Iterable

from aqm import ModProject

#: Категории палитры проекта в фиксированном порядке.
PALETTE_CATEGORIES: tuple[str, ...] = (
    "smarts",
    "npcs",
    "squads",
    "items",
    "infos",
)

#: Типы условий/действий, ссылающиеся на инфопоршни.
_INFO_TYPES = frozenset({"has_info", "dont_has_info", "give_info", "remove_info"})

#: Типы действий, ссылающиеся на предметы.
_ITEM_TYPES = frozenset(
    {"give_item", "remove_item", "take_item", "spawn_npc_item"}
)

#: Ключи, значения которых являются алиасами смарт-террейнов.
_SMART_KEYS = ("smart_alias", "spawn_smart", "target_smart")

#: Ключи, значения которых являются алиасами отрядов.
_SQUAD_KEYS = ("squad_alias", "enemy_squad_alias", "ally_squad_alias")


def _unique(values: Iterable[Any]) -> list[str]:
    """Возвращает уникальные непустые строки в исходном порядке.

    Args:
        values (Iterable[Any]): Произвольные значения палитры.

    Returns:
        list[str]: Очищенные строки без дубликатов.
    """
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if isinstance(value, dict):
            value = (
                value.get("alias")
                or value.get("section")
                or value.get("id")
                or value.get("name")
                or value.get("value")
            )
        if value is None:
            continue
        text = str(value).strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def normalize_palette(palette: dict[str, Any] | None) -> dict[str, list[str]]:
    """Приводит палитру к каноническому виду ``{категория: [строки]}``.

    Args:
        palette (dict[str, Any] | None): Пользовательская палитра; значения
            категорий могут быть списками строк или словарей с полями
            ``alias``/``section``/``id``/``name``/``value``.

    Returns:
        dict[str, list[str]]: Все пять категорий, даже если они пусты.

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
    normalized: dict[str, list[str]] = {}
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
    infos: set[str],
) -> None:
    """Рекурсивно собирает ссылки палитры из дампа моделей проекта.

    Args:
        node (Any): Текущий узел дампа Pydantic (dict/list/скаляр).
        smarts (set[str]): Накопитель алиасов смарт-террейнов.
        squads (set[str]): Накопитель алиасов отрядов.
        items (set[str]): Накопитель секций предметов.
        infos (set[str]): Накопитель инфопоршней.
    """
    if isinstance(node, dict):
        node_type = node.get("type")
        info = node.get("info")
        if node_type in _INFO_TYPES and info:
            infos.add(str(info))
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
            _walk_references(value, smarts, squads, items, infos)
    elif isinstance(node, (list, tuple)):
        for value in node:
            _walk_references(value, smarts, squads, items, infos)


def default_palette(project: ModProject) -> dict[str, list[str]]:
    """Строит палитру по умолчанию из содержимого проекта.

    Args:
        project (ModProject): Проект, для которого нужна палитра.

    Returns:
        dict[str, list[str]]: Категории ``smarts``/``npcs``/``squads``/
        ``items``/``infos``, заполненные ссылками из моделей.
    """
    smarts: set[str] = set()
    squads: set[str] = set()
    items: set[str] = set()
    infos: set[str] = set()
    _walk_references(project.model_dump(mode="python"), smarts, squads, items, infos)
    return normalize_palette(
        {
            "smarts": sorted(smarts),
            "npcs": sorted(str(key) for key in project.npcs),
            "squads": sorted(squads | {str(key) for key in project.squads}),
            "items": sorted(items),
            "infos": sorted(infos),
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


def generate_python_script(
    project: ModProject,
    palette: dict[str, Any] | None = None,
) -> str:
    """Полностью перегенерирует исполняемый Python-скрипт проекта.

    Args:
        project (ModProject): Текущая модель проекта.
        palette (dict[str, Any] | None): Палитра редактора. ``None`` —
            палитра выводится автоматически из проекта.

    Returns:
        str: Исходник с ``from aqm import ModProject``, константой
        ``PALETTE``, данными проекта и функцией ``create_project()``.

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
    project_name = " ".join(str(project.name).split()) or "Без имени"
    title = project_name.replace('"""', "'''")
    palette_literal = _format_literal(resolved_palette, width=88)
    project_literal = _format_literal(project_data, width=100)
    return (
        '"""Сгенерировано Anomaly Quest Studio.\n'
        "\n"
        f"Проект: {title}\n"
        "Файл пересоздаётся целиком при изменении модели или палитры.\n"
        '"""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        "from aqm import ModProject\n"
        "\n"
        "#: Актуальная палитра редактора (алиасы и секции по категориям).\n"
        f"PALETTE: dict[str, list[str]] = {palette_literal}\n"
        "\n"
        "#: Полный дамп проекта, пригодный для ModProject.model_validate.\n"
        f"PROJECT_DATA: dict = {project_literal}\n"
        "\n"
        "\n"
        "def create_project() -> ModProject:\n"
        '    """Собирает модель проекта из данных этого файла."""\n'
        "    return ModProject.model_validate(PROJECT_DATA)\n"
        "\n"
        "\n"
        'if __name__ == "__main__":\n'
        "    create_project()\n"
    )
