"""Сериализуемая модель визуального графа квестов.

Граф хранится отдельно от ``ModProject`` и сохраняется в ``.aqmproj``::

    quest_graphs[quest_id] = {
        "nodes": [...],   # узлы с координатами [x, y]
        "links": [...],   # связи выходных и входных пинов
    }

Модуль не импортирует Dear PyGui и детерминированно компилирует граф в
объекты :class:`aqm.Quest`, :class:`aqm.Stage`, :class:`aqm.Dialog` и
:class:`aqm.Phrase`. Любая ошибка данных не роняет компилятор: проблема
попадает в :class:`GraphIssue`, а проект остаётся редактируемым.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any, Iterable

from aqm import (
    ClearSmart,
    CompleteTask,
    CustomNpc,
    CustomSquad,
    DescrVariant,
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
    QuestCondlist,
    RemoveInfo,
    RemoveItem,
    RemoveSquad,
    SetTarget,
    SmartOwner,
    SpawnNpcItem,
    SpawnSquad,
    Stage,
    TakeItem,
    TakeMoney,
    TargetVariant,
    WarfareCapture,
)

# ---------------------------------------------------------------------------
# Константы типов, пинов и ролей
# ---------------------------------------------------------------------------

NODE_QUEST_ROOT = "quest_root"
NODE_STAGE = "stage"
NODE_DIALOG = "dialog"
NODE_FREE_DIALOG = "free_dialog"
NODE_PHRASE = "phrase"
NODE_COND_LIST = "condlist"
NODE_NPC_CARD = "npc_card"
NODE_SQUAD_CARD = "squad_card"
NODE_QUEST_CARD = "quest_card"
NODE_NOTE = "note"

NODE_TYPES: tuple[str, ...] = (
    NODE_QUEST_ROOT,
    NODE_STAGE,
    NODE_DIALOG,
    NODE_FREE_DIALOG,
    NODE_PHRASE,
    NODE_COND_LIST,
    NODE_NPC_CARD,
    NODE_SQUAD_CARD,
    NODE_QUEST_CARD,
    NODE_NOTE,
)

PIN_IN_PREV = "in_prev"
PIN_OUT_NEXT = "out_next"
PIN_OUT_STAGES = "out_stages"
PIN_OUT_DIALOGS = "out_dialogs"
PIN_OUT_RULES = "out_rules"
PIN_IN_QUEST = "in_quest"
PIN_OUT_START = "out_start"
PIN_IN_USED_BY = "in_used_by"
PIN_OUT_COMMANDER = "out_commander"
PIN_OUT_DEATH_INFO = "out_death_info"

ALL_PINS: tuple[str, ...] = (
    PIN_IN_PREV,
    PIN_OUT_NEXT,
    PIN_OUT_STAGES,
    PIN_OUT_DIALOGS,
    PIN_OUT_RULES,
    PIN_IN_QUEST,
    PIN_OUT_START,
    PIN_IN_USED_BY,
    PIN_OUT_COMMANDER,
    PIN_OUT_DEATH_INFO,
)

#: Специальный ключ карты графов для свободных диалогов проекта.
FREE_GRAPH_ID = "__free_dialogs__"

#: Канонические ключи ролей реплик.
ROLE_TAKE = "take"
ROLE_STAGE = "stage"
ROLE_TURNIN = "turnin"
ROLE_TALK = "talk"

DIALOG_ROLE_LABELS: dict[str, str] = {
    ROLE_TAKE: "Начало диалога",
    ROLE_STAGE: "Диалог этапа",
    ROLE_TURNIN: "Сдача квеста",
    ROLE_TALK: "Обычный разговор",
}

DIALOG_ROLE_BY_LABEL: dict[str, str] = {
    label: key for key, label in DIALOG_ROLE_LABELS.items()
}

_DIALOG_SUFFIX: dict[str, str] = {
    ROLE_TAKE: "take",
    ROLE_STAGE: "dialog",
    ROLE_TURNIN: "turnin",
    ROLE_TALK: "talk",
}

_DIALOG_MODEL_ROLE: dict[str, str] = {
    ROLE_TAKE: "take",
    ROLE_TURNIN: "turnin",
    ROLE_STAGE: "branch",
    ROLE_TALK: "branch",
}

ON_START_OPTIONS: dict[str, str] = {
    "none": "Без действия",
    "spawn_squad": "Заспавнить отряд",
    "clear_smart": "Очистить смарт",
    "give_item": "Выдать предмет",
    "give_info": "Отметить событие (выдать поршень)",
}

STAGE_CONDITION_OPTIONS: dict[str, str] = {
    "none": "Без условия",
    "clear_target": "Цель / отряд уничтожен",
    "has_info": "Событие произошло (есть поршень)",
    "has_item": "У игрока есть предмет",
    "has_money": "У игрока есть деньги",
    "smart_owner": "Владелец смарта",
}

PHRASE_CONDITION_OPTIONS: dict[str, str] = {
    "none": "Без условия",
    "has_info": "Событие произошло (есть поршень)",
    "dont_has_info": "Событие ещё не произошло (нет поршня)",
    "has_item": "У игрока есть предмет",
    "has_money": "У игрока есть деньги",
}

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

SPEAKER_OPTIONS: dict[str, str] = {
    "npc": "Реплика NPC",
    "actor": "Реплика Игрока",
}

# ---------------------------------------------------------------------------
# Спецификации действий и условий
# ---------------------------------------------------------------------------

ACTION_SPECS: dict[str, dict[str, Any]] = {
    "give_info": {
        "fields": {"info": ""},
        "defaults": {"info": ""},
        "palette": "infos",
        "label": "Выдать инфопоршень",
    },
    "remove_info": {
        "fields": {"info": ""},
        "defaults": {"info": ""},
        "palette": "infos",
        "label": "Снять инфопоршень",
    },
    "spawn_squad": {
        "fields": {"squad_alias": "", "smart_alias": "", "mode": "warfare"},
        "defaults": {"squad_alias": "", "smart_alias": "", "mode": "warfare"},
        "palette": "squads",
        "label": "Заспавнить отряд",
    },
    "remove_squad": {
        "fields": {"squad_alias": ""},
        "defaults": {"squad_alias": ""},
        "palette": "squads",
        "label": "Удалить отряд",
    },
    "set_target": {
        "fields": {"squad_alias": "", "smart_alias": ""},
        "defaults": {"squad_alias": "", "smart_alias": ""},
        "palette": "squads",
        "label": "Назначить цель отряду",
    },
    "clear_smart": {
        "fields": {
            "smart_alias": "",
            "faction": None,
            "keep_story_ids": [],
            "allow_giver_smart": False,
        },
        "defaults": {
            "smart_alias": "",
            "faction": None,
            "keep_story_ids": [],
            "allow_giver_smart": False,
        },
        "palette": "smarts",
        "label": "Очистить смарт",
    },
    "spawn_npc_item": {
        "fields": {"item_alias": "", "target_alias": "", "count": 1},
        "defaults": {"item_alias": "", "target_alias": "", "count": 1},
        "palette": "items",
        "label": "Заспавнить предмет у NPC",
    },
    "give_item": {
        "fields": {"item_alias": "", "count": 1},
        "defaults": {"item_alias": "", "count": 1},
        "palette": "items",
        "label": "Выдать предмет",
    },
    "remove_item": {
        "fields": {"item_alias": "", "count": 1},
        "defaults": {"item_alias": "", "count": 1},
        "palette": "items",
        "label": "Изъять предмет",
    },
    "take_item": {
        "fields": {"item_alias": "", "count": 1},
        "defaults": {"item_alias": "", "count": 1},
        "palette": "items",
        "label": "Забрать предмет",
    },
    "give_money": {
        "fields": {"amount": 0},
        "defaults": {"amount": 0},
        "palette": None,
        "label": "Выдать деньги",
    },
    "take_money": {
        "fields": {"amount": 0},
        "defaults": {"amount": 0},
        "palette": None,
        "label": "Забрать деньги",
    },
    "give_task": {
        "fields": {"task_id": ""},
        "defaults": {"task_id": ""},
        "palette": None,
        "label": "Выдать задачу",
    },
    "complete_task": {
        "fields": {"task_id": ""},
        "defaults": {"task_id": ""},
        "palette": None,
        "label": "Завершить задачу",
    },
}

CONDITION_SPECS: dict[str, dict[str, Any]] = {
    "has_info": {
        "fields": {"info": ""},
        "defaults": {"info": ""},
        "palette": "infos",
        "label": "Есть инфопоршень",
    },
    "dont_has_info": {
        "fields": {"info": ""},
        "defaults": {"info": ""},
        "palette": "infos",
        "label": "Нет инфопоршня",
    },
    "has_item": {
        "fields": {"item_alias": "", "count": 1},
        "defaults": {"item_alias": "", "count": 1},
        "palette": "items",
        "label": "Есть предмет",
    },
    "has_money": {
        "fields": {"amount": 0},
        "defaults": {"amount": 0},
        "palette": None,
        "label": "Есть деньги",
    },
    "smart_owner": {
        "fields": {"smart_alias": "", "faction": ""},
        "defaults": {"smart_alias": "", "faction": ""},
        "palette": "smarts",
        "label": "Владелец смарта",
    },
}

_ACTION_CLASSES: dict[str, type] = {
    "give_info": GiveInfo,
    "remove_info": RemoveInfo,
    "spawn_squad": SpawnSquad,
    "remove_squad": RemoveSquad,
    "set_target": SetTarget,
    "clear_smart": ClearSmart,
    "spawn_npc_item": SpawnNpcItem,
    "give_item": GiveItem,
    "remove_item": RemoveItem,
    "take_item": TakeItem,
    "give_money": GiveMoney,
    "take_money": TakeMoney,
    "give_task": GiveTask,
    "complete_task": CompleteTask,
}

_CONDITION_CLASSES: dict[str, type] = {
    "has_info": HasInfo,
    "dont_has_info": DontHasInfo,
    "has_item": HasItem,
    "has_money": HasMoney,
    "smart_owner": SmartOwner,
}

_ROOT_DEFAULTS: dict[str, Any] = {
    "id": "",
    "giver_npc_id": None,
    "npc_id": None,
    "npc_location": None,
    "dialog_id": None,
    "dialog_ids": [],
    "title_ru": "",
    "title_en": "",
    "descr_ru": "",
    "descr_en": "",
    "msg_reward_ru": None,
    "msg_reward_en": None,
    "msg_fail_ru": None,
    "msg_fail_en": None,
    "is_storyline": True,
    "icon": None,
    "prior": None,
    "on_init_actions": [],
    "on_complete_actions": [],
    "on_fail_actions": [],
    "fail_on_giver_death": True,
    "extra_condlists": [],
    "reward_money": None,
    "reward_item_alias": None,
    "reward_item_count": 1,
    "complete_info": None,
    "taken_info": None,
    "cleanup_infos": [],
    "return_to_giver_stage": None,
    "return_distance": 40.0,
    "available_info": None,
    "done_info": None,
    "requires_faction": None,
    "requires_warfare": False,
    "model_extra": {},
    # legacy-поля старых графов/панелей
    "giver_npc": "",
    "reward_item": "",
    "storyline": True,
}

_STAGE_DEFAULTS: dict[str, Any] = {
    "id": 0,
    "title_ru": "",
    "title_en": "",
    "descr_ru": "",
    "descr_en": "",
    "msg_complete_ru": None,
    "msg_complete_en": None,
    "descr_variants": [],
    "target_alias": "",
    "target_variants": [],
    "target_squad_id": None,
    "on_start_actions": [],
    "complete": [],
    "fail": [],
    "warfare_capture": None,
    "model_extra": {},
    # legacy-поля панели этапа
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
    "phrase_id": None,
    "dialog_id": "",
    "text_ru": "",
    "text_en": "",
    "preconditions": [],
    "actions": [],
    "model_extra": {},
    # legacy-поля панели реплики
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

_DIALOG_DEFAULTS: dict[str, Any] = {
    "id": "",
    "npc_alias": "",
    "npc_id": None,
    "npc_location": None,
    "task_id": None,
    "role": "",
    "preconditions": [],
    "model_extra": {},
}

_COND_LIST_DEFAULTS: dict[str, Any] = {
    "when": [],
    "result": "complete",
    "model_extra": {},
}

_CARD_DEFAULTS: dict[str, Any] = {"model_extra": {}}

NODE_DEFAULTS: dict[str, dict[str, Any]] = {
    NODE_QUEST_ROOT: _ROOT_DEFAULTS,
    NODE_STAGE: _STAGE_DEFAULTS,
    NODE_DIALOG: _DIALOG_DEFAULTS,
    NODE_FREE_DIALOG: dict(_DIALOG_DEFAULTS, task_id=None, role=""),
    NODE_PHRASE: _PHRASE_DEFAULTS,
    NODE_COND_LIST: _COND_LIST_DEFAULTS,
    NODE_NPC_CARD: _CARD_DEFAULTS,
    NODE_SQUAD_CARD: _CARD_DEFAULTS,
    NODE_QUEST_CARD: _CARD_DEFAULTS,
    NODE_NOTE: {"raw": {}, "model_extra": {}},
}

# ---------------------------------------------------------------------------
# Ошибки графа
# ---------------------------------------------------------------------------


@dataclass
class GraphIssue:
    """Одно замечание графа.

    Attributes:
        code (str): Код проверки, например ``GRAPH-STAGE-CYCLE``.
        severity (str): ``error`` или ``warning``.
        node_id (str): Узел, к которому относится замечание.
        message (str): Человекочитаемое описание.
        hint (str): Короткая подсказка.
    """

    code: str
    severity: str
    node_id: str
    message: str
    hint: str = ""

    def as_dict(self) -> dict[str, str]:
        """Возвращает замечание как словарь.

        Returns:
            dict[str, str]: Поля замечания.
        """
        return {
            "code": self.code,
            "severity": self.severity,
            "node_id": self.node_id,
            "message": self.message,
            "hint": self.hint,
        }


def _add_issue(
    graph: dict[str, Any],
    code: str,
    severity: str,
    node_id: str,
    message: str,
    hint: str = "",
) -> None:
    """Добавляет замечание в ``graph["issues"]`` без дублей."""
    issues = graph.setdefault("issues", [])
    for issue in issues:
        if issue.code == code and issue.node_id == str(node_id):
            return
    issues.append(GraphIssue(code, severity, str(node_id), message, hint))


# ---------------------------------------------------------------------------
# Мелкие помощники
# ---------------------------------------------------------------------------


def _int(value: Any, default: int = 0) -> int:
    """Безопасно приводит значение к ``int``."""
    try:
        return int(float(str(value).strip() or default))
    except (TypeError, ValueError):
        return default


def _pos(raw: Any, fallback: list[float]) -> list[float]:
    """Нормализует координаты узла ``[x, y]``."""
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


def _json_safe(value: Any) -> Any:
    """Рекурсивно копирует значение, оставляя только простые типы."""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return copy.deepcopy(value)


def _model_data(model: Any, drop: Iterable[str] = ()) -> dict[str, Any]:
    """Возвращает lossless-снимок модели с ``model_extra``."""
    data = model.model_dump(mode="python")
    for key in drop:
        data.pop(key, None)
    extras = dict(getattr(model, "model_extra", None) or {})
    data["model_extra"] = _json_safe(extras)
    return _json_safe(data)


def _merge_defaults(defaults: dict[str, Any], raw: Any) -> dict[str, Any]:
    """Создаёт данные узла из скелета и сырых данных без потери полей."""
    data = copy.deepcopy(defaults)
    if not isinstance(raw, dict):
        return data
    for key, value in raw.items():
        default = defaults.get(key)
        if isinstance(default, bool):
            data[key] = bool(value)
        elif isinstance(default, int) and not isinstance(default, bool):
            data[key] = _int(value, default)
        elif isinstance(default, str):
            data[key] = str(value if value is not None else "")
        elif isinstance(default, (list, dict)):
            data[key] = _json_safe(value)
        else:
            data[key] = copy.deepcopy(value)
    return data


# ---------------------------------------------------------------------------
# Фабрики узлов
# ---------------------------------------------------------------------------


def root_node(node_id: str = "root", pos: Any = None) -> dict[str, Any]:
    """Создаёт стартовый узел «Настройки квеста»."""
    return {
        "id": str(node_id),
        "type": NODE_QUEST_ROOT,
        "pos": _pos(pos, [40.0, 40.0]),
        "data": copy.deepcopy(_ROOT_DEFAULTS),
    }


def stage_node(
    node_id: str,
    pos: Any = None,
    descr_ru: str = "",
) -> dict[str, Any]:
    """Создаёт узел «Этап квеста»."""
    data = copy.deepcopy(_STAGE_DEFAULTS)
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
    """Создаёт узел «Реплика NPC/Игрока»."""
    data = copy.deepcopy(_PHRASE_DEFAULTS)
    data["speaker"] = speaker if speaker in SPEAKER_OPTIONS else "npc"
    data["npc"] = str(npc)
    data["text_ru"] = str(text_ru)
    return {
        "id": str(node_id),
        "type": NODE_PHRASE,
        "pos": _pos(pos, [820.0, 40.0]),
        "data": data,
    }


def dialog_node(
    node_id: str,
    pos: Any = None,
    free: bool = False,
) -> dict[str, Any]:
    """Создаёт узел диалога (обычного или свободного)."""
    kind = NODE_FREE_DIALOG if free else NODE_DIALOG
    return {
        "id": str(node_id),
        "type": kind,
        "pos": _pos(pos, [820.0, 40.0]),
        "data": copy.deepcopy(NODE_DEFAULTS[kind]),
    }


def condlist_node(node_id: str, pos: Any = None) -> dict[str, Any]:
    """Создаёт узел quest-level condlist."""
    return {
        "id": str(node_id),
        "type": NODE_COND_LIST,
        "pos": _pos(pos, [40.0, 640.0]),
        "data": copy.deepcopy(_COND_LIST_DEFAULTS),
    }


def empty_graph() -> dict[str, Any]:
    """Создаёт граф с единственным стартовым блоком."""
    return {"nodes": [root_node()], "links": []}


# ---------------------------------------------------------------------------
# Нормализация
# ---------------------------------------------------------------------------


def _normalize_node(raw: Any, index: int) -> dict[str, Any] | None:
    """Приводит сырой узел к строгому виду, не теряя неизвестные данные."""
    if not isinstance(raw, dict):
        return None
    node_type = str(raw.get("type") or "")
    node_id = str(raw.get("id") or f"node_{index + 1}")
    fallback = [40.0 + 380.0 * (index % 3), 40.0 + 180.0 * (index // 3)]
    if node_type not in NODE_TYPES:
        return {
            "id": node_id,
            "type": NODE_NOTE,
            "pos": _pos(raw.get("pos") or fallback, fallback),
            "data": {
                "raw": _json_safe(raw),
                "json": json.dumps(_json_safe(raw), ensure_ascii=False),
                "model_extra": {},
            },
        }
    defaults = NODE_DEFAULTS[node_type]
    node = {
        "id": node_id,
        "type": node_type,
        "pos": _pos(raw.get("pos") or fallback, fallback),
        "data": _merge_defaults(defaults, raw.get("data")),
    }
    if node_type == NODE_PHRASE:
        speaker = str(node["data"].get("speaker") or "npc")
        if speaker not in SPEAKER_OPTIONS:
            speaker = "npc"
        node["data"]["speaker"] = speaker
    return node


def normalize_graph(raw: Any) -> dict[str, Any]:
    """Нормализует граф: уникальные ID, один root, валидные связи."""
    if not isinstance(raw, dict):
        return empty_graph()
    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw.get("nodes") or []):
        node = _normalize_node(item, index)
        if node is None:
            continue
        if node["id"] in seen:
            suffix = 2
            while f"{node['id']}_{suffix}" in seen:
                suffix += 1
            node["id"] = f"{node['id']}_{suffix}"
        if node["type"] == NODE_QUEST_ROOT and any(
            existing["type"] == NODE_QUEST_ROOT for existing in nodes
        ):
            continue
        seen.add(node["id"])
        nodes.append(node)
    if not any(node["type"] == NODE_QUEST_ROOT for node in nodes):
        nodes.insert(0, root_node())
        seen.add(nodes[0]["id"])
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
            suffix = 2
            while f"link_{index + 1}_{suffix}" in used_links:
                suffix += 1
            link_id = f"link_{index + 1}_{suffix}"
        used_links.add(link_id)
        from_pin = str(item.get("from_pin") or PIN_OUT_NEXT)
        to_pin = str(item.get("to_pin") or PIN_IN_PREV)
        links.append(
            {
                "id": link_id,
                "from": source,
                "from_pin": (
                    from_pin if from_pin in ALL_PINS else PIN_OUT_NEXT
                ),
                "to": target,
                "to_pin": to_pin if to_pin in ALL_PINS else PIN_IN_PREV,
            }
        )
    issues: list[GraphIssue] = []
    for item in raw.get("issues") or []:
        if isinstance(item, GraphIssue):
            issues.append(item)
        elif isinstance(item, dict):
            issues.append(
                GraphIssue(
                    str(item.get("code") or ""),
                    str(item.get("severity") or "warning"),
                    str(item.get("node_id") or ""),
                    str(item.get("message") or ""),
                    str(item.get("hint") or ""),
                )
            )
    result: dict[str, Any] = {"nodes": nodes, "links": links}
    if issues:
        result["issues"] = issues
    return result


def normalize_quest_graphs(raw: Any) -> dict[str, dict[str, Any]]:
    """Нормализует карту графов ``quest_id -> graph``."""
    if not isinstance(raw, dict):
        return {}
    return {
        str(quest_id): normalize_graph(graph)
        for quest_id, graph in raw.items()
        if str(quest_id).strip()
    }


def _next_id(nodes: list[dict[str, Any]], prefix: str) -> str:
    """Возвращает первый свободный ID узла с заданным префиксом."""
    existing = {node["id"] for node in nodes}
    index = 1
    while f"{prefix}_{index}" in existing:
        index += 1
    return f"{prefix}_{index}"


def next_link_id(graph: dict[str, Any]) -> str:
    """Возвращает первый свободный ID связи."""
    existing = {link["id"] for link in graph.get("links") or []}
    index = 1
    while f"link_{index}" in existing:
        index += 1
    return f"link_{index}"


def next_node_id(graph: dict[str, Any], node_type: str) -> str:
    """Возвращает свободный ID для нового узла."""
    prefix = {
        NODE_STAGE: "stage",
        NODE_PHRASE: "phrase",
        NODE_QUEST_ROOT: "root",
        NODE_DIALOG: "dialog",
        NODE_FREE_DIALOG: "free_dialog",
        NODE_COND_LIST: "condlist",
        NODE_NPC_CARD: "npc_card",
        NODE_SQUAD_CARD: "squad_card",
        NODE_QUEST_CARD: "quest_card",
    }.get(node_type, "node")
    return _next_id(list(graph.get("nodes") or []), prefix)


# ---------------------------------------------------------------------------
# Связи и раскладка
# ---------------------------------------------------------------------------


def _link_children(
    node_id: str,
    links: list[dict[str, Any]],
    allowed_pins: Iterable[str] | None = None,
) -> list[str]:
    """Возвращает цели исходящих связей в порядке списка ``links``."""
    allowed = set(allowed_pins) if allowed_pins is not None else None
    result: list[str] = []
    for link in links:
        if link.get("from") != node_id:
            continue
        if allowed is not None and link.get("from_pin") not in allowed:
            continue
        target = str(link.get("to") or "")
        if target and target not in result:
            result.append(target)
    return result


def _layerize(
    ids: Iterable[str],
    links: list[dict[str, Any]],
    allowed_pins: Iterable[str] | None = None,
) -> list[list[str]]:
    """Раскладывает узлы на слои BFS; циклы не вешают алгоритм."""
    ordered_ids = [str(item) for item in ids]
    id_set = set(ordered_ids)
    allowed = set(allowed_pins) if allowed_pins is not None else None
    indegree = {node_id: 0 for node_id in ordered_ids}
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in ordered_ids}
    for link in links:
        source = str(link.get("from") or "")
        target = str(link.get("to") or "")
        if source not in id_set or target not in id_set:
            continue
        if allowed is not None and link.get("from_pin") not in allowed:
            continue
        if target not in adjacency[source]:
            adjacency[source].append(target)
            indegree[target] += 1
    roots = [node_id for node_id in ordered_ids if indegree[node_id] == 0]
    if not roots and ordered_ids:
        roots = [ordered_ids[0]]
    layers: list[list[str]] = []
    visited: set[str] = set()
    current = list(roots)
    while current:
        layer = [node_id for node_id in current if node_id not in visited]
        current = []
        for node_id in layer:
            visited.add(node_id)
        if not layer:
            break
        layers.append(layer)
        for node_id in layer:
            for target in adjacency.get(node_id, []):
                if target not in visited and target not in current:
                    current.append(target)
    remaining = [node_id for node_id in ordered_ids if node_id not in visited]
    while remaining:
        layer = remaining[: max(1, len(roots) or 1)]
        layers.append(layer)
        visited.update(layer)
        remaining = [node_id for node_id in remaining if node_id not in visited]
    return layers


def auto_layout_graph(
    graph: dict[str, Any],
    origin: tuple[float, float] = (40, 40),
    col: float = 430,
    row: float = 230,
) -> dict[str, Any]:
    """Детерминированно раскладывает узлы графа.

    Этапы идут вертикальной цепочкой, реплики — слоями BFS, а диалоги,
    свободные диалоги и condlist-узлы занимают боковую колонку.
    """
    nodes = list(graph.get("nodes") or [])
    links = list(graph.get("links") or [])
    by_id = {node["id"]: node for node in nodes}
    ox, oy = float(origin[0]), float(origin[1])
    root = next(
        (node for node in nodes if node["type"] == NODE_QUEST_ROOT), None
    )
    if root is not None:
        root["pos"] = [ox, oy]
    ordered = _stage_order(graph)
    for index, node in enumerate(ordered):
        node["pos"] = [ox + col, oy + row * index]
    side_x = ox + 2 * col
    side_index = 0
    for node in nodes:
        if node["type"] in (NODE_DIALOG, NODE_FREE_DIALOG, NODE_COND_LIST):
            node["pos"] = [side_x, oy + row * side_index]
            side_index += 1
    phrase_ids = [node["id"] for node in nodes if node["type"] == NODE_PHRASE]
    phrase_by_id = {
        node["id"]: node for node in nodes if node["type"] == NODE_PHRASE
    }
    layers = _layerize(phrase_ids, links, (PIN_OUT_NEXT,))
    phrase_x = ox + 3 * col
    for depth, layer in enumerate(layers):
        for index, node_id in enumerate(layer):
            node = phrase_by_id.get(node_id)
            if node is not None:
                node["pos"] = [
                    phrase_x + depth * col,
                    oy + row * index,
                ]
    for node in nodes:
        if node["type"] in (NODE_NPC_CARD, NODE_SQUAD_CARD, NODE_QUEST_CARD):
            node["pos"] = [ox, oy + row * side_index]
            side_index += 1
    graph.setdefault("nodes", nodes)
    graph.setdefault("links", links)
    return graph


# ---------------------------------------------------------------------------
# Порядок этапов
# ---------------------------------------------------------------------------


def _stage_order(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Упорядочивает этапы цепочкой ``out_stages`` → ``out_next``.

    Цикл даёт ``GRAPH-STAGE-CYCLE``, ветвление — ``GRAPH-STAGE-BRANCH``,
    осиротевший этап — ``GRAPH-STAGE-ORPHAN`` (warning) и попадает в конец.
    """
    nodes = list(graph.get("nodes") or [])
    by_id = {node["id"]: node for node in nodes}
    stages = [node for node in nodes if node["type"] == NODE_STAGE]
    stage_ids = {node["id"] for node in stages}
    links = list(graph.get("links") or [])
    root_id = next(
        (node["id"] for node in nodes if node["type"] == NODE_QUEST_ROOT),
        None,
    )
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()

    def next_stage(current: str) -> str | None:
        targets = [
            link["to"]
            for link in links
            if link["from"] == current
            and link["to"] in stage_ids
            and link.get("from_pin") in (PIN_OUT_NEXT, PIN_OUT_STAGES)
        ]
        unique = list(dict.fromkeys(targets))
        if len(unique) > 1:
            _add_issue(
                graph,
                "GRAPH-STAGE-BRANCH",
                "error",
                current,
                "От этапа отходит несколько переходов.",
                "Оставьте один out_next; ветвление задавайте условиями.",
            )
        return unique[0] if unique else None

    first_candidates = [
        link["to"]
        for link in links
        if link["from"] == root_id
        and link["to"] in stage_ids
        and link.get("from_pin") == PIN_OUT_STAGES
    ]
    if not first_candidates:
        first_candidates = [
            link["to"]
            for link in links
            if link["from"] == root_id and link["to"] in stage_ids
        ]
    first = first_candidates[0] if first_candidates else None
    if len(set(first_candidates)) > 1:
        _add_issue(
            graph,
            "GRAPH-STAGE-BRANCH",
            "error",
            str(root_id or ""),
            "От корневого блока отходит несколько цепочек этапов.",
            "Оставьте одну первую связь out_stages.",
        )
    current = first
    path: set[str] = set()
    while current and current not in seen:
        node = by_id.get(current)
        if node is None or node["type"] != NODE_STAGE:
            break
        seen.add(current)
        path.add(current)
        ordered.append(node)
        target = next_stage(current)
        if target in path:
            _add_issue(
                graph,
                "GRAPH-STAGE-CYCLE",
                "error",
                current,
                "Цепочка этапов зациклена.",
                "Разорвите переход out_next, ведущий к уже пройденному этапу.",
            )
            break
        current = target
    for stage in stages:
        if stage["id"] not in seen:
            _add_issue(
                graph,
                "GRAPH-STAGE-ORPHAN",
                "warning",
                stage["id"],
                "Этап не связан с цепочкой от корня.",
                "Соедините этап через out_next или out_stages.",
            )
            seen.add(stage["id"])
            ordered.append(stage)
    return ordered


