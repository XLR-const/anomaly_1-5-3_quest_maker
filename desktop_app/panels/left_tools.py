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


def _ensure_npc_modal(state: StudioState) -> None:
    """Лениво создаёт модальное окно CustomNpc.

    Args:
        state (StudioState): Состояние редактора.
    """
    if dpg.does_item_exist(MODAL_NPC):
        return
    with dpg.window(
        tag=MODAL_NPC,
        label="Создать CustomNpc",
        modal=True,
        show=False,
        width=_px(520),
        height=_px(430),
        no_resize=True,
    ):
        dpg.add_text("ID персонажа")
        dpg.add_input_text(tag=NPC_ID, width=-1)
        dpg.add_text("Имя (RUS)")
        dpg.add_input_text(tag=NPC_NAME_RU, width=-1)
        dpg.add_text("Имя (ENG)")
        dpg.add_input_text(tag=NPC_NAME_EN, width=-1)
        dpg.add_text("Шаблон внешности (template_npc_id)")
        dpg.add_combo(
            tag=NPC_TEMPLATE_COMBO,
            items=[],
            width=-1,
            callback=lambda _s, value: dpg.set_value(
                NPC_TEMPLATE_INPUT, value
            ),
        )
        dpg.add_input_text(
            tag=NPC_TEMPLATE_INPUT,
            width=-1,
            hint="Например: esc_mayor_zhurov",
        )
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
        dpg.add_checkbox(
            tag=NPC_IMMORTAL,
            label="Бессмертный (immortal)",
            default_value=True,
        )
        dpg.add_checkbox(
            tag=NPC_MONEY,
            label="Бесконечные деньги (money_infinitive)",
            default_value=True,
        )
        dpg.add_text("", tag=NPC_ERROR, color=_ERROR_COLOR, wrap=_px(490))
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Создать",
                width=_px(150),
                callback=lambda: _create_npc(state),
            )
            dpg.add_button(
                label="Отмена",
                width=_px(150),
                callback=lambda: dpg.configure_item(MODAL_NPC, show=False),
            )


def _open_npc_modal(state: StudioState) -> None:
    """Открывает конструктор CustomNpc со свежими списками Палитры.

    Args:
        state (StudioState): Состояние редактора.
    """
    _ensure_npc_modal(state)
    dpg.configure_item(
        NPC_TEMPLATE_COMBO, items=_palette_ids(state, "npcs")
    )
    dpg.configure_item(
        NPC_SMART_COMBO, items=_palette_ids(state, "smarts")
    )
    dpg.set_value(NPC_ID, "")
    dpg.set_value(NPC_NAME_RU, "")
    dpg.set_value(NPC_NAME_EN, "")
    dpg.set_value(NPC_TEMPLATE_INPUT, "")
    dpg.set_value(NPC_SMART_INPUT, "")
    dpg.set_value(NPC_ERROR, "")
    dpg.set_value(NPC_IMMORTAL, True)
    dpg.set_value(NPC_MONEY, True)
    dpg.configure_item(MODAL_NPC, show=True)
    dpg.focus_item(NPC_ID)


def _create_npc(state: StudioState) -> None:
    """Создаёт CustomNpc из полей модального окна.

    Args:
        state (StudioState): Состояние редактора.
    """
    npc_id = str(dpg.get_value(NPC_ID)).strip()
    template = str(dpg.get_value(NPC_TEMPLATE_INPUT)).strip()
    if not npc_id:
        dpg.set_value(NPC_ERROR, "ID персонажа не может быть пустым.")
        return
    if not template:
        dpg.set_value(
            NPC_ERROR,
            "Укажите шаблон внешности (template_npc_id).",
        )
        return
    try:
        npc = CustomNpc(
            id=npc_id,
            name_ru=str(dpg.get_value(NPC_NAME_RU)).strip(),
            name_en=str(dpg.get_value(NPC_NAME_EN)).strip(),
            faction="stalker",
            template_npc_id=template,
            spawn_smart=(
                str(dpg.get_value(NPC_SMART_INPUT)).strip() or None
            ),
            immortal=bool(dpg.get_value(NPC_IMMORTAL)),
            money_infinitive=bool(dpg.get_value(NPC_MONEY)),
        )
        state.create_custom_npc(npc)
    except Exception as exc:  # noqa: BLE001 - ошибка показывается в форме
        dpg.set_value(NPC_ERROR, str(exc))
        return
    dpg.configure_item(MODAL_NPC, show=False)


# ---------------------------------------------------------------------------
# Модальное окно: CustomSquad
# ---------------------------------------------------------------------------


