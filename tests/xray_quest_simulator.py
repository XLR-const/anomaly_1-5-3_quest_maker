"""Минимальный эмулятор квестовой логики X-Ray для собранной gamedata.

Симулятор не заменяет игру и не исполняет Lua. Он разбирает те же
декларативные артефакты, которые создаёт ``aqm.compiler.builder``:

* ``character_desc_*.xml`` — привязка диалогов к NPC;
* ``dialogs_*.xml`` — реплики, поршни и ссылки на Lua-эффекты;
* ``tm_*.ltx`` — секции задач;
* ``*_quests.script`` — таблица ``QUESTS``, стадии, условия и эффекты.

Этого достаточно, чтобы виртуально пройти цепочку: выдать задачу,
переключить этапы, проверить инвентарь/поршни и сдать квест.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

FORBIDDEN_LUABIND = "actor ~= db.actor"


@dataclass
class PhraseSpec:
    """Одна реплика диалога из XML."""

    id: int
    next_ids: list[int] = field(default_factory=list)
    precondition: str = ""
    conditions: list[dict[str, Any]] = field(default_factory=list)
    events: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class DialogSpec:
    """Диалог из XML: условия показа, реплики и привязка к NPC."""

    id: str
    precondition: str = ""
    conditions: list[dict[str, Any]] = field(default_factory=list)
    phrases: dict[int, PhraseSpec] = field(default_factory=dict)
    npc_ids: set[str] = field(default_factory=set)

    @property
    def root_ids(self) -> list[int]:
        """Реплики, на которые нет ссылок ``next``."""
        referenced = {
            child
            for phrase in self.phrases.values()
            for child in phrase.next_ids
        }
        return sorted(pid for pid in self.phrases if pid not in referenced)


def _strip_dialog_prefix(value: str) -> str:
    """Убирает префикс ``dialogs.`` из имени Lua-функции."""
    text = (value or "").strip()
    return text.split(".", 1)[1] if text.startswith("dialogs.") else text


def _scalar(text: str, key: str) -> Any:
    """Читает скалярное поле Lua/LTX-подобного текста."""
    pattern = (
        rf"\b{re.escape(key)}\s*=\s*"
        r'(?:"([^"]*)"|([-\d.]+)|(true|false))'
    )
    match = re.search(pattern, text)
    if match is None:
        return None
    if match.group(1) is not None:
        return match.group(1)
    if match.group(2) is not None:
        value = match.group(2)
        return float(value) if "." in value else int(value)
    return match.group(3) == "true"


def _brace_block(text: str, open_index: int) -> str:
    """Возвращает содержимое сбалансированной фигурной скобки."""
    depth = 0
    for index in range(open_index, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[open_index + 1 : index]
    return text[open_index + 1 :]


def _block_after(text: str, key: str, start: int = 0) -> str:
    """Находит ``key = { ... }`` и возвращает содержимое скобок."""
    match = re.search(
        rf"\b{re.escape(key)}\s*=\s*\{{", text[start:]
    )
    if match is None:
        return ""
    open_index = start + match.end() - 1
    return _brace_block(text, open_index)


def _parse_specs(block: str) -> list[dict[str, Any]]:
    """Разбирает список таблиц вида ``{ kind = "...", ... }``."""
    specs: list[dict[str, Any]] = []
    cleaned = re.sub(r"--[^\n]*", "", block)
    kind_matches = list(re.finditer(r'kind\s*=\s*"([^"]+)"', cleaned))
    for index, match in enumerate(kind_matches):
        end = (
            kind_matches[index + 1].start()
            if index + 1 < len(kind_matches)
            else len(cleaned)
        )
        segment = cleaned[match.start() : end]
        spec: dict[str, Any] = {"kind": match.group(1)}
        for field in re.finditer(
            r'(\w+)\s*=\s*(?:"([^"]*)"|([-\d.]+)|(true|false))',
            segment[match.end() - match.start() :],
        ):
            name = field.group(1)
            if name == "kind":
                continue
            if field.group(2) is not None:
                spec[name] = field.group(2)
            elif field.group(3) is not None:
                value = field.group(3)
                spec[name] = float(value) if "." in value else int(value)
            else:
                spec[name] = field.group(4) == "true"
        specs.append(spec)
    return specs


def _parse_string_list(block: str) -> list[str]:
    """Собирает строки из Lua-списка."""
    return re.findall(r'"([^"]*)"', block)


class XRayQuestSimulator:
    """Виртуальный проигрыватель собранной ``gamedata``."""

    def __init__(self, gamedata_dir: str | Path) -> None:
        self.gamedata_dir = Path(gamedata_dir)
        if not self.gamedata_dir.is_dir():
            raise FileNotFoundError(self.gamedata_dir)
        self.portions: set[str] = set()
        self.items: dict[str, int] = {}
        self.money: int = 0
        self.active: dict[str, int] = {}
        self.completed: set[str] = set()
        self.quests: dict[str, dict[str, Any]] = {}
        self.tasks_ltx: dict[str, dict[str, str]] = {}
        self.npc_dialogs: dict[str, list[str]] = {}
        self.start_dialogs: dict[str, str] = {}
        self.dialogs: dict[str, DialogSpec] = {}
        self._current: dict[str, list[int]] = {}
        self._functions: dict[str, str] = {}
        self.script_text = ""

        self._parse_character_desc()
        self._parse_dialogs()
        self._parse_task_ltx()
        self._parse_script()

    # ------------------------------------------------------------------
    # Загрузка артефактов
    # ------------------------------------------------------------------

    def _xml_files(self, pattern: str) -> list[Path]:
        """Ищет XML по относительному шаблону внутри gamedata."""
        return sorted(self.gamedata_dir.glob(f"configs/**/{pattern}"))

    def _parse_character_desc(self) -> None:
        """Читает привязку ``actor_dialog`` к профилям NPC."""
        for path in self._xml_files("character_desc_*.xml"):
            root = ET.parse(path).getroot()
            for character in root.iter("specific_character"):
                npc_id = (character.get("id") or "").strip()
                if not npc_id:
                    continue
                dialogs = [
                    (element.text or "").strip()
                    for element in character.findall("actor_dialog")
                    if (element.text or "").strip()
                ]
                self.npc_dialogs[npc_id] = dialogs
                self.start_dialogs[npc_id] = (
                    character.findtext("start_dialog") or ""
                ).strip()

    def _parse_dialogs(self) -> None:
        """Читает диалоги, реплики, поршни и Lua-эффекты."""
        for path in self._xml_files("dialogs_*.xml"):
            root = ET.parse(path).getroot()
            for element in root.iter("dialog"):
                dialog_id = (element.get("id") or "").strip()
                if not dialog_id:
                    continue
                spec = DialogSpec(
                    id=dialog_id,
                    precondition=_strip_dialog_prefix(
                        (element.findtext("precondition") or "")
                    ),
                )
                for tag in ("has_info", "dont_has_info"):
                    for item in element.findall(tag):
                        spec.conditions.append(
                            {"kind": tag, "info": (item.text or "").strip()}
                        )

                phrase_list = element.find("phrase_list")
                if phrase_list is None:
                    continue
                for phrase in phrase_list.findall("phrase"):
                    try:
                        phrase_id = int(phrase.get("id") or "")
                    except ValueError:
                        continue
                    phrase_spec = PhraseSpec(
                        id=phrase_id,
                        next_ids=[
                            int(value.text)
                            for value in phrase.findall("next")
                            if (value.text or "").strip().isdigit()
                        ],
                        precondition=_strip_dialog_prefix(
                            (phrase.findtext("precondition") or "")
                        ),
                    )
                    for tag in ("has_info", "dont_has_info"):
                        for item in phrase.findall(tag):
                            phrase_spec.conditions.append(
                                {
                                    "kind": tag,
                                    "info": (item.text or "").strip(),
                                }
                            )
                    for child in phrase:
                        tag = child.tag
                        value = (child.text or "").strip()
                        if tag in {"give_info", "remove_info"}:
                            phrase_spec.events.append((tag, value))
                        elif tag == "action":
                            phrase_spec.events.append(
                                ("action", _strip_dialog_prefix(value))
                            )
                    spec.phrases[phrase_id] = phrase_spec
                self.dialogs[dialog_id] = spec

        for npc_id, dialog_ids in self.npc_dialogs.items():
            for dialog_id in dialog_ids:
                if dialog_id in self.dialogs:
                    self.dialogs[dialog_id].npc_ids.add(npc_id)

    def _parse_task_ltx(self) -> None:
        """Читает секции ``tm_*.ltx``."""
        for path in sorted(self.gamedata_dir.glob("configs/misc/task/tm_*.ltx")):
            current: str | None = None
            for raw in path.read_text(encoding="cp1251").splitlines():
                line = raw.strip()
                if not line or line.startswith(";"):
                    continue
                if line.startswith("[") and line.endswith("]"):
                    current = line[1:-1].strip()
                    self.tasks_ltx.setdefault(current, {})
                    continue
                if current and "=" in line:
                    key, value = line.split("=", 1)
                    self.tasks_ltx[current][key.strip()] = value.strip()

    def _parse_script(self) -> None:
        """Читает таблицу ``QUESTS`` и индексирует Lua-функции."""
        paths = sorted(self.gamedata_dir.glob("scripts/*_quests.script"))
        if not paths:
            raise FileNotFoundError("scripts/*_quests.script")
        self.script_text = "\n".join(
            path.read_text(encoding="cp1251") for path in paths
        )
        for match in re.finditer(
            r"(?m)^local function\s+([A-Za-z_]\w*)\s*\([^)]*\)\s*$",
            self.script_text,
        ):
            name = match.group(1)
            body = self._function_body(name)
            if body:
                self._functions[name] = body

        quests_start = self.script_text.find("local QUESTS = {")
        if quests_start < 0:
            return
        quests_body = _brace_block(
            self.script_text, self.script_text.find("{", quests_start)
        )
        for match in re.finditer(r"(?m)^\t([A-Za-z_]\w*)\s*=\s*\{", quests_body):
            quest_id = match.group(1)
            open_index = quests_body.find("{", match.start())
            body = _brace_block(quests_body, open_index)
            self.quests[quest_id] = self._parse_quest_body(quest_id, body)

    def _parse_quest_body(
        self, quest_id: str, body: str
    ) -> dict[str, Any]:
        """Разбирает одну запись таблицы ``QUESTS``."""
        stages_index = body.find("stages = {")
        header = body[:stages_index] if stages_index >= 0 else body
        quest: dict[str, Any] = {
            "id": quest_id,
            "taken_info": _scalar(header, "taken_info") or "",
            "complete_info": _scalar(header, "complete_info") or "",
            "done_info": _scalar(header, "done_info") or "",
            "available_info": _scalar(header, "available_info") or "",
            "return_stage": _scalar(header, "return_stage"),
            "complete_stage": _scalar(header, "complete_stage"),
            "last_stage": _scalar(header, "last_stage") or 0,
            "money": _scalar(header, "money") or 0,
            "item": _scalar(header, "item") or "",
            "item_count": _scalar(header, "item_count") or 1,
            "turnin_dialog": bool(_scalar(header, "turnin_dialog")),
            "dialog_ids": _parse_string_list(
                _block_after(body, "dialog_ids")
            ),
            "init_actions": _parse_specs(
                _block_after(body, "init_actions")
            ),
            "complete_actions": _parse_specs(
                _block_after(body, "complete_actions")
            ),
            "fail_actions": _parse_specs(_block_after(body, "fail_actions")),
            "stages": {},
        }
        if stages_index >= 0:
            stages_block = _block_after(body, "stages", stages_index)
            for match in re.finditer(
                r"(?m)^\s*\[(\d+)\]\s*=\s*\{", stages_block
            ):
                open_index = stages_block.find("{", match.start())
                stage_body = _brace_block(stages_block, open_index)
                stage_id = int(match.group(1))
                quest["stages"][stage_id] = {
                    "complete": _parse_specs(
                        _block_after(stage_body, "complete")
                    ),
                    "fail": _parse_specs(_block_after(stage_body, "fail")),
                    "start_actions": _parse_specs(
                        _block_after(stage_body, "start_actions")
                    ),
                }
        return quest

    def _function_body(self, name: str) -> str:
        """Возвращает тело ``local function name(...) ... end``."""
        pattern = re.compile(
            r"(?ms)^local function\s+"
            + re.escape(name)
            + r"\s*\([^)]*\)\s*(.*?)^end\s*$"
        )
        match = pattern.search(self.script_text)
        return match.group(1) if match else ""

    # ------------------------------------------------------------------
    # Инвентарь, поршни и задачи
    # ------------------------------------------------------------------

    def add_item(self, section: str, count: int = 1) -> None:
        """Добавляет предмет в инвентарь ``db.actor``."""
        if count <= 0:
            return
        self.items[section] = self.items.get(section, 0) + count

    def remove_item(self, section: str, count: int = 1) -> None:
        """Удаляет предмет из инвентаря, не уходя в минус."""
        have = self.items.get(section, 0)
        left = max(0, have - max(0, count))
        if left:
            self.items[section] = left
        else:
            self.items.pop(section, None)

    def item_count(self, section: str) -> int:
        """Возвращает количество предмета в инвентаре."""
        return self.items.get(section, 0)

    def add_info(self, info: str) -> None:
        """Выдаёт инфопоршень."""
        value = (info or "").strip()
        if value:
            self.portions.add(value)

    def remove_info(self, info: str) -> None:
        """Снимает инфопоршень."""
        self.portions.discard((info or "").strip())

    def has_info(self, info: str) -> bool:
        """Проверяет наличие поршня."""
        return (info or "").strip() in self.portions

    def add_money(self, amount: int) -> None:
        """Меняет баланс игрока."""
        self.money = max(0, self.money + int(amount))

    def task_stage(self, task_id: str) -> int | None:
        """Возвращает текущую стадию активной задачи."""
        return self.active.get(task_id)

    def give_task(self, task_id: str) -> None:
        """Выдаёт задачу и выполняет её ``init_actions``."""
        if not task_id or task_id in self.active or task_id in self.completed:
            return
        quest = self.quests.get(task_id)
        if quest is None:
            return
        self.active[task_id] = 0
        taken_info = str(quest.get("taken_info") or "")
        if taken_info:
            self.add_info(taken_info)
        self._run_actions(quest.get("init_actions") or [], task_id)

    def complete_task(self, task_id: str) -> None:
        """Завершает задачу, выдаёт complete_info и награду."""
        if task_id not in self.active:
            return
        self.active.pop(task_id, None)
        self.completed.add(task_id)
        quest = self.quests.get(task_id) or {}
        complete_info = str(quest.get("complete_info") or "")
        if complete_info:
            self.add_info(complete_info)
        self.add_money(int(quest.get("money") or 0))
        reward_item = str(quest.get("item") or "")
        if reward_item:
            self.add_item(reward_item, int(quest.get("item_count") or 1))
        self._run_actions(quest.get("complete_actions") or [], task_id)

    def tick(self) -> None:
        """Продвигает стадии активных задач по условиям ``complete``."""
        changed = True
        while changed:
            changed = False
            for task_id, stage in list(self.active.items()):
                quest = self.quests.get(task_id)
                if quest is None:
                    continue
                stage_data = (quest.get("stages") or {}).get(stage)
                if not stage_data:
                    continue
                conditions = stage_data.get("complete") or []
                # Пустой список complete в aqm означает «этап ждёт сдачи»,
                # а не мгновенное выполнение.
                if not conditions or not self._eval_conditions(conditions):
                    continue
                last_stage = int(quest.get("last_stage") or 0)
                if stage >= last_stage:
                    self.complete_task(task_id)
                else:
                    self.active[task_id] = stage + 1
                changed = True

    def kill_squad(self, alias: str, death_info: str = "") -> None:
        """Эмулирует смерть отряда через его ``death_info``."""
        info = (death_info or f"{alias}_dead").strip()
        if info:
            self.add_info(info)

    # ------------------------------------------------------------------
    # Условия и Lua-эффекты
    # ------------------------------------------------------------------

    def _eval_condition(self, spec: dict[str, Any]) -> bool:
        """Проверяет одно условие ``kind``."""
        kind = spec.get("kind")
        if kind == "has_info":
            return self.has_info(str(spec.get("info") or ""))
        if kind == "dont_has_info":
            return not self.has_info(str(spec.get("info") or ""))
        if kind == "has_item":
            needed = int(spec.get("count") or 1)
            return self.item_count(str(spec.get("item") or "")) >= needed
        if kind == "has_money":
            return self.money >= int(spec.get("amount") or 0)
        if kind == "smart_owner":
            return True
        return True

    def _eval_conditions(self, specs: Iterable[dict[str, Any]]) -> bool:
        """Проверяет список условий (AND)."""
        return all(self._eval_condition(spec) for spec in specs)

    def _conditions_in_body(self, body: str) -> list[dict[str, Any]]:
        """Извлекает аргумент последнего ``eval_conditions({...})``."""
        position = body.rfind("eval_conditions(")
        if position < 0:
            return []
        open_index = body.find("{", position)
        if open_index < 0:
            return []
        return _parse_specs(_brace_block(body, open_index))

    def _run_actions(self, specs: Iterable[dict[str, Any]], task_id: str) -> None:
        """Выполняет сериализованные действия в порядке списка."""
        for spec in specs:
            kind = spec.get("kind")
            if kind == "give_info":
                self.add_info(str(spec.get("info") or ""))
            elif kind == "remove_info":
                self.remove_info(str(spec.get("info") or ""))
            elif kind == "give_item":
                self.add_item(
                    str(spec.get("item") or ""), int(spec.get("count") or 1)
                )
            elif kind in {"remove_item", "take_item"}:
                self.remove_item(
                    str(spec.get("item") or ""), int(spec.get("count") or 1)
                )
            elif kind == "give_money":
                self.add_money(int(spec.get("amount") or 0))
            elif kind == "take_money":
                self.add_money(-int(spec.get("amount") or 0))
            elif kind == "give_task":
                self.give_task(str(spec.get("task") or task_id))
            elif kind == "complete_task":
                self.complete_task(str(spec.get("task") or task_id))

    def _effect_actions(self, name: str) -> list[dict[str, Any]]:
        """Превращает Lua-эффект в список действий симулятора."""
        body = self._functions.get(name, "")
        if not body:
            return []
        position = body.find("run_actions(")
        if position >= 0:
            open_index = body.find("{", position)
            if open_index >= 0:
                return _parse_specs(_brace_block(body, open_index))
        linked_match = re.search(r'local linked\s*=\s*"([^"]*)"', body)
        linked = linked_match.group(1) if linked_match else ""
        actions: list[dict[str, Any]] = []
        if re.search(r"\bgive_task\s*\(", body):
            actions.append({"kind": "give_task", "task": linked})
        if re.search(r"\bcomplete_task\s*\(", body):
            actions.append({"kind": "complete_task", "task": linked})
        return actions

    def _run_effect(self, name: str) -> None:
        """Выполняет именованный Lua-эффект."""
        actions = self._effect_actions(name)
        if actions:
            self._run_actions(actions, "")
            return
        # Эффекты без run_actions: give_info / remove_info / деньги.
        body = self._functions.get(name, "")
        for value in re.findall(r'give_info_portion\("([^"]+)"\)', body):
            self.add_info(value)
        for value in re.findall(r'disable_info_portion\("([^"]+)"\)', body):
            self.remove_info(value)

    # ------------------------------------------------------------------
    # Доступность диалогов и реплик
    # ------------------------------------------------------------------

    def _dialog_is_turnin(self, dialog: DialogSpec) -> bool:
        """True для диалога сдачи: суффикс ``*_turnin`` или CompleteTask."""
        identifier = dialog.id.lower()
        if identifier.endswith("_turnin") or identifier.endswith("_turn_in"):
            return True
        for phrase in dialog.phrases.values():
            for kind, value in phrase.events:
                if kind != "action" or not value:
                    continue
                if any(
                    action.get("kind") == "complete_task"
                    for action in self._effect_actions(value)
                ):
                    return True
        return False

    def _dialog_precondition_ok(self, dialog: DialogSpec) -> bool:
        """Эмулирует Lua-функцию ``*_can_take`` / ``*_can_turn_in``."""
        function = dialog.precondition
        if not function:
            return True
        body = self._functions.get(function, "")
        linked_match = re.search(r'local linked\s*=\s*"([^"]*)"', body)
        linked = linked_match.group(1) if linked_match else ""
        # После дублирования предметов на уровень Dialog aqm может
        # сгенерировать can_take даже для сдачи. В симуляторе такие
        # диалоги проверяются как turnin: задача должна быть активна,
        # а все предметы/поршни — выполнены.
        turnin = self._dialog_is_turnin(dialog)
        if function.endswith("_can_turn_in") or turnin:
            if linked and linked not in self.active:
                return False
            quest = self.quests.get(linked) or {}
            stage = self.active.get(linked, 0)
            complete_stage = quest.get("complete_stage")
            if complete_stage is None:
                complete_stage = quest.get("return_stage")
            if complete_stage is not None and int(complete_stage) >= 0:
                if stage < int(complete_stage):
                    return False
            if not self._eval_conditions(self._conditions_in_body(body)):
                return False
        else:
            if linked:
                if linked in self.active:
                    return False
                quest = self.quests.get(linked) or {}
                complete_info = str(quest.get("complete_info") or "")
                done_info = str(quest.get("done_info") or "")
                if complete_info and self.has_info(complete_info):
                    return False
                if done_info and self.has_info(done_info):
                    return False
            if not self._eval_conditions(self._conditions_in_body(body)):
                return False
        return self._eval_conditions(dialog.conditions)

    def _phrase_available(
        self, dialog: DialogSpec, phrase: PhraseSpec
    ) -> bool:
        """Проверяет условия реплики и её Lua-функцию."""
        if not self._eval_conditions(phrase.conditions):
            return False
        if phrase.precondition:
            body = self._functions.get(phrase.precondition, "")
            if not self._eval_conditions(self._conditions_in_body(body)):
                return False
        return True

    def dialog_available(self, dialog_id: str) -> bool:
        """True, если диалог виден и у него есть доступная корневая реплика."""
        dialog = self.dialogs.get(dialog_id)
        if dialog is None:
            return False
        if not self._dialog_precondition_ok(dialog):
            return False
        return any(
            self._phrase_available(dialog, dialog.phrases[phrase_id])
            for phrase_id in dialog.root_ids
        )

    def available_dialogs(self, npc_id: str) -> list[str]:
        """Список доступных диалогов NPC в порядке ``character_desc``."""
        return [
            dialog_id
            for dialog_id in self.npc_dialogs.get(npc_id, [])
            if self.dialog_available(dialog_id)
        ]

    def open_dialog(self, npc_id: str, dialog_id: str) -> list[int]:
        """Открывает диалог и возвращает доступные корневые реплики."""
        if dialog_id not in self.available_dialogs(npc_id):
            raise AssertionError(
                f"Диалог {dialog_id} недоступен у NPC {npc_id}"
            )
        dialog = self.dialogs[dialog_id]
        roots = [
            phrase_id
            for phrase_id in dialog.root_ids
            if self._phrase_available(dialog, dialog.phrases[phrase_id])
        ]
        self._current[dialog_id] = roots
        return roots

    def choose_phrase(
        self, npc_id: str, dialog_id: str, phrase_id: int
    ) -> list[int]:
        """Выбирает реплику, выполняет её действия и возвращает новые варианты."""
        if dialog_id not in self._current:
            self.open_dialog(npc_id, dialog_id)
        options = self._current.get(dialog_id, [])
        if phrase_id not in options:
            raise AssertionError(
                f"Реплика {phrase_id} недоступна в {dialog_id}: {options}"
            )
        dialog = self.dialogs[dialog_id]
        phrase = dialog.phrases[phrase_id]
        if not self._phrase_available(dialog, phrase):
            raise AssertionError(
                f"Условия реплики {phrase_id} не выполнены"
            )
        for kind, value in phrase.events:
            if kind == "give_info":
                self.add_info(value)
            elif kind == "remove_info":
                self.remove_info(value)
            elif kind == "action" and value:
                self._run_effect(value)
        self.tick()
        next_options = [
            child
            for child in phrase.next_ids
            if child in dialog.phrases
            and self._phrase_available(dialog, dialog.phrases[child])
        ]
        if not next_options:
            self._current.pop(dialog_id, None)
        else:
            self._current[dialog_id] = next_options
        return next_options

    def walk_to_phrase(
        self, npc_id: str, dialog_id: str, target_id: int
    ) -> list[int]:
        """Проходит по дереву от корня до ``target_id``, выбирая реплики."""
        dialog = self.dialogs[dialog_id]
        path: dict[int, int | None] = {}
        queue = list(dialog.root_ids)
        for root in queue:
            path[root] = None
        while queue:
            current = queue.pop(0)
            if current == target_id:
                break
            for child in dialog.phrases[current].next_ids:
                if child not in path:
                    path[child] = current
                    queue.append(child)
        if target_id not in path:
            raise AssertionError(f"Реплика {target_id} недостижима в {dialog_id}")
        chain: list[int] = []
        cursor: int | None = target_id
        while cursor is not None:
            chain.append(cursor)
            cursor = path[cursor]
        chain.reverse()
        self.open_dialog(npc_id, dialog_id)
        for phrase_id in chain:
            self.choose_phrase(npc_id, dialog_id, phrase_id)
        return self._current.get(dialog_id, [])

    # ------------------------------------------------------------------
    # Диагностика
    # ------------------------------------------------------------------

    def start_dialog(self, npc_id: str) -> str:
        """Возвращает ``<start_dialog>`` профиля кастомного NPC."""
        return self.start_dialogs.get(npc_id, "")

    def has_start_dialog(
        self, npc_id: str, dialog_id: str = "dm_hello_dialog"
    ) -> bool:
        """Проверяет штатный стартовый диалог у NPC."""
        return self.start_dialog(npc_id) == dialog_id

    @property
    def has_forbidden_luabind(self) -> bool:
        """True, если в скрипте есть запрещённое сравнение ``actor ~= db.actor``."""
        return FORBIDDEN_LUABIND in self.script_text

    def assert_no_forbidden_luabind(self) -> None:
        """Бросает ``AssertionError`` при запрещённом Luabind-операторе."""
        if self.has_forbidden_luabind:
            raise AssertionError(
                f"Найден запрещённый Luabind-оператор: {FORBIDDEN_LUABIND}"
            )