# ---------------------------------------------------------------------------
# Импорт холста из готового проекта
# ---------------------------------------------------------------------------


def _dialog_role(dialog: Dialog, quest_id: str) -> str:
    """Определяет роль узлов реплик по модели диалога."""
    role = str(dialog.role or "")
    if role in ("take", "take_assault", "take_solo"):
        return ROLE_TAKE
    if role == ROLE_TURNIN:
        return ROLE_TURNIN
    if str(dialog.id).endswith("_stage_dialog") or str(
        dialog.id
    ) == f"{quest_id}_dialog":
        return ROLE_STAGE
    return ROLE_TALK


def _action_to_graph(actions: list[Any], prefix: str = "") -> dict[str, Any]:
    """Преобразует первое действие модели в legacy-поля узла."""
    if not actions:
        return {}
    action = actions[0]
    if isinstance(action, GiveTask):
        return {"action": "give_quest"} if not prefix else {"on_start": "none"}
    if isinstance(action, CompleteTask):
        return {"action": "complete_quest"}
    if isinstance(action, GiveInfo):
        return {
            f"{prefix}info": str(action.info),
            ("action" if not prefix else "on_start"): "give_info",
        }
    if isinstance(action, RemoveInfo):
        return {"action": "remove_info", "action_info": str(action.info)}
    if isinstance(action, GiveItem):
        return {
            f"{prefix}item": str(action.item_alias),
            ("action" if not prefix else "on_start"): "give_item",
        }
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
        return {
            "on_start": "clear_smart",
            "on_start_smart": str(action.smart_alias),
        }
    return {}


