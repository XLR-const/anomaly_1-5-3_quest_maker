# Qt Studio: техническая документация пакета

> Статус: инженерный справочник по фактическому коду `qt_studio/`. Документ описывает контракты, алгоритмы и инварианты; пользовательские сценарии здесь не рассматриваются. Все утверждения сверены с `.py`-исходниками пакета.

---

## 1. Архитектура пакета `qt_studio`, связи с ядром `aqm` и конвейер данных

### 1.1. Связанная документация ядра `aqm`

| Документ | Что именно задаёт | Где используется в `qt_studio` |
|---|---|---|
| [Техническая спецификация Python SDK `aqm`](../docs/API_v2.md) | Контракты `ModProject`, `Quest`, `Stage`, `Dialog`, `Phrase`, `CustomNpc`, `CustomSquad`, `QuestCondlist`, `ValidationReport`, `MergeValidator`, правила генерации XML/LTX/Lua, `ModBuilder` | `core/compiler.py` (сборка моделей), `core/importer.py` (обратный разбор), `ui/widgets/build_panel.py` (валидация/сборка), `ui/widgets/merge_panel.py` (merge) |
| [Справочник условий, действий и сущностей `aqm`](../aqm/templates/doc.md) | Перечень `conditions`, `actions`, `task_status_functor`, семантика `gamedata`, ограничения X-Ray/Lua | `core/compiler.py` (`_condition_from_dict`, `_action_from_dict`), `ui/widgets/rule_rows.py` (`CONDITION_TYPES`, `ACTION_TYPES`, `*_FIELDS`) |
| `../docs/API_v2.md` §2.2–2.5 | Точные поля действий, условий, `Phrase`, `Dialog` | Сериализация правил в словари и обратно в Pydantic |
| `../docs/API_v2.md` §2.7–2.9 | `Stage`, `Quest`, `ModProject`, `transfer_conditions`, `available_info` | `_build_stage`, `_build_quest`, `build_mod_project` |
| `../docs/API_v2.md` §2.11, §4.5 | `CustomNpc`, `CustomSquad.template_squad_id` | `_custom_npcs`, `_custom_squads`, `custom_entities.py` |
| `../docs/API_v2.md` §2.13 | `MergeValidator`, межглавные инфопоршни | `ui/widgets/merge_panel.py` |
| `../docs/API_v2.md` §3.6, §3.10 | `validate_project`, `ModBuilder`, `BuildError` | `ui/widgets/build_panel.py` |

### 1.2. Иерархия слоёв

```
UI (PySide6)
  qt_studio/ui/app.py, forms.py, theme.py, styles.py, ui/widgets/*
        │  редактирует dataclass-черновики, эмитит Qt-сигналы
        ▼
Core Drafts & Graph Analysis (qt_studio/core)
  models.py (dataclasses) · io_project.py (JSON) · importer.py (AST/import)
  quest_deletion.py (граф зависимостей)
        │  build_mod_project(workspace) -> ModProject
        ▼
SDK Compiler Adapter (qt_studio/core/compiler.py)
  нормализация dict → Pydantic · склейка цепочек · генерация .py-текста
        │  Pydantic-модели
        ▼
AQM Core & Builders (aqm/)
  aqm.core.models · aqm.compiler.builder.ModBuilder · aqm.core.validator · aqm.validation
```

Жёсткая инварианта: `qt_studio/core/*` не импортирует PySide6. `qt_studio/ui/*` не строит `ModProject` самостоятельно, кроме вызовов `build_mod_project` / `generate_*_python_code` из `core/compiler.py`. Обратный импорт `.py` выполняется только через `core/importer.py`.

### 1.3. Дерево каталогов и точки входа

| Путь | Назначение |
|---|---|
| `qt_studio/__init__.py` | `__all__ = ["__version__"]`, `__version__ = "0.1.0"` |
| `qt_studio/__main__.py` | Точка входа `python -m qt_studio`: `compute_screen_scale`, `apply_theme`, `MainWindow().showMaximized()` |
| `qt_studio/core/__init__.py` | Маркер пакета; явно фиксирует независимость ядра от PySide6 |
| `qt_studio/core/models.py` | Dataclass-черновики рабочей зоны и фабрики идентификаторов |
| `qt_studio/core/io_project.py` | JSON-сериализация `WorkspaceProject`, каталог `projects/` |
| `qt_studio/core/compiler.py` | `build_mod_project`, `generate_python_code`, `generate_single_quest_python_code` |
| `qt_studio/core/importer.py` | `import_python_script`: загрузка `.py`, поиск `create_project()`/`ModProject`, SDK → черновики |
| `qt_studio/core/quest_deletion.py` | `CascadeDeletePlan`, анализ и исполнение каскадного удаления |
| `qt_studio/ui/__init__.py` | Экспорт UI-фабрик (см. модуль) |
| `qt_studio/ui/app.py` | `BusyOverlay`, `CodePage`, `QuestEditor`, `MainWindow` |
| `qt_studio/ui/forms.py` | Реэкспорт `SettingsForm`, `TakeForm`, `StageForm` из `ui/widgets/forms.py` |
| `qt_studio/ui/styles.py` | QSS-константы: меню, вкладки, скроллбары, лог, overlay, welcome |
| `qt_studio/ui/theme.py` | `apply_theme`, `WheelGuard`, масштабирование QSS |
| `qt_studio/ui/widgets/__init__.py` | Реэкспорт `BuildPanel`, `DatabaseSearchWidget`, `PalettePanel`, `PhraseTreeWidget`, `RightStudioPanel`, правил и autocomplete |
| `qt_studio/ui/widgets/welcome_screen.py` | `WelcomeScreen`, история `QSettings` |
| `qt_studio/ui/widgets/story_map.py` | `StoryMapWidget`, `MapCanvas`, `QuestCard`, `DeleteQuestDialog` |
| `qt_studio/ui/widgets/free_dialogs.py` | `FreeDialogsWidget` |
| `qt_studio/ui/widgets/build_panel.py` | `BuildPanel`, `_BuildLogHandler`, `_validator` |
| `qt_studio/ui/widgets/merge_panel.py` | `MergePanel` |
| `qt_studio/ui/widgets/right_panel.py` | `RightStudioPanel` |
| `qt_studio/ui/widgets/palette_panel.py` | `PalettePanel` |
| `qt_studio/ui/widgets/db_search.py` | `DatabaseSearchWidget` |
| `qt_studio/ui/widgets/custom_entities.py` | `CustomNpcDialog`, `CustomSquadDialog` |
| `qt_studio/ui/widgets/phrase_tree.py` | `PhraseTreeWidget` |
| `qt_studio/ui/widgets/rule_rows.py` | `ConditionRuleRow`, `ActionRuleRow`, `PaletteComboBox`, `QuestComboBox`, списки правил |
| `qt_studio/ui/widgets/completion.py` | `CompletionHub`, `attach_line_completer`, глобальный hub |
| `qt_studio/ui/widgets/eng_text.py` | `EngTextField` (сворачиваемый `[ENG]`) |
| `qt_studio/ui/widgets/forms.py` | `SettingsForm`, `TakeForm`, `StageForm` |
| `qt_studio/projects/` | Пользовательские `*.json`; `.gitkeep` удерживает каталог в VCS |

### 1.4. Конвейер данных

1. UI-форма пишет изменения непосредственно в dataclass (`QuestDraft`, `StageDraft`, `DialogDraft`, `PhraseNode`).
2. Любое изменение вызывает `MainWindow.refresh_code()` → `generate_python_code(workspace)`.
3. `generate_python_code` вызывает `build_mod_project` и рендерит автономный скрипт; текст показывается во вкладке `Код (.py)`.
4. `BuildPanel.run_validation` независимо вызывает `build_mod_project` и `aqm.ProjectValidator` (или `ModValidator`).
5. `BuildPanel.run_build` вызывает `build_mod_project` и `aqm.compiler.builder.ModBuilder(validate=False)`; каталог `gamedata` выбирается через `QFileDialog.getExistingDirectory`.

### 1.5. Схема JSON `WorkspaceProject`

`save_workspace_json` пишет объект верхнего уровня. `WORKSPACE_FORMAT_VERSION = 1` записывается в поле `version`; загрузчик `workspace_from_dict` поле `version` не разбирает и не выполняет ветвление миграций — совместимость обеспечивается дефолтами конструкторов и мягким приведением типов.

Корневые поля: `version` (int), `workspace_name` (str), `palette` (dict из 4 категорий), `info_portions` (list[str]), `custom_npcs` (list[dict]), `custom_squads` (list[dict]), `vanilla_root` (str), `active_quest_index` (int ≥ 0), `active_step_index` (int ≥ 0), `quests` (list[Quest]), `free_dialogs` (list[Dialog]).

Компактный реальный пример структуры (сокращённо, но с полным набором ключей):

```json
{
  "version": 1,
  "workspace_name": "my_story_mod",
  "palette": {
    "smarts": [{"id": "esc_smart_terrain_1_11", "label": "Блокпост"}],
    "npcs": [{"id": "custom_envoy", "label": "[Custom] Посланник"}],
    "squads": [],
    "items": [{"id": "wpn_ak74u_snag", "label": "АК-74у"}]
  },
  "info_portions": ["q_started", "q_done"],
  "custom_npcs": [{"id": "custom_envoy", "name_ru": "Посланник", "faction": "stalker"}],
  "custom_squads": [],
  "vanilla_root": "",
  "active_quest_index": 0,
  "active_step_index": 2,
  "quests": [{
    "id": "q_start",
    "title_ru": "Начало",
    "title_en": "",
    "descr_ru": "Текст в КПК",
    "descr_en": "",
    "giver_npc": "esc_3_16_military_trader",
    "reward_money": 1000,
    "reward_item": "wpn_ak74u_snag",
    "reward_item_count": 1,
    "is_storyline": true,
    "requires_warfare": false,
    "take_dialog": {"id": "q_start_take", "npc_id": "esc_3_16_military_trader", "mode": "repeatable", "max_completions": 0, "preconditions": [], "phrases": [{"id": "p0", "speaker": "actor", "text_ru": "Есть работа?", "text_en": "", "conditions": [], "actions": [], "children": []}], "task_title_ru": "", "task_descr_ru": "", "task_target_alias": ""},
    "stages": [{"id": "s1", "title_ru": "Этап 1", "title_en": "", "descr_ru": "", "descr_en": "", "target_alias": "esc_smart_terrain_1_11", "target_squad_id": "", "start_actions": [], "dialogs": [], "transition_conditions": [{"type": "has_info", "info": "q_started"}], "fail_conditions": [], "descr_variants": [], "target_variants": [], "warfare_capture": null, "msg_complete_ru": "", "msg_complete_en": ""}],
    "on_init_actions": [], "on_complete_actions": [], "on_fail_actions": [],
    "taken_info": "", "complete_info": "q_done", "available_info": "", "done_info": "",
    "cleanup_infos": [], "extra_condlists": []
  }],
  "free_dialogs": []
}
```

