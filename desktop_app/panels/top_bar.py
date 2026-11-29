"""Верхняя панель: меню «Файл/Главная/Вид» и вкладки сюжета/квестов.

Публичный API:
    build(parent, state, actions) -> dict[str, int]
    refresh_tabs(tab_bar, state, actions) -> None

При выборе вкладки «+ Новый квест» открывается модальное окно с
автоматическим ID (``quest_2`` и т.д.) и названием (RUS). На вкладке квеста
доступны «Переименовать» и «Удалить квест».

``actions`` — объект или словарь с необязательными callable-полями:
``new_project``, ``open_project``, ``save_project``, ``import_py``,
``export_py``, ``exit_app``, ``reset_layout``, ``toggle_logs``,
``show_home``.
"""

from __future__ import annotations

from typing import Any

import dearpygui.dearpygui as dpg

from desktop_app.state import StudioState
from desktop_app.theme import get_dpi_scale

MAP_TAB = "Карта всего сюжета"
NEW_QUEST_TAB = "+ Новый квест"

#: Шаг ручного масштабирования шрифта в меню «Вид».
FONT_SCALE_STEP = 0.1

#: Допустимые границы ручного масштабирования шрифта.
FONT_SCALE_MIN = 0.8
FONT_SCALE_MAX = 2.0

#: Фиксированный тег верхней панели вкладок (нужен модальным окнам).
TOP_TAB_BAR = "studio_top_tab_bar"

#: Теги модального окна создания квеста.
MODAL_NEW_QUEST = "studio_modal_new_quest"
INPUT_NEW_ID = "studio_input_new_quest_id"
INPUT_NEW_TITLE = "studio_input_new_quest_title"
ERROR_NEW_QUEST = "studio_error_new_quest"

#: Теги модального окна переименования квеста.
MODAL_RENAME_QUEST = "studio_modal_rename_quest"
INPUT_RENAME_ID = "studio_input_rename_quest_id"
INPUT_RENAME_TITLE = "studio_input_rename_quest_title"
ERROR_RENAME_QUEST = "studio_error_rename_quest"

#: Теги модального окна удаления квеста.
MODAL_DELETE_QUEST = "studio_modal_delete_quest"
TEXT_DELETE_QUEST = "studio_text_delete_quest"
ERROR_DELETE_QUEST = "studio_error_delete_quest"

_ERROR_COLOR = (240, 110, 110)