def _condition_to_graph(conditions: list[Any]) -> dict[str, Any]:
    """Преобразует первое условие модели в legacy-поля узла."""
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
    """Собирает все имена инфопоршней, использованные в проекте."""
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


def _append_link(
    links: list[dict[str, Any]],
    source: str,
    from_pin: str,
    target: str,
    to_pin: str = PIN_IN_PREV,
) -> None:
    """Добавляет связь с уникальным ID."""
    links.append(
        {
            "id": next_link_id({"links": links}),
            "from": str(source),
            "from_pin": from_pin,
            "to": str(target),
            "to_pin": to_pin,
        }
    )


def graphs_from_project(project: ModProject) -> dict[str, dict[str, Any]]:
    """Строит lossless-графы холста из готовых квестов проекта."""
    graphs: dict[str, dict[str, Any]] = {}
    free_nodes: list[dict[str, Any]] = []
    free_links: list[dict[str, Any]] = []
    for quest_id, quest in project.quests.items():
        root = root_node()
        root["data"].update(_model_data(quest, drop=("stages",)))
        nodes: list[dict[str, Any]] = [root]
        links: list[dict[str, Any]] = []
        previous = root["id"]
        for _index, stage in quest.stages.items():
            node_id = _next_id(nodes, "stage")
            node = stage_node(node_id)
            node["data"].update(_model_data(stage, drop=("id",)))
            transfer = quest.transfer_conditions.get(stage.id) or {}
            node["data"]["complete"] = [
                condition_to_dict(item)
                for item in (transfer.get("complete") or [])
            ]
            node["data"]["fail"] = [
                condition_to_dict(item) for item in (transfer.get("fail") or [])
            ]
            nodes.append(node)
            _append_link(
                links,
                previous,
                PIN_OUT_STAGES if previous == root["id"] else PIN_OUT_NEXT,
                node_id,
            )
            previous = node_id
        for key, dialog in project.dialogs.items():
            is_free = dialog.task_id is None
            if not is_free and dialog.task_id != quest_id:
                continue
            node_id = _next_id(
                free_nodes if is_free else nodes,
                "free_dialog" if is_free else "dialog",
            )
            node = dialog_node(node_id, free=is_free)
            node["data"].update(_model_data(dialog, drop=("phrases",)))
            if is_free:
                node["data"]["task_id"] = None
                node["data"]["role"] = ""
                free_nodes.append(node)
            else:
                nodes.append(node)
                _append_link(
                    links, root["id"], PIN_OUT_DIALOGS, node_id, PIN_IN_QUEST
                )
            phrase_ids: dict[int, str] = {}
            phrase_list = list(dialog.phrases.items())
            for phrase_id, phrase in phrase_list:
                phrase_id_str = _next_id(
                    free_nodes if is_free else nodes, "phrase"
                )
                speaker = "actor" if int(phrase_id) % 2 == 0 else "npc"
                phrase_node_item = phrase_node(
                    phrase_id_str,
                    speaker=speaker,
                    text_ru=str(phrase.text_ru or ""),
                    npc=str(dialog.npc_alias or ""),
                )
                phrase_node_item["data"].update(
                    _model_data(phrase, drop=("id", "next_phrases"))
                )
                phrase_node_item["data"]["speaker"] = speaker
                phrase_node_item["data"]["phrase_id"] = int(phrase_id)
                phrase_node_item["data"]["dialog_id"] = str(dialog.id)
                phrase_ids[int(phrase_id)] = phrase_id_str
                if is_free:
                    free_nodes.append(phrase_node_item)
                else:
                    nodes.append(phrase_node_item)
            target_links = free_links if is_free else links
            first_phrase = phrase_ids.get(0)
            if first_phrase is None and phrase_ids:
                first_phrase = phrase_ids[min(phrase_ids)]
            if first_phrase is not None:
                _append_link(
                    target_links,
                    node_id,
                    PIN_OUT_START,
                    first_phrase,
                )
            for phrase_id, phrase in phrase_list:
                source = phrase_ids.get(int(phrase_id))
                if source is None:
                    continue
                for next_id in phrase.next_phrases:
                    target = phrase_ids.get(int(next_id))
                    if target:
                        _append_link(
                            target_links, source, PIN_OUT_NEXT, target
                        )
        for index, condlist in enumerate(quest.extra_condlists):
            node_id = _next_id(nodes, "condlist")
            node = condlist_node(node_id)
            node["data"].update(_model_data(condlist))
            node["data"]["index"] = index
            nodes.append(node)
            _append_link(
                links, root["id"], PIN_OUT_RULES, node_id, PIN_IN_QUEST
            )
        for npc in project.npcs.values():
            node_id = _next_id(nodes, "npc_card")
            nodes.append(
                {
                    "id": node_id,
                    "type": NODE_NPC_CARD,
                    "pos": [40.0, 40.0 + 180.0 * len(nodes)],
                    "data": _model_data(npc),
                }
            )
        for squad in project.squads.values():
            node_id = _next_id(nodes, "squad_card")
            nodes.append(
                {
                    "id": node_id,
                    "type": NODE_SQUAD_CARD,
                    "pos": [40.0, 40.0 + 180.0 * len(nodes)],
                    "data": _model_data(squad),
                }
            )
        graphs[str(quest_id)] = normalize_graph(
            {"nodes": nodes, "links": links}
        )
    if free_nodes:
        graphs[FREE_GRAPH_ID] = normalize_graph(
            {"nodes": [root_node()] + free_nodes, "links": free_links}
        )
    return graphs


