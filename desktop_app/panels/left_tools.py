"""Левая верхняя зона: элементы графа, Палитра и конструкторы объектов.

Публичный API:
    build(parent, state, actions) -> dict[str, int]
    refresh_palette(container, state) -> None

Палитра строго из четырёх категорий; кастомные NPC/отряды создаются
модальными окнами и сразу добавляются в проект, Палитру и Python-код.
"""

from __future__ import annotations

from typing import Any

import dearpygui.dearpygui as dpg

from aqm import CustomNpc, CustomSquad

from desktop_app.codegen import PALETTE_CATEGORIES
from desktop_app.state import StudioState
from desktop_app.theme import get_dpi_scale

#: Рабочие кнопки добавления узлов и очистки холста.
NODE_BUTTONS: tuple[tuple[str, str], ...] = (
    ("stage", "+ Этап"),
    ("dialog", "+ Диалог"),
    ("phrase", "+ Реплика"),
    ("condlist", "+ Правило"),
)

#: Служебные кнопки левой панели (свободные диалоги и формы D1/D2).
FREE_DIALOG_BUTTON = "studio_add_free_dialog"
NPC_BUTTON = "studio_open_npc_form"
SQUAD_BUTTON = "studio_open_squad_form"

#: Тег кнопки очистки холста активного квеста.
CLEAR_CANVAS_BUTTON = "studio_clear_quest_canvas"

#: Человекочитаемые подписи четырёх категорий Палитры.
CATEGORY_TITLES: dict[str, str] = {
    "smarts": "Смарты",
    "npcs": "Персонажи",
    "squads": "Отряды",
    "items": "Предметы",
}

#: Фиксированный тег контейнера Палитры (для внешней перерисовки).
PALETTE_CONTAINER_TAG = "studio_palette_container"

#: Теги секции инфопоршней проекта.
INFO_INPUT_TAG = "studio_info_input"
INFO_LIST_TAG = "studio_info_list"
INFO_ADD_BUTTON = "studio_info_add"

#: Актуальное состояние и теги панели для надёжных колбэков DPG.
_ACTIVE_STATE: StudioState | None = None
_ACTIVE_TAGS: dict[str, Any] | None = None

#: Теги текстовых виджетов элементов Палитры ``(category, item_id)``.
_PALETTE_ITEM_TAGS: dict[tuple[str, str], int] = {}

#: Теги кнопок удаления «X» элементов Палитры ``(category, item_id)``.
_PALETTE_REMOVE_TAGS: dict[tuple[str, str], int] = {}

#: Фракции для конструктора отряда.
FACTIONS: tuple[str, ...] = (
    "stalker",
    "bandit",
    "dolg",
    "freedom",
    "killer",
    "army",
    "ecolog",
    "monolith",
    "csky",
    "renegade",
    "greh",
    "isg",
)

_ERROR_COLOR = (240, 110, 110)

#: Тема красной рамки для невалидных полей формы D1.
_INVALID_THEME: int | None = None


def _mark_invalid(tag: str) -> None:
    """Подсвечивает поле красной рамкой.

    Args:
        tag (str): Тег виджета.
    """
    global _INVALID_THEME
    if not dpg.does_item_exist(tag):
        return
    try:
        if _INVALID_THEME is None or not dpg.does_item_exist(_INVALID_THEME):
            with dpg.theme() as theme:
                with dpg.theme_component(dpg.mvInputText):
                    dpg.add_theme_color(
                        dpg.mvThemeCol_Border, _ERROR_COLOR
                    )
            _INVALID_THEME = theme
        dpg.bind_item_theme(tag, _INVALID_THEME)
    except Exception:  # noqa: BLE001 - тема не критична для формы
        pass

#: Теги модального окна CustomNpc.
MODAL_NPC = "studio_modal_custom_npc"
NPC_ID = "studio_npc_id"
NPC_NAME_RU = "studio_npc_name_ru"
NPC_NAME_EN = "studio_npc_name_en"
NPC_TEMPLATE_COMBO = "studio_npc_template_combo"
NPC_TEMPLATE_INPUT = "studio_npc_template_input"
NPC_SMART_COMBO = "studio_npc_smart_combo"
NPC_SMART_INPUT = "studio_npc_smart_input"
NPC_IMMORTAL = "studio_npc_immortal"
NPC_MONEY = "studio_npc_money"
NPC_ERROR = "studio_npc_error"
NPC_CHARACTER_PROFILE = "studio_npc_character_profile"
NPC_CLASS = "studio_npc_class"
NPC_VISUAL = "studio_npc_visual"
NPC_ICON = "studio_npc_icon"
NPC_BIO = "studio_npc_bio"
NPC_FACTION = "studio_npc_faction"
NPC_SPEC_RANK = "studio_npc_spec_rank"
NPC_PARENT_SECTION = "studio_npc_parent_section"
NPC_TERRAIN_SECT = "studio_npc_terrain_sect"
NPC_SND_CONFIG = "studio_npc_snd_config"
NPC_CROUCH_TYPE = "studio_npc_crouch_type"
NPC_RANK = "studio_npc_rank"
NPC_REPUTATION = "studio_npc_reputation"
NPC_MONEY_MIN = "studio_npc_money_min"
NPC_MONEY_MAX = "studio_npc_money_max"
NPC_SUPPLIES_INPUT = "studio_npc_supplies_input"
NPC_SUPPLIES_LIST = "studio_npc_supplies_list"
NPC_SUPPLIES_ADD = "studio_npc_supplies_add"
NPC_STORY_ID = "studio_npc_story_id"
NPC_STORY_GENERATE = "studio_npc_story_generate"
NPC_IMMUNITIES = "studio_npc_immunities"
NPC_START_DIALOG = "studio_npc_start_dialog"
NPC_ACTOR_DIALOGS_INPUT = "studio_npc_actor_dialogs_input"
NPC_ACTOR_DIALOGS_LIST = "studio_npc_actor_dialogs_list"
NPC_ACTOR_DIALOGS_ADD = "studio_npc_actor_dialogs_add"