def _call(actions: Any, name: str, *args: Any) -> None:
    """Вызывает действие из объекта или словаря, если оно задано.

    Args:
        actions (Any): Объект/словарь действий или ``None``.
        name (str): Имя действия.
        *args (Any): Аргументы действия.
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


def _px(value: float) -> int:
    """Масштабирует размер интерфейса по системному DPI.

    Args:
        value (float): Базовый размер в логических пикселях.

    Returns:
        int: Размер с учётом ``get_dpi_scale()``.
    """
    return max(1, int(value * get_dpi_scale()))


def _change_font_scale(delta: float) -> None:
    """Изменяет глобальный масштаб шрифта Dear PyGui на ``delta``.

    Args:
        delta (float): Шаг изменения (например, ``+0.1`` или ``-0.1``).
    """
    try:
        current = float(dpg.get_global_font_scale())
    except Exception:  # noqa: BLE001 - контекст ещё не готов
        current = 1.0
    target = round(current + delta, 2)
    target = min(FONT_SCALE_MAX, max(FONT_SCALE_MIN, target))
    dpg.set_global_font_scale(target)


def _reset_font_scale() -> None:
    """Сбрасывает глобальный масштаб шрифта к ``1.0``."""
    dpg.set_global_font_scale(1.0)


def build(
    parent: int | str,
    state: StudioState,
    actions: Any = None,
) -> dict[str, int]:
    """Строит меню и панель вкладок.

    Args:
        parent (int | str): Контейнер верхней зоны.
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.

    Returns:
        dict[str, int]: Теги ``menu_bar`` и ``tab_bar``.
    """
    tags: dict[str, int] = {}
    tags["menu_bar"] = dpg.add_menu_bar(parent=parent)
    with dpg.menu(label="Файл", parent=tags["menu_bar"]):
        dpg.add_menu_item(
            label="Новый проект",
            callback=lambda: _call(actions, "new_project"),
        )
        dpg.add_menu_item(
            label="Открыть .aqmproj",
            callback=lambda: _call(actions, "open_project"),
        )
        dpg.add_menu_item(
            label="Сохранить .aqmproj",
            callback=lambda: _call(actions, "save_project"),
        )
        dpg.add_separator()
        dpg.add_menu_item(
            label="Импорт из .py",
            callback=lambda: _call(actions, "import_py"),
        )
        dpg.add_menu_item(
            label="Экспорт в .py",
            callback=lambda: _call(actions, "export_py"),
        )
        dpg.add_separator()
        dpg.add_menu_item(
            label="Выход",
            callback=lambda: _call(actions, "exit_app"),
        )
    with dpg.menu(label="Главная", parent=tags["menu_bar"]):
        dpg.add_menu_item(
            label="Карта всего сюжета",
            callback=lambda: _call(actions, "show_home"),
        )
    with dpg.menu(label="Вид", parent=tags["menu_bar"]):
        dpg.add_menu_item(
            label="Сбросить расположение панелей",
            callback=lambda: _call(actions, "reset_layout"),
        )
        dpg.add_menu_item(
            label="Показать/скрыть логи",
            callback=lambda: _call(actions, "toggle_logs"),
        )
        dpg.add_separator()
        dpg.add_menu_item(
            label="Крупнее",
            callback=lambda: _change_font_scale(FONT_SCALE_STEP),
        )
        dpg.add_menu_item(
            label="Мельче",
            callback=lambda: _change_font_scale(-FONT_SCALE_STEP),
        )
        dpg.add_menu_item(
            label="Сбросить масштаб",
            callback=_reset_font_scale,
        )

    tags["tab_bar"] = dpg.add_tab_bar(
        parent=parent,
        tag=TOP_TAB_BAR,
        callback=lambda sender, app_data: _on_tab_selected(
            sender, app_data, state, actions
        ),
    )
    refresh_tabs(tags["tab_bar"], state, actions)
    return tags


def refresh_tabs(
    tab_bar: int | str,
    state: StudioState,
    actions: Any = None,
) -> None:
    """Пересоздаёт вкладки «Карта всего сюжета | квесты | + Новый квест».

    Args:
        tab_bar (int | str): Тег панели вкладок.
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    if not dpg.does_item_exist(tab_bar):
        return
    dpg.delete_item(tab_bar, children_only=True)
    state.tab_tags = {}
    selected_tag: int | None = None
    for index, label in enumerate(state.tab_labels()):
        quest = state.project.quests.get(label)
        if quest is not None:
            title = str(quest.title_ru or "").strip()
            if not title:
                title = str(getattr(quest, "name", "") or "").strip()
            display_label = title or quest.id or label
        else:
            display_label = label
        tab_tag = dpg.add_tab(
            label=display_label,
            tag=f"studio_top_tab_{index}",
            parent=tab_bar,
        )
        state.tab_tags[label] = tab_tag
        if label == state.active_tab:
            selected_tag = tab_tag
        if label == MAP_TAB:
            dpg.add_text(
                "Карта всего сюжета: обзор квестов, диалогов и связей.",
                parent=tab_tag,
                wrap=_px(900),
            )
        elif label == NEW_QUEST_TAB:
            dpg.add_text(
                "Создание нового квеста с автоматическим ID.",
                parent=tab_tag,
                color=(150, 150, 150),
            )
            dpg.add_button(
                label="Открыть форму нового квеста",
                parent=tab_tag,
                callback=lambda: _open_new_quest_modal(state, actions),
            )
        else:
            header = f"Квест: {label}"
            if display_label != label:
                header += f" — {display_label}"
            dpg.add_text(header, parent=tab_tag)
            with dpg.group(horizontal=True, parent=tab_tag):
                dpg.add_button(
                    label="Сделать активным",
                    callback=lambda _s, _a, quest_id=label: set_active_quest(
                        state, quest_id
                    ),
                )
                dpg.add_button(
                    label="Переименовать",
                    callback=lambda _s, _a, quest_id=label: (
                        _open_rename_quest_modal(state, actions, quest_id)
                    ),
                )
                dpg.add_button(
                    label="Удалить квест",
                    callback=lambda _s, _a, quest_id=label: (
                        _open_delete_quest_modal(state, actions, quest_id)
                    ),
                )
    if selected_tag is not None:
        dpg.set_value(tab_bar, selected_tag)


def set_active_quest(state: StudioState, quest_id: str) -> None:
    """Делает квест активным для «Собрать текущий квест».

    Args:
        state (StudioState): Состояние редактора.
        quest_id (str): ID квеста.
    """
    state.active_quest = quest_id
    state.active_tab = quest_id
    state.notify()


