"""Главное окно Qt Studio: вкладки квестов, формы и живой код."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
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

from qt_studio.compiler import generate_python_code
from qt_studio.io_project import load_workspace_json, save_workspace_json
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
from qt_studio.widgets.right_panel import RightStudioPanel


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

        self.splitter.addWidget(self._build_left())
        self.splitter.addWidget(self._build_center())
        self.splitter.addWidget(self._build_right())
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)

        screen = QApplication.primaryScreen()
        width = (
            screen.availableGeometry().width() if screen is not None else 1920
        )
        self.splitter.setSizes(
            [int(width * 0.21), int(width * 0.53), int(width * 0.26)]
        )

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
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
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
        """Палитра изменилась — обновляем активные меню без пересборки формы."""
        self.hub.refresh()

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
        self._show_row(row)

    def _on_row_changed(self, row: int) -> None:
        if self._updating_list:
            return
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
        self.completion_hub = set_completion_hub(
            CompletionHub(self.workspace, self)
        )
        self.editors: list[QuestEditor] = []
        self._last_valid_tab = 0
        self._building = True
        self._handling_plus = False
        self._tabs_ready = False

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
        self._build_pages()

        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.tabBarClicked.connect(self._on_tab_clicked)
        self.workspace_edit.textChanged.connect(self._on_workspace_name_changed)
        self._building = False

        self.statusBar().showMessage("Готово. Код пересобирается автоматически.")
        self.refresh_code()

    # ------------------------------------------------------------------
    # Меню «Файл»
    # ------------------------------------------------------------------

    def _build_menu(self) -> None:
        """Создаёт верхнее меню ``Файл``."""
        file_menu = self.menuBar().addMenu("Файл")
        self.save_action = file_menu.addAction(
            "Сохранить проект (.json)..."
        )
        self.open_action = file_menu.addAction("Открыть проект (.json)...")
        self.export_action = file_menu.addAction(
            "Экспортировать скрипт (.py)..."
        )
        self.save_action.triggered.connect(self.save_project_dialog)
        self.open_action.triggered.connect(self.open_project_dialog)
        self.export_action.triggered.connect(self.export_script_dialog)

        view_menu = self.menuBar().addMenu("Вид")
        self.resources_mode_action = view_menu.addAction(
            "Ресурсы (БД + Палитра)"
        )
        self.build_mode_action = view_menu.addAction("Сборка и проверка")
        self.resources_mode_action.triggered.connect(
            self.show_resources_panel
        )
        self.build_mode_action.triggered.connect(self.show_build_panel)

    def show_resources_panel(self) -> None:
        """Переключает правую колонку в режим ресурсов."""
        panel = self.right_panel
        if panel is not None:
            panel.show_resources()

    def show_build_panel(self) -> None:
        """Переключает правую колонку в режим сборки и проверки."""
        panel = self.right_panel
        if panel is not None:
            panel.show_build()

    def save_project_dialog(self) -> None:
        """Спрашивает путь и сохраняет рабочую зону в JSON."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить проект",
            f"{self.workspace.workspace_name or 'project'}.json",
            "JSON (*.json)",
        )
        if path:
            self.save_project_to(path)

    def open_project_dialog(self) -> None:
        """Спрашивает JSON-файл и загружает рабочую зону."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть проект",
            "",
            "JSON (*.json)",
        )
        if path:
            self.open_project_from(path)

    def export_script_dialog(self) -> None:
        """Спрашивает путь и экспортирует Python-скрипт проекта."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Экспортировать скрипт",
            f"{self.workspace.workspace_name or 'project'}.py",
            "Python (*.py)",
        )
        if path:
            self.export_script_to(path)

    def save_project_to(self, path: str) -> bool:
        """Сохраняет рабочую зону по указанному пути."""
        try:
            target = save_workspace_json(self.workspace, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Сохранение", str(exc))
            return False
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
        self.statusBar().showMessage(f"Проект открыт: {path}", 5000)
        return True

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

            self.workspace = workspace
            self.workspace_edit.blockSignals(True)
            self.workspace_edit.setText(workspace.workspace_name)
            self.workspace_edit.blockSignals(False)
            self.completion_hub.set_workspace(workspace)

            self._tabs_ready = False
            for quest in workspace.quests:
                self._append_quest_page(quest)
            self.tabs.addTab("+")
            if self.stack.indexOf(self.code_page) < 0:
                self.stack.addWidget(self.code_page)
            self.tabs.addTab("Код (.py)")
            self._tabs_ready = True
            self._last_valid_tab = 0
            self.tabs.setCurrentIndex(0)
            self.stack.setCurrentIndex(0)
        finally:
            self.tabs.blockSignals(False)
            self._building = False
        self.refresh_code()

    @property
    def right_panel(self) -> RightStudioPanel | None:
        """Правая панель текущего редактора квеста."""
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
        self.stack.addWidget(self.code_page)
        self.tabs.addTab("Код (.py)")
        self._tabs_ready = True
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
        code_stack_index = self.stack.indexOf(self.code_page)
        insert_at = (
            code_stack_index if code_stack_index >= 0 else self.stack.count()
        )
        title = quest.title_ru or "Без названия"
        tab_insert_at = self.plus_index
        self.editors.append(editor)
        self.stack.insertWidget(insert_at, editor)
        if self._tabs_ready:
            self.tabs.insertTab(tab_insert_at, title)
        else:
            self.tabs.addTab(title)
        return editor

    @property
    def quest_count(self) -> int:
        return len(self.editors)

    @property
    def plus_index(self) -> int:
        return self.quest_count

    @property
    def code_index(self) -> int:
        """Индекс вкладки ``Код (.py)``."""
        return self.quest_count + 1

    def _on_tab_changed(self, index: int) -> None:
        if self._building or index < 0:
            return
        if index == self.plus_index:
            if not self._handling_plus:
                self.tabs.setCurrentIndex(self._last_valid_tab)
            return
        if index == self.code_index:
            self.stack.setCurrentIndex(self.stack.count() - 1)
            self._last_valid_tab = index
            self.refresh_code()
            return
        self.stack.setCurrentIndex(index)
        self._last_valid_tab = index

    def _on_tab_clicked(self, index: int) -> None:
        if index != self.plus_index:
            return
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
        self._last_valid_tab = new_index
        self.statusBar().showMessage(f"Создан квест «{quest.title_ru}».", 3000)
        self.refresh_code()

    def _on_quest_changed(self) -> None:
        self._sync_tab_titles()
        self.refresh_code()

    def _sync_tab_titles(self) -> None:
        for index, editor in enumerate(self.editors):
            title = editor.quest.title_ru.strip() or "Без названия"
            if index < self.tabs.count():
                self.tabs.setTabText(index, title)

    def select_code_tab(self) -> None:
        """Открывает вкладку ``Код (.py)`` (удобно для тестов)."""
        self.tabs.setCurrentIndex(self.code_index)
        self.refresh_code()

    def quest_editor(self, index: int) -> QuestEditor:
        """Возвращает редактор квеста по индексу."""
        return self.editors[index]

    # ------------------------------------------------------------------
    # Живая компиляция
    # ------------------------------------------------------------------

    def _on_workspace_name_changed(self, text: str) -> None:
        self.workspace.workspace_name = text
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
        """Закрывает SQLite-соединения правых панелей."""
        for editor in self.editors:
            panel = editor.right_panel
            if panel is not None:
                panel.close_databases()
        super().closeEvent(event)


__all__ = ["CodePage", "MainWindow", "QuestEditor"]