Правила совместимости при загрузке:
- отсутствующий `max_completions` → `0`; `mode` отсутствует → `"repeatable"`;
- старый одноразовый режим `one_time` или `side_task_once` принудительно даёт `max_completions = 1` в `DialogDraft.__post_init__`;
- отсутствующие списки/строки заменяются дефолтами (`[]`, `""`); неизвестные ключи игнорируются;
- `palette` очищается до `PALETTE_CATEGORIES = ("smarts","npcs","squads","items")`, дубли ID отбрасываются;
- `custom_npcs`/`custom_squads` дедуплицируются по `id` и автоматически добавляются в палитру с меткой `[Custom]`;
- `info_portions` дедуплицируются с сохранением порядка.

---

## 2. Детальный справочник ядра `qt_studio/core/`

### 2.1. `qt_studio/core/models.py`

Константы: `SPEAKERS = ("actor", "npc")`; `PALETTE_CATEGORIES = ("smarts", "npcs", "squads", "items")`; `PALETTE_CATEGORY_LABELS = {"smarts": "Смарты", "npcs": "NPC", "squads": "Отряды", "items": "Предметы"}`. Приватные фабрики: `_empty_palette()` возвращает `{category: []}`; `_next_free_id(prefix, used)` возвращает первый свободный `prefixN`.

#### `PhraseNode`

| Поле | Тип | Дефолт | Смысл |
|---|---|---|---|
| `id` | `str` | обязателен | ID реплики внутри диалога |
| `speaker` | `str` | `"actor"` | `actor`/`npc`; иное значение сбрасывается в `actor` в `__post_init__` |
| `text_ru` | `str` | `""` | Русский текст |
| `text_en` | `str` | `""` | Английский текст; компилятор подставляет `text_ru` при пустом |
| `conditions` | `list[dict[str, Any]]` | `[]` | Словари условий реплики |
| `actions` | `list[dict[str, Any]]` | `[]` | Словари действий реплики |
| `children` | `list[PhraseNode]` | `[]` | Ветки следующего уровня |

Методы: `walk()` — генератор DFS (узел и все потомки); `all_ids()` — множество ID поддерева. Циклы в дереве не предусмотрены; рекурсивные обходы полагаются на ацикличность.

#### `DialogDraft`

| Поле | Тип | Дефолт |
|---|---|---|
| `id` | `str` | обязателен |
| `npc_id` | `str` | `""` |
| `phrases` | `list[PhraseNode]` | `[]` |
| `preconditions` | `list[dict[str, Any]]` | `[]` |
| `mode` | `str` | `"repeatable"` |
| `task_title_ru` | `str` | `""` |
| `task_descr_ru` | `str` | `""` |
| `task_target_alias` | `str` | `""` |
| `max_completions` | `int` | `0` |

Инварианты `__post_init__`: при пустом `phrases` добавляется `PhraseNode(id="p0", speaker="actor", text_ru="...")`; `max_completions` приводится к `int`, отрицательное → `0`; режимы `one_time`/`side_task_once` форсируют `1`. `next_phrase_id()` собирает `all_ids()` всех корней и возвращает свободный `pN`.

#### `StageDraft`

| Поле | Тип | Дефолт |
|---|---|---|
| `id` | `str` | обязателен |
| `title_ru` / `title_en` | `str` | `""` |
| `descr_ru` / `descr_en` | `str` | `""` |
| `target_alias` | `str` | `""` |
| `target_squad_id` | `str` | `""` |
| `start_actions` | `list[dict]` | `[]` |
| `dialogs` | `list[DialogDraft]` | `[]` |
| `transition_conditions` | `list[dict]` | `[]` |
| `fail_conditions` | `list[dict]` | `[]` |
| `descr_variants` | `list[dict]` | `[]` |
| `target_variants` | `list[dict]` | `[]` |
| `warfare_capture` | `dict \| None` | `None` |
| `msg_complete_ru` / `msg_complete_en` | `str` | `""` |

#### `QuestDraft`

| Поле | Тип | Дефолт |
|---|---|---|
| `id` | `str` | обязателен |
| `title_ru` | `str` | `"Новый квест"` |
| `title_en`, `descr_ru`, `descr_en` | `str` | `""` |
| `giver_npc` | `str` | `""` |
| `reward_money` | `int` | `0` (отрицательное → `0`) |
| `reward_item` | `str` | `""` |
| `reward_item_count` | `int` | `1` (меньше 1 → `1`) |
| `is_storyline` | `bool` | `True` |
| `requires_warfare` | `bool` | `False` |
| `take_dialog` | `DialogDraft` | `DialogDraft(id="take")` |
| `stages` | `list[StageDraft]` | `[]` → один `make_stage()` |
| `on_init_actions` / `on_complete_actions` / `on_fail_actions` | `list[dict]` | `[]` |
| `taken_info`, `complete_info`, `available_info`, `done_info` | `str` | `""` |
| `cleanup_infos` | `list[str]` | `[]` |
| `extra_condlists` | `list[dict]` | `[]` |

Методы: `default_complete_info` (property) = `f"{make_identifier(id,'quest')}_done"`; `effective_complete_info()` = `complete_info.strip()` или дефолт; `link_after_quest(previous)` копирует `previous.effective_complete_info()` в `available_info` и добавляет `{"type":"has_info","info":info}` в корень `take_dialog.phrases[0]` без дублей; `make_stage(title)` создаёт `StageDraft` со свободным `sN` и заголовком `"Этап {len+1}"`; `add_stage`; `move_stage(index, delta)` возвращает новый индекс и ограничивает диапазон; `remove_stage(index)` запрещает удаление последнего этапа.

#### `WorkspaceProject`

| Поле | Тип | Дефолт |
|---|---|---|
| `workspace_name` | `str` | обязателен |
| `quests` | `list[QuestDraft]` | `[]` → `make_default_quest(name)` |
| `free_dialogs` | `list[DialogDraft]` | `[]` |
| `palette` | `dict[str, list[dict[str,str]]]` | `_empty_palette()` |
| `info_portions` | `list[str]` | `[]` |
| `custom_npcs` | `list[dict]` | `[]` |
| `custom_squads` | `list[dict]` | `[]` |
| `vanilla_root` | `str` | `""` |
| `active_quest_index` | `int` | `0` |
| `active_step_index` | `int` | `0` |

Нормализация в `__post_init__`: гарантирует минимум один квест; палитра пересобирается только по четырём категориям, записи без `id` отбрасываются, дубли ID устраняются, `label` по умолчанию равен `id`; `_normalize_custom_records` дедуплицирует кастомные записи по `id` и добавляет отсутствующие в палитру с префиксом `[Custom] `; `info_portions` чистится и дедуплицируется.

Публичные методы: `sync_custom_palette()`; `add_custom_npc(record, label="")` / `add_custom_squad(...)` (возвращают `False` при пустом/дублирующемся ID); `remove_custom_npc(index)`, `remove_custom_squad(index)`, `remove_custom_npc_by_id(id)`, `remove_custom_squad_by_id(id)`; `add_to_palette(category, item_id, label="")` (бросает `ValueError` на неизвестную категорию, `False` на дубль); `remove_from_palette(category, index)` (удаляет связанную кастомную сущность); `add_info_portion(name)`, `remove_info_portion(index)`; `next_quest_id(title)` (транслит + суффикс `_2`, `_3`…); `add_quest(title)`; `next_free_dialog_id(base="free_dialog")`; `add_free_dialog(title, npc_id="")`.

В коде **нет** отдельных dataclass-классов `CustomNpcDraft`, `CustomSquadDraft` и `PaletteState`: кастомные сущности хранятся как `list[dict[str, Any]]` и валидируются Pydantic-моделями `aqm.CustomNpc`/`aqm.CustomSquad`; палитра — обычный `dict` с фиксированными категориями.

#### Фабрики идентификаторов и дефолтный квест

`_TRANSLIT` — таблица русских букв в латиницу. `make_identifier(text, fallback="quest")`: lower/strip → транслит → замена `[^a-z0-9_]+` на `_` → обрезка `_`; пустой результат → `fallback`; ведущая цифра → префикс `q_`; Lua-ключевые слова (`and, or, not, end, function, local, if, then`) → суффикс `_quest`.

`make_default_quest(quest_id="starter_quest", title="Первый квест", giver_npc="esc_3_16_military_trader")` создаёт: `take_dialog` (`p0` Игрок → `p1` NPC → `p2` с `give_task`, `p3` отказ), этап `s1` с `turnin`-диалогом (`complete_task`), `is_storyline=True`. `make_default_workspace(name="my_story_mod")` возвращает `WorkspaceProject` с этим квестом.

### 2.2. `qt_studio/core/io_project.py`

`WORKSPACE_FORMAT_VERSION = 1`.

`get_default_projects_dir() -> Path`: `Path(__file__).resolve().parents[1] / "projects"` (`core/io_project.py` → `qt_studio/projects`), создаёт каталог и пустой `.gitkeep`.

Сериализация: `_phrase_to_dict` (рекурсивно, копирует списки через `dict(item)`), `_dialog_to_dict` (включая `mode` и `max_completions`), `_stage_to_dict` (включая `warfare_capture` или `null`), `_quest_to_dict`, `workspace_to_dict` (поле `version`, палитра только из `PALETTE_CATEGORIES`).

Десериализация: `_phrase_from_dict` (не-dict элементы пропускаются), `_dialog_from_dict` (nullable `max_completions` → `0`, битый `int` → `0`), `_stage_from_dict`, `_quest_from_dict`, `workspace_from_dict` (индексы через `max(0, int(...))`).

