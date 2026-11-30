"""Сборка главного окна Anomaly Quest Studio (Dear PyGui).

Запуск::

    .\\venv\\Scripts\\python.exe -m desktop_app

Зоны окна 1520×900:
    * верх — меню и вкладки сюжета/квестов;
    * лево-верх — элементы графа и палитра;
    * лево-низ — поиск по БД и история;
    * центр — холст графа / карта сюжета / код;
    * право — компиляция, логи и валидация.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import dearpygui.dearpygui as dpg

from desktop_app import theme
from desktop_app.panels import (
    center_canvas,
    left_db_search,
    left_tools,
    right_compile,
    top_bar,
)
from desktop_app.project_io import (
    export_python_script,
    import_python_script,
    load_project,
    save_project,
)
from desktop_app.state import StudioState

#: Теги файловых диалогов.
DIALOG_OPEN = "dialog_open_aqmproj"
DIALOG_SAVE = "dialog_save_aqmproj"
DIALOG_IMPORT = "dialog_import_py"
DIALOG_EXPORT = "dialog_export_py"


class StudioActions:
    """Колбэки верхнего меню и кнопок компиляции."""

    def __init__(self, app: "StudioApp") -> None:
        """Привязывает действия к приложению.

        Args:
            app (StudioApp): Экземпляр приложения.
        """
        self.app = app

    def new_project(self) -> None:
        """Создаёт новый пустой проект."""
        self.app.new_project()

    def open_project(self) -> None:
        """Открывает диалог выбора ``.aqmproj``."""
        dpg.show_item(DIALOG_OPEN)

    def save_project(self) -> None:
        """Сохраняет проект в текущий файл или спрашивает путь."""
        self.app.save_project()

    def import_py(self) -> None:
        """Открывает диалог импорта Python-скрипта."""
        dpg.show_item(DIALOG_IMPORT)

    def export_py(self) -> None:
        """Открывает диалог экспорта Python-скрипта."""
        dpg.show_item(DIALOG_EXPORT)

    def exit_app(self) -> None:
        """Закрывает приложение."""
        dpg.stop_dearpygui()

    def new_quest(self) -> None:
        """Добавляет новый квест."""
        self.app.new_quest()

    def show_home(self) -> None:
        """Переключает верхнюю вкладку на карту сюжета."""
        self.app.show_home()

    def reset_layout(self) -> None:
        """Заглушка сброса расположения панелей."""
        self.app.status("Расположение панелей фиксировано в каркасе 5.1.")

    def toggle_logs(self) -> None:
        """Заглушка переключения логов."""
        self.app.status("Логи всегда доступны в правой нижней панели.")

    def validate(self) -> None:
        """Запускает валидацию проекта."""
        self.app.validate()

    def build(self) -> None:
        """Собирает весь сюжет."""
        self.app.build(current_quest=False)

    def build_current(self) -> None:
        """Собирает только активный квест."""
        self.app.build(current_quest=True)


class StudioApp:
    """Главное окно редактора и связывание панелей с состоянием."""

    def __init__(self, state: StudioState | None = None) -> None:
        """Создаёт приложение.

        Args:
            state (StudioState | None): Начальное состояние; ``None`` —
                новый проект.
        """
        self.state = state or StudioState()
        self.actions = StudioActions(self)
        self.dpi_scale = theme.get_dpi_scale()
        self.top_tags: dict[str, int] = {}
        self.left_tags: dict[str, int] = {}
        self.left_db_tags: dict[str, int] = {}
        self.center_tags: dict[str, int] = {}
        self.right_tags: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Жизненный цикл
    # ------------------------------------------------------------------

    def run(self) -> None:
        """Создаёт контекст Dear PyGui и запускает цикл отрисовки."""
        theme.enable_high_dpi_awareness()
        dpg.create_context()
        theme.setup_theme()
        self._build_ui()
        self.state.subscribe(self._on_state_changed)
        dpg.create_viewport(
            title="Anomaly Quest Studio",
            width=1520,
            height=900,
            x_pos=40,
            y_pos=30,
        )
        dpg.setup_dearpygui()
        dpg.show_viewport()
        dpg.maximize_viewport()
        dpg.set_primary_window("main_window", True)
        try:
            dpg.start_dearpygui()
        finally:
            dpg.destroy_context()

    def _build_ui(self) -> None:
        """Собирает все зоны главного окна."""
        with dpg.window(
            tag="main_window",
            label="Anomaly Quest Studio",
            no_title_bar=True,
        ):
            self.top_tags = top_bar.build(
                "main_window", self.state, self.actions
            )
            with dpg.table(
                header_row=False,
                resizable=True,
                policy=dpg.mvTable_SizingStretchProp,
                width=-1,
                height=-1,
            ):
                dpg.add_table_column(
                    init_width_or_weight=int(340 * self.dpi_scale),
                    width_fixed=True,
                )
                dpg.add_table_column(
                    init_width_or_weight=1.0, width_stretch=True
                )
                dpg.add_table_column(
                    init_width_or_weight=int(380 * self.dpi_scale),
                    width_fixed=True,
                )
                with dpg.table_row():
                    with dpg.table_cell():
                        with dpg.child_window(
                            height=int(322 * self.dpi_scale), width=-1
                        ) as left_top:
                            self.left_tags = left_tools.build(
                                left_top,
                                self.state,
                                self.actions,
                            )
                        with dpg.child_window(height=-1, width=-1) as left_bottom:
                            self.left_db_tags = left_db_search.build(
                                left_bottom,
                                self.state,
                            )
                    with dpg.table_cell() as center_cell:
                        with dpg.child_window(height=-1, width=-1) as center:
                            self.center_tags = center_canvas.build(
                                center, self.state
                            )
                    with dpg.table_cell() as right_cell:
                        self.right_tags = right_compile.build(
                            right_cell,
                            self.state,
                            self.actions,
                        )
        self._build_file_dialogs()
        self._refresh_all()

    def _build_file_dialogs(self) -> None:
        """Создаёт файловые диалоги открытия/сохранения/импорта/экспорта."""
        dialog_width = int(760 * self.dpi_scale)
        dialog_height = int(480 * self.dpi_scale)
        with dpg.file_dialog(
            tag=DIALOG_OPEN,
            label="Открыть проект .aqmproj",
            show=False,
            modal=True,
            width=dialog_width,
            height=dialog_height,
            default_filename="project.aqmproj",
            callback=self._on_open_selected,
        ):
            dpg.add_file_extension(
                ".aqmproj", color=(150, 200, 255), custom_text="Проект AQM"
            )
            dpg.add_file_extension(".*")
        with dpg.file_dialog(
            tag=DIALOG_SAVE,
            label="Сохранить проект .aqmproj",
            show=False,
            modal=True,
            width=dialog_width,
            height=dialog_height,
            default_filename="project.aqmproj",
            callback=self._on_save_selected,
        ):
            dpg.add_file_extension(
                ".aqmproj", color=(150, 200, 255), custom_text="Проект AQM"
            )
        with dpg.file_dialog(
            tag=DIALOG_IMPORT,
            label="Импорт из Python",
            show=False,
            modal=True,
            width=dialog_width,
            height=dialog_height,
            default_filename="project.py",
            callback=self._on_import_selected,
        ):
            dpg.add_file_extension(
                ".py", color=(150, 255, 180), custom_text="Python"
            )
        with dpg.file_dialog(
            tag=DIALOG_EXPORT,
            label="Экспорт в Python",
            show=False,
            modal=True,
            width=dialog_width,
            height=dialog_height,
            default_filename="project.py",
            callback=self._on_export_selected,
        ):
            dpg.add_file_extension(
                ".py", color=(150, 255, 180), custom_text="Python"
            )

    # ------------------------------------------------------------------
    # Обновление панелей
    # ------------------------------------------------------------------

    def _refresh_all(self) -> None:
        """Обновляет все зависимые от состояния панели."""
        self.state.refresh_code()
        self._refresh_dynamic()

    def _refresh_dynamic(self) -> None:
        """Обновляет код, карту, палитру, замечания и лог."""
        center_canvas.refresh_code(self.center_tags, self.state)
        center_canvas.refresh_map(self.center_tags, self.state)
        center_canvas.refresh_free_dialogs(self.center_tags, self.state)
        center_canvas.refresh_references(self.center_tags, self.state)
        center_canvas.refresh_canvas(self.center_tags, self.state)
        right_compile.refresh(self.right_tags, self.state)
        palette = self.left_tags.get("palette_container")
        if palette and dpg.does_item_exist(palette):
            left_tools.refresh_palette(palette, self.state)
        history = self.left_db_tags.get("history_container")
        if history and dpg.does_item_exist(history):
            left_db_search.refresh_history(
                history, self.state, self.left_db_tags
            )

    def _on_state_changed(self) -> None:
        """Callback подписки на изменения состояния."""
        self._refresh_dynamic()

    def _rebuild_tabs(self) -> None:
        """Пересоздаёт вкладки верхней панели после смены проекта."""
        tab_bar = self.top_tags.get("tab_bar")
        if tab_bar and dpg.does_item_exist(tab_bar):
            top_bar.refresh_tabs(tab_bar, self.state, self.actions)

    def _sync_setting_fields(self) -> None:
        """Переносит настройки проекта в поля правой панели."""
        for key, tag in (
            ("name", "setting_name"),
            ("mod_slug", "setting_mod_slug"),
            ("author", "setting_author"),
        ):
            if dpg.does_item_exist(tag):
                dpg.set_value(tag, str(self.state.settings.get(key, "")))
        output = self.right_tags.get("output_input")
        if output and dpg.does_item_exist(output):
            dpg.set_value(output, str(self.state.output_dir))

    def status(self, message: str) -> None:
        """Показывает короткий статус в панели компиляции.

        Args:
            message (str): Текст статуса.
        """
        tag = self.right_tags.get("status_text")
        if tag and dpg.does_item_exist(tag):
            dpg.set_value(tag, message)

    # ------------------------------------------------------------------
    # Действия проекта
    # ------------------------------------------------------------------

    def new_project(self) -> None:
        """Создаёт новый проект."""
        self.state.new_project()
        self._rebuild_tabs()
        self._sync_setting_fields()
        self.status("Создан новый проект.")

    def new_quest(self) -> None:
        """Добавляет новый квест и обновляет вкладки."""
        try:
            quest_id = self.state.add_quest()
        except ValueError as exc:
            self.status(str(exc))
            return
        self._rebuild_tabs()
        self.status(f"Добавлен квест '{quest_id}'.")

    def show_home(self) -> None:
        """Переключает состояние на карту сюжета."""
        self.state.active_tab = top_bar.MAP_TAB
        self._rebuild_tabs()

    def _load_document(self, path: str | Path) -> None:
        """Загружает ``.aqmproj`` в редактор.

        Args:
            path (str | Path): Путь к файлу проекта.
        """
        document = load_project(path)
        self.state.set_project(
            document.project,
            palette=document.palette,
            node_positions=document.node_positions,
            settings=document.settings,
            project_path=path,
            search_history=document.search_history,
            quest_graphs=document.quest_graphs,
            info_portions=document.info_portions,
            free_dialog_ids=document.free_dialog_ids,
            auto_en=document.auto_en,
            chapter_sources=document.chapter_sources,
            project_extra=document.extra,
        )
        self._rebuild_tabs()
        self._sync_setting_fields()
        self.status(f"Открыт проект: {path}")

    def _save_to(self, path: str | Path) -> None:
        """Сохраняет текущий проект по пути.

        Args:
            path (str | Path): Целевой файл.
        """
        target = save_project(
            path,
            self.state.project,
            palette=self.state.palette,
            node_positions=self.state.node_positions,
            settings=self.state.settings,
            search_history=self.state.search_history,
            quest_graphs=self.state.quest_graphs,
            info_portions=self.state.info_portions,
            free_dialog_ids=self.state.free_dialog_ids,
            chapter_sources=self.state.chapter_sources,
            auto_en=self.state.auto_en,
            extra=self.state.project_extra,
        )
        self.state.project_path = target
        self.status(f"Проект сохранён: {target}")

    def save_project(self) -> None:
        """Сохраняет проект без диалога или открывает диалог пути."""
        if self.state.project_path is not None:
            try:
                self._save_to(self.state.project_path)
            except OSError as exc:
                self.status(f"Ошибка сохранения: {exc}")
            return
        dpg.show_item(DIALOG_SAVE)

    def validate(self) -> None:
        """Запускает проверку проекта по кнопке."""
        issues = self.state.run_validation()
        errors = sum(1 for issue in issues if issue.severity == "error")
        warnings = sum(
            1 for issue in issues if issue.severity == "warning"
        )
        self.status(
            f"Проверка завершена: ошибок {errors}, предупреждений {warnings}."
        )

    def build(self, current_quest: bool = False) -> None:
        """Запускает сборку по кнопке.

        Args:
            current_quest (bool): Собирать только активный квест.
        """
        self.status("Сборка выполняется...")
        success = self.state.run_build(current_quest=current_quest)
        self.status(
            "Сборка завершена успешно."
            if success
            else "Сборка завершилась с ошибкой — откройте «Лог сборки»."
        )

    # ------------------------------------------------------------------
    # Callback файловых диалогов
    # ------------------------------------------------------------------

    def _on_open_selected(
        self, sender: int | str, app_data: dict[str, Any]
    ) -> None:
        """Открывает выбранный ``.aqmproj``.

        Args:
            sender (int | str): Тег диалога.
            app_data (dict[str, Any]): Данные Dear PyGui.
        """
        path = app_data.get("file_path_name")
        if not path:
            return
        try:
            self._load_document(path)
        except Exception as exc:  # noqa: BLE001 - ошибка показывается в UI
            self.status(f"Не удалось открыть проект: {exc}")

    def _on_save_selected(
        self, sender: int | str, app_data: dict[str, Any]
    ) -> None:
        """Сохраняет проект по выбранному пути.

        Args:
            sender (int | str): Тег диалога.
            app_data (dict[str, Any]): Данные Dear PyGui.
        """
        path = app_data.get("file_path_name")
        if not path:
            return
        try:
            self._save_to(path)
        except OSError as exc:
            self.status(f"Ошибка сохранения: {exc}")

    def _on_import_selected(
        self, sender: int | str, app_data: dict[str, Any]
    ) -> None:
        """Импортирует проект из ``.py``.

        Args:
            sender (int | str): Тег диалога.
            app_data (dict[str, Any]): Данные Dear PyGui.
        """
        path = app_data.get("file_path_name")
        if not path:
            return
        try:
            project = import_python_script(path)
            self.state.set_project(
                project, project_path=None, auto_layout=True
            )
            self._rebuild_tabs()
            self._sync_setting_fields()
            center_canvas.reset_view(self.state)
            self._refresh_dynamic()
            self.status(f"Импортирован проект из {path}")
        except Exception as exc:  # noqa: BLE001 - ошибка показывается в UI
            self.status(f"Ошибка импорта: {exc}")

    def _on_export_selected(
        self, sender: int | str, app_data: dict[str, Any]
    ) -> None:
        """Экспортирует проект в ``.py``.

        Args:
            sender (int | str): Тег диалога.
            app_data (dict[str, Any]): Данные Dear PyGui.
        """
        path = app_data.get("file_path_name")
        if not path:
            return
        try:
            target = export_python_script(
                self.state.project, path, self.state.palette
            )
            self.status(f"Скрипт экспортирован: {target}")
        except OSError as exc:
            self.status(f"Ошибка экспорта: {exc}")


def main() -> None:
    """Точка входа приложения."""
    StudioApp().run()


if __name__ == "__main__":
    main()
