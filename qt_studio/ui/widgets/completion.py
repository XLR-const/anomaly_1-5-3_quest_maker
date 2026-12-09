"""Автодополнение полей из палитры и инфопоршней рабочей зоны.

Hub хранит актуальные значения и рассылает сигнал ``updated`` всем
подключённым ``QCompleter``. Модель перестраивается только когда popup
скрыт, поэтому ввод текста и фокус в ``QLineEdit`` не теряются.
"""

from __future__ import annotations

from typing import Iterable

from PySide6.QtCore import QEvent, QObject, QStringListModel, Qt, Signal
from PySide6.QtWidgets import QApplication, QCompleter, QLineEdit, QWidget

from qt_studio.core.models import PALETTE_CATEGORIES, WorkspaceProject

#: Служебные категории автодополнения.
CATEGORY_INFO = "info_portions"

#: Все поддерживаемые категории.
COMPLETION_CATEGORIES = (*PALETTE_CATEGORIES, CATEGORY_INFO)


def items_from_workspace(
    workspace: WorkspaceProject | None, categories: Iterable[str]
) -> list[str]:
    """Возвращает уникальные ID/имена для указанных категорий."""
    if workspace is None:
        return []
    values: list[str] = []
    for category in categories:
        if category == CATEGORY_INFO:
            source = workspace.info_portions or []
        else:
            source = [
                str(record.get("id") or "")
                for record in (workspace.palette or {}).get(category, [])
            ]
        for value in source:
            text = str(value or "").strip()
            if text and text not in values:
                values.append(text)
    return values


class _PopupWheelGuard(QObject):
    """Не даёт колесу мыши менять скрытый popup автодополнения."""

    def __init__(self, parent: QObject | None = None, on_hide=None) -> None:
        super().__init__(parent)
        self._on_hide = on_hide

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Wheel:
            widget = obj if isinstance(obj, QWidget) else None
            if widget is None or not widget.isVisible():
                event.ignore()
                return True
        elif event.type() == QEvent.Hide and self._on_hide is not None:
            self._on_hide()
        return super().eventFilter(obj, event)


class CompletionHub(QObject):
    """Общий источник значений автодополнения для всех форм."""

    updated = Signal()

    def __init__(
        self,
        workspace: WorkspaceProject | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._workspace = workspace
        self._items: dict[str, list[str]] = {
            category: [] for category in COMPLETION_CATEGORIES
        }
        self.refresh()

    @property
    def workspace(self) -> WorkspaceProject | None:
        return self._workspace

    def set_workspace(self, workspace: WorkspaceProject | None) -> None:
        """Переключает рабочую зону и пересобирает значения."""
        self._workspace = workspace
        self.refresh()

    def refresh(self) -> None:
        """Перечитывает палитру и инфопоршни, уведомляя подписчиков."""
        self._items = {
            category: items_from_workspace(self._workspace, [category])
            for category in COMPLETION_CATEGORIES
        }
        self.updated.emit()

    def items(self, categories: Iterable[str]) -> list[str]:
        """Возвращает значения для одной или нескольких категорий."""
        result: list[str] = []
        for category in categories:
            for value in self._items.get(category, []):
                if value not in result:
                    result.append(value)
        return result


_HUB: CompletionHub | None = None
_APP_ATTR = "_qt_studio_completion_hub"


def _is_alive(obj: object) -> bool:
    """Проверяет, что QObject ещё не удалён Qt."""
    try:
        from shiboken6 import isValid

        return bool(isValid(obj))
    except Exception:  # noqa: BLE001 - shiboken недоступен в не-Qt тестах
        return True


def get_completion_hub() -> CompletionHub:
    """Возвращает глобальный hub (или создаёт пустой)."""
    global _HUB
    app = QApplication.instance()
    if app is not None:
        existing = getattr(app, _APP_ATTR, None)
        if (
            existing is not None
            and _is_alive(existing)
            and isinstance(existing, CompletionHub)
        ):
            _HUB = existing
            return existing
        if existing is not None:
            setattr(app, _APP_ATTR, None)
    if _HUB is None or not _is_alive(_HUB):
        _HUB = CompletionHub()
    if app is not None:
        setattr(app, _APP_ATTR, _HUB)
    return _HUB


def set_completion_hub(hub: CompletionHub) -> CompletionHub:
    """Назначает глобальный hub автодополнения."""
    global _HUB
    _HUB = hub
    app = QApplication.instance()
    if app is not None:
        setattr(app, _APP_ATTR, hub)
    return hub


def attach_line_completer(
    edit: QLineEdit,
    categories: str | Iterable[str],
    workspace: WorkspaceProject | None = None,
    hub: CompletionHub | None = None,
) -> QCompleter | None:
    """Подключает регистронезависимый popup-completer к строке ввода."""
    if not isinstance(edit, QLineEdit):
        return None
    wanted = (categories,) if isinstance(categories, str) else tuple(categories)
    active_hub = hub or get_completion_hub()

    model = QStringListModel(edit)
    completer = QCompleter(model, edit)
    completer.setCaseSensitivity(Qt.CaseInsensitive)
    completer.setCompletionMode(QCompleter.PopupCompletion)
    try:
        completer.setFilterMode(Qt.MatchContains)
    except (AttributeError, TypeError):
        pass
    completer.setWrapAround(False)
    edit.setCompleter(completer)

    popup = completer.popup()

    def rebuild() -> None:
        try:
            if popup is not None and popup.isVisible():
                return
            if workspace is not None:
                values = items_from_workspace(workspace, wanted)
            else:
                values = active_hub.items(wanted)
            model.setStringList(sorted(dict.fromkeys(values)))
        except RuntimeError:
            # Виджет уже удалён после перезагрузки проекта.
            return

    rebuild()
    active_hub.updated.connect(rebuild)
    if popup is not None:
        guard = _PopupWheelGuard(popup, on_hide=rebuild)
        popup.installEventFilter(guard)
        popup.setProperty("qt_studio_wheel_guard", guard)

    # Держим ссылки на Python-объекты, чтобы Qt не удалил их раньше времени.
    edit._qt_studio_completer = completer  # type: ignore[attr-defined]
    edit._qt_studio_completer_rebuild = rebuild  # type: ignore[attr-defined]
    return completer


__all__ = [
    "CATEGORY_INFO",
    "COMPLETION_CATEGORIES",
    "CompletionHub",
    "attach_line_completer",
    "get_completion_hub",
    "items_from_workspace",
    "set_completion_hub",
]