Публичные сигнатуры:
- `save_workspace_json(workspace: WorkspaceProject, path: str | Path) -> Path` — создаёт родительские каталоги, пишет `json.dumps(..., ensure_ascii=False, indent=2)` в UTF-8, возвращает `Path`.
- `load_workspace_json(path: str | Path) -> WorkspaceProject` — читает UTF-8, требует JSON-объект, иначе `ValueError`; после разбора применяет канон реплик `actor` (см. ниже).
- `normalize_dialog_rules_to_actor(phrases: list[PhraseNode]) -> bool` — рекурсивно переносит `conditions`/`actions` с узла `npc` в конец списков ближайшего родительского узла `actor` (без дублей) и очищает узел NPC; если родителя-игрока нет, правила удаляются. Возвращает `True`, если дерево изменилось.
- `workspace_to_dict(workspace) -> dict[str, Any]`, `workspace_from_dict(data) -> WorkspaceProject`.

`load_workspace_json` вызывает `_normalize_workspace_dialog_rules`, поэтому канон применяется ко всем диалогам рабочей зоны: `take_dialog`, диалогам этапов и `free_dialogs`. В X-Ray условия показа и действия выбора задаются только на репликах игрока (`actor`); реплика NPC содержит лишь текст ответа. При загрузке старых JSON правила NPC автоматически мигрируют на ближайшую родительскую реплику `actor`.

Обратная совместимость реализована дефолтами и `DialogDraft.__post_init__`, а не отдельной таблицей миграций: `one_time`/`side_task_once` → `max_completions = 1`; отсутствующие поля получают дефолты; `version` только записывается.

### 2.3. `qt_studio/core/compiler.py`

Публичный API: `build_mod_project(workspace) -> ModProject`, `generate_python_code(workspace) -> str`, `generate_single_quest_python_code(workspace, quest_index) -> str`. Функции `validate_workspace` в модуле нет: валидация выполняется в `BuildPanel.run_validation` через `aqm`-валидатор. Внутренние помощники: `_text`, `_int`, `_unique`, `_extras`, `_condition_from_dict`, `_action_from_dict`, `_conditions`, `_actions`.

#### Условия и действия

Поддерживаемые условия (`_condition_from_dict`): `has_info`→`HasInfo`, `dont_has_info`→`DontHasInfo`, `has_item`→`HasItem(item_alias, count≥1)`, `has_money`→`HasMoney(amount≥0)`, `smart_owner`→`SmartOwner(smart_alias, faction)` (требуются оба поля). Неполные строки возвращают `None` и молча пропускаются. `squad_dead` и `warfare_capture` не создают `Condition`: `squad_dead` обрабатывается на уровне этапа, `warfare_capture` передаётся в `Stage.warfare_capture` через форму; если `warfare_capture` остался в `transition_conditions` напрямую, он будет отброшен.

Поддерживаемые действия (`_action_from_dict`): `give_task` (task_id по умолчанию `quest_id`), `complete_task` (аналогично), `start_next_quest` (см. bridge), `give_info`, `remove_info`, `give_item`/`remove_item`/`take_item`, `give_money`/`take_money`, `spawn_squad` (mode только `story`/`warfare`), `clear_smart` (строковый `keep_story_ids` режется по запятым), `spawn_npc_item`, `set_target`, `remove_squad`. Неизвестные поля сохраняются через `**_extras(...)` для Pydantic `extra="allow"`.

#### Компиляция диалогов

Канон X-Ray: условия и действия задаются только на репликах `actor`. `build_mod_project` перед обработкой bridge-цепочек вызывает `normalize_dialog_rules_to_actor` для `take_dialog`, диалогов всех этапов и каждого свободного диалога (после `deepcopy`, поэтому исходная рабочая зона не меняется). Правила с узлов `npc` дописываются в конец списков ближайшего родительского `actor`, дубликаты не создаются, сами узлы NPC очищаются. Благодаря этому старые проекты и импортированные `.py` компилируются в канонический вид без ручной правки.

`_walk_bfs(roots)` обходит лес в ширину, пропуская повторные объекты по `id(node)`; `Phrase.id` — порядковый номер BFS (с нуля), `next_phrases` — номера детей.

`_completion_limit(draft)`: `one_time`/`side_task_once` → `1`; иначе `max(0, max_completions)`.

`_apply_completion_chain(roots, base_id, limit)`:
- `limit == 0` — цепочка не строится;
- `limit == 1` — каждый лист (нет детей и (`complete_task` или есть действия, либо во всём дереве нет `complete_task`)) получает `GiveInfo(base_id_done)`;
- `limit > 1` — каждый лист глубоко клонируется N раз; клон `k` получает `id = f"{node.id}_{k}"`, при `k>1` — `HasInfo(base_id_done_{k-1})`, всегда — `DontHasInfo(base_id_done_k)` и `GiveInfo(base_id_done_k)`; диалог закрывается только после N сдач.

`_apply_side_task_guards(draft, task_id)`: в корень добавляется `DontHasInfo(f"{task_id}_active")`; каждая реплика с `give_task` получает `GiveInfo(f"{task_id}_active")`; каждая с `complete_task` — `RemoveInfo(f"{task_id}_active")`.

`_build_dialog(...)`:
- берёт `roots` (или создаёт `p0`), режим, `action_task_id = task_id or quest_id`;
- для `role == "turnin"` переносит все предусловия, кроме `has_info`/`dont_has_info`, из диалога в условия каждого корня (иначе SDK считает диалог `can_take`, а не `can_turn_in`);
- при `limit > 0` добавляет в `preconditions` `DontHasInfo` с `base_done` (limit 1) или `base_done_N` (limit > 1), если такого ещё нет;
- применяет цепочку завершений (`base_id = draft.id` или `dialog_id`; поэтому `_done_N` строятся от ID диалога, а `_active` в side-task guard — от ID задачи);
- при `drop_complete_refs` удаляет из реплик `complete_task` с пустым `task_id` или `task_id` из набора (используется bridge-квестами);
- возвращает `Dialog(id, npc_id = draft.npc_id or giver_npc or None, npc_location, task_id, role, preconditions, phrases)`.

#### Компиляция квеста

`_build_quest(draft, quest_id, used_dialog_ids, strip_turnin_complete=False)`:
1. `giver = draft.giver_npc`; `npc_location = _infer_npc_location(giver)` по префиксу (`esc→escape`, `zat→zaton`, `jup→jupiter`, `pri→pripyat`, `agr→agroprom`, `dc/cit→deadcity`, `gen→generators`, `lim→limansk`).
2. Диалог взятия получает `role="take"`, уникальный ID через `_unique(make_identifier(...))`.
3. Для каждого этапа `squad_dead`-условия извлекаются из `transition_conditions`: при наличии `squad_id` он становится `target_squad_id`; при наличии `death_info` создаётся `CustomSquad(id=_death_squad_id(...), faction=_faction_for_squad(squad_id), template_squad_id=squad_id, death_infos=[death_info])`, а alias исходного отряда подменяется на новый ID в действиях этапа.
4. `_build_stage` создаёт `Stage` с `id=stage_index` (с нуля), `title_en/descr_en` fallback на русский, `descr_variants`/`target_variants`/`warfare_capture` через `model_validate`.
5. Каждый диалог этапа получает `role="turnin"`, если содержит `complete_task` или `start_next_quest` с `add_bridge_stage`; иначе `"branch"`. Последний turnin-этап пишется в `return_to_giver_stage`.
6. `transfer_conditions[stage_index]` содержит ключи `"complete"` и/или `"fail"` только при непустых списках.
7. `Quest.complete_info` = явный `complete_info` или `f"{quest_id}_done"`; `reward_money=None` при нуле; `dialog_id = dialog_ids[0]`.

`_faction_for_squad` ищет подстроки `bandit, dolg, freedom, csky, monolith, killer, ecolog, renegade, military, army, zombie`; иначе `stalker`.

#### `build_mod_project`: цепочки, bridge и `link_role`

1. Копирует `workspace.quests`; если квестов нет и нет свободных диалогов — создаёт `make_default_quest()`. Все ID квестов приводятся `make_identifier` и дедуплицируются `_unique`; `index_by_ref` хранит и исходный, и финальный ID.
2. Сканирует все списки действий `_iter_action_lists` (quest-actions, диалоги, этапы). Для `start_next_quest` с существующей целью не-самого себя:
   - `add_bridge_stage=True`: текущий квест попадает в `suppressed`; `info = f"{final_id}_bridge_ready"`; в квест **один раз** добавляется этап-связка (`_append_bridge_stage`: `sN`, `bridge_title` или `"Подготовить снаряжение"`), этап с этим действием получает `HasInfo(bridge_ready)` (`_attach_bridge_transition`), а само действие при компиляции превращается в `GiveInfo(bridge_ready)`. Если `link_role != "subquest"`, финальный ID текущего квеста добавляется в `entry["completes"]`; при `link_role="subquest"` — нет.
   - без bridge: `info = draft.complete_info or f"{final_id}_done"`; `entry["infos"]` только информирует целевой диалог.
3. Для suppressed-квестов `_suppress_early_complete(..., keep_turnin=True)` удаляет `CompleteTask` текущего квеста из `on_init_actions`, реплик `take_dialog` и `stage.start_actions`, сохраняя его в turnin-диалогах.
4. `_inject_chain_into_take(target, infos, completes)` добавляет `HasInfo` в корень диалога взятия цели и `CompleteTask(previous)` в реплику с `give_task` (или в корень, если такой реплики нет).
5. Квесты собираются `_build_quest`; для suppressed передаётся `strip_turnin_complete=True`, поэтому turnin-`CompleteTask` отбрасывается. Итог: при bridge квест не закрывается на сдаче, а закрывается `CompleteTask` в диалоге взятия следующего квеста; при `link_role="subquest"` предыдущий квест не закрывается вовсе.
6. Свободные диалоги (`_build_free_dialog`, `_build_side_task_quest`): для `side_task_once`/`side_task_repeatable` создаётся `task_id = _unique(make_identifier(f"{id}_task"))`, применяются `_apply_side_task_guards`, затем создаётся `Quest` с одной стадией `id=0`, `dialog_id=dialog.id`, `complete_info=f"{task_id}_done"`, `is_storyline = (mode == "side_task_once")`. Пустой `task_target_alias` остаётся пустым (`""`), а не заменяется квестодателем.
7. Возвращает `ModProject(name=workspace_name or "Qt Studio Project", required_mods=[], quests, dialogs, npcs, squads)`.

Четыре режима `DialogDraft`:

| Режим | `task_id` | Лимит | `is_storyline` побочного квеста | Guard `_active` |
|---|---|---|---|---|
| `repeatable` | `None` (свободный диалог) | `max_completions` (0 = ∞) | — | нет |
| `one_time` | `None` | всегда `1` | — | нет |
| `side_task_once` | `_task`-квест | всегда `1` | `True` | да |
| `side_task_repeatable` | `_task`-квест | `max_completions` (0 = ∞) | `False` | да |

