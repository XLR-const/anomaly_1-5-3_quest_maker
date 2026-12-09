"""Совместимый реэкспорт форм Qt Studio.

Основные реализации находятся в :mod:`qt_studio.ui.widgets.forms`; модуль
сохранён для стабильного публичного импорта ``qt_studio.ui.forms``.
"""

from __future__ import annotations

from qt_studio.ui.widgets.forms import SettingsForm, StageForm, TakeForm

__all__ = ["SettingsForm", "StageForm", "TakeForm"]
