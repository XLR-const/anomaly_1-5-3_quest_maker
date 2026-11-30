"""Центральная зона: визуальный редактор графа, карта сюжета и код.

Публичный API:
    build(parent, state) -> dict[str, int]
    refresh_canvas(tags, state, force=False) -> None
    refresh_node_choices(state) -> None
    refresh_code(tags, state) -> None
    refresh_map(tags, state) -> None
    delete_selected(state) -> None

Холст использует ``dpg.add_node_editor``: соединение пинов вызывает
``link_callback``, разрыв — ``delink_callback``, клавиша ``Delete`` удаляет
выбранные узлы и связи.  Любое изменение сразу пересобирает
``StudioState.project`` и ``live_python_code``.
"""

from __future__ import annotations

from typing import Any

import dearpygui.dearpygui as dpg

from desktop_app.graph_model import (
    DIALOG_ROLE_BY_LABEL,
    DIALOG_ROLE_LABELS,
    NODE_PHRASE,
    NODE_QUEST_ROOT,
    NODE_STAGE,
    ON_START_OPTIONS,
    PHRASE_ACTION_OPTIONS,
    PHRASE_CONDITION_OPTIONS,
    PIN_IN_PREV,
    PIN_OUT_NEXT,
    PIN_OUT_STAGES,
    SPEAKER_OPTIONS,
    STAGE_CONDITION_OPTIONS,
)
from desktop_app.state import StudioState

#: Фиксированный тег поля «Код (.py)» для внешнего обновления.
CODE_INPUT_TAG = "studio_code_input"

#: Фиксированный тег холста графа.
NODE_EDITOR_TAG = "studio_node_editor"

#: Тег кнопки «Скопировать код».
COPY_CODE_BUTTON = "studio_copy_code_button"

#: Индикатор и кнопка сброса масштаба холста.
ZOOM_LABEL_TAG = "studio_canvas_zoom_label"
RESET_ZOOM_BUTTON = "studio_canvas_zoom_reset"

#: Реестр обработчика колеса, привязанный к node editor.
CANVAS_WHEEL_REGISTRY = "studio_canvas_wheel_registry"

#: Текущий коэффициент масштаба холста узлов.
_CANVAS_ZOOM = 1.0

#: Минимальный и максимальный масштаб, шаг колеса.
ZOOM_MIN = 0.5
ZOOM_MAX = 1.6
ZOOM_STEP = 0.1

#: Цвета заголовков узлов по ролям.
NODE_COLORS: dict[str, tuple[int, int, int]] = {
    NODE_QUEST_ROOT: (245, 196, 92),
    NODE_STAGE: (176, 132, 245),
    "npc": (104, 168, 255),
    "actor": (112, 214, 140),
}

#: Подписи заголовков узлов.
_NODE_LABELS: dict[str, str] = {
    NODE_QUEST_ROOT: "Настройки квеста",
    NODE_STAGE: "Этап квеста",
}

_ACTIVE_STATE: StudioState | None = None
_ACTIVE_TAGS: dict[str, Any] = {}

#: graph node id -> DPG node tag.
_NODE_TAGS: dict[str, int] = {}

#: (graph node id, pin) -> DPG attribute tag.
_PIN_TAGS: dict[tuple[str, str], int] = {}

#: graph link id -> DPG link tag.
_LINK_TAGS: dict[str, int] = {}

#: DPG node tag -> graph node id.
_TAG_TO_NODE: dict[int, str] = {}

#: DPG combo tag -> (node id, field, kind of choices).
_CHOICE_TAGS: dict[int, tuple[str, str, str]] = {}

#: Ревизия графа, отрисованная на холсте.
_RENDERED_REVISION: int = -1

#: Номер кадра последнего обработанного колеса (защита от двойного вызова).
_LAST_WHEEL_FRAME: int = -1

#: Состояние панорамирования холста средней кнопкой мыши.
_LAST_PAN_POS: tuple[float, float] | None = None
_LAST_PAN_FRAME: int = -1

#: Центр графа (в базовых координатах), вокруг которого масштабируются узлы.
_ZOOM_PIVOT: tuple[float, float] = (0.0, 0.0)

#: Реестр шрифтов для масштабирования подписей и полей узлов.
ZOOM_FONT_REGISTRY = "studio_zoom_font_registry"

#: Кэш ``размер_шрифта -> тег`` (сбрасывается при новом контексте DPG).
_ZOOM_FONTS: dict[int, int] = {}

#: Путь к TTF-шрифту с кириллицей.
_ZOOM_FONT_PATH: str | None = None


def _px(value: float) -> int:
    """Масштабирует ширину виджета по DPI.

    Args:
        value (float): Базовая ширина.

    Returns:
        int: Ширина в пикселях.
    """
    try:
        from desktop_app.theme import get_dpi_scale

        return max(80, int(value * get_dpi_scale() * _CANVAS_ZOOM))
    except Exception:  # noqa: BLE001 - тема может быть не подключена
        return max(80, int(value * _CANVAS_ZOOM))


def _font_path() -> str | None:
    """Возвращает существующий TTF-шрифт с кириллицей.

    Returns:
        str | None: Путь к шрифту или ``None``.
    """
    global _ZOOM_FONT_PATH
    if _ZOOM_FONT_PATH is not None:
        return _ZOOM_FONT_PATH or None
    try:
        import os

        from desktop_app.theme import FONT_CANDIDATES

        for candidate in FONT_CANDIDATES:
            if os.path.isfile(candidate):
                _ZOOM_FONT_PATH = candidate
                return candidate
    except Exception:  # noqa: BLE001 - тема может быть не подключена
        pass
    _ZOOM_FONT_PATH = ""
    return None


def _zoom_font() -> int | None:
    """Возвращает шрифт, пропорциональный текущему масштабу холста.

    Returns:
        int | None: Тег шрифта или ``None``, если шрифт недоступен.
    """
    try:
        from desktop_app.theme import BASE_FONT_SIZE, get_dpi_scale

        size = max(
            8,
            int(round(BASE_FONT_SIZE * get_dpi_scale() * _CANVAS_ZOOM)),
        )
    except Exception:  # noqa: BLE001
        size = max(8, int(round(22 * _CANVAS_ZOOM)))
    if not dpg.does_item_exist(ZOOM_FONT_REGISTRY):
        _ZOOM_FONTS.clear()
        try:
            dpg.add_font_registry(tag=ZOOM_FONT_REGISTRY)
        except Exception:  # noqa: BLE001 - контекст ещё не готов
            return None
    cached = _ZOOM_FONTS.get(size)
    if cached is not None and dpg.does_item_exist(cached):
        return cached
    path = _font_path()
    if not path:
        return None
    try:
        tag = dpg.add_font(path, size, parent=ZOOM_FONT_REGISTRY)
    except Exception:  # noqa: BLE001 - шрифт уже загружен
        return None
    _ZOOM_FONTS[size] = tag
    return tag


