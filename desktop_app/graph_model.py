"""Сериализуемая модель визуального графа квестов.

Граф хранится отдельно от ``ModProject`` и сохраняется в ``.aqmproj``::

    quest_graphs[quest_id] = {
        "nodes": [...],   # узлы с координатами [x, y]
        "links": [...],   # связи выходных и входных пинов
    }

Модуль не импортирует Dear PyGui и детерминированно компилирует граф в
объекты :class:`aqm.Quest`, :class:`aqm.Stage`, :class:`aqm.Dialog` и
:class:`aqm.Phrase`.  Любая ошибка данных не роняет компилятор: поле
пропускается, чтобы проект оставался редактируемым.
"""

from __future__ import annotations

from typing import Any

from aqm import (
    ClearSmart,
    CompleteTask,
    Dialog,
    DontHasInfo,
    GiveInfo,
    GiveItem,
    GiveMoney,
    GiveTask,
    HasInfo,
    HasItem,
    HasMoney,
    ModProject,
    Phrase,
    Quest,
    RemoveInfo,
    SmartOwner,
    SpawnSquad,
    Stage,
    TakeItem,
    TakeMoney,
)

#: Типы узлов холста.
NODE_QUEST_ROOT = "quest_root"
NODE_STAGE = "stage"
NODE_PHRASE = "phrase"

#: Допустимые типы узлов.
NODE_TYPES: tuple[str, ...] = (NODE_QUEST_ROOT, NODE_STAGE, NODE_PHRASE)

#: Имена пинов.
PIN_OUT_STAGES = "out_stages"
PIN_IN_PREV = "in_prev"
PIN_OUT_NEXT = "out_next"

#: Канонические ключи ролей реплик.
ROLE_TAKE = "take"
ROLE_STAGE = "stage"
ROLE_TURNIN = "turnin"
ROLE_TALK = "talk"

#: Подписи ролей реплик для выпадающего списка.
DIALOG_ROLE_LABELS: dict[str, str] = {
    ROLE_TAKE: "Начало диалога",
    ROLE_STAGE: "Диалог этапа",
    ROLE_TURNIN: "Сдача квеста",
    ROLE_TALK: "Обычный разговор",
}

#: Обратное отображение подписи роли в канонический ключ.
DIALOG_ROLE_BY_LABEL: dict[str, str] = {
    label: key for key, label in DIALOG_ROLE_LABELS.items()
}

#: Суффиксы ID диалогов для каждой роли.
_DIALOG_SUFFIX: dict[str, str] = {
    ROLE_TAKE: "take",
    ROLE_STAGE: "dialog",
    ROLE_TURNIN: "turnin",
    ROLE_TALK: "talk",
}

#: Роль диалога в модели ``Dialog.role``.
_DIALOG_MODEL_ROLE: dict[str, str] = {
    ROLE_TAKE: "take",
    ROLE_TURNIN: "turnin",
    ROLE_STAGE: "branch",
    ROLE_TALK: "branch",
}

#: Варианты «При старте этапа».
ON_START_OPTIONS: dict[str, str] = {
    "none": "Без действия",
    "spawn_squad": "Заспавнить отряд",
    "clear_smart": "Очистить смарт",
    "give_item": "Выдать предмет",
    "give_info": "Отметить событие (выдать поршень)",
}

#: Варианты «Условие перехода к следующему этапу».
STAGE_CONDITION_OPTIONS: dict[str, str] = {
    "none": "Без условия",
    "clear_target": "Цель / отряд уничтожен",
    "has_info": "Событие произошло (есть поршень)",
    "has_item": "У игрока есть предмет",
    "has_money": "У игрока есть деньги",
    "smart_owner": "Владелец смарта",
}

#: Варианты «Условие показа» реплики игрока.
PHRASE_CONDITION_OPTIONS: dict[str, str] = {
    "none": "Без условия",
    "has_info": "Событие произошло (есть поршень)",
    "dont_has_info": "Событие ещё не произошло (нет поршня)",
    "has_item": "У игрока есть предмет",
    "has_money": "У игрока есть деньги",
}

#: Варианты «Действие» реплики NPC.
PHRASE_ACTION_OPTIONS: dict[str, str] = {
    "none": "Без действия",
    "give_quest": "Запустить квест",
    "complete_quest": "Завершить квест",
    "give_info": "Отметить событие (выдать поршень)",
    "remove_info": "Снять событие (убрать поршень)",
    "give_item": "Выдать предмет",
    "take_item": "Забрать предмет",
    "give_money": "Выдать деньги",
    "take_money": "Забрать деньги",
    "spawn_squad": "Заспавнить отряд",
}