# ---------------------------------------------------------------------------
# Компиляция условий/действий и вложенных структур
# ---------------------------------------------------------------------------


def action_to_dict(action: Any) -> dict[str, Any]:
    """Сериализует действие в словарь с ``type`` и extras."""
    if isinstance(action, dict):
        return _json_safe(action)
    return _model_data(action)


def condition_to_dict(condition: Any) -> dict[str, Any]:
    """Сериализует условие в словарь с ``type`` и extras."""
    if isinstance(condition, dict):
        return _json_safe(condition)
    return _model_data(condition)


def compile_condition(row: Any) -> Any:
    """Создаёт модель условия из строки графа."""
    if row is None:
        return None
    if not isinstance(row, dict):
        row = condition_to_dict(row)
    row = dict(row)
    kind = str(row.pop("type", "") or "")
    extras = dict(row.pop("model_extra", None) or {})
    cls = _CONDITION_CLASSES.get(kind)
    if cls is None:
        return None
    payload = {key: value for key, value in row.items() if value is not None}
    payload.update(extras)
    try:
        return cls(**payload)
    except Exception:  # noqa: BLE001 - ошибка данных не должна ронять UI
        return None


def compile_action(row: Any, current_quest_id: str = "") -> Any:
    """Создаёт модель действия из строки графа."""
    if row is None:
        return None
    if not isinstance(row, dict):
        row = action_to_dict(row)
    row = dict(row)
    kind = str(row.pop("type", "") or "")
    extras = dict(row.pop("model_extra", None) or {})
    cls = _ACTION_CLASSES.get(kind)
    if cls is None:
        return None
    if kind == "spawn_squad":
        row["mode"] = row.get("mode") or "warfare"
    if kind in ("give_task", "complete_task"):
        row["task_id"] = str(row.get("task_id") or current_quest_id)
    payload = {key: value for key, value in row.items() if value is not None}
    payload.update(extras)
    try:
        return cls(**payload)
    except Exception:  # noqa: BLE001
        return None


