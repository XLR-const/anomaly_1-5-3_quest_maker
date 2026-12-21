"""Стартовый квест, созданный командой ``aqm init``.

Скрипт полностью автономен: он не требует папки ``_unpacked`` и явного
пути к базе. Проверка и сборка::

    aqm validate scripts/example_quest.py --strict
    aqm build scripts/example_quest.py
"""

from __future__ import annotations

from aqm import (
    CompleteTask,
    CustomNpc,
    Dialog,
    DontHasInfo,
    GiveInfo,
    GiveTask,
    HasInfo,
    ModProject,
    Phrase,
    Quest,
    Stage,
)

QUEST_ID = "aqm_example_quest"
GREETING_DIALOG_ID = "aqm_example_guide_initial_greeting"
TAKE_DIALOG_ID = "aqm_example_take"
TURNIN_DIALOG_ID = "aqm_example_turnin"
NPC_ID = "aqm_example_guide"
NPC_LOCATION = "bar"
NPC_ALIAS = NPC_ID
TAKEN_INFO = "aqm_example_taken"
GREETED_INFO = "aqm_example_guide_greeted"


def build_project() -> ModProject:
    """Создаёт и возвращает валидный демонстрационный проект.

    Returns:
        ModProject: Проект с одним квестом и двумя диалогами.
    """
    quest = Quest(
        id=QUEST_ID,
        npc_id=NPC_ID,
        giver_npc_id=NPC_ID,
        npc_location=NPC_LOCATION,
        dialog_id=TAKE_DIALOG_ID,
        dialog_ids=[
            GREETING_DIALOG_ID,
            TAKE_DIALOG_ID,
            TURNIN_DIALOG_ID,
        ],
        title_ru="Первый квест AQM",
        title_en="AQM first quest",
        descr_ru="Дойдите до южной заставы и вернитесь к заказчику.",
        descr_en="Reach the southern checkpoint and return to the customer.",
        taken_info=TAKEN_INFO,
        complete_info="aqm_example_done",
        return_to_giver_stage=1,
        stages={
            0: Stage(
                id=0,
                title_ru="Дойти до южной заставы",
                title_en="Reach the southern checkpoint",
                descr_ru="Южная застава находится на локации Бар.",
                descr_en="The southern checkpoint is located in the Bar area.",
                target_alias="bar.yuzhnaya_zastava",
            ),
            1: Stage(
                id=1,
                title_ru="Вернуться к заказчику",
                title_en="Return to the customer",
                descr_ru="Расскажите заказчику о выполнении.",
                descr_en="Report back to the customer.",
                target_alias=NPC_ALIAS,
            ),
        },
        transfer_conditions={
            0: {"complete": [HasInfo(info=TAKEN_INFO)]},
        },
    )

    greeting_dialog = Dialog(
        id=GREETING_DIALOG_ID,
        npc_location=NPC_LOCATION,
        task_id=QUEST_ID,
        role="branch",
        preconditions=[DontHasInfo(info=GREETED_INFO)],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Здравствуй. Что-то нужно?",
                text_en="Hello. Need something?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Привет.",
                text_en="Hi.",
                next_phrases=[2],
                actions=[GiveInfo(info=GREETED_INFO)],
            ),
            2: Phrase(
                id=2,
                text_ru="Слушаю.",
                text_en="I'm listening.",
            ),
        },
    )

    take_dialog = Dialog(
        id=TAKE_DIALOG_ID,
        npc_alias=NPC_ALIAS,
        npc_id=NPC_ID,
        npc_location=NPC_LOCATION,
        task_id=QUEST_ID,
        role="take",
        preconditions=[DontHasInfo(info=TAKEN_INFO)],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Есть работа?",
                text_en="Got any work?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Сходи на южную заставу и доложи.",
                text_en="Go to the southern checkpoint and report back.",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Берусь.",
                text_en="I am in.",
                actions=[GiveTask(task_id=QUEST_ID)],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Не подведи.",
                text_en="Do not let me down.",
            ),
            4: Phrase(
                id=4,
                text_ru="Не сейчас.",
                text_en="Not now.",
            ),
        },
    )

    turnin_dialog = Dialog(
        id=TURNIN_DIALOG_ID,
        npc_alias=NPC_ALIAS,
        npc_id=NPC_ID,
        npc_location=NPC_LOCATION,
        task_id=QUEST_ID,
        role="turnin",
        preconditions=[
            HasInfo(info=TAKEN_INFO),
            DontHasInfo(info="aqm_example_done"),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Я вернулся с заставы.",
                text_en="I am back from the checkpoint.",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Докладывай.",
                text_en="Report.",
                next_phrases=[2],
            ),
            2: Phrase(
                id=2,
                text_ru="Всё чисто.",
                text_en="All clear.",
                actions=[CompleteTask(task_id=QUEST_ID)],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Хорошая работа.",
                text_en="Good work.",
            ),
        },
    )

    guide = CustomNpc(
        id=NPC_ID,
        character_profile=NPC_ID,
        template_npc_id="bar_arena_stalker_4_4",
        faction="stalker",
        npc_location=NPC_LOCATION,
        name_ru="????????? AQM",
        name_en="AQM Guide",
        story_id=NPC_ID,
        spawn_smart="bar.yuzhnaya_zastava",
        start_dialog=GREETING_DIALOG_ID,
    )

    return ModProject(
        name="AQM Example Quest",
        mod_slug="aqm_example",
        required_mods=[],
        quests={quest.id: quest},
        dialogs={
            greeting_dialog.id: greeting_dialog,
            take_dialog.id: take_dialog,
            turnin_dialog.id: turnin_dialog,
        },
        npcs={guide.id: guide},
    )