#: Теги модального окна CustomSquad.
MODAL_SQUAD = "studio_modal_custom_squad"
SQUAD_ID = "studio_squad_id"
SQUAD_FACTION = "studio_squad_faction"
SQUAD_TEMPLATE_COMBO = "studio_squad_template_combo"
SQUAD_TEMPLATE_INPUT = "studio_squad_template_input"
SQUAD_SMART_COMBO = "studio_squad_smart_combo"
SQUAD_SMART_INPUT = "studio_squad_smart_input"
SQUAD_COMMANDER = "studio_squad_commander"
SQUAD_MEMBERS = "studio_squad_members"
SQUAD_ERROR = "studio_squad_error"
SQUAD_NPC = "studio_squad_npc"
SQUAD_NPC_RANDOM = "studio_squad_npc_random"
SQUAD_NPC_MIN = "studio_squad_npc_min"
SQUAD_NPC_MAX = "studio_squad_npc_max"
SQUAD_SPAWN_POINT = "studio_squad_spawn_point"
SQUAD_RELATIONSHIP = "studio_squad_relationship"
SQUAD_IDLE_TIME = "studio_squad_idle_time"
SQUAD_STORY_ID = "studio_squad_story_id"
SQUAD_DEATH_INPUT = "studio_squad_death_input"
SQUAD_DEATH_LIST = "studio_squad_death_list"
SQUAD_DEATH_ADD = "studio_squad_death_add"

#: Все поля D1/D2 для тестов и внешних панелей.
NPC_FIELD_TAGS: dict[str, str] = {
    "id": NPC_ID,
    "character_profile": NPC_CHARACTER_PROFILE,
    "npc_class": NPC_CLASS,
    "name_ru": NPC_NAME_RU,
    "name_en": NPC_NAME_EN,
    "template_npc_id": NPC_TEMPLATE_INPUT,
    "visual": NPC_VISUAL,
    "icon": NPC_ICON,
    "bio": NPC_BIO,
    "faction": NPC_FACTION,
    "spec_rank": NPC_SPEC_RANK,
    "parent_section": NPC_PARENT_SECTION,
    "terrain_sect": NPC_TERRAIN_SECT,
    "snd_config": NPC_SND_CONFIG,
    "crouch_type": NPC_CROUCH_TYPE,
    "rank": NPC_RANK,
    "reputation": NPC_REPUTATION,
    "money_min": NPC_MONEY_MIN,
    "money_max": NPC_MONEY_MAX,
    "money_infinitive": NPC_MONEY,
    "supplies": NPC_SUPPLIES_LIST,
    "story_id": NPC_STORY_ID,
    "immortal": NPC_IMMORTAL,
    "immunities_sect": NPC_IMMUNITIES,
    "spawn_smart": NPC_SMART_INPUT,
    "start_dialog": NPC_START_DIALOG,
    "actor_dialogs": NPC_ACTOR_DIALOGS_LIST,
}

SQUAD_FIELD_TAGS: dict[str, str] = {
    "id": SQUAD_ID,
    "faction": SQUAD_FACTION,
    "template_squad_id": SQUAD_TEMPLATE_INPUT,
    "npc": SQUAD_NPC,
    "npc_random": SQUAD_NPC_RANDOM,
    "npc_in_squad": SQUAD_NPC_MIN,
    "target_smart": SQUAD_SMART_INPUT,
    "spawn_point": SQUAD_SPAWN_POINT,
    "relationship": SQUAD_RELATIONSHIP,
    "idle_time": SQUAD_IDLE_TIME,
    "story_id": SQUAD_STORY_ID,
    "death_infos": SQUAD_DEATH_LIST,
}

#: Значения динамических списков D1/D2.
_NPC_SUPPLIES: list[str] = []
_NPC_ACTOR_DIALOGS: list[str] = []
_SQUAD_DEATH_INFOS: list[str] = []


def _px(value: float) -> int:
    """Масштабирует размер по системному DPI.

    Args:
        value (float): Базовый размер.

    Returns:
        int: Размер с учётом DPI.
    """
    return max(1, int(value * get_dpi_scale()))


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


def _palette_ids(state: StudioState, category: str) -> list[str]:
    """Возвращает ID записей категории Палитры.

    Args:
        state (StudioState): Состояние редактора.
        category (str): Категория Палитры.

    Returns:
        list[str]: Список ID.
    """
    return [
        str(entry.get("id") or "")
        for entry in state.palette.get(category, [])
        if entry.get("id")
    ]


