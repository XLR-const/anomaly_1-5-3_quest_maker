"""Состояние редактора Anomaly Quest Studio.

``StudioState`` — единственный источник истины для панелей: проект, палитра,
позиции узлов, актуальный Python-код, замечания валидации и лог сборки.

Валидация и сборка **никогда** не запускаются автоматически: только методы
:meth:`StudioState.run_validation` и :meth:`StudioState.run_build`, которые
вызываются из кнопок правой панели.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from aqm import CustomNpc, CustomSquad, ModProject, ModBuilder, Quest, Stage

from desktop_app.codegen import (
    PALETTE_CATEGORIES,
    default_palette,
    generate_python_script,
    normalize_palette,
)
from desktop_app.project_io import normalize_node_positions

logger = logging.getLogger("desktop_app.state")

#: Подсказки по префиксам кодов валидатора.
_HINT_BY_PREFIX: tuple[tuple[str, str], ...] = (
    (
        "CAT-",
        "Проверьте алиас/секцию в базе данных и выберите значение из палитры.",
    ),
    (
        "GRAPH-",
        "Проверьте нумерацию этапов, ссылки next_phrases и связи quest/dialog.",
    ),
    (
        "REF-",
        "Ссылка указывает на отсутствующий объект: создайте его или исправьте ID.",
    ),
    (
        "LTX-",
        "Проверьте поля, которые попадают в tm_<mod>.ltx (этапы, награды, condlist).",
    ),
    (
        "XML-",
        "Проверьте диалоги и фразы: стартовая фраза id=0 обязательна.",
    ),
    (
        "LUA-",
        "Проверьте действия: для Lua-эффекта нужны корректные алиасы.",
    ),
)


@dataclass
class StudioIssue:
    """Одно замечание валидации, пригодное для таблицы панели.

    Attributes:
        severity (str): ``error``, ``warning`` или ``info``.
        code (str): Код проверки (например, ``GRAPH-STAGE-002``).
        target_id (str): Объект, к которому относится замечание.
        message (str): Текст замечания.
        hint (str): Короткая подсказка, как исправить.
    """

    severity: str
    code: str
    target_id: str
    message: str
    hint: str = ""

    def as_dict(self) -> dict[str, str]:
        """Возвращает замечание как словарь.

        Returns:
            dict[str, str]: Поля замечания.
        """
        return {
            "severity": self.severity,
            "code": self.code,
            "target_id": self.target_id,
            "message": self.message,
            "hint": self.hint,
        }


class _BuildLogCollector(logging.Handler):
    """Копирует сообщения логгера ``aqm`` в лог сборки редактора."""

    def __init__(self, owner: "StudioState") -> None:
        """Создаёт обработчик, привязанный к состоянию редактора.

        Args:
            owner (StudioState): Владелец лога сборки.
        """
        super().__init__(level=logging.INFO)
        self.owner = owner

    def emit(self, record: logging.LogRecord) -> None:
        """Добавляет отформатированное сообщение в ``build_log``.

        Args:
            record (logging.LogRecord): Запись логгера.
        """
        try:
            self.owner._append_log(record.getMessage())
        except Exception:  # noqa: BLE001 - лог не должен ломать сборку
            pass


def _hint_for(code: str) -> str:
    """Подбирает подсказку по коду замечания.

    Args:
        code (str): Код проверки.

    Returns:
        str: Подсказка для пользователя.
    """
    upper = str(code).upper()
    for prefix, hint in _HINT_BY_PREFIX:
        if upper.startswith(prefix):
            return hint
    return "Откройте детали замечания и исправьте данные проекта."


class StudioState:
    """Состояние визуального редактора и операции над проектом.

    Attributes:
        project (ModProject): Текущая модель проекта.
        palette (dict[str, list[dict[str, Any]]]): Палитра из четырёх
            категорий с записями ``{"id", "label", "is_custom"}``.
        search_history (list[dict[str, Any]]): Последние 25 поисков.
        node_positions (dict[str, dict[str, float]]): Координаты узлов графа.
        live_python_code (str): Актуальный сгенерированный Python-скрипт.
        issues (list[StudioIssue]): Результат последней валидации.
        build_log (str): Лог последней сборки.
        active_tab (str): Активная вкладка верхней панели.
        settings (dict[str, Any]): Настройки мода (name/mod_slug/author).
        output_dir (str): Каталог сборки.
        project_path (Path | None): Путь открытого ``.aqmproj``.
    """

    def __init__(
        self,
        project: ModProject | None = None,
        palette: dict[str, Any] | None = None,
        node_positions: dict[str, Any] | None = None,
        output_dir: str | Path = "output",
        search_history: list[dict[str, Any]] | None = None,
    ) -> None:
        """Создаёт состояние с новым или переданным проектом.

        Args:
            project (ModProject | None): Исходный проект; ``None`` — пустой
                «Новый проект».
            palette (dict[str, Any] | None): Палитра; ``None`` — из проекта.
            node_positions (dict[str, Any] | None): Позиции узлов.
            output_dir (str | Path): Каталог сборки мода.
            search_history (list[dict[str, Any]] | None): История поиска.
        """
        self.project: ModProject = project or ModProject(name="Новый проект")
        self.palette: dict[str, list[dict[str, Any]]] = (
            normalize_palette(palette)
            if palette is not None
            else default_palette(self.project)
        )
        self.search_history: list[dict[str, Any]] = [
            dict(entry)
            for entry in (search_history or [])
            if isinstance(entry, dict)
        ][:25]
        self.node_positions: dict[str, dict[str, float]] = (
            normalize_node_positions(node_positions)
        )
        self.live_python_code: str = ""
        self.issues: list[StudioIssue] = []
        self.build_log: str = ""
        self.active_tab: str = "Карта всего сюжета"
        self.active_quest: str | None = (
            next(iter(self.project.quests), None)
        )
        self.settings: dict[str, Any] = {
            "name": self.project.name,
            "mod_slug": str(
                getattr(self.project, "mod_slug", "") or ""
            ),
            "author": str(getattr(self.project, "author", "") or ""),
        }
        self.output_dir: Path = Path(output_dir)
        self.project_path: Path | None = None
        self.tab_tags: dict[str, int] = {}
        self._listeners: list[Callable[[], None]] = []
        self._build_running = False
        self.refresh_code()

    # ------------------------------------------------------------------
    # Подписка панелей
    # ------------------------------------------------------------------

    def subscribe(self, callback: Callable[[], None]) -> None:
        """Подписывает панель на изменения состояния.

        Args:
            callback (Callable[[], None]): Функция обновления панели.
        """
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[], None]) -> None:
        """Отписывает ранее добавленный callback.

        Args:
            callback (Callable[[], None]): Функция обновления панели.
        """
        if callback in self._listeners:
            self._listeners.remove(callback)

    def notify(self) -> None:
        """Уведомляет всех подписчиков о новом состоянии."""
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:  # noqa: BLE001 - панель не должна ронять UI
                logger.exception("Ошибка обновления панели редактора.")

    # ------------------------------------------------------------------
    # Код, палитра, модель
    # ------------------------------------------------------------------

    def refresh_code(self) -> str:
        """Полностью перегенерирует ``live_python_code`` и уведомляет UI.

        Returns:
            str: Актуальный Python-скрипт проекта.
        """
        self.live_python_code = generate_python_script(
            self.project, self.palette
        )
        self.notify()
        return self.live_python_code

    def set_palette(self, palette: dict[str, Any] | None) -> None:
        """Заменяет палитру и перегенерирует скрипт.

        Args:
            palette (dict[str, Any] | None): Новая палитра.
        """
        self.palette = normalize_palette(palette)
        self.refresh_code()

    def set_palette_category(
        self, category: str, values: list[Any]
    ) -> None:
        """Обновляет одну категорию палитры и перегенерирует скрипт.

        Args:
            category (str): Имя категории.
            values (list[Any]): Новые значения категории.
        """
        palette = normalize_palette(self.palette)
        palette[category] = normalize_palette({category: values})[category]
        self.palette = palette
        self.refresh_code()

    def _palette_add(
        self,
        category: str,
        item_id: str,
        label: str = "",
        is_custom: bool = False,
    ) -> bool:
        """Добавляет запись в палитру без перегенерации кода.

        Args:
            category (str): ``smarts``, ``npcs``, ``squads`` или ``items``.
            item_id (str): ID/секция/алиас записи.
            label (str): Человекочитаемое название.
            is_custom (bool): Признак кастомного объекта проекта.

        Returns:
            bool: ``True``, если запись добавлена.
        """
        if category not in PALETTE_CATEGORIES:
            return False
        identifier = str(item_id or "").strip()
        if not identifier:
            return False
        entries = self.palette.setdefault(category, [])
        if any(entry.get("id") == identifier for entry in entries):
            return False
        entries.append(
            {
                "id": identifier,
                "label": str(label or identifier).strip() or identifier,
                "is_custom": bool(is_custom),
            }
        )
        return True

    def add_to_palette(
        self,
        category: str,
        item_id: str,
        label: str = "",
        is_custom: bool = False,
    ) -> bool:
        """Добавляет уникальный элемент в палитру и обновляет код.

        Args:
            category (str): ``smarts``, ``npcs``, ``squads`` или ``items``.
            item_id (str): ID/секция/алиас записи.
            label (str): Человекочитаемое название.
            is_custom (bool): Признак кастомного объекта проекта.

        Returns:
            bool: ``True``, если запись добавлена; ``False`` при дубликате
            или неизвестной категории.
        """
        if not self._palette_add(category, item_id, label, is_custom):
            return False
        self.refresh_code()
        return True

    def remove_from_palette(self, category: str, item_id: str) -> bool:
        """Удаляет элемент из палитры и обновляет код.

        Args:
            category (str): Категория палитры.
            item_id (str): ID удаляемой записи.

        Returns:
            bool: ``True``, если запись удалена.
        """
        if category not in PALETTE_CATEGORIES:
            return False
        entries = self.palette.get(category) or []
        remaining = [
            entry
            for entry in entries
            if entry.get("id") != str(item_id)
        ]
        if len(remaining) == len(entries):
            return False
        self.palette[category] = remaining
        self.refresh_code()
        return True

    def record_search(
        self,
        query: str,
        category: str,
        item_id: str | None = None,
        item_label: str | None = None,
    ) -> None:
        """Записывает поиск в историю (последние 25 записей).

        Args:
            query (str): Поисковая строка.
            category (str): Выбранная категория.
            item_id (str | None): ID объекта, если запись привязана к БД.
            item_label (str | None): Название объекта.
        """
        self.search_history.insert(
            0,
            {
                "query": str(query or ""),
                "category": str(category or "Все"),
                "item_id": str(item_id) if item_id else None,
                "item_label": str(item_label) if item_label else None,
            },
        )
        del self.search_history[25:]
        self.notify()

    def create_custom_npc(self, npc: CustomNpc) -> None:
        """Добавляет ``CustomNpc`` в проект и палитру ``npcs``.

        Args:
            npc (CustomNpc): Валидная модель NPC.

        Raises:
            ValueError: Если NPC с таким ID уже существует.
        """
        if npc.id in self.project.npcs:
            raise ValueError(f"NPC '{npc.id}' уже существует.")
        self.project.npcs[npc.id] = npc
        self._palette_add(
            "npcs",
            npc.id,
            npc.name_ru or npc.name_en or npc.id,
            is_custom=True,
        )
        self.refresh_code()

    def create_custom_squad(self, squad: CustomSquad) -> None:
        """Добавляет ``CustomSquad`` в проект и палитру ``squads``.

        Args:
            squad (CustomSquad): Валидная модель отряда.

        Raises:
            ValueError: Если отряд с таким ID уже существует.
        """
        if squad.id in self.project.squads:
            raise ValueError(f"Отряд '{squad.id}' уже существует.")
        self.project.squads[squad.id] = squad
        self._palette_add(
            "squads",
            squad.id,
            squad.id,
            is_custom=True,
        )
        self.refresh_code()

    def set_project(
        self,
        project: ModProject,
        palette: dict[str, Any] | None = None,
        node_positions: dict[str, Any] | None = None,
        settings: dict[str, Any] | None = None,
        project_path: str | Path | None = None,
        search_history: list[dict[str, Any]] | None = None,
    ) -> None:
        """Загружает новый проект в редактор.

        Args:
            project (ModProject): Новый проект.
            palette (dict[str, Any] | None): Палитра; ``None`` — из проекта.
            node_positions (dict[str, Any] | None): Позиции узлов.
            settings (dict[str, Any] | None): Настройки мода.
            project_path (str | Path | None): Путь к ``.aqmproj``.
            search_history (list[dict[str, Any]] | None): История поиска.
        """
        self.project = project
        self.palette = (
            normalize_palette(palette)
            if palette is not None
            else default_palette(project)
        )
        self.search_history = [
            dict(entry)
            for entry in (search_history or [])
            if isinstance(entry, dict)
        ][:25]
        self.node_positions = normalize_node_positions(node_positions)
        self.settings = {
            "name": project.name,
            "mod_slug": str(getattr(project, "mod_slug", "") or ""),
            "author": str(getattr(project, "author", "") or ""),
        }
        if settings:
            self.settings.update(settings)
            self.settings["name"] = project.name
        self.active_quest = next(iter(project.quests), None)
        self.active_tab = "Карта всего сюжета"
        self.project_path = (
            Path(project_path) if project_path is not None else None
        )
        self.issues = []
        self.build_log = ""
        self.refresh_code()

    def new_project(self) -> ModProject:
        """Создаёт пустой проект и сбрасывает состояние редактора.

        Returns:
            ModProject: Новый проект.
        """
        project = ModProject(name="Новый проект")
        self.set_project(project, project_path=None)
        return project

    def set_setting(self, key: str, value: Any) -> None:
        """Меняет настройку мода.

        Для ключа ``name`` имя проекта обновляется и код перегенерируется.

        Args:
            key (str): ``name``, ``mod_slug`` или ``author``.
            value (Any): Новое значение.
        """
        self.settings[key] = value
        if key == "name":
            name = str(value).strip()
            if name:
                self.project.name = name
                self.refresh_code()

    def next_quest_id(self) -> str:
        """Возвращает первый свободный автоматический ID квеста.

        Returns:
            str: ``quest_1``, ``quest_2`` и т.д. — первый не занятый ID.
        """
        index = 1
        while f"quest_{index}" in self.project.quests:
            index += 1
        return f"quest_{index}"

    def add_quest(
        self,
        quest_id: str | None = None,
        title_ru: str | None = None,
    ) -> str:
        """Добавляет в проект новый квест с одним этапом.

        Args:
            quest_id (str | None): Желаемый ID; ``None`` — автоматический
                ``quest_N``.
            title_ru (str | None): Русское название; ``None`` или пустая
                строка — «Новый квест <id>».

        Returns:
            str: ID созданного квеста.

        Raises:
            ValueError: Если ID уже занят или пуст.
        """
        candidate = str(quest_id or "").strip() or self.next_quest_id()
        if candidate in self.project.quests:
            raise ValueError(f"Квест '{candidate}' уже существует.")
        title = str(title_ru or "").strip()
        quest = Quest(
            id=candidate,
            title_ru=title or f"Новый квест {candidate}",
            title_en=f"New quest {candidate}",
            stages={
                0: Stage(
                    id=0,
                    title_ru="Этап 1",
                    title_en="Stage 1",
                    descr_ru="Описание этапа.",
                    descr_en="Stage description.",
                )
            },
        )
        self.project.quests[candidate] = quest
        self.active_quest = candidate
        self.active_tab = candidate
        self.refresh_code()
        return candidate

    def rename_quest(
        self,
        old_id: str,
        new_id: str | None = None,
        title_ru: str | None = None,
    ) -> str:
        """Переименовывает квест: ID, русское название и все ссылки.

        Диалоги с ``task_id == old_id`` переводятся на новый ID, позиция
        узла сохраняется, вкладки и Python-код обновляются сразу.

        Args:
            old_id (str): Текущий ID квеста.
            new_id (str | None): Новый ID; ``None`` — оставить прежний.
            title_ru (str | None): Новое русское название; ``None`` —
                оставить прежнее.

        Returns:
            str: Итоговый ID квеста.

        Raises:
            ValueError: Если квест не найден, новый ID пуст или занят.
        """
        if old_id not in self.project.quests:
            raise ValueError(f"Квест '{old_id}' не найден.")
        quest = self.project.quests[old_id]
        target = str(new_id or old_id).strip()
        if not target:
            raise ValueError("ID квеста не может быть пустым.")
        if target != old_id and target in self.project.quests:
            raise ValueError(f"Квест '{target}' уже существует.")
        if title_ru is not None:
            quest.title_ru = str(title_ru).strip()
        if target != old_id:
            quest.id = target
            rebuilt: dict[str, Quest] = {}
            for key, value in self.project.quests.items():
                rebuilt[target if key == old_id else key] = value
            object.__setattr__(self.project, "quests", rebuilt)
            for dialog in self.project.dialogs.values():
                if dialog.task_id == old_id:
                    dialog.task_id = target
            positions: dict[str, dict[str, float]] = {}
            for key, position in self.node_positions.items():
                renamed = target if key == old_id else key
                positions[renamed] = position
            self.node_positions = positions
        if self.active_quest == old_id:
            self.active_quest = target
            self.active_tab = target
        self.refresh_code()
        return target

    def delete_quest(self, quest_id: str) -> list[str]:
        """Удаляет квест и связанные с ним диалоги.

        Args:
            quest_id (str): ID удаляемого квеста.

        Returns:
            list[str]: Ключи удалённых диалогов, у которых
            ``task_id == quest_id``.

        Raises:
            ValueError: Если квест не найден.
        """
        if quest_id not in self.project.quests:
            raise ValueError(f"Квест '{quest_id}' не найден.")
        del self.project.quests[quest_id]
        removed_dialogs = [
            key
            for key, dialog in self.project.dialogs.items()
            if dialog.task_id == quest_id
        ]
        for key in removed_dialogs:
            del self.project.dialogs[key]
        self.node_positions.pop(quest_id, None)
        self.node_positions.pop(f"quest:{quest_id}", None)
        if self.active_quest == quest_id:
            self.active_quest = next(iter(self.project.quests), None)
            self.active_tab = self.active_quest or "Карта всего сюжета"
        self.refresh_code()
        return removed_dialogs

    # ------------------------------------------------------------------
    # Валидация и сборка — только по кнопкам
    # ------------------------------------------------------------------

    def run_validation(self) -> list[StudioIssue]:
        """Запускает единый пайплайн валидации ядра.

        Returns:
            list[StudioIssue]: Отсортированные замечания. При внутренней
            ошибке возвращается одно замечание ``VALIDATION-FAILED``.
        """
        self.issues = []
        try:
            from aqm.validation import validate_project

            report = self._validate_with_db(validate_project)
            for issue in report.sorted():
                severity = getattr(issue.severity, "value", issue.severity)
                code = str(getattr(issue, "code", ""))
                self.issues.append(
                    StudioIssue(
                        severity=str(severity).lower(),
                        code=code,
                        target_id=str(getattr(issue, "target_id", "")),
                        message=str(getattr(issue, "message", "")),
                        hint=_hint_for(code),
                    )
                )
        except Exception as exc:  # noqa: BLE001 - показываем ошибку в UI
            logger.exception("Валидация проекта завершилась ошибкой.")
            self.issues.append(
                StudioIssue(
                    severity="error",
                    code="VALIDATION-FAILED",
                    target_id=self.project.name,
                    message=str(exc),
                    hint="Проверьте целостность проекта и повторите проверку.",
                )
            )
        self.notify()
        return self.issues

    def _validate_with_db(self, validate_project: Callable[..., Any]) -> Any:
        """Вызывает валидатор с БД, если вшитая база доступна.

        Args:
            validate_project (Callable[..., Any]): Функция валидации ядра.

        Returns:
            Any: Отчёт валидации.
        """
        from aqm import get_default_db_path

        db_path = get_default_db_path()
        if not db_path.is_file():
            return validate_project(self.project, db=None)
        from aqm.db.repository import GameDatabase

        with GameDatabase(db_path) as database:
            return validate_project(self.project, db=database)

    def run_build(self, current_quest: bool = False) -> bool:
        """Собирает мод через :class:`aqm.ModBuilder`.

        Args:
            current_quest (bool): ``True`` — собрать только активный квест
                (диалоги фильтруются по ``task_id``); ``False`` — весь сюжет.

        Returns:
            bool: ``True`` при успешной сборке.
        """
        if self._build_running:
            self._append_log("Сборка уже выполняется.")
            self.notify()
            return False
        self._build_running = True
        self.build_log = ""
        try:
            target = (
                self._current_quest_project()
                if current_quest
                else self.project
            )
            if target is None:
                return False
            self._append_log(
                "Сборка запущена: "
                + (
                    f"текущий квест '{self.active_quest}'."
                    if current_quest
                    else f"весь сюжет '{self.project.name}'."
                )
            )
            builder = ModBuilder(
                output_dir=self.output_dir,
                vanilla_root=None,
            )
            handler = _BuildLogCollector(self)
            aqm_logger = logging.getLogger("aqm")
            aqm_logger.addHandler(handler)
            try:
                success = builder.build_project(target)
            finally:
                aqm_logger.removeHandler(handler)
                builder.close()
            self._append_log(
                "Сборка завершена успешно."
                if success
                else "Сборка завершилась с ошибкой — см. лог выше."
            )
            return bool(success)
        except Exception as exc:  # noqa: BLE001 - ошибка показывается в UI
            logger.exception("Сборка проекта завершилась ошибкой.")
            self._append_log(f"Критическая ошибка сборки: {exc}")
            return False
        finally:
            self._build_running = False
            self.notify()

    def _current_quest_project(self) -> ModProject | None:
        """Возвращает копию проекта только с активным квестом.

        Returns:
            ModProject | None: Срез проекта или ``None``, если активный квест
            не выбран.
        """
        quest_id = self.active_quest
        if not quest_id or quest_id not in self.project.quests:
            self._append_log(
                "Не выбран активный квест для сборки текущего квеста."
            )
            return None
        quests = {quest_id: self.project.quests[quest_id]}
        dialogs = {
            key: dialog
            for key, dialog in self.project.dialogs.items()
            if dialog.task_id in (None, quest_id)
        }
        sliced = self.project.model_copy(deep=True)
        object.__setattr__(sliced, "quests", quests)
        object.__setattr__(sliced, "dialogs", dialogs)
        return sliced

    def _append_log(self, message: str) -> None:
        """Добавляет строку в лог сборки.

        Args:
            message (str): Текст сообщения.
        """
        self.build_log = (
            f"{self.build_log}\n{message}" if self.build_log else message
        )

    # ------------------------------------------------------------------
    # Прочее
    # ------------------------------------------------------------------

    def set_node_position(
        self, node_id: str, x: float, y: float
    ) -> None:
        """Запоминает позицию узла графа.

        Args:
            node_id (str): Идентификатор узла.
            x (float): Координата X.
            y (float): Координата Y.
        """
        self.node_positions[str(node_id)] = {"x": float(x), "y": float(y)}

    def quest_ids(self) -> list[str]:
        """Возвращает ID квестов в порядке объявления.

        Returns:
            list[str]: Список ID.
        """
        return list(self.project.quests)

    def tab_labels(self) -> list[str]:
        """Возвращает подписи верхних вкладок.

        Returns:
            list[str]: «Карта всего сюжета», квесты и «+ Новый квест».
        """
        return ["Карта всего сюжета", *self.quest_ids(), "+ Новый квест"]
