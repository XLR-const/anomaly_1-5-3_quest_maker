"""Главное окно Qt Studio: вкладки квестов, формы и живой код."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from qt_studio.compiler import (
    generate_python_code,
    generate_single_quest_python_code,
)
from qt_studio.importer import import_python_script
from qt_studio.io_project import (
    get_default_projects_dir,
    load_workspace_json,
    save_workspace_json,
)
from qt_studio.models import (
    QuestDraft,
    WorkspaceProject,
    make_default_workspace,
)
from qt_studio.theme import install_wheel_guard
from qt_studio.widgets.completion import (
    CompletionHub,
    get_completion_hub,
    set_completion_hub,
)
from qt_studio.widgets.forms import SettingsForm, StageForm, TakeForm
from qt_studio.widgets.free_dialogs import FreeDialogsWidget
from qt_studio.widgets.right_panel import RightStudioPanel
from qt_studio.widgets.story_map import StoryMapWidget


class CodePage(QWidget):
    """Вкладка ``Код (.py)`` с живым результатом компиляции."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Код (.py) — живая компиляция в ModProject", self)
        title.setObjectName("cardTitle")
        self.copy_button = QPushButton("Копировать", self)
        self.copy_button.setSizePolicy(
            QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
        )
        self.status = QLabel("", self)
        self.status.setObjectName("mutedLabel")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.status)
        header.addWidget(self.copy_button)
        layout.addLayout(header)

        self.editor = QPlainTextEdit(self)
        self.editor.setObjectName("codeEditor")
        self.editor.setReadOnly(True)
        self.editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        font = QFont("Consolas", 10)
        font.setStyleHint(QFont.Monospace)
        self.editor.setFont(font)
        layout.addWidget(self.editor, 1)

        self.copy_button.clicked.connect(self.copy_code)

    def set_code(self, code: str) -> None:
        """Обновляет код, сохраняя позицию прокрутки."""
        scroll = self.editor.verticalScrollBar().value()
        self.editor.setPlainText(code)
        self.editor.verticalScrollBar().setValue(scroll)
        self.status.setText(f"{len(code.splitlines())} строк")

    def copy_code(self) -> None:
        """Копирует весь сгенерированный скрипт в буфер обмена."""
        clipboard = QApplication.clipboard()
        clipboard.setText(self.editor.toPlainText())
        self.status.setText("Скопировано")