def _update_pivot(state: StudioState, quest_id: str) -> None:
    """Вычисляет центр графа для масштабирования без диагонального сноса.

    Args:
        state (StudioState): Состояние редактора.
        quest_id (str): ID квеста.
    """
    global _ZOOM_PIVOT
    positions = []
    for node in state.quest_graph(quest_id).get("nodes") or []:
        pos = node.get("pos") or [0.0, 0.0]
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            positions.append((float(pos[0]), float(pos[1])))
    if not positions:
        _ZOOM_PIVOT = (0.0, 0.0)
        return
    xs = [pos[0] for pos in positions]
    ys = [pos[1] for pos in positions]
    _ZOOM_PIVOT = (
        (min(xs) + max(xs)) / 2.0,
        (min(ys) + max(ys)) / 2.0,
    )


def _display_position(base: list[float] | tuple[float, float]) -> list[float]:
    """Преобразует базовые координаты узла в экранные с учётом масштаба.

    Args:
        base (list[float] | tuple[float, float]): Базовые координаты.

    Returns:
        list[float]: Координаты для ``dpg.add_node``.
    """
    return [
        _ZOOM_PIVOT[0] + (float(base[0]) - _ZOOM_PIVOT[0]) * _CANVAS_ZOOM,
        _ZOOM_PIVOT[1] + (float(base[1]) - _ZOOM_PIVOT[1]) * _CANVAS_ZOOM,
    ]


