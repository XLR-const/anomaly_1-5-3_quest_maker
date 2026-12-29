"""Совместимый реэкспорт форм Qt Studio.

Реализации находятся в :mod:`qt_studio.ui.widgets.forms`
(``SettingsForm``, ``TakeForm``, ``StageForm``); модуль сохраняет
стабильную точку импорта ``qt_studio.ui.forms``.
"""

from __future__ import annotations

from qt_studio.ui.widgets.forms import SettingsForm, StageForm, TakeForm

__all__ = ["SettingsForm", "StageForm", "TakeForm"]
