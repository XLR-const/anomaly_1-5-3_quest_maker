# GUI Architecture Report — Anomaly Quest Studio

**Дата аудита:** 2026-11-30  
**Предмет:** ядро `aqm`, эталонные сценарии и текущий Dear PyGui-редактор `desktop_app`.  
**Цель:** самодостаточная спецификация UI, которая (1) удобна мододелу, (2) не теряет ни одного поля/сценария SDK, (3) привязывает каждую механику к конкретному месту интерфейса.

> **Примечание о путях.** Эталонные скрипты действительно лежат в `examples/` с префиксом `build`: `examples/build_golden_test.py` и `examples/build_story_relay.py`. Отдельного `examples/build_custom_npc_quest.py` (как и `examples/custom_npc_quest.py`) в этом checkout нет; демонстрация `CustomNpc` находится в `examples/phase3/phase3_5/test_custom_npc.py`. То есть из 14 заданных путей 11 совпали точно, а три «коротких» имени отображены на фактические файлы: `build_golden_test.py`, `build_story_relay.py`, `test_custom_npc.py`. Запрещённые `_unpacked/` и `tools/standart_manual_mod_snapshot.txt` не читались.

> **Границы аудита.** Ни один файл кода/тестов не изменялся. Создан только этот отчёт. Все выводы о текущем GUI сделаны по 14 перечисленным файлам; `desktop_app/project_io.py`, `left_db_search.py` и `theme.py` не читались, поэтому в отчёте они упоминаются только как точки интеграции, без утверждений об их внутренностях.

**Проверенные источники (14):** `aqm/core/models.py`, `docs/API_v2.md`, `examples/build_golden_test.py`, `examples/build_story_relay.py`, `examples/phase3/phase3_5/test_custom_npc.py`, `tests/test_warfare_regression.py`, `desktop_app/app.py`, `desktop_app/state.py`, `desktop_app/graph_model.py`, `desktop_app/codegen.py`, `desktop_app/panels/top_bar.py`, `desktop_app/panels/left_tools.py`, `desktop_app/panels/center_canvas.py`, `desktop_app/panels/right_compile.py`.

---

**Краткое резюме (1 экран).**
1. Текущий GUI — редактор одного линейного квеста; он не покрывает `WarfareCapture`, `condlist`, свободные диалоги, несколько диалогов/действий, полные `CustomNpc`/`CustomSquad` и RU/EN.
2. Отчёт содержит 5 разделов и 73 карточки: каждая механика `aqm` получает статус и конкретное место в UI.
3. Выбран один UX-подход: условия/действия — упорядоченные списки внутри карточек, а не отдельные ноды; `condlist` — единственное исключение.
4. Причина поломки СКМ/зума — самодельная камера в `center_canvas.py` (`560–575`, `386–412`): она двигает ноды и пересоздаёт холст; правильное решение — нативный ImNodes + пересоздание контекста для сброса вида.
5. Компиляция должна быть lossless: все поля, порядок списков, `model_extra`, RU/EN и свободные диалоги; обратный разбор — через `create_project()`/`build_project()` + `graphs_from_project`.
6. Внедрение — два прохода: сначала изолированная навигация/авто-раскладка, затем полное покрытие моделей и UX; `aqm/**` и `test_warfare_regression.py` не трогать.

## Оглавление