def _label_from_selection(
    state: StudioState, sender: int | str, app_data: Any
) -> str | None:
    """Определяет подпись выбранной вкладки по данным callback.

    Args:
        state (StudioState): Состояние редактора.
        sender (int | str): Тег панели вкладок.
        app_data (Any): Значение, переданное Dear PyGui.

    Returns:
        str | None: Подпись вкладки или ``None``.
    """
    candidate = app_data
    if candidate is None:
        try:
            candidate = dpg.get_value(sender)
        except Exception:  # noqa: BLE001 - элемент мог быть пересоздан
            return None
    for label, tag in state.tab_tags.items():
        try:
            shown_label = dpg.get_item_label(tag)
        except Exception:  # noqa: BLE001 - вкладка могла быть пересоздана
            shown_label = None
        if candidate in (label, tag, shown_label):
            return label
        if str(candidate) == str(tag):
            return label
    return str(candidate) if isinstance(candidate, str) else None


def _on_tab_selected(
    sender: int | str,
    app_data: Any,
    state: StudioState,
    actions: Any,
) -> None:
    """Открывает форму создания при выборе вкладки «+ Новый квест».

    Args:
        sender (int | str): Тег панели вкладок.
        app_data (Any): Данные выбора вкладки.
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    if _label_from_selection(state, sender, app_data) != NEW_QUEST_TAB:
        return
    _open_new_quest_modal(state, actions)
    previous = state.active_tab
    previous_tag = state.tab_tags.get(previous) or state.tab_tags.get(MAP_TAB)
    if previous_tag is not None and dpg.does_item_exist(previous_tag):
        dpg.set_value(sender, previous_tag)


# ---------------------------------------------------------------------------
# Модальное окно: создание квеста
# ---------------------------------------------------------------------------


def _ensure_new_quest_modal(state: StudioState, actions: Any) -> None:
    """Лениво создаёт модальное окно создания квеста.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    if dpg.does_item_exist(MODAL_NEW_QUEST):
        return
    with dpg.window(
        tag=MODAL_NEW_QUEST,
        label="Новый квест",
        modal=True,
        show=False,
        width=_px(470),
        height=_px(280),
        no_resize=True,
    ):
        dpg.add_text("ID квеста")
        dpg.add_input_text(tag=INPUT_NEW_ID, width=-1)
        dpg.add_spacer(height=4)
        dpg.add_text("Название (RUS)")
        dpg.add_input_text(tag=INPUT_NEW_TITLE, width=-1)
        dpg.add_spacer(height=4)
        dpg.add_text(
            "", tag=ERROR_NEW_QUEST, color=_ERROR_COLOR, wrap=_px(440)
        )
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Создать",
                width=_px(150),
                callback=lambda: _create_quest_from_modal(state, actions),
            )
            dpg.add_button(
                label="Отмена",
                width=_px(150),
                callback=lambda: dpg.configure_item(
                    MODAL_NEW_QUEST, show=False
                ),
            )


def _open_new_quest_modal(state: StudioState, actions: Any) -> None:
    """Открывает форму нового квеста с автоматическим ID.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    _ensure_new_quest_modal(state, actions)
    dpg.set_value(INPUT_NEW_ID, state.next_quest_id())
    dpg.set_value(INPUT_NEW_TITLE, "")
    dpg.set_value(ERROR_NEW_QUEST, "")
    dpg.configure_item(MODAL_NEW_QUEST, show=True)
    dpg.focus_item(INPUT_NEW_TITLE)


def _create_quest_from_modal(state: StudioState, actions: Any) -> None:
    """Создаёт квест из полей модального окна.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    quest_id = str(dpg.get_value(INPUT_NEW_ID)).strip()
    title = str(dpg.get_value(INPUT_NEW_TITLE)).strip()
    try:
        state.add_quest(quest_id or None, title or None)
    except ValueError as exc:
        dpg.set_value(ERROR_NEW_QUEST, str(exc))
        return
    dpg.configure_item(MODAL_NEW_QUEST, show=False)
    refresh_tabs(TOP_TAB_BAR, state, actions)


# ---------------------------------------------------------------------------
# Модальное окно: переименование квеста
# ---------------------------------------------------------------------------


