"""Центральная зона: холст графа, карта сюжета и живой Python-код.

Публичный API:
    build(parent, state) -> dict[str, int]
    refresh_code(tags, state) -> None
    refresh_map(tags, state) -> None
"""

from __future__ import annotations

import dearpygui.dearpygui as dpg

from desktop_app.state import StudioState

#: Фиксированный тег поля «Код (.py)» для внешнего обновления.
CODE_INPUT_TAG = "studio_code_input"


def build(
    parent: int | str,
    state: StudioState,
) -> dict[str, int]:
    """Строит центральные вкладки редактора.

    Args:
        parent (int | str): Контейнер центральной зоны.
        state (StudioState): Состояние редактора.

    Returns:
        dict[str, int]: Теги ``tab_bar``, ``node_editor``, ``code_input``,
        ``map_container``.
    """
    tags: dict[str, int] = {}
    with dpg.tab_bar(parent=parent) as tab_bar:
        tags["tab_bar"] = tab_bar
        with dpg.tab(label="Холст графа"):
            with dpg.child_window(height=-1, width=-1):
                tags["node_editor"] = dpg.add_node_editor(
                    width=-1,
                    height=-1,
                    minimap=True,
                    minimap_location=dpg.mvNodeMiniMap_Location_BottomRight,
                    delink_callback=lambda *_: None,
                )
        with dpg.tab(label="Карта всего сюжета"):
            tags["map_container"] = dpg.add_child_window(
                height=-1, width=-1
            )
            refresh_map(tags, state)
        with dpg.tab(label="Код (.py)"):
            tags["code_input"] = dpg.add_input_text(
                tag=CODE_INPUT_TAG,
                multiline=True,
                readonly=True,
                width=-1,
                height=-1,
                default_value=state.live_python_code,
            )
    return tags


def refresh_code(tags: dict[str, int], state: StudioState) -> None:
    """Обновляет текст вкладки «Код (.py)».

    Args:
        tags (dict[str, int]): Теги, возвращённые :func:`build`.
        state (StudioState): Состояние редактора.
    """
    tag = tags.get("code_input")
    if tag and dpg.does_item_exist(tag):
        dpg.set_value(tag, state.live_python_code)


def refresh_map(tags: dict[str, int], state: StudioState) -> None:
    """Пересоздаёт обзор карты сюжета.

    Args:
        tags (dict[str, int]): Теги, возвращённые :func:`build`.
        state (StudioState): Состояние редактора.
    """
    container = tags.get("map_container")
    if not container or not dpg.does_item_exist(container):
        return
    dpg.delete_item(container, children_only=True)
    dpg.add_text(
        f"Проект: {state.project.name}",
        parent=container,
        color=(170, 205, 245),
    )
    dpg.add_text(
        f"Квестов: {len(state.project.quests)} · "
        f"диалогов: {len(state.project.dialogs)} · "
        f"NPC: {len(state.project.npcs)} · "
        f"отрядов: {len(state.project.squads)}",
        parent=container,
    )
    dpg.add_separator(parent=container)
    if not state.project.quests:
        dpg.add_text(
            "Сюжет пуст. Создайте квест вкладкой «+ Новый квест».",
            parent=container,
            color=(150, 150, 150),
        )
        return
    for quest_id, quest in state.project.quests.items():
        with dpg.collapsing_header(
            label=f"{quest_id} — {quest.title_ru or quest.title_en or 'без названия'}",
            parent=container,
        ):
            dpg.add_text(f"Этапов: {len(quest.stages)}")
            for stage_id, stage in quest.stages.items():
                dpg.add_text(
                    f"  {stage_id}. {stage.title_ru or stage.title_en or '—'}"
                )