- [Раздел 1. Механики SDK и их место в UI](#sec1)
  - [1.0. Паспорт покрытия и матрица эталонных сценариев](#sec1-0)
  - [1.1–1.9. Карточки механик](#sec1-1)
  - [1.10. Полная инвентаризация полей `models.py`](#sec1-10)
  - [1.11. Сводная матрица покрытия](#sec1-11)
- [Раздел 2. Архитектура UX нод, вкладок и связей](#sec2)
  - [2.0. Карта экрана](#sec2-0)
  - [2.1. Выбор: списки внутри карточек](#sec2-1)
  - [2.2–2.4. Вкладки, узлы, поля](#sec2-2)
  - [2.5. Палитра и `info_portions`](#sec2-5)
  - [2.6–2.7. Карта сюжета, свободные диалоги, справочники](#sec2-6)
  - [2.8. Анатомия карточки](#sec2-8)
  - [2.9. Сценарии взаимодействия](#sec2-9)
- [Раздел 3. Навигация холста в Dear PyGui 2.3.1](#sec3)
  - [3.1. Причины поломки: строки и симптомы](#sec3-1)
  - [3.2–3.4. Правило, код, авто-раскладка](#sec3-2)
  - [3.5. Диагностическая таблица](#sec3-5)
  - [3.6. Проверка нативных жестов](#sec3-6)
- [Раздел 4. Компиляция Граф → `ModProject` → `.py`](#sec4)
  - [4.0–4.10. Алгоритм и политика ошибок](#sec4-0)
  - [4.11. Полная карта полей](#sec4-11)
  - [4.12. Два сквозных примера](#sec4-12)
  - [4.13. Обратный разбор: edge cases](#sec4-13)
  - [4.14. Пример выходного `.py`](#sec4-14)
- [Раздел 5. План в 2 прохода](#sec5)
  - [5.1. Проход 1: навигация](#sec5-1)
  - [5.2. Проход 2: полное покрытие](#sec5-2)
  - [5.3. Тестовая матрица](#sec5-3)
  - [5.4. Миграция и риски](#sec5-4)

> **Что изменено в этой редакции.** Отчёт перестроен так, чтобы его можно было читать и как спецификацию, и как чек-лист внедрения: добавлены паспорт покрытия, матрица четырёх эталонных сценариев, полная инвентаризация полей `models.py`, карта экрана, анатомия карточки, пошаговые сценарии взаимодействия, диагностическая таблица навигации, полная карта «поле ↔ узел ↔ виджет», два сквозных примера компиляции, пример выходного `.py` и матрица автотестов.

---

<a id="sec1"></a>
# Раздел 1. Структурированный разбор всех механик SDK `aqm` и их размещение в UI

<a id="sec1-0"></a>
## 1.0. Паспорт покрытия и матрица эталонных сценариев

### 1.0.1. Что именно должно быть покрыто

| Группа | Классы/поля `aqm` | Количество карточек в отчёте |
|---|---|---:|
| Проект | `ModProject`, `name`, `required_mods`, `quests`, `dialogs`, `npcs`, `squads`, `merge`, JSON/YAML, `model_extra` | 7 |
| Квест | `Quest` (идентификация, тексты, PDA, этапы, действия, переходы, провал, награды, поршни, возврат, гейты) | 17 |
| Этап | `Stage`, `TargetVariant`, `DescrVariant`, `WarfareCapture` | 7 |
| Диалог | `Dialog`, `Phrase` | 10 |
| Условия | `HasInfo`, `DontHasInfo`, `HasItem`, `HasMoney`, `SmartOwner` | 5 |
| Действия | `GiveInfo`, `RemoveInfo`, `SpawnSquad`, `RemoveSquad`, `SetTarget`, `ClearSmart`, `SpawnNpcItem`, `GiveItem`, `RemoveItem`, `TakeItem`, `GiveMoney`, `TakeMoney`, `GiveTask`, `CompleteTask` | 14 |
| Кастомные сущности | `CustomNpc`, `CustomSquad` | 5 |
| Локализация/скрытое | RU/EN, таймеры, `fail_conditions`, авто-очистка, `target_seen`, авто-спавн, ID/кодировка, слияние глав | 8 |

**Итого: 73 карточки.** Ниже — не «обзор», а покрытие: для каждого пункта указано, где он живёт в UI и что мешает собрать эталоны.

### 1.0.2. Матрица четырёх эталонных сценариев

| Механика из эталона | `build_golden_test.py` | `build_story_relay.py` | `test_custom_npc.py` | `test_warfare_regression.py` | Текущий GUI |
|---|---|---|---|---|---|
| `WarfareCapture` + `ally_count` | Да (2 этапа) | Нет | Нет | Косвенно (эталон хэшей) | `[Отсутствует]` |
| `requires_faction` + `requires_warfare` | Да (`army` + `True`) | Нет | Нет | Нет | `[Отсутствует]` |
| `Quest.on_init/on_complete/on_fail_actions` | Нет (использует stage) | Да (`SpawnSquad`, `GiveTask`, `RemoveSquad`) | Да (`RemoveItem`) | Нет | `[Отсутствует]` |
| `Quest.extra_condlists` / `QuestCondlist` | Нет | Да (`HasInfo(merc_dead)`) | Нет | Нет | `[Отсутствует]` |
| `transfer_conditions` complete+fail | Косвенно (`warfare_capture`) | Да (complete) | Да (complete) | Нет | `[Сломано]` |
| `CustomSquad.death_infos` / `story_id` | Нет (ванильный squad) | Да | Да | Косвенно | `[Отсутствует]` |
| `SpawnNpcItem` | Нет | Да (ПДА командиру) | Нет | Нет | `[Отсутствует]` |
| `ClearSmart` с 4 полями | Нет | Нет | Да (`keep_story_ids`, `allow_giver_smart`) | Нет | `[Сломано]` |
| `SpawnSquad(mode="story")` | Нет (Warfare) | Да | Да | Нет | `[Сломано]` (mode теряется) |
| Несколько действий в реплике | Да (`TakeItem`+`GiveMoney`+`CompleteTask`) | Да (`RemoveItem`+`CompleteTask`) | Да (`RemoveItem`+`GiveInfo`+`CompleteTask`) | Нет | `[Сломано]` |
| Несколько условий у фразы | Да (`HasItem`+`HasInfo`) | Да | Да (`HasItem` на фразе) | Нет | `[Сломано]` |
| Несколько диалогов на квест | Да (take_assault/solo/turnin) | Да (take/turnin) | Да (take/freedom/turnin) | Нет | `[Сломано]` |
| `Dialog.npc_id` + `npc_location` | Да | Да | Да (два NPC) | Нет | `[Сломано]` |
| `DescrVariant` / `TargetVariant` | Нет | Да | Да (`TargetVariant`) | Нет | `[Отсутствует]` |
| RU/EN тексты | Да | Да | Да | Нет | `[Сломано]` |
| `CustomNpc` полный | Нет | Нет | Да (`freedom`, `veteran`, `story_id`, `actor_dialogs`) | Нет | `[Сломано]` |
| Неквестовый диалог (`task_id=None`) | Нет | Нет | Нет (freedom_dialog всё ещё `task_id=QUEST_ID`) | Нет | `[Отсутствует]` |
| Байт-идентичность генераторов | Эталон | Эталон | Нет | **Главный тест** | `[Есть]` (не трогать `aqm/**`) |

**Вывод матрицы:** текущий GUI физически не может собрать ни один из трёх сюжетных эталонов; он покрывает только `Quest`+один `Stage`+один `Dialog`+один `Phrase`+одно действие. `test_warfare_regression.py` защищает генераторы `aqm`, а не GUI, и должен остаться нетронутым.

### 1.0.3. Матрица «эталон → первый блокер»

| Эталон | Первый блокер в текущем GUI | Где именно | Что нужно |
|---|---|---|---|
| `build_golden_test.py` | Нет `WarfareCapture` | `_build_stage_fields` | секция «Warfare-захват» |
| `build_story_relay.py` | Нет `Quest.on_init_actions` | `_build_root_fields` | три списка действий на root |
| `test_custom_npc.py` | Нет полного `CustomNpc` | `D1` | форма из 24 полей |
| Все три | `text_en` затирается RU | `_compile_phrases` / `_compile_stage` | отдельные EN-поля |

<a id="sec1-1"></a>
## 1.1. Как читать карточки

Для каждой механики используется одна и та же карточка:

- **Механика / Раздел SDK** — точное имя класса/поля из `aqm/core/models.py` или `docs/API_v2.md`.
- **Статус в текущем GUI** — `[Есть]`, `[Сломано]` или `[Отсутствует]`, с указанием, что именно мешает собрать эталонные сценарии.
- **Как и где разместить в UI** — конкретная вкладка/панель/узел/виджет и причина выбора.

### Базовые обозначения UI (используются во всём отчёте)

| Код | Область | Назначение |
|---|---|---|
| `T1` | Верхнее меню | Файл, Проект, Вид, Справка |
| `T2` | Верхняя панель вкладок | `Карта всего сюжета`, `Квест: <title>`, `Свободные диалоги`, `Справочники`, `Главы и слияние`, `Код (.py)`, `+ Новый квест` |
| `L1` | Левая верхняя панель, вкладка «Элементы» | Кнопки добавления узлов и очистки холста |
| `L2` | Левая верхняя панель, вкладка «Палитра» | 4 категории (`smarts`, `npcs`, `squads`, `items`) + список `info_portions` |
| `C1` | Центр, вкладка «Этапы» | Цепочка `quest_root` → `stage` → `stage`… |
| `C2` | Центр, вкладка «Диалоги» | `dialog` → `phrase_actor`/`phrase_npc` |
| `C3` | Центр, вкладка «Свободные диалоги» | Диалоги с `task_id=None` |
| `C4` | Центр, вкладка «Карта всего сюжета» | `quest_card` и главы |
| `C5` | Центр, вкладка «Код (.py)» | Живой сгенерированный скрипт |
| `R1` | Правая панель «Компиляция» | output, Validate, Build, Build current |
| `R2` | Правая панель «Логи и валидация» | Таблица замечаний и лог сборки |
| `P1` | Модальное окно «Свойства проекта» | `name`, `mod_slug`, `author`, `required_mods` |
| `D1` | Модальное окно/карточка `CustomNpc` | Полная форма NPC |
| `D2` | Модальное окно/карточка `CustomSquad` | Полная форма отряда |
| `D3` | Вкладка «Главы и слияние» | `ModProject.merge`, `MergeValidator` |

**Главный принцип размещения:** на холсте находятся только объекты управления (квест, этап, диалог, реплика, правило). Условия и действия — это **упорядоченные списки внутри карточки**, а не отдельные узлы. Обоснование — в Разделе 2.


---

## 1.2. Проект и корневые модели

#### P-01. `ModProject.name`, `.required_mods`, `mod_slug`, `mod_title`, `author`
- **Механика / Раздел SDK:** `ModProject.name` (обязательное), `ModProject.required_mods: list[str]`, extra-поля `mod_slug`, `mod_title`, `author` (сохраняются благодаря `extra="allow"`). `ModProject.merge` использует `mod_slug`/`mod_title`/`name`; slug вычисляется из `name`, если `mod_slug` не задан.
- **Статус в текущем GUI:** `[Сломано]`. `name` редактируется в `right_compile.py` и обновляет `project.name`; `mod_slug` и `author` пишутся только в `state.settings`, но **не** в `project`, поэтому в `generate_python_script` они не попадают (кодоген берёт `project.model_dump()`). `required_mods` вообще нет в UI. Сценарии `build_golden_test.py` (`required_mods=[]`) и `build_story_relay.py` (`mod_slug=PROJECT_SLUG`) нельзя воспроизвести: slug в экспортируемом `.py` не фиксируется.
- **Как и где разместить в UI:** `T1 → Проект → Свойства проекта` (`P1`): `name` (однострочное), `mod_slug` (однострочное, валидатор Lua-идентификатора, кнопка «Сгенерировать из name»), `author`, `required_mods` — динамический список `+ Добавить мод` / `X`. Те же поля дублируются в корневом узле `quest_root` в свёрнутой секции «Проект» (только чтение, чтобы мододел видел контекст, не открывая меню). `required_mods` не проверяется ядром, поэтому в UI показывать подпись «декларативно; ядро не проверяет».

#### P-02. `ModProject.quests`, `.dialogs`, `.npcs`, `.squads` и сквозные ссылки
- **Механика / Раздел SDK:** четыре карты; валидатор `_validate_cross_references` требует: ключ `quests` = `Quest.id`, ключ `npcs` = `CustomNpc.id`, ключ `squads` = `CustomSquad.id`; `Quest.dialog_id`/`dialog_ids` существуют в `dialogs`; `Dialog.task_id` существует в `quests`; `story_id` NPC не дублирует story_id отряда.
- **Статус в текущем GUI:** `[Есть]` модельно: `StudioState` хранит `project`, добавление/удаление квестов поддерживает ссылки; валидация ловит часть ошибок через `validate_project`. Но UI не показывает обратные ссылки («кто использует этот NPC/отряд/диалог»), поэтому ошибки `ModProject` при ручном редактировании JSON/импорте выглядят необъяснимо.
- **Как и где разместить в UI:** `C4` («Карта всего сюжета») — карточки `quest_card`; `C3` — свободные диалоги; вкладка `Справочники` — `npc_card`/`squad_card`. В каждой карточке секция «Используется в» со списком ссылок (квесты/диалоги/этапы), кликабельным переходом. В `R2` замечание с `target_id` должно подсвечивать соответствующий узел (кнопка «Показать»).

#### P-03. `ModProject.merge` и `MergeValidator` (`MERGE-ID-001`, `MERGE-INFO-001`, `MERGE-NS-001`)
- **Механика / Раздел SDK:** `ModProject.merge(*projects, mod_slug=None, mod_title=None)`: объединяет `quests`, `dialogs`, `npcs`, `squads`, `required_mods`; запрещает коллизии ключей и `story_id` (`ValueError`); `MergeValidator.validate_chapters([...], target_slug=...)` даёт отчёт по коллизиям, общим поршням и префиксам.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет ни списка глав, ни вызова `merge`, ни `MergeValidator`. `build_story_relay.py` — это одна глава, но сюжетные моды из нескольких глав собрать нельзя; `docs/API_v2.md §2.13` остаётся неиспользованным.
- **Как и где разместить в UI:** `T2 → Главы и слияние` (`D3`). Слева — список глав (путь к `.py`/`.aqmproj`, `mod_slug`, число квестов/диалогов), кнопки `+ Добавить главу`, `↑/↓`, `Удалить`. Справа — поля `Итоговый mod_slug`, `Итоговый mod_title`, кнопка `Объединить и проверить`. Ниже — таблица `MergeValidator` с кодами и переходом к объекту. После успеха — кнопка `Открыть объединённый проект`. Это единственное место, где пользователь видит межглавные поршни `available_info`/`complete_info` и префиксы.

#### P-04. `ModProject.to_json/from_json/to_yaml/from_yaml`
- **Механика / Раздел SDK:** сериализация с сохранением `model_extra`; методы `to_json()`, `from_json()`, `to_yaml()`, `from_yaml()`.
- **Статус в текущем GUI:** `[Сломано]`. `.aqmproj` сохраняется/открывается через `project_io` (вызовы в `app.py`), но отдельных JSON/YAML экспорта/импорта в меню нет; пользователь не видит, что `model_extra` сохраняется.
- **Как и где разместить в UI:** `T1 → Файл`: `Экспорт проекта → JSON…`, `Экспорт проекта → YAML…`, `Импорт проекта → JSON/YAML…`. В `P1` — чекбокс «Показывать экспертные поля (`model_extra`)». В карточках — секция «Дополнительные поля» с JSON-редактором (см. P-05).

#### P-05. `_MODEL_CONFIG`: `extra="allow"`, `coerce_numbers_to_str`, `populate_by_name`, `validate_assignment`
- **Механика / Раздел SDK:** неизвестные колонки БД сохраняются в `model_extra`; числа приводятся к строкам; алиасы полей; присваивание после создания снова валидируется.
- **Статус в текущем GUI:** `[Сломано]`. `model_dump` сохраняет `model_extra`, поэтому кодоген их не теряет, но UI не даёт их редактировать и не объясняет, почему числовой `npc_id` стал строкой.
- **Как и где разместить в UI:** внизу каждой карточки — сворачиваемая секция `Дополнительные поля (model_extra)` с JSON-полем и кнопкой `Применить`. Рядом — подсказка: «Эти поля не входят в схему, но сохраняются в `.py` и `.aqmproj`». Для `coerce_numbers_to_str` — не показывать отдельный виджет: это прозрачная нормализация; в статусной строке поля показывать «хранится как строка». Для `OptionalId` (`npc_id`, `story_id`, `dialog_id`, `task_id`, `complete_info` и т. п.) пустое значение, `""` и `0` показывать как `—`; для `RequiredId` (`id`, `info`) запрещать пустую строку/пробелы прямо в поле. `validate_assignment` означает, что UI не должен мутировать вложенные объекты «на месте» без пересборки модели: после каждого изменения поля пересобирать `Quest`/`Dialog` (как в Разделе 4).

#### P-06. `phrase_action_mode(actions)` — скрытая функция
- **Механика / Раздел SDK:** определяет режим реплики: `"accept"` (только `GiveTask`), `"turn_in"` (только `CompleteTask`), `"combined"` (любая смесь Lua-действий), `None` (только `GiveInfo`/пусто). Это прямое следствие правила «ровно один `<action>` на реплику».
- **Статус в текущем GUI:** `[Отсутствует]`. UI не показывает режим, а граф всё равно умеет создать только одно действие, поэтому пользователь не понимает, почему награда/второе действие «исчезает».
- **Как и где разместить в UI:** бейдж в заголовке `phrase_npc`/`phrase_actor`: `[GiveTask → accept]`, `[CompleteTask → turn_in]`, `[combined: N]`, `[info-only]`. При наведении — подсказка о порядке исполнения. В `R2` — предупреждение, если `phrase_action_mode == "combined"` и в действиях есть `CompleteTask` вместе с `GiveMoney`/`GiveItem` при пустых `Quest.reward_*`.

#### P-07. `find_phrase_reward_conflicts(project)` — скрытая функция
- **Механика / Раздел SDK:** находит реплики, где `CompleteTask` соседствует с `GiveMoney`/`GiveItem`, а `Quest.reward_money`/`reward_item_alias` пусты. Возвращает человекочитаемые описания; не меняет проект.
- **Статус в текущем GUI:** `[Отсутствует]`. Функция не вызывается ни в `state.run_validation`, ни в кодогене; пользователь может собрать мод с потерянной наградой (валидатор ядра может дать `GRAPH-REWARD-001`, но UI не объясняет причину).
- **Как и где разместить в UI:** `R2`, вкладка «Валидация», отдельный блок «Риски наград» до запуска сборки; каждая строка кликабельна и открывает реплику с красной плашкой: «Награда в этой реплике потеряется. Перенесите `GiveMoney`/`GiveItem` в `Quest.reward_*` или `Quest.on_complete_actions`». В карточке `quest_root` — зеркальная подсказка у полей награды.

---

## 1.3. `Quest`: идентификация, тексты, режимы, этапы, награды, гейты

#### Q-01. `Quest.id`
- **Механика / Раздел SDK:** `RequiredId`, непустой; одновременно ключ `quests`, ID LTX-секции, префикс всех Lua-функций; должен быть валидным Lua-идентификатором `[A-Za-z_][A-Za-z0-9_]*`, без пробелов и `[]=\r\n`.
- **Статус в текущем GUI:** `[Сломано]`. `state.add_quest` создаёт `quest_N`, `rename_quest` переименовывает и правит `Dialog.task_id`; но нет валидации Lua-идентификатора и зарезервированных слов до сборки.
- **Как и где разместить в UI:** в `quest_root` поле `ID` (однострочное) + кнопка «Переименовать…»; в `T2` ID отображается в подписи вкладки мелким шрифтом. Валидация «на лету»: красная рамка и подсказка `end`, `for`, `local`, `nil`, `then`, `true`, `false`, `function`, `return` запрещены.

#### Q-02. `Quest.giver_npc_id`, `.npc_id`, `.npc_location`
- **Механика / Раздел SDK:** эффективный квестодатель = `giver_npc_id or npc_id`; используется в `give_task`, `task_giver_alive`, `condlist_0`, `target_functor`. `npc_location` выбирает `character_desc_<level>.xml`; для привязки диалога приоритет у `Dialog.npc_id`.
- **Статус в текущем GUI:** `[Сломано]`. В `quest_root` есть только `giver_npc` (одно поле, пишется в оба `giver_npc_id` и `npc_id`); `npc_location` отсутствует, поэтому сгенерированный диалог не привязывается к NPC: сборщик даёт warning/`BuildError` (§2.10 API). `build_golden_test.py` и `build_story_relay.py` требуют `npc_location="escape"`/`"zaton"`.
- **Как и где разместить в UI:** `quest_root`, секция «Квестодатель»: `giver_npc_id` (комбобокс `npcs` + ручной ввод), `npc_id` (комбобокс `npcs`, подпись «если giver пуст»), `npc_location` (комбобокс локаций: `escape`, `zaton`, `jupiter`, `deadcity`, … + ручной ввод). Рядом — read-only «Эффективный квестодатель: …». При пустом `npc_location` и заданном `npc_id` — жёлтая плашка «Диалог не привяжется к профилю».

#### Q-03. `Quest.dialog_id`, `.dialog_ids`
- **Механика / Раздел SDK:** `dialog_id` — основной диалог выдачи; `dialog_ids` — все связанные (выдача/сдача/ветки). `ModProject` проверяет существование каждого ID.
- **Статус в текущем GUI:** `[Сломано]`. `compile_quest_graph` создаёт ровно один диалог `quest_id_take` и записывает его в `dialog_id`/`dialog_ids`; сдача, `take_assault`, `take_solo`, `branch` и второй NPC-диалог потеряны. Эталоны `build_golden_test.py` (3 диалога у Q2) и `test_custom_npc.py` (3 диалога, два NPC) невозможны.
- **Как и где разместить в UI:** `quest_root`, секция «Диалоги»: список связанных `dialog`-карточек (read-only, формируется связями `out_dialogs`); выпадающий список «Основной диалог выдачи» (`dialog_id`) из этих карточек. Добавление — кнопкой `+ Диалог` в `L1` и связью с `quest_root`. В `C2` каждый `dialog` имеет роль; это единственный способ получить несколько диалогов.

#### Q-04. `Quest.title_ru/en`, `.descr_ru/en`
- **Механика / Раздел SDK:** тексты КПК; `title_*` — название, `descr_*` — описание; генерируются `st_<slug>.xml` для `rus` и `eng`.
- **Статус в текущем GUI:** `[Сломано]`. `title_ru` задаётся только при создании квеста/переименовании; `title_en` автоматически `New quest <id>`; `descr_ru` есть, `descr_en` отсутствует; `_compile_stage` дублирует `title_ru` в `title_en` и `descr_ru` в `descr_en`.
- **Как и где разместить в UI:** `quest_root`, секция «Тексты КПК»: `title_ru`, `title_en`, `descr_ru` (multiline), `descr_en` (multiline). Рядом — переключатель `EN = RU` (авто) и кнопка «Заполнить EN из RU». В `T2` заголовок вкладки берётся из `title_ru`, при пустом — из `id`.

#### Q-05. `Quest.msg_reward_ru/en`, `.msg_fail_ru/en`
- **Механика / Раздел SDK:** тексты PDA-подсказок при завершении/провале; `None` → автогенерация «Задание выполнено: <title>.» / «Задание провалено: <title>.».
- **Статус в текущем GUI:** `[Отсутствует]`. Нет полей; автогенерация работает, но кастомные формулировки из `build_golden_test.py` (`msg_complete_ru` у этапов) и `build_story_relay.py` не воспроизводятся.
- **Как и где разместить в UI:** `quest_root`, секция «Сообщения»: 4 поля `msg_reward_ru/en`, `msg_fail_ru/en` с placeholder «Авто: Задание выполнено: <title>». Для этапов — аналогичные `msg_complete_*` в карточке `stage`.

#### Q-06. `Quest.is_storyline` (`storyline` в LTX)
- **Механика / Раздел SDK:** `bool`, по умолчанию `True`; попадает в `tm_<mod>.ltx` как `storyline = true/false`; сюжетные цепочки используют `True`.
- **Статус в текущем GUI:** `[Сломано]`. В `_build_root_fields` чекбокс называется «Одноразовый / сюжетный» и пишет `storyline`; это смешивает два разных понятия. `build_golden_test.py` ставит `is_storyline=False`, и это работает, но подпись вводит в заблуждение.
- **Как и где разместить в UI:** `quest_root`, секция «Режим»: чекбокс `Сюжетный (storyline=true)` с подсказкой: «Влияет только на флаг `storyline` в LTX; одноразовость обеспечивают `complete_info`/`done_info` и `_can_take`». Рядом — read-only бейдж `Story`/`Не Story`.

#### Q-07. `Quest.icon`, `.prior`
- **Механика / Раздел SDK:** `icon: str | None` — иконка PDA (`ui_inGame2_...`), по умолчанию `ui_inGame2_Put_v_pripyat`; `prior: int | None (>=0)` — приоритет в PDA, по умолчанию 60.
- **Статус в текущем GUI:** `[Отсутствует]`. Поля не выводятся и не редактируются; значения из импортированного `.py` сохраняются в модели, но пользователь не может их изменить.
- **Как и где разместить в UI:** `quest_root`, секция «PDA»: `icon` — комбобокс с известными иконками + ручной ввод; `prior` — `input_int` с минимумом 0 и placeholder `60`. Рядом — превью иконки (если текстура доступна) или текст.

#### Q-08. `Quest.stages` — непрерывная нумерация и ключи
- **Механика / Раздел SDK:** `dict[int, Stage]`, ключи обязаны идти подряд с `0` и совпадать с `Stage.id`; пустой словарь запрещён; `return_to_giver_stage` обязан существовать.
- **Статус в текущем GUI:** `[Сломано]`. `_stage_order` перенумеровывает этапы по обходу, но не проверяет непрерывность и не даёт пользователю увидеть номера; при удалении/перестановке узлов номера меняются молча. Валидатор `Quest` может упасть, а UI покажет лишь общую ошибку.
- **Как и где разместить в UI:** `C1` — вертикальная цепочка `stage`-карточек; номер этапа — крупный бейдж `0`, `1`, … в заголовке, вычисляется по порядку связей `out_next`, а не хранится в данных. При разрыве цепочки — красная пунктирная связь и плашка «Этапы должны идти подряд с 0». `return_to_giver_stage` — комбобокс с номерами существующих этапов.

#### Q-09. `Quest.on_init_actions`, `.on_complete_actions`, `.on_fail_actions`
- **Механика / Раздел SDK:** списки `Action`; `on_init` → `<quest_id>_start` (после `taken_info`), `on_complete` → `_reward` (после награды/`complete_info`), `on_fail` → `_cleanup` (снимает `taken_info`, затем `cleanup_infos`). В Story `on_init` — штатное место `SpawnSquad(mode="story")`; `on_complete` — `GiveTask(next)`; `on_fail` — `RemoveSquad`.
- **Статус в текущем GUI:** `[Отсутствует]`. В `quest_root` этих списков нет; `SpawnSquad(mode="story")` можно поставить только в `Stage.on_start`, но не в `Quest.on_init`, поэтому цепочки `build_story_relay.py`/`test_custom_npc.py` не воспроизводятся. `GiveTask(next)` в `on_complete` невозможен.
- **Как и где разместить в UI:** `quest_root`, три сворачиваемые секции `При старте квеста`, `При завершении`, `При провале/отмене`. В каждой — динамический список действий (`+ Добавить действие`), все 14 типов, порядок строк = порядок исполнения. Для Story-режима первая строка `on_init` по умолчанию предлагает `SpawnSquad(mode="story")`; для `on_fail` — `RemoveSquad`.

#### Q-10. `Quest.transfer_conditions`
- **Механика / Раздел SDK:** `dict[int, dict[str, list[Condition]]]`, формат `{stage: {"complete": [...], "fail": [...]}}`; транслируется в `status_functor`; проверяется по порядку, `fail` раньше `complete`; при пустом списке — нет перехода.
- **Статус в текущем GUI:** `[Сломано]`. `_compile_stage` создаёт только `{"complete": [одно условие]}`; второго условия нет, `fail` отсутствует; при `condition="none"` перехода нет вообще, и этап «зависает». `build_story_relay.py` требует `complete: [HasInfo(...)]` и `fail`; `build_golden_test.py` — `stage_cleared` через `warfare_capture`, а не `transfer_conditions`.
- **Как и где разместить в UI:** `stage`-карточка, секция «Переход»: два независимых списка — `Условия завершения этапа` (`complete`) и `Условия провала этапа` (`fail`). Каждый — динамический список условий с `+ Добавить условие`; порядок строк сохраняется. Наличие исходящей связи `out_next` и пустой `complete` — предупреждение «Этап не продвинется». Для `warfare_capture` показывать read-only «завершение по зачистке смарта» (движок сам вызывает `stage_cleared`).

#### Q-11. `Quest.fail_on_giver_death`
- **Механика / Раздел SDK:** `bool = True`; если эффективный квестодатель задан, добавляет `condlist_0 = {!task_giver_alive(<quest>)} fail`; `False` отключает авто-провал.
- **Статус в текущем GUI:** `[Отсутствует]`. Поле не выводится; всегда `True`, поэтому нельзя сделать квест, который не проваливается при смерти квестодателя.
- **Как и где разместить в UI:** `quest_root`, секция «Провал»: чекбокс `Проваливать при смерти квестодателя` (по умолчанию включён) + read-only строка `condlist_0 = {!task_giver_alive(<quest>)} fail`, которая исчезает при выключении. Рядом — пояснение, что нумерация `extra_condlists` сдвинется.

#### Q-12. `Quest.extra_condlists` и `QuestCondlist`
- **Механика / Раздел SDK:** `list[QuestCondlist]`; каждый `QuestCondlist(when: list[Condition] min_length=1, result: "complete"|"fail")`; нумерация `condlist_N` продолжает авто-провал; в `when` допустимы только `HasInfo`, `DontHasInfo`, `HasItem`; `HasMoney`/`SmartOwner` дают `BuildError`; сырой `dict` запрещён.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет ни одного `condlist`; цепочка «смерть отряда → `condlist_N` → `complete`» из `build_story_relay.py` и `docs/API_v2.md §2.12` не собирается.
- **Как и где разместить в UI:** отдельный узел `condlist` (красный для `fail`, зелёный для `complete`), подключаемый к `quest_root` выходом `out_rules`. Поля: `result` (комбобокс `Завершить квест` / `Провалить квест`), `when` — динамический список условий. В списке типов условий для `condlist` показывать только `HasInfo`, `DontHasInfo`, `HasItem`; при попытке выбрать `HasMoney`/`SmartOwner` — disabled с подсказкой «Не представимо в LTX; используйте `transfer_conditions` этапа».

#### Q-13. `Quest.reward_money`, `.reward_item_alias`, `.reward_item_count`
- **Механика / Раздел SDK:** награда выдаётся эффектом `_reward` после `task_manager:set_task_completed`; `reward_money >= 0`, `reward_item_alias` — секция/алиас, `reward_item_count >= 1`.
- **Статус в текущем GUI:** `[Есть]` для трёх полей в `_build_root_fields`: деньги, предмет, количество. Но нет валидации «награда в реплике + `CompleteTask`», и нет выбора из палитры `items` с проверкой БД (только combo `items`).
- **Как и где разместить в UI:** `quest_root`, секция «Награда»: `reward_money` (`input_int`), `reward_item_alias` (комбобокс `items` + ручной ввод), `reward_item_count` (`input_int >= 1`). Рядом — плашка «Выдаётся в `_reward`; не дублируйте `GiveMoney`/`GiveItem` в реплике сдачи».

#### Q-14. `Quest.complete_info`, `.taken_info`, `.cleanup_infos`
- **Механика / Раздел SDK:** `taken_info` выдаётся в `_start`, снимается только в `_cleanup`; `complete_info` — в `_reward`, при успехе не снимается; `cleanup_infos` снимаются в конце `_reward` и в `_cleanup`; генератор автоматически добавляет туда все `GiveInfo` из `Stage.on_start_actions` (кроме `complete_info`/`done_info`).
- **Статус в текущем GUI:** `[Отсутствует]`. Нет полей; нельзя собрать взаимоисключающие ветки `assault`/`solo` из `build_golden_test.py`, очистку `mymod_relay_merc_dead` из `build_story_relay.py`, `cleanup_infos=[START_INFO, PDA_INFO, DONE_INFO]` из `test_custom_npc.py`.
- **Как и где разместить в UI:** `quest_root`, секция «Инфопоршни»: `taken_info`, `complete_info` — комбобоксы `info_portions`; `cleanup_infos` — динамический список `+ Добавить поршень` с `X`. Под списком — read-only блок «Автоматически добавятся из этапов: …» (генератор добавляет `GiveInfo` из `on_start_actions`). В карточке `stage` — бейдж «Этот `GiveInfo` попадёт в `cleanup_infos`».

#### Q-15. `Quest.return_to_giver_stage`, `.return_distance`
- **Механика / Раздел SDK:** этап, на котором игрок должен вернуться к квестодателю; `return_distance: float >= 0` (по умолчанию 40 м). Если задан — квест завершается автоматически при приближении; если сдача через диалог — не задавать.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет полей; автоматическая сдача невозможна.
- **Как и где разместить в UI:** `quest_root`, секция «Возврат к квестодателю»: чекбокс `Автозавершение при возврате`, `return_to_giver_stage` (комбобокс этапов), `return_distance` (`input_float`, м). При включении — предупреждение «Уберите `CompleteTask` из диалога сдачи, иначе будет два пути завершения».

#### Q-16. `Quest.available_info`, `.done_info`
- **Механика / Раздел SDK:** маркеры для внешних скриптов/UI; ядро только сохраняет их в `QUESTS` и **не проверяет**; для встроенного гейта используются `requires_faction`/`requires_warfare`.
- **Статус в текущем GUI:** `[Отсутствует]`. Поля не выводятся; межглавная связка `available_info="<mod_slug>_chapter_1_done"` из `docs/API_v2.md §2.13` невозможна.
- **Как и где разместить в UI:** `quest_root`, секция «Внешние маркеры»: `available_info`, `done_info` — комбобоксы `info_portions` + создание нового. Обязательная подпись: «Ядро не проверяет эти поля; для гейта используйте `requires_faction`/`requires_warfare` или `HasInfo` в диалоге». В `C4` — пунктирная связь между главами по `available_info`/`complete_info`.

#### Q-17. `Quest.requires_faction`, `.requires_warfare`
- **Механика / Раздел SDK:** встроенные гейты: `_can_take` проверяет `is_actor_faction(requires_faction)` и `is_warfare()`; `requires_warfare=True` блокирует `_start`/`_status` вне Warfare. `requires_faction` работает и вне Warfare. Смешивать `WarfareCapture` и `SpawnSquad(mode="story")` в одном `Quest` запрещено.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет ни чекбокса, ни выбора фракции; `build_golden_test.py` с `requires_faction="army"` + `requires_warfare=True` не воспроизводится, а `test_custom_npc.py`/`build_story_relay.py` не могут гарантировать Story-режим.
- **Как и где разместить в UI:** `quest_root`, секция «Доступ»: `requires_faction` (комбобокс фракций `stalker`, `bandit`, `dolg`, `freedom`, `killer`, `army`, `ecolog`, `monolith`, `csky`, `renegade`, `greh`, `isg` + пусто), `requires_warfare` (чекбокс). Рядом — переключатель «Режим квеста»: `Story` (снимает `requires_warfare`, запрещает `WarfareCapture`, ставит `SpawnSquad.mode="story"` по умолчанию), `Warfare` (ставит `requires_warfare`, разрешает `WarfareCapture`, запрещает `ClearSmart`/`SpawnSquad(mode="story")`), `Freeplay` (без гейтов). Переключение не переписывает существующие действия без подтверждения.

---

## 1.4. `Stage`: этап, варианты, цель, старт, захват

#### S-01. `Stage.id`
- **Механика / Раздел SDK:** `int >= 0`; ключ в `Quest.stages` обязан совпадать; этапы нумеруются подряд с 0.
- **Статус в текущем GUI:** `[Сломано]`. ID вычисляется порядком обхода, но не отображается; при перетаскивании узлов порядок меняется, а пользователь не видит, какой этап стал `0`.
- **Как и где разместить в UI:** бейдж `Этап N` в заголовке карточки; `N` — вычисляемый, не редактируемый. В `L1` кнопка `+ Этап` добавляет в конец цепочки; перестановка — drag-and-drop узла (с пересчётом связей) или кнопки `↑/↓` в заголовке.

#### S-02. `Stage.title_ru/en`, `.descr_ru/en`, `.msg_complete_ru/en`
- **Механика / Раздел SDK:** заголовок/описание этапа; `msg_complete_*` — уведомление КПК при завершении; `None` → «Этап выполнен: <title>.» / «Stage completed: <title>.».
- **Статус в текущем GUI:** `[Сломано]`. `_build_stage_fields` выводит `descr_ru` (подпись «Задача в КПК») и `msg_ru` (пишется в `msg_complete_ru`); `title_ru/en`, `descr_en`, `msg_complete_en` отсутствуют. `_compile_stage` делает `title = descr.splitlines()[0]`, `title_en=title`, `descr_en=descr` — английские тексты теряются.
- **Как и где разместить в UI:** `stage`-карточка, секция «Тексты этапа»: `title_ru`, `title_en`, `descr_ru` (multiline), `descr_en` (multiline), `msg_complete_ru`, `msg_complete_en` с placeholder автосообщения. Глобальный тумблер `EN = RU` работает и здесь.

#### S-03. `Stage.descr_variants` / `DescrVariant`
- **Механика / Раздел SDK:** `list[DescrVariant(when: list[Condition] min1, text_ru, text_en)]`; проверяются по порядку, побеждает первый, у которого все `when` истинны; иначе базовый `descr_*`; XML-ключи `_descr_v1`, `_v2`, … стабильны.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет списка вариантов; `build_story_relay.py` использует `DescrVariant(when=[HasInfo(INFO_GUARD_DEAD)], ...)`, и этот текст теряется.
- **Как и где разместить в UI:** `stage`-карточка, секция «Варианты описания»: динамический список `+ Добавить вариант`; каждая строка — свёрнутая подкарточка с условиями `when` (динамический список) и полями `text_ru`/`text_en`. Порядок строк = порядок проверки; кнопки `↑/↓`; бейдж `v1`, `v2`.

#### S-04. `Stage.target_alias`, `.target_variants` / `TargetVariant`
- **Механика / Раздел SDK:** `target_alias` — цель маркера КПК (смарт/NPC/предмет, не точка спавна); `list[TargetVariant(when, value)]` проверяются по порядку, первый подошедший побеждает, иначе `target_alias`. Если `target_alias` пуст, `target_functor` берёт `target_squad_id`, затем `npc_id`.
- **Статус в текущем GUI:** `[Сломано]`. Есть только `target` (комбобокс `smarts/npcs/squads`), пишется в `target_alias`; `target_variants` отсутствуют. `build_story_relay.py` переносит маркер на Бороду через `TargetVariant` — не работает.
- **Как и где разместить в UI:** `stage`-карточка, секция «Маркер цели»: `target_alias` — комбобокс `smarts`/`npcs`/`squads`/`items` + ручной ввод (потому что цель может быть предметом/числовым ID); ниже — динамический список `Варианты цели` с `when` и `value`. Подпись: «Маркер КПК; не точка спавна».

#### S-05. `Stage.target_squad_id`
- **Механика / Раздел SDK:** ID/секция/алиас отряда, который нужно физически уничтожить; при заданном значении `_status` проверяет отряд через `alife()/SIMBOARD` и продвигает этап; защита `target_seen` не даёт закрыть этап до первого обнаружения живым.
- **Статус в текущем GUI:** `[Сломано]`. UI умеет только `condition="clear_target"` и пишет `target` в `target_squad_id`; отдельного поля нет, нельзя одновременно задать `target_alias` и `target_squad_id`, нельзя выбрать отряд из `squads`.
- **Как и где разместить в UI:** `stage`-карточка, секция «Целевой отряд»: `target_squad_id` — комбобокс `squads`/`npcs` + ручной ввод; чекбокс «Продвигать этап по уничтожению отряда». Рядом — read-only «Защита `target_seen`: этап не закроется, пока отряд не будет обнаружен живым».

#### S-06. `Stage.on_start_actions`
- **Механика / Раздел SDK:** `list[Action]`, выполняется ровно один раз при входе в этап (pstor `<...>_v_<stage>_started`); `GiveItem` дополнительно выдаётся идемпотентно на каждом тике, пока предмета меньше `count`; `SpawnSquad(mode="story")` здесь допустим.
- **Статус в текущем GUI:** `[Сломано]`. `on_start` — одиночный комбобокс `none/spawn_squad/clear_smart/give_item/give_info`; можно добавить только одно действие. `build_golden_test.py` требует `[GiveItem, GiveInfo]` на этапе 1; `build_story_relay.py` — `[SpawnSquad(mode="story"), SpawnNpcItem]`; `test_custom_npc.py` — `[ClearSmart(...), SpawnSquad(mode="story")]`. Всё это невозможно.
- **Как и где разместить в UI:** `stage`-карточка, секция «При старте этапа»: динамический список `+ Добавить действие`, все 14 типов, порядок строк = порядок вызова. Для `ClearSmart` — предупреждение, если он стоит после `SpawnSquad`; для `SpawnNpcItem` — предупреждение, если он раньше `SpawnSquad`.

#### S-07. `Stage.warfare_capture` / `WarfareCapture`
- **Механика / Раздел SDK:** `WarfareCapture(smart_alias, enemy_squad_alias, ally_squad_alias=None, ally_count=0)`; включает `world=true`; `spawn_stage_for` спавнит врагов/союзников, `freeze_stage_for` морозит, `stage_cleared` проверяет зачистку, `unmark_quest_squads` освобождает отряды. Только Warfare; смешивать со `SpawnSquad(mode="story")` нельзя.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет ни одного поля; `build_golden_test.py` (два этапа с `WarfareCapture` и `ally_count=2`) не собирается.
- **Как и где разместить в UI:** `stage`-карточка, секция «Warfare-захват»: чекбокс `Включить захват смарта`; при включении — `smart_alias` (`smarts`), `enemy_squad_alias` (`squads`), `ally_squad_alias` (`squads`, пусто = без союзников), `ally_count` (`input_int >= 0`). При включении автоматически ставить `requires_warfare=True` на `quest_root` и показывать красную плашку, если в квесте есть `SpawnSquad(mode="story")` или `ClearSmart`.

---

## 1.5. `Dialog` и `Phrase`

#### D-01. `Dialog.id`, `.dialog_id`
- **Механика / Раздел SDK:** `id: RequiredId` — канонический ID, попадает в `<dialog id>` и `<actor_dialog>`; `dialog_id` дублирует и синхронизируется валидатором `_sync_dialog_id`.
- **Статус в текущем GUI:** `[Сломано]`. Сгенерированный диалог получает `id = <quest_id>_take`, `dialog_id` синхронизируется моделью; но ID нельзя изменить, а второй диалог создать нельзя.
- **Как и где разместить в UI:** `dialog`-карточка, поле `ID диалога` (однострочное, валидация Lua-идентификатора); `dialog_id` — read-only «синхронизируется автоматически». В `C2` подпись узла — ID + роль.

#### D-02. `Dialog.npc_alias`, `.npc_id`, `.npc_location`
- **Механика / Раздел SDK:** `npc_alias` — человекочитаемый алиас; `npc_id` — точный `<specific_character id>`; `npc_location` — имя локации для `character_desc_<level>.xml`; приоритет `Dialog.npc_id` над `Quest.npc_id`/`giver_npc_id`. Без `npc_location` при заданном `npc_id` — `BuildError`; без `npc_id` — warning и диалог не привязан.
- **Статус в текущем GUI:** `[Сломано]`. `_compile_phrases` создаёт `Dialog` без `npc_id`/`npc_location`, только `npc_alias`; сгенерированный диалог не привязывается к NPC. Импортированные значения сохраняются, но не редактируются.
- **Как и где разместить в UI:** `dialog`-карточка, секция «Привязка к NPC»: `npc_alias` (текст), `npc_id` (комбобокс `npcs` + ручной ввод), `npc_location` (комбобокс локаций + ручной ввод). Read-only «Профиль: `character_desc_<location>.xml` → `<specific_character id="...">`». При пустом `npc_location` — красная плашка.

#### D-03. `Dialog.task_id`, `.role`
- **Механика / Раздел SDK:** `task_id` — ID связанного квеста для `GiveTask`/`CompleteTask`, `_can_take`/`_can_turn_in`; `role` — `take`, `take_assault`, `take_solo`, `turnin`, `turn_in`, `branch`; влияет на порядок вставки `<actor_dialog>` (take 0, take_assault 1, take_solo 2, turnin 3, branch 4, неизвестная 99). `take*` всегда получает `_can_take`; `turnin` без ручных не-info условий получает `_can_turn_in`.
- **Статус в текущем GUI:** `[Сломано]`. `_compile_phrases` всегда создаёт `role=ROLE_TAKE`; `task_id=quest_id`; нельзя создать `take_assault`, `take_solo`, `turnin`, `branch`, свободный диалог. `build_golden_test.py` требует 3 роли у Q2, `build_story_relay.py` — `take`/`turnin`.
- **Как и где разместить в UI:** `dialog`-карточка, секция «Роль»: `task_id` — комбобокс квестов + `— нет (свободный диалог) —`; `role` — комбобокс с русскими подписями: `Выдача (take)`, `Выдача: штурм (take_assault)`, `Выдача: соло (take_solo)`, `Сдача (turnin)`, `Сдача (turn_in)`, `Ветка (branch)`, `Без роли` (для свободного). При `task_id=None` роль принудительно `""`, карточка переезжает в `C3`.

#### D-04. `Dialog.preconditions`
- **Механика / Раздел SDK:** `list[Condition]` — условия доступности всего диалога; info-условия выносятся в `<has_info>/<dont_has_info>`; не-info условия создают `dialogs.<dialog_id>_can_take`. Ловушка: `HasItem`/`SmartOwner` в `preconditions` turn-in диалога генерируют `_can_take`, который возвращает `false`, если задача уже выдана; для проверки предмета при сдаче использовать `Phrase.preconditions`.
- **Статус в текущем GUI:** `[Отсутствует]`. Диалоговые условия не редактируются; `_compile_phrases` не создаёт `preconditions` у `Dialog`; сдача с `HasInfo` из `build_golden_test.py`/`build_story_relay.py` невозможна.
- **Как и где разместить в UI:** `dialog`-карточка, секция «Доступ к диалогу»: динамический список условий. Для `role` `turnin`/`turn_in` показывать предупреждение при выборе `HasItem`/`SmartOwner`: «Это создаст `_can_take`; проверяйте предмет в условиях реплики». Для info-условий — бейдж «нативный XML-тег, без Lua».

#### D-05. `Dialog.phrases`: карта, `id=0`, чётность, `next_phrases`
- **Механика / Раздел SDK:** `dict[int, Phrase]`; непустой; обязательна стартовая фраза `id=0`; ключ = `Phrase.id`; каждый `next_phrases` существует; `Phrase(id=0)` всегда Игрок, чётные — Игрок, нечётные — NPC; `next_phrases` — только парные `<next>ID</next>`.
- **Статус в текущем GUI:** `[Сломано]`. `_compile_phrases` сортирует узлы обходом и присваивает `phrase_id` по индексу, но не проверяет чётность и не гарантирует, что `id=0` — Игрок; `text_en` дублирует `text_ru`; `next_phrases` дедуплицируются, но циклы/самоссылки не диагностируются. Диалог с несколькими ветками можно нарисовать, но модель может не пройти валидацию.
- **Как и где разместить в UI:** `dialog`-карточка, секция «Реплики»: список фраз с номерами `0,1,2…` (вычисляются обходом от стартовой реплики), кнопка `Сделать стартовой` (только для актёра), бейдж `Игрок`/`NPC` с проверкой чётности. В `C2` связи `out_next` рисуются от фразы к фразе; при попытке связать NPC с чётным ID — красная связь и плашка. Валидатор перед сборкой: `GRAPH-PARITY-001`, `GRAPH-PHRASE-002` (нет `id=0`), `GRAPH-NEXT-003` (несуществующий `next`).

#### D-06. Неквестовый диалог (`Dialog.task_id=None`, `role=""`)
- **Механика / Раздел SDK:** `Dialog` без квеста: `task_id=None`, `role=""`, привязка только через `npc_id` + `npc_location`; не добавлять в `Quest.dialog_id`/`dialog_ids`; не получает `GiveTask`/`CompleteTask`; может проверять предмет, забирать его, выдавать деньги/информацию. В API поле называется `task_id`, а не `quest_id`; `quest_id=None` — несуществующее поле.
- **Статус в текущем GUI:** `[Отсутствует]`. Все диалоги создаются с `task_id=quest_id`; свободный диалог возможен только импортом `.py`, но затем `_compile_phrases` может перезаписать/потерять его при редактировании квеста.
- **Как и где разместить в UI:** отдельная вкладка `C3` «Свободные диалоги»: кнопка `+ Свободный диалог`, карточка `free_dialog` (бирюзовая), без входа от квеста, поля `npc_id`/`npc_location`, `preconditions`, фразы. В `quest_root` такие диалоги не появляются; в `C4` — отдельный список «Внеквестовые диалоги». Если пользователь пытается связать `free_dialog` с `quest_root` — плашка «Неквестовый диалог не входит в `dialog_ids`».

#### PH-01. `Phrase.id`, `.text_ru`, `.text_en`
- **Механика / Раздел SDK:** `id: int >= 0`; `text_ru`, `text_en`; текст попадает в `st_<mod>.xml` под `<dialog_id>_phrase_<id>_text`; `Phrase(id=0)` — Игрок.
- **Статус в текущем GUI:** `[Сломано]`. `_build_phrase_fields` выводит только `text_ru`; `_compile_phrases` пишет `text_en=str(data.get("text_ru"))`, то есть английский текст = русский. Импортированный `text_en` теряется при любом редактировании.
- **Как и где разместить в UI:** `phrase_*`-карточка, поля `Текст (RU)` и `Текст (EN)` (оба multiline), ID — read-only бейдж «будет N». Глобальный `EN = RU` заполняет EN, но не затирает ручной EN, если включён замок.

#### PH-02. `Phrase.next_phrases`
- **Механика / Раздел SDK:** `list[int]`; каждый элемент — отдельный `<next>ID</next>`; пустой список = конец ветки; ID обязан существовать в том же диалоге.
- **Статус в текущем GUI:** `[Сломано]`. Связи `out_next` превращаются в `next_phrases`, дедуплицируются; но порядок зависит от порядка связей в графе, а не от визуального порядка; нет проверки циклов; ID вычисляются обходом, поэтому после перетаскивания могут измениться.
- **Как и где разместить в UI:** `phrase_*`-карточка, секция «Далее»: read-only список `→ Фраза N` с кнопкой `X` для разрыва; добавление — перетаскиванием связи от `out_next`. Порядок — порядок создания связей; кнопки `↑/↓` для изменения порядка. При цикле — бейдж `Цикл` и предупреждение (движок допускает, но мододел должен видеть).

#### PH-03. `Phrase.preconditions`
- **Механика / Раздел SDK:** `list[Condition]`; условия показа реплики; info-условия → нативные теги; не-info → `dialogs.<dialog_id>_phrase_<n>_precondition` (Lua); порядок сохраняется.
- **Статус в текущем GUI:** `[Сломано]`. У реплики игрока можно выбрать **одно** условие (`condition`), у NPC условий нет; `_compile_phrases` кладёт только первый элемент. `build_golden_test.py` и `build_story_relay.py` используют `HasItem` + `HasInfo` вместе — не работает.
- **Как и где разместить в UI:** `phrase_*`-карточка, секция «Условия показа»: динамический список всех 5 типов, `+ Добавить условие`, порядок строк = порядок в XML/Lua. Для NPC-реплик список тоже доступен (модель не запрещает), по умолчанию свёрнут.

#### PH-04. `Phrase.actions` и правило одного `<action>`
- **Механика / Раздел SDK:** `list[Action]`; `GiveInfo` → `<give_info>`; одиночный `GiveTask` → `<action>dialogs.<dialog_id>_accept</action>`; одиночный `CompleteTask` → `..._turn_in`; любая другая комбинация → одна функция `dialogs.<dialog_id>_phrase_<n>_action`, исполняющая все действия строго в порядке объявления. Второй `<action>` движок отбрасывает. `GiveTask`/`CompleteTask` в комбинации ссылаются на `Dialog.task_id`/обратную связь `Quest.dialog_id`/`dialog_ids`.
- **Статус в текущем GUI:** `[Сломано]`. `_build_phrase_fields` даёт одно действие (`none/give_quest/complete_quest/give_info/remove_info/give_item/take_item/give_money/take_money/spawn_squad`); `_compile_phrases` берёт только первое. Нет `RemoveItem`, `SpawnNpcItem`, `RemoveSquad`, `SetTarget`, `ClearSmart`; `GiveTask`/`CompleteTask` всегда текущий квест; нет порядка; `TakeItem`/`GiveMoney`/`CompleteTask` из `build_golden_test.py` не собрать.
- **Как и где разместить в UI:** `phrase_*`-карточка, секция «Действия»: динамический список всех 14 типов, `+ Добавить действие`, drag/↑↓ для порядка, `X` для удаления. Над списком — бейдж `phrase_action_mode` и предупреждение, если действий > 1 и есть `CompleteTask` + награда. Для `GiveTask`/`CompleteTask` — селектор `task_id` (комбобокс квестов), по умолчанию текущий квест.

---

## 1.6. Условия (`Condition`) — все пять типов

#### C-01. `HasInfo(info)`
- **Механика / Раздел SDK:** `[Общее]/[Story]`; XML `<has_info>`; Lua `has_alife_info(info)`; основной контракт Story-завершения; в `condlist` — `+info`.
- **Статус в текущем GUI:** `[Сломано]`. Доступен в одиночном условии этапа/реплики; в диалоговых условиях и `condlist` отсутствует; нет списка `info_portions` в диалоге.
- **Как и где разместить в UI:** строка условия типа `HasInfo` в любом списке условий; поле `info` — комбобокс `info_portions` + «Создать новый…». В `condlist` — разрешён; в `transfer_conditions.complete/fail` — разрешён. Бейдж «Нативный XML-тег».

#### C-02. `DontHasInfo(info)`
- **Механика / Раздел SDK:** XML `<dont_has_info>`; Lua `not has_alife_info(info)`; в `condlist` — `-info`.
- **Статус в текущем GUI:** `[Сломано]`. Есть только в условии реплики игрока (PHRASE_CONDITION_OPTIONS); нет в этапе/диалоге/condlist.
- **Как и где разместить в UI:** строка условия `DontHasInfo` во всех списках; поле `info` — комбобокс `info_portions`. В `condlist` — разрешён.

#### C-03. `HasItem(item_alias, count=1)`
- **Механика / Раздел SDK:** `[Общее]/[Story]`; только Lua: `actor_item_count(item, actor) >= count`; в `condlist` — `actor_has_item(section)` / `actor_has_item_amount(section:count)`; алиас разрешается в секцию на компиляции, отсутствие в БД — warning, строка используется как есть.
- **Статус в текущем GUI:** `[Сломано]`. В этапе/реплике можно выбрать предмет, но `count` всегда 1; нет в диалоге/condlist; список `items` ограничен палитрой.
- **Как и где разместить в UI:** строка условия `HasItem`: `item_alias` (`items`), `count` (`input_int >= 1`). В `condlist` — разрешён (сериализуется в `actor_has_item*`). В `Dialog.preconditions` для turn-in — предупреждение (см. D-04).

#### C-04. `HasMoney(amount)`
- **Механика / Раздел SDK:** `[Общее]`; Lua `db.actor:money() >= amount`; в `Quest.extra_condlists`/LTX не поддерживается — `BuildError`.
- **Статус в текущем GUI:** `[Сломано]`. В этапе/реплике есть `has_money` + сумма; нет в диалоге/condlist; `amount` можно ввести 0.
- **Как и где разместить в UI:** строка условия `HasMoney`: `amount` (`input_int >= 0`). В `condlist` — тип disabled с подсказкой «Не представимо в LTX». В `transfer_conditions`/`Phrase`/`Dialog` — разрешён.

#### C-05. `SmartOwner(smart_alias, faction)`
- **Механика / Раздел SDK:** `[Warfare]`; Lua `SIMBOARD.smarts_by_names[alias].owning_faction == faction`; в `condlist` не поддерживается.
- **Статус в текущем GUI:** `[Сломано]`. В этапе есть `smart_owner`, но `faction` жёстко `"stalker"` (`_compile_stage`, строка 861), поля фракции нет; в диалоге/реплике типа нет; в condlist нельзя.
- **Как и где разместить в UI:** строка условия `SmartOwner`: `smart_alias` (`smarts`), `faction` (комбобокс фракций). Бейдж `Warfare`; в Story-квесте — предупреждение. В `condlist` — disabled.

---

## 1.7. Действия (`Action`) — все четырнадцать типов

> Общее правило для всех карточек: действие добавляется строкой в динамический список `Действия` внутри карточки (`quest_root`, `stage`, `phrase_*`). Порядок строк = порядок исполнения. Для реплики действует правило одного `<action>` (PH-04).

#### A-01. `GiveInfo(info)`
- **Механика / Раздел SDK:** `[Общее]`; в реплике — нативный `<give_info>info</give_info>`; в квесте/этапе — Lua `db.actor:give_info_portion(info)`; не участвует в слиянии `<action>`.
- **Статус в текущем GUI:** `[Есть]` в этапе (`on_start_info`) и реплике NPC (`action_info`); нет в `quest_root` (`on_*`), нет multiple.
- **Как и где разместить в UI:** строка действия `GiveInfo`; поле `info` — комбобокс `info_portions` + создание. Доступна во всех списках действий (root/stage/phrase). Бейдж «Нативный XML-тег в реплике».

#### A-02. `RemoveInfo(info)`
- **Механика / Раздел SDK:** `[Общее]`; Lua `db.actor:disable_info_portion(info)`.
- **Статус в текущем GUI:** `[Сломано]` только в реплике NPC (`remove_info`); нет в root/stage.
- **Как и где разместить в UI:** строка `RemoveInfo`; поле `info` — `info_portions`. Все списки действий.

#### A-03. `SpawnSquad(squad_alias, smart_alias, mode="warfare")`
- **Механика / Раздел SDK:** `[Общее]`; `mode="warfare"` → `SIMBOARD:create_squad` + `sim_squad_warfare.set_target` + заморозка; `mode="story"` → `create_squad` без `set_target`/`stay_time`/`force_online`, цель из `CustomSquad.target_smart`; идемпотентность по ключам `_init_spawn`/`_story_spawn`. `SpawnSquad` в реплике/`on_*` автоматически регистрируется в pstor (`dyn_squad`) и освобождается в `_reward`/`_cleanup`.
- **Статус в текущем GUI:** `[Сломано]`. В этапе и реплике создаётся `SpawnSquad` **без** `mode`, поэтому модель ставит `"warfare"`; Story-сценарии `build_story_relay.py`/`test_custom_npc.py` получают Warfare-спавн. Нельзя задать `mode="story"`, нет в root.
- **Как и где разместить в UI:** строка `SpawnSquad`: `squad_alias` (`squads`), `smart_alias` (`smarts`), `mode` — сегментированный переключатель `Warfare`/`Story`. При режиме квеста Story — по умолчанию `Story`, при Warfare — `Warfare`; смена режима квеста не переписывает существующие строки без подтверждения. В Story-режиме показывать подсказку «Цель марша задаётся в `CustomSquad.target_smart`».

#### A-04. `RemoveSquad(squad_alias)`
- **Механика / Раздел SDK:** `[Story]`; Lua `get_story_squad(alias)` → `SIMBOARD:remove_squad`; no-op, если отряд мёртв/не найден; предназначен для `Quest.on_fail_actions`.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет типа действия; `build_story_relay.py` (`on_fail_actions=[RemoveSquad(...)]`) не собирается.
- **Как и где разместить в UI:** строка `RemoveSquad`; поле `squad_alias` (`squads`). В `on_fail_actions` — предлагать первой; в `on_start`/`on_complete` — предупреждение «Удаление отряда до/после его спавна может быть no-op».

#### A-05. `SetTarget(squad_alias, smart_alias)`
- **Механика / Раздел SDK:** `[Warfare]`; Lua `sim_squad_warfare.set_target`; назначает отряду цель-смарт.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет типа; `build_golden_test.py` использует `SpawnSquad` + `SetTarget` в Warfare.
- **Как и где разместить в UI:** строка `SetTarget`; `squad_alias` (`squads`), `smart_alias` (`smarts`). Бейдж `Warfare`; в Story-квесте — disabled/предупреждение.

#### A-06. `ClearSmart(smart_alias, faction=None, keep_story_ids=[], allow_giver_smart=False)`
- **Механика / Раздел SDK:** `[Story]`; Lua `clear_smart(...)`; удаляет ванильные/не-сюжетные отряды на смарте **до** `SpawnSquad`; пропускает актора, компаньонов, `keep_story_ids`, Story-отряды и текущий квест; при `faction` — только эта фракция; не меняет владельца; при совпадении со смартом квестодателя нужен `allow_giver_smart=True`, иначе `XRAY-SPAWN-001`; повторный вызов идемпотентен; несовместим с `WarfareCapture`.
- **Статус в текущем GUI:** `[Сломано]`. Есть `on_start=clear_smart` только с `smart_alias`; нет `faction`, `keep_story_ids`, `allow_giver_smart`; нельзя поставить перед `SpawnSquad`, потому что `on_start` — одно действие. `test_custom_npc.py` требует все четыре поля и порядок `ClearSmart → SpawnSquad`.
- **Как и где разместить в UI:** строка `ClearSmart`: `smart_alias` (`smarts`), `faction` (комбобокс фракций + пусто), `keep_story_ids` — динамический список `squads`/ручной ввод, `allow_giver_smart` — чекбокс. Бейдж `Story`; в Warfare-квесте — disabled. Если строка стоит после `SpawnSquad` — красная плашка «Удалит только что созданный отряд».

#### A-07. `SpawnNpcItem(item_alias, target_alias, count=1)`
- **Механика / Раздел SDK:** `[Общее]/[Story]`; Lua `spawn_npc_item(...)`: резолвит NPC через `resolve_alife_object`/`get_story_squad`, для отряда берёт `commander_id()`, кладёт предмет в инвентарь командира через `alife_create_item` в цикле `1..count`; без `news_manager`; должен идти **после** `SpawnSquad`; для `CustomSquad` нужен `story_id`, иначе командир не гарантирован.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет типа; `build_story_relay.py` использует `SpawnNpcItem(itm_pda_common, SQUAD_GUARD, 1)`, `test_custom_npc.py` кладёт ПДА в рюкзак командира.
- **Как и где разместить в UI:** строка `SpawnNpcItem`: `item_alias` (`items`), `target_alias` (комбобокс `npcs`/`squads` + ручной ввод, с подписью «NPC или командир отряда»), `count` (`input_int >= 1`). При выборе `squad` без `story_id` — предупреждение `CAT-SQUAD-002/XRAY-SPAWNITEM-002`. Если строка раньше `SpawnSquad` — плашка «Предмет некуда положить».

#### A-08. `GiveItem(item_alias, count=1)`
- **Механика / Раздел SDK:** `[Общее]`; Lua `give_item(...)`: `alife_create_item(section, actor)` по одному + одно `news_manager.relocate_item(actor, "in", section, count)`; алиас разрешается в секцию; `GiveItem` в `Stage.on_start_actions` идемпотентно повторяется, пока предмета меньше `count`.
- **Статус в текущем GUI:** `[Сломано]`. В `on_start` есть `give_item`, но без `count`; в реплике типа нет (есть только в импорте). `build_golden_test.py` требует `GiveItem(count=1)` в `on_start_actions` этапа 1; `test_custom_npc.py` — `GiveItem` в реплике.
- **Как и где разместить в UI:** строка `GiveItem`: `item_alias` (`items`), `count` (`input_int >= 1`). Во всех списках действий. В `Stage.on_start_actions` — бейдж «Идемпотентно: предмет вернётся, если выбросить».

#### A-09. `RemoveItem(item_alias, count=1)`
- **Механика / Раздел SDK:** `[Общее]`; Lua `take_item(...)`: прямое изъятие через `actor:iterate_inventory` + `alife_release`; без дублирования сообщения.
- **Статус в текущем GUI:** `[Отсутствует]`. В комбобоксе есть только `take_item` (`TakeItem`), а `RemoveItem` — отдельный класс; `build_story_relay.py` использует `RemoveItem` в `on_fail_actions` и реплике сдачи; `test_custom_npc.py` — `RemoveItem`.
- **Как и где разместить в UI:** строка `RemoveItem`: `item_alias` (`items`), `count` (`input_int >= 1`). Все списки действий; в `on_fail_actions` — с подсказкой «Изъять уже подобранный квестовый предмет».

#### A-10. `TakeItem(item_alias, count=1)`
- **Механика / Раздел SDK:** `[Общее]`; семантический алиас `RemoveItem`, та же реализация `take_item`; ровно одно `news_manager.relocate_item(..., "out", ...)` при `removed > 0`.
- **Статус в текущем GUI:** `[Сломано]` — есть `take_item`, но `count` всегда 1; нет выбора в `on_start`/root.
- **Как и где разместить в UI:** строка `TakeItem`: `item_alias` (`items`), `count`. Все списки. Подсказка: «Сообщение “Потерян предмет” выводится один раз».

#### A-11. `GiveMoney(amount)`
- **Механика / Раздел SDK:** `[Общее]`; Lua `give_money` + `news_manager.relocate_money(actor, "in", amount)`.
- **Статус в текущем GUI:** `[Сломано]` — только в реплике NPC (`give_money`), сумма; нет в root/stage.
- **Как и где разместить в UI:** строка `GiveMoney`; `amount` (`input_int >= 0`). Все списки. В реплике с `CompleteTask` — предупреждение о конфликте наград.

#### A-12. `TakeMoney(amount)`
- **Механика / Раздел SDK:** `[Общее]`; Lua `take_money`: списание с ограничением текущим балансом, без минуса.
- **Статус в текущем GUI:** `[Сломано]` — только в реплике NPC (`take_money`).
- **Как и где разместить в UI:** строка `TakeMoney`; `amount` (`input_int >= 0`). Все списки.

#### A-13. `GiveTask(task_id)`
- **Механика / Раздел SDK:** `[Общее]`; одиночное действие → `<action>dialogs.<dialog_id>_accept</action>`; в комбинации → элемент `run_actions` единой `..._phrase_<n>_action`; имя квеста из `Dialog.task_id` или обратной связи `Quest.dialog_id`/`dialog_ids`.
- **Статус в текущем GUI:** `[Сломано]`. В реплике NPC есть `give_quest`, но `task_id` всегда текущий квест (`_phrase_action(action, data, quest_id)`), нельзя выдать следующий квест. `build_story_relay.py`/`build_golden_test.py` выдают Q1/Q2; цепочка `GiveTask(Q2)` из `on_complete` невозможна.
- **Как и где разместить в UI:** строка `GiveTask`; `task_id` — комбобокс всех квестов проекта с превью `title_ru`. По умолчанию — `Dialog.task_id`, если задан, иначе текущий квест. В `on_complete_actions` — подсказка «Мост к следующей задаче».

#### A-14. `CompleteTask(task_id)`
- **Механика / Раздел SDK:** `[Общее]`; одиночное → `<action>dialogs.<dialog_id>_turn_in</action>`; в комбинации → `run_actions`; `CompleteTask` завершает задачу раньше остальных эффектов, поэтому награда в той же реплике при пустых `reward_*` теряется.
- **Статус в текущем GUI:** `[Сломано]`. Есть `complete_quest`, но только в диалоге выдачи (других диалогов нет); `task_id` всегда текущий; нельзя собрать turn-in из `build_golden_test.py`/`build_story_relay.py`/`test_custom_npc.py`.
- **Как и где разместить в UI:** строка `CompleteTask`; `task_id` — комбобокс квестов. По умолчанию — текущий. В реплике сдачи — бейдж `turn_in`; если рядом `GiveMoney`/`GiveItem`, а `reward_*` пусты — красная плашка (P-07).

---

## 1.8. `CustomNpc` и `CustomSquad`

#### N-01. `CustomNpc`: идентификация и внешность
- **Механика / Раздел SDK:** `id: RequiredId` (spawn-секция), `character_profile` (по умолчанию `id`), `template_npc_id` (донор `visual/icon/bio/rank/reputation/money/supplies` из таблицы `npcs`), `name_ru/en`, `faction`, `spec_rank` (`novice/regular/veteran/master`), `parent_section` (по умолчанию `stalker`), `npc_class` (alias `class`, по умолчанию `id`), `visual`, `icon`, `bio`, `terrain_sect` (`stalker_terrain`), `snd_config`, `crouch_type`.
- **Статус в текущем GUI:** `[Сломано]`. Модальное окно `D1` содержит только `id`, `name_ru`, `name_en`, `template_npc_id`, `spawn_smart`, `immortal`, `money_infinitive`; `faction` жёстко `"stalker"`; нет `character_profile`, `spec_rank`, `parent_section`, `class`, `visual`, `icon`, `bio`, `terrain_sect`, `snd_config`, `crouch_type`. `test_custom_npc.py` требует `faction="freedom"`, `spec_rank="master"`, `template_npc_id`, `story_id`.
- **Как и где разместить в UI:** `T2 → Справочники → NPC` (`D1`) и карточка `npc_card`: секция «Идентификация» (`id`, `character_profile`, `npc_class`), «Внешность» (`template_npc_id` — комбобокс `npcs` + ручной ввод, `visual`, `icon`, `bio` multiline), «Класс/поведение» (`faction`, `spec_rank`, `parent_section`, `terrain_sect`, `snd_config`, `crouch_type`), «Тексты» (`name_ru`, `name_en`). Если пусты и `template_npc_id`, и `visual` — красная рамка на обеих секциях и подсказка «Нужен шаблон или модель»; иначе `CustomNpc` не пройдёт валидатор.

#### N-02. `CustomNpc`: характеристики, деньги, снаряжение
- **Механика / Раздел SDK:** `rank: int >= 0`, `reputation: int`, `money_min/max >= 0`, `money_infinitive: bool`, `supplies: list[str]`; валидатор `money_max >= money_min`.
- **Статус в текущем GUI:** `[Отсутствует]`, кроме `money_infinitive`. Нельзя задать ранг, репутацию, диапазон денег, стартовый инвентарь.
- **Как и где разместить в UI:** `D1`, секция «Характеристики»: `rank`, `reputation`, `money_min`, `money_max` (`input_int >= 0`), `money_infinitive` (чекбокс), `supplies` — динамический список `items` + `+ Добавить предмет`. Ошибка `money_max < money_min` — красная рамка у `money_max`.

#### N-03. `CustomNpc`: привязка, спавн, жизнь
- **Механика / Раздел SDK:** `story_id`, `immortal`, `immunities_sect`, `spawn_smart`, `start_dialog`, `actor_dialogs: list[str]`; `spawn_smart` создаёт Story-отряд `[<id>_solo_squad]`, спавнит в `actor_on_first_update`, помечает `<mod_slug>_npc_<id>_spawned`; `story_id` регистрируется на NPC, поэтому `target_alias="<npc.story_id>"` ставит маркер на персонажа; `immortal=True` без `immunities_sect` создаёт `[<slug>_immunities_immortal]`; `start_dialog` по умолчанию шаблонный/`hello_dialog`; `actor_dialogs` добавляются в `<specific_character>`.
- **Статус в текущем GUI:** `[Сломано]`. `spawn_smart` есть; `story_id`, `immortal` (есть чекбокс, но без `story_id`), `immunities_sect`, `start_dialog`, `actor_dialogs` отсутствуют. `test_custom_npc.py` требует `story_id`, `actor_dialogs`, `immortal=True`, `money_infinitive=True`; без `story_id` не работают `SpawnNpcItem`, `target_alias`, `ClearSmart.keep_story_ids`.
- **Как и где разместить в UI:** `D1`, секция «Спавн и диалоги»: `story_id` (текст, кнопка «Сгенерировать из id»), `immortal` (чекбокс), `immunities_sect` (текст, disabled если `immortal` и секция авто), `spawn_smart` (`smarts` + пусто), `start_dialog` (комбобокс диалогов), `actor_dialogs` — динамический список диалогов + `+ Добавить`. Read-only подсказка «story_id обязателен для маркера/предмета в рюкзаке/удаления отряда».

#### SQ-01. `CustomSquad`: идентификация, фракция, шаблон, состав
- **Механика / Раздел SDK:** `id: RequiredId`, `faction`, `template_squad_id` (наследование `[<id>]:<template>`; `npc`/`npc_random` могут быть пустыми), `npc: list[str]` (первый — командир), `npc_random: list[str]`, `npc_in_squad: list[int]` (`[n]` или `[min,max]`, `0<=min<=max`, максимум 2 значения; `max` не больше числа шаблонов); валидатор требует `npc`/`npc_random` или `template_squad_id`.
- **Статус в текущем GUI:** `[Сломано]`. `D2` содержит `id`, `faction`, `template_squad_id`, `target_smart`, командира и чекбоксы членов; нет `npc_random`, `npc_in_squad`; нет проверки «первый — командир» (есть комбобокс командира, но он просто становится первым); нет `story_id`.
- **Как и где разместить в UI:** `T2 → Справочники → Отряды` (`D2`) и карточка `squad_card`: секция «Состав»: `id`, `faction`, `template_squad_id` (`squads` + ручной ввод), `npc` — упорядоченный список `npcs` с бейджем `Командир` у первой строки, `npc_random` — упорядоченный список, `npc_in_squad` — два `input_int` `min`/`max` (или одно значение). Валидация: `min <= max`, `max <= len(npc)+len(npc_random)`; иначе предупреждение `CAT-SQUAD-005/XRAY-SQUAD-001`.

#### SQ-02. `CustomSquad`: маршрут, отношения, тайминг, story, смерть
- **Механика / Раздел SDK:** `target_smart` — точка **назначения** (не спавна; должна отличаться от `SpawnSquad.smart_alias` для марша), `relationship: "neutral"|"friend"|"enemy"|None`, `idle_time: float >= 0`, `spawn_point`, `story_id` (фактически обязателен для `RemoveSquad`, `SpawnNpcItem`, `Stage.target_squad_id`; без него `CAT-SQUAD-002`/`XRAY-SPAWNITEM-002`), `death_infos: list[str]` → `on_death = %+info_a +info_b%` (единственный мост Story → сюжет).
- **Статус в текущем GUI:** `[Отсутствует]`, кроме `target_smart`. Нет `relationship`, `idle_time`, `spawn_point`, `story_id`, `death_infos`; поэтому Story-отряды `build_story_relay.py` (`death_infos`, `story_id`, `relationship="enemy"`) и `test_custom_npc.py` (`story_id`, `relationship="neutral"`) не работают.
- **Как и где разместить в UI:** `D2`, секции «Маршрут» (`target_smart`, `spawn_point`), «Поведение» (`relationship`, `idle_time`), «Story» (`story_id`, `death_infos` — динамический список `info_portions` с кнопкой «Добавить поршень смерти»). Показывать сравнение `target_smart` с точкой спавна: если совпадает — жёлтая плашка «Отряд не будет маршировать».

---

## 1.9. Локализация, таймеры, провал, скрытые механики

#### L-01. Локализация `RUS`/`ENG`
- **Механика / Раздел SDK:** все текстовые пары `*_ru`/`*_en`: `Quest.title/descr/msg_reward/msg_fail`, `Stage.title/descr/msg_complete`, `DescrVariant.text`, `Phrase.text`, `CustomNpc.name`; генератор создаёт `st_<slug>.xml` для `rus` и `eng`; `None` у `msg_*` означает автогенерацию.
- **Статус в текущем GUI:** `[Сломано]`. Русские поля частично есть; английские почти везде отсутствуют; `_compile_stage` и `_compile_phrases` дублируют RU в EN. `build_golden_test.py`/`build_story_relay.py` содержат полноценные EN-тексты, которые теряются.
- **Как и где разместить в UI:** во всех карточках — парные поля `RU`/`EN`; в `P1` — глобальный переключатель `Авто EN = RU` (по умолчанию включён) и кнопка «Заполнить пустые EN из RU». У каждого поля — маленький замок «не перезаписывать». В `R2` — предупреждение, если EN пуст при выключенном авто. В `C5` — сгенерированный `st_<slug>.xml` не показывать, но в `.py` оба текста обязаны быть.

#### X-01. Таймеры и задержки
- **Механика / Раздел SDK:** **отдельного класса таймера/`Stage.timer`/`Quest.timer` в `aqm` нет.** Ближайшие сущности: `CustomSquad.idle_time` (время ожидания отряда на точке), runtime-заморозка `stay_time` в Warfare (генерируется движком, не поле модели), `Quest.return_distance` (радиус возврата, не время), `Quest.prior` (приоритет PDA, не время). Задержек действий «через N секунд» SDK не предоставляет.
- **Статус в текущем GUI:** `[Отсутствует]` для `idle_time`; `return_distance`/`prior` отсутствуют; UI не объясняет, что таймера нет. Мододел может ошибочно искать «Таймер» в палитре.
- **Как и где разместить в UI:** `idle_time` — в `squad_card`, секция «Поведение», `input_float` (секунды). `return_distance` — в `quest_root`, секция «Возврат». `prior` — в `quest_root`, секция «PDA». В `L1` **не** добавлять узел «Таймер»; вместо этого — информационная плашка в палитре: «Таймеров в SDK нет; для задержки используйте цепочку этапов/поршней». `stay_time` показывать только как read-only подсказку в `WarfareCapture`.

#### X-02. Условия провала: точные имена
- **Механика / Раздел SDK:** поля `fail_conditions` **не существует**. Провал задаётся: `Quest.transfer_conditions[stage]["fail"]` (провал этапа), `QuestCondlist(when=..., result="fail")` (провал всего квеста), `Quest.fail_on_giver_death` (авто-провал по смерти квестодателя). `Quest.on_fail_actions` — действия при провале/отмене, не условия.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет ни `fail`-списка, ни `condlist`, ни `fail_on_giver_death`.
- **Как и где разместить в UI:** три разных места, не смешивать: (1) `stage` → секция «Условия провала этапа» (`transfer_conditions[...]["fail"]`); (2) `condlist`-узел с `result="Провалить квест"`; (3) `quest_root` → чекбокс «Проваливать при смерти квестодателя». В `R2` — отдельная группа «Провал», чтобы мододел видел, какой уровень сработает.

#### X-03. Скрытая механика: авто-добавление `GiveInfo` в `cleanup_infos`
- **Механика / Раздел SDK:** генератор автоматически добавляет все `GiveInfo` из `Stage.on_start_actions` в `Quest.cleanup_infos` (кроме `complete_info`/`done_info`), чтобы поршни готовности `*_ready` снимались при провале/отмене и не открывали сдачу при повторном взятии.
- **Статус в текущем GUI:** `[Отсутствует]` как визуальная информация; поведение есть только в генераторе, но UI не показывает, какие поршни будут добавлены.
- **Как и где разместить в UI:** `quest_root`, секция «Инфопоршни» — read-only блок «Автоматически добавятся из этапов»; в `stage` у каждого `GiveInfo` — бейдж `→ cleanup_infos`. Это снимает классическую ошибку «повторное взятие сразу завершается».

#### X-04. Скрытая механика: `target_seen` и динамические отряды
- **Механика / Раздел SDK:** `Stage.target_squad_id` использует pstor `<prefix>_<quest>_v_<stage>_target_seen`, чтобы этап не завершился до первого обнаружения отряда живым; `SpawnSquad` в реплике/`on_*` автоматически регистрируется как `dyn_squad` (`<prefix>_<quest>_dyn_squad_<n>`), морозится `freeze_dyn_squads` и освобождается `unmark_quest_squads` в `_reward`/`_cleanup`.
- **Статус в текущем GUI:** `[Отсутствует]`. Нет ни визуализации, ни предупреждений; мододел не понимает, почему этап не закрывается или отряд «неуправляем».
- **Как и где разместить в UI:** `stage` → секция «Целевой отряд» — read-only «Защита `target_seen` включена»; `SpawnSquad` в любой карточке — бейдж `dyn_squad` с подсказкой «Отряд будет заморожен и освобождён вместе с квестом». В `R2` — предупреждение, если `target_squad_id` задан, но отряд никогда не спавнится в этом квесте.

#### X-05. Скрытая механика: `template_npc_id` и авто-спавн `CustomNpc`
- **Механика / Раздел SDK:** `template_npc_id` копирует `visual/icon/bio/rank/reputation/money/supplies` из таблицы `npcs`; `spawn_smart` создаёт `[<npc_id>_solo_squad]` и спавнит в `actor_on_first_update`, помечая `<mod_slug>_npc_<npc_id>_spawned`; `ClearSmart` всегда сохраняет этот отряд; `story_id` регистрируется на NPC.
- **Статус в текущем GUI:** `[Сломано]`. `template_npc_id`, `spawn_smart` есть; `story_id` нет; `faction` жёстко `stalker`; авто-спавн-отряд не виден; `ClearSmart.keep_story_ids` отсутствует.
- **Как и где разместить в UI:** `D1`, секция «Спавн»: после выбора `spawn_smart` показывать read-only «Будет создан Story-отряд `<id>_solo_squad>`; `story_id` → `<id>_solo_squad`; спавн один раз, флаг `<mod_slug>_npc_<id>_spawned>`. В `ClearSmart` — автодобавление этого story_id в `keep_story_ids` (с возможностью снять).

#### X-06. Скрытая механика: ID, кодировка, `meet`
- **Механика / Раздел SDK:** ID квестов/диалогов — Lua-идентификаторы, без зарезервированных слов; ID уникальны; файлы пишутся в Windows-1251 без BOM; патченные ванильные файлы сохраняют BOM/переносы; для уникальных NPC с `meet`-диалогом `npc_id`+`npc_location` только добавляют `<actor_dialog>`, но не заменяют `meet`; возможен `XRAY-MEET-001`; профиль `esc_m_trader` в Anomaly 1.5.3 отсутствует.
- **Статус в текущем GUI:** `[Сломано]`. Нет live-валидации ID; нет предупреждения `XRAY-MEET-001`; нет подсказки про кодировку; `R2` показывает коды, но не объясняет `meet`.
- **Как и где разместить в UI:** live-валидация ID во всех полях `id`/`task_id`/`dialog_id`; в `R2` — карточка `XRAY-MEET-001` с текстом «Проверьте на чистом сохранении; при необходимости патчьте `meet`-диалог»; в `P1` — read-only «Файлы: Windows-1251, без BOM; патченные — как в ванили».

#### X-07. Слияние глав в сюжете (`build_story_relay.py` vs `ModProject.merge`)
- **Механика / Раздел SDK:** `build_story_relay.py` — не слияние, а одна Story-цепочка из Q1/Q2 с `CustomSquad.death_infos` → `QuestCondlist`/`transfer_conditions` → `GiveTask`; настоящее слияние глав — `ModProject.merge` + `MergeValidator` (API §2.13). `available_info` — штатный мост между главами.
- **Статус в текущем GUI:** `[Сломано]`. Story-цепочка не собирается из-за отсутствия `condlist`, `death_infos`, `SpawnNpcItem`, `RemoveSquad`, `TargetVariant`/`DescrVariant`; слияние глав отсутствует полностью.
- **Как и где разместить в UI:** `C4` — карта сюжета с главами и пунктирными связями `available_info`/`complete_info`; `D3` — слияние; `stage` — `condlist`/`transfer`; `squad_card` — `death_infos`. Для `build_story_relay.py` — кнопка «Импортировать как главу» и автоматическая раскладка Q1/Q2.

---

<a id="sec1-10"></a>
## 1.10. Полная инвентаризация полей `aqm/core/models.py`

Таблица — контрольный список: если поле есть здесь, для него обязано быть место в UI (виджет, read-only бейдж или экспертная JSON-секция). Если поле не имеет отдельного виджета, оно всё равно сохраняется в `model_extra`/JSON и показывается в «Дополнительно».

### `ModProject`

| Поле | Тип | Где в UI |
|---|---|---|
| `name` | `str` | `P1`, `quest_root` → «Проект» |
| `required_mods` | `list[str]` | `P1` → динамический список |
| `quests` | `dict[str, Quest]` | `T2` + `C4` |
| `dialogs` | `dict[str, Dialog]` | `C2`/`C3` |
| `npcs` | `dict[str, CustomNpc]` | «Справочники → NPC» |
| `squads` | `dict[str, CustomSquad]` | «Справочники → Отряды» |
| `mod_slug`, `mod_title`, `author` | extra `str` | `P1` + экспертный JSON |
| `model_extra` | `dict` | секция «Дополнительно» в каждой карточке |

### `Quest`

| Поле | Где в UI |
|---|---|
| `id` | `quest_root` → «ID» + вкладка |
| `giver_npc_id`, `npc_id`, `npc_location` | `quest_root` → «Квестодатель» |
| `dialog_id`, `dialog_ids` | `quest_root` → «Диалоги» (read-only из связей) |
| `title_ru`, `title_en` | `quest_root` → «Тексты КПК» |
| `descr_ru`, `descr_en` | `quest_root` → «Тексты КПК» |
| `msg_reward_ru/en`, `msg_fail_ru/en` | `quest_root` → «Сообщения» |
| `is_storyline` | `quest_root` → чекбокс «Сюжетный» |
| `icon`, `prior` | `quest_root` → «PDA» |
| `stages` | `C1` (вычисляемая цепочка) |
| `on_init_actions` | `quest_root` → «При старте квеста» |
| `on_complete_actions` | `quest_root` → «При завершении» |
| `on_fail_actions` | `quest_root` → «При провале» |
| `transfer_conditions` | `stage` → «Переход»/«Провал этапа» |
| `fail_on_giver_death` | `quest_root` → «Провал» |
| `extra_condlists` | узлы `condlist` |
| `reward_money`, `reward_item_alias`, `reward_item_count` | `quest_root` → «Награда» |
| `complete_info`, `taken_info` | `quest_root` → «Инфопоршни» |
| `cleanup_infos` | `quest_root` → «Очистка» |
| `return_to_giver_stage`, `return_distance` | `quest_root` → «Возврат» |
| `available_info`, `done_info` | `quest_root` → «Внешние маркеры» |
| `requires_faction`, `requires_warfare` | `quest_root` → «Доступ» |

### `Stage`, `TargetVariant`, `DescrVariant`, `WarfareCapture`

| Класс/поле | Где в UI |
|---|---|
| `Stage.id` | бейдж «Этап N» |
| `Stage.title_ru/en`, `descr_ru/en` | `stage` → «Тексты этапа» |
| `Stage.msg_complete_ru/en` | `stage` → «Тексты этапа» |
| `Stage.descr_variants[].when`, `.text_ru/en` | `stage` → «Варианты описания» |
| `Stage.target_alias` | `stage` → «Маркер цели» |
| `Stage.target_variants[].when`, `.value` | `stage` → «Варианты цели» |
| `Stage.target_squad_id` | `stage` → «Целевой отряд» |
| `Stage.on_start_actions` | `stage` → «При старте этапа» |
| `Stage.warfare_capture` | `stage` → «Warfare-захват» |
| `WarfareCapture.smart_alias` | `smarts` combo |
| `WarfareCapture.enemy_squad_alias` | `squads` combo |
| `WarfareCapture.ally_squad_alias` | `squads` combo |
| `WarfareCapture.ally_count` | `input_int >= 0` |

### `Dialog`, `Phrase`

| Поле | Где в UI |
|---|---|
| `Dialog.id`, `dialog_id` | `dialog` → «ID»; `dialog_id` read-only |
| `Dialog.npc_alias`, `npc_id`, `npc_location` | `dialog` → «Привязка к NPC» |
| `Dialog.task_id` | `dialog` → «Квест» |
| `Dialog.role` | `dialog` → «Роль» |
| `Dialog.preconditions` | `dialog` → «Доступ к диалогу» |
| `Dialog.phrases` | `dialog` → «Реплики» + связи |
| `Phrase.id` | read-only бейдж «будет N» |
| `Phrase.text_ru/en` | `phrase_*` → «Текст» |
| `Phrase.next_phrases` | `phrase_*` → «Далее» |
| `Phrase.preconditions` | `phrase_*` → «Условия показа» |
| `Phrase.actions` | `phrase_*` → «Действия» |

### Условия

| Класс | Поля | Где в UI |
|---|---|---|
| `HasInfo` | `info` | строка условия, combo `info_portions` |
| `DontHasInfo` | `info` | строка условия, combo `info_portions` |
| `HasItem` | `item_alias`, `count` | строка условия, `items` + int |
| `HasMoney` | `amount` | строка условия, int |
| `SmartOwner` | `smart_alias`, `faction` | строка условия, `smarts` + factions |

### Действия

| Класс | Поля | Где в UI |
|---|---|---|
| `GiveInfo` | `info` | строка действия, `info_portions` |
| `RemoveInfo` | `info` | строка действия, `info_portions` |
| `SpawnSquad` | `squad_alias`, `smart_alias`, `mode` | `squads` + `smarts` + переключатель Story/Warfare |
| `RemoveSquad` | `squad_alias` | `squads` |
| `SetTarget` | `squad_alias`, `smart_alias` | `squads` + `smarts` |
| `ClearSmart` | `smart_alias`, `faction`, `keep_story_ids`, `allow_giver_smart` | `smarts` + factions + список `squads` + чекбокс |
| `SpawnNpcItem` | `item_alias`, `target_alias`, `count` | `items` + `npcs`/`squads` + int |
| `GiveItem` | `item_alias`, `count` | `items` + int |
| `RemoveItem` | `item_alias`, `count` | `items` + int |
| `TakeItem` | `item_alias`, `count` | `items` + int |
| `GiveMoney` | `amount` | int |
| `TakeMoney` | `amount` | int |
| `GiveTask` | `task_id` | combo квестов |
| `CompleteTask` | `task_id` | combo квестов |

### `QuestCondlist`

| Поле | Где в UI |
|---|---|
| `when` | `condlist` → список условий (только info/item) |
| `result` | `condlist` → combo complete/fail |

### `CustomNpc`

| Поле | Где в UI |
|---|---|
| `id`, `character_profile`, `npc_class`, `name_ru/en` | `D1` → «Идентификация» |
| `template_npc_id`, `visual`, `icon`, `bio` | `D1` → «Внешность» |
| `faction`, `spec_rank`, `parent_section`, `terrain_sect`, `snd_config`, `crouch_type` | `D1` → «Класс/поведение» |
| `rank`, `reputation`, `money_min`, `money_max`, `money_infinitive` | `D1` → «Характеристики» |
| `supplies` | `D1` → «Инвентарь» |
| `story_id`, `immortal`, `immunities_sect`, `spawn_smart` | `D1` → «Story/спавн» |
| `start_dialog`, `actor_dialogs` | `D1` → «Диалоги» |
| `model_extra` | JSON |

### `CustomSquad`

| Поле | Где в UI |
|---|---|
| `id`, `faction`, `template_squad_id` | `D2` → «Идентификация» |
| `npc`, `npc_random`, `npc_in_squad` | `D2` → «Состав» |
| `target_smart`, `spawn_point` | `D2` → «Маршрут» |
| `relationship`, `idle_time` | `D2` → «Поведение» |
| `story_id`, `death_infos` | `D2` → «Story» |
| `model_extra` | JSON |

<a id="sec1-11"></a>
## 1.11. Сводная матрица покрытия (быстрый контроль)


| Группа SDK | Карточек | `[Есть]` | `[Сломано]` | `[Отсутствует]` |
|---|---:|---:|---:|---:|
| Project / serialization / merge | 7 | 1 | 3 | 3 |
| Quest (идентификация, тексты, гейты, награды) | 17 | 1 | 6 | 10 |
| Stage / варианты / capture | 7 | 0 | 5 | 2 |
| Dialog / Phrase | 10 | 0 | 8 | 2 |
| Conditions | 5 | 0 | 5 | 0 |
| Actions | 14 | 1 | 9 | 4 |
| CustomNpc / CustomSquad | 5 | 0 | 3 | 2 |
| Localization / hidden / merge | 8 | 0 | 3 | 5 |

> Матрица показывает главный вывод: текущий GUI — это **редактор одного линейного квеста с одной репликой и одним действием**, а не редактор контракта `aqm`. Полное покрытие требует перестроить не только карточки, но и модель графа (см. Раздел 4).

---

<a id="sec2"></a>
# Раздел 2. Окончательная архитектура UX нод, вкладок и связей

<a id="sec2-0"></a>
## 2.0. Карта экрана

Окно 1520×900 (при максимизации — по размеру монитора), без «плавающих» панелей по умолчанию:

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ T1: Файл   Проект   Вид   Справка                                            │
│ T2: [Карта всего сюжета] [Квест: Долг Душмана] [Свободные диалоги]           │
│     [Справочники] [Главы и слияние] [Код (.py)] [+ Новый квест]              │
├───────────────────────┬──────────────────────────────────┬───────────────────┤
│ L1/L2 (340 px)        │ C1/C2/C3 (растягивается)          │ R1/R2 (380 px)     │
│ ┌───────────────────┐ │ ┌──────────────────────────────┐ │ ┌───────────────┐ │
│ │ Элементы | Палитра│ │ │ Этапы | Диалоги | Всё        │ │ │ КОМПИЛЯЦИЯ    │ │
│ │ + Этап            │ │ │ [+Этап][+Диалог][+Реплика]  │ │ │ output        │ │
│ │ + Диалог          │ │ │ [Авто-раскладка][Сброс]      │ │ │ [Validate]    │ │
│ │ + Реплика         │ │ │                              │ │ │ [Build all]   │ │
│ │ + Правило         │ │ │      NODE EDITOR             │ │ │ [Build current]│ │
│ │ + Свободный диалог│ │ │  (нативный pan/zoom)         │ │ └───────────────┘ │
│ │                   │ │ │                              │ │ ┌───────────────┐ │
│ │ Смарты (N)        │ │ │                              │ │ │ Валидация | Лог│ │
│ │ NPC (N)           │ │ │                              │ │ │ код | объект  │ │
│ │ Отряды (N)        │ │ │                              │ │ │ сообщение     │ │
│ │ Предметы (N)      │ │ │                              │ │ │ подсказка     │ │
│ │ Инфопоршни (N)    │ │ └──────────────────────────────┘ │ └───────────────┘ │
│ └───────────────────┘ │                                  │                   │
├───────────────────────┴──────────────────────────────────┴───────────────────┤
│ Статусная строка: режим квеста · выбранный узел · ревизия графа · ошибки      │
└──────────────────────────────────────────────────────────────────────────────┘
```

Три режима центра:

| Режим | Что видно | Для чего |
|---|---|---|
| `Этапы` | `quest_root`, `stage`, `condlist`; диалоги — пунктиром | проектирование progression |
| `Диалоги` | `dialog`, `phrase_actor`, `phrase_npc`; этапы — пунктиром | проектирование ветвления |
| `Всё` | всё вместе | проверка связей и целостности |

<a id="sec2-1"></a>
## 2.1. Один выбор: динамические списки внутри карточек, без отдельных нод условий/действий

**Выбрано: динамические списки `+ Добавить условие` / `+ Добавить действие` внутри карточки узла. Отдельные подключаемые ноды условий и действий не используются.**

Почему это быстрее и чище именно на холсте Dear PyGui:

1. **Семантика X-Ray не является графом.** `Phrase.preconditions` и `Phrase.actions` — это упорядоченные списки, которые генератор превращает в один `<action>`/`<precondition>` или в одну Lua-функцию `..._phrase_<n>_action`. Отдельная нода на каждое действие создала бы ложное впечатление ветвления и потребовала бы кодировать порядок связями. Список кодирует порядок естественно: строка выше — исполняется раньше.
2. **Меньше объектов — меньше перерисовки.** `refresh_canvas` в текущем коде при любом изменении делает `dpg.delete_item(editor, children_only=True)` и заново создаёт все узлы и связи (`center_canvas.py:630-651`). Реплика с 3 условиями и 5 действиями при отдельной ноде на каждое даёт +8 узлов и минимум +8 связей; на квесте из 40 реплик это сотни объектов. Списки дают 0 дополнительных узлов.
3. **Нет визуальной каши.** Длинный список не растягивает холст: он живёт в `dpg.add_child_window(height=160, width=-1)` внутри `node_attribute`, с прокруткой. По умолчанию секция свёрнута и показывает одну строку-сводку: `Условия (3) • Действия (5) • combined`.
4. **Нет двусмысленных связей.** В графе остаются только реальные переходы: этап → этап, диалог → первая реплика, реплика → следующая реплика. Условия/действия не имеют пинов, поэтому невозможно «подключить действие не туда» или получить несколько входящих связей в список.
5. **Быстрее редактировать.** Мододел не тащит связи через весь холст, чтобы добавить `HasItem`; он нажимает `+ Добавить условие`, выбирает тип и заполняет 1–2 поля. Перестановка — `↑/↓` или drag строки. Удаление — `X`.
6. **Единый источник истины.** Карточка ↔ один Pydantic-объект. Отдельные ноды потребовали бы синхронизации «нода действия ↔ элемент списка» и обработки осиротевших нод при удалении реплики.
7. **Совместимо с правилом одного `<action>`.** Бейдж `phrase_action_mode` вычисляется по списку и объясняет, почему несколько действий стали одной Lua-функцией. В графе из отдельных нод это пришлось бы объяснять ещё сложнее.

**Единственное исключение:** `condlist` — это не элемент списка реплики, а самостоятельное правило уровня квеста. Поэтому `condlist` остаётся отдельным узлом, подключаемым к `quest_root`. Это управляющая конструкция, а не «ещё одно условие».

<a id="sec2-2"></a>
## 2.2. Точный состав вкладок

### Верхний уровень `T2`

| Вкладка | Содержимое | Почему отдельная вкладка |
|---|---|---|
| `Карта всего сюжета` | `C4`: `quest_card` всех квестов, главы, связи по `available_info`/`complete_info`, фильтры, слияние | Обзор всего мода без деталей; не смешивается с редактированием одного квеста |
| `Квест: <title_ru>` (по одной на квест) | `C1` + `C2` в одном холсте с фильтром `Этапы / Диалоги / Всё` | Один квест — один рабочий контекст; мододел не теряет этапы и диалоги |
| `Свободные диалоги` | `C3`: `free_dialog` + фразы, без квестов | `task_id=None` — другой жизненный цикл, нельзя смешивать с `Quest.dialog_ids` |
| `Справочники` | `npc_card`, `squad_card`, полные формы `D1`/`D2` | NPC/отряды переиспользуются несколькими квестами; не должны дублироваться на каждом холсте |
| `Главы и слияние` | `D3`: список глав, `merge`, `MergeValidator` | Межглавные операции — отдельный уровень проекта |
| `Код (.py)` | `C5`: живой скрипт, `Скопировать`, `Экспорт`, `Импорт` | Код — результат, а не место редактирования |
| `+ Новый квест` | Модальное окно создания | Не открывает пустой холст, пока квест не создан |

### Внутри вкладки квеста

Верхняя панель холста (не отдельная вкладка):

`[Этапы] [Диалоги] [Всё]` — фильтр видимости; `+ Этап`, `+ Диалог`, `+ Реплика`, `Авто-раскладка`, `Сбросить вид`, `Показать мини-карту`.

- `Этапы` — видны `quest_root`, `stage`, `condlist`; диалоги скрыты, но связи `out_dialogs` показаны пунктиром.
- `Диалоги` — видны `dialog` и `phrase_*`; этапы скрыты, но `dialog` сохраняет пунктирную связь к `quest_root`.
- `Всё` — полный граф; используется для проверки связей.

### Правая панель

`R1` — компиляция; `R2` — валидация/лог. `R1` всегда виден, `R2` можно свернуть. Никаких «Инспекторов» с дублированием полей: все поля живут в карточках, чтобы не было двух источников истины.

## 2.3. Типы узлов: название, цвет, пины, где используется

| Тип | Заголовок | Цвет шапки | Входы | Выходы | Где |
|---|---|---|---|---|---|
| `quest_root` | `Квест: <title_ru>` / `<id>` | `#F5C45C` янтарный | — | `out_stages` «Этапы», `out_dialogs` «Диалоги», `out_rules` «Провал/завершение» | `C1`/`C2` |
| `stage` | `Этап N — <title_ru>` | `#B084F5` фиолетовый | `in_prev` «Предыдущий этап» | `out_next` «Следующий этап» | `C1` |
| `dialog` | `Диалог: <role> — <id>` | `#4C8DFF` синий | `in_quest` «Квест» | `out_start` «Первая реплика» | `C2` |
| `phrase_actor` | `Игрок: <краткий текст>` | `#70D68C` зелёный | `in_prev` «Откуда» | `out_next` «Далее» | `C2` |
| `phrase_npc` | `NPC: <краткий текст>` | `#68A8FF` голубой | `in_prev` «Откуда» | `out_next` «Далее» | `C2` |
| `condlist` | `Правило: завершить/провалить` | `#E06464` красный (fail) / `#62C46A` зелёный (complete) | `in_quest` «Квест» | — (терминальный) | `C1` |
| `free_dialog` | `Свободный диалог: <id>` | `#2FB5A8` бирюзовый | — | `out_start` «Первая реплика» | `C3` |
| `quest_card` | `<title_ru>` / `<id>` | `#F0C860` (Story), `#E07A5F` (Warfare), `#9AA0A6` (freeplay) | `in_prev` (по `available_info`) | `out_next` (по `complete_info`) | `C4`, только чтение |
| `npc_card` | `<name_ru>` / `<id>` | `#D6A85A` песочный | `in_used_by` | `out_dialogs`, `out_spawn` | `Справочники` |
| `squad_card` | `<id>` | `#C98A5A` оранжевый | `in_used_by` | `out_commander`, `out_death_info` | `Справочники` |

**Правила пинов:**
- `out_next` у `phrase_*` допускает несколько связей — это ветвление ответов. Порядок связей = порядок `next_phrases`.
- `out_next` у `stage` — ровно одна связь; второй выход блокируется с подсказкой «Этап имеет один следующий этап».
- `out_dialogs` у `quest_root` — много связей; каждая создаёт `dialog` с `task_id` этого квеста.
- `out_rules` — много связей; каждая создаёт `condlist` в `Quest.extra_condlists`.
- `in_quest` у `dialog` — ровно одна; повторная связь заменяет предыдущую (с подтверждением).
- `free_dialog` не имеет `in_quest`; попытка связи с `quest_root` отклоняется.

## 2.4. Полный состав полей по типам узлов

### 2.4.1. `quest_root` — «Настройки квеста»

| Секция | Поля | Виджет | Привязка |
|---|---|---|---|
| Идентификация | `id` | `input_text` + «Переименовать» | — |
| Тексты КПК | `title_ru`, `title_en`, `descr_ru`, `descr_en` | text / text / multiline / multiline | — |
| PDA | `icon`, `prior` | combo+input, `input_int >= 0` | — |
| Режим | `is_storyline`, `requires_warfare` | checkbox, checkbox | — |
| Квестодатель | `giver_npc_id`, `npc_id`, `npc_location` | combo+input, combo+input, combo+input | `npcs`, `npcs`, locations |
| Диалоги | `dialog_id`, `dialog_ids` | combo, read-only chips | `dialog`-карточки |
| Сообщения | `msg_reward_ru/en`, `msg_fail_ru/en` | 4 text | — |
| Награда | `reward_money`, `reward_item_alias`, `reward_item_count` | int, combo+input, int | `items` |
| Инфопоршни | `taken_info`, `complete_info`, `available_info`, `done_info` | combo+create | `info_portions` |
| Очистка | `cleanup_infos` | dynamic list + `+ Добавить` | `info_portions` |
| Гейты | `requires_faction` | combo factions + пусто | factions |
| Возврат | `return_to_giver_stage`, `return_distance` | combo stages, `input_float` | stages |
| Провал | `fail_on_giver_death` | checkbox | — |
| Действия | `on_init_actions`, `on_complete_actions`, `on_fail_actions` | 3 × dynamic action list | `smarts/npcs/squads/items/info` |
| Экспертное | `model_extra` | JSON-редактор | — |

### 2.4.2. `stage` — «Этап квеста»

| Секция | Поля | Виджет | Привязка |
|---|---|---|---|
| Тексты | `title_ru/en`, `descr_ru/en`, `msg_complete_ru/en` | 2 text + 2 multiline + 2 text | — |
| Маркер | `target_alias` | combo+input «Цель маркера» | `smarts/npcs/squads/items` |
| Варианты цели | `target_variants[]` (`when`, `value`) | dynamic list variant rows | `smarts/npcs/squads/items` + conditions |
| Варианты описания | `descr_variants[]` (`when`, `text_ru`, `text_en`) | dynamic list variant rows | conditions |
| Целевой отряд | `target_squad_id` | combo+input | `squads`/`npcs` |
| Переход | `complete: list[Condition]` | dynamic condition list | `info/items/smarts` |
| Провал этапа | `fail: list[Condition]` | dynamic condition list | `info/items/smarts` |
| Старт | `on_start_actions` | dynamic action list | all 4 + info |
| Warfare | `warfare_capture.smart_alias`, `enemy_squad_alias`, `ally_squad_alias`, `ally_count` | checkbox + combo/ combo/ combo/ int | `smarts`, `squads`, `squads`, — |
| Экспертное | `model_extra` | JSON | — |

### 2.4.3. `dialog` / `free_dialog`

| Секция | Поля | Виджет | Привязка |
|---|---|---|---|
| Идентификация | `id`, `dialog_id` (read-only) | text | — |
| NPC | `npc_alias`, `npc_id`, `npc_location` | text, combo+input, combo+input | `npcs`, locations |
| Квест | `task_id` | combo + «— нет —» | quests |
| Роль | `role` | combo: take / take_assault / take_solo / turnin / turn_in / branch / `""` | — |
| Доступ | `preconditions` | dynamic condition list | info/items/smarts |
| Реплики | `phrases` | read-only summary + `out_start` | phrase nodes |
| Экспертное | `model_extra` | JSON | — |

Для `free_dialog`: `task_id` скрыт/`None`, `role=""`, `in_quest` отсутствует; остальные поля те же.

### 2.4.4. `phrase_actor` / `phrase_npc`

| Секция | Поля | Виджет | Привязка |
|---|---|---|---|
| Текст | `text_ru`, `text_en` | multiline ×2 | — |
| Номер | «Будет N» | read-only badge | вычисляется |
| Далее | `next_phrases` | read-only chips `→ N` + `X` | связи `out_next` |
| Условия | `preconditions` | dynamic condition list | `info/items/smarts` |
| Действия | `actions` | dynamic action list | all 4 + info |
| Режим | `phrase_action_mode` | read-only badge | — |
| Экспертное | `model_extra` | JSON | — |

### 2.4.5. `condlist` — «Правило квеста»

| Поля | Виджет | Привязка |
|---|---|---|
| `result` | combo `Завершить квест` / `Провалить квест` | — |
| `when` | dynamic condition list, только `HasInfo`, `DontHasInfo`, `HasItem` | `info`, `items` |
| Подсказка | read-only `condlist_N` | вычисляется с учётом `fail_on_giver_death` |
| Экспертное | JSON | — |

### 2.4.6. `npc_card` — `CustomNpc`

| Секция | Поля | Привязка |
|---|---|---|
| Идентификация | `id`, `character_profile`, `npc_class`, `name_ru`, `name_en` | — |
| Внешность | `template_npc_id`, `visual`, `icon`, `bio` | `npcs` |
| Класс | `faction`, `spec_rank`, `parent_section`, `terrain_sect`, `snd_config`, `crouch_type` | factions |
| Характеристики | `rank`, `reputation`, `money_min`, `money_max`, `money_infinitive` | — |
| Инвентарь | `supplies` | `items` |
| Story | `story_id`, `immortal`, `immunities_sect`, `spawn_smart` | `smarts` |
| Диалоги | `start_dialog`, `actor_dialogs` | dialogs |
| Экспертное | `model_extra` | — |

### 2.4.7. `squad_card` — `CustomSquad`

| Секция | Поля | Привязка |
|---|---|---|
| Идентификация | `id`, `faction`, `template_squad_id` | `squads` |
| Состав | `npc[]` (первый — командир), `npc_random[]`, `npc_in_squad` | `npcs` |
| Маршрут | `target_smart`, `spawn_point` | `smarts` |
| Поведение | `relationship`, `idle_time` | — |
| Story | `story_id`, `death_infos[]` | `info_portions` |
| Экспертное | `model_extra` | — |

<a id="sec2-5"></a>
## 2.5. Палитра: 4 категории + `info_portions`

| Категория | Что содержит | Где используется | Виджет выбора |
|---|---|---|---|
| `smarts` | алиасы смарт-террейнов | `Stage.target_alias`, `SpawnSquad.smart_alias`, `SetTarget.smart_alias`, `ClearSmart.smart_alias`, `SmartOwner.smart_alias`, `WarfareCapture.smart_alias`, `CustomSquad.target_smart`, `CustomNpc.spawn_smart` | combo с поиском + ручной ввод |
| `npcs` | NPC-профили (`specific_character`), включая `CustomNpc` | `Quest.giver_npc_id`/`npc_id`, `Dialog.npc_id`, говорящий NPC, `SpawnNpcItem.target_alias`, `CustomNpc.template_npc_id`, `CustomSquad.npc/npc_random` | combo + метка `[Custom]` |
| `squads` | секции отрядов | `SpawnSquad.squad_alias`, `SetTarget.squad_alias`, `RemoveSquad.squad_alias`, `WarfareCapture.enemy/ally`, `Stage.target_squad_id`, `CustomSquad.template_squad_id`, `ClearSmart.keep_story_ids` | combo с поиском |
| `items` | секции предметов | `HasItem`, `GiveItem`, `RemoveItem`, `TakeItem`, `SpawnNpcItem`, `Quest.reward_item_alias`, `CustomNpc.supplies` | combo + метка секции |
| `info_portions` | имена инфопоршней | `HasInfo`, `DontHasInfo`, `GiveInfo`, `RemoveInfo`, `Quest.taken/complete/available/done/cleanup`, `Stage`-поршни, `CustomSquad.death_infos` | combo + `+ Создать`; отдельный список `L2` |

**Отдельно, не палитра:** фракции (`requires_faction`, `SmartOwner.faction`, `ClearSmart.faction`, `CustomNpc.faction`, `CustomSquad.faction`) — фиксированный список `FACTIONS` в `left_tools.py`. Локации (`npc_location`) — фиксированный список + ручной ввод. Роли диалогов — фиксированный enum.

**`info_portions` UX:** в `L2` — поле `pda_found` + `+ Добавить`, список с `X`; в каждом комбобоксе `info` — пункт `＋ Создать «<введённый текст>»`, который добавляет поршень в `state.info_portions` и сразу выбирает его. Это выполняет требование «список `info_portions`» и избавляет от ручного дублирования.

<a id="sec2-6"></a>
## 2.6. «Карта всего сюжета», свободные диалоги и справочники

### `Карта всего сюжета` (`C4`)

- Верхняя полоса: `Глава: все / <chapter>`, `Режим: все / Story / Warfare / Freeplay`, `Фракция`, `Поиск`, `Слить главы`, `Авто-раскладка`.
- Холст: `quest_card` в колонках глав; главы — цветные полосы (drawlist-фон). Связи:
  - `available_info` квеста B = `complete_info`/`GiveInfo` квеста A → сплошная стрелка A → B;
  - `Quest.dialog_ids` → пунктирная связь с карточкой диалога (если открыт режим «Диалоги»);
  - `WarfareCapture` → красная рамка карточки и бейдж `Warfare`;
  - `requires_faction` → бейдж фракции.
- Клик по `quest_card` открывает вкладку квеста; двойной клик — «Карта связей».
- Внизу — сводка: квестов, диалогов, NPC, отрядов, ошибок `MergeValidator`.

**Поля `quest_card` (только чтение):** `id`, `title_ru`, `title_en`, `descr_ru` (кратко), `is_storyline`, `requires_warfare`, `requires_faction`, `icon` (миниатюра/текст), `prior`, число этапов, число диалогов, `available_info`, `complete_info`, `taken_info`, `done_info`, бейдж режима (`Story`/`Warfare`/`Freeplay`), бейдж валидации (число ERROR/WARNING). Двойной клик по бейджу валидации открывает `R2` с фильтром по этому квесту.

### `Свободные диалоги` (`C3`)

- `+ Свободный диалог` создаёт `free_dialog`.
- Слева — список свободных диалогов; центр — `free_dialog` + фразы; справа — привязка к NPC (`npc_id` + `npc_location`) и предпросмотр «У какого NPC появится».
- В `quest_root` такие диалоги не отображаются; в `C4` — отдельная секция «Внеквестовые диалоги».
- Валидация: `task_id` должен быть `None`; `role` пустой; диалог не входит в `Quest.dialog_ids`; если входит — ошибка `GRAPH-FREE-001`.

### `Справочники`

- Две подвкладки: `NPC` и `Отряды`.
- `npc_card`/`squad_card` — карточки с полями; кнопки `+ Новый NPC`, `+ Новый отряд`.
- В каждой карточке — «Используется в»: список квестов/диалогов/этапов/действий. Клик ведёт к использованию.
- Удаление заблокировано, если есть ссылки; предлагается «Заменить на…» или «Удалить вместе со ссылками» (с подтверждением).

## 2.7. UX-правила, чтобы не было «визуальной каши»

1. **Прогрессивное раскрытие:** по умолчанию видны заголовок, 3–5 ключевых полей и сводки списков. Остальное — сворачиваемые секции. Карточка не выше 520 px; длинные списки — внутри scrollable child window.
2. **Никакого технического жаргона в подписях:** вместо `HasInfo` — «Событие произошло (есть поршень)», вместо `ClearSmart` — «Очистить смарт от ванильных отрядов», вместо `combined` — «Несколько действий в одной реплике». Точное имя класса — в tooltip и в экспертном JSON.
3. **Цвет — только для роли:** янтарный = квест, фиолетовый = этап, синий = диалог, зелёный = игрок, голубой = NPC, красный = провал, бирюзовый = свободный диалог. Никаких случайных цветов.
4. **Ошибки на узле, а не только в логе:** красная рамка карточки + бейдж `!` + всплывающая подсказка; в `R2` — кнопка «Показать».
5. **Не менять данные молча:** любое автозаполнение (EN=RU, `story_id`, `cleanup_infos`, `SpawnSquad.mode`) показывается бейджем `авто` и может быть отключено.
6. **Один клик — один смысл:** `+ Добавить условие` добавляет строку в список; drag строки меняет порядок; `X` удаляет; клик по заголовку секции сворачивает.
7. **Навигация:** колесо — зум, СКМ — панорама, ЛКМ по заголовку — перемещение узла, `Delete` — удалить выбранное, `Ctrl+Z`/`Ctrl+Y` — отмена/повтор (если реализовано в state), `F` — «показать всё» (сброс вида).

<a id="sec2-8"></a>
## 2.8. Анатомия карточки узла

Любая карточка строится по одному шаблону, чтобы мододел не переучивался:

```text
┌──────────────────────────────────────────────┐  ← цвет шапки = тип узла
│ ● Этап 2 — Вернуться к Журову        [Story] │  ← title + badges
├──────────────────────────────────────────────┤
│ Сводка: 2 условия · 3 действия · цель: NPC   │  ← одна строка, не шум
├──────────────────────────────────────────────┤
│ ▸ Тексты этапа                       (3/3)   │  ← collapsible
│ ▸ Маркер цели                        (1)     │
│ ▸ Переход                           (2)     │
│   ┌ Условия завершения ───────────────────┐  │
│   │ HasInfo     [info]  [info_portions ▾] │  │  ← row
│   │ HasItem     [item]  [items ▾] [1]     │  │
│   │ [+ Добавить условие]                  │  │
│   └───────────────────────────────────────┘  │
│   ┌ Провал этапа ─────────────────────────┐  │
│   │ SmartOwner  [smart ▾] [faction ▾]     │  │
│   │ [+ Добавить условие]                  │  │
│   └───────────────────────────────────────┘  │
│ ▸ При старте этапа                   (3)     │
│   ┌ scrollable child_window (160 px) ─────┐  │
│   │ ClearSmart   [smart ▾] [faction ▾]    │  │
│   │ SpawnSquad   [squad ▾] [smart ▾] [Story]│
│   │ SpawnNpcItem [item ▾] [target ▾] [1]  │  │
│   │ [+ Добавить действие]                 │  │
│   └───────────────────────────────────────┘  │
│ ▸ Warfare-захват                     (off)   │
│ ▸ Дополнительно (JSON)                       │
├──────────────────────────────────────────────┤
│ ○ Вход «Предыдущий этап»      Выход «Далее» ○ │  ← пины
└──────────────────────────────────────────────┘
```

Правила:

1. **Заголовок** — всегда тип + номер/ID + короткое имя; не более 46 символов, иначе ellipsis и tooltip.
2. **Бейджи** — режим (`Story`/`Warfare`/`Freeplay`), `combined`, `авто`, `!`. Не больше трёх одновременно; остальные в tooltip.
3. **Сводка** — одна строка, всегда одинаковый порядок: условия · действия · цель/режим.
4. **Секции** — сворачиваемые; состояние запоминается в `node_positions`/`.aqmproj` (по желанию).
5. **Списки** — `child_window` с прокруткой, высота 120–180 px; строки не «прыгают» при добавлении.
6. **Пины** — только вход/выход управления; условия/действия пинов не имеют.
7. **Ошибка** — красная рамка карточки + бейдж `!` + tooltip; текст ошибки не расширяет карточку.

<a id="sec2-9"></a>
## 2.9. Сценарии взаимодействия (пошагово)

### 2.9.1. Добавить этап и связать

1. `L1 → + Этап` — создаётся `stage` в конце цепочки (если есть активный этап — после него).
2. Новый узел появляется справа/ниже, автоматически соединяется `out_next` предыдущего.
3. В карточке заполняются `title_ru/en`, `descr_ru/en`, `target_alias`.
4. Если это последний этап и сдача через диалог — `complete` можно оставить пустым; UI покажет «последний этап, завершение через `CompleteTask`».
5. `Validate` — проверяет `GRAPH-STAGE-*`.

### 2.9.2. Добавить диалог и привязать к квесту

1. `L1 → + Диалог` — создаётся `dialog` с `task_id = active_quest`, `role = take`.
2. Соединить `quest_root.out_dialogs → dialog.in_quest`; `dialog.out_start → phrase_actor.id=0`.
3. В карточке заполнить `npc_id`, `npc_location`, `role`.
4. Если это сдача — `role = turnin`, `preconditions = [HasInfo(ready), DontHasInfo(done)]`.
5. В `quest_root` выбрать этот диалог как основной, если роль `take`.

### 2.9.3. Добавить ветку ответа

1. `L1 → + Реплика` (Игрок) или `+ Реплика NPC`.
2. Соединить `phrase_npc.out_next → phrase_actor` (вариант ответа).
3. Несколько ответов — несколько связей из одного `out_next`; порядок связей = порядок вариантов.
4. Чётность проверяется автоматически: Игрок — чётный ID, NPC — нечётный.
5. Ошибка `GRAPH-PARITY-001` показывает конкретную пару узлов.

### 2.9.4. Добавить условие/действие

1. Раскрыть секцию «Условия»/«Действия» в карточке.
2. `+ Добавить условие` → строка с комбобоксом типа.
3. Выбрать тип; появляются только его поля (`HasItem` → предмет + количество).
4. Заполнить; порядок строк = порядок в XML/Lua.
5. `↑/↓` — переставить; `X` — удалить; drag строки — тоже перестановка.
6. Сводка карточки обновляется сразу; `refresh_code` перегенерирует `.py` (без пересоздания холста).

### 2.9.5. Создать свободный диалог

1. `T2 → Свободные диалоги → + Свободный диалог`.
2. `task_id` отсутствует, `role=""`, `in_quest` отсутствует.
3. Привязать `npc_id` + `npc_location`; добавить фразы.
4. Проверить, что диалог не появился в `Quest.dialog_ids`.
5. `Validate` — `GRAPH-FREE-001`, если кто-то добавил его в квест.

### 2.9.6. Импорт `.py` и авто-раскладка

1. `T1 → Файл → Импорт из .py`.
2. `runpy` → `create_project()`/`build_project()` → `ModProject`.
3. `graphs_from_project` (lossless) → `auto_layout_graph` → `center_canvas.reset_view`.
4. В `R2` — отчёт: сколько квестов/диалогов/NPC/отрядов импортировано, какие поля ушли в «Дополнительно».
5. Если `.py` не возвращает `ModProject` — ошибка без изменения текущего проекта.

### 2.9.7. Слияние глав

1. `T2 → Главы и слияние → + Добавить главу` (несколько `.py`/`.aqmproj`).
2. Указать `mod_slug`/`mod_title`.
3. `Объединить и проверить` → `ModProject.merge` → `MergeValidator`.
4. Ошибки `MERGE-ID-001` — коллизия; `MERGE-INFO-001` — общий поршень; `MERGE-NS-001` — префикс.
5. Успех → `Открыть объединённый проект` в новой вкладке.

### 2.9.8. Исправить ошибку из `R2`

1. Клик по строке замечания → `state.focus_node(target_id)`.
2. Холст переключается на нужную вкладку/режим, узел выделяется, карточка прокручивается к проблемному полю.
3. Поле подсвечивается красным; tooltip содержит код и короткое объяснение.
4. После исправления `Validate` убирает строку (или меняет severity).

### 2.9.9. Клавиатура

| Клавиша | Действие |
|---|---|
| `Delete` | удалить выбранные узлы/связи (кроме `quest_root`) |
| `Ctrl+Z` / `Ctrl+Y` | отмена/повтор (если включена история) |
| `F` | сброс вида/центрирование |
| `Ctrl+S` | сохранить `.aqmproj` |
| `Ctrl+Enter` | Validate |
| `Ctrl+B` | Build all |
| `Esc` | снять выделение/закрыть модалку |



---

<a id="sec3"></a>
# Раздел 3. Точный технический рецепт навигации по холсту в Dear PyGui 2.3.1

<a id="sec3-1"></a>
## 3.1. Что именно сломано в `desktop_app/panels/center_canvas.py`

### Причина 1: обработчик СКМ двигает **ноды**, а не сетку

Строки `center_canvas.py:335-340`:

```python
dpg.add_mouse_drag_handler(
    button=dpg.mvMouseButton_Middle,
    callback=_on_middle_drag,
    parent=CANVAS_WHEEL_REGISTRY,
    user_data="canvas",
)
```

Строки `522-580`, ключевые `560-575`:

```python
for node_id, tag in list(_NODE_TAGS.items()):
    position = dpg.get_item_pos(tag)
    new_pos = [float(position[0]) + dx, float(position[1]) + dy]
    dpg.set_item_pos(tag, new_pos)
```

В Dear PyGui `dpg.get_item_pos(node)`/`dpg.set_item_pos(node, ...)` для `mvNode` работают в **grid space** редактора, а не в экранных координатах. Это видно в исходнике DPG 2.3.1: `mvNode::draw` вызывает `ImNodes::SetNodeGridSpacePos((int)_id, ...)` при `info.dirtyPos`, а после отрисовки сохраняет `state.pos = ImNodes::GetNodeGridSpacePos(...)`. Поэтому прибавление экранной дельты мыши к позиции каждой ноды **сдвигает сами ноды**. Сетка не панорамируется — панораму делает ImNodes, но приложение параллельно двигает ноды, и визуально «едет нода под курсором».

Дополнительно `user_data="canvas"` отключает проверку наведения:

```python
if user_data != "canvas" and not _is_canvas_hovered():
    return
```

То есть обработчик срабатывает даже когда курсор не над холстом, если событие дошло до registry.

### Причина 2: двойная регистрация обработчиков

- `center_canvas.py:329-351` создаёт `CANVAS_WHEEL_REGISTRY` и биндит его к `NODE_EDITOR_TAG`.
- `center_canvas.py:354-366` дополнительно регистрирует **глобальные** `add_mouse_wheel_handler`, `add_mouse_drag_handler`, `add_mouse_down_handler`, `add_mouse_release_handler` с теми же колбэками.

В результате одно событие колеса/СКМ может обработаться дважды: item-handler и global-handler. `_LAST_WHEEL_FRAME`/`_LAST_PAN_FRAME` (`center_canvas.py:99-104`) пропускают только один вызов на кадр, поэтому быстрый drag/зум «теряет» события и выглядит рваным.

### Причина 3: самодельный зум конфликтует с нативным зумом ImNodes

`center_canvas.py:443-475` (`_on_mouse_wheel`) вызывает `set_canvas_zoom`; `center_canvas.py:386-412` меняет `_CANVAS_ZOOM`; `center_canvas.py:219-248` пересчитывает позиции вокруг `_ZOOM_PIVOT`; `center_canvas.py:160-192` создаёт **новый шрифт** на каждый шаг; `center_canvas.py:630-651` полностью удаляет и пересоздаёт все узлы/связи.

ImNodes (движок под `dpg.add_node_editor`) уже умеет зум колесом и панораму СКМ. Приложение не управляет view-состоянием ImNodes, поэтому:

- реальный масштаб = нативный зум ImNodes × `_CANVAS_ZOOM`;
- позиции нод переписываются в grid space, то есть геометрия графа портится;
- шрифты и ширины виджетов меняются, карточки «прыгают»;
- пересоздание всех нод на каждом шаге колеса убивает плавность и выделение.

### Причина 4: у DPG 2.3.1 нет публичного API панорамы/зума node editor

В исходнике `mvNodeEditor` (DPG 2.3.1) есть только `minimap`, `minimap_location`, `callback`, `delink_callback`, `width/height`; `draw()` вызывает `ImNodes::BeginNodeEditor()` без аргументов масштаба/смещения. Публичных `set_node_editor_zoom`, `get_node_editor_scale`, `set_view_offset` нет. Значит, **единственный корректный путь** — не подменять камеру, а отдать панораму/зум ImNodes и не вмешиваться. Сброс вида делается пересозданием контекста редактора (новый `mvNodeEditor` → новый `ImNodes::EditorContextCreate()` → дефолтный зум/пан).

<a id="sec3-2"></a>
## 3.2. Правило реализации

1. Удалить из `center_canvas.py` все `CANVAS_WHEEL_REGISTRY`, `_on_mouse_wheel`, `_on_middle_*`, `set_canvas_zoom`, `_is_canvas_hovered`, `_display_position`, `_base_position`, `_update_pivot`, `_zoom_font`, `_font_path`, `ZOOM_*`, `_CANVAS_ZOOM`, `_ZOOM_PIVOT`, `_LAST_*_FRAME`.
2. Оставить только `dpg.add_node_editor(...)` без handler registry и без глобальных mouse-обработчиков.
3. Позиции нод хранить и передавать **как есть** (`pos=node["pos"]`), без масштабирования.
4. `Delete` — оставить глобальный key handler; это не конфликтует с ImNodes.
5. `Сбросить вид` — пересоздать editor item (сброс контекста ImNodes), затем перерисовать.
6. `Авто-раскладка` — пересчитать `node["pos"]` в `graph_model.py`, затем перерисовать.

## 3.3. Готовый код `center_canvas.py` (навигационная часть)

```python
"""Навигация холста: нативный ImNodes + пересоздание контекста для сброса вида.

Проверено по API Dear PyGui 2.3.1: dpg.add_node_editor поддерживает
callback/delink_callback/minimap/minimap_location/width/height.
Никаких set_item_pos для панорамы и никаких самодельных зумов.
"""

from __future__ import annotations

from typing import Any

import dearpygui.dearpygui as dpg

NODE_EDITOR_TAG = "studio_node_editor"
CANVAS_HOST_TAG = "studio_canvas_host"

_ACTIVE_STATE = None
_ACTIVE_TAGS: dict[str, Any] = {}

# Реестры нужны только для связей/пинов/полей, не для камеры.
_NODE_TAGS: dict[str, int] = {}
_PIN_TAGS: dict[tuple[str, str], int] = {}
_LINK_TAGS: dict[str, int] = {}
_TAG_TO_NODE: dict[int, str] = {}
_CHOICE_TAGS: dict[int, tuple[str, str, str]] = {}
_RENDERED_REVISION: int = -1


def _create_editor(parent: int | str) -> int:
    """Создаёт node editor с нативными pan/zoom ImNodes."""
    return dpg.add_node_editor(
        tag=NODE_EDITOR_TAG,
        parent=parent,
        width=-1,
        height=-1,
        minimap=True,
        minimap_location=dpg.mvNodeMiniMap_Location_BottomRight,
        callback=_on_link,
        delink_callback=_on_delink,
    )


def build(parent: int | str, state) -> dict[str, int]:
    """Строит вкладки; никаких mouse handler registry здесь нет."""
    global _ACTIVE_STATE, _ACTIVE_TAGS
    _ACTIVE_STATE = state
    tags: dict[str, int] = {}
    _ACTIVE_TAGS = tags

    with dpg.tab_bar(parent=parent) as tab_bar:
        tags["tab_bar"] = tab_bar
        with dpg.tab(label="Холст графа"):
            with dpg.group(horizontal=True):
                dpg.add_button(
                    label="Авто-раскладка",
                    callback=lambda: auto_layout_active(state),
                )
                dpg.add_button(
                    label="Сбросить вид / Центрировать",
                    callback=lambda: reset_view(state),
                )
                dpg.add_text(
                    "Колесо — масштаб · СКМ — панорама · ЛКМ по заголовку — двигать ноду",
                    color=(150, 150, 150),
                )
            tags["canvas_host"] = dpg.add_child_window(
                tag=CANVAS_HOST_TAG, height=-1, width=-1
            )
            tags["node_editor"] = _create_editor(tags["canvas_host"])
        with dpg.tab(label="Карта всего сюжета"):
            tags["map_container"] = dpg.add_child_window(height=-1, width=-1)
        with dpg.tab(label="Код (.py)"):
            tags["code_input"] = dpg.add_input_text(
                tag="studio_code_input",
                multiline=True,
                readonly=True,
                width=-1,
                height=-1,
                default_value=state.live_python_code,
            )

    # Delete не конфликтует с ImNodes: это клавиша, а не mouse-камера.
    try:
        dpg.add_key_press_handler(
            key=dpg.mvKey_Delete, callback=lambda *_: delete_selected(state)
        )
    except Exception:
        pass

    refresh_canvas(tags, state, force=True)
    return tags


def _sync_positions(state) -> None:
    """Сохраняет grid-позиции нод обратно в модель.

    dpg.get_item_pos(mvNode) — это grid space ImNodes, поэтому никаких
    обратных преобразований экран→grid здесь не нужно.
    """
    quest_id = str(state.active_quest or "")
    for node_id, tag in list(_NODE_TAGS.items()):
        if not dpg.does_item_exist(tag):
            continue
        try:
            x, y = dpg.get_item_pos(tag)
        except Exception:
            continue
        state.set_graph_node_position(node_id, float(x), float(y))
        state.set_node_position(f"graph_base:{quest_id}:{node_id}", x, y)


def refresh_canvas(tags=None, state=None, force: bool = False, sync: bool = True) -> None:
    """Пересоздаёт узлы активного квеста; позиции — напрямую из модели."""
    global _RENDERED_REVISION
    state = state or _ACTIVE_STATE
    tags = tags or _ACTIVE_TAGS or {}
    editor = tags.get("node_editor") or NODE_EDITOR_TAG
    if state is None or not dpg.does_item_exist(editor):
        return
    if not force and state.graph_revision == _RENDERED_REVISION:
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

    graph = state.quest_graph(quest_id)
    for node in graph.get("nodes") or []:
        _build_node(state, quest_id, node)
    for link in graph.get("links") or []:
        _build_link(editor, link)
    _RENDERED_REVISION = state.graph_revision


def _build_node(state, quest_id: str, node: dict) -> None:
    """Создаёт mvNode; pos — grid-координата без масштабирования."""
    node_id = str(node.get("id"))
    tag = f"graph_node::{quest_id}::{node_id}"
    with dpg.node(
        label=_node_title(node),
        parent=NODE_EDITOR_TAG,
        pos=list(node.get("pos") or [40.0, 40.0]),
        tag=tag,
    ) as node_tag:
        _NODE_TAGS[node_id] = node_tag
        _TAG_TO_NODE[node_tag] = node_id
        # ... поля и пины (см. Раздел 2) ...
```

### Сброс вида и центрирование

```python
def _clear_editor_registries() -> None:
    _NODE_TAGS.clear()
    _PIN_TAGS.clear()
    _LINK_TAGS.clear()
    _TAG_TO_NODE.clear()
    _CHOICE_TAGS.clear()


def _recreate_editor(state) -> bool:
    """Пересоздаёт mvNodeEditor, чтобы ImNodes начал с zoom=1/pan=0.

    DPG 2.3.1 не отдаёт view-состояние ImNodes, поэтому это единственный
    надёжный способ «сбросить вид». Позиции нод при этом сохраняются.
    """
    host = _ACTIVE_TAGS.get("canvas_host") or CANVAS_HOST_TAG
    if not dpg.does_item_exist(host):
        return False
    if dpg.does_item_exist(NODE_EDITOR_TAG):
        dpg.delete_item(NODE_EDITOR_TAG)
    _clear_editor_registries()
    try:
        _ACTIVE_TAGS["node_editor"] = _create_editor(host)
        return True
    except Exception:
        # Некоторые сборки DPG не дают переиспользовать alias в том же кадре.
        # Тогда создаём editor на следующем кадре.
        dpg.set_frame_callback(
            dpg.get_frame_count() + 1,
            lambda: (
                _ACTIVE_TAGS.__setitem__("node_editor", _create_editor(host)),
                refresh_canvas(None, state, force=True),
            ),
        )
        return False


def reset_view(state) -> None:
    """Сброс панорамы/зума + компактная раскладка + перерисовка."""
    _sync_positions(state)
    state.auto_layout_all()          # пересчёт node["pos"] (Раздел 3.4)
    if _recreate_editor(state):
        refresh_canvas(None, state, force=True)


def auto_layout_active(state) -> None:
    """Только раскладка, без сброса зума/панорамы."""
    _sync_positions(state)
    state.auto_layout_all()
    refresh_canvas(None, state, force=True)
```

> **Важно про колесо над полями.** Колесо над `input_text(multiline=True)` прокручивает текст, а не холст — это ожидаемое поведение ImGui, и его не нужно ломать. Колесо над свободной областью холста масштабирует ImNodes нативно. СКМ над нодой панорамирует, потому что перетаскивание ноды в ImNodes начинается с ЛКМ, а не с СКМ; поэтому требование «панорама в любой точке, включая ноду, без сдвига ноды» выполняется без перехвата событий.

## 3.4. Авто-раскладка (auto-layout) при импорте `.py`

Добавить в `desktop_app/graph_model.py` чистую функцию (без DPG, чтобы её можно было тестировать):

```python
from collections import defaultdict, deque

# Добавляются в graph_model.py вместе с NODE_PHRASE/NODE_STAGE/NODE_QUEST_ROOT.
NODE_COND_LIST = "condlist"
NODE_DIALOG = "dialog"
NODE_FREE_DIALOG = "free_dialog"


def _layerize(node_ids, links, allowed_pins):
    """Kahn-слои; циклы уходят в последний слой, а не вешают раскладку."""
    ids = set(node_ids)
    indeg = {n: 0 for n in ids}
    out = defaultdict(list)
    for link in links:
        a, b = str(link["from"]), str(link["to"])
        if a in ids and b in ids and link.get("from_pin") in allowed_pins:
            out[a].append(b)
            indeg[b] += 1
    queue = deque(sorted(n for n in ids if indeg[n] == 0))
    layers = []
    seen = set()
    while queue:
        layer = list(queue)
        queue.clear()
        layers.append(layer)
        seen.update(layer)
        for node in layer:
            for target in out[node]:
                indeg[target] -= 1
                if indeg[target] == 0:
                    queue.append(target)
    rest = sorted(ids - seen)
    if rest:
        layers.append(rest)
    return layers


def auto_layout_graph(graph, origin=(40.0, 40.0), col=430.0, row=230.0):
    """Детерминированная раскладка: этапы — вертикально, фразы — слоями.

    Не меняет ID/связи/данные, только node["pos"]. Возвращает новый граф
    в формате normalize_graph.
    """
    normalized = normalize_graph(graph)
    nodes = {str(n["id"]): n for n in normalized["nodes"]}
    links = normalized["links"]
    ox, oy = origin

    # 1. Этапы: порядок из _stage_order, вертикальная цепочка.
    stage_nodes = _stage_order(normalized)
    for index, node in enumerate(stage_nodes):
        nodes[str(node["id"])]["pos"] = [ox, oy + index * row]

    # 2. Фразы: компоненты связности + слои по out_next.
    phrase_ids = {
        str(n["id"]) for n in normalized["nodes"] if n["type"] == NODE_PHRASE
    }
    parent = {pid: pid for pid in phrase_ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for link in links:
        a, b = str(link["from"]), str(link["to"])
        if a in phrase_ids and b in phrase_ids:
            union(a, b)

    components = defaultdict(list)
    for pid in phrase_ids:
        components[find(pid)].append(pid)

    base_x = ox + 2.0 * col
    block = 0
    for _root, ids in sorted(components.items()):
        layers = _layerize(ids, links, {PIN_OUT_NEXT})
        max_rows = max((len(layer) for layer in layers), default=0)
        for depth, layer in enumerate(layers):
            for row_index, nid in enumerate(sorted(layer)):
                nodes[nid]["pos"] = [
                    base_x + depth * col,
                    oy + block * row * 2.0 + row_index * row,
                ]
        block += max(1, max_rows)

    # 3. Condlist и dialog-карточки: правая колонка, ниже этапов.
    side_y = oy
    for node in normalized["nodes"]:
        if node["type"] in (NODE_COND_LIST, NODE_DIALOG, NODE_FREE_DIALOG):
            nodes[str(node["id"])]["pos"] = [ox + col, side_y]
            side_y += row

    return normalize_graph(normalized)
```

В `StudioState`:

```python
def auto_layout_all(self) -> None:
    """Раскладывает все графы проекта; вызывается импортом и кнопкой."""
    for quest_id, graph in list(self.quest_graphs.items()):
        self.quest_graphs[quest_id] = auto_layout_graph(graph)
    self.graph_revision += 1
    self.refresh_code()
```

В `app.py`, обработчик импорта:

```python
def _on_import_selected(self, sender, app_data):
    path = app_data.get("file_path_name")
    if not path:
        return
    try:
        project = import_python_script(path)
        # auto_layout=True только для импорта .py: .aqmproj хранит позиции.
        self.state.set_project(project, project_path=None, auto_layout=True)
        self._rebuild_tabs()
        self._sync_setting_fields()
        center_canvas.reset_view(self.state)
        self.status(f"Импортирован проект из {path}; выполнена авто-раскладка.")
    except Exception as exc:
        self.status(f"Ошибка импорта: {exc}")
```

В `StudioState.set_project(..., auto_layout: bool = False)` после заполнения `quest_graphs`:

```python
if auto_layout:
    for quest_id, graph in list(self.quest_graphs.items()):
        self.quest_graphs[quest_id] = auto_layout_graph(graph)
    self.graph_revision += 1
```

> **Почему не `dpg.fit_zoom`.** В DPG 2.3.1 такого API нет. «Центрирование» реализуется детерминированной раскладкой с началом в `(40, 40)` и пересозданием контекста редактора. Это честно, предсказуемо и не портит координаты.

<a id="sec3-5"></a>
## 3.5. Диагностическая таблица: симптом → строки → причина → исправление

| Симптом | Строки `center_canvas.py` | Что происходит | Исправление |
|---|---|---|---|
| При зажатии СКМ двигается нода под курсором, а не сетка | `335-340`, `560-575` | `_on_middle_drag` прибавляет экранную дельту к `dpg.get_item_pos(node)`; это grid-позиция, поэтому двигаются ноды | удалить `_on_middle_drag`; панораму делает ImNodes |
| Холст «дёргается»/двигается вдвое быстрее | `329-351`, `354-366` | item-handler и global-handler обрабатывают одно событие дважды | оставить только нативный ImNodes; убрать оба registry |
| Зум уводит граф по диагонали | `386-412`, `219-248` | `_CANVAS_ZOOM` масштабирует позиции вокруг `_ZOOM_PIVOT`; это не view-камера | удалить `set_canvas_zoom`, `_display_position`, `_base_position` |
| Зум «залипает», узлы пересоздаются | `630-651` | каждый шаг колеса вызывает `refresh_canvas(force=True)` → удаление/создание всех нод | не перерисовывать холст на wheel |
| Текст и поля «прыгают» при зуме | `160-192`, `119-133` | на каждый шаг создаётся новый шрифт, `_px` умножается на zoom | шрифт один; `_px` только DPI |
| Колесо срабатывает вне холста | `354-366`, `415-440` | глобальные handlers + `user_data="canvas"` обходит проверку hover | убрать глобальные handlers |
| Быстрый drag/зум теряет события | `99-104` | `_LAST_*_FRAME` пропускает все события, кроме одного в кадре | не подавлять нативные события |
| «Сбросить вид» не сбрасывает | `478-488` | `_on_reset_zoom` меняет только `_CANVAS_ZOOM`, не view ImNodes | пересоздать editor context |
| После импорта ноды накладываются | `652-733` | позиции `graphs_from_project` зависят от `len(nodes)`, диалоги все на `x=820` | `auto_layout_graph` |
| Удаление узла ломает выделение | `630-651` | полная перерисовка теряет selection | сохранять/восстанавливать selection или перерисовывать точечно |

<a id="sec3-6"></a>
## 3.6. Проверка нативных жестов (ручная + авто)

### Ручной чек-лист

1. Открыть квест с 10+ узлами; навести на **пустое место** → СКМ-драг: панорамируется сетка, ноды не меняют `pos`.
2. Навести на **заголовок ноды** → СКМ-драг: панорамируется сетка, нода не двигается.
3. Навести на **поле ввода** → СКМ-драг: панорамируется сетка; текст не выделяется.
4. Колесо над пустым холстом → масштаб; над `multiline`-полем → прокрутка текста (ожидаемо).
5. ЛКМ по заголовку ноды → нода двигается; её `pos` сохраняется в модели.
6. ЛКМ по пустому месту + drag → рамка выделения; `Delete` удаляет выбранное.
7. `Ctrl+клик` по связи → связь удаляется (ImNodes native), `delink_callback` обновляет модель.
8. «Сбросить вид» → граф снова виден целиком, zoom/pan дефолтные.
9. «Авто-раскладка» → этапы вертикально, фразы слоями, без наложений.
10. Импорт `.py` → авто-раскладка и сброс вида.

### Автотесты, которые можно написать без реального окна

| Тест | Что проверяет |
|---|---|
| `test_no_middle_drag_handler` | в модуле нет `_on_middle_drag`/`CANVAS_WHEEL_REGISTRY` |
| `test_no_set_item_pos_in_pan` | AST: `dpg.set_item_pos` не вызывается вне создания/синхронизации |
| `test_sync_positions_roundtrip` | `dpg.get_item_pos` → `state.set_graph_node_position` → `node["pos"]` совпадает |
| `test_reset_recreates_editor` | после `reset_view` тег editor существует, `_NODE_TAGS` пересоздан |
| `test_auto_layout_deterministic` | два вызова дают одинаковые `pos` |
| `test_auto_layout_cycle` | цикл не вешает раскладку |
| `test_import_applies_layout` | после импорта `graph_revision` вырос, позиции не дефолтные |


---

<a id="sec4"></a>
# Раздел 4. Алгоритм компиляции Граф → `ModProject` → Python-код и обратный разбор

<a id="sec4-0"></a>
## 4.0. Инварианты, которые нельзя нарушать

1. **Порядок списков — это данные, а не оформление.** `Phrase.preconditions`, `Phrase.actions`, `Stage.on_start_actions`, `Quest.on_init/on_complete/on_fail_actions`, `Quest.cleanup_infos`, `Quest.dialog_ids`, `Quest.required_mods`, `DescrVariant.when`, `TargetVariant.when` сохраняются в порядке строк UI. Никаких `set`, `sorted()` или повторной сортировки по типу.
2. **Один объект модели — одна карточка.** `stage` ↔ `Stage`, `dialog` ↔ `Dialog`, `phrase_*` ↔ `Phrase`, `condlist` ↔ `QuestCondlist`, `npc_card` ↔ `CustomNpc`, `squad_card` ↔ `CustomSquad`.
3. **Компилятор не выдумывает данные.** Если перехода нет, условие пустое, `role` не задан или `story_id` отсутствует — это ошибка `GRAPH-*`/`CAT-*`, а не молчаливая подстановка. Исключения: авто-EN из RU, авто-`cleanup_infos` из `GiveInfo` (правило ядра), авто-`story_id` из `id` по явной кнопке.
4. **`aqm/**` не меняется.** Граф-компилятор и кодоген живут только в `desktop_app`. `tests/test_warfare_regression.py` (SHA-256 эталона) должен оставаться зелёным; любые изменения генераторов `aqm/compiler/*` запрещены в рамках этой переделки.
5. **Детерминизм.** При одинаковом графе результат `Quest`/`Dialogs`/`.py` байт-в-байт одинаковый. Никаких `id()` объектов, случайных UUID, `dict`-порядка из `set`.

## 4.1. Этап 1: нормализация графа

`normalize_graph(raw)` уже делает нужное: уникальные ID, один `quest_root`, валидные ссылки, дефолтные пины. Добавить:

- `NODE_DIALOG`, `NODE_FREE_DIALOG`, `NODE_COND_LIST` в `NODE_TYPES`;
- проверку, что `source != target`, `from_pin`/`to_pin` допустимы для типов;
- сохранение порядка `nodes`/`links` как в файле `.aqmproj` (для детерминизма);
- `normalize_graph` **не** переставляет узлы и не меняет `data`.

## 4.2. Этап 2: порядок этапов

Алгоритм `_stage_order(graph)` (расширить существующий):

```text
1. Найти quest_root.
2. Взять все исходящие связи root с from_pin == out_stages.
   Если их несколько — ошибка GRAPH-STAGE-ROOT (у квеста один вход в цепочку).
3. Идти по цепочке:
   current = первый stage;
   while current:
       if current уже в seen: ошибка GRAPH-STAGE-CYCLE; остановиться;
       ordered.append(current);
       next = единственная связь current.out_next → stage;
       если next > 1: ошибка GRAPH-STAGE-BRANCH (этап не ветвится);
       current = next или None.
4. Все stage-узлы, не попавшие в ordered:
   - отсортировать по (pos.y, pos.x, id) — только для отображения;
   - добавить в конец ordered с warning GRAPH-STAGE-ORPHAN.
5. Присвоить id = индекс в ordered (0..N-1).
```

Результат: `Quest.stages = {0: Stage(id=0,...), 1: ...}`. Номера в UI — только вычисляемые бейджи; в данных они не хранятся, поэтому перетаскивание не создаёт «дыр».

## 4.3. Этап 3: компиляция `Stage`

Для каждого узла `stage` в порядке `ordered`:

| Поле `Stage` | Источник в узле | Правило |
|---|---|---|
| `id` | индекс | вычисляется |
| `title_ru/en` | `data.title_ru/en` | как есть; пустые допустимы |
| `descr_ru/en` | `data.descr_ru/en` | многострочные |
| `msg_complete_ru/en` | `data.msg_complete_ru/en` | пусто → `None` (автогенерация) |
| `descr_variants` | `data.descr_variants[]` | каждый `when` — список условий в порядке строк; `text_ru/en` |
| `target_alias` | `data.target_alias` | как есть; пусто допустимо |
| `target_variants` | `data.target_variants[]` | `when` + `value`, порядок сохраняется |
| `target_squad_id` | `data.target_squad_id` | пусто → `None` |
| `on_start_actions` | `data.on_start_actions[]` | **все** элементы, порядок строк |
| `warfare_capture` | `data.warfare_capture` | `None` или объект с 4 полями |

Затем:

```python
transfer_conditions[index] = {}
if data["complete"]:
    transfer_conditions[index]["complete"] = compile_conditions(data["complete"])
if data["fail"]:
    transfer_conditions[index]["fail"] = compile_conditions(data["fail"])
```

Если `data["complete"]` пуст, а `out_next` есть — **не создавать** `complete`; добавить ошибку `GRAPH-TRANSITION-001` и заблокировать сборку. Если `complete` непуст, но `out_next` нет — предупреждение `GRAPH-TRANSITION-002` («условие есть, перехода нет; квест завершится на последнем этапе»). Если `warfare_capture` задан — `transfer_conditions` для этого этапа не обязателен: движок использует `stage_cleared`.

### Компиляция условий (общая)

```python
def compile_condition(row: dict):
    t = row["type"]
    if t == "has_info":       return HasInfo(info=row["info"])
    if t == "dont_has_info":  return DontHasInfo(info=row["info"])
    if t == "has_item":       return HasItem(item_alias=row["item_alias"], count=int(row["count"]))
    if t == "has_money":      return HasMoney(amount=int(row["amount"]))
    if t == "smart_owner":    return SmartOwner(smart_alias=row["smart_alias"], faction=row["faction"])
    raise GraphError(f"GRAPH-COND-001: неизвестное условие {t}")
```

Порядок строк = порядок списка. Никакой дедупликации (два одинаковых `HasInfo` допустимы, хотя UI может предупредить).

### Компиляция действий (общая)

```python
def compile_action(row: dict, current_quest_id: str):
    t = row["type"]
    if t == "give_info":      return GiveInfo(info=row["info"])
    if t == "remove_info":    return RemoveInfo(info=row["info"])
    if t == "spawn_squad":    return SpawnSquad(
        squad_alias=row["squad_alias"],
        smart_alias=row["smart_alias"],
        mode=row.get("mode", "warfare"),
    )
    if t == "remove_squad":   return RemoveSquad(squad_alias=row["squad_alias"])
    if t == "set_target":     return SetTarget(
        squad_alias=row["squad_alias"], smart_alias=row["smart_alias"])
    if t == "clear_smart":    return ClearSmart(
        smart_alias=row["smart_alias"],
        faction=row.get("faction") or None,
        keep_story_ids=list(row.get("keep_story_ids") or []),
        allow_giver_smart=bool(row.get("allow_giver_smart")),
    )
    if t == "spawn_npc_item": return SpawnNpcItem(
        item_alias=row["item_alias"], target_alias=row["target_alias"],
        count=int(row.get("count", 1)))
    if t == "give_item":      return GiveItem(
        item_alias=row["item_alias"], count=int(row.get("count", 1)))
    if t == "remove_item":    return RemoveItem(
        item_alias=row["item_alias"], count=int(row.get("count", 1)))
    if t == "take_item":      return TakeItem(
        item_alias=row["item_alias"], count=int(row.get("count", 1)))
    if t == "give_money":     return GiveMoney(amount=int(row["amount"]))
    if t == "take_money":     return TakeMoney(amount=int(row["amount"]))
    if t == "give_task":      return GiveTask(task_id=row.get("task_id") or current_quest_id)
    if t == "complete_task":  return CompleteTask(task_id=row.get("task_id") or current_quest_id)
    raise GraphError(f"GRAPH-ACT-001: неизвестное действие {t}")
```

`row.get("task_id")` для `GiveTask`/`CompleteTask` — это явный выбор в UI. Если пусто, используется `Dialog.task_id` (для реплики) или текущий `quest_id` (для этапа/root). Это соответствует `docs/API_v2.md §2.2` и не привязывает цепочку к «текущему» квесту жёстко.

## 4.4. Этап 4: компиляция диалогов и реплик

### Группировка

1. Каждый `dialog`-узел — один `Dialog`. `free_dialog` — тоже `Dialog`, но `task_id=None`, `role=""`.
2. Фразы принадлежат диалогу, если достижимы от его `out_start` по `out_next` (обход в ширину/глубину).
3. Фраза не может принадлежать двум диалогам; если достижима от двух `out_start` — ошибка `GRAPH-DIALOG-002`.
4. Фраза без входящей связи и без `dialog.out_start` — сирота; ошибка `GRAPH-PHRASE-ORPHAN`.

### Порядок и ID фраз

```text
start = phrase, на которую указывает dialog.out_start
если start нет:
    start = первый phrase_actor без входящих связей
    если такого нет — ошибка GRAPH-PHRASE-000 (нет стартовой реплики)
ordered = []
queue = [start]
while queue:
    node = queue.pop(0)                  # BFS: стабильный порядок ветвления
    if node in ordered: continue
    ordered.append(node)
    for link in links_from(node, pin=out_next):  # в порядке links
        queue.append(link.to)
for orphan in phrases_not_ordered:
    ordered.append(orphan)               # warning GRAPH-PHRASE-ORPHAN
id = индекс в ordered
```

Проверки:

- `ordered[0]` обязан быть `phrase_actor`; иначе `GRAPH-PARITY-000` («стартовая фраза id=0 должна принадлежать Игроку»).
- Для каждого индекса `i`: `speaker == "actor"` при чётном `i`, `speaker == "npc"` при нечётном. Иначе `GRAPH-PARITY-001` с указанием узла. UI не даёт собрать такой граф, но импорт может; ошибка блокирует сборку.
- `next_phrases` = ID целей в порядке связей, дедуп через `dict.fromkeys` (первое вхождение сохраняется). Самоссылка/цикл — допустимы моделью, но UI показывает бейдж `Цикл`.
- `text_en` берётся из `data.text_en`; если пусто и включён `auto_en`, копируется `text_ru`. Никакого `text_en = text_ru` в компиляторе без флага.

### Сборка `Phrase`

```python
Phrase(
    id=index,
    text_ru=data["text_ru"],
    text_en=data["text_en"] or (data["text_ru"] if auto_en else ""),
    next_phrases=next_ids,
    preconditions=[compile_condition(r) for r in data["preconditions"]],
    actions=[compile_action(r, dialog.task_id or current_quest) for r in data["actions"]],
)
```

`preconditions` и `actions` — **все** строки, не только первая. Это прямое исправление текущего `_compile_phrases` (`graph_model.py:1034-1051`).

### Сборка `Dialog`

```python
Dialog(
    id=data["id"],
    dialog_id=data["id"],                 # модель синхронизирует
    npc_alias=data.get("npc_alias", ""),
    npc_id=data.get("npc_id") or None,
    npc_location=data.get("npc_location") or None,
    task_id=(None if data["task_id"] in ("", None) else data["task_id"]),
    role=(data.get("role") or None),
    preconditions=[compile_condition(r) for r in data["preconditions"]],
    phrases={p.id: p for p in phrases},
)
```

`Dialog`-валидатор сам проверит `id=0`, ключи и `next_phrases`. Компилятор дополнительно проверяет `npc_location` при заданном `npc_id` (иначе `BuildError` сборщика) и выдаёт `GRAPH-NPC-001` до сборки.

### Связь с квестом

- Для `dialog` с `task_id == quest_id`: добавить ID в `Quest.dialog_ids`.
- `Quest.dialog_id` = диалог с `role in ("take", "take_assault", "take_solo")`; если несколько — первый по порядку связей, но UI требует явного выбора «Основной диалог».
- Для `free_dialog`: **не** добавлять в `Quest.dialog_ids`; `task_id=None`.
- Диалоги других квестов (кросс-квестовые `GiveTask`) не удаляются при пересборке текущего квеста.

## 4.5. Этап 5: компиляция `quest_root`

Собрать словарь `base`:

```python
base = base_quest.model_dump(mode="python") if base_quest else {}
for key in ("id", "stages", "dialog_id", "dialog_ids", "transfer_conditions",
            "extra_condlists"):
    base.pop(key, None)
base.update({
    "id": quest_id,
    "giver_npc_id": data["giver_npc_id"] or None,
    "npc_id": data["npc_id"] or None,
    "npc_location": data["npc_location"] or None,
    "title_ru": data["title_ru"],
    "title_en": data["title_en"],
    "descr_ru": data["descr_ru"],
    "descr_en": data["descr_en"],
    "msg_reward_ru": data["msg_reward_ru"] or None,
    "msg_reward_en": data["msg_reward_en"] or None,
    "msg_fail_ru": data["msg_fail_ru"] or None,
    "msg_fail_en": data["msg_fail_en"] or None,
    "is_storyline": bool(data["is_storyline"]),
    "icon": data["icon"] or None,
    "prior": int(data["prior"]) if data["prior"] is not None else None,
    "stages": {i: s.model_dump() for i, s in stages.items()},
    "on_init_actions": [compile_action(r, quest_id) for r in data["on_init_actions"]],
    "on_complete_actions": [compile_action(r, quest_id) for r in data["on_complete_actions"]],
    "on_fail_actions": [compile_action(r, quest_id) for r in data["on_fail_actions"]],
    "transfer_conditions": transfer_conditions,
    "fail_on_giver_death": bool(data["fail_on_giver_death"]),
    "extra_condlists": [
        QuestCondlist(
            when=[compile_condition(r) for r in node["data"]["when"]],
            result=node["data"]["result"],
        )
        for node in condlist_nodes_in_link_order
    ],
    "reward_money": data["reward_money"] if data["reward_money"] is not None else None,
    "reward_item_alias": data["reward_item_alias"] or None,
    "reward_item_count": max(1, int(data["reward_item_count"])),
    "complete_info": data["complete_info"] or None,
    "taken_info": data["taken_info"] or None,
    "cleanup_infos": list(data["cleanup_infos"]),
    "return_to_giver_stage": data["return_to_giver_stage"],
    "return_distance": float(data["return_distance"]),
    "available_info": data["available_info"] or None,
    "done_info": data["done_info"] or None,
    "requires_faction": data["requires_faction"] or None,
    "requires_warfare": bool(data["requires_warfare"]),
    "dialog_id": main_dialog_id,
    "dialog_ids": linked_dialog_ids,
})
quest = Quest.model_validate(base)
```

Важно: `base_quest.model_dump()` сохраняет `model_extra` и все поля, которых нет в виджетах (например, будущие/импортированные). Мы удаляем только пересобираемые ключи, остальное не теряется.

### `extra_condlists` и нумерация

- `condlist`-узлы обходятся в порядке связей `quest_root.out_rules`.
- `result` берётся из узла; `when` — все строки.
- Нумерация `condlist_N` — забота `aqm`-генератора: `condlist_0` авто-провал при `fail_on_giver_death`, далее extras. UI показывает read-only `condlist_1`, `condlist_2` с учётом флажка. Если `fail_on_giver_death=False` — первый extra становится `condlist_0`.
- Если в `when` выбран `HasMoney`/`SmartOwner` — компилятор не создаёт `QuestCondlist`, а добавляет `GRAPH-CONDLIST-001` («не представимо в LTX; используйте `transfer_conditions`»).

## 4.6. Этап 6: сборка `ModProject`

```python
project.quests[quest_id] = quest

# удалить только диалоги этого квеста; free_dialog (task_id=None) не трогать
for key in [k for k, d in project.dialogs.items() if d.task_id == quest_id]:
    del project.dialogs[key]
project.dialogs.update({d.id: d for d in quest_dialogs})

# free dialogs ведутся отдельно
for key in [k for k, d in project.dialogs.items()
            if d.task_id is None and k in state.free_dialog_ids]:
    ...
```

- `npcs`/`squads`/`required_mods`/`mod_slug` не меняются.
- Ключи `project.dialogs` могут отличаться от `Dialog.id`; UI использует `Dialog.id` как ключ для новых/отредактированных, чтобы не было рассинхронизации.
- `ModProject._validate_cross_references` запускается через `Quest`/`ModProject` конструкторы; ошибки перехватываются в `state.apply_graph_change`, показываются в `R2`, проект остаётся редактируемым.

## 4.7. Этап 7: локализация и авто-очистка

1. `normalize_localization(project, auto_en: bool)`:
   - для `Quest.title_en`, `descr_en`, `msg_reward_en`, `msg_fail_en`;
   - для `Stage.title_en`, `descr_en`, `msg_complete_en`;
   - для `DescrVariant.text_en`;
   - для `Phrase.text_en`;
   - для `CustomNpc.name_en`;
   - если `auto_en` и целевое поле пустое — скопировать RU; непустое EN не перезаписывать.
2. `cleanup_infos`:
   - UI показывает автоматически добавляемые `GiveInfo` из `Stage.on_start_actions` (кроме `complete_info`/`done_info`);
   - сам список в модели не дублируется: это правило генератора `aqm`; UI только отображает прогноз.

## 4.8. Этап 8: генерация чистого `.py` (`codegen.py`)

### Требования к файлу

1. Валидный Python 3.11+, исполняется без побочных эффектов; `create_project()` возвращает `ModProject`.
2. Сверху — докстринг, импорты, константы палитры:
   - `SMART_*`, `NPC_*`, `SQUAD_*`, `ITEM_*` — из 4 категорий;
   - `INFO_*` — из `info_portions` (новое; сейчас отсутствует);
   - `PALETTE: dict[str, list[dict]]` — 4 категории;
   - `INFO_PORTIONS: list[str]`.
3. `NPC_DEFINITIONS: dict[str, CustomNpc]`, `SQUAD_DEFINITIONS: dict[str, CustomSquad]`.
4. `PROJECT_DATA: dict` — полный дамп проекта без `npcs`/`squads`, с сохранением `model_extra`, `mod_slug`, `required_mods`.
5. `create_project()` собирает `ModProject.model_validate(data)`.
6. Порядок: `smarts`, `npcs`, `squads`, `items`, `infos` — фиксированный; внутри — порядок палитры/первого появления.

### Подстановка констант

Ввести `PaletteIndex`:

```python
class PaletteIndex:
    def __init__(self, palette, info_portions):
        self.by_key = {}
        for category in ("smarts", "npcs", "squads", "items"):
            prefix = {"smarts": "SMART", "npcs": "NPC",
                      "squads": "SQUAD", "items": "ITEM"}[category]
            for entry in palette.get(category, []):
                const = f"{prefix}_{clean(entry['id'])}"
                self.by_key[(category, entry["id"])] = const
        for info in info_portions:
            self.by_key[("infos", info)] = f"INFO_{clean(info)}"
```

При рендере `PROJECT_DATA` использовать `render_literal(value, key_path)`:

- ключи `item_alias`, `reward_item_alias`, `supplies[]` → `items`;
- `smart_alias`, `spawn_smart`, `target_smart` → `smarts`;
- `squad_alias`, `enemy_squad_alias`, `ally_squad_alias`, `target_squad_id`, `template_squad_id` → `squads`;
- `npc_id`, `giver_npc_id`, `target_alias` → `npcs`, если значение есть в `npcs`; иначе `smarts`/`squads`/`items` по вхождению; иначе строковый литерал;
- `info`, `taken_info`, `complete_info`, `available_info`, `done_info`, `cleanup_infos[]`, `death_infos[]` → `infos`;
- `target_alias`/`value` — сначала `smarts`, потом `npcs`, потом `squads`, потом `items`; numeric/story id не в палитре → строковый литерал.

Если константа не найдена — **не** выбрасывать; писать `repr(value)` и добавлять комментарий `# нет в палитре`. Это сохраняет 100% данных.

### Детерминизм

- `pprint.pformat(..., sort_dicts=False, width=100)` или собственный `render_literal` с рекурсией по `dict`/`list`/`str`/`int`/`bool`/`None`/`float`.
- Строки — `repr()`, Unicode не экранируется (Python 3).
- Никаких `id()`, `hash()`, `set()`.
- Для `float` использовать `repr(float)`; для `NaN`/`inf` — ошибка `GRAPH-FLOAT-001` (в модели их быть не должно).
- Файл заканчивается `if __name__ == "__main__": create_project()`.

## 4.9. Этап 9: обратный разбор `.py` → Граф

1. `runpy.run_path(path)` — модуль исполняется с `__name__ = "<run_path>"`, поэтому `if __name__ == "__main__"` не срабатывает. Если скрипт всё же имеет побочные эффекты — импорт в отдельном процессе/`exec` с таймаутом (опционально).
2. Найти проект:
   - `create_project()` (приоритет),
   - `build_project()` (если возвращает `ModProject`),
   - `PROJECT`/`project` (если это `ModProject`),
   - `PROJECT_DATA` (если есть) → `ModProject.model_validate`.
3. Проверить тип; если функция вернула `dict` — `ModProject.model_validate`.
4. Палитра:
   - если в модуле есть `PALETTE` — `normalize_palette`;
   - иначе `default_palette(project)`;
   - `INFO_PORTIONS`, если есть; иначе `collect_info_portions(project)`.
5. `graphs_from_project(project)` — **lossless**:
   - `quest_root.data` — все поля `Quest`, включая `model_extra` в `data["model_extra"]`;
   - `stage.data` — все поля `Stage`, включая `descr_variants`, `target_variants`, `warfare_capture`, `on_start_actions` (полные dict-ы с `type`), `complete`/`fail` (полные dict-ы условий), `model_extra`;
   - `dialog.data` — все поля `Dialog`, `model_extra`;
   - `phrase.data` — `text_ru/en`, `next_phrases` (из модели), `preconditions`/`actions` (полные dict-ы), `model_extra`;
   - `condlist` — `when`/`result`;
   - `npc_card`/`squad_card` — все поля.
6. Если поле не имеет виджета — оно всё равно лежит в `data` и показывается в секции «Дополнительно (JSON)». Это ключ к 100% покрытию: **никакой `_action_to_graph` с `actions[0]`**.
7. Построить связи:
   - stage chain — по `Quest.stages` (0→1→…);
   - `Quest.dialog_ids` → `dialog`-узлы;
   - `Phrase.next_phrases` → `out_next`;
   - `Quest.extra_condlists` → `condlist`-узлы;
   - `CustomNpc.actor_dialogs`/`start_dialog` → `npc_card.out_dialogs`;
   - `CustomSquad.npc`/`death_infos` → `squad_card.out_commander`/`out_death_info`;
   - `available_info`/`complete_info` → `quest_card` edges в `C4`.
8. Позиции:
   - если открыт `.aqmproj` и в нём есть `quest_graphs` — использовать их;
   - если импорт `.py` — `auto_layout=True` и `auto_layout_graph`;
   - если в `.py` есть `NODE_POSITIONS` (необязательное расширение) — использовать их.

```python
def import_python_project(path: str) -> tuple[ModProject, dict, list[str]]:
    """Обратный разбор .py по публичному контракту aqm."""
    namespace = runpy.run_path(path)   # __name__ != "__main__", main() не зовётся
    candidate = None
    for name in ("create_project", "build_project"):
        fn = namespace.get(name)
        if callable(fn):
            candidate = fn()
            break
    if candidate is None:
        candidate = namespace.get("PROJECT") or namespace.get("project")
    if candidate is None and "PROJECT_DATA" in namespace:
        candidate = ModProject.model_validate(namespace["PROJECT_DATA"])
    if isinstance(candidate, dict):
        candidate = ModProject.model_validate(candidate)
    if not isinstance(candidate, ModProject):
        raise TypeError("Файл не возвращает ModProject")

    palette = normalize_palette(namespace.get("PALETTE"))
    if not any(palette.values()):
        palette = default_palette(candidate)
    infos = [str(x) for x in (namespace.get("INFO_PORTIONS") or [])]
    if not infos:
        infos = collect_info_portions(candidate)
    return candidate, palette, infos


def project_to_graphs(project: ModProject) -> dict[str, dict]:
    """Lossless: все поля Stage/Quest/Dialog/Phrase лежат в data."""
    graphs = graphs_from_project(project)
    # graphs_from_project обязан сохранять:
    #   stage.data["on_start_actions"] = [action.model_dump(), ...]
    #   stage.data["descr_variants"]   = [variant.model_dump(), ...]
    #   phrase.data["preconditions"]   = [condition.model_dump(), ...]
    #   phrase.data["actions"]         = [action.model_dump(), ...]
    #   *.data["model_extra"]          = dict(model_extra)
    # Никаких actions[0]/conditions[0].
    return {qid: auto_layout_graph(g) for qid, g in graphs.items()}
```

## 4.10. Политика ошибок и сохранение порядка (сводка)

| Ситуация | Код | Поведение |
|---|---|---|
| Нет `quest_root` | `GRAPH-ROOT-001` | создать root, warning |
| Нет stage | `GRAPH-STAGE-000` | fallback `Stage(id=0)`, warning; сборка запрещена до исправления |
| Разрыв цепочки этапов | `GRAPH-STAGE-ORPHAN` | stage добавляется в конец, warning |
| Цикл этапов | `GRAPH-STAGE-CYCLE` | сборка запрещена |
| Ветвление этапа | `GRAPH-STAGE-BRANCH` | лишняя связь игнорируется, error |
| Нет `complete` при `out_next` | `GRAPH-TRANSITION-001` | error |
| `fail` + `complete` одновременно | допустимо | `fail` проверяется первым (как в `aqm`) |
| Нет `id=0` | `GRAPH-PHRASE-000` | error |
| Чётность фраз | `GRAPH-PARITY-001` | error |
| Нет `next`-цели | `GRAPH-NEXT-003` | error |
| `HasMoney`/`SmartOwner` в `condlist` | `GRAPH-CONDLIST-001` | error |
| `WarfareCapture` + `SpawnSquad(mode="story")` | `GRAPH-MODE-001` | error |
| `ClearSmart` после `SpawnSquad` | `GRAPH-CLEAR-001` | warning |
| `SpawnNpcItem` до `SpawnSquad` | `GRAPH-SPAWNITEM-001` | warning |
| `CompleteTask` + награда при пустых `reward_*` | `GRAPH-REWARD-001` | error (P-07) |
| `task_id` ссылается на отсутствующий квест | `GRAPH-TASK-001` | error |
| `npc_id` без `npc_location` | `GRAPH-NPC-001` | error |
| Дубли `story_id` | `GRAPH-STORY-001` | error |

**Порядок:** все списки компилируются `for row in rows` без сортировки; `next_phrases` — `list(dict.fromkeys(...))`; `dialog_ids` — порядок связей; `cleanup_infos` — порядок строк; `required_mods` — порядок строк; `stages` — 0..N; `transfer_conditions` — `for index in range(N)`; `extra_condlists` — порядок `out_rules`.

<a id="sec4-11"></a>
## 4.11. Полная карта «поле модели ↔ ключ узла ↔ функция компиляции»

### `Quest` ↔ `quest_root.data`

| Поле модели | Ключ `data` | Компиляция |
|---|---|---|
| `id` | `id` | параметр `quest_id` |
| `giver_npc_id` | `giver_npc_id` | `or None` |
| `npc_id` | `npc_id` | `or None` |
| `npc_location` | `npc_location` | `or None` |
| `dialog_id` | `dialog_id` | выбор основного `dialog` |
| `dialog_ids` | `dialog_ids` | все `dialog`, связанные с root |
| `title_ru/en` | `title_ru/en` | как есть |
| `descr_ru/en` | `descr_ru/en` | как есть |
| `msg_reward_ru/en` | `msg_reward_ru/en` | пусто → `None` |
| `msg_fail_ru/en` | `msg_fail_ru/en` | пусто → `None` |
| `is_storyline` | `is_storyline` | `bool` |
| `icon` | `icon` | пусто → `None` |
| `prior` | `prior` | пусто → `None`, иначе int |
| `stages` | — | вычисляется из `stage`-узлов |
| `on_init_actions` | `on_init_actions` | ordered `compile_action` |
| `on_complete_actions` | `on_complete_actions` | ordered `compile_action` |
| `on_fail_actions` | `on_fail_actions` | ordered `compile_action` |
| `transfer_conditions` | — | вычисляется из `stage` |
| `fail_on_giver_death` | `fail_on_giver_death` | `bool` |
| `extra_condlists` | — | вычисляется из `condlist` |
| `reward_money` | `reward_money` | int/None |
| `reward_item_alias` | `reward_item_alias` | str/None |
| `reward_item_count` | `reward_item_count` | max(1,int) |
| `complete_info` | `complete_info` | str/None |
| `taken_info` | `taken_info` | str/None |
| `cleanup_infos` | `cleanup_infos` | list в порядке строк |
| `return_to_giver_stage` | `return_to_giver_stage` | int/None |
| `return_distance` | `return_distance` | float |
| `available_info` | `available_info` | str/None |
| `done_info` | `done_info` | str/None |
| `requires_faction` | `requires_faction` | str/None |
| `requires_warfare` | `requires_warfare` | bool |

### `Stage` ↔ `stage.data`

| Поле модели | Ключ `data` | Компиляция |
|---|---|---|
| `id` | — | индекс в `_stage_order` |
| `title_ru/en` | `title_ru/en` | как есть |
| `descr_ru/en` | `descr_ru/en` | как есть |
| `msg_complete_ru/en` | `msg_complete_ru/en` | пусто → `None` |
| `descr_variants` | `descr_variants` | ordered list `DescrVariant` |
| `target_alias` | `target_alias` | как есть |
| `target_variants` | `target_variants` | ordered list `TargetVariant` |
| `target_squad_id` | `target_squad_id` | str/None |
| `on_start_actions` | `on_start_actions` | ordered `compile_action` |
| `warfare_capture` | `warfare_capture` | `None`/`WarfareCapture` |
| `complete` (не поле, правило) | `complete` | `transfer_conditions[index]["complete"]` |
| `fail` (не поле, правило) | `fail` | `transfer_conditions[index]["fail"]` |

### `Dialog`/`Phrase` ↔ `dialog.data`/`phrase_*.data`

| Поле модели | Ключ `data` | Компиляция |
|---|---|---|
| `Dialog.id`/`dialog_id` | `id` | `Dialog(id=..., dialog_id=...)` |
| `npc_alias` | `npc_alias` | как есть |
| `npc_id` | `npc_id` | str/None |
| `npc_location` | `npc_location` | str/None |
| `task_id` | `task_id` | `None` для свободного |
| `role` | `role` | `None`/str |
| `preconditions` | `preconditions` | ordered `compile_condition` |
| `phrases` | — | из `phrase_*`, связанных `out_start` |
| `Phrase.id` | — | BFS-индекс |
| `text_ru/en` | `text_ru/en` | как есть + auto-EN |
| `next_phrases` | — | из `out_next`, `dict.fromkeys` |
| `preconditions` | `preconditions` | ordered |
| `actions` | `actions` | ordered |

### `CustomNpc`/`CustomSquad` ↔ `npc_card.data`/`squad_card.data`

| Поле | Ключ `data` |
|---|---|
| `CustomNpc.*` (все 24) | одноимённые ключи, кроме `class` → `npc_class` |
| `CustomSquad.*` (все 13) | одноимённые ключи |

<a id="sec4-12"></a>
## 4.12. Два сквозных примера

### 4.12.1. Golden Q2: реплика сдачи с `TakeItem` + `GiveMoney` + `CompleteTask`

Граф:

```yaml
phrase_actor: id будет 2
  text_ru: "Держите трофейный ПДА. Штурм удался..."
  text_en: "Here is the trophy PDA. The assault worked..."
  preconditions:
    - {type: has_item, item_alias: itm_pda_common, count: 1}
    - {type: has_info, info: mymod_q2_assault}
  actions:
    - {type: take_item, item_alias: itm_pda_common, count: 1}
    - {type: give_money, amount: 15000}
    - {type: complete_task, task_id: mymod_atp_quest}
```

Компиляция:

```python
Phrase(
    id=2,
    text_ru="Держите трофейный ПДА. Штурм удался...",
    text_en="Here is the trophy PDA. The assault worked...",
    preconditions=[
        HasItem(item_alias="itm_pda_common", count=1),
        HasInfo(info="mymod_q2_assault"),
    ],
    actions=[
        TakeItem(item_alias="itm_pda_common", count=1),
        GiveMoney(amount=15000),
        CompleteTask(task_id="mymod_atp_quest"),
    ],
)
```

Что должно получиться:

```xml
<phrase id="2">
  <text>mymod_atp_quest_turnin_phrase_2_text</text>
  <next>3</next>
  <precondition>dialogs.mymod_atp_quest_turnin_phrase_2_precondition</precondition>
  <action>dialogs.mymod_atp_quest_turnin_phrase_2_action</action>
</phrase>
```

```lua
-- одна функция, порядок сохранён
take_item(...); give_money(...); complete_task(...)
```

Проверки: `phrase_action_mode == "combined"`; `find_phrase_reward_conflicts` **не** срабатывает, потому что `reward_money/reward_item_alias` у квеста заполнены. Если бы они были пусты, UI обязан показать `GRAPH-REWARD-001`.

### 4.12.2. Relay Q2: этап 0 со `SpawnSquad` + `SpawnNpcItem` + `HasItem`

Граф:

```yaml
stage: 0
  descr_ru: "Охрана связного укрепилась на Земснаряде..."
  target_alias: zat_b14_smart_terrain
  on_start_actions:
    - {type: spawn_squad, squad_alias: mymod_relay_guard_squad, smart_alias: zat_b14_smart_terrain, mode: story}
    - {type: spawn_npc_item, item_alias: itm_pda_common, target_alias: mymod_relay_guard_squad, count: 1}
  complete:
    - {type: has_item, item_alias: itm_pda_common, count: 1}
```

Компиляция:

```python
Stage(
    id=0,
    title_ru="Найти шифратор на Земснаряде",
    descr_ru="Охрана связного укрепилась на Земснаряде...",
    target_alias="zat_b14_smart_terrain",
    on_start_actions=[
        SpawnSquad(
            squad_alias="mymod_relay_guard_squad",
            smart_alias="zat_b14_smart_terrain",
            mode="story",
        ),
        SpawnNpcItem(
            item_alias="itm_pda_common",
            target_alias="mymod_relay_guard_squad",
            count=1,
        ),
    ],
)
# transfer_conditions[0]["complete"] = [HasItem(...)]
```

Проверки: `SpawnNpcItem` идёт после `SpawnSquad`; у отряда есть `story_id`; `HasItem` попадёт в `_status`, а не в `condlist`; `cleanup_infos` содержит поршень смерти охраны.

<a id="sec4-13"></a>
## 4.13. Обратный разбор: edge cases

| Случай | Что делать |
|---|---|
| `.py` содержит `create_project()` и `main()` | `runpy` с `__name__="<run_path>"`; `main()` не зовётся |
| `.py` возвращает `dict` | `ModProject.model_validate` |
| `.py` не возвращает проект | ошибка, текущий проект не менять |
| Несколько `Dialog` с одним `task_id` | отдельные `dialog`-узлы; `Quest.dialog_ids` — все |
| `Dialog.task_id=None` | `free_dialog` в `C3`, не в `Quest.dialog_ids` |
| `Dialog.npc_id` + `npc_location` | `npc_card`/`dialog` связь; предупреждение при отсутствии location |
| `Phrase.next_phrases` с дублями | `dict.fromkeys` сохраняет первое вхождение |
| Цикл фраз | допустим, бейдж `Цикл`; ID по BFS |
| `Stage.target_variants`/`descr_variants` | ordered list; не сортировать |
| `model_extra` в любом объекте | `data["model_extra"]` + JSON-секция; не терять при compile |
| Старый `.aqmproj` без `free_dialog_ids` | `setdefault([])`; не падать |
| `PALETTE` отсутствует | `default_palette(project)` |
| `INFO_PORTIONS` отсутствует | `collect_info_portions(project)` |
| Невалидный `Quest`/`Dialog` | `ValidationError` перехватить, показать в `R2`, оставить граф редактируемым |
| YAML/JSON проекта | `ModProject.from_yaml/from_json`; тот же `graphs_from_project` |

<a id="sec4-14"></a>
## 4.14. Пример выходного `.py` с константами Палитры

```python
"""Сгенерировано Anomaly Quest Studio.

Проект: Last Relay
Файл пересоздаётся целиком при изменении модели или палитры.
"""

from __future__ import annotations

from aqm import CustomNpc, CustomSquad, ModProject

#: Константы палитры.
SMART_ZAT_B7: str = "zat_b7"
SMART_ZAT_B52: str = "zat_b52"
NPC_ZAT_A2_STALKER_BARMEN: str = "zat_a2_stalker_barmen"
SQUAD_MYMOD_RELAY_MERC_SQUAD: str = "mymod_relay_merc_squad"
ITEM_ITM_PDA_COMMON: str = "itm_pda_common"
INFO_MYMOD_RELAY_MERC_DEAD: str = "mymod_relay_merc_dead"

#: Актуальная палитра (4 категории).
PALETTE: dict[str, list[dict]] = {
    "smarts": [{"id": "zat_b7", "label": "zat_b7", "is_custom": False}],
    "npcs": [{"id": "zat_a2_stalker_barmen", "label": "Борода", "is_custom": False}],
    "squads": [{"id": "mymod_relay_merc_squad", "label": "mymod_relay_merc_squad", "is_custom": True}],
    "items": [{"id": "itm_pda_common", "label": "ПДА", "is_custom": False}],
}

#: Инфопоршни проекта.
INFO_PORTIONS: list[str] = [
    INFO_MYMOD_RELAY_MERC_DEAD,
    "mymod_relay_01_taken",
    "mymod_relay_01_done",
]

#: Кастомные NPC.
NPC_DEFINITIONS: dict[str, CustomNpc] = {}

#: Кастомные отряды.
SQUAD_DEFINITIONS: dict[str, CustomSquad] = {
    "mymod_relay_merc_squad": CustomSquad(
        id="mymod_relay_merc_squad",
        faction="killer",
        npc=["sim_default_killer_1", "sim_default_killer_3"],
        target_smart=SMART_ZAT_B52,
        story_id="mymod_relay_merc_squad",
        death_infos=[INFO_MYMOD_RELAY_MERC_DEAD],
        relationship="enemy",
    ),
}

#: Полный дамп проекта без npcs/squads.
PROJECT_DATA: dict = {
    "name": "Last Relay",
    "mod_slug": "last_relay",
    "required_mods": [],
    "quests": {
        "mymod_relay_01_silence": {
            "id": "mymod_relay_01_silence",
            "npc_id": NPC_ZAT_A2_STALKER_BARMEN,
            "npc_location": "zaton",
            "dialog_id": "mymod_relay_01_take",
            "dialog_ids": ["mymod_relay_01_take", "mymod_relay_01_turnin"],
            "stages": {
                0: {
                    "id": 0,
                    "target_squad_id": SQUAD_MYMOD_RELAY_MERC_SQUAD,
                    "target_variants": [
                        {"when": [{"type": "has_info", "info": INFO_MYMOD_RELAY_MERC_DEAD}], "value": NPC_ZAT_A2_STALKER_BARMEN}
                    ],
                }
            },
            "on_init_actions": [
                {"type": "spawn_squad", "squad_alias": SQUAD_MYMOD_RELAY_MERC_SQUAD, "smart_alias": SMART_ZAT_B7, "mode": "story"}
            ],
            "transfer_conditions": {
                0: {"complete": [{"type": "has_info", "info": INFO_MYMOD_RELAY_MERC_DEAD}]}
            },
            "cleanup_infos": [INFO_MYMOD_RELAY_MERC_DEAD],
        }
    },
    "dialogs": {},
}


def create_project() -> ModProject:
    """Собирает модель проекта из данных этого файла."""
    data = dict(PROJECT_DATA)
    data["npcs"] = {key: npc.model_dump() for key, npc in NPC_DEFINITIONS.items()}
    data["squads"] = {key: squad.model_dump() for key, squad in SQUAD_DEFINITIONS.items()}
    return ModProject.model_validate(data)


if __name__ == "__main__":
    create_project()
```

<a id="sec4-15"></a>
## 4.15. Порядок валидации перед записью файлов

```text
1. GraphStructValidator   — normalize_graph, stage order, phrase parity, links.
2. ModelValidator         — Quest/Dialog/ModProject конструкторы (Pydantic).
3. MergeValidator         — только если проект собран из глав (D3).
4. validate_project       — CatalogValidator → GraphValidator → XrayLinter.
5. find_phrase_reward_conflicts — предупреждение в R2.
6. build_project(validate=True) — финальная запись; ERROR блокирует.
```

`R2` должен показывать, на каком шаге упало: `GRAPH-*` (наш граф), `MODEL-*` (Pydantic), `CAT/GRAPH/XRAY` (ядро), `MERGE-*` (главы). Это ускоряет исправление и не смешивает «ошибку UI» с «ошибкой мода».


---

<a id="sec5"></a>
# Раздел 5. План реализации переделки в 2 чистых прохода

## 5.0. Общие ограничения

- Не менять `aqm/**` (модели, компиляторы, шаблоны, БД).
- Не менять `tests/test_warfare_regression.py`; он должен проходить без изменений (`SHA256_BEFORE == SHA256_AFTER`).
- Каждый проход заканчивается зелёными тестами и ручным smoke-тестом `python -m desktop_app`.
- Новые поля UI не должны ломать импорт старых `.aqmproj`: неизвестные ключи сохраняются в `model_extra`/`data["extra"]`.
- Все новые функции графа — чистые (без DPG) и тестируются без окна; DPG-тесты строят контекст и проверяют теги/состояние.

<a id="sec5-1"></a>
## 5.1. Проход 1 — «Чистая навигация и авто-раскладка» (изолированный слой)

**Цель:** убрать регрессию СКМ/зума, не трогая модели, компиляцию и кодоген. Риск минимален: меняется только навигация холста.

### Файлы и точные изменения

| Файл | Класс/функция | Что сделать |
|---|---|---|
| `desktop_app/panels/center_canvas.py` | константы `ZOOM_MIN/MAX/STEP`, `_CANVAS_ZOOM`, `_ZOOM_PIVOT`, `_ZOOM_FONTS`, `_ZOOM_FONT_PATH`, `ZOOM_FONT_REGISTRY`, `_LAST_WHEEL_FRAME`, `_LAST_PAN_POS/FRAME`, `CANVAS_WHEEL_REGISTRY` | удалить |
| то же | `_px`, `_font_path`, `_zoom_font`, `_update_pivot`, `_display_position`, `_base_position` | упростить `_px` до DPI; остальные удалить |
| то же | `set_canvas_zoom`, `_is_canvas_hovered`, `_on_mouse_wheel`, `_on_reset_zoom`, `_on_middle_down`, `_on_middle_release`, `_on_middle_drag` | удалить полностью |
| то же | `build` | добавить `CANVAS_HOST_TAG`, `_create_editor`; убрать handler registry и глобальные mouse handlers; добавить кнопки `Авто-раскладка`, `Сбросить вид` |
| то же | `refresh_canvas`, `_build_node`, `_sync_positions` | использовать `pos=node["pos"]` напрямую; `get_item_pos` писать в модель как grid-координату |
| то же | новые `_recreate_editor`, `reset_view`, `auto_layout_active` | добавить по коду Раздела 3 |
| `desktop_app/graph_model.py` | новые `_layerize`, `auto_layout_graph` | добавить чистые функции; константы `NODE_DIALOG`, `NODE_FREE_DIALOG`, `NODE_COND_LIST` определить здесь (пока без использования в старом компиляторе) |
| `desktop_app/state.py` | `StudioState.auto_layout_all` | добавить метод; вызывает `auto_layout_graph` для всех графов, `graph_revision += 1`, `refresh_code()` |
| `desktop_app/app.py` | `StudioApp._on_import_selected` | после `set_project` вызвать `auto_layout_all` и `center_canvas.reset_view` (Раздел 3.4) |
| `desktop_app/panels/top_bar.py` | `_change_font_scale` | оставить (это глобальный шрифт, не canvas-zoom); проверить, что не конфликтует |

### Тесты прохода 1

Новый файл `tests/test_desktop_canvas_navigation.py`:

1. `test_no_custom_canvas_handlers` — импортировать `center_canvas`, проверить, что нет атрибутов `_on_middle_drag`, `_on_mouse_wheel`, `set_canvas_zoom`, `CANVAS_WHEEL_REGISTRY`; это защита от возврата регрессии.
2. `test_node_positions_are_grid_space` — `dpg.create_context()`, создать `StudioState`, `center_canvas.build`, получить тег ноды, вызвать `_sync_positions`, сравнить `state.quest_graph()["nodes"][0]["pos"]` с `dpg.get_item_pos(tag)` (допуск 0.01).
3. `test_reset_view_recreates_editor` — запомнить `dpg.generate_uuid()`/тег editor, вызвать `reset_view`, проверить, что `NODE_EDITOR_TAG` существует, а `_NODE_TAGS` пересоздан; число нод совпадает.
4. `test_auto_layout_is_deterministic` — дважды вызвать `auto_layout_graph` на одном графе; `json.dumps(graph, sort_keys=True)` одинаковый; все `pos` конечны; нет перекрытий `(x,y)`.
5. `test_auto_layout_cycle_safe` — граф с циклом этапов/фраз; функция возвращает граф, не зависает, все узлы имеют `pos`.
6. `test_import_py_applies_auto_layout` — `StudioState.set_project(project, auto_layout=True)`, проверить, что `graph_revision` вырос и `pos` не дефолтные `[40,40]` для всех.
7. `test_no_set_item_pos_during_pan` — статическая проверка: в `center_canvas.py` нет вызова `dpg.set_item_pos` вне `refresh_canvas`/`_sync_positions` (AST-обход или grep-тест).

Старые тесты, которые обязаны остаться зелёными: `tests/test_desktop_node_graph.py`, `tests/test_desktop_codegen.py`, `tests/test_desktop_palette_and_db.py`, `tests/test_warfare_regression.py`.

### Критерий готовности прохода 1

- СКМ в любой точке (включая ноду) панорамирует холст; нода не сдвигается.
- Колесо над холстом/шапкой ноды масштабирует; над multiline-полем — прокручивает текст.
- «Сбросить вид» возвращает zoom/pan к дефолту и показывает граф.
- «Авто-раскладка» укладывает этапы вертикально, фразы — слоями, без наложений.
- Импорт `.py` сразу показывает разложенный граф.
- `tests/test_warfare_regression.py` — 3/3 pass, хэши не изменились.

<a id="sec5-2"></a>
## 5.2. Проход 2 — «Полное покрытие SDK и UX-карточки»

**Цель:** довести граф до 100% контракта `aqm`, переделать карточки/вкладки, добавить свободные диалоги, слияние глав, полные формы NPC/отрядов, кодоген с константами.

### Файлы и точные изменения

| Файл | Класс/функция | Что сделать |
|---|---|---|
| `desktop_app/graph_model.py` | `NODE_TYPES`, `NODE_*`, `PIN_*` | добавить `NODE_DIALOG`, `NODE_FREE_DIALOG`, `NODE_COND_LIST`, `PIN_IN_QUEST`, `PIN_OUT_START`, `PIN_OUT_DIALOGS`, `PIN_OUT_RULES` |
| то же | `_ROOT_DEFAULTS`, `_STAGE_DEFAULTS`, `_PHRASE_DEFAULTS`, новые `_DIALOG_DEFAULTS`, `_COND_DEFAULTS`, `_NPC_DEFAULTS`, `_SQUAD_DEFAULTS` | полный набор полей из Раздела 2.4 |
| то же | `_action_to_graph`, `_condition_to_graph` | заменить на `model_dump`-представление **всех** элементов, без `[0]`; сохранять `type` и поля |
| то же | `graphs_from_project` | генерировать `dialog`, `free_dialog`, `condlist`, `npc_card`, `squad_card`; все списки целиком; `text_en` отдельно |
| то же | `_stage_order`, `_compile_stage`, `_compile_phrases` | реализовать алгоритмы 4.2–4.5; `SpawnSquad.mode` из данных; `SmartOwner.faction` из данных; `transfer_conditions` complete+fail; все условия/действия |
| то же | новые `_compile_dialogs`, `_compile_free_dialogs`, `_compile_condlists`, `compile_condition`, `compile_action`, `normalize_localization` | по Разделу 4 |
| то же | `compile_quest_graph`, `apply_graph_to_project` | не удалять чужие диалоги; free dialogs отдельно; сохранять `base_quest` extras; ошибки в `GraphIssue` |
| то же | `auto_layout_graph` | расширить под `dialog`/`free_dialog`/`condlist`/`npc_card`/`squad_card` |
| `desktop_app/state.py` | `StudioState.__init__`, `set_project`, `add_quest`, `delete_quest`, `rename_quest` | добавить `free_dialog_ids`, `chapter_sources`, `auto_en`, `selection`; `set_project(auto_layout=False)`; `merge_chapters(paths)`; `auto_layout_all` |
| то же | новые `add_free_dialog`, `delete_free_dialog`, `merge_chapters`, `focus_node`, `normalize_localization` | по Разделу 2/4 |
| `desktop_app/codegen.py` | `PALETTE_CATEGORIES`, `PALETTE_PREFIXES` | оставить; добавить `INFO_PREFIX = "INFO"` |
| то же | `PaletteIndex`, `render_literal`, `_palette_constants`, `generate_python_script` | `INFO_*`, подстановка констант, полный `PROJECT_DATA`, `INFO_PORTIONS`, `model_extra`, детерминизм |
| `desktop_app/panels/center_canvas.py` | `_build_root_fields`, `_build_stage_fields`, `_build_phrase_fields` | заменить на секции/поля Раздела 2.4; добавить `_build_dialog_fields`, `_build_free_dialog_fields`, `_build_condlist_fields` |
| то же | новые `_build_condition_list`, `_build_action_list`, `_variant_list` | динамические списки с `+ Добавить`, `↑/↓`, `X`, scrollable child window |
| то же | `_node_title`, `_node_color`, `NODE_COLORS`, `_NODE_LABELS` | цвета/заголовки по таблице 2.3; бейджи `Warfare`, `Story`, `combined` |
| то же | `_build_link` | поддержать новые пины `out_dialogs`/`out_rules`/`in_quest`/`out_start` |
| `desktop_app/panels/left_tools.py` | `NODE_BUTTONS`, `build` | добавить `+ Диалог`, `+ Свободный диалог`, `+ Правило`, `+ NPC`, `+ Отряд`; вкладки `Элементы`/`Палитра` |
| то же | `_ensure_npc_modal`, `_create_npc`, `_ensure_squad_modal`, `_create_squad` | полные формы D1/D2 (все поля `CustomNpc`/`CustomSquad`); убрать `faction="stalker"` |
| то же | `refresh_palette`, `refresh_info_portions` | 4 категории + `info_portions`; `+ Создать` в комбобоксах |
| `desktop_app/panels/top_bar.py` | `build`, `refresh_tabs`, `MAP_TAB`, `NEW_QUEST_TAB` | вкладки `Карта`, `Квест`, `Свободные диалоги`, `Справочники`, `Главы и слияние`, `Код`; `P1` «Свойства проекта» |
| то же | новые `_ensure_project_settings`, `_ensure_merge_modal` | `name/mod_slug/author/required_mods`, `merge` + `MergeValidator` |
| `desktop_app/panels/right_compile.py` | `build`, `refresh` | кнопки `Validate/Build/Build current`; таблица `R2`; клик по issue → `state.focus_node`; блок «Риски наград» (`find_phrase_reward_conflicts`) |
| `desktop_app/app.py` | `StudioApp.__init__`, `_build_ui`, `_refresh_dynamic`, `_on_import_selected`, `_on_export_selected` | новые вкладки/панели; `merge_chapters`; импорт с `auto_layout=True`; экспорт с `INFO_*` |
| `desktop_app/project_io.py` (точка интеграции, не читалась в аудите) | `load_project`, `save_project` | сохранять/восстанавливать `free_dialog_ids`, `chapter_sources`, `auto_en`, `quest_graphs`; не терять неизвестные ключи |

### Тесты прохода 2

1. **`tests/test_desktop_node_graph.py` (расширить):**
   - `test_all_actions_roundtrip` — реплика со всеми 14 действиями в фиксированном порядке; `compile_quest_graph` → `Phrase.actions`; проверить классы, порядок и поля каждого.
   - `test_all_conditions_roundtrip` — все 5 условий в `Phrase.preconditions`, `Dialog.preconditions`, `Stage.transfer_conditions`; проверить классы/порядок.
   - `test_transfer_conditions_complete_and_fail` — этап с обоими списками; `fail` не теряется.
   - `test_warfare_capture_and_requires_warfare` — `WarfareCapture` со всеми 4 полями + `requires_warfare`; `Quest` валиден; `SpawnSquad(mode="story")` в том же квесте вызывает `GRAPH-MODE-001`.
   - `test_extra_condlists_and_fail_on_giver_death` — `condlist` complete/fail, нумерация с учётом флага.
   - `test_descr_and_target_variants` — порядок вариантов и тексты RU/EN.
   - `test_cleanup_and_gates` — `taken/complete/cleanup/available/done`, `requires_faction`, `return_to_giver_stage`.
   - `test_free_dialog_is_not_in_quest` — `task_id=None` не попадает в `Quest.dialog_ids`.
   - `test_stage_order_cycle_and_orphan` — цикл → `GRAPH-STAGE-CYCLE`; сирота → warning + в конец.
   - `test_phrase_parity_and_id_zero` — NPC на `id=0` → `GRAPH-PARITY-000`; NPC на чётном → `GRAPH-PARITY-001`.

2. **`tests/test_desktop_codegen.py` (расширить):**
   - `test_info_constants_emitted` — `INFO_*` для каждого `info_portions`.
   - `test_palette_constants_substituted` — `item_alias`/`smart_alias`/`squad_alias` в `PROJECT_DATA` ссылаются на константы, а не на сырые строки (если есть в палитре).
   - `test_generated_script_exec_roundtrip` — `exec` сгенерированного файла, `create_project()`, сравнить `model_dump()` с исходным (с точностью до пустых EN, если `auto_en`).
   - `test_model_extra_preserved` — добавить `project.__pydantic_extra__`/`model_extra`, проверить в `.py` и обратно.
   - `test_deterministic_output` — два вызова `generate_python_script` дают идентичную строку.

3. **`tests/test_desktop_palette_and_db.py` (расширить):**
   - `test_info_portions_list_add_remove` — `add_info_portion`/`remove_info_portion`, обновление комбобоксов.
   - `test_palette_categories_are_four` — ровно `smarts/npcs/squads/items`, `infos` не категория палитры.
   - `test_custom_npc_full_fields` — все поля `CustomNpc` доступны в форме/карточке.
   - `test_custom_squad_full_fields` — все поля `CustomSquad`.

4. **Новый `tests/test_desktop_full_coverage.py`:**
   - Импортировать эталоны: `from examples.build_golden_test import create_golden_shield_project`, `from examples.build_story_relay import build_project as build_relay`, `from examples.phase3.phase3_5.test_custom_npc import create_project as create_custom_npc`. Если в вашей ветке CustomNpc-демо назван `build_custom_npc_quest.py`, замените только этот импорт — сценарий тот же.
   - Для каждого проекта: `graphs = graphs_from_project(project)`; `compile_quest_graph` каждого квеста; сравнить `Quest.model_dump()` и `Dialog.model_dump()` (игнорируя позиции/служебные поля). Это гарантирует, что ни одно поле эталонов не потеряно.
   - `test_golden_warfare_roundtrip` — `WarfareCapture`, `requires_faction`, `requires_warfare`, 3 диалога Q2, `TakeItem` + `GiveMoney` + `CompleteTask`.
   - `test_relay_story_roundtrip` — `death_infos`, `SpawnNpcItem`, `RemoveSquad`, `DescrVariant`, `TargetVariant`, `cleanup_infos`, `fail_on_giver_death`.
   - `test_custom_npc_roundtrip` — `CustomNpc.story_id`, `actor_dialogs`, `ClearSmart` с `keep_story_ids`/`allow_giver_smart`, `SpawnSquad(mode="story")`, свободный/квестовый диалог.
   - `test_merge_chapters` — два `ModProject` с коллизией ключа → `ValueError`; без коллизии → объединение; `MergeValidator` ловит `MERGE-NS-001`.

5. **Новый `tests/test_desktop_ui_smoke.py` (DPG):**
   - `dpg.create_context()` в `setUpClass`, `dpg.destroy_context()` в `tearDownClass`.
   - `test_build_creates_all_node_types` — `StudioState` с проектом, содержащим `quest_root`, `stage`, `dialog`, `phrase_actor`, `phrase_npc`, `condlist`, `free_dialog`, `npc_card`, `squad_card`; `center_canvas.build`; проверить `dpg.does_item_exist` для каждого тега.
   - `test_add_buttons_create_nodes` — нажать `+ Этап`, `+ Диалог`, `+ Реплика`; число узлов растёт, `graph_revision` растёт.
   - `test_condition_action_lists_add_rows` — нажать `+ Добавить условие`/`+ Добавить действие`; в `data` появились строки, порядок сохраняется.
   - `test_validation_issue_focuses_node` — `StudioIssue(target_id=node_id)`; клик по строке вызывает `state.focus_node`, узел выбран/подсвечен.
   - `test_free_dialog_not_linked_to_quest` — создать `free_dialog`, проверить отсутствие `in_quest` и отсутствие в `Quest.dialog_ids`.

6. **Новый `tests/test_desktop_localization.py`:**
   - `test_auto_en_fills_empty_only` — пустые EN заполняются, непустые не перезаписываются.
   - `test_phrase_and_stage_en_preserved` — импорт эталона с EN, редактирование RU, EN не меняется.

### Порядок внедрения внутри прохода 2 (чтобы не было «большого взрыва»)

1. `graph_model.py`: новые типы/дефолты + lossless import (`graphs_from_project`) + тесты roundtrip на эталонах. Старый UI ещё работает.
2. `graph_model.py`: новый compile (4.3–4.5) + `state` методы; тесты всех действий/условий.
3. `codegen.py`: `INFO_*`, константы, roundtrip; тесты `.py`.
4. `center_canvas.py`: карточки/секции/списки; DPG-smoke.
5. `left_tools.py`/`top_bar.py`/`right_compile.py`/`app.py`: вкладки, полные формы, merge, свободные диалоги; финальный smoke.
6. Прогнать `pytest tests/ -q` и `python -m unittest tests.test_warfare_regression -v`; ручной сценарий: импорт `build_golden_test.py` → авто-раскладка → правка действия → Validate → Build.

<a id="sec5-3"></a>
## 5.3. Тестовая матрица (файл → тест → что защищает)

| Файл | Тест | Проверка | Защищает от |
|---|---|---|---|
| `tests/test_desktop_canvas_navigation.py` | `test_no_middle_drag_handler` | нет `_on_middle_drag`/`CANVAS_WHEEL_REGISTRY` | возврата «СКМ двигает ноды» |
| то же | `test_sync_positions_roundtrip` | `get_item_pos` ↔ `node["pos"]` | рассинхрона координат |
| то же | `test_reset_recreates_editor` | editor пересоздан, ноды есть | «сброс не работает» |
| то же | `test_auto_layout_deterministic` | два вызова = одинаковые `pos` | плавающей раскладки |
| то же | `test_auto_layout_cycle` | цикл не вешает | зависания на плохом графе |
| то же | `test_import_applies_layout` | `graph_revision` вырос | импорта «в кашу» |
| `tests/test_desktop_node_graph.py` | `test_all_actions_roundtrip` | 14 действий, порядок, поля | потери действий |
| то же | `test_all_conditions_roundtrip` | 5 условий, порядок | потери условий |
| то же | `test_transfer_conditions_complete_and_fail` | оба списка | потери `fail` |
| то же | `test_warfare_capture_and_requires_warfare` | 4 поля capture + гейт | несовместимости режимов |
| то же | `test_extra_condlists_and_fail_on_giver_death` | `condlist` + нумерация | неверного `condlist_N` |
| то же | `test_descr_and_target_variants` | порядок вариантов | потери `*_variants` |
| то же | `test_free_dialog_is_not_in_quest` | `task_id=None` вне `dialog_ids` | смешения свободных/квестовых |
| то же | `test_phrase_parity_and_id_zero` | `GRAPH-PARITY-*` | невалидного XML |
| `tests/test_desktop_codegen.py` | `test_info_constants_emitted` | `INFO_*` | потери поршней |
| то же | `test_palette_constants_substituted` | константы в `PROJECT_DATA` | «сырых» строк |
| то же | `test_generated_script_exec_roundtrip` | `exec` → `model_dump` равенство | потери данных при экспорте |
| то же | `test_model_extra_preserved` | extras в `.py` и обратно | потери неизвестных полей |
| то же | `test_deterministic_output` | 2 вызова = 1 строка | недетерминизма |
| `tests/test_desktop_palette_and_db.py` | `test_info_portions_list_add_remove` | add/remove info | рассинхрона списка |
| то же | `test_palette_categories_are_four` | 4 категории, `infos` отдельно | «пятой» категории |
| то же | `test_custom_npc_full_fields` | все поля `CustomNpc` | урезанной формы |
| то же | `test_custom_squad_full_fields` | все поля `CustomSquad` | урезанной формы |
| `tests/test_desktop_full_coverage.py` | `test_golden_warfare_roundtrip` | `build_golden_test` | регрессии Warfare |
| то же | `test_relay_story_roundtrip` | `build_story_relay` | регрессии Story |
| то же | `test_custom_npc_roundtrip` | `test_custom_npc` | регрессии CustomNpc |
| то же | `test_merge_chapters` | merge + `MERGE-*` | коллизий глав |
| `tests/test_desktop_ui_smoke.py` | `test_build_creates_all_node_types` | 9 типов узлов | «невидимых» узлов |
| то же | `test_add_buttons_create_nodes` | кнопки создают узлы | мёртвых кнопок |
| то же | `test_condition_action_lists_add_rows` | списки добавляют строки | «одно действие» |
| то же | `test_validation_issue_focuses_node` | переход к ошибке | «ошибка без адреса» |
| то же | `test_free_dialog_not_linked_to_quest` | нет `in_quest` | смешения |
| `tests/test_desktop_localization.py` | `test_auto_en_fills_empty_only` | EN не затирает ручной | потери EN |
| то же | `test_phrase_and_stage_en_preserved` | EN из эталона | дублирования RU |
| `tests/test_warfare_regression.py` | без изменений | SHA-256 | изменения `aqm/**` |

<a id="sec5-4"></a>
## 5.4. Миграция, откат и риски

### Миграция `.aqmproj`

- Новые ключи: `free_dialog_ids`, `chapter_sources`, `auto_en`, `graph_format_version=2`.
- Старые файлы: `setdefault`, неизвестные ключи — в `model_extra`/`extra`; не удалять.
- `node_positions` старых версий: если координаты вне разумного диапазона, предложить авто-раскладку (не применять молча).
- `quest_graphs` старых версий: `normalize_graph` дополнить новыми типами; неизвестный тип — сохранить как `note`/JSON, не терять.

### Откат

| Этап | Как откатить |
|---|---|
| Проход 1 | вернуть `center_canvas.py` из git; `auto_layout_graph` можно оставить (не используется) |
| Проход 2 | feature-flag `state.graph_v2`; старый compile включается для старых `.aqmproj` |
| Кодоген | хранить `codegen_v1`/`codegen_v2`; переключатель в `P1` |
| Импорт | `import_python_script` v1/v2; при ошибке v2 — fallback v1 без изменения проекта |

### Риски и снятие

| Риск | Вероятность | Снятие |
|---|---|---|
| Пересоздание editor в том же кадре конфликтует с alias | средняя | `set_frame_callback` fallback (Раздел 3) |
| Большие карточки замедляют DPG | средняя | scrollable child windows, ленивое создание секций |
| `refresh_canvas` на каждое поле слишком дорог | высокая | обновлять только `.py`; холст — по `graph_revision` |
| Расхождение UI-валидации и `validate_project` | средняя | один источник кодов; UI только добавляет `GRAPH-*` до модели |
| Потеря EN при импорте | высокая | `text_en` отдельно, авто-EN только для пустых |
| `WarfareCapture` + Story spawn | средняя | `GRAPH-MODE-001` + режим квеста |
| Слияние глав ломает story_id | средняя | `MergeValidator` до merge, `MERGE-ID-001` |
| Регрессия байт-идентичности | низкая | не трогать `aqm/**`; отдельный тест |

### Метрики готовности

- 73/73 карточки имеют UI-место (виджет или read-only/JSON).
- 14/14 действий и 5/5 условий доступны в каждом релевантном списке.
- 3/3 сюжетных эталона проходят `import → compile → validate` без потери `model_dump`.
- 0 вызовов `dpg.set_item_pos` для панорамы; 0 самодельных зумов.
- `tests/test_warfare_regression.py` — 3/3 pass, хэши не изменены.



### Definition of Done (для всей переделки)

- [ ] Ни одно поле `aqm/core/models.py` не осталось без UI-места (карточка/список/форма) или явного read-only объяснения (например, `stay_time`, `target_seen`).
- [ ] Все 14 действий и 5 условий доступны в каждом релевантном списке.
- [ ] `build_golden_test.py`, `build_story_relay.py`, `test_custom_npc.py` импортируются, раскладываются, пересобираются без потери данных.
- [ ] Неквестовые диалоги (`task_id=None`) не попадают в `Quest.dialog_ids`.
- [ ] `Warfare` и `Story` не смешиваются; UI объясняет запрет.
- [ ] СКМ/зум работают нативно; «Сбросить вид» и «Авто-раскладка» доступны.
- [ ] `.py` содержит `SMART_/NPC_/SQUAD_/ITEM_/INFO_`, `PALETTE`, `INFO_PORTIONS`, `PROJECT_DATA`, `create_project()`.
- [ ] `tests/test_warfare_regression.py` зелёный, хэши не изменены.
- [ ] В `R2` видны `find_phrase_reward_conflicts`, `MergeValidator`, `GRAPH-*`/`XRAY-*` с переходами к узлам.


