"""Левая верхняя зона: элементы графа и палитра проекта.

Публичный API:
    build(parent, state, actions) -> dict[str, int]
    refresh_palette(container, state) -> None

``actions`` может содержать ``add_node(kind)``.
"""

from __future__ import annotations

from typing import Any

import dearpygui.dearpygui as dpg

from desktop_app.codegen import PALETTE_CATEGORIES
from desktop_app.state import StudioState

#: Кнопки-заглушки будущего конструктора узлов.
NODE_BUTTONS: tuple[tuple[str, str], ...] = (
    ("stage_contour", "Контур этапа (Stage)"),
    ("npc_line", "Реплика NPC"),
    ("player_line", "Реплика Игрока"),
    ("condition", "Условие (Condition)"),
    ("action", "Действие (Action)"),
)

#: Человекочитаемые подписи категорий палитры.
CATEGORY_TITLES: dict[str, str] = {
    "smarts": "Смарт-террейны",
    "npcs": "NPC",
    "squads": "Отряды",
    "items": "Предметы",
    "infos": "Инфопоршни",
}


def _call(actions: Any, name: str, *args: Any) -> None:
    """Вызывает действие из объекта или словаря.

    Args:
        actions (Any): Объект/словарь действий.
        name (str): Имя действия.
        *args (Any): Аргументы.
    """
    if actions is None:
        return
    target = (
        actions.get(name)
        if isinstance(actions, dict)
        else getattr(actions, name, None)
    )
    if callable(target):
        target(*args)


def build(
    parent: int | str,
    state: StudioState,
    actions: Any = None,
) -> dict[str, int]:
    """Строит панель элементов графа и палитры.

    Args:
        parent (int | str): Контейнер левой верхней зоны.
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.

    Returns:
        dict[str, int]: Теги ``tab_bar`` и ``palette_container``.
    """
    tags: dict[str, int] = {}
    with dpg.tab_bar(parent=parent) as tab_bar:
        tags["tab_bar"] = tab_bar
        with dpg.tab(label="Элементы графа"):
            dpg.add_text(
                "Добавить узел на холст:",
                color=(150, 190, 240),
            )
            for kind, label in NODE_BUTTONS:
                dpg.add_button(
                    label=label,
                    width=-1,
                    callback=lambda _s, _a, node_kind=kind: _call(
                        actions, "add_node", node_kind
                    ),
                )
            dpg.add_spacer(height=6)
            dpg.add_text(
                "Каркас 5.1: узлы пока не создаются.",
                wrap=280,
                color=(150, 150, 150),
            )
        with dpg.tab(label="Палитра проекта"):
            tags["palette_container"] = dpg.add_child_window(
                height=-1, width=-1
            )
            refresh_palette(tags["palette_container"], state)
    return tags


def refresh_palette(container: int | str, state: StudioState) -> None:
    """Пересоздаёт дерево категорий палитры.

    Args:
        container (int | str): Тег контейнера палитры.
        state (StudioState): Состояние редактора.
    """
    dpg.delete_item(container, children_only=True)
    for category in PALETTE_CATEGORIES:
        values = list(state.palette.get(category) or [])
        title = CATEGORY_TITLES.get(category, category)
        with dpg.collapsing_header(
            label=f"{title} ({len(values)})",
            parent=container,
            default_open=category in {"npcs", "squads"},
        ):
            if not values:
                dpg.add_text(
                    "Категория пуста.",
                    color=(140, 140, 140),
                )
                continue
            for value in values:
                dpg.add_selectable(label=str(value))
