"""Центральная зона: визуальный редактор графа, карта сюжета и код.

Публичный API:
    build(parent, state) -> dict[str, int]
    refresh_canvas(tags=None, state=None, force=False, sync=True) -> None
    refresh_node_choices(state) -> None
    refresh_code(tags, state) -> None
    refresh_map(tags, state) -> None
    delete_selected(state) -> None
    reset_view(state) -> None
    auto_layout_active(state) -> None
    focus_node(state, node_id) -> None

Панорамирование и зум полностью отданы ImNodes: собственных обработчиков
колеса/средней кнопки здесь нет.  Сброс вида выполняется пересозданием
editor context, поэтому позиции узлов модели не искажаются.
"""

from __future__ import annotations

import copy
import json
from contextlib import contextmanager
from typing import Any, Iterator

import dearpygui.dearpygui as dpg

from desktop_app.graph_model import (
    ACTION_SPECS,
    CONDITION_SPECS,
    DIALOG_ROLE_BY_LABEL,
    DIALOG_ROLE_LABELS,
    NODE_COND_LIST,
    NODE_DIALOG,
    NODE_FREE_DIALOG,
    NODE_NOTE,
    NODE_NPC_CARD,
    NODE_PHRASE,
    NODE_QUEST_CARD,
    NODE_QUEST_ROOT,
    NODE_SQUAD_CARD,
    NODE_STAGE,
    PIN_IN_PREV,
    PIN_IN_QUEST,
    PIN_IN_USED_BY,
    PIN_OUT_COMMANDER,
    PIN_OUT_DEATH_INFO,
    PIN_OUT_DIALOGS,
    PIN_OUT_NEXT,
    PIN_OUT_RULES,
    PIN_OUT_STAGES,
    PIN_OUT_START,
    SPEAKER_OPTIONS,
    auto_layout_graph,
)
from desktop_app.state import FREE_TAB, REF_TAB, StudioState

#: Фиксированный тег поля «Код (.py)» для внешнего обновления.
CODE_INPUT_TAG = "studio_code_input"

#: Фиксированный тег холста графа.
NODE_EDITOR_TAG = "studio_node_editor"

#: Контейнер, внутри которого пересоздаётся editor context.
CANVAS_HOST_TAG = "studio_canvas_host"

#: Тег кнопки «Скопировать код».
COPY_CODE_BUTTON = "studio_copy_code_button"

#: Кнопки управления видом.
RESET_VIEW_BUTTON = "studio_canvas_reset_view"
AUTO_LAYOUT_BUTTON = "studio_canvas_auto_layout"

#: Контейнеры служебных вкладок центра.
FREE_CONTAINER_TAG = "studio_free_dialogs"
REF_CONTAINER_TAG = "studio_references"
MAP_FILTER_TAG = "studio_map_filter"
QUEST_CARD_PREFIX = "quest_card::"
FREE_CARD_PREFIX = "free_dialog_card::"
REF_CARD_PREFIX = "ref_card::"

#: Полный набор полей карточек справочников D1/D2.
NPC_CARD_FIELDS: tuple[str, ...] = (
    "id", "character_profile", "npc_class", "name_ru", "name_en",
    "template_npc_id", "visual", "icon", "bio", "faction", "spec_rank",
    "parent_section", "terrain_sect", "snd_config", "crouch_type", "rank",
    "reputation", "money_min", "money_max", "money_infinitive", "supplies",
    "story_id", "immortal", "immunities_sect", "spawn_smart",
    "start_dialog", "actor_dialogs",
)
SQUAD_CARD_FIELDS: tuple[str, ...] = (
    "id", "faction", "template_squad_id", "npc", "npc_random",
    "npc_in_squad", "target_smart", "spawn_point", "relationship",
    "idle_time", "story_id", "death_infos",
)

_MAP_FILTER = "Все"

#: Цвета заголовков узлов по ролям.
NODE_COLORS: dict[str, tuple[int, int, int]] = {
    NODE_QUEST_ROOT: (245, 196, 92),
    NODE_STAGE: (176, 132, 245),
    NODE_DIALOG: (104, 168, 255),
    NODE_FREE_DIALOG: (90, 220, 210),
    NODE_COND_LIST: (150, 220, 160),
    NODE_NPC_CARD: (120, 190, 230),
    NODE_SQUAD_CARD: (230, 170, 120),
    NODE_QUEST_CARD: (220, 200, 120),
    NODE_NOTE: (180, 180, 180),
    "actor": (112, 214, 140),
    "npc": (104, 168, 255),
}