class QuestEditor(QWidget):
    """Три колонки редактора одного квеста."""

    changed = Signal()

    def __init__(
        self,
        quest: QuestDraft,
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
        hub: CompletionHub | None = None,
    ) -> None:
        super().__init__(parent)
        self.quest = quest
        self.workspace = workspace or WorkspaceProject(
            workspace_name="", quests=[quest]
        )
        self.hub = hub or get_completion_hub()
        self._selected_row = -1
        self._updating_list = False
        self._form: QWidget | None = None
        self._stage_form: StageForm | None = None
        self.right_panel: RightStudioPanel | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        layout.addWidget(self.splitter)

        self.left_panel = self._build_left()
        self.center_panel = self._build_center()
        self.splitter.addWidget(self.left_panel)
        self.splitter.addWidget(self.center_panel)
        self.splitter.addWidget(self._build_right())
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)

        self.reset_splitter()
        self.refresh_list(select_row=0)

    # ------------------------------------------------------------------
    # Колонки
    # ------------------------------------------------------------------

    def _build_left(self) -> QWidget:
        panel = QWidget(self)
        panel.setMinimumWidth(230)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 4, 8, 0)
        layout.setSpacing(7)

        title = QLabel("Скелет квеста", panel)
        title.setObjectName("sideTitle")
        layout.addWidget(title)

        self.block_list = QListWidget(panel)
        self.block_list.setObjectName("blockList")
        self.block_list.currentRowChanged.connect(self._on_row_changed)
        layout.addWidget(self.block_list, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(5)
        self.add_stage_button = QPushButton("+ Этап", panel)
        self.up_button = QPushButton("↑", panel)
        self.down_button = QPushButton("↓", panel)
        self.delete_button = QPushButton("Удалить", panel)
        self.delete_button.setObjectName("dangerButton")
        for widget in (
            self.add_stage_button,
            self.up_button,
            self.down_button,
            self.delete_button,
        ):
            widget.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            buttons.addWidget(widget)
        layout.addLayout(buttons)

        self.add_stage_button.clicked.connect(self.add_stage)
        self.up_button.clicked.connect(lambda: self.move_stage(-1))
        self.down_button.clicked.connect(lambda: self.move_stage(1))
        self.delete_button.clicked.connect(self.remove_stage)
        return panel

    def _build_center(self) -> QWidget:
        self.scroll = QScrollArea(self)
        self.scroll.setObjectName("centerScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setFrameShape(QFrame.NoFrame)
        return self.scroll

    def _build_right(self) -> QWidget:
        panel = RightStudioPanel(
            self.workspace, self, hub=self.hub
        )
        panel.setMinimumWidth(300)
        panel.palette_changed.connect(self._on_palette_changed)
        self.right_panel = panel
        return panel

    def _on_palette_changed(self) -> None:
        """Палитра изменилась — обновляем активные меню и свободные диалоги."""
        self.hub.refresh()
        page = getattr(self, "free_dialogs_page", None)
        if page is not None:
            page.refresh_combos()
        self.changed.emit()

    def reset_splitter(self) -> None:
        """Возвращает пропорции трёх колонок к значениям по умолчанию."""
        screen = QApplication.primaryScreen()
        width = (
            screen.availableGeometry().width() if screen is not None else 1920
        )
        self.splitter.setSizes(
            [int(width * 0.21), int(width * 0.53), int(width * 0.26)]
        )

    def set_panel_visible(self, side: str, visible: bool) -> None:
        """Показывает/скрывает левую или правую колонку."""
        if side == "left":
            self.left_panel.setVisible(visible)
        elif side == "right" and self.right_panel is not None:
            self.right_panel.setVisible(visible)

    # ------------------------------------------------------------------
    # Список блоков
    # ------------------------------------------------------------------

    def row_for_stage(self, stage_index: int) -> int:
        """Строка списка, соответствующая индексу этапа."""
        return stage_index + 2

    def stage_index_for_row(self, row: int) -> int:
        """Индекс этапа для строки списка или ``-1``."""
        return row - 2 if row >= 2 else -1

    def _row_label(self, row: int) -> str:
        if row == 0:
            return "⚙ Настройки квеста"
        if row == 1:
            return "0. Взятие квеста (до старта в КПК)"
        index = self.stage_index_for_row(row)
        if not 0 <= index < len(self.quest.stages):
            return ""
        stage = self.quest.stages[index]
        title = stage.title_ru.strip() or "Без названия"
        return f"Этап {index + 1}: {title}"

    def refresh_list(self, select_row: int | None = None) -> None:
        """Обновляет подписи скелета, не трогая форму при вводе текста."""
        row = self._selected_row if select_row is None else select_row
        self._updating_list = True
        self.block_list.clear()
        self.block_list.addItem(self._row_label(0))
        self.block_list.addItem(self._row_label(1))
        for index in range(len(self.quest.stages)):
            self.block_list.addItem(self._row_label(index + 2))
        if self.block_list.count():
            row = max(0, min(row, self.block_list.count() - 1))
            self.block_list.setCurrentRow(row)
        self._updating_list = False
        self._select_row(row)

    def _select_row(self, row: int) -> None:
        self._selected_row = row
        self.workspace.active_step_index = row
        self._show_row(row)

    def _on_row_changed(self, row: int) -> None:
        if self._updating_list:
            return
        self.workspace.active_step_index = row
        self._show_row(row)

    def _clear_center(self) -> None:
        old = self.scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self._form = None
        self._stage_form = None

    def _show_row(self, row: int) -> None:
        """Пересоздаёт центральную форму только при смене блока."""
        if row < 0 or row >= self.block_list.count():
            return
        self._clear_center()
        holder = QWidget(self.scroll)
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(10, 6, 10, 14)
        holder_layout.setSpacing(0)

        if row == 0:
            form = SettingsForm(
                self.quest, holder, workspace=self.workspace
            )
            form.changed.connect(self._on_form_changed)
            self._form = form
            holder_layout.addWidget(form)
        elif row == 1:
            form = TakeForm(self.quest, holder, workspace=self.workspace)
            form.changed.connect(self._on_form_changed)
            self._form = form
            holder_layout.addWidget(form)
        else:
            index = self.stage_index_for_row(row)
            if not 0 <= index < len(self.quest.stages):
                return
            form = StageForm(
                self.quest.stages[index],
                default_npc=self.quest.giver_npc,
                parent=holder,
                workspace=self.workspace,
            )
            form.changed.connect(self._on_form_changed)
            self._form = form
            self._stage_form = form
            holder_layout.addWidget(form)

        self.scroll.setWidget(holder)
        self.scroll.verticalScrollBar().setValue(0)
        self._update_buttons(row)

    def _update_buttons(self, row: int) -> None:
        is_stage = row >= 2
        self.up_button.setEnabled(is_stage and row > 2)
        self.down_button.setEnabled(
            is_stage and row < self.block_list.count() - 1
        )
        self.delete_button.setEnabled(is_stage and len(self.quest.stages) > 1)
        self.add_stage_button.setEnabled(True)

    def _on_form_changed(self) -> None:
        if self._selected_row >= 2:
            index = self.stage_index_for_row(self._selected_row)
            if 0 <= index < self.block_list.count():
                item = self.block_list.item(self._selected_row)
                if item is not None:
                    item.setText(self._row_label(self._selected_row))
        self.changed.emit()

    # ------------------------------------------------------------------
    # Операции с этапами
    # ------------------------------------------------------------------

    def add_stage(self) -> None:
        """Добавляет этап и открывает его форму."""
        self.quest.add_stage()
        self.refresh_list(select_row=self.row_for_stage(len(self.quest.stages) - 1))
        self.changed.emit()

    def move_stage(self, delta: int) -> None:
        """Перемещает выбранный этап вверх или вниз."""
        index = self.stage_index_for_row(self._selected_row)
        if index < 0:
            return
        new_index = self.quest.move_stage(index, delta)
        self.refresh_list(select_row=self.row_for_stage(new_index))
        self.changed.emit()

    def remove_stage(self) -> None:
        """Удаляет выбранный этап, если он не единственный."""
        index = self.stage_index_for_row(self._selected_row)
        if index < 0:
            return
        if not self.quest.remove_stage(index):
            QMessageBox.information(
                self, "Этапы", "У квеста должен остаться хотя бы один этап."
            )
            return
        new_index = min(index, len(self.quest.stages) - 1)
        self.refresh_list(select_row=self.row_for_stage(new_index))
        self.changed.emit()


class MainWindow(QMainWindow):
    """Главное окно: рабочая зона, вкладки квестов и вкладка кода."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Qt Studio — редактор квестов Anomaly 1.5.3")
        self.resize(1440, 900)
        app = QApplication.instance()
        if app is not None:
            install_wheel_guard(app)
        self.workspace = make_default_workspace()
        self.current_project_path: Path | None = None
        self.is_dirty = False
        self._updating_title = False
        self.completion_hub = set_completion_hub(
            CompletionHub(self.workspace, self)
        )
        self.editors: list[QuestEditor] = []
        self._last_valid_tab = 0
        self._building = True
        self._handling_plus = False
        self._tabs_ready = False
        self._mode = "quests"
        self._single_visit: tuple[str, int] | None = None

        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 8)
        root.setSpacing(8)
        self.setCentralWidget(central)
        self._build_menu()

        # Верхняя полоска рабочей зоны.
        top = QFrame(central)
        top.setObjectName("topBar")
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(12, 8, 12, 8)
        top_layout.setSpacing(8)
        label = QLabel("Рабочая зона / папка проекта", top)
        label.setObjectName("barLabel")
        self.workspace_edit = QLineEdit(top)
        self.workspace_edit.setObjectName("workspaceNameEdit")
        self.workspace_edit.setText(self.workspace.workspace_name)
        self.workspace_edit.setMinimumWidth(280)
        self.workspace_edit.setMaximumWidth(540)
        hint = QLabel("Состояние редактируется в памяти", top)
        hint.setObjectName("mutedLabel")
        top_layout.addWidget(label)
        top_layout.addWidget(self.workspace_edit, 1)
        top_layout.addStretch(1)
        top_layout.addWidget(hint)

        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons: dict[str, QPushButton] = {}
        for mode, text in (
            ("quests", "Квесты"),
            ("story", "Карта сюжета"),
            ("free_dialogs", "Свободные диалоги"),
            ("code", "Код (.py)"),
        ):
            button = QPushButton(text, top)
            button.setObjectName("modeButton")
            button.setCheckable(True)
            button.clicked.connect(
                lambda _checked=False, value=mode: self._switch_mode(value)
            )
            self.mode_group.addButton(button)
            self.mode_buttons[mode] = button
            top_layout.addWidget(button)
        self.quests_mode_button = self.mode_buttons["quests"]
        self.quests_mode_button.setChecked(True)
        root.addWidget(top)

        # Полоска вкладок.
        self.tabs = QTabBar(central)
        self.tabs.setObjectName("mainTabBar")
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setMovable(False)
        self.tabs.setUsesScrollButtons(True)
        root.addWidget(self.tabs)

        self.stack = QStackedWidget(central)
        self.stack.setObjectName("contentStack")
        root.addWidget(self.stack, 1)

        self.code_page = CodePage(self)
        self.story_page = StoryMapWidget(self.workspace, self)
        self.free_dialogs_page = FreeDialogsWidget(self.workspace, self)
        self.story_map = self.story_page
        self.free_dialogs = self.free_dialogs_page
        self.story_page.quest_open_requested.connect(self._open_quest_by_index)
        self.free_dialogs_page.changed.connect(self._on_free_dialogs_changed)
        self._connect_build_panel(self.free_dialogs_page.right_panel)
        dialog_list = getattr(self.free_dialogs_page, "dialog_list", None)
        if dialog_list is not None:
            dialog_list.currentRowChanged.connect(
                self._on_free_dialog_row_changed
            )
        self._build_pages()

        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.tabBarClicked.connect(self._on_tab_clicked)
        self.workspace_edit.textChanged.connect(self._on_workspace_name_changed)
        self._building = False

        self.statusBar().showMessage("Готово. Код пересобирается автоматически.")
        self.refresh_code()
        self.update_window_title()

    # ------------------------------------------------------------------
    # Меню «Файл»
    # ------------------------------------------------------------------

    def _build_menu(self) -> None:
        """Создаёт верхние меню ``Файл`` и ``Вид``."""
        file_menu = self.menuBar().addMenu("Файл")
        self.new_action = file_menu.addAction("Новый проект")
        self.new_action.setShortcut("Ctrl+N")
        self.open_action = file_menu.addAction("Открыть проект...")
        self.open_action.setShortcut("Ctrl+O")
        self.save_action = file_menu.addAction("Сохранить")
        self.save_action.setShortcut("Ctrl+S")
        self.save_as_action = file_menu.addAction("Сохранить проект как...")
        self.save_as_action.setShortcut("Ctrl+Shift+S")
        file_menu.addSeparator()
        self.import_action = file_menu.addAction("Импорт проекта из .py...")
        self.export_current_action = file_menu.addAction(
            "Экспортировать текущий квест (.py)..."
        )
        self.export_action = file_menu.addAction(
            "Экспортировать весь проект (.py)..."
        )
        self.new_action.triggered.connect(self.new_project)
        self.open_action.triggered.connect(self.open_project_dialog)
        self.save_action.triggered.connect(self.save_project)
        self.save_as_action.triggered.connect(self.save_project_as_dialog)
        self.import_action.triggered.connect(self.import_script_dialog)
        self.export_current_action.triggered.connect(
            self.export_current_quest_dialog
        )
        self.export_action.triggered.connect(self.export_script_dialog)

        view_menu = self.menuBar().addMenu("Вид")
        self.left_panel_action = view_menu.addAction(
            "Левая панель (Скелет квеста)"
        )
        self.left_panel_action.setCheckable(True)
        self.left_panel_action.setChecked(True)
        self.right_panel_action = view_menu.addAction(
            "Правая панель (Ресурсы и Сборка)"
        )
        self.right_panel_action.setCheckable(True)
        self.right_panel_action.setChecked(True)
        view_menu.addSeparator()
        self.show_db_action = view_menu.addAction("Показать БД")
        self.show_palette_action = view_menu.addAction("Показать Палитру")
        self.show_build_action = view_menu.addAction("Показать Сборку")
        self.resources_mode_action = view_menu.addAction(
            "Ресурсы (БД + Палитра)"
        )
        self.build_mode_action = view_menu.addAction("Сборка и проверка")
        view_menu.addSeparator()
        self.reset_columns_action = view_menu.addAction(
            "Сбросить пропорции колонок"
        )
        self.left_panel_action.toggled.connect(self._toggle_left_panel)
        self.right_panel_action.toggled.connect(self._toggle_right_panel)
        self.show_db_action.triggered.connect(self.show_db_panel)
        self.show_palette_action.triggered.connect(self.show_palette_panel)
        self.show_build_action.triggered.connect(self.show_build_panel)
        self.resources_mode_action.triggered.connect(
            self.show_resources_panel
        )
        self.build_mode_action.triggered.connect(self.show_build_panel)
        self.reset_columns_action.triggered.connect(self.reset_columns)

    # ------------------------------------------------------------------
    # Заголовок и «грязный» флаг
    # ------------------------------------------------------------------

    def update_window_title(self) -> None:
        """Обновляет имя файла и звёздочку несохранённых правок."""
        name = (
            self.current_project_path.name
            if self.current_project_path is not None
            else self.workspace.workspace_name or "Без имени"
        )
        star = "*" if self.is_dirty else ""
        self.setWindowTitle(
            f"Qt Studio — {name}{star} — редактор квестов Anomaly 1.5.3"
        )

    def mark_dirty(self) -> None:
        """Помечает рабочую зону как изменённую."""
        if not self.is_dirty:
            self.is_dirty = True
            self.update_window_title()

    # ------------------------------------------------------------------
    # Вид
    # ------------------------------------------------------------------

    def _toggle_left_panel(self, visible: bool) -> None:
        for editor in self.editors:
            editor.set_panel_visible("left", visible)

    def _toggle_right_panel(self, visible: bool) -> None:
        for editor in self.editors:
            editor.set_panel_visible("right", visible)

    def show_db_panel(self) -> None:
        """Переключает правую колонку на поиск по БД."""
        panel = self.right_panel
        if panel is not None:
            self.right_panel_action.setChecked(True)
            panel.show_db()

    def show_palette_panel(self) -> None:
        """Переключает правую колонку на палитру."""
        panel = self.right_panel
        if panel is not None:
            self.right_panel_action.setChecked(True)
            panel.show_palette()

    def show_resources_panel(self) -> None:
        """Переключает правую колонку в режим ресурсов."""
        self.show_db_panel()

    def show_build_panel(self) -> None:
        """Переключает правую колонку в режим сборки и проверки."""
        panel = self.right_panel
        if panel is not None:
            self.right_panel_action.setChecked(True)
            panel.show_build()

    def reset_columns(self) -> None:
        """Сбрасывает пропорции колонок во всех редакторах."""
        for editor in self.editors:
            editor.reset_splitter()

    # ------------------------------------------------------------------
    # Файл: новый / сохранить / открыть
    # ------------------------------------------------------------------

    def new_project(self) -> None:
        """Создаёт новую рабочую зону с одним стартовым квестом."""
        self.set_workspace(make_default_workspace())
        self.current_project_path = None
        self.is_dirty = False
        self.update_window_title()
        self.statusBar().showMessage("Создан новый проект.", 3000)

    def save_project(self) -> bool:
        """Сохраняет в текущий файл или вызывает «Сохранить как...»."""
        if self.current_project_path is None:
            return self.save_project_as_dialog()
        return self.save_project_to(str(self.current_project_path))

    def save_project_as_dialog(self) -> bool:
        """Спрашивает путь (по умолчанию ``qt_studio/projects``) и сохраняет."""
        directory = get_default_projects_dir()
        default = directory / f"{self.workspace.workspace_name or 'project'}.json"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить проект как",
            str(default),
            "JSON (*.json)",
        )
        if not path:
            return False
        target = Path(path)
        if target.suffix.lower() != ".json":
            target = target.with_suffix(".json")
        return self.save_project_to(str(target))

    def save_project_dialog(self) -> bool:
        """Совместимый алиас диалога «Сохранить как...»."""
        return self.save_project_as_dialog()

    def open_project_dialog(self) -> None:
        """Спрашивает JSON-файл из ``qt_studio/projects`` и загружает его."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть проект",
            str(get_default_projects_dir()),
            "JSON (*.json)",
        )
        if path:
            self.open_project_from(path)

    def save_project_to(self, path: str) -> bool:
        """Сохраняет рабочую зону по указанному пути."""
        try:
            target = save_workspace_json(self.workspace, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Сохранение", str(exc))
            return False
        self.current_project_path = Path(target)
        self.is_dirty = False
        self.update_window_title()
        self.statusBar().showMessage(f"Проект сохранён: {target}", 5000)
        return True

    def open_project_from(self, path: str) -> bool:
        """Загружает рабочую зону из JSON и перестраивает окно."""
        try:
            workspace = load_workspace_json(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Открытие проекта", str(exc))
            return False
        self.set_workspace(workspace)
        self.current_project_path = Path(path)
        self.is_dirty = False
        self.update_window_title()
        self.statusBar().showMessage(f"Проект открыт: {path}", 5000)
        return True

    # ------------------------------------------------------------------
    # Файл: импорт и экспорт .py
    # ------------------------------------------------------------------

    def _on_import_py(self, path: str | Path) -> bool:
        """Импортирует ``.py`` в рабочую зону и перестраивает живые формы."""
        try:
            workspace = import_python_script(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Импорт", str(exc))
            return False
        self.set_workspace(workspace)
        self.current_project_path = None
        self.is_dirty = True
        self.update_window_title()
        self.statusBar().showMessage(f"Импортирован скрипт: {path}", 5000)
        return True

    def import_script_dialog(self) -> None:
        """Импортирует готовый Python-скрипт в рабочую зону."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Импорт проекта из .py",
            str(get_default_projects_dir()),
            "Python (*.py)",
        )
        if path:
            self._on_import_py(path)

    def export_current_quest_dialog(self) -> None:
        """Экспортирует только активный квест в отдельный ``.py``."""
        index = self.tabs.currentIndex()
        if index < 0 or index >= self.quest_count:
            index = min(self.workspace.active_quest_index, self.quest_count - 1)
        if index < 0:
            return
        quest = self.workspace.quests[index]
        directory = get_default_projects_dir()
        default = directory / (
            f"{self.workspace.workspace_name or 'project'}_{quest.id}.py"
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Экспортировать текущий квест",
            str(default),
            "Python (*.py)",
        )
        if not path:
            return
        try:
            code = generate_single_quest_python_code(self.workspace, index)
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code, encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Экспорт квеста", str(exc))
            return
        self.statusBar().showMessage(
            f"Квест экспортирован: {target}", 5000
        )

    def export_script_dialog(self) -> None:
        """Спрашивает путь и экспортирует Python-скрипт всего проекта."""
        directory = get_default_projects_dir()
        default = directory / f"{self.workspace.workspace_name or 'project'}.py"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Экспортировать весь проект",
            str(default),
            "Python (*.py)",
        )
        if path:
            self.export_script_to(path)

    def export_script_to(self, path: str) -> bool:
        """Записывает сгенерированный Python-скрипт в файл."""
        try:
            from pathlib import Path

            target = Path(path)
            target.write_text(
                generate_python_code(self.workspace), encoding="utf-8"
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Экспорт", str(exc))
            return False
        self.statusBar().showMessage(f"Скрипт экспортирован: {target}", 5000)
        return True

    def set_workspace(self, workspace: WorkspaceProject) -> None:
        """Полностью заменяет рабочую зону и пересоздаёт вкладки квестов."""
        target_quest_index = max(workspace.active_quest_index, 0)
        target_step_index = max(workspace.active_step_index, 0)
        self._building = True
        self.tabs.blockSignals(True)
        try:
            while self.tabs.count():
                self.tabs.removeTab(0)
            for editor in list(self.editors):
                if editor.right_panel is not None:
                    editor.right_panel.close_databases()
                self.stack.removeWidget(editor)
                editor.deleteLater()
            self.editors.clear()
            for page in (
                self.story_page,
                self.free_dialogs_page,
                self.code_page,
            ):
                self.stack.removeWidget(page)

            self.workspace = workspace
            self.workspace_edit.blockSignals(True)
            self.workspace_edit.setText(workspace.workspace_name)
            self.workspace_edit.blockSignals(False)
            self.completion_hub.set_workspace(workspace)
            self.story_page.set_workspace(workspace)
            self.free_dialogs_page.set_workspace(workspace)
            free_panel = getattr(self.free_dialogs_page, "right_panel", None)
            if free_panel is not None:
                free_panel.set_workspace(workspace)
                self._connect_build_panel(free_panel)

            self._tabs_ready = False
            for quest in workspace.quests:
                self._append_quest_page(quest)
            self.tabs.addTab("+")
            for page in (
                self.story_page,
                self.free_dialogs_page,
                self.code_page,
            ):
                self.stack.addWidget(page)
            self._tabs_ready = True
            quest_index = min(
                target_quest_index,
                max(len(self.editors) - 1, 0),
            )
            row = target_step_index
            if self.editors:
                editor = self.editors[quest_index]
                row = min(row, max(editor.block_list.count() - 1, 0))
                editor.refresh_list(select_row=row)
            self._last_valid_tab = quest_index
            self._mode = "quests"
            self._sync_mode_buttons()
            self.tabs.setCurrentIndex(quest_index)
            self.stack.setCurrentIndex(quest_index)
        finally:
            self.tabs.blockSignals(False)
            self._building = False
        self._remember_single_visit("quest", quest_index)
        self.refresh_code()

    @property
    def right_panel(self) -> RightStudioPanel | None:
        """Правая панель активного режима (квест или свободный диалог)."""
        if self.stack.currentWidget() is self.free_dialogs_page:
            return self.free_dialogs_page.right_panel
        if not self.editors:
            return None
        index = min(max(self.tabs.currentIndex(), 0), len(self.editors) - 1)
        return self.editors[index].right_panel

    # ------------------------------------------------------------------
    # Вкладки
    # ------------------------------------------------------------------

    def _build_pages(self) -> None:
        for quest in self.workspace.quests:
            self._append_quest_page(quest)
        self.tabs.addTab("+")
        for page in (
            self.story_page,
            self.free_dialogs_page,
            self.code_page,
        ):
            self.stack.addWidget(page)
        self._tabs_ready = True
        self._sync_mode_buttons()
        self.tabs.setCurrentIndex(0)
        self.stack.setCurrentIndex(0)

    def _append_quest_page(self, quest: QuestDraft) -> QuestEditor:
        editor = QuestEditor(
            quest,
            self.stack,
            workspace=self.workspace,
            hub=self.completion_hub,
        )
        editor.changed.connect(self._on_quest_changed)
        title = quest.title_ru or "Без названия"
        insert_at = len(self.editors)
        tab_insert_at = insert_at
        self.editors.append(editor)
        self.stack.insertWidget(insert_at, editor)
        if self._tabs_ready:
            self.tabs.insertTab(tab_insert_at, title)
        else:
            self.tabs.addTab(title)
        self._connect_build_panel(editor.right_panel)
        return editor

    @property
    def quest_count(self) -> int:
        return len(self.editors)

    @property
    def plus_index(self) -> int:
        return self.quest_count

    @property
    def story_index(self) -> int:
        """Индекс страницы ``Карта сюжета`` в стеке."""
        return self.quest_count

    @property
    def free_dialogs_index(self) -> int:
        """Индекс страницы ``Свободные диалоги`` в стеке."""
        return self.quest_count + 1

    @property
    def merge_index(self) -> int:
        """Совместимый псевдоним: слияние теперь внутри вкладки «Сборка»."""
        return self.code_index

    @property
    def code_index(self) -> int:
        """Индекс страницы ``Код (.py)`` в стеке."""
        return self.quest_count + 2

    def _sync_mode_buttons(self) -> None:
        """Подсвечивает системную кнопку активного режима."""
        button = self.mode_buttons.get(self._mode)
        if button is not None:
            button.setChecked(True)

    def _switch_mode(self, mode: str) -> None:
        """Переключает рабочую зону в один из системных режимов."""
        if self._building:
            return
        if mode == "quests":
            self._mode = "quests"
            index = self.tabs.currentIndex()
            if not 0 <= index < self.quest_count:
                index = min(
                    max(self.workspace.active_quest_index, 0),
                    max(self.quest_count - 1, 0),
                )
                self.tabs.setCurrentIndex(index)
            self.stack.setCurrentIndex(index)
            self.workspace.active_quest_index = index
            self._last_valid_tab = index
            self._remember_single_visit("quest", index)
        elif mode == "story":
            self._mode = "story"
            self.story_page.refresh()
            self.stack.setCurrentWidget(self.story_page)
        elif mode == "free_dialogs":
            self._mode = "free_dialogs"
            self.free_dialogs_page.refresh()
            self.stack.setCurrentWidget(self.free_dialogs_page)
            dialog_list = getattr(self.free_dialogs_page, "dialog_list", None)
            if dialog_list is not None:
                self._on_free_dialog_row_changed(dialog_list.currentRow())
        elif mode == "code":
            self._mode = "code"
            self.stack.setCurrentWidget(self.code_page)
            self.refresh_code()
        self._sync_mode_buttons()

    # ------------------------------------------------------------------
    # Выборочная сборка: последний посещённый элемент
    # ------------------------------------------------------------------

    def _connect_build_panel(self, panel: RightStudioPanel | None) -> None:
        """Связывает встроенное слияние панели с окном."""
        if panel is None:
            return
        build_panel = getattr(panel, "build_panel", None)
        if build_panel is None:
            return
        if getattr(build_panel, "_studio_window_wired", False):
            return
        try:
            build_panel.workspace_changed.connect(self._on_merge_changed)
        except (RuntimeError, TypeError):
            return
        build_panel._studio_window_wired = True

    def _all_build_panels(self) -> list:
        """Все панели «Сборка» активных колонок."""
        panels = []
        for editor in self.editors:
            right = editor.right_panel
            if right is not None:
                panels.append(right.build_panel)
        free_panel = getattr(self.free_dialogs_page, "right_panel", None)
        if free_panel is not None:
            panels.append(free_panel.build_panel)
        return panels

    def _remember_single_visit(self, kind: str, index: int) -> None:
        """Запоминает последний квест/СД и синхронизирует все панели."""
        if index < 0:
            return
        self._single_visit = (kind, index)
        for build_panel in self._all_build_panels():
            build_panel.set_selected_item(kind, index)

    def _on_free_dialog_row_changed(self, row: int) -> None:
        """Выбор свободного диалога в списке становится последним визитом."""
        if 0 <= row < len(self.workspace.free_dialogs or []):
            self._remember_single_visit("free_dialog", row)

    def _on_tab_changed(self, index: int) -> None:
        if self._building or index < 0:
            return
        if index == self.plus_index:
            if not self._handling_plus:
                self.tabs.setCurrentIndex(self._last_valid_tab)
            return
        if not 0 <= index < self.quest_count:
            return
        self._mode = "quests"
        self._sync_mode_buttons()
        self.stack.setCurrentIndex(index)
        self.workspace.active_quest_index = index
        self._last_valid_tab = index
        self._remember_single_visit("quest", index)

    def _on_tab_clicked(self, index: int) -> None:
        if index != self.plus_index:
            if 0 <= index < self.quest_count:
                self._mode = "quests"
                self._sync_mode_buttons()
                self.tabs.setCurrentIndex(index)
                self.stack.setCurrentIndex(index)
                self.workspace.active_quest_index = index
                self._last_valid_tab = index
                self._remember_single_visit("quest", index)
            return
        self._mode = "quests"
        self._sync_mode_buttons()
        quest_index = min(
            max(self._last_valid_tab, 0), max(self.quest_count - 1, 0)
        )
        self.tabs.setCurrentIndex(quest_index)
        self.stack.setCurrentIndex(quest_index)
        self._handling_plus = True
        try:
            title, accepted = QInputDialog.getText(
                self,
                "Новый квест",
                "Название квеста:",
                text="Новый квест",
            )
        finally:
            self._handling_plus = False
        if not accepted:
            self.tabs.setCurrentIndex(self._last_valid_tab)
            return
        title = title.strip() or "Новый квест"
        quest = self.workspace.add_quest(title)
        self._append_quest_page(quest)
        new_index = self.quest_count - 1
        self.tabs.setCurrentIndex(new_index)
        self.stack.setCurrentIndex(new_index)
        self.workspace.active_quest_index = new_index
        self.workspace.active_step_index = 0
        self._last_valid_tab = new_index
        self._mode = "quests"
        self._sync_mode_buttons()
        self._remember_single_visit("quest", new_index)
        self.mark_dirty()
        self.statusBar().showMessage(f"Создан квест «{quest.title_ru}».", 3000)
        self.refresh_code()

    def _on_quest_changed(self) -> None:
        self._sync_tab_titles()
        self.mark_dirty()
        self.refresh_code()

    def _sync_tab_titles(self) -> None:
        for index, editor in enumerate(self.editors):
            title = editor.quest.title_ru.strip() or "Без названия"
            if index < self.tabs.count():
                self.tabs.setTabText(index, title)

    def select_code_tab(self) -> None:
        """Открывает страницу ``Код (.py)`` (удобно для тестов)."""
        self._switch_mode("code")

    def _open_quest_by_index(self, index: int) -> None:
        """Открывает квест на редактирование (двойной клик по карте)."""
        if not 0 <= index < self.quest_count:
            return
        self._mode = "quests"
        self._sync_mode_buttons()
        self.tabs.setCurrentIndex(index)
        self.stack.setCurrentIndex(index)
        self.workspace.active_quest_index = index
        self._last_valid_tab = index
        self._remember_single_visit("quest", index)

    def _on_free_dialogs_changed(self) -> None:
        """Свободные диалоги изменились — пересобираем код."""
        self._refresh_single_lists()
        self.mark_dirty()
        self.refresh_code()

    def _refresh_single_lists(self) -> None:
        """Обновляет выпадающие списки выборочной сборки во всех панелях."""
        for build_panel in self._all_build_panels():
            build_panel.refresh_single_items()

    def _on_merge_changed(self, *_args) -> None:
        """После слияния обновляем карту, диалоги и живой код."""
        self.story_page.refresh()
        self.free_dialogs_page.refresh()
        self._refresh_single_lists()
        self.mark_dirty()
        self.refresh_code()

    def quest_editor(self, index: int) -> QuestEditor:
        """Возвращает редактор квеста по индексу."""
        return self.editors[index]

    # ------------------------------------------------------------------
    # Живая компиляция
    # ------------------------------------------------------------------

    def _on_workspace_name_changed(self, text: str) -> None:
        self.workspace.workspace_name = text
        self.mark_dirty()
        self.refresh_code()

    def refresh_code(self) -> None:
        """Пересобирает Python-код из текущего состояния рабочей зоны."""
        try:
            code = generate_python_code(self.workspace)
        except Exception as exc:  # noqa: BLE001 - UI не должен падать
            code = (
                "# Qt Studio: не удалось собрать проект\n"
                f"# {type(exc).__name__}: {exc}\n"
            )
            self.statusBar().showMessage(
                f"Ошибка компиляции: {exc}", 5000
            )
        self.code_page.set_code(code)

    def closeEvent(self, event) -> None:
        """Спрашивает о несохранённых правках и закрывает БД панелей."""
        if self.is_dirty and self.isVisible():
            answer = QMessageBox.question(
                self,
                "Несохранённые изменения",
                "Закрыть проект без сохранения изменений?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
        for editor in self.editors:
            panel = editor.right_panel
            if panel is not None:
                panel.close_databases()
        free_panel = self.free_dialogs_page.right_panel
        if free_panel is not None:
            free_panel.close_databases()
        super().closeEvent(event)


__all__ = ["CodePage", "MainWindow", "QuestEditor"]
