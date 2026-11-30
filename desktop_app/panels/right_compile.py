"""Правая колонка: окно компиляции и логи/валидация.

Публичный API:
    build(parent, state, actions) -> dict[str, int]
    refresh(tags, state) -> None

``actions`` может содержать ``validate()``, ``build()``, ``build_current()``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import dearpygui.dearpygui as dpg

from desktop_app.state import StudioState

#: Теги блока рисков наград и строк замечаний.
REWARD_RISKS_TAG = "studio_reward_risks"
ISSUE_ROW_PREFIX = "studio_issue_row::"

#: Цвета уровней замечаний.
_SEVERITY_COLORS: dict[str, tuple[int, int, int]] = {
    "error": (240, 110, 110),
    "warning": (240, 200, 100),
    "info": (150, 200, 255),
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
    """Строит окно компиляции и панель логов.

    Args:
        parent (int | str): Контейнер правой колонки.
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.

    Returns:
        dict[str, int]: Теги полей, таблицы и лога.
    """
    tags: dict[str, int] = {}
    with dpg.child_window(height=318, width=-1):
        dpg.add_text("ОКНО КОМПИЛЯЦИИ", color=(170, 205, 245))
        dpg.add_separator()
        tags["output_input"] = dpg.add_input_text(
            label="output",
            default_value=str(state.output_dir),
            width=-1,
            callback=lambda _s, value: _set_output_dir(state, value),
        )
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Проверить (Validate)",
                width=185,
                callback=lambda: _call(actions, "validate"),
            )
            dpg.add_button(
                label="Собрать весь сюжет",
                width=-1,
                callback=lambda: _call(actions, "build"),
            )
        dpg.add_button(
            label="Собрать текущий квест",
            width=-1,
            callback=lambda: _call(actions, "build_current"),
        )
        dpg.add_separator()
        dpg.add_text("Риски наград", color=(150, 190, 240))
        tags["reward_risks"] = dpg.add_child_window(
            tag=REWARD_RISKS_TAG,
            height=96,
            width=-1,
            border=True,
        )
        tags["status_text"] = dpg.add_text(
            "Готово. Проверка и сборка запускаются только кнопками.",
            color=(150, 150, 150),
            wrap=390,
        )

    with dpg.child_window(height=-1, width=-1):
        dpg.add_text("ЛОГИ И ВАЛИДАЦИЯ", color=(170, 205, 245))
        with dpg.tab_bar():
            with dpg.tab(label="Валидация"):
                tags["issues_table"] = dpg.add_table(
                    header_row=False,
                    row_background=True,
                    borders_innerH=True,
                    borders_innerV=True,
                    policy=dpg.mvTable_SizingStretchProp,
                )
            with dpg.tab(label="Лог сборки"):
                tags["build_log"] = dpg.add_input_text(
                    multiline=True,
                    readonly=True,
                    width=-1,
                    height=-1,
                    default_value=state.build_log,
                )
        refresh(tags, state)
    return tags


def _on_issue_click(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Фокусирует узел графа по клику на замечание ``R2``.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ``target_id`` замечания.
    """
    if not user_data:
        return
    node_id = str(user_data)
    from desktop_app.panels import center_canvas

    try:
        center_canvas.focus_node(None, node_id)
    except Exception:  # noqa: BLE001 - холст может быть не построен
        pass


def _refresh_reward_risks(
    tags: dict[str, int], state: StudioState
) -> None:
    """Показывает ``find_phrase_reward_conflicts`` в блоке рисков.

    Args:
        tags (dict[str, int]): Теги панели.
        state (StudioState): Состояние редактора.
    """
    container = tags.get("reward_risks") or REWARD_RISKS_TAG
    if not dpg.does_item_exist(container):
        return
    dpg.delete_item(container, children_only=True)
    try:
        from aqm.core.models import find_phrase_reward_conflicts

        conflicts = list(find_phrase_reward_conflicts(state.project))
    except Exception as exc:  # noqa: BLE001 - блок не должен ломать UI
        dpg.add_text(
            f"Проверка недоступна: {exc}",
            parent=container,
            color=(240, 200, 100),
            wrap=340,
        )
        return
    if not conflicts:
        dpg.add_text(
            "Конфликтов наград не найдено.",
            parent=container,
            color=(150, 150, 150),
        )
        return
    for conflict in conflicts:
        dpg.add_text(f"! {conflict}", parent=container, wrap=340,
                     color=(240, 200, 100))


def _set_output_dir(state: StudioState, value: str) -> None:
    """Обновляет каталог сборки в состоянии.

    Args:
        state (StudioState): Состояние редактора.
        value (str): Новый путь.
    """
    text = str(value).strip()
    state.output_dir = Path(text) if text else Path("output")


def refresh(tags: dict[str, int], state: StudioState) -> None:
    """Обновляет таблицу замечаний, лог и строку статуса.

    Args:
        tags (dict[str, int]): Теги, возвращённые :func:`build`.
        state (StudioState): Состояние редактора.
    """
    table = tags.get("issues_table")
    if table and dpg.does_item_exist(table):
        dpg.delete_item(table, children_only=True)
        for column in ("", "Уровень", "Код", "Объект", "Сообщение",
                       "Подсказка"):
            dpg.add_table_column(parent=table, label=column)
        with dpg.table_row(parent=table):
            dpg.add_text("→")
            dpg.add_text("Уровень")
            dpg.add_text("Код")
            dpg.add_text("Объект")
            dpg.add_text("Сообщение")
            dpg.add_text("Подсказка")
        if not state.issues:
            with dpg.table_row(parent=table):
                dpg.add_text("—")
                dpg.add_text("—")
                dpg.add_text("—")
                dpg.add_text("—")
                dpg.add_text("Замечаний нет.")
                dpg.add_text("—")
        else:
            for index, issue in enumerate(state.issues):
                with dpg.table_row(parent=table):
                    dpg.add_button(
                        label="→",
                        tag=f"{ISSUE_ROW_PREFIX}{index}",
                        small=True,
                        user_data=issue.target_id,
                        callback=_on_issue_click,
                    )
                    dpg.add_text(
                        issue.severity,
                        color=_SEVERITY_COLORS.get(
                            issue.severity, (220, 220, 220)
                        ),
                    )
                    dpg.add_text(issue.code)
                    dpg.add_text(issue.target_id)
                    dpg.add_text(issue.message, wrap=260)
                    dpg.add_text(issue.hint, wrap=260)
    _refresh_reward_risks(tags, state)
    log = tags.get("build_log")
    if log and dpg.does_item_exist(log):
        dpg.set_value(log, state.build_log)
    status = tags.get("status_text")
    if status and dpg.does_item_exist(status):
        errors = sum(1 for issue in state.issues if issue.severity == "error")
        warnings = sum(
            1 for issue in state.issues if issue.severity == "warning"
        )
        if state.issues:
            dpg.set_value(
                status,
                f"Проверка: ошибок {errors}, предупреждений {warnings}.",
            )
        elif state.build_log:
            dpg.set_value(status, "Сборка завершена — см. лог сборки.")
        else:
            dpg.set_value(
                status,
                "Готово. Проверка и сборка запускаются только кнопками.",
            )