#### Генерация Python-кода

`generate_python_code` детерминированно рендерит `create_project()`: сначала `Dialog`, затем `CustomSquad`, `CustomNpc`, `Quest`, затем `ModProject`. `_collect_imports` собирает только реально используемые классы `aqm`. Рендеринг сохраняет `model_extra` (`_extra_kwargs`), `npc_location`, `transfer_conditions`, `extra_condlists`, варианты, `warfare_capture`, действия/условия. `generate_single_quest_python_code(workspace, quest_index)` копирует один квест, рекурсивно собирает все строки `_iter_strings`, оставляет только кастомные NPC/отряды, чьи ID встречаются в квесте, и передаёт урезанный `WorkspaceProject` в `generate_python_code`; индекс вне диапазона → `IndexError`.

### 2.4. `qt_studio/core/importer.py`

Публичная функция: `import_python_script(py_path: str | Path) -> WorkspaceProject`.

`_load_module(path)` создаёт `importlib.util.spec_from_file_location` с именем `_qt_studio_import_<hash>`, исполняет модуль и удаляет его из `sys.modules` в `finally`. `_project_from_module` сначала вызывает `create_project()`, затем перебирает атрибуты с `"project"` в имени (не начинающиеся с `_`): готовый `ModProject` или callable, возвращающий `ModProject`; иначе `ValueError`.

`_dump(item)` → `model_dump(mode="python", exclude_none=True)` для Pydantic, `dict` для словаря, иначе `{}`; при отсутствии `type` подставляет имя класса.

`_phrase_tree(dialog)` восстанавливает дерево из `dialog.phrases` (словарь `int -> Phrase`) рекурсивно с кэшем и защитой `visiting`; корень — `phrases[0]`, иначе минимальный ключ. `speaker` выводится эвристикой: чётный `id` → `actor`, нечётный → `npc`. `_dialog_draft` переносит `id`, `npc_id`, `preconditions`; `mode`/`max_completions` не восстанавливаются (получают дефолты `repeatable`/`0`).

`_stage_draft` переносит `id = s{stage.id+1}`, тексты, цель, `target_squad_id`, `on_start_actions`, `descr_variants`, `target_variants`, `warfare_capture`; `transition_conditions`/`fail_conditions` берутся из `quest.transfer_conditions[stage_id]` (`complete`/`fail`).

`_quest_draft` собирает кандидатов диалогов из `quest.dialog_id` и `quest.dialog_ids`, выбирает take-диалог по `role`/`id`, сортирует этапы по `id`, раскладывает остальные диалоги: `turnin` → `return_to_giver_stage` (или последний этап), прочие → последовательно по этапам (`branch_index`). Переносит награды, флаги, инфопоршни, `cleanup_infos`, `extra_condlists`.

`_populate_workspace` собирает `npcs`, `squads`, `smarts`, `items`, `infos` из `project.npcs/squads/quests/dialogs/stages/transfer_conditions/actions/condlists` и добавляет их в палитру/`info_portions` (кастомные ID не дублируются в палитре).

`import_python_script`: проверяет файл, грузит модуль, строит `QuestDraft` для каждого `project.quests.values()`, свободные диалоги — все `project.dialogs`, у которых `task_id is None`; `custom_npcs/custom_squads` — `model_dump(exclude_none=True)`; затем `_populate_workspace` и `sync_custom_palette`.

Ограничения импорта: исполнение произвольного `.py` (побочные эффекты модуля выполняются); требуется либо `create_project()`, либо объект/фабрика с `"project"` в имени; роли, `mode`, `max_completions`, bridge-структура и `link_role` не восстанавливаются; `speaker` определяется чётностью `Phrase.id`; условия/действия с несериализуемыми полями теряют часть данных.

### 2.5. `qt_studio/core/quest_deletion.py`

`CascadeDeletePlan`:

| Поле | Тип | Дефолт |
|---|---|---|
| `target_quest_id` | `str` | обязателен |
| `target_title` | `str` | `""` |
| `cascade_quest_ids` | `list[str]` | `[]` |
| `parent_quest_ids` | `list[str]` | `[]` |
| `detached_quest_ids` | `list[str]` | `[]` |
| `cascade_info_portions` | `list[str]` | `[]` |
| `remaining_quest_ids` | `list[str]` | `[]` |

Свойства: `count` = длина каскада; `quest_ids` — псевдоним `cascade_quest_ids`.

Обходы: `_walk_phrases(dialog)` — DFS с защитой по `id(node)`; `_iter_dialogs(quest)` — take + диалоги этапов без дублей; `iter_quest_actions`, `iter_quest_action_lists`, `iter_quest_conditions`, `iter_quest_condition_lists` покрывают quest-actions, stage-actions, реплики, `transition_conditions`, `fail_conditions`, `descr_variants`/`target_variants`, `extra_condlists`.

`_action_target(action)` = `target_quest_id` → `task_id` → `quest_id`.

`collect_quest_own_infos(quest)` объединяет `effective_complete_info`, `complete_info`, `done_info`, `taken_info`, `cleanup_infos`, все `give_info`, а также bridge-поршни (`bridge_ready_info`/`bridge_info` или `f"{quest.id}_bridge_ready"` при `add_bridge_stage`).

`collect_dialog_own_infos(dialog)` добавляет `{id}_done`, `{id}_active`, `{id}_task`, `{id}_done_1..N` (N = `max(1, max_completions)`), те же имена для `{id}_task`, плюс все `give_info`.

`_collect_squad_death_infos` берёт `target_squad_id`, `squad_id`/`squad_alias` из условий и стартовых действий, `death_info` (или `info`) из `squad_dead`-условий и `death_infos` кастомных отрядов рабочей зоны.

`_build_edges(workspace)` возвращает `(children, parents)`:
- `produced_by[info]` — множество квестов, порождающих поршень;
- `start_next_quest` → ребро `quest.id → target`;
- `available_info` → рёбра от всех производителей этого поршня;
- `has_info`-условия → рёбра от производителей.

`_deletable_subgraph(target, children, parents)`:
1. Обход достижимости по `children` (список-стек, фактически DFS) собирает `reachable`.
2. Greatest fixed point: узел остаётся удаляемым, только если **все** его родители тоже удаляемы; узлы с внешним родителем удаляются из `deletable` (защита Diamond DAG: общий потомок двух ветвей не удаляется, если вторая ветвь остаётся).
3. Возвращает `(deletable, reachable - deletable)`, где второй набор — `detached`.

`analyze_cascade_delete(workspace, target_quest_id)` проверяет существование цели (`ValueError`), строит рёбра, получает `deletable/detached`, упорядочивает каскад по порядку `workspace.quests`, вычисляет внешних родителей, `produced` (собственные поршни + `death_infos`), `protected` (поршни остающихся квестов + свободных диалогов), `cascade_info_portions = sorted(produced - protected)`, `remaining_quest_ids`.

`execute_cascade_delete(workspace, plan)`:
- пустой каскад — no-op; удаление **всех** квестов → `ValueError`;
- удаляет квесты, затем в оставшихся вычищает действия `start_next_quest`/`give_task` на удалённые ID и условия `has_info`/`dont_has_info` на удалённые поршни;
- удаляет поршни из `workspace.info_portions` и из `palette["info_portions"]` (если такой ключ присутствует);
- зажимает `active_quest_index` в `[0, len-1]`, `active_step_index` в `[0, len(stages)+1]`.

---

## 3. Детальный справочник UI-слоя `qt_studio/ui/`

### 3.1. `qt_studio/ui/app.py`

#### `BusyOverlay(QFrame)`

`_BLOCKED_EVENTS` — множество `QEvent`: `KeyPress, KeyRelease, ShortcutOverride, MouseButtonPress/Release/DblClick, MouseMove, Wheel, ContextMenu, TabletPress/Release`. Конструктор задаёт `objectName="busyOverlay"`, `Qt.WA_StyledBackground`, `BUSY_OVERLAY_STYLESHEET`, `Qt.StrongFocus`, карточку `busyCard` шириной 430 с `busyTitle`, `busyHint`, `QProgressBar(0..100)`; скрыт.

- `start(title)`: сбрасывает progress в 0, `_active=True`, `show()/raise_()`, ставит фокус, при первом запуске `app.installEventFilter(self)`, вызывает `QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)`.
- `advance(value, subtitle=None)`: пошаговый прогресс `0–100%` — зажимает `0..100`, обновляет hint, `repaint()` прогресса и оверлея, снова `processEvents` без пользовательского ввода (`QEventLoop.ExcludeUserInputEvents`).
- `stop()`: `_active=False`, снимает event filter, `hide()`.
- `eventFilter`: при `_active` пропускает события только для себя и потомков (`isAncestorOf`); остальные события из `_BLOCKED_EVENTS` помечает `accept()` и возвращает `True` (событие не доходит до виджетов).
- `keyPressEvent/keyReleaseEvent/mousePressEvent/mouseReleaseEvent` всегда `accept()`.

`MainWindow.run_with_busy_overlay(title, callback)`: если overlay нет — прямой вызов; иначе `overlay.start(title)`, затем через `inspect.signature(callback)` определяет, принимает ли callback позиционный аргумент; вызывает `callback(advance)` или `callback()`; в `finally` дважды `processEvents(ExcludeUserInputEvents)` и `overlay.stop()`. Порядок важен: модальные диалоги (`QDialog.exec`) должны быть закрыты **до** вызова, иначе их собственный event loop конфликтует с блокирующим фильтром.

#### `CodePage(QWidget)`

Поля: `copy_button`, `status` (`mutedLabel`), `editor` (`QPlainTextEdit`, read-only, `NoWrap`, шрифт Consolas 10). `set_code(code)` сохраняет `verticalScrollBar().value()`, заменяет текст, восстанавливает скролл и пишет `"{N} строк"`. `copy_code()` копирует весь текст в `QApplication.clipboard()` и ставит статус `"Скопировано"`.

#### `QuestEditor(QWidget)`

Сигналы: `changed = Signal()`, `delete_quest_requested = Signal(str)` (ID квеста). Конструктор принимает `quest`, `workspace`, `hub`; создаёт `QSplitter` из трёх колонок и `RightStudioPanel`.