def build(
    parent: int | str,
    state: StudioState,
    actions: Any = None,
) -> dict[str, int]:
    """Строит панель элементов графа и Палитры проекта.

    Args:
        parent (int | str): Контейнер левой верхней зоны.
        state (StudioState): Состояние редактора.
        actions (Any): Колбэки приложения.

    Returns:
        dict[str, int]: Теги ``tab_bar`` и ``palette_container``.
    """
    tags: dict[str, int] = {}
    global _ACTIVE_STATE, _ACTIVE_TAGS
    _ACTIVE_STATE = state
    _ACTIVE_TAGS = tags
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
                    user_data=kind,
                    callback=_on_add_node_button,
                )
            dpg.add_spacer(height=4)
            dpg.add_separator()
            dpg.add_button(
                label="+ Свободный диалог",
                tag=FREE_DIALOG_BUTTON,
                width=-1,
                callback=_on_add_free_dialog_button,
            )
            dpg.add_button(
                label="+ NPC",
                tag=NPC_BUTTON,
                width=-1,
                callback=lambda: _open_npc_modal(state),
            )
            dpg.add_button(
                label="+ Отряд",
                tag=SQUAD_BUTTON,
                width=-1,
                callback=lambda: _open_squad_modal(state),
            )
            dpg.add_spacer(height=6)
            dpg.add_button(
                label="Очистить холст",
                tag=CLEAR_CANVAS_BUTTON,
                width=-1,
                callback=_on_clear_canvas_button,
            )
            dpg.add_spacer(height=6)
            dpg.add_text(
                "Стартовый блок «Настройки квеста» создаётся автоматически "
                "и не удаляется.",
                wrap=280,
                color=(150, 150, 150),
            )
        with dpg.tab(label="Палитра проекта"):
            with dpg.group(horizontal=True):
                dpg.add_button(
                    label="+ Кастомный NPC",
                    callback=lambda: _open_npc_modal(state),
                )
                dpg.add_button(
                    label="+ Кастомный отряд",
                    callback=lambda: _open_squad_modal(state),
                )
            dpg.add_separator()
            dpg.add_text(
                "Инфопоршни проекта", color=(150, 190, 240)
            )
            with dpg.group(horizontal=True):
                dpg.add_input_text(
                    tag=INFO_INPUT_TAG,
                    width=_px(190),
                    hint="pda_found",
                    on_enter=True,
                    callback=lambda: _on_add_info(state),
                )
                dpg.add_button(
                    label="+ Добавить",
                    tag=INFO_ADD_BUTTON,
                    callback=lambda: _on_add_info(state),
                )
            tags["info_list"] = dpg.add_child_window(
                tag=INFO_LIST_TAG,
                height=_px(110),
                width=-1,
                border=True,
            )
            refresh_info_portions(state)
            tags["palette_container"] = dpg.add_child_window(
                tag=PALETTE_CONTAINER_TAG,
                height=-1,
                width=-1,
            )
            refresh_palette(tags["palette_container"], state)
    return tags


def refresh_info_portions(
    state: StudioState | None = None,
    container: int | str | None = None,
) -> None:
    """Пересоздаёт список инфопоршней проекта.

    Args:
        state (StudioState | None): Состояние редактора.
        container (int | str | None): Контейнер списка.
    """
    state = state or _ACTIVE_STATE
    target = container or INFO_LIST_TAG
    if state is None or not dpg.does_item_exist(target):
        return
    dpg.delete_item(target, children_only=True)
    if not state.info_portions:
        dpg.add_text(
            "Список пуст — добавьте поршень выше.",
            parent=target,
            color=(140, 140, 140),
        )
        return
    for name in list(state.info_portions):
        with dpg.group(horizontal=True, parent=target):
            dpg.add_text(name, wrap=_px(210))
            dpg.add_button(
                label="X",
                width=_px(26),
                small=True,
                user_data=name,
                callback=_on_remove_info,
            )


def _on_add_info(state: StudioState | None = None) -> None:
    """Добавляет введённый инфопоршень в проект.

    Args:
        state (StudioState | None): Состояние редактора.
    """
    state = state or _ACTIVE_STATE
    if state is None or not dpg.does_item_exist(INFO_INPUT_TAG):
        return
    value = str(dpg.get_value(INFO_INPUT_TAG) or "").strip()
    if not value:
        return
    state.add_info_portion(value)
    dpg.set_value(INFO_INPUT_TAG, "")
    refresh_info_portions(state)
    try:
        from desktop_app.panels import center_canvas

        center_canvas.refresh_node_choices(state)
    except Exception:  # noqa: BLE001 - холст может быть не подключён
        pass


