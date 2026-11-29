"""Тёмная тема Dear PyGui и кириллический системный шрифт.

Для корректного отображения русского текста (без ``???``) загружается
``segoeui.ttf`` (или ``arial.ttf``) с диапазоном ``Cyrillic``. Если ни один
системный шрифт не найден, приложение продолжает работу со шрифтом
Dear PyGui по умолчанию.
"""

from __future__ import annotations

import os
import warnings
from functools import lru_cache

import dearpygui.dearpygui as dpg

#: Кандидаты системных шрифтов Windows (проверяются по порядку).
FONT_CANDIDATES: tuple[str, ...] = (
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\tahoma.ttf",
    r"C:\Windows\Fonts\verdana.ttf",
)

#: Базовый размер шрифта до умножения на системный DPI.
BASE_FONT_SIZE = 22

#: Минимальный коэффициент DPI (125%).
MIN_DPI_SCALE = 1.25

#: Коэффициент DPI по умолчанию, если Windows API недоступен.
DEFAULT_DPI_SCALE = 1.25


@lru_cache(maxsize=1)
def get_dpi_scale() -> float:
    """Возвращает системный коэффициент DPI Windows, минимум ``1.25``.

    Используется ``user32.GetDpiForSystem() / 96.0``. На не-Windows,
    в старых сборках Windows и при любой ошибке API возвращается ``1.25``,
    чтобы интерфейс оставался крупным и читаемым.

    Returns:
        float: Коэффициент масштабирования (например, ``1.25`` или ``1.5``).
    """
    try:
        import ctypes

        scale = ctypes.windll.user32.GetDpiForSystem() / 96.0
        return max(MIN_DPI_SCALE, float(scale))
    except Exception:  # noqa: BLE001 - не-Windows или нет нужного API
        return DEFAULT_DPI_SCALE


#: Кэшированный системный коэффициент DPI текущего запуска.
DPI_SCALE = get_dpi_scale()

#: Итоговый крупный размер шрифта: ``int(22 * dpi_scale)``.
FONT_SIZE = max(1, int(BASE_FONT_SIZE * DPI_SCALE))


def enable_high_dpi_awareness() -> bool:
    """Включает Per-Monitor DPI Awareness до создания контекста Dear PyGui.

    На Windows вызывается ``shcore.SetProcessDpiAwareness(2)``, чтобы окно и
    шрифт не масштабировались системой повторно и не выглядели размытыми.
    На других ОС и при отсутствии API функция молча ничего не делает.

    Returns:
        bool: ``True``, если системный вызов выполнен успешно.
    """
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return True
    except Exception:  # noqa: BLE001 - не-Windows или старый API
        return False


def _first_existing_font() -> str | None:
    """Возвращает первый существующий файл шрифта из кандидатов.

    Returns:
        str | None: Путь к TTF или ``None``.
    """
    for candidate in FONT_CANDIDATES:
        if os.path.isfile(candidate):
            return candidate
    return None


def _build_dark_theme() -> int:
    """Создаёт тёмную тему оформления.

    Returns:
        int: Тег контейнера темы Dear PyGui.
    """
    with dpg.theme() as theme:
        with dpg.theme_component(dpg.mvAll):
            dpg.add_theme_color(
                dpg.mvThemeCol_WindowBg, (30, 32, 36), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_ChildBg, (36, 39, 44), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_PopupBg, (40, 43, 49), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_Border, (62, 66, 74), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_FrameBg, (48, 52, 59), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_FrameBgHovered,
                (60, 66, 76),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_FrameBgActive,
                (72, 80, 92),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_TitleBg, (26, 28, 32), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_TitleBgActive,
                (38, 42, 49),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_MenuBarBg, (34, 37, 42), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_Header, (54, 60, 70), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_HeaderHovered,
                (66, 74, 86),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_HeaderActive,
                (78, 88, 102),
                category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_Tab, (44, 48, 55), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_TabHovered,
                (62, 70, 82),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_TabActive,
                (58, 68, 82),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_Button, (52, 58, 67), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_ButtonHovered,
                (68, 78, 92),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_ButtonActive,
                (82, 96, 114),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_Text, (222, 226, 232), category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_CheckMark,
                (126, 176, 255),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_PlotHistogram,
                (126, 176, 255),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_ScrollbarBg,
                (30, 32, 36),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_color(
                dpg.mvThemeCol_Separator,
                (70, 76, 86),
                category=dpg.mvThemeCat_Core,
            )
            dpg.add_theme_style(
                dpg.mvStyleVar_WindowPadding, 8, 8, category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_style(
                dpg.mvStyleVar_FramePadding, 8, 5, category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_style(
                dpg.mvStyleVar_ItemSpacing, 8, 6, category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_style(
                dpg.mvStyleVar_ChildRounding, 4, category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_style(
                dpg.mvStyleVar_FrameRounding, 4, category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_style(
                dpg.mvStyleVar_TabRounding, 4, category=dpg.mvThemeCat_Core
            )
            dpg.add_theme_style(
                dpg.mvStyleVar_ScrollbarSize, 14, category=dpg.mvThemeCat_Core
            )
        with dpg.theme_component(dpg.mvTable):
            dpg.add_theme_style(
                dpg.mvStyleVar_CellPadding, 6, 4, category=dpg.mvThemeCat_Core
            )
    return theme


def setup_theme(font_size: int | None = None) -> int | None:
    """Загружает крупный кириллический шрифт и применяет тёмную тему.

    Вызывать после :func:`dearpygui.dearpygui.create_context`.

    Args:
        font_size (int | None): Размер шрифта; ``None`` — автоматически
            ``int(22 * dpi_scale)``.

    Returns:
        int | None: Тег загруженного шрифта или ``None``, если шрифт не
        найден (используется встроенный).
    """
    if font_size is None:
        font_size = max(1, int(BASE_FONT_SIZE * get_dpi_scale()))
    font_tag: int | None = None
    font_path = _first_existing_font()
    with dpg.font_registry():
        if font_path is not None:
            font_tag = dpg.add_font(font_path, font_size)
            # В Dear PyGui 2.3 диапазоны загружаются автоматически, но
            # явный hint оставлен для совместимости со стандартом проекта.
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                try:
                    dpg.add_font_range_hint(
                        dpg.mvFontRangeHint_Cyrillic, parent=font_tag
                    )
                except Exception:  # noqa: BLE001 - диапазон уже мог быть добавлен
                    pass
                try:
                    dpg.add_font_range(0x0400, 0x04FF, parent=font_tag)
                except Exception:  # noqa: BLE001 - необязательный fallback
                    pass
    if font_tag is not None:
        dpg.bind_font(font_tag)
    dpg.bind_theme(_build_dark_theme())
    return font_tag