#: Варианты говорящего.
SPEAKER_OPTIONS: dict[str, str] = {
    "npc": "Реплика NPC",
    "actor": "Реплика Игрока",
}

#: Значения по умолчанию для полей узлов.
_ROOT_DEFAULTS: dict[str, Any] = {
    "giver_npc": "",
    "descr_ru": "",
    "reward_money": 0,
    "reward_item": "",
    "reward_item_count": 1,
    "storyline": True,
}

_STAGE_DEFAULTS: dict[str, Any] = {
    "descr_ru": "",
    "msg_ru": "",
    "target": "",
    "on_start": "none",
    "on_start_squad": "",
    "on_start_smart": "",
    "on_start_item": "",
    "on_start_info": "",
    "condition": "none",
    "condition_info": "",
    "condition_item": "",
    "condition_money": 0,
    "condition_smart": "",
}

_PHRASE_DEFAULTS: dict[str, Any] = {
    "speaker": "npc",
    "npc": "",
    "text_ru": "",
    "condition": "none",
    "condition_info": "",
    "condition_item": "",
    "condition_money": 0,
    "action": "none",
    "action_info": "",
    "action_item": "",
    "action_money": 0,
    "action_squad": "",
    "action_smart": "",
}


# ---------------------------------------------------------------------------
# Фабрики и нормализация
# ---------------------------------------------------------------------------


def _int(value: Any, default: int = 0) -> int:
    """Безопасно приводит значение к ``int``.

    Args:
        value (Any): Сырое значение.
        default (int): Значение при ошибке.

    Returns:
        int: Целое число.
    """
    try:
        return int(float(str(value).strip() or default))
    except (TypeError, ValueError):
        return default


def _pos(raw: Any, fallback: list[float]) -> list[float]:
    """Нормализует координаты узла ``[x, y]``.

    Args:
        raw (Any): Сырые координаты.
        fallback (list[float]): Значение по умолчанию.

    Returns:
        list[float]: Пара координат.
    """
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        try:
            return [float(raw[0]), float(raw[1])]
        except (TypeError, ValueError):
            return list(fallback)
    if isinstance(raw, dict):
        return [
            float(raw.get("x", fallback[0])),
            float(raw.get("y", fallback[1])),
        ]
    return list(fallback)


def root_node(node_id: str = "root", pos: Any = None) -> dict[str, Any]:
    """Создаёт стартовый узел «Настройки квеста».

    Args:
        node_id (str): Идентификатор узла.
        pos (Any): Координаты ``[x, y]``.

    Returns:
        dict[str, Any]: Узел типа ``quest_root``.
    """
    return {
        "id": str(node_id),
        "type": NODE_QUEST_ROOT,
        "pos": _pos(pos, [40.0, 40.0]),
        "data": dict(_ROOT_DEFAULTS),
    }


def stage_node(
    node_id: str,
    pos: Any = None,
    descr_ru: str = "",
) -> dict[str, Any]:
    """Создаёт узел «Этап квеста».

    Args:
        node_id (str): Идентификатор узла.
        pos (Any): Координаты ``[x, y]``.
        descr_ru (str): Описание этапа.

    Returns:
        dict[str, Any]: Узел типа ``stage``.
    """
    data = dict(_STAGE_DEFAULTS)
    data["descr_ru"] = str(descr_ru)
    return {
        "id": str(node_id),
        "type": NODE_STAGE,
        "pos": _pos(pos, [420.0, 40.0]),
        "data": data,
    }


def phrase_node(
    node_id: str,
    pos: Any = None,
    speaker: str = "npc",
    dialog_role: str = ROLE_TAKE,
    text_ru: str = "",
    npc: str = "",
) -> dict[str, Any]:
    """Создаёт узел «Реплика NPC/Игрока».

    Args:
        node_id (str): Идентификатор узла.
        pos (Any): Координаты ``[x, y]``.
        speaker (str): ``npc`` или ``actor``.
        dialog_role (str): Устаревший параметр (роль больше не хранится).
        text_ru (str): Текст реплики.
        npc (str): NPC-говорящий для реплики NPC.

    Returns:
        dict[str, Any]: Узел типа ``phrase``.
    """
    data = dict(_PHRASE_DEFAULTS)
    data["speaker"] = speaker if speaker in SPEAKER_OPTIONS else "npc"
    data["npc"] = str(npc)
    data["text_ru"] = str(text_ru)
    return {
        "id": str(node_id),
        "type": NODE_PHRASE,
        "pos": _pos(pos, [820.0, 40.0]),
        "data": data,
    }


