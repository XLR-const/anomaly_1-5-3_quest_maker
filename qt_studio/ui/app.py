"""Главное окно Qt Studio: стартовый экран, вкладки квестов и живой код.

``MainWindow`` связывает :class:`WelcomeScreen`, ``QuestEditor`` и правую
панель ``RightStudioPanel``; :class:`BusyOverlay` показывает пошаговый
прогресс, а :class:`CodePage` — результат ``generate_python_code``.
"""

from __future__ import annotations

import inspect
from pathlib import Path

from PySide6.QtCore import QEvent, QEventLoop, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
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
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from qt_studio.core.compiler import (
    generate_python_code,
    generate_single_quest_python_code,
)
from qt_studio.core.importer import import_python_script
from qt_studio.core.io_project import (
    get_default_projects_dir,
    load_workspace_json,
    save_workspace_json,
)
from qt_studio.core.models import (
    QuestDraft,
    WorkspaceProject,
    make_default_workspace,
)
from qt_studio.core.quest_deletion import execute_cascade_delete
from qt_studio.ui.styles import BUSY_OVERLAY_STYLESHEET
from qt_studio.ui.theme import install_wheel_guard
from qt_studio.ui.widgets.build_panel import BuildPanel
from qt_studio.ui.widgets.completion import (
    CompletionHub,
    get_completion_hub,
    set_completion_hub,
)
from qt_studio.ui.widgets.forms import SettingsForm, StageForm, TakeForm
from qt_studio.ui.widgets.free_dialogs import FreeDialogsWidget
from qt_studio.ui.widgets.right_panel import RightStudioPanel
from qt_studio.ui.widgets.story_map import DeleteQuestDialog, StoryMapWidget
from qt_studio.ui.widgets.welcome_screen import (
    WelcomeScreen,
    record_recent_project,
)