- Левая колонка: `block_list` (`QListWidget`) + кнопки `+ Этап`, `↑`, `↓`, `Удалить`, `🗑 Удалить квест`. Строки: `0` — «⚙ Настройки квеста», `1` — «0. Взятие квеста», `row >= 2` — этап `row - 2`.
- `row_for_stage(i) = i + 2`, `stage_index_for_row(row) = row - 2` при `row >= 2`, иначе `-1`.
- `refresh_list(select_row)` перестраивает подписи, не пересоздавая форму во время ввода (`_updating_list`).
- `_show_row(row)` пересоздаёт центральную форму: `SettingsForm`, `TakeForm` или `StageForm`; кладёт её в `QScrollArea`; сбрасывает вертикальный скролл; обновляет доступность кнопок.
- `_on_form_changed` обновляет текст строки этапа и эмитит `changed`.
- `add_stage/move_stage/remove_stage` делегируют `QuestDraft`; удаление единственного этапа запрещено с `QMessageBox.information`.
- `reset_splitter()` выставляет ширины `21% / 53% / 26%` от ширины экрана.
- `set_panel_visible("left"|"right", visible)`.

#### `MainWindow(QMainWindow)`

Состояние: `workspace`, `current_project_path`, `is_dirty`, `completion_hub`, `editors: list[QuestEditor]`, `_last_valid_tab`, `_building`, `_handling_plus`, `_tabs_ready`, `_mode`, `_busy_overlay`.

Компоновка:
- `screen_stack: QStackedWidget` — страница 0 `WelcomeScreen`, страница 1 `workspace_page`.
- Верхняя полоса `topBar`: `workspace_edit` (имя проекта) и 4 checkable-кнопки в эксклюзивном `QButtonGroup`: `quests` («Квесты»), `story` («Карта сюжета»), `free_dialogs` («Свободные диалоги»), `code` («Код (.py)»).
- `tabs: QTabBar` (`mainTabBar`, `setExpanding(False)`, `setMovable(False)`, `setUsesScrollButtons(True)`).
- `stack: QStackedWidget`: сначала все `QuestEditor`, затем `story_page`, `free_dialogs_page`, `code_page`, `empty_page`. Индексы: `story_index = quest_count`, `free_dialogs_index = quest_count+1`, `code_index = quest_count+2`; `merge_index` — псевдоним `code_index` (merge встроен в «Сборку»).

Вкладки:
- `_add_plus_tab()` добавляет вкладку `"+"` с `tabData = -1`.
- `_open_quest_tab(editor_index)` ищет существующую вкладку через `_tab_row_for_editor`, иначе вставляет перед `+`, ставит `tabData=editor_index` и кнопку закрытия.
- `_install_tab_close_button(row, editor_index)` создаёт `QToolButton` `"✕"` (`18×18`, `tabCloseButton`) в контейнере `tabCloseContainer` и ставит через `setTabButton(row, QTabBar.RightSide, container)`; клик вызывает `_close_tab_by_widget`, который находит редактор через `stack.indexOf`, а не по текущему индексу.
- `_editor_index_for_tab(row)` читает `tabData`, кроме `+`; `open_quest_tabs` — список редакторов, открытых во вкладках; `open_quest_ids` — их строковые ID (отдельного поля `_open_quest_ids` в коде нет).
- `_on_tab_clicked(index)`: клик по `+` запрашивает имя, вызывает `workspace.add_quest(title)`, создаёт страницу и вкладку, помечает проект dirty. Клик по обычной вкладке синхронизирует `stack`, `active_quest_index`, `_last_valid_tab`.
- `_on_tab_changed` игнорируется при `_building` и для `+`.
- `close_quest_tab(editor_index)` закрывает вкладку, не удаляя квест; если вкладок не осталось — показывает `empty_page`.

Режимы и меню:
- `_switch_mode(mode)` переключает `stack` и `_mode`; `story` вызывает `story_page.refresh()`, `free_dialogs` — `free_dialogs_page.refresh()` и `_on_free_dialog_row_changed`, `code` — `refresh_code()`.
- Меню «Файл»: `Новый проект` (Ctrl+N), `Открыть` (Ctrl+O), `Сохранить` (Ctrl+S), `Сохранить как` (Ctrl+Shift+S), `Импорт проекта из .py`, `Экспортировать текущий квест (.py)`, `Экспортировать весь проект (.py)`.
- Меню «Вид»: видимость левой/правой панели, скрытые действия БД/Палитры/Сборки, режимы «Ресурсы» и «Сборка», сброс пропорций.
- `save_project_to` вызывает `save_workspace_json`, пишет `record_recent_project`, обновляет `WelcomeScreen` и статус. `open_project_from` выполняет `load_workspace_json` и перестройку внутри `run_with_busy_overlay` с шагами 15/45/75/100%.

Каскадное удаление:
- `open_delete_quest_dialog(quest_id)` создаёт `DeleteQuestDialog`, **до** запуска overlay читает `dialog.plan` и `cascade_ids`, закрывает диалог; при `Accepted` запускает `execute_cascade_delete` и `_on_quests_cascade_deleted`.
- `_on_quests_cascade_deleted(quest_ids, progress)` удаляет только редакторы удалённых квестов, освобождает их `right_panel.close_databases()`, перестраивает `QTabBar` по списку `open_ids` (сохраняя порядок и пропуская удалённые), заново ставит кнопки `✕`, выбирает ближайшую выжившую вкладку, обновляет палитру/БД/карту/диалоги, вызывает `refresh_code()`.

Живая компиляция: `refresh_code()` вызывает `generate_python_code`; любое исключение перехватывается и превращается в комментарий `# Qt Studio: не удалось собрать проект` + сообщение в статус-бар. `closeEvent` при `is_dirty` спрашивает подтверждение, затем закрывает БД всех панелей.

### 3.2. `qt_studio/ui/forms.py`, `styles.py`, `theme.py`

`ui/forms.py` — только реэкспорт `SettingsForm`, `StageForm`, `TakeForm` из `ui/widgets/forms.py` (стабильная точка импорта).

`ui/theme.py`:
- `BASE_FONT_PT = 11.0`, `MIN_UI_SCALE = 1.0`, `MAX_UI_SCALE = 1.2`; `clamp_ui_scale` ограничивает этим диапазоном (docstring о `0.85..1.35` устарел).
- `STYLESHEET` — базовые токены: фон `#17191f`, окно `#13151a`, текст `#e7eaf1`, панели `#1c1f27`, поля `#111319`, границы `#333a48`, акцент `#2a6e66`, hover `#33857a`, danger `#3a2228`; селекторы `QFrame#topBar`, `#card`, `#innerCard`, `#ruleRow`, `#sidePanel`, `QPlainTextEdit#codeEditor`, `QTabBar#mainTabBar`, `QTreeWidget`, `QTableWidget`, `QScrollBar`, `QCheckBox`, `QStatusBar`, `QToolTip`.
- `scaled_stylesheet(scale)` при факторе ≈1 возвращает исходник; иначе регулярно масштабирует `font-size: Npt`, а также `padding`, `margin`, `border-radius`, `min-height` (пиксели округляются, минимум 1).
- `apply_theme(app, scale)` ставит `QFont("Segoe UI")` размером `max(8.0, 11.0*factor)`, `app.setStyleSheet`, сохраняет `app._qt_studio_scale`, ставит `WheelGuard`.
- `WheelGuard(QObject).eventFilter`: для `QComboBox` при невидимом `view()` и для любого `QSpinBox` событие `QEvent.Wheel` игнорируется и поглощается, чтобы прокрутка `QScrollArea` не меняла значения. `install_wheel_guard(app)` хранит единственный экземпляр в `app._qt_studio_wheel_guard`.

`ui/styles.py`:
- `MENU_STYLESHEET`: фон меню `#13151a`/`#18181b`, выбранный пункт `#0f766e`, левая полоса `#2dd4bf`, разделители, `QComboBox QAbstractItemView`.
- `TAB_STYLESHEET`: отступы вкладок, `QToolButton#tabCloseButton` прозрачный, hover `rgba(239,68,68,0.22)`, pressed `0.32`.
- `SCROLLBAR_STYLESHEET`: вертикальный/горизонтальный скроллбар 10 px, handle `#52525b`, hover `#71717a`, pressed `#d97706`, скрытые стрелки.
- `BUILD_LOG_STYLESHEET`: `QPlainTextEdit#buildLog` фон `#09090b`, моноширинный `Cascadia Code/Consolas`.
- `BUSY_OVERLAY_STYLESHEET`: `#busyOverlay` `rgba(9,9,11,0.78)`, карточка `#18181b`, заголовок 15pt, прогресс 8 px с чанком `#f59e0b`.
- `WELCOME_STYLESHEET`: welcome-экран `#0f0f12`, заголовок 26pt, карточки `#18181b`, hover-граница `#f59e0b`, recent-row, кнопка очистки.
- `EXTRA_STYLESHEET` — конкатенация всех блоков; подключается в `theme.STYLESHEET`.

### 3.3. Виджеты `qt_studio/ui/widgets/`

#### `welcome_screen.py`

Константы `RECENT_ORG="AnomalyQuestStudio"`, `RECENT_APP="RecentProjects"`, `RECENT_KEY="recent_projects"`, `RECENT_LIMIT=8`.

- `_normalise_recent(raw)` приводит значение `QSettings` к списку, чистит пустые и дубли по `os.path.normcase`.
- `load_recent_projects()` читает `QSettings`, оставляет существующие `.json` (до 8); если история пуста — сканирует `Path(__file__).resolve().parents[2] / "projects"` (`widgets/welcome_screen.py` → `qt_studio/projects`) и сортирует по `st_mtime` убыванию.
- `record_recent_project(path)` игнорирует не-`.json`, удаляет дубль и вставляет путь в начало, обрезая до 8, затем `sync()`.
- `clear_recent_projects()` записывает пустой список.
- `_project_title(path)` читает `workspace_name` из JSON, иначе `stem`; `_short_path` обрезает длинный путь слева с `…`.
- `RecentProjectButton(QPushButton)` хранит `path`, показывает две строки (название + сокращённый путь).
- `WelcomeScreen`: три карточки `Создать новый проект`, `Открыть проект (.json)`, `Импортировать из .py`; правая прокручиваемая панель истории. Сигналы: `create_project_requested()`, `open_project_requested()`, `import_project_requested()`, `recent_project_requested(str)`. `refresh_recent_projects()` очищает layout и перестраивает кнопки; `clear_recent()` очищает историю.

#### `story_map.py`

