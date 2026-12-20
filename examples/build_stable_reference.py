"""Stable AQM reference build.

This script is the new golden standard for the restored stable core.  It is
based on the working two-chapter SDK demo from ``test_aqm_sdk`` and uses only
Stable Core features:

* custom NPCs (``CustomNpc`` + ``spawn_smart`` + ``template_npc_id``);
* a custom Story squad with ``template_squad_id`` and a custom commander;
* two linked quests with take/turn-in dialogs, stage transfer and rewards via
  ``Quest.reward_money`` / ``Quest.reward_item_alias``;
* ``ClearSmart`` + ``SpawnSquad(mode="story")`` ordering.

Frozen functionality (see ``docs/API_v3.md``) is intentionally NOT used
here: rewards are configured only through ``Quest.reward_*`` and
``Quest.on_complete_actions``, and ``Dialog.preconditions`` contains only
``HasInfo`` / ``DontHasInfo``.

Run from the repository root::

    python examples/build_stable_reference.py

The build is written to ``output/stable_reference/gamedata``.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder  # noqa: E402
from aqm.core.models import (  # noqa: E402
    ClearSmart,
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
    ModProject,
    Phrase,
    Quest,
    RemoveItem,
    RemoveSquad,
    SpawnSquad,
    Stage,
)

PROJECT_NAME = "stable_reference"
MOD_SLUG = "aqmdemo"
MOD_TITLE = "AQM Demo: The Courier"

# ---------------------------------------------------------------------------
# Namespace (same as the working test_aqm_sdk reference)
# ---------------------------------------------------------------------------

QUEST_ID = "aqmdemo_ch1_courier"
TAKE_DIALOG_ID = "aqmdemo_ch1_take"
COURIER_DIALOG_ID = "aqmdemo_ch1_courier_talk"
TURNIN_DIALOG_ID = "aqmdemo_ch1_turnin"
TRADE_DIALOG_ID = "aqmdemo_ch1_envoy_trade"

ENVOY_ID = "aqmdemo_envoy"
COURIER_LEADER_ID = "aqmdemo_ch1_courier_leader"
COURIER_SQUAD_ID = "aqmdemo_ch1_courier_squad"

INFO_TAKEN = "aqmdemo_ch1_taken"
INFO_PACKAGE = "aqmdemo_ch1_package_taken"
INFO_DONE = "aqmdemo_ch1_done"

GIVER_SMART = "esc_smart_terrain_2_12"
COURIER_SPAWN_SMART = "esc_smart_terrain_5_6"
COURIER_SMART = "esc_smart_terrain_5_7"
GIVER_LOCATION = "escape"
QUEST_ITEM = "device_pda"
TRADE_ITEM = "bandage"
REWARD_ITEM = "wpn_ak74"
NPC_ALIAS = "escape.envoy_kovach"

# Chapter 2 namespace
CH1_DONE = INFO_DONE
QUEST2_ID = "aqmdemo_ch2_outpost"
TAKE2_DIALOG_ID = "aqmdemo_ch2_take"
TURNIN2_DIALOG_ID = "aqmdemo_ch2_turnin"

GUIDE_ID = "aqmdemo_ch2_guide"
MERC_LEADER_ID = "aqmdemo_ch2_merc_leader"
MERC_SQUAD_ID = "aqmdemo_ch2_merc_squad"

INFO2_TAKEN = "aqmdemo_ch2_taken"
INFO2_DONE = "aqmdemo_ch2_done"

GUIDE_SMART = "esc_smart_terrain_2_12"
OUTPOST_SMART = "esc_smart_terrain_7_11"
MERC_SPAWN_SMART = "esc_smart_terrain_6_6"
GIVER_LOCATION = "escape"
REWARD2_ITEM = "medkit_army"
NPC2_ALIAS = "escape.guide_zakhar"


def _create_chapter1() -> ModProject:
    """Chapter 1: the courier and the missing package."""

    envoy = CustomNpc(
        id=ENVOY_ID,
        character_profile=ENVOY_ID,
        template_npc_id="esc_2_12_stalker_wolf",
        name_ru="Посланник Ковач",
        name_en="Envoy Kovach",
        faction="stalker",
        story_id=ENVOY_ID,
        immortal=True,
        money_infinitive=True,
        spawn_smart=GIVER_SMART,
    )

    courier_leader = CustomNpc(
        id=COURIER_LEADER_ID,
        character_profile=COURIER_LEADER_ID,
        template_npc_id="esc_2_12_stalker_fanat",
        name_ru="Курьер Шустрый",
        name_en="Courier Shustry",
        faction="stalker",
        story_id=COURIER_LEADER_ID,
        immortal=True,
    )

    courier_squad = CustomSquad(
        id=COURIER_SQUAD_ID,
        faction="stalker",
        template_squad_id="stalker_sim_squad_advanced",
        npc=[COURIER_LEADER_ID, "sim_default_stalker_1", "sim_default_stalker_2"],
        npc_in_squad=[3, 3],
        target_smart=COURIER_SMART,
        relationship="friend",
        story_id=COURIER_SQUAD_ID,
    )

    quest = Quest(
        id=QUEST_ID,
        npc_id=ENVOY_ID,
        giver_npc_id=ENVOY_ID,
        npc_location=GIVER_LOCATION,
        dialog_id=TAKE_DIALOG_ID,
        dialog_ids=[TAKE_DIALOG_ID, COURIER_DIALOG_ID, TURNIN_DIALOG_ID],
        title_ru="Пропавший курьер",
        title_en="The Missing Courier",
        descr_ru=(
            "Посланник Ковач потерял связь с курьером Шустрым. Найдите отряд "
            "курьера на Старой ферме, заберите у командира посылку и верните "
            "её Ковачу."
        ),
        descr_en=(
            "Envoy Kovach lost contact with Courier Shustry. Find the courier "
            "squad at the Old Farm, take the package from its commander and "
            "return to Kovach for a reward."
        ),
        is_storyline=True,
        stages={
            0: Stage(
                id=0,
                title_ru="Найти курьера Шустрого",
                title_en="Find Courier Shustry",
                descr_ru=(
                    "Отряд курьера должен быть на Старой ферме. Найдите "
                    "командира и заберите у него посылку для Ковача."
                ),
                descr_en=(
                    "The courier squad should be at the Old Farm. Find its "
                    "commander and take the package for Kovach."
                ),
                target_alias=COURIER_SMART,
            ),
            1: Stage(
                id=1,
                title_ru="Вернуться к посланнику Ковачу",
                title_en="Return to Envoy Kovach",
                descr_ru=(
                    "Посылка у вас. Вернитесь в деревню новичков и отдайте "
                    "её посланнику Ковачу."
                ),
                descr_en=(
                    "The package is yours. Return to the rookie village and "
                    "hand it to Envoy Kovach."
                ),
                target_alias=ENVOY_ID,
                on_start_actions=[GiveItem(item_alias=QUEST_ITEM, count=1)],
            ),
        },
        on_init_actions=[
            SpawnSquad(
                squad_alias=COURIER_SQUAD_ID,
                smart_alias=COURIER_SPAWN_SMART,
                mode="story",
            ),
        ],
        on_fail_actions=[
            RemoveSquad(squad_alias=COURIER_SQUAD_ID),
            RemoveItem(item_alias=QUEST_ITEM, count=1),
        ],
        transfer_conditions={
            0: {"complete": [HasInfo(info=INFO_PACKAGE)]},
        },
        reward_money=50000,
        reward_item_alias=REWARD_ITEM,
        reward_item_count=1,
        complete_info=INFO_DONE,
        taken_info=INFO_TAKEN,
        cleanup_infos=[INFO_PACKAGE],
    )

    take_dialog = Dialog(
        id=TAKE_DIALOG_ID,
        npc_alias=NPC_ALIAS,
        npc_id=ENVOY_ID,
        npc_location=GIVER_LOCATION,
        task_id=QUEST_ID,
        role="take",
        preconditions=[DontHasInfo(info=INFO_TAKEN)],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Ковач, у тебя есть работа для сталкера?",
                text_en="Kovach, do you have work for a stalker?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru=(
                    "Есть. Мой курьер Шустрый пропал на Старой ферме. "
                    "Сходи туда и забери посылку."
                ),
                text_en=(
                    "I do. My courier Shustry went missing at the Old Farm. "
                    "Go there and bring the package back."
                ),
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Я найду его. Жди посылку.",
                text_en="I will find him. Wait for the package.",
                actions=[GiveTask(task_id=QUEST_ID)],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Шустрый ждёт на Старой ферме. Не подведи.",
                text_en="Shustry is waiting at the Old Farm. Do not fail me.",
            ),
            4: Phrase(
                id=4,
                text_ru="Позже. Сначала проверю снаряжение.",
                text_en="Later. I need to check my gear first.",
            ),
        },
    )

    courier_dialog = Dialog(
        id=COURIER_DIALOG_ID,
        npc_alias="escape.courier_shustry",
        npc_id=COURIER_LEADER_ID,
        npc_location=GIVER_LOCATION,
        task_id=QUEST_ID,
        role="branch",
        preconditions=[
            HasInfo(info=INFO_TAKEN),
            DontHasInfo(info=INFO_PACKAGE),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Шустрый? Ковач послал меня за посылкой.",
                text_en="Shustry? Kovach sent me for the package.",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru=(
                    "Живой, значит. Держи, здесь всё, что осталось от груза. "
                    "Передай Ковачу лично."
                ),
                text_en=(
                    "So I am still alive. Here, this is all that is left of "
                    "the cargo. Give it to Kovach in person."
                ),
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Забираю посылку. Береги людей.",
                text_en="I will take the package. Keep your people safe.",
                actions=[
                    GiveItem(item_alias=QUEST_ITEM, count=1),
                    GiveInfo(info=INFO_PACKAGE),
                ],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Иди к Ковачу. И не открывай ПДА по дороге.",
                text_en="Go to Kovach. And do not open the PDA on the way.",
            ),
            4: Phrase(
                id=4,
                text_ru="Сначала осмотрюсь. Потом поговорим.",
                text_en="Let me look around first. We will talk later.",
            ),
        },
    )

    turnin_dialog = Dialog(
        id=TURNIN_DIALOG_ID,
        npc_alias=NPC_ALIAS,
        npc_id=ENVOY_ID,
        npc_location=GIVER_LOCATION,
        task_id=QUEST_ID,
        role="turnin",
        phrases={
            0: Phrase(
                id=0,
                text_ru="Ковач, я принёс посылку от Шустрого.",
                text_en="Kovach, I brought the package from Shustry.",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Показывай. Что там с курьером?",
                text_en="Show me. What about the courier?",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Шустрый жив. Вот его ПДА.",
                text_en="Shustry is alive. Here is his PDA.",
                preconditions=[
                    HasItem(item_alias=QUEST_ITEM, count=1),
                    HasInfo(info=INFO_PACKAGE),
                ],
                actions=[
                    RemoveItem(item_alias=QUEST_ITEM, count=1),
                    CompleteTask(task_id=QUEST_ID),
                ],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Хорошая работа. Держи награду.",
                text_en="Good work. Here is your reward.",
            ),
            4: Phrase(
                id=4,
                text_ru="Пока не могу отдать. Посылка ещё не у меня.",
                text_en="I cannot hand it over yet. I do not have the package.",
            ),
        },
    )

    # --- non-quest trade dialog ----------------------------------------
    trade_dialog = Dialog(
        id=TRADE_DIALOG_ID,
        npc_alias=NPC_ALIAS,
        npc_id=ENVOY_ID,
        npc_location=GIVER_LOCATION,
        task_id=None,
        role="branch",
        # Dialog-level HasItem generates _can_take and hides the branch
        # whenever the player has no bandage.
        preconditions=[HasItem(item_alias=TRADE_ITEM, count=1)],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Ковач, купишь лишний бинт?",
                text_en="Kovach, want to buy a spare bandage?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Давай. Двести пятьдесят за штуку.",
                text_en="Sure. Two hundred fifty for one.",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Держи бинт.",
                text_en="Here is the bandage.",
                actions=[
                    RemoveItem(item_alias=TRADE_ITEM, count=1),
                    GiveMoney(amount=250),
                ],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Спасибо. Заходи ещё.",
                text_en="Thanks. Come again.",
            ),
            4: Phrase(
                id=4,
                text_ru="Передумал. Оставлю себе.",
                text_en="Changed my mind. I will keep it.",
            ),
        },
    )

    return ModProject(
        name=PROJECT_NAME,
        mod_slug=MOD_SLUG,
        mod_title=MOD_TITLE,
        required_mods=[],
        npcs={envoy.id: envoy, courier_leader.id: courier_leader},
        squads={courier_squad.id: courier_squad},
        quests={quest.id: quest},
        dialogs={
            take_dialog.id: take_dialog,
            courier_dialog.id: courier_dialog,
            turnin_dialog.id: turnin_dialog,
            trade_dialog.id: trade_dialog,
        },
    )


def _create_chapter2() -> ModProject:
    """Chapter 2: the mercenaries at the ATP."""

    guide = CustomNpc(
        id=GUIDE_ID,
        character_profile=GUIDE_ID,
        template_npc_id="esc_2_12_stalker_fanat",
        name_ru="Проводник Захар",
        name_en="Guide Zakhar",
        faction="stalker",
        story_id=GUIDE_ID,
        immortal=True,
        spawn_smart=GUIDE_SMART,
    )

    merc_leader = CustomNpc(
        id=MERC_LEADER_ID,
        character_profile=MERC_LEADER_ID,
        template_npc_id="esc_2_12_stalker_wolf",
        name_ru="Наёмник Гюрза",
        name_en="Mercenary Gyurza",
        faction="killer",
        story_id=MERC_LEADER_ID,
    )

    merc_squad = CustomSquad(
        id=MERC_SQUAD_ID,
        faction="killer",
        template_squad_id="merc_sim_squad_advanced",
        npc=[MERC_LEADER_ID, "sim_default_killer_1", "sim_default_killer_2"],
        npc_in_squad=[3, 3],
        target_smart=OUTPOST_SMART,
        relationship="enemy",
        story_id=MERC_SQUAD_ID,
    )

    quest = Quest(
        id=QUEST2_ID,
        npc_id=GUIDE_ID,
        giver_npc_id=GUIDE_ID,
        npc_location=GIVER_LOCATION,
        dialog_id=TAKE2_DIALOG_ID,
        dialog_ids=[TAKE2_DIALOG_ID, TURNIN2_DIALOG_ID],
        title_ru="Наёмники на АТП",
        title_en="Mercenaries at the ATP",
        descr_ru=(
            "Проводник Захар просит выбить наёмников с АТП к северу от "
            "деревни новичков. Зачистите точку и вернитесь за наградой."
        ),
        descr_en=(
            "Guide Zakhar asks you to drive the mercenaries out of the ATP "
            "north of the rookie village. Clear the point and return for a "
            "reward."
        ),
        is_storyline=True,
        available_info=CH1_DONE,
        stages={
            0: Stage(
                id=0,
                title_ru="Зачистить АТП",
                title_en="Clear the ATP",
                descr_ru=(
                    "Наёмники заняли АТП. Уничтожьте отряд и не дайте им "
                    "закрепиться на точке."
                ),
                descr_en=(
                    "Mercenaries have occupied the ATP. Destroy their squad "
                    "and do not let them dig in."
                ),
                target_alias=OUTPOST_SMART,
                on_start_actions=[
                    ClearSmart(
                        smart_alias=OUTPOST_SMART,
                        faction="bandit",
                    ),
                    SpawnSquad(
                        squad_alias=MERC_SQUAD_ID,
                        smart_alias=MERC_SPAWN_SMART,
                        mode="story",
                    ),
                ],
                target_squad_id=MERC_SQUAD_ID,
            ),
            1: Stage(
                id=1,
                title_ru="Вернуться к Захару",
                title_en="Return to Zakhar",
                descr_ru=(
                    "АТП очищено. Вернитесь к костру под деревом и доложите "
                    "проводнику Захару."
                ),
                descr_en=(
                    "The ATP is clear. Return to the campfire under the tree "
                    "and report to Guide Zakhar."
                ),
                target_alias=GUIDE_ID,
            ),
        },
        on_fail_actions=[RemoveSquad(squad_alias=MERC_SQUAD_ID)],
        reward_money=40000,
        reward_item_alias=REWARD2_ITEM,
        reward_item_count=3,
        complete_info=INFO2_DONE,
        taken_info=INFO2_TAKEN,
    )

    take_dialog = Dialog(
        id=TAKE2_DIALOG_ID,
        npc_alias=NPC2_ALIAS,
        npc_id=GUIDE_ID,
        npc_location=GIVER_LOCATION,
        task_id=QUEST2_ID,
        role="take",
        preconditions=[
            HasInfo(info=CH1_DONE),
            DontHasInfo(info=INFO2_TAKEN),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Захар, Ковач сказал, у тебя есть работа.",
                text_en="Zakhar, Kovach said you have work for me.",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru=(
                    "Есть. Наёмники заняли АТП к северу отсюда. Выбей их, "
                    "и точка снова станет безопасной."
                ),
                text_en=(
                    "I do. Mercenaries have taken the ATP north of here. "
                    "Kick them out and the point will be safe again."
                ),
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Возьмусь. АТП скоро освободим.",
                text_en="I am in. The ATP will be free soon.",
                actions=[GiveTask(task_id=QUEST2_ID)],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Иди на АТП. Их командир — Гюрза, начни с него.",
                text_en="Go to the ATP. Their commander is Gyurza, start with him.",
            ),
            4: Phrase(
                id=4,
                text_ru="Не сейчас. У меня другие дела.",
                text_en="Not now. I have other business.",
            ),
        },
    )

    turnin_dialog = Dialog(
        id=TURNIN2_DIALOG_ID,
        npc_alias=NPC2_ALIAS,
        npc_id=GUIDE_ID,
        npc_location=GIVER_LOCATION,
        task_id=QUEST2_ID,
        role="turnin",
        phrases={
            0: Phrase(
                id=0,
                text_ru="Захар, АТП чисто. Наёмников больше нет.",
                text_en="Zakhar, the ATP is clear. The mercenaries are gone.",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Хорошая работа. Ковач не зря тебя рекомендовал.",
                text_en="Good work. Kovach recommended you for a reason.",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Забираю награду.",
                text_en="I will take my reward.",
                preconditions=[HasInfo(info=INFO2_TAKEN)],
                actions=[CompleteTask(task_id=QUEST2_ID)],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Держи. И заходи, если будет ещё работа.",
                text_en="Here. Come back if there is more work.",
            ),
            4: Phrase(
                id=4,
                text_ru="Пока не закончил. Наёмники ещё на точке.",
                text_en="Not finished yet. The mercenaries are still there.",
            ),
        },
    )

    return ModProject(
        name=PROJECT_NAME,
        mod_slug=MOD_SLUG,
        mod_title=MOD_TITLE,
        required_mods=[],
        npcs={guide.id: guide, merc_leader.id: merc_leader},
        squads={merc_squad.id: merc_squad},
        quests={quest.id: quest},
        dialogs={
            take_dialog.id: take_dialog,
            turnin_dialog.id: turnin_dialog,
        },
    )


def create_project() -> ModProject:
    """Return the merged Stable Core reference project.

    The project name is fixed to ``stable_reference`` so the build lands in
    ``output/stable_reference/gamedata``.
    """

    chapter1 = _create_chapter1()
    chapter2 = _create_chapter2()
    return ModProject(
        name=PROJECT_NAME,
        mod_slug=MOD_SLUG,
        mod_title=MOD_TITLE,
        required_mods=[],
        npcs={**chapter1.npcs, **chapter2.npcs},
        squads={**chapter1.squads, **chapter2.squads},
        quests={**chapter1.quests, **chapter2.quests},
        dialogs={**chapter1.dialogs, **chapter2.dialogs},
    )


def run_build() -> bool:
    """Force-clean and build the reference mod into ``output/stable_reference``."""

    target_dir = _PROJECT_ROOT / "output" / PROJECT_NAME
    shutil.rmtree(target_dir, ignore_errors=True)
    builder = ModBuilder(
        output_dir=_PROJECT_ROOT / "output",
        vanilla_root=_PROJECT_ROOT / "_unpacked",
    )
    try:
        return builder.build_project(create_project(), validate=True)
    finally:
        builder.close()


def main() -> None:
    if not run_build():
        raise SystemExit("Сборка не удалась: смотрите logs/app.log.")
    print(f"Мод собран: {_PROJECT_ROOT / 'output' / PROJECT_NAME}")


if __name__ == "__main__":
    main()