def empty_graph() -> dict[str, Any]:
    """Создаёт граф с единственным стартовым блоком.

    Returns:
        dict[str, Any]: ``{"nodes": [root], "links": []}``.
    """
    return {"nodes": [root_node()], "links": []}


def _normalize_node(raw: Any, index: int) -> dict[str, Any] | None:
    """Приводит сырой узел к строгому виду.

    Args:
        raw (Any): Сырой элемент списка узлов.
        index (int): Порядковый номер для координат по умолчанию.

    Returns:
        dict[str, Any] | None: Узел или ``None``, если тип неизвестен.
    """
    if not isinstance(raw, dict):
        return None
    node_type = str(raw.get("type") or "")
    if node_type not in NODE_TYPES:
        return None
    node_id = str(raw.get("id") or f"node_{index + 1}")
    fallback = [40.0 + 380.0 * (index % 3), 40.0 + 180.0 * (index // 3)]
    if node_type == NODE_QUEST_ROOT:
        node = root_node(node_id, raw.get("pos") or fallback)
        defaults = _ROOT_DEFAULTS
    elif node_type == NODE_STAGE:
        node = stage_node(node_id, raw.get("pos") or fallback)
        defaults = _STAGE_DEFAULTS
    else:
        node = phrase_node(node_id, raw.get("pos") or fallback)
        defaults = _PHRASE_DEFAULTS
    data = raw.get("data")
    if isinstance(data, dict):
        for key, default in defaults.items():
            value = data.get(key, default)
            if isinstance(default, bool):
                node["data"][key] = bool(value)
            elif isinstance(default, int):
                node["data"][key] = _int(value, default)
            else:
                node["data"][key] = str(value if value is not None else "")
    if node_type == NODE_PHRASE:
        speaker = str(node["data"].get("speaker") or "npc")
        if speaker not in SPEAKER_OPTIONS:
            speaker = "npc"
        node["data"]["speaker"] = speaker
    return node


def normalize_graph(raw: Any) -> dict[str, Any]:
    """Нормализует граф: уникальные ID, один root, валидные связи.

    Args:
        raw (Any): Сырой граф из ``.aqmproj`` или ``None``.

    Returns:
        dict[str, Any]: Граф с гарантированным стартовым блоком.
    """
    if not isinstance(raw, dict):
        return empty_graph()
    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw.get("nodes") or []):
        node = _normalize_node(item, index)
        if node is None or node["id"] in seen:
            continue
        if node["type"] == NODE_QUEST_ROOT and any(
            existing["type"] == NODE_QUEST_ROOT for existing in nodes
        ):
            continue
        seen.add(node["id"])
        nodes.append(node)
    if not any(node["type"] == NODE_QUEST_ROOT for node in nodes):
        nodes.insert(0, root_node())
    links: list[dict[str, Any]] = []
    used_links: set[str] = set()
    for index, item in enumerate(raw.get("links") or []):
        if not isinstance(item, dict):
            continue
        source = str(item.get("from") or "")
        target = str(item.get("to") or "")
        if source not in seen or target not in seen or source == target:
            continue
        link_id = str(item.get("id") or f"link_{index + 1}")
        if link_id in used_links:
            link_id = f"link_{index + 1}"
        used_links.add(link_id)
        links.append(
            {
                "id": link_id,
                "from": source,
                "from_pin": str(item.get("from_pin") or PIN_OUT_NEXT),
                "to": target,
                "to_pin": str(item.get("to_pin") or PIN_IN_PREV),
            }
        )
    return {"nodes": nodes, "links": links}


def normalize_quest_graphs(raw: Any) -> dict[str, dict[str, Any]]:
    """Нормализует карту графов ``quest_id -> graph``.

    Args:
        raw (Any): Сырая карта графов.

    Returns:
        dict[str, dict[str, Any]]: Нормализованная карта.
    """
    if not isinstance(raw, dict):
        return {}
    return {
        str(quest_id): normalize_graph(graph)
        for quest_id, graph in raw.items()
        if str(quest_id).strip()
    }


def _next_id(nodes: list[dict[str, Any]], prefix: str) -> str:
    """Возвращает первый свободный ID узла с заданным префиксом.

    Args:
        nodes (list[dict[str, Any]]): Узлы графа.
        prefix (str): Префикс, например ``stage``.

    Returns:
        str: Уникальный ID.
    """
    existing = {node["id"] for node in nodes}
    index = 1
    while f"{prefix}_{index}" in existing:
        index += 1
    return f"{prefix}_{index}"


def next_link_id(graph: dict[str, Any]) -> str:
    """Возвращает первый свободный ID связи.

    Args:
        graph (dict[str, Any]): Граф квеста.

    Returns:
        str: Уникальный ID связи.
    """
    existing = {link["id"] for link in graph.get("links") or []}
    index = 1
    while f"link_{index}" in existing:
        index += 1
    return f"link_{index}"


def next_node_id(graph: dict[str, Any], node_type: str) -> str:
    """Возвращает свободный ID для нового узла.

    Args:
        graph (dict[str, Any]): Граф квеста.
        node_type (str): Тип узла.

    Returns:
        str: Уникальный ID.
    """
    prefix = {
        NODE_STAGE: "stage",
        NODE_PHRASE: "phrase",
        NODE_QUEST_ROOT: "root",
    }.get(node_type, "node")
    return _next_id(list(graph.get("nodes") or []), prefix)


# ---------------------------------------------------------------------------
# Импорт холста из готового проекта
# ---------------------------------------------------------------------------


def _dialog_role(dialog: Dialog, quest_id: str) -> str:
    """Определяет роль узлов реплик по модели диалога.

    Args:
        dialog (Dialog): Диалог проекта.
        quest_id (str): ID квеста.

    Returns:
        str: Каноническая роль.
    """
    role = str(dialog.role or "")
    if role == ROLE_TAKE:
        return ROLE_TAKE
    if role == ROLE_TURNIN:
        return ROLE_TURNIN
    if str(dialog.id).endswith("_stage_dialog") or str(
        dialog.id
    ) == f"{quest_id}_dialog":
        return ROLE_STAGE
    return ROLE_TALK


def _action_to_graph(
    actions: list[Any], prefix: str = ""
) -> dict[str, Any]:
    """Преобразует первое действие модели в поля узла.

    Args:
        actions (list[Any]): Действия реплики/этапа.
        prefix (str): Префикс полей (``on_start_`` для этапа).

    Returns:
        dict[str, Any]: Поля ``<prefix>...``.
    """
    if not actions:
        return {}
    action = actions[0]
    if isinstance(action, GiveTask):
        return {"action": "give_quest"} if not prefix else {"on_start": "none"}
    if isinstance(action, CompleteTask):
        return {"action": "complete_quest"}
    if isinstance(action, GiveInfo):
        return {f"{prefix}info": str(action.info),
                ("action" if not prefix else "on_start"): "give_info"}
    if isinstance(action, RemoveInfo):
        return {"action": "remove_info", "action_info": str(action.info)}
    if isinstance(action, GiveItem):
        return {f"{prefix}item": str(action.item_alias),
                ("action" if not prefix else "on_start"): "give_item"}
    if isinstance(action, TakeItem):
        return {"action": "take_item", "action_item": str(action.item_alias)}
    if isinstance(action, GiveMoney):
        return {"action": "give_money", "action_money": int(action.amount)}
    if isinstance(action, TakeMoney):
        return {"action": "take_money", "action_money": int(action.amount)}
    if isinstance(action, SpawnSquad):
        return {
            ("action" if not prefix else "on_start"): "spawn_squad",
            f"{prefix}squad": str(action.squad_alias),
            f"{prefix}smart": str(action.smart_alias),
        }
    if isinstance(action, ClearSmart):
        return {"on_start": "clear_smart", "on_start_smart": str(action.smart_alias)}
    return {}


def _condition_to_graph(
    conditions: list[Any],
) -> dict[str, Any]:
    """Преобразует первое условие модели в поля узла.

    Args:
        conditions (list[Any]): Условия.

    Returns:
        dict[str, Any]: Поля ``condition``/``condition_*``.
    """
    if not conditions:
        return {}
    condition = conditions[0]
    if isinstance(condition, HasInfo):
        return {"condition": "has_info", "condition_info": str(condition.info)}
    if isinstance(condition, DontHasInfo):
        return {
            "condition": "dont_has_info",
            "condition_info": str(condition.info),
        }
    if isinstance(condition, HasItem):
        return {
            "condition": "has_item",
            "condition_item": str(condition.item_alias),
        }
    if isinstance(condition, HasMoney):
        return {
            "condition": "has_money",
            "condition_money": int(condition.amount),
        }
    if isinstance(condition, SmartOwner):
        return {
            "condition": "smart_owner",
            "condition_smart": str(condition.smart_alias),
        }
    return {}


def collect_info_portions(project: ModProject) -> list[str]:
    """Собирает все имена инфопоршней, использованные в проекте.

    Args:
        project (ModProject): Проект мода.

    Returns:
        list[str]: Уникальные имена в порядке первого появления.
    """
    found: list[str] = []

    def add(value: Any) -> None:
        name = str(value or "").strip()
        if name and name not in found:
            found.append(name)

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            node_type = str(node.get("type") or "")
            if node_type in (
                "has_info",
                "dont_has_info",
                "give_info",
                "remove_info",
            ):
                add(node.get("info"))
            for key in (
                "taken_info",
                "complete_info",
                "available_info",
                "done_info",
            ):
                add(node.get(key))
            for value in node.values():
                walk(value)
        elif isinstance(node, (list, tuple)):
            for value in node:
                walk(value)

    walk(project.model_dump(mode="python"))
    return found


def graphs_from_project(project: ModProject) -> dict[str, dict[str, Any]]:
    """Строит графы холста из готовых квестов проекта.

    Args:
        project (ModProject): Проект мода.

    Returns:
        dict[str, dict[str, Any]]: Карта ``quest_id -> graph``.
    """
    graphs: dict[str, dict[str, Any]] = {}
    for quest_id, quest in project.quests.items():
        root = root_node()
        root["data"].update(
            {
                "giver_npc": str(quest.npc_id or quest.giver_npc_id or ""),
                "descr_ru": str(quest.descr_ru or ""),
                "reward_money": int(quest.reward_money or 0),
                "reward_item": str(quest.reward_item_alias or ""),
                "reward_item_count": int(quest.reward_item_count or 1),
                "storyline": bool(quest.is_storyline),
            }
        )
        nodes: list[dict[str, Any]] = [root]
        links: list[dict[str, Any]] = []
        previous = root["id"]
        for index, stage in quest.stages.items():
            node_id = _next_id(nodes, "stage")
            node = stage_node(
                node_id,
                [420.0, 40.0 + 180.0 * len(nodes)],
                str(stage.descr_ru or ""),
            )
            node["data"]["msg_ru"] = str(stage.msg_complete_ru or "")
            node["data"]["target"] = str(stage.target_alias or "")
            node["data"].update(
                _action_to_graph(list(stage.on_start_actions), "on_start_")
            )
            node["data"].update(
                _condition_to_graph(
                    list(
                        (quest.transfer_conditions.get(index) or {}).get(
                            "complete"
                        )
                        or []
                    )
                )
            )
            nodes.append(node)
            links.append(
                {
                    "id": next_link_id({"links": links}),
                    "from": previous,
                    "from_pin": (
                        PIN_OUT_STAGES
                        if previous == root["id"]
                        else PIN_OUT_NEXT
                    ),
                    "to": node_id,
                    "to_pin": PIN_IN_PREV,
                }
            )
            previous = node_id
        phrase_nodes: dict[tuple[str, int], str] = {}
        ordered_dialogs = sorted(
            (
                (key, dialog)
                for key, dialog in project.dialogs.items()
                if dialog.task_id == quest_id
            ),
            key=lambda item: str(item[0]),
        )
        for _key, dialog in ordered_dialogs:
            role = _dialog_role(dialog, quest_id)
            for phrase_id in sorted(dialog.phrases):
                node_id = _next_id(nodes, "phrase")
                phrase = dialog.phrases[phrase_id]
                speaker = "actor" if phrase_id == 0 else "npc"
                node = phrase_node(
                    node_id,
                    [820.0, 40.0 + 160.0 * len(nodes)],
                    speaker,
                    role,
                    str(phrase.text_ru or ""),
                    str(dialog.npc_alias or ""),
                )
                node["data"].update(_condition_to_graph(list(phrase.preconditions)))
                node["data"].update(_action_to_graph(list(phrase.actions)))
                nodes.append(node)
                phrase_nodes[(str(dialog.id), phrase_id)] = node_id
            for phrase_id in sorted(dialog.phrases):
                source = phrase_nodes.get((str(dialog.id), phrase_id))
                for next_id in dialog.phrases[phrase_id].next_phrases:
                    target = phrase_nodes.get((str(dialog.id), next_id))
                    if not source or not target:
                        continue
                    links.append(
                        {
                            "id": next_link_id({"links": links}),
                            "from": source,
                            "from_pin": PIN_OUT_NEXT,
                            "to": target,
                            "to_pin": PIN_IN_PREV,
                        }
                    )
        graphs[str(quest_id)] = normalize_graph(
            {"nodes": nodes, "links": links}
        )
    return graphs


# ---------------------------------------------------------------------------
# Компиляция графа в модели
# ---------------------------------------------------------------------------


def _stage_order(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Упорядочивает этапы обходом цепочки от стартового блока.

    Args:
        graph (dict[str, Any]): Граф квеста.

    Returns:
        list[dict[str, Any]]: Узлы этапов в порядке прохождения.
    """
    nodes = list(graph.get("nodes") or [])
    by_id = {node["id"]: node for node in nodes}
    stages = [node for node in nodes if node["type"] == NODE_STAGE]
    stage_ids = {node["id"] for node in stages}
    links = list(graph.get("links") or [])
    root_id = next(
        (
            node["id"]
            for node in nodes
            if node["type"] == NODE_QUEST_ROOT
        ),
        None,
    )
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()

    def follow(current: str | None) -> None:
        while current and current not in seen:
            node = by_id.get(current)
            if node is None or node["type"] != NODE_STAGE:
                return
            seen.add(current)
            ordered.append(node)
            current = next(
                (
                    link["to"]
                    for link in links
                    if link["from"] == current
                    and link["to"] in stage_ids
                    and link["from_pin"] in (PIN_OUT_NEXT, PIN_OUT_STAGES)
                ),
                None,
            )

    first = next(
        (
            link["to"]
            for link in links
            if link["from"] == root_id and link["to"] in stage_ids
        ),
        None,
    )
    if first:
        follow(first)
    for stage in stages:
        if stage["id"] not in seen:
            follow(stage["id"])
    return ordered


def _compile_stage(
    quest_id: str,
    index: int,
    node: dict[str, Any],
    graph: dict[str, Any],
) -> tuple[Stage, dict[str, Any] | None]:
    """Компилирует один узел этапа.

    Args:
        quest_id (str): ID квеста.
        index (int): Номер этапа с нуля.
        node (dict[str, Any]): Узел этапа.
        graph (dict[str, Any]): Граф квеста.

    Returns:
        tuple[Stage, dict[str, Any] | None]: Этап и правило перехода.
    """
    data = node.get("data") or {}
    descr = str(data.get("descr_ru") or "").strip()
    target = str(data.get("target") or "").strip()
    actions: list[Any] = []
    on_start = str(data.get("on_start") or "none")
    if on_start == "spawn_squad":
        actions.append(
            SpawnSquad(
                squad_alias=str(data.get("on_start_squad") or ""),
                smart_alias=str(data.get("on_start_smart") or target),
            )
        )
    elif on_start == "clear_smart":
        actions.append(
            ClearSmart(
                smart_alias=str(data.get("on_start_smart") or target)
            )
        )
    elif on_start == "give_item":
        actions.append(
            GiveItem(item_alias=str(data.get("on_start_item") or ""), count=1)
        )
    elif on_start == "give_info" and data.get("on_start_info"):
        actions.append(GiveInfo(info=str(data["on_start_info"])))

    condition = str(data.get("condition") or "none")
    condition_model: Any = None
    target_squad_id: str | None = None
    if condition == "clear_target":
        target_squad_id = target or None
    elif condition == "has_info" and data.get("condition_info"):
        condition_model = HasInfo(info=str(data["condition_info"]))
    elif condition == "has_item" and data.get("condition_item"):
        condition_model = HasItem(
            item_alias=str(data["condition_item"]), count=1
        )
    elif condition == "has_money":
        condition_model = HasMoney(
            amount=_int(data.get("condition_money"), 0)
        )
    elif condition == "smart_owner":
        condition_model = SmartOwner(
            smart_alias=str(data.get("condition_smart") or target),
            faction="stalker",
        )

    title = descr.splitlines()[0].strip() if descr else ""
    stage = Stage(
        id=index,
        title_ru=title or f"Этап {index}",
        title_en=title or f"Stage {index}",
        descr_ru=descr,
        descr_en=descr,
        msg_complete_ru=str(data.get("msg_ru") or "").strip() or None,
        target_alias=target,
        target_squad_id=target_squad_id,
        on_start_actions=actions,
    )
    transfer = (
        {"complete": [condition_model]} if condition_model is not None else None
    )
    return stage, transfer


def _dialog_id(quest_id: str, role: str) -> str:
    """Возвращает ID диалога для роли.

    Args:
        quest_id (str): ID квеста.
        role (str): Каноническая роль.

    Returns:
        str: ID диалога.
    """
    return f"{quest_id}_{_DIALOG_SUFFIX.get(role, 'talk')}"


def _phrase_condition(condition: str, data: dict[str, Any]) -> Any:
    """Создаёт условие показа реплики игрока.

    Args:
        condition (str): Ключ варианта.
        data (dict[str, Any]): Поля узла.

    Returns:
        Any: Модель условия или ``None``.
    """
    info = str(data.get("condition_info") or "").strip()
    item = str(data.get("condition_item") or "").strip()
    if condition == "has_info" and info:
        return HasInfo(info=info)
    if condition == "dont_has_info" and info:
        return DontHasInfo(info=info)
    if condition == "has_item" and item:
        return HasItem(item_alias=item, count=1)
    if condition == "has_money":
        return HasMoney(amount=_int(data.get("condition_money"), 0))
    return None


def _phrase_action(
    action: str, data: dict[str, Any], quest_id: str
) -> Any:
    """Создаёт действие реплики NPC.

    Args:
        action (str): Ключ варианта.
        data (dict[str, Any]): Поля узла.
        quest_id (str): ID квеста.

    Returns:
        Any: Модель действия или ``None``.
    """
    info = str(data.get("action_info") or "").strip()
    item = str(data.get("action_item") or "").strip()
    if action == "give_quest":
        return GiveTask(task_id=quest_id)
    if action == "complete_quest":
        return CompleteTask(task_id=quest_id)
    if action == "give_info" and info:
        return GiveInfo(info=info)
    if action == "remove_info" and info:
        return RemoveInfo(info=info)
    if action == "give_item":
        return GiveItem(item_alias=item, count=1)
    if action == "take_item":
        return TakeItem(item_alias=item, count=1)
    if action == "give_money":
        return GiveMoney(amount=_int(data.get("action_money"), 0))
    if action == "take_money":
        return TakeMoney(amount=_int(data.get("action_money"), 0))
    if action == "spawn_squad":
        return SpawnSquad(
            squad_alias=str(data.get("action_squad") or ""),
            smart_alias=str(data.get("action_smart") or ""),
        )
    return None


def _compile_phrases(
    quest_id: str,
    graph: dict[str, Any],
    giver_npc: str,
) -> dict[str, Dialog]:
    """Компилирует узлы-реплики в диалоги с нелинейным ветвлением.

    Args:
        quest_id (str): ID квеста.
        graph (dict[str, Any]): Граф квеста.
        giver_npc (str): Алиас квестодателя.

    Returns:
        dict[str, Dialog]: Карта ``dialog_id -> Dialog``.
    """
    nodes = list(graph.get("nodes") or [])
    by_id = {node["id"]: node for node in nodes}
    links = list(graph.get("links") or [])
    group = [node for node in nodes if node["type"] == NODE_PHRASE]
    if not group:
        return {}
    group_ids = {node["id"] for node in group}
    incoming = {
        link["to"]
        for link in links
        if link["from"] in group_ids and link["to"] in group_ids
    }

    def walk(node_id: str, ordered: list[dict[str, Any]], seen: set[str]) -> None:
        if node_id in seen or node_id not in group_ids:
            return
        seen.add(node_id)
        ordered.append(by_id[node_id])
        for link in links:
            if (
                link["from"] == node_id
                and link["to"] in group_ids
                and link["from_pin"] == PIN_OUT_NEXT
            ):
                walk(link["to"], ordered, seen)

    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()
    starts = [
        node
        for node in group
        if node["id"] not in incoming
        and str((node.get("data") or {}).get("speaker") or "npc") == "actor"
    ]
    starts.extend(node for node in group if node["id"] not in incoming)
    starts.extend(
        node
        for node in group
        if str((node.get("data") or {}).get("speaker") or "npc") == "actor"
    )
    for node in starts:
        walk(node["id"], ordered, seen)
    for node in group:
        walk(node["id"], ordered, seen)

    id_by_node = {node["id"]: index for index, node in enumerate(ordered)}
    phrases: dict[int, Phrase] = {}
    npc_alias = giver_npc
    for node in ordered:
        phrase_id = id_by_node[node["id"]]
        data = node.get("data") or {}
        speaker = str(data.get("speaker") or "npc")
        if speaker == "npc" and data.get("npc"):
            npc_alias = str(data["npc"])
        next_ids = [
            id_by_node[link["to"]]
            for link in links
            if link["from"] == node["id"]
            and link["to"] in id_by_node
            and link["from_pin"] == PIN_OUT_NEXT
            and id_by_node[link["to"]] != phrase_id
        ]
        condition = None
        action = None
        if speaker == "actor":
            condition = _phrase_condition(
                str(data.get("condition") or "none"), data
            )
        else:
            action = _phrase_action(
                str(data.get("action") or "none"), data, quest_id
            )
        phrases[phrase_id] = Phrase(
            id=phrase_id,
            text_ru=str(data.get("text_ru") or ""),
            text_en=str(data.get("text_ru") or ""),
            next_phrases=list(dict.fromkeys(next_ids)),
            preconditions=[condition] if condition is not None else [],
            actions=[action] if action is not None else [],
        )
    dialog_id = _dialog_id(quest_id, ROLE_TAKE)
    return {
        dialog_id: Dialog(
            id=dialog_id,
            npc_alias=npc_alias,
            task_id=quest_id,
            role=ROLE_TAKE,
            phrases=phrases,
        )
    }


def compile_quest_graph(
    quest_id: str,
    graph: dict[str, Any],
    base_quest: Quest | None = None,
) -> tuple[Quest, dict[str, Dialog]]:
    """Детерминированно компилирует граф в ``Quest`` и диалоги.

    Args:
        quest_id (str): ID квеста.
        graph (dict[str, Any]): Нормализованный граф.
        base_quest (Quest | None): Существующая модель для сохранения
            названия и прочих полей, не представленных на холсте.

    Returns:
        tuple[Quest, dict[str, Dialog]]: Модель квеста и его диалоги.
    """
    normalized = normalize_graph(graph)
    nodes = normalized["nodes"]
    root = next(
        (node for node in nodes if node["type"] == NODE_QUEST_ROOT),
        root_node(),
    )
    root_data = root.get("data") or {}
    ordered = _stage_order(normalized)
    if not ordered:
        ordered = [
            {
                "id": "stage_default",
                "type": NODE_STAGE,
                "pos": [420.0, 40.0],
                "data": dict(_STAGE_DEFAULTS),
            }
        ]
    stages: dict[int, Stage] = {}
    transfer_conditions: dict[int, dict[str, list[Any]]] = {}
    for index, node in enumerate(ordered):
        stage, transfer = _compile_stage(
            quest_id, index, node, normalized
        )
        stages[index] = stage
        if transfer:
            transfer_conditions[index] = transfer

    giver = str(root_data.get("giver_npc") or "").strip()
    dialogs = _compile_phrases(quest_id, normalized, giver)
    dialog_ids = list(dialogs)
    take_id = _dialog_id(quest_id, ROLE_TAKE)

    base: dict[str, Any] = {}
    if base_quest is not None:
        base = base_quest.model_dump(mode="python")
        for key in ("id", "stages", "dialog_id", "dialog_ids"):
            base.pop(key, None)
        base.pop("transfer_conditions", None)
    base.update(
        {
            "id": quest_id,
            "giver_npc_id": giver or None,
            "npc_id": giver or None,
            "descr_ru": str(root_data.get("descr_ru") or ""),
            "is_storyline": bool(root_data.get("storyline", True)),
            "reward_money": (
                _int(root_data.get("reward_money"), 0) or None
            ),
            "reward_item_alias": (
                str(root_data.get("reward_item") or "").strip() or None
            ),
            "reward_item_count": max(
                1, _int(root_data.get("reward_item_count"), 1)
            ),
            "stages": {
                index: stage.model_dump() for index, stage in stages.items()
            },
            "transfer_conditions": transfer_conditions,
            "dialog_id": take_id if take_id in dialogs else (
                dialog_ids[0] if dialog_ids else None
            ),
            "dialog_ids": dialog_ids,
        }
    )
    quest = Quest.model_validate(base)
    return quest, dialogs


def apply_graph_to_project(
    project: ModProject,
    quest_id: str,
    graph: dict[str, Any],
) -> Quest:
    """Пересобирает квест и его диалоги внутри проекта.

    Остальные квесты, диалоги, NPC и отряды сохраняются без изменений.

    Args:
        project (ModProject): Проект для изменения.
        quest_id (str): ID компилируемого квеста.
        graph (dict[str, Any]): Граф холста.

    Returns:
        Quest: Обновлённая модель квеста.

    Raises:
        ValueError: Если квест с таким ID отсутствует.
    """
    if quest_id not in project.quests:
        raise ValueError(f"Квест '{quest_id}' не найден.")
    base_quest = project.quests[quest_id]
    quest, dialogs = compile_quest_graph(quest_id, graph, base_quest)
    project.quests[quest_id] = quest
    for key in [
        key for key, dialog in project.dialogs.items() if dialog.task_id == quest_id
    ]:
        del project.dialogs[key]
    project.dialogs.update(dialogs)
    return quest