Константы: `CARD_W=250`, `CARD_H=135`; `CENTER_X=800`, `LAYOUT_MARGIN=24`, `HORIZONTAL_SPACING=44`, `VERTICAL_SPACING=36`, `SUBQUEST_ROW_GAP=20`, `SUB_LANE_MARGIN=14`, `SUB_LANE_STEP=18`, `SUB_START_STEP=12`, `MAIN_LANE_SPREAD=60`, `MAIN_LANE_Y_STEP=6`; цвета `ROOT_NODE_HEX="#f59e0b"`, `LEVEL_ONE_NODE_HEX="#38bdf8"`, `WARFARE_BADGE_HEX="#ef4444"`, `STORY_BADGE_HEX="#0ea5e9"`; затухание `SATURATION_DECAY_PER_DEPTH=0.22`, `VALUE_DECAY_PER_DEPTH=0.08`, `MIN_SATURATION_FACTOR=0.20`.

`_accent_for_depth(depth)`: 0 — янтарь, 1 — бирюза, далее HSV-затухание насыщенности/яркости с нижним порогом. `_card_fill_for_depth` — тёмная заливка с hue/насыщенностью акцента и value `max(24, 42 - 5*depth)`. `_shorten`, `_two_lines` — обрезка текста и укладка описания максимум в две строки.

`QuestCard(QFrame)`: фиксированный размер 250×135, `activated = Signal(int)`. Содержит бейдж режима (`STORY`/`WARFARE`), бейдж роли (`Основной` или `Звено • Колено N`), заголовок, строку `NPC/Этапов`, двухстрочное описание. `set_delete_highlight(state)`:
- `""` — обычная рамка акцента;
- `"delete"` — рамка `#ef4444` и бейдж `🗑 БУДЕТ УДАЛЕНО`;
- `"parent"` — рамка `#f59e0b` и бейдж `✂ Отвяжется от удаляемого`.

Клик отличается от перетаскивания по манхэттенскому смещению > 4 px; одиночный левый клик эмитит `activated(quest_index)`.

`MapCanvas(QWidget)`: хранит `edges: list[(parent, child, kind, QColor)]`. `_main_edge_lanes` группирует магистральные рёбра по ребёнку, сортирует родителей по X и назначает `(lane_index, lane_count)`. `_main_edge_segments` строит три ортогональных отрезка (вниз от родителя → горизонталь на средней Y → вниз к ребёнку) с разводом `end_x` и `mid_y` при нескольких входах. `_sub_edge_lanes` группирует боковые рёбра по `(parent, side)`, сортирует по Y. `_draw_sub_edge` выбирает сторону, рассчитывает вертикальный «лейн» в коридоре `gap`, разводит точки выхода по высоте и рисует три отрезка + стрелку. `paintEvent` рисует все рёбра (`QPen(color, 2)`, `FlatCap`, `MiterJoin`), затем карточки (дочерние виджеты) отрисовываются Qt поверх.

`StoryMapWidget`: `quest_open_requested = Signal(int)`; поля `card_items`, `edge_items`, `backbone_cards`, `card_by_quest`, `card_depths`, `_links_cache`, `_delete_quest_ids`, `_delete_parent_ids`, `_delete_preview`. Панорамирование СКМ: фильтр ставится на `scroll_area.viewport()`, `canvas` и каждую `QuestCard`; `MouseButtonPress(Middle)` запоминает глобальную точку и значения скроллбаров, `MouseMove` смещает оба скроллбара, `MouseButtonRelease` завершает; курсоры `ClosedHandCursor`/`ArrowCursor`.

Алгоритм `refresh()`:
1. Пересоздаёт `MapCanvas`, очищает списки.
2. `_links()` собирает рёбра только из `start_next_quest` (не `give_task`) и из пары `candidate.effective_complete_info() == quest.available_info`; роль из `link_role`, иначе `main_next`.
3. `_break_cycles(links, count)` — итеративный трёхцветный DFS (WHITE/GRAY/BLACK); ребро в GRAY-вершину отбрасывается, остальные копируются; так получается DAG без обратных рёбер.
4. `_main_layers` — Kahn с min-heap и longest-path: `layer[child] = max(layer[child], layer[parent]+1)`; корни — вершины без входящих рёбер, имеющие исходящие; изолированные после разрыва получают слой 0; результат — список слоёв.
5. Лес подквестов: `sub_adjacency` только по роли `subquest`; `claimed` стартует со всех магистральных вершин; каждый подквест закрепляется ровно за одним родителем.
6. `subtree_height` (post-order, `CARD_H` + `SUBQUEST_ROW_GAP`), `chain_columns` (глубина цепочки), `greedy_partition` (сортировка по убыванию высоты, балансировка левой/правой суммы).
7. `plan[node] = (direction, left, right)`: в слое из нескольких узлов левая половина отдаёт всех детей влево, правая — вправо, центральный — жадное деление; направление крыла `left/right/both`.
8. `column_gap` расширяется под число параллельных лейнов; `place_wing`/`place_subtree` кладут детей с шагом `CARD_H + SUBQUEST_ROW_GAP` по вертикали и `CARD_W + column_gap` по горизонтали.
9. Слои центрируются относительно `CENTER_X`: нечётный слой — центральный узел ровно на оси, чётный — пара симметрично; при наличии внутренних крыльев центрального узла шаг увеличивается. `layer_top` растёт на максимальную высоту стека + `VERTICAL_SPACING`.
10. Непривязанные квесты выкладываются отдельной секцией «Отдельные / непривязанные квесты» рядами до 4.
11. Если `min_x < LAYOUT_MARGIN`, все позиции сдвигаются вправо, `center_x` увеличивается.
12. Создаются карточки, выставляется `side`, `subtree_direction`, геометрия; размер холста `max(2*center_x, max_x+margin) × max(400, max_y+margin)`.
13. Рёбра добавляются в `canvas` с `kind="main"` для `main_next` и `"sub"` для `subquest`, цвет — акцент родителя.
14. `_finalize_cards()` сортирует карточки по `quest_index` и повторно применяет подсветку удаления.

`set_delete_highlight_ids(quest_ids, parent_ids)` и `clear_delete_highlight()` управляют режимом предпросмотра; `_apply_delete_highlights` проходит по карточкам и выставляет `delete`/`parent`/`""`. `scroll_to_quest(id)` использует `ensureWidgetVisible`; `fit_view()` сбрасывает скроллбары в 0.

`DeleteQuestDialog(QDialog)`: `quests_deleted = Signal(list)`; в конструкторе вызывает `analyze_cascade_delete`, строит сводку (цель, каскад, родители, отвязываемые потомки), встраивает `StoryMapWidget` с подсветкой, список удаляемых поршней, кнопки «Отмена»/«Подтвердить удаление». `confirm_delete()` только `accept()`; фактическое удаление выполняет `MainWindow`.

#### `free_dialogs.py`

`DIALOG_MODES`: `repeatable`, `one_time`, `side_task_once`, `side_task_repeatable`. `TASK_MODES = {side_task_once, side_task_repeatable}`, `REPEATABLE_MODES = {repeatable, side_task_repeatable}`.

`FreeDialogsWidget` (`changed = Signal()`): сплиттер из трёх колонок.
- Левая: `dialog_list`, `+ Диалог`, `Удалить`; подпись строки — `id · первая реплика · npc`.
- Центр: карточка настроек (`id_edit`, `mode_combo`, `limit_spin` 0..99 со специальным текстом «Бесконечно», `npc_edit` типа `npcs`, `task_box` с заголовком/описанием/меткой, `conditions`), карточка `PhraseTreeWidget`.
- Правая: `RightStudioPanel`; при смене workspace пересоздаётся с закрытием старых БД.

Ключевые методы: `_task_context()` = `f"{current.id}_task"` только для `TASK_MODES`; `refresh_combos()`; `refresh()`; `_load_index(row)`; `_on_id_changed` (пустой ID игнорируется, обновляет `tree.set_task_id`); `_on_mode_changed` (для `one_time`/`side_task_once` ставит `max_completions=1`); `_on_limit_changed`; `_on_task_changed`; `_on_npc_changed`; `_on_conditions_changed`; `_update_limit_visibility` (спинбокс только для `REPEATABLE_MODES`).

Удаление: `delete_current_dialog()` подтверждает; `_delete_dialog_at(row)` вызывает `_cleanup_dialog_infos` (удаляет из `workspace.info_portions` и `palette["info_portions"]` только поршни, не используемые другими квестами/диалогами), удаляет диалог, обновляет список и палитру. `add_dialog()` использует `workspace.add_free_dialog()`; алиасы `add_free_dialog`, `remove_free_dialog`, `remove_dialog`.

#### `build_panel.py`

`_validator()` импортирует `aqm.core.validator.ProjectValidator`; если в `aqm` есть класс `ModValidator`, возвращает `(ModValidator, "validate")`, иначе `(ProjectValidator, "validate_project")`.

`_BuildLogHandler(logging.Handler)` с `level=INFO` форматирует запись и передаёт в `panel._append` с цветом по `levelname`; исключения форматирует через `logging.Formatter`.

`BuildPanel(QWidget)` (`build_started = Signal()`, `workspace_changed = Signal()`): поля `workspace`, `last_build_dir`, `last_gamedata_dir`, `last_files`, `_last_export_dir = Path.home()`, `log` (`buildLog`), `merge_panel`, `vanilla_edit`. UI: «Проверить», «Собрать весь проект», «Обзор...» выбора vanilla, «Очистить лог», встроенный `MergePanel(compact=True)`.

- `capture_logs()` — контекстный менеджер: добавляет handler к корневому логгеру и `logging.getLogger("aqm")`, поднимает уровни до `INFO` при необходимости, в `finally` восстанавливает и закрывает handler.
- `_append(text, color, level)` — определяет уровень по префиксам `[CRITICAL]/[WARNING]/[WARN]/[ERROR]/[DEBUG]/[INFO]/[OK]` или по русским словам «успешно/ошибк/предупрежд/ warning», пишет строку с `[HH:MM:SS] LEVEL` и цветом через `QTextCharFormat`; многострочный текст выравнивает по префиксу.
- `run_validation()` — `build_mod_project`, создаёт валидатор (`validator_cls(None)`, при `TypeError` — без аргументов), вызывает метод; `bool` трактуется как результат, объект — читает `.errors`/`.warnings` с `code`/`message`; возвращает `True/False`.
- `choose_export_dir()` — `QFileDialog.getExistingDirectory` с началом `_last_export_dir`, сохраняет выбор.
- `run_build(export_dir=None)` — эмитит `build_started`, очищает лог, выбирает каталог (аргумент или диалог), вызывает `build_mod_project`, затем `_compile_project`.
- `_compile_project(project)` — `output_dir = _target_dir()`, `output_root = output_dir.parent`, `vanilla_root` из поля (или `None`); импортирует `aqm.compiler.builder.ModBuilder`, вызывает `build_project(project, validate=False)`, закрывает builder; ищет самый свежий каталог `gamedata` через `rglob`, при несовпадении переносит его содержимое в `output_dir`, сохраняет `last_gamedata_dir`, `last_build_dir`, `last_files`, печатает файлы.
- Алиасы: `validate()`, `build()`, `validate_clicked`, `build_clicked`.