_NODE_LABELS: dict[str, str] = {
    NODE_QUEST_ROOT: "Настройки квеста",
    NODE_STAGE: "Этап",
    NODE_DIALOG: "Диалог",
    NODE_FREE_DIALOG: "Свободный диалог",
    NODE_PHRASE: "Реплика",
    NODE_COND_LIST: "Правило",
    NODE_NPC_CARD: "NPC",
    NODE_SQUAD_CARD: "Отряд",
    NODE_QUEST_CARD: "Квест",
    NODE_NOTE: "Заметка",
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

#: Квест, отрисованный на холсте.
_RENDERED_QUEST: str | None = None

#: Пропустить синхронизацию один раз (после программной раскладки).
_SKIP_SYNC_ONCE: bool = False


def _px(value: float) -> int:
    """Масштабирует ширину виджета по DPI.

    Args:
        value (float): Базовая ширина.

    Returns:
        int: Ширина в пикселях.
    """
    try:
        from desktop_app.theme import get_dpi_scale

        return max(80, int(value * get_dpi_scale()))
    except Exception:  # noqa: BLE001 - тема может быть не подключена
        return max(80, int(value))


@contextmanager
def _section(label: str, default_open: bool = False) -> Iterator[None]:
    """Открывает секцию карточки внутри статического атрибута узла.

    Args:
        label (str): Заголовок секции.
        default_open (bool): Раскрыть секцию.

    Yields:
        None: Контекст для виджетов секции.
    """
    with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
        with dpg.collapsing_header(
            label=label, default_open=default_open
        ):
            yield


def build(
    parent: int | str,
    state: StudioState,
) -> dict[str, int]:
    """Строит центральные вкладки редактора.

    Args:
        parent (int | str): Контейнер центральной зоны.
        state (StudioState): Состояние редактора.

    Returns:
        dict[str, int]: Теги ``tab_bar``, ``node_editor``, ``canvas_host``,
        ``code_input``, ``map_container`` и ``copy_code_button``.
    """
    global _ACTIVE_STATE, _ACTIVE_TAGS, _RENDERED_REVISION
    _ACTIVE_STATE = state
    tags: dict[str, Any] = {}
    _ACTIVE_TAGS = tags
    _RENDERED_REVISION = -1
    with dpg.tab_bar(
        parent=parent,
        callback=lambda sender, app_data: _on_tab_selected(
            sender, app_data, state
        ),
    ) as tab_bar:
        tags["tab_bar"] = tab_bar
        with dpg.tab(label="Холст графа"):
            with dpg.group(horizontal=True):
                tags["reset_view_button"] = dpg.add_button(
                    label="Сбросить вид",
                    tag=RESET_VIEW_BUTTON,
                    callback=lambda: reset_view(state),
                )
                tags["auto_layout_button"] = dpg.add_button(
                    label="Авто-раскладка",
                    tag=AUTO_LAYOUT_BUTTON,
                    callback=lambda: auto_layout_active(state),
                )
                dpg.add_text(
                    "СКМ — панорама, колесо — зум ImNodes.",
                    color=(150, 150, 150),
                )
            tags["canvas_host"] = dpg.add_child_window(
                tag=CANVAS_HOST_TAG,
                height=-1,
                width=-1,
            )
            tags["node_editor"] = _create_editor(tags["canvas_host"])
        with dpg.tab(label="Карта всего сюжета"):
            with dpg.group(horizontal=True):
                dpg.add_text("Фильтр:")
                dpg.add_combo(
                    tag=MAP_FILTER_TAG,
                    items=["Все", "Story", "Warfare", "Freeplay"],
                    default_value=_MAP_FILTER,
                    width=_px(160),
                    callback=lambda _s, value: _on_map_filter(
                        value, state
                    ),
                )
            tags["map_container"] = dpg.add_child_window(
                height=-1, width=-1
            )
            refresh_map(tags, state)
        with dpg.tab(label=FREE_TAB):
            with dpg.group(horizontal=True):
                dpg.add_button(
                    label="+ Свободный диалог",
                    callback=lambda: _add_free_dialog(state),
                )
                dpg.add_text(
                    "Свободные диалоги не входят в Quest.dialog_ids.",
                    color=(150, 150, 150),
                )
            tags["free_container"] = dpg.add_child_window(
                tag=FREE_CONTAINER_TAG, height=-1, width=-1
            )
            refresh_free_dialogs(tags, state)
        with dpg.tab(label=REF_TAB):
            tags["ref_container"] = dpg.add_child_window(
                tag=REF_CONTAINER_TAG, height=-1, width=-1
            )
            refresh_references(tags, state)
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
    refresh_canvas(tags, state, force=True, sync=False)
    return tags


# ---------------------------------------------------------------------------
# Editor context и навигация
# ---------------------------------------------------------------------------


def _clear_registries() -> None:
    """Очищает реестры тегов холста."""
    _NODE_TAGS.clear()
    _PIN_TAGS.clear()
    _LINK_TAGS.clear()
    _TAG_TO_NODE.clear()
    _CHOICE_TAGS.clear()


def _create_editor(parent: int | str) -> int:
    """Создаёт новый node editor внутри контейнера холста.

    Args:
        parent (int | str): Тег контейнера.

    Returns:
        int: Тег созданного node editor.
    """
    if dpg.does_item_exist(NODE_EDITOR_TAG):
        try:
            dpg.delete_item(NODE_EDITOR_TAG)
        except Exception:  # noqa: BLE001 - элементы уже удалены
            pass
    _clear_registries()
    with dpg.node_editor(
        tag=NODE_EDITOR_TAG,
        parent=parent,
        width=-1,
        height=-1,
        minimap=True,
        minimap_location=dpg.mvNodeMiniMap_Location_BottomRight,
        callback=_on_link,
        delink_callback=_on_delink,
    ) as editor:
        return editor


def _recreate_editor(state: StudioState | None = None) -> bool:
    """Пересоздаёт editor context, если DPG позволяет удалить старый.

    Args:
        state (StudioState | None): Состояние редактора для отложенного
            повтора.

    Returns:
        bool: ``True``, если editor создан сразу.
    """
    host = _ACTIVE_TAGS.get("canvas_host") or CANVAS_HOST_TAG
    if not dpg.does_item_exist(host):
        return False
    try:
        editor = _create_editor(host)
    except Exception:  # noqa: BLE001 - alias ещё занят до конца кадра
        try:
            dpg.set_frame_callback(
                int(dpg.get_frame_count()) + 1,
                _deferred_recreate,
                user_data=state,
            )
        except Exception:  # noqa: BLE001 - контекст ещё не готов
            pass
        return False
    _ACTIVE_TAGS["node_editor"] = editor
    _ACTIVE_TAGS["canvas_host"] = host
    return True


def _deferred_recreate(
    sender: int | str, app_data: Any, user_data: Any = None
) -> None:
    """Повторяет пересоздание editor context на следующем кадре.

    Args:
        sender (int | str): Тег источника.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): Состояние редактора.
    """
    state = user_data if isinstance(user_data, StudioState) else _ACTIVE_STATE
    if _recreate_editor(state) and state is not None:
        refresh_canvas(None, state, force=True, sync=False)


def _sync_positions(state: StudioState) -> None:
    """Переносит grid-позиции DPG в модель ``node["pos"]``.

    Args:
        state (StudioState): Состояние редактора.
    """
    quest_id = str(state.active_quest or "")
    if not quest_id:
        return
    for node_id, tag in list(_NODE_TAGS.items()):
        if not dpg.does_item_exist(tag):
            continue
        try:
            position = dpg.get_item_pos(tag)
        except Exception:  # noqa: BLE001 - узел ещё не отрисован
            continue
        if isinstance(position, (list, tuple)) and len(position) >= 2:
            state.set_graph_node_position(
                node_id, float(position[0]), float(position[1]), quest_id
            )
            state.set_node_position(
                f"graph_base:{quest_id}:{node_id}",
                float(position[0]),
                float(position[1]),
            )


def reset_view(state: StudioState | None = None) -> None:
    """Сбрасывает вид: сохраняет позиции, раскладывает и пересоздаёт editor.

    Args:
        state (StudioState | None): Состояние редактора.
    """
    global _SKIP_SYNC_ONCE
    state = state or _ACTIVE_STATE
    if state is None:
        return
    if state.graph_revision == _RENDERED_REVISION:
        _sync_positions(state)
    _SKIP_SYNC_ONCE = True
    state.auto_layout_all()
    if _recreate_editor(state):
        refresh_canvas(None, state, force=True, sync=False)


def auto_layout_active(state: StudioState | None = None) -> None:
    """Раскладывает только активный граф, не сбрасывая зум.

    Args:
        state (StudioState | None): Состояние редактора.
    """
    global _SKIP_SYNC_ONCE
    state = state or _ACTIVE_STATE
    if state is None or not state.active_quest:
        return
    try:
        graph = state.quest_graph()
    except ValueError:
        return
    auto_layout_graph(graph)
    state.graph_revision += 1
    state.apply_graph_change()
    _SKIP_SYNC_ONCE = True
    refresh_canvas(None, state, force=True, sync=False)


def focus_node(state: StudioState | None, node_id: str) -> None:
    """Помечает узел выбранным; view API DPG недоступен, поэтому без сдвига.

    Args:
        state (StudioState | None): Состояние редактора.
        node_id (str): ID узла графа.
    """
    state = state or _ACTIVE_STATE
    if state is None:
        return
    state.focus_node(str(node_id))
    try:
        if dpg.does_item_exist(NODE_EDITOR_TAG):
            dpg.focus_item(NODE_EDITOR_TAG)
    except Exception:  # noqa: BLE001 - контекст может быть не готов
        pass


# ---------------------------------------------------------------------------
# Отрисовка холста
# ---------------------------------------------------------------------------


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
    global _RENDERED_REVISION, _RENDERED_QUEST, _SKIP_SYNC_ONCE
    state = state or _ACTIVE_STATE
    tags = tags or _ACTIVE_TAGS or {}
    editor = tags.get("node_editor") or NODE_EDITOR_TAG
    if state is None or not dpg.does_item_exist(editor):
        return
    if not force and state.graph_revision == _RENDERED_REVISION:
        refresh_node_choices(state)
        return
    quest_id = state.active_quest
    if (
        sync
        and not _SKIP_SYNC_ONCE
        and state.graph_revision == _RENDERED_REVISION
        and quest_id == _RENDERED_QUEST
    ):
        _sync_positions(state)
    _SKIP_SYNC_ONCE = False
    dpg.delete_item(editor, children_only=True)
    _clear_registries()
    if not quest_id or quest_id not in state.project.quests:
        _RENDERED_REVISION = state.graph_revision
        _RENDERED_QUEST = quest_id
        return
    graph = state.quest_graph(quest_id)
    for node in list(graph.get("nodes") or []):
        _build_node(state, quest_id, node)
    for link in list(graph.get("links") or []):
        _build_link(editor, link)
    _RENDERED_REVISION = state.graph_revision
    _RENDERED_QUEST = quest_id
    refresh_node_choices(state)


def _node_title(node: dict[str, Any], stage_index: int = 0) -> str:
    """Возвращает человекочитаемый заголовок узла.

    Args:
        node (dict[str, Any]): Узел графа.
        stage_index (int): Номер этапа.

    Returns:
        str: Заголовок.
    """
    node_type = str(node.get("type") or "")
    data = node.get("data") or {}
    if node_type == NODE_QUEST_ROOT:
        return (
            f"{_NODE_LABELS[NODE_QUEST_ROOT]} "
            f"{data.get('id') or node.get('id')}"
        )
    if node_type == NODE_STAGE:
        name = str(data.get("title_ru") or "без названия")
        return f"Этап {stage_index + 1}: {name}"
    if node_type == NODE_DIALOG:
        return f"Диалог {data.get('id') or node.get('id')}"
    if node_type == NODE_FREE_DIALOG:
        return f"Свободный диалог {data.get('id') or node.get('id')}"
    if node_type == NODE_PHRASE:
        speaker = str(data.get("speaker") or "npc")
        text = str(data.get("text_ru") or "").strip().replace("\n", " ")
        short = text[:26] + ("…" if len(text) > 26 else "")
        return f"{SPEAKER_OPTIONS.get(speaker, 'Реплика')}: {short}".rstrip()
    if node_type == NODE_COND_LIST:
        return f"Правило {node.get('id')}"
    if node_type == NODE_NPC_CARD:
        return f"NPC {data.get('id') or node.get('id')}"
    if node_type == NODE_SQUAD_CARD:
        return f"Отряд {data.get('id') or node.get('id')}"
    if node_type == NODE_QUEST_CARD:
        return f"Квест {data.get('id') or node.get('id')}"
    return _NODE_LABELS.get(node_type, node_type or "Узел")


def _node_color(node: dict[str, Any]) -> tuple[int, int, int]:
    """Возвращает цвет заголовка узла.

    Args:
        node (dict[str, Any]): Узел графа.

    Returns:
        tuple[int, int, int]: RGB-цвет.
    """
    node_type = str(node.get("type") or "")
    if node_type == NODE_PHRASE:
        speaker = str((node.get("data") or {}).get("speaker") or "npc")
        return NODE_COLORS.get(speaker, NODE_COLORS["npc"])
    return NODE_COLORS.get(node_type, (220, 220, 220))


def _node_badges(
    state: StudioState, node_id: str, node: dict[str, Any]
) -> list[tuple[str, tuple[int, int, int]]]:
    """Собирает бейджи режима/авто/ошибки для заголовка карточки.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        node (dict[str, Any]): Узел графа.

    Returns:
        list[tuple[str, tuple[int, int, int]]]: Текст и цвет бейджа.
    """
    data = node.get("data") or {}
    badges: list[tuple[str, tuple[int, int, int]]] = []
    has_warfare = bool(data.get("requires_warfare")) or bool(
        data.get("warfare_capture")
    )
    has_story = False
    for row in _all_actions(data):
        if row.get("type") == "spawn_squad" and row.get("mode") == "story":
            has_story = True
    if has_warfare and has_story:
        badges.append(("combined", (230, 180, 120)))
    elif has_warfare:
        badges.append(("Warfare", (235, 130, 130)))
    elif has_story:
        badges.append(("Story", (120, 210, 130)))
    if state.auto_en:
        badges.append(("авто", (150, 160, 180)))
    for issue in _node_issues(state, node_id):
        severity = str(getattr(issue, "severity", "error"))
        if severity == "error":
            badges.append(("!", (240, 90, 90)))
            break
    return badges


def _node_issues(state: StudioState, node_id: str) -> list[Any]:
    """Возвращает замечания графа, относящиеся к узлу.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.

    Returns:
        list[Any]: Список ``GraphIssue``/словарей.
    """
    try:
        graph = state.quest_graph()
    except ValueError:
        return []
    result = []
    for issue in graph.get("issues") or []:
        target = str(
            issue.get("node_id")
            if isinstance(issue, dict)
            else getattr(issue, "node_id", "")
        )
        if target == str(node_id):
            result.append(issue)
    return result


def _all_actions(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Собирает все строки действий узла.

    Args:
        data (dict[str, Any]): Данные узла.

    Returns:
        list[dict[str, Any]]: Строки действий.
    """
    rows: list[dict[str, Any]] = []
    for key in ("on_init_actions", "on_complete_actions", "on_fail_actions",
                "on_start_actions", "actions"):
        for row in data.get(key) or []:
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _used_by_text(
    state: StudioState, node_type: str, item_id: str
) -> str:
    """Ищет квесты/диалоги, использующие NPC или отряд.

    Args:
        state (StudioState): Состояние редактора.
        node_type (str): ``npc_card`` или ``squad_card``.
        item_id (str): ID объекта.

    Returns:
        str: Список использований через запятую.
    """
    if not item_id:
        return "—"
    used: list[str] = []
    if node_type == NODE_NPC_CARD:
        for dialog in state.project.dialogs.values():
            if item_id in {
                str(dialog.npc_id or ""),
                str(dialog.npc_alias or ""),
            }:
                used.append(f"dialog:{dialog.id}")
        for quest in state.project.quests.values():
            if item_id in {
                str(quest.giver_npc_id or ""),
                str(quest.npc_id or ""),
            }:
                used.append(f"quest:{quest.id}")
    else:
        for quest in state.project.quests.values():
            if str(quest.dialog_id or "") and item_id in {
                str(getattr(quest, "target_squad_id", "") or "")
            }:
                used.append(f"quest:{quest.id}")
            for stage in quest.stages.values():
                if item_id == str(stage.target_squad_id or ""):
                    used.append(f"quest:{quest.id}")
    return ", ".join(dict.fromkeys(used)) or "—"


def _summary(state: StudioState, node: dict[str, Any]) -> str:
    """Возвращает строку сводки карточки.

    Args:
        state (StudioState): Состояние редактора.
        node (dict[str, Any]): Узел графа.

    Returns:
        str: Короткая сводка.
    """
    data = node.get("data") or {}
    conditions = 0
    actions = 0
    for key in ("complete", "fail", "preconditions", "when"):
        conditions += len(data.get(key) or [])
    for key in ("on_init_actions", "on_complete_actions", "on_fail_actions",
                "on_start_actions", "actions"):
        actions += len(data.get(key) or [])
    goal = (
        data.get("target_alias")
        or data.get("target_squad_id")
        or data.get("npc_alias")
        or data.get("result")
        or ""
    )
    mode = "Warfare" if data.get("requires_warfare") else "Story"
    parts = [f"Условия ({conditions})", f"Действия ({actions})"]
    if goal:
        parts.append(str(goal))
    parts.append(mode)
    return " • ".join(parts)


def _build_node(
    state: StudioState,
    quest_id: str,
    node: dict[str, Any],
) -> None:
    """Строит один узел-карточку со всеми полями и пинами.

    Args:
        state (StudioState): Состояние редактора.
        quest_id (str): ID квеста.
        node (dict[str, Any]): Узел графа.
    """
    node_id = str(node.get("id"))
    node_type = str(node.get("type") or "")
    data = node.get("data") or {}
    stage_index = 0
    if node_type == NODE_STAGE:
        for item in state.quest_graph(quest_id).get("nodes") or []:
            if item.get("id") == node_id:
                break
            if item.get("type") == NODE_STAGE:
                stage_index += 1
    title = _node_title(node, stage_index)
    tag = f"graph_node::{quest_id}::{node_id}"
    position = node.get("pos") or [40.0, 40.0]
    with dpg.node(
        label=title,
        parent=NODE_EDITOR_TAG,
        pos=[float(position[0]), float(position[1])],
        tag=tag,
    ) as node_tag:
        _NODE_TAGS[node_id] = node_tag
        _TAG_TO_NODE[node_tag] = node_id
        with dpg.node_attribute(attribute_type=dpg.mvNode_Attr_Static):
            with dpg.group(horizontal=True):
                dpg.add_text(title, color=_node_color(node), wrap=_px(260))
                for label, color in _node_badges(state, node_id, node):
                    dpg.add_text(f"[{label}]", color=color)
            dpg.add_text(
                _summary(state, node), color=(150, 150, 150), wrap=_px(330)
            )
        if node_type == NODE_QUEST_ROOT:
            _build_root_fields(state, node_id, data)
        elif node_type == NODE_STAGE:
            _build_stage_fields(state, node_id, data)
        elif node_type in (NODE_DIALOG, NODE_FREE_DIALOG):
            _build_dialog_fields(state, node_id, data)
        elif node_type == NODE_PHRASE:
            _build_phrase_fields(state, node_id, data)
        elif node_type == NODE_COND_LIST:
            _build_condlist_fields(state, node_id, data)
        else:
            _build_card_fields(state, node_id, data)
        _build_node_pins(state, node_id, node_type)
    if str(state.focus_node_id or "") == node_id:
        try:
            dpg.configure_item(node_tag, color=_node_color(node))
        except Exception:  # noqa: BLE001
            pass


def _build_node_pins(
    state: StudioState, node_id: str, node_type: str
) -> None:
    """Создаёт пины по типу узла.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        node_type (str): Тип узла.
    """
    if node_type == NODE_QUEST_ROOT:
        for pin, label in (
            (PIN_OUT_STAGES, "Этапы"),
            (PIN_OUT_DIALOGS, "Диалоги"),
            (PIN_OUT_RULES, "Правила"),
        ):
            with dpg.node_attribute(
                attribute_type=dpg.mvNode_Attr_Output,
                shape=dpg.mvNode_PinShape_Circle,
            ) as tag:
                dpg.add_text(label)
            _register_pin(node_id, pin, tag, "out")
        return
    if node_type in (NODE_DIALOG, NODE_FREE_DIALOG, NODE_COND_LIST):
        if node_type != NODE_FREE_DIALOG:
            with dpg.node_attribute(
                attribute_type=dpg.mvNode_Attr_Input,
                shape=dpg.mvNode_PinShape_Circle,
            ) as tag:
                dpg.add_text("Квест")
            _register_pin(node_id, PIN_IN_QUEST, tag, "in")
        if node_type != NODE_COND_LIST:
            with dpg.node_attribute(
                attribute_type=dpg.mvNode_Attr_Output,
                shape=dpg.mvNode_PinShape_Circle,
            ) as tag:
                dpg.add_text("Реплики")
            _register_pin(node_id, PIN_OUT_START, tag, "out")
        return
    if node_type in (NODE_NPC_CARD, NODE_SQUAD_CARD):
        with dpg.node_attribute(
            attribute_type=dpg.mvNode_Attr_Input,
            shape=dpg.mvNode_PinShape_Circle,
        ) as tag:
            dpg.add_text("Используется")
        _register_pin(node_id, PIN_IN_USED_BY, tag, "in")
        if node_type == NODE_SQUAD_CARD:
            for pin, label in (
                (PIN_OUT_COMMANDER, "Командир"),
                (PIN_OUT_DEATH_INFO, "Смерть"),
            ):
                with dpg.node_attribute(
                    attribute_type=dpg.mvNode_Attr_Output,
                    shape=dpg.mvNode_PinShape_Circle,
                ) as tag:
                    dpg.add_text(label)
                _register_pin(node_id, pin, tag, "out")
        return
    if node_type == NODE_QUEST_CARD:
        return
    with dpg.node_attribute(
        attribute_type=dpg.mvNode_Attr_Input,
        shape=dpg.mvNode_PinShape_Circle,
    ) as tag:
        dpg.add_text("Вход")
    _register_pin(node_id, PIN_IN_PREV, tag, "in")
    with dpg.node_attribute(
        attribute_type=dpg.mvNode_Attr_Output,
        shape=dpg.mvNode_PinShape_Circle,
    ) as tag:
        dpg.add_text("Далее")
    _register_pin(node_id, PIN_OUT_NEXT, tag, "out")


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


# ---------------------------------------------------------------------------
# Поля карточек
# ---------------------------------------------------------------------------


def _label(text: str) -> None:
    """Добавляет подпись поля.

    Args:
        text (str): Текст подписи.
    """
    dpg.add_text(text, color=(170, 176, 186))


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
    _label(label)
    kwargs: dict[str, Any] = {}
    if multiline:
        kwargs["height"] = _px(54)
    return dpg.add_input_text(
        default_value=str(value or ""),
        width=_px(320),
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
    _label(label)
    return dpg.add_input_int(
        default_value=int(value or 0),
        width=_px(220),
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
    _label(label)
    return dpg.add_combo(
        items=labels,
        default_value=current,
        width=_px(320),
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
        kind (str): ``npcs``, ``items``, ``infos``, ``target``, ``resources``.

    Returns:
        list[str]: Список ID.
    """
    if kind == "npcs":
        return _category_choices(state, "npcs")
    if kind == "items":
        return _category_choices(state, "items")
    if kind == "smarts":
        return _category_choices(state, "smarts")
    if kind == "squads":
        return _category_choices(state, "squads")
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
    _label(label)
    input_tag = dpg.add_input_text(
        default_value=current,
        width=_px(320),
        callback=_on_text_change,
        user_data=(node_id, field),
    )
    combo_tag = dpg.add_combo(
        items=choices,
        width=_px(320),
        callback=_on_choice_to_input,
        user_data=(input_tag, node_id, field),
    )
    _CHOICE_TAGS[combo_tag] = (node_id, field, kind)
    return input_tag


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
    _label(label)
    input_tag = dpg.add_input_text(
        default_value=current,
        width=_px(320),
        on_enter=True,
        callback=_on_info_enter,
        user_data=(node_id, field),
    )
    tag = dpg.add_combo(
        items=choices,
        width=_px(320),
        callback=_on_choice_to_input,
        user_data=(input_tag, node_id, field),
    )
    _CHOICE_TAGS[tag] = (node_id, field, "infos")
    return input_tag


def _csv_field(
    state: StudioState,
    node_id: str,
    field: str,
    value: Any,
    label: str,
) -> int:
    """Строит поле списка строк через запятую.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        field (str): Поле ``data``.
        value (Any): Текущий список.
        label (str): Подпись.

    Returns:
        int: Тег поля.
    """
    _label(label)
    text = ", ".join(str(item) for item in value or [])
    return dpg.add_input_text(
        default_value=text,
        width=_px(320),
        callback=_on_csv_change,
        user_data=(node_id, field),
    )


def _readonly(label: str, value: Any) -> None:
    """Добавляет read-only строку карточки.

    Args:
        label (str): Подпись.
        value (Any): Значение.
    """
    dpg.add_text(f"{label}: {value}", wrap=_px(330),
                 color=(185, 190, 200))


def _build_root_fields(
    state: StudioState, node_id: str, data: dict[str, Any]
) -> None:
    """Строит поля карточки «Настройки квеста».

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        data (dict[str, Any]): Данные узла.
    """
    with _section("Квест", True):
        _readonly("ID", node_id)
        _text_field(state, node_id, "title_ru",
                    str(data.get("title_ru") or ""), "Название RU")
        _text_field(state, node_id, "title_en",
                    str(data.get("title_en") or ""), "Название EN")
        _text_field(state, node_id, "descr_ru",
                    str(data.get("descr_ru") or ""), "Описание RU",
                    multiline=True)
        _text_field(state, node_id, "descr_en",
                    str(data.get("descr_en") or ""), "Описание EN",
                    multiline=True)
    with _section("Квестодатель и режим"):
        _resource_row(
            state, node_id, "giver_npc_id",
            str(data.get("giver_npc_id") or data.get("giver_npc") or ""),
            "Квестодатель", "npcs",
        )
        _bool_field(
            node_id, "requires_warfare",
            bool(data.get("requires_warfare")),
            "Warfare (захват смарта)",
        )
        _bool_field(
            node_id, "fail_on_giver_death",
            bool(data.get("fail_on_giver_death", True)),
            "Провал при смерти квестодателя",
        )
    with _section("Диалоги и сообщения"):
        _csv_field(state, node_id, "dialog_ids",
                   data.get("dialog_ids"), "ID диалогов")
        _text_field(state, node_id, "msg_reward_ru",
                    str(data.get("msg_reward_ru") or ""), "Сообщение награды")
        _text_field(state, node_id, "msg_fail_ru",
                    str(data.get("msg_fail_ru") or ""), "Сообщение провала")
    with _section("Награда"):
        _int_field(state, node_id, "reward_money",
                   int(data.get("reward_money") or 0), "Деньги")
        _resource_row(
            state, node_id, "reward_item_alias",
            str(data.get("reward_item_alias")
                or data.get("reward_item") or ""),
            "Предмет", "items",
        )
        _int_field(state, node_id, "reward_item_count",
                   int(data.get("reward_item_count") or 1),
                   "Количество предметов")
    with _section("Инфопоршни"):
        for field, caption in (
            ("available_info", "Доступен"),
            ("taken_info", "Взят"),
            ("complete_info", "Завершён"),
            ("done_info", "Выполнен"),
        ):
            _info_row(state, node_id, field,
                      str(data.get(field) or ""), caption)
        _csv_field(state, node_id, "cleanup_infos",
                   data.get("cleanup_infos"), "Очистка (список)")
    with _section("Доступ, возврат, провал"):
        _text_field(state, node_id, "requires_faction",
                    str(data.get("requires_faction") or ""), "Фракция")
        _text_field(state, node_id, "return_to_giver_stage",
                    str(data.get("return_to_giver_stage") or ""),
                    "Возврат к этапу")
        _int_field(state, node_id, "return_distance",
                   int(data.get("return_distance") or 0), "Дистанция")
    with _section("Действия инициализации"):
        _build_action_list(
            state, node_id, "on_init_actions",
            list(data.get("on_init_actions") or []), "on_init",
        )
    with _section("Действия завершения"):
        _build_action_list(
            state, node_id, "on_complete_actions",
            list(data.get("on_complete_actions") or []), "on_complete",
        )
    with _section("Действия провала"):
        _build_action_list(
            state, node_id, "on_fail_actions",
            list(data.get("on_fail_actions") or []), "on_fail",
        )
    with _section("JSON"):
        dpg.add_input_text(
            default_value=json.dumps(data, ensure_ascii=False, indent=1),
            multiline=True,
            readonly=True,
            width=_px(330),
            height=_px(110),
        )


def _build_stage_fields(
    state: StudioState, node_id: str, data: dict[str, Any]
) -> None:
    """Строит поля карточки этапа.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        data (dict[str, Any]): Данные узла.
    """
    with _section("Этап", True):
        _readonly("Номер", data.get("id"))
        _text_field(state, node_id, "title_ru",
                    str(data.get("title_ru") or ""), "Название RU")
        _text_field(state, node_id, "title_en",
                    str(data.get("title_en") or ""), "Название EN")
        _text_field(state, node_id, "descr_ru",
                    str(data.get("descr_ru") or ""), "Задача в КПК",
                    multiline=True)
        _text_field(state, node_id, "descr_en",
                    str(data.get("descr_en") or ""), "Задача EN",
                    multiline=True)
        _text_field(state, node_id, "msg_complete_ru",
                    str(data.get("msg_complete_ru") or ""),
                    "Уведомление КПК")
    with _section("Цель"):
        _resource_row(
            state, node_id, "target_alias",
            str(data.get("target_alias") or data.get("target") or ""),
            "Маркер цели", "target",
        )
        _resource_row(
            state, node_id, "target_squad_id",
            str(data.get("target_squad_id") or ""), "Целевой отряд",
            "squads",
        )
        _variant_list(state, node_id, "descr_variants",
                      list(data.get("descr_variants") or []), "descr")
        _variant_list(state, node_id, "target_variants",
                      list(data.get("target_variants") or []), "target")
    with _section("Условия завершения"):
        _build_condition_list(
            state, node_id, "complete",
            list(data.get("complete") or []), "Завершение",
        )
    with _section("Условия провала"):
        _build_condition_list(
            state, node_id, "fail",
            list(data.get("fail") or []), "Провал",
        )
    with _section("Действия старта"):
        _build_action_list(
            state, node_id, "on_start_actions",
            list(data.get("on_start_actions") or []), "on_start",
        )
    with _section("Warfare: захват"):
        capture = data.get("warfare_capture")
        raw = capture if isinstance(capture, dict) else {}
        dpg.add_checkbox(
            label="Включить warfare_capture",
            default_value=isinstance(capture, dict) and bool(capture),
            callback=_on_capture_toggle,
            user_data=node_id,
        )
        if isinstance(capture, dict):
            for field in ("smart_alias", "enemy_squad_alias",
                          "ally_squad_alias"):
                _resource_row(
                    state, node_id, f"warfare_capture.{field}",
                    str(raw.get(field) or ""), field.replace("_", " "),
                    "smarts" if field == "smart_alias" else "squads",
                )
            _int_field(state, node_id, "warfare_capture.ally_count",
                       int(raw.get("ally_count") or 0), "Союзников")
    with _section("JSON"):
        dpg.add_input_text(
            default_value=json.dumps(data, ensure_ascii=False, indent=1),
            multiline=True,
            readonly=True,
            width=_px(330),
            height=_px(110),
        )


def _build_dialog_fields(
    state: StudioState, node_id: str, data: dict[str, Any]
) -> None:
    """Строит поля карточки диалога.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        data (dict[str, Any]): Данные узла.
    """
    with _section("Диалог", True):
        _text_field(state, node_id, "id",
                    str(data.get("id") or ""), "ID диалога")
        _resource_row(
            state, node_id, "npc_alias",
            str(data.get("npc_alias") or ""), "NPC", "npcs",
        )
        _text_field(state, node_id, "task_id",
                    str(data.get("task_id") or ""), "task_id")
        role = str(data.get("role") or "")
        _choice_combo(
            node_id, "role", DIALOG_ROLE_LABELS, role, "Роль", rebuild=True
        )
    with _section("Условия показа"):
        _build_condition_list(
            state, node_id, "preconditions",
            list(data.get("preconditions") or []), "Условия",
        )
    with _section("JSON"):
        dpg.add_input_text(
            default_value=json.dumps(data, ensure_ascii=False, indent=1),
            multiline=True,
            readonly=True,
            width=_px(330),
            height=_px(100),
        )


def _build_phrase_fields(
    state: StudioState, node_id: str, data: dict[str, Any]
) -> None:
    """Строит поля карточки реплики.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        data (dict[str, Any]): Данные узла.
    """
    speaker = str(data.get("speaker") or "npc")
    with _section(SPEAKER_OPTIONS.get(speaker, "Реплика"), True):
        if speaker == "npc":
            _resource_row(
                state, node_id, "npc",
                str(data.get("npc") or ""), "NPC", "npcs",
            )
        _text_field(state, node_id, "text_ru",
                    str(data.get("text_ru") or ""), "Текст RU",
                    multiline=True)
        _text_field(state, node_id, "text_en",
                    str(data.get("text_en") or ""), "Текст EN",
                    multiline=True)
        next_phrases = data.get("next_phrases") or []
        _readonly("Далее", next_phrases or "—")
    with _section("Условия"):
        _build_condition_list(
            state, node_id, "preconditions",
            list(data.get("preconditions") or []), "Условия",
        )
    with _section("Действия"):
        _build_action_list(
            state, node_id, "actions",
            list(data.get("actions") or []), "Действия",
        )
    with _section("JSON"):
        dpg.add_input_text(
            default_value=json.dumps(data, ensure_ascii=False, indent=1),
            multiline=True,
            readonly=True,
            width=_px(330),
            height=_px(100),
        )


def _build_condlist_fields(
    state: StudioState, node_id: str, data: dict[str, Any]
) -> None:
    """Строит поля карточки правила condlist.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        data (dict[str, Any]): Данные узла.
    """
    with _section("Правило", True):
        _choice_combo(
            node_id, "result",
            {"complete": "Завершение", "fail": "Провал"},
            str(data.get("result") or "complete"), "Результат",
            rebuild=True,
        )
        _readonly("preview", node_id)
    with _section("Условия (info/item)"):
        _build_condition_list(
            state, node_id, "when",
            list(data.get("when") or []), "Условия",
            allowed=("has_info", "dont_has_info", "has_item"),
        )


def _build_card_fields(
    state: StudioState, node_id: str, data: dict[str, Any]
) -> None:
    """Строит read-only карточку справочника/заметки.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        data (dict[str, Any]): Данные узла.
    """
    node = _active_node(state, node_id) or {}
    node_type = str(node.get("type") or "")
    with _section("Данные", True):
        if not data:
            dpg.add_text("Нет данных", color=(150, 150, 150))
        fields = None
        if node_type == NODE_NPC_CARD:
            fields = NPC_CARD_FIELDS
        elif node_type == NODE_SQUAD_CARD:
            fields = SQUAD_CARD_FIELDS
        for key, value in data.items():
            if key == "model_extra":
                continue
            if fields is not None and key not in fields:
                continue
            _readonly(str(key), value)
    if node_type in (NODE_NPC_CARD, NODE_SQUAD_CARD):
        with _section("Связи", True):
            _readonly(
                "Используется в (in_used_by)",
                _used_by_text(state, node_type, str(data.get("id") or "")),
            )
            if node_type == NODE_NPC_CARD:
                _readonly("out_dialogs", data.get("actor_dialogs") or [])
            else:
                _readonly(
                    "out_commander",
                    (data.get("npc") or ["—"])[0]
                    if data.get("npc")
                    else "—",
                )
                _readonly("out_death_info", data.get("death_infos") or [])


# ---------------------------------------------------------------------------
# Списки условий, действий и вариантов
# ---------------------------------------------------------------------------


def _build_condition_list(
    state: StudioState,
    node_id: str,
    list_name: str,
    rows: list[dict[str, Any]],
    title: str,
    allowed: tuple[str, ...] | None = None,
) -> None:
    """Строит список условий с типом, полями и кнопками строки.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        list_name (str): Поле ``data`` со списком.
        rows (list[dict[str, Any]]): Строки условий.
        title (str): Заголовок списка.
        allowed (tuple[str, ...] | None): Разрешённые типы условий.
    """
    specs = {
        key: value
        for key, value in CONDITION_SPECS.items()
        if allowed is None or key in allowed
    }
    _label(f"{title} ({len(rows)})")
    with dpg.child_window(height=_px(160), width=-1):
        if not rows:
            dpg.add_text("Список пуст.", color=(140, 140, 140))
        for index, row in enumerate(rows):
            _build_row(
                state, node_id, list_name, index, row, specs, "condition"
            )
    dpg.add_button(
        label="+ Добавить условие",
        user_data=(node_id, list_name, "condition", tuple(specs)),
        callback=_on_add_row,
    )


def _build_action_list(
    state: StudioState,
    node_id: str,
    list_name: str,
    rows: list[dict[str, Any]],
    title: str,
) -> None:
    """Строит список действий с типом, полями и кнопками строки.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        list_name (str): Поле ``data`` со списком.
        rows (list[dict[str, Any]]): Строки действий.
        title (str): Заголовок списка.
    """
    _label(f"{title} ({len(rows)})")
    with dpg.child_window(height=_px(160), width=-1):
        if not rows:
            dpg.add_text("Список пуст.", color=(140, 140, 140))
        for index, row in enumerate(rows):
            _build_row(
                state, node_id, list_name, index, row, ACTION_SPECS, "action"
            )
    dpg.add_button(
        label="+ Добавить действие",
        user_data=(node_id, list_name, "action", tuple(ACTION_SPECS)),
        callback=_on_add_row,
    )


def _build_row(
    state: StudioState,
    node_id: str,
    list_name: str,
    index: int,
    row: dict[str, Any],
    specs: dict[str, dict[str, Any]],
    kind: str,
) -> None:
    """Строит одну строку условия или действия.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        list_name (str): Поле ``data`` со списком.
        index (int): Индекс строки.
        row (dict[str, Any]): Данные строки.
        specs (dict[str, dict[str, Any]]): Спецификации типов.
        kind (str): ``condition`` или ``action``.
    """
    row_type = str(row.get("type") or next(iter(specs), ""))
    spec = specs.get(row_type, next(iter(specs.values()), {}))
    labels = [str(item.get("label") or key) for key, item in specs.items()]
    reverse = {
        str(item.get("label") or key): key for key, item in specs.items()
    }
    current = str(spec.get("label") or row_type)
    with dpg.group(horizontal=True):
        dpg.add_text(f"{index + 1}.")
        dpg.add_combo(
            items=labels,
            default_value=current,
            width=_px(210),
            callback=_on_row_type,
            user_data=(node_id, list_name, index, kind, reverse),
        )
        dpg.add_button(
            label="↑", width=_px(28), small=True,
            user_data=(node_id, list_name, index, -1),
            callback=_on_row_move,
        )
        dpg.add_button(
            label="↓", width=_px(28), small=True,
            user_data=(node_id, list_name, index, 1),
            callback=_on_row_move,
        )
        dpg.add_button(
            label="X", width=_px(28), small=True,
            user_data=(node_id, list_name, index),
            callback=_on_row_remove,
        )
    for field, default in (spec.get("fields") or {}).items():
        value = row.get(field, default)
        palette = spec.get("palette")
        if field in ("info", "taken_info", "complete_info",
                     "available_info", "done_info") or (
            isinstance(palette, str) and palette == "infos"
        ):
            _label(field)
            dpg.add_input_text(
                default_value=str(value or ""),
                width=_px(220),
                callback=_on_row_text,
                user_data=(node_id, list_name, index, field),
            )
        elif isinstance(value, bool):
            dpg.add_checkbox(
                label=field,
                default_value=bool(value),
                callback=_on_row_bool,
                user_data=(node_id, list_name, index, field),
            )
        elif isinstance(value, int) and field not in (
            "mode", "task_id", "target_alias",
        ):
            _label(field)
            dpg.add_input_int(
                default_value=int(value),
                width=_px(160),
                min_value=0,
                min_clamped=True,
                callback=_on_row_int,
                user_data=(node_id, list_name, index, field),
            )
        elif field == "mode":
            _choice_combo_row(
                node_id, list_name, index, field, value,
                {"warfare": "Warfare", "story": "Story"},
            )
        elif isinstance(value, list):
            _label(field)
            dpg.add_input_text(
                default_value=", ".join(str(item) for item in value),
                width=_px(220),
                callback=_on_row_csv,
                user_data=(node_id, list_name, index, field),
            )
        elif palette and field not in ("target_alias",):
            _row_resource(
                state, node_id, list_name, index, field, str(value or ""),
                str(palette),
            )
        elif field in ("target_alias",):
            _row_resource(
                state, node_id, list_name, index, field, str(value or ""),
                "target",
            )
        else:
            _label(field)
            dpg.add_input_text(
                default_value=str(value or ""),
                width=_px(240),
                callback=_on_row_text,
                user_data=(node_id, list_name, index, field),
            )


def _choice_combo_row(
    node_id: str,
    list_name: str,
    index: int,
    field: str,
    value: Any,
    options: dict[str, str],
) -> int:
    """Строит combo поля строки с фиксированным набором.

    Args:
        node_id (str): ID узла.
        list_name (str): Поле списка.
        index (int): Индекс строки.
        field (str): Поле строки.
        value (Any): Текущее значение.
        options (dict[str, str]): ``ключ -> подпись``.

    Returns:
        int: Тег combo.
    """
    labels = list(options.values())
    reverse = {caption: key for key, caption in options.items()}
    _label(field)
    return dpg.add_combo(
        items=labels,
        default_value=options.get(str(value), labels[0]),
        width=_px(160),
        callback=_on_row_mapped,
        user_data=(node_id, list_name, index, field, reverse),
    )


def _row_resource(
    state: StudioState,
    node_id: str,
    list_name: str,
    index: int,
    field: str,
    value: str,
    kind: str,
) -> None:
    """Строит поле ресурса внутри строки списка.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        list_name (str): Поле списка.
        index (int): Индекс строки.
        field (str): Поле строки.
        value (str): Текущее значение.
        kind (str): Вид списка выбора.
    """
    choices = _choices_for(state, kind)
    if value and value not in choices:
        choices = [value, *choices]
    _label(field)
    input_tag = dpg.add_input_text(
        default_value=value,
        width=_px(220),
        callback=_on_row_text,
        user_data=(node_id, list_name, index, field),
    )
    dpg.add_combo(
        items=choices,
        width=_px(220),
        callback=_on_row_resource_choice,
        user_data=(input_tag, node_id, list_name, index, field),
    )


def _variant_list(
    state: StudioState,
    node_id: str,
    list_name: str,
    rows: list[dict[str, Any]],
    kind: str,
) -> None:
    """Строит список вариантов описания или цели.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        list_name (str): Поле ``data``.
        rows (list[dict[str, Any]]): Строки вариантов.
        kind (str): ``descr`` или ``target``.
    """
    _label(f"{list_name} ({len(rows)})")
    with dpg.child_window(height=_px(110), width=-1):
        if not rows:
            dpg.add_text("Список пуст.", color=(140, 140, 140))
        for index, row in enumerate(rows):
            with dpg.group(horizontal=True):
                dpg.add_text(f"{index + 1}.")
                field = "text_ru" if kind == "descr" else "value"
                dpg.add_input_text(
                    default_value=str(row.get(field) or ""),
                    width=_px(210),
                    callback=_on_variant_field,
                    user_data=(node_id, list_name, index, field),
                )
                dpg.add_button(
                    label="X", width=_px(26), small=True,
                    user_data=(node_id, list_name, index),
                    callback=_on_variant_remove,
                )
    dpg.add_button(
        label="+ Добавить вариант",
        user_data=(node_id, list_name, kind),
        callback=_on_variant_add,
    )


# ---------------------------------------------------------------------------
# Колбэки полей
# ---------------------------------------------------------------------------


def _active_node(state: StudioState, node_id: str) -> dict[str, Any] | None:
    """Находит узел активного графа.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.

    Returns:
        dict[str, Any] | None: Узел или ``None``.
    """
    try:
        nodes = state.quest_graph().get("nodes") or []
    except ValueError:
        return None
    for node in nodes:
        if str(node.get("id")) == str(node_id):
            return node
    return None


def _row_list(
    state: StudioState, node_id: str, list_name: str
) -> list[dict[str, Any]]:
    """Возвращает копию списка строк узла.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        list_name (str): Поле ``data``.

    Returns:
        list[dict[str, Any]]: Копия списка.
    """
    node = _active_node(state, node_id)
    if node is None:
        return []
    rows = (node.get("data") or {}).get(list_name) or []
    return [dict(row) if isinstance(row, dict) else row for row in rows]


def _store_rows(
    state: StudioState,
    node_id: str,
    list_name: str,
    rows: list[Any],
) -> None:
    """Сохраняет список строк, поднимает ревизию и перерисовывает холст.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        list_name (str): Поле ``data``.
        rows (list[Any]): Новый список.
    """
    state.update_graph_node(node_id, **{list_name: rows})
    state.graph_revision += 1
    refresh_canvas(None, state, force=True, sync=False)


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
    if "." in field:
        root, child = field.split(".", 1)
        node = _active_node(state, node_id)
        if node is None:
            return
        data = node.setdefault("data", {})
        container = data.get(root)
        if not isinstance(container, dict):
            return
        container = dict(container)
        container[child] = value
        state.update_graph_node(node_id, **{root: container})
    else:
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


def _on_csv_change(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Сохраняет список строк, введённый через запятую.

    Args:
        sender (int | str): Тег поля.
        app_data (Any): Новое значение.
        user_data (Any): ``(node_id, field)``.
    """
    if not isinstance(user_data, (tuple, list)) or len(user_data) < 2:
        return
    values = [
        item.strip()
        for item in str(app_data or "").split(",")
        if item.strip()
    ]
    _apply(str(user_data[0]), str(user_data[1]), values)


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
        user_data (Any): ``(node_id, field, reverse_map, rebuild)``.
    """
    if not isinstance(user_data, (tuple, list)) or len(user_data) < 3:
        return
    node_id, field, reverse = user_data[0], user_data[1], user_data[2]
    value = (
        reverse.get(app_data, app_data)
        if isinstance(reverse, dict)
        else app_data
    )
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


def _refresh_label(node_id: str, state: StudioState) -> None:
    """Обновляет заголовок узла после изменения текста.

    Args:
        node_id (str): ID узла.
        state (StudioState): Состояние редактора.
    """
    tag = _NODE_TAGS.get(node_id)
    if not tag or not dpg.does_item_exist(tag):
        return
    node = _active_node(state, node_id)
    if node is None:
        return
    try:
        dpg.configure_item(tag, label=_node_title(node))
    except Exception:  # noqa: BLE001 - узел уже удалён
        pass


# ---------------------------------------------------------------------------
# Колбэки строк списков
# ---------------------------------------------------------------------------


def _on_add_row(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Добавляет строку условия/действия в конец списка.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ``(node_id, list_name, kind, allowed_types)``.
    """
    state = _ACTIVE_STATE
    if state is None or not isinstance(user_data, (tuple, list)):
        return
    node_id, list_name, kind = (
        str(user_data[0]), str(user_data[1]), str(user_data[2])
    )
    specs = ACTION_SPECS if kind == "action" else CONDITION_SPECS
    allowed = user_data[3] if len(user_data) >= 4 else tuple(specs)
    row_type = next(
        (str(item) for item in allowed if str(item) in specs),
        next(iter(specs)),
    )
    row = {"type": row_type}
    row.update(copy.deepcopy(specs[row_type].get("defaults") or {}))
    rows = _row_list(state, node_id, list_name)
    rows.append(row)
    _store_rows(state, node_id, list_name, rows)


def _on_row_remove(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Удаляет строку списка.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ``(node_id, list_name, index)``.
    """
    state = _ACTIVE_STATE
    if state is None or not isinstance(user_data, (tuple, list)):
        return
    node_id, list_name, index = (
        str(user_data[0]), str(user_data[1]), int(user_data[2])
    )
    rows = _row_list(state, node_id, list_name)
    if 0 <= index < len(rows):
        rows.pop(index)
        _store_rows(state, node_id, list_name, rows)


def _on_row_move(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Перемещает строку списка вверх/вниз.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ``(node_id, list_name, index, delta)``.
    """
    state = _ACTIVE_STATE
    if state is None or not isinstance(user_data, (tuple, list)):
        return
    node_id, list_name = str(user_data[0]), str(user_data[1])
    index, delta = int(user_data[2]), int(user_data[3])
    target = index + delta
    rows = _row_list(state, node_id, list_name)
    if 0 <= index < len(rows) and 0 <= target < len(rows):
        rows[index], rows[target] = rows[target], rows[index]
        _store_rows(state, node_id, list_name, rows)


def _on_row_type(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Меняет тип строки и подставляет дефолты нового типа.

    Args:
        sender (int | str): Тег combo.
        app_data (Any): Выбранная подпись.
        user_data (Any): ``(node_id, list_name, index, kind, reverse)``.
    """
    state = _ACTIVE_STATE
    if state is None or not isinstance(user_data, (tuple, list)):
        return
    node_id, list_name = str(user_data[0]), str(user_data[1])
    index, kind = int(user_data[2]), str(user_data[3])
    reverse = user_data[4] if len(user_data) >= 5 else {}
    specs = ACTION_SPECS if kind == "action" else CONDITION_SPECS
    row_type = (
        reverse.get(app_data, app_data)
        if isinstance(reverse, dict)
        else app_data
    )
    if str(row_type) not in specs:
        return
    rows = _row_list(state, node_id, list_name)
    if not 0 <= index < len(rows):
        return
    row = {"type": str(row_type)}
    row.update(copy.deepcopy(specs[str(row_type)].get("defaults") or {}))
    rows[index] = row
    _store_rows(state, node_id, list_name, rows)


def _update_row_field(node_id: str, list_name: str, index: int,
                      field: str, value: Any) -> None:
    """Записывает поле строки без пересоздания холста.

    Args:
        node_id (str): ID узла.
        list_name (str): Поле списка.
        index (int): Индекс строки.
        field (str): Поле строки.
        value (Any): Новое значение.
    """
    state = _ACTIVE_STATE
    if state is None:
        return
    rows = _row_list(state, node_id, list_name)
    if not 0 <= index < len(rows):
        return
    rows[index][str(field)] = value
    state.update_graph_node(node_id, **{list_name: rows})
    refresh_code(_ACTIVE_TAGS, state)


def _on_row_text(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Текстовое поле строки.

    Args:
        sender (int | str): Тег поля.
        app_data (Any): Новое значение.
        user_data (Any): ``(node_id, list_name, index, field)``.
    """
    if isinstance(user_data, (tuple, list)) and len(user_data) >= 4:
        _update_row_field(
            str(user_data[0]), str(user_data[1]), int(user_data[2]),
            str(user_data[3]), str(app_data or ""),
        )


def _on_row_int(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Числовое поле строки.

    Args:
        sender (int | str): Тег поля.
        app_data (Any): Новое значение.
        user_data (Any): ``(node_id, list_name, index, field)``.
    """
    if isinstance(user_data, (tuple, list)) and len(user_data) >= 4:
        _update_row_field(
            str(user_data[0]), str(user_data[1]), int(user_data[2]),
            str(user_data[3]), int(app_data or 0),
        )


def _on_row_bool(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Чекбокс строки.

    Args:
        sender (int | str): Тег чекбокса.
        app_data (Any): Новое значение.
        user_data (Any): ``(node_id, list_name, index, field)``.
    """
    if isinstance(user_data, (tuple, list)) and len(user_data) >= 4:
        _update_row_field(
            str(user_data[0]), str(user_data[1]), int(user_data[2]),
            str(user_data[3]), bool(app_data),
        )


def _on_row_csv(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Список строк через запятую в строке условия/действия.

    Args:
        sender (int | str): Тег поля.
        app_data (Any): Новое значение.
        user_data (Any): ``(node_id, list_name, index, field)``.
    """
    if isinstance(user_data, (tuple, list)) and len(user_data) >= 4:
        values = [
            item.strip()
            for item in str(app_data or "").split(",")
            if item.strip()
        ]
        _update_row_field(
            str(user_data[0]), str(user_data[1]), int(user_data[2]),
            str(user_data[3]), values,
        )


def _on_row_mapped(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Combo фиксированных значений строки.

    Args:
        sender (int | str): Тег combo.
        app_data (Any): Выбранная подпись.
        user_data (Any): ``(node_id, list_name, index, field, reverse)``.
    """
    if isinstance(user_data, (tuple, list)) and len(user_data) >= 5:
        reverse = user_data[4]
        value = (
            reverse.get(app_data, app_data)
            if isinstance(reverse, dict)
            else app_data
        )
        _update_row_field(
            str(user_data[0]), str(user_data[1]), int(user_data[2]),
            str(user_data[3]), str(value),
        )


def _on_row_resource_choice(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Выбор ресурса в строке переносится в текстовое поле.

    Args:
        sender (int | str): Тег combo.
        app_data (Any): Выбранный ID.
        user_data (Any): ``(input_tag, node_id, list_name, index, field)``.
    """
    if not isinstance(user_data, (tuple, list)) or len(user_data) < 5:
        return
    input_tag = user_data[0]
    value = str(app_data or "")
    if dpg.does_item_exist(input_tag):
        dpg.set_value(input_tag, value)
    _update_row_field(
        str(user_data[1]), str(user_data[2]), int(user_data[3]),
        str(user_data[4]), value,
    )


# ---------------------------------------------------------------------------
# Варианты и warfare
# ---------------------------------------------------------------------------


def _variant_rows(
    state: StudioState, node_id: str, list_name: str
) -> list[dict[str, Any]]:
    """Возвращает копию списка вариантов.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        list_name (str): Поле ``data``.

    Returns:
        list[dict[str, Any]]: Копия строк.
    """
    node = _active_node(state, node_id)
    if node is None:
        return []
    rows = (node.get("data") or {}).get(list_name) or []
    return [dict(row) for row in rows if isinstance(row, dict)]


def _store_variants(
    state: StudioState, node_id: str, list_name: str,
    rows: list[dict[str, Any]],
) -> None:
    """Сохраняет варианты и перерисовывает карточку.

    Args:
        state (StudioState): Состояние редактора.
        node_id (str): ID узла.
        list_name (str): Поле ``data``.
        rows (list[dict[str, Any]]): Новые строки.
    """
    state.update_graph_node(node_id, **{list_name: rows})
    state.graph_revision += 1
    refresh_canvas(None, state, force=True, sync=False)


def _on_variant_add(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Добавляет вариант описания/цели.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ``(node_id, list_name, kind)``.
    """
    state = _ACTIVE_STATE
    if state is None or not isinstance(user_data, (tuple, list)):
        return
    node_id, list_name, kind = (
        str(user_data[0]), str(user_data[1]), str(user_data[2])
    )
    rows = _variant_rows(state, node_id, list_name)
    if kind == "descr":
        rows.append({"when": [], "text_ru": "", "text_en": "",
                     "model_extra": {}})
    else:
        rows.append({"when": [], "value": "", "model_extra": {}})
    _store_variants(state, node_id, list_name, rows)


def _on_variant_remove(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Удаляет вариант.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ``(node_id, list_name, index)``.
    """
    state = _ACTIVE_STATE
    if state is None or not isinstance(user_data, (tuple, list)):
        return
    node_id, list_name, index = (
        str(user_data[0]), str(user_data[1]), int(user_data[2])
    )
    rows = _variant_rows(state, node_id, list_name)
    if 0 <= index < len(rows):
        rows.pop(index)
        _store_variants(state, node_id, list_name, rows)


def _on_variant_field(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Меняет поле варианта.

    Args:
        sender (int | str): Тег поля.
        app_data (Any): Новое значение.
        user_data (Any): ``(node_id, list_name, index, field)``.
    """
    state = _ACTIVE_STATE
    if state is None or not isinstance(user_data, (tuple, list)):
        return
    node_id, list_name = str(user_data[0]), str(user_data[1])
    index, field = int(user_data[2]), str(user_data[3])
    rows = _variant_rows(state, node_id, list_name)
    if 0 <= index < len(rows):
        rows[index][field] = str(app_data or "")
        state.update_graph_node(node_id, **{list_name: rows})
        refresh_code(_ACTIVE_TAGS, state)


def _on_capture_toggle(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Включает/выключает блок warfare_capture.

    Args:
        sender (int | str): Тег чекбокса.
        app_data (Any): Новое значение.
        user_data (Any): ID узла.
    """
    state = _ACTIVE_STATE
    if state is None or not user_data:
        return
    if app_data:
        capture: dict[str, Any] | None = {
            "smart_alias": "",
            "enemy_squad_alias": "",
            "ally_squad_alias": None,
            "ally_count": 0,
        }
    else:
        capture = None
    state.update_graph_node(str(user_data), warfare_capture=capture)
    state.graph_revision += 1
    refresh_canvas(None, state, force=True, sync=False)


# ---------------------------------------------------------------------------
# Связи и удаление
# ---------------------------------------------------------------------------


def _build_link(editor: int, link: dict[str, Any]) -> None:
    """Создаёт визуальную связь пинов по данным модели.

    Args:
        editor (int): Тег node editor.
        link (dict[str, Any]): Связь графа.
    """
    source = _PIN_TAGS.get(
        (str(link.get("from")), str(link.get("from_pin")))
    )
    target = _PIN_TAGS.get((str(link.get("to")), str(link.get("to_pin"))))
    if source is None or target is None:
        return
    try:
        tag = dpg.add_node_link(source, target, parent=editor)
    except Exception:  # noqa: BLE001 - несовместимые пины
        return
    _LINK_TAGS[str(link.get("id"))] = tag
    dpg.set_item_user_data(tag, str(link.get("id")))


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
    refresh_canvas(None, state, force=True, sync=False)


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
    refresh_canvas(None, state, force=True, sync=False)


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
    """Удаляет выбранные на холсте узлы и связи (root защищён).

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
        refresh_canvas(None, state, force=True, sync=False)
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
    for tag, (node_id, field, kind) in list(_CHOICE_TAGS.items()):
        if not dpg.does_item_exist(tag):
            _CHOICE_TAGS.pop(tag, None)
            continue
        choices = _choices_for(state, kind)
        node = _active_node(state, node_id)
        current = ""
        if node is not None:
            data = node.get("data") or {}
            if "." in field:
                root, child = field.split(".", 1)
                container = data.get(root)
                if isinstance(container, dict):
                    current = str(container.get(child) or "")
            else:
                current = str(data.get(field) or "")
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


def _add_free_dialog(state: StudioState | None = None) -> None:
    """Создаёт свободный диалог и обновляет вкладки.

    Args:
        state (StudioState | None): Состояние редактора.
    """
    state = state or _ACTIVE_STATE
    if state is None:
        return
    try:
        state.add_free_dialog()
    except ValueError:
        return
    refresh_free_dialogs(None, state)
    refresh_canvas(None, state, force=True, sync=False)


def _free_dialog_nodes(state: StudioState) -> list[dict[str, Any]]:
    """Собирает узлы свободных диалогов из всех графов.

    Args:
        state (StudioState): Состояние редактора.

    Returns:
        list[dict[str, Any]]: Узлы ``free_dialog``.
    """
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for graph in state.quest_graphs.values():
        if not isinstance(graph, dict):
            continue
        for node in graph.get("nodes") or []:
            if node.get("type") != NODE_FREE_DIALOG:
                continue
            dialog_id = str((node.get("data") or {}).get("id") or node.get("id"))
            if dialog_id in seen:
                continue
            seen.add(dialog_id)
            result.append(node)
    for dialog_id, dialog in state.project.dialogs.items():
        if dialog.task_id is None and dialog_id not in seen:
            seen.add(dialog_id)
            result.append(
                {
                    "id": f"free::{dialog_id}",
                    "type": NODE_FREE_DIALOG,
                    "data": {
                        "id": dialog_id,
                        "npc_id": dialog.npc_id,
                        "npc_location": dialog.npc_location,
                        "npc_alias": dialog.npc_alias,
                        "phrases": len(dialog.phrases),
                    },
                }
            )
    return result


def refresh_free_dialogs(
    tags: dict[str, int] | None, state: StudioState
) -> None:
    """Пересоздаёт карточки свободных диалогов.

    Args:
        tags (dict[str, int] | None): Теги панели.
        state (StudioState): Состояние редактора.
    """
    tags = tags or _ACTIVE_TAGS or {}
    container = tags.get("free_container") or FREE_CONTAINER_TAG
    if not dpg.does_item_exist(container):
        return
    dpg.delete_item(container, children_only=True)
    nodes = _free_dialog_nodes(state)
    if not nodes:
        dpg.add_text(
            "Свободных диалогов нет.",
            parent=container,
            color=(150, 150, 150),
        )
        return
    for node in nodes:
        data = node.get("data") or {}
        dialog_id = str(data.get("id") or node.get("id"))
        in_quest = dialog_id in state.project.quests
        with dpg.child_window(
            tag=f"{FREE_CARD_PREFIX}{dialog_id}",
            parent=container,
            height=_px(132),
            width=-1,
            border=True,
        ):
            dpg.add_text(
                f"Свободный диалог {dialog_id}",
                color=NODE_COLORS[NODE_FREE_DIALOG],
            )
            dpg.add_text(
                f"NPC: {data.get('npc_id') or data.get('npc_alias') or '—'}"
                f" · локация: {data.get('npc_location') or '—'}"
            )
            dpg.add_text(
                f"Реплик: {data.get('phrases', '—')} · "
                f"в Quest.dialog_ids: {'да' if in_quest else 'нет'}"
            )
            with dpg.group(horizontal=True):
                dpg.add_button(
                    label="Удалить",
                    user_data=dialog_id,
                    callback=_on_delete_free_dialog,
                )


def _on_delete_free_dialog(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Удаляет свободный диалог по кнопке.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ID диалога.
    """
    state = _ACTIVE_STATE
    if state is None or not user_data:
        return
    state.delete_free_dialog(str(user_data))
    refresh_free_dialogs(None, state)
    refresh_canvas(None, state, force=True, sync=False)


def refresh_references(
    tags: dict[str, int] | None, state: StudioState
) -> None:
    """Пересоздаёт вкладку «Справочники» с полными карточками D1/D2.

    Args:
        tags (dict[str, int] | None): Теги панели.
        state (StudioState): Состояние редактора.
    """
    tags = tags or _ACTIVE_TAGS or {}
    container = tags.get("ref_container") or REF_CONTAINER_TAG
    if not dpg.does_item_exist(container):
        return
    dpg.delete_item(container, children_only=True)
    if not state.project.npcs and not state.project.squads:
        dpg.add_text(
            "Справочники пусты — создайте NPC или отряд.",
            parent=container,
            color=(150, 150, 150),
        )
        return
    dpg.add_text(
        f"NPC: {len(state.project.npcs)} · "
        f"Отряды: {len(state.project.squads)}",
        parent=container,
        color=(170, 205, 245),
    )
    for npc_id, npc in state.project.npcs.items():
        with dpg.collapsing_header(
            label=f"NPC {npc_id} — {npc.name_ru or npc.name_en or ''}",
            tag=f"{REF_CARD_PREFIX}{npc_id}",
            parent=container,
            default_open=True,
        ):
            _readonly("faction", npc.faction)
            _readonly("story_id", npc.story_id or "—")
            _readonly(
                "Используется в (in_used_by)",
                _used_by_text(state, NODE_NPC_CARD, npc_id),
            )
            _readonly("out_dialogs", npc.actor_dialogs)
    for squad_id, squad in state.project.squads.items():
        with dpg.collapsing_header(
            label=f"Отряд {squad_id}",
            tag=f"{REF_CARD_PREFIX}{squad_id}",
            parent=container,
            default_open=True,
        ):
            _readonly("faction", squad.faction)
            _readonly("story_id", squad.story_id or "—")
            _readonly(
                "Используется в (in_used_by)",
                _used_by_text(state, NODE_SQUAD_CARD, squad_id),
            )
            _readonly(
                "out_commander", squad.npc[0] if squad.npc else "—"
            )
            _readonly("out_death_info", squad.death_infos)


def _on_map_filter(value: str, state: StudioState | None = None) -> None:
    """Меняет фильтр карты сюжета.

    Args:
        value (str): Выбранный фильтр.
        state (StudioState | None): Состояние редактора.
    """
    global _MAP_FILTER
    _MAP_FILTER = str(value or "Все")
    refresh_map(None, state or _ACTIVE_STATE)


def _as_infos(value: Any) -> list[str]:
    """Приводит поле инфопоршня к списку строк.

    Args:
        value (Any): Строка, список или ``None``.

    Returns:
        list[str]: Непустые имена.
    """
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    return [text] if text else []


def _quest_map_links(state: StudioState) -> list[tuple[str, str, str]]:
    """Вычисляет связи квестов по инфопоршням.

    Args:
        state (StudioState): Состояние редактора.

    Returns:
        list[tuple[str, str, str]]: ``(from, to, info)``.
    """
    produced: dict[str, list[str]] = {}
    for quest in state.project.quests.values():
        infos = [*_as_infos(quest.complete_info), *_as_infos(quest.done_info)]
        produced[quest.id] = [info for info in infos if info]
    links: list[tuple[str, str, str]] = []
    for quest in state.project.quests.values():
        required = [
            *_as_infos(quest.available_info),
            *_as_infos(quest.taken_info),
        ]
        for source, infos in produced.items():
            if source == quest.id:
                continue
            for info in required:
                if info and info in infos:
                    links.append((source, quest.id, info))
    return links


def refresh_map(
    tags: dict[str, int] | None, state: StudioState | None
) -> None:
    """Пересоздаёт карту сюжета из read-only ``quest_card``.

    Args:
        tags (dict[str, int] | None): Теги панели.
        state (StudioState | None): Состояние редактора.
    """
    state = state or _ACTIVE_STATE
    if state is None:
        return
    tags = tags or _ACTIVE_TAGS or {}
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
    links = _quest_map_links(state)
    dpg.add_text(
        "Связи: "
        + (
            ", ".join(f"{a}→{b} ({info})" for a, b, info in links)
            or "нет"
        ),
        parent=container,
        color=(150, 190, 240),
        wrap=_px(900),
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
        kind = "Warfare" if quest.requires_warfare else (
            "Story" if quest.is_storyline else "Freeplay"
        )
        if _MAP_FILTER not in ("Все", kind):
            continue
        color = {
            "Warfare": (235, 130, 130),
            "Story": (120, 210, 130),
            "Freeplay": (220, 200, 120),
        }.get(kind, (220, 220, 220))
        with dpg.collapsing_header(
            label=(
                f"{quest_id} — "
                f"{quest.title_ru or quest.title_en or 'без названия'}"
            ),
            tag=f"{QUEST_CARD_PREFIX}{quest_id}",
            parent=container,
            default_open=True,
        ):
            dpg.add_text(
                f"{kind} · этапов: {len(quest.stages)}",
                color=color,
            )
            dpg.add_text(
                f"available_info: {', '.join(_as_infos(quest.available_info)) or '—'}"
            )
            dpg.add_text(
                f"complete_info: {', '.join(_as_infos(quest.complete_info)) or '—'}"
            )
            for stage_id, stage in quest.stages.items():
                dpg.add_text(
                    f"  {stage_id}. {stage.title_ru or stage.title_en or '—'}"
                )
            dpg.add_button(
                label="Открыть квест",
                user_data=quest_id,
                callback=_on_open_quest_from_map,
            )


def _on_open_quest_from_map(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Переключает активный квест по двойному клику/кнопке карты.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui.
        user_data (Any): ID квеста.
    """
    state = _ACTIVE_STATE
    if state is None or not user_data:
        return
    quest_id = str(user_data)
    if quest_id in state.project.quests:
        state.active_quest = quest_id
        state.active_tab = quest_id
        state.graph_revision += 1
        state.notify()