def _compile_conditions(rows: Any) -> list[Any]:
    """Компилирует список условий, отбрасывая невалидные строки."""
    result: list[Any] = []
    for row in rows or []:
        condition = compile_condition(row)
        if condition is not None:
            result.append(condition)
    return result


def _compile_actions(rows: Any, quest_id: str) -> list[Any]:
    """Компилирует список действий, отбрасывая невалидные строки."""
    result: list[Any] = []
    for row in rows or []:
        action = compile_action(row, quest_id)
        if action is not None:
            result.append(action)
    return result


def _compile_descr_variants(rows: Any) -> list[DescrVariant]:
    """Компилирует варианты описания."""
    result: list[DescrVariant] = []
    for row in rows or []:
        if isinstance(row, DescrVariant):
            result.append(row)
            continue
        if not isinstance(row, dict):
            continue
        data = dict(row)
        extras = dict(data.pop("model_extra", None) or {})
        try:
            result.append(
                DescrVariant(
                    when=_compile_conditions(data.get("when")),
                    text_ru=str(data.get("text_ru") or ""),
                    text_en=str(
                        data.get("text_en") or data.get("text_ru") or ""
                    ),
                    **extras,
                )
            )
        except Exception:  # noqa: BLE001
            continue
    return result


def _compile_target_variants(rows: Any) -> list[TargetVariant]:
    """Компилирует варианты цели."""
    result: list[TargetVariant] = []
    for row in rows or []:
        if isinstance(row, TargetVariant):
            result.append(row)
            continue
        if not isinstance(row, dict):
            continue
        data = dict(row)
        extras = dict(data.pop("model_extra", None) or {})
        try:
            result.append(
                TargetVariant(
                    when=_compile_conditions(data.get("when")),
                    value=str(data.get("value") or ""),
                    **extras,
                )
            )
        except Exception:  # noqa: BLE001
            continue
    return result


def _compile_warfare_capture(raw: Any) -> WarfareCapture | None:
    """Компилирует блок захвата смарта."""
    if isinstance(raw, WarfareCapture):
        return raw
    if not isinstance(raw, dict) or not raw:
        return None
    data = dict(raw)
    extras = dict(data.pop("model_extra", None) or {})
    try:
        return WarfareCapture(
            smart_alias=str(data.get("smart_alias") or ""),
            enemy_squad_alias=str(data.get("enemy_squad_alias") or ""),
            ally_squad_alias=data.get("ally_squad_alias") or None,
            ally_count=_int(data.get("ally_count"), 0),
            **extras,
        )
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# Компиляция этапов
# ---------------------------------------------------------------------------


def _stage_has_next(graph: dict[str, Any], node_id: str) -> bool:
    """Проверяет наличие исходящего перехода этапа."""
    stage_ids = {
        node["id"]
        for node in graph.get("nodes") or []
        if node["type"] == NODE_STAGE
    }
    return any(
        link.get("from") == node_id
        and link.get("to") in stage_ids
        and link.get("from_pin") in (PIN_OUT_NEXT, PIN_OUT_STAGES)
        for link in graph.get("links") or []
    )