#### `merge_panel.py`

`MergePanel(QWidget)` (`changed = Signal()`, `merged = Signal(int)`); `compact=False` — заголовок, сплиттер (список файлов + лог), `compact=True` — список и кнопки без видимого лога, сообщения уходят в `set_log_sink`.

Файлы: `add_files_dialog()` (`*.json *.py`), `add_file(path)` (только существующие `.json/.py`, дубли отклоняются), `remove_selected_file()`, `set_workspace()`, `load_projects()` (`.json` → `load_workspace_json`, `.py` → `import_python_script`, ошибки в лог).

Совместимость: `compatibility_report(include_current=True)` собирает `build_mod_project` текущей зоны и каждого источника, требует минимум 2 проекта, вызывает `MergeValidator(report).validate_chapters(chapters)`, затем `_check_raw_conflicts` (пересечение `available_info/complete_info/taken_info/done_info` и `info` действий между проектами). `check_compatibility()` — кнопка.

Слияние `merge_into_workspace()`: для каждого источника `_merge_workspace(source, auto_prefix)`. При конфликте ID квеста и `auto_prefix=True` ID переименовывается в `make_identifier(source.workspace_name) + "_" + old_id`; также уникализируются `take_dialog.id` и ID диалогов этапов. Свободные диалоги, кастомные NPC/отряды обрабатываются аналогично. Палитра и `info_portions` добавляются без конфликтов. Возвращает число добавленных сущностей, эмитит `changed` и `merged(added)`.

#### `right_panel.py`

`RightStudioPanel` (`palette_changed = Signal()`, `mode_changed = Signal(str)`), режимы `MODE_DB="db"`, `MODE_PALETTE="palette"`, `MODE_BUILD="build"`, `MODE_RESOURCES=MODE_DB`. `QStackedWidget` из трёх полноразмерных страниц: `DatabaseSearchWidget`, `PalettePanel`, `BuildPanel`; кнопки `БД/Палитра/Сборка` — checkable в эксклюзивной группе. Методы `show_db/show_palette/show_build/show_resources/set_mode`, `set_workspace`, `close_databases`. При `palette_changed` вызывает `workspace.sync_custom_palette()`, `_compact_custom_labels()` (замена `[Custom] ` на `★ `), обновляет палитру, кнопки БД, `hub.refresh()` и эмитит сигнал. Множество псевдонимов (`resources_page`, `db_tab`, `palette_tab`, `build_tab`, `resources_mode_button` и т.д.) сохранено для внешних интеграций.

#### `palette_panel.py`

`PalettePanel` (`changed`, `palette_changed`): карточки четырёх категорий `PALETTE_CATEGORIES` с `QListWidget` (`palette_<category>`), строки с подписью и кнопкой `X` (`dangerSmallBtn`), а также карточка инфопоршней (`info_list` + `info_edit` + `+ Поршень`). Кнопки `+ Кастомный NPC` / `+ Кастомный отряд` открывают диалоги из `custom_entities.py`. `refresh()` вызывает `sync_custom_palette()` и перерисовывает всё. Методы `add_palette_item`, `remove_palette_item`, `add_custom_npc/squad`, `remove_custom_npc/squad`, `add_info(name=None)`, `remove_info(index)`, алиасы `add_info_portion`, `remove_info_portion`. Любое изменение вызывает `refresh()`, `hub.refresh()` и оба сигнала.

#### `db_search.py`

Источник: `aqm.get_default_db_path()` → `aqm/data/anomaly_db.sqlite`; открывается `aqm.db.repository.GameDatabase`, ошибки не роняют вкладку. `SEARCH_CATEGORIES`: Все/Смарты/NPC/Отряды/Предметы/Фракции; `CATEGORY_ENTITY_TYPES` переводит код в `entity_type`. `CATEGORY_KEYWORDS` (он же `RUSSIAN_SYNONYMS`) расширяет запрос: оружие/ствол→`wpn`, броня/костюм→`outfit`, патроны→`ammo`, артефакт→`af`, кордон→`esc`, свалка→`gar/garbage`, волк→`wolf/volk`, бинт→`bandage`, пда→`pda`, наёмники→`merc/killer`.

`normalize_text` = `casefold` + удаление `[-_\s]`. `_load_aliases` читает таблицу `aliases` и нормализует `entity_type`; `_load_locations` — `prefix → name_ru`; `_load_assets` кэширует в `_assets`, объединяет `smart/smarts`, `npc/npcs`, `squad/squads`, `item/items`, добавляет алиасы, локацию и фракцию; при отсутствии таблицы `factions` собирает фракции из NPC/отрядов. `_fetch` безопасно возвращает `[]` при ошибке SQL.

`_score_row` — веса: точный ID 1200, префикс ID 1050, точное имя 1150, префикс имени 980, подстрока имени 620, алиасы 920/860/800, локация 760/700/560, фракция 740/680/540, категория 600/560/480, подстрока ID 400. `search(query=None)` фильтрует по категории, при пустом запросе отдаёт первые 50, иначе сортирует по `(-score, entity_type, id)` и берёт до 500. Карточка результата: название, ID, кнопка `+`/`ОК`; `_add_row_to_palette` пишет в `workspace.add_to_palette`, `hub.refresh()`, эмитит `palette_changed`; `sync_palette_buttons()` синхронизирует состояние всех карточек. `close()` закрывает `GameDatabase` и сбрасывает кэш.

#### `custom_entities.py`

`FACTIONS` — 12 пар (русская подпись, технический ID). `_ID_RE = ^[A-Za-z][A-Za-z0-9_]*$`. `_CustomEntityDialog(QDialog)` содержит `result_data`, общую форму, кнопки «Создать/Отмена», `_validate_id` (пустой/не латинский ID → сообщение), `payload()`/`data()`.

`CustomNpcDialog`: поля `id`, `name_ru`, фракция, шаблон (`npcs`), смарт (`smarts`), `immortal`, стартовый предмет (`items`). `build_payload()` создаёт `id, name_ru, name_en, faction, template_npc_id, spawn_smart, immortal, supplies, story_id` и валидирует через `CustomNpc.model_validate`; при ошибке возвращает `{}` и показывает `QMessageBox.warning`. `accept()` закрывает диалог только после успешной валидации.

`CustomSquadDialog`: `id`, фракция, шаблон (`squads`), целевой смарт, количество бойцов 1..1000, `death_info` (`info_portions`). Payload: `id, faction, template_squad_id, target_smart, npc_in_squad=[count,count], death_infos, story_id`; валидация `CustomSquad.model_validate`.

#### `phrase_tree.py`

`PhraseTreeWidget` (`changed = Signal()`): кнопки `+ Игрок`, `+ NPC`, `+ Ветка`, `Удалить`; `QTreeWidget` (`phraseTree`, indentation 22); карточка редактора: `speaker_combo` («Игрок (actor)» / «NPC»), `text_edit` (RUS), `EngTextField` (multiline), `ConditionListWidget`, `ActionListWidget`, информационная подсказка `npc_rules_hint`.

Методы: `set_dialog(dialog)`, `set_phrases(list)`, `set_workspace`, `set_task_id`, `refresh_combos`, `selected_node()` (данные из `Qt.UserRole`), `_next_id()` (первый свободный `pN`), `_rebuild(select)` (рекурсивно строит элементы, `expandAll`, выбирает узел), `_load_selected()` (заполняет поля, включает/выключает редакторы), `set_speaker(speaker)` (меняет говорящего; при `actor → npc` переносит условия и действия на ближайшего родителя `actor` или очищает их), `_on_text_changed/_on_eng_changed/_on_conditions_changed/_on_actions_changed`, `add_player_phrase`, `add_npc_phrase`, `add_branch` (спикер меняется на противоположный), `delete_selected` (удаляет узел с поддеревом).

Канон UI: при `speaker == "actor"` секции «Условия показа» и «Действия при выборе» видимы; при `speaker == "npc"` они скрываются (`setVisible(False)`), а вместо них показывается подсказка «В движке X-Ray условия и действия задаются на репликах игрока (при выборе варианта ответа)». `_loading` подавляет сигналы при программной загрузке; `_apply_rule_sizing` фиксирует высоту строк правил. `_load_selected()` целиком обёрнут в `setUpdatesEnabled(False/True)` (`try/finally`), поэтому на выбранную реплику приходится один перерасчёт компоновки; простой просмотр реплики не эмитит `changed` — сигнал отправляется только при реальном редактировании текста, условий, действий или смене говорящего.

#### `rule_rows.py`

`PaletteComboBox(QComboBox)` и `QuestComboBox(QComboBox)` — редактируемые комбобоксы:
- `QCompleter` с `Qt.CaseInsensitive`, `PopupCompletion`, `setFilterMode(Qt.MatchContains)`; пункты и закрытое поле обрезаются `Qt.ElideRight`; после выбора/потери фокуса курсор ставится в начало (`setCursorPosition(0)`). `QCompleter` создаётся лениво — при первом фокусе/показе popup/клике (`_ensure_combo_completer`), а не в конструкторе каждой строки.
- Готовые `QStandardItemModel` кешируются по категориям палитры и по ключу `(current_value, exclude_value)` для квестов (`_PALETTE_MODELS_ATTR`/`_QUEST_MODELS_ATTR`); строки подключают модель через `setModel()` за O(1), без повторного `addItem`-наполнения. Кеш сбрасывается только при изменении палитры/списка квестов (`_invalidate_entry_cache`). Само наполнение комбобокса отложено (`defer_population`, `_ensure_items`) до первого показа/фокуса.
- `showPopup()` задаёт ширину popup `min(max(width, 540), 680)`.
- Клик по `lineEdit` или по комбобоксу откладывает `showPopup` через `QTimer.singleShot(0, ...)`, чтобы меню не закрывалось сразу.
- `PaletteComboBox` источники: категория палитры, `info_portions` (включая `effective_complete_info` всех квестов с пометкой `[Квест]`), `all_targets` (smarts+npcs+squads) и составные `"npcs+squads"`; `_entries` возвращает `(подпись, чистый id)`, `get_value()` предпочитает `itemData`, иначе извлекает ID из `Название (id)`.
- `QuestComboBox` показывает `Название — quest_id`, опционально первым пунктом «Текущий квест: …».