def _ensure_rename_quest_modal(state: StudioState, actions: Any) -> None:
    """Лениво создаёт модальное окно переименования квеста.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    if dpg.does_item_exist(MODAL_RENAME_QUEST):
        return
    with dpg.window(
        tag=MODAL_RENAME_QUEST,
        label="Переименовать квест",
        modal=True,
        show=False,
        width=_px(470),
        height=_px(280),
        no_resize=True,
    ):
        dpg.add_text("ID квеста")
        dpg.add_input_text(tag=INPUT_RENAME_ID, width=-1)
        dpg.add_spacer(height=4)
        dpg.add_text("Название (RUS)")
        dpg.add_input_text(tag=INPUT_RENAME_TITLE, width=-1)
        dpg.add_spacer(height=4)
        dpg.add_text(
            "", tag=ERROR_RENAME_QUEST, color=_ERROR_COLOR, wrap=_px(440)
        )
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Сохранить",
                width=_px(150),
                callback=lambda: _apply_rename_quest(state, actions),
            )
            dpg.add_button(
                label="Отмена",
                width=_px(150),
                callback=lambda: dpg.configure_item(
                    MODAL_RENAME_QUEST, show=False
                ),
            )


def _open_rename_quest_modal(
    state: StudioState, actions: Any, quest_id: str
) -> None:
    """Открывает форму редактирования ID и названия квеста.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
        quest_id (str): ID редактируемого квеста.
    """
    quest = state.project.quests.get(quest_id)
    if quest is None:
        return
    _ensure_rename_quest_modal(state, actions)
    dpg.set_item_user_data(MODAL_RENAME_QUEST, quest_id)
    dpg.set_value(INPUT_RENAME_ID, quest.id)
    dpg.set_value(INPUT_RENAME_TITLE, quest.title_ru)
    dpg.set_value(ERROR_RENAME_QUEST, "")
    dpg.configure_item(MODAL_RENAME_QUEST, show=True)
    dpg.focus_item(INPUT_RENAME_TITLE)


def _apply_rename_quest(state: StudioState, actions: Any) -> None:
    """Применяет переименование и сразу обновляет вкладки и код.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    old_id = dpg.get_item_user_data(MODAL_RENAME_QUEST)
    if not old_id:
        dpg.set_value(ERROR_RENAME_QUEST, "Не выбран квест для изменения.")
        return
    new_id = str(dpg.get_value(INPUT_RENAME_ID)).strip()
    title = str(dpg.get_value(INPUT_RENAME_TITLE)).strip()
    try:
        state.rename_quest(str(old_id), new_id, title)
    except ValueError as exc:
        dpg.set_value(ERROR_RENAME_QUEST, str(exc))
        return
    dpg.configure_item(MODAL_RENAME_QUEST, show=False)
    refresh_tabs(TOP_TAB_BAR, state, actions)


# ---------------------------------------------------------------------------
# Модальное окно: удаление квеста
# ---------------------------------------------------------------------------


def _ensure_delete_quest_modal(state: StudioState, actions: Any) -> None:
    """Лениво создаёт модальное окно подтверждения удаления.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    if dpg.does_item_exist(MODAL_DELETE_QUEST):
        return
    with dpg.window(
        tag=MODAL_DELETE_QUEST,
        label="Удалить квест",
        modal=True,
        show=False,
        width=_px(500),
        height=_px(240),
        no_resize=True,
    ):
        dpg.add_text("", tag=TEXT_DELETE_QUEST, wrap=_px(470))
        dpg.add_text(
            "Связанные с квестом диалоги также будут удалены.",
            color=(150, 150, 150),
            wrap=_px(470),
        )
        dpg.add_spacer(height=6)
        dpg.add_text(
            "", tag=ERROR_DELETE_QUEST, color=_ERROR_COLOR, wrap=_px(470)
        )
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Удалить квест",
                width=_px(170),
                callback=lambda: _confirm_delete_quest(state, actions),
            )
            dpg.add_button(
                label="Отмена",
                width=_px(150),
                callback=lambda: dpg.configure_item(
                    MODAL_DELETE_QUEST, show=False
                ),
            )


def _open_delete_quest_modal(
    state: StudioState, actions: Any, quest_id: str
) -> None:
    """Открывает подтверждение удаления квеста.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
        quest_id (str): ID удаляемого квеста.
    """
    quest = state.project.quests.get(quest_id)
    if quest is None:
        return
    _ensure_delete_quest_modal(state, actions)
    dpg.set_item_user_data(MODAL_DELETE_QUEST, quest_id)
    title = quest.title_ru or "без названия"
    dpg.set_value(
        TEXT_DELETE_QUEST,
        f"Удалить квест '{quest_id}' — «{title}»?",
    )
    dpg.set_value(ERROR_DELETE_QUEST, "")
    dpg.configure_item(MODAL_DELETE_QUEST, show=True)


def _confirm_delete_quest(state: StudioState, actions: Any) -> None:
    """Удаляет квест и пересоздаёт вкладки.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    quest_id = dpg.get_item_user_data(MODAL_DELETE_QUEST)
    if not quest_id:
        dpg.set_value(ERROR_DELETE_QUEST, "Не выбран квест для удаления.")
        return
    try:
        state.delete_quest(str(quest_id))
    except ValueError as exc:
        dpg.set_value(ERROR_DELETE_QUEST, str(exc))
        return
    dpg.configure_item(MODAL_DELETE_QUEST, show=False)
    refresh_tabs(TOP_TAB_BAR, state, actions)