def _validate_action_order(
    graph: dict[str, Any], node_id: str, actions: list[Any]
) -> None:
    """Проверяет порядок ClearSmart/SpawnNpcItem относительно SpawnSquad."""
    spawn_index = next(
        (
            index
            for index, action in enumerate(actions)
            if isinstance(action, SpawnSquad)
        ),
        None,
    )
    for index, action in enumerate(actions):
        if isinstance(action, ClearSmart) and spawn_index is not None:
            if index > spawn_index:
                _add_issue(
                    graph,
                    "GRAPH-CLEAR-001",
                    "warning",
                    node_id,
                    "ClearSmart стоит после SpawnSquad и удалит новый отряд.",
                    "Перенесите ClearSmart перед SpawnSquad.",
                )
        if isinstance(action, SpawnNpcItem):
            if spawn_index is not None and index < spawn_index:
                _add_issue(
                    graph,
                    "GRAPH-SPAWNITEM-001",
                    "error",
                    node_id,
                    "SpawnNpcItem выполняется до SpawnSquad.",
                    "Сначала создайте отряд, затем кладите предмет в инвентарь.",
                )


def _compile_stage(
    quest_id: str,
    index: int,
    node: dict[str, Any],
    graph: dict[str, Any],
    has_next: bool | None = None,
) -> tuple[Stage, dict[str, Any] | None]:
    """Компилирует один узел этапа без потери полей модели."""
    data = node.get("data") or {}
    if has_next is None:
        has_next = _stage_has_next(graph, str(node.get("id") or ""))
    descr_ru = str(data.get("descr_ru") or "").strip()
    descr_en = str(data.get("descr_en") or "").strip()
    title_ru = str(data.get("title_ru") or "").strip()
    title_en = str(data.get("title_en") or "").strip()
    if not title_ru:
        title_ru = descr_ru.splitlines()[0].strip() if descr_ru else ""
    if not title_ru:
        title_ru = f"Этап {index}"
    if not title_en:
        title_en = title_ru
    if not descr_en:
        descr_en = descr_ru
    target = str(data.get("target_alias") or data.get("target") or "").strip()
    msg_ru = data.get("msg_complete_ru")
    if msg_ru is None:
        msg_ru = data.get("msg_ru") or None
    msg_en = data.get("msg_complete_en")
    if msg_en is None and msg_ru:
        msg_en = msg_ru
    on_start_actions = _compile_actions(
        data.get("on_start_actions"), quest_id
    )
    if not on_start_actions:
        legacy_on_start = str(data.get("on_start") or "none")
        if legacy_on_start == "spawn_squad":
            on_start_actions = [
                SpawnSquad(
                    squad_alias=str(data.get("on_start_squad") or ""),
                    smart_alias=str(
                        data.get("on_start_smart") or target
                    ),
                )
            ]
        elif legacy_on_start == "clear_smart":
            on_start_actions = [
                ClearSmart(
                    smart_alias=str(data.get("on_start_smart") or target)
                )
            ]
        elif legacy_on_start == "give_item":
            on_start_actions = [
                GiveItem(
                    item_alias=str(data.get("on_start_item") or ""), count=1
                )
            ]
        elif legacy_on_start == "give_info" and data.get("on_start_info"):
            on_start_actions = [
                GiveInfo(info=str(data["on_start_info"]))
            ]
    complete = _compile_conditions(data.get("complete"))
    fail = _compile_conditions(data.get("fail"))
    if not complete:
        legacy_condition = str(data.get("condition") or "none")
        if legacy_condition == "has_info" and data.get("condition_info"):
            complete = [HasInfo(info=str(data["condition_info"]))]
        elif legacy_condition == "has_item" and data.get("condition_item"):
            complete = [
                HasItem(item_alias=str(data["condition_item"]), count=1)
            ]
        elif legacy_condition == "has_money":
            complete = [
                HasMoney(amount=_int(data.get("condition_money"), 0))
            ]
        elif legacy_condition == "smart_owner":
            complete = [
                SmartOwner(
                    smart_alias=str(data.get("condition_smart") or target),
                    faction="stalker",
                )
            ]
    target_squad_id = data.get("target_squad_id") or None
    if not target_squad_id and str(data.get("condition") or "") == "clear_target":
        target_squad_id = target or None
    extras = dict(data.get("model_extra") or {})
    capture = _compile_warfare_capture(data.get("warfare_capture"))
    _validate_action_order(graph, str(node.get("id") or ""), on_start_actions)
    if capture is not None and any(
        isinstance(action, ClearSmart)
        or (isinstance(action, SpawnSquad) and action.mode != "warfare")
        for action in on_start_actions
    ):
        _add_issue(
            graph,
            "GRAPH-MODE-001",
            "error",
            str(node.get("id") or ""),
            "WarfareCapture конфликтует со Story-спавном или ClearSmart.",
            "В Warfare используйте SpawnSquad(mode='warfare')/SetTarget.",
        )
    stage = Stage(
        id=index,
        title_ru=title_ru,
        title_en=title_en,
        descr_ru=descr_ru,
        descr_en=descr_en,
        msg_complete_ru=str(msg_ru).strip() if msg_ru else None,
        msg_complete_en=str(msg_en).strip() if msg_en else None,
        descr_variants=_compile_descr_variants(data.get("descr_variants")),
        target_alias=target,
        target_variants=_compile_target_variants(data.get("target_variants")),
        target_squad_id=target_squad_id,
        on_start_actions=on_start_actions,
        warfare_capture=capture,
        **extras,
    )
    if has_next and not complete and not fail:
        _add_issue(
            graph,
            "GRAPH-TRANSITION-001",
            "error",
            str(node.get("id") or ""),
            "У этапа есть переход, но не заданы условия complete/fail.",
            "Добавьте условие перехода или уберите связь out_next.",
        )
    transfer: dict[str, Any] | None = None
    if complete or fail:
        transfer = {}
        if complete:
            transfer["complete"] = complete
        if fail:
            transfer["fail"] = fail
    return stage, transfer


# ---------------------------------------------------------------------------
# Компиляция диалогов
# ---------------------------------------------------------------------------


def _dialog_id(quest_id: str, role: str) -> str:
    """Возвращает ID диалога для роли."""
    return f"{quest_id}_{_DIALOG_SUFFIX.get(role, 'talk')}"


def _phrase_condition(condition: str, data: dict[str, Any]) -> Any:
    """Создаёт условие показа реплики игрока (legacy-поля)."""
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


def _phrase_action(action: str, data: dict[str, Any], quest_id: str) -> Any:
    """Создаёт действие реплики NPC (legacy-поля)."""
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


def _reachable_phrase_ids(
    start_id: str | None,
    phrase_ids: set[str],
    links: list[dict[str, Any]],
) -> list[str]:
    """BFS по ``out_next`` от стартовой реплики."""
    ordered: list[str] = []
    if not start_id or start_id not in phrase_ids:
        return ordered
    queue = [start_id]
    seen: set[str] = set()
    while queue:
        current = queue.pop(0)
        if current in seen or current not in phrase_ids:
            continue
        seen.add(current)
        ordered.append(current)
        for target in _link_children(current, links, (PIN_OUT_NEXT,)):
            if target in phrase_ids and target not in seen:
                queue.append(target)
    return ordered