`CONDITION_TYPES` и `ACTION_TYPES` — человекочитаемые подписи + точные `type` из `aqm`. `CONDITION_FIELDS`/`ACTION_FIELDS` — `FieldSpec = (field, caption, kind, default)`, где `kind ∈ text,int,quest,link_role,mode,bool,check,list`. `FIELD_COMPLETION_CATEGORIES` связывает `(type, field)` с категориями autocomplete.

`_RuleRowBase(QFrame)` (`changed`, `remove_requested(object)`): `type_combo` + изначально пустой `QStackedWidget`; страница конкретного типа создаётся лениво через `_ensure_type_page(type_name)`/`_build_type_page` только при первом обращении (в `set_data`, `data`, смене типа или первом показе), а не все ~15 страниц сразу. Поля создаются в `_make_editor`; `link_role` — `Следующий основной квест` (`main_next`) / `Подквест-звено` (`subquest`), дефолт зависит от владельца (`on_complete_actions` → `main_next`, иначе `subquest`). `_refresh_dynamic_visibility` скрывает поля bridge, пока не включён `add_bridge_stage`. `set_data` заполняет известные поля и сохраняет неизвестные в `_extra_data`; `data()` возвращает `type` + поля + extras, для `give_task` подставляет контекстный `task_id`, для `complete_task` — `_task_id`, для `start_next_quest` — дефолтную `link_role`. Для совместимости доступны алиасы `to_item()`/`data()` и `set_item()`/`set_data()`; новые страницы подключают свои сигналы через `_connect_page_editors`, не дублируя уже созданные.

`ActionRuleRow` дополнительно собирает нижнюю панель `bridgePanel` (`bridge_title`, `bridge_descr`, `bridge_target_alias`) и чекбокс «Этап-связка в КПК» лениво — при первом создании страницы `start_next_quest` (`_decorate_start_next_page`). `_RuleListBase` управляет списком строк (`add_row`, `_remove_row`, `set_items`, `items`, `row_count`, `set_task_id`, `set_workspace`, `refresh_combos`, `set_quests`); `set_items` переиспользует уже созданные строки правил (пул `_RuleRowBase`), добавляя/удаляя только разницу, а не пересобирая список целиком. `ConditionListWidget` и `ActionListWidget` — конкретные списки.

#### `completion.py`

`CATEGORY_INFO="info_portions"`, `COMPLETION_CATEGORIES = (*PALETTE_CATEGORIES, CATEGORY_INFO)`. `items_from_workspace(workspace, categories)` возвращает уникальные ID/имена. `CompletionHub(QObject)` (`updated = Signal()`) хранит `_items` по категориям, `refresh()` перечитывает, `items(categories)` объединяет без дублей, `set_workspace`. Глобальный singleton хранится в `_HUB` и `app._qt_studio_completion_hub`; `get_completion_hub()/set_completion_hub()` проверяют живость через `shiboken6.isValid`. `attach_line_completer(edit, categories, workspace=None, hub=None)` ставит `QCompleter` с `MatchContains`, обновляет модель по `hub.updated` и при скрытии popup; `_PopupWheelGuard` не даёт колесу менять скрытый список.

#### `eng_text.py`

`EngTextField(QWidget)` (`changed = Signal()`): кнопка-спойлер `▶ Английский текст (ENG) — необязательно` / `▼ Английский текст (ENG)`; внутри `QLineEdit` или `QPlainTextEdit` (multiline, высота 72). `setText()`/`set_value()` подавляют `changed` через `_loading`; `text()` возвращает введённое; `is_expanded()`.

#### `forms.py` (виджеты)

`SettingsForm` (`changed`): карточка настроек квеста — `title_edit`, `title_en_field`, `descr_edit`, `descr_en_field`, `giver_edit` (`npcs`), `money_spin` (0..1e9, суффикс ` RU`), `item_edit` (`items`), `item_count` (1..10000), `story_check`, `warfare_check`, `complete_info_edit` (`info_portions`, дефолт `effective_complete_info()`). Скрытый `available_after_combo` хранит совместимость со старыми проектами. `_sync` переносит значения в `QuestDraft`; при смене квестодателя обновляет `npc_id` только у диалогов, где он пуст или равен прежнему. `_on_available_after_changed` связывает `available_info` и добавляет/удаляет `HasInfo` в корне диалога взятия. Карточка событий содержит `ActionListWidget` для `on_init_actions`, `on_complete_actions`, `on_fail_actions`.

`TakeForm` (`changed`): карточка «0. Взятие квеста», внутри `PhraseTreeWidget` для `quest.take_dialog`; действие `give_task` добавляется вручную в дереве.

`StageForm` (`changed`): карточки «Задача в КПК и метка на карте» (`title`, `title_en`, `descr`, `descr_en`, `target_edit` типа `all_targets`), «События при старте этапа» (`start_actions`), «Диалоги во время этапа» (`QTabWidget`, `+ Диалог`, `Удалить`, для каждого диалога — `npc_edit` и `PhraseTreeWidget`), «Условия провала этапа», «Условие перехода». `_sync` переносит поля; `warfare_capture` вынимается из списка переходов в `stage.warfare_capture` только при заполненных `smart_alias` и `enemy_squad_alias`; `add_dialog` создаёт `DialogDraft(id=f"{stage.id}_dialogN")` с одной репликой; `remove_dialog` удаляет текущий диалог.

---

## 4. Руководство по расширению архитектуры

### 4.1. Чек-лист добавления нового условия или действия

1. **`aqm`**: убедиться, что класс существует в `aqm.core.models` и экспортируется из `aqm`; проверить его поля и `extra`-политику по [API_v2.md §2.2–2.3](../docs/API_v2.md).
2. **`qt_studio/ui/widgets/rule_rows.py`**:
   - добавить пару `(подпись, type)` в `CONDITION_TYPES` или `ACTION_TYPES`;
   - добавить `FieldSpec`-список в `CONDITION_FIELDS`/`ACTION_FIELDS`;
   - при необходимости добавить `(type, field) → категории` в `FIELD_COMPLETION_CATEGORIES`;
   - если нужен новый `kind`, расширить `_make_editor`, `_set_field`, `_get_field` и `data()`.
3. **`qt_studio/core/compiler.py`**:
   - для условия — ветка в `_condition_from_dict` с валидацией обязательных полей и `**_extras(...)`;
   - для действия — ветка в `_action_from_dict` (аналогично, с `task_id`/alias-подстановками при необходимости);
   - если правило участвует в графе или удалении — обновить `core/quest_deletion.py` (`collect_*`, `_build_edges`, `_remove_*`).
4. **`qt_studio/core/models.py`**: новые поля правил не требуются (правила — `dict`), но при новом виде сущности добавить датакласс и сериализацию в `io_project.py`.
5. **Проверка**: `BuildPanel.run_validation` должен пройти `ProjectValidator`, а `generate_python_code` — содержать новый класс в `_collect_imports`.
6. **Совместимость**: неизвестные поля старых JSON сохраняются в `_extra_data` и доходят до `extra="allow"`; при переименовании поля предусмотреть чтение старого ключа в `set_data`.

### 4.2. Точки интеграции DLTX и сторонних аддонов

Текущий код **не генерирует DLTX**: `core/compiler.py` собирает только `ModProject`, а `BuildPanel` передаёт в `ModBuilder` лишь `output_dir` и `vanilla_root`. `docs/API_v2.md §3.1` фиксирует прямое перекрытие файлов вместо DLTX, поэтому поддержка `mod_*.ltx` — расширение, а не существующее поведение.

Точки, которые нужно задействовать:

1. **Индексация внешних `.ltx` — `ui/widgets/db_search.py`.**
   - `_load_assets()` — единственная точка сборки кэша; сюда добавляется сканирование каталогов аддонов и парсинг секций `[section]`/параметров.
   - `SEARCH_CATEGORIES`, `CATEGORY_ENTITY_TYPES`, `ENTITY_TO_PALETTE` расширяются типом `ltx`/`config`; категория палитры должна быть добавлена в `models.PALETTE_CATEGORIES` (сейчас жёстко 4 категории).
   - `_score_row` и `normalize_text` уже дают подстрочный поиск; для секций LTX достаточно добавить поля `section`, `source_path`, `addon` и вес в `_score_row`.
   - `refresh_combos()`/`PaletteComboBox` автоматически подхватят новые записи, если они попадут в `workspace.palette`.

2. **Сборка с пользовательскими конфигами — `ui/widgets/build_panel.py`.**
   - `BuildPanel` уже хранит `vanilla_edit`/`vanilla_root_edit`; сюда добавляется выбор каталога аддона и список `custom_configs`.
   - `_compile_project(project)` — место вызова `ModBuilder`: сейчас `ModBuilder(output_dir=..., vanilla_root=...)`. При появлении параметра `custom_configs` в SDK его нужно передать здесь, сохранив `builder.close()` в `finally` и текущую пост-обработку `gamedata`.
   - `capture_logs()` уже перенаправляет логи `aqm` в журнал, поэтому диагностика LTX будет видна без изменений UI.

3. **Модель и компилятор — `core/models.py` + `core/compiler.py`.**
   - Для сохранения списка внешних конфигов добавить поле в `WorkspaceProject` (например, `custom_configs: list[dict[str, Any]]`) и сериализовать его в `workspace_to_dict/from_dict` с дефолтом `[]` (обратная совместимость старых JSON).
   - В `build_mod_project` прокинуть данные в `ModProject` только после появления соответствующего поля в `aqm`; иначе хранить их в рабочей зоне и передавать напрямую в `ModBuilder` из `BuildPanel`.
   - `MergePanel._merge_workspace` должен объединять новые записи по аналогии с `custom_npcs/custom_squads` (deepcopy + уникализация ID).

4. **Контракты, которые нельзя нарушать.**
   - `build_mod_project` обязан оставаться детерминированным и не зависеть от Qt.
   - `generate_python_code` должен продолжать импортировать только классы, реально использованные в проекте (`_collect_imports`).
   - Любое новое поле `WorkspaceProject` должно иметь дефолт и мягкий разбор в `workspace_from_dict`, иначе старые `.json` перестанут открываться.