def _base_position(display: list[float] | tuple[float, float]) -> list[float]:
    """Преобразует экранные координаты узла обратно в базовые.

    Args:
        display (list[float] | tuple[float, float]): Экранные координаты.

    Returns:
        list[float]: Базовые координаты.
    """
    return [
        _ZOOM_PIVOT[0]
        + (float(display[0]) - _ZOOM_PIVOT[0]) / _CANVAS_ZOOM,
        _ZOOM_PIVOT[1]
        + (float(display[1]) - _ZOOM_PIVOT[1]) / _CANVAS_ZOOM,
    ]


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
        ``map_container`` и ``copy_code_button``.
    """
    global _ACTIVE_STATE, _ACTIVE_TAGS
    _ACTIVE_STATE = state
    tags: dict[str, int] = {}
    _ACTIVE_TAGS = tags
    with dpg.tab_bar(
        parent=parent,
        callback=lambda sender, app_data: _on_tab_selected(
            sender, app_data, state
        ),
    ) as tab_bar:
        tags["tab_bar"] = tab_bar
        with dpg.tab(label="Холст графа"):
            with dpg.group(horizontal=True):
                tags["zoom_label"] = dpg.add_text(
                    "Масштаб: 100%", tag=ZOOM_LABEL_TAG
                )
                tags["reset_zoom_button"] = dpg.add_button(
                    label="Сброс (100%)",
                    tag=RESET_ZOOM_BUTTON,
                    callback=_on_reset_zoom,
                )
            with dpg.child_window(height=-1, width=-1):
                tags["node_editor"] = dpg.add_node_editor(
                    tag=NODE_EDITOR_TAG,
                    width=-1,
                    height=-1,
                    minimap=True,
                    minimap_location=dpg.mvNodeMiniMap_Location_BottomRight,
                    callback=_on_link,
                    delink_callback=_on_delink,
                )
        with dpg.tab(label="Карта всего сюжета"):
            tags["map_container"] = dpg.add_child_window(
                height=-1, width=-1
            )
            refresh_map(tags, state)
        with dpg.tab(label="Код (.py)"):
            with dpg.group(horizontal=True):
                tags["copy_code_button"] = dpg.add_button(
                    label="Скопировать код",
                    tag=COPY_CODE_BUTTON,
                    callback=_copy_code,
                )
                dpg.add_text(
                    "Файл пересобирается при любом изменении графа.",
                    color=(150, 150, 150),
                )
            tags["code_input"] = dpg.add_input_text(
                tag=CODE_INPUT_TAG,
                multiline=True,
                readonly=True,
                width=-1,
                height=-1,
                default_value=state.live_python_code,
            )
    try:
        dpg.add_key_press_handler(
            key=dpg.mvKey_Delete, callback=_on_delete_key
        )
    except Exception:  # noqa: BLE001 - обработчик уже зарегистрирован
        pass
    editor = tags.get("node_editor")
    if editor is not None and dpg.does_item_exist(editor):
        try:
            with dpg.handler_registry(tag=CANVAS_WHEEL_REGISTRY):
                dpg.add_mouse_wheel_handler(
                    callback=_on_mouse_wheel,
                    parent=CANVAS_WHEEL_REGISTRY,
                    user_data="canvas",
                )
                dpg.add_mouse_drag_handler(
                    button=dpg.mvMouseButton_Middle,
                    callback=_on_middle_drag,
                    parent=CANVAS_WHEEL_REGISTRY,
                    user_data="canvas",
                )
                dpg.add_mouse_down_handler(
                    button=dpg.mvMouseButton_Middle,
                    callback=_on_middle_down,
                    parent=CANVAS_WHEEL_REGISTRY,
                )
                dpg.add_mouse_release_handler(
                    button=dpg.mvMouseButton_Middle,
                    callback=_on_middle_release,
                    parent=CANVAS_WHEEL_REGISTRY,
                )
            dpg.bind_item_handler_registry(editor, CANVAS_WHEEL_REGISTRY)
        except Exception:  # noqa: BLE001 - реестр уже создан
            pass
    try:
        dpg.add_mouse_wheel_handler(callback=_on_mouse_wheel)
        dpg.add_mouse_drag_handler(
            button=dpg.mvMouseButton_Middle, callback=_on_middle_drag
        )
        dpg.add_mouse_down_handler(
            button=dpg.mvMouseButton_Middle, callback=_on_middle_down
        )
        dpg.add_mouse_release_handler(
            button=dpg.mvMouseButton_Middle, callback=_on_middle_release
        )
    except Exception:  # noqa: BLE001 - обработчик уже зарегистрирован
        pass
    _update_zoom_label()
    refresh_canvas(tags, state, force=True)
    return tags


# ---------------------------------------------------------------------------
# Отрисовка холста
# ---------------------------------------------------------------------------


def _update_zoom_label() -> None:
    """Обновляет текст индикатора масштаба холста."""
    if dpg.does_item_exist(ZOOM_LABEL_TAG):
        dpg.set_value(
            ZOOM_LABEL_TAG,
            f"Масштаб: {int(round(_CANVAS_ZOOM * 100))}%",
        )


def set_canvas_zoom(
    state: StudioState | None = None, zoom: float = 1.0
) -> float:
    """Меняет масштаб холста и пропорционально двигает узлы.

    Args:
        state (StudioState | None): Состояние редактора.
        zoom (float): Желаемый коэффициент (0.5..1.6).

    Returns:
        float: Итоговый коэффициент масштаба.
    """
    global _CANVAS_ZOOM
    state = state or _ACTIVE_STATE
    target = round(
        max(ZOOM_MIN, min(ZOOM_MAX, float(zoom))), 1
    )
    if target == _CANVAS_ZOOM:
        _update_zoom_label()
        return _CANVAS_ZOOM
    if state is not None:
        _sync_positions(state)
    _CANVAS_ZOOM = target
    _update_zoom_label()
    if state is not None:
        refresh_canvas(None, state, force=True, sync=False)
    return _CANVAS_ZOOM


def _is_canvas_hovered(item: int | str | None = None) -> bool:
    """Проверяет, находится ли курсор над холстом или его потомками.

    ``dpg.is_item_hovered`` для node editor возвращает ``False``, когда
    курсор стоит над узлом или полем внутри узла.  Поэтому область холста
    проверяется рекурсивно по всем дочерним элементам.

    Args:
        item (int | str | None): Проверяемый элемент; ``None`` — холст.

    Returns:
        bool: ``True``, если курсор над холстом.
    """
    target = NODE_EDITOR_TAG if item is None else item
    if not dpg.does_item_exist(target):
        return False
    try:
        if dpg.is_item_hovered(target):
            return True
    except Exception:  # noqa: BLE001 - элемент мог быть удалён
        return False
    try:
        children = dpg.get_item_children(target, 1) or []
    except Exception:  # noqa: BLE001
        children = []
    return any(_is_canvas_hovered(child) for child in children)


def _on_mouse_wheel(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """Масштабирует холст колёсиком при наведении на node editor.

    Args:
        sender (int | str): Тег обработчика.
        app_data (Any): Направление прокрутки (обычно ``+1``/``-1``).
        user_data (Any): Не используется.
    """
    global _LAST_WHEEL_FRAME
    state = _ACTIVE_STATE
    if state is None:
        return
    if user_data != "canvas" and not _is_canvas_hovered():
        return
    try:
        frame = int(dpg.get_frame_count())
    except Exception:  # noqa: BLE001 - контекст ещё не запущен
        frame = -1
    if frame != -1 and frame == _LAST_WHEEL_FRAME:
        return
    _LAST_WHEEL_FRAME = frame
    delta = app_data
    if isinstance(delta, (tuple, list)) and delta:
        delta = delta[0]
    try:
        direction = 1 if float(delta) > 0 else -1
    except (TypeError, ValueError):
        direction = 0
    if not direction:
        return
    set_canvas_zoom(state, _CANVAS_ZOOM + direction * ZOOM_STEP)


def _on_reset_zoom(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """Сбрасывает масштаб холста к 100%.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Не используется.
    """
    set_canvas_zoom(_ACTIVE_STATE, 1.0)


def _on_middle_down(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """Запоминает начало панорамирования средней кнопкой.

    Args:
        sender (int | str): Тег обработчика.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Не используется.
    """
    global _LAST_PAN_POS
    try:
        _LAST_PAN_POS = tuple(dpg.get_mouse_pos())
    except Exception:  # noqa: BLE001 - контекст ещё не готов
        _LAST_PAN_POS = None


def _on_middle_release(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """Завершает панорамирование средней кнопкой.

    Args:
        sender (int | str): Тег обработчика.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Не используется.
    """
    global _LAST_PAN_POS
    _LAST_PAN_POS = None


def _on_middle_drag(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """Двигает все узлы холста при перетаскивании средней кнопкой.

    Args:
        sender (int | str): Тег обработчика.
        app_data (Any): Данные Dear PyGui (дельта мыши).
        user_data (Any): ``"canvas"`` для обработчика, привязанного к холсту.
    """
    global _LAST_PAN_POS, _LAST_PAN_FRAME, _ZOOM_PIVOT
    state = _ACTIVE_STATE
    if state is None:
        return
    if user_data != "canvas" and not _is_canvas_hovered():
        return
    try:
        frame = int(dpg.get_frame_count())
    except Exception:  # noqa: BLE001
        frame = -1
    if frame != -1 and frame == _LAST_PAN_FRAME:
        return
    _LAST_PAN_FRAME = frame
    try:
        mouse = tuple(dpg.get_mouse_pos())
    except Exception:  # noqa: BLE001
        mouse = None
    if _LAST_PAN_POS is None:
        if mouse is not None:
            _LAST_PAN_POS = mouse
        return
    if mouse is None:
        return
    dx = float(mouse[0]) - float(_LAST_PAN_POS[0])
    dy = float(mouse[1]) - float(_LAST_PAN_POS[1])
    _LAST_PAN_POS = mouse
    if abs(dx) < 0.01 and abs(dy) < 0.01:
        return
    for node_id, tag in list(_NODE_TAGS.items()):
        if not dpg.does_item_exist(tag):
            continue
        try:
            position = dpg.get_item_pos(tag)
        except Exception:  # noqa: BLE001
            continue
        new_pos = [float(position[0]) + dx, float(position[1]) + dy]
        dpg.set_item_pos(tag, new_pos)
        base_x, base_y = _base_position(new_pos)
        state.set_graph_node_position(node_id, base_x, base_y)
        state.set_node_position(
            f"graph_base:{state.active_quest}:{node_id}",
            base_x,
            base_y,
        )
    if _CANVAS_ZOOM:
        _ZOOM_PIVOT = (
            _ZOOM_PIVOT[0] + dx / _CANVAS_ZOOM,
            _ZOOM_PIVOT[1] + dy / _CANVAS_ZOOM,
        )


def _sync_positions(state: StudioState) -> None:
    """Переносит позиции DPG в базовые координаты модели и node_positions.

    Args:
        state (StudioState): Состояние редактора.
    """
    quest_id = str(state.active_quest or "")
    for node_id, tag in list(_NODE_TAGS.items()):
        if not dpg.does_item_exist(tag):
            continue
        try:
            position = dpg.get_item_pos(tag)
        except Exception:  # noqa: BLE001 - узел ещё не отрисован
            continue
        if isinstance(position, (list, tuple)) and len(position) >= 2:
            base_x, base_y = _base_position(position)
            state.set_graph_node_position(node_id, base_x, base_y)
            state.set_node_position(
                f"graph_base:{quest_id}:{node_id}", base_x, base_y
            )


def refresh_canvas(
    tags: dict[str, Any] | None = None,
    state: StudioState | None = None,
    force: bool = False,
    sync: bool = True,
) -> None:
    """Пересоздаёт узлы и связи активного квеста.

    Args:
        tags (dict[str, Any] | None): Теги панели.
        state (StudioState | None): Состояние редактора.
        force (bool): Пересоздать холст даже без изменения ревизии.
        sync (bool): Синхронизировать позиции DPG перед перерисовкой.
    """
    global _RENDERED_REVISION
    state = state or _ACTIVE_STATE
    tags = tags or _ACTIVE_TAGS or {}
    editor = tags.get("node_editor") or NODE_EDITOR_TAG
    if state is None or not dpg.does_item_exist(editor):
        return
    if not force and state.graph_revision == _RENDERED_REVISION:
        refresh_node_choices(state)
        return
    if sync:
        _sync_positions(state)
    dpg.delete_item(editor, children_only=True)
    _NODE_TAGS.clear()
    _PIN_TAGS.clear()
    _LINK_TAGS.clear()
    _TAG_TO_NODE.clear()
    _CHOICE_TAGS.clear()
    quest_id = state.active_quest
    if not quest_id or quest_id not in state.project.quests:
        _RENDERED_REVISION = state.graph_revision
        return
    _update_pivot(state, quest_id)
    graph = state.quest_graph(quest_id)
    stage_index = 0
    for node in list(graph.get("nodes") or []):
        if node.get("type") == NODE_STAGE:
            _build_node(state, quest_id, node, stage_index)
            stage_index += 1
        else:
            _build_node(state, quest_id, node, 0)
    for link in list(graph.get("links") or []):
        _build_link(editor, link)
    _RENDERED_REVISION = state.graph_revision
    refresh_node_choices(state)


def _node_title(node: dict[str, Any], stage_index: int) -> str:
    """Возвращает человекочитаемый заголовок узла.

    Args:
        node (dict[str, Any]): Узел графа.
        stage_index (int): Номер этапа.

    Returns:
        str: Заголовок.
    """
    node_type = node.get("type")
    if node_type == NODE_QUEST_ROOT:
        return _NODE_LABELS[NODE_QUEST_ROOT]
    if node_type == NODE_STAGE:
        return f"Этап {stage_index}"
    speaker = str((node.get("data") or {}).get("speaker") or "npc")
    return SPEAKER_OPTIONS.get(speaker, "Реплика NPC")


def _node_color(node: dict[str, Any]) -> tuple[int, int, int]:
    """Возвращает цвет заголовка узла.

    Args:
        node (dict[str, Any]): Узел графа.

    Returns:
        tuple[int, int, int]: RGB-цвет.
    """
    node_type = node.get("type")
    if node_type == NODE_PHRASE:
        speaker = str((node.get("data") or {}).get("speaker") or "npc")
        return NODE_COLORS.get(speaker, NODE_COLORS["npc"])
    return NODE_COLORS.get(str(node_type), (220, 220, 220))


def _build_node(
    state: StudioState,
    quest_id: str,
    node: dict[str, Any],
    stage_index: int,
) -> None:
    """Строит один узел со всеми полями и пинами.

    Args:
        state (StudioState): Состояние редактора.
        quest_id (str): ID квеста.
        node (dict[str, Any]): Узел графа.
        stage_index (int): Номер этапа для заголовка.
    """
    node_id = str(node.get("id"))
    node_type = node.get("type")
    title = _node_title(node, stage_index)
    tag = f"graph_node::{quest_id}::{node_id}"
    position = node.get("pos") or [40.0, 40.0]
    with dpg.node(
        label=title,
        parent=NODE_EDITOR_TAG,
        pos=_display_position(position),
        tag=tag,
    ) as node_tag:
        _NODE_TAGS[node_id] = node_tag
        _TAG_TO_NODE[node_tag] = node_id
        with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
            dpg.add_text(title, color=_node_color(node))
        if node_type == NODE_QUEST_ROOT:
            _build_root_fields(state, node_id, node.get("data") or {})
        elif node_type == NODE_STAGE:
            _build_stage_fields(state, node_id, node.get("data") or {})
        elif node_type == NODE_PHRASE:
            _build_phrase_fields(state, node_id, node.get("data") or {})
        if node_type != NODE_QUEST_ROOT:
            with dpg.node_attribute(
                attribute_type=dpg.mvNode_Attr_Input,
                shape=dpg.mvNode_PinShape_Circle,
            ) as pin:
                dpg.add_text("Вход")
            _register_pin(node_id, PIN_IN_PREV, pin, "in")
        out_pin = (
            PIN_OUT_STAGES if node_type == NODE_QUEST_ROOT else PIN_OUT_NEXT
        )
        with dpg.node_attribute(
            attribute_type=dpg.mvNode_Attr_Output,
            shape=dpg.mvNode_PinShape_Circle,
        ) as pin:
            dpg.add_text(
                "Этапы" if node_type == NODE_QUEST_ROOT else "Далее"
            )
        _register_pin(node_id, out_pin, pin, "out")
        font = _zoom_font()
        if font is not None:
            try:
                dpg.bind_item_font(node_tag, font)
            except Exception:  # noqa: BLE001 - шрифт уже удалён
                pass


def _register_pin(
    node_id: str, pin_name: str, tag: int, direction: str
) -> None:
    """Запоминает тег пина и его назначение.

    Args:
        node_id (str): ID узла.
        pin_name (str): Имя пина.
        tag (int): Тег node_attribute.
        direction (str): ``in`` или ``out``.
    """
    _PIN_TAGS[(node_id, pin_name)] = tag
    dpg.set_item_user_data(
        tag,
        {"direction": direction, "node": node_id, "pin": pin_name},
    )


def _static(label: str) -> None:
    """Добавляет подпись поля внутри статического атрибута.

    Args:
        label (str): Текст подписи.
    """
    dpg.add_text(label, color=(170, 176, 186))


def _text_field(
    state: StudioState,
    node_id: str,
    field: str,
    value: str,
    label: str,
    multiline: bool = False,
) -> int:
    """Добавляет текстовое поле узла.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        field (str): Поле ``data``.
        value (str): Текущее значение.
        label (str): Подпись.
        multiline (bool): Многострочное поле.

    Returns:
        int: Тег поля.
    """
    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
        _static(label)
        kwargs: dict[str, Any] = {}
        if multiline:
            kwargs["height"] = _px(54)
        return dpg.add_input_text(
            default_value=str(value or ""),
            width=_px(250),
            multiline=multiline,
            callback=_on_text_change,
            user_data=(node_id, field),
            **kwargs,
        )


def _int_field(
    state: StudioState,
    node_id: str,
    field: str,
    value: int,
    label: str,
) -> int:
    """Добавляет числовое поле узла.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        field (str): Поле ``data``.
        value (int): Текущее значение.
        label (str): Подпись.

    Returns:
        int: Тег поля.
    """
    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
        _static(label)
        return dpg.add_input_int(
            default_value=int(value or 0),
            width=_px(160),
            min_value=0,
            min_clamped=True,
            callback=_on_int_change,
            user_data=(node_id, field),
        )


def _bool_field(
    node_id: str, field: str, value: bool, label: str
) -> int:
    """Добавляет чекбокс узла.

    Args:
        node_id (str): ID узла.
        field (str): Поле ``data``.
        value (bool): Текущее значение.
        label (str): Подпись.

    Returns:
        int: Тег чекбокса.
    """
    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
        return dpg.add_checkbox(
            label=label,
            default_value=bool(value),
            callback=_on_bool_change,
            user_data=(node_id, field),
        )


def _choice_combo(
    node_id: str,
    field: str,
    options: dict[str, str],
    value: str,
    label: str,
    rebuild: bool = False,
) -> int:
    """Добавляет выпадающий список фиксированных вариантов.

    Args:
        node_id (str): ID узла.
        field (str): Поле ``data``.
        options (dict[str, str]): ``ключ -> подпись``.
        value (str): Текущий ключ.
        label (str): Подпись.
        rebuild (bool): Пересоздать узел и контекстные поля.

    Returns:
        int: Тег combo.
    """
    labels = list(options.values())
    reverse = {caption: key for key, caption in options.items()}
    current = options.get(str(value), labels[0] if labels else "")
    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
        _static(label)
        return dpg.add_combo(
            items=labels,
            default_value=current,
            width=_px(250),
            callback=_on_mapped_combo_change,
            user_data=(node_id, field, reverse, rebuild),
        )


def _resource_choices(state: StudioState) -> list[str]:
    """Собирает общий список ресурсов Палитры.

    Args:
        state (StudioState): Состояние редактора.

    Returns:
        list[str]: Уникальные ID смартов, NPC, отрядов и предметов.
    """
    values: list[str] = []
    for category in ("smarts", "npcs", "squads", "items"):
        for entry in state.palette.get(category, []):
            identifier = str(entry.get("id") or "").strip()
            if identifier and identifier not in values:
                values.append(identifier)
    return values


def _category_choices(state: StudioState, category: str) -> list[str]:
    """Возвращает ID записей одной категории Палитры.

    Args:
        state (StudioState): Состояние редактора.
        category (str): Категория.

    Returns:
        list[str]: Список ID.
    """
    result: list[str] = []
    for entry in state.palette.get(category, []):
        identifier = str(entry.get("id") or "").strip()
        if identifier and identifier not in result:
            result.append(identifier)
    return result


def _choices_for(state: StudioState, kind: str) -> list[str]:
    """Возвращает список выбора для вида ресурса.

    Args:
        state (StudioState): Состояние редактора.
        kind (str): ``npcs``, ``items``, ``target`` или ``resources``.

    Returns:
        list[str]: Список ID.
    """
    if kind == "npcs":
        return _category_choices(state, "npcs")
    if kind == "items":
        return _category_choices(state, "items")
    if kind == "infos":
        return list(state.info_portions)
    if kind == "target":
        values: list[str] = []
        for category in ("smarts", "npcs", "squads"):
            for identifier in _category_choices(state, category):
                if identifier not in values:
                    values.append(identifier)
        return values
    return _resource_choices(state)


def _resource_row(
    state: StudioState,
    node_id: str,
    field: str,
    value: str,
    label: str,
    kind: str = "resources",
) -> int:
    """Строит поле ресурса: ручной ввод + список из Палитры.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        field (str): Поле ``data``.
        value (str): Текущее значение.
        label (str): Подпись.
        kind (str): Вид списка выбора.

    Returns:
        int: Тег поля ввода.
    """
    choices = _choices_for(state, kind)
    current = str(value or "")
    if current and current not in choices:
        choices = [current, *choices]
    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
        _static(label)
        input_tag = dpg.add_input_text(
            default_value=current,
            width=_px(250),
            callback=_on_text_change,
            user_data=(node_id, field),
        )
        combo_tag = dpg.add_combo(
            items=choices,
            width=_px(250),
            callback=_on_choice_to_input,
            user_data=(input_tag, node_id, field),
        )
        _CHOICE_TAGS[combo_tag] = (node_id, field, kind)
    return input_tag


def _target_combo(
    state: StudioState,
    node_id: str,
    value: str,
    label: str = "Цель",
) -> int:
    """Строит выпадающий список цели этапа.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        value (str): Текущая цель.
        label (str): Подпись.

    Returns:
        int: Тег combo.
    """
    choices = _choices_for(state, "target")
    current = str(value or "")
    if current and current not in choices:
        choices = [current, *choices]
    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
        _static(label)
        tag = dpg.add_combo(
            items=choices,
            default_value=current,
            width=_px(250),
            callback=_on_text_change,
            user_data=(node_id, "target"),
        )
        _CHOICE_TAGS[tag] = (node_id, "target", "target")
    return tag


def _build_root_fields(
    state: StudioState, node_id: str, data: dict[str, Any]
) -> None:
    """Строит поля узла «Настройки квеста».

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        data (dict[str, Any]): Данные узла.
    """
    _resource_row(
        state,
        node_id,
        "giver_npc",
        str(data.get("giver_npc") or ""),
        "Квестодатель (giver_npc)",
        "npcs",
    )
    _text_field(
        state,
        node_id,
        "descr_ru",
        str(data.get("descr_ru") or ""),
        "Описание квеста",
        multiline=True,
    )
    _int_field(
        state,
        node_id,
        "reward_money",
        int(data.get("reward_money") or 0),
        "Награда: деньги",
    )
    _resource_row(
        state,
        node_id,
        "reward_item",
        str(data.get("reward_item") or ""),
        "Награда: предмет",
        "items",
    )
    _int_field(
        state,
        node_id,
        "reward_item_count",
        int(data.get("reward_item_count") or 1),
        "Количество предметов",
    )
    _bool_field(
        node_id,
        "storyline",
        bool(data.get("storyline", True)),
        "Одноразовый / сюжетный",
    )


def _palette_combo(
    state: StudioState,
    node_id: str,
    field: str,
    value: str,
    label: str,
    category: str,
) -> int:
    """Строит строгий выпадающий список из одной категории Палитры.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        field (str): Поле ``data``.
        value (str): Текущее значение.
        label (str): Подпись.
        category (str): Категория Палитры.

    Returns:
        int: Тег combo.
    """
    choices = _category_choices(state, category)
    current = str(value or "")
    if current and current not in choices:
        choices = [current, *choices]
    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
        _static(label)
        tag = dpg.add_combo(
            items=choices,
            default_value=current,
            width=_px(250),
            callback=_on_text_change,
            user_data=(node_id, field),
        )
        _CHOICE_TAGS[tag] = (node_id, field, category)
    return tag


def _info_row(
    state: StudioState,
    node_id: str,
    field: str,
    value: str,
    label: str = "Инфопоршень проекта",
) -> int:
    """Строит выбор инфопоршня с ручным вводом и авто-добавлением.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        field (str): Поле ``data``.
        value (str): Текущее значение.
        label (str): Подпись.

    Returns:
        int: Тег поля ввода.
    """
    choices = list(state.info_portions)
    current = str(value or "")
    if current and current not in choices:
        choices = [current, *choices]
    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
        _static(label)
        input_tag = dpg.add_input_text(
            default_value=current,
            width=_px(250),
            on_enter=True,
            callback=_on_info_enter,
            user_data=(node_id, field),
        )
        tag = dpg.add_combo(
            items=choices,
            width=_px(250),
            callback=_on_choice_to_input,
            user_data=(input_tag, node_id, field),
        )
        _CHOICE_TAGS[tag] = (node_id, field, "infos")
    return input_tag


def _money_field(
    state: StudioState, node_id: str, field: str, value: Any
) -> None:
    """Строит числовое поле суммы.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        field (str): Поле ``data``.
        value (Any): Текущее значение.
    """
    _int_field(state, node_id, field, int(value or 0), "Сумма (RU)")


def _build_stage_fields(
    state: StudioState, node_id: str, data: dict[str, Any]
) -> None:
    """Строит поля узла «Этап квеста» с контекстными параметрами.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        data (dict[str, Any]): Данные узла.
    """
    _text_field(
        state, node_id, "descr_ru", str(data.get("descr_ru") or ""),
        "Задача в КПК", multiline=True,
    )
    _text_field(
        state, node_id, "msg_ru", str(data.get("msg_ru") or ""),
        "Уведомление КПК",
    )
    _target_combo(state, node_id, str(data.get("target") or ""))
    on_start = str(data.get("on_start") or "none")
    _choice_combo(
        node_id, "on_start", ON_START_OPTIONS, on_start,
        "При старте этапа", rebuild=True,
    )
    if on_start == "spawn_squad":
        _palette_combo(
            state, node_id, "on_start_squad",
            str(data.get("on_start_squad") or ""),
            "Отряд (из Палитры)", "squads",
        )
        _palette_combo(
            state, node_id, "on_start_smart",
            str(data.get("on_start_smart") or ""),
            "Смарт спавна (из Палитры)", "smarts",
        )
    elif on_start == "clear_smart":
        _palette_combo(
            state, node_id, "on_start_smart",
            str(data.get("on_start_smart") or ""),
            "Смарт (из Палитры)", "smarts",
        )
    elif on_start == "give_item":
        _palette_combo(
            state, node_id, "on_start_item",
            str(data.get("on_start_item") or ""),
            "Предмет (из Палитры)", "items",
        )
    elif on_start == "give_info":
        _info_row(
            state, node_id, "on_start_info",
            str(data.get("on_start_info") or ""),
        )
    condition = str(data.get("condition") or "none")
    _choice_combo(
        node_id, "condition", STAGE_CONDITION_OPTIONS, condition,
        "Условие перехода к следующему этапу", rebuild=True,
    )
    if condition == "has_info":
        _info_row(
            state, node_id, "condition_info",
            str(data.get("condition_info") or ""),
            "Инфопоршень проекта",
        )
    elif condition == "has_item":
        _palette_combo(
            state, node_id, "condition_item",
            str(data.get("condition_item") or ""),
            "Предмет (из Палитры)", "items",
        )
    elif condition == "has_money":
        _money_field(
            state, node_id, "condition_money", data.get("condition_money")
        )
    elif condition == "smart_owner":
        _palette_combo(
            state, node_id, "condition_smart",
            str(data.get("condition_smart") or ""),
            "Смарт (из Палитры)", "smarts",
        )


def _build_phrase_fields(
    state: StudioState, node_id: str, data: dict[str, Any]
) -> None:
    """Строит поля реплики игрока или NPC.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        data (dict[str, Any]): Данные узла.
    """
    speaker = str(data.get("speaker") or "npc")
    if speaker == "actor":
        _text_field(
            state, node_id, "text_ru", str(data.get("text_ru") or ""),
            "Текст реплики игрока", multiline=True,
        )
        condition = str(data.get("condition") or "none")
        _choice_combo(
            node_id, "condition", PHRASE_CONDITION_OPTIONS, condition,
            "Условие показа", rebuild=True,
        )
        if condition in ("has_info", "dont_has_info"):
            _info_row(
                state, node_id, "condition_info",
                str(data.get("condition_info") or ""),
            )
        elif condition == "has_item":
            _palette_combo(
                state, node_id, "condition_item",
                str(data.get("condition_item") or ""),
                "Предмет (из Палитры)", "items",
            )
        elif condition == "has_money":
            _money_field(
                state, node_id, "condition_money", data.get("condition_money")
            )
        return
    _palette_combo(
        state, node_id, "npc", str(data.get("npc") or ""),
        "Кто говорит (NPC из Палитры)", "npcs",
    )
    _text_field(
        state, node_id, "text_ru", str(data.get("text_ru") or ""),
        "Текст ответа NPC", multiline=True,
    )
    action = str(data.get("action") or "none")
    _choice_combo(
        node_id, "action", PHRASE_ACTION_OPTIONS, action,
        "Действие", rebuild=True,
    )
    if action in ("give_info", "remove_info"):
        _info_row(
            state, node_id, "action_info",
            str(data.get("action_info") or ""),
        )
    elif action in ("give_item", "take_item"):
        _palette_combo(
            state, node_id, "action_item",
            str(data.get("action_item") or ""),
            "Предмет (из Палитры)", "items",
        )
    elif action in ("give_money", "take_money"):
        _money_field(
            state, node_id, "action_money", data.get("action_money")
        )
    elif action == "spawn_squad":
        _palette_combo(
            state, node_id, "action_squad",
            str(data.get("action_squad") or ""),
            "Отряд (из Палитры)", "squads",
        )
        _palette_combo(
            state, node_id, "action_smart",
            str(data.get("action_smart") or ""),
            "Смарт спавна (из Палитры)", "smarts",
        )


def _build_link(editor: int, link: dict[str, Any]) -> None:
    """Создаёт визуальную связь пинов.

    Args:
        editor (int): Тег node editor.
        link (dict[str, Any]): Связь графа.
    """
    source = _PIN_TAGS.get((str(link.get("from")), PIN_OUT_NEXT))
    if source is None:
        source = _PIN_TAGS.get((str(link.get("from")), PIN_OUT_STAGES))
    target = _PIN_TAGS.get((str(link.get("to")), PIN_IN_PREV))
    if source is None or target is None:
        return
    try:
        tag = dpg.add_node_link(source, target, parent=editor)
    except Exception:  # noqa: BLE001 - несовместимые пины
        return
    _LINK_TAGS[str(link.get("id"))] = tag
    dpg.set_item_user_data(tag, str(link.get("id")))


def _refresh_label(node_id: str, state: StudioState) -> None:
    """Обновляет заголовок узла после изменения текста.

    Args:
        node_id (str): ID узла.
        state (StudioState): Состояние редактора.
    """
    tag = _NODE_TAGS.get(node_id)
    if not tag or not dpg.does_item_exist(tag):
        return
    node = None
    for item in state.quest_graph().get("nodes", []):
        if item.get("id") == node_id:
            node = item
            break
    if node is None:
        return
    title = _node_title(node, 0)
    dpg.configure_item(tag, label=title)


# ---------------------------------------------------------------------------
# Колбэки полей
# ---------------------------------------------------------------------------


def _apply(node_id: str, field: str, value: Any) -> None:
    """Записывает значение поля в граф и пересобирает код.

    Args:
        node_id (str): ID узла.
        field (str): Поле ``data``.
        value (Any): Новое значение.
    """
    state = _ACTIVE_STATE
    if state is None:
        return
    state.update_graph_node(node_id, **{field: value})
    refresh_code(_ACTIVE_TAGS, state)
    _refresh_label(node_id, state)


def _on_text_change(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Обрабатывает изменение текстового поля.

    Args:
        sender (int | str): Тег поля.
        app_data (Any): Новое значение.
        user_data (Any): ``(node_id, field)``.
    """
    if isinstance(user_data, (tuple, list)) and len(user_data) >= 2:
        _apply(str(user_data[0]), str(user_data[1]), str(app_data or ""))