def _phrase_group_starts(
    group: list[dict[str, Any]], links: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Определяет стартовые реплики группы без входящих связей."""
    group_ids = {node["id"] for node in group}
    incoming = {
        link["to"]
        for link in links
        if link.get("from") in group_ids
        and link.get("to") in group_ids
        and link.get("from_pin") == PIN_OUT_NEXT
    }
    starts = [node for node in group if node["id"] not in incoming]
    starts.sort(
        key=lambda node: (
            0
            if str((node.get("data") or {}).get("speaker") or "npc")
            == "actor"
            else 1
        )
    )
    return starts or list(group[:1])


def _compile_phrase_models(
    quest_id: str,
    nodes: list[dict[str, Any]],
    links: list[dict[str, Any]],
    start_id: str | None,
    graph: dict[str, Any],
) -> dict[int, Phrase]:
    """BFS-компиляция группы реплик в карту ``Phrase``."""
    phrase_ids = {node["id"] for node in nodes}
    by_id = {node["id"]: node for node in nodes}
    ordered_ids = _reachable_phrase_ids(start_id, phrase_ids, links)
    explicit: list[tuple[int, str]] = []
    for node in nodes:
        value = (node.get("data") or {}).get("phrase_id")
        if value is None or str(value).strip() == "":
            explicit = []
            break
        explicit.append((_int(value, -1), node["id"]))
    if (
        explicit
        and len({value for value, _ in explicit}) == len(nodes)
        and all(value >= 0 for value, _ in explicit)
    ):
        ordered_ids = [
            node_id for _value, node_id in sorted(explicit, key=lambda item: item[0])
        ]
    else:
        for node in nodes:
            if node["id"] not in ordered_ids:
                ordered_ids.append(node["id"])
    if not ordered_ids:
        return {}
    id_by_node = {
        node_id: index for index, node_id in enumerate(ordered_ids)
    }
    phrases: dict[int, Phrase] = {}
    for node_id in ordered_ids:
        node = by_id[node_id]
        phrase_id = id_by_node[node_id]
        data = node.get("data") or {}
        speaker = str(data.get("speaker") or "npc")
        if phrase_id == 0 and speaker != "actor":
            _add_issue(
                graph,
                "GRAPH-PARITY-000",
                "error",
                node_id,
                "Стартовая реплика id=0 обязана быть репликой актора.",
                "Сделайте первую реплику диалога репликой игрока.",
            )
        expected = "actor" if phrase_id % 2 == 0 else "npc"
        if phrase_id > 0 and speaker != expected:
            _add_issue(
                graph,
                "GRAPH-PARITY-001",
                "error",
                node_id,
                "Нарушено чередование реплик актор/NPC.",
                "Чётные реплики — актор, нечётные — NPC.",
            )
        preconditions = _compile_conditions(data.get("preconditions"))
        actions = _compile_actions(data.get("actions"), quest_id)
        if not preconditions and str(data.get("condition") or "none") != "none":
            condition = _phrase_condition(
                str(data.get("condition") or "none"), data
            )
            if condition is not None:
                preconditions = [condition]
        if not actions and str(data.get("action") or "none") != "none":
            action = _phrase_action(
                str(data.get("action") or "none"), data, quest_id
            )
            if action is not None:
                actions = [action]
        _validate_action_order(graph, node_id, actions)
        if data.get("npc_id") and not data.get("npc_location"):
            _add_issue(
                graph,
                "GRAPH-NPC-001",
                "error",
                node_id,
                "Для NPC задан npc_id без npc_location.",
                "Укажите локацию NPC для выбора character_desc.",
            )
        text_ru = str(data.get("text_ru") or "")
        text_en = str(data.get("text_en") or "")
        if not text_en:
            text_en = text_ru
        next_ids = [
            id_by_node[target]
            for target in _link_children(
                node_id, links, (PIN_OUT_NEXT,)
            )
            if target in id_by_node and id_by_node[target] != phrase_id
        ]
        extras = dict(data.get("model_extra") or {})
        phrases[phrase_id] = Phrase(
            id=phrase_id,
            text_ru=text_ru,
            text_en=text_en,
            next_phrases=list(dict.fromkeys(next_ids)),
            preconditions=preconditions,
            actions=actions,
            **extras,
        )
    return phrases


def _compile_dialog_node(
    quest_id: str,
    node: dict[str, Any],
    phrases: dict[int, Phrase],
    graph: dict[str, Any],
    free: bool = False,
) -> Dialog | None:
    """Собирает :class:`Dialog` из узла диалога и его реплик."""
    if not phrases:
        return None
    data = node.get("data") or {}
    dialog_id = str(data.get("id") or node.get("id") or "").strip()
    if not dialog_id:
        return None
    extras = dict(data.get("model_extra") or {})
    try:
        return Dialog(
            id=dialog_id,
            npc_alias=str(data.get("npc_alias") or ""),
            npc_id=data.get("npc_id") or None,
            npc_location=data.get("npc_location") or None,
            task_id=None if free else (data.get("task_id") or quest_id),
            role="" if free else (data.get("role") or None),
            preconditions=_compile_conditions(data.get("preconditions")),
            phrases=phrases,
            **extras,
        )
    except Exception as exc:  # noqa: BLE001
        _add_issue(
            graph,
            "GRAPH-DIALOG-001",
            "error",
            str(node.get("id") or ""),
            f"Диалог не скомпилирован: {exc}",
            "Проверьте id, фразы и связи out_start/out_next.",
        )
        return None


def _compile_dialogs(
    quest_id: str,
    graph: dict[str, Any],
    giver_npc: Any = "",
) -> dict[str, Dialog]:
    """Компилирует все обычные диалоги квеста."""
    return _compile_dialog_nodes(
        quest_id, graph, giver_npc, free=False
    )


def _compile_free_dialogs(
    quest_id: str,
    graph: dict[str, Any],
    giver_npc: Any = "",
) -> dict[str, Dialog]:
    """Компилирует свободные диалоги (``task_id=None``)."""
    return _compile_dialog_nodes(
        quest_id, graph, giver_npc, free=True
    )


def _compile_dialog_nodes(
    quest_id: str,
    graph: dict[str, Any],
    giver_npc: Any = "",
    free: bool = False,
) -> dict[str, Dialog]:
    """Общая компиляция обычных/свободных диалогов."""
    nodes = list(graph.get("nodes") or [])
    links = list(graph.get("links") or [])
    by_id = {node["id"]: node for node in nodes}
    phrase_nodes = [node for node in nodes if node["type"] == NODE_PHRASE]
    phrase_ids = {node["id"] for node in phrase_nodes}
    dialog_kind = NODE_FREE_DIALOG if free else NODE_DIALOG
    dialog_nodes = [node for node in nodes if node["type"] == dialog_kind]
    result: dict[str, Dialog] = {}
    assigned: set[str] = set()

    for node in dialog_nodes:
        starts = [
            target
            for target in _link_children(node["id"], links, (PIN_OUT_START,))
            if target in phrase_ids
        ]
        dialog_identifier = str((node.get("data") or {}).get("id") or "")
        group: list[dict[str, Any]] = []
        for start in starts:
            for phrase_id in _reachable_phrase_ids(start, phrase_ids, links):
                phrase = by_id.get(phrase_id)
                if phrase is not None and phrase not in group:
                    group.append(phrase)
        for phrase in phrase_nodes:
            data = phrase.get("data") or {}
            if str(data.get("dialog_id") or "") == dialog_identifier:
                if phrase not in group:
                    group.append(phrase)
        if len(dialog_nodes) == 1:
            for phrase in phrase_nodes:
                if phrase not in group and phrase["id"] not in assigned:
                    group.append(phrase)
        assigned.update(phrase["id"] for phrase in group)
        if not group:
            continue
        start_id = starts[0] if starts else _phrase_group_starts(
            group, links
        )[0]["id"]
        phrases = _compile_phrase_models(
            quest_id, group, links, start_id, graph
        )
        dialog = _compile_dialog_node(
            quest_id, node, phrases, graph, free=free
        )
        if dialog is not None:
            result[dialog.id] = dialog

    if free:
        return result

    unassigned = [
        node for node in phrase_nodes if node["id"] not in assigned
    ]
    if not unassigned:
        return result
    groups: dict[str, list[dict[str, Any]]] = {}
    for node in unassigned:
        data = node.get("data") or {}
        dialog_identifier = str(
            data.get("dialog_id")
            or data.get("dialog")
            or _dialog_id(quest_id, ROLE_TAKE)
        )
        groups.setdefault(dialog_identifier, []).append(node)
    for dialog_identifier, group in groups.items():
        start = _phrase_group_starts(group, links)[0]["id"]
        phrases = _compile_phrase_models(
            quest_id, group, links, start, graph
        )
        role = str(
            (group[0].get("data") or {}).get("dialog_role")
            or (group[0].get("data") or {}).get("role")
            or (
                ROLE_TURNIN
                if dialog_identifier.endswith("_turnin")
                else ROLE_TAKE
            )
        )
        npc_alias = str(giver_npc or "")
        for node in group:
            data = node.get("data") or {}
            if str(data.get("speaker") or "") == "npc" and data.get("npc"):
                npc_alias = str(data["npc"])
                break
        try:
            result[dialog_identifier] = Dialog(
                id=dialog_identifier,
                npc_alias=npc_alias,
                task_id=quest_id,
                role=role,
                phrases=phrases,
            )
        except Exception as exc:  # noqa: BLE001
            _add_issue(
                graph,
                "GRAPH-DIALOG-001",
                "error",
                group[0]["id"],
                f"Диалог не скомпилирован: {exc}",
                "Проверьте стартовую реплику id=0.",
            )
    return result


def _compile_phrases(
    quest_id: str,
    graph: dict[str, Any],
    giver_npc: str = "",
) -> dict[str, Dialog]:
    """Совместимый псевдоним :func:`_compile_dialogs`."""
    return _compile_dialogs(quest_id, graph, giver_npc)


# ---------------------------------------------------------------------------
# Condlist и Quest
# ---------------------------------------------------------------------------


def _compile_condlists(
    quest_id: str,
    graph: dict[str, Any],
) -> list[QuestCondlist]:
    """Компилирует ``QuestCondlist`` в порядке связей ``out_rules``."""
    nodes = list(graph.get("nodes") or [])
    by_id = {node["id"]: node for node in nodes}
    root = next(
        (node for node in nodes if node["type"] == NODE_QUEST_ROOT), None
    )
    ordered: list[dict[str, Any]] = []
    if root is not None:
        for target in _link_children(
            root["id"], list(graph.get("links") or []), (PIN_OUT_RULES,)
        ):
            node = by_id.get(target)
            if node is not None and node["type"] == NODE_COND_LIST:
                ordered.append(node)
    if not ordered:
        ordered = [
            node for node in nodes if node["type"] == NODE_COND_LIST
        ]
    result: list[QuestCondlist] = []
    for node in ordered:
        data = node.get("data") or {}
        conditions = _compile_conditions(data.get("when"))
        if not conditions:
            continue
        if any(
            not isinstance(item, (HasInfo, DontHasInfo, HasItem))
            for item in conditions
        ):
            _add_issue(
                graph,
                "GRAPH-CONDLIST-001",
                "error",
                node["id"],
                "Condlist поддерживает только HasInfo/DontHasInfo/HasItem.",
                "Перенесите остальные условия в transfer_conditions.",
            )
            continue
        result.append(
            QuestCondlist(
                when=conditions,
                result=str(data.get("result") or "complete"),
            )
        )
    return result


def compile_quest_graph(
    quest_id: str,
    graph: dict[str, Any],
    base_quest: Quest | None = None,
) -> tuple[Quest, dict[str, Dialog]]:
    """Детерминированно компилирует граф в ``Quest`` и диалоги."""
    normalized = normalize_graph(graph)
    nodes = normalized["nodes"]
    root = next(
        (node for node in nodes if node["type"] == NODE_QUEST_ROOT),
        root_node(),
    )
    root_data = root.get("data") or {}
    ordered = _stage_order(normalized)
    if not ordered:
        fallback = stage_node("stage_default")
        ordered = [fallback]
    stages: dict[int, Stage] = {}
    transfer_conditions: dict[int, dict[str, list[Any]]] = {}
    for index, node in enumerate(ordered):
        stage, transfer = _compile_stage(
            quest_id, index, node, normalized
        )
        stages[index] = stage
        if transfer:
            transfer_conditions[index] = transfer

    giver = str(
        root_data.get("giver_npc_id")
        or root_data.get("npc_id")
        or root_data.get("giver_npc")
        or ""
    ).strip()
    dialogs = _compile_dialogs(quest_id, normalized, giver)
    dialog_ids = list(dialogs)
    dialog_id_value = str(
        root_data.get("dialog_id") or ""
    ).strip()
    if dialog_id_value not in dialogs:
        take_id = _dialog_id(quest_id, ROLE_TAKE)
        dialog_id_value = (
            take_id if take_id in dialogs else (dialog_ids[0] if dialog_ids else None)
        )

    condlists = _compile_condlists(quest_id, normalized)
    base_payload: dict[str, Any] = {}
    if base_quest is not None:
        base_payload = base_quest.model_dump(mode="python")
        for key in ("id", "stages", "dialog_id", "dialog_ids"):
            base_payload.pop(key, None)
        base_payload.pop("transfer_conditions", None)
        base_payload.pop("extra_condlists", None)
    root_payload = {
        key: value
        for key, value in root_data.items()
        if key in Quest.model_fields
    }
    root_payload.update(root_data.get("model_extra") or {})
    payload: dict[str, Any] = {}
    payload.update(base_payload)
    payload.update(root_payload)
    payload.update(
        {
            "id": quest_id,
            "stages": {
                index: stage.model_dump() for index, stage in stages.items()
            },
            "transfer_conditions": transfer_conditions,
            "dialog_id": dialog_id_value,
            "dialog_ids": dialog_ids,
            "extra_condlists": [item.model_dump() for item in condlists],
        }
    )
    if not condlists and base_quest is not None and not any(
        node["type"] == NODE_COND_LIST for node in nodes
    ):
        payload["extra_condlists"] = [
            item.model_dump() for item in base_quest.extra_condlists
        ]
    if not payload.get("giver_npc_id") and giver:
        payload["giver_npc_id"] = giver
    if not payload.get("npc_id") and giver:
        payload["npc_id"] = giver
    try:
        quest = Quest.model_validate(payload)
    except Exception as exc:  # noqa: BLE001 - ошибки не должны ронять UI
        _add_issue(
            normalized,
            "GRAPH-QUEST-001",
            "error",
            root["id"],
            f"Квест не скомпилирован: {exc}",
            "Проверьте поля корневого блока и этапы.",
        )
        if base_quest is not None:
            quest = base_quest
        else:
            fallback_stage = Stage(id=0, title_ru="Этап 1", title_en="Stage 1")
            quest = Quest(id=quest_id, stages={0: fallback_stage})
    if root_data.get("npc_id") and not root_data.get("npc_location"):
        _add_issue(
            normalized,
            "GRAPH-NPC-001",
            "error",
            root["id"],
            "Для квестодателя задан npc_id без npc_location.",
            "Укажите локацию квестодателя.",
        )
    story_ids: dict[str, str] = {}
    for node in nodes:
        if node["type"] not in (NODE_NPC_CARD, NODE_SQUAD_CARD):
            continue
        story_id = str((node.get("data") or {}).get("story_id") or "")
        if not story_id:
            continue
        if story_id in story_ids:
            _add_issue(
                normalized,
                "GRAPH-STORY-001",
                "error",
                node["id"],
                f"story_id '{story_id}' дублируется.",
                "Сделайте story_id уникальным для NPC/отряда.",
            )
        story_ids[story_id] = node["id"]
    reward_money = _int(root_data.get("reward_money"), 0)
    reward_item = str(root_data.get("reward_item_alias") or "").strip()
    if not reward_money and not reward_item:
        for dialog in dialogs.values():
            for phrase in dialog.phrases.values():
                kinds = {action.type for action in phrase.actions}
                if "complete_task" in kinds and kinds & {
                    "give_money",
                    "give_item",
                }:
                    _add_issue(
                        normalized,
                        "GRAPH-REWARD-001",
                        "warning",
                        root["id"],
                        "Награда в реплике может потеряться после CompleteTask.",
                        "Перенесите награду в reward_money/reward_item_alias.",
                    )
                    break
    issues = list(normalized.get("issues") or [])
    if issues:
        graph["issues"] = issues
    else:
        graph.pop("issues", None)
    return quest, dialogs


# ---------------------------------------------------------------------------
# Применение к проекту
# ---------------------------------------------------------------------------


def apply_graph_to_project(
    project: ModProject,
    quest_id: str,
    graph: dict[str, Any],
) -> Quest:
    """Пересобирает квест и его диалоги, не трогая свободные диалоги."""
    if quest_id not in project.quests:
        raise ValueError(f"Квест '{quest_id}' не найден.")
    base_quest = project.quests[quest_id]
    quest, dialogs = compile_quest_graph(quest_id, graph, base_quest)
    project.quests[quest_id] = quest
    for key in [
        key
        for key, dialog in project.dialogs.items()
        if dialog.task_id == quest_id
    ]:
        del project.dialogs[key]
    project.dialogs.update(dialogs)
    free_dialogs = _compile_free_dialogs(quest_id, normalize_graph(graph))
    for dialog in free_dialogs.values():
        existing = project.dialogs.get(dialog.id)
        if existing is not None and existing.task_id is None:
            project.dialogs[dialog.id] = dialog
    return quest


def graph_issues(graph: dict[str, Any]) -> list[GraphIssue]:
    """Возвращает замечания графа, выполняя безопасную компиляцию."""
    working = normalize_graph(graph)
    _stage_order(working)
    _compile_dialogs("__graph_validation__", working)
    _compile_condlists("__graph_validation__", working)
    return list(working.get("issues") or [])
