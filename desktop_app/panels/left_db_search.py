"""Левая нижняя зона: поиск по БД и история поиска (каркас).

Публичный API:
    build(parent, state) -> dict[str, int]
    refresh_history(container, state) -> None
"""

from __future__ import annotations

import dearpygui.dearpygui as dpg

from desktop_app.state import StudioState


def build(
    parent: int | str,
    state: StudioState,
) -> dict[str, int]:
    """Строит вкладки поиска по базе данных.

    Args:
        parent (int | str): Контейнер левой нижней зоны.
        state (StudioState): Состояние редактора (история поиска).

    Returns:
        dict[str, int]: Теги ``tab_bar``, ``search_input``, ``results_table``
        и ``history_container``.
    """
    tags: dict[str, int] = {}
    with dpg.tab_bar(parent=parent) as tab_bar:
        tags["tab_bar"] = tab_bar
        with dpg.tab(label="Поиск по БД"):
            with dpg.group(horizontal=True):
                tags["search_input"] = dpg.add_input_text(
                    hint="Имя, секция или ID...",
                    width=-90,
                    on_enter=True,
                )
                dpg.add_button(
                    label="Найти",
                    width=80,
                    callback=lambda: _stub_search(state),
                )
            dpg.add_text(
                "Поиск по anomaly_db.sqlite появится в следующей итерации.",
                color=(150, 150, 150),
                wrap=290,
            )
            tags["results_table"] = dpg.add_table(
                header_row=True,
                row_background=True,
                borders_innerH=True,
                height=-1,
                policy=dpg.mvTable_SizingStretchProp,
            )
            with dpg.table_row(parent=tags["results_table"]):
                dpg.add_text("Секция")
                dpg.add_text("Название")
                dpg.add_text("Тип")
        with dpg.tab(label="История поиска"):
            tags["history_container"] = dpg.add_child_window(
                height=-1, width=-1
            )
            refresh_history(tags["history_container"], state)
    return tags


def _stub_search(state: StudioState) -> None:
    """Заглушка поиска: фиксирует запрос в истории.

    Args:
        state (StudioState): Состояние редактора.
    """
    state.notify()


def refresh_history(container: int | str, state: StudioState) -> None:
    """Пересоздаёт список истории поиска.

    Args:
        container (int | str): Тег контейнера истории.
        state (StudioState): Состояние редактора.
    """
    dpg.delete_item(container, children_only=True)
    history = getattr(state, "search_history", [])
    if not history:
        dpg.add_text(
            "История поиска пуста.",
            parent=container,
            color=(140, 140, 140),
        )
        return
    for query in history:
        dpg.add_text(str(query), parent=container)