def _on_remove_info(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Удаляет инфопоршень по кнопке X.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Имя поршня.
    """
    state = _ACTIVE_STATE
    if state is None or not user_data:
        return
    state.remove_info_portion(str(user_data))
    refresh_info_portions(state)
    try:
        from desktop_app.panels import center_canvas

        center_canvas.refresh_node_choices(state)
    except Exception:  # noqa: BLE001 - холст может быть не подключён
        pass


def add_node_to_canvas(state: StudioState, kind: str) -> str | None:
    """Добавляет узел на холст активного квеста.

    Args:
        state (StudioState): Состояние редактора.
        kind (str): ``stage``, ``phrase_npc`` или ``phrase_actor``.

    Returns:
        str | None: ID узла или ``None``, если активный квест не выбран.
    """
    if not state.active_quest or state.active_quest not in state.project.quests:
        return None
    try:
        if kind == "stage":
            node_id = state.add_graph_node("stage")
        elif kind == "dialog":
            node_id = state.add_graph_node("dialog")
        elif kind == "condlist":
            node_id = state.add_graph_node("condlist")
        elif kind == "phrase":
            node_id = state.add_graph_node("phrase", speaker="npc")
        elif kind == "phrase_npc":
            node_id = state.add_graph_node(
                "phrase", speaker="npc", dialog_role="take"
            )
        elif kind == "phrase_actor":
            node_id = state.add_graph_node(
                "phrase", speaker="actor", dialog_role="stage"
            )
        elif kind == "free_dialog":
            identifier = state.add_free_dialog()
            node_id = identifier
        else:
            return None
    except ValueError:
        return None
    _refresh_canvas_ui(state)
    _set_code_field(state)
    return node_id


def clear_quest_canvas(state: StudioState) -> str | None:
    """Очищает холст активного квеста до стартового блока.

    Args:
        state (StudioState): Состояние редактора.

    Returns:
        str | None: ID очищенного квеста.
    """
    quest_id = state.clear_quest_graph()
    if quest_id is None:
        return None
    _refresh_canvas_ui(state)
    _set_code_field(state)
    return quest_id


def _refresh_canvas_ui(state: StudioState) -> None:
    """Пересоздаёт холст графа, если центральная панель уже построена.

    Args:
        state (StudioState): Состояние редактора.
    """
    try:
        from desktop_app.panels import center_canvas

        center_canvas.refresh_canvas(None, state, force=True)
    except Exception:  # noqa: BLE001 - холст может быть не подключён
        pass


def _on_add_node_button(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """DPG-колбэк кнопок добавления узла.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Тип узла.
    """
    state = _ACTIVE_STATE
    if state is None or not user_data:
        return
    add_node_to_canvas(state, str(user_data))


def _on_add_free_dialog_button(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Создаёт свободный диалог вне ``Quest.dialog_ids``.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Не используется.
    """
    state = _ACTIVE_STATE
    if state is None:
        return
    try:
        state.add_free_dialog()
    except ValueError:
        return
    _refresh_canvas_ui(state)
    _set_code_field(state)


def _on_clear_canvas_button(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """DPG-колбэк очистки холста активного квеста.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Не используется.
    """
    state = _ACTIVE_STATE
    if state is None:
        return
    clear_quest_canvas(state)


def refresh_palette_ui(
    state: StudioState | None = None,
    tags: dict[str, Any] | None = None,
) -> None:
    """Обновляет виджеты Палитры по её фиксированному тегу.

    Args:
        state (StudioState | None): Состояние редактора; ``None`` — активно
            сохранённое состояние панели.
        tags (dict[str, Any] | None): Теги панели.
    """
    state = state or _ACTIVE_STATE
    tags = tags or _ACTIVE_TAGS or {}
    if state is None:
        return
    container = tags.get("palette_container") or PALETTE_CONTAINER_TAG
    if dpg.does_item_exist(container):
        refresh_palette(container, state)


def get_palette_item_tag(category: str, item_id: str) -> int | None:
    """Возвращает тег виджета элемента Палитры.

    Args:
        category (str): Категория Палитры.
        item_id (str): ID элемента.

    Returns:
        int | None: Тег текстового виджета или ``None``.
    """
    return _PALETTE_ITEM_TAGS.get((category, str(item_id)))


def refresh_palette(
    container: int | str, state: StudioState | None = None
) -> None:
    """Пересоздаёт четыре секции Палитры с кнопками удаления.

    Args:
        container (int | str): Тег контейнера Палитры.
        state (StudioState | None): Состояние редактора; ``None`` — активно
            сохранённое состояние панели.
    """
    state = state or _ACTIVE_STATE
    if state is None or not dpg.does_item_exist(container):
        return
    dpg.delete_item(container, children_only=True)
    _PALETTE_ITEM_TAGS.clear()
    _PALETTE_REMOVE_TAGS.clear()
    for category in PALETTE_CATEGORIES:
        entries = list(state.palette.get(category) or [])
        title = CATEGORY_TITLES.get(category, category)
        with dpg.collapsing_header(
            label=f"{title} ({len(entries)})",
            parent=container,
            default_open=True,
        ):
            if not entries:
                dpg.add_text(
                    "Категория пуста.",
                    color=(140, 140, 140),
                )
                continue
            for entry in entries:
                item_id = str(entry.get("id") or "")
                label = str(entry.get("label") or item_id)
                prefix = "[Custom] " if entry.get("is_custom") else ""
                with dpg.group(horizontal=True):
                    item_tag = dpg.add_text(
                        f"{prefix}{item_id} — {label}",
                        wrap=_px(255),
                    )
                    _PALETTE_ITEM_TAGS[(category, item_id)] = item_tag
                    remove_tag = dpg.add_button(
                        label="X",
                        width=_px(26),
                        small=True,
                        user_data=(category, item_id),
                        callback=_on_remove_palette_item,
                    )
                    _PALETTE_REMOVE_TAGS[(category, item_id)] = remove_tag
    refresh_info_portions(state)
    try:
        from desktop_app.panels import center_canvas

        center_canvas.refresh_node_choices(state)
    except Exception:  # noqa: BLE001 - холст может быть не подключён
        pass


def get_palette_remove_tag(
    category: str, item_id: str
) -> int | None:
    """Возвращает тег кнопки «X» элемента Палитры.

    Args:
        category (str): Категория Палитры.
        item_id (str): ID элемента.

    Returns:
        int | None: Тег кнопки удаления или ``None``.
    """
    return _PALETTE_REMOVE_TAGS.get((category, str(item_id)))


def _set_code_field(state: StudioState) -> None:
    """Перегенерирует код и обновляет поле «Код (.py)».

    Args:
        state (StudioState): Состояние редактора.
    """
    code = state.refresh_code()
    code_tag = "studio_code_input"
    try:
        from desktop_app.panels.center_canvas import CODE_INPUT_TAG

        code_tag = CODE_INPUT_TAG
    except Exception:  # noqa: BLE001 - панель кода может быть не подключена
        pass
    if dpg.does_item_exist(code_tag):
        dpg.set_value(code_tag, code)


def _on_remove_palette_item(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Реальный DPG-колбэк кнопки «X» элемента Палитры.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui (не используются).
        user_data (Any): Кортеж ``(category, item_id)``.
    """
    state = _ACTIVE_STATE
    if state is None:
        return
    if not isinstance(user_data, (tuple, list)) or len(user_data) < 2:
        return
    category, item_id = str(user_data[0]), str(user_data[1])
    entry = next(
        (
            item
            for item in state.palette.get(category, [])
            if str(item.get("id") or "") == item_id
        ),
        None,
    )
    is_custom = bool(entry and entry.get("is_custom"))
    if is_custom and category == "npcs":
        state.project.npcs.pop(item_id, None)
    elif is_custom and category == "squads":
        state.project.squads.pop(item_id, None)
    state.remove_from_palette(category, item_id)
    refresh_palette_ui(state)
    _set_code_field(state)
    try:
        from desktop_app.panels import left_db_search

        left_db_search.refresh_after_palette_change(state)
    except Exception:  # noqa: BLE001 - панель поиска может быть не подключена
        pass


# ---------------------------------------------------------------------------
# Модальное окно: CustomNpc
# ---------------------------------------------------------------------------


def _list_values(kind: str) -> list[str]:
    """Возвращает динамический список формы по имени.

    Args:
        kind (str): ``supplies``, ``actor_dialogs`` или ``death_infos``.

    Returns:
        list[str]: Значения списка.
    """
    return {
        "supplies": _NPC_SUPPLIES,
        "actor_dialogs": _NPC_ACTOR_DIALOGS,
        "death_infos": _SQUAD_DEATH_INFOS,
    }.get(kind, [])


def _refresh_value_list(container: str, kind: str) -> None:
    """Пересоздаёт динамический список значений.

    Args:
        container (str): Тег child_window.
        kind (str): Имя списка.
    """
    if not dpg.does_item_exist(container):
        return
    dpg.delete_item(container, children_only=True)
    values = _list_values(kind)
    if not values:
        dpg.add_text(
            "Список пуст.", parent=container, color=(140, 140, 140)
        )
        return
    for value in list(values):
        with dpg.group(horizontal=True, parent=container):
            dpg.add_text(str(value), wrap=_px(320))
            dpg.add_button(
                label="X",
                width=_px(26),
                small=True,
                user_data=(container, kind, value),
                callback=_on_list_remove,
            )


def _append_value(container: str, input_tag: str, kind: str) -> None:
    """Добавляет значение из поля в динамический список.

    Args:
        container (str): Тег списка.
        input_tag (str): Тег поля ввода.
        kind (str): Имя списка.
    """
    if not dpg.does_item_exist(input_tag):
        return
    value = str(dpg.get_value(input_tag) or "").strip()
    values = _list_values(kind)
    if not value or value in values:
        return
    values.append(value)
    dpg.set_value(input_tag, "")
    _refresh_value_list(container, kind)


def _on_list_add(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Callback «+» динамического списка.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ``(container, input_tag, kind)``.
    """
    if isinstance(user_data, (tuple, list)) and len(user_data) >= 3:
        _append_value(str(user_data[0]), str(user_data[1]), str(user_data[2]))


def _on_list_remove(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Callback «X» динамического списка.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ``(container, kind, value)``.
    """
    if not isinstance(user_data, (tuple, list)) or len(user_data) < 3:
        return
    container, kind, value = (
        str(user_data[0]),
        str(user_data[1]),
        str(user_data[2]),
    )
    values = _list_values(kind)
    if value in values:
        values.remove(value)
    _refresh_value_list(container, kind)


def _on_npc_immortal(sender: int | str, app_data: Any) -> None:
    """Автоматически заполняет ``immunities_sect`` при бессмертии.

    Args:
        sender (int | str): Тег чекбокса.
        app_data (Any): Новое значение.
    """
    if app_data and dpg.does_item_exist(NPC_IMMUNITIES):
        if not str(dpg.get_value(NPC_IMMUNITIES) or "").strip():
            dpg.set_value(NPC_IMMUNITIES, "npc_immunities")


def _generate_npc_story_id() -> None:
    """Создаёт ``story_id`` из ID персонажа."""
    npc_id = str(dpg.get_value(NPC_ID) or "").strip()
    if npc_id and dpg.does_item_exist(NPC_STORY_ID):
        dpg.set_value(NPC_STORY_ID, f"story_{npc_id}")


def _ensure_npc_modal(state: StudioState) -> None:
    """Лениво создаёт полную форму D1 ``CustomNpc``.

    Args:
        state (StudioState): Состояние редактора.
    """
    if dpg.does_item_exist(MODAL_NPC):
        return
    with dpg.window(
        tag=MODAL_NPC,
        label="Создать CustomNpc (D1)",
        modal=True,
        show=False,
        width=_px(620),
        height=_px(760),
        no_resize=True,
    ):
        with dpg.child_window(height=-1, width=-1):
            dpg.add_text("ID персонажа")
            dpg.add_input_text(tag=NPC_ID, width=-1)
            dpg.add_text("character_profile (профиль)")
            dpg.add_input_text(tag=NPC_CHARACTER_PROFILE, width=-1)
            dpg.add_text("npc_class")
            dpg.add_input_text(tag=NPC_CLASS, width=-1)
            dpg.add_text("Имя (RUS)")
            dpg.add_input_text(tag=NPC_NAME_RU, width=-1)
            dpg.add_text("Имя (ENG)")
            dpg.add_input_text(tag=NPC_NAME_EN, width=-1)
            dpg.add_text("Шаблон (template_npc_id)")
            dpg.add_combo(
                tag=NPC_TEMPLATE_COMBO,
                items=[],
                width=-1,
                callback=lambda _s, value: dpg.set_value(
                    NPC_TEMPLATE_INPUT, value
                ),
            )
            dpg.add_input_text(tag=NPC_TEMPLATE_INPUT, width=-1)
            dpg.add_text("visual")
            dpg.add_input_text(tag=NPC_VISUAL, width=-1)
            dpg.add_text("icon")
            dpg.add_input_text(tag=NPC_ICON, width=-1)
            dpg.add_text("bio")
            dpg.add_input_text(
                tag=NPC_BIO, multiline=True, height=_px(52), width=-1
            )
            dpg.add_text("faction")
            dpg.add_combo(
                tag=NPC_FACTION,
                items=["", *FACTIONS],
                default_value="",
                width=-1,
            )
            dpg.add_text("spec_rank")
            dpg.add_combo(
                tag=NPC_SPEC_RANK,
                items=["novice", "regular", "veteran", "master"],
                default_value="regular",
                width=-1,
            )
            dpg.add_text("parent_section")
            dpg.add_input_text(tag=NPC_PARENT_SECTION, width=-1)
            dpg.add_text("terrain_sect")
            dpg.add_input_text(tag=NPC_TERRAIN_SECT, width=-1)
            dpg.add_text("snd_config")
            dpg.add_input_text(tag=NPC_SND_CONFIG, width=-1)
            dpg.add_text("crouch_type")
            dpg.add_input_int(tag=NPC_CROUCH_TYPE, default_value=0, width=-1)
            dpg.add_text("rank / reputation")
            with dpg.group(horizontal=True):
                dpg.add_input_int(tag=NPC_RANK, default_value=0, width=_px(220))
                dpg.add_input_int(
                    tag=NPC_REPUTATION, default_value=0, width=_px(220)
                )
            dpg.add_text("money_min / money_max")
            with dpg.group(horizontal=True):
                dpg.add_input_int(
                    tag=NPC_MONEY_MIN, default_value=0, width=_px(220)
                )
                dpg.add_input_int(
                    tag=NPC_MONEY_MAX, default_value=0, width=_px(220)
                )
            dpg.add_checkbox(
                tag=NPC_MONEY,
                label="Бесконечные деньги (money_infinitive)",
                default_value=False,
            )
            dpg.add_text("supplies (динамический список)")
            with dpg.group(horizontal=True):
                dpg.add_input_text(tag=NPC_SUPPLIES_INPUT, width=_px(420))
                dpg.add_button(
                    label="+ Добавить",
                    tag=NPC_SUPPLIES_ADD,
                    user_data=(NPC_SUPPLIES_LIST, NPC_SUPPLIES_INPUT, "supplies"),
                    callback=_on_list_add,
                )
            dpg.add_child_window(
                tag=NPC_SUPPLIES_LIST, height=_px(72), width=-1, border=True
            )
            dpg.add_text("story_id")
            with dpg.group(horizontal=True):
                dpg.add_input_text(tag=NPC_STORY_ID, width=_px(420))
                dpg.add_button(
                    label="Из ID",
                    tag=NPC_STORY_GENERATE,
                    callback=_generate_npc_story_id,
                )
            dpg.add_checkbox(
                tag=NPC_IMMORTAL,
                label="Бессмертный (immortal)",
                default_value=False,
                callback=_on_npc_immortal,
            )
            dpg.add_text("immunities_sect")
            dpg.add_input_text(tag=NPC_IMMUNITIES, width=-1)
            dpg.add_text("Смарт спавна (spawn_smart)")
            dpg.add_combo(
                tag=NPC_SMART_COMBO,
                items=[],
                width=-1,
                callback=lambda _s, value: dpg.set_value(
                    NPC_SMART_INPUT, value
                ),
            )
            dpg.add_input_text(tag=NPC_SMART_INPUT, width=-1)
            dpg.add_text("start_dialog")
            dpg.add_input_text(tag=NPC_START_DIALOG, width=-1)
            dpg.add_text("actor_dialogs (динамический список)")
            with dpg.group(horizontal=True):
                dpg.add_input_text(
                    tag=NPC_ACTOR_DIALOGS_INPUT, width=_px(420)
                )
                dpg.add_button(
                    label="+ Добавить",
                    tag=NPC_ACTOR_DIALOGS_ADD,
                    user_data=(
                        NPC_ACTOR_DIALOGS_LIST,
                        NPC_ACTOR_DIALOGS_INPUT,
                        "actor_dialogs",
                    ),
                    callback=_on_list_add,
                )
            dpg.add_child_window(
                tag=NPC_ACTOR_DIALOGS_LIST,
                height=_px(72),
                width=-1,
                border=True,
            )
            dpg.add_text(
                "", tag=NPC_ERROR, color=_ERROR_COLOR, wrap=_px(570)
            )
            with dpg.group(horizontal=True):
                dpg.add_button(
                    label="Создать",
                    width=_px(170),
                    callback=lambda: _create_npc(state),
                )
                dpg.add_button(
                    label="Отмена",
                    width=_px(170),
                    callback=lambda: dpg.configure_item(
                        MODAL_NPC, show=False
                    ),
                )


def _open_npc_modal(state: StudioState) -> None:
    """Открывает полную форму D1 ``CustomNpc``.

    Args:
        state (StudioState): Состояние редактора.
    """
    _ensure_npc_modal(state)
    _NPC_SUPPLIES.clear()
    _NPC_ACTOR_DIALOGS.clear()
    dpg.configure_item(NPC_TEMPLATE_COMBO, items=_palette_ids(state, "npcs"))
    dpg.configure_item(NPC_SMART_COMBO, items=_palette_ids(state, "smarts"))
    for tag in (
        NPC_ID,
        NPC_CHARACTER_PROFILE,
        NPC_CLASS,
        NPC_NAME_RU,
        NPC_NAME_EN,
        NPC_TEMPLATE_INPUT,
        NPC_VISUAL,
        NPC_ICON,
        NPC_BIO,
        NPC_PARENT_SECTION,
        NPC_TERRAIN_SECT,
        NPC_SND_CONFIG,
        NPC_STORY_ID,
        NPC_IMMUNITIES,
        NPC_SMART_INPUT,
        NPC_START_DIALOG,
        NPC_SUPPLIES_INPUT,
        NPC_ACTOR_DIALOGS_INPUT,
        NPC_ERROR,
    ):
        if dpg.does_item_exist(tag):
            dpg.set_value(tag, "")
    dpg.set_value(NPC_FACTION, "")
    dpg.set_value(NPC_SPEC_RANK, "regular")
    dpg.set_value(NPC_CROUCH_TYPE, 0)
    dpg.set_value(NPC_RANK, 0)
    dpg.set_value(NPC_REPUTATION, 0)
    dpg.set_value(NPC_MONEY_MIN, 0)
    dpg.set_value(NPC_MONEY_MAX, 0)
    dpg.set_value(NPC_MONEY, False)
    dpg.set_value(NPC_IMMORTAL, False)
    _refresh_value_list(NPC_SUPPLIES_LIST, "supplies")
    _refresh_value_list(NPC_ACTOR_DIALOGS_LIST, "actor_dialogs")
    dpg.configure_item(MODAL_NPC, show=True)
    dpg.focus_item(NPC_ID)


def _create_npc(state: StudioState) -> None:
    """Создаёт ``CustomNpc`` со всеми полями D1.

    Args:
        state (StudioState): Состояние редактора.
    """
    npc_id = str(dpg.get_value(NPC_ID)).strip()
    template = str(dpg.get_value(NPC_TEMPLATE_INPUT)).strip()
    visual = str(dpg.get_value(NPC_VISUAL)).strip()
    if not npc_id:
        dpg.set_value(NPC_ERROR, "ID персонажа не может быть пустым.")
        return
    if not template and not visual:
        dpg.set_value(
            NPC_ERROR,
            "Нужен template_npc_id или visual (поле подсвечено красным).",
        )
        _mark_invalid(NPC_TEMPLATE_INPUT)
        _mark_invalid(NPC_VISUAL)
        return
    money_min = int(dpg.get_value(NPC_MONEY_MIN) or 0)
    money_max = int(dpg.get_value(NPC_MONEY_MAX) or 0)
    if money_max < money_min:
        dpg.set_value(NPC_ERROR, "money_max должен быть >= money_min.")
        return
    immortal = bool(dpg.get_value(NPC_IMMORTAL))
    immunities = str(dpg.get_value(NPC_IMMUNITIES)).strip()
    if immortal and not immunities:
        immunities = "npc_immunities"
        dpg.set_value(NPC_IMMUNITIES, immunities)
    try:
        npc = CustomNpc(
            id=npc_id,
            character_profile=(
                str(dpg.get_value(NPC_CHARACTER_PROFILE)).strip() or None
            ),
            npc_class=str(dpg.get_value(NPC_CLASS)).strip() or None,
            name_ru=str(dpg.get_value(NPC_NAME_RU)).strip(),
            name_en=str(dpg.get_value(NPC_NAME_EN)).strip(),
            template_npc_id=template or None,
            visual=visual or None,
            icon=str(dpg.get_value(NPC_ICON)).strip() or None,
            bio=str(dpg.get_value(NPC_BIO)).strip() or None,
            faction=str(dpg.get_value(NPC_FACTION)).strip(),
            spec_rank=str(dpg.get_value(NPC_SPEC_RANK)).strip() or "regular",
            parent_section=(
                str(dpg.get_value(NPC_PARENT_SECTION)).strip() or "stalker"
            ),
            terrain_sect=(
                str(dpg.get_value(NPC_TERRAIN_SECT)).strip()
                or "stalker_terrain"
            ),
            snd_config=str(dpg.get_value(NPC_SND_CONFIG)).strip() or None,
            crouch_type=int(dpg.get_value(NPC_CROUCH_TYPE) or 0),
            rank=int(dpg.get_value(NPC_RANK) or 0),
            reputation=int(dpg.get_value(NPC_REPUTATION) or 0),
            money_min=money_min,
            money_max=money_max,
            money_infinitive=bool(dpg.get_value(NPC_MONEY)),
            supplies=list(_NPC_SUPPLIES),
            story_id=str(dpg.get_value(NPC_STORY_ID)).strip() or None,
            immortal=immortal,
            immunities_sect=immunities or None,
            spawn_smart=(
                str(dpg.get_value(NPC_SMART_INPUT)).strip() or None
            ),
            start_dialog=(
                str(dpg.get_value(NPC_START_DIALOG)).strip() or None
            ),
            actor_dialogs=list(_NPC_ACTOR_DIALOGS),
        )
        state.create_custom_npc(npc)
    except Exception as exc:  # noqa: BLE001 - ошибка показывается в форме
        dpg.set_value(NPC_ERROR, str(exc))
        return
    dpg.configure_item(MODAL_NPC, show=False)


# ---------------------------------------------------------------------------
# Модальное окно: CustomSquad
# ---------------------------------------------------------------------------


def _lines(tag: str) -> list[str]:
    """Разбирает многострочное поле в упорядоченный список.

    Args:
        tag (str): Тег поля ввода.

    Returns:
        list[str]: Непустые строки без дублей.
    """
    if not dpg.does_item_exist(tag):
        return []
    result: list[str] = []
    for line in str(dpg.get_value(tag) or "").splitlines():
        value = line.strip()
        if value and value not in result:
            result.append(value)
    return result


def _ensure_squad_modal(state: StudioState) -> None:
    """Лениво создаёт полную форму D2 ``CustomSquad``.

    Args:
        state (StudioState): Состояние редактора.
    """
    if dpg.does_item_exist(MODAL_SQUAD):
        return
    with dpg.window(
        tag=MODAL_SQUAD,
        label="Создать CustomSquad (D2)",
        modal=True,
        show=False,
        width=_px(640),
        height=_px(720),
        no_resize=True,
    ):
        with dpg.child_window(height=-1, width=-1):
            dpg.add_text("ID отряда")
            dpg.add_input_text(tag=SQUAD_ID, width=-1)
            dpg.add_text("Фракция (faction)")
            dpg.add_combo(
                tag=SQUAD_FACTION,
                items=["", *FACTIONS],
                default_value="",
                width=-1,
            )
            dpg.add_text("Шаблон отряда (template_squad_id)")
            dpg.add_combo(
                tag=SQUAD_TEMPLATE_COMBO,
                items=[],
                width=-1,
                callback=lambda _s, value: dpg.set_value(
                    SQUAD_TEMPLATE_INPUT, value
                ),
            )
            dpg.add_input_text(tag=SQUAD_TEMPLATE_INPUT, width=-1)
            dpg.add_text("npc — по одному в строке (первая — командир)")
            dpg.add_input_text(
                tag=SQUAD_NPC,
                multiline=True,
                height=_px(70),
                width=-1,
            )
            dpg.add_text("npc_random — по одному в строке")
            dpg.add_input_text(
                tag=SQUAD_NPC_RANDOM,
                multiline=True,
                height=_px(52),
                width=-1,
            )
            dpg.add_text("npc_in_squad: min / max")
            with dpg.group(horizontal=True):
                dpg.add_input_int(
                    tag=SQUAD_NPC_MIN, default_value=0, width=_px(220)
                )
                dpg.add_input_int(
                    tag=SQUAD_NPC_MAX, default_value=0, width=_px(220)
                )
            dpg.add_text("Целевой смарт (target_smart)")
            dpg.add_combo(
                tag=SQUAD_SMART_COMBO,
                items=[],
                width=-1,
                callback=lambda _s, value: dpg.set_value(
                    SQUAD_SMART_INPUT, value
                ),
            )
            dpg.add_input_text(tag=SQUAD_SMART_INPUT, width=-1)
            dpg.add_text("spawn_point")
            dpg.add_input_text(tag=SQUAD_SPAWN_POINT, width=-1)
            dpg.add_text("relationship")
            dpg.add_combo(
                tag=SQUAD_RELATIONSHIP,
                items=["", "neutral", "friend", "enemy"],
                default_value="",
                width=-1,
            )
            dpg.add_text("idle_time")
            dpg.add_input_float(
                tag=SQUAD_IDLE_TIME,
                default_value=0.0,
                width=-1,
            )
            dpg.add_text("story_id")
            dpg.add_input_text(tag=SQUAD_STORY_ID, width=-1)
            dpg.add_text("death_infos (динамический список)")
            with dpg.group(horizontal=True):
                dpg.add_input_text(tag=SQUAD_DEATH_INPUT, width=_px(440))
                dpg.add_button(
                    label="+ Добавить",
                    tag=SQUAD_DEATH_ADD,
                    user_data=(
                        SQUAD_DEATH_LIST,
                        SQUAD_DEATH_INPUT,
                        "death_infos",
                    ),
                    callback=_on_list_add,
                )
            dpg.add_child_window(
                tag=SQUAD_DEATH_LIST,
                height=_px(80),
                width=-1,
                border=True,
            )
            dpg.add_text(
                "", tag=SQUAD_ERROR, color=_ERROR_COLOR, wrap=_px(590)
            )
            with dpg.group(horizontal=True):
                dpg.add_button(
                    label="Создать",
                    width=_px(170),
                    callback=lambda: _create_squad(state),
                )
                dpg.add_button(
                    label="Отмена",
                    width=_px(170),
                    callback=lambda: dpg.configure_item(
                        MODAL_SQUAD, show=False
                    ),
                )


def _open_squad_modal(state: StudioState) -> None:
    """Открывает полную форму D2 ``CustomSquad``.

    Args:
        state (StudioState): Состояние редактора.
    """
    _ensure_squad_modal(state)
    _SQUAD_DEATH_INFOS.clear()
    dpg.configure_item(
        SQUAD_TEMPLATE_COMBO, items=_palette_ids(state, "squads")
    )
    dpg.configure_item(
        SQUAD_SMART_COMBO, items=_palette_ids(state, "smarts")
    )
    for tag in (
        SQUAD_ID,
        SQUAD_TEMPLATE_INPUT,
        SQUAD_NPC,
        SQUAD_NPC_RANDOM,
        SQUAD_SMART_INPUT,
        SQUAD_SPAWN_POINT,
        SQUAD_STORY_ID,
        SQUAD_DEATH_INPUT,
        SQUAD_ERROR,
    ):
        if dpg.does_item_exist(tag):
            dpg.set_value(tag, "")
    dpg.set_value(SQUAD_FACTION, "")
    dpg.set_value(SQUAD_RELATIONSHIP, "")
    dpg.set_value(SQUAD_NPC_MIN, 0)
    dpg.set_value(SQUAD_NPC_MAX, 0)
    dpg.set_value(SQUAD_IDLE_TIME, 0.0)
    _refresh_value_list(SQUAD_DEATH_LIST, "death_infos")
    dpg.configure_item(MODAL_SQUAD, show=True)
    dpg.focus_item(SQUAD_ID)


def _create_squad(state: StudioState) -> None:
    """Создаёт ``CustomSquad`` со всеми полями D2.

    Args:
        state (StudioState): Состояние редактора.
    """
    squad_id = str(dpg.get_value(SQUAD_ID)).strip()
    if not squad_id:
        dpg.set_value(SQUAD_ERROR, "ID отряда не может быть пустым.")
        return
    faction = str(dpg.get_value(SQUAD_FACTION)).strip()
    if not faction:
        dpg.set_value(SQUAD_ERROR, "Выберите фракцию отряда.")
        return
    npc = _lines(SQUAD_NPC)
    npc_random = _lines(SQUAD_NPC_RANDOM)
    template = str(dpg.get_value(SQUAD_TEMPLATE_INPUT)).strip()
    if not npc and not npc_random and not template:
        dpg.set_value(
            SQUAD_ERROR,
            "Укажите npc/npc_random или template_squad_id.",
        )
        return
    minimum = int(dpg.get_value(SQUAD_NPC_MIN) or 0)
    maximum = int(dpg.get_value(SQUAD_NPC_MAX) or 0)
    if minimum < 0 or maximum < minimum:
        dpg.set_value(SQUAD_ERROR, "Проверьте min/max (0 <= min <= max).")
        return
    if maximum > len(npc) + len(npc_random):
        dpg.set_value(
            SQUAD_ERROR,
            "max не может быть больше len(npc)+len(npc_random).",
        )
        return
    target_smart = str(dpg.get_value(SQUAD_SMART_INPUT)).strip()
    spawn_point = str(dpg.get_value(SQUAD_SPAWN_POINT)).strip()
    story_id = str(dpg.get_value(SQUAD_STORY_ID)).strip()
    warnings: list[str] = []
    if target_smart and target_smart == spawn_point:
        warnings.append("target_smart совпадает с точкой спавна")
    if not story_id:
        warnings.append("story_id пуст для квестового отряда")
    if warnings:
        dpg.set_value(SQUAD_ERROR, "Предупреждение: " + "; ".join(warnings))
    try:
        squad = CustomSquad(
            id=squad_id,
            faction=faction,
            template_squad_id=template or None,
            npc=npc,
            npc_random=npc_random,
            npc_in_squad=[minimum, maximum],
            target_smart=target_smart or None,
            spawn_point=spawn_point or None,
            relationship=(
                str(dpg.get_value(SQUAD_RELATIONSHIP)).strip() or None
            ),
            idle_time=float(dpg.get_value(SQUAD_IDLE_TIME) or 0.0),
            story_id=story_id or None,
            death_infos=list(_SQUAD_DEATH_INFOS),
        )
        state.create_custom_squad(squad)
    except Exception as exc:  # noqa: BLE001 - ошибка показывается в форме
        dpg.set_value(SQUAD_ERROR, str(exc))
        return
    dpg.configure_item(MODAL_SQUAD, show=False)