class BusyOverlay(QFrame):
    """Полупрозрачный оверлей прогресса, блокирующий случайные клики."""

    _BLOCKED_EVENTS = {
        QEvent.KeyPress,
        QEvent.KeyRelease,
        QEvent.ShortcutOverride,
        QEvent.MouseButtonPress,
        QEvent.MouseButtonRelease,
        QEvent.MouseButtonDblClick,
        QEvent.MouseMove,
        QEvent.Wheel,
        QEvent.ContextMenu,
        QEvent.TabletPress,
        QEvent.TabletRelease,
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("busyOverlay")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(BUSY_OVERLAY_STYLESHEET)
        self.setFocusPolicy(Qt.StrongFocus)
        self._filter_installed = False
        self._active = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        card = QFrame(self)
        card.setObjectName("busyCard")
        card.setFixedWidth(430)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(22, 18, 22, 18)
        card_layout.setSpacing(9)
        self.title_label = QLabel("Выполняется операция...", card)
        self.title_label.setObjectName("busyTitle")
        self.title_label.setWordWrap(True)
        self.hint_label = QLabel(
            "Пожалуйста, подождите пару секунд", card
        )
        self.hint_label.setObjectName("busyHint")
        self.progress = QProgressBar(card)
        self.progress.setObjectName("busyProgress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        card_layout.addWidget(self.title_label)
        card_layout.addWidget(self.hint_label)
        card_layout.addWidget(self.progress)
        row.addWidget(card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)
        self.hide()

    def start(self, title: str) -> None:
        """Показывает оверлей с заголовком операции."""
        self.title_label.setText(title or "Выполняется операция...")
        self.hint_label.setText("Пожалуйста, подождите пару секунд")
        self.progress.setValue(0)
        self._active = True
        self.show()
        self.raise_()
        self.setFocus(Qt.OtherFocusReason)
        app = QApplication.instance()
        if app is not None and not self._filter_installed:
            app.installEventFilter(self)
            self._filter_installed = True
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

    def advance(self, value: int, subtitle: str | None = None) -> None:
        """Плавно обновляет прогресс и подпись, не пуская ввод событий."""
        self.progress.setValue(max(0, min(100, int(value))))
        if subtitle:
            self.hint_label.setText(subtitle)
        self.progress.repaint()
        self.repaint()
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

    def stop(self) -> None:
        """Скрывает оверлей и снимает глобальный фильтр событий."""
        self._active = False
        app = QApplication.instance()
        if app is not None and self._filter_installed:
            app.removeEventFilter(self)
            self._filter_installed = False
        self.hide()

    def _is_overlay_target(self, watched: object) -> bool:
        if watched is self:
            return True
        try:
            return self.isAncestorOf(watched)  # type: ignore[arg-type]
        except (TypeError, RuntimeError):
            return False

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt API)
        """Блокирует мышь и клавиатуру, пока оверлей активен."""
        if not self._active:
            return super().eventFilter(watched, event)
        if self._is_overlay_target(watched):
            return False
        if event.type() in self._BLOCKED_EVENTS:
            event.accept()
            return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        event.accept()

    def keyReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        event.accept()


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
    delete_quest_requested = Signal(str)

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

        self.delete_quest_button = QPushButton("🗑 Удалить квест", panel)
        self.delete_quest_button.setObjectName("dangerButton")
        self.delete_quest_button.setToolTip(
            "Каскадное удаление квеста и его дочерней ветки"
        )
        self.delete_quest_button.clicked.connect(
            lambda: self.delete_quest_requested.emit(self.quest.id)
        )
        layout.addWidget(self.delete_quest_button)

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

        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(central)
        self.screen_stack = QStackedWidget(central)
        root.addWidget(self.screen_stack)

        self.welcome_screen = WelcomeScreen(self.screen_stack)
        self.workspace_page = QWidget(self.screen_stack)
        workspace_layout = QVBoxLayout(self.workspace_page)
        workspace_layout.setContentsMargins(12, 10, 12, 8)
        workspace_layout.setSpacing(8)
        self.screen_stack.addWidget(self.welcome_screen)
        self.screen_stack.addWidget(self.workspace_page)
        self._build_menu()

        # Верхняя полоска рабочей зоны.
        top = QFrame(self.workspace_page)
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
            ("build", "Сборка"),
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
        workspace_layout.addWidget(top)

        # Полоска вкладок.
        self.tabs = QTabBar(self.workspace_page)
        self.tabs.setObjectName("mainTabBar")
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setMovable(False)
        self.tabs.setUsesScrollButtons(True)
        workspace_layout.addWidget(self.tabs)

        self.stack = QStackedWidget(self.workspace_page)
        self.stack.setObjectName("contentStack")
        workspace_layout.addWidget(self.stack, 1)

        self.empty_page = QWidget(self.stack)
        empty_layout = QVBoxLayout(self.empty_page)
        empty_layout.setContentsMargins(24, 24, 24, 24)
        self.empty_hint = QLabel(
            "Откройте нужный квест одинарным кликом на Карте сюжета "
            "или создайте новый (+)",
            self.empty_page,
        )
        self.empty_hint.setObjectName("mutedLabel")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_hint.setWordWrap(True)
        empty_layout.addStretch(1)
        empty_layout.addWidget(self.empty_hint)
        empty_layout.addStretch(1)

        self.code_page = CodePage(self)
        self.story_page = StoryMapWidget(self.workspace, self)
        self.free_dialogs_page = FreeDialogsWidget(self.workspace, self)
        self.build_page = BuildPanel(self.workspace, self)
        self.build_panel = self.build_page
        self.build_page.workspace_changed.connect(self._on_merge_changed)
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

        self.welcome_screen.create_project_requested.connect(
            self.create_project_from_welcome
        )
        self.welcome_screen.open_project_requested.connect(
            self.open_project_dialog
        )
        self.welcome_screen.import_project_requested.connect(
            self.import_script_dialog
        )
        self.welcome_screen.recent_project_requested.connect(
            self.open_recent_project
        )
        self.screen_stack.setCurrentIndex(0)

        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.tabBarClicked.connect(self._on_tab_clicked)
        self.workspace_edit.textChanged.connect(self._on_workspace_name_changed)
        self._building = False

        self._busy_overlay = BusyOverlay(self)
        self._busy_overlay.setGeometry(self.rect())

        self.statusBar().showMessage("Готово. Код пересобирается автоматически.")
        self.refresh_code()
        self.update_window_title()
        self.welcome_screen.refresh_recent_projects()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Растягивает оверлей прогресса на всё окно."""
        super().resizeEvent(event)
        overlay = getattr(self, "_busy_overlay", None)
        if overlay is not None:
            overlay.setGeometry(self.rect())

    def run_with_busy_overlay(self, title: str, callback):
        """Выполняет callback под оверлеем, передавая ему ``advance``."""
        overlay = getattr(self, "_busy_overlay", None)
        if overlay is None:
            return callback()
        overlay.start(title)

        def advance(value: int, subtitle: str | None = None) -> None:
            overlay.advance(value, subtitle)

        try:
            QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
            try:
                signature = inspect.signature(callback)
                takes_advance = any(
                    parameter.kind
                    in (
                        inspect.Parameter.POSITIONAL_ONLY,
                        inspect.Parameter.POSITIONAL_OR_KEYWORD,
                        inspect.Parameter.VAR_POSITIONAL,
                    )
                    for parameter in signature.parameters.values()
                )
            except (TypeError, ValueError):
                takes_advance = False
            return callback(advance) if takes_advance else callback()
        finally:
            QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
            overlay.stop()
            QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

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
        self.welcome_action = file_menu.addAction(
            "На стартовый экран (Закрыть проект)"
        )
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
        self.welcome_action.triggered.connect(self.close_project_to_welcome)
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
            "Правая панель (БД и Палитра)"
        )
        self.right_panel_action.setCheckable(True)
        self.right_panel_action.setChecked(True)
        view_menu.addSeparator()
        self.show_db_action = view_menu.addAction("Показать БД")
        self.show_palette_action = view_menu.addAction("Показать Палитру")
        self.show_build_action = view_menu.addAction("Показать Сборку")
        # Переключатели панелей скрыты: режимы переключаются кнопками
        # «БД / Палитра / Сборка» в правой колонке.
        for hidden_action in (
            self.show_db_action,
            self.show_palette_action,
            self.show_build_action,
        ):
            hidden_action.setVisible(False)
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

    @property
    def is_dirty(self) -> bool:
        """Есть ли несохранённые изменения текущего проекта."""
        return bool(getattr(self, "_is_dirty", False))

    @is_dirty.setter
    def is_dirty(self, value: bool) -> None:
        self._is_dirty = bool(value)

    def _confirm_discard_unsaved(self) -> bool:
        """Спрашивает, что делать с несохранёнными правками перед сменой.

        Возвращает ``True``, если можно продолжать (сохранено или
        пользователь отказался от правок), и ``False`` при отмене.
        """
        if not self.is_dirty:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Несохранённые изменения")
        box.setText(
            "В текущем проекте есть несохранённые изменения.\n"
            "Сохранить их перед продолжением?"
        )
        save_button = box.addButton("Сохранить", QMessageBox.AcceptRole)
        discard_button = box.addButton(
            "Не сохранять", QMessageBox.DestructiveRole
        )
        cancel_button = box.addButton("Отмена", QMessageBox.RejectRole)
        box.setDefaultButton(save_button)
        box.exec()
        clicked = box.clickedButton()
        if clicked is cancel_button or clicked is None:
            return False
        if clicked is save_button:
            return bool(self.save_project())
        self.is_dirty = False
        return True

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
        """Открывает полноэкранный раздел «Сборка»."""
        self._switch_mode("build")

    def reset_columns(self) -> None:
        """Сбрасывает пропорции колонок во всех редакторах."""
        for editor in self.editors:
            editor.reset_splitter()

    # ------------------------------------------------------------------
    # Файл: новый / сохранить / открыть
    # ------------------------------------------------------------------

    def ensure_workspace_active(self) -> None:
        """Показывает рабочую зону студии (страница 1)."""
        if self.screen_stack.currentIndex() != 1:
            self.screen_stack.setCurrentIndex(1)

    def close_project_to_welcome(self) -> bool:
        """Возвращает на стартовый экран, спрашивая о несохранённых правках."""
        if not self._confirm_discard_unsaved():
            return False
        self.is_dirty = False
        self.welcome_screen.refresh_recent_projects()
        self.screen_stack.setCurrentIndex(0)
        self.update_window_title()
        self.statusBar().showMessage("Стартовый экран.", 3000)
        return True

    def create_project_from_welcome(self) -> None:
        """Спрашивает имя проекта и открывает чистую рабочую зону."""
        if not self._confirm_discard_unsaved():
            return
        name, accepted = QInputDialog.getText(
            self,
            "Новый проект",
            "Название проекта / mod_id:",
            text="my_story_mod",
        )
        if not accepted:
            return
        self._start_new_project(name.strip() or "my_story_mod")

    def _start_new_project(self, workspace_name: str | None = None) -> None:
        workspace = (
            make_default_workspace(workspace_name)
            if workspace_name
            else make_default_workspace()
        )
        self.set_workspace(workspace)
        self.current_project_path = None
        self.build_page.set_project_path(None)
        self.is_dirty = False
        self.ensure_workspace_active()
        self.update_window_title()
        self.statusBar().showMessage("Создан новый проект.", 3000)

    def new_project(self) -> None:
        """Создаёт новую рабочую зону с одним стартовым квестом."""
        if not self._confirm_discard_unsaved():
            return
        self._start_new_project()

    def open_recent_project(self, path: str) -> bool:
        """Открывает недавний проект по клику из стартового экрана."""
        if not Path(path).is_file():
            self.welcome_screen.refresh_recent_projects()
            QMessageBox.warning(
                self,
                "Недавние проекты",
                f"Файл проекта не найден:\n{path}",
            )
            return False
        return self.open_project_from(path)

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
        self.build_page.set_project_path(self.current_project_path)
        self.is_dirty = False
        self.update_window_title()
        record_recent_project(target)
        if hasattr(self, "welcome_screen"):
            self.welcome_screen.refresh_recent_projects()
        self.statusBar().showMessage(f"Проект сохранён: {target}", 5000)
        return True

    def open_project_from(self, path: str) -> bool:
        """Загружает рабочую зону из JSON и перестраивает окно."""
        if not self._confirm_discard_unsaved():
            return False

        def load(advance) -> None:
            advance(15, "Чтение JSON проекта...")
            workspace = load_workspace_json(path)
            advance(45, "Пересборка вкладок и панелей...")
            self.set_workspace(workspace)
            advance(75, "Отрисовка карты сюжета...")
            self.story_page.refresh()
            self.refresh_code()
            advance(100, "Готово")

        try:
            self.run_with_busy_overlay(
                "Открытие проекта и сборка графа...", load
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Открытие проекта", str(exc))
            return False
        self.current_project_path = Path(path)
        self.build_page.set_project_path(self.current_project_path)
        self.is_dirty = False
        self.ensure_workspace_active()
        self.update_window_title()
        record_recent_project(path)
        self.welcome_screen.refresh_recent_projects()
        self.statusBar().showMessage(f"Проект открыт: {path}", 5000)
        return True

    # ------------------------------------------------------------------
    # Файл: импорт и экспорт .py
    # ------------------------------------------------------------------

    def _on_import_py(self, path: str | Path) -> bool:
        """Импортирует ``.py`` в рабочую зону и перестраивает живые формы."""
        if not self._confirm_discard_unsaved():
            return False

        def load(advance) -> None:
            advance(15, "Чтение и разбор .py-файла...")
            workspace = import_python_script(path)
            advance(45, "Пересборка вкладок и панелей...")
            self.set_workspace(workspace)
            advance(75, "Отрисовка карты сюжета...")
            self.story_page.refresh()
            self.refresh_code()
            advance(100, "Готово")

        try:
            self.run_with_busy_overlay("Импорт проекта из .py...", load)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Импорт", str(exc))
            return False
        self.current_project_path = None
        self.build_page.set_project_path(None)
        self.is_dirty = True
        self.ensure_workspace_active()
        self.update_window_title()
        self.statusBar().showMessage(f"Импортирован скрипт: {path}", 5000)
        return True

    def import_py_project(self, path: str | Path) -> bool:
        """Публичный алиас импорта ``.py`` (с оверлеем и проверкой правок)."""
        return self._on_import_py(path)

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
        index = self._editor_index_for_tab(self.tabs.currentIndex())
        if not 0 <= index < self.quest_count:
            index = min(
                max(self.workspace.active_quest_index, 0),
                max(self.quest_count - 1, 0),
            )
        if index < 0 or self.quest_count == 0:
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
                self.build_page,
                self.empty_page,
            ):
                self.stack.removeWidget(page)

            self.workspace = workspace
            self.workspace_edit.blockSignals(True)
            self.workspace_edit.setText(workspace.workspace_name)
            self.workspace_edit.blockSignals(False)
            self.completion_hub.set_workspace(workspace)
            self.story_page.set_workspace(workspace)
            self.free_dialogs_page.set_workspace(workspace)
            self.build_page.set_workspace(
                workspace, self.current_project_path
            )
            free_panel = getattr(self.free_dialogs_page, "right_panel", None)
            if free_panel is not None:
                free_panel.set_workspace(workspace)
                self._connect_build_panel(free_panel)

            self._tabs_ready = False
            for quest in workspace.quests:
                self._append_quest_page(quest, open_tab=False)
            self._add_plus_tab()
            for page in (
                self.story_page,
                self.free_dialogs_page,
                self.code_page,
                self.build_page,
                self.empty_page,
            ):
                self.stack.addWidget(page)
            self._tabs_ready = True
            self._last_valid_tab = -1
            if self.editors:
                editor = self.editors[0]
                row = min(
                    target_step_index,
                    max(editor.block_list.count() - 1, 0),
                )
                editor.refresh_list(select_row=row)
                self.tabs.setCurrentIndex(self._open_quest_tab(0))
                self.stack.setCurrentWidget(editor)
                self.workspace.active_quest_index = 0
                self._last_valid_tab = 0
            else:
                self._show_empty_quest_hint()
            self._mode = "quests"
            self._sync_mode_buttons()
        finally:
            self.tabs.blockSignals(False)
            self._building = False
        self.refresh_code()

    @property
    def right_panel(self) -> RightStudioPanel | None:
        """Правая панель активного режима (квест или свободный диалог)."""
        if self.stack.currentWidget() is self.free_dialogs_page:
            return self.free_dialogs_page.right_panel
        editor_index = self._editor_index_for_tab(self.tabs.currentIndex())
        if not 0 <= editor_index < len(self.editors):
            return None
        return self.editors[editor_index].right_panel

    # ------------------------------------------------------------------
    # Вкладки
    # ------------------------------------------------------------------

    def _build_pages(self) -> None:
        self._tabs_ready = False
        for quest in self.workspace.quests:
            self._append_quest_page(quest, open_tab=False)
        self._add_plus_tab()
        for page in (
            self.story_page,
            self.free_dialogs_page,
            self.code_page,
            self.build_page,
            self.empty_page,
        ):
            self.stack.addWidget(page)
        self._tabs_ready = True
        self._sync_mode_buttons()
        if self.editors:
            self.tabs.setCurrentIndex(self._open_quest_tab(0))
            self.stack.setCurrentWidget(self.editors[0])
            self._last_valid_tab = 0
        else:
            self._show_empty_quest_hint()

    def _add_plus_tab(self) -> None:
        """Добавляет завершающую вкладку ``+`` с маркером ``-1``."""
        self.tabs.addTab("+")
        self.tabs.setTabData(self.tabs.count() - 1, -1)

    def _append_quest_page(
        self, quest: QuestDraft, open_tab: bool = True
    ) -> QuestEditor:
        editor = QuestEditor(
            quest,
            self.stack,
            workspace=self.workspace,
            hub=self.completion_hub,
        )
        editor.changed.connect(self._on_quest_changed)
        editor.delete_quest_requested.connect(
            self.open_delete_quest_dialog
        )
        editor_index = len(self.editors)
        self.editors.append(editor)
        self.stack.insertWidget(editor_index, editor)
        self._connect_build_panel(editor.right_panel)
        if open_tab:
            self._open_quest_tab(editor_index)
        return editor

    def _tab_row_for_editor(self, editor_index: int) -> int:
        """Строка вкладки открытого квеста или ``-1``."""
        for row in range(self.tabs.count()):
            if self._editor_index_for_tab(row) == editor_index:
                return row
        return -1

    def _editor_index_for_tab(self, row: int) -> int:
        """Индекс редактора для строки вкладки; ``-1`` для ``+``."""
        if not 0 <= row < self.tabs.count():
            return -1
        data = self.tabs.tabData(row)
        try:
            return int(data)
        except (TypeError, ValueError):
            return -1

    def _open_quest_tab(self, editor_index: int) -> int:
        """Открывает вкладку квеста (без дублей) и возвращает её строку."""
        if not 0 <= editor_index < len(self.editors):
            return -1
        row = self._tab_row_for_editor(editor_index)
        if row < 0:
            row = max(0, self.tabs.count() - 1)
            title = self.editors[editor_index].quest.title_ru or "Без названия"
            self.tabs.insertTab(row, title)
            self.tabs.setTabData(row, editor_index)
            self._install_tab_close_button(row, editor_index)
        return row

    def _install_tab_close_button(self, row: int, editor_index: int) -> None:
        """Ставит на вкладку компактный крестик с отступом от края."""
        tab_widget = self.stack.widget(editor_index)
        button = QToolButton(self.tabs)
        button.setObjectName("tabCloseButton")
        button.setText("✕")
        button.setFixedSize(18, 18)
        button.setToolTip("Закрыть вкладку")
        button.setCursor(Qt.PointingHandCursor)
        button.setAutoRaise(True)
        button.clicked.connect(
            lambda _checked=False, widget=tab_widget: (
                self._close_tab_by_widget(widget)
            )
        )
        container = QWidget(self.tabs)
        container.setObjectName("tabCloseContainer")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(0)
        layout.addWidget(button)
        self.tabs.setTabButton(row, QTabBar.RightSide, container)

    def _close_tab_by_widget(self, tab_widget: QWidget | None) -> bool:
        """Закрывает вкладку по её виджету, не завися от текущего индекса."""
        if tab_widget is None:
            return False
        editor_index = self.stack.indexOf(tab_widget)
        if editor_index < 0:
            return False
        return self.close_quest_tab(editor_index)

    def close_quest_tab(self, editor_index: int) -> bool:
        """Закрывает вкладку квеста, не удаляя его из рабочей зоны."""
        row = self._tab_row_for_editor(editor_index)
        if row < 0:
            return False
        was_current = row == self.tabs.currentIndex()
        self.tabs.blockSignals(True)
        try:
            self.tabs.removeTab(row)
        finally:
            self.tabs.blockSignals(False)
        quest_rows = max(0, self.tabs.count() - 1)
        if quest_rows == 0:
            self._last_valid_tab = -1
            self._mode = "quests"
            self._sync_mode_buttons()
            self._show_empty_quest_hint()
            return True
        if was_current:
            target = min(row, quest_rows - 1)
            self.tabs.setCurrentIndex(target)
            self._on_tab_changed(target)
        return True

    def _show_empty_quest_hint(self) -> None:
        """Показывает подсказку, если все вкладки квестов закрыты."""
        message = (
            "Откройте нужный квест одинарным кликом на Карте сюжета "
            "или создайте новый (+)"
        )
        self.empty_hint.setText(message)
        self.stack.setCurrentWidget(self.empty_page)
        self.statusBar().showMessage(message, 7000)

    @property
    def quest_count(self) -> int:
        return len(self.editors)

    @property
    def plus_index(self) -> int:
        return max(0, self.tabs.count() - 1)

    @property
    def open_quest_tabs(self) -> list[int]:
        """Индексы редакторов, открытых в верхней полосе вкладок."""
        return [
            self._editor_index_for_tab(row)
            for row in range(self.tabs.count())
            if self._editor_index_for_tab(row) >= 0
        ]

    @property
    def open_quest_ids(self) -> list[str]:
        """ID квестов, открытых во вкладках, в порядке полосы вкладок."""
        result: list[str] = []
        for index in self.open_quest_tabs:
            if 0 <= index < len(self.editors):
                result.append(str(self.editors[index].quest.id))
        return result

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

    @property
    def build_index(self) -> int:
        """Индекс страницы ``Сборка`` в стеке."""
        return self.quest_count + 3

    def _sync_mode_buttons(self) -> None:
        """Подсвечивает системную кнопку активного режима."""
        button = self.mode_buttons.get(self._mode)
        if button is not None:
            button.setChecked(True)

    def _switch_mode(self, mode: str) -> None:
        """Переключает рабочую зону в один из системных режимов."""
        if self._building:
            return
        self.ensure_workspace_active()
        if mode == "quests":
            self._mode = "quests"
            row = self.tabs.currentIndex()
            editor_index = self._editor_index_for_tab(row)
            if editor_index < 0:
                editor_index = max(self.workspace.active_quest_index, 0)
                row = self._tab_row_for_editor(editor_index)
            if row < 0 and self.open_quest_tabs:
                row = 0
                editor_index = self._editor_index_for_tab(row)
            if 0 <= editor_index < self.quest_count and row >= 0:
                self.tabs.setCurrentIndex(row)
                self.stack.setCurrentWidget(self.editors[editor_index])
                self.workspace.active_quest_index = editor_index
                self._last_valid_tab = row
            else:
                self._show_empty_quest_hint()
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
        elif mode == "build":
            self._mode = "build"
            self.build_page.set_workspace(
                self.workspace, self.current_project_path
            )
            self.stack.setCurrentWidget(self.build_page)
        self._sync_mode_buttons()

    # ------------------------------------------------------------------
    # Сборка и вкладки квестов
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

    def _on_free_dialog_row_changed(self, row: int) -> None:
        """Выбор свободного диалога больше не связан с выборочной сборкой."""
        return

    def _on_tab_changed(self, index: int) -> None:
        if self._building or index < 0:
            return
        if index == self.plus_index:
            if (
                not self._handling_plus
                and 0 <= self._last_valid_tab < self.plus_index
            ):
                self.tabs.setCurrentIndex(self._last_valid_tab)
            return
        editor_index = self._editor_index_for_tab(index)
        if not 0 <= editor_index < self.quest_count:
            return
        self._mode = "quests"
        self._sync_mode_buttons()
        self.stack.setCurrentWidget(self.editors[editor_index])
        self.workspace.active_quest_index = editor_index
        self._last_valid_tab = index

    def _on_tab_clicked(self, index: int) -> None:
        if index != self.plus_index:
            editor_index = self._editor_index_for_tab(index)
            if 0 <= editor_index < self.quest_count:
                self._mode = "quests"
                self._sync_mode_buttons()
                self.tabs.setCurrentIndex(index)
                self.stack.setCurrentWidget(self.editors[editor_index])
                self.workspace.active_quest_index = editor_index
                self._last_valid_tab = index
            return
        self._mode = "quests"
        self._sync_mode_buttons()
        previous_row = self._last_valid_tab
        if not 0 <= previous_row < self.plus_index:
            previous_row = 0 if self.plus_index > 0 else -1
        if previous_row >= 0:
            self.tabs.setCurrentIndex(previous_row)
            previous_editor = self._editor_index_for_tab(previous_row)
            if previous_editor >= 0:
                self.stack.setCurrentWidget(self.editors[previous_editor])
        else:
            self._show_empty_quest_hint()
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
            if previous_row >= 0:
                self.tabs.setCurrentIndex(previous_row)
            return
        title = title.strip() or "Новый квест"
        quest = self.workspace.add_quest(title)
        self._append_quest_page(quest)
        new_index = self.quest_count - 1
        new_row = self._tab_row_for_editor(new_index)
        self.tabs.setCurrentIndex(new_row)
        self.stack.setCurrentWidget(self.editors[new_index])
        self.workspace.active_quest_index = new_index
        self.workspace.active_step_index = 0
        self._last_valid_tab = new_row
        self._mode = "quests"
        self._sync_mode_buttons()
        self.mark_dirty()
        self.statusBar().showMessage(f"Создан квест «{quest.title_ru}».", 3000)
        self.refresh_code()

    def _on_quest_changed(self) -> None:
        self._sync_tab_titles()
        self.mark_dirty()
        self.refresh_code()

    def open_delete_quest_dialog(self, quest_id: str) -> bool:
        """Открывает модальное окно каскадного удаления квеста."""
        quest = next(
            (
                item for item in self.workspace.quests
                if str(item.id) == str(quest_id)
            ),
            None,
        )
        if quest is None:
            return False
        dialog = DeleteQuestDialog(self.workspace, quest, self)
        accepted = dialog.exec()
        plan = dialog.plan
        cascade_ids = list(plan.cascade_quest_ids)
        dialog.deleteLater()
        if accepted != QDialog.Accepted:
            return False

        def perform(advance) -> None:
            advance(15, "Проверка плана каскадного удаления...")
            execute_cascade_delete(self.workspace, plan)
            advance(45, "Пересборка открытых вкладок...")
            self._on_quests_cascade_deleted(
                cascade_ids, progress=advance
            )
            advance(100, "Готово")

        self.run_with_busy_overlay(
            "Каскадное удаление квестов...", perform
        )
        return True

    def _on_quests_cascade_deleted(
        self, quest_ids: list, progress=None
    ) -> None:
        """Закрывает только вкладки удалённых квестов, сохраняя остальные."""
        deleted = {str(item) for item in quest_ids or []}
        current_row = self.tabs.currentIndex()
        current_id = ""
        open_ids: list[str] = []
        for row in range(self.tabs.count()):
            editor_index = self._editor_index_for_tab(row)
            if not 0 <= editor_index < len(self.editors):
                continue
            quest_id = str(self.editors[editor_index].quest.id)
            open_ids.append(quest_id)
            if row == current_row:
                current_id = quest_id

        survivors = []
        for editor in self.editors:
            if str(editor.quest.id) in deleted:
                if editor.right_panel is not None:
                    editor.right_panel.close_databases()
                self.stack.removeWidget(editor)
                editor.deleteLater()
            else:
                survivors.append(editor)
        self.editors = survivors

        self._building = True
        self.tabs.blockSignals(True)
        try:
            while self.tabs.count():
                self.tabs.removeTab(0)
            for quest_id in open_ids:
                if quest_id in deleted:
                    continue
                editor_index = next(
                    (
                        index for index, editor in enumerate(self.editors)
                        if str(editor.quest.id) == quest_id
                    ),
                    -1,
                )
                if editor_index < 0:
                    continue
                title = (
                    self.editors[editor_index].quest.title_ru.strip()
                    or "Без названия"
                )
                row = self.tabs.count()
                self.tabs.addTab(title)
                self.tabs.setTabData(row, editor_index)
                self._install_tab_close_button(row, editor_index)
            self._add_plus_tab()
        finally:
            self.tabs.blockSignals(False)
            self._building = False
        if progress is not None:
            progress(60, "Закрытие вкладок удалённых квестов...")

        surviving_ids = [
            quest_id for quest_id in open_ids if quest_id not in deleted
        ]
        if not surviving_ids:
            self._last_valid_tab = -1
            self._mode = "quests"
            self._sync_mode_buttons()
            self._show_empty_quest_hint()
        else:
            base_position = (
                open_ids.index(current_id)
                if current_id in open_ids
                else 0
            )
            target_id = min(
                surviving_ids,
                key=lambda item: abs(open_ids.index(item) - base_position),
            )
            target_index = next(
                index for index, editor in enumerate(self.editors)
                if str(editor.quest.id) == target_id
            )
            row = self._tab_row_for_editor(target_index)
            self._mode = "quests"
            self._sync_mode_buttons()
            self.tabs.setCurrentIndex(row)
            self._on_tab_changed(row)

        self._sync_tab_titles()
        self.completion_hub.refresh()
        if progress is not None:
            progress(75, "Перерисовка карты сюжета...")
        self.story_page.refresh()
        self.free_dialogs_page.refresh()
        for editor in self.editors:
            panel = editor.right_panel
            if panel is None:
                continue
            palette = getattr(panel, "palette_panel", None)
            if palette is not None:
                palette.refresh()
            db_search = getattr(panel, "db_search", None)
            if db_search is not None:
                db_search.sync_palette_buttons()
        self.mark_dirty()
        if progress is not None:
            progress(90, "Пересборка Python-кода...")
        self.refresh_code()
        self.statusBar().showMessage(
            "Каскадно удалено квестов: "
            f"{len(deleted)}. Открытые вкладки сохранены.",
            6000,
        )

    def _sync_tab_titles(self) -> None:
        for row in range(self.tabs.count()):
            editor_index = self._editor_index_for_tab(row)
            if not 0 <= editor_index < len(self.editors):
                continue
            title = (
                self.editors[editor_index].quest.title_ru.strip()
                or "Без названия"
            )
            self.tabs.setTabText(row, title)

    def select_code_tab(self) -> None:
        """Открывает страницу ``Код (.py)`` (удобно для тестов)."""
        self._switch_mode("code")

    def _open_quest_by_index(self, index: int) -> None:
        """Открывает вкладку квеста (одинарный клик по карте)."""
        if not 0 <= index < self.quest_count:
            return
        row = self._open_quest_tab(index)
        if row < 0:
            return
        self._mode = "quests"
        self._sync_mode_buttons()
        self.tabs.setCurrentIndex(row)
        self.stack.setCurrentWidget(self.editors[index])
        self.workspace.active_quest_index = index
        self._last_valid_tab = row

    def _on_free_dialogs_changed(self) -> None:
        """Свободные диалоги изменились — пересобираем код."""
        self.mark_dirty()
        self.refresh_code()

    def _on_merge_changed(self, *_args) -> None:
        """После слияния обновляем карту, диалоги и живой код."""
        self.story_page.refresh()
        self.free_dialogs_page.refresh()
        self.mark_dirty()
        self.refresh_code()

    def quest_editor(self, index: int) -> QuestEditor:
        """Возвращает редактор квеста по индексу."""
        self.ensure_workspace_active()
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