def _ensure_squad_modal(state: StudioState) -> None:
    """Лениво создаёт модальное окно CustomSquad.

    Args:
        state (StudioState): Состояние редактора.
    """
    if dpg.does_item_exist(MODAL_SQUAD):
        return
    with dpg.window(
        tag=MODAL_SQUAD,
        label="Создать CustomSquad",
        modal=True,
        show=False,
        width=_px(540),
        height=_px(620),
        no_resize=True,
    ):
        dpg.add_text("ID отряда")
        dpg.add_input_text(tag=SQUAD_ID, width=-1)
        dpg.add_text("Фракция (faction)")
        dpg.add_combo(
            tag=SQUAD_FACTION,
            items=list(FACTIONS),
            default_value=FACTIONS[0],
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
        dpg.add_text("Командир (первый в npc)")
        dpg.add_combo(tag=SQUAD_COMMANDER, items=[], width=-1)
        dpg.add_text("Дополнительные бойцы")
        dpg.add_child_window(
            tag=SQUAD_MEMBERS,
            height=_px(110),
            width=-1,
            border=True,
        )
        dpg.add_text(
            "", tag=SQUAD_ERROR, color=_ERROR_COLOR, wrap=_px(510)
        )
        with dpg.group(horizontal=True):
            dpg.add_button(
                label="Создать",
                width=_px(150),
                callback=lambda: _create_squad(state),
            )
            dpg.add_button(
                label="Отмена",
                width=_px(150),
                callback=lambda: dpg.configure_item(MODAL_SQUAD, show=False),
            )


def _refresh_squad_members(state: StudioState) -> None:
    """Пересоздаёт чекбоксы дополнительных бойцов.

    Args:
        state (StudioState): Состояние редактора.
    """
    if not dpg.does_item_exist(SQUAD_MEMBERS):
        return
    dpg.delete_item(SQUAD_MEMBERS, children_only=True)
    npc_ids = _palette_ids(state, "npcs")
    if not npc_ids:
        dpg.add_text(
            "Добавьте NPC в Палитру.",
            parent=SQUAD_MEMBERS,
            color=(140, 140, 140),
        )
        return
    for npc_id in npc_ids:
        tag = dpg.add_checkbox(
            label=npc_id,
            parent=SQUAD_MEMBERS,
            default_value=False,
        )
        dpg.set_item_user_data(tag, npc_id)


def _open_squad_modal(state: StudioState) -> None:
    """Открывает конструктор CustomSquad со свежими списками Палитры.

    Args:
        state (StudioState): Состояние редактора.
    """
    _ensure_squad_modal(state)
    dpg.configure_item(
        SQUAD_TEMPLATE_COMBO, items=_palette_ids(state, "squads")
    )
    dpg.configure_item(
        SQUAD_SMART_COMBO, items=_palette_ids(state, "smarts")
    )
    dpg.configure_item(
        SQUAD_COMMANDER, items=["", *_palette_ids(state, "npcs")]
    )
    _refresh_squad_members(state)
    dpg.set_value(SQUAD_ID, "")
    dpg.set_value(SQUAD_FACTION, FACTIONS[0])
    dpg.set_value(SQUAD_TEMPLATE_INPUT, "")
    dpg.set_value(SQUAD_SMART_INPUT, "")
    dpg.set_value(SQUAD_COMMANDER, "")
    dpg.set_value(SQUAD_ERROR, "")
    dpg.configure_item(MODAL_SQUAD, show=True)
    dpg.focus_item(SQUAD_ID)


def _selected_members() -> list[str]:
    """Собирает отмеченных дополнительных бойцов.

    Returns:
        list[str]: ID NPC из чекбоксов.
    """
    if not dpg.does_item_exist(SQUAD_MEMBERS):
        return []
    selected: list[str] = []
    for child in dpg.get_item_children(SQUAD_MEMBERS, 1) or []:
        if dpg.get_value(child):
            value = dpg.get_item_user_data(child)
            if value:
                selected.append(str(value))
    return selected


def _create_squad(state: StudioState) -> None:
    """Создаёт CustomSquad из полей модального окна.

    Args:
        state (StudioState): Состояние редактора.
    """
    squad_id = str(dpg.get_value(SQUAD_ID)).strip()
    if not squad_id:
        dpg.set_value(SQUAD_ERROR, "ID отряда не может быть пустым.")
        return
    commander = str(dpg.get_value(SQUAD_COMMANDER)).strip()
    template = str(dpg.get_value(SQUAD_TEMPLATE_INPUT)).strip()
    members = _selected_members()
    npc: list[str] = []
    for value in [commander, *members]:
        if value and value not in npc:
            npc.append(value)
    if not npc and not template:
        dpg.set_value(
            SQUAD_ERROR,
            "Выберите командира/бойцов или укажите template_squad_id.",
        )
        return
    try:
        squad = CustomSquad(
            id=squad_id,
            faction=str(dpg.get_value(SQUAD_FACTION)).strip()
            or FACTIONS[0],
            template_squad_id=template or None,
            target_smart=(
                str(dpg.get_value(SQUAD_SMART_INPUT)).strip() or None
            ),
            npc=npc,
        )
        state.create_custom_squad(squad)
    except Exception as exc:  # noqa: BLE001 - ошибка показывается в форме
        dpg.set_value(SQUAD_ERROR, str(exc))
        return
    dpg.configure_item(MODAL_SQUAD, show=False)
