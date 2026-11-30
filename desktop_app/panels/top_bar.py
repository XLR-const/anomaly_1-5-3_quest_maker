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

from desktop_app.state import (
    CODE_TAB,
    FREE_TAB,
    MAP_TAB,
    MERGE_TAB,
    NEW_QUEST_TAB,
    REF_TAB,
    StudioState,
)
from desktop_app.theme import get_dpi_scale

#: Теги формы P1 «Свойства проекта».
MODAL_PROJECT_SETTINGS = "studio_modal_project_settings"
SETTING_NAME = "studio_setting_name"
SETTING_MOD_SLUG = "studio_setting_mod_slug"
SETTING_AUTHOR = "studio_setting_author"
SETTING_SLUG_FROM_NAME = "studio_setting_slug_from_name"
REQUIRED_MODS_INPUT = "studio_required_mods_input"
REQUIRED_MODS_ADD = "studio_required_mods_add"
REQUIRED_MODS_LIST = "studio_required_mods_list"

#: Теги вкладки D3 «Главы и слияние».
MERGE_LIST = "studio_merge_list"
MERGE_ADD = "studio_merge_add"
MERGE_TABLE = "studio_merge_table"
MERGE_STATUS = "studio_merge_status"
MERGE_OPEN = "studio_merge_open"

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
            with dpg.group(horizontal=True, parent=tab_tag):
                dpg.add_button(
                    label="Свойства проекта",
                    callback=lambda: _open_project_settings(state),
                )
                dpg.add_button(
                    label="Открыть карту",
                    callback=lambda: _call(actions, "show_home"),
                )
        elif label == FREE_TAB:
            free = [
                str(key)
                for key, dialog in state.project.dialogs.items()
                if dialog.task_id is None
            ]
            dpg.add_text(
                f"Свободных диалогов: {len(free)}",
                parent=tab_tag,
            )
            dpg.add_text(
                "Не входят в Quest.dialog_ids; карточки — на вкладке "
                "«Свободные диалоги» центра.",
                parent=tab_tag,
                color=(150, 150, 150),
                wrap=_px(900),
            )
            dpg.add_button(
                label="+ Свободный диалог",
                parent=tab_tag,
                callback=lambda: _add_free_dialog(state, actions),
            )
        elif label == REF_TAB:
            dpg.add_text(
                f"NPC: {len(state.project.npcs)} · "
                f"отряды: {len(state.project.squads)}",
                parent=tab_tag,
            )
            dpg.add_text(
                "Полные карточки — на вкладке «Справочники» центра.",
                parent=tab_tag,
                color=(150, 150, 150),
            )
        elif label == MERGE_TAB:
            _build_merge_tab(tab_tag, state, actions)
        elif label == CODE_TAB:
            dpg.add_input_text(
                parent=tab_tag,
                multiline=True,
                readonly=True,
                width=-1,
                height=_px(220),
                default_value=state.live_python_code,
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
    label = _label_from_selection(state, sender, app_data)
    if label != NEW_QUEST_TAB:
        if label:
            state.active_tab = label
            if label in state.project.quests:
                state.active_quest = label
        return
    _open_new_quest_modal(state, actions)
    previous = state.active_tab
    previous_tag = state.tab_tags.get(previous) or state.tab_tags.get(MAP_TAB)
    if previous_tag is not None and dpg.does_item_exist(previous_tag):
        dpg.set_value(sender, previous_tag)


def _add_free_dialog(state: StudioState, actions: Any = None) -> None:
    """Создаёт свободный диалог из верхней панели.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    try:
        state.add_free_dialog()
    except ValueError:
        return
    refresh_tabs(TOP_TAB_BAR, state, actions)


def _refresh_required_mods(state: StudioState) -> None:
    """Пересоздаёт список ``required_mods`` в P1.

    Args:
        state (StudioState): Состояние редактора.
    """
    if not dpg.does_item_exist(REQUIRED_MODS_LIST):
        return
    dpg.delete_item(REQUIRED_MODS_LIST, children_only=True)
    mods = list(state.settings.get("required_mods") or [])
    if not mods:
        dpg.add_text(
            "Список пуст.", parent=REQUIRED_MODS_LIST,
            color=(140, 140, 140)
        )
        return
    for mod in mods:
        with dpg.group(horizontal=True, parent=REQUIRED_MODS_LIST):
            dpg.add_text(str(mod), wrap=_px(360))
            dpg.add_button(
                label="X",
                width=_px(26),
                small=True,
                user_data=str(mod),
                callback=_on_remove_required_mod,
            )


def _on_add_required_mod(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Добавляет обязательный мод из поля P1.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Состояние редактора.
    """
    state = user_data if isinstance(user_data, StudioState) else None
    if state is None or not dpg.does_item_exist(REQUIRED_MODS_INPUT):
        return
    value = str(dpg.get_value(REQUIRED_MODS_INPUT) or "").strip()
    if state.add_required_mod(value):
        dpg.set_value(REQUIRED_MODS_INPUT, "")
    _refresh_required_mods(state)


def _on_remove_required_mod(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Удаляет обязательный мод из P1.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Имя мода.
    """
    state = _ACTIVE_SETTINGS_STATE
    if state is None or not user_data:
        return
    state.remove_required_mod(str(user_data))
    _refresh_required_mods(state)


def _slug_from_name(state: StudioState) -> None:
    """Создаёт ``mod_slug`` из имени проекта.

    Args:
        state (StudioState): Состояние редактора.
    """
    name = str(dpg.get_value(SETTING_NAME) or "").strip()
    slug = "".join(
        char.lower() if char.isalnum() else "_" for char in name
    ).strip("_")
    while "__" in slug:
        slug = slug.replace("__", "_")
    dpg.set_value(SETTING_MOD_SLUG, slug)


def _apply_project_settings(state: StudioState) -> None:
    """Переносит поля P1 в модель проекта.

    Args:
        state (StudioState): Состояние редактора.
    """
    state.set_project_settings("name", dpg.get_value(SETTING_NAME))
    state.set_project_settings(
        "mod_slug", dpg.get_value(SETTING_MOD_SLUG)
    )
    state.set_project_settings("author", dpg.get_value(SETTING_AUTHOR))
    dpg.configure_item(MODAL_PROJECT_SETTINGS, show=False)


_ACTIVE_SETTINGS_STATE: StudioState | None = None


def _ensure_project_settings(state: StudioState) -> None:
    """Лениво создаёт форму P1 «Свойства проекта».

    Args:
        state (StudioState): Состояние редактора.
    """
    if dpg.does_item_exist(MODAL_PROJECT_SETTINGS):
        return
    with dpg.window(
        tag=MODAL_PROJECT_SETTINGS,
        label="Свойства проекта (P1)",
        modal=True,
        show=False,
        width=_px(540),
        height=_px(520),
        no_resize=True,
    ):
        dpg.add_text("name")
        dpg.add_input_text(tag=SETTING_NAME, width=-1)
        dpg.add_text("mod_slug")
        with dpg.group(horizontal=True):
            dpg.add_input_text(tag=SETTING_MOD_SLUG, width=_px(360))
            dpg.add_button(
                label="Из имени",
                tag=SETTING_SLUG_FROM_NAME,
                callback=lambda: _slug_from_name(state),
            )
        dpg.add_text("author")
        dpg.add_input_text(tag=SETTING_AUTHOR, width=-1)
        dpg.add_text("required_mods")
        with dpg.group(horizontal=True):
            dpg.add_input_text(tag=REQUIRED_MODS_INPUT, width=_px(360))
            dpg.add_button(
                label="+ Добавить",
                tag=REQUIRED_MODS_ADD,
                user_data=state,
                callback=_on_add_required_mod,
            )
        dpg.add_child_window(
            tag=REQUIRED_MODS_LIST,
            height=_px(120),
            width=-1,
            border=True,
        )
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Сохранить",
                width=_px(150),
                callback=lambda: _apply_project_settings(state),
            )
            dpg.add_button(
                label="Отмена",
                width=_px(150),
                callback=lambda: dpg.configure_item(
                    MODAL_PROJECT_SETTINGS, show=False
                ),
            )


def _open_project_settings(state: StudioState) -> None:
    """Открывает P1 со значениями проекта.

    Args:
        state (StudioState): Состояние редактора.
    """
    global _ACTIVE_SETTINGS_STATE
    _ACTIVE_SETTINGS_STATE = state
    _ensure_project_settings(state)
    dpg.set_value(SETTING_NAME, str(state.settings.get("name", "")))
    dpg.set_value(
        SETTING_MOD_SLUG, str(state.settings.get("mod_slug", ""))
    )
    dpg.set_value(SETTING_AUTHOR, str(state.settings.get("author", "")))
    dpg.set_value(REQUIRED_MODS_INPUT, "")
    _refresh_required_mods(state)
    dpg.configure_item(MODAL_PROJECT_SETTINGS, show=True)


def _build_merge_tab(
    parent: int | str, state: StudioState, actions: Any = None
) -> None:
    """Строит вкладку D3 «Главы и слияние».

    Args:
        parent (int | str): Тег вкладки.
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    global _ACTIVE_SETTINGS_STATE
    _ACTIVE_SETTINGS_STATE = state
    with dpg.group(horizontal=True, parent=parent):
        dpg.add_button(
            label="+ Добавить главу",
            tag=MERGE_ADD,
            callback=lambda: _on_add_chapter(state, actions),
        )
        dpg.add_button(
            label="Объединить и проверить",
            callback=lambda: _on_merge(state, actions),
        )
        dpg.add_button(
            label="Открыть объединённый проект",
            tag=MERGE_OPEN,
            callback=lambda: _on_open_merged(state, actions),
        )
    dpg.add_child_window(
        tag=MERGE_LIST,
        parent=parent,
        height=_px(160),
        width=-1,
        border=True,
    )
    _refresh_merge_list(state)
    dpg.add_text(
        f"Глав: {len(state.chapter_sources)}",
        parent=parent,
        tag=MERGE_STATUS,
    )
    dpg.add_child_window(
        tag=MERGE_TABLE,
        parent=parent,
        height=_px(200),
        width=-1,
        border=True,
    )
    _refresh_merge_table(state)


def _refresh_merge_list(state: StudioState) -> None:
    """Пересоздаёт список глав D3.

    Args:
        state (StudioState): Состояние редактора.
    """
    if not dpg.does_item_exist(MERGE_LIST):
        return
    dpg.delete_item(MERGE_LIST, children_only=True)
    if not state.chapter_sources:
        dpg.add_text(
            "Главы не добавлены.",
            parent=MERGE_LIST,
            color=(140, 140, 140),
        )
        return
    for index, entry in enumerate(state.chapter_sources):
        with dpg.group(horizontal=True, parent=MERGE_LIST):
            dpg.add_text(
                f"{index + 1}. {entry.get('path') or '—'} · "
                f"{entry.get('mod_slug') or '—'} · "
                f"{entry.get('quests', 0)} квестов",
                wrap=_px(620),
            )
            for label, delta in (("↑", -1), ("↓", 1)):
                dpg.add_button(
                    label=label,
                    width=_px(28),
                    small=True,
                    user_data=(index, delta),
                    callback=_on_move_chapter,
                )
            dpg.add_button(
                label="Удалить",
                width=_px(70),
                small=True,
                user_data=index,
                callback=_on_remove_chapter,
            )


def _refresh_merge_table(state: StudioState) -> None:
    """Пересоздаёт таблицу ``MergeValidator``.

    Args:
        state (StudioState): Состояние редактора.
    """
    if not dpg.does_item_exist(MERGE_TABLE):
        return
    dpg.delete_item(MERGE_TABLE, children_only=True)
    if not state.merge_issues:
        dpg.add_text(
            "Замечаний слияния нет.",
            parent=MERGE_TABLE,
            color=(150, 150, 150),
        )
        return
    for issue in state.merge_issues:
        dpg.add_text(
            f"[{issue.severity}] {issue.code} {issue.target_id}: "
            f"{issue.message}",
            parent=MERGE_TABLE,
            wrap=_px(900),
            color=(240, 110, 110)
            if issue.severity == "error"
            else (240, 200, 100),
        )


def _on_add_chapter(state: StudioState, actions: Any = None) -> None:
    """Добавляет текущий проект как главу (или открывает файл).

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    try:
        state.add_chapter_source(
            state.project.model_copy(deep=True),
            path=str(state.project_path or state.project.name),
            mod_slug=str(state.settings.get("mod_slug") or ""),
        )
    except Exception:
        return
    _refresh_merge_list(state)
    _refresh_merge_table(state)


def _on_remove_chapter(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Удаляет главу из D3.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Индекс.
    """
    state = _ACTIVE_SETTINGS_STATE
    if state is None:
        return
    state.remove_chapter_source(int(user_data))
    _refresh_merge_list(state)


def _on_move_chapter(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Меняет порядок глав.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ``(index, delta)``.
    """
    state = _ACTIVE_SETTINGS_STATE
    if state is None or not isinstance(user_data, (tuple, list)):
        return
    state.move_chapter_source(int(user_data[0]), int(user_data[1]))
    _refresh_merge_list(state)


def _on_merge(state: StudioState, actions: Any = None) -> None:
    """Объединяет главы и показывает ``MergeValidator``.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    try:
        state.merge_chapters()
    except Exception as exc:  # noqa: BLE001 - ошибка показывается в UI
        state.merge_issues = [
            item for item in state.merge_issues
        ] or []
        if dpg.does_item_exist(MERGE_STATUS):
            dpg.set_value(MERGE_STATUS, f"Ошибка слияния: {exc}")
        return
    _refresh_merge_table(state)
    if dpg.does_item_exist(MERGE_STATUS):
        dpg.set_value(
            MERGE_STATUS,
            f"Объединено глав: {len(state.chapter_sources)}; "
            f"квестов: {len(state.merged_project.quests) if state.merged_project else 0}",
        )


def _on_open_merged(state: StudioState, actions: Any = None) -> None:
    """Открывает объединённый проект в редакторе.

    Args:
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.
    """
    if state.open_merged_project() is None:
        return
    _call(actions, "show_home")
    refresh_tabs(TOP_TAB_BAR, state, actions)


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