def _on_info_enter(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Сохраняет новый инфопоршень и добавляет его в общий список.

    Args:
        sender (int | str): Тег поля.
        app_data (Any): Введённое имя.
        user_data (Any): ``(node_id, field)``.
    """
    if not isinstance(user_data, (tuple, list)) or len(user_data) < 2:
        return
    node_id, field = str(user_data[0]), str(user_data[1])
    value = str(app_data or "").strip()
    _apply(node_id, field, value)
    state = _ACTIVE_STATE
    if state is not None and value:
        state.add_info_portion(value)
        refresh_node_choices(state)


def _on_int_change(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Обрабатывает изменение числового поля.

    Args:
        sender (int | str): Тег поля.
        app_data (Any): Новое значение.
        user_data (Any): ``(node_id, field)``.
    """
    if isinstance(user_data, (tuple, list)) and len(user_data) >= 2:
        _apply(str(user_data[0]), str(user_data[1]), int(app_data or 0))


def _on_bool_change(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Обрабатывает изменение чекбокса.

    Args:
        sender (int | str): Тег чекбокса.
        app_data (Any): Новое значение.
        user_data (Any): ``(node_id, field)``.
    """
    if isinstance(user_data, (tuple, list)) and len(user_data) >= 2:
        _apply(str(user_data[0]), str(user_data[1]), bool(app_data))


def _on_mapped_combo_change(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Обрабатывает список с русскими подписями.

    Args:
        sender (int | str): Тег combo.
        app_data (Any): Выбранная подпись.
        user_data (Any): ``(node_id, field, reverse_map)``.
    """
    if not isinstance(user_data, (tuple, list)) or len(user_data) < 3:
        return
    node_id, field, reverse = user_data[0], user_data[1], user_data[2]
    value = reverse.get(app_data, app_data) if isinstance(reverse, dict) else app_data
    _apply(str(node_id), str(field), str(value or ""))
    if len(user_data) >= 4 and user_data[3] and _ACTIVE_STATE is not None:
        refresh_canvas(None, _ACTIVE_STATE, force=True)


def _on_choice_to_input(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Переносит выбор ресурса в текстовое поле.

    Args:
        sender (int | str): Тег combo.
        app_data (Any): Выбранный ID.
        user_data (Any): ``(input_tag, node_id, field)``.
    """
    if not isinstance(user_data, (tuple, list)) or len(user_data) < 3:
        return
    input_tag, node_id, field = user_data
    value = str(app_data or "")
    if dpg.does_item_exist(input_tag):
        dpg.set_value(input_tag, value)
    _apply(str(node_id), str(field), value)


# ---------------------------------------------------------------------------
# Связи и удаление
# ---------------------------------------------------------------------------


def _on_link(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """``link_callback``: соединяет два пина и пересобирает проект.

    Args:
        sender (int | str): Тег node editor.
        app_data (Any): Пара ``(output_attribute, input_attribute)``.
        user_data (Any): Не используется.
    """
    state = _ACTIVE_STATE
    if state is None or not isinstance(app_data, (tuple, list)):
        return
    if len(app_data) < 2:
        return
    first = dpg.get_item_user_data(app_data[0]) or {}
    second = dpg.get_item_user_data(app_data[1]) or {}
    out_data, in_data = first, second
    if first.get("direction") != "out" or second.get("direction") != "in":
        out_data, in_data = second, first
    if out_data.get("direction") != "out" or in_data.get("direction") != "in":
        return
    state.add_graph_link(
        str(out_data.get("node")),
        str(out_data.get("pin")),
        str(in_data.get("node")),
        str(in_data.get("pin")),
    )
    refresh_code(_ACTIVE_TAGS, state)
    refresh_canvas(None, state, force=True)


def _on_delink(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """``delink_callback``: разрывает связь и пересобирает проект.

    Args:
        sender (int | str): Тег node editor.
        app_data (Any): Тег связи.
        user_data (Any): Не используется.
    """
    state = _ACTIVE_STATE
    if state is None:
        return
    link_id = dpg.get_item_user_data(app_data)
    if link_id is None:
        return
    state.delete_graph_link(str(link_id))
    refresh_code(_ACTIVE_TAGS, state)
    refresh_canvas(None, state, force=True)


def _on_delete_key(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """Удаляет выбранные ноды/связи по клавише Delete.

    Args:
        sender (int | str): Тег обработчика.
        app_data (Any): Данные клавиши.
        user_data (Any): Не используется.
    """
    state = _ACTIVE_STATE
    if state is not None:
        delete_selected(state)


def delete_selected(state: StudioState | None = None) -> int:
    """Удаляет выбранные на холсте узлы и связи.

    Args:
        state (StudioState | None): Состояние редактора.

    Returns:
        int: Количество удалённых объектов.
    """
    state = state or _ACTIVE_STATE
    editor = _ACTIVE_TAGS.get("node_editor") or NODE_EDITOR_TAG
    if state is None or not dpg.does_item_exist(editor):
        return 0
    removed = 0
    try:
        selected_nodes = list(dpg.get_selected_nodes(editor) or [])
    except Exception:  # noqa: BLE001 - API может отсутствовать
        selected_nodes = []
    for tag in selected_nodes:
        node_id = _TAG_TO_NODE.get(tag)
        if node_id and state.delete_graph_node(node_id):
            removed += 1
    if hasattr(dpg, "get_selected_links"):
        try:
            selected_links = list(dpg.get_selected_links(editor) or [])
        except Exception:  # noqa: BLE001
            selected_links = []
        for tag in selected_links:
            link_id = dpg.get_item_user_data(tag)
            if link_id and state.delete_graph_link(str(link_id)):
                removed += 1
    if removed:
        refresh_code(_ACTIVE_TAGS, state)
        refresh_canvas(None, state, force=True)
    return removed


def get_node_tag(node_id: str) -> int | None:
    """Возвращает DPG-тег узла холста.

    Args:
        node_id (str): ID узла графа.

    Returns:
        int | None: Тег или ``None``.
    """
    return _NODE_TAGS.get(str(node_id))


def get_pin_tag(node_id: str, pin: str) -> int | None:
    """Возвращает DPG-тег пина.

    Args:
        node_id (str): ID узла.
        pin (str): Имя пина.

    Returns:
        int | None: Тег или ``None``.
    """
    return _PIN_TAGS.get((str(node_id), str(pin)))


def get_link_tag(link_id: str) -> int | None:
    """Возвращает DPG-тег связи.

    Args:
        link_id (str): ID связи.

    Returns:
        int | None: Тег или ``None``.
    """
    return _LINK_TAGS.get(str(link_id))


# ---------------------------------------------------------------------------
# Палитра, вкладки, код
# ---------------------------------------------------------------------------


def refresh_node_choices(state: StudioState | None = None) -> None:
    """Актуализирует списки выбора ресурсов внутри узлов.

    Args:
        state (StudioState | None): Состояние редактора.
    """
    state = state or _ACTIVE_STATE
    if state is None:
        return
    for tag, (node_id, _field, kind) in list(_CHOICE_TAGS.items()):
        if not dpg.does_item_exist(tag):
            _CHOICE_TAGS.pop(tag, None)
            continue
        choices = _choices_for(state, kind)
        node = None
        for item in state.quest_graph().get("nodes", []):
            if item.get("id") == node_id:
                node = item
                break
        current = ""
        if node is not None:
            current = str((node.get("data") or {}).get(_field) or "")
        if current and current not in choices:
            choices = [current, *choices]
        try:
            dpg.configure_item(tag, items=choices)
        except Exception:  # noqa: BLE001 - combo уже удалён
            pass


def _on_tab_selected(
    sender: int | str, app_data: Any, state: StudioState
) -> None:
    """Обновляет холст при переключении на вкладку «Холст графа».

    Args:
        sender (int | str): Тег tab bar.
        app_data (Any): Тег выбранной вкладки.
        state (StudioState): Состояние редактора.
    """
    try:
        label = dpg.get_item_label(app_data)
    except Exception:  # noqa: BLE001 - вкладка пересоздана
        return
    if label == "Холст графа":
        refresh_canvas(None, state, force=True)
        refresh_node_choices(state)


def _copy_code(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """Копирует актуальный Python-код в буфер обмена.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Не используется.
    """
    state = _ACTIVE_STATE
    if state is None:
        return
    try:
        dpg.set_clipboard_text(state.live_python_code)
    except Exception:  # noqa: BLE001 - буфер может быть недоступен в тестах
        pass


def refresh_code(tags: dict[str, int], state: StudioState) -> None:
    """Обновляет текст вкладки «Код (.py)».

    Args:
        tags (dict[str, int]): Теги, возвращённые :func:`build`.
        state (StudioState): Состояние редактора.
    """
    tag = tags.get("code_input") or CODE_INPUT_TAG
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
            label=(
                f"{quest_id} — "
                f"{quest.title_ru or quest.title_en or 'без названия'}"
            ),
            parent=container,
        ):
            dpg.add_text(f"Этапов: {len(quest.stages)}")
            for stage_id, stage in quest.stages.items():
                dpg.add_text(
                    f"  {stage_id}. {stage.title_ru or stage.title_en or '—'}"
                )
