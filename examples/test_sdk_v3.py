"""Интеграционный тест SDK v2 (API v3) для Anomaly 1.5.3.

Скрипт собирает проект в ``output/test_sdk_v3/gamedata`` и проверяет
возможности SDK v2:

* ``CustomNpc``: ``spawn_point``, ``start_dialog``, наследование
  ``snd_config``/``crouch_type``, автогенерация ``<npc.id>_default_talk``;
* нелинейный квест ``dolg_pered_derevney`` с ``return_to_giver_stage=1``,
  bridge-этапом ``2`` и ранней сдачей через turnin-диалог;
* выбор у Фаната на этапе штурма АТП: соло-ветка «Штурмую один» и ветка
  «Призову подкрепление» с Story-спавном союзного отряда ветеранов в
  деревне (``esc_smart_terrain_2_12``) и ``SetTarget`` на АТП
  (``esc_smart_terrain_7_11``);
* bridge-этап ``starter_quest`` (``id=1``, «Идите к Фанату»), на котором
  выдаётся ``INFO_WOLF_REPORTED``; награда Волка (5000 руб.) выдаётся
  действием ``GiveMoney`` на последней реплике сдачи медикаментов;
* Story-спавн отряда наёмников (6–7 бойцов) сразу на АТП
  (``esc_smart_terrain_7_11``) и КПК командира на лидере отряда через
  ``SpawnNpcItem`` (игрок забирает его с тела сам);
* награды из реплик через ``dialogs.relocate_item_section_to_actor`` /
  ``dialogs.relocate_money_to_actor``;
* ``actor_item_fix`` на нечётной реплике NPC (``db.actor or actor``);
* fallback-ветки для всех условных реплик (``HasItem``/``HasMoney``/info):
  сдача без предметов не приводит к тупику/крашу;
* многоразовую торговлю патронами 5.45 (цикл реплики без скрытых счётчиков);
* явные безусловные ``start_dialog`` (``wolf_initial_greeting``,
  ``fanat_initial_greeting``), не попадающие в общий пул ``actor_dialog``;
* свободный пул диалогов после сюжетных диалогов (``wolf_greeting``,
  ``fanat_greeting``, ``wolf_ammo_deal``, ``fanat_trade``, ``default_talk``),
  скрытый до завершения сюжетных квестов;
* валидаторы ``XRAY-DIALOG-002``, ``XRAY-SQUAD-002``, обновлённый
  ``XRAY-DLG-005``, а также ``aqm validate --strict`` без замечаний.

Сюжетная канва и ID сущностей взяты из ``build_guide_story_pure``, реализация
написана заново строго по ``docs/API_v3.md``.

Запуск:
    python examples/test_sdk_v3.py
    aqm validate examples/test_sdk_v3.py --strict
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder  # noqa: E402
from aqm.compiler.lua_gen import LuaGenerator  # noqa: E402
from aqm.core.models import (  # noqa: E402
    CompleteTask,
    CustomNpc,
    CustomSquad,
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
    RemoveItem,
    SetTarget,
    SpawnNpcItem,
    SpawnSquad,
    Stage,
    TakeItem,
    TakeMoney,
)
from aqm.db.repository import GameDatabase  # noqa: E402
from aqm.paths import get_default_db_path  # noqa: E402
from aqm.validation import (  # noqa: E402
    Severity,
    ValidationReport,
    validate_project,
)
from aqm.validation.xray_linter import XrayLinter  # noqa: E402

# ---------------------------------------------------------------------------
# Константы проекта и сюжета
# ---------------------------------------------------------------------------

PROJECT_NAME = "Test SDK v3"
PROJECT_SLUG = "test_sdk_v3"
# Префикс кастомных NPC/отрядов из исходного сценария.
MOD_SLUG = "story_mod_for_guide"
LOCATION = "escape"

NPC_WOLF = "story_mod_for_guide_custom_wolf_liaison"
NPC_FANAT = "story_mod_for_guide_custom_fanat_liaison"
SQUAD_LONERS = "story_mod_for_guide_custom_loners_help"
SQUAD_MERCS = "story_mod_for_guide_mymercs"

Q_STARTER = "starter_quest"
Q_DOLG = "dolg_pered_derevney"
# Вспомогательное задание-метка на союзном отряде (видно на ПДА).
Q_ALLY_SUPPORT = "dolg_pered_derevney_ally_support"

INFO_WOLF_TAKEN = "loner_wolf_taken"
INFO_WOLF_DONE = "loner_wolf_done"
# Промежуточный поршень: медикаменты переданы Волку (этап 0 -> этап 1).
INFO_WOLF_SUPPLIES = "wolf_supplies_delivered"
# Выдаётся на bridge-этапе 1 «Идите к Фанату».
INFO_WOLF_REPORTED = "wolf_supplies_reported"
INFO_FANAT_TAKEN = "loner_fanat_taken"
INFO_FANAT_DONE = "loner_fanat_done"
INFO_FANAT_REPORTED = "fanat_supplies_reported"
# Выбор игрока на этапе штурма АТП (нелинейность соло vs отряд).
INFO_ASSAULT_SOLO = "atp_assault_solo"
INFO_ASSAULT_SQUAD = "atp_assault_squad"
# Общий поршень выбора плана: синхронизирует выбор с продвижением этапа.
INFO_ASSAULT_PLANNED = "atp_assault_planned"
INFO_MERCS_DEAD = "atp_mercs_dead"
# Выдаётся при переходе основного квеста на этап 2 (АТП зачищено).
INFO_ATP_CLEARED = "atp_cleared"
INFO_WOLF_GREETED = "wolf_liaison_greeted"
INFO_FANAT_GREETED = "fanat_liaison_greeted"

PDA_ITEM = "zat_b40_sarge_pda"
STARTER_REWARD_MONEY = 5000
AMMO_ITEM = "ammo_5.45x39_fmj"
BANDAGE_ITEM = "bandage"
MEDKIT_ITEM = "medkit"

SMART_VILLAGE = "esc_smart_terrain_2_12"
SMART_ATP = "esc_smart_terrain_7_11"
# Свободный смарт — LTX target_smart наёмников до явного SetTarget на АТП.
SMART_MERC_SPAWN = "esc_smart_terrain_8_9"
SMART_LONER_SPAWN = "esc_smart_terrain_4_11"
# Точка спавна отряда в деревне. Используется через CustomSquad.spawn_point,
# чтобы физически отряд появлялся в деревне, но не делил online-группу
# населённого смарта деревни с Волком, Фанатом и местными отрядами.
SQUAD_VILLAGE_SPAWN_POINT = "esc_smart_terrain_2_12_teleport_walk"

NPC_WOLF_SPAWN_POINT = "wolf_liaison_spawn_point"
NPC_FANAT_SPAWN_POINT = "fanat_liaison_spawn_point"

WOLF_INITIAL_GREETING = "wolf_initial_greeting"
FANAT_INITIAL_GREETING = "fanat_initial_greeting"
TEMPLATE_WOLF_START_DIALOG = "esc_2_12_stalker_wolf_start_dialog"
TEMPLATE_FANAT_START_DIALOG = "fanat_training_start"
TEMPLATE_SND_CONFIG = "characters_voice\\human\\stalker_1\\"
TEMPLATE_CROUCH_TYPE = "-1"

# Свободные диалоги, доступные вне сюжетных цепочек.
FREE_DIALOG_WOLF = "wolf_greeting"
FREE_DIALOG_FANAT = "fanat_greeting"
TRADE_DIALOG = "wolf_ammo_deal"
TRADE_DIALOG_FANAT = "fanat_trade"
# Диалог выбора тактики штурма АТП у Фаната.
ASSAULT_CHOICE_DIALOG = "dolg_pered_derevney_assault_choice"


# ---------------------------------------------------------------------------
# Модели проекта
# ---------------------------------------------------------------------------


def create_npcs() -> dict[str, CustomNpc]:
    """Создаёт двух кастомных NPC с новыми полями SDK v2."""
    return {
        NPC_WOLF: CustomNpc(
            id=NPC_WOLF,
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            spawn_smart=SMART_VILLAGE,
            spawn_point=NPC_WOLF_SPAWN_POINT,
            story_id=NPC_WOLF,
            immortal=True,
            name_ru="Связной Волк",
            name_en="Wolf Liaison",
            # Явный безусловный start_dialog вместо hello_dialog: hello_dialog
            # не открывает разговор у кастомного профиля (Волк был недоступен).
            start_dialog=WOLF_INITIAL_GREETING,
        ),
        NPC_FANAT: CustomNpc(
            id=NPC_FANAT,
            faction="stalker",
            template_npc_id="esc_2_12_stalker_fanat",
            spawn_smart=SMART_VILLAGE,
            spawn_point=NPC_FANAT_SPAWN_POINT,
            story_id=NPC_FANAT,
            immortal=True,
            name_ru="Связной Фанат",
            name_en="Fanat Liaison",
            # Сюжетные диалоги Фаната условные, поэтому стартовый диалог
            # обязан быть всегда доступен без preconditions.
            start_dialog=FANAT_INITIAL_GREETING,
        ),
    }


def create_squads() -> dict[str, CustomSquad]:
    """Создаёт кастомные отряды-наследники для Story-спавна."""
    return {
        SQUAD_LONERS: CustomSquad(
            id=SQUAD_LONERS,
            faction="stalker",
            # Отряд ветеранов из 7 бойцов: пул внешностей должен быть не
            # меньше npc_in_squad (иначе CAT-SQUAD-005 и риск исключения
            # при выборе случайной секции). Используются только валидные
            # ветеранские секции sim_default_stalker_2/3/4.
            npc_random=[
                "sim_default_stalker_2",
                "sim_default_stalker_2",
                "sim_default_stalker_3",
                "sim_default_stalker_3",
                "sim_default_stalker_3",
                "sim_default_stalker_4",
                "sim_default_stalker_4",
            ],
            npc_in_squad=[7, 7],
            target_smart=SMART_ATP,
            spawn_point=SQUAD_VILLAGE_SPAWN_POINT,
            story_id=SQUAD_LONERS,
            relationship="friend",
        ),
        SQUAD_MERCS: CustomSquad(
            id=SQUAD_MERCS,
            faction="killer",
            template_squad_id="killer_sim_squad_alpha",
            npc_in_squad=[6, 7],
            target_smart=SMART_MERC_SPAWN,
            story_id=SQUAD_MERCS,
            death_infos=[INFO_MERCS_DEAD],
            relationship="enemy",
        ),
    }


def create_quests() -> dict[str, Quest]:
    """Создаёт сюжетные квесты: запас для Волка и расчёт с деревней."""
    starter = Quest(
        id=Q_STARTER,
        npc_id=NPC_WOLF,
        giver_npc_id=NPC_WOLF,
        npc_location=LOCATION,
        dialog_id="starter_quest_take",
        dialog_ids=[
            WOLF_INITIAL_GREETING,
            "starter_quest_take",
            "starter_quest_turnin",
        ],
        title_ru="Запас для связного",
        title_en="Supplies for the Liaison",
        descr_ru="Отнесите Волку бинт и аптечку, затем сходите к Фанату.",
        descr_en="Take a bandage and a medkit to Wolf, then visit Fanat.",
        is_storyline=True,
        stages={
            0: Stage(
                id=0,
                title_ru="Собрать бинт и аптечку",
                title_en="Gather a bandage and a medkit",
                descr_ru="Волку нужны один бинт и одна аптечка.",
                descr_en="Wolf needs one bandage and one medkit.",
                target_alias=NPC_WOLF,
            ),
            # Явный bridge-этап: начинается только после передачи медикаментов
            # и выдаёт INFO_WOLF_REPORTED для перехода к Фанату.
            1: Stage(
                id=1,
                title_ru="Идите к Фанату",
                title_en="Go to Fanat",
                descr_ru="Волк отправил вас к Фанату. Найдите его в деревне.",
                descr_en="Wolf sent you to Fanat. Find him in the village.",
                target_alias=NPC_FANAT,
                on_start_actions=[
                    GiveInfo(info=INFO_WOLF_REPORTED),
                ],
            ),
        },
        transfer_conditions={
            0: {"complete": [HasInfo(info=INFO_WOLF_SUPPLIES)]},
        },
        extra_condlists=[
            QuestCondlist(
                when=[HasInfo(info=INFO_FANAT_TAKEN)],
                result="complete",
            ),
        ],
        taken_info=INFO_WOLF_TAKEN,
        complete_info=INFO_WOLF_DONE,
        # Награда 5000 руб. выдаётся не по завершению квеста (оно привязано к
        # взятию второго квеста), а действием на последней реплике Волка при
        # сдаче медикаментов (starter_quest_turnin, реплика 3).
        fail_on_giver_death=False,
    )

    dolg = Quest(
        id=Q_DOLG,
        npc_id=NPC_FANAT,
        giver_npc_id=NPC_FANAT,
        npc_location=LOCATION,
        dialog_id="dolg_pered_derevney_take",
        dialog_ids=[
            FANAT_INITIAL_GREETING,
            "dolg_pered_derevney_take",
            "dolg_pered_derevney_turnin",
            ASSAULT_CHOICE_DIALOG,
            "s2_dialog1",
            "fanat_greeting",
        ],
        title_ru="Расчёт с деревней",
        title_en="Settlement with the Village",
        descr_ru=(
            "Помогите Фанату с медикаментами, разберитесь с наёмниками на АТП "
            "и верните его КПК. Отчитаться можно на этапе возврата."
        ),
        descr_en=(
            "Help Fanat with medical supplies, deal with the mercenaries at the "
            "ATP and return his PDA. The report is accepted on the return stage."
        ),
        is_storyline=True,
        stages={
            0: Stage(
                id=0,
                title_ru="Передать медикаменты",
                title_en="Deliver the medicine",
                descr_ru="Отнесите Фанату аптечку и бинт.",
                descr_en="Take a medkit and a bandage to Fanat.",
                target_alias=NPC_FANAT,
            ),
            1: Stage(
                id=1,
                title_ru="Освободить АТП",
                title_en="Clear the ATP",
                descr_ru=(
                    "Уничтожьте наёмников на АТП и заберите КПК командира. "
                    "Вернитесь к Фанату: сдать КПК можно уже на этом этапе."
                ),
                descr_en=(
                    "Eliminate the mercenaries at the ATP and recover the "
                    "commander's PDA. Return to Fanat: the report is accepted "
                    "already on this stage."
                ),
                msg_complete_ru=(
                    "АТП зачищено. Доложите Фанату о результате — или сразу "
                    "сдайте КПК."
                ),
                msg_complete_en=(
                    "The ATP is clear. Report to Fanat — or hand over the PDA "
                    "right away."
                ),
                # Метка основного задания — на отряде наёмников (его
                # командире, у которого лежит КПК), а не на смарте АТП.
                target_squad_id=SQUAD_MERCS,
                on_start_actions=[
                    # Наёмники спавнятся сразу на АТП (7_11), без марша.
                    SpawnSquad(
                        squad_alias=SQUAD_MERCS,
                        smart_alias=SMART_ATP,
                        mode="story",
                    ),
                    # SetTarget идёт после SpawnSquad того же отряда
                    # (XRAY-SQUAD-002) и в Story-режиме использует
                    # set_squad_target без переспавна.
                    SetTarget(
                        squad_alias=SQUAD_MERCS,
                        smart_alias=SMART_ATP,
                    ),
                    SpawnNpcItem(
                        item_alias=PDA_ITEM,
                        target_alias=SQUAD_MERCS,
                        count=1,
                    ),
                ],
            ),
            2: Stage(
                id=2,
                title_ru="Дорога к следующей главе",
                title_en="Road to the Next Chapter",
                descr_ru=(
                    "АТП освобождено. Вы можете сдать КПК Фанату в любой момент "
                    "или продолжить путь к следующей главе."
                ),
                descr_en=(
                    "The ATP is clear. You can hand the PDA to Fanat at any "
                    "moment or continue to the next chapter."
                ),
                target_alias=NPC_FANAT,
                on_start_actions=[
                    GiveInfo(info=INFO_ATP_CLEARED),
                ],
            ),
        },
        transfer_conditions={
            0: {"complete": [HasInfo(info=INFO_FANAT_REPORTED)]},
            # Штурм завершается после выбора тактики (HasInfo-синхронизация
            # с диалогом у Фаната) и уничтожения наёмников.
            1: {
                "complete": [
                    HasInfo(info=INFO_ASSAULT_PLANNED),
                    HasInfo(info=INFO_MERCS_DEAD),
                ],
            },
        },
        taken_info=INFO_FANAT_TAKEN,
        complete_info=INFO_FANAT_DONE,
        cleanup_infos=[
            INFO_FANAT_REPORTED,
            INFO_ASSAULT_SOLO,
            INFO_ASSAULT_SQUAD,
            INFO_ASSAULT_PLANNED,
        ],
        return_to_giver_stage=1,
        return_distance=30.0,
        reward_money=4000,
        reward_item_alias="wpn_rpg7",
        reward_item_count=1,
        on_fail_actions=[RemoveItem(item_alias=PDA_ITEM, count=1)],
        fail_on_giver_death=False,
    )

    # Вспомогательное задание: держит метку на союзном отряде, пока он
    # жив и АТП не зачищено. Основное задание сохраняет метку на АТП.
    ally_support = Quest(
        id=Q_ALLY_SUPPORT,
        npc_id=NPC_FANAT,
        giver_npc_id=NPC_FANAT,
        npc_location=LOCATION,
        title_ru="Подкрепление ветеранов",
        title_en="Veteran Reinforcements",
        descr_ru=(
            "Отряд ветеранов выдвигается к АТП. Поддержите его и "
            "зачистите АТП от наёмников."
        ),
        descr_en=(
            "The veteran squad is moving to the ATP. Support it and clear "
            "the ATP of mercenaries."
        ),
        is_storyline=False,
        fail_on_giver_death=False,
        taken_info=None,
        stages={
            0: Stage(
                id=0,
                title_ru="Прикрыть отряд ветеранов",
                title_en="Support the veteran squad",
                descr_ru=(
                    "Метка задания указывает на союзный отряд ветеранов. "
                    "Дойдите с ним до АТП и уничтожьте наёмников."
                ),
                descr_en=(
                    "The task marker points at the allied veteran squad. "
                    "Follow it to the ATP and eliminate the mercenaries."
                ),
                target_squad_id=SQUAD_LONERS,
            ),
        },
        extra_condlists=[
            QuestCondlist(
                when=[HasInfo(info=INFO_ATP_CLEARED)],
                result="complete",
            ),
        ],
    )

    return {
        starter.id: starter,
        dolg.id: dolg,
        ally_support.id: ally_support,
    }


def _player_choice(
    phrase_id: int,
    text_ru: str,
    text_en: str,
    next_phrases: list[int],
    *,
    preconditions: list | None = None,
    actions: list | None = None,
) -> Phrase:
    """Создаёт чётную реплику Игрока (единый порядок ID в Anomaly)."""
    return Phrase(
        id=phrase_id,
        text_ru=text_ru,
        text_en=text_en,
        next_phrases=next_phrases,
        preconditions=list(preconditions or []),
        actions=list(actions or []),
    )


def _npc_reply(
    phrase_id: int,
    text_ru: str,
    text_en: str,
    next_phrases: list[int] | None = None,
    *,
    preconditions: list | None = None,
    actions: list | None = None,
) -> Phrase:
    """Создаёт нечётную реплику NPC (единый порядок ID в Anomaly)."""
    return Phrase(
        id=phrase_id,
        text_ru=text_ru,
        text_en=text_en,
        next_phrases=list(next_phrases or []),
        preconditions=list(preconditions or []),
        actions=list(actions or []),
    )


def create_dialogs() -> list[Dialog]:
    """Создаёт сюжетные, торговый и свободные диалоги с fallback-ветками."""
    starter_take = Dialog(
        id="starter_quest_take",
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id=Q_STARTER,
        role="take",
        preconditions=[
            DontHasInfo(info=INFO_WOLF_TAKEN),
            DontHasInfo(info=INFO_WOLF_DONE),
        ],
        phrases={
            0: _player_choice(
                0,
                "Привет, Волк. Есть поручение?",
                "Hi, Wolf. Got an errand for me?",
                [1],
            ),
            1: _npc_reply(
                1,
                "Нужно пополнить аптечку: бинт и медикаменты. Возьмёшься?",
                "I need to restock: a bandage and a medkit. Will you help?",
                [2, 6],
            ),
            2: _player_choice(
                2,
                "Возьмусь, принесу всё.",
                "I'll take it and bring everything.",
                [3],
                actions=[
                    GiveInfo(info=INFO_WOLF_TAKEN),
                    GiveTask(task_id=Q_STARTER),
                ],
            ),
            3: _npc_reply(
                3,
                "Хорошо. Я подожду здесь.",
                "Good. I'll wait here.",
            ),
            6: _player_choice(
                6,
                "Позже зайду.",
                "I'll come back later.",
                [],
            ),
        },
    )

    starter_turnin = Dialog(
        id="starter_quest_turnin",
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id=Q_STARTER,
        role="branch",
        preconditions=[
            HasInfo(info=INFO_WOLF_TAKEN),
            DontHasInfo(info=INFO_WOLF_SUPPLIES),
            DontHasInfo(info=INFO_WOLF_DONE),
        ],
        phrases={
            0: _player_choice(
                0,
                "Волк, я принёс медикаменты.",
                "Wolf, I brought the medical supplies.",
                [1],
            ),
            1: _npc_reply(
                1,
                "Показывай, что собрал.",
                "Show me what you've gathered.",
                [2, 4],
            ),
            2: _player_choice(
                2,
                "Вот бинт и аптечка.",
                "Here are the bandage and the medkit.",
                [3],
                preconditions=[
                    HasItem(item_alias=BANDAGE_ITEM, count=1),
                    HasItem(item_alias=MEDKIT_ITEM, count=1),
                    HasInfo(info=INFO_WOLF_TAKEN),
                    DontHasInfo(info=INFO_WOLF_SUPPLIES),
                ],
                actions=[
                    TakeItem(item_alias=BANDAGE_ITEM, count=1),
                    TakeItem(item_alias=MEDKIT_ITEM, count=1),
                    GiveInfo(info=INFO_WOLF_SUPPLIES),
                ],
            ),
            3: _npc_reply(
                3,
                "Годится. Теперь сходи к Фанату — он ждёт. Держи обещанные деньги.",
                "That works. Now visit Fanat — he is waiting. Here is your payment.",
                actions=[GiveMoney(amount=STARTER_REWARD_MONEY)],
            ),
            # Fallback-ветка: игрок пришёл без предметов.
            4: _player_choice(
                4,
                "У меня ещё ничего нет.",
                "I don't have anything yet.",
                [5],
            ),
            5: _npc_reply(
                5,
                "Принеси бинт и аптечку, я подожду.",
                "Bring a bandage and a medkit, I'll wait.",
            ),
        },
    )

    dolg_take = Dialog(
        id="dolg_pered_derevney_take",
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=Q_DOLG,
        role="take",
        dialog_id="dolg_pered_derevney_take",
        preconditions=[
            HasInfo(info=INFO_WOLF_REPORTED),
            DontHasInfo(info=INFO_FANAT_TAKEN),
            DontHasInfo(info=INFO_FANAT_DONE),
        ],
        phrases={
            0: _player_choice(
                0,
                "Фанат? Меня направил Волк.",
                "Fanat? Wolf sent me.",
                [1],
            ),
            1: _npc_reply(
                1,
                "Слушаю. Деревне нужны медикаменты, а на АТП сидят наёмники. Поможешь?",
                "Listening. The village needs medicine, and mercenaries hold the ATP. Will you help?",
                [2, 6],
            ),
            2: _player_choice(
                2,
                "Помогу. С чего начать?",
                "I'll help. Where do I start?",
                [3],
                actions=[
                    GiveInfo(info=INFO_FANAT_TAKEN),
                    GiveTask(task_id=Q_DOLG),
                ],
            ),
            3: _npc_reply(
                3,
                "Для начала принеси аптечку и бинт.",
                "First, bring a medkit and a bandage.",
            ),
            6: _player_choice(
                6,
                "Мне нужно подумать.",
                "I need to think about it.",
                [],
            ),
        },
    )

    dolg_meds_branch = Dialog(
        id="dolg_pered_derevney_turnin",
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=Q_DOLG,
        role="branch",
        preconditions=[
            HasInfo(info=INFO_FANAT_TAKEN),
            DontHasInfo(info=INFO_FANAT_REPORTED),
            DontHasInfo(info=INFO_FANAT_DONE),
        ],
        phrases={
            0: _player_choice(
                0,
                "Фанат, медикаменты при мне.",
                "Fanat, I have the medical supplies.",
                [1],
            ),
            1: _npc_reply(
                1,
                "Показывай, что принёс.",
                "Show me what you brought.",
                [2, 4],
            ),
            2: _player_choice(
                2,
                "Аптечка и бинт.",
                "A medkit and a bandage.",
                [3],
                preconditions=[
                    HasItem(item_alias=MEDKIT_ITEM, count=1),
                    HasItem(item_alias=BANDAGE_ITEM, count=1),
                    HasInfo(info=INFO_FANAT_TAKEN),
                    DontHasInfo(info=INFO_FANAT_REPORTED),
                ],
                actions=[
                    TakeItem(item_alias=BANDAGE_ITEM, count=1),
                    TakeItem(item_alias=MEDKIT_ITEM, count=1),
                    GiveInfo(info=INFO_FANAT_REPORTED),
                ],
            ),
            3: _npc_reply(
                3,
                "Хорошо. Теперь займись наёмниками на АТП.",
                "Good. Now deal with the mercenaries at the ATP.",
            ),
            4: _player_choice(
                4,
                "У меня пока нет медикаментов.",
                "I don't have the medicine yet.",
                [5],
            ),
            5: _npc_reply(
                5,
                "Принеси аптечку и бинт, не тороплю.",
                "Bring a medkit and a bandage, no rush.",
            ),
        },
    )

    assault_choice = Dialog(
        id=ASSAULT_CHOICE_DIALOG,
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=Q_DOLG,
        role="branch",
        preconditions=[
            HasInfo(info=INFO_FANAT_TAKEN),
            HasInfo(info=INFO_FANAT_REPORTED),
            DontHasInfo(info=INFO_ASSAULT_SOLO),
            DontHasInfo(info=INFO_ASSAULT_SQUAD),
            DontHasInfo(info=INFO_FANAT_DONE),
        ],
        phrases={
            0: _player_choice(
                0,
                "Фанат, как брать АТП?",
                "Fanat, how should we take the ATP?",
                [1],
            ),
            1: _npc_reply(
                1,
                "Решай сам: можешь штурмовать один или позвать подкрепление из деревни.",
                "Your call: storm it alone or call reinforcements from the village.",
                [2, 4, 6],
            ),
            # Ветка А: соло-версия задания, союзный отряд не спавнится.
            2: _player_choice(
                2,
                "Штурмую один",
                "I'll storm it alone",
                [3],
                actions=[
                    GiveInfo(info=INFO_ASSAULT_SOLO),
                    GiveInfo(info=INFO_ASSAULT_PLANNED),
                ],
            ),
            3: _npc_reply(
                3,
                "Один? Смело. Тогда надейся только на себя.",
                "Alone? Bold. Then rely only on yourself.",
            ),
            # Ветка Б: Story-спавн союзного отряда ветеранов в деревне и
            # марш к АТП через SetTarget (без Warfare-флагов).
            4: _player_choice(
                4,
                "Призову подкрепление",
                "I'll call reinforcements",
                [5],
                actions=[
                    GiveInfo(info=INFO_ASSAULT_SQUAD),
                    GiveInfo(info=INFO_ASSAULT_PLANNED),
                    SpawnSquad(
                        squad_alias=SQUAD_LONERS,
                        smart_alias=SMART_LONER_SPAWN,
                        mode="story",
                    ),
                    SetTarget(
                        squad_alias=SQUAD_LONERS,
                        smart_alias=SMART_ATP,
                    ),
                    # Отдельное активное задание-метка на союзном отряде:
                    # основное задание продолжает держать метку на АТП.
                    GiveTask(task_id=Q_ALLY_SUPPORT),
                ],
            ),
            5: _npc_reply(
                5,
                "Отряд ветеранов уже выдвигается из деревни к АТП. Дождись их и начинайте штурм.",
                "A veteran squad is already moving from the village to the ATP. Wait for them and start the assault.",
            ),
            6: _player_choice(
                6,
                "Позже решу.",
                "I'll decide later.",
                [7],
            ),
            7: _npc_reply(
                7,
                "Не тяни, наёмники ждать не будут.",
                "Don't take too long, the mercenaries won't wait.",
            ),
        },
    )

    final_turnin = Dialog(
        id="s2_dialog1",
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=Q_DOLG,
        role="turnin",
        preconditions=[
            HasInfo(info=INFO_FANAT_TAKEN),
            DontHasInfo(info=INFO_FANAT_DONE),
        ],
        phrases={
            0: _player_choice(
                0,
                "Фанат, я насчёт КПК с АТП.",
                "Fanat, about the PDA from the ATP.",
                [1],
            ),
            1: _npc_reply(
                1,
                "Показывай, что нашёл.",
                "Show me what you found.",
                [2, 4],
            ),
            2: _player_choice(
                2,
                "Вот КПК с АТП.",
                "Here is the PDA from the ATP.",
                [3],
                preconditions=[
                    HasItem(item_alias=PDA_ITEM, count=1),
                    HasInfo(info=INFO_FANAT_TAKEN),
                    DontHasInfo(info=INFO_FANAT_DONE),
                ],
                actions=[
                    TakeItem(item_alias=PDA_ITEM, count=1),
                    CompleteTask(task_id=Q_DOLG),
                ],
            ),
            3: _npc_reply(
                3,
                "Отличная работа. Держи награду.",
                "Good work. Take your reward.",
            ),
            # Fallback-ветка: сдача без КПК не должна приводить к крашу/тупику.
            4: _player_choice(
                4,
                "У меня ничего нет.",
                "I have nothing.",
                [5],
            ),
            5: _npc_reply(
                5,
                "Без КПК отчёт не приму. Обыщи АТП.",
                "I cannot accept a report without the PDA. Search the ATP.",
            ),
        },
    )

    # Стартовые диалоги NPC: полностью безусловный вход в разговор.
    # npc_id намеренно не задан: иначе SDK добавит start_dialog в actor_dialog,
    # и он появится повторной темой в общем списке. Связь с квестом задаётся
    # через Quest.dialog_ids/task_id, чтобы сборщик не считал диалог висячим.
    # Ни у диалога, ни у его реплик нет preconditions; вся сюжетная логика и
    # взятие/сдача квестов живут в отдельных role=take/turnin темах, которые
    # скрываются корневыми HasInfo/DontHasInfo и не засоряют пул раньше времени.
    # Приветственные диалоги start_dialog:
    # - начинаются с реплики NPC (id=0), затем Игрок (id=1), затем NPC (id=2);
    # - показываются только один раз: корень скрывается по DontHasInfo(greeted),
    #   а GiveInfo(greeted) выдаётся на реплике Игрока (id=1).
    wolf_initial_greeting = Dialog(
        id=WOLF_INITIAL_GREETING,
        npc_location=LOCATION,
        task_id=Q_STARTER,
        role="branch",
        preconditions=[DontHasInfo(info=INFO_WOLF_GREETED)],
        phrases={
            0: Phrase(
                id=0,  # NPC
                text_ru="Привет, сталкер. Что-то нужно?",
                text_en="Hello, stalker. Need something?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,  # Игрок
                text_ru="Привет, Волк.",
                text_en="Hi, Wolf.",
                next_phrases=[2],
                actions=[GiveInfo(info=INFO_WOLF_GREETED)],
            ),
            2: Phrase(
                id=2,  # NPC
                text_ru="Слушаю.",
                text_en="I'm listening.",
            ),
        },
    )

    fanat_initial_greeting = Dialog(
        id=FANAT_INITIAL_GREETING,
        npc_location=LOCATION,
        task_id=Q_DOLG,
        role="branch",
        preconditions=[DontHasInfo(info=INFO_FANAT_GREETED)],
        phrases={
            0: Phrase(
                id=0,  # NPC
                text_ru="Здравствуй. Что-то нужно?",
                text_en="Hello. Need something?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,  # Игрок
                text_ru="Привет, Фанат.",
                text_en="Hi, Fanat.",
                next_phrases=[2],
                actions=[GiveInfo(info=INFO_FANAT_GREETED)],
            ),
            2: Phrase(
                id=2,  # NPC
                text_ru="Слушаю.",
                text_en="I'm listening.",
            ),
        },
    )

    wolf_greeting = Dialog(
        id=FREE_DIALOG_WOLF,
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id=None,
        role="branch",
        # Свободная тема показывается только после завершения квеста Волка,
        # чтобы не смешиваться с сюжетными темами в общем пуле.
        preconditions=[HasInfo(info=INFO_WOLF_DONE)],
        phrases={
            0: _player_choice(
                0,
                "Волк, есть минутка?",
                "Wolf, got a minute?",
                [1],
            ),
            1: _npc_reply(
                1,
                "Конечно. Что-то нужно?",
                "Sure. What do you need?",
                [2, 4, 6],
            ),
            # Условие HasItem на нечётной реплике NPC 3 (вместе с TakeItem)
            # включает actor_item_fix; fallback — реплика 6 -> 7.
            2: _player_choice(
                2,
                "Купишь лишний бинт?",
                "Will you buy a spare bandage?",
                [3],
                preconditions=[HasItem(item_alias=BANDAGE_ITEM, count=1)],
            ),
            3: _npc_reply(
                3,
                "Давай, держи триста.",
                "Sure, here are three hundred.",
                preconditions=[HasItem(item_alias=BANDAGE_ITEM, count=1)],
                actions=[
                    TakeItem(item_alias=BANDAGE_ITEM, count=1),
                    GiveMoney(amount=300),
                ],
            ),
            4: _player_choice(
                4,
                "Просто зашёл поздороваться.",
                "Just stopped by to say hello.",
                [5],
            ),
            5: _npc_reply(
                5,
                "Всегда рад. Будут лишние медикаменты — покупаю.",
                "Always glad. I buy spare medical supplies.",
            ),
            6: _player_choice(
                6,
                "Бинта у меня нет.",
                "I don't have a bandage.",
                [7],
            ),
            7: _npc_reply(
                7,
                "Тогда приходи, когда найдёшь.",
                "Then come back when you find one.",
            ),
        },
    )

    fanat_greeting = Dialog(
        id=FREE_DIALOG_FANAT,
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=None,
        role="branch",
        # Свободные темы Фаната появляются только после завершения его квеста.
        preconditions=[HasInfo(info=INFO_FANAT_DONE)],
        phrases={
            0: _player_choice(
                0,
                "Фанат, что нового?",
                "Fanat, what's new?",
                [1],
            ),
            1: _npc_reply(
                1,
                "Спрашивай, что тебя интересует.",
                "Ask whatever you need.",
                [2, 4, 6, 10],
            ),
            # Информационная ветка доступна только после сюжета (см. root gate).
            2: _player_choice(
                2,
                "Что с АТП?",
                "What about the ATP?",
                [3],
                preconditions=[HasInfo(info=INFO_MERCS_DEAD)],
            ),
            3: _npc_reply(
                3,
                "Наёмники мертвы, АТП свободно. Спасибо за помощь.",
                "The mercenaries are dead and the ATP is clear. Thanks for your help.",
            ),
            4: _player_choice(
                4,
                "Как деревня?",
                "How is the village?",
                [5],
            ),
            5: _npc_reply(
                5,
                "Теперь спокойнее. Спасибо, что помог.",
                "It is calmer now. Thanks for helping.",
            ),
            6: _player_choice(
                6,
                "Ничего, просто проверяю связь.",
                "Nothing, just checking in.",
                [7],
            ),
            7: _npc_reply(
                7,
                "Связь в порядке. Удачи.",
                "All good here. Good luck.",
            ),
            # Безусловная ветка приветствия: доступна всегда после сюжета.
            10: _player_choice(
                10,
                "Как дела?",
                "How are you?",
                [11],
            ),
            11: _npc_reply(
                11,
                "Нормально. Спасибо за помощь.",
                "Fine. Thanks for your help.",
            ),
        },
    )

    fanat_trade = Dialog(
        id=TRADE_DIALOG_FANAT,
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=None,
        role="branch",
        preconditions=[HasInfo(info=INFO_FANAT_DONE)],
        phrases={
            0: _player_choice(
                0,
                "Фанат, продашь бинт?",
                "Fanat, will you sell a bandage?",
                [1],
            ),
            1: _npc_reply(
                1,
                "Четыреста рублей. Берёшь?",
                "Four hundred rubles. Taking it?",
                [2, 4, 6],
            ),
            # Многоразовая торговля по аналогии с wolf_ammo_deal:
            # после покупки возврат к реплике 1, без GiveInfo-счётчиков.
            2: _player_choice(
                2,
                "Беру один.",
                "I'll take one.",
                [1],
                preconditions=[HasMoney(amount=400)],
                actions=[
                    TakeMoney(amount=400),
                    GiveItem(item_alias=BANDAGE_ITEM, count=1),
                ],
            ),
            4: _player_choice(
                4,
                "Дороговато, позже.",
                "Too pricey, maybe later.",
                [5],
            ),
            5: _npc_reply(
                5,
                "Как надумаешь — заходи.",
                "Come back when you decide.",
            ),
            6: _player_choice(
                6,
                "У меня нет денег.",
                "I don't have the money.",
                [7],
            ),
            7: _npc_reply(
                7,
                "Тогда подкопи и возвращайся.",
                "Then save up and come back.",
            ),
        },
    )

    wolf_ammo_deal = Dialog(
        id=TRADE_DIALOG,
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id=None,
        role="branch",
        preconditions=[HasInfo(info=INFO_WOLF_DONE)],
        phrases={
            0: _player_choice(
                0,
                "Волк, продашь патронов 5.45?",
                "Wolf, will you sell some 5.45 rounds?",
                [1],
            ),
            1: _npc_reply(
                1,
                "Пачка пятьсот рублей. Берёшь?",
                "A box is five hundred. Taking it?",
                [2, 4, 6],
            ),
            # Многоразовая торговля: после покупки возврат к реплике 1
            # позволяет купить ещё (без GiveInfo и скрытых счётчиков).
            2: _player_choice(
                2,
                "Беру одну.",
                "I'll take one.",
                [1],
                preconditions=[HasMoney(amount=500)],
                actions=[
                    TakeMoney(amount=500),
                    GiveItem(item_alias=AMMO_ITEM, count=1),
                ],
            ),
            4: _player_choice(
                4,
                "Дороговато, позже.",
                "Too pricey, maybe later.",
                [5],
            ),
            5: _npc_reply(
                5,
                "Как надумаешь — заходи.",
                "Come back when you decide.",
            ),
            6: _player_choice(
                6,
                "У меня нет денег.",
                "I don't have the money.",
                [7],
            ),
            7: _npc_reply(
                7,
                "Тогда подкопи и возвращайся.",
                "Then save up and come back.",
            ),
        },
    )

    return [
        starter_take,
        starter_turnin,
        dolg_take,
        dolg_meds_branch,
        assault_choice,
        final_turnin,
        wolf_initial_greeting,
        fanat_initial_greeting,
        wolf_greeting,
        fanat_greeting,
        fanat_trade,
        wolf_ammo_deal,
    ]


def create_project() -> ModProject:
    """Создаёт и возвращает полный интеграционный проект SDK v2."""
    quests = create_quests()
    dialogs = create_dialogs()
    return ModProject(
        name=PROJECT_NAME,
        mod_slug=MOD_SLUG,
        mod_title="Test SDK v3",
        required_mods=[],
        quests=quests,
        dialogs={dialog.id: dialog for dialog in dialogs},
        npcs=create_npcs(),
        squads=create_squads(),
    )


# ---------------------------------------------------------------------------
# Сборка в output/test_sdk_v3/gamedata
# ---------------------------------------------------------------------------


def build_mod(
    output_dir: Path | None = None,
    vanilla_root: Path | None = None,
) -> tuple[ModProject, Path]:
    """Собирает проект в output/test_sdk_v3/gamedata и возвращает (project, gamedata)."""
    project = create_project()
    target_dir = (
        Path(output_dir)
        if output_dir is not None
        else _PROJECT_ROOT / "output"
    )
    if vanilla_root is None:
        candidate = _PROJECT_ROOT / "_unpacked"
        vanilla_root = candidate if candidate.is_dir() else None
    builder = ModBuilder(output_dir=target_dir, vanilla_root=vanilla_root)
    try:
        if not builder.build_project(project, validate=True):
            raise SystemExit("Сборка не удалась: смотрите logs/app.log.")
    finally:
        builder.close()
    mod_root = target_dir / PROJECT_SLUG / "gamedata"
    if not mod_root.is_dir():
        raise FileNotFoundError(f"Каталог сборки не найден: {mod_root}")
    return project, mod_root


# ---------------------------------------------------------------------------
# Вспомогательные проверки
# ---------------------------------------------------------------------------


def _read_cp1251(path: Path) -> str:
    """Читает сгенерированный файл в windows-1251."""
    return path.read_bytes().decode("windows-1251")


def _parse_cp1251_xml(path: Path) -> ET.Element:
    """Разбирает XML-файл в windows-1251."""
    return ET.fromstring(_read_cp1251(path))


def _codes(report: ValidationReport, severity: Severity) -> set[str]:
    """Возвращает множество кодов замечаний заданной важности."""
    return {issue.code for issue in report.issues if issue.severity == severity}


def _extract_lua_function(script: str, header: str) -> str:
    """Вырезает тело функции по строке-заголовку до следующего раздела."""
    start = script.index(header)
    marker = script.find("\n-- ", start + len(header))
    if marker == -1:
        marker = len(script)
    return script[start:marker]


def _iter_project_actions(project: ModProject) -> list[tuple[str, list]]:
    """Собирает все списки действий проекта с указанием владельца."""
    result: list[tuple[str, list]] = []
    for quest in project.quests.values():
        result.append((f"{quest.id}.on_init", list(quest.on_init_actions)))
        result.append((f"{quest.id}.on_complete", list(quest.on_complete_actions)))
        result.append((f"{quest.id}.on_fail", list(quest.on_fail_actions)))
        for stage_id, stage in sorted(quest.stages.items()):
            result.append(
                (
                    f"{quest.id}.stage_{stage_id}.on_start",
                    list(stage.on_start_actions),
                )
            )
    for dialog in project.dialogs.values():
        for phrase_id, phrase in sorted(dialog.phrases.items()):
            result.append(
                (f"{dialog.id}.phrase_{phrase_id}", list(phrase.actions))
            )
    return result


# ---------------------------------------------------------------------------
# Проверки проекта и сгенерированных файлов
# ---------------------------------------------------------------------------


def verify_strict_validation(project: ModProject) -> ValidationReport:
    """Проверяет проект через пайплайн ``aqm validate --strict``."""
    db_path = get_default_db_path()
    if db_path.is_file():
        with GameDatabase(db_path) as db:
            report = validate_project(project, db=db)
    else:
        report = validate_project(project, None)
    if report.errors or report.warnings:
        raise AssertionError(
            "aqm validate --strict должен давать 0 ERROR и 0 WARNING:\n"
            + report.to_text()
        )
    return report


def verify_validator_rules() -> None:
    """Проверяет срабатывание XRAY-DIALOG-002, XRAY-SQUAD-002, XRAY-DLG-005."""
    # 1. XRAY-DIALOG-002: turnin без info-гейта на уровне <dialog>.
    bad_turnin = Dialog(
        id="probe_turnin_no_info",
        role="turnin",
        task_id="probe_quest",
        preconditions=[],
        phrases={
            0: _player_choice(0, "Готово.", "Done.", [1]),
            1: _npc_reply(
                1,
                "Принято.",
                "Accepted.",
                preconditions=[HasInfo(info="probe_done")],
                actions=[CompleteTask(task_id="probe_quest")],
            ),
        },
    )
    probe_quest = Quest(
        id="probe_quest",
        dialog_ids=[bad_turnin.id],
        stages={0: Stage(id=0)},
        return_to_giver_stage=0,
    )
    project_a = ModProject(
        name="probe a",
        mod_slug="probe",
        quests={probe_quest.id: probe_quest},
        dialogs={bad_turnin.id: bad_turnin},
    )
    report_a = ValidationReport()
    XrayLinter(None, report_a).validate(project_a)
    assert "XRAY-DIALOG-002" in _codes(report_a, Severity.WARNING), (
        "XRAY-DIALOG-002 должен срабатывать без info-гейта на <dialog>"
    )

    # 2. XRAY-SQUAD-002: SetTarget раньше SpawnSquad для того же отряда.
    probe_squad = CustomSquad(
        id="probe_squad",
        faction="stalker",
        npc=["sim_default_stalker_0"],
        target_smart=SMART_ATP,
        story_id="probe_squad",
    )
    order_quest = Quest(
        id="probe_order",
        npc_id="probe_actorless",
        stages={
            0: Stage(
                id=0,
                on_start_actions=[
                    SetTarget(squad_alias=probe_squad.id, smart_alias=SMART_ATP),
                    SpawnSquad(
                        squad_alias=probe_squad.id,
                        smart_alias=SMART_MERC_SPAWN,
                        mode="story",
                    ),
                ],
            ),
        },
    )
    project_b = ModProject(
        name="probe b",
        mod_slug="probe",
        quests={order_quest.id: order_quest},
        squads={probe_squad.id: probe_squad},
    )
    report_b = ValidationReport()
    XrayLinter(None, report_b).validate(project_b)
    assert "XRAY-SQUAD-002" in _codes(report_b, Severity.WARNING), (
        "XRAY-SQUAD-002 должен срабатывать при SetTarget раньше SpawnSquad"
    )

    # 3. XRAY-DLG-005: не-info условие в Dialog.preconditions у turnin.
    item_turnin = Dialog(
        id="probe_turnin_item",
        role="turnin",
        task_id="probe_quest_c",
        preconditions=[HasItem(item_alias=PDA_ITEM)],
        phrases={
            0: _player_choice(0, "Готово.", "Done.", [1]),
            1: _npc_reply(
                1,
                "Принято.",
                "Accepted.",
                actions=[CompleteTask(task_id="probe_quest_c")],
            ),
        },
    )
    quest_c = Quest(
        id="probe_quest_c",
        dialog_ids=[item_turnin.id],
        stages={0: Stage(id=0)},
        return_to_giver_stage=0,
    )
    project_c = ModProject(
        name="probe c",
        mod_slug="probe",
        quests={quest_c.id: quest_c},
        dialogs={item_turnin.id: item_turnin},
    )
    report_c = ValidationReport()
    XrayLinter(None, report_c).validate(project_c)
    assert "XRAY-DLG-005" in _codes(report_c, Severity.WARNING), (
        "XRAY-DLG-005 должен срабатывать на HasItem в Dialog.preconditions"
    )

    # 4. Обновлённый XRAY-DLG-005: HasInfo/DontHasInfo на корне допустимы.
    info_turnin = Dialog(
        id="probe_turnin_info",
        role="turnin",
        task_id="probe_quest_d",
        preconditions=[
            HasInfo(info="probe_taken_d"),
            DontHasInfo(info="probe_done_d"),
        ],
        phrases={
            0: _player_choice(0, "Готово.", "Done.", [1]),
            1: _npc_reply(
                1,
                "Принято.",
                "Accepted.",
                preconditions=[HasItem(item_alias=PDA_ITEM)],
                actions=[CompleteTask(task_id="probe_quest_d")],
            ),
        },
    )
    quest_d = Quest(
        id="probe_quest_d",
        dialog_ids=[info_turnin.id],
        stages={0: Stage(id=0)},
        return_to_giver_stage=0,
        taken_info="probe_taken_d",
        complete_info="probe_done_d",
    )
    project_d = ModProject(
        name="probe d",
        mod_slug="probe",
        quests={quest_d.id: quest_d},
        dialogs={info_turnin.id: info_turnin},
    )
    report_d = ValidationReport()
    XrayLinter(None, report_d).validate(project_d)
    assert "XRAY-DLG-005" not in _codes(report_d, Severity.WARNING), (
        "обновлённый XRAY-DLG-005 не должен ругаться на HasInfo/DontHasInfo"
    )
    assert "XRAY-DIALOG-002" not in _codes(report_d, Severity.WARNING), (
        "info-гейт на <dialog> должен скрывать XRAY-DIALOG-002"
    )

    # 5. Story vs Warfare ветвление set_squad_target в LuaGenerator.
    warfare_quest = Quest(
        id="probe_warfare_order",
        stages={0: Stage(id=0)},
        on_init_actions=[
            SpawnSquad(
                squad_alias=probe_squad.id,
                smart_alias=SMART_MERC_SPAWN,
                mode="warfare",
            ),
            SetTarget(squad_alias=probe_squad.id, smart_alias=SMART_ATP),
        ],
        requires_warfare=True,
    )
    warfare_project = ModProject(
        name="probe warfare",
        mod_slug="probe",
        quests={warfare_quest.id: warfare_quest},
        squads={probe_squad.id: probe_squad},
    )
    warfare_script = LuaGenerator().generate_quests_script(
        warfare_project,
        script_name="probe_warfare_quests",
        mod_prefix="probe",
    )
    warfare_helper = _extract_lua_function(
        warfare_script, "set_squad_target("
    )
    assert "sim_squad_warfare.set_target" in warfare_helper, (
        "Warfare-проект должен генерировать sim_squad_warfare.set_target"
    )
    assert "squad.scripted_target = smart_name" not in warfare_helper, (
        "Warfare-ветка SetTarget не должна использовать story-хелпер"
    )


def verify_fallback_branches(project: ModProject) -> None:
    """Проверяет, что у каждой условной реплики есть fallback-сосед."""
    for dialog in project.dialogs.values():
        for phrase_id, phrase in dialog.phrases.items():
            children = list(phrase.next_phrases)
            # Fallback нужен только на узле выбора (несколько следующих реплик).
            if len(children) < 2:
                continue
            conditional = [
                child_id
                for child_id in children
                if dialog.phrases[child_id].preconditions
            ]
            if not conditional:
                continue
            fallback = [
                child_id
                for child_id in children
                if not dialog.phrases[child_id].preconditions
            ]
            assert fallback, (
                f"{dialog.id}: у реплики {phrase_id} нет fallback-ветки "
                f"без условий рядом с условными {conditional}"
            )

    # Явная проверка fallback-веток сдачи без предметов.
    for dialog_id, fallback_id in (
        ("starter_quest_turnin", 4),
        ("dolg_pered_derevney_turnin", 4),
        ("s2_dialog1", 4),
        (FREE_DIALOG_WOLF, 6),
        (TRADE_DIALOG, 6),
        (TRADE_DIALOG_FANAT, 6),
    ):
        dialog = project.dialogs[dialog_id]
        assert fallback_id in dialog.phrases
        assert not dialog.phrases[fallback_id].preconditions
        # У fallback-ветки должен быть ответ NPC, чтобы игрок понял ситуацию.
        next_ids = dialog.phrases[fallback_id].next_phrases
        assert next_ids, f"{dialog_id}: fallback {fallback_id} без ответа NPC"
        assert all(
            next_id % 2 == 1 for next_id in next_ids
        ), "Ответ NPC должен иметь нечётный ID"

    # Порядок реплик Anomaly: чётные ID — Игрок, нечётные — NPC.
    for dialog in project.dialogs.values():
        for phrase_id, phrase in dialog.phrases.items():
            for next_id in phrase.next_phrases:
                assert int(phrase_id) % 2 != int(next_id) % 2, (
                    f"{dialog.id}: {phrase_id}->{next_id} одного говорящего"
                )


def verify_built_files(project: ModProject, mod_root: Path) -> list[Path]:
    """Проверяет наличие и содержимое сгенерированных файлов мода."""
    warn_if_failed_gamedata(mod_root)
    expected = [
        mod_root / "configs" / "system.ltx",
        mod_root / "configs" / "creatures" / "spawn_sections.ltx",
        mod_root / "configs" / "creatures" / f"spawn_sections_{PROJECT_SLUG}.ltx",
        mod_root / "configs" / "gameplay" / f"character_desc_{PROJECT_SLUG}.xml",
        mod_root / "configs" / "gameplay" / f"dialogs_{PROJECT_SLUG}.xml",
        mod_root / "configs" / "gameplay" / f"npc_profile_{PROJECT_SLUG}.xml",
        mod_root / "configs" / "misc" / "squad_descr" / "squad_descr.ltx",
        mod_root / "configs" / "misc" / "squad_descr"
        / f"squad_descr_{PROJECT_SLUG}.ltx",
        mod_root / "configs" / "misc" / "task" / f"tm_{PROJECT_SLUG}.ltx",
        mod_root / "configs" / "text" / "rus" / f"st_{PROJECT_SLUG}.xml",
        mod_root / "configs" / "text" / "eng" / f"st_{PROJECT_SLUG}.xml",
        mod_root / "scripts" / f"{PROJECT_SLUG}_quests.script",
    ]
    for path in expected:
        assert path.is_file(), f"Не найден сгенерированный файл: {path}"

    dialogs_path = expected[4]
    character_path = expected[3]
    spawn_path = expected[2]
    squad_path = expected[7]
    task_path = expected[8]
    script_path = expected[11]

    script = _read_cp1251(script_path)
    dialogs_xml = _parse_cp1251_xml(dialogs_path)
    character_xml = _parse_cp1251_xml(character_path)
    spawn_ltx = _read_cp1251(spawn_path)
    squad_ltx = _read_cp1251(squad_path)
    task_ltx = _read_cp1251(task_path)

    all_generated_text = "\n".join(
        _read_cp1251(path)
        for path in sorted(mod_root.rglob("*"))
        if path.is_file()
    )

    dialog_by_id: dict[str, ET.Element] = {}
    dialog_id_counts: dict[str, int] = {}
    for dialog_el in dialogs_xml.findall("dialog"):
        dialog_id = dialog_el.get("id", "")
        dialog_by_id[dialog_id] = dialog_el
        dialog_id_counts[dialog_id] = dialog_id_counts.get(dialog_id, 0) + 1

    # --- 2.1. CustomNpc: spawn_point, default_talk, наследование полей ---
    npcs = create_npcs()
    assert len(npcs) >= 2
    for npc in npcs.values():
        dumped = npc.model_dump_json()
        assert "spawn_point" in dumped and npc.spawn_point in dumped
    assert NPC_WOLF_SPAWN_POINT not in all_generated_text
    assert NPC_FANAT_SPAWN_POINT not in all_generated_text

    for npc_id in (NPC_WOLF, NPC_FANAT):
        talk_id = f"{npc_id}_default_talk"
        assert talk_id in dialog_by_id, f"Не сгенерирован {talk_id}"
        assert dialog_id_counts[talk_id] == 1
        phrase_list = dialog_by_id[talk_id].find("phrase_list")
        assert phrase_list is not None
        phrases = phrase_list.findall("phrase")
        assert {p.get("id") for p in phrases} == {"0", "1"}
        phrase0 = next(p for p in phrases if p.get("id") == "0")
        next_el = phrase0.find("next")
        assert next_el is not None and (next_el.text or "").strip() == "1"
        assert phrase0.findtext("text", "").strip() == f"{talk_id}_phrase_0_text"

    characters = {
        ch.get("id", ""): ch
        for ch in character_xml.findall("specific_character")
    }
    expected_start_dialogs = {
        NPC_WOLF: WOLF_INITIAL_GREETING,
        NPC_FANAT: FANAT_INITIAL_GREETING,
    }
    for npc_id in (NPC_WOLF, NPC_FANAT):
        assert npc_id in characters
        ch = characters[npc_id]
        assert (
            (ch.findtext("start_dialog") or "").strip()
            == expected_start_dialogs[npc_id]
        )
        assert TEMPLATE_WOLF_START_DIALOG not in (ch.findtext("start_dialog") or "")
        assert TEMPLATE_FANAT_START_DIALOG not in (ch.findtext("start_dialog") or "")
        assert (ch.findtext("snd_config") or "").strip() == TEMPLATE_SND_CONFIG
        assert (ch.findtext("crouch_type") or "").strip() == TEMPLATE_CROUCH_TYPE
        actor_dialogs = [
            (el.text or "").strip() for el in ch.findall("actor_dialog")
        ]
        assert len(actor_dialogs) == len(set(actor_dialogs))
        assert "actor_break_dialog" in actor_dialogs
        assert f"{npc_id}_default_talk" in actor_dialogs
        # start_dialog не дублируется темой в общем пуле actor_dialog.
        assert expected_start_dialogs[npc_id] not in actor_dialogs
        if npc_id == NPC_WOLF:
            for dialog_id in (
                "starter_quest_take",
                "starter_quest_turnin",
                FREE_DIALOG_WOLF,
                TRADE_DIALOG,
            ):
                assert dialog_id in actor_dialogs
        else:
            for dialog_id in (
                "dolg_pered_derevney_take",
                "dolg_pered_derevney_turnin",
                ASSAULT_CHOICE_DIALOG,
                "s2_dialog1",
                FREE_DIALOG_FANAT,
                TRADE_DIALOG_FANAT,
            ):
                assert dialog_id in actor_dialogs

    # --- Стартовые диалоги: один раз, безусловные реплики, без выдачи квестов ---
    assert npcs[NPC_WOLF].start_dialog == WOLF_INITIAL_GREETING
    wolf_initial = project.dialogs.get(WOLF_INITIAL_GREETING)
    assert wolf_initial is not None, "Не создан wolf_initial_greeting"
    assert len(wolf_initial.preconditions) == 1
    assert (
        isinstance(wolf_initial.preconditions[0], DontHasInfo)
        and wolf_initial.preconditions[0].info == INFO_WOLF_GREETED
    ), "start_dialog Волка должен быть одноразовым"
    assert wolf_initial.npc_id is None, (
        "start_dialog не должен попадать в actor_dialog (npc_id не задаётся)"
    )
    assert wolf_initial.task_id == Q_STARTER
    assert sorted(wolf_initial.phrases) == [0, 1, 2]
    # В start_dialog: 0 NPC -> 1 Игрок -> 2 NPC.
    assert wolf_initial.phrases[0].text_ru == "Привет, сталкер. Что-то нужно?"
    assert wolf_initial.phrases[0].next_phrases == [1]
    assert wolf_initial.phrases[1].text_ru == "Привет, Волк."
    assert wolf_initial.phrases[1].next_phrases == [2]
    assert any(
        isinstance(action, GiveInfo) and action.info == INFO_WOLF_GREETED
        for action in wolf_initial.phrases[1].actions
    )
    assert wolf_initial.phrases[2].text_ru == "Слушаю."
    assert all(not phrase.preconditions for phrase in wolf_initial.phrases.values())

    assert npcs[NPC_FANAT].start_dialog == FANAT_INITIAL_GREETING
    initial = project.dialogs.get(FANAT_INITIAL_GREETING)
    assert initial is not None, "Не создан fanat_initial_greeting"
    assert len(initial.preconditions) == 1
    assert (
        isinstance(initial.preconditions[0], DontHasInfo)
        and initial.preconditions[0].info == INFO_FANAT_GREETED
    ), "start_dialog Фаната должен быть одноразовым"
    assert initial.npc_id is None, (
        "start_dialog не должен попадать в actor_dialog (npc_id не задаётся)"
    )
    assert initial.task_id == Q_DOLG
    assert sorted(initial.phrases) == [0, 1, 2]
    # В start_dialog: 0 NPC -> 1 Игрок -> 2 NPC.
    assert initial.phrases[0].text_ru == "Здравствуй. Что-то нужно?"
    assert initial.phrases[0].next_phrases == [1]
    assert initial.phrases[1].text_ru == "Привет, Фанат."
    assert initial.phrases[1].next_phrases == [2]
    assert any(
        isinstance(action, GiveInfo) and action.info == INFO_FANAT_GREETED
        for action in initial.phrases[1].actions
    )
    assert initial.phrases[2].text_ru == "Слушаю."
    assert all(not phrase.preconditions for phrase in initial.phrases.values())

    # Рудименты про «отчёт Волка» в диалогах Фаната удалены: ветка
    # fanat_waiting больше не создаётся и не попадает в артефакты.
    assert "fanat_waiting" not in project.dialogs
    for rudiment in (
        "fanat_waiting",
        "Волк ещё не передавал отчёт",
        "Has Wolf sent the report yet",
        "Пока нет. Сначала поговори с Волком",
        "Not yet. Talk to Wolf first",
    ):
        assert rudiment not in all_generated_text, (
            f"Рудимент про отчёт Волка остался в артефактах: {rudiment}"
        )
    assert "wolf_status" not in project.dialogs

    # Второй квест скрыт до отчёта Волка именно на уровне темы actor_dialog.
    dolg_take_model = project.dialogs["dolg_pered_derevney_take"]
    assert any(
        isinstance(cond, HasInfo) and cond.info == INFO_WOLF_REPORTED
        for cond in dolg_take_model.preconditions
    ), "dolg_pered_derevney_take должен требовать INFO_WOLF_REPORTED"
    assert WOLF_INITIAL_GREETING in dialog_by_id
    assert FANAT_INITIAL_GREETING in dialog_by_id
    assert f'id="{NPC_FANAT}"' in _read_cp1251(character_path)

    assert f"[{NPC_WOLF}]" in spawn_ltx
    assert f"[{NPC_FANAT}]" in spawn_ltx
    assert "spawn_point" not in spawn_ltx
    assert "spawn_point" not in _read_cp1251(character_path)
    assert f"spawn_point = {SQUAD_VILLAGE_SPAWN_POINT}" in squad_ltx

    # Модульная область Lua (проект достаточно большой).
    assert "local M = {}" in script
    assert "M.QUESTS = {" in script

    # --- 2.2. Нелинейный квест с ранней сдачей ---
    assert "return_stage = 1" in script
    assert "complete_stage = 1" in script
    assert "turnin_dialog = true" in script
    assert "last_stage = 2" in script
    assert "if quest.return_stage >= 0 and not quest.turnin_dialog" in script
    assert "local complete_stage = quest.complete_stage or -1" in script
    assert "if (tsk.stage or 0) < complete_stage then" in script
    assert "elseif (tsk.stage or 0) < (quest.last_stage or 0) then" in script

    dolg = project.quests[Q_DOLG]
    assert dolg.return_to_giver_stage == 1
    assert sorted(dolg.stages) == [0, 1, 2]
    assert dolg.stages[2].target_alias == NPC_FANAT
    assert not any(
        isinstance(action, SpawnNpcItem)
        for action in dolg.stages[2].on_start_actions
    ), (
        "КПК должен спавниться только на лидере отряда (SpawnNpcItem), "
        "без автовыдачи на этапе 2"
    )
    assert any(
        isinstance(action, GiveInfo) and action.info == INFO_ATP_CLEARED
        for action in dolg.stages[2].on_start_actions
    ), "На этапе 2 должен выдаваться поршень завершения штурма"
    assert f"[{Q_DOLG}]" in task_ltx
    dolg_ltx_start = task_ltx.index(f"[{Q_DOLG}]")
    next_section = task_ltx.find("\n[", dolg_ltx_start + 1)
    dolg_ltx = task_ltx[dolg_ltx_start : next_section if next_section != -1 else None]
    assert any(
        line.strip().startswith("stage_complete") and line.strip().endswith("= 3")
        for line in dolg_ltx.splitlines()
    )

    # --- 2.3. Story-спавн наёмников и уникальные ключи идемпотентности ---
    stage1 = dolg.stages[1]
    spawn_indices = [
        index
        for index, action in enumerate(stage1.on_start_actions, start=1)
        if isinstance(action, SpawnSquad) and action.mode == "story"
    ]
    assert spawn_indices == [1], (
        "На старте этапа АТП спавнятся только наёмники; союзники "
        "появляются из ветки диалога выбора"
    )
    assert stage1.on_start_actions[0].squad_alias == SQUAD_MERCS
    assert '"story_spawn"' in script
    assert 'stage_key(quest, stage_idx, "story_spawn")' in script
    assert '.. "_" .. tostring(action_index)' in script
    assert (
        'stage_key(quest, stage, "story_spawn") .. "_" .. tostring(i)'
        in script
    )
    assert "story_objects.register(squad.id, story_id)" in script
    assert SQUAD_MERCS in script and SQUAD_LONERS in script

    # --- 2.4. SetTarget в Story-режиме и ветвление Story vs Warfare ---
    set_target_actions = [
        action for action in stage1.on_start_actions if isinstance(action, SetTarget)
    ]
    assert len(set_target_actions) == 1
    assert set_target_actions[0].squad_alias == SQUAD_MERCS
    assert set_target_actions[0].smart_alias == SMART_ATP
    story_helper = _extract_lua_function(script, "set_squad_target(")
    assert "squad.scripted_target = smart_name" in story_helper
    assert "squad.stay_time = nil" in story_helper
    assert "squad.force_online = true" in story_helper
    assert "sim_squad_warfare.set_target" not in story_helper
    assert 'elseif kind == "set_target" then' in script
    assert "set_squad_target(spec.squad, spec.smart)" in script

    # --- 2.5. Награды из диалогов через dialogs.relocate_* ---
    assert "give_item_dialog" in script
    assert "dialogs.relocate_item_section_to_actor" in script
    assert "give_money_dialog" in script
    assert "dialogs.relocate_money_to_actor" in script
    assert (
        "give_item_dialog(spec.item, spec.count, actor or db.actor, npc)"
        in script
    )
    assert (
        "give_money_dialog(spec.amount, actor or db.actor, npc)" in script
    )

    trade_dialog_xml = dialog_by_id[TRADE_DIALOG]
    trade_phrase2_xml = next(
        p
        for p in trade_dialog_xml.find("phrase_list").findall("phrase")
        if p.get("id") == "2"
    )
    trade_actions = trade_phrase2_xml.findall("action")
    assert len(trade_actions) == 1
    assert (trade_actions[0].text or "").strip() == (
        "dialogs.wolf_ammo_deal_phrase_2_action"
    )
    assert any(
        (n.text or "").strip() == "1"
        for n in trade_phrase2_xml.findall("next")
    ), "Многоразовая торговля должна возвращать к реплике 1"

    greeting_action_fn = _extract_lua_function(
        script, "function wolf_greeting_phrase_3_action("
    )
    assert 'kind = "give_money"' in greeting_action_fn
    assert 'kind = "take_item"' in greeting_action_fn
    assert "npc" in greeting_action_fn

    # --- 2.6. actor_item_fix на нечётной реплике NPC ---
    assert "local obj = db.actor or actor" in script
    assert "take_item(spec.item, spec.count, db.actor)" in script
    precondition_fn = _extract_lua_function(
        script, "function wolf_greeting_phrase_3_precondition("
    )
    assert "eval_conditions(" in precondition_fn
    assert "db.actor or actor" in precondition_fn
    s2_phrase2 = next(
        p
        for p in dialog_by_id["s2_dialog1"].find("phrase_list").findall("phrase")
        if p.get("id") == "2"
    )
    assert s2_phrase2.find("precondition") is not None
    assert s2_phrase2.find("action") is not None

    # --- 2.7. Валидаторы XRAY-* ---
    verify_validator_rules()

    # --- 1.1. Свободный пул диалогов после сюжетных ---
    free_ids = (
        FREE_DIALOG_WOLF,
        FREE_DIALOG_FANAT,
        TRADE_DIALOG,
        TRADE_DIALOG_FANAT,
        f"{NPC_WOLF}_default_talk",
        f"{NPC_FANAT}_default_talk",
    )
    for dialog_id in free_ids:
        assert dialog_id in dialog_by_id, f"Свободный диалог {dialog_id} не сгенерирован"
    expected_free_gates = {
        FREE_DIALOG_WOLF: INFO_WOLF_DONE,
        TRADE_DIALOG: INFO_WOLF_DONE,
        FREE_DIALOG_FANAT: INFO_FANAT_DONE,
        TRADE_DIALOG_FANAT: INFO_FANAT_DONE,
    }
    for dialog_id, gate_info in expected_free_gates.items():
        model_dialog = project.dialogs[dialog_id]
        assert model_dialog.task_id is None
        assert any(
            isinstance(cond, HasInfo) and cond.info == gate_info
            for cond in model_dialog.preconditions
        ), (
            f"Свободный диалог {dialog_id} должен быть скрыт до {gate_info}"
        )
    for npc_id in (NPC_WOLF, NPC_FANAT):
        default_talk = project.dialogs[f"{npc_id}_default_talk"]
        assert not default_talk.preconditions

    # --- 1.2. Fallback-ветки и корректный порядок реплик ---
    verify_fallback_branches(project)

    # --- 1.2a. Нелинейный выбор у Фаната: соло vs союзный отряд ---
    choice = project.dialogs.get(ASSAULT_CHOICE_DIALOG)
    assert choice is not None, "Не создан диалог выбора тактики штурма АТП"
    assert choice.npc_id == NPC_FANAT
    assert choice.task_id == Q_DOLG
    assert choice.role == "branch"
    assert ASSAULT_CHOICE_DIALOG in project.quests[Q_DOLG].dialog_ids
    assert any(
        isinstance(cond, HasInfo) and cond.info == INFO_FANAT_REPORTED
        for cond in choice.preconditions
    ), "Диалог выбора должен появляться после этапа медикаментов"
    assert any(
        isinstance(cond, DontHasInfo) and cond.info == INFO_ASSAULT_SOLO
        for cond in choice.preconditions
    )
    assert any(
        isinstance(cond, DontHasInfo) and cond.info == INFO_ASSAULT_SQUAD
        for cond in choice.preconditions
    )

    solo_phrase = next(
        phrase
        for phrase in choice.phrases.values()
        if phrase.text_ru == "Штурмую один"
    )
    squad_phrase = next(
        phrase
        for phrase in choice.phrases.values()
        if phrase.text_ru == "Призову подкрепление"
    )
    assert any(
        isinstance(action, GiveInfo) and action.info == INFO_ASSAULT_SOLO
        for action in solo_phrase.actions
    ), "Соло-ветка должна запускать соло-версию задания"
    assert not any(
        isinstance(action, SpawnSquad) for action in solo_phrase.actions
    ), "Соло-ветка не должна спавнить союзный отряд"
    assert any(
        isinstance(action, GiveInfo) and action.info == INFO_ASSAULT_SQUAD
        for action in squad_phrase.actions
    )
    assert any(
        isinstance(action, GiveInfo) and action.info == INFO_ASSAULT_PLANNED
        for action in solo_phrase.actions + squad_phrase.actions
    )
    assert any(
        isinstance(action, GiveInfo) and action.info == INFO_ASSAULT_PLANNED
        for action in squad_phrase.actions
    )
    ally_spawn = next(
        (
            action
            for action in squad_phrase.actions
            if isinstance(action, SpawnSquad)
        ),
        None,
    )
    assert ally_spawn is not None, "Ветка Б должна спавнить союзный отряд"
    assert ally_spawn.mode == "story"
    assert ally_spawn.squad_alias == SQUAD_LONERS
    assert ally_spawn.smart_alias == SMART_LONER_SPAWN
    assert project.squads[SQUAD_LONERS].spawn_point == SQUAD_VILLAGE_SPAWN_POINT
    ally_target = next(
        (
            action
            for action in squad_phrase.actions
            if isinstance(action, SetTarget)
        ),
        None,
    )
    assert ally_target is not None, "Ветка Б должна направлять отряд к АТП"
    assert ally_target.squad_alias == SQUAD_LONERS
    assert ally_target.smart_alias == SMART_ATP
    spawn_pos = squad_phrase.actions.index(ally_spawn)
    target_pos = squad_phrase.actions.index(ally_target)
    assert spawn_pos < target_pos, "SetTarget должен идти после SpawnSquad"

    ally_model = project.squads[SQUAD_LONERS]
    assert ally_model.faction == "stalker"
    assert ally_model.relationship == "friend", (
        "Союзный отряд не должен атаковать игрока"
    )
    expected_ally_looks = [
        "sim_default_stalker_2",
        "sim_default_stalker_2",
        "sim_default_stalker_3",
        "sim_default_stalker_3",
        "sim_default_stalker_3",
        "sim_default_stalker_4",
        "sim_default_stalker_4",
    ]
    assert ally_model.npc_random == expected_ally_looks
    assert len(ally_model.npc_random) >= max(ally_model.npc_in_squad)
    assert ally_model.npc_in_squad == [7, 7]
    assert ally_model.target_smart == SMART_ATP
    assert ally_model.story_id == SQUAD_LONERS

    assert stage1.target_alias == "", (
        "Метка основного задания должна браться из target_squad_id"
    )
    assert stage1.target_squad_id == SQUAD_MERCS, (
        "Основная метка должна быть на отряде наёмников (командире с КПК)"
    )
    assert f'target_squad = "{SQUAD_MERCS}"' in script
    ally_support = project.quests.get(Q_ALLY_SUPPORT)
    assert ally_support is not None, (
        "Не создано задание-метка на союзном отряде"
    )
    assert ally_support.stages[0].target_squad_id == SQUAD_LONERS
    assert any(
        isinstance(action, GiveTask) and action.task_id == Q_ALLY_SUPPORT
        for action in squad_phrase.actions
    ), "Ветка Б должна выдавать задание-метку на отряд"
    assert f'target_squad = "{SQUAD_LONERS}"' in script
    assert any(
        isinstance(cond, HasInfo) and cond.info == INFO_ASSAULT_PLANNED
        for cond in dolg.transfer_conditions[1]["complete"]
    ), "Этап штурма должен синхронизироваться с выбором через HasInfo"

    choice_xml = dialog_by_id[ASSAULT_CHOICE_DIALOG]
    choice_xml_phrase_ids = {
        p.get("id") for p in choice_xml.find("phrase_list").findall("phrase")
    }
    assert {"2", "4"} <= choice_xml_phrase_ids
    choice_squad_xml = next(
        p
        for p in choice_xml.find("phrase_list").findall("phrase")
        if p.get("id") == "4"
    )
    choice_squad_action = choice_squad_xml.find("action")
    assert choice_squad_action is not None
    assert (choice_squad_action.text or "").strip() == (
        f"dialogs.{ASSAULT_CHOICE_DIALOG}_phrase_4_action"
    )
    choice_action_fn = _extract_lua_function(
        script, f"function {ASSAULT_CHOICE_DIALOG}_phrase_4_action("
    )
    assert 'kind = "spawn_story_squad"' in choice_action_fn
    assert 'kind = "set_target"' in choice_action_fn
    assert 'kind = "give_task"' in choice_action_fn
    assert Q_ALLY_SUPPORT in choice_action_fn
    assert f'squad = "{SQUAD_LONERS}"' in choice_action_fn
    assert f'smart = "{SMART_LONER_SPAWN}"' in choice_action_fn
    assert f'smart = "{SMART_ATP}"' in choice_action_fn
    assert {el.text for el in choice_squad_xml.findall("give_info")} == {
        INFO_ASSAULT_SQUAD,
        INFO_ASSAULT_PLANNED,
    }

    ally_ltx_start = squad_ltx.index(f"[{SQUAD_LONERS}]")
    next_ally_section = squad_ltx.find("\n[", ally_ltx_start + 1)
    ally_ltx = squad_ltx[
        ally_ltx_start : next_ally_section if next_ally_section != -1 else None
    ]
    assert f"[{SQUAD_LONERS}]:online_offline_group" in ally_ltx, (
        "Story-отряд не должен наследовать common = true от ванильного "
        "шаблона отряда"
    )
    assert "common" not in ally_ltx
    assert "faction = stalker" in ally_ltx
    assert "relationship = friend" in ally_ltx
    assert (
        "npc_random = sim_default_stalker_2, sim_default_stalker_2, "
        "sim_default_stalker_3, sim_default_stalker_3, "
        "sim_default_stalker_3, sim_default_stalker_4, "
        "sim_default_stalker_4"
    ) in ally_ltx
    assert f"target_smart = {SMART_ATP}" in ally_ltx
    assert f"spawn_point = {SQUAD_VILLAGE_SPAWN_POINT}" in ally_ltx
    assert f"story_id = {SQUAD_LONERS}" in ally_ltx

    # --- 1.3. Многоразовая торговля без скрытых счётчиков ---
    trade = project.dialogs[TRADE_DIALOG]
    assert any(
        isinstance(cond, HasInfo) and cond.info == INFO_WOLF_DONE
        for cond in trade.preconditions
    )
    trade_phrase2 = trade.phrases[2]
    assert 1 in trade_phrase2.next_phrases, "Цикл торговли должен вести на 1"
    assert not any(
        isinstance(action, GiveInfo)
        for phrase in trade.phrases.values()
        for action in phrase.actions
    ), "Многоразовая торговля не должна гейтиться GiveInfo"

    # --- 1.4. Bridge-этап starter_quest и выдача INFO_WOLF_REPORTED ---
    starter = project.quests[Q_STARTER]
    assert sorted(starter.stages) == [0, 1]
    bridge = starter.stages[1]
    assert "Фанату" in bridge.title_ru or "Фанату" in bridge.descr_ru
    assert bridge.target_alias == NPC_FANAT
    assert any(
        isinstance(action, GiveInfo) and action.info == INFO_WOLF_REPORTED
        for action in bridge.on_start_actions
    ), "INFO_WOLF_REPORTED должен выдаваться на bridge-этапе 1"
    report_givers = [
        owner
        for owner, actions in _iter_project_actions(project)
        for action in actions
        if isinstance(action, GiveInfo) and action.info == INFO_WOLF_REPORTED
    ]
    assert report_givers == [f"{Q_STARTER}.stage_1.on_start"], (
        "INFO_WOLF_REPORTED должен выдаваться ровно один раз — на этапе 1"
    )
    assert f'info = "{INFO_WOLF_REPORTED}"' in script
    assert f'info = "{INFO_WOLF_SUPPLIES}"' in script

    # Награда Волка выдаётся сразу при сдаче медикаментов действием на
    # последней реплике turnin-диалога, а не через Quest.reward_money (квест
    # завершается позже — при взятии второго квеста у Фаната).
    assert not starter.reward_money, (
        "У starter_quest не должно быть reward_money: награда на реплике Волка"
    )
    starter_turnin_model = project.dialogs["starter_quest_turnin"]
    reward_phrase = starter_turnin_model.phrases[3]
    assert any(
        isinstance(action, GiveMoney)
        and action.amount == STARTER_REWARD_MONEY
        for action in reward_phrase.actions
    ), "Награда должна быть действием GiveMoney на реплике 3 Волка"
    reward_phrase_xml = next(
        p
        for p in dialog_by_id["starter_quest_turnin"].find("phrase_list").findall("phrase")
        if p.get("id") == "3"
    )
    assert reward_phrase_xml.find("action") is not None
    reward_fn = _extract_lua_function(
        script, "function starter_quest_turnin_phrase_3_action("
    )
    assert 'kind = "give_money"' in reward_fn
    assert f"amount = {STARTER_REWARD_MONEY}" in reward_fn

    assert f"[{Q_STARTER}]" in task_ltx
    starter_start = task_ltx.index(f"[{Q_STARTER}]")
    starter_end = task_ltx.find("\n[", starter_start + 1)
    starter_ltx = task_ltx[starter_start : starter_end if starter_end != -1 else None]
    assert any(
        line.strip().startswith("stage_complete") and line.strip().endswith("= 2")
        for line in starter_ltx.splitlines()
    )

    # --- 1.5. return_to_giver_stage и понятность автоперехода ---
    assert dolg.stages[1].msg_complete_ru, (
        "У этапа с автопереходом должно быть понятное сообщение игроку"
    )
    fanat_greeting = project.dialogs[FREE_DIALOG_FANAT]
    assert any(
        HasInfo(info=INFO_MERCS_DEAD) in phrase.preconditions
        for phrase in fanat_greeting.phrases.values()
    ), "fanat_greeting должен информировать о зачистке АТП"
    assert any(
        isinstance(cond, HasInfo) and cond.info == INFO_FANAT_DONE
        for cond in fanat_greeting.preconditions
    )
    greeting_texts = " ".join(
        phrase.text_ru for phrase in fanat_greeting.phrases.values()
    )
    assert "Как дела?" in greeting_texts
    assert "что нового?" in greeting_texts.lower()
    fanat_trade = project.dialogs[TRADE_DIALOG_FANAT]
    assert any(
        isinstance(cond, HasInfo) and cond.info == INFO_FANAT_DONE
        for cond in fanat_trade.preconditions
    )
    assert 1 in fanat_trade.phrases[2].next_phrases, (
        "Торговля Фаната должна быть многоразовой (возврат к реплике 1)"
    )

    # --- 1.6. Спавн наёмников сразу на АТП и вызов spawn ---
    merc_spawn = next(
        action
        for action in stage1.on_start_actions
        if isinstance(action, SpawnSquad) and action.squad_alias == SQUAD_MERCS
    )
    assert merc_spawn.smart_alias == SMART_ATP
    assert SMART_ATP == "esc_smart_terrain_7_11"
    assert merc_spawn.smart_alias != SMART_VILLAGE
    mercs_ltx_start = squad_ltx.index(f"[{SQUAD_MERCS}]")
    mercs_ltx = squad_ltx[mercs_ltx_start:]
    assert "npc_in_squad = 6, 7" in mercs_ltx
    assert "npc_random = sim_default_killer_3, sim_default_killer_4" in mercs_ltx
    assert f'smart = "{SMART_ATP}"' in script
    assert (
        "set_squad_target(spec.squad, spec.smart)" in script
    )
    assert 'kind = "spawn_story_squad"' in script
    assert "spawn_story_squad(spec.smart, spec.squad, quest_id, once_key, spec.hold, spec.story_id)" in script
    assert "SIMBOARD:create_squad(base, section)" in script

    return expected


def warn_if_failed_gamedata(mod_root: Path) -> list[Path]:
    """Предупреждает, если рядом с успешной сборкой остался брак.

    Args:
        mod_root (Path): Каталог ``output/test_sdk_v3/gamedata``.

    Returns:
        list[Path]: Найденные каталоги ``failed_gamedata_*``.
    """
    project_dir = mod_root.parent
    failed = sorted(project_dir.glob("failed_gamedata_*"))
    if failed:
        for path in failed:
            print(
                "ПРЕДУПРЕЖДЕНИЕ: обнаружен сохранённый брак сборки: "
                f"{path}",
                file=sys.stderr,
            )
    return failed


def main() -> None:
    """Собирает проект в output/test_sdk_v3/gamedata и выполняет проверки."""
    project, mod_root = build_mod()
    verify_strict_validation(create_project())
    verify_built_files(project, mod_root)


if __name__ == "__main__":
    main()
