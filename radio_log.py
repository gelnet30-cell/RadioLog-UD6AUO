#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Радиолюбительский Журнал UD6AUO — журнал проведённых QSO с графическим интерфейсом.

Возможности:
  * учёт связей: дата/время UTC, позывной, диапазон, частота, мода, RST,
    имя, QTH, QTH-локатор, страна, оператор, комментарий;
  * автозаполнение данных о корреспонденте по позывному: официальный
    XML API QRZ.RU, открытая страница QRZ.RU, HamQTH и проверка на
    HamLog.online;
  * хранение в базе SQLite (файл radio_log.db рядом с программой);
  * поиск и фильтры по позывному, диапазону, моде и датам;
  * сортировка по любому столбцу, панель подробностей;
  * статистика по диапазонам, модам, странам и годам;
  * импорт/экспорт ADIF, экспорт CSV для Excel;
  * календарь контестов QRZ.RU и ссылки на профильные сайты;
  * демонстрационные данные для быстрого знакомства.

Запуск:
    python radio_log.py
    python radio_log.py --db "D:\\logs\\my_log.db"

Требуется Python 3.9+ с Tkinter (входит в стандартную сборку для Windows).
"""

from __future__ import annotations

import argparse
import base64
import csv
import ctypes
import hashlib
import hmac
import html
import json
import math
import os
import queue
import re
import select
import secrets
import socket
import sqlite3
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
import zlib
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta, timezone
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from auto_update import (
    can_write_dir,
    current_exe_path,
    download_update,
    run_updater,
    spawn_updater,
    write_job,
)
from i18n import KEYS, LANGUAGES, get_language, set_language, tr, tr_reverse

try:  # pyserial нужен только для связи с трансивером по CAT
    import serial
    from serial.tools import list_ports
except Exception:  # noqa: BLE001 - без pyserial журнал работает как раньше
    serial = None
    list_ports = None

APP_NAME = "Радиолюбительский Журнал UD6AUO"
APP_ID = "UD6AUO"
APP_VERSION = "2.21.4"
DB_FILENAME = "radio_log.db"
BACKUP_KEEP = 10
ALL = "Все"

# Проверка обновлений через публичную папку Яндекс.Диска.
UPDATE_MANIFEST_NAME = "version.json"
UPDATE_DEFAULT_FILE = "UD6AUO.exe"
UPDATE_PUBLIC_PREFIXES = (
    "https://disk.yandex.ru/d/",
    "https://yadi.sk/d/",
)
YANDEX_PUBLIC_API = "https://cloud-api.yandex.net/v1/disk/public/resources"
DEFAULT_UPDATE_URL = "https://disk.yandex.ru/d/_m8COmF1I2e2rA"

# Календарь соревнований QRZ.RU: страница и лента iCalendar.
QRZ_CONTEST_URL = "https://www.qrz.ru/contest/"
QRZ_CONTEST_ICS_URL = "https://www.qrz.ru/contest/qrz-contest.ics"

# В нелатинской раскладке Tk присылает для Ctrl+клавиша keysym «??»,
# поэтому стандартные сочетания не срабатывают. Определяем их по
# Windows virtual-key code (event.keycode), а не по символу.
CTRL_CLIPBOARD_ACTIONS = {
    65: "<<SelectAll>>",  # A
    67: "<<Copy>>",       # C
    86: "<<Paste>>",      # V
    88: "<<Cut>>",        # X
}


def is_latin_keysym(keysym: str) -> bool:
    """True для обычной латинской буквы: тогда работают штатные привязки Tk."""
    return len(keysym or "") == 1 and keysym.isascii() and keysym.isalpha()

# Оформление. Ключ словаря - идентификатор темы.
THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#1f2124",
        "panel": "#26282c",
        "field": "#2d3035",
        "field_border": "#3a3e44",
        "fg": "#e4e6e8",
        "muted": "#9aa1a9",
        "accent": "#6cb6ff",
        "error": "#ff7b72",
        "select_bg": "#35597f",
        "select_fg": "#ffffff",
        "row_bg": "#212327",
        "row_alt": "#272a2e",
        "heading_bg": "#2b2e33",
        "heading_fg": "#cfd3d8",
        "button_bg": "#31343a",
        "button_active": "#3b3f46",
        "button_pressed": "#2a2d32",
        "border": "#3a3e44",
        "menu_bg": "#26282c",
        "trough": "#191b1e",
        "accent_button": "#2f6fb5",
        "accent_button_active": "#3a7fc9",
    },
    "light": {
        "bg": "#f2f3f5",
        "panel": "#f7f8fa",
        "field": "#ffffff",
        "field_border": "#c9ced6",
        "fg": "#1f2328",
        "muted": "#6b7280",
        "accent": "#0b5cad",
        "error": "#c62828",
        "select_bg": "#cfe2f7",
        "select_fg": "#10233a",
        "row_bg": "#ffffff",
        "row_alt": "#f2f5f9",
        "heading_bg": "#e6e9ee",
        "heading_fg": "#374151",
        "button_bg": "#e4e7eb",
        "button_active": "#d6dbe2",
        "button_pressed": "#c8ced7",
        "border": "#c9ced6",
        "menu_bg": "#f7f8fa",
        "trough": "#dde1e6",
        "accent_button": "#2f6fb5",
        "accent_button_active": "#3a7fc9",
    },
    "classic": {
        "bg": "#f0f0f0",
        "panel": "#f0f0f0",
        "field": "#ffffff",
        "field_border": "#a0a0a0",
        "fg": "#000000",
        "muted": "#6b7280",
        "accent": "#0b5cad",
        "error": "#c62828",
        "select_bg": "#0078d7",
        "select_fg": "#ffffff",
        "row_bg": "#ffffff",
        "row_alt": "#f2f5f9",
        "heading_bg": "#f0f0f0",
        "heading_fg": "#000000",
        "button_bg": "#f0f0f0",
        "button_active": "#e5e5e5",
        "button_pressed": "#d9d9d9",
        "border": "#a0a0a0",
        "menu_bg": "#f0f0f0",
        "trough": "#f0f0f0",
        "accent_button": "#2f6fb5",
        "accent_button_active": "#3a7fc9",
    },
    "nord": {
        "bg": "#2e3440",
        "panel": "#3b4252",
        "field": "#3b4252",
        "field_border": "#4c566a",
        "fg": "#eceff4",
        "muted": "#a3abb8",
        "accent": "#88c0d0",
        "error": "#bf616a",
        "select_bg": "#5e81ac",
        "select_fg": "#eceff4",
        "row_bg": "#2e3440",
        "row_alt": "#353c48",
        "heading_bg": "#3b4252",
        "heading_fg": "#e5e9f0",
        "button_bg": "#434c5e",
        "button_active": "#4c566a",
        "button_pressed": "#3b4252",
        "border": "#4c566a",
        "menu_bg": "#3b4252",
        "trough": "#272c36",
        "accent_button": "#5e81ac",
        "accent_button_active": "#6f93bd",
    },
    "dracula": {
        "bg": "#282a36",
        "panel": "#21222c",
        "field": "#343746",
        "field_border": "#44475a",
        "fg": "#f8f8f2",
        "muted": "#9aa0b5",
        "accent": "#bd93f9",
        "error": "#ff5555",
        "select_bg": "#6272a4",
        "select_fg": "#f8f8f2",
        "row_bg": "#282a36",
        "row_alt": "#30323f",
        "heading_bg": "#343746",
        "heading_fg": "#f8f8f2",
        "button_bg": "#44475a",
        "button_active": "#52566b",
        "button_pressed": "#3a3d4d",
        "border": "#44475a",
        "menu_bg": "#21222c",
        "trough": "#1e1f29",
        "accent_button": "#6272a4",
        "accent_button_active": "#7285b7",
    },
    "gruvbox": {
        "bg": "#282828",
        "panel": "#32302f",
        "field": "#3c3836",
        "field_border": "#504945",
        "fg": "#ebdbb2",
        "muted": "#a89984",
        "accent": "#fabd2f",
        "error": "#fb4934",
        "select_bg": "#458588",
        "select_fg": "#fbf1c7",
        "row_bg": "#282828",
        "row_alt": "#32302f",
        "heading_bg": "#3c3836",
        "heading_fg": "#ebdbb2",
        "button_bg": "#3c3836",
        "button_active": "#504945",
        "button_pressed": "#32302f",
        "border": "#504945",
        "menu_bg": "#32302f",
        "trough": "#1d2021",
        "accent_button": "#458588",
        "accent_button_active": "#5a9a9c",
    },
    "solarized": {
        "bg": "#fdf6e3",
        "panel": "#eee8d5",
        "field": "#fffbf0",
        "field_border": "#d6cfb8",
        "fg": "#073642",
        "muted": "#657b83",
        "accent": "#268bd2",
        "error": "#dc322f",
        "select_bg": "#cfe6f5",
        "select_fg": "#073642",
        "row_bg": "#fdf6e3",
        "row_alt": "#f5efdc",
        "heading_bg": "#eee8d5",
        "heading_fg": "#073642",
        "button_bg": "#eee8d5",
        "button_active": "#e4ddc8",
        "button_pressed": "#d9d2bd",
        "border": "#d6cfb8",
        "menu_bg": "#eee8d5",
        "trough": "#e4ddc8",
        "accent_button": "#268bd2",
        "accent_button_active": "#2aa198",
    },
}

THEME_ORDER = (
    "dark", "light", "nord", "dracula", "gruvbox",
    "solarized", "classic", "system",
)
THEME_LABELS = {
    "dark": "Тёмная",
    "light": "Светлая",
    "nord": "Nord (тёмная)",
    "dracula": "Dracula (тёмная)",
    "gruvbox": "Gruvbox (тёмная)",
    "solarized": "Solarized (светлая)",
    "classic": "Светлая (прежняя)",
    "system": "Системная (следует за Windows)",
}
UI_SCALES = (90, 100, 110, 125)


def system_theme() -> str:
    """Тема Windows: 0 — тёмная, 1 — светлая."""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "light" if value else "dark"
        except OSError:
            pass
    return "dark"
# Темы с тёмным фоном: для них включается тёмный заголовок окна.
THEME_DARK = frozenset({"dark", "nord", "dracula", "gruvbox"})


def theme_from_settings(settings: "LookupSettings") -> str:
    """Определяет тему с учётом настроек старых версий."""
    theme = (getattr(settings, "theme", "") or "").strip().lower()
    if theme == "system":
        return system_theme()
    if theme in THEMES:
        return theme
    return "dark" if getattr(settings, "dark_theme", True) else "light"


def palette_for(master: tk.Misc) -> dict[str, str]:
    """Возвращает палитру, выбранную в главном окне."""
    try:
        theme = str(getattr(master.winfo_toplevel(), "theme", "dark"))
    except tk.TclError:
        theme = "dark"
    return THEMES.get(theme, THEMES["dark"])



def apply_title_bar_theme(window: tk.Misc, dark: bool) -> None:
    """Красит заголовок окна в Windows (если система это поддерживает)."""
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        value = ctypes.c_int(1 if dark else 0)
        dwmapi = ctypes.windll.dwmapi
        for attribute in (20, 19):  # 20 - Windows 10 1809+, 19 - более старые
            if dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
            ) == 0:
                break
    except Exception:  # noqa: BLE001 - оформление не должно ломать запуск
        pass


class DropdownMenu:
    """Выпадающее меню на Toplevel.

    На Windows tk.Menu рисуется системой и игнорирует цвета, поэтому
    список пунктов строится вручную - так он остаётся тёмным.
    """

    def __init__(self, app: "RadioLogApp") -> None:
        self.app = app
        self.window: tk.Toplevel | None = None
        self._menu: tk.Menu | None = None
        self._root_binding: str | None = None
        self._submenu: "DropdownMenu | None" = None
        self._parent: "DropdownMenu | None" = None
        self._hover_job: str | None = None
        self._font = tkfont.Font(
            root=app.root, family=app.family, size=10
        )
        self._accel_font = tkfont.Font(
            root=app.root, family=app.family, size=9
        )

    def post(
        self,
        menu: tk.Menu,
        button: tk.Misc,
        parent: "DropdownMenu | None" = None,
        x: int | None = None,
        y: int | None = None,
    ) -> None:
        self.close()
        self._parent = parent
        self._menu = menu
        palette = self.app.palette

        window = tk.Toplevel(self.app.root)
        window.withdraw()
        window.overrideredirect(True)
        try:
            window.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.window = window

        border = tk.Frame(
            window, background=palette["field_border"], padx=1, pady=1
        )
        border.pack(fill="both", expand=True)
        body = tk.Frame(border, background=palette["menu_bg"])
        body.pack(fill="both", expand=True)

        font = self._font
        accel_font = self._accel_font
        row_height = font.metrics("linespace") + 10

        last = menu.index("end")
        entries: list[tuple[str, int, str, str]] = []
        max_text = 0
        max_accel = 0
        for index in range(last + 1 if last is not None else 0):
            kind = menu.type(index)
            if kind == "separator":
                entries.append(("separator", index, "", ""))
                continue
            if kind == "cascade":
                entries.append((
                    "cascade", index, menu.entrycget(index, "label") + "  ▸", ""
                ))
                max_text = max(
                    max_text, font.measure(menu.entrycget(index, "label") + "  ▸")
                )
                continue
            label = menu.entrycget(index, "label")
            accel = ""
            try:
                accel = str(menu.entrycget(index, "accelerator") or "")
            except tk.TclError:
                pass
            checked = False
            if kind in ("checkbutton", "radiobutton"):
                try:
                    varname = str(menu.entrycget(index, "variable") or "")
                    if varname:
                        value = menu.getvar(varname)
                        if kind == "radiobutton":
                            target = str(
                                menu.entrycget(index, "value") or ""
                            )
                            checked = str(value) == target
                        else:
                            checked = bool(value)
                except tk.TclError:
                    pass
            text = ("✓  " if checked else "") + label
            entries.append(("item", index, text, accel))
            max_text = max(max_text, font.measure(text))
            max_accel = max(max_accel, accel_font.measure(accel))

        width = max(200, max_text + max_accel + 64)
        for kind, index, text, accel in entries:
            if kind == "separator":
                tk.Frame(
                    body, background=palette["border"], height=1
                ).pack(fill="x", padx=8, pady=3)
                continue
            row = tk.Frame(
                body, background=palette["menu_bg"], height=row_height
            )
            row.pack(fill="x")
            row.pack_propagate(False)
            title = tk.Label(
                row, text=text, font=font, anchor="w",
                background=palette["menu_bg"], foreground=palette["fg"],
                padx=10,
            )
            title.pack(side="left", fill="x", expand=True)
            hotkey = None
            if accel:
                hotkey = tk.Label(
                    row, text=accel, font=accel_font, anchor="e",
                    background=palette["menu_bg"],
                    foreground=palette["muted"], padx=10,
                )
                hotkey.pack(side="right")

            widgets = [row, title] + ([hotkey] if hotkey else [])
            for widget in widgets:
                widget.bind(
                    "<Enter>",
                    lambda _event, ws=widgets, i=index: (
                        self._hover(ws, True),
                        self._schedule_submenu(i, ws),
                    ),
                )
                widget.bind(
                    "<Leave>",
                    lambda _event, ws=widgets: (
                        self._hover(ws, False),
                        self._cancel_hover(),
                    ),
                )
                widget.bind(
                    "<Button-1>",
                    lambda _event, i=index, ws=widgets, k=kind: (
                        self._open_submenu(i, ws) if k == "cascade"
                        else self._invoke(i)
                    ),
                )

        window.update_idletasks()
        height = window.winfo_reqheight()
        screen_w = window.winfo_screenwidth()
        screen_h = window.winfo_screenheight()
        base_x = x if x is not None else button.winfo_rootx()
        base_y = y if y is not None else button.winfo_rooty() + button.winfo_height()
        if base_x + width > screen_w:
            base_x = max(0, screen_w - width - 4)
        if base_y + height > screen_h:
            base_y = max(0, base_y - height)
        window.geometry(f"{width}x{height}+{base_x}+{base_y}")
        window.deiconify()
        window.lift()
        if parent is None:
            try:
                window.focus_force()
            except tk.TclError:
                pass

        window.bind("<Escape>", lambda _event: self._close_all())
        window.bind(
            "<FocusOut>",
            lambda _event: (
                None if self._submenu is not None and self._submenu.window is not None
                else self._close_all()
            ),
        )
        self._root_binding = self.app.root.bind(
            "<Button-1>", lambda _event: self._close_all(), add="+"
        )

    def _activate(self, index: int) -> None:
        if self._menu is not None and self._menu.type(index) == "cascade":
            return
        self._invoke(index)

    def _schedule_submenu(self, index: int, widgets: list[tk.Widget]) -> None:
        self._cancel_hover()
        if self._menu is None or self._menu.type(index) != "cascade":
            return
        self._hover_job = self.app.root.after(
            180, lambda: self._open_submenu(index, widgets)
        )

    def _cancel_hover(self) -> None:
        if self._hover_job is not None:
            try:
                self.app.root.after_cancel(self._hover_job)
            except tk.TclError:
                pass
            self._hover_job = None

    def _open_submenu(self, index: int, widgets: list[tk.Widget]) -> None:
        self._cancel_hover()
        if self._menu is None or self.window is None:
            return
        try:
            sub = self._menu.entrycget(index, "menu")
        except tk.TclError:
            return
        if not sub:
            return
        if isinstance(sub, str):
            sub = self.app.root.nametowidget(sub)
        if self._submenu is not None and self._submenu.window is not None:
            self._submenu.close()
        anchor = widgets[0]
        submenu = DropdownMenu(self.app)
        submenu.post(
            sub, anchor, parent=self,
            x=anchor.winfo_rootx() + anchor.winfo_width(),
            y=anchor.winfo_rooty(),
        )
        self._submenu = submenu

    def _close_all(self) -> None:
        if self._parent is not None:
            self._parent._close_all()
        else:
            self.close()

    def _hover(self, widgets: list[tk.Widget], active: bool) -> None:
        palette = self.app.palette
        background = palette["select_bg"] if active else palette["menu_bg"]
        foreground = palette["select_fg"] if active else palette["fg"]
        for widget in widgets:
            try:
                widget.configure(background=background)
                if isinstance(widget, tk.Label):
                    if widget.cget("anchor") == "e":
                        widget.configure(
                            foreground=(
                                palette["select_fg"]
                                if active else palette["muted"]
                            )
                        )
                    else:
                        widget.configure(foreground=foreground)
            except tk.TclError:
                pass

    def _invoke(self, index: int) -> None:
        menu = self._menu
        self.close()
        if menu is not None:
            try:
                menu.invoke(index)
            except tk.TclError:
                pass

    def close(self) -> None:
        self._cancel_hover()
        submenu, self._submenu = self._submenu, None
        if submenu is not None:
            submenu.close()
        window, self.window = self.window, None
        self._menu = None
        self._parent = None
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass
        if self._root_binding is not None:
            try:
                self.app.root.unbind("<Button-1>", self._root_binding)
            except tk.TclError:
                pass
            self._root_binding = None

# Диапазон: (нижняя граница МГц, верхняя граница МГц, частота по умолчанию МГц)
BANDS: dict[str, tuple[float, float, float]] = {
    "160m": (1.8, 2.0, 1.900),
    "80m": (3.5, 4.0, 3.700),
    "60m": (5.06, 5.45, 5.350),
    "40m": (7.0, 7.3, 7.100),
    "30m": (10.1, 10.15, 10.120),
    "20m": (14.0, 14.35, 14.074),
    "17m": (18.068, 18.168, 18.100),
    "15m": (21.0, 21.45, 21.200),
    "12m": (24.89, 24.99, 24.915),
    "10m": (28.0, 29.7, 28.500),
    "6m": (50.0, 54.0, 50.313),
    "4m": (70.0, 71.0, 70.200),
    "2m": (144.0, 148.0, 145.500),
    "1.25m": (222.0, 225.0, 223.500),
    "70cm": (420.0, 450.0, 433.500),
    "33cm": (902.0, 928.0, 915.000),
    "23cm": (1240.0, 1300.0, 1297.000),
    "13cm": (2300.0, 2450.0, 2320.000),
}
BAND_NAMES = list(BANDS)

MODES = [
    "SSB", "CW", "FM", "AM", "RTTY", "FT8", "FT4", "JT65", "PSK31",
    "PSK63", "DMR", "D-STAR", "C4FM", "SSTV", "PACKET", "WSPR", "OTHER",
]

DEFAULT_BAND = "20m"
DEFAULT_MODE = "SSB"
DEFAULT_RST = "59"

# Поля записи QSO (без служебных id и created_at).
FIELDS = [
    "qso_date", "time_on", "time_off", "callsign", "band", "freq", "mode",
    "rst_sent", "rst_recv", "name", "qth", "grid", "country", "power",
    "operator", "comment", "qsl_sent", "qsl_sent_date", "qsl_recv",
    "qsl_recv_date", "qsl_via", "awards",
]

AWARD_CATEGORIES = ("DXCC", "RDA", "RAFA", "IOTA", "WFF")
AWARD_RE = re.compile(
    r"\b(RDA|RAFA|IOTA|WFF)\s*[:=\-]?\s*([A-Z0-9][A-Z0-9/\-]{1,20})",
    re.IGNORECASE,
)

QSL_VIA = ["Бумага", "LoTW", "eQSL"]
QSL_VIA_ALIASES = {
    "бумага": "Бумага",
    "bureau": "Бумага",
    "direct": "Бумага",
    "b": "Бумага",
    "d": "Бумага",
    "lotw": "LoTW",
    "eqsl": "eQSL",
}
QSL_FILTERS = [ALL, "Ожидают ответа", "Получены", "Не отправлены"]

CALLSIGN_RE = re.compile(r"^[A-Z0-9/]{3,20}$")
GRID_RE = re.compile(r"^[A-Z]{2}\d{2}([A-Z]{2}(\d{2})?)?$")
ADIF_TAG_RE = re.compile(
    r"<\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*(\d+)\s*(?::\s*[A-Za-z]\s*)?)?\s*>"
)


# ---------------------------------------------------------------------------
# Вспомогательные функции и проверка данных
# ---------------------------------------------------------------------------

def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def today_iso() -> str:
    return now_utc().date().isoformat()


def current_time_hm() -> str:
    return now_utc().strftime("%H:%M")


def format_freq(value) -> str:
    """Красиво форматирует частоту в МГц (14.074, 145.5 и т. п.)."""
    if value in (None, ""):
        return ""
    try:
        freq = float(value)
    except (TypeError, ValueError):
        return ""
    text = f"{freq:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def band_from_freq(freq) -> str:
    try:
        value = float(freq)
    except (TypeError, ValueError):
        return ""
    for name, (low, high, _default) in BANDS.items():
        if low <= value <= high:
            return name
    return ""


COMPASS_POINTS = (
    "С", "ССВ", "СВ", "ВСВ", "В", "ВЮВ", "ЮВ", "ЮЮВ",
    "Ю", "ЮЮЗ", "ЮЗ", "ЗЮЗ", "З", "ЗСЗ", "СЗ", "ССЗ",
)


def grid_to_latlon(grid: str) -> tuple[float, float] | None:
    """Преобразует QTH-локатор Maidenhead в широту и долготу центра."""
    grid = (grid or "").strip().upper()
    if not GRID_RE.match(grid):
        return None
    lon = (ord(grid[0]) - ord("A")) * 20.0 - 180.0
    lat = (ord(grid[1]) - ord("A")) * 10.0 - 90.0
    lon += int(grid[2]) * 2.0
    lat += int(grid[3]) * 1.0
    lon_step, lat_step = 2.0, 1.0
    if len(grid) >= 6:
        lon += (ord(grid[4]) - ord("A")) * (2.0 / 24)
        lat += (ord(grid[5]) - ord("A")) * (1.0 / 24)
        lon_step, lat_step = 2.0 / 24, 1.0 / 24
    if len(grid) >= 8:
        lon += int(grid[6]) * (lon_step / 10)
        lat += int(grid[7]) * (lat_step / 10)
        lon_step, lat_step = lon_step / 10, lat_step / 10
    return lat + lat_step / 2, lon + lon_step / 2


def distance_km(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Расстояние по большому кругу, километры."""
    radius = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Начальный азимут от первой точки ко второй, градусы 0–360."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    y = math.sin(dlambda) * math.cos(phi2)
    x = (
        math.cos(phi1) * math.sin(phi2)
        - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    )
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass_point(bearing: float) -> str:
    """Название направления по 16 румбам."""
    index = int((bearing % 360 + 11.25) // 22.5) % 16
    return tr(COMPASS_POINTS[index])


def format_distance(km: float) -> str:
    if km < 10:
        text = f"{km:.1f}"
    else:
        text = f"{km:,.0f}".replace(",", " ")
    return text + tr(" км")


KM_PER_MILE = 1.609344


def plural_ru(value, one: str, few: str, many: str) -> str:
    """Выбирает форму слова по числу: 1 миля, 2 мили, 5 миль."""
    number = abs(int(round(value)))
    if number % 100 in (11, 12, 13, 14):
        return many
    if number % 10 == 1:
        return one
    if number % 10 in (2, 3, 4):
        return few
    return many


def km_to_miles(km: float) -> float:
    """Переводит километры в статутные мили."""
    return km / KM_PER_MILE


def format_distance_miles(km: float) -> str:
    miles = km_to_miles(km)
    text = f"{miles:.1f}" if miles < 10 else f"{miles:,.0f}".replace(",", " ")
    return f"{text} {plural_ru(miles, tr('миля'), tr('мили'), tr('миль'))}"


def format_distance_both(km: float) -> str:
    """Расстояние сразу в километрах и милях."""
    return f"{format_distance(km)} · {format_distance_miles(km)}"


def format_latlon(lat: float, lon: float) -> str:
    """Координаты в виде «55.75°С, 37.62°В»."""
    ns = tr("С") if lat >= 0 else tr("Ю")
    ew = tr("В") if lon >= 0 else tr("З")
    return f"{abs(lat):.2f}°{ns}, {abs(lon):.2f}°{ew}"


def project_aeqd(
    lat: float, lon: float, center_lat: float, center_lon: float
) -> tuple[float, float]:
    """Азимутальная равнопромежуточная проекция.

    Возвращает x и y в радианах: центр — (0, 0), север — вверх.
    Расстояние от центра равно угловому расстоянию по большому кругу,
    поэтому азимут на корреспондента остаётся прямым направлением.
    """
    phi = math.radians(lat)
    phi0 = math.radians(center_lat)
    delta = math.radians(lon - center_lon)
    cos_c = (
        math.sin(phi0) * math.sin(phi)
        + math.cos(phi0) * math.cos(phi) * math.cos(delta)
    )
    angle = math.acos(max(-1.0, min(1.0, cos_c)))
    if angle < 1e-9:
        return 0.0, 0.0
    north = (
        math.cos(phi0) * math.sin(phi)
        - math.sin(phi0) * math.cos(phi) * math.cos(delta)
    )
    east = math.cos(phi) * math.sin(delta)
    azimuth = math.atan2(east, north)
    return angle * math.sin(azimuth), -angle * math.cos(azimuth)


def great_circle_path(
    lat1: float, lon1: float, lat2: float, lon2: float, steps: int = 72
) -> list[tuple[float, float]]:
    """Точки кратчайшего пути по большому кругу (широта, долгота)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    lam1, lam2 = math.radians(lon1), math.radians(lon2)
    cos_distance = (
        math.sin(phi1) * math.sin(phi2)
        + math.cos(phi1) * math.cos(phi2) * math.cos(lam2 - lam1)
    )
    distance = math.acos(max(-1.0, min(1.0, cos_distance)))
    if distance < 1e-9:
        return [(lat1, lon1)]
    if math.pi - distance < 1e-6:
        return [(lat1, lon1), (lat2, lon2)]
    sin_distance = math.sin(distance)
    points: list[tuple[float, float]] = []
    for index in range(steps + 1):
        fraction = index / steps
        first = math.sin((1 - fraction) * distance) / sin_distance
        second = math.sin(fraction * distance) / sin_distance
        x = (
            first * math.cos(phi1) * math.cos(lam1)
            + second * math.cos(phi2) * math.cos(lam2)
        )
        y = (
            first * math.cos(phi1) * math.sin(lam1)
            + second * math.cos(phi2) * math.sin(lam2)
        )
        z = first * math.sin(phi1) + second * math.sin(phi2)
        points.append(
            (
                math.degrees(math.atan2(z, math.hypot(x, y))),
                math.degrees(math.atan2(y, x)),
            )
        )
    return points


# Контуры суши Natural Earth 1:110m (общественное достояние), сжатые
# zlib + base64. Хранятся внутри файла, чтобы карта работала без интернета
# и без сторонних библиотек.
MAP_DATA_B64 = (
    "eNplXNex5DoOTah7it7EMvXyT2N1DKCe2q8rXFI08E799+/f77x/1ud7yp/y3+fvd5U/7YGqofWnc6wTqn8uoeGZz3v7efu/"
    "B/z7rc9Cjf+YGK7P7Opxgv3PfsBj8Jk8OVr09ph8+Wjf0bHTA01D/T3hLHgzTjgHz1u07FjcZP85PlOrXLb7TPVwPMDGy+7x"
    "pwpsfwZHu96+z+ke+Lk1hu/i5OZ3S8OhYrCWwncB8t11eL/A4/lz+G4DtCfXbdoWfzlTYzzwunpvF2zyvH29Ck7/3F97zAMK"
    "rKE3V8OqD3QMYWzqtIt7PNTUzIl1lnH90Olw1W2qHuJge3/QeAm7D14bIY114/p6TBQjb4COpG7cd7xc9FD+ee80zXzuAPp1"
    "zRwXuz+05Q6jETKeGjEaqzSu8uxAqE/z4jR0eBaO1U1KTBOZd39IbiblWDcRp+mvmcUE5irb5BWSeNeit8RDlSjaROzlQC3G"
    "K+hRO98XC7dNiheeoYtslyt38v0S33eR93KBh88n6QngIdlIAj4UB2038QlWIYATrOvjALfP/3ScrpGaNF8iXY13LnkT07aO"
    "o/s8FNZxcLZD0jxvYumzfgGS3qx2dAKN3OlpOOj9HYEwHd5uEaKkPUsQjQ/qxMmCrhfB+WrrnjmJ48ExbV0fLqh8jzM7ueB5"
    "Dyirj7aZ7w6D0rnEu/XBtGSOZ3lQvYgpQpJOs0F9cNFTVuqzWiVncZXVLTk8y0MjKT9Bm9JxxBmWP1EJevGQy693GJQOzoQG"
    "fKCh/QRdsdT/j11ClRCl44jn69VM8Xwr0umTp251GSKbVvLp897izOWzbEIaa5pZuq1GJaRTS3Ka6Ge5bbVY73O/MizF9T2L"
    "bQAgYVDnPNY2w2tejk1DhxLOsUYueOjA/ToFwvLehmjkO4xtXUBoSvtP0qHN6/e4+5QOET7bpFV8ZIR4sWHrhvRe1+67WO9z"
    "bJ8fbdP29Xtc80yfjGOX2tu2pt1KbpWKwNhO3m13W+tjh/7IEeRBuwMahMImUQVMa7tFKzSHVRqN97S92KTLg5Fjm1Q5s3pm"
    "59i0TWpcs6ZNes46xQmACqFrS9NeaFIHPZCsmUzd0CVl6YZUn3TakEDKIo1rGw1Jfu44rGWfSZ2Q5JqKbci21If2hRClYPCG"
    "AxqQ6zyYL++bm17FEAfXTYw/b1KyQTFC1xrhue8YlmziZizrDnojY/1K/ZAdqpty8KxSvMPh7tOnGbhl95ub+rVv70gMP9A2"
    "9KzarT1kofv1HtO32L7T/rnTAG66TdWmBHXpds/s2/clL/aRY88N+wz8L+qB1nxH6tUW+nHgbI+TVY2N5TG8+bhxz4tVYjPp"
    "PcE2P8CgYASg9SWHInaTmRhaXbpKLmKTq/CMjNxXQBUqJfFV0jLI8lUqTJ7HA1zzFbVWtebVxnXaelAT1muI1qPJK646fJP9"
    "rM+9BMmykHPaEj4md3i8GkGN9JAbgffKS4FBfdNv2q7ycoPO2W1LRjHEmf2ai7jD899Kyi1DjVTlDl0c9tpKQE07dMpNH4ZE"
    "/+ZVKqEq3mjUrt280KgXe0+7fbkKT1bFtZaFOr1DM7RfTFQR1neQpm+293KqzA61Umafsf4z5vtV+kgP752fmc2rUEqbfCGE"
    "BJe03b5DIfMMQxjbOssDTY5x9zbNWbr7NnNzv0Y6BPd00qh6994MVeMTXGgZBT041kyHybFrGhWODc+cP/xJl7RaQwzSKO7w"
    "+NSY6dsmlw9xfZOwlH9uWHwnWqhjxGyGZMYLR24sUql2zdf1/rwlVJuPK/3Jk1u3n7eaPH8T9mrkeATeSyjKIh/ZdKW1DeYg"
    "QU7Sf+UShcJs36+QZ+1cFqrWFUea3EsmESIJ0yrKyM5IQ1VpMuN+8gzxjoyDPTsGjCMUTKcB6KY737KoNOLP1qbRl2oOaK1C"
    "Rh4JnOtTyIA5noacggPNOiMWSV7x8p0Xsb4esjppPInZagB+r9UYt612iWVkg2VkVreHyNvXzGxGqObelcTpcu1S91zgTyNS"
    "IZYUX7BabMp7oy48NI+0FyCSS6quAsCobLCONSV7f4LPQej3GZfLSR3vS95JWgujwhBrz9b+BXbSq5kdYgHeYHkfaDmvRmNo"
    "FqpXwDAwEx9VdsdiAYNRcrH7sQppYAPfn2Jana6pDVivFjeahpLsNz7KW4gVQ59D1GoK3hSfS27kLhog1UeEfP2jm1y40NPh"
    "HlSgVV6BQjKGC9S7OalQgVtPSUotLM/WcOvCA6G6Cc1+iYZr/YLFjhVPlXBITbREdrm6+jSwP82zKtnj+nl8LGcVbOiTUJ+t"
    "NHDtE3SCdrTbSVPX4rANrkOoTSh0B8ANIa+VSwNqdz6Pj9Ubn23s2uD8MLTrsz0HIdTO/89P6GsIvRUv17meD9fiWCROzUUR"
    "rj2PmL+hfnWEA02nN0/lIace12cFYzRIWS0Zn5fctnHbnWwJDJuEh6frxl0LDJHfa02AC1vB8ab1FUCut9JEVPtjAmpaGeAh"
    "LCoRXWtihRNDbM4nzSBcntrSzrcPjXec4hk7lm9I/g/w7BS+QoWwWUAEjNzp2TYcBaKl5QL3Y/8YMr0A3FQdNZQKaBKWn6Yy"
    "3RXQsC5fD0q7ht1kWI3TXWfreAkl68CJHNFESHO9nggtU53RXX5reYTLD8eLA0sspwkvRorjygFgO/HZXwAqlPuII8o7Vhn7"
    "B15p8es1T8BuRoBRi0acvWV83SKEhbw05w6RH37vBFfN3jsw8bwjPvqSxVszAPZoDl0PLEFT7MbcM4CaHNFiW2G9tSRBxcTX"
    "frSwEtxpBJN22OEelg4n7z2N2wBQbPbup+db4OzuDBM0fQ/PFK+ERX72QRzAN6CwhjwEoMox5NGUy0dOKHzcHwbHCo7AgN28"
    "PUCqcOU7pLfbxDEP28N880wj44byidCAtrz39ICf1RxQdGjqbvnvMIvdgRXdot7tM4BH+0xXeAOY9pk3DhquxQBWjt2RkehC"
    "GIzrLfvLA9ceBm5gxtc+1lpw6kcz+lq8AU02dEjswAA/AspnD/uCA3ZxODhhMnL4LshWYIHiDblH+PEVuywjvSTQEbuO9nv8"
    "nt7+M802Y0BJjhEqQPZhnKiFAG9DLvIXxv6xNeUdO4CUT2cYNG5mfGBbp8sHE4Gk8zbICk0AzcDJ3ejGDov+BPnG/h1xiYHF"
    "nbG8GoFtADZsLGeSYMSG9c28v8DWNbbfWZ9ZQz+AbfZnyin4gvEIKfdPnpz9HXtsu6s3kLuGme0nUzBLutAbVy4vLW3Xhm8Z"
    "UfvE8atHdlwZAO9fDDSc+GUGJ88AbJzvXXpGqqLF6eIEs0Y5DMSZzWQEB035Td+r+6nOpZWVscPzNAGFH+l+YccYaJplbVMx"
    "S14XZlksoYXAKVErhGMwd9RkYASniQ5oY0y8N7nijioj37PRGTGCepDW4wpgoSkUfvm2DC9iAV+S2LNc4WAu8sC2zygziuWb"
    "FuQcFazg0TaXKYW2rmfSYOYBJILwM5PJoH6NHMSLOJifF55VZNXh3zl52aZnouFALy3dABn6AmDaanHE9hsJysdH7ZZrJlad"
    "H+bYATS8KO6/pheFtVquAx7caFk4DvTVcpXsQOEv3/vAM+cC2hs1KxdnAOyP61dM+wEQ+X0mTmPkv4wv2sU1jEjeUmkoJhyx"
    "QIz0j4tHX4Zya7lKWLTPdrGv6TjyD3hYsyATpytcFo64fMgkKotWxieIslwRBQbvx7n4b2Xyf5nzkDideUYlmNcIzEO/vmNH"
    "ZxY65HBPr4lSyTuTZZ41vYOgG/sNXai5eg2uWkoFo5R9AHCVC8O+i0egPFnV8/1wlqhtagfXMAOqJuhGMhW1Ae8H+XJ5EMD6"
    "uI75PVAvy6XaA5Xsut+XlalloyO+slt2mk6/zdM8Y/NIwTv1HTHd6JYteb9Y7SSdDgKyKI1fKMVlEb5UNi6wc2T6OBfuaaio"
    "Q2AmUEP5fkmtGdV7OKfTLuO+Evdtt3pCrqenzdxn42zzpitecbZun/gAGC67PAipPzWYacLj+lhNtX3oofU2bAxc4a3zTwvG"
    "5KbW5pO6zveZU7qxuhugpBYEZhNgTShMMyQ5Df2inbZt14iJtYasXvNxJlyT630mjGOxBT/vyJQ7M32CCmAZaHJntPTAO90I"
    "qR8XWhSZuM6iAMZukxoYXPFh+fsFoGpcU2INMDxiaIP5cZ2EPQUYGak0+s4gqofbaOCkoinhd+Id+qorWdnOrrRvs15Bxw1i"
    "heZpG0BIyf00yzjKvZ9usabMdfMBgWYBvEVANccfANuq4IlkrPcu5LRtawzmgcyJ1Bg1VnNEVy0yJSO6WxRlxaYd4VOxNFYA"
    "Ug6o7tW4D4NwK9ADs1tNU9TAEZ6H1I9PiA/kwiEpC2URkQ7lB6qpez5Olot1a8uRGykGFvY/NweQurhvQBu9PIyx7Qyy/OlU"
    "KJjwRtZAzVI1umrgItVonFIi5FoOq/MsX3lBtvxgBjf2sBjkzhMVyrzFYPLbAinAemiwghNNUUNJzABW5Iy/jCKcCXMPjaWm"
    "jzcn++3O7/OUytZWm//OgmckEgbTpRElD+VoLXrKJ7uQh9NeFr92xgZRjII737LghBLyyDKS4guUtKKE3FjuCiT3LIW55Wn8"
    "EuA7goS80AhlyvLTCJXHooejKYy1LBqzQYUl3NC7ndBKLYxib/+ZuVNzFlawQ3mjXhAnUwE9VL7KBy35rrC4/iqid6Z2iPQJ"
    "0/0REHlspSQMlqhrJlq+oTdd2g7JYM41MKEGL4eSXxV+XUz3Kv2moVosSbaUFpQBh2/UWFCLVoJJfhmW15LlWNnL704116L8"
    "IHn/hiW9ynuHZ1Ai2/89ztbXzOsE5g5zij31xUnFGtlSqJ4dUsnnVDZIXFdbx8ussJmRvoMry1KeNVzNAi6q0YFWmHW80SqI"
    "W0diqkKTQAPLh4NcwQgo0lS+psZMbNct7pVNNq3HzPL/axpfgDpsiXcA77cdY8yLRVMmc0gtOjaVxY4YmK608zdfFQrHvxmB"
    "GdmCoUxCizF6ACVaLBkFZ8PliWj5q8LDDF+TpYcMVmGvPtGPouLWtDhVtgis8FixMaAdUAGkHSbjPptl1LHoUfWfGNQeMuLT"
    "nm5hnQ6+HK0exbJaczmo83tbsesKqLyrsEFznghGYB/mT3fsAeQoDX7OCj9bLl10JbJB843nIE8RIXlsxNhUxDEi8qs/oZBD"
    "sxWr/MQfCzrW3XA+5w5KT3D5trlUSTq6U0Wjdd8MUv3sfzJIERyIe3ZwssK3wDwTo7kKG73yLHAGPm5upARwTHQoR9GPZhYY"
    "wHfm0Y16QA3QDmlsGYLUwt1Nv3sUqhwDK09yQWa3CELyK4D2Ajudo/aGYCz3vFHX+ETP74WRyTbjqmnNDtVQFKTgjOKaDapU"
    "CLvFRYCO3V90cM0d6ODMGmPjXaXwXAnB337XBJtEEzOQQwKvaIDeL0nZa5ZoZNdGhH9SJDuEkKmgXYKkW+yV/dnjDT5ZtYsG"
    "XFVC3WdLViAmIpmnk/Ygv29x4obEzIyx/mG7XlRCel4fHcR5e1mHCPPIzj0ocSgHPU3H+URjOCPFbflkbeBnvZcIrEHECK13"
    "dho3US68ipKR7zIb7/QvI/OwulIG0bS/MwxeR+mKbuDVAexJXcaYdEVLl+Rk6odh1qo/DslqGSVR22zfZ3+iFZ1h8BrZNc6z"
    "9Yysoit9N4lsmPWSfH+GuKI4ermvrMCdiEb6c38YWVTo2frPjvwgBKOZBEzL8oplS1HeKTUXvm3qOtap3+7/8o+Y1GC+NyO8"
    "+09tYUc+vmuiky3MNwSbXvNs6IeS7HzJ2/bfmGaJjnUGXDtqDDTS8z0yTW9KE2LG1DIy2dHmDxV8PzuSU+zM2SNcixln/vzs"
    "EP0o5GkXf9hd6wZa2eE981sK4mQmzs/HvbW4XXknohrCRZbT6R0To2RTAKzsf9q/zd17Zmr8ATLVfI/AnXp7WxquT1h+6Dtf"
    "5bZ+JxKID12kW1c4YlMomK/rtcPo0nztdMRYM5+B1633EsvjsyNXyq6Ed82iK4zQ3r4Q2yi3zAV2mF2pO34vUMWuuNycOsXS"
    "8wqCsR/Xl2STrfdnD6+5YZorR75bk3tpfvZPvmG/qQwe//XXk9hU/iMzbDfIBtJUHOC8cpipzMrU7d6vY1pfXLFOvsN5Ee/u"
    "bFMhm7jrn12Ae7oL7OokLRt4rBHU5xNd/W1Lwla2wOQ00sgNePw4xehWDTM//GjSIudVBlHd/F1gFC1w3EQ6Q8mpVBKrTWvJ"
    "a2BHjhS+3w0vqrLT25a6KnPoWjoDTKeM63b+eGdHsv2TysxUfMjym2b+JwONFPAIRe9MdXQ0XyVZu9uLN2xI7JP5zkq2W668"
    "MvTOEXvLzSMt3GoALJE0fz2xo3ZSl6tP1wgZALoBV6yAN6ZffVBmFKLGRm6PkhXFxqUYfb7m9Ku9ZxdcV1H4MU2SjmnHS/Od"
    "+KykhYePpRlsVHcJ9sgGG3AjNpuS583KYIucr6rpzi2rlzfqf2SxrP8xAWxGGkWR2Mh3nK1APHWzZty7Stgv90Ztum0lP6Op"
    "dWY1nbIQPQDsa4rOYvYEdxc3kdD8OHmjMLFHw+dUwnRlw020preqJOvNDpsRrT2sjke3F/ycKNTzk68eTadHidmRTUh9/7To"
    "9N/+rehyZnNRN8Oyx6dHfzBYrN3sttqInqPRayPoju7Tm10g6lKp2bIyohNFPvu/QLTCgUejkZ4db06hyN5U805x9jQW6J9q"
    "Mhbcp74LNCdG8Vw/8Yka0xQWP9q86I0qRRlTjVQ1KQ2P1AAuNjHSC0uzbtIZbJ7rfhnNcyffleKmXRYzXnQSKcy6R2neoY7B"
    "hvTKVSPhiOwKoyonie94W5cuN9JO9JLeZ+ae2ba21cYz9dnaBPKbvmfjmit635yRZnXHiVtYlY/CzU28uT8OaDPZqEObWJLl"
    "kiZdstztA5qxJ6HpKpNHkAll2dut7bTeTeEr24ud1mc6o8svZqdxG2HtS6R4JsSizfg/5xStX/Bcte/A/KFnzgEaWHrxxwtz"
    "q7eq6ZkdWFdeQEd3F/8PcXK/2SQK/W3GUYubP82YwUnsVKhSGjR/TUzSye0yuex+8mcRVExN2pDtTk02gH1QTUzMfuamIADC"
    "HP1WdArdn8Y0tUnKT0VcC2DrhYWEmXGTerpEUAK3lhF+PyJUDbfsevkW+cl+3iZ0GnV0WhwBh8nOrTf08YBvfDJFqjR84IK9"
    "tGYWdzbLUDR9vyEOZ3YlcuRN3+u4uer64x19QMjEbHwVyAWsIJjmbtHR9fMtTdUXCecXmPFJ636/JKhq2y7uIHMWlk1WnMC+"
    "KPEkbA2pzryPC/UouNlH56OTSPDRHJW4JdO5tFdVfeny1ZFFfkqmU1kgY+Tt9k8HXx0SAPn3YLgb3S/90yP5r/46fcmGZxdn"
    "QIfuMEcWZPGuM81MldHzZ8DMoh5Ro0ZRjt2AvfpbRzzrOsx/BV1punRntcwpLYDl4l1+nuO8LD4YC2PbbdyqPjhe8X92GruC"
    "2X5aAMPsF/FwD8sKaxtdgOw6ijlwboawQFEeIlSHa2PHorMxS2qvu/9txNlcrUUTX7RC9aJOKH0tqb2W8HA+Ltewg3pILTFs"
    "9Tmbq7n6slNzqv7POSVEw1lrtpP4KzoGyv6iiqFAX/6WVDgcol1mvNmXHN/VdRWb5R3ovu54Wp+RsjbjzPzENlyY/ePbLD3L"
    "D9VekqZE21KfIDGlQrgeWdJWh9MJUn2LfKjOf9fwhtgP1aO9DtIZdfbXFfqe10v7ZhMj/1/wLDl7PcYvOw6jj05updudZmb+"
    "oVyjWFX1vHKdyPZifbfLwQt2LKL2OsqAXHVqYnWpVWKoRufVUS6+xH+n/zujkYM9wu4To2TOlNIb7RlXEcXMf/u7ATDDtH83"
    "tOcREVcGHVdNcvpIWS0jFmpuO8R4NZoyyKhTXhDDThcnlEo30543vmCs6yCC67vQoaR596fLahhK5ndDUrRMef6I0gC/k3Dq"
    "jwzpkgi/L1nx8SYQe8JWXLXyESc34yXGW/55AF2LboT6a5h7UPKwaDLrFjO6kp1mr24VOkJOJp+b09lNmrBHyriXN2vYf9LT"
    "qkzISWbj7JLPr2c7IEzvCzns6XQ9hObY/Vd0QIwoppxcedH6MlPseTbC+cml70XNGXOu1pxyOmq0xQ0TyF+qzjgbnSYXGPj5"
    "p6sXYwlXW1/Dro9/0UBz1psGclWGPxvhtPz0mk0pnpNz7tvuxh9t8f+Xw/6p5xX5AP60iRuw+Nm4z4lkdM53IrXEHKc26CzH"
    "M9NhdpxRCXRRYLv1y472jqrLrrpj1xzSDndhG475Z/u+Xc/3Z50VvLFdfVr6f80zMAkqt2e7tHK0Pp+7nntk6vdPDWf/JFf5"
    "Qxmef2qkSxlXzEgl8ScznMU9S3nNqfikZT6VMZjzfgipBjJZ7/dQ/jEEfX3FPBxSXuOqTbzHZ9W2WePK9jW552xpOvEVtL8P"
    "YB9GF0fNrs73Itd+hz3ih8q2uQxZbHDIdW4dmO2117O96QS0kMNSeK8SPoCepYl1fl2aP+fj+exvGdnKrK+4dtaxmVjf/5TC"
    "jtPizfjR70joOZXg+//z8S/GKP93MoE8NVTf0sELLADX6XsC4y0/1Fjxy1872VmOZO0qipqMlXeWI5ltv1Gq9LFOfnSXa977"
    "nh6he423XPw68csGDK7vaya2U0jMJDon8JN7pXqPZ1Y5Ij/4zEdbmnCKPfxLUKzbn/S2yse/7lH9/x6G68SvLTC8OtLg7Avy"
    "bzsNaF7/lhND4HzjmqLOBZS4BfsxvMfFyU9kHcgeN9iFcf+OdlJS9O1MI4rbm5E+Wb0tn32yabTGxZSePlGjBXud+lOw9Rmw"
    "6dHh3p+EOv2nPey0rPJxiWgymgnwB2d2NM+wjnmz/4e0fD/a2vGjUab/fLPv0ZmzX9q6NrmykjYzpc5zxzuH/LN/+vP2zs69"
    "kmzM3y+Js50lavf8jMrExtIrgQuv6NT8tmx/TnxTwFgU4HQb9wGy1N1vzDX3gddP/F4UXfegBKLUXJxVmSALv5UN6rEKY+bl"
    "Z/9J8WqZXe5Rn1FH4G9YfOJHsfiDRFl+uKquNO/zU+BxuaH7oCsry40FgrjPUFm45+Wi3Zq98PErXfx0J6rm/KYxin78PjEa"
    "thkrRU1V+5Ts20t/BI1wbw8/f3QrKsGDZjb6+dAdtt7ew55NN0w5LfflMs8UDd7TVYnrkZ39A9NWONod0ySrHTmKsNOGeLkX"
    "cGVZbJ2o80XPWdCHDSx7Z09b/8TvyvGXz0KK15RmPFknDz5Yv+zC1sHjJixa1PjtMjps+WNlSzy6smPysMfgv/8BLAZk/g=="
)
_WORLD_LAND: list[list[tuple[float, float]]] | None = None


def world_land_rings() -> list[list[tuple[float, float]]]:
    """Контуры суши как списки точек (широта, долгота)."""
    global _WORLD_LAND
    if _WORLD_LAND is None:
        try:
            raw = zlib.decompress(base64.b64decode(MAP_DATA_B64))
            rings = json.loads(raw.decode("utf-8"))
            _WORLD_LAND = [
                [(float(lat), float(lon)) for lon, lat in ring]
                for ring in rings
            ]
        except (ValueError, TypeError, zlib.error):
            _WORLD_LAND = []
    return _WORLD_LAND


_GLOBE_LAND: list[list[tuple[float, float]]] | None = None


def _globe_simplify(points: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Упрощение полигона для быстрой отрисовки вращающегося шара."""
    if len(points) < 3:
        return points
    first, last = points[0], points[-1]
    dx, dy = last[0] - first[0], last[1] - first[1]
    length = math.hypot(dx, dy)
    dmax, index = 0.0, 0
    for i in range(1, len(points) - 1):
        if length < 1e-9:
            d = math.hypot(points[i][0] - first[0], points[i][1] - first[1])
        else:
            d = abs(dy * points[i][0] - dx * points[i][1] + last[0] * first[1]
                    - last[1] * first[0]) / length
        if d > dmax:
            dmax, index = d, i
    if dmax <= tol:
        return [first, last]
    return (
        _globe_simplify(points[: index + 1], tol)[:-1]
        + _globe_simplify(points[index:], tol)
    )


def _globe_densify(
    ring: list[tuple[float, float]], max_step_deg: float = 3.0
) -> list[tuple[float, float]]:
    """Разбивает длинные отрезки по дуге большого круга на сфере."""
    def vec(point):
        phi, lam = math.radians(point[0]), math.radians(point[1])
        cp = math.cos(phi)
        return cp * math.cos(lam), cp * math.sin(lam), math.sin(phi)

    def unit(v):
        length = math.sqrt(sum(c * c for c in v)) or 1.0
        return tuple(c / length for c in v)

    out = []
    count = len(ring)
    for i in range(count):
        a, b = ring[i], ring[(i + 1) % count]
        va, vb = vec(a), vec(b)
        cosang = max(-1.0, min(1.0, sum(va[k] * vb[k] for k in range(3))))
        angle = math.degrees(math.acos(cosang))
        steps = max(1, int(angle / max_step_deg) + 1)
        out.append(a)
        for step in range(1, steps):
            t = step / float(steps)
            v = unit(tuple(va[k] * (1 - t) + vb[k] * t for k in range(3)))
            out.append((
                math.degrees(math.asin(max(-1.0, min(1.0, v[2])))),
                math.degrees(math.atan2(v[1], v[0])),
            ))
    return out


def globe_land_rings() -> list[list[tuple[float, float]]]:
    """Контуры суши для 3D-шара: упрощены и уплотнены по сфере."""
    global _GLOBE_LAND
    if _GLOBE_LAND is None:
        result = []
        for ring in world_land_rings():
            unwrapped, prev, shift = [], None, 0.0
            for lat, lon in ring:
                while prev is not None and lon + shift - prev > 180:
                    shift -= 360
                while prev is not None and lon + shift - prev < -180:
                    shift += 360
                value = lon + shift
                unwrapped.append((lat, value))
                prev = value
            simplified = _globe_simplify(unwrapped, 1.2)
            if len(simplified) >= 3:
                result.append(_globe_densify(simplified))
        _GLOBE_LAND = result
    return _GLOBE_LAND


def qso_geo(
    qso: dict, my_grid: str
) -> tuple[float, float] | None:
    """Возвращает (расстояние, азимут) от моей станции до корреспондента."""
    if not my_grid:
        return None
    origin = grid_to_latlon(my_grid)
    target = grid_to_latlon(str(qso.get("grid") or ""))
    if origin is None or target is None:
        return None
    km = distance_km(origin[0], origin[1], target[0], target[1])
    azimuth = bearing_deg(origin[0], origin[1], target[0], target[1])
    return km, azimuth


def propagation_log_status(db, regions_path: Path) -> dict | None:
    """Сводка журнала по регионам РФ для отчёта прогноза прохождения.

    QSO привязывается к региону по country (точное совпадение) или по
    локатору — к ближайшему административному центру в радиусе 350 км.
    Зарубежные записи не попадают в сводку.
    """
    try:
        regions = json.loads(Path(regions_path).read_text(encoding="utf-8"))
        centers = [
            (r["name"], float(r["lat"]), float(r["lon"])) for r in regions
        ]
        qsos = db.query()
    except Exception:  # noqa: BLE001
        return None

    status = {
        name: {"qso": 0, "confirmed": 0, "bands": [], "last": "", "calls": []}
        for name, _lat, _lon in centers
    }
    alias = {name.lower(): name for name, _lat, _lon in centers}
    for name, _lat, _lon in centers:
        for short in (
            name.replace(tr("Республика "), ""),
            name.replace(tr(" область"), ""),
            name.replace(tr(" край"), ""),
            name.replace(tr(" автономный округ"), tr(" АО")),
        ):
            alias[short.lower()] = name

    for qso in qsos:
        region = None
        country = (qso.get("country") or "").strip().lower()
        if country in alias:
            region = alias[country]
        elif country and not any(
            token in country for token in ("рос", "rus", "cccp", "ussr")
        ):
            continue
        if region is None:
            latlon = grid_to_latlon(str(qso.get("grid") or ""))
            if latlon is None:
                continue
            best_name, best_km = None, 1e9
            for name, lat, lon in centers:
                km = distance_km(latlon[0], latlon[1], lat, lon)
                if km < best_km:
                    best_name, best_km = name, km
            if best_name is not None and best_km <= 350.0:
                region = best_name
        if region is None:
            continue

        rec = status[region]
        rec["qso"] += 1
        if str(qso.get("qsl_recv") or "").upper() == "Y":
            rec["confirmed"] += 1
        band = (qso.get("band") or "").strip()
        if band and band not in rec["bands"]:
            rec["bands"].append(band)
        day = (qso.get("qso_date") or "").strip()
        if day > rec["last"]:
            rec["last"] = day
        call = (qso.get("callsign") or "").strip().upper()
        if call and call not in rec["calls"] and len(rec["calls"]) < 5:
            rec["calls"].append(call)

    return {
        "updated": now_utc().strftime("%Y-%m-%d %H:%M UTC"),
        "total_qso": len(qsos),
        "regions": status,
    }


def parse_awards(text: str) -> dict[str, set[str]]:
    """Извлекает коды наград из строки вида «RDA: MO-01, IOTA: EU-001»."""
    found: dict[str, set[str]] = {}
    for match in AWARD_RE.finditer(text or ""):
        category = match.group(1).upper()
        code = match.group(2).upper().strip("-/")
        if len(code) >= 2:
            found.setdefault(category, set()).add(code)
    return found


def canonical_band(value) -> str:
    """Приводит название диапазона к виду '20m', насколько это возможно."""
    text = str(value or "").strip()
    if not text:
        return ""
    for name in BANDS:
        if name.lower() == text.lower():
            return name
    match = re.fullmatch(r"(\d+)\s*[mM]", text)
    if match:
        candidate = match.group(1) + "m"
        for name in BANDS:
            if name.lower() == candidate.lower():
                return name
    return text.upper()


def parse_date_input(text: str) -> str:
    """Принимает дату в нескольких форматах, возвращает ISO (ГГГГ-ММ-ДД)."""
    text = (text or "").strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y%m%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(tr("Дата должна быть в формате ГГГГ-ММ-ДД (например, 2026-11-07)."))


def parse_time_input(text: str) -> str:
    """Принимает время ЧЧ:ММ / ЧЧ:ММ:СС / ЧЧММ, возвращает ЧЧ:ММ."""
    text = (text or "").strip()
    for fmt in ("%H:%M", "%H:%M:%S", "%H%M", "%H%M%S"):
        try:
            return datetime.strptime(text, fmt).strftime("%H:%M")
        except ValueError:
            continue
    raise ValueError(tr("Время должно быть в формате ЧЧ:ММ (например, 14:32)."))


def normalize_qso(data: dict) -> dict:
    """Проверяет и приводит QSO к единому виду. Бросает ValueError."""
    qso: dict = {}
    for field in FIELDS:
        value = data.get(field, "")
        qso[field] = "" if value is None else str(value).strip()

    callsign = re.sub(r"\s+", "", qso["callsign"]).upper()
    if not callsign:
        raise ValueError(tr("Укажите позывной корреспондента."))
    if not CALLSIGN_RE.fullmatch(callsign) or not re.search(r"[A-Z]", callsign):
        raise ValueError(
            tr("Некорректный позывной. Допустимы латинские буквы, цифры и «/» "
            "(например, R1ABC или R1ABC/P).")
        )
    qso["callsign"] = callsign

    qso["qso_date"] = (
        parse_date_input(qso["qso_date"]) if qso["qso_date"] else today_iso()
    )
    qso["time_on"] = (
        parse_time_input(qso["time_on"]) if qso["time_on"] else current_time_hm()
    )
    qso["time_off"] = (
        parse_time_input(qso["time_off"]) if qso["time_off"] else ""
    )

    band = canonical_band(qso["band"])
    freq = None
    raw_freq = qso["freq"].replace(",", ".").replace(" ", "")
    if raw_freq:
        try:
            freq = float(raw_freq)
        except ValueError:
            raise ValueError(tr("Частота должна быть числом в МГц (например, 14.074)."))
        if not (0 < freq < 100000):
            raise ValueError(tr("Частота должна быть больше 0 и меньше 100000 МГц."))
    if not band and freq:
        band = band_from_freq(freq)
        if not band:
            raise ValueError(
                tr("Не удалось определить диапазон по частоте. Выберите диапазон вручную.")
            )
    if not band:
        raise ValueError(tr("Укажите диапазон или частоту."))
    qso["band"] = band
    qso["freq"] = freq

    mode = qso["mode"].upper()
    if not mode:
        raise ValueError(tr("Укажите моду (SSB, CW, FT8 и т. д.)."))
    qso["mode"] = mode

    qso["grid"] = qso["grid"].upper()
    if qso["grid"] and not GRID_RE.fullmatch(qso["grid"]):
        raise ValueError(tr("QTH-локатор должен быть в формате KO85 или KO85AB."))

    qso["rst_sent"] = qso["rst_sent"].upper()
    qso["rst_recv"] = qso["rst_recv"].upper()

    def yes_no(value: str) -> str:
        text = str(value or "").strip().upper()
        return "Y" if text in {"Y", "YES", "ДА", "1", "TRUE"} else ""

    qso["qsl_sent"] = yes_no(qso["qsl_sent"])
    qso["qsl_recv"] = yes_no(qso["qsl_recv"])
    for field in ("qsl_sent_date", "qsl_recv_date"):
        qso[field] = (
            parse_date_input(qso[field]) if qso[field] else ""
        )

    via = tr_reverse(str(qso["qsl_via"] or "").strip())
    via = QSL_VIA_ALIASES.get(via.casefold(), via)
    qso["qsl_via"] = via if via in QSL_VIA else ""
    qso["awards"] = " ".join(str(qso["awards"] or "").split())
    return qso


# ---------------------------------------------------------------------------
# ADIF
# ---------------------------------------------------------------------------

def _adif_field(tag: str, value) -> str:
    text = "" if value is None else str(value)
    return f"<{tag}:{len(text)}>{text}"


def _single_line(value) -> str:
    return " ".join(str(value or "").split())


def export_adif(qsos: list[dict]) -> str:
    """Формирует текст ADIF (.adi) для списка QSO."""
    header = "".join([
        _adif_field("ADIF_VER", "3.1.4"),
        _adif_field("PROGRAMID", APP_ID),
        _adif_field("PROGRAMVERSION", APP_VERSION),
        _adif_field("CREATED_TIMESTAMP", now_utc().strftime("%Y%m%d %H%M%S")),
        "<EOH>",
    ])

    records: list[str] = []
    for qso in qsos:
        parts: list[str] = []

        def add(tag: str, value) -> None:
            if value is not None and str(value) != "":
                parts.append(_adif_field(tag, value))

        add("CALL", qso.get("callsign"))
        add("QSO_DATE", str(qso.get("qso_date", "")).replace("-", ""))
        add("TIME_ON", str(qso.get("time_on", "")).replace(":", ""))
        add("TIME_OFF", str(qso.get("time_off", "")).replace(":", ""))
        add("BAND", qso.get("band"))
        add("FREQ", format_freq(qso.get("freq")))
        add("MODE", qso.get("mode"))
        add("RST_SENT", qso.get("rst_sent"))
        add("RST_RCVD", qso.get("rst_recv"))
        add("NAME", _single_line(qso.get("name")))
        add("QTH", _single_line(qso.get("qth")))
        add("GRIDSQUARE", qso.get("grid"))
        add("COUNTRY", _single_line(qso.get("country")))
        add("TX_PWR", _single_line(qso.get("power")))
        add("OPERATOR", _single_line(qso.get("operator")))
        add("COMMENT", _single_line(qso.get("comment")))

        sent = str(qso.get("qsl_sent") or "").upper() == "Y"
        recv = str(qso.get("qsl_recv") or "").upper() == "Y"
        sent_date = str(qso.get("qsl_sent_date") or "").replace("-", "")
        recv_date = str(qso.get("qsl_recv_date") or "").replace("-", "")
        via = qso.get("qsl_via") or ""
        if via == "LoTW":
            if sent:
                add("LOTW_QSL_SENT", "Y")
                add("LOTW_QSLSDATE", sent_date)
            if recv:
                add("LOTW_QSL_RCVD", "Y")
                add("LOTW_QSLRDATE", recv_date)
        elif via == "eQSL":
            if sent:
                add("EQSL_QSL_SENT", "Y")
                add("EQSL_QSLSDATE", sent_date)
            if recv:
                add("EQSL_QSL_RCVD", "Y")
                add("EQSL_QSLRDATE", recv_date)
        else:
            if sent:
                add("QSL_SENT", "Y")
                add("QSLSDATE", sent_date)
            if recv:
                add("QSL_RCVD", "Y")
                add("QSLRDATE", recv_date)

        for category, codes in sorted(
            parse_awards(qso.get("awards")).items()
        ):
            add(category, ",".join(sorted(codes)))

        records.append(" ".join(parts) + " <EOR>")

    return header + "\n\n" + "\n\n".join(records) + "\n"


def parse_adif(text: str) -> list[dict]:
    """Разбирает ADI-текст в список словарей с полями ADIF (ключи в верхнем регистре)."""
    records: list[dict] = []
    current: dict = {}
    pos = 0
    text = (text or "").lstrip("\ufeff")

    while True:
        match = ADIF_TAG_RE.search(text, pos)
        if not match:
            break
        tag = match.group(1).upper()
        length = match.group(2)
        value_start = match.end()

        if tag == "EOH":
            current = {}
            pos = value_start
            continue
        if tag == "EOR":
            if current:
                records.append(current)
            current = {}
            pos = value_start
            continue
        if length is None:
            pos = value_start
            continue

        count = int(length)
        current[tag] = text[value_start:value_start + count]
        pos = value_start + count

    if current:
        records.append(current)
    return records


def _adif_date_to_iso(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) < 8:
        return ""
    try:
        return datetime.strptime(digits[:8], "%Y%m%d").date().isoformat()
    except ValueError:
        return ""


def _adif_time_to_hm(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) < 4:
        return ""
    return f"{digits[0:2]}:{digits[2:4]}"


def qso_from_adif(record: dict) -> dict:
    """Преобразует одну ADIF-запись в QSO журнала."""

    def get(*names: str) -> str:
        for name in names:
            value = record.get(name)
            if value not in (None, ""):
                return str(value)
        return ""

    qso_date = _adif_date_to_iso(get("QSO_DATE"))
    if not qso_date:
        raise ValueError(tr("В записи ADIF отсутствует корректная дата QSO_DATE."))

    mode = get("MODE").upper()
    submode = get("SUBMODE").upper()
    if submode and (submode in MODES or submode in {"FT2", "FST4", "Q65"}):
        mode = submode
    if mode in {"USB", "LSB", "PHONE"}:
        mode = "SSB"

    def sent_yes(*tags: str) -> str:
        for tag in tags:
            if get(tag).strip().upper() in {"Y", "YES", "1", "TRUE"}:
                return "Y"
        return ""

    # В одной ADIF-записи могут быть отметки сразу по нескольким системам.
    # Раньше сохранялась только первая (бумажная) — теперь флаги объединяются.
    qsl_sources: list[tuple[str, str, str, str, str]] = []
    for via, sent_tag, recv_tag, sent_date_tag, recv_date_tag in (
        (tr("Бумага"), "QSL_SENT", "QSL_RCVD", "QSLSDATE", "QSLRDATE"),
        (
            "LoTW", "LOTW_QSL_SENT", "LOTW_QSL_RCVD",
            "LOTW_QSLSDATE", "LOTW_QSLRDATE",
        ),
        (
            "eQSL", "EQSL_QSL_SENT", "EQSL_QSL_RCVD",
            "EQSL_QSLSDATE", "EQSL_QSLRDATE",
        ),
    ):
        sent = sent_yes(sent_tag)
        recv = sent_yes(recv_tag)
        if sent or recv:
            qsl_sources.append((
                via, sent, recv,
                _adif_date_to_iso(get(sent_date_tag)),
                _adif_date_to_iso(get(recv_date_tag)),
            ))
    qsl_sent = "Y" if any(item[1] for item in qsl_sources) else ""
    qsl_recv = "Y" if any(item[2] for item in qsl_sources) else ""
    qsl_via = qsl_sent_date = qsl_recv_date = ""
    if qsl_sources:
        best = next((item for item in qsl_sources if item[2]), None)
        if best is None:
            best = next(
                (item for item in qsl_sources if item[1]), qsl_sources[0]
            )
        qsl_via = best[0]
        qsl_sent_date = best[3] or next(
            (item[3] for item in qsl_sources if item[3]), ""
        )
        qsl_recv_date = best[4] if qsl_recv else ""

    data = {
        "callsign": get("CALL"),
        "qso_date": qso_date,
        "time_on": _adif_time_to_hm(get("TIME_ON")) or "00:00",
        "time_off": _adif_time_to_hm(get("TIME_OFF")),
        "band": get("BAND"),
        "freq": get("FREQ"),
        "mode": mode,
        "rst_sent": get("RST_SENT"),
        "rst_recv": get("RST_RCVD"),
        "name": get("NAME"),
        "qth": get("QTH"),
        "grid": get("GRIDSQUARE"),
        "country": get("COUNTRY"),
        "power": get("TX_PWR"),
        "operator": get("OPERATOR"),
        "comment": get("COMMENT", "NOTES"),
        "qsl_sent": qsl_sent,
        "qsl_sent_date": qsl_sent_date,
        "qsl_recv": qsl_recv,
        "qsl_recv_date": qsl_recv_date,
        "qsl_via": qsl_via,
        "awards": ", ".join(
            f"{tag}:{get(tag)}"
            for tag in ("RDA", "RAFA", "IOTA", "WFF")
            if get(tag)
        ),
    }
    return normalize_qso(data)


# ---------------------------------------------------------------------------
# UDP-приём WSJT-X / JTDX
# ---------------------------------------------------------------------------

UDP_MAGIC = b"WSJT-X"
UDP_TYPE_DECODE = 2
UDP_TYPE_QSO = 3
# После magic идут два отдельных байта: версия протокола и тип пакета.
UDP_VERSIONS = (1, 2)


def parse_wsjt_udp(data: bytes) -> tuple[int, dict[str, str]] | None:
    """Разбирает датаграмму WSJT-X: тип пакета и ADIF-поля."""
    if not data or not data.startswith(UDP_MAGIC) or len(data) < 9:
        return None
    if data[6] not in UDP_VERSIONS:
        return None
    kind = data[7]
    if kind not in (UDP_TYPE_DECODE, UDP_TYPE_QSO):
        return None
    body = data[8:].decode("utf-8", errors="replace")
    records = parse_adif(body)
    if not records:
        return None
    return kind, records[0]


class UdpMonitor:
    """Слушает UDP-пакеты WSJT-X/JTDX в фоновом потоке."""

    def __init__(self, host: str = "127.0.0.1", port: int = 2237) -> None:
        self.host = host
        self.port = int(port)
        self.socket: socket.socket | None = None
        self.error = ""
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._queue: queue.Queue = queue.Queue()

    @property
    def active(self) -> bool:
        return self.socket is not None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        sock: socket.socket | None = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.host, self.port))
            sock.settimeout(0.5)
        except OSError as exc:
            self.error = str(exc) or exc.__class__.__name__
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
            return
        self.socket = sock
        self.error = ""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                data, _address = self.socket.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError as exc:
                if not self._stop.is_set():
                    self._queue.put(("error", str(exc)))
                break
            parsed = parse_wsjt_udp(data)
            if parsed is None:
                continue
            kind, record = parsed
            if kind in (UDP_TYPE_DECODE, UDP_TYPE_QSO):
                self._queue.put((kind, record))

    def drain(self) -> list[tuple]:
        events: list[tuple] = []
        while True:
            try:
                events.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return events

    def close(self) -> None:
        self._stop.set()
        sock = self.socket
        self.socket = None
        self._thread = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# DX-кластеры: приём спотов по telnet
# ---------------------------------------------------------------------------

CLUSTER_DEFAULT_HOST = "dxc.w1nr.net"
CLUSTER_DEFAULT_PORT = 23
CLUSTER_MAX_SPOTS = 200
CLUSTER_TTL_SECONDS = 30 * 60
CLUSTER_RECONNECT_SECONDS = 5
CLUSTER_BAND_AUTO = ""  # брать диапазон из формы QSO или частоты CAT
CLUSTER_BAND_LABEL = "Из формы QSO"
CLUSTER_SPOT_RE = re.compile(
    r"^\s*DX\s+DE\s+(?P<spotter>[A-Z0-9/]{3,20})\s*:\s*"
    r"(?P<freq>\d{1,6}(?:[.,]\d+)?)\s+"
    r"(?P<call>[A-Z0-9/]{3,20})\b(?P<rest>.*)$",
    re.IGNORECASE,
)
CLUSTER_TIME_RE = re.compile(r"\b(\d{2})(\d{2})Z?\b")
CLUSTER_GRID_RE = re.compile(r"\b([A-R]{2}\d{2}(?:[A-X]{2})?)\b")
CLUSTER_MODE_WORDS = (
    "FT8", "FT4", "CW", "SSB", "USB", "LSB", "RTTY",
    "PSK31", "PSK63", "JT65", "JT9", "PACKET", "AM", "FM",
    "OLIVIA", "HELL", "SSTV",
)


@dataclass(frozen=True)
class ClusterSpot:
    """Один спот DX-кластера."""

    callsign: str
    freq: float
    band: str
    spotter: str
    comment: str
    time_utc: str
    timestamp: float
    mode: str = ""
    grid: str = ""

    @property
    def key(self) -> tuple[str, float, str, str]:
        return (self.callsign, round(self.freq, 3), self.spotter, self.time_utc)


def parse_cluster_spot(
    line: str, *, timestamp: float | None = None
) -> ClusterSpot | None:
    """Разбирает строку telnet-потока DX-кластера.

    Типичный формат: ``DX de W3RGA:     14074.0  K1ABC   FT8    1234Z``.
    В спотах кластера частота обычно указана в кГц (14074.0 = 14.074 МГц);
    значения меньше 1000 трактуются как МГц. Возвращает None для служебных
    строк и некорректных спотов.
    """
    match = CLUSTER_SPOT_RE.match(str(line or ""))
    if match is None:
        return None
    try:
        raw_freq = float(match.group("freq").replace(",", "."))
    except ValueError:
        return None
    freq = raw_freq / 1000.0 if raw_freq >= 1000.0 else raw_freq
    if not 0.5 <= freq <= 10000.0:
        return None

    call = clean_callsign(match.group("call"))
    if not valid_callsign(call):
        return None
    spotter = clean_callsign(match.group("spotter"))
    if not valid_callsign(spotter):
        spotter = ""

    rest = str(match.group("rest") or "").strip()
    time_utc = now_utc().strftime("%H:%M")
    times = list(CLUSTER_TIME_RE.finditer(rest))
    if times:
        last = times[-1]
        hour, minute = int(last.group(1)), int(last.group(2))
        if hour < 24 and minute < 60:
            time_utc = f"{hour:02d}:{minute:02d}"
        rest = (rest[:last.start()] + " " + rest[last.end():]).strip()

    mode = ""
    upper = rest.upper()
    for word in CLUSTER_MODE_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", upper):
            mode = "SSB" if word in ("USB", "LSB") else word
            break

    grid = ""
    grid_match = CLUSTER_GRID_RE.search(upper)
    if grid_match is not None:
        grid = grid_match.group(1)

    comment = re.sub(r"[\x00-\x1f\x7f]", "", rest.lstrip("# "))
    comment = re.sub(r"\s+", " ", comment.strip())[:160]
    return ClusterSpot(
        callsign=call,
        freq=freq,
        band=band_from_freq(freq),
        spotter=spotter,
        comment=comment,
        time_utc=time_utc,
        timestamp=time.time() if timestamp is None else float(timestamp),
        mode=mode,
        grid=grid,
    )


def build_cluster_worked_index(db: LogbookDB) -> dict[str, dict]:
    """Индекс previous QSO по позывным и базовым позывным для метки «нужный»."""
    exact: dict[str, dict] = {}
    base_index: dict[str, dict] = {}

    def _add(store: dict, key: str, qso: dict) -> None:
        rec = store.setdefault(
            key, {"count": 0, "bands": set(), "modes": set()}
        )
        rec["count"] += 1
        band = str(qso.get("band") or "").strip().upper()
        if band:
            rec["bands"].add(band)
        mode = str(qso.get("mode") or "").strip().upper()
        if mode:
            rec["modes"].add(mode)

    for qso in db.query():
        call = clean_callsign(qso.get("callsign"))
        if not call:
            continue
        base = call.split("/", 1)[0]
        _add(exact, call, qso)
        _add(base_index, call, qso)
        if base != call:
            _add(base_index, base, qso)

    index = dict(base_index)
    index.update(exact)
    return index


def cluster_spot_info(
    spot: ClusterSpot,
    index: dict[str, dict],
    my_callsign: str = "",
    my_grid: str = "",
) -> dict:
    """Определяет метки «нужный», «DX», «свой», расстояние и азимут спота."""
    call = spot.callsign
    base = call.split("/", 1)[0]
    summary = index.get(call) or index.get(base) or {
        "count": 0, "bands": set(), "modes": set(),
    }
    count = int(summary.get("count", 0))
    bands = summary.get("bands", set())
    modes = summary.get("modes", set())
    new_call = count == 0
    new_band = bool(spot.band) and spot.band.upper() not in bands
    new_mode = bool(spot.mode) and spot.mode.upper() not in modes
    needed = new_call or new_band or new_mode

    my_base = clean_callsign(my_callsign).split("/", 1)[0]
    own = bool(my_base) and (
        call == my_base or base == my_base or call.startswith(my_base + "/")
    )

    km: float | None = None
    azimuth: float | None = None
    if my_grid and spot.grid:
        origin = grid_to_latlon(my_grid)
        target = grid_to_latlon(spot.grid)
        if origin is not None and target is not None:
            km = distance_km(origin[0], origin[1], target[0], target[1])
            azimuth = bearing_deg(origin[0], origin[1], target[0], target[1])

    if km is not None:
        dx = km >= 1000.0
    else:
        # Без локатора в споте используем грубую оценку по первой букве
        # префикса: своя страна обычно начинается с той же буквы.
        dx = bool(my_base) and bool(base) and base[0] != my_base[0]

    labels: list[str] = []
    if own:
        status = tr("свой")
    elif needed:
        status = tr("нужный")
        if new_call:
            labels.append(tr("новый позывной"))
        elif new_band:
            labels.append(tr("новый диапазон"))
        if new_mode and not new_call:
            labels.append(tr("новая мода"))
    elif count:
        status = tr("работано")
    else:
        status = "—"
    if labels:
        status += ": " + ", ".join(labels)

    geo = ""
    if km is not None:
        geo = f"{round(km)}{tr(KEYS[647])}{round(azimuth or 0)}°"
    return {
        "needed": needed,
        "new_call": new_call,
        "new_band": new_band,
        "new_mode": new_mode,
        "own": own,
        "dx": dx,
        "worked": count,
        "km": km,
        "azimuth": azimuth,
        "geo": geo,
        "status": status,
    }


def cluster_filter_spots(
    spots: list[ClusterSpot],
    infos: dict[tuple, dict],
    *,
    band: str = "",
    only_needed: bool = False,
    only_dx: bool = False,
    hide_own: bool = False,
) -> list[tuple[ClusterSpot, dict]]:
    """Применяет фильтры окна кластера к списку спотов."""
    result: list[tuple[ClusterSpot, dict]] = []
    band = (band or "").strip().upper()
    if band == ALL.upper():
        band = ""
    for spot in spots:
        if band and spot.band.upper() != band:
            continue
        info = infos.get(spot.key)
        if info is None:
            continue
        if only_needed and not info["needed"]:
            continue
        if only_dx and not info["dx"]:
            continue
        if hide_own and info["own"]:
            continue
        result.append((spot, info))
    return result


class ClusterMonitor:
    """Фоновый telnet-клиент DX-кластера с авто-переподключением."""

    def __init__(
        self,
        host: str = CLUSTER_DEFAULT_HOST,
        port: int = CLUSTER_DEFAULT_PORT,
        user: str = "",
        max_spots: int = CLUSTER_MAX_SPOTS,
        ttl: float = CLUSTER_TTL_SECONDS,
        reconnect_delay: float = CLUSTER_RECONNECT_SECONDS,
        connect_factory=None,
    ) -> None:
        self.host = (host or CLUSTER_DEFAULT_HOST).strip()
        self.port = int(port or CLUSTER_DEFAULT_PORT)
        self.user = (user or "").strip()
        self.max_spots = int(max_spots)
        self.ttl = float(ttl)
        self.reconnect_delay = float(reconnect_delay)
        self.connect_factory = connect_factory or socket.create_connection
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock = None
        self.spots: list[ClusterSpot] = []
        self._keys: set[tuple] = set()
        self.state = "idle"
        self.error = ""
        self.last_update = 0.0

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def status_text(self) -> str:
        if not self.active:
            return tr("Кластер: выключен")
        if self.state == "connected":
            return f"{tr(KEYS[648])}{self.host}:{self.port} · {len(self.spots)}{tr(KEYS[649])}"
        if self.state == "connecting":
            return f"{tr(KEYS[650])}{self.host}:{self.port}…"
        return tr("Кластер: переподключение") + (
            f" ({self.error})" if self.error else ""
        )

    def start(self) -> None:
        if self.active:
            return
        self._stop.clear()
        self.state = "connecting"
        self.error = ""
        self._thread = threading.Thread(
            target=self._run, name="DXClusterMonitor", daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        thread = self._thread
        if (
            thread is not None
            and thread.is_alive()
            and thread is not threading.current_thread()
        ):
            thread.join(timeout=2.0)
        self._thread = None
        self.state = "idle"
        with self._lock:
            self.spots = []
            self._keys = set()

    def feed_line(
        self, line: str, *, timestamp: float | None = None
    ) -> ClusterSpot | None:
        """Добавляет разобранный спот в буфер (с дедупликацией и TTL)."""
        spot = parse_cluster_spot(line, timestamp=timestamp)
        if spot is None:
            return None
        now = spot.timestamp
        with self._lock:
            self.spots = [
                item for item in self.spots
                if now - item.timestamp <= self.ttl
            ]
            if spot.key in self._keys:
                return None
            self.spots.insert(0, spot)
            del self.spots[self.max_spots:]
            self._keys = {item.key for item in self.spots}
            self.last_update = now
        return spot

    def spots_snapshot(self) -> list[ClusterSpot]:
        with self._lock:
            now = time.time()
            fresh = [
                item for item in self.spots
                if now - item.timestamp <= self.ttl
            ]
            if len(fresh) != len(self.spots):
                self.spots = fresh
                self._keys = {item.key for item in fresh}
            return list(fresh)

    def _connect(self):
        sock = self.connect_factory((self.host, self.port), timeout=6.0)
        try:
            sock.settimeout(1.0)
        except (AttributeError, OSError):
            pass
        return sock

    def _run(self) -> None:
        while not self._stop.is_set():
            self.state = "connecting"
            try:
                sock = self._connect()
            except (OSError, ValueError) as exc:
                self.state = "error"
                self.error = str(exc) or exc.__class__.__name__
                if self._stop.wait(self.reconnect_delay):
                    break
                continue

            with self._lock:
                self._sock = sock
            self.state = "connected"
            self.error = ""
            try:
                for line in self._iter_lines(sock):
                    low = line.lower()
                    # DXSpider не пускает второй вход под тем же позывным:
                    # советует добавить SSID (CALL-1, CALL-2, ...).
                    if "sorry" in low and (
                        "connected to me" in low
                        or "invalid callsign" in low
                    ):
                        self.state = "error"
                        self.error = line
                        if (
                            "connected to me" in low
                            and self.user
                            and not re.search(r"-\d+$", self.user)
                        ):
                            self.user = self.user + "-1"
                        break
                    self.feed_line(line)
            except (OSError, ValueError) as exc:
                if not self._stop.is_set():
                    self.state = "error"
                    self.error = str(exc) or exc.__class__.__name__
            finally:
                try:
                    sock.close()
                except OSError:
                    pass
                with self._lock:
                    self._sock = None
            if not self._stop.is_set():
                if self.state == "connected":
                    self.state = "error"
                    self.error = tr("соединение закрыто")
                if self._stop.wait(self.reconnect_delay):
                    break

    def _iter_lines(self, sock):
        """Читает строки из сокета через select/recv (без бага makefile на Windows)."""
        buffer = bytearray()
        login_sent = False
        while not self._stop.is_set():
            try:
                if hasattr(sock, "fileno"):
                    try:
                        ready, _, _ = select.select([sock], [], [], 0.5)
                    except (OSError, ValueError):
                        return
                    if not ready:
                        continue
                chunk = sock.recv(4096)
            except (socket.timeout, TimeoutError, InterruptedError):
                continue
            except OSError:
                return
            if not chunk:
                break
            buffer.extend(chunk)
            # Большинство DXSpider-узлов присылают «login:» без перевода строки
            # и ждут позывной, прежде чем открыть поток спотов.
            if self.user and not login_sent:
                lower = bytes(buffer[-256:]).lower()
                if b"login:" in lower or b"call:" in lower:
                    try:
                        sock.sendall(
                            (self.user + "\r\n").encode("ascii", "replace")
                        )
                    except OSError:
                        return
                    login_sent = True
                    # Убираем приглашение без перевода строки, чтобы первый
                    # спот не склеился с текстом «login: ».
                    for prompt in (b"login:", b"call:"):
                        pos = bytes(buffer).lower().rfind(prompt)
                        if pos >= 0:
                            del buffer[pos:]
            while True:
                index = buffer.find(b"\n")
                if index < 0:
                    break
                raw = bytes(buffer[:index]).rstrip(b"\r")
                del buffer[:index + 1]
                line = raw.decode("utf-8", errors="replace")
                if line and len(line) <= 4096:
                    yield line
        if buffer and not self._stop.is_set():
            line = bytes(buffer).rstrip(b"\r").decode("utf-8", errors="replace")
            if line and len(line) <= 4096:
                yield line


def local_lan_ip() -> str:
    """Локальный IP-адрес ПК в сети Wi-Fi (без реального трафика)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        sock.close()


MAX_PHONE_BODY = 5 * 1024 * 1024  # защита от случайной огромной отправки


def phone_setup_uri(addr: str, token: str) -> str:
    """Ссылка для QR-кода: телефон откроет приложение с готовыми настройками."""
    return "radiolog://setup?" + urllib.parse.urlencode({
        "addr": addr,
        "token": token,
    })


class PhoneSyncHandler(BaseHTTPRequestHandler):
    """HTTP-обработчик для телефона: приём ADIF и выдача странички."""

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _authorized(self) -> bool:
        query = urllib.parse.parse_qs(
            urllib.parse.urlparse(self.path).query
        )
        token = self.server.token or ""
        if not token:
            return False
        return hmac.compare_digest(query.get("token", [""])[0], token)

    def do_OPTIONS(self) -> None:  # noqa: N802 - имя метода http.server
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path == "/ping":
            self._send_json(200, {"ok": True, "app": APP_NAME})
            return
        if path == "/app":
            page = Path(self.server.html_path)
            try:
                body = page.read_bytes()
            except OSError:
                self._send_json(404, {"error": tr("phone_qso.html не найден")})
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path != "/adi":
            self._send_json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length > MAX_PHONE_BODY:
            self._send_json(413, {"error": tr("ADIF слишком большой")})
            return
        # Тело читаем всегда, иначе клиент получает RST вместо ответа 403.
        raw = self.rfile.read(length) if length else b""
        if not self._authorized():
            self._send_json(403, {"error": tr("неверный токен")})
            return
        text = raw.decode("utf-8", errors="replace")
        added, duplicates, errors = self.server.app.phone_process_adif(text)
        self._send_json(200, {
            "added": added, "duplicates": duplicates, "errors": errors,
        })


class PhoneSyncHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, app, token: str, html_path: str) -> None:
        self.app = app
        self.token = token
        self.html_path = html_path
        super().__init__(address, PhoneSyncHandler)


class PhoneSyncServer:
    """Небольшой HTTP-сервер в журнале для приёма QSO с телефона."""

    def __init__(self, app: "RadioLogApp", token: str, html_path: str) -> None:
        self.app = app
        self.token = token
        self.html_path = html_path
        self.httpd: PhoneSyncHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.error = ""

    @property
    def active(self) -> bool:
        return self.httpd is not None

    def start(self, host: str = "0.0.0.0", port: int = 8765) -> None:
        if self.active:
            return
        try:
            self.httpd = PhoneSyncHTTPServer(
                (host, port), self.app, self.token, self.html_path
            )
        except OSError as exc:
            self.httpd = None
            self.error = str(exc) or exc.__class__.__name__
            return
        self.error = ""
        self.thread = threading.Thread(
            target=self.httpd.serve_forever,
            kwargs={"poll_interval": 0.3},
            daemon=True,
        )
        self.thread.start()

    def close(self) -> None:
        server = self.httpd
        self.httpd = None
        if server is not None:
            try:
                server.shutdown()
            except Exception:  # noqa: BLE001 - закрытие не должно падать
                pass
            try:
                server.server_close()
            except OSError:
                pass
        thread = self.thread
        self.thread = None
        if thread is not None:
            thread.join(timeout=2)


def read_text_file(path: str | Path) -> str:
    """Читает текстовый файл, пробуя UTF-8, затем Windows-1251."""
    raw = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "cp1251", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Поиск позывного (callbook)
# ---------------------------------------------------------------------------

CALLBOOK_FIELDS = ("name", "qth", "grid", "country")
FIELD_TITLES = {
    "name": "Имя",
    "qth": "QTH",
    "grid": "QTH-локатор",
    "country": "Страна",
}

MONTHS_RU = {
    "jan": "01", "feb": "02", "mar": "03", "apr": "04",
    "may": "05", "jun": "06", "jul": "07", "aug": "08",
    "sep": "09", "oct": "10", "nov": "11", "dec": "12",
}


class CallbookError(Exception):
    """Ошибка поиска позывного с текстом, понятным пользователю."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


def default_config_path() -> Path:
    """Путь к локальному файлу настроек (не к базе журнала)."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "RadioLog" / "settings.json"
    return Path.home() / ".config" / "radio_log" / "settings.json"


_SSL_CONTEXT: ssl.SSLContext | None = None
_SSL_CONTEXT_READY = False


def http_ssl_context() -> ssl.SSLContext | None:
    """Контекст HTTPS: certifi (если установлен), иначе системные корни.

    Certifi не является обязательной зависимостью, но часто идёт вместе
    с Python и содержит более свежий набор корневых сертификатов.
    """
    global _SSL_CONTEXT, _SSL_CONTEXT_READY
    if not _SSL_CONTEXT_READY:
        _SSL_CONTEXT_READY = True
        try:
            import certifi

            _SSL_CONTEXT = ssl.create_default_context(
                cafile=certifi.where()
            )
        except Exception:  # noqa: BLE001 - без certifi работаем как раньше
            _SSL_CONTEXT = None
    return _SSL_CONTEXT


@dataclass
class LookupSettings:
    """Настройки источников данных о позывных."""

    qrz_user: str = ""
    qrz_password: str = ""
    qrz_agent: str = f"{APP_ID} {APP_VERSION}"
    qrz_public_fallback: bool = True
    hamqth_user: str = ""
    hamqth_password: str = ""
    hamlog_enabled: bool = True
    # Настройки трансивера CAT (совместимость)
    g90_port: str = ""
    g90_baud: int = 19200
    g90_autoconnect: bool = False
    # Настройки трансивера CAT (новые)
    rig_model: str = "g90"
    rig_port: str = ""
    rig_baud: int = 19200
    rig_autoconnect: bool = False
    jtdx_adif_path: str = ""
    jtdx_autosave: bool = True
    # Приём QSO по UDP от WSJT-X / JTDX
    udp_enabled: bool = False
    udp_host: str = "127.0.0.1"
    udp_port: int = 2237
    udp_autosave: bool = True
    # Приём полевых QSO с телефона по локальной сети
    phone_sync_enabled: bool = False
    phone_sync_port: int = 8765
    phone_sync_token: str = ""
    # DX-кластер (telnet-споты)
    cluster_enabled: bool = False
    cluster_host: str = CLUSTER_DEFAULT_HOST
    cluster_port: int = CLUSTER_DEFAULT_PORT
    cluster_user: str = ""
    cluster_band: str = ALL
    cluster_only_needed: bool = False
    cluster_only_dx: bool = False
    cluster_hide_own: bool = False
    dark_theme: bool = True
    theme: str = ""
    ui_scale: int = 100
    language: str = "ru"
    map_geometry: str = ""
    stats_geometry: str = ""
    contest_geometry: str = ""
    my_callsign: str = ""
    my_qth: str = ""
    my_grid: str = ""
    my_power: str = ""
    my_rig: str = ""
    hamlog_api_key: str = ""
    station_profiles: str = ""  # JSON-список профилей станции
    active_profile: str = ""    # позывной активного профиля
    update_url: str = ""
    update_auto_check: bool = True

    @classmethod
    def load(cls, path: str | Path | None = None) -> "LookupSettings":
        config_path = Path(path) if path is not None else default_config_path()
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        values: dict = {}
        for item in fields(cls):
            if item.name not in raw:
                continue
            value = raw[item.name]
            if isinstance(item.default, bool):
                values[item.name] = bool(value)
            elif isinstance(item.default, int):
                try:
                    values[item.name] = int(value)
                except (TypeError, ValueError):
                    values[item.name] = item.default
            else:
                values[item.name] = "" if value is None else str(value)
        return cls(**values)

    def save(self, path: str | Path | None = None) -> Path:
        config_path = Path(path) if path is not None else default_config_path()
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return config_path


# ---------------------------------------------------------------------------
# Профили станции и отправка QSO в HamLog.online
# ---------------------------------------------------------------------------

PROFILE_FIELDS = (
    "my_callsign", "my_qth", "my_grid", "my_power", "my_rig",
    "hamlog_api_key",
)


def profile_from_settings(settings: "LookupSettings") -> dict[str, str]:
    """Снимок текущих полей станции в виде профиля."""
    return {name: str(getattr(settings, name, "") or "") for name in PROFILE_FIELDS}


def load_profiles(settings: "LookupSettings") -> list[dict[str, str]]:
    """Читает список профилей; при первом запуске создаёт из текущих полей."""
    raw = settings.station_profiles or ""
    try:
        data = json.loads(raw) if raw else []
    except (ValueError, TypeError):
        data = []
    profiles: list[dict[str, str]] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                profiles.append({
                    name: str(item.get(name, "") or "") for name in PROFILE_FIELDS
                })
    if not profiles and not raw.strip():
        # При первом запуске (поле ещё не инициализировано) создаём один
        # профиль из текущих настроек. Явный пустой список "[]" означает,
        # что профили удалены пользователем, и остаётся пустым.
        profiles = [profile_from_settings(settings)]
    return profiles


def apply_profile(settings: "LookupSettings", callsign: str) -> bool:
    """Активирует профиль с данным позывным и копирует его в settings."""
    target = (callsign or "").strip().upper()
    for profile in load_profiles(settings):
        if profile["my_callsign"].strip().upper() == target:
            for name in PROFILE_FIELDS:
                setattr(settings, name, profile[name])
            settings.active_profile = profile["my_callsign"].strip().upper()
            return True
    return False


def sync_active_profile(settings: "LookupSettings") -> None:
    """Сохраняет текущие поля станции в активный профиль."""
    profiles = load_profiles(settings)
    active = (settings.active_profile or settings.my_callsign or "").strip().upper()
    snapshot = profile_from_settings(settings)
    for profile in profiles:
        if profile["my_callsign"].strip().upper() == active:
            profile.update(snapshot)
            settings.active_profile = snapshot["my_callsign"].upper()
            break
    else:
        if snapshot["my_callsign"]:
            profiles.append(snapshot)
            settings.active_profile = snapshot["my_callsign"].upper()
    settings.station_profiles = json.dumps(profiles, ensure_ascii=False)


def save_profiles(
    settings: "LookupSettings", profiles: list[dict[str, str]], active: str
) -> None:
    """Сохраняет список профилей и активирует выбранный."""
    settings.station_profiles = json.dumps(profiles, ensure_ascii=False)
    settings.active_profile = active
    settings.save()
    apply_profile(settings, active)


HAMLOG_API_URL = "https://hamlog.online/api/agent/"
HAMLOG_AUTH_URL = (
    "https://hamlog.online/account/loginagent.php?next=/account/agent.php"
)


def normalize_hamlog_key(value: str) -> str:
    """Принимает как готовый ключ, так и ссылку hamlogagent://setapikey."""
    text = (value or "").strip()
    if not text:
        return ""
    match = re.search(r"[?&]apikey=([^&#\s]+)", text, flags=re.IGNORECASE)
    if match:
        return urllib.parse.unquote(match.group(1))
    return text


def read_hamlog_agent_key() -> str:
    """Читает ключ из настроек официального HAMLOG Agent (Windows).

    Агент (QSettings) пишет значение в HKCU\\Software\\HAMLOG LLC\\
    HAMLOG Agent\\hamlog, параметр ``api_key``. Старые версии могли
    хранить его в корне под именем ``hamlog_api_key`` — пробуем и там.
    """
    if sys.platform != "win32":
        return ""
    try:
        import winreg

        candidates = (
            (r"Software\HAMLOG LLC\HAMLOG Agent\hamlog", "api_key"),
            (r"Software\HAMLOG LLC\HAMLOG Agent", "hamlog_api_key"),
        )
        for path, name in candidates:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                    value, _kind = winreg.QueryValueEx(key, name)
                result = normalize_hamlog_key(str(value or ""))
                if result:
                    return result
            except OSError:
                continue
    except Exception:  # noqa: BLE001 - агент может быть не установлен
        pass
    return ""


def _hamlog_error(result: dict) -> str | None:
    """Ищет ошибку и в корне ответа, и во вложенном объекте операции."""
    for candidate in (
        result,
        result.get("ADIFADD"), result.get("KEYSTATUS"),
    ):
        if isinstance(candidate, dict) and candidate.get("ERROR"):
            return str(candidate["ERROR"])
    return None


def hamlog_request(payload: dict, timeout: float = 12.0) -> dict:
    """POST-запрос к API агента HamLog.online."""
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        HAMLOG_API_URL,
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": f"{APP_ID} {APP_VERSION}",
        },
        method="POST",
    )
    with urllib.request.urlopen(
        request, timeout=timeout, context=http_ssl_context()
    ) as response:
        text = response.read().decode("utf-8", "replace")
    try:
        result = json.loads(text)
    except ValueError as exc:
        raise ValueError(tr("HamLog вернул некорректный JSON.")) from exc
    if not isinstance(result, dict):
        raise ValueError(tr("HamLog вернул неожиданный ответ."))
    error = _hamlog_error(result)
    if error:
        raise ValueError(error)
    return result


def hamlog_key_status(api_key: str) -> dict:
    """Проверка API-ключа (KEYSTATUS)."""
    return hamlog_request({"KEYSTATUS": {"APIKEY": api_key}})


def export_adif_for_hamlog(qsos: list[dict], settings: "LookupSettings") -> str:
    """ADIF с обязательными полями своей станции для HamLog.online."""
    text = export_adif(qsos)
    extra = (
        _adif_field("STATION_CALLSIGN", settings.my_callsign)
        + _adif_field("MY_GRIDSQUARE", settings.my_grid)
    )
    return text.replace("<EOH>", extra + "<EOH>", 1)


def qso_ready_to_upload(qso: dict) -> bool:
    """Проверка обязательных полей перед отправкой."""
    required = ("callsign", "qso_date", "time_on", "mode")
    if any(not str(qso.get(name, "") or "").strip() for name in required):
        return False
    return bool(str(qso.get("band", "") or "").strip()
                or str(qso.get("freq", "") or "").strip())


def hamlog_upload(
    qsos: list[dict],
    settings: "LookupSettings",
    batch_size: int = 50,
    on_progress=None,
) -> tuple[int, int]:
    """Отправляет QSO в HamLog.online. Возвращает (принято, пропущено)."""
    api_key = normalize_hamlog_key(settings.hamlog_api_key)
    if not api_key:
        raise ValueError(
            tr("Укажите API-ключ HamLog.online в настройках поиска позывных.")
        )
    ready = [qso for qso in qsos if qso_ready_to_upload(qso)]
    skipped = len(qsos) - len(ready)
    sent = 0
    for start in range(0, len(ready), batch_size):
        batch = ready[start:start + batch_size]
        adif = export_adif_for_hamlog(batch, settings)
        hamlog_request({"ADIFADD": {"APIKEY": api_key, "ADIFDATA": adif}})
        sent += len(batch)
        if on_progress:
            on_progress(sent, len(ready))
    return sent, skipped


@dataclass
class LookupResult:
    """Найденные данные и сведения об источниках."""

    callsign: str
    name: str = ""
    qth: str = ""
    grid: str = ""
    country: str = ""
    sources: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def merge(self, data: dict, source: str) -> None:
        """Дополняет пустые поля данными; приоритет у первого источника."""
        used = False
        for key in CALLBOOK_FIELDS:
            value = str(data.get(key) or "").strip()
            if value and not getattr(self, key):
                setattr(self, key, value)
                used = True
        if used and source not in self.sources:
            self.sources.append(source)

    def fields(self) -> dict[str, str]:
        return {
            key: getattr(self, key)
            for key in CALLBOOK_FIELDS
            if getattr(self, key)
        }

    @property
    def summary(self) -> str:
        parts: list[str] = []
        if self.sources:
            parts.append(tr("Источник: ") + ", ".join(self.sources))
        parts.extend(self.notes)
        return " · ".join(parts)


@dataclass
class UpdateInfo:
    """Сведения о доступной версии журнала."""

    version: str = ""
    file: str = ""
    notes: str = ""
    sha256: str = ""
    modified: str = ""
    download_url: str = ""
    dir_file: str = ""
    dir_sha256: str = ""
    dir_download_url: str = ""


def version_key(value: str) -> tuple[int, ...]:
    """Превращает «2.1.3» в (2, 1, 3) для сравнения версий."""
    parts = [int(part) for part in re.findall(r"\d+", value or "")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts) or (0,)


def version_is_newer(remote: str, local: str = APP_VERSION) -> bool:
    return version_key(remote) > version_key(local)


def validate_update_url(url: str) -> str:
    """Проверяет, что это публичная ссылка на папку Яндекс.Диска."""
    url = (url or "").strip()
    if not url:
        raise ValueError(tr("Ссылка на папку обновлений не указана."))
    if "/client/disk/" in url or "/client/files/" in url:
        raise ValueError(
            tr("Это ссылка из личного кабинета Яндекс.Диска: она требует "
            "входа в аккаунт и не подходит для тестировщиков.\n\n"
            "Нужна публичная ссылка. Откройте папку на Яндекс.Диске, "
            "нажмите «Поделиться» → «Скопировать ссылку». Она выглядит "
            "так:\nhttps://disk.yandex.ru/d/…")
        )
    if not url.startswith(UPDATE_PUBLIC_PREFIXES):
        raise ValueError(
            tr("Нужна публичная ссылка на папку Яндекс.Диска вида\n"
            "https://disk.yandex.ru/d/…")
        )
    return url


def _http_json(url: str, timeout: float = 12.0) -> dict:
    request = urllib.request.Request(
        url, headers={"User-Agent": f"{APP_ID} {APP_VERSION}"}
    )
    with urllib.request.urlopen(
        request, timeout=timeout, context=http_ssl_context()
    ) as response:
        text = response.read().decode("utf-8", "replace")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(tr("Сервер вернул неожиданный ответ."))
    return data


def _http_text(url: str, timeout: float = 12.0) -> str:
    request = urllib.request.Request(
        url, headers={"User-Agent": f"{APP_ID} {APP_VERSION}"}
    )
    with urllib.request.urlopen(
        request, timeout=timeout, context=http_ssl_context()
    ) as response:
        return response.read().decode("utf-8-sig", "replace")


@dataclass(frozen=True)
class ContestEvent:
    """Соревнование из календаря iCalendar."""

    start: datetime
    end: datetime | None
    name: str
    details: str


def _ics_unfold(text: str) -> list[str]:
    """Разворачивает длинные строки iCalendar (перенос начинается с пробела)."""
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _ics_split_property(line: str) -> tuple[str, dict[str, str], str]:
    """Делит строку iCalendar на имя, параметры и значение."""
    if ":" not in line:
        return "", {}, ""
    head, value = line.split(":", 1)
    parts = head.split(";")
    params: dict[str, str] = {}
    for part in parts[1:]:
        if "=" in part:
            key, raw = part.split("=", 1)
            params[key.strip().upper()] = raw.strip().strip('"')
    return parts[0].strip().upper(), params, value


def _ics_unescape(value: str) -> str:
    """Раскодирует текстовое значение iCalendar."""
    value = value.replace("\\N", "\n").replace("\\n", "\n")
    value = value.replace("\\,", ",").replace("\\;", ";")
    value = value.replace("\\\\", "\\")
    return value.strip()


def _parse_ics_datetime(
    value: str, params: dict[str, str]
) -> datetime | None:
    """Разбирает DTSTART/DTEND с часовым поясом или без него."""
    value = value.strip()
    if not value:
        return None
    zone = timezone.utc
    tzid = params.get("TZID", "")
    if tzid:
        # В календаре QRZ.RU встречается Europe/Moscow (UTC+3, без перехода).
        zone = (
            timezone(timedelta(hours=3))
            if "Moscow" in tzid
            else timezone.utc
        )
    if value.endswith("Z"):
        value = value[:-1]
        zone = timezone.utc
    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%dT%H%M", "%Y%m%d"):
        try:
            parsed = datetime.strptime(value, fmt)
        except ValueError:
            continue
        return parsed.replace(tzinfo=zone)
    return None


def parse_contest_ics(text: str) -> list[ContestEvent]:
    """Разбирает календарь QRZ.RU в формате iCalendar."""
    events: list[ContestEvent] = []
    current: dict[str, tuple[dict[str, str], str]] = {}
    inside = False
    for line in _ics_unfold(text):
        name, params, value = _ics_split_property(line)
        marker = value.strip().upper()
        if name == "BEGIN" and marker == "VEVENT":
            inside = True
            current = {}
            continue
        if name == "END" and marker == "VEVENT":
            inside = False
            start_params, start_value = current.get("DTSTART", ({}, ""))
            start = _parse_ics_datetime(start_value, start_params)
            if start is not None:
                end_params, end_value = current.get("DTEND", ({}, ""))
                end = _parse_ics_datetime(end_value, end_params)
                summary = _ics_unescape(current.get("SUMMARY", ({}, ""))[1])
                # QRZ.RU дописывает в SUMMARY даты повтором: убираем хвост.
                title = re.sub(
                    r",\s*проводится\s+с\s+.*$", "", summary,
                    flags=re.IGNORECASE | re.DOTALL,
                ).strip()
                location = _ics_unescape(
                    current.get("LOCATION", ({}, ""))[1]
                )
                details = " ".join(
                    part.strip()
                    for part in location.splitlines()
                    if part.strip()
                )
                details = details.replace(tr("Диапазон(ы):"), tr("Диапазоны:"))
                events.append(
                    ContestEvent(start, end, title or summary, details)
                )
            current = {}
            continue
        if inside and name:
            current[name] = (params, value)
    events.sort(key=lambda event: (event.start, event.name))
    return events


def upcoming_contests(
    events: list[ContestEvent],
    now: datetime | None = None,
    limit: int = 30,
    horizon_days: int = 0,
) -> list[ContestEvent]:
    """Оставляет ещё не закончившиеся соревнования в порядке начала."""
    moment = (now or now_utc()).astimezone(timezone.utc)
    result: list[ContestEvent] = []
    for event in events:
        finish = (event.end or event.start).astimezone(timezone.utc)
        if finish < moment:
            continue
        if horizon_days and event.start.astimezone(
            timezone.utc
        ) > moment + timedelta(days=horizon_days):
            break
        result.append(event)
        if len(result) >= limit:
            break
    return result


def contest_time_range(event: ContestEvent) -> str:
    """Форматирует время соревнования в UTC."""
    start = event.start.astimezone(timezone.utc)
    if event.end is None:
        return start.strftime("%d.%m %H:%M UTC")
    end = event.end.astimezone(timezone.utc)
    if end.date() == start.date():
        return f"{start:%d.%m %H:%M}–{end:%H:%M} UTC"
    return f"{start:%d.%m %H:%M} – {end:%d.%m %H:%M} UTC"


def yandex_public_items(public_key: str, timeout: float = 12.0) -> list[dict]:
    """Возвращает файлы публичной папки Яндекс.Диска."""
    url = YANDEX_PUBLIC_API + "?" + urllib.parse.urlencode(
        {"public_key": public_key, "limit": 200}
    )
    data = _http_json(url, timeout)
    if data.get("type") == "file":
        return [data]
    items = data.get("_embedded", {}).get("items", [])
    return [item for item in items if isinstance(item, dict)]


def yandex_download_href(
    public_key: str, path: str, timeout: float = 12.0
) -> str:
    url = (
        YANDEX_PUBLIC_API
        + "/download?"
        + urllib.parse.urlencode({"public_key": public_key, "path": path})
    )
    data = _http_json(url, timeout)
    href = str(data.get("href") or "").strip()
    if not href:
        raise ValueError(tr("Яндекс.Диск не вернул ссылку на файл."))
    return href


def _modified_timestamp(value: str) -> float:
    try:
        return datetime.fromisoformat(
            (value or "").strip().replace("Z", "+00:00")
        ).timestamp()
    except ValueError:
        return 0.0


def local_build_timestamp() -> float:
    """Время сборки текущего EXE (или файла программы)."""
    target = (
        Path(sys.executable) if getattr(sys, "frozen", False)
        else Path(__file__)
    )
    try:
        return target.stat().st_mtime
    except OSError:
        return 0.0


def parse_update_manifest(text: str) -> UpdateInfo:
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(tr("version.json должен содержать объект JSON."))
    version = str(data.get("version") or "").strip()
    if not version:
        raise ValueError(tr("В version.json не указана версия."))
    return UpdateInfo(
        version=version,
        file=str(data.get("file") or "").strip(),
        notes=str(data.get("notes") or "").strip(),
        sha256=str(data.get("sha256") or "").strip().lower(),
        modified=str(data.get("modified") or "").strip(),
        dir_file=str(data.get("dir_file") or "").strip(),
        dir_sha256=str(data.get("dir_sha256") or "").strip().lower(),
    )


def _exe_from_name(name: str) -> str:
    match = re.search(r"(\d+(?:[._]\d+)+)", name)
    return match.group(1).replace("_", ".") if match else ""


def _pick_exe(items: list[dict]) -> dict | None:
    exes = [
        item for item in items
        if item.get("type") == "file"
        and str(item.get("name") or "").lower().endswith(".exe")
        and "ud6auo" in str(item.get("name") or "").lower()
    ]
    if not exes:
        return None

    def rank(item: dict) -> tuple:
        name = str(item.get("name") or "")
        return (
            version_key(_exe_from_name(name)),
            _modified_timestamp(str(item.get("modified") or "")),
        )

    return max(exes, key=rank)


def fetch_update_info(public_key: str, timeout: float = 12.0) -> UpdateInfo:
    """Читает version.json из публичной папки или берёт самый новый EXE."""
    items = yandex_public_items(public_key, timeout)
    manifest = next(
        (
            item for item in items
            if item.get("type") == "file"
            and str(item.get("name") or "").lower() == UPDATE_MANIFEST_NAME
        ),
        None,
    )
    if manifest is not None:
        href = str(manifest.get("file") or "").strip()
        if not href:
            href = yandex_download_href(
                public_key, "/" + str(manifest.get("name")), timeout
            )
        info = parse_update_manifest(_http_text(href, timeout))
        exe = _pick_exe(items)
        if not info.file and exe is not None:
            info.file = str(exe.get("name") or "")
        target = next(
            (
                item for item in items
                if item.get("type") == "file"
                and str(item.get("name") or "") == info.file
            ),
            None,
        )
        if target is None:
            raise ValueError(
                f"{tr(KEYS[651])}{info.file or tr('обновления')}."
            )
        info.download_url = str(target.get("file") or "").strip()
        if not info.download_url:
            info.download_url = yandex_download_href(
                public_key, "/" + info.file, timeout
            )
        if not info.sha256:
            info.sha256 = str(target.get("sha256") or "").strip().lower()
        if info.dir_file:
            dir_target = next(
                (
                    item for item in items
                    if item.get("type") == "file"
                    and str(item.get("name") or "") == info.dir_file
                ),
                None,
            )
            if dir_target is None:
                raise ValueError(
                    f"{tr(KEYS[651])}{info.dir_file}."
                )
            info.dir_download_url = str(dir_target.get("file") or "").strip()
            if not info.dir_download_url:
                info.dir_download_url = yandex_download_href(
                    public_key, "/" + info.dir_file, timeout
                )
            if not info.dir_sha256:
                info.dir_sha256 = str(dir_target.get("sha256") or "").strip().lower()
        return info

    exe = _pick_exe(items)
    if exe is None:
        raise ValueError(
            tr("В папке нет version.json и не найден файл журнала (*.exe).")
        )
    name = str(exe.get("name") or "")
    download_url = str(exe.get("file") or "").strip()
    if not download_url:
        download_url = yandex_download_href(
            public_key, "/" + name, timeout
        )
    return UpdateInfo(
        version=_exe_from_name(name),
        file=name,
        sha256=str(exe.get("sha256") or "").strip().lower(),
        modified=str(exe.get("modified") or ""),
        download_url=download_url,
    )


def update_is_available(
    info: UpdateInfo, local_stamp: float | None = None
) -> bool:
    if info.version:
        return version_is_newer(info.version)
    if local_stamp is None:
        local_stamp = local_build_timestamp()
    remote_stamp = _modified_timestamp(info.modified)
    return bool(remote_stamp and remote_stamp > local_stamp + 60)


def needs_dir_migration(info: UpdateInfo) -> bool:
    """Onefile-сборка должна перейти на onedir, даже если версия та же."""
    exe = current_exe_path()
    if exe is None or not (info.dir_file and info.dir_download_url and info.dir_sha256):
        return False
    return not (exe.parent / "_internal").is_dir()


def _xml_local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _clean_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _format_hamlog_date(value: str) -> str:
    match = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})", value.strip())
    if not match:
        return value.strip()
    month = MONTHS_RU.get(match.group(2).lower(), "")
    if not month:
        return value.strip()
    return f"{int(match.group(1)):02d}.{month}.{match.group(3)}"


def parse_qrz_session(text: str) -> str:
    """Возвращает session_id из ответа QRZ.RU XML API или бросает CallbookError."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise CallbookError(
            f"{tr(KEYS[652])}{exc})."
        ) from exc

    session_id = ""
    error_code: int | None = None
    error_text = ""
    for element in root.iter():
        tag = _xml_local(element.tag)
        if tag == "session_id":
            session_id = (element.text or "").strip()
        elif tag == "errorcode":
            try:
                error_code = int((element.text or "").strip())
            except ValueError:
                error_code = 0
        elif tag == "error":
            error_text = (element.text or "").strip()

    if error_code is not None:
        if error_code == 403:
            message = tr("неверный логин или пароль XML API")
        else:
            message = error_text or tr("неизвестная ошибка")
        raise CallbookError(
            f"QRZ.RU: {message}{tr(KEYS[653])}{error_code}).", error_code
        )
    if not session_id:
        raise CallbookError(tr("QRZ.RU: сервер не выдал идентификатор сессии."))
    return session_id


def parse_qrz_xml(text: str) -> dict:
    """Разбирает ответ QRZ.RU XML API с данными позывного."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise CallbookError(
            f"{tr(KEYS[652])}{exc})."
        ) from exc

    record: dict[str, str] = {}
    error_code: int | None = None
    error_text = ""
    for element in root.iter():
        tag = _xml_local(element.tag)
        if tag == "errorcode":
            try:
                error_code = int((element.text or "").strip())
            except ValueError:
                error_code = 0
        elif tag == "error":
            error_text = (element.text or "").strip()
        elif tag == "callsign":
            for child in element:
                key = _xml_local(child.tag)
                value = (child.text or "").strip()
                if value and key not in record:
                    record[key] = value

    if error_code is not None:
        if error_code == 404:
            message = tr("позывной не найден")
        elif error_code == 403:
            message = tr("истекла сессия или доступ запрещён")
        else:
            message = error_text or tr("неизвестная ошибка")
        raise CallbookError(
            f"QRZ.RU: {message}{tr(KEYS[653])}{error_code}).", error_code
        )
    if not record:
        raise CallbookError(tr("QRZ.RU: сервер не вернул данные позывного."))

    russian_name = " ".join(
        record.get(key, "") for key in ("surname", "name", "name2")
    ).strip()
    latin_name = " ".join(
        record.get(key, "") for key in ("esurname", "ename", "ename2")
    ).strip()
    qth = (record.get("city") or record.get("qth") or "").strip(" ,")
    grid = (
        record.get("grid")
        or record.get("gridsquare")
        or record.get("locator")
        or ""
    )
    return {
        "callsign": record.get("call", "").upper(),
        "name": russian_name or latin_name,
        "qth": qth,
        "grid": grid.upper(),
        "country": record.get("country", ""),
    }


def parse_qrz_public_html(text: str) -> dict:
    """Извлекает основные данные с открытой страницы qrz.ru/db/<позывной>."""
    if not text or "не найден" in text.lower():
        return {}

    match = re.search(
        r"<h1>\s*<b>\s*([A-Z0-9/]{3,20})\s*</b>\s*</h1>", text, re.I
    )
    if not match:
        return {}
    callsign = match.group(1).upper()

    country = ""
    flag = re.search(
        r'<img[^>]+src="/images/flags/48/[^"]+"[^>]*alt="([^"]*)"',
        text, re.I,
    )
    if not flag:
        flag = re.search(
            r'<img[^>]+alt="([^"]*)"[^>]+src="/images/flags/48/',
            text, re.I,
        )
    if flag:
        country = _clean_text(flag.group(1))

    name = ""
    qth = ""
    block = re.search(
        r'<div\s+style="font-family:Verdana[^"]*"[^>]*>\s*'
        r"<b>(.*?)</b>\s*"
        r'(?:<div\s+style="color:gray;"><b>(.*?)</b></div>)?\s*'
        r"<br>\s*(.*?)<br>",
        text,
        re.S | re.I,
    )
    if block:
        name = _clean_text(block.group(1))
        latin_name = _clean_text(block.group(2) or "")
        if not name:
            name = latin_name
        location = _clean_text(block.group(3))
        if country and location.casefold().endswith(country.casefold()):
            location = location[: -len(country)]
        qth = location.strip(" ,")

    return {
        "callsign": callsign,
        "name": name,
        "qth": qth,
        "grid": "",
        "country": country,
    }


def parse_hamqth_json(data) -> dict:
    """Разбирает ответ HamQTH API v2 (JSON)."""
    if not isinstance(data, dict):
        return {}
    record = data.get("callbook") or data.get("record") or data
    if not isinstance(record, dict):
        return {}

    def pick(*keys: str) -> str:
        for key in keys:
            value = record.get(key)
            if value not in (None, ""):
                return str(value).strip()
        return ""

    name = pick("name", "nick", "adr_name")
    if not name:
        name = " ".join(
            part for part in (pick("firstname"), pick("surname")) if part
        )
    return {
        "callsign": pick("callsign", "call").upper(),
        "name": name,
        "qth": pick("qth", "city", "adr_city"),
        "grid": pick("grid", "locator", "gridsquare").upper(),
        "country": pick("country", "adr_country"),
    }


def parse_hamlog_csrf(text: str) -> str:
    """Находит CSRF-токен формы прогресса HamLog.online."""
    match = re.search(
        r'name="csrf-progress"[^>]*value="([^"]+)"', text, re.I
    ) or re.search(
        r'value="([^"]+)"[^>]*name="csrf-progress"', text, re.I
    )
    return match.group(1) if match else ""


def parse_hamlog_progress(text: str) -> dict:
    """Извлекает сведения о позывном с публичной страницы прогресса HamLog."""
    match = re.search(
        r'class="progress-callsign[^"]*"[^>]*>\s*([^<]+?)\s*<', text, re.I
    )
    if not match:
        return {}

    callsign = match.group(1).strip().upper()
    summary = {
        _clean_text(label): _clean_text(value)
        for label, value in re.findall(
            r'class="progress-summary-label"[^>]*>(.*?)</span>\s*'
            r'<strong class="progress-summary-value"[^>]*>(.*?)</strong>',
            text,
            re.S | re.I,
        )
    }
    activity = summary.get("Activity") or summary.get("Активность") or ""
    activity = _format_hamlog_date(activity)
    if activity in {"—", "-"}:
        activity = ""
    return {
        "callsign": callsign,
        "hqsl": summary.get("HQSL", ""),
        "awards": summary.get("Issued awards")
        or summary.get("Выдано дипломов", ""),
        "activity": activity,
    }


class QrzRuClient:
    """Клиент официального XML API QRZ.RU."""

    BASE_URL = "https://api.qrz.ru"

    def __init__(self, settings: LookupSettings, timeout: float = 12.0) -> None:
        self.settings = settings
        self.timeout = timeout
        self._session_id = ""
        self._session_time = 0.0
        self._calls = 0
        self._last_request = 0.0

    @property
    def agent(self) -> str:
        return self.settings.qrz_agent.strip() or f"{APP_ID} {APP_VERSION}"

    @property
    def user_agent(self) -> str:
        # HTTP-заголовки должны быть в latin-1, поэтому имя программы — ASCII.
        return f"{APP_ID} {APP_VERSION}"

    def _throttle(self) -> None:
        # Первые два запроса (вход и первый поиск) разрешены без паузы,
        # далее — не чаще одного запроса в 3 секунды.
        if self._calls >= 2:
            elapsed = time.monotonic() - self._last_request
            if elapsed < 3.0:
                time.sleep(3.0 - elapsed)
        self._calls += 1
        self._last_request = time.monotonic()

    def _read(self, request: urllib.request.Request) -> bytes:
        self._throttle()
        try:
            with urllib.request.urlopen(
                request,
                timeout=self.timeout,
                context=http_ssl_context(),
            ) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()
            if body:
                # В теле ошибки обычно лежит XML с errorcode.
                return body
            raise CallbookError(
                f"QRZ.RU: HTTP {exc.code} {exc.reason}.", exc.code
            ) from exc
        except urllib.error.URLError as exc:
            raise CallbookError(
                f"{tr(KEYS[654])}{exc.reason})."
            ) from exc
        except OSError as exc:
            raise CallbookError(f"{tr(KEYS[655])}{exc}).") from exc

    def _login(self) -> None:
        data = urllib.parse.urlencode({
            "u": self.settings.qrz_user,
            "p": self.settings.qrz_password,
            "agent": self.agent,
        }).encode("utf-8")
        request = urllib.request.Request(
            self.BASE_URL + "/login",
            data=data,
            headers={
                "User-Agent": self.user_agent,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        body = self._read(request)
        self._session_id = parse_qrz_session(
            body.decode("utf-8", errors="replace")
        )
        self._session_time = time.monotonic()

    def _ensure_session(self) -> None:
        if (
            not self._session_id
            or time.monotonic() - self._session_time > 3300
        ):
            self._login()

    def lookup(self, callsign: str) -> dict:
        self._ensure_session()
        for attempt in (0, 1):
            query = urllib.parse.urlencode({
                "id": self._session_id,
                "callsign": callsign,
            })
            request = urllib.request.Request(
                self.BASE_URL + "/callsign?" + query,
                headers={"User-Agent": self.user_agent},
            )
            body = self._read(request)
            try:
                return parse_qrz_xml(
                    body.decode("utf-8", errors="replace")
                )
            except CallbookError as exc:
                if exc.code == 403 and attempt == 0:
                    self._session_id = ""
                    self._ensure_session()
                    continue
                raise
        raise CallbookError(tr("QRZ.RU: не удалось обновить сессию."))


class HamQthClient:
    """Клиент бесплатного callbook-API HamQTH (v2)."""

    BASE_URL = "https://www.hamqth.com/api/v2"

    def __init__(self, settings: LookupSettings, timeout: float = 12.0) -> None:
        self.settings = settings
        self.timeout = timeout
        self._token = ""
        self._token_time = 0.0

    def _request(self, request: urllib.request.Request) -> bytes:
        try:
            with urllib.request.urlopen(
                request,
                timeout=self.timeout,
                context=http_ssl_context(),
            ) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise CallbookError(
                    tr("HamQTH: неверный логин или пароль."), 401
                ) from exc
            if exc.code == 404:
                raise CallbookError(
                    tr("HamQTH: позывной не найден."), 404
                ) from exc
            raise CallbookError(
                f"HamQTH: HTTP {exc.code} {exc.reason}.", exc.code
            ) from exc
        except urllib.error.URLError as exc:
            raise CallbookError(
                f"{tr(KEYS[656])}{exc.reason})."
            ) from exc
        except OSError as exc:
            raise CallbookError(f"{tr(KEYS[657])}{exc}).") from exc

    def _login(self) -> None:
        payload = json.dumps({
            "callsign": self.settings.hamqth_user,
            "password": self.settings.hamqth_password,
        }).encode("utf-8")
        request = urllib.request.Request(
            self.BASE_URL + "/login",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": f"{APP_ID} {APP_VERSION}",
            },
            method="POST",
        )
        body = self._request(request)
        try:
            data = json.loads(body.decode("utf-8"))
        except ValueError as exc:
            raise CallbookError(
                tr("HamQTH: некорректный ответ сервера.")
            ) from exc
        token = str(data.get("token") or "").strip()
        if not token:
            raise CallbookError(
                tr("HamQTH: не удалось авторизоваться (проверьте логин и пароль).")
            )
        self._token = token
        self._token_time = time.monotonic()

    def _ensure_token(self) -> None:
        if not self._token or time.monotonic() - self._token_time > 3300:
            self._login()

    def lookup(self, callsign: str) -> dict:
        self._ensure_token()
        for attempt in (0, 1):
            url = (
                self.BASE_URL + "/callbook/"
                + urllib.parse.quote(callsign)
            )
            request = urllib.request.Request(
                url,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "User-Agent": f"{APP_ID} {APP_VERSION}",
                },
            )
            try:
                body = self._request(request)
            except CallbookError as exc:
                if exc.code == 401 and attempt == 0:
                    self._token = ""
                    self._ensure_token()
                    continue
                raise
            try:
                data = json.loads(body.decode("utf-8"))
            except ValueError as exc:
                raise CallbookError(
                    tr("HamQTH: некорректный ответ сервера.")
                ) from exc
            return parse_hamqth_json(data)
        raise CallbookError(tr("HamQTH: не удалось обновить сессию."))


class HamLogClient:
    """Проверка позывного на HamLog.online через публичную форму прогресса."""

    HOME_URL = "https://hamlog.online/"
    PROGRESS_URL = "https://hamlog.online/progress.php"

    def __init__(self, timeout: float = 12.0) -> None:
        self.timeout = timeout

    @staticmethod
    def _decode(response) -> str:
        raw = response.read()
        charset = response.headers.get_content_charset() or "utf-8"
        try:
            return raw.decode(charset, errors="replace")
        except LookupError:
            return raw.decode("utf-8", errors="replace")

    def lookup(self, callsign: str) -> dict:
        handlers = [urllib.request.HTTPCookieProcessor(CookieJar())]
        context = http_ssl_context()
        if context is not None:
            handlers.append(urllib.request.HTTPSHandler(context=context))
        opener = urllib.request.build_opener(*handlers)
        headers = {
            "User-Agent": f"Mozilla/5.0 (compatible; {APP_ID}/{APP_VERSION})",
            "Accept-Language": "ru,en;q=0.8",
            "Accept": "text/html,application/xhtml+xml",
        }
        try:
            request = urllib.request.Request(self.HOME_URL, headers=headers)
            with opener.open(request, timeout=self.timeout) as response:
                home = self._decode(response)

            token = parse_hamlog_csrf(home)
            if not token:
                raise CallbookError(
                    tr("HamLog.online: не удалось получить форму поиска.")
                )

            data = urllib.parse.urlencode({
                "callsign": callsign,
                "csrf-progress": token,
            }).encode("utf-8")
            request = urllib.request.Request(
                self.PROGRESS_URL,
                data=data,
                headers={
                    **headers,
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Referer": self.HOME_URL,
                },
                method="POST",
            )
            with opener.open(request, timeout=self.timeout) as response:
                page = self._decode(response)
        except urllib.error.HTTPError as exc:
            raise CallbookError(
                f"HamLog.online: HTTP {exc.code} {exc.reason}.", exc.code
            ) from exc
        except urllib.error.URLError as exc:
            raise CallbookError(
                f"{tr(KEYS[658])}{exc.reason})."
            ) from exc
        except OSError as exc:
            raise CallbookError(
                f"{tr(KEYS[659])}{exc})."
            ) from exc
        return parse_hamlog_progress(page)


class Callbook:
    """Объединяет несколько источников данных о позывном."""

    def __init__(self, settings: LookupSettings | None = None) -> None:
        self.settings = settings or LookupSettings.load()
        self.qrz_api = (
            QrzRuClient(self.settings)
            if self.settings.qrz_user and self.settings.qrz_password
            else None
        )
        self.hamqth = (
            HamQthClient(self.settings)
            if self.settings.hamqth_user and self.settings.hamqth_password
            else None
        )
        self.hamlog = (
            HamLogClient() if self.settings.hamlog_enabled else None
        )
        self._cache: dict[str, LookupResult] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _copy(result: LookupResult) -> LookupResult:
        return LookupResult(
            callsign=result.callsign,
            name=result.name,
            qth=result.qth,
            grid=result.grid,
            country=result.country,
            sources=list(result.sources),
            notes=list(result.notes),
        )

    @staticmethod
    def _lookup_qrz_public(callsign: str) -> dict:
        url = "https://www.qrz.ru/db/" + urllib.parse.quote(callsign)
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    f"{APP_ID}/{APP_VERSION}"
                ),
                "Accept-Language": "ru,en;q=0.8",
            },
        )
        try:
            with urllib.request.urlopen(
                request, timeout=12, context=http_ssl_context()
            ) as response:
                raw = response.read()
                charset = response.headers.get_content_charset() or "utf-8"
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise CallbookError(
                    tr("QRZ.RU: позывной не найден."), 404
                ) from exc
            raise CallbookError(
                f"QRZ.RU: HTTP {exc.code} {exc.reason}.", exc.code
            ) from exc
        except urllib.error.URLError as exc:
            raise CallbookError(
                f"{tr(KEYS[660])}{exc.reason})."
            ) from exc
        except OSError as exc:
            raise CallbookError(f"{tr(KEYS[655])}{exc}).") from exc

        try:
            text = raw.decode(charset, errors="replace")
        except LookupError:
            text = raw.decode("utf-8", errors="replace")
        data = parse_qrz_public_html(text)
        if not data:
            raise CallbookError(
                tr("QRZ.RU: позывной не найден на открытой странице."), 404
            )
        return data

    def lookup(self, callsign: str, use_cache: bool = True) -> LookupResult:
        callsign = re.sub(r"\s+", "", str(callsign or "")).upper()
        if not CALLSIGN_RE.fullmatch(callsign) or not re.search(r"[A-Z]", callsign):
            raise CallbookError(tr("Введите корректный позывной."))

        with self._lock:
            if use_cache and callsign in self._cache:
                return self._copy(self._cache[callsign])

        result = LookupResult(callsign=callsign)
        problems: list[str] = []

        if self.qrz_api is not None:
            try:
                result.merge(self.qrz_api.lookup(callsign), "QRZ.RU")
            except CallbookError as exc:
                problems.append(str(exc))

        if self.settings.qrz_public_fallback and not result.fields():
            try:
                result.merge(
                    self._lookup_qrz_public(callsign), tr("QRZ.RU (сайт)")
                )
            except CallbookError as exc:
                problems.append(str(exc))

        if self.hamqth is not None:
            try:
                result.merge(self.hamqth.lookup(callsign), "HamQTH")
            except CallbookError as exc:
                problems.append(str(exc))

        if self.hamlog is not None:
            try:
                info = self.hamlog.lookup(callsign)
            except CallbookError as exc:
                problems.append(str(exc))
            else:
                has_activity = bool(
                    (info.get("hqsl") and info["hqsl"] != "0")
                    or (info.get("awards") and info["awards"] != "0")
                    or info.get("activity")
                )
                if info and has_activity:
                    details: list[str] = []
                    if info.get("hqsl"):
                        details.append(f"HQSL: {info['hqsl']}")
                    if info.get("awards"):
                        details.append(f"{tr(KEYS[661])}{info['awards']}")
                    if info.get("activity"):
                        details.append(f"{tr(KEYS[662])}{info['activity']}")
                    note = tr("HamLog.online: позывной найден")
                    if details:
                        note += " (" + ", ".join(details) + ")"
                    result.notes.append(note)
                else:
                    problems.append(
                        tr("HamLog.online: сведений об активности нет.")
                    )

        if not result.fields() and not result.notes:
            message = " ".join(problems) if problems else (
                tr("Данные не найдены. Проверьте настройки поиска позывных "
                "(Инструменты → Настройки поиска позывных).")
            )
            raise CallbookError(message)

        with self._lock:
            self._cache[callsign] = self._copy(result)
        return result


# ---------------------------------------------------------------------------
# Xiegu G90 (CAT)
# ---------------------------------------------------------------------------

G90_MODE_NAMES = {
    0x00: "LSB",
    0x01: "USB",
    0x02: "AM",
    0x03: "CW",
    0x07: "CWR",
}
G90_MODE_TO_LOG = {
    # CI-V (Xiegu)
    "LSB": "SSB",
    "USB": "SSB",
    "AM": "AM",
    "CW": "CW",
    "CWR": "CW",
    # Yaesu CAT
    "AM-N": "AM",
    "SAL": "AM",
    "FM": "FM",
    "FM-N": "FM",
    "FM-W": "FM",
    "CW-R": "CW",
    "RTTY": "RTTY",
    "RTTY-R": "RTTY",
    "RTTYL": "RTTY",
    "RTTYU": "RTTY",
    "DATA": "PACKET",
    "DATA-LSB": "PACKET",
    "DATA-USB": "PACKET",
    "DATA-FM": "PACKET",
    "PKT": "PACKET",
    "PKT-L": "PACKET",
    "PKT-F": "PACKET",
    "PSK": "PSK31",
}
# Понятный псевдоним: таблица подходит для любого трансивера
RIG_MODE_TO_LOG = G90_MODE_TO_LOG
G90_MODE_FROM_LOG = {
    "SSB": 0x01,
    "USB": 0x01,
    "LSB": 0x00,
    "AM": 0x02,
    "CW": 0x03,
    "CWR": 0x07,
}


class G90Error(Exception):
    """Ошибка связи с трансивером по CI-V."""


@dataclass
class RigState:
    """Текущее состояние трансивера."""

    frequency: int = 0
    mode: str = ""
    s_meter: int | None = None
    power: int | None = None
    swr: int | None = None
    updated: float = 0.0

    @property
    def freq_mhz(self) -> float:
        return self.frequency / 1_000_000

    @property
    def band(self) -> str:
        return band_from_freq(self.freq_mhz) if self.frequency else ""

    @property
    def log_mode(self) -> str:
        return G90_MODE_TO_LOG.get(self.mode, self.mode)


# ---------------------------------------------------------------------------
# Профили трансиверов CI-V
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CivRigProfile:
    """Конфигурация профиля трансивера CI-V."""

    name: str  # отображаемое имя
    default_addresses: tuple[int, ...]  # адреса для перебора
    baud_min: int  # минимальная скорость
    baud_max: int  # максимальная скорость
    default_baud: int  # скорость по умолчанию
    write_delay: float  # задержка между кадрами (сек)
    quirks: dict[str, object]  # особенности модели


# Профили трансиверов
RIG_PROFILES: dict[str, CivRigProfile] = {
    "g90": CivRigProfile(
        name="Xiegu G90",
        default_addresses=(0x88, 0x70, 0xA4),
        baud_min=19200,
        baud_max=19200,
        default_baud=19200,
        write_delay=0,
        quirks={
            "ptt_ack": 0x1C,  # нестандартный ACK для PTT
            "att_state": True,  # ATT в формате 0x00/0x0C
            "rit_range": 500,  # RIT только ±500 Гц
            "has_nr": False,
            "has_anf": False,
            "has_wfm": False,
        },
    ),
    "x6100": CivRigProfile(
        name="Xiegu X6100",
        default_addresses=(0xA4,),
        baud_min=300,
        baud_max=19200,
        default_baud=19200,
        write_delay=0.003,  # 3 мс между кадрами
        quirks={
            "ptt_ack": 0xFB,
            "att_state": False,
            "rit_range": 3000,
            "has_nr": True,
            "has_anf": True,
            "has_wfm": True,
        },
    ),
    "x6200": CivRigProfile(
        name="Xiegu X6200",
        default_addresses=(0xA4,),
        baud_min=300,
        baud_max=19200,
        default_baud=19200,
        write_delay=0.003,  # 3 мс между кадрами
        quirks={
            "ptt_ack": 0xFB,
            "att_state": False,
            "rit_range": 3000,
            "has_nr": True,
            "has_anf": True,
            "has_wfm": True,
        },
    ),
}


class CivRig:
    """Обмен с трансивером по CI-V с поддержкой профилей."""

    CONTROLLER_ADDRESS = 0xE0
    FRAME_END = 0xFD

    def __init__(
        self,
        port: str,
        profile: CivRigProfile,
        baud: int | None = None,
        timeout: float = 0.35,
    ) -> None:
        self.port = port
        self.profile = profile
        self.baud = int(baud or profile.default_baud)
        self.timeout = timeout
        self._radio_address = 0
        self._handle = None
        self._lock = threading.RLock()

    # -- обнаружение ------------------------------------------------------
    @staticmethod
    def available_ports() -> list[str]:
        if list_ports is None:
            return []
        try:
            return [item.device for item in list_ports.comports()]
        except Exception:  # noqa: BLE001 - список портов не критичен
            return []

    @classmethod
    def detect_port(
        cls,
        profile: CivRigProfile | None = None,
        baud: int | None = None,
    ) -> str:
        """Ищет порт, на котором отвечает трансивер. Пустая строка — не найден."""
        prof = profile or RIG_PROFILES["g90"]
        test_baud = baud or prof.default_baud
        for port in cls.available_ports():
            client = cls(port, prof, test_baud)
            try:
                client._open_port()
                if client._test_connection(prof, test_baud):
                    return port
            except G90Error:
                continue
            finally:
                client.close()
        return ""

    def _test_connection(
        self, profile: CivRigProfile, baud: int
    ) -> bool:
        """Проверяет соединение, перебирая адреса из профиля."""
        for addr in profile.default_addresses:
            self._radio_address = addr
            try:
                self._read_connection()
                return True
            except G90Error:
                continue
        return False

    # -- подключение ------------------------------------------------------
    def open(self) -> None:
        if serial is None:
            raise G90Error(
                tr("Для связи с трансивером нужен пакет pyserial:\n"
                "  pip install pyserial")
            )
        if self._handle is not None:
            return
        self._open_port()
        try:
            self._read_connection()
        except G90Error:
            self.close()
            raise
        # Определяем адрес трансивера
        self._detect_address()

    def _open_port(self) -> None:
        prof = self.profile
        bauds: list[int] = []
        if self.baud >= prof.baud_min and self.baud <= prof.baud_max:
            bauds.append(self.baud)
        bauds.insert(0, prof.default_baud)
        bauds = list(dict.fromkeys(bauds))

        last_exc = Exception(tr("Не удалось открыть порт"))
        for attempt_baud in bauds:
            try:
                self._handle = serial.Serial(
                    self.port,
                    attempt_baud,
                    bytesize=8,
                    parity="N",
                    stopbits=1,
                    timeout=self.timeout,
                    write_timeout=1.0,
                    xonxoff=False,
                    rtscts=False,
                    dsrdtr=False,
                )
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                continue
            self._release_control_lines(self._handle)
            self.baud = attempt_baud
            return
        raise G90Error(
            f"{tr(KEYS[663])}{self.port}: {last_exc}"
        ) from last_exc

    @staticmethod
    def _release_control_lines(handle: object) -> None:
        """Снимает DTR/RTS: иначе CAT-переходник включает передачу у G90."""
        for name in ("dtr", "rts"):
            try:
                setattr(handle, name, False)
            except Exception:  # noqa: BLE001 - не все порты поддерживают линии
                pass

    def _read_connection(self) -> None:
        if self._handle is None:
            return
        try:
            self._handle.reset_input_buffer()
        except Exception:
            pass
        time.sleep(0.15)

    def _detect_address(self) -> None:
        """Определяет адрес трансивера перебором из профиля."""
        for addr in self.profile.default_addresses:
            self._radio_address = addr
            try:
                freq = self.read_frequency()
            except G90Error:
                continue
            if freq > 0:
                # Адрес найден — оставляем его для последующих запросов.
                return
        self._radio_address = 0
        raise G90Error(
            f"{tr(KEYS[664])}{self.port} "
            f"({self.baud}{tr(KEYS[665])}"
        )

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
        if handle is not None:
            try:
                handle.close()
            except Exception:  # noqa: BLE001 - закрытие не должно падать
                pass

    @property
    def is_open(self) -> bool:
        return self._handle is not None

    # -- низкий уровень ---------------------------------------------------
    def _has_reply(self, data: bytes) -> bool:
        if not self._radio_address:
            return False
        header = bytes([
            0xFE, 0xFE, self.CONTROLLER_ADDRESS, self._radio_address
        ])
        return data.endswith(bytes([self.FRAME_END])) and header in data

    def _payload(self, response: bytes) -> bytes:
        end = response.rfind(self.FRAME_END)
        header = bytes([
            0xFE, 0xFE, self.CONTROLLER_ADDRESS, self._radio_address
        ])
        start = response.rfind(header, 0, end)
        if start < 0:
            raise G90Error(
                f"{tr(KEYS[643])}{response.hex(' ').upper()}"
            )
        return response[start + len(header):end]

    def _transact(self, command: int, payload: bytes = b"") -> bytes:
        with self._lock:
            handle = self._handle
            if handle is None:
                raise G90Error(tr("Трансивер не подключён."))
            frame = bytes([
                0xFE, 0xFE, self._radio_address,
                self.CONTROLLER_ADDRESS, command,
            ]) + payload + bytes([self.FRAME_END])

            try:
                handle.reset_input_buffer()
                handle.write(frame)
                handle.flush()
            except Exception as exc:  # noqa: BLE001
                self._handle = None
                try:
                    handle.close()
                except Exception:  # noqa: BLE001
                    pass
                raise G90Error(f"{tr(KEYS[666])}{exc}") from exc

            # write_delay из профиля
            delay = self.profile.write_delay
            if delay > 0:
                time.sleep(delay)

            response = bytearray()
            deadline = time.monotonic() + max(0.6, self.timeout * 2)
            while time.monotonic() < deadline:
                try:
                    chunk = handle.read(64)
                except Exception as exc:  # noqa: BLE001
                    self._handle = None
                    try:
                        handle.close()
                    except Exception:  # noqa: BLE001
                        pass
                    raise G90Error(
                        f"{tr(KEYS[667])}{exc}"
                    ) from exc
                if chunk:
                    response += chunk
                    if self._has_reply(response):
                        break
                else:
                    time.sleep(0.01)

            if not self._has_reply(response):
                if response:
                    raise G90Error(
                        tr("Некорректный ответ трансивера: ")
                        + response.hex(" ").upper()
                    )
                raise G90Error(tr("Нет ответа от трансивера."))
            return bytes(response)

    # -- разбор ответов ---------------------------------------------------
    @staticmethod
    def parse_frequency(body: bytes) -> int:
        if len(body) < 6 or body[0] != 0x03:
            raise G90Error(tr("Некорректный ответ с частотой."))
        digits = "".join(
            f"{byte >> 4}{byte & 0x0F}" for byte in reversed(body[1:6])
        )
        try:
            return int(digits)
        except ValueError as exc:
            raise G90Error(tr("Некорректный код частоты.")) from exc

    @staticmethod
    def parse_meter(body: bytes, subcommand: int) -> int | None:
        """Возвращает «сырое» значение измерителя (не Вт, не КСВ, не S-баллы)."""
        if len(body) < 4 or body[0] != 0x15 or body[1] != subcommand:
            return None
        return int.from_bytes(body[2:4], "big")

    # -- команды ----------------------------------------------------------
    def read_frequency(self) -> int:
        return self.parse_frequency(self._payload(self._transact(0x03)))

    def read_mode(self) -> str:
        body = self._payload(self._transact(0x04))
        code = body[1] if len(body) > 1 else 0xFF
        return G90_MODE_NAMES.get(code, f"0x{code:02X}")

    def read_meter(self, subcommand: int) -> int | None:
        body = self._payload(
            self._transact(0x15, bytes([subcommand]))
        )
        return self.parse_meter(body, subcommand)

    def read_state(self) -> RigState:
        state = RigState()
        state.frequency = self.read_frequency()
        state.mode = self.read_mode()
        state.s_meter = self.read_meter(0x02)
        state.power = self.read_meter(0x11)
        state.swr = self.read_meter(0x12)
        state.updated = time.monotonic()
        return state

    def set_frequency(self, frequency: int) -> None:
        if frequency <= 0:
            raise G90Error(tr("Некорректная частота."))
        digits = f"{int(frequency):010d}"
        payload = bytes(
            int(digits[index:index + 2], 16)
            for index in range(8, -1, -2)
        )
        self._transact(0x00, payload)

    def set_mode(self, mode: str) -> None:
        code = G90_MODE_FROM_LOG.get(mode.strip().upper())
        if code is None:
            raise G90Error(
                f"{tr(KEYS[668])}{mode}»."
            )
        self._transact(0x01, bytes([code]))


# Публичная ссылка для обратной совместимости
G90Client = CivRig


# ---------------------------------------------------------------------------
# Yaesu CAT
#
# Поддержаны два диалекта:
#   * ASCII «новый» CAT — FT-450/FT-450D ("FA014250000;", 9 цифр)
#     и FT-710 ("FA00014250000;", 11 цифр, 8N1)
#   * двоичный 5-байтный CAT — FT-1000MP Mark-V, FT-600 (System 600)
#     и FT-850/FT-890 (опкод последним байтом, частота в BCD)
#
# Источники: CAT Operation Reference Book FT-450, MARK-V FT-1000MP
# Operating Manual (стр. 89/93), Hamlib (ft450.c, ft710.c, newcat.c,
# ft1000mp.c, ft600.c, ft840.c, ft890.c — FT-850 и FT-890 аппаратно
# идентичны).
# ---------------------------------------------------------------------------

# Текстовый CAT: код режима -> имя
YAESU_ASCII_MODES: dict[str, str] = {
    "1": "LSB",
    "2": "USB",
    "3": "CW",
    "4": "FM",
    "5": "AM",
    "6": "RTTY",
    "7": "CWR",
    "8": "DATA-LSB",
    "9": "RTTY-R",
    "A": "DATA-USB",
    "B": "FM-N",
    "C": "DATA-FM",
    "D": "AM-N",
    "E": "PSK",
    "F": "DATA-LSB",
}

# Текстовый CAT: режим журнала -> код (по умолчанию USB-варианты)
YAESU_ASCII_SET_MODES: dict[str, str] = {
    "LSB": "1",
    "USB": "2",
    "SSB": "2",
    "CW": "3",
    "CWR": "7",
    "FM": "4",
    "AM": "5",
    "RTTY": "6",
    "RTTY-R": "9",
    "DATA-LSB": "8",
    "DATA-USB": "A",
    "PACKET": "A",
    "FM-N": "B",
    "AM-N": "D",
    "PSK31": "E",
}

PROTOCOL_YAESU_ASCII = "yaesu_ascii"
PROTOCOL_YAESU_BINARY = "yaesu_binary"

# Нижняя/верхняя границы правдоподобной КВ-частоты (для проверки ответа)
_MIN_PLAUSIBLE_FREQ = 10_000
_MAX_PLAUSIBLE_FREQ = 60_000_000


def _frequency_is_plausible(value: int) -> bool:
    return _MIN_PLAUSIBLE_FREQ <= int(value) <= _MAX_PLAUSIBLE_FREQ


def _reverse_sideband(mode: str) -> str:
    """Инверсный режим по биту «IF reverse» в блоке статуса Yaesu."""
    return {
        "CW": "CWR",
        "AM": "AM-N",
        "RTTY": "RTTY-R",
        "DATA": "DATA-USB",
    }.get(mode, mode)


@dataclass(frozen=True)
class YaesuCatProfile:
    """Конфигурация трансивера Yaesu CAT."""

    name: str  # отображаемое имя
    short_name: str  # короткое имя для статуса
    protocol: str  # PROTOCOL_YAESU_ASCII / PROTOCOL_YAESU_BINARY
    baud_min: int
    baud_max: int
    default_baud: int
    stopbits: int
    write_delay: float
    cable_hint: str
    note: str = ""
    # Текстовый CAT
    freq_digits: int = 9
    # Двоичный CAT
    mode_set: dict[str, int] = field(default_factory=dict)
    mode_get: dict[int, str] = field(default_factory=dict)
    status_length: int = 16
    freq_offset: int = 1
    freq_kind: str = "bcd4"  # "bcd4" | "binary3"
    mode_offset: int = 7
    if_offset: int | None = 8
    meter_opcode: int = 0xF7
    quirks: dict[str, object] = field(default_factory=dict)


# Двоичный CAT FT-1000MP / Mark-V
_FT1000MP_MODES_SET = {
    "LSB": 0x00,
    "USB": 0x01,
    "SSB": 0x01,
    "CW": 0x02,
    "CWR": 0x03,
    "AM": 0x04,
    "AM-N": 0x05,
    "FM": 0x06,
    "FM-W": 0x07,
    "RTTY": 0x08,
    "RTTY-R": 0x09,
    "DATA-LSB": 0x0A,
    "DATA-USB": 0x0A,
    "DATA": 0x0A,
    "PACKET": 0x0A,
    "PSK31": 0x0A,
}
_FT1000MP_MODES_GET = {
    0x00: "LSB",
    0x01: "USB",
    0x02: "CW",
    0x03: "AM",
    0x04: "FM",
    0x05: "RTTY",
    0x06: "DATA",
}

# Двоичный CAT FT-600 (System 600) — набор режимов беднее
_FT600_MODES_SET = {
    "LSB": 0x00,
    "USB": 0x01,
    "SSB": 0x01,
    "CW": 0x03,
    "AM": 0x04,
    "DATA-USB": 0x09,
    "DATA": 0x09,
    "PACKET": 0x09,
    "PSK31": 0x09,
}
_FT600_MODES_GET = {
    0x00: "LSB",
    0x01: "USB",
    0x02: "CW",
    0x03: "CW",
    0x04: "AM",
    0x05: "DATA-USB",
}

# Двоичный CAT FT-850 / FT-890 (аппаратно одинаковые модели).
# Отдельного «цифрового» режима нет: RTTY и PSK работают в SSB,
# поэтому при установке они сводятся к LSB/USB.
_FT850_MODES_SET = {
    "LSB": 0x00,
    "USB": 0x01,
    "SSB": 0x01,
    "CW": 0x02,
    "CWR": 0x02,
    "AM": 0x04,
    "AM-N": 0x05,
    "FM": 0x06,
    "FM-N": 0x06,
    "RTTY": 0x00,
    "RTTY-R": 0x01,
    "DATA-LSB": 0x00,
    "DATA-USB": 0x01,
    "DATA": 0x01,
    "PACKET": 0x01,
    "PSK31": 0x01,
}
_FT850_MODES_GET = {
    0x00: "LSB",
    0x01: "USB",
    0x02: "CW",
    0x03: "AM",
    0x04: "FM",
}


YAESU_PROFILES: dict[str, YaesuCatProfile] = {
    "ft450": YaesuCatProfile(
        name="Yaesu FT-450 / FT-450D",
        short_name="FT-450",
        protocol=PROTOCOL_YAESU_ASCII,
        baud_min=4800,
        baud_max=38400,
        default_baud=4800,
        stopbits=2,
        write_delay=0.01,
        cable_hint=tr("кабель CAT (USB-COM, 8N2)"),
        note=(
            tr("FT-450 принимает только «FA…;» для текущего VFO; "
            "меню 017 CAT RATE должно совпадать со скоростью в программе.")
        ),
        freq_digits=9,
        quirks={"ids": ("0241", "0244")},
    ),
    "ft710": YaesuCatProfile(
        name="Yaesu FT-710",
        short_name="FT-710",
        protocol=PROTOCOL_YAESU_ASCII,
        baud_min=4800,
        baud_max=115200,
        default_baud=9600,
        stopbits=1,
        write_delay=0.02,
        cable_hint=tr("кабель CAT (USB Type-C → виртуальный COM-порт, 8N1)"),
        note=(
            tr("FT-710 использует «новый» текстовый CAT Yaesu: частота "
            "передаётся 11 цифрами (FA00014250000;), мода — MD0x. "
            "Скорость должна совпадать с настройкой CAT в меню трансивера "
            "(4800…115200 бод); после команды нужна пауза около 20 мс.")
        ),
        freq_digits=11,
        quirks={"ids": ("0800",)},
    ),
    "ft1000mp": YaesuCatProfile(
        name="Yaesu FT-1000MP Mark-V",
        short_name="FT-1000MP",
        protocol=PROTOCOL_YAESU_BINARY,
        baud_min=4800,
        baud_max=4800,
        default_baud=4800,
        stopbits=2,
        write_delay=0.02,
        cable_hint=tr("кабель CAT (RS-232, 8N2, 4800 бод)"),
        note=(
            tr("Частота читается из блока статуса (команда 10H, 16 байт). "
            "Меню 8-1 CAT RATE — 4800 бод.")
        ),
        mode_set=_FT1000MP_MODES_SET,
        mode_get=_FT1000MP_MODES_GET,
        freq_offset=1,
        freq_kind="bcd4",
        mode_offset=7,
        if_offset=8,
        quirks={"bcd_nibble_swap": True},
    ),
    "ft600": YaesuCatProfile(
        name="Yaesu FT-600 (System 600)",
        short_name="FT-600",
        protocol=PROTOCOL_YAESU_BINARY,
        baud_min=4800,
        baud_max=4800,
        default_baud=4800,
        stopbits=2,
        write_delay=0.02,
        cable_hint=tr("кабель CAT/CLONE (6-pin mini-DIN, 8N2, 4800 бод)"),
        note=(
            tr("У FT-600 разъём «CLONE» (6-pin mini-DIN), нужен переходник. "
            "Диапазон режимов меньше, чем у FT-1000MP.")
        ),
        mode_set=_FT600_MODES_SET,
        mode_get=_FT600_MODES_GET,
        status_length=19,
        freq_offset=1,
        freq_kind="binary3",
        mode_offset=6,
        if_offset=None,
        quirks={"bcd_nibble_swap": False},
    ),
    "ft850": YaesuCatProfile(
        name="Yaesu FT-850 / FT-890",
        short_name="FT-850",
        protocol=PROTOCOL_YAESU_BINARY,
        baud_min=4800,
        baud_max=4800,
        default_baud=4800,
        stopbits=2,
        write_delay=0.05,
        cable_hint=tr("кабель CAT (6-pin mini-DIN, 8N2, 4800 бод)"),
        note=(
            tr("FT-850 и FT-890 — одинаковые аппараты, CAT-протокол общий "
            "(как у FT-840). Блок статуса — 19 байт, частота в байтах "
            "2–4 как двоичное число ×10. Отдельного цифрового режима нет: "
            "RTTY/PSK работают в LSB/USB.")
        ),
        mode_set=_FT850_MODES_SET,
        mode_get=_FT850_MODES_GET,
        status_length=19,
        freq_offset=2,
        freq_kind="binary3",
        mode_offset=7,
        if_offset=None,
        quirks={"bcd_nibble_swap": False},
    ),
}

# ---------------------------------------------------------------------------
# Kenwood CAT
#
# uSDX/uSDX+ (DL2MAN, PE1NNZ, threeme3) эмулирует Kenwood TS-480:
# ASCII-команды, заканчивающиеся «;», 8N1. Поддерживаются, в частности,
#   FA;            -> FA00014250000;   (11 цифр частоты)
#   FA00014250000; -> установка частоты
#   MD;            -> MD2;             (1=LSB, 2=USB, 3=CW, 4=FM, 5=AM)
#   MD2;           -> установка режима
#   ID;            -> ID020;
#   IF;            -> расширенный статус (частота + режим)
#   TX;/RX;        -> PTT
# S-метр (SM) в референсной прошивке uSDX не реализован.
# Источники: threeme3/QCX-SSB (usdx.ino, analyseCATcmd), TS-480 PC control.
# ---------------------------------------------------------------------------

PROTOCOL_KENWOOD_ASCII = "kenwood_ascii"

KENWOOD_MODE_NAMES: dict[str, str] = {
    "1": "LSB",
    "2": "USB",
    "3": "CW",
    "4": "FM",
    "5": "AM",
    "6": "FSK",
    "7": "CWR",
    "9": "FSK-R",
}

KENWOOD_SET_MODES: dict[str, str] = {
    "LSB": "1",
    "USB": "2",
    "SSB": "2",
    "CW": "3",
    "CWR": "7",
    "FM": "4",
    "AM": "5",
    "FSK": "6",
    "RTTY": "6",
    "FSK-R": "9",
    "RTTY-R": "9",
}

# uSDX поддерживает только LSB/USB/CW/FM/AM (mode 0..4),
# поэтому CWR ставим обычным CW, а RTTY/FSK не предлагаем.
KENWOOD_USDX_SET_MODES: dict[str, str] = {
    "LSB": "1",
    "USB": "2",
    "SSB": "2",
    "CW": "3",
    "CWR": "3",
    "FM": "4",
    "AM": "5",
}


@dataclass(frozen=True)
class KenwoodCatProfile:
    """Конфигурация трансивера с Kenwood-совместимым ASCII CAT."""

    name: str  # отображаемое имя
    short_name: str  # короткое имя для статуса
    protocol: str
    baud_min: int
    baud_max: int
    default_baud: int
    stopbits: int
    write_delay: float
    cable_hint: str
    note: str = ""
    freq_digits: int = 11
    id_digits: int = 3
    smeter: bool = False
    mode_set: dict[str, str] = field(default_factory=dict)
    quirks: dict[str, object] = field(default_factory=dict)


KENWOOD_PROFILES: dict[str, KenwoodCatProfile] = {
    "usdx": KenwoodCatProfile(
        name="uSDX / uSDX+ (Kenwood CAT)",
        short_name="uSDX",
        protocol=PROTOCOL_KENWOOD_ASCII,
        baud_min=4800,
        baud_max=115200,
        default_baud=9600,
        stopbits=1,
        write_delay=0.01,
        cable_hint=tr("USB-кабель (CDC/FTDI, 8N1)"),
        note=(
            tr("uSDX/uSDX+ эмулирует Kenwood TS-480 (FA, MD, ID, IF). "
            "Скорость должна совпадать с прошивкой: по умолчанию в "
            "программе 9600 бод; в QCX-SSB и старых (tr)uSDX — 38400, "
            "в новых (tr)uSDX R2.00t+ — 115200. "
            "S-метр по CAT не передаётся.")
        ),
        mode_set=KENWOOD_USDX_SET_MODES,
        quirks={"id": "020"},
    ),
}

# Единый реестр для интерфейса настроек
ALL_RIG_PROFILES: dict[str, object] = {
    **RIG_PROFILES, **YAESU_PROFILES, **KENWOOD_PROFILES,
}

RIG_SHORT_NAMES: dict[str, str] = {
    "g90": "G90",
    "x6100": "X6100",
    "x6200": "X6200",
    "ft450": "FT-450",
    "ft710": "FT-710",
    "ft1000mp": "FT-1000MP",
    "ft600": "FT-600",
    "ft850": "FT-850",
    "usdx": "uSDX",
}


def rig_short_name(profile: RigProfile | None) -> str:
    """Короткое имя трансивера по профилю (G90, FT-450, ...)."""
    if profile is None:
        return "G90"
    for key, item in ALL_RIG_PROFILES.items():
        if item is profile:
            return RIG_SHORT_NAMES.get(key, key.upper())
    return getattr(profile, "short_name", "") or getattr(profile, "name", "G90")


class YaesuCatError(G90Error):
    """Ошибка связи с трансивером Yaesu по CAT."""


class KenwoodCatError(G90Error):
    """Ошибка связи с трансивером Kenwood/uSDX по CAT."""


class _SerialRigBase:
    """Общая часть ASCII-клиентов CAT: порт, запись и чтение с таймаутом."""

    ERROR = YaesuCatError

    def __init__(
        self,
        port: str,
        profile: YaesuCatProfile | KenwoodCatProfile,
        baud: int | None = None,
        timeout: float = 0.6,
    ) -> None:
        self.port = port
        self.profile = profile
        self.baud = int(baud or profile.default_baud)
        self.timeout = timeout
        self._handle = None
        self._lock = threading.RLock()

    @staticmethod
    def available_ports() -> list[str]:
        return CivRig.available_ports()

    # -- жизненный цикл ---------------------------------------------------
    def open(self) -> None:
        if serial is None:
            raise self.ERROR(
                tr("Для связи с трансивером нужен пакет pyserial:\n"
                "  pip install pyserial")
            )
        if self._handle is not None:
            return
        prof = self.profile
        try:
            self._handle = serial.Serial(
                self.port,
                self.baud,
                bytesize=8,
                parity="N",
                stopbits=prof.stopbits,
                timeout=self.timeout,
                write_timeout=2.0,
                xonxoff=False,
                rtscts=False,
                dsrdtr=False,
            )
        except Exception as exc:  # noqa: BLE001 - текст показываем пользователю
            raise self.ERROR(
                f"{tr(KEYS[663])}{self.port}: {exc}"
            ) from exc
        CivRig._release_control_lines(self._handle)
        try:
            self._handle.reset_input_buffer()
        except Exception:  # noqa: BLE001 - очистка буфера не критична
            pass
        time.sleep(0.15)

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
        if handle is not None:
            try:
                handle.close()
            except Exception:  # noqa: BLE001 - закрытие не должно падать
                pass

    @property
    def is_open(self) -> bool:
        return self._handle is not None

    # -- низкий уровень ---------------------------------------------------
    def _fail(self, exc: Exception) -> None:
        handle, self._handle = self._handle, None
        if handle is not None:
            try:
                handle.close()
            except Exception:  # noqa: BLE001
                pass
        raise self.ERROR(f"{tr(KEYS[666])}{exc}") from exc

    def _write(self, data: bytes) -> None:
        with self._lock:
            handle = self._handle
            if handle is None:
                raise self.ERROR(tr("Трансивер не подключён."))
            try:
                handle.write(data)
                handle.flush()
            except Exception as exc:  # noqa: BLE001
                self._fail(exc)
        delay = self.profile.write_delay
        if delay > 0:
            time.sleep(delay)

    def _read_exact(self, count: int) -> bytes:
        with self._lock:
            handle = self._handle
            if handle is None:
                raise self.ERROR(tr("Трансивер не подключён."))
            data = bytearray()
            deadline = time.monotonic() + max(self.timeout * 2, 1.2)
            while len(data) < count and time.monotonic() < deadline:
                try:
                    chunk = handle.read(count - len(data))
                except Exception as exc:  # noqa: BLE001
                    self._fail(exc)
                if chunk:
                    data += chunk
                else:
                    time.sleep(0.01)
        if len(data) < count:
            raise self.ERROR(tr("Нет ответа от трансивера."))
        return bytes(data)

    def _read_until(self, terminator: bytes = b";") -> str:
        with self._lock:
            handle = self._handle
            if handle is None:
                raise self.ERROR(tr("Трансивер не подключён."))
            data = bytearray()
            deadline = time.monotonic() + max(self.timeout * 2, 1.2)
            while terminator not in data and time.monotonic() < deadline:
                try:
                    chunk = handle.read(64)
                except Exception as exc:  # noqa: BLE001
                    self._fail(exc)
                if chunk:
                    data += chunk
                else:
                    time.sleep(0.01)
        text = data.decode("ascii", "replace")
        index = text.find(terminator.decode("ascii"))
        if index < 0:
            if not text:
                raise self.ERROR(tr("Нет ответа от трансивера."))
            raise self.ERROR(f"{tr(KEYS[643])}{text!r}")
        return text[:index]


class YaesuAsciiRig(_SerialRigBase):
    """Yaesu с текстовым CAT (FT-450/FT-450D, FT-710 и родственные модели)."""

    def _send(self, command: str) -> None:
        self._write(command.encode("ascii") + b";")

    def _query(self, command: str) -> str:
        with self._lock:
            handle = self._handle
            if handle is None:
                raise YaesuCatError(tr("Трансивер не подключён."))
            try:
                handle.reset_input_buffer()
            except Exception:  # noqa: BLE001
                pass
        self._send(command)
        reply = self._read_until()
        if not reply.upper().startswith(command[:2].upper()):
            raise YaesuCatError(
                f"{tr(KEYS[669])}{command}»: {reply!r}"
            )
        return reply

    # -- чистые функции (тестируются без порта) ---------------------------
    @staticmethod
    def parse_frequency(reply: str) -> int:
        digits = "".join(ch for ch in reply[2:] if ch.isdigit())
        if not digits:
            raise YaesuCatError(f"{tr(KEYS[670])}{reply!r}")
        return int(digits)

    @staticmethod
    def build_frequency(command: str, frequency: int, digits: int = 9) -> str:
        frequency = int(frequency)
        if frequency <= 0:
            raise YaesuCatError(tr("Некорректная частота."))
        return f"{command}{frequency:0{digits}d}"

    @staticmethod
    def parse_mode(reply: str) -> str:
        code = reply[-1:].upper() if len(reply) > 2 else ""
        if not code:
            raise YaesuCatError(f"{tr(KEYS[671])}{reply!r}")
        return YAESU_ASCII_MODES.get(code, f"MD-{code}")

    @staticmethod
    def parse_s_meter(reply: str) -> int | None:
        digits = "".join(ch for ch in reply[2:] if ch.isdigit())
        return int(digits) if digits else None

    # -- команды ----------------------------------------------------------
    def read_frequency(self) -> int:
        return self.parse_frequency(self._query("FA"))

    def read_mode(self) -> str:
        return self.parse_mode(self._query("MD0"))

    def read_s_meter(self) -> int | None:
        try:
            return self.parse_s_meter(self._query("SM0"))
        except YaesuCatError:
            return None

    def read_state(self) -> RigState:
        state = RigState()
        state.frequency = self.read_frequency()
        state.mode = self.read_mode()
        state.s_meter = self.read_s_meter()
        state.updated = time.monotonic()
        return state

    def set_frequency(self, frequency: int) -> None:
        self._send(
            self.build_frequency("FA", frequency, self.profile.freq_digits)
        )

    def set_mode(self, mode: str) -> None:
        code = YAESU_ASCII_SET_MODES.get(mode.strip().upper())
        if code is None:
            raise YaesuCatError(
                f"{tr(KEYS[668])}{mode}»."
            )
        self._send(f"MD0{code}")

class YaesuBinaryRig(_SerialRigBase):
    """Yaesu с двоичными 5-байтными командами (FT-1000MP, FT-600, FT-850)."""

    def _command(self, payload: bytes, expect: int) -> bytes:
        with self._lock:
            handle = self._handle
            if handle is None:
                raise YaesuCatError(tr("Трансивер не подключён."))
            try:
                handle.reset_input_buffer()
            except Exception:  # noqa: BLE001
                pass
        self._write(payload)
        return self._read_exact(expect)

    def _status(self) -> bytes:
        """Запрос блока оперативных данных (10H, U=02H -> 16 байт)."""
        return self._command(
            bytes([0x00, 0x00, 0x00, 0x02, 0x10]),
            self.profile.status_length,
        )

    # -- чистые функции (тестируются без порта) ---------------------------
    @staticmethod
    def encode_bcd(frequency: int, digits: int = 8) -> bytes:
        """BCD-код частоты в формате команд Yaesu (младшие пары вперёд).

        Частота кодируется с шагом 10 Гц: 14.250000 МГц ->
        "01425000" -> 00 50 42 01.
        """
        frequency = int(frequency)
        if frequency <= 0:
            raise YaesuCatError(tr("Некорректная частота."))
        value = frequency // 10
        text = f"{value:0{digits}d}"[-digits:]
        return bytes(
            int(text[index:index + 2], 16)
            for index in range(digits - 2, -1, -2)
        )

    @staticmethod
    def decode_bcd(data: bytes, swap_nibbles: bool = False) -> int:
        """Обратное преобразование к encode_bcd (без множителя 10 Гц)."""
        if not data:
            raise YaesuCatError(tr("Пустой BCD-код частоты."))
        value = 0
        for raw in reversed(bytes(data)):
            byte = int(raw)
            if swap_nibbles:
                byte = ((byte & 0x0F) << 4) | (byte >> 4)
            high, low = byte >> 4, byte & 0x0F
            if high > 9 or low > 9:
                raise YaesuCatError(tr("Некорректный BCD-код частоты."))
            value = value * 100 + high * 10 + low
        return value

    @classmethod
    def parse_status_frequency(
        cls, raw: bytes, profile: YaesuCatProfile
    ) -> int:
        offset = profile.freq_offset
        if profile.freq_kind == "binary3":
            chunk = raw[offset:offset + 3]
            if len(chunk) < 3:
                raise YaesuCatError(tr("Блок статуса короче ожидаемого."))
            value = int.from_bytes(chunk, "big") * 10
            if not _frequency_is_plausible(value):
                raise YaesuCatError(tr("Трансивер вернул неправдоподобную частоту."))
            return value

        chunk = raw[offset:offset + 4]
        if len(chunk) < 4:
            raise YaesuCatError(tr("Блок статуса короче ожидаемого."))
        # В блоке статуса FT-1000MP полубайты в байтах переставлены местами
        for swap in (True, False):
            try:
                value = cls.decode_bcd(chunk, swap_nibbles=swap) * 10
            except YaesuCatError:
                continue
            if _frequency_is_plausible(value):
                return value
        raise YaesuCatError(tr("Не удалось разобрать частоту из блока статуса."))

    @staticmethod
    def parse_status_mode(raw: bytes, profile: YaesuCatProfile) -> str:
        index = profile.mode_offset
        if index >= len(raw):
            raise YaesuCatError(tr("Блок статуса короче ожидаемого."))
        code = raw[index] & 0x07
        mode = profile.mode_get.get(code, f"0x{code:02X}")
        if (
            profile.if_offset is not None
            and profile.if_offset < len(raw)
            and raw[profile.if_offset] & 0x80
        ):
            mode = _reverse_sideband(mode)
        return mode

    # -- команды ----------------------------------------------------------
    def read_frequency(self) -> int:
        return self.parse_status_frequency(self._status(), self.profile)

    def read_mode(self) -> str:
        return self.parse_status_mode(self._status(), self.profile)

    def read_meter(self) -> int | None:
        reply = self._command(
            bytes([0x00, 0x00, 0x00, 0x00, self.profile.meter_opcode]), 5
        )
        return int(reply[0])

    def read_s_meter(self) -> int | None:
        try:
            return self.read_meter()
        except YaesuCatError:
            return None

    def read_state(self) -> RigState:
        raw = self._status()
        state = RigState()
        state.frequency = self.parse_status_frequency(raw, self.profile)
        state.mode = self.parse_status_mode(raw, self.profile)
        state.s_meter = self.read_s_meter()
        state.updated = time.monotonic()
        return state

    def set_frequency(self, frequency: int) -> None:
        self._write(self.encode_bcd(frequency) + bytes([0x0A]))

    def set_mode(self, mode: str) -> None:
        code = self.profile.mode_set.get(mode.strip().upper())
        if code is None:
            raise YaesuCatError(
                f"{tr(KEYS[668])}{mode}»."
            )
        self._write(bytes([0x00, 0x00, 0x00, int(code), 0x0C]))

class KenwoodAsciiRig(_SerialRigBase):
    """Kenwood TS-480-совместимый ASCII CAT (uSDX / uSDX+)."""

    ERROR = KenwoodCatError

    def _send(self, command: str) -> None:
        self._write(command.encode("ascii") + b";")

    def _query(self, command: str) -> str:
        with self._lock:
            handle = self._handle
            if handle is None:
                raise KenwoodCatError(tr("Трансивер не подключён."))
            try:
                handle.reset_input_buffer()
            except Exception:  # noqa: BLE001
                pass
        self._send(command)
        reply = self._read_until()
        if not reply.upper().startswith(command[:2].upper()):
            raise KenwoodCatError(
                f"{tr(KEYS[669])}{command}»: {reply!r}"
            )
        return reply

    # -- чистые функции (тестируются без порта) ---------------------------
    @staticmethod
    def parse_frequency(reply: str) -> int:
        digits = "".join(ch for ch in reply[2:] if ch.isdigit())
        if not digits:
            raise KenwoodCatError(f"{tr(KEYS[670])}{reply!r}")
        value = int(digits)
        if not _frequency_is_plausible(value):
            raise KenwoodCatError(tr("Трансивер вернул неправдоподобную частоту."))
        return value

    @staticmethod
    def build_frequency(command: str, frequency: int, digits: int = 11) -> str:
        frequency = int(frequency)
        if frequency <= 0:
            raise KenwoodCatError(tr("Некорректная частота."))
        return f"{command}{frequency:0{digits}d}"

    @staticmethod
    def parse_mode(reply: str) -> str:
        code = reply[-1:].upper() if len(reply) > 2 else ""
        if not code:
            raise KenwoodCatError(f"{tr(KEYS[671])}{reply!r}")
        return KENWOOD_MODE_NAMES.get(code, f"MD-{code}")

    @staticmethod
    def parse_id(reply: str) -> str:
        digits = "".join(ch for ch in reply[2:] if ch.isdigit())
        if not digits:
            raise KenwoodCatError(f"{tr(KEYS[672])}{reply!r}")
        return digits

    @staticmethod
    def parse_s_meter(reply: str) -> int | None:
        digits = "".join(ch for ch in reply[2:] if ch.isdigit())
        return int(digits) if digits else None

    # -- команды ----------------------------------------------------------
    def read_frequency(self) -> int:
        return self.parse_frequency(self._query("FA"))

    def read_mode(self) -> str:
        return self.parse_mode(self._query("MD"))

    def read_id(self) -> str:
        return self.parse_id(self._query("ID"))

    def read_s_meter(self) -> int | None:
        if not self.profile.smeter:
            return None
        try:
            return self.parse_s_meter(self._query("SM0"))
        except KenwoodCatError:
            return None

    def read_state(self) -> RigState:
        state = RigState()
        state.frequency = self.read_frequency()
        state.mode = self.read_mode()
        state.s_meter = self.read_s_meter()
        state.updated = time.monotonic()
        return state

    def set_frequency(self, frequency: int) -> None:
        self._send(
            self.build_frequency("FA", frequency, self.profile.freq_digits)
        )

    def set_mode(self, mode: str) -> None:
        table = self.profile.mode_set or KENWOOD_SET_MODES
        code = table.get(mode.strip().upper())
        if code is None:
            raise KenwoodCatError(
                f"{tr(KEYS[668])}{mode}»."
            )
        self._send(f"MD{code}")

RigClient = CivRig | YaesuAsciiRig | YaesuBinaryRig | KenwoodAsciiRig
RigProfile = CivRigProfile | YaesuCatProfile | KenwoodCatProfile


def create_rig(
    port: str,
    profile: RigProfile,
    baud: int | None = None,
) -> RigClient:
    """Создаёт клиента CAT нужного диалекта для профиля."""
    if isinstance(profile, KenwoodCatProfile):
        return KenwoodAsciiRig(port, profile, baud=baud)
    if isinstance(profile, YaesuCatProfile):
        if profile.protocol == PROTOCOL_YAESU_ASCII:
            return YaesuAsciiRig(port, profile, baud=baud)
        return YaesuBinaryRig(port, profile, baud=baud)
    return CivRig(port, profile, baud=baud)


def rig_profile(key: str | None) -> RigProfile:
    """Возвращает профиль по ключу или имени модели (с откатом на G90)."""
    value = (key or "").strip()
    found = ALL_RIG_PROFILES.get(value)
    if found is not None:
        return found  # type: ignore[return-value]
    for profile in ALL_RIG_PROFILES.values():
        if getattr(profile, "name", "") == value:
            return profile  # type: ignore[return-value]
    return RIG_PROFILES["g90"]


def detect_rig_port(
    profile: RigProfile | None = None,
    baud: int | None = None,
    ports: list[str] | None = None,
) -> str:
    """Ищет порт, на котором отвечает трансивер. Пустая строка — не найден."""
    prof = profile or RIG_PROFILES["g90"]
    default_baud = int(getattr(prof, "default_baud", 0) or 0)
    candidates: list[int] = []
    for value in (baud, default_baud):
        if value and value not in candidates:
            candidates.append(int(value))
    if not candidates:
        candidates = [19200]

    port_list = ports if ports is not None else CivRig.available_ports()
    for port in port_list:
        for attempt_baud in candidates:
            client = create_rig(port, prof, baud=attempt_baud)
            try:
                client.open()
                state = client.read_state()
            except (G90Error, OSError, ValueError):
                continue
            except Exception:  # noqa: BLE001 - любой сбой = порт не подходит
                continue
            else:
                if state.frequency > 0:
                    return port
            finally:
                client.close()
    return ""


class G90Monitor:
    """Фоновый опрос трансивера и очередь событий для интерфейса."""

    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._client: RigClient | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._state: RigState | None = None
        self._error = ""
        self._profile: RigProfile | None = None

    @property
    def connected(self) -> bool:
        return self._client is not None

    @property
    def port(self) -> str:
        client = self._client
        return client.port if client is not None else ""

    @property
    def profile(self) -> RigProfile | None:
        return self._profile

    @property
    def baud(self) -> int:
        client = self._client
        return int(getattr(client, "baud", 0)) if client is not None else 0

    @property
    def short_name(self) -> str:
        """Короткое имя трансивера для строки статуса."""
        return rig_short_name(self._profile)

    def connect(
        self,
        port: str,
        profile: RigProfile | None = None,
        baud: int | None = None,
    ) -> RigState:
        """Подключается к трансиверу с automatic baud detection."""
        self.disconnect()
        prof = profile or RIG_PROFILES["g90"]
        self._profile = prof

        last_exc: Exception | None = None
        bauds: list[int] = []
        if baud and prof.baud_min <= int(baud) <= prof.baud_max:
            bauds.append(int(baud))
        bauds.append(prof.default_baud)
        bauds = list(dict.fromkeys(bauds))

        for attempt_baud in bauds:
            try:
                client = create_rig(port, prof, baud=attempt_baud)
                client.open()
                try:
                    state = client.read_state()
                except G90Error:
                    client.close()
                    raise
                with self._lock:
                    self._client = client
                    self._state = state
                    self._error = ""
                self._stop.clear()
                self._thread = threading.Thread(
                    target=self._run, name="RigMonitor", daemon=True
                )
                self._thread.start()
                return state
            except G90Error as exc:
                last_exc = exc
                continue

        raise G90Error(
            f"{tr(KEYS[673])}{port}:\n"
            f"{last_exc}"
        ) from last_exc

    def disconnect(self) -> None:
        self._stop.set()
        with self._lock:
            client, self._client = self._client, None
        if client is not None:
            client.close()
        thread = self._thread
        if (
            thread is not None
            and thread.is_alive()
            and thread is not threading.current_thread()
        ):
            thread.join(timeout=2.0)
        self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                client = self._client
            if client is None:
                break
            try:
                state = client.read_state()
            except G90Error as exc:
                with self._lock:
                    self._error = str(exc)
                self._queue.put(("error", str(exc)))
            else:
                with self._lock:
                    self._state = state
                    self._error = ""
                self._queue.put(("state", state))
            self._stop.wait(1.0)

    def current_state(self) -> RigState | None:
        with self._lock:
            return self._state

    def set_frequency(self, frequency: int) -> None:
        """Перестраивает трансивер на частоту в Гц (для кнопки QSY)."""
        with self._lock:
            client = self._client
        if client is None:
            raise G90Error(tr("Трансивер не подключён."))
        client.set_frequency(int(frequency))
        with self._lock:
            if self._state is not None:
                self._state.frequency = int(frequency)
                self._state.updated = time.monotonic()

    @property
    def error(self) -> str:
        with self._lock:
            return self._error

    @property
    def drain(self) -> list[tuple[str, object]]:
        events: list[tuple[str, object]] = []
        while True:
            try:
                events.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return events


# ---------------------------------------------------------------------------
# Хранилище
# ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS qso (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    qso_date TEXT NOT NULL DEFAULT '',
    time_on TEXT NOT NULL DEFAULT '',
    time_off TEXT NOT NULL DEFAULT '',
    callsign TEXT NOT NULL DEFAULT '',
    band TEXT NOT NULL DEFAULT '',
    freq REAL,
    mode TEXT NOT NULL DEFAULT '',
    rst_sent TEXT NOT NULL DEFAULT '',
    rst_recv TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    qth TEXT NOT NULL DEFAULT '',
    grid TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL DEFAULT '',
    power TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL DEFAULT '',
    qsl_sent TEXT NOT NULL DEFAULT '',
    qsl_sent_date TEXT NOT NULL DEFAULT '',
    qsl_recv TEXT NOT NULL DEFAULT '',
    qsl_recv_date TEXT NOT NULL DEFAULT '',
    qsl_via TEXT NOT NULL DEFAULT '',
    awards TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_qso_date ON qso(qso_date);
CREATE INDEX IF NOT EXISTS idx_qso_call ON qso(callsign);
CREATE INDEX IF NOT EXISTS idx_qso_call_upper ON qso(UPPER(callsign));
"""


def create_db_backup(
    db_path: str | Path,
    keep: int = BACKUP_KEEP,
    backup_dir: str | Path | None = None,
) -> Path | None:
    """Создаёт резервную копию базы и оставляет последние `keep` копий.

    Возвращает путь к копии или None, если база пуста или ещё не создана.
    """
    db_path = Path(db_path)
    if not db_path.exists():
        return None

    source = sqlite3.connect(str(db_path))
    try:
        try:
            empty = source.execute(
                "SELECT COUNT(*) FROM qso"
            ).fetchone()[0] == 0
        except sqlite3.Error:
            empty = False
        if empty:
            return None

        folder = (
            Path(backup_dir)
            if backup_dir is not None
            else db_path.parent / "backups"
        )
        folder.mkdir(parents=True, exist_ok=True)
        stamp = now_utc().strftime("%Y-%m-%d_%H%M%S")
        target = folder / f"{db_path.stem}_{stamp}.db"
        suffix = 1
        while target.exists():
            target = folder / f"{db_path.stem}_{stamp}_{suffix}.db"
            suffix += 1

        destination = sqlite3.connect(str(target))
        try:
            with db_lock_for(db_path):
                source.backup(destination)
        finally:
            destination.close()

        backups = sorted(
            folder.glob(f"{db_path.stem}_*.db"),
            key=lambda item: (item.stat().st_mtime, item.name),
            reverse=True,
        )
        for old in backups[max(1, keep):]:
            try:
                old.unlink()
            except OSError:
                pass
        return target
    finally:
        source.close()


# Разные соединения (GUI и HTTP-сервер телефона) работают с одним файлом БД.
# Общий лок сериализует запись, а WAL позволяет читать параллельно.
_DB_LOCKS: dict[str, threading.RLock] = {}
_DB_LOCKS_GUARD = threading.Lock()


def db_lock_for(path: str | Path) -> threading.RLock:
    """Возвращает один и тот же лок для всех соединений к файлу БД."""
    key = ":memory:" if str(path) == ":memory:" else str(Path(path).resolve())
    with _DB_LOCKS_GUARD:
        lock = _DB_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _DB_LOCKS[key] = lock
        return lock


class LogbookDB:
    """База QSO на SQLite."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.lock = db_lock_for(path)
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(str(self.path))
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA busy_timeout = 5000")
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.executescript(SCHEMA)
            self._migrate_columns()
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_qso_qsl ON qso(qsl_recv)"
            )
            self.conn.commit()

    def _migrate_columns(self) -> None:
        """Добавляет новые столбцы в базу, созданную старой версией."""
        existing = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(qso)")
        }
        for field in FIELDS:
            if field in existing:
                continue
            column_type = (
                "REAL" if field == "freq" else "TEXT NOT NULL DEFAULT ''"
            )
            self.conn.execute(
                f"ALTER TABLE qso ADD COLUMN {field} {column_type}"
            )

    # -- служебное ---------------------------------------------------------
    @staticmethod
    def _values(qso: dict) -> list:
        values = []
        for field in FIELDS:
            value = qso.get(field)
            if field == "freq":
                try:
                    values.append(float(value) if value not in (None, "") else None)
                except (TypeError, ValueError):
                    values.append(None)
            else:
                values.append("" if value is None else str(value))
        return values

    # -- CRUD --------------------------------------------------------------
    def add(self, qso: dict) -> int:
        with self.lock:
            placeholders = ", ".join("?" for _ in FIELDS)
            sql = (
                f"INSERT INTO qso ({', '.join(FIELDS)}, created_at) "
                f"VALUES ({placeholders}, ?)"
            )
            cursor = self.conn.execute(
                sql,
                self._values(qso) + [now_utc().strftime("%Y-%m-%d %H:%M:%S")],
            )
            self.conn.commit()
            return int(cursor.lastrowid)

    def add_many(self, qsos: list[dict]) -> int:
        with self.lock:
            if not qsos:
                return 0
            placeholders = ", ".join("?" for _ in FIELDS)
            sql = (
                f"INSERT INTO qso ({', '.join(FIELDS)}, created_at) "
                f"VALUES ({placeholders}, ?)"
            )
            created = now_utc().strftime("%Y-%m-%d %H:%M:%S")
            rows = [self._values(qso) + [created] for qso in qsos]
            self.conn.executemany(sql, rows)
            self.conn.commit()
            return len(rows)

    # -- JTDX ADIF import --------------------------------------------------
    def import_jtdx_adif(
        self, path: str | Path, limit: int = 50
    ) -> int:
        """Импортирует последние QSO из ADIF файла JTDX."""
        with self.lock:
            adif_path = Path(path)
            if not adif_path.exists():
                return 0
            try:
                text = read_text_file(adif_path)
                records = parse_adif(text)
            except (OSError, ValueError, UnicodeError):
                return 0
            if not records:
                return 0
            # Берём последние limit записей
            recent = records[-limit:]
            new_qsos: list[dict] = []
            # Промежуточная БД нужна, чтобы не пропустить дубликаты внутри
            # самой пачки: add_many() выполняется только в конце импорта.
            pending = LogbookDB(":memory:")
            try:
                for record in recent:
                    try:
                        qso = qso_from_adif(record)
                    except ValueError:
                        continue
                    if self.is_duplicate(qso) or pending.is_duplicate(qso):
                        continue
                    pending.add(qso)
                    new_qsos.append(qso)
            finally:
                pending.close()
            if new_qsos:
                self.add_many(new_qsos)
            return len(new_qsos)

    def update(self, qso_id: int, qso: dict) -> None:
        with self.lock:
            assignments = ", ".join(f"{field} = ?" for field in FIELDS)
            self.conn.execute(
                f"UPDATE qso SET {assignments} WHERE id = ?",
                self._values(qso) + [qso_id],
            )
            self.conn.commit()

    def delete(self, qso_ids: list[int]) -> None:
        with self.lock:
            self.conn.executemany(
                "DELETE FROM qso WHERE id = ?",
                [(qso_id,) for qso_id in qso_ids],
            )
            self.conn.commit()

    def get(self, qso_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM qso WHERE id = ?", (qso_id,)).fetchone()
        return dict(row) if row else None

    def count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM qso").fetchone()[0])

    def count_callsign(self, callsign: str) -> int:
        """Сколько QSO в журнале проведено с этим позывным."""
        callsign = (callsign or "").strip().upper()
        if not callsign:
            return 0
        row = self.conn.execute(
            "SELECT COUNT(*) FROM qso WHERE UPPER(callsign) = ?", (callsign,)
        ).fetchone()
        return int(row[0])

    def recent_callsign(self, callsign: str, limit: int = 10) -> list[dict]:
        """Последние QSO с этим позывным, новые сверху."""
        callsign = (callsign or "").strip().upper()
        if not callsign:
            return []
        rows = self.conn.execute(
            "SELECT * FROM qso WHERE UPPER(callsign) = ?"
            " ORDER BY qso_date DESC, time_on DESC, id DESC LIMIT ?",
            (callsign, int(limit)),
        ).fetchall()
        return [dict(row) for row in rows]

    def callsign_suggestions(self, prefix: str, limit: int = 8) -> list[str]:
        """Недавние позывные из лога по префиксу для автодополнения."""
        prefix = (prefix or "").strip().upper()
        if len(prefix) < 2:
            return []
        rows = self.conn.execute(
            "SELECT callsign FROM qso WHERE UPPER(callsign) LIKE ?"
            " GROUP BY UPPER(callsign) ORDER BY MAX(qso_date) DESC,"
            " MAX(time_on) DESC LIMIT ?",
            (prefix + "%", int(limit)),
        ).fetchall()
        return [str(row[0]).strip().upper() for row in rows if row[0]]

    def worked_summary(self, callsign: str) -> dict:
        """Сводка предыдущих QSO с позывным (включая базовый без '/...').

        Если точного совета нет, используются QSO с базовым позывным
        (например, R1ABC/P считается уже работанным, если был R1ABC).
        """
        call = re.sub(r"\s+", "", str(callsign or "")).upper()
        if not call:
            return {
                "callsign": "", "count": 0, "last": None,
                "bands": set(), "modes": set(),
            }
        base = call.split("/", 1)[0]
        rows = self.conn.execute(
            "SELECT callsign, qso_date, time_on, band, mode FROM qso"
            " WHERE UPPER(callsign) IN (?, ?)"
            " ORDER BY qso_date DESC, time_on DESC, id DESC",
            (call, base),
        ).fetchall()
        exact = [
            dict(row) for row in rows
            if str(row["callsign"]).strip().upper() == call
        ]
        matched = exact or [
            dict(row) for row in rows
            if str(row["callsign"]).strip().upper() == base
        ]
        return {
            "callsign": call if exact else base,
            "count": len(matched),
            "last": matched[0] if matched else None,
            "bands": {
                str(row["band"]).strip().upper()
                for row in matched if str(row["band"] or "").strip()
            },
            "modes": {
                str(row["mode"]).strip().upper()
                for row in matched if str(row["mode"] or "").strip()
            },
        }

    def known_slots(self) -> dict:
        """Множества стран, квадратов и наград, уже отмеченных в журнале."""
        countries: set[str] = set()
        grids: set[str] = set()
        awards: dict[str, set[str]] = {}
        for row in self.conn.execute("SELECT country, grid, awards FROM qso"):
            country = str(row["country"] or "").strip().upper()
            if country:
                countries.add(country)
            grid = str(row["grid"] or "").strip().upper()[:4]
            if grid:
                grids.add(grid)
            for category, codes in parse_awards(row["awards"] or "").items():
                awards.setdefault(category, set()).update(codes)
        return {"countries": countries, "grids": grids, "awards": awards}

    def query(
        self,
        search: str = "",
        band: str = "",
        mode: str = "",
        date_from: str = "",
        date_to: str = "",
        qsl: str = "",
    ) -> list[dict]:
        sql = "SELECT * FROM qso WHERE 1 = 1"
        params: list = []

        search = (search or "").strip()
        if search:
            like = f"%{search}%"
            sql += (
                " AND (callsign LIKE ? OR name LIKE ? OR qth LIKE ?"
                " OR country LIKE ? OR grid LIKE ? OR comment LIKE ?"
                " OR operator LIKE ?)"
            )
            params.extend([like] * 7)
        if band:
            sql += " AND band = ?"
            params.append(band)
        if mode:
            sql += " AND mode = ?"
            params.append(mode)
        if date_from:
            sql += " AND qso_date >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND qso_date <= ?"
            params.append(date_to)
        if qsl == "Ожидают ответа":
            sql += " AND qsl_sent = 'Y' AND qsl_recv != 'Y'"
        elif qsl == "Получены":
            sql += " AND qsl_recv = 'Y'"
        elif qsl == "Не отправлены":
            sql += " AND qsl_sent != 'Y'"

        sql += " ORDER BY qso_date DESC, time_on DESC, id DESC"
        rows = self.conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def find_similar(
        self,
        callsign: str,
        qso_date: str,
        band: str,
        mode: str,
        exclude_id: int | None = None,
    ) -> list[dict]:
        """Похожие QSO за день на том же диапазоне и моде.

        Учитывается базовый позывной: R1ABC/P совпадает с R1ABC.
        """
        rows = self.conn.execute(
            "SELECT * FROM qso WHERE qso_date = ?"
            " AND IFNULL(band, '') = ? AND IFNULL(mode, '') = ?"
            " ORDER BY time_on, id",
            (qso_date, band, mode),
        ).fetchall()
        call = clean_callsign(callsign)
        base = call.split("/", 1)[0]
        result: list[dict] = []
        for row in rows:
            if exclude_id is not None and row["id"] == exclude_id:
                continue
            other = clean_callsign(row["callsign"])
            if other == call or other == base or other.split("/", 1)[0] == base:
                result.append(dict(row))
        return result

    def is_duplicate(
        self, qso: dict, exclude_id: int | None = None
    ) -> dict | None:
        """Возвращает найденный дубликат или None.

        Ключ: дата, диапазон, мода, позывной (включая базовый) и время ЧЧ:ММ.
        Время из ADIF вида «120000» и журнала «12:00» считается одинаковым.
        """
        when = ""
        if qso.get("time_on"):
            try:
                when = parse_time_input(qso["time_on"])
            except (TypeError, ValueError):
                when = ""
        for row in self.find_similar(
            qso.get("callsign", ""), qso.get("qso_date", ""),
            qso.get("band", ""), qso.get("mode", ""),
            exclude_id=exclude_id,
        ):
            if not when:
                return row
            try:
                row_when = parse_time_input(row.get("time_on", ""))
            except (TypeError, ValueError):
                row_when = ""
            if not row_when or row_when == when:
                return row
        return None

    def stats(self) -> dict:
        conn = self.conn
        total = int(conn.execute("SELECT COUNT(*) FROM qso").fetchone()[0])
        unique_calls = int(
            conn.execute("SELECT COUNT(DISTINCT UPPER(callsign)) FROM qso").fetchone()[0]
        )
        countries = int(
            conn.execute(
                "SELECT COUNT(DISTINCT UPPER(country)) FROM qso"
                " WHERE TRIM(country) <> ''"
            ).fetchone()[0]
        )
        countries_confirmed = int(
            conn.execute(
                "SELECT COUNT(DISTINCT UPPER(country)) FROM qso"
                " WHERE TRIM(country) <> '' AND qsl_recv = 'Y'"
            ).fetchone()[0]
        )
        by_band = [
            (row[0], int(row[1]))
            for row in conn.execute(
                "SELECT band, COUNT(*) FROM qso GROUP BY band"
                " ORDER BY COUNT(*) DESC, band"
            ).fetchall()
        ]
        by_mode = [
            (row[0], int(row[1]))
            for row in conn.execute(
                "SELECT mode, COUNT(*) FROM qso GROUP BY mode"
                " ORDER BY COUNT(*) DESC, mode"
            ).fetchall()
        ]
        by_country = [
            (row[0], int(row[1]))
            for row in conn.execute(
                "SELECT country, COUNT(*) FROM qso WHERE TRIM(country) <> ''"
                " GROUP BY UPPER(country) ORDER BY COUNT(*) DESC, country LIMIT 200"
            ).fetchall()
        ]
        by_year = [
            (row[0], int(row[1]))
            for row in conn.execute(
                "SELECT substr(qso_date, 1, 4) AS y, COUNT(*) FROM qso"
                " GROUP BY y ORDER BY y DESC"
            ).fetchall()
        ]
        period = conn.execute(
            "SELECT MIN(qso_date), MAX(qso_date) FROM qso"
        ).fetchone()

        grids_worked: set[str] = set()
        grids_confirmed: set[str] = set()
        awards_worked: dict[str, set[str]] = {}
        awards_confirmed: dict[str, set[str]] = {}
        for country, grid, awards, qsl_recv in conn.execute(
            "SELECT country, grid, awards, qsl_recv FROM qso"
        ):
            confirmed = qsl_recv == "Y"
            code = (grid or "").strip().upper()[:4]
            if code:
                grids_worked.add(code)
                if confirmed:
                    grids_confirmed.add(code)
            for category, codes in parse_awards(awards or "").items():
                awards_worked.setdefault(category, set()).update(codes)
                if confirmed:
                    awards_confirmed.setdefault(category, set()).update(codes)

        awards_progress = [
            (tr("DXCC (страны)"), countries, countries_confirmed),
        ]
        for category in ("RDA", "RAFA", "IOTA", "WFF"):
            awards_progress.append(
                (
                    category,
                    len(awards_worked.get(category, set())),
                    len(awards_confirmed.get(category, set())),
                )
            )
        awards_progress.append(
            (tr("Квадраты локатора"), len(grids_worked), len(grids_confirmed))
        )

        return {
            "total": total,
            "unique_calls": unique_calls,
            "countries": countries,
            "countries_confirmed": countries_confirmed,
            "by_band": by_band,
            "by_mode": by_mode,
            "by_country": by_country,
            "by_year": by_year,
            "awards": awards_progress,
            "first_date": period[0] or "",
            "last_date": period[1] or "",
        }

    def close(self) -> None:
        """Закрыть соединение с БД."""
        try:
            self.conn.close()
        except sqlite3.Error:
            pass


# ===========================================================================
# ГРАФИЧЕСКИЙ ИНТЕРФЕЙС
# ===========================================================================

# Демонстрационные связи: (дней назад, время UTC, позывной, диапазон, мода,
# RST передан, RST принят, имя, QTH, локатор, страна, мощность, комментарий)
DEMO_QSOS = [
    (1, "08:12", "R1ABC", "20m", "FT8", "599", "599", "Иван", "Москва", "KO85", "Россия", "100 Вт", "Стабильный сигнал, -08 дБ"),
    (2, "16:40", "DL1ABC", "40m", "SSB", "59", "58", "Hans", "Берлин", "JO62", "Германия", "100 Вт", "Хорошее прохождение"),
    (4, "05:25", "K1JT", "20m", "FT8", "599", "599", "Joe", "Принстон", "FN20", "США", "50 Вт", "Автор WSJT-X"),
    (5, "21:03", "JA1XYZ", "15m", "CW", "599", "579", "Ken", "Токио", "PM95", "Япония", "100 Вт", "Долгий путь"),
    (7, "12:18", "RW4AA", "10m", "SSB", "59", "59", "Алексей", "Самара", "LO53", "Россия", "100 Вт", ""),
    (8, "18:55", "SP9XXX", "80m", "SSB", "59", "57", "Piotr", "Краков", "JO90", "Польша", "100 Вт", "Небольшой QSB"),
    (9, "06:47", "F5ABC", "30m", "CW", "599", "599", "Jean", "Лион", "JN25", "Франция", "50 Вт", "QRP"),
    (11, "14:30", "I2XYZ", "17m", "FT4", "599", "599", "Marco", "Милан", "JN45", "Италия", "50 Вт", ""),
    (12, "09:10", "OH2BH", "12m", "CW", "599", "599", "Martti", "Хельсинки", "KP20", "Финляндия", "100 Вт", "Классика"),
    (14, "19:22", "LZ1AA", "160m", "CW", "599", "559", "Georgi", "София", "KN12", "Болгария", "100 Вт", "Ночная связь"),
    (15, "07:05", "RA0QQ", "20m", "SSB", "59", "58", "Олег", "Иркутск", "OO22", "Россия", "100 Вт", ""),
    (16, "22:40", "UB3ABC", "2m", "FM", "59", "59", "Дмитрий", "Тула", "KO84", "Россия", "50 Вт", "Через репитер"),
    (18, "11:15", "EA4DD", "15m", "FT8", "599", "599", "Carlos", "Мадрид", "IN80", "Испания", "100 Вт", ""),
    (19, "20:08", "PY2XX", "10m", "SSB", "59", "57", "Paulo", "Сан-Паулу", "GG66", "Бразилия", "100 Вт", "Громко"),
    (21, "04:50", "VK3ZZ", "20m", "FT8", "599", "599", "Bill", "Мельбурн", "QF22", "Австралия", "100 Вт", "Редкое открытие"),
    (23, "17:37", "UA9MA", "40m", "CW", "599", "599", "Сергей", "Омск", "MO64", "Россия", "100 Вт", ""),
    (25, "13:02", "YO3BBB", "6m", "SSB", "59", "55", "Andrei", "Бухарест", "KN34", "Румыния", "50 Вт", "Спорадик E"),
    (26, "10:44", "4X1AA", "17m", "FT8", "599", "599", "David", "Тель-Авив", "KM72", "Израиль", "100 Вт", ""),
    (28, "23:11", "ZL1AA", "80m", "CW", "599", "579", "John", "Окленд", "RF73", "Новая Зеландия", "100 Вт", "Long path"),
    (30, "15:26", "UA3XYZ", "20m", "RTTY", "599", "599", "Николай", "Калуга", "KO84", "Россия", "100 Вт", ""),
]


def clean_callsign(value: str) -> str:
    """Приводит введённый позывной к виду для сравнения."""
    return re.sub(r"\s+", "", str(value or "")).upper()


def valid_callsign(call: str) -> bool:
    """Проверка позывного, достаточная для показа подсказки."""
    return bool(
        call
        and CALLSIGN_RE.fullmatch(call)
        and re.search(r"[A-Z]", call)
    )


def describe_worked(
    summary: dict, known: dict, current: dict[str, str], call: str
) -> tuple[str, str]:
    """Текст индикатора и его вид: 'new' (новое) или 'worked' (было)."""
    country = (current.get("country") or "").strip().upper()
    grid = (current.get("grid") or "").strip().upper()[:4]
    band = (current.get("band") or "").strip().upper()
    mode = (current.get("mode") or "").strip().upper()
    awards = parse_awards(current.get("awards") or "")

    new_slots: list[str] = []
    if country and country not in known.get("countries", set()):
        new_slots.append(tr("новая страна"))
    if grid and grid not in known.get("grids", set()):
        new_slots.append(tr("новый квадрат"))
    new_awards = [
        f"{category} {code}"
        for category, codes in awards.items()
        for code in sorted(codes)
        if code not in known.get("awards", {}).get(category, set())
    ]
    if new_awards:
        shown = ", ".join(new_awards[:3])
        if len(new_awards) > 3:
            shown += f" +{len(new_awards) - 3}"
        new_slots.append(tr("новые награды: ") + shown)

    count = int(summary.get("count", 0))
    if not count:
        text = tr("Новый позывной")
    else:
        last = summary.get("last") or {}
        text = f"{tr(KEYS[674])}{count} QSO"
        if last.get("qso_date"):
            text += f"{tr(KEYS[675])}{last['qso_date']}"
        worked_call = summary.get("callsign", "")
        if worked_call and worked_call != call:
            text += f"{tr(KEYS[676])}{worked_call})"
        if band and band not in summary.get("bands", set()):
            new_slots.insert(0, tr("новый диапазон"))
        if mode and mode not in summary.get("modes", set()):
            new_slots.append(tr("новая мода"))
        if not new_slots:
            new_slots.append(tr("всё уже было"))
            return text + " · " + ", ".join(new_slots), "worked"

    if new_slots:
        text += " · " + ", ".join(new_slots)
    return text, "new"


class WorkedIndicator:
    """Подпись под полем позывного: новый он или уже работанный."""

    TRACKED = ("callsign", "band", "mode", "country", "grid", "awards")

    def __init__(
        self,
        master: tk.Misc,
        db: LogbookDB,
        variables: dict[str, tk.StringVar],
        palette: dict[str, str],
        font: tuple | None = None,
        entry: tk.Widget | None = None,
    ) -> None:
        self.master = master
        self.db = db
        self.vars = variables
        self.palette = palette
        self.entry = entry
        self._job: str | None = None
        self.label = tk.Label(
            master, text="", anchor="w", justify="left",
            background=palette["bg"], foreground=palette["muted"],
            font=font, wraplength=240,
        )
        for field in self.TRACKED:
            var = variables.get(field)
            if var is not None:
                var.trace_add("write", self._on_change)
        self.refresh()

    def _on_change(self, *_args) -> None:
        """Пересчёт с небольшой задержкой, чтобы не опрашивать БД на каждую букву."""
        try:
            if not self.label.winfo_exists():
                return
        except tk.TclError:
            return
        if self._job is not None:
            try:
                self.master.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        try:
            self._job = self.master.after(120, self.refresh)
        except tk.TclError:
            pass

    def refresh(self) -> None:
        self._job = None
        try:
            if not self.label.winfo_exists():
                return
        except tk.TclError:
            return

        call = clean_callsign(self.vars["callsign"].get())
        if not valid_callsign(call):
            self.label.configure(text="", foreground=self.palette["muted"])
            self._set_entry_color(self.palette["fg"])
            return

        summary = self.db.worked_summary(call)
        known = self.db.known_slots()
        current = {
            field: (self.vars.get(field).get() if self.vars.get(field) else "")
            for field in ("band", "mode", "country", "grid", "awards")
        }
        text, kind = describe_worked(summary, known, current, call)
        last = summary.get("last") or {}
        duplicate = bool(
            last
            and last.get("qso_date") == today_iso()
            and last.get("band") == current["band"]
            and last.get("mode") == current["mode"]
        )
        if duplicate:
            text = (text + " · " + tr("возможный дубль")).strip(" ·")
        color = (
            self.palette["error"] if duplicate else
            self.palette["accent"] if kind == "new" else self.palette["muted"]
        )
        self.label.configure(text=text, foreground=color)
        self._set_entry_color(
            self.palette["error"] if duplicate else self.palette["fg"]
        )

    def _set_entry_color(self, color: str) -> None:
        if self.entry is None:
            return
        try:
            self.entry.configure(foreground=color)
        except tk.TclError:
            pass

    def apply_theme(self, palette: dict[str, str]) -> None:
        self.palette = palette
        self.label.configure(background=palette["bg"])
        self.refresh()

    def destroy(self) -> None:
        if self._job is not None:
            try:
                self.master.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None


class QsoForm(ttk.Frame):
    """Постоянная форма нового QSO в правой панели главного окна."""

    def __init__(self, master: tk.Misc, app: "RadioLogApp") -> None:
        super().__init__(master)
        self.app = app
        self.db = app.db
        self.callbook = app.callbook
        self.rig = app.rig
        self.palette = app.palette
        self.vars: dict[str, tk.StringVar] = {}
        self._last_band_default = ""
        self._lookup_queue: queue.Queue | None = None
        self._lookup_job: str | None = None
        self._clock_job: str | None = None
        self._build()
        self.clear()

    # -- построение --------------------------------------------------------
    def _build(self) -> None:
        palette = self.palette

        footer = ttk.Frame(self)
        footer.pack(side="bottom", fill="x", pady=(6, 0))

        container = ttk.Frame(self)
        container.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(
            container, background=palette["bg"], highlightthickness=0,
            borderwidth=0, takefocus=False,
        )
        scrollbar = ttk.Scrollbar(
            container, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.body = ttk.Frame(self.canvas, padding=(2, 2, 8, 2))
        self._body_window = self.canvas.create_window(
            (0, 0), window=self.body, anchor="nw"
        )
        self.body.bind("<Configure>", self._on_body_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.body.columnconfigure(1, weight=1)

        self.callsign_entry = self._add_callsign_row(0)

        row = 1
        row = self._add_field(row, "qso_date", tr("Дата (UTC) *"), width=16)
        row = self._add_clock_row(row)
        row = self._add_field(
            row, "band", tr("Диапазон *"), width=10,
            values=list(BAND_NAMES), on_select=self._on_band_change,
        )
        row = self._add_field(row, "freq", tr("Частота, МГц"), width=16)
        row = self._add_field(
            row, "mode", tr("Мода *"), width=10, values=list(MODES)
        )
        row = self._add_field(row, "rst_sent", tr("RST передан"), width=10)
        row = self._add_field(row, "rst_recv", tr("RST принят"), width=10)
        row = self._add_field(row, "name", tr("Имя"), width=20)
        row = self._add_field(row, "qth", "QTH", width=20)
        row = self._add_field(row, "grid", tr("QTH-локатор"), width=16)
        row = self._add_field(row, "country", tr("Страна"), width=20)
        row = self._add_field(row, "operator", tr("Оператор"), width=20)
        row = self._add_field(row, "awards", tr("Награды"), width=24)

        ttk.Label(self.body, text=tr("Комментарий")).grid(
            row=row, column=0, sticky="ne", padx=(0, 8), pady=3
        )
        self.comment_text = tk.Text(
            self.body, height=4, width=24, wrap="word",
            relief="solid", borderwidth=1,
            background=palette["field"],
            foreground=palette["fg"],
            insertbackground=palette["fg"],
            selectbackground=palette["select_bg"],
            selectforeground=palette["select_fg"],
            highlightbackground=palette["field_border"],
            highlightcolor=palette["accent"],
        )
        self.comment_text.grid(row=row, column=1, sticky="we", pady=3)
        self.comment_text.bind("<Control-Return>", self._on_save_shortcut)
        row += 1

        ttk.Label(
            self.body, text=tr("* — обязательные поля"), style="Hint.TLabel"
        ).grid(row=row, column=0, columnspan=2, sticky="w", pady=(4, 0))

        self.worked = WorkedIndicator(
            self.callsign_cell, self.db, self.vars, palette,
            font=(self.app.family, 9), entry=self.callsign_entry,
        )
        self.worked.label.pack(fill="x", pady=(2, 0))

        self._bind_mousewheel(self.canvas)

        self.save_button = ttk.Button(
            footer, text=tr("Сохранить QSO"), style="Accent.TButton",
            command=self.save,
        )
        self.save_button.pack(fill="x")
        actions = ttk.Frame(footer)
        actions.pack(fill="x", pady=(6, 0))
        self.rig_button = ttk.Button(
            actions, text=f"{tr(KEYS[677])}{self._rig_short()}", command=self.fill_from_rig
        )
        self.rig_button.pack(side="left", fill="x", expand=True)
        ttk.Button(
            actions, text=tr("Очистить"), command=self.clear
        ).pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.status_label = ttk.Label(
            footer, text="", style="Hint.TLabel", wraplength=300,
            justify="left",
        )
        self.status_label.pack(fill="x", pady=(6, 0))

    def _add_callsign_row(self, row: int) -> ttk.Entry:
        ttk.Label(self.body, text=tr("Позывной *")).grid(
            row=row, column=0, sticky="e", padx=(0, 8), pady=3
        )
        self.callsign_cell = ttk.Frame(self.body)
        self.callsign_cell.grid(row=row, column=1, sticky="we", pady=3)
        fields = ttk.Frame(self.callsign_cell)
        fields.pack(fill="x")
        var = tk.StringVar()
        self.vars["callsign"] = var
        entry = ttk.Combobox(
            fields, textvariable=var, width=14, values=()
        )
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", self._on_save_shortcut)
        entry.bind("<KeyRelease>", self._on_callsign_type)
        entry.bind("<<ComboboxSelected>>", self._on_callsign_pick)
        self.lookup_button = ttk.Button(
            fields, text=tr("Найти"), width=7, command=self.lookup_callsign
        )
        self.lookup_button.pack(side="left", padx=(6, 0))
        return entry

    def _on_callsign_type(self, _event=None) -> None:
        """Подсказка позывных из собственного лога при наборе."""
        prefix = self.vars["callsign"].get().strip().upper()
        self.callsign_entry["values"] = self.db.callsign_suggestions(prefix)

    def _on_callsign_pick(self, _event=None) -> None:
        """При выборе позывного подставить известные данные из последнего QSO."""
        call = self.vars["callsign"].get().strip().upper()
        rows = self.db.recent_callsign(call, limit=1)
        if not rows:
            return
        last = rows[0]
        for field in ("name", "qth", "grid", "country"):
            var = self.vars.get(field)
            value = str(last.get(field) or "")
            if var is not None and value and not var.get().strip():
                var.set(value)

    def _add_field(
        self,
        row: int,
        field: str,
        label: str,
        width: int = 18,
        values: list[str] | None = None,
        on_select=None,
    ) -> int:
        ttk.Label(self.body, text=label).grid(
            row=row, column=0, sticky="e", padx=(0, 8), pady=3
        )
        var = tk.StringVar()
        self.vars[field] = var
        if values is not None:
            widget: tk.Widget = ttk.Combobox(
                self.body, textvariable=var, values=values,
                state="readonly", width=width,
            )
            if on_select is not None:
                widget.bind("<<ComboboxSelected>>", on_select)
        else:
            widget = ttk.Entry(self.body, textvariable=var, width=width)
        widget.bind("<Return>", self._on_save_shortcut)
        widget.grid(row=row, column=1, sticky="we", pady=3)
        return row + 1

    def _add_clock_row(self, row: int) -> int:
        """Строка с текущим временем UTC, обновляется в реальном времени."""
        ttk.Label(self.body, text=tr("Время (UTC)")).grid(
            row=row, column=0, sticky="e", padx=(0, 8), pady=3
        )
        self.time_var = tk.StringVar()
        self.clock_entry = ttk.Entry(
            self.body, textvariable=self.time_var, width=10,
            state="readonly", justify="center",
        )
        self.clock_entry.grid(row=row, column=1, sticky="we", pady=3)
        self._tick_clock()
        return row + 1

    def _tick_clock(self) -> None:
        """Показывает текущее время UTC и планирует следующее обновление."""
        try:
            if not self.winfo_exists():
                return
            self.time_var.set(now_utc().strftime("%H:%M:%S"))
        except tk.TclError:
            return
        self._clock_job = self.after(250, self._tick_clock)

    def _on_body_configure(self, _event=None) -> None:
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        except tk.TclError:
            pass

    def _on_canvas_configure(self, event) -> None:
        try:
            self.canvas.itemconfigure(self._body_window, width=event.width)
        except tk.TclError:
            pass

    def _on_mousewheel(self, event) -> str:
        delta = getattr(event, "delta", 0)
        if delta:
            self.canvas.yview_scroll(-1 if delta > 0 else 1, "units")
        return "break"

    def _bind_mousewheel(self, widget: tk.Misc) -> None:
        if not isinstance(widget, tk.Text):
            widget.bind("<MouseWheel>", self._on_mousewheel)
        for child in widget.winfo_children():
            self._bind_mousewheel(child)

    def apply_theme(self) -> None:
        """Обновляет цвета виджетов формы после смены темы."""
        palette = palette_for(self)
        self.palette = palette
        try:
            self.canvas.configure(background=palette["bg"])
            self.comment_text.configure(
                background=palette["field"],
                foreground=palette["fg"],
                insertbackground=palette["fg"],
                selectbackground=palette["select_bg"],
                selectforeground=palette["select_fg"],
                highlightbackground=palette["field_border"],
                highlightcolor=palette["accent"],
            )
        except tk.TclError:
            pass
        worked = getattr(self, "worked", None)
        if worked is not None:
            worked.apply_theme(palette)

    # -- данные формы ------------------------------------------------------
    def clear(
        self,
        *,
        band: str | None = None,
        freq: str | None = None,
        mode: str | None = None,
    ) -> None:
        """Очищает поля корреспондента, сохраняя диапазон/частоту/моду."""
        if band is None:
            band = self.vars["band"].get().strip()
        if band not in BANDS:
            band = DEFAULT_BAND
        if freq is None:
            freq = self.vars["freq"].get().strip()
        if not freq:
            freq = format_freq(BANDS[band][2])
        if mode is None:
            mode = self.vars["mode"].get().strip()
        if not mode:
            mode = DEFAULT_MODE

        self.vars["callsign"].set("")
        self.vars["qso_date"].set(today_iso())
        for field in (
            "name", "qth", "grid", "country", "operator", "awards",
        ):
            self.vars[field].set("")
        # Рапорт по умолчанию; поле остаётся доступным для замены.
        self.vars["rst_sent"].set(DEFAULT_RST)
        self.vars["rst_recv"].set(DEFAULT_RST)
        self.vars["band"].set(band)
        self.vars["freq"].set(freq)
        self.vars["mode"].set(mode)
        self.apply_profile()
        self.comment_text.delete("1.0", "end")
        self._last_band_default = format_freq(BANDS[band][2])
        self._set_status("")
        self.focus_callsign()

    def apply_profile(self) -> None:
        """Подставляет данные своей станции в пустые поля QSO."""
        settings = self.app.settings
        if not self.vars["operator"].get().strip() and settings.my_callsign:
            self.vars["operator"].set(settings.my_callsign)

    def focus_callsign(self) -> None:
        try:
            self.callsign_entry.focus_set()
            self.callsign_entry.select_range(0, "end")
            self.canvas.yview_moveto(0)
        except tk.TclError:
            pass

    def _set_status(self, text: str, kind: str = "hint") -> None:
        try:
            self.status_label.configure(
                text=text,
                style="Error.TLabel" if kind == "error" else "Hint.TLabel",
            )
        except tk.TclError:
            pass

    def _on_save_shortcut(self, _event=None):
        self.save()
        return "break"

    def save(self) -> int | None:
        """Проверяет и сохраняет QSO, затем готовит форму к следующей связи."""
        data = {
            field: self.vars[field].get()
            for field in FIELDS if field in self.vars
        }
        data["comment"] = self.comment_text.get("1.0", "end-1c")
        # Единое время связи: фиксируется в момент сохранения.
        data["time_on"] = current_time_hm()
        data["time_off"] = ""
        try:
            qso = normalize_qso(data)
        except ValueError as exc:
            self._set_status(str(exc), "error")
            messagebox.showerror(
                tr("Проверка данных"), str(exc), parent=self.app.root
            )
            return None

        similar = self.db.find_similar(
            qso["callsign"], qso["qso_date"], qso["band"], qso["mode"]
        )
        if similar:
            other = similar[0]
            question = (
                tr("Похожее QSO уже есть в журнале:\n\n") +
                f"{other.get('qso_date', '')} {other.get('time_on', '')} UTC · "
                f"{other.get('callsign', '')} · {other.get('band', '')} · "
                f"{other.get('mode', '')}{tr(KEYS[678])}"
            )
            if not messagebox.askyesno(
                tr("Возможный дубликат"), question, parent=self.app.root
            ):
                return None

        saved_id = self.db.add(qso)
        self.clear(
            band=qso["band"],
            freq=format_freq(qso["freq"]),
            mode=qso["mode"],
        )
        self.app.refresh([saved_id])
        self.app.after_qso_saved()
        self._set_status(
            f"{tr(KEYS[679])}{qso['callsign']} · "
            f"{qso['qso_date']} {qso['time_on']} UTC"
        )
        self.focus_callsign()
        return saved_id

    # -- поиск по позывному ------------------------------------------------
    def lookup_callsign(self) -> None:
        if self._lookup_queue is not None:
            return
        raw = self.vars["callsign"].get()
        callsign = re.sub(r"\s+", "", raw).upper()
        if not CALLSIGN_RE.fullmatch(callsign) or not re.search(r"[A-Z]", callsign):
            messagebox.showwarning(
                tr("Поиск позывного"),
                tr("Сначала введите корректный позывной, например R1ABC "
                "или R1ABC/P."),
                parent=self.app.root,
            )
            self.callsign_entry.focus_set()
            return

        self.vars["callsign"].set(callsign)
        self._lookup_queue = queue.Queue()
        self.lookup_button.configure(state="disabled", text=tr("Поиск…"))
        self._set_status(tr("Запрос к QRZ.RU / HamQTH / HamLog.online…"))
        thread = threading.Thread(
            target=self._lookup_worker, args=(callsign,), daemon=True
        )
        thread.start()
        self._lookup_job = self.after(100, self._poll_lookup)

    def _lookup_worker(self, callsign: str) -> None:
        try:
            result = self.callbook.lookup(callsign)
        except Exception as exc:  # noqa: BLE001 - текст показываем пользователю
            message = str(exc) or exc.__class__.__name__
            self._lookup_queue.put(("error", message))
        else:
            self._lookup_queue.put(("ok", result))

    def _poll_lookup(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if self._lookup_queue is None:
            return
        try:
            kind, payload = self._lookup_queue.get_nowait()
        except queue.Empty:
            self._lookup_job = self.after(100, self._poll_lookup)
            return

        self._lookup_job = None
        self._lookup_queue = None
        try:
            self.lookup_button.configure(state="normal", text=tr("Найти"))
        except tk.TclError:
            pass

        if kind == "error":
            self._set_status(str(payload), "error")
            return
        self._apply_lookup_result(payload)

    def _apply_lookup_result(self, result: LookupResult) -> None:
        found = result.fields()
        if not found:
            text = result.summary or tr("Данные не найдены.")
            self._set_status(text, "error" if result.notes else "hint")
            return

        replace = [
            tr(FIELD_TITLES.get(key, key))
            for key, value in found.items()
            if self.vars[key].get().strip()
            and self.vars[key].get().strip().casefold() != value.casefold()
        ]
        if replace:
            question = (
                tr("Некоторые поля уже заполнены:\n")
                + ", ".join(replace)
                + tr("\n\nЗаменить их найденными данными?")
            )
            if messagebox.askyesno(
                tr("Найденные данные"), question, parent=self.app.root
            ):
                fill = found
            else:
                fill = {
                    key: value for key, value in found.items()
                    if not self.vars[key].get().strip()
                }
        else:
            fill = found

        for key, value in fill.items():
            self.vars[key].set(value)

        status = result.summary or tr("Данные найдены.")
        if replace and fill is not found:
            status += tr(" · непустые поля оставлены без изменений")
        self._set_status(status)

    def _rig_short(self) -> str:
        """Короткое имя подключённого трансивера для сообщений."""
        try:
            return self.app._rig_short_name()  # type: ignore[attr-defined]
        except (AttributeError, TypeError):
            return "G90"

    def apply_rig_state(self, state: RigState | None, *, notify: bool = True) -> None:
        """Подставляет диапазон, частоту и моду из трансивера без диалогов."""
        if state is None or not state.frequency:
            return
        found = {"freq": format_freq(state.freq_mhz)}
        if state.band:
            found["band"] = state.band
        if state.log_mode in MODES:
            found["mode"] = state.log_mode

        changed = False
        for key, value in found.items():
            if self.vars[key].get() != value:
                self.vars[key].set(value)
                changed = True

        band = found.get("band")
        if band in BANDS:
            self._last_band_default = format_freq(BANDS[band][2])

        if changed and notify:
            status = (
                f"{tr(KEYS[677])}{self._rig_short()}: "
                f"{format_freq(state.freq_mhz)}{tr(KEYS[680])}{state.mode}"
            )
            if state.s_meter is not None:
                status += f"{tr(KEYS[681])}{state.s_meter}"
            self._set_status(status)

    def fill_from_rig(self) -> None:
        """Подставляет частоту, диапазон и моду из подключённого трансивера."""
        rig = self.rig
        rig_name = self._rig_short()
        if rig is None or not rig.connected:
            messagebox.showinfo(
                rig_name,
                tr("Трансивер не подключён.\n") +
                tr("Подключите его через меню «Инструменты» → ") +
                f"{tr(KEYS[682])}{rig_name}».",
                parent=self.app.root,
            )
            return
        state = rig.current_state()
        if state is None or not state.frequency:
            messagebox.showwarning(
                rig_name,
                tr("Трансивер не вернул данные. Попробуйте ещё раз."),
                parent=self.app.root,
            )
            return

        found = {"freq": format_freq(state.freq_mhz)}
        if state.band:
            found["band"] = state.band
        if state.log_mode in MODES:
            found["mode"] = state.log_mode

        replace = [
            tr(FIELD_TITLES.get(key, key))
            for key, value in found.items()
            if self.vars[key].get().strip()
            and self.vars[key].get().strip().casefold() != value.casefold()
        ]
        replaced = False
        if replace and not messagebox.askyesno(
            f"{tr(KEYS[683])}{self._rig_short()}",
            tr("Некоторые поля уже заполнены:\n")
            + ", ".join(replace)
            + f"{tr(KEYS[684])}{self._rig_short()}?",
            parent=self.app.root,
        ):
            found = {
                key: value for key, value in found.items()
                if not self.vars[key].get().strip()
            }
        elif replace:
            replaced = True

        for key, value in found.items():
            self.vars[key].set(value)

        band = found.get("band")
        if band in BANDS:
            self._last_band_default = format_freq(BANDS[band][2])

        status = (
            f"{tr(KEYS[677])}{self._rig_short()}: "
            f"{format_freq(state.freq_mhz)}{tr(KEYS[680])}{state.mode}"
        )
        if state.s_meter is not None:
            status += f"{tr(KEYS[681])}{state.s_meter}"
        if state.log_mode not in MODES:
            status += tr(" · мода не распознана, выберите вручную")
        elif replace and not replaced:
            status += tr(" · непустые поля оставлены без изменений")
        self._set_status(status)

    def _on_band_change(self, _event=None) -> None:
        band = self.vars["band"].get()
        if band not in BANDS:
            return
        new_default = format_freq(BANDS[band][2])
        current = self.vars["freq"].get().strip().replace(",", ".")
        if not current or current == self._last_band_default:
            self.vars["freq"].set(new_default)
        self._last_band_default = new_default

    def destroy(self) -> None:
        for attr in ("_lookup_job", "_clock_job"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, attr, None)
        worked = getattr(self, "worked", None)
        if worked is not None:
            worked.destroy()
        super().destroy()


class RadioLogApp:
    """Главное окно журнала."""

    COLUMNS = [
        ("qso_date", "Дата", 92, "center", False),
        ("time_on", "Время", 58, "center", False),
        ("callsign", "Позывной", 100, "w", True),
        ("band", "Диапазон", 72, "center", False),
        ("freq", "Частота", 80, "center", False),
        ("mode", "Мода", 66, "center", False),
        ("qsl", "QSL", 42, "center", False),
        ("rst", "RST", 70, "center", False),
        ("name", "Имя", 100, "w", True),
        ("qth", "QTH", 125, "w", True),
        ("country", "Страна", 105, "w", True),
    ]

    def __init__(self, root: tk.Tk, db_path: str | Path) -> None:
        self.root = root
        self.db = LogbookDB(db_path)
        self.settings = LookupSettings.load()
        set_language(self.settings.language)
        self.language_var = tk.StringVar(value=get_language())
        apply_profile(self.settings, self.settings.active_profile)
        self.callbook = Callbook(self.settings)
        self.theme_name = (
            self.settings.theme
            if self.settings.theme in THEME_ORDER else "dark"
        )
        self.theme = theme_from_settings(self.settings)
        self.dark_theme = self.theme in THEME_DARK
        self.palette = THEMES[self.theme]
        self.rows: list[dict] = []
        self.rows_by_id: dict[int, dict] = {}
        self.stats_window: StatsWindow | None = None
        self.map_window: MapWindow | None = None
        self.rig = G90Monitor()
        self.udp = UdpMonitor()
        self.phone_server = PhoneSyncServer(
            self,
            self.settings.phone_sync_token or "",
            str(Path(__file__).with_name("phone_qso.html")),
        )
        self.cluster = ClusterMonitor(
            self.settings.cluster_host,
            self.settings.cluster_port,
            self.settings.cluster_user,
        )
        self.cluster_window: ClusterWindow | None = None
        self.cluster_panel: ClusterPanel | None = None
        self._phone_queue: queue.Queue = queue.Queue()
        self._udp_job: str | None = None
        self._udp_autofill_key: str | None = None
        self._rig_queue: queue.Queue = queue.Queue()
        self._rig_connecting = False
        self._update_checking = False
        self._update_manual = True
        self._update_queue: queue.Queue = queue.Queue()
        self._rig_autofill_key: tuple | None = None
        self._refresh_job: str | None = None
        self._separators: list[tk.Frame] = []
        self._sort_col = "qso_date"
        self._sort_desc = True

        self.root.title(f"{tr(APP_NAME)} — {self.db.path.name}")
        self.root.minsize(980, 620)
        self._apply_geometry()

        self._apply_theme()
        self._init_variables()
        self._build_menu()
        self._build_ui()
        self._refresh_profile_ui()
        self._apply_widget_theme()
        self._fit_window_to_toolbar()
        self._bind_shortcuts()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.refresh()
        self._tick()

        if self.settings.jtdx_autosave and self.settings.jtdx_adif_path:
            self.root.after(1500, self._try_import_from_jtdx)
        if self.settings.udp_enabled:
            self.start_udp()
        if self.settings.phone_sync_enabled:
            self.start_phone_sync()
        if self.settings.cluster_enabled:
            self.root.after(
                600, lambda: self.start_cluster(interactive=True)
            )
        if (
            getattr(sys, "frozen", False)
            and self.settings.update_auto_check
            and (self.settings.update_url or "").strip()
        ):
            self.root.after(2500, lambda: self.check_updates(manual=False))

    def _apply_geometry(self) -> None:
        self.root.update_idletasks()
        width, height = 1240, 780
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(0, (self.root.winfo_screenheight() - height) // 3)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _fit_window_to_toolbar(self) -> None:
        """Расширяет окно, если панель инструментов не помещается целиком."""
        try:
            if not self.root.winfo_ismapped():
                return
            self.root.update_idletasks()
            required = self.toolbar.winfo_reqwidth() + 40
            current = self.root.winfo_width()
            if required <= current:
                return
            screen = self.root.winfo_screenwidth()
            width = min(required, max(980, screen - 20))
            if width <= current:
                return
            height = self.root.winfo_height()
            x = self.root.winfo_x()
            y = self.root.winfo_y()
            if x + width > screen:
                x = max(0, screen - width - 10)
            self.root.geometry(f"{width}x{height}+{x}+{y}")
        except (tk.TclError, AttributeError):
            pass

    def _try_import_from_jtdx(self) -> None:
        """Попытка импорта из JTDX (не блокирует запуск)."""
        if not self.settings.jtdx_adif_path or not self.settings.jtdx_autosave:
            return
        try:
            count = self.db.import_jtdx_adif(
                self.settings.jtdx_adif_path, limit=10
            )
            self.refresh()
            if count:
                self._set_status(f"{tr(KEYS[685])}{count} QSO")
        except Exception as exc:  # noqa: BLE001 - запуск не должен падать
            self._set_status(
                f"{tr(KEYS[686])}{exc or exc.__class__.__name__}",
                "error",
            )

    # -- оформление и расположение ----------------------------------------
    def _apply_theme(self) -> None:
        """Применяет выбранную тему: стили ttk, цвета tk-виджетов, заголовок."""
        palette = THEMES[self.theme]
        self.palette = palette
        self.root.palette = palette
        self.root.theme = self.theme
        self.root.dark_theme = self.dark_theme

        style = ttk.Style(self.root)
        if self.theme == "classic":
            for name in ("vista", "winnative", "default", "clam"):
                if name in style.theme_names():
                    try:
                        style.theme_use(name)
                    except tk.TclError:
                        pass
                    break
            self.root.option_clear()
        else:
            try:
                style.theme_use("clam")
            except tk.TclError:
                pass
            self._apply_option_database(palette)

        scale = max(50, min(200, int(getattr(self.settings, "ui_scale", 100))))
        try:
            dpi_scale = self.root.winfo_fpixels("1i") / 72.0
            self.root.tk.call("tk", "scaling", dpi_scale * scale / 100.0)
        except (tk.TclError, ZeroDivisionError):
            pass

        base = tkfont.nametofont("TkDefaultFont")
        base.configure(size=10)
        self.family = base.actual("family")
        for label in getattr(self, "status_indicators", {}).values():
            try:
                label.configure(background=palette["bg"])
            except tk.TclError:
                pass
        row_height = base.metrics("linespace") + 8

        self.root.configure(background=palette["bg"])
        self._configure_styles(style, palette, row_height)
        self._apply_widget_theme()
        self._apply_menubar_mode()
        apply_title_bar_theme(self.root, self.dark_theme)

    def _apply_option_database(self, palette: dict[str, str]) -> None:
        options = {
            "*Background": palette["bg"],
            "*Foreground": palette["fg"],
            "*Menu*Background": palette["menu_bg"],
            "*Menu*Foreground": palette["fg"],
            "*Menu*ActiveBackground": palette["select_bg"],
            "*Menu*ActiveForeground": palette["select_fg"],
            "*Menu*DisabledForeground": palette["muted"],
            "*Menu*SelectColor": palette["accent"],
            "*Text*Background": palette["field"],
            "*Text*Foreground": palette["fg"],
            "*Text*InsertBackground": palette["fg"],
            "*Text*SelectBackground": palette["select_bg"],
            "*Text*SelectForeground": palette["select_fg"],
            "*Text*HighlightBackground": palette["field_border"],
            "*Text*HighlightColor": palette["accent"],
            "*Listbox*Background": palette["field"],
            "*Listbox*Foreground": palette["fg"],
            "*Listbox*SelectBackground": palette["select_bg"],
            "*Listbox*SelectForeground": palette["select_fg"],
            "*TCombobox*Listbox*Background": palette["field"],
            "*TCombobox*Listbox*Foreground": palette["fg"],
            "*TCombobox*Listbox*SelectBackground": palette["select_bg"],
            "*TCombobox*Listbox*SelectForeground": palette["select_fg"],
        }
        for pattern, value in options.items():
            self.root.option_add(pattern, value)

    def _configure_classic_styles(
        self, style: ttk.Style, row_height: int
    ) -> None:
        """Настройки, которые были в журнале до появления тёмной темы."""
        family = self.family
        style.configure("Treeview", font=(family, 10), rowheight=row_height)
        style.configure("Treeview.Heading", font=(family, 9, "bold"))
        style.configure("Title.TLabel", font=(family, 15, "bold"))
        style.configure("CardValue.TLabel", font=(family, 19, "bold"))
        style.configure("CardLabel.TLabel", foreground="#6b7280")
        style.configure("Hint.TLabel", foreground="#6b7280")
        style.configure("Error.TLabel", foreground="#c62828")
        style.configure("Accent.TButton", font=(family, 10, "bold"))

    def _configure_styles(
        self, style: ttk.Style, palette: dict[str, str], row_height: int
    ) -> None:
        if self.theme == "classic":
            self._configure_classic_styles(style, row_height)
            return

        family = self.family
        style.configure(
            ".",
            background=palette["bg"],
            foreground=palette["fg"],
            fieldbackground=palette["field"],
            bordercolor=palette["border"],
            lightcolor=palette["field"],
            darkcolor=palette["field"],
            troughcolor=palette["trough"],
            focuscolor=palette["accent"],
            selectbackground=palette["select_bg"],
            selectforeground=palette["select_fg"],
        )

        style.configure("TFrame", background=palette["bg"])
        style.configure("TLabel", background=palette["bg"], foreground=palette["fg"])
        style.configure("MenuBar.TFrame", background=palette["panel"])
        style.configure(
            "Menu.TMenubutton",
            background=palette["panel"],
            foreground=palette["fg"],
            padding=(10, 4),
            relief="flat",
            borderwidth=0,
        )
        style.map(
            "Menu.TMenubutton",
            background=[("active", palette["select_bg"])],
            foreground=[("active", palette["select_fg"])],
        )
        style.layout(
            "Menu.TMenubutton",
            [
                ("Menubutton.border", {
                    "sticky": "nswe",
                    "children": [
                        ("Menubutton.focus", {
                            "sticky": "nswe",
                            "children": [
                                ("Menubutton.padding", {
                                    "sticky": "nswe",
                                    "children": [
                                        ("Menubutton.text", {"sticky": "nswe"})
                                    ],
                                })
                            ],
                        })
                    ],
                })
            ],
        )
        style.configure("Title.TLabel", font=(family, 15, "bold"))
        style.configure("CardValue.TLabel", font=(family, 19, "bold"))
        style.configure(
            "CardLabel.TLabel",
            foreground=palette["muted"], background=palette["bg"],
        )
        style.configure(
            "Hint.TLabel", foreground=palette["muted"], background=palette["bg"]
        )
        style.configure(
            "Error.TLabel", foreground=palette["error"], background=palette["bg"]
        )

        style.configure(
            "TButton",
            background=palette["button_bg"],
            foreground=palette["fg"],
            bordercolor=palette["border"],
            lightcolor=palette["button_bg"],
            darkcolor=palette["button_bg"],
            relief="flat",
        )
        style.map(
            "TButton",
            background=[
                ("disabled", palette["panel"]),
                ("pressed", palette["button_pressed"]),
                ("active", palette["button_active"]),
            ],
            foreground=[("disabled", palette["muted"])],
        )
        style.configure(
            "Accent.TButton",
            font=(family, 10, "bold"),
            background=palette["accent_button"],
            foreground="#ffffff",
            bordercolor=palette["accent_button"],
            lightcolor=palette["accent_button"],
            darkcolor=palette["accent_button"],
        )
        style.map(
            "Accent.TButton",
            background=[
                ("disabled", palette["button_bg"]),
                ("pressed", palette["accent_button_active"]),
                ("active", palette["accent_button_active"]),
            ],
            foreground=[("disabled", palette["muted"])],
        )
        style.configure(
            "TEntry",
            fieldbackground=palette["field"],
            foreground=palette["fg"],
            bordercolor=palette["field_border"],
            insertcolor=palette["fg"],
        )
        style.map(
            "TEntry",
            bordercolor=[("focus", palette["accent"])],
            lightcolor=[("focus", palette["field"])],
            darkcolor=[("focus", palette["field"])],
        )

        style.configure(
            "TCombobox",
            fieldbackground=palette["field"],
            background=palette["button_bg"],
            foreground=palette["fg"],
            arrowcolor=palette["fg"],
            bordercolor=palette["field_border"],
        )
        style.map(
            "TCombobox",
            fieldbackground=[
                ("readonly", palette["field"]),
                ("disabled", palette["panel"]),
            ],
            foreground=[
                ("readonly", palette["fg"]),
                ("disabled", palette["muted"]),
            ],
            selectbackground=[("readonly", palette["field"])],
            selectforeground=[("readonly", palette["fg"])],
            background=[
                ("active", palette["button_active"]),
                ("pressed", palette["button_pressed"]),
            ],
            bordercolor=[("focus", palette["accent"])],
        )

        style.configure(
            "Treeview",
            font=(family, 10),
            rowheight=row_height,
            background=palette["row_bg"],
            fieldbackground=palette["row_bg"],
            foreground=palette["fg"],
            bordercolor=palette["border"],
            lightcolor=palette["row_bg"],
            darkcolor=palette["row_bg"],
        )
        style.map(
            "Treeview",
            background=[("selected", palette["select_bg"])],
            foreground=[("selected", palette["select_fg"])],
        )
        style.configure(
            "Treeview.Heading",
            font=(family, 9, "bold"),
            background=palette["heading_bg"],
            foreground=palette["heading_fg"],
            bordercolor=palette["border"],
            lightcolor=palette["heading_bg"],
            darkcolor=palette["heading_bg"],
            relief="flat",
        )
        style.map(
            "Treeview.Heading",
            background=[("active", palette["button_active"])],
            relief=[("active", "flat")],
        )

        style.configure(
            "TScrollbar",
            background=palette["button_bg"],
            troughcolor=palette["trough"],
            bordercolor=palette["border"],
            arrowcolor=palette["muted"],
            lightcolor=palette["button_bg"],
            darkcolor=palette["button_bg"],
        )
        style.map(
            "TScrollbar", background=[("active", palette["button_active"])]
        )

        style.configure(
            "TLabelframe",
            background=palette["bg"],
            bordercolor=palette["border"],
            lightcolor=palette["bg"],
            darkcolor=palette["bg"],
        )
        style.configure(
            "TLabelframe.Label",
            background=palette["bg"],
            foreground=palette["fg"],
        )

        style.configure("TPanedwindow", background=palette["bg"])
        style.configure(
            "Sash", background=palette["border"], sashthickness=5
        )

        style.configure(
            "TNotebook",
            background=palette["bg"],
            bordercolor=palette["border"],
        )
        style.configure(
            "TNotebook.Tab",
            background=palette["button_bg"],
            foreground=palette["muted"],
            padding=(12, 6),
        )
        style.map(
            "TNotebook.Tab",
            background=[
                ("selected", palette["bg"]),
                ("active", palette["button_active"]),
            ],
            foreground=[("selected", palette["fg"])],
        )

        style.configure(
            "TCheckbutton",
            background=palette["bg"],
            foreground=palette["fg"],
            indicatorcolor=palette["accent"],
            indicatorbackground=palette["field"],
            upperbordercolor=palette["border"],
            lowerbordercolor=palette["border"],
        )
        style.map(
            "TCheckbutton",
            background=[("active", palette["bg"])],
            foreground=[("disabled", palette["muted"])],
            indicatorcolor=[
                ("selected", palette["accent"]),
                ("disabled", palette["muted"]),
            ],
            indicatorbackground=[
                ("selected", palette["accent"]),
                ("disabled", palette["panel"]),
                ("!selected", palette["field"]),
            ],
        )
        style.configure(
            "TRadiobutton",
            background=palette["bg"],
            foreground=palette["fg"],
            indicatorcolor=palette["accent"],
            indicatorbackground=palette["field"],
        )
        style.map(
            "TRadiobutton",
            background=[("active", palette["bg"])],
            foreground=[("disabled", palette["muted"])],
        )

    def _apply_widget_theme(self) -> None:
        """Перекрашивает обычные tk-виджеты, которые не входят в ttk."""
        palette = self.palette
        for menu in getattr(self, "_menus", []):
            try:
                menu.configure(
                    background=palette["menu_bg"],
                    foreground=palette["fg"],
                    activebackground=palette["select_bg"],
                    activeforeground=palette["select_fg"],
                    disabledforeground=palette["muted"],
                    selectcolor=palette["accent"],
                    borderwidth=0,
                    activeborderwidth=0,
                )
            except tk.TclError:
                pass

        tree = getattr(self, "tree", None)
        if tree is not None:
            try:
                tree.tag_configure("odd", background=palette["row_alt"])
            except tk.TclError:
                pass

        for separator in getattr(self, "_separators", []):
            try:
                separator.configure(background=palette["border"])
            except tk.TclError:
                pass

        clock_card = getattr(self, "clock_card", None)
        if clock_card is not None:
            try:
                clock_card.configure(
                    background=palette["panel"],
                    highlightbackground=palette["border"],
                )
                self.clock_time_label.configure(
                    background=palette["panel"],
                    foreground=palette["accent"],
                    font=(self.clock_family, 28, "bold"),
                )
                self.clock_date_label.configure(
                    background=palette["panel"],
                    foreground=palette["muted"],
                    font=(self.family, 10),
                )
            except tk.TclError:
                pass

        text = getattr(self, "detail_text", None)
        if text is not None:
            try:
                text.configure(
                    background=palette["bg"],
                    foreground=palette["fg"],
                    insertbackground=palette["fg"],
                    selectbackground=palette["select_bg"],
                    selectforeground=palette["select_fg"],
                )
                text.tag_configure(
                    "call",
                    font=(self.family, 17, "bold"),
                    foreground=palette["accent"],
                )
                text.tag_configure("muted", foreground=palette["muted"])
                text.tag_configure("label", foreground=palette["muted"])
            except tk.TclError:
                pass

        form = getattr(self, "qso_form", None)
        if form is not None:
            try:
                form.apply_theme()
            except tk.TclError:
                pass

    def set_theme(self, theme: str) -> None:
        """Включает выбранную тему и запоминает её."""
        if theme not in THEME_ORDER:
            theme = "dark"
        self.theme_name = theme
        self.theme = system_theme() if theme == "system" else theme
        self.dark_theme = self.theme in THEME_DARK
        try:
            self.theme_var.set(theme)
        except AttributeError:
            pass
        self.settings.theme = theme
        self.settings.dark_theme = self.dark_theme
        self._apply_theme()
        try:
            self.settings.save()
        except OSError as exc:
            messagebox.showerror(
                tr("Оформление"),
                f"{tr(KEYS[687])}{exc}",
                parent=self.root,
            )

    def cycle_theme(self) -> None:
        """Переключает темы по кругу."""
        try:
            index = THEME_ORDER.index(self.theme)
        except ValueError:
            index = 0
        self.set_theme(THEME_ORDER[(index + 1) % len(THEME_ORDER)])

    def restart_app(self) -> None:
        """Корректно закрывает журнал и запускает новую копию."""
        self.on_close()
        try:
            os.execv(sys.executable, [sys.executable] + list(sys.argv))
        except OSError:
            subprocess.Popen([sys.executable] + list(sys.argv))
            raise SystemExit(0)

    def change_language(self, code: str) -> None:
        """Сохраняет язык интерфейса и перезапускает журнал."""
        code = code if code in LANGUAGES else "ru"
        if code == get_language():
            return
        self.settings.language = code
        self.settings.save()
        set_language(code)
        self.restart_app()

    def change_scale(self, percent: int) -> None:
        """Сохраняет масштаб интерфейса и перезапускает журнал."""
        percent = int(percent) if int(percent) in UI_SCALES else 100
        if percent == self.settings.ui_scale:
            return
        self.settings.ui_scale = percent
        self.settings.save()
        self.restart_app()

    def _init_variables(self) -> None:
        self.theme_var = tk.StringVar(value=self.theme_name)
        self.scale_var = tk.IntVar(value=self.settings.ui_scale)
        self.search_var = tk.StringVar()
        self.band_var = tk.StringVar(value=tr(ALL))
        self.mode_var = tk.StringVar(value=tr(ALL))
        self.qsl_var = tk.StringVar(value=tr(ALL))
        self.date_from_var = tk.StringVar()
        self.date_to_var = tk.StringVar()

        for var in (
            self.search_var, self.band_var, self.mode_var, self.qsl_var,
            self.date_from_var, self.date_to_var,
        ):
            var.trace_add("write", self._schedule_refresh)

    # -- меню --------------------------------------------------------------
    def _build_menu(self) -> None:
        self.menubar_frame = ttk.Frame(
            self.root, padding=(6, 3), style="MenuBar.TFrame"
        )
        self.menubar_frame.pack(side="top", fill="x")

        file_menu = tk.Menu(self.root, tearoff=0)
        file_menu.add_command(
            label=tr("Импорт ADIF…"), accelerator="Ctrl+I", command=self.import_adif
        )
        file_menu.add_command(
            label=tr("Экспорт в ADIF…"), accelerator="Ctrl+Shift+E",
            command=self.export_adif,
        )
        file_menu.add_command(
            label=tr("Экспорт в CSV…"), accelerator="Ctrl+Shift+C",
            command=self.export_csv,
        )
        file_menu.add_command(
            label=tr("Отправить в HamLog.online…"),
            command=self.upload_to_hamlog,
        )
        file_menu.add_separator()
        file_menu.add_command(
            label=tr("Резервная копия базы…"), command=self.backup_database
        )
        file_menu.add_separator()
        file_menu.add_command(label=tr("Выход"), command=self.on_close)

        edit_menu = tk.Menu(self.root, tearoff=0)
        edit_menu.add_command(
            label=tr("Новое QSO"), accelerator="Ctrl+N", command=self.add_qso
        )
        edit_menu.add_command(
            label=tr("Изменить QSO…"), accelerator="Ctrl+E", command=self.edit_qso
        )
        edit_menu.add_command(
            label=tr("Удалить QSO"), accelerator="Del", command=self.delete_qso
        )
        edit_menu.add_separator()
        edit_menu.add_command(
            label=tr("Обновить"), accelerator="F5", command=self.refresh
        )

        view_menu = tk.Menu(self.root, tearoff=0)
        for theme in THEME_ORDER:
            view_menu.add_radiobutton(
                label=tr(THEME_LABELS[theme]),
                variable=self.theme_var,
                value=theme,
                command=lambda value=theme: self.set_theme(value),
            )
        view_menu.add_separator()
        view_menu.add_command(
            label=tr("Следующая тема"), accelerator="Ctrl+D",
            command=self.cycle_theme,
        )
        view_menu.add_separator()
        lang_menu = tk.Menu(view_menu, tearoff=0)
        for code, title in LANGUAGES.items():
            lang_menu.add_radiobutton(
                label=(
                    tr("Язык: Русский")
                    if code == "ru" else tr("Language: English")
                ),
                variable=self.language_var,
                value=code,
                command=lambda value=code: self.change_language(value),
            )
        view_menu.add_cascade(label=tr("Язык / Language"), menu=lang_menu)
        self.lang_menu = lang_menu

        scale_menu = tk.Menu(view_menu, tearoff=0)
        for percent in UI_SCALES:
            scale_menu.add_radiobutton(
                label=f"{percent} %",
                variable=self.scale_var,
                value=percent,
                command=lambda value=percent: self.change_scale(value),
            )
        view_menu.add_cascade(label=tr("Масштаб интерфейса"), menu=scale_menu)
        self.scale_menu = scale_menu

        tools_menu = tk.Menu(self.root, tearoff=0)
        tools_menu.add_command(
            label=tr("Статистика…"), accelerator="Ctrl+T", command=self.show_stats
        )
        tools_menu.add_command(
            label=tr("Карта и расстояние…"), accelerator="Ctrl+M",
            command=self.show_map,
        )
        tools_menu.add_command(
            label=tr("Прогноз прохождения (КВ/УКВ)…"),
            command=self.show_propagation,
        )
        tools_menu.add_separator()
        tools_menu.add_command(
            label=tr("Моя станция…"), command=self.show_station_settings
        )
        tools_menu.add_command(
            label=tr("Профили станции…"), command=self.show_station_profiles
        )
        tools_menu.add_command(
            label=tr("Настройки поиска позывных…"),
            command=self.show_lookup_settings,
        )
        tools_menu.add_separator()
        self.rig_menu_index = tools_menu.index("end") + 1
        tools_menu.add_command(
            label=tr("Подключить CAT-трансивер"), command=self.toggle_rig
        )
        tools_menu.add_command(
            label=tr("Настройки трансивера (CAT)…"), command=self.show_g90_settings
        )
        tools_menu.add_separator()
        tools_menu.add_command(
            label=tr("Настройки JTDX…"),
            command=lambda: JTDXSettingsDialog(self.root, self.settings),
        )
        self.udp_menu_index = tools_menu.index("end") + 1
        tools_menu.add_command(
            label=tr("WSJT-X / JTDX UDP: включить"), command=self.toggle_udp
        )
        tools_menu.add_command(
            label=tr("Настройки UDP…"), command=self.show_udp_settings
        )
        self.phone_menu_index = tools_menu.index("end") + 1
        tools_menu.add_command(
            label=tr("Приём QSO с телефона: включить"),
            command=self.toggle_phone_sync,
        )
        tools_menu.add_command(
            label=tr("Настройки приёма с телефона…"),
            command=self.show_phone_sync_settings,
        )
        tools_menu.add_separator()
        tools_menu.add_command(
            label=tr("Кластеры…"), accelerator="Ctrl+K", command=self.show_cluster
        )
        self.cluster_menu_index = tools_menu.index("end") + 1
        tools_menu.add_command(
            label=tr("DX-кластер: включить"), command=self.toggle_cluster
        )
        tools_menu.add_command(
            label=tr("Настройки DX-кластера…"), command=self.show_cluster_settings
        )
        tools_menu.add_separator()
        tools_menu.add_command(
            label=tr("Добавить демо-данные"), command=self.load_demo
        )
        self.tools_menu = tools_menu

        help_menu = tk.Menu(self.root, tearoff=0)
        help_menu.add_command(
            label=tr("Краткое руководство"), accelerator="F1",
            command=self.show_manual,
        )
        help_menu.add_command(
            label=tr("Контесты и соревнования…"), command=self.show_contests
        )
        help_menu.add_separator()
        help_menu.add_command(
            label=tr("Горячие клавиши"), command=self.show_hotkeys
        )
        help_menu.add_separator()
        help_menu.add_command(
            label=tr("Проверить обновления…"), command=self.check_updates
        )
        help_menu.add_command(
            label=tr("Настройки обновлений…"), command=self.show_update_settings
        )
        help_menu.add_separator()
        help_menu.add_command(label=tr("О программе"), command=self.show_about)

        menus = (
            (tr("Файл"), file_menu),
            (tr("Правка"), edit_menu),
            (tr("Вид"), view_menu),
            (tr("Инструменты"), tools_menu),
            (tr("Справка"), help_menu),
        )
        self.native_menubar = tk.Menu(self.root)
        for label, menu in menus:
            self.native_menubar.add_cascade(label=label, menu=menu)

        self._dropdown = DropdownMenu(self)
        for label, menu in menus:
            button = ttk.Menubutton(
                self.menubar_frame, text=label, style="Menu.TMenubutton"
            )
            button.pack(side="left", padx=(0, 2))
            button.bind(
                "<Button-1>",
                lambda _event, m=menu, b=button: self._dropdown.post(m, b),
            )

        self._menus = [menu for _label, menu in menus]
        self._apply_menubar_mode()

    def _apply_menubar_mode(self) -> None:
        """Показывает собственную строку меню или системную (для classic)."""
        if not hasattr(self, "menubar_frame") or not hasattr(
            self, "native_menubar"
        ):
            return
        if self.theme == "classic":
            try:
                self._dropdown.close()
            except AttributeError:
                pass
            if self.menubar_frame.winfo_manager():
                self.menubar_frame.pack_forget()
            self.root.config(menu=self.native_menubar)
            return

        self.root.config(menu="")
        if not self.menubar_frame.winfo_manager():
            siblings = [
                widget for widget in self.root.pack_slaves()
                if widget is not self.menubar_frame
            ]
            if siblings:
                self.menubar_frame.pack(
                    side="top", fill="x", before=siblings[0]
                )
            else:
                self.menubar_frame.pack(side="top", fill="x")

    # -- интерфейс ---------------------------------------------------------
    def _build_ui(self) -> None:
        self._build_status_bar()

        main = ttk.Frame(self.root, padding=(10, 8, 10, 6))
        main.pack(fill="both", expand=True)

        toolbar = ttk.Frame(main)
        toolbar.pack(fill="x")
        self.toolbar = toolbar
        ttk.Button(
            toolbar, text=tr("Новое QSO"), style="Accent.TButton",
            command=self.add_qso,
        ).pack(side="left")
        ttk.Button(
            toolbar, text=tr("Изменить"), command=self.edit_qso
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            toolbar, text=tr("Удалить"), command=self.delete_qso
        ).pack(side="left", padx=(6, 0))
        toolbar_separator = tk.Frame(
            toolbar, width=1, background=self.palette["border"]
        )
        toolbar_separator.pack(side="left", fill="y", padx=10)
        self._separators.append(toolbar_separator)
        ttk.Button(
            toolbar, text=tr("Статистика"), command=self.show_stats
        ).pack(side="left")
        ttk.Button(
            toolbar, text=tr("Карта"), command=self.show_map
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            toolbar, text=tr("Прогноз"), command=self.show_propagation
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            toolbar, text=tr("Экспорт ADIF"), command=self.export_adif
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            toolbar, text=tr("Импорт ADIF"), command=self.import_adif
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            toolbar, text="JTDX", command=self.import_from_jtdx
        ).pack(side="left", padx=(6, 0))

        ttk.Separator(toolbar, orient="vertical").pack(
            side="left", fill="y", padx=10
        )
        self.profile_var = tk.StringVar()
        self.profile_combo = ttk.Combobox(
            toolbar, textvariable=self.profile_var,
            state="readonly", width=14,
        )
        self.profile_combo.pack(side="left")
        self.profile_combo.bind(
            "<<ComboboxSelected>>", self._on_profile_selected
        )
        self.profile_combo.bind("<Button-3>", self._profile_context_menu)
        ttk.Button(
            toolbar, text=tr("Профили…"), command=self.show_station_profiles
        ).pack(side="left", padx=(4, 0))
        ttk.Button(
            toolbar, text=tr("В HamLog"), command=self.upload_to_hamlog
        ).pack(side="left", padx=(4, 0))

        ttk.Separator(toolbar, orient="vertical").pack(
            side="left", fill="y", padx=10
        )

        self._build_filters(main)

        paned = ttk.PanedWindow(main, orient="horizontal")
        paned.pack(fill="both", expand=True)
        self.paned = paned

        form_frame = ttk.Labelframe(
            paned, text=tr(" Новое QSO "), padding=(8, 6)
        )
        paned.add(form_frame, weight=1)
        self.qso_form = QsoForm(form_frame, self)
        self.qso_form.pack(fill="both", expand=True)

        table_frame = ttk.Frame(paned)
        paned.add(table_frame, weight=5)

        right_frame = ttk.Frame(paned)
        paned.add(right_frame, weight=1)

        self.cluster_panel = ClusterPanel(paned, self)
        paned.add(self.cluster_panel, weight=1)
        self._sash_job = self.paned.after(150, self._set_sash)

        self.clock_card = tk.Frame(
            right_frame, background=self.palette["panel"],
            highlightthickness=1,
            highlightbackground=self.palette["border"],
        )
        self.clock_card.pack(fill="x", pady=(0, 6))
        self.clock_card.columnconfigure(0, weight=1)
        self.clock_family = (
            "Consolas" if "Consolas" in tkfont.families(self.root)
            else self.family
        )
        self.clock_time_label = tk.Label(
            self.clock_card, text="--:--:--",
            font=(self.clock_family, 28, "bold"),
            background=self.palette["panel"],
            foreground=self.palette["accent"],
            anchor="center",
        )
        self.clock_time_label.grid(row=0, column=0, sticky="ew", pady=(6, 0))
        self.clock_date_label = tk.Label(
            self.clock_card, text="UTC",
            font=(self.family, 10),
            background=self.palette["panel"],
            foreground=self.palette["muted"],
            anchor="center",
        )
        self.clock_date_label.grid(row=1, column=0, sticky="ew", pady=(0, 6))

        details_frame = ttk.Labelframe(
            right_frame, text=tr(" Информация о QSO "), padding=(10, 8)
        )
        details_frame.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(
            table_frame,
            columns=[column[0] for column in self.COLUMNS],
            show="headings",
            selectmode="extended",
        )
        for key, title, width, anchor, stretch in self.COLUMNS:
            self.tree.column(
                key, width=width, minwidth=max(50, width // 2),
                stretch=stretch, anchor=anchor,
            )
            self.tree.heading(
                key, text=tr(title),
                anchor="center" if anchor == "center" else "w",
                command=lambda column=key: self.sort_by(column),
            )
        self.tree.tag_configure("odd", background="#f2f5f9")

        vscroll = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.tree.yview
        )
        hscroll = ttk.Scrollbar(
            table_frame, orient="horizontal", command=self.tree.xview
        )
        self.tree.configure(
            yscrollcommand=vscroll.set, xscrollcommand=hscroll.set
        )
        self.tree.grid(row=0, column=0, sticky="nsew")
        vscroll.grid(row=0, column=1, sticky="ns")
        hscroll.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Return>", self._on_tree_return)
        self.tree.bind("<Delete>", self._on_tree_delete)

        self.detail_text = tk.Text(
            details_frame, wrap="word", relief="flat", bd=0,
            padx=4, pady=4, font=(self.family, 10),
            background=self.root.cget("background"),
            cursor="arrow", takefocus=False, width=36,
        )
        detail_scroll = ttk.Scrollbar(
            details_frame, orient="vertical", command=self.detail_text.yview
        )
        self.detail_text.configure(yscrollcommand=detail_scroll.set)
        self.detail_text.grid(row=0, column=0, sticky="nsew")
        detail_scroll.grid(row=0, column=1, sticky="ns")
        details_frame.rowconfigure(0, weight=1)
        details_frame.columnconfigure(0, weight=1)

        # Встроенная карта
        map_frame = ttk.Frame(details_frame, padding=4)
        map_frame.grid(row=1, column=0, sticky="we", pady=(6, 0))
        map_frame.columnconfigure(1, weight=1)

        self.canvas_map = tk.Canvas(
            map_frame, width=280, height=160,
            highlightthickness=0, bd=0,
            background=self.palette["bg"],
        )
        self.canvas_map.grid(row=0, column=0, sticky="nsew")
        self.canvas_map.bind("<Configure>", self._on_map_resize)

        ttk.Button(
            map_frame, text=tr("Карта"), command=self.show_map, width=11,
        ).grid(row=0, column=1, padx=(4, 0))

        self._map_height = 160
        self._map_redraw_job: str | None = None

        self.detail_text.tag_configure(
            "call", font=(self.family, 17, "bold"),
            foreground=self.palette["accent"],
        )
        self.detail_text.tag_configure(
            "muted", foreground=self.palette["muted"]
        )
        self.detail_text.tag_configure(
            "label", foreground=self.palette["muted"]
        )
        self.detail_text.tag_configure(
            "prop_link", foreground=self.palette["accent"],
            underline=True,
        )
        self.detail_text.tag_bind(
            "prop_link", "<Button-1>",
            lambda _event: self.show_qso_propagation(
                getattr(self, "_detail_qso", {}).get("grid", "")
            ),
        )
        self.detail_text.configure(state="disabled")

    def _build_filters(self, parent: ttk.Frame) -> None:
        filters = ttk.Frame(parent)
        filters.pack(fill="x", pady=(8, 6))

        ttk.Label(filters, text=tr("Поиск:")).pack(side="left")
        self.search_entry = ttk.Entry(
            filters, textvariable=self.search_var, width=24
        )
        self.search_entry.pack(side="left", padx=(4, 10))

        ttk.Label(filters, text=tr("Диапазон:")).pack(side="left")
        ttk.Combobox(
            filters, textvariable=self.band_var, state="readonly",
            values=[tr(ALL)] + BAND_NAMES, width=8,
        ).pack(side="left", padx=(4, 10))

        ttk.Label(filters, text=tr("Мода:")).pack(side="left")
        ttk.Combobox(
            filters, textvariable=self.mode_var, state="readonly",
            values=[tr(ALL)] + MODES, width=8,
        ).pack(side="left", padx=(4, 10))

        ttk.Label(filters, text="QSL:").pack(side="left")
        ttk.Combobox(
            filters, textvariable=self.qsl_var, state="readonly",
            values=[tr(v) for v in QSL_FILTERS], width=15,
        ).pack(side="left", padx=(4, 10))

        ttk.Label(filters, text=tr("с:")).pack(side="left")
        ttk.Entry(
            filters, textvariable=self.date_from_var, width=11
        ).pack(side="left", padx=(4, 6))
        ttk.Label(filters, text=tr("по:")).pack(side="left")
        ttk.Entry(
            filters, textvariable=self.date_to_var, width=11
        ).pack(side="left", padx=(4, 8))

        ttk.Button(
            filters, text=tr("Сбросить"), command=self.reset_filters
        ).pack(side="left")

        self.filter_hint = ttk.Label(
            filters, text=tr("даты: ГГГГ-ММ-ДД"), style="Hint.TLabel"
        )
        self.filter_hint.pack(side="left", padx=(10, 0))

    def _build_status_bar(self) -> None:
        bar = ttk.Frame(self.root, padding=(10, 4))
        bar.pack(side="bottom", fill="x")
        status_separator = tk.Frame(
            self.root, height=1, background=self.palette["border"]
        )
        status_separator.pack(side="bottom", fill="x")
        self._separators.append(status_separator)
        self.count_label = ttk.Label(bar, text="", style="Hint.TLabel")
        self.count_label.pack(side="left")
        self.status_indicators = {}
        for key, initial, method in (
            ("phone", tr("Телефон: выключен"), "toggle_phone_sync"),
            ("udp", tr("UDP: выключен"), "toggle_udp"),
            ("cluster", tr("Кластер: выключен"), "toggle_cluster"),
            ("rig", f"{self._rig_short_name()}{tr(KEYS[688])}", "toggle_rig"),
        ):
            label = tk.Label(
                bar, text="○ " + initial,
                background=self.palette["bg"],
                foreground=self.palette["muted"],
                cursor="hand2",
            )
            label.pack(side="right", padx=(0, 12))
            label.bind(
                "<Button-1>",
                lambda _event, name=method: getattr(self, name)()
            )
            self.status_indicators[key] = label
        self.phone_label = self.status_indicators["phone"]
        self.udp_label = self.status_indicators["udp"]
        self.cluster_label = self.status_indicators["cluster"]
        self.rig_label = self.status_indicators["rig"]

    def _set_sash(self) -> None:
        try:
            width = self.paned.winfo_width()
            form_width = min(340, max(280, width // 4))
            cluster_width = min(360, max(300, width // 4))
            info_width = min(300, max(210, width // 5))
            self.paned.sashpos(0, form_width)
            self.paned.sashpos(
                1, max(form_width + 280, width - cluster_width - info_width)
            )
            self.paned.sashpos(2, max(form_width + 500, width - cluster_width))
        except tk.TclError:
            pass

    # -- горячие клавиши ---------------------------------------------------
    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-n>", self._accel_new)
        self.root.bind("<Control-e>", self._accel_edit)
        self.root.bind("<Control-f>", self._accel_search)
        self.root.bind("<Control-t>", self._accel_stats)
        self.root.bind("<Control-m>", self._accel_map)
        self.root.bind("<Control-i>", self._accel_import)
        self.root.bind("<Control-Shift-E>", self._accel_export_adif)
        self.root.bind("<Control-Shift-C>", self._accel_export_csv)
        self.root.bind("<Control-d>", self._accel_theme)
        self.root.bind("<Control-k>", self._accel_cluster)
        self.root.bind("<Control-p>", self._accel_quick)
        self.root.bind("<F1>", self._accel_manual)
        self.root.bind("<F5>", self._accel_refresh)
        self.root.bind(
            "<Control-KeyPress>", self._accel_by_keycode, add="+"
        )
        self.root.bind_all(
            "<Control-KeyPress>", self._clipboard_by_keycode, add="+"
        )
        self.search_entry.bind("<Escape>", self._clear_search)

    def _clipboard_by_keycode(self, event):
        """Копирование и вставка в любой раскладке (Ctrl+C/V/X/A)."""
        if is_latin_keysym(event.keysym):
            return None
        action = CTRL_CLIPBOARD_ACTIONS.get(event.keycode)
        if action is None:
            return None
        try:
            event.widget.event_generate(action)
        except tk.TclError:
            pass
        return "break"

    def _accel_by_keycode(self, event):
        """Горячие клавиши Ctrl+N/E/F/T/I/D в нелатинской раскладке."""
        if is_latin_keysym(event.keysym):
            return None
        if event.state & 0x0001:  # Shift
            actions = {
                69: self._accel_export_adif,  # E
                67: self._accel_export_csv,   # C
            }
        else:
            actions = {
                78: self._accel_new,     # N
                69: self._accel_edit,    # E
                70: self._accel_search,  # F
                84: self._accel_stats,   # T
                77: self._accel_map,     # M
               73: self._accel_import,  # I
                68: self._accel_theme,   # D
                75: self._accel_cluster, # K
                80: self._accel_quick,   # P
            }
        action = actions.get(event.keycode)
        if action is None:
            return None
        return action(event)

    def _accel_new(self, _event=None):
        self.add_qso()
        return "break"

    def _accel_cluster(self, _event=None):
        self.show_cluster()
        return "break"

    def _accel_quick(self, _event=None):
        self.show_quick_actions()
        return "break"

    def _accel_edit(self, _event=None):
        self.edit_qso()
        return "break"

    def _accel_search(self, _event=None):
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")
        return "break"

    def _accel_stats(self, _event=None):
        self.show_stats()
        return "break"

    def _accel_map(self, _event=None):
        self.show_map()
        return "break"

    def _accel_import(self, _event=None):
        self.import_adif()
        return "break"

    def _accel_export_adif(self, _event=None):
        self.export_adif()
        return "break"

    def _accel_export_csv(self, _event=None):
        self.export_csv()
        return "break"

    def _accel_refresh(self, _event=None):
        self.refresh()
        return "break"

    def _accel_theme(self, _event=None):
        self.cycle_theme()
        return "break"

    def _accel_manual(self, _event=None):
        self.show_manual()
        return "break"

    def _clear_search(self, _event=None):
        self.search_var.set("")
        self.search_entry.focus_set()
        return "break"

    def _on_tree_return(self, _event=None):
        self.edit_qso()
        return "break"

    def _on_tree_delete(self, _event=None):
        self.delete_qso()
        return "break"

    # -- загрузка и отображение --------------------------------------------
    def _schedule_refresh(self, *_args) -> None:
        if self._refresh_job is not None:
            try:
                self.root.after_cancel(self._refresh_job)
            except tk.TclError:
                pass
        self._refresh_job = self.root.after(220, self.refresh)

    def _read_filters(self) -> tuple[str, str, str, str, str, str, bool]:
        band = tr_reverse(self.band_var.get())
        mode = tr_reverse(self.mode_var.get())
        qsl = tr_reverse(self.qsl_var.get())
        band = "" if band == ALL else band
        mode = "" if mode == ALL else mode
        qsl = "" if qsl == ALL else qsl

        date_from = ""
        date_to = ""
        error = ""
        raw_from = self.date_from_var.get().strip()
        raw_to = self.date_to_var.get().strip()
        if raw_from:
            try:
                date_from = parse_date_input(raw_from)
            except ValueError:
                error = tr("неверная дата «с»")
        if raw_to:
            try:
                date_to = parse_date_input(raw_to)
            except ValueError:
                error = tr("неверная дата «по»")
        if date_from and date_to and date_from > date_to:
            date_from, date_to = date_to, date_from

        if error:
            self.filter_hint.configure(text=error, style="Error.TLabel")
        else:
            self.filter_hint.configure(text=tr("даты: ГГГГ-ММ-ДД"), style="Hint.TLabel")
        return (
            self.search_var.get(), band, mode, date_from, date_to, qsl,
            not error,
        )

    def refresh(self, select_ids: list[int] | None = None) -> None:
        if self._refresh_job is not None:
            try:
                self.root.after_cancel(self._refresh_job)
            except tk.TclError:
                pass
            self._refresh_job = None

        search, band, mode, date_from, date_to, qsl, _valid = (
            self._read_filters()
        )
        rows = self.db.query(search, band, mode, date_from, date_to, qsl)
        rows = self._sort_rows(rows)
        self.rows = rows
        self.rows_by_id = {int(row["id"]): row for row in rows}

        if select_ids is not None:
            selected = [str(qso_id) for qso_id in select_ids]
        else:
            selected = list(self.tree.selection())

        self._update_headings()
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)
        for index, qso in enumerate(rows):
            iid = str(qso["id"])
            rst = "/".join(
                part for part in (qso.get("rst_sent"), qso.get("rst_recv")) if part
            )
            qsl_mark = "✓" if qso.get("qsl_recv") == "Y" else (
                "→" if qso.get("qsl_sent") == "Y" else ""
            )
            values = (
                qso.get("qso_date", ""),
                qso.get("time_on", ""),
                qso.get("callsign", ""),
                qso.get("band", ""),
                format_freq(qso.get("freq")),
                qso.get("mode", ""),
                qsl_mark,
                rst,
                qso.get("name", ""),
                qso.get("qth", ""),
                qso.get("country", ""),
            )
            tags = ("odd",) if index % 2 else ()
            self.tree.insert("", "end", iid=iid, values=values, tags=tags)

        existing = [iid for iid in selected if iid.isdigit() and int(iid) in self.rows_by_id]
        if existing:
            self.tree.selection_set(existing)
            self.tree.focus(existing[0])
            self.tree.see(existing[0])
        else:
            current_selection = self.tree.selection()
            if current_selection:
                self.tree.selection_remove(*current_selection)
            self._show_empty_details()

        total = self.db.count()
        unique_calls = len({row["callsign"] for row in rows})
        self.count_label.configure(
            text=f"{tr(KEYS[689])}{len(rows)}{tr(KEYS[690])}{total}{tr(KEYS[691])}{unique_calls}"
        )

    def _sort_rows(self, rows: list[dict]) -> list[dict]:
        column = self._sort_col
        if column == "qso_date":
            key = lambda row: (row.get("qso_date") or "", row.get("time_on") or "")
        elif column == "time_on":
            key = lambda row: (row.get("time_on") or "", row.get("qso_date") or "")
        elif column == "freq":
            key = lambda row: float(row.get("freq") or 0)
        elif column == "rst":
            key = lambda row: (
                row.get("rst_sent") or "", row.get("rst_recv") or ""
            )
        elif column == "qsl":
            key = lambda row: (
                row.get("qsl_recv") == "Y",
                row.get("qsl_sent") == "Y",
            )
        else:
            key = lambda row: str(row.get(column) or "").lower()
        return sorted(rows, key=key, reverse=self._sort_desc)

    def _update_headings(self) -> None:
        for key, title, _width, _anchor, _stretch in self.COLUMNS:
            marker = ""
            if key == self._sort_col:
                marker = " ▼" if self._sort_desc else " ▲"
            self.tree.heading(key, text=tr(title) + marker)

    def sort_by(self, column: str) -> None:
        if self._sort_col == column:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = column
            self._sort_desc = column in {"qso_date", "time_on", "freq"}
        self.refresh()

    # -- панель подробностей ----------------------------------------------
    def _detail_begin(self) -> tk.Text:
        text = self.detail_text
        text.configure(state="normal")
        text.delete("1.0", "end")
        return text

    def _detail_end(self) -> None:
        self.detail_text.configure(state="disabled")

    def _show_empty_details(self) -> None:
        text = self._detail_begin()
        if not self.rows:
            if self.db.count() == 0:
                text.insert(
                    "end",
                    tr("Журнал пуст.\n\nЗаполните форму «Новое QSO» справа, чтобы "
                    "добавить первую связь, или загрузите демонстрационные "
                    "данные:\nИнструменты → Добавить демо-данные."),
                    "muted",
                )
            else:
                text.insert(
                    "end",
                    tr("Ничего не найдено.\n\nИзмените условия поиска или нажмите "
                    "«Сбросить»."),
                    "muted",
                )
        else:
            text.insert(
                "end",
                tr("Выберите QSO в таблице.\n\n"
                "Двойной щелчок — редактировать запись.\n"
                "Ctrl+N — добавить новую связь."),
                "muted",
            )
        self._detail_end()

    def _show_details(self, qso: dict) -> None:
        self._detail_qso = qso
        text = self._detail_begin()
        text.insert("end", f"{qso.get('callsign', '')}\n", "call")
        text.insert(
            "end",
            f"{qso.get('qso_date', '')} · {qso.get('time_on', '')} UTC",
            "muted",
        )
        text.insert("end", "\n")

        freq = format_freq(qso.get("freq"))
        band_line = qso.get("band") or "—"
        if freq:
            band_line += f" · {freq}{tr(KEYS[692])}"
        if qso.get("mode"):
            band_line += f" · {qso['mode']}"
        text.insert("end", band_line + "\n\n")

        def row(label: str, value) -> None:
            value = str(value or "").strip()
            if value:
                text.insert("end", f"{label}: ", "label")
                text.insert("end", value + "\n")

        rst = " / ".join(
            part for part in (qso.get("rst_sent"), qso.get("rst_recv")) if part
        )
        row("RST", rst)
        row(tr("Имя"), qso.get("name"))
        row("QTH", qso.get("qth"))
        row(tr("Локатор"), qso.get("grid"))
        geo = qso_geo(qso, self.settings.my_grid)
        if geo is not None:
            km, azimuth = geo
            row(tr("Расстояние"), format_distance_both(km))
            row(
                tr("Азимут"),
                f"{azimuth:.0f}° ({compass_point(azimuth)})",
            )
            if grid_to_latlon(str(qso.get("grid") or "")):
                text.insert("end", tr("Прогноз до локатора →\n"), "prop_link")
        row(tr("Страна"), qso.get("country"))
        row(tr("Оператор"), qso.get("operator"))
        row(tr("Награды"), qso.get("awards"))
        total = self.db.count_callsign(qso.get("callsign", ""))
        if total:
            text.insert("end", tr("Связей с корреспондентом: "), "label")
            text.insert("end", f"{total}\n")

            recent = self.db.recent_callsign(qso.get("callsign", ""), limit=10)
            if recent:
                text.insert("end", tr("Последние связи:\n"), "label")
                for item in recent:
                    stamp = item.get("qso_date") or ""
                    parts = stamp.split("-")
                    if len(parts) == 3:
                        stamp = f"{parts[2]}.{parts[1]}.{parts[0]}"
                    if item.get("time_on"):
                        stamp += f" {item['time_on']}"
                    line = [stamp] if stamp else []
                    if item.get("band"):
                        line.append(item["band"])
                    if item.get("mode"):
                        line.append(item["mode"])
                    rst_item = " / ".join(
                        part for part in (
                            item.get("rst_sent"), item.get("rst_recv")
                        ) if part
                    )
                    if rst_item:
                        line.append(f"RST {rst_item}")
                    text.insert("end", "  " + " · ".join(line))
                    if item.get("id") == qso.get("id"):
                        text.insert("end", tr("  ← текущая"), "muted")
                    text.insert("end", "\n")
                if total > len(recent):
                    text.insert(
                        "end",
                        f"{tr(KEYS[693])}{total - len(recent)} "
                        f"{tr(KEYS[694])}{len(recent)})\n",
                        "muted",
                    )

        comment = (qso.get("comment") or "").strip()
        if comment:
            text.insert("end", tr("\nКомментарий:\n"), "label")
            text.insert("end", comment + "\n")

        sent = qso.get("qsl_sent") == "Y"
        recv = qso.get("qsl_recv") == "Y"
        via = qso.get("qsl_via") or ""
        if sent or recv:
            text.insert("end", "\nQSL\n", "label")
            if sent:
                row(tr("Отправлена"), qso.get("qsl_sent_date") or tr("да"))
            if recv:
                row(tr("Получена"), qso.get("qsl_recv_date") or tr("да"))
            row(tr("Способ"), via)
        text.insert("end", f"{tr(KEYS[695])}{qso.get('id')}", "muted")
        self._detail_end()

    def _on_select(self, _event=None) -> None:
        selected = self.tree.selection()
        if len(selected) == 1:
            qso = self.rows_by_id.get(int(selected[0]))
            if qso:
                self._show_details(qso)
                self._draw_embedded_map()
                if self.map_window is not None:
                    try:
                        if self.map_window.winfo_exists():
                            self.map_window.set_qso(qso)
                    except tk.TclError:
                        pass
        elif len(selected) > 1:
            text = self._detail_begin()
            text.insert("end", f"{tr(KEYS[696])}{len(selected)}\n\n", "call")
            text.insert(
                "end",
                tr("Для изменения выберите одну запись.\n"
                "Кнопка «Удалить» удалит все выбранные записи."),
                "muted",
            )
            self._detail_end()
        else:
            self._show_empty_details()
            self._clear_map()

    def _on_map_resize(self, _event=None) -> None:
        if self._map_redraw_job is not None:
            try:
                self.canvas_map.after_cancel(self._map_redraw_job)
            except tk.TclError:
                pass
        self._map_redraw_job = self.canvas_map.after(60, self._draw_embedded_map)

    def _clear_map(self) -> None:
        self.canvas_map.configure(width=280, height=160)
        w, h = self.canvas_map.winfo_width(), self.canvas_map.winfo_height()
        self.canvas_map.create_text(
            w / 2, h / 2, anchor="center",
            text=tr("Выберите QSO для отображения на карте"),
            fill=self.palette["muted"], font=(self.family, 9),
        )

    def _map_colors(self) -> dict[str, str]:
        if self.dark_theme:
            return {
                "bg": "#161a1f",
                "ocean": "#17232d",
                "land": "#2c3943",
                "coast": "#53616d",
                "grid": "#2b3a46",
                "ring": "#3d4d5a",
                "text": self.palette["fg"],
                "muted": self.palette["muted"],
                "accent": self.palette["accent"],
                "own": "#7ee2a8",
                "target": "#ff8a65",
                "path": "#ffb86c",
            }
        return {
            "bg": "#eef2f5",
            "ocean": "#d9ecf7",
            "land": "#ece7d7",
            "coast": "#a39c88",
            "grid": "#c2d6e4",
            "ring": "#9fb8c8",
            "text": self.palette["fg"],
            "muted": self.palette["muted"],
            "accent": self.palette["accent"],
            "own": "#1b7f3b",
            "target": "#d9480f",
            "path": "#c2410c",
        }

    def _draw_embedded_map(self) -> None:
        self._map_redraw_job = None
        my_grid = (self.settings.my_grid or "").strip().upper()
        target_grid = ""
        selected = self.tree.selection()
        if len(selected) == 1:
            qso = self.rows_by_id.get(int(selected[0]))
            if qso:
                target_grid = (qso.get("grid") or "").strip().upper()
        origin = grid_to_latlon(my_grid)
        target = grid_to_latlon(target_grid)

        w = self.canvas_map.winfo_width()
        h = self.canvas_map.winfo_height()
        if w < 80:
            w = 280
        if h < 80:
            h = 160
        self.canvas_map.configure(width=w, height=h)
        colors = self._map_colors()
        cx, cy = w / 2, h / 2
        radius = max(40.0, min(w, h) / 2 - 24)

        # Центр проекции — моя станция
        center_lat, center_lon = origin if origin else (0.0, 0.0)

        self.canvas_map.delete("all")
        self.canvas_map.create_rectangle(
            0, 0, w, h, fill=colors["bg"], outline=""
        )
        self.canvas_map.create_oval(
            cx - radius, cy - radius, cx + radius, cy + radius,
            fill=colors["ocean"], outline=colors["ring"],
        )

        for ring in world_land_rings():
            points = [
                self._aeqd_xy(lat, lon, cx, cy, radius, center_lat, center_lon)
                for lat, lon in ring
            ]
            runs = self._map_runs(points, radius * 0.5)
            if len(runs) <= 1:
                if len(points) >= 3:
                    self.canvas_map.create_polygon(
                        [value for point in points for value in point],
                        fill=colors["land"], outline=colors["coast"],
                    )
            else:
                for run in runs:
                    if len(run) >= 3:
                        self.canvas_map.create_polygon(
                            [value for point in run for value in point],
                            fill=colors["land"], outline=colors["coast"],
                        )

        for lat in range(-60, 61, 30):
            points = [
                self._aeqd_xy(lat, lon, cx, cy, radius, center_lat, center_lon)
                for lon in range(-180, 181, 3)
            ]
            self._draw_map_runs(points, colors["grid"], radius * 0.5, (1, 4))
        for lon in range(-180, 180, 30):
            points = [
                self._aeqd_xy(lat, lon, cx, cy, radius, center_lat, center_lon)
                for lat in range(-89, 90, 3)
            ]
            self._draw_map_runs(points, colors["grid"], radius * 0.5, (1, 4))

        for km in (5000, 10000):
            ring_radius = radius * km / (math.pi * 6371.0088)
            self.canvas_map.create_oval(
                cx - ring_radius, cy - ring_radius,
                cx + ring_radius, cy + ring_radius,
                outline=colors["ring"], dash=(3, 5),
            )

        for index, name in enumerate(
            (tr("С"), tr("СВ"), tr("В"), tr("ЮВ"), tr("Ю"), tr("ЮЗ"), tr("З"), tr("СЗ"))
        ):
            angle = math.radians(index * 45)
            x = cx + (radius - 10) * math.sin(angle)
            y = cy - (radius - 10) * math.cos(angle)
            self.canvas_map.create_text(
                x, y, text=name, fill=colors["muted"],
                font=(self.family, 7, "bold"),
            )

        # Своя станция
        if origin is not None:
            self.canvas_map.create_line(
                cx - 8, cy, cx + 8, cy, fill=colors["own"], width=1
            )
            self.canvas_map.create_line(
                cx, cy - 8, cx, cy + 8, fill=colors["own"], width=1
            )
            self.canvas_map.create_oval(
                cx - 4, cy - 4, cx + 4, cy + 4,
                fill=colors["own"], outline=colors["bg"], width=2,
            )
            self.canvas_map.create_text(
                cx + 10, cy + 10, anchor="nw",
                text=my_grid or tr("Вы"), fill=colors["text"],
                font=(self.family, 7, "bold"),
            )

        # Корреспондент
        if target is not None:
            tx, ty = self._aeqd_xy(
                target[0], target[1], cx, cy, radius, center_lat, center_lon
            )
            if origin is not None:
                self.canvas_map.create_line(
                    cx, cy, tx, ty, fill=colors["path"], width=2
                )
            self.canvas_map.create_oval(
                tx - 5, ty - 5, tx + 5, ty + 5,
                fill=colors["target"], outline=colors["bg"], width=2,
            )
            callsign = ""
            if len(selected) == 1:
                qso = self.rows_by_id.get(int(self.tree.selection()[0]))
                if qso:
                    callsign = (qso.get("callsign") or "").strip()
            if callsign:
                anchor = "w" if tx >= cx else "e"
                offset = 7 if tx >= cx else -7
                self.canvas_map.create_text(
                    tx + offset, ty, anchor=anchor, text=callsign,
                    fill=colors["text"], font=(self.family, 7, "bold"),
                )

        # Подпись
        self.canvas_map.create_text(
            6, 7, anchor="nw",
            text=tr("Карта · ") + (my_grid or "—"),
            fill=colors["muted"], font=(self.family, 7, "bold"),
        )

    def _draw_map_runs(
        self,
        points: list[tuple[float, float]],
        color: str,
        limit: float,
        dash: tuple | None = None,
    ) -> None:
        for run in self._map_runs(points, limit):
            self.canvas_map.create_line(
                [coordinate for point in run for coordinate in point],
                fill=color, width=1, dash=dash,
            )

    @staticmethod
    def _map_runs(
        points: list[tuple[float, float]], limit: float
    ) -> list[list[tuple[float, float]]]:
        """Разрывает линию там, где она пересекает край карты."""
        runs: list[list[tuple[float, float]]] = []
        run: list[tuple[float, float]] = []
        previous: tuple[float, float] | None = None
        for point in points:
            if previous is not None:
                dx = point[0] - previous[0]
                dy = point[1] - previous[1]
                if dx * dx + dy * dy > limit * limit:
                    if len(run) >= 2:
                        runs.append(run)
                    run = []
            run.append(point)
            previous = point
        if len(run) >= 2:
            runs.append(run)
        return runs

    def _aeqd_xy(
        self, lat: float, lon: float, cx: float, cy: float,
        radius: float, center_lat: float, center_lon: float,
    ) -> tuple[float, float]:
        x, y = project_aeqd(lat, lon, center_lat, center_lon)
        return cx + x / math.pi * radius, cy + y / math.pi * radius

    def _on_double_click(self, event) -> str | None:
        row_id = self.tree.identify_row(event.y)
        if row_id:
            self.tree.selection_set(row_id)
            self.edit_qso()
            return "break"
        return None

    def reset_filters(self) -> None:
        self.search_var.set("")
        self.band_var.set(tr(ALL))
        self.mode_var.set(tr(ALL))
        self.qsl_var.set(tr(ALL))
        self.date_from_var.set("")
        self.date_to_var.set("")
        self.refresh()

    # -- операции с записями ----------------------------------------------

    # -- голосовые записи --------------------------------------------------

    def _selected_ids(self) -> list[int]:
        return [
            int(iid) for iid in self.tree.selection() if iid.isdigit()
        ]

    def add_qso(self) -> None:
        """Ставит курсор в поле позывного новой связи."""
        self.qso_form.focus_callsign()

    def edit_qso_with_id(self, qso_id: int) -> None:
        """Открывает окно редактирования для QSO с данным ID."""
        qso = self.db.get(qso_id)
        if not qso:
            self.refresh()
            return
        dialog = QsoDialog(
            self.root, self.db, qso=qso, callbook=self.callbook,
            rig=self.rig,
        )
        self.root.wait_window(dialog)
        if dialog.saved_id is not None:
            self.refresh([dialog.saved_id])

    def edit_qso(self) -> None:
        ids = self._selected_ids()
        if not ids:
            messagebox.showinfo(
                tr("Изменить QSO"),
                tr("Сначала выберите запись в таблице."),
                parent=self.root,
            )
            return
        if len(ids) > 1:
            messagebox.showinfo(
                tr("Изменить QSO"),
                tr("Для редактирования выберите только одну запись."),
                parent=self.root,
            )
            return
        qso = self.db.get(ids[0])
        if not qso:
            self.refresh()
            return
        dialog = QsoDialog(
            self.root, self.db, qso=qso, callbook=self.callbook,
            rig=self.rig,
        )
        self.root.wait_window(dialog)
        if dialog.saved_id is not None:
            self.refresh([dialog.saved_id])

    def delete_qso(self) -> None:
        ids = self._selected_ids()
        if not ids:
            messagebox.showinfo(
                tr("Удалить QSO"),
                tr("Сначала выберите запись (или несколько) в таблице."),
                parent=self.root,
            )
            return
        if len(ids) == 1:
            qso = self.rows_by_id.get(ids[0], {})
            question = (
                f"{tr(KEYS[697])}{qso.get('callsign', '?')} "
                f"{tr(KEYS[698])}{qso.get('qso_date', '?')}?"
            )
        else:
            question = f"{tr(KEYS[699])}{len(ids)}{tr(KEYS[700])}"
        if not messagebox.askyesno(
            tr("Удаление"), question + tr("\n\nДействие нельзя отменить."),
            parent=self.root, icon="warning",
        ):
            return
        self.db.delete(ids)
        self.refresh()

    # -- файлы -------------------------------------------------------------
    def import_adif(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title=tr("Импорт ADIF"),
            initialdir=str(self.db.path.parent),
            filetypes=[
                ("ADIF", "*.adi *.adif"), (tr("Все файлы"), "*.*")
            ],
        )
        if not path:
            return

        try:
            records = parse_adif(read_text_file(path))
        except OSError as exc:
            messagebox.showerror(
                tr("Импорт ADIF"), f"{tr(KEYS[701])}{exc}",
                parent=self.root,
            )
            return

        if not records:
            messagebox.showwarning(
                tr("Импорт ADIF"),
                tr("В файле не найдено ни одной записи QSO."),
                parent=self.root,
            )
            return

        existing = {
            (row["callsign"], row["qso_date"], row["time_on"],
             row["band"], row["mode"])
            for row in self.db.query()
        }
        new_qsos: list[dict] = []
        duplicates = 0
        invalid = 0
        for record in records:
            try:
                qso = qso_from_adif(record)
            except ValueError:
                invalid += 1
                continue
            key = (qso["callsign"], qso["qso_date"], qso["time_on"],
                   qso["band"], qso["mode"])
            if key in existing:
                duplicates += 1
                continue
            existing.add(key)
            new_qsos.append(qso)

        if new_qsos:
            self.db.add_many(new_qsos)
        self.refresh()

        lines = [f"{tr(KEYS[702])}{len(new_qsos)}"]
        if duplicates:
            lines.append(f"{tr(KEYS[703])}{duplicates}")
        if invalid:
            lines.append(f"{tr(KEYS[704])}{invalid}")
        messagebox.showinfo(
            tr("Импорт ADIF"), "\n".join(lines), parent=self.root
        )

    def import_from_jtdx(self) -> None:
        """Импортирует QSO из файла ADIF JTDX."""
        jtdx_path = self.settings.jtdx_adif_path.strip()
        if not jtdx_path:
            messagebox.showinfo(
                "JTDX",
                tr("Сначала укажите путь к ADIF файлу JTDX:\n"
                "Инструменты → Настройки JTDX…"),
                parent=self.root,
            )
            return
        if not Path(jtdx_path).exists():
            messagebox.showinfo(
                "JTDX",
                tr("Файл не найден:\n") + jtdx_path + tr("\n\n"
                "Откройте JTDX и убедитесь, что он работает."),
                parent=self.root,
            )
            return
        try:
            count = self.db.import_jtdx_adif(jtdx_path, limit=10)
        except Exception as exc:
            messagebox.showerror(
                "JTDX", f"{tr(KEYS[705])}{exc}", parent=self.root
            )
            return
        self.refresh()
        if count:
            messagebox.showinfo(
                "JTDX",
                f"{tr(KEYS[706])}{count}\n"
                f"{tr(KEYS[707])}{jtdx_path}",
                parent=self.root,
            )
        else:
            messagebox.showinfo(
                "JTDX", tr("Новых QSO не найдено."), parent=self.root
            )

    def _build_jtdx_menu(self) -> None:
        self.settings.jtdx_menu = menubar.add_cascade(
            text=tr("Инструменты")
        )
        self.settings.jtdx_menu.add_command(
            label=tr("Настройки JTDX…"),
            command=lambda: JTDXSettingsDialog(self.root, self.settings),
        )
        self.settings.jtdx_menu.add_separator()
        self.settings.jtdx_menu.add_command(
            label=tr("Подключить / отключить CAT-трансивер"),
            command=self.toggle_rig,
        )
        self.settings.jtdx_menu.add_command(
            label=tr("Моя станция…"),
            command=self.show_station_settings,
        )
        self.settings.jtdx_menu.add_command(
            label=tr("Настройки трансивера (CAT)…"),
            command=lambda: G90SettingsDialog(self.root, self.settings),
        )
        self.settings.jtdx_menu.add_command(
            label=tr("Настройки поиска позывных…"),
            command=lambda: LookupSettingsDialog(self.root, self.settings),
        )

    def export_adif(self) -> None:
        rows = self.db.query()
        if not rows:
            messagebox.showinfo(
                tr("Экспорт ADIF"), tr("Журнал пуст — экспортировать нечего."),
                parent=self.root,
            )
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title=tr("Экспорт в ADIF"),
            initialdir=str(self.db.path.parent),
            initialfile=f"ud6auo_{date.today().isoformat()}.adi",
            defaultextension=".adi",
            filetypes=[
                ("ADIF", "*.adi"), ("ADIF", "*.adif"), (tr("Все файлы"), "*.*")
            ],
        )
        if not path:
            return
        try:
            Path(path).write_text(
                export_adif(rows), encoding="utf-8", newline="\n"
            )
        except OSError as exc:
            messagebox.showerror(
                tr("Экспорт ADIF"), f"{tr(KEYS[708])}{exc}",
                parent=self.root,
            )
            return
        messagebox.showinfo(
            tr("Экспорт ADIF"),
            f"{tr(KEYS[709])}{len(rows)}\n\n{path}",
            parent=self.root,
        )

    def export_csv(self) -> None:
        rows = self.rows
        if not rows:
            messagebox.showinfo(
                tr("Экспорт CSV"),
                tr("В текущей выборке нет записей — экспортировать нечего."),
                parent=self.root,
            )
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title=tr("Экспорт в CSV"),
            initialdir=str(self.db.path.parent),
            initialfile=f"ud6auo_{date.today().isoformat()}.csv",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), (tr("Все файлы"), "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle, delimiter=";")
                writer.writerow([
                    tr("Дата"), tr("Время UTC"), tr("Позывной"),
                    tr("Диапазон"), tr("Частота, МГц"), tr("Мода"), tr("RST передан"),
                    tr("RST принят"), tr("Имя"), "QTH", tr("Локатор"), tr("Страна"),
                    tr("Оператор"), tr("Комментарий"),
                    tr("QSL отправлена"), tr("Дата отправки"), tr("QSL получена"),
                    tr("Дата получения"), tr("Способ QSL"), tr("Награды"),
                ])
                for qso in rows:
                    writer.writerow([
                        qso.get("qso_date", ""), qso.get("time_on", ""),
                        qso.get("callsign", ""),
                        qso.get("band", ""), format_freq(qso.get("freq")),
                        qso.get("mode", ""), qso.get("rst_sent", ""),
                        qso.get("rst_recv", ""), qso.get("name", ""),
                        qso.get("qth", ""), qso.get("grid", ""),
                        qso.get("country", ""),
                        qso.get("operator", ""), qso.get("comment", ""),
                        tr("да") if qso.get("qsl_sent") == "Y" else "",
                        qso.get("qsl_sent_date", ""),
                        tr("да") if qso.get("qsl_recv") == "Y" else "",
                        qso.get("qsl_recv_date", ""),
                        qso.get("qsl_via", ""),
                        qso.get("awards", ""),
                    ])
        except OSError as exc:
            messagebox.showerror(
                tr("Экспорт CSV"), f"{tr(KEYS[708])}{exc}",
                parent=self.root,
            )
            return
        messagebox.showinfo(
            tr("Экспорт CSV"),
            f"{tr(KEYS[709])}{len(rows)}\n\n{path}",
            parent=self.root,
        )

    # -- демо-данные и справка --------------------------------------------
    def backup_database(self, silent: bool = False) -> Path | None:
        """Создаёт резервную копию базы (вручную или при закрытии)."""
        try:
            target = create_db_backup(self.db.path)
        except Exception as exc:  # noqa: BLE001 - копия не должна ломать работу
            if not silent:
                messagebox.showerror(
                    tr("Резервная копия"),
                    f"{tr(KEYS[710])}{exc}",
                    parent=self.root,
                )
            return None
        if target is None:
            if not silent:
                messagebox.showinfo(
                    tr("Резервная копия"),
                    tr("В журнале пока нет связей — копировать нечего."),
                    parent=self.root,
                )
            return None
        if not silent:
            messagebox.showinfo(
                tr("Резервная копия"),
                f"{tr(KEYS[711])}{target}\n\n"
                f"{tr(KEYS[712])}{BACKUP_KEEP}{tr(KEYS[713])}",
                parent=self.root,
            )
        return target

    def load_demo(self) -> None:
        if self.db.count() > 0:
            messagebox.showinfo(
                tr("Демо-данные"),
                tr("Демонстрационные данные можно добавить только в пустой журнал.\n"
                "Создайте новый файл базы (параметр --db) или очистите текущий."),
                parent=self.root,
            )
            return
        if not messagebox.askyesno(
            tr("Демо-данные"),
            f"{tr(KEYS[714])}{len(DEMO_QSOS)}{tr(KEYS[715])}",
            parent=self.root,
        ):
            return

        today = date.today()
        qsos = []
        for (
            days_ago, time_on, callsign, band, mode, rst_sent, rst_recv,
            name, qth, grid, country, power, comment,
        ) in DEMO_QSOS:
            qsos.append(normalize_qso({
                "qso_date": (today - timedelta(days=days_ago)).isoformat(),
                "time_on": time_on,
                "callsign": callsign,
                "band": band,
                "freq": BANDS[band][2],
                "mode": mode,
                "rst_sent": rst_sent,
                "rst_recv": rst_recv,
                "name": tr(name),
                "qth": tr(qth),
                "grid": grid,
                "country": tr(country),
                "power": power,
                "comment": tr(comment),
            }))
        self.db.add_many(qsos)
        self.refresh()

    def _restore_window_geometry(self, key: str, window: tk.Toplevel) -> None:
        """Восстанавливает размер/позицию окна и запоминает их при закрытии."""
        attr = f"{key}_geometry"
        saved = str(getattr(self.settings, attr, "") or "")
        if saved:
            try:
                window.geometry(saved)
            except tk.TclError:
                pass

        def on_destroy(event: tk.Event) -> None:
            if event.widget is not window:
                return
            try:
                setattr(self.settings, attr, window.geometry())
                self.settings.save()
            except (tk.TclError, OSError):
                pass

        window.bind("<Destroy>", on_destroy)

    def show_stats(self) -> None:
        if self.stats_window is not None and self.stats_window.winfo_exists():
            self.stats_window.reload()
            self.stats_window.lift()
            self.stats_window.focus_set()
            return
        self.stats_window = StatsWindow(self)
        self._restore_window_geometry("stats", self.stats_window)

    def show_map(self) -> None:
        """Открывает карту с выбранным или последним QSO."""
        selected = self.tree.selection()
        qso = None
        if len(selected) == 1:
            qso = self.rows_by_id.get(int(selected[0]))
        if qso is None and self.rows:
            qso = self.rows[0]
        if self.map_window is not None and self.map_window.winfo_exists():
            if qso is not None:
                self.map_window.set_qso(qso)
            else:
                self.map_window.reload()
            self.map_window.lift()
            self.map_window.focus_set()
            return
        self.map_window = MapWindow(self, qso)
        self._restore_window_geometry("map", self.map_window)

    def _open_propagation(self, target_grid: str = "") -> None:
        """Открыть прогноз с подстановкой сводки журнала и своего QTH."""
        folder = Path(__file__).resolve().with_name("propagation")
        report = folder / "propagation_report.html"
        if not report.exists():
            messagebox.showerror(
                tr("Прогноз прохождения"),
                f"{tr(KEYS[716])}{report}\n\n"
                + tr("Папка propagation должна лежать рядом с radio_log.py."),
                parent=self.root,
            )
            return

        # Внедряем сводку журнала в копию отчёта (работает и без сервера).
        target_report = report
        try:
            status = propagation_log_status(self.db, folder / "regions.json")
            if status is not None:
                raw = report.read_text(encoding="utf-8")
                payload = json.dumps(status, ensure_ascii=False, separators=(",", ":"))
                html = raw.replace(
                    "const LOG_STATUS = null;",
                    "const LOG_STATUS = " + payload + ";",
                    1,
                )
                out_dir = default_config_path().parent
                out_dir.mkdir(parents=True, exist_ok=True)
                out = out_dir / "propagation_report_log.html"
                out.write_text(html, encoding="utf-8")
                target_report = out
        except Exception as exc:  # noqa: BLE001 - прогноз откроется без сводки
            print(f"{tr(KEYS[717])}{exc}")

        locator = (self.settings.my_grid or "").strip().upper()
        fragment = []
        if locator:
            fragment.append("loc=" + urllib.parse.quote(locator, safe=""))
        if target_grid:
            fragment.append(
                "target=" + urllib.parse.quote(target_grid.strip().upper(), safe="")
            )
        url = target_report.as_uri() + ("#" + "&".join(fragment) if fragment else "")
        try:
            webbrowser.open(url)
        except Exception as exc:
            messagebox.showerror(
                tr("Прогноз прохождения"),
                f"{tr(KEYS[718])}{exc}",
                parent=self.root,
            )

    def show_propagation(self) -> None:
        """Открыть оценку прохождения КВ/УКВ по регионам России в браузере."""
        self._open_propagation()

    def show_qso_propagation(self, target_grid: str) -> None:
        """Показать прогноз до локатора выбранного QSO."""
        self._open_propagation(target_grid)

    def show_station_settings(self) -> None:
        dialog = StationDialog(self.root, self.settings)
        self.root.wait_window(dialog)
        if not dialog.saved:
            return
        self.settings = dialog.settings
        sync_active_profile(self.settings)
        self.settings.save()
        self.qso_form.apply_profile()
        self._refresh_profile_ui()
        self._on_select()
        self._restart_cluster_for_profile()
        if self.map_window is not None:
            try:
                if self.map_window.winfo_exists():
                    self.map_window.reload()
            except tk.TclError:
                pass

    def _refresh_profile_ui(self) -> None:
        """Обновляет выпадающий список профилей на панели инструментов."""
        combo = getattr(self, "profile_combo", None)
        if combo is None:
            return
        profiles = load_profiles(self.settings)
        names = [p["my_callsign"] for p in profiles]
        combo["values"] = names
        active = (
            self.settings.active_profile or self.settings.my_callsign or ""
        ).upper()
        if active in names:
            self.profile_var.set(active)
        elif names:
            self.profile_var.set(names[0])
        else:
            self.profile_var.set("")

    def _on_profile_selected(self, _event=None) -> None:
        name = self.profile_var.get()
        if not apply_profile(self.settings, name):
            return
        self.settings.save()
        self.qso_form.apply_profile()
        self._on_select()
        self._restart_cluster_for_profile()
        self._set_status(f"{tr(KEYS[719])}{name}")

    def _profile_context_menu(self, event) -> None:
        """Контекстное меню списка профилей на панели инструментов."""
        name = self.profile_var.get().strip()
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(
            label=tr("Добавить из текущего"), command=self._add_current_profile
        )
        menu.add_command(
            label=f"{tr(KEYS[720])}{name}»…" if name else tr("Удалить профиль…"),
            command=self._delete_selected_profile,
            state="normal" if name else "disabled",
        )
        menu.add_separator()
        menu.add_command(
            label=tr("Управление профилями…"), command=self.show_station_profiles
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _add_current_profile(self) -> None:
        snapshot = profile_from_settings(self.settings)
        if not snapshot["my_callsign"].strip():
            messagebox.showinfo(
                tr("Профили"), tr("Сначала укажите позывной в «Моя станция»."),
                parent=self.root,
            )
            return
        profiles = load_profiles(self.settings)
        profiles = [
            p for p in profiles
            if p["my_callsign"].strip().upper()
            != snapshot["my_callsign"].strip().upper()
        ]
        profiles.append(snapshot)
        save_profiles(
            self.settings, profiles, snapshot["my_callsign"].strip().upper()
        )
        self._profiles_changed()

    def _delete_selected_profile(self) -> None:
        name = self.profile_var.get().strip()
        if not name:
            return
        if not messagebox.askyesno(
            tr("Профили"), f"{tr(KEYS[721])}{name}?", parent=self.root
        ):
            return
        profiles = load_profiles(self.settings)
        remaining = [
            p for p in profiles
            if p["my_callsign"].strip().upper() != name.upper()
        ]
        active = (self.settings.active_profile or "").strip().upper()
        if active == name.upper():
            new_active = remaining[0]["my_callsign"] if remaining else ""
        else:
            new_active = self.settings.active_profile
        save_profiles(self.settings, remaining, new_active)
        self._profiles_changed()

    def _profiles_changed(self) -> None:
        """Вызывается менеджером профилей после любого изменения."""
        self._refresh_profile_ui()
        self.qso_form.apply_profile()
        self._on_select()
        self._restart_cluster_for_profile()

    def show_station_profiles(self) -> None:
        StationProfilesDialog(self.root, self.settings, self._profiles_changed)

    def upload_to_hamlog(self) -> None:
        """Отправляет выбранные QSO (или весь журнал) в HamLog.online."""
        if not (self.settings.hamlog_api_key or "").strip():
            messagebox.showinfo(
                "HamLog.online",
                tr("Сначала укажите API-ключ в «Настройки поиска позывных».\n"
                "Ключ выдаётся на hamlog.online/account/agent.php"),
            )
            self.show_lookup_settings()
            return
        ids = self._selected_ids()
        rows = (
            [self.db.get(item) for item in ids]
            if ids else self.db.query()
        )
        rows = [row for row in rows if row]
        if not rows:
            messagebox.showinfo("HamLog.online", tr("Нет QSO для отправки."))
            return
        if not messagebox.askyesno(
            "HamLog.online",
            f"{tr(KEYS[722])}{len(rows)}{tr(KEYS[723])}",
        ):
            return
        self._set_status(tr("Отправка в HamLog.online…"))

        def _done(sent: int, skipped: int, error: str | None) -> None:
            if error:
                messagebox.showerror("HamLog.online", error)
            else:
                messagebox.showinfo(
                    "HamLog.online",
                    f"{tr(KEYS[724])}{sent}{tr(KEYS[725])}{skipped}",
                )
            self._set_status(tr("Готово"))

        def _work() -> None:
            try:
                def _progress(done: int, total: int) -> None:
                    self.root.after(
                        0,
                        lambda: self._set_status(
                            f"HamLog.online: {done}/{total}"
                        ),
                    )

                sent, skipped = hamlog_upload(
                    rows, self.settings, batch_size=50, on_progress=_progress
                )
                self.root.after(0, lambda: _done(sent, skipped, None))
            except Exception as exc:  # noqa: BLE001
                self.root.after(0, lambda: _done(0, 0, str(exc)))

        threading.Thread(target=_work, daemon=True).start()

    def show_lookup_settings(self) -> None:
        dialog = LookupSettingsDialog(self.root, self.settings)
        self.root.wait_window(dialog)
        if not dialog.saved:
            return
        self.settings = dialog.settings
        self.callbook = Callbook(self.settings)

    # -- CAT-трансивер -----------------------------------------------------
    def _rig_port(self) -> str:
        return self.settings.rig_port or self.settings.g90_port or ""

    def _rig_baud(self) -> int:
        return int(self.settings.rig_baud or self.settings.g90_baud or 19200)

    def _rig_autoconnect(self) -> bool:
        return bool(self.settings.rig_autoconnect or self.settings.g90_autoconnect)

    def maybe_autoconnect(self) -> None:
        if self._rig_autoconnect():
            self.root.after(400, self._rig_connect_async)

    def toggle_rig(self) -> None:
        if self._rig_connecting:
            return
        if self.rig.connected:
            self.rig.disconnect()
            self._rig_autofill_key = None
            self._set_rig_status(tr("CAT: не подключён"))
            self._update_rig_menu()
            return
        self._rig_connect_async()

    def _rig_connect_async(self) -> None:
        if self._rig_connecting or self.rig.connected:
            return
        self._rig_connecting = True
        self._set_rig_status(tr("CAT: подключение…"))
        port = self._rig_port().strip()
        baud = self._rig_baud()
        threading.Thread(
            target=self._rig_connect_worker, args=(port, baud), daemon=True
        ).start()

    def _rig_connect_worker(self, port: str, baud: int) -> None:
        try:
            if serial is None:
                raise G90Error(
                    tr("для связи с трансивером установите pyserial:\n"
                    "  pip install pyserial")
                )
            profile = rig_profile(self.settings.rig_model)
            if not port:
                port = detect_rig_port(profile, baud)
                if not port:
                    raise G90Error(
                        tr("трансивер не найден. Укажите COM-порт "
                        "в настройках трансивера.")
                    )
            state = self.rig.connect(port, profile, baud)
            baud = self.rig.baud or baud
        except Exception as exc:  # noqa: BLE001 - текст показываем пользователю
            self._rig_queue.put(("error", str(exc) or exc.__class__.__name__))
        else:
            self._rig_queue.put(("connected", (port, baud, state)))

    def _rig_handle_events(self) -> None:
        while True:
            try:
                kind, payload = self._rig_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "error":
                self._rig_connecting = False
                self._set_rig_status("CAT: " + str(payload), error=True)
                self._update_rig_menu()
                continue
            port, baud, state = payload
            self._rig_connecting = False
            if port != self._rig_port() or baud != self._rig_baud():
                new_settings = LookupSettings(**asdict(self.settings))
                new_settings.rig_port = port
                new_settings.rig_baud = baud
                new_settings.g90_port = port
                new_settings.g90_baud = baud
                self.settings = new_settings
                try:
                    self.settings.save()
                except OSError:
                    pass
            self._update_rig_menu()
            self._autofill_from_rig(state, notify=True)

    def _rig_poll(self) -> None:
        self._rig_handle_events()
        if not self.rig.connected:
            return
        error = ""
        for kind, payload in self.rig.drain():
            if kind == "error":
                error = str(payload)
        if error:
            self._set_rig_status("CAT: " + error, error=True)
            return
        state = self.rig.current_state()
        self._set_rig_status(self._rig_text(state))
        self._autofill_from_rig(state)

    def _autofill_from_rig(
        self, state: RigState | None, *, notify: bool = False
    ) -> None:
        """Обновляет форму QSO данными трансивера, пока не начат ввод позывного."""
        if state is None or not state.frequency:
            return
        form = getattr(self, "qso_form", None)
        if form is None:
            return
        try:
            if not form.winfo_exists():
                return
        except tk.TclError:
            return
        if form.vars["callsign"].get().strip():
            return
        key = (state.frequency, state.log_mode)
        if key == self._rig_autofill_key:
            return
        self._rig_autofill_key = key
        form.apply_rig_state(state, notify=notify)

    def after_qso_saved(self) -> None:
        """После сохранения снова подставляет в форму данные трансивера."""
        self._rig_autofill_key = None
        if self.rig.connected:
            self._autofill_from_rig(self.rig.current_state())

    def _set_indicator(
        self, key: str, text: str, active: bool, error: bool = False
    ) -> None:
        """Цветная точка и кликабельный индикатор в строке состояния."""
        label = self.status_indicators.get(key)
        if label is None:
            return
        color = (
            self.palette["error"] if error else
            self.palette["accent"] if active else self.palette["muted"]
        )
        try:
            label.configure(
                text=("● " if active else "○ ") + text,
                foreground=color,
                background=self.palette["bg"],
            )
        except tk.TclError:
            pass

    # -- приём QSO по UDP (WSJT-X / JTDX) ----------------------------------
    def _set_udp_status(self, text: str, error: bool = False) -> None:
        self._set_indicator("udp", text, self.udp.active, error)

    def _update_udp_menu(self) -> None:
        try:
            self.tools_menu.entryconfigure(
                self.udp_menu_index,
                label=(
                    tr("WSJT-X / JTDX UDP: выключить") if self.udp.active
                    else tr("WSJT-X / JTDX UDP: включить")
                ),
            )
        except (tk.TclError, AttributeError):
            pass

    def start_udp(self) -> None:
        if self.udp.active:
            return
        host = (self.settings.udp_host or "127.0.0.1").strip() or "127.0.0.1"
        try:
            port = int(self.settings.udp_port or 2237)
        except (TypeError, ValueError):
            port = 2237
        self.udp.host = host
        self.udp.port = port
        self.udp.start()
        if not self.udp.active:
            self._set_udp_status(
                "UDP: " + (self.udp.error or tr("не удалось открыть порт")),
                error=True,
            )
            return
        self._udp_autofill_key = None
        self._set_udp_status(f"UDP: {host}:{port}{tr(KEYS[726])}")
        self._update_udp_menu()
        if self._udp_job is None:
            self._udp_job = self.root.after(250, self._udp_tick)

    def stop_udp(
        self, status: str = tr("UDP: выключен"), error: bool = False
    ) -> None:
        job = self._udp_job
        if job is not None:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
            self._udp_job = None
        self.udp.close()
        self._udp_autofill_key = None
        self._set_udp_status(status, error=error)
        self._update_udp_menu()

    def toggle_udp(self) -> None:
        if self.udp.active:
            self.stop_udp()
        else:
            self.start_udp()
        self.settings.udp_enabled = self.udp.active
        try:
            self.settings.save()
        except OSError:
            pass

    def show_udp_settings(self) -> None:
        was_active = self.udp.active
        dialog = UdpSettingsDialog(self.root, self.settings)
        self.root.wait_window(dialog)
        if not dialog.saved:
            return
        if was_active:
            self.stop_udp()
        if self.settings.udp_enabled:
            self.start_udp()
        else:
            self._set_udp_status(tr("UDP: выключен"))

    # -- приём полевых QSO с телефона по Wi-Fi ------------------------------
    def _set_phone_status(self, text: str, error: bool = False) -> None:
        self._set_indicator("phone", text, self.phone_server.active, error)

    def _update_phone_menu(self) -> None:
        try:
            self.tools_menu.entryconfigure(
                self.phone_menu_index,
                label=(
                    tr("Приём QSO с телефона: выключить")
                    if self.phone_server.active
                    else tr("Приём QSO с телефона: включить")
                ),
            )
        except (tk.TclError, AttributeError):
            pass

    def start_phone_sync(self) -> None:
        if self.phone_server.active:
            return
        token = (self.settings.phone_sync_token or "").strip()
        if not token:
            token = secrets.token_urlsafe(16)
            self.settings.phone_sync_token = token
            try:
                self.settings.save()
            except OSError:
                pass
        self.phone_server.token = token
        try:
            port = int(self.settings.phone_sync_port or 8765)
        except (TypeError, ValueError):
            port = 8765
        # Слушаем только адрес локальной сети, а не все интерфейсы сразу.
        host = local_lan_ip()
        self.phone_server.start(host, port)
        if not self.phone_server.active:
            self._set_phone_status(
                tr("Телефон: ") + (
                    self.phone_server.error or tr("не удалось открыть порт")
                ),
                error=True,
            )
            return
        self._set_phone_status(f"{tr(KEYS[524])}{host}:{port}{tr(KEYS[727])}")
        self._update_phone_menu()

    def stop_phone_sync(self) -> None:
        self.phone_server.close()
        self._set_phone_status(tr("Телефон: выключен"))
        self._update_phone_menu()

    def toggle_phone_sync(self) -> None:
        if self.phone_server.active:
            self.stop_phone_sync()
        else:
            self.start_phone_sync()
        self.settings.phone_sync_enabled = self.phone_server.active
        try:
            self.settings.save()
        except OSError:
            pass

    def show_phone_sync_settings(self) -> None:
        was_active = self.phone_server.active
        dialog = PhoneSyncSettingsDialog(self.root, self.settings)
        self.root.wait_window(dialog)
        if not dialog.saved:
            return
        if was_active:
            self.stop_phone_sync()
        if self.settings.phone_sync_enabled:
            self.start_phone_sync()
        else:
            self._set_phone_status(tr("Телефон: выключен"))

    # -- DX-кластер (telnet-споты) ------------------------------------------
    def _set_status(self, text: str, error: bool = False) -> None:
        """Общая строка состояния главного окна."""
        try:
            self.count_label.configure(text=text)
        except tk.TclError:
            pass

    def _set_cluster_status(self, text: str, error: bool = False) -> None:
        self._set_indicator("cluster", text, self.cluster.active, error)

    def _update_cluster_menu(self) -> None:
        try:
            self.tools_menu.entryconfigure(
                self.cluster_menu_index,
                label=(
                    tr("DX-кластер: выключить") if self.cluster.active
                    else tr("DX-кластер: включить")
                ),
            )
        except (tk.TclError, AttributeError):
            pass

    def _cluster_login_callsign(self) -> str:
        """Позывной для входа: явная настройка или позывной активного профиля.

        Если профилей нет, старые поля станции (my_callsign) не используются —
        позывной должен ввести текущий пользователь.
        """
        explicit = (self.settings.cluster_user or "").strip().upper()
        if explicit:
            return explicit
        profiles = load_profiles(self.settings)
        if not profiles:
            return ""
        active = (
            self.settings.active_profile or self.settings.my_callsign or ""
        ).strip().upper()
        for profile in profiles:
            if profile["my_callsign"].strip().upper() == active:
                return profile["my_callsign"].strip().upper()
        return profiles[0]["my_callsign"].strip().upper()

    def start_cluster(self, *, interactive: bool = False) -> bool:
        login = self._cluster_login_callsign()
        if not login:
            self._set_cluster_status(
                tr("Кластер: укажите свой позывной"), error=True
            )
            if interactive:
                dialog = ClusterLoginDialog(self.root, self.settings)
                self.root.wait_window(dialog)
                if not dialog.saved:
                    return False
                login = self._cluster_login_callsign()
            if not login:
                return False
        self.cluster.host = (
            self.settings.cluster_host or CLUSTER_DEFAULT_HOST
        ).strip() or CLUSTER_DEFAULT_HOST
        try:
            self.cluster.port = int(
                self.settings.cluster_port or CLUSTER_DEFAULT_PORT
            )
        except (TypeError, ValueError):
            self.cluster.port = CLUSTER_DEFAULT_PORT
        self.cluster.user = login
        self.cluster.start()
        self._set_cluster_status(
            self.cluster.status_text,
            error=self.cluster.active and self.cluster.state == "error",
        )
        self._update_cluster_menu()
        return True

    def _restart_cluster_for_profile(self) -> None:
        """При смене профиля переподключается под новым позывным."""
        if not self.cluster.active:
            return
        login = self._cluster_login_callsign()
        if not login or login == self.cluster.user:
            return
        self.cluster.close()
        self.cluster.user = login
        self.cluster.start()

    def stop_cluster(self) -> None:
        self.cluster.close()
        self._set_cluster_status(tr("Кластер: выключен"))
        self._update_cluster_menu()

    def toggle_cluster(self) -> None:
        if self.cluster.active:
            self.stop_cluster()
        elif not self.start_cluster(interactive=True):
            return
        self.settings.cluster_enabled = self.cluster.active
        try:
            self.settings.save()
        except OSError:
            pass

    def show_cluster_settings(self) -> None:
        was_active = self.cluster.active
        dialog = ClusterSettingsDialog(self.root, self.settings)
        self.root.wait_window(dialog)
        if not dialog.saved:
            return
        if was_active:
            self.stop_cluster()
        if self.settings.cluster_enabled:
            self.start_cluster(interactive=True)
        else:
            self._set_cluster_status(tr("Кластер: выключен"))

    def show_cluster(self) -> None:
        """Показывает панель спотов DX-кластера (Ctrl+K), подключается если нужно."""
        if not self.cluster.active:
            self.start_cluster(interactive=True)
        if (
            self.cluster_window is not None
            and self.cluster_window.winfo_exists()
        ):
            self.cluster_window.reload()
            self.cluster_window.lift()
            self.cluster_window.focus_set()
            return
        if self.cluster_panel is not None:
            self.cluster_panel.reload()
            try:
                self.cluster_panel.tree.focus_set()
            except tk.TclError:
                pass
            return
        self.cluster_window = ClusterWindow(self)

    def qsy_to(self, freq_mhz: float) -> bool:
        """Перестраивает подключённый трансивер на частоту спота."""
        try:
            self.rig.set_frequency(int(round(float(freq_mhz) * 1_000_000)))
        except Exception as exc:  # noqa: BLE001 - показываем пользователю
            messagebox.showwarning(
                "QSY",
                f"{tr(KEYS[728])}{exc}",
                parent=self.root,
            )
            return False
        self._set_rig_status(self._rig_text(self.rig.current_state()))
        return True

    def phone_process_adif(self, text: str) -> tuple[int, int, int]:
        """Разбирает ADIF с телефона и добавляет новые QSO (вызывается из потока сервера)."""
        records = parse_adif(text)
        if not records:
            return 0, 0, 0
        added = duplicates = errors = 0
        temp_db = LogbookDB(self.db.path)
        try:
            for record in records:
                try:
                    qso = qso_from_adif(record)
                except ValueError:
                    errors += 1
                    continue
                if temp_db.is_duplicate(qso):
                    duplicates += 1
                    continue
                temp_db.add(qso)
                added += 1
        finally:
            temp_db.close()
        summary = f"{tr(KEYS[729])}{added} QSO"
        if duplicates:
            summary += f"{tr(KEYS[730])}{duplicates}"
        if errors:
            summary += f"{tr(KEYS[731])}{errors}"
        # Из потока сервера нельзя трогать Tk — обновление забирает _tick.
        self._phone_queue.put(("processed", summary, added))
        return added, duplicates, errors

    def _drain_phone_events(self) -> None:
        while True:
            try:
                _kind, summary, added = self._phone_queue.get_nowait()
            except queue.Empty:
                break
            self._set_phone_status(summary)
            if added:
                self.refresh()

    def _udp_tick(self) -> None:
        self._udp_job = None
        if not self.udp.active:
            return
        for kind, payload in self.udp.drain():
            if kind == "error":
                self.stop_udp("UDP: " + str(payload), error=True)
                break
            if not isinstance(payload, dict):
                continue
            if kind == UDP_TYPE_DECODE:
                self._apply_udp_decode(payload)
            elif kind == UDP_TYPE_QSO:
                self._save_udp_qso(payload)
        if self.udp.active:
            self._udp_job = self.root.after(250, self._udp_tick)

    def _apply_udp_decode(self, record: dict[str, str]) -> None:
        """Подставляет позывной и локатор из декода, не затирая ручной ввод."""
        form = getattr(self, "qso_form", None)
        if form is None:
            return
        try:
            if not form.winfo_exists():
                return
        except tk.TclError:
            return

        call = clean_callsign(record.get("CALL", ""))
        if not valid_callsign(call):
            return
        current = form.vars["callsign"].get().strip().upper()
        if current and current != self._udp_autofill_key:
            return

        updates: dict[str, str] = {"callsign": call}
        grid = str(record.get("GRID") or "").strip().upper()
        if GRID_RE.fullmatch(grid):
            updates["grid"] = grid
        freq_raw = str(record.get("FREQ") or "").strip()
        freq = format_freq(freq_raw)
        if freq:
            updates["freq"] = freq
            band = band_from_freq(freq_raw)
            if band:
                updates["band"] = band
        mode = (
            str(record.get("SUBMODE") or record.get("MODE") or "")
            .strip().upper()
        )
        if mode in MODES:
            updates["mode"] = mode

        changed = False
        for key, value in updates.items():
            if form.vars[key].get().strip().upper() != value.upper():
                form.vars[key].set(value)
                changed = True
        if not changed:
            return
        self._udp_autofill_key = call
        extra = f" · {grid}" if grid else ""
        form._set_status(f"WSJT-X/JTDX: {call}{extra}")

    def _save_udp_qso(self, record: dict[str, str]) -> None:
        """Добавляет QSO, залогированный в WSJT-X/JTDX, без дубликатов."""
        if not self.settings.udp_autosave:
            self._set_udp_status(tr("UDP: Log QSO (без автосохранения)"))
            return
        data = dict(record)
        stamp = now_utc()
        if not data.get("QSO_DATE"):
            data["QSO_DATE"] = stamp.strftime("%Y%m%d")
        if not data.get("TIME_ON"):
            data["TIME_ON"] = stamp.strftime("%H%M%S")
        try:
            qso = qso_from_adif(data)
        except ValueError as exc:
            self._set_udp_status(f"UDP: {exc}", error=True)
            return

        if self.db.is_duplicate(qso):
            self._set_udp_status(
                f"UDP: {qso['callsign']}{tr(KEYS[732])}"
            )
            return

        saved_id = self.db.add(qso)
        self.refresh([saved_id])
        self.after_qso_saved()
        self._set_udp_status(f"UDP: {qso['callsign']}{tr(KEYS[733])}")
        form = getattr(self, "qso_form", None)
        if (
            form is not None
            and form.vars["callsign"].get().strip().upper() == qso["callsign"]
        ):
            self._udp_autofill_key = None

    def _rig_text(self, state: RigState | None) -> str:
        rig_name = self._rig_short_name()
        if state is None or not state.frequency:
            return f"{rig_name}{tr(KEYS[734])}"
        text = (
            f"{rig_name} {self.rig.port} · "
            f"{format_freq(state.freq_mhz)}{tr(KEYS[680])}{state.mode}"
        )
        if state.s_meter is not None:
            text += f"{tr(KEYS[681])}{state.s_meter}"
        return text

    def _rig_name(self) -> str:
        return rig_profile(self.settings.rig_model).name

    def _rig_short_name(self) -> str:
        """Короткое имя трансивера для строки статуса (G90, FT-450, ...)."""
        model = (self.settings.rig_model or "g90").strip()
        if model in RIG_SHORT_NAMES:
            return RIG_SHORT_NAMES[model]
        return rig_short_name(rig_profile(model))

    def _set_rig_status(self, text: str, error: bool = False) -> None:
        self._set_indicator("rig", text, self.rig.connected, error)

    def _update_rig_menu(self) -> None:
        try:
            rig_name = self._rig_short_name()
            self.tools_menu.entryconfigure(
                self.rig_menu_index,
                label=(
                    f"{tr(KEYS[735])}{rig_name}" if self.rig.connected
                    else f"{tr(KEYS[736])}{rig_name}"
                ),
            )
        except (tk.TclError, AttributeError):
            pass

    def show_g90_settings(self) -> None:
        dialog = G90SettingsDialog(self.root, self.settings)
        self.root.wait_window(dialog)
        if not dialog.saved:
            return
        old_model = self.settings.rig_model
        old_port = self._rig_port()
        self.settings = dialog.settings
        # Имя трансивера в интерфейсе могло измениться
        self.rig_label.configure(text=f"{self._rig_short_name()}{tr(KEYS[688])}")
        if hasattr(self.qso_form, "rig_button"):
            self.qso_form.rig_button.configure(
                text=f"{tr(KEYS[677])}{self._rig_short_name()}"
            )
        if self.rig.connected and (
            old_model != self.settings.rig_model
            or old_port != self._rig_port()
        ):
            self.rig.disconnect()
            self._set_rig_status(f"{self._rig_short_name()}{tr(KEYS[688])}")
        self._update_rig_menu()

    def show_update_settings(self) -> None:
        """Настройки публичной папки с новыми версиями."""
        dialog = UpdateSettingsDialog(self.root, self.settings)
        self.root.wait_window(dialog)
        if dialog.saved:
            self.settings = dialog.settings

    def check_updates(self, manual: bool = True) -> None:
        """Проверяет наличие новой версии в публичной папке Яндекс.Диска."""
        if self._update_checking:
            if manual:
                messagebox.showinfo(
                    tr("Обновления"),
                    tr("Проверка обновлений уже выполняется."),
                    parent=self.root,
                )
            return

        url = (self.settings.update_url or "").strip()
        if not url:
            if not manual:
                return
            self.show_update_settings()
            url = (self.settings.update_url or "").strip()
            if not url:
                return

        try:
            url = validate_update_url(url)
        except ValueError as exc:
            if manual:
                messagebox.showerror(
                    tr("Обновления"), str(exc), parent=self.root
                )
            return

        self._update_checking = True
        self._update_manual = manual
        if manual:
            try:
                self.root.config(cursor="watch")
            except tk.TclError:
                pass
        self._update_queue = queue.Queue()
        threading.Thread(
            target=self._update_worker, args=(url,), daemon=True
        ).start()
        self._poll_update()

    def _update_worker(self, url: str) -> None:
        try:
            info = fetch_update_info(url)
        except Exception as exc:  # noqa: BLE001 - показываем текст ошибки
            self._update_queue.put(("error", str(exc) or exc.__class__.__name__))
        else:
            self._update_queue.put(("ok", info))

    def _poll_update(self) -> None:
        try:
            kind, payload = self._update_queue.get_nowait()
        except queue.Empty:
            if self._update_checking:
                self.root.after(150, self._poll_update)
            return

        self._update_checking = False
        manual = self._update_manual
        try:
            self.root.config(cursor="")
        except tk.TclError:
            pass

        if kind == "error":
            if manual:
                messagebox.showerror(
                    tr("Обновления"),
                    tr("Не удалось проверить обновления:\n\n") +
                    f"{payload}",
                    parent=self.root,
                )
            return

        info: UpdateInfo = payload
        migration = needs_dir_migration(info)
        if not update_is_available(info) and not migration:
            if manual:
                notes = info.notes or tr("Описание изменений не указано.")
                messagebox.showinfo(
                    tr("Обновления"),
                    f"{tr(KEYS[737])}{APP_VERSION}.\n\n{notes}",
                    parent=self.root,
                )
            return

        if migration:
            info = UpdateInfo(
                version=info.version,
                file=info.dir_file,
                sha256=info.dir_sha256,
                download_url=info.dir_download_url,
                notes=info.notes,
            )
            question = tr(
                "Перейти на новую сборку без распаковки во временную папку?"
            )
        else:
            question = tr("Скачать и установить обновление сейчас?")

        version = info.version or tr("новая")
        notes = info.notes or tr("Описание изменений не указано.")
        if not messagebox.askyesno(
            tr("Обновление журнала"),
            f"{tr(KEYS[738])}{version}.\n\n{notes}\n\n" + question,
            parent=self.root,
        ):
            return

        if not info.download_url:
            if manual:
                messagebox.showerror(
                    tr("Обновления"),
                    tr("Сервер не вернул ссылку на файл обновления."),
                    parent=self.root,
                )
            return

        exe = current_exe_path()
        if exe is None:
            try:
                webbrowser.open(info.download_url)
            except Exception as exc:  # noqa: BLE001 - браузер может быть недоступен
                messagebox.showerror(
                    tr("Обновления"),
                    f"{tr(KEYS[739])}{exc}",
                    parent=self.root,
                )
            return

        if not (can_write_dir(exe.parent) and can_write_dir(exe.parent.parent)):
            messagebox.showerror(
                tr("Обновления"),
                tr("Нет прав на запись в папку с программой.\n"
                   "Запустите журнал от имени администратора или "
                   "переместите его в папку пользователя."),
                parent=self.root,
            )
            return

        self._update_checking = True
        self._update_queue = queue.Queue()
        self._set_status(tr("Загрузка обновления…"))
        threading.Thread(
            target=self._install_worker, args=(info, exe), daemon=True
        ).start()
        self._poll_install()

    def _install_worker(self, info: UpdateInfo, exe: Path) -> None:
        is_zip = str(info.file or "").lower().endswith(".zip")
        staged = exe.with_name(
            (exe.parent.name + ".update.zip") if is_zip else (exe.name + ".update")
        )
        try:
            download_update(
                info.download_url,
                info.sha256,
                staged,
                user_agent=f"{APP_ID} {APP_VERSION}",
            )
        except Exception as exc:  # noqa: BLE001 - показываем текст ошибки
            self._update_queue.put(("error", str(exc) or exc.__class__.__name__))
        else:
            self._update_queue.put(("ok_zip" if is_zip else "ok", staged))

    def _poll_install(self) -> None:
        try:
            kind, payload = self._update_queue.get_nowait()
        except queue.Empty:
            if self._update_checking:
                self.root.after(150, self._poll_install)
            return

        self._update_checking = False
        if kind == "error":
            self._set_status("")
            messagebox.showerror(
                tr("Обновления"),
                tr("Не удалось скачать обновление:\n\n") + str(payload),
                parent=self.root,
            )
            return

        exe = current_exe_path()
        staged = Path(payload)
        if exe is None:
            return
        job_path = Path(tempfile.gettempdir()) / f"ud6auo_update_{os.getpid()}.json"
        log_path = exe.with_name("updater.log")
        job = {
            "pid": os.getpid(),
            "log": str(log_path),
            "restart_args": [arg for arg in sys.argv[1:] if arg != "--check-updates"],
            "wait_timeout": 60,
        }
        if kind == "ok_zip":
            app_dir = exe.parent
            job.update({
                "mode": "dir",
                "app_dir": str(app_dir),
                "staged": str(staged),
                "backup": str(app_dir.with_name(app_dir.name + ".bak")),
                "exe_name": exe.name,
            })
        else:
            job.update({
                "mode": "exe",
                "exe": str(exe),
                "staged": str(staged),
                "backup": str(exe.with_name(exe.name + ".bak")),
            })
        write_job(job_path, job)
        try:
            spawn_updater(job_path)
        except OSError as exc:
            self._set_status("")
            messagebox.showerror(
                tr("Обновления"),
                tr("Не удалось запустить процесс обновления:\n") + str(exc),
                parent=self.root,
            )
            return
        self._set_status(tr("Обновление загружено. Журнал закроется и будет перезапущен…"))
        self.on_close()

    def show_manual(self) -> None:
        """Открывает краткое руководство пользователя."""
        window = getattr(self, "_guide_window", None)
        if window is not None:
            try:
                if window.winfo_exists():
                    window.lift()
                    window.focus_set()
                    return
            except tk.TclError:
                pass
        self._guide_window = GuideWindow(self)

    def show_contests(self) -> None:
        """Открывает календарь соревнований и ссылки для радиолюбителей."""
        window = getattr(self, "_contest_window", None)
        if window is not None:
            try:
                if window.winfo_exists():
                    window.lift()
                    window.focus_set()
                    return
            except tk.TclError:
                pass
        self._contest_window = ContestWindow(self)
        self._restore_window_geometry("contest", self._contest_window)

    def show_quick_actions(self) -> None:
        """Открывает палитру быстрых действий (Ctrl+P)."""
        window = getattr(self, "_quick_actions", None)
        if window is not None:
            try:
                if window.winfo_exists():
                    window.lift()
                    window.focus_set()
                    return
            except tk.TclError:
                pass
        self._quick_actions = QuickActionsDialog(self)

    def show_hotkeys(self) -> None:
        messagebox.showinfo(
            tr("Горячие клавиши"),
            tr("Ctrl+N — новое QSO\n"
            "Ctrl+E — изменить выбранное QSO\n"
            "Delete — удалить выбранные QSO\n"
            "Ctrl+F — перейти к поиску\n"
            "Esc — очистить поле поиска\n"
            "F5 — обновить список\n"
            "Ctrl+T — статистика\n"
            "Ctrl+M — карта и расстояние\n"
            "Ctrl+I — импорт ADIF\n"
            "Ctrl+Shift+E — экспорт ADIF\n"
            "Ctrl+Shift+C — экспорт CSV\n"
            "Ctrl+D — следующая тема\n"
            "Ctrl+P — быстрые действия\n"
            "F1 — краткое руководство"),
            parent=self.root,
        )

    def show_about(self) -> None:
        messagebox.showinfo(
            tr("О программе"),
            f"{tr(APP_NAME)}{tr(KEYS[740])}{APP_VERSION}\n\n"
            + tr("Простой журнал радиолюбительских связей.\n"
                 "Python + Tkinter + SQLite.\n\n"
                 "Импорт и экспорт ADIF совместимы с распространёнными\n"
                 "логгерами (WSJT-X, Log4OM, N1MM и др.)."),
            parent=self.root,
        )

    # -- служебное ---------------------------------------------------------
    def _tick(self) -> None:
        try:
            now = now_utc()
            self.clock_time_label.configure(text=now.strftime("%H:%M:%S"))
            self.clock_date_label.configure(
                text="UTC · " + now.strftime("%d.%m.%Y")
            )
            # Когда окно свёрнуто/скрыто, часы идут, но CAT-опрос не тратит CPU.
            if self.root.winfo_ismapped():
                self._rig_poll()
            self._drain_phone_events()
            if self.cluster.active:
                self._set_cluster_status(
                    self.cluster.status_text,
                    error=self.cluster.state == "error",
                )
            self.root.after(1000, self._tick)
        except tk.TclError:
            pass

    def on_close(self) -> None:
        job = getattr(self, "_sash_job", None)
        if job is not None:
            try:
                self.paned.after_cancel(job)
            except tk.TclError:
                pass
            self._sash_job = None
        try:
            self.rig.disconnect()
        except Exception:  # noqa: BLE001 - закрытие не должно падать
            pass
        try:
            if self.udp.active:
                self.stop_udp()
        except Exception:  # noqa: BLE001 - закрытие не должно падать
            pass
        try:
            if self.phone_server.active:
                self.stop_phone_sync()
        except Exception:  # noqa: BLE001 - закрытие не должно падать
            pass
        try:
            if self.cluster.active:
                self.stop_cluster()
        except Exception:  # noqa: BLE001 - закрытие не должно падать
            pass
        if self.cluster_window is not None:
            try:
                self.cluster_window.destroy()
            except tk.TclError:
                pass
        if self.cluster_panel is not None:
            try:
                self.cluster_panel.destroy()
            except tk.TclError:
                pass
        if self.map_window is not None:
            try:
                self.map_window.destroy()
            except tk.TclError:
                pass
        self.backup_database(silent=True)
        self.db.close()
        self.root.destroy()


class QsoDialog(tk.Toplevel):
    """Окно добавления/редактирования QSO."""

    def __init__(
        self,
        master: tk.Misc,
        db: LogbookDB,
        qso: dict | None = None,
        callbook: Callbook | None = None,
        rig: G90Monitor | None = None,
    ) -> None:
        super().__init__(master)
        self.db = db
        self.palette = palette_for(master)
        self._dark = bool(getattr(master.winfo_toplevel(), "dark_theme", True))
        self.callbook = callbook or Callbook(LookupSettings.load())
        self.rig = rig
        self.qso_id = int(qso["id"]) if qso else None
        self._power = str((qso or {}).get("power") or "")
        self.saved_id: int | None = None
        self.vars: dict[str, tk.StringVar] = {}
        self._last_band_default = ""
        self._lookup_queue: queue.Queue | None = None
        self._lookup_job: str | None = None

        self.title(tr("Изменить QSO") if qso else tr("Новое QSO"))
        self.resizable(False, False)
        self.transient(master)
        self._build(qso)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Control-Return>", lambda _event: self._save())

        self.update_idletasks()
        self._center(master)
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self._focus_job = self.after(60, self.callsign_entry.focus_set)

    def _build(self, qso: dict | None) -> None:
        defaults = {
            "callsign": "",
            "qso_date": today_iso(),
            "time_on": current_time_hm(),
            "time_off": "",
            "band": DEFAULT_BAND,
            "freq": format_freq(BANDS[DEFAULT_BAND][2]),
            "mode": DEFAULT_MODE,
            "rst_sent": DEFAULT_RST,
            "rst_recv": DEFAULT_RST,
        }
        if qso:
            for field in FIELDS:
                value = qso.get(field, "")
                if field == "freq":
                    value = format_freq(value)
                defaults[field] = "" if value is None else str(value)

        band_values = list(BAND_NAMES)
        if defaults["band"] and defaults["band"] not in band_values:
            band_values.insert(0, defaults["band"])
        if not defaults["band"]:
            defaults["band"] = DEFAULT_BAND
        band = defaults["band"]
        self._last_band_default = (
            format_freq(BANDS[band][2]) if band in BANDS else ""
        )

        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)
        container.columnconfigure(1, weight=1)
        container.columnconfigure(2, minsize=22)
        container.columnconfigure(4, weight=1)

        def add_field(
            row: int,
            side: int,
            label: str,
            field: str,
            values: list[str] | None = None,
            width: int = 20,
        ):
            label_column = 0 if side == 0 else 3
            entry_column = label_column + 1
            ttk.Label(container, text=label).grid(
                row=row, column=label_column, sticky="e",
                padx=(0, 6), pady=4,
            )
            var = tk.StringVar(value=defaults.get(field, ""))
            self.vars[field] = var
            if values:
                widget = ttk.Combobox(
                    container, textvariable=var, values=values,
                    state="readonly", width=width,
                )
            else:
                widget = ttk.Entry(
                    container, textvariable=var, width=width
                )
                widget.bind("<Return>", lambda _event: self._save())
            widget.grid(
                row=row, column=entry_column, sticky="we", pady=4
            )
            return widget

        ttk.Label(container, text=tr("Позывной *")).grid(
            row=0, column=0, sticky="e", padx=(0, 6), pady=4
        )
        callsign_var = tk.StringVar(value=defaults.get("callsign", ""))
        self.vars["callsign"] = callsign_var
        callsign_cell = ttk.Frame(container)
        callsign_cell.grid(row=0, column=1, sticky="we", pady=4)
        callsign_frame = ttk.Frame(callsign_cell)
        callsign_frame.pack(fill="x")
        self.callsign_entry = ttk.Entry(
            callsign_frame, textvariable=callsign_var, width=14
        )
        self.callsign_entry.pack(side="left", fill="x", expand=True)
        self.callsign_entry.bind(
            "<Return>", lambda _event: self._save()
        )
        self.lookup_button = ttk.Button(
            callsign_frame, text=tr("Найти"), width=7,
            command=self.lookup_callsign,
        )
        self.lookup_button.pack(side="left", padx=(6, 0))

        add_field(0, 1, tr("Дата (UTC) *"), "qso_date", width=14)
        add_field(1, 0, tr("Время (UTC)"), "time_on", width=10)
        band_widget = add_field(
            2, 0, tr("Диапазон *"), "band", values=band_values, width=10
        )
        band_widget.bind("<<ComboboxSelected>>", self._on_band_change)
        add_field(2, 1, tr("Частота, МГц"), "freq", width=14)
        mode_values = list(MODES)
        if defaults["mode"] and defaults["mode"] not in mode_values:
            mode_values.insert(0, defaults["mode"])
        add_field(3, 0, tr("Мода *"), "mode", values=mode_values, width=10)
        self.rig_button = ttk.Button(
            container,
            text=f"{tr(KEYS[677])}{rig_short_name(getattr(self.rig, 'profile', None))}",
            width=10,
            command=self.fill_from_rig,
        )
        self.rig_button.grid(row=3, column=4, sticky="w", pady=4)
        add_field(4, 0, tr("RST передан"), "rst_sent", width=10)
        add_field(4, 1, tr("RST принят"), "rst_recv", width=10)
        add_field(5, 0, tr("Имя"), "name")
        add_field(5, 1, "QTH", "qth")
        add_field(6, 0, tr("QTH-локатор"), "grid", width=14)
        add_field(6, 1, tr("Страна"), "country")
        add_field(7, 0, tr("Оператор"), "operator")
        add_field(7, 1, tr("Награды"), "awards", width=20)

        ttk.Label(container, text=tr("Комментарий")).grid(
            row=9, column=0, sticky="ne", padx=(0, 6), pady=(8, 4)
        )
        self.comment_text = tk.Text(
            container, height=4, width=58, wrap="word",
            relief="solid", borderwidth=1,
            background=self.palette["field"],
            foreground=self.palette["fg"],
            insertbackground=self.palette["fg"],
            selectbackground=self.palette["select_bg"],
            selectforeground=self.palette["select_fg"],
            highlightbackground=self.palette["field_border"],
            highlightcolor=self.palette["accent"],
        )
        self.comment_text.grid(
            row=10, column=0, columnspan=5, sticky="we", pady=(0, 10)
        )
        self.comment_text.insert(
            "1.0", (qso or {}).get("comment", "") or ""
        )

        qsl_frame = ttk.Labelframe(
            container, text=" QSL ", padding=(10, 6)
        )
        qsl_frame.grid(
            row=11, column=0, columnspan=5, sticky="we", pady=(0, 10)
        )
        for name in (
            "qsl_sent", "qsl_sent_date", "qsl_recv", "qsl_recv_date",
            "qsl_via",
        ):
            value = defaults.get(name, "")
            if name == "qsl_via":
                value = tr(value)
            self.vars[name] = tk.StringVar(value=value)

        ttk.Checkbutton(
            qsl_frame, text=tr("Отправлена"),
            variable=self.vars["qsl_sent"], onvalue="Y", offvalue="",
            command=self._on_qsl_sent_toggle,
        ).grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Label(qsl_frame, text=tr("дата:")).grid(
            row=0, column=1, sticky="e", padx=(0, 4)
        )
        ttk.Entry(
            qsl_frame, textvariable=self.vars["qsl_sent_date"], width=12
        ).grid(row=0, column=2, sticky="w", padx=(0, 16))

        ttk.Checkbutton(
            qsl_frame, text=tr("Получена"),
            variable=self.vars["qsl_recv"], onvalue="Y", offvalue="",
            command=self._on_qsl_recv_toggle,
        ).grid(row=0, column=3, sticky="w", padx=(0, 8))
        ttk.Label(qsl_frame, text=tr("дата:")).grid(
            row=0, column=4, sticky="e", padx=(0, 4)
        )
        ttk.Entry(
            qsl_frame, textvariable=self.vars["qsl_recv_date"], width=12
        ).grid(row=0, column=5, sticky="w")

        ttk.Label(qsl_frame, text=tr("Способ:")).grid(
            row=1, column=0, sticky="e", pady=(6, 0)
        )
        ttk.Combobox(
            qsl_frame, textvariable=self.vars["qsl_via"],
            values=[""] + [tr(v) for v in QSL_VIA], state="readonly", width=12,
        ).grid(
            row=1, column=1, columnspan=2, sticky="w", pady=(6, 0)
        )
        ttk.Label(
            qsl_frame,
            text=tr("Дата подставляется автоматически, её можно изменить."),
            style="Hint.TLabel",
        ).grid(
            row=2, column=0, columnspan=6, sticky="w", pady=(6, 0)
        )

        buttons = ttk.Frame(container)
        buttons.grid(row=12, column=0, columnspan=5, sticky="e")
        ttk.Button(
            buttons, text=tr("Отмена"), command=self.destroy
        ).pack(side="right")
        ttk.Button(
            buttons, text=tr("Сохранить"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

        footer = ttk.Frame(container)
        footer.grid(row=13, column=0, columnspan=5, sticky="we", pady=(8, 0))
        ttk.Label(
            footer, text=tr("* — обязательные поля"),
            style="Hint.TLabel",
        ).pack(side="left")
        self.lookup_status = ttk.Label(
            footer, text="", style="Hint.TLabel",
            wraplength=520, justify="left",
        )
        self.lookup_status.pack(side="right")

        family = getattr(self.master, "family", None) or "TkDefaultFont"
        self.worked = WorkedIndicator(
            callsign_cell, self.db, self.vars, self.palette,
            font=(family, 9),
        )
        self.worked.label.pack(fill="x", pady=(2, 0))

    def _rig_short(self) -> str:
        rig = self.rig
        if rig is not None and hasattr(rig, "short_name"):
            return rig.short_name
        return rig_short_name(getattr(rig, "profile", None))

    def fill_from_rig(self) -> None:
        """Подставляет частоту, диапазон и моду из подключённого трансивера."""
        rig = self.rig
        rig_name = self._rig_short()
        if rig is None or not rig.connected:
            messagebox.showinfo(
                rig_name,
                tr("Трансивер не подключён.\n") +
                tr("Подключите его через меню «Инструменты» → ") +
                f"{tr(KEYS[682])}{rig_name}».",
                parent=self,
            )
            return
        state = rig.current_state()
        if state is None or not state.frequency:
            messagebox.showwarning(
                rig_name,
                tr("Трансивер не вернул данные. Попробуйте ещё раз."),
                parent=self,
            )
            return

        found = {"freq": format_freq(state.freq_mhz)}
        if state.band:
            found["band"] = state.band
        if state.log_mode in MODES:
            found["mode"] = state.log_mode

        replace = [
            tr(FIELD_TITLES.get(key, key))
            for key, value in found.items()
            if self.vars[key].get().strip()
            and self.vars[key].get().strip().casefold() != value.casefold()
        ]
        replaced = False
        if replace and not messagebox.askyesno(
            f"{tr(KEYS[683])}{rig_name}",
            tr("Некоторые поля уже заполнены:\n")
            + ", ".join(replace)
            + f"{tr(KEYS[684])}{rig_name}?",
            parent=self,
        ):
            found = {
                key: value for key, value in found.items()
                if not self.vars[key].get().strip()
            }
        elif replace:
            replaced = True

        for key, value in found.items():
            self.vars[key].set(value)

        band = found.get("band")
        if band in BANDS:
            self._last_band_default = format_freq(BANDS[band][2])

        status = f"{tr(KEYS[677])}{rig_name}: {format_freq(state.freq_mhz)}{tr(KEYS[680])}{state.mode}"
        if state.s_meter is not None:
            status += f"{tr(KEYS[681])}{state.s_meter}"
        if state.log_mode not in MODES:
            status += tr(" · мода не распознана, выберите вручную")
        elif replace and not replaced:
            status += tr(" · непустые поля оставлены без изменений")
        self._set_lookup_status(status)

    def _on_band_change(self, _event=None) -> None:
        band = self.vars["band"].get()
        if band not in BANDS:
            return
        new_default = format_freq(BANDS[band][2])
        current = self.vars["freq"].get().strip().replace(",", ".")
        if not current or current == self._last_band_default:
            self.vars["freq"].set(new_default)
        self._last_band_default = new_default

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    # -- поиск по позывному ------------------------------------------------
    def _set_lookup_status(self, text: str, kind: str = "hint") -> None:
        try:
            self.lookup_status.configure(
                text=text,
                style="Error.TLabel" if kind == "error" else "Hint.TLabel",
            )
        except tk.TclError:
            pass

    def lookup_callsign(self) -> None:
        if self._lookup_queue is not None:
            return
        raw = self.vars["callsign"].get()
        callsign = re.sub(r"\s+", "", raw).upper()
        if not CALLSIGN_RE.fullmatch(callsign) or not re.search(r"[A-Z]", callsign):
            messagebox.showwarning(
                tr("Поиск позывного"),
                tr("Сначала введите корректный позывной, например R1ABC "
                "или R1ABC/P."),
                parent=self,
            )
            self.callsign_entry.focus_set()
            return

        self.vars["callsign"].set(callsign)
        self._lookup_queue = queue.Queue()
        self.lookup_button.configure(state="disabled", text=tr("Поиск…"))
        self._set_lookup_status(
            tr("Запрос к QRZ.RU / HamQTH / HamLog.online…")
        )
        thread = threading.Thread(
            target=self._lookup_worker, args=(callsign,), daemon=True
        )
        thread.start()
        self._lookup_job = self.after(100, self._poll_lookup)

    def _lookup_worker(self, callsign: str) -> None:
        try:
            result = self.callbook.lookup(callsign)
        except Exception as exc:  # noqa: BLE001 - текст показываем пользователю
            message = str(exc) or exc.__class__.__name__
            self._lookup_queue.put(("error", message))
        else:
            self._lookup_queue.put(("ok", result))

    def _poll_lookup(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if self._lookup_queue is None:
            return
        try:
            kind, payload = self._lookup_queue.get_nowait()
        except queue.Empty:
            self._lookup_job = self.after(100, self._poll_lookup)
            return

        self._lookup_job = None
        self._lookup_queue = None
        try:
            self.lookup_button.configure(state="normal", text=tr("Найти"))
        except tk.TclError:
            pass

        if kind == "error":
            self._set_lookup_status(str(payload), "error")
            return
        self._apply_lookup_result(payload)

    def _apply_lookup_result(self, result: LookupResult) -> None:
        found = result.fields()
        if not found:
            text = result.summary or tr("Данные не найдены.")
            self._set_lookup_status(text, "error" if result.notes else "hint")
            return

        replace = [
            tr(FIELD_TITLES.get(key, key))
            for key, value in found.items()
            if self.vars[key].get().strip()
            and self.vars[key].get().strip().casefold() != value.casefold()
        ]
        if replace:
            question = (
                tr("Некоторые поля уже заполнены:\n")
                + ", ".join(replace)
                + tr("\n\nЗаменить их найденными данными?")
            )
            if messagebox.askyesno(
                tr("Найденные данные"), question, parent=self
            ):
                fill = found
            else:
                fill = {
                    key: value for key, value in found.items()
                    if not self.vars[key].get().strip()
                }
        else:
            fill = found

        for key, value in fill.items():
            self.vars[key].set(value)

        status = result.summary or tr("Данные найдены.")
        if replace and fill is not found:
            status += tr(" · непустые поля оставлены без изменений")
        self._set_lookup_status(status)

    def destroy(self) -> None:
        for attr in ("_lookup_job", "_focus_job"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, attr, None)
        worked = getattr(self, "worked", None)
        if worked is not None:
            worked.destroy()
        super().destroy()

    def _on_qsl_sent_toggle(self) -> None:
        if self.vars["qsl_sent"].get() == "Y":
            if not self.vars["qsl_sent_date"].get().strip():
                self.vars["qsl_sent_date"].set(today_iso())
        else:
            self.vars["qsl_sent_date"].set("")

    def _on_qsl_recv_toggle(self) -> None:
        if self.vars["qsl_recv"].get() == "Y":
            if not self.vars["qsl_recv_date"].get().strip():
                self.vars["qsl_recv_date"].set(today_iso())
        else:
            self.vars["qsl_recv_date"].set("")

    def _save(self) -> None:
        data = {
            field: self.vars[field].get()
            for field in FIELDS if field in self.vars
        }
        data["comment"] = self.comment_text.get("1.0", "end-1c")
        # Одно время связи: если поле пустое, берём текущее UTC.
        if not data.get("time_on", "").strip():
            data["time_on"] = current_time_hm()
        data["time_off"] = ""
        # Поле «Мощность» убрано из интерфейса, но значение в базе сохраняем.
        data["power"] = self._power
        try:
            qso = normalize_qso(data)
        except ValueError as exc:
            messagebox.showerror(
                tr("Проверка данных"), str(exc), parent=self
            )
            return

        similar = self.db.find_similar(
            qso["callsign"], qso["qso_date"], qso["band"], qso["mode"],
            exclude_id=self.qso_id,
        )
        if similar:
            other = similar[0]
            question = (
                tr("Похожее QSO уже есть в журнале:\n\n") +
                f"{other.get('qso_date', '')} {other.get('time_on', '')} UTC · "
                f"{other.get('callsign', '')} · {other.get('band', '')} · "
                f"{other.get('mode', '')}{tr(KEYS[678])}"
            )
            if not messagebox.askyesno(
                tr("Возможный дубликат"), question, parent=self
            ):
                return

        if self.qso_id is None:
            self.saved_id = self.db.add(qso)
        else:
            self.db.update(self.qso_id, qso)
            self.saved_id = self.qso_id
        self.destroy()


class StationDialog(tk.Toplevel):
    """Профиль моей станции: позывной, QTH, локатор, мощность, аппаратура."""

    FIELDS = (
        ("my_callsign", "Позывной:", 20),
        ("my_qth", "QTH:", 30),
        ("my_grid", "QTH-локатор:", 16),
        ("my_power", "Мощность:", 16),
        ("my_rig", "Аппаратура:", 30),
    )

    def __init__(self, master: tk.Misc, settings: LookupSettings) -> None:
        super().__init__(master)
        self.saved = False
        self.settings = settings
        self._dark = bool(
            getattr(master.winfo_toplevel(), "dark_theme", True)
        )
        self.vars: dict[str, tk.StringVar] = {}

        self.title(tr("Моя станция"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Return>", lambda _event: self._save())

        self.update_idletasks()
        self._center(master)
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.entry.focus_set()

    def _build(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)

        frame = ttk.Labelframe(
            container, text=tr(" Моя станция "), padding=(10, 8)
        )
        frame.pack(fill="x")
        frame.columnconfigure(1, weight=1)

        for row, (name, label, width) in enumerate(self.FIELDS):
            ttk.Label(frame, text=tr(label)).grid(
                row=row, column=0, sticky="e", padx=(0, 6), pady=3
            )
            var = tk.StringVar(value=getattr(self.settings, name))
            self.vars[name] = var
            entry = ttk.Entry(frame, textvariable=var, width=width)
            entry.grid(row=row, column=1, sticky="we", pady=3)
            if name == "my_callsign":
                self.entry = entry

        ttk.Label(
            frame,
            text=(
                tr("Позывной подставляется в новые QSO. "
                "Локатор нужен для расчёта расстояния и азимута "
                "до корреспондента.")
            ),
            style="Hint.TLabel",
            wraplength=400,
            justify="left",
        ).grid(
            row=len(self.FIELDS), column=0, columnspan=2,
            sticky="w", pady=(6, 0),
        )

        buttons = ttk.Frame(container)
        buttons.pack(fill="x", pady=(12, 0))
        ttk.Button(
            buttons, text=tr("Отмена"), command=self.destroy
        ).pack(side="right")
        ttk.Button(
            buttons, text=tr("Сохранить"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _save(self) -> None:
        values = {
            name: var.get().strip() for name, var in self.vars.items()
        }
        callsign = values["my_callsign"].upper()
        if callsign and (
            not CALLSIGN_RE.fullmatch(callsign)
            or not re.search(r"[A-Z]", callsign)
        ):
            messagebox.showerror(
                tr("Моя станция"),
                tr("Позывной должен быть в формате R1ABC или R1ABC/P."),
                parent=self,
            )
            return
        values["my_callsign"] = callsign

        grid = values["my_grid"].upper()
        if grid and not GRID_RE.match(grid):
            messagebox.showerror(
                tr("Моя станция"),
                tr("Локатор должен быть в формате KO85 или KO85AB."),
                parent=self,
            )
            return
        values["my_grid"] = grid

        for name, value in values.items():
            setattr(self.settings, name, value)
        try:
            self.settings.save()
        except OSError as exc:
            messagebox.showerror(
                tr("Моя станция"),
                f"{tr(KEYS[687])}{exc}",
                parent=self,
            )
            return
        self.saved = True
        self.destroy()


class UpdateSettingsDialog(tk.Toplevel):
    """Настройки проверки обновлений через публичную папку."""

    def __init__(self, master: tk.Misc, settings: LookupSettings) -> None:
        super().__init__(master)
        self.saved = False
        self.settings = settings
        self._dark = bool(
            getattr(master.winfo_toplevel(), "dark_theme", True)
        )
        self.url_var = tk.StringVar(
            value=settings.update_url or DEFAULT_UPDATE_URL
        )
        self.auto_var = tk.BooleanVar(value=settings.update_auto_check)

        self.title(tr("Настройки обновлений"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Return>", lambda _event: self._save())

        self.update_idletasks()
        self._center(master)
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.entry.focus_set()

    def _build(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)

        frame = ttk.Labelframe(
            container, text=tr(" Обновления "), padding=(10, 8)
        )
        frame.pack(fill="x")
        frame.columnconfigure(0, weight=1)

        ttk.Label(
            frame, text=tr("Публичная ссылка на папку Яндекс.Диска:")
        ).grid(row=0, column=0, sticky="w")
        self.entry = ttk.Entry(
            frame, textvariable=self.url_var, width=60
        )
        self.entry.grid(row=1, column=0, sticky="we", pady=(4, 6))

        ttk.Label(
            frame,
            text=(
                tr("Откройте папку на Яндекс.Диске → «Поделиться» → "
                "«Скопировать ссылку». Нужна ссылка вида\n"
                "https://disk.yandex.ru/d/…\n"
                "В папке должны лежать version.json и EXE журнала.")
            ),
            style="Hint.TLabel",
            wraplength=470,
            justify="left",
        ).grid(row=2, column=0, sticky="w", pady=(0, 8))

        ttk.Checkbutton(
            frame, text=tr("Проверять обновления при запуске"),
            variable=self.auto_var,
        ).grid(row=3, column=0, sticky="w")

        buttons = ttk.Frame(container)
        buttons.pack(fill="x", pady=(12, 0))
        ttk.Button(
            buttons, text=tr("Отмена"), command=self.destroy
        ).pack(side="right")
        ttk.Button(
            buttons, text=tr("Сохранить"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _save(self) -> None:
        raw = self.url_var.get().strip()
        try:
            url = validate_update_url(raw) if raw else ""
        except ValueError as exc:
            messagebox.showerror(tr("Обновления"), str(exc), parent=self)
            return
        self.settings.update_url = url
        self.settings.update_auto_check = bool(self.auto_var.get())
        try:
            self.settings.save()
        except OSError as exc:
            messagebox.showerror(
                tr("Обновления"),
                f"{tr(KEYS[687])}{exc}",
                parent=self,
            )
            return
        self.saved = True
        self.destroy()


class StationProfilesDialog(tk.Toplevel):
    """Управление несколькими профилями своей станции."""

    def __init__(
        self, master: tk.Misc, settings: "LookupSettings",
        on_change=None,
    ) -> None:
        super().__init__(master)
        self.settings = settings
        self.on_change = on_change or (lambda: None)
        self.profiles: list[dict[str, str]] = []
        self.title(tr("Профили станции"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self._reload()
        self.update_idletasks()
        apply_title_bar_theme(
            self, bool(getattr(master.winfo_toplevel(), "dark_theme", True))
        )
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())

    def _build(self) -> None:
        box = ttk.Frame(self, padding=14)
        box.pack(fill="both", expand=True)
        frame = ttk.Labelframe(box, text=tr(" Профили "), padding=(8, 6))
        frame.pack(side="left", fill="both")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.listbox = tk.Listbox(frame, height=9, width=38)
        self.listbox.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(
            frame, orient="vertical", command=self.listbox.yview
        )
        scroll.grid(row=0, column=1, sticky="ns")
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.bind("<Double-1>", lambda _event: self._edit())
        self.listbox.bind("<Delete>", lambda _event: self._delete())

        actions = ttk.Frame(box)
        actions.pack(side="left", fill="y", padx=(10, 0))
        ttk.Button(
            actions, text=tr("Активировать"), command=self._activate, width=18
        ).pack(pady=(0, 6))
        ttk.Button(
            actions, text=tr("Изменить…"), command=self._edit, width=18
        ).pack(pady=(0, 6))
        ttk.Button(
            actions, text=tr("Добавить из текущего"), command=self._add, width=18
        ).pack(pady=(0, 6))
        ttk.Button(
            actions, text=tr("Удалить"), command=self._delete, width=18
        ).pack(pady=(0, 6))
        ttk.Button(actions, text=tr("Закрыть"), command=self.destroy, width=18).pack()

        self.hint_var = tk.StringVar(value="")
        ttk.Label(
            box,
            textvariable=self.hint_var,
            style="Hint.TLabel",
            wraplength=300,
            justify="left",
        ).pack(side="bottom", pady=(10, 0))

    def _reload(self) -> None:
        self.profiles = load_profiles(self.settings)
        self.listbox.delete(0, "end")
        active = (self.settings.active_profile or "").upper()
        for profile in self.profiles:
            label = profile["my_callsign"] or tr("(без позывного)")
            if profile["my_qth"]:
                label += f" — {profile['my_qth']}"
            self.listbox.insert("end", label)
            if profile["my_callsign"].upper() == active:
                self.listbox.selection_set("end")
                self.listbox.see("end")
        if not self.listbox.curselection() and self.profiles:
            self.listbox.selection_set(0)
        self.hint_var.set(
            tr("Профилей нет — нажмите «Добавить из текущего».")
            if not self.profiles
            else (
                tr("Активный профиль подставляет свой позывной в новые QSO "
                "и используется при отправке в HamLog.online. "
                "Delete в списке удаляет выбранный профиль.")
            )
        )

    def _selected(self) -> dict[str, str] | None:
        selection = self.listbox.curselection()
        if not selection:
            return None
        index = selection[0]
        return self.profiles[index] if index < len(self.profiles) else None

    def _commit(self, profiles, active: str) -> None:
        save_profiles(self.settings, profiles, active)
        self._reload()
        self.on_change()

    def _activate(self) -> None:
        profile = self._selected()
        if not profile:
            return
        self._commit(self.profiles, profile["my_callsign"])

    def _edit(self) -> None:
        profile = self._selected()
        if not profile:
            return
        apply_profile(self.settings, profile["my_callsign"])
        dialog = StationDialog(self, self.settings)
        self.wait_window(dialog)
        if not dialog.saved:
            return
        sync_active_profile(self.settings)
        self.settings.save()
        self._reload()
        self.on_change()

    def _add(self) -> None:
        snapshot = profile_from_settings(self.settings)
        if not snapshot["my_callsign"].strip():
            messagebox.showinfo(
                tr("Профили"), tr("Сначала укажите позывной в «Моя станция».")
            )
            return
        profiles = load_profiles(self.settings)
        profiles.append(snapshot)
        self._commit(profiles, snapshot["my_callsign"])

    def _delete(self) -> None:
        profile = self._selected()
        if not profile:
            return
        label = profile["my_callsign"] or tr("(без позывного)")
        if not messagebox.askyesno(
            tr("Профили"), f"{tr(KEYS[721])}{label}?", parent=self
        ):
            return
        profiles = [p for p in self.profiles if p is not profile]
        active = self.settings.active_profile or ""
        if profiles:
            if active.upper() == profile["my_callsign"].upper():
                active = profiles[0]["my_callsign"]
        else:
            active = ""
        self._commit(profiles, active)


class LookupSettingsDialog(tk.Toplevel):
    """Настройки источников данных для поиска позывного."""

    def __init__(self, master: tk.Misc, settings: LookupSettings) -> None:
        super().__init__(master)
        self.saved = False
        self.settings = settings
        self._dark = bool(getattr(master.winfo_toplevel(), "dark_theme", True))
        self.vars: dict[str, tk.StringVar] = {}
        self.bools: dict[str, tk.BooleanVar] = {}

        self.title(tr("Настройки поиска позывных"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Control-Return>", lambda _event: self._save())

        self.update_idletasks()
        self._center(master)
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _build(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)

        def add_entry(
            parent: ttk.Labelframe,
            row: int,
            label: str,
            name: str,
            value: str,
            show: str = "",
        ) -> ttk.Entry:
            ttk.Label(parent, text=label).grid(
                row=row, column=0, sticky="e", padx=(0, 6), pady=3
            )
            var = tk.StringVar(value=value)
            self.vars[name] = var
            entry = ttk.Entry(
                parent, textvariable=var, width=42, show=show
            )
            entry.grid(row=row, column=1, sticky="we", pady=3)
            return entry

        qrz = ttk.Labelframe(
            container, text=" QRZ.RU XML API ", padding=(10, 8)
        )
        qrz.pack(fill="x")
        qrz.columnconfigure(1, weight=1)
        add_entry(qrz, 0, tr("Логин:"), "qrz_user", self.settings.qrz_user)
        add_entry(
            qrz, 1, tr("Пароль:"), "qrz_password",
            self.settings.qrz_password, show="*",
        )
        add_entry(qrz, 2, "Agent:", "qrz_agent", self.settings.qrz_agent)
        self.bools["qrz_public_fallback"] = tk.BooleanVar(
            value=self.settings.qrz_public_fallback
        )
        ttk.Checkbutton(
            qrz,
            text=tr("Если API недоступен, читать открытую страницу qrz.ru"),
            variable=self.bools["qrz_public_fallback"],
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(
            qrz,
            text=(
                tr("Доступ к XML API выдаётся бесплатно в личном кабинете "
                "QRZ.RU: «Личные данные» → «XML API».")
            ),
            style="Hint.TLabel",
            wraplength=520,
            justify="left",
        ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))

        hamqth = ttk.Labelframe(
            container, text=tr(" HamQTH (необязательно) "), padding=(10, 8)
        )
        hamqth.pack(fill="x", pady=(10, 0))
        hamqth.columnconfigure(1, weight=1)
        add_entry(
            hamqth, 0, tr("Позывной:"), "hamqth_user", self.settings.hamqth_user
        )
        add_entry(
            hamqth, 1, tr("Пароль:"), "hamqth_password",
            self.settings.hamqth_password, show="*",
        )
        ttk.Label(
            hamqth,
            text=(
                tr("Бесплатная регистрация на hamqth.com. HamQTH обычно "
                "содержит QTH-локатор, которого нет в QRZ.RU.")
            ),
            style="Hint.TLabel",
            wraplength=520,
            justify="left",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

        hamlog = ttk.Labelframe(
            container, text=" HamLog.online ", padding=(10, 8)
        )
        hamlog.pack(fill="x", pady=(10, 0))
        hamlog.columnconfigure(1, weight=1)
        self.bools["hamlog_enabled"] = tk.BooleanVar(
            value=self.settings.hamlog_enabled
        )
        ttk.Checkbutton(
            hamlog,
            text=tr("Проверять позывной на HamLog.online"),
            variable=self.bools["hamlog_enabled"],
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        add_entry(
            hamlog, 1, tr("API-ключ:"), "hamlog_api_key",
            self.settings.hamlog_api_key, show="*",
        )
        ttk.Label(
            hamlog,
            text=(
                tr("Ключ нужен для отправки QSO (Файл → Отправить в HamLog.online). "
                "Сначала войдите на hamlog.online через WWPass, затем откройте "
                "страницу агента. Ключ приходит ссылкой "
                "hamlogagent://setapikey?apikey=… — вставьте сюда всю ссылку "
                "или только значение apikey. Проверка позывного работает без ключа.")
            ),
            style="Hint.TLabel",
            wraplength=520,
            justify="left",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        key_buttons = ttk.Frame(hamlog)
        key_buttons.grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Button(
            key_buttons, text=tr("Получить ключ…"), command=self._open_hamlog_key
        ).pack(side="left")
        ttk.Button(
            key_buttons, text=tr("Проверить ключ"), command=self._check_hamlog_key
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            key_buttons, text=tr("Взять ключ из агента"),
            command=self._take_key_from_agent,
        ).pack(side="left", padx=(6, 0))

        ttk.Label(
            container,
            text=(
                tr("Пароли хранятся в открытом виде в локальном файле:\n") +
                f"{default_config_path()}"
            ),
            style="Hint.TLabel",
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        buttons = ttk.Frame(container)
        buttons.pack(fill="x", pady=(12, 0))
        ttk.Button(
            buttons, text=tr("Отмена"), command=self.destroy
        ).pack(side="right")
        ttk.Button(
            buttons, text=tr("Сохранить"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _open_hamlog_key(self) -> None:
        webbrowser.open(HAMLOG_AUTH_URL)

    def _take_key_from_agent(self) -> None:
        key = read_hamlog_agent_key()
        if not key:
            messagebox.showinfo(
                "HAMLOG Agent",
                tr("Ключ агента не найден. Нажмите «Открыть приложение» в окне "
                "браузера, чтобы агент получил ключ, и повторите."),
                parent=self,
            )
            return
        self.vars["hamlog_api_key"].set(key)
        messagebox.showinfo(
            "HAMLOG Agent", tr("Ключ скопирован из агента."), parent=self
        )

    def _check_hamlog_key(self) -> None:
        key = normalize_hamlog_key(self.vars["hamlog_api_key"].get())
        if not key:
            messagebox.showinfo(
                "HamLog.online", tr("Введите API-ключ."), parent=self
            )
            return
        try:
            result = hamlog_key_status(key)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("HamLog.online", str(exc), parent=self)
            return
        details = json.dumps(result, ensure_ascii=False, indent=2)
        messagebox.showinfo(
            "HamLog.online", f"{tr(KEYS[741])}{details}", parent=self
        )

    def _save(self) -> None:
        qrz_user = self.vars["qrz_user"].get().strip()
        qrz_password = self.vars["qrz_password"].get()
        hamqth_user = self.vars["hamqth_user"].get().strip().upper()
        hamqth_password = self.vars["hamqth_password"].get()

        if bool(qrz_user) != bool(qrz_password):
            messagebox.showerror(
                tr("Настройки поиска"),
                tr("Для QRZ.RU укажите и логин, и пароль XML API "
                "(или оставьте оба поля пустыми)."),
                parent=self,
            )
            return
        if bool(hamqth_user) != bool(hamqth_password):
            messagebox.showerror(
                tr("Настройки поиска"),
                tr("Для HamQTH укажите и позывной, и пароль "
                "(или оставьте оба поля пустыми)."),
                parent=self,
            )
            return

        agent = (
            self.vars["qrz_agent"].get().strip()
            or f"{APP_ID} {APP_VERSION}"
        )
        new_settings = LookupSettings(**asdict(self.settings))
        new_settings.qrz_user = qrz_user
        new_settings.qrz_password = qrz_password
        new_settings.qrz_agent = agent
        new_settings.qrz_public_fallback = bool(
            self.bools["qrz_public_fallback"].get()
        )
        new_settings.hamqth_user = hamqth_user
        new_settings.hamqth_password = hamqth_password
        new_settings.hamlog_enabled = bool(
            self.bools["hamlog_enabled"].get()
        )
        new_settings.hamlog_api_key = normalize_hamlog_key(
            self.vars["hamlog_api_key"].get()
        )
        try:
            new_settings.save()
        except OSError as exc:
            messagebox.showerror(
                tr("Настройки поиска"),
                f"{tr(KEYS[687])}{exc}",
                parent=self,
            )
            return
        self.settings = new_settings
        self.saved = True
        self.destroy()


class G90SettingsDialog(tk.Toplevel):
    """Настройки подключения к трансиверу по CAT (Xiegu, Yaesu, uSDX)."""

    BAUDS = [115200, 38400, 19200, 9600, 4800, 2400, 1200, 300]
    AUTO = "Авто (определить)"
    RIG_MODELS = list(ALL_RIG_PROFILES.keys())

    def __init__(self, master: tk.Misc, settings: LookupSettings) -> None:
        super().__init__(master)
        self.saved = False
        self.settings = settings
        self._dark = bool(getattr(master.winfo_toplevel(), "dark_theme", True))
        self._queue: queue.Queue = queue.Queue()
        self._job: str | None = None
        self._busy = False

        ports = CivRig.available_ports()
        current_port = settings.g90_port or settings.rig_port or ""
        if current_port and current_port not in ports:
            ports.insert(0, current_port)

        rig_model = self._model_key(settings.rig_model or "g90")

        self.rig_model_var = tk.StringVar(
            value=ALL_RIG_PROFILES[rig_model].name
        )
        self.port_var = tk.StringVar(value=current_port or tr(self.AUTO))
        profile = ALL_RIG_PROFILES[rig_model]
        default_baud = settings.g90_baud or settings.rig_baud or profile.default_baud
        self.baud_var = tk.StringVar(value=str(default_baud))
        self.autoconnect_var = tk.BooleanVar(
            value=bool(settings.g90_autoconnect or settings.rig_autoconnect)
        )
        self._port_values = [tr(self.AUTO)] + ports

        self.title(tr("Настройки трансивера (CAT)"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Control-Return>", lambda _event: self._save())

        self.update_idletasks()
        self._center(master)
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _build(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)

        rig = ttk.Labelframe(
            container, text=tr(" CAT-трансивер "), padding=(10, 8)
        )
        rig.pack(fill="x", padx=4, pady=4)
        rig.columnconfigure(1, weight=1)

        # Модель трансивера
        model_values = [ALL_RIG_PROFILES[m].name for m in self.RIG_MODELS]
        ttk.Label(rig, text=tr("Модель:")).grid(
            row=0, column=0, sticky="e", padx=(0, 6), pady=3
        )
        self.model_combo = ttk.Combobox(
            rig, textvariable=self.rig_model_var,
            values=model_values,
            state="readonly", width=24,
        )
        self.model_combo.grid(row=0, column=1, sticky="we", pady=3)
        self.model_combo.bind("<<ComboboxSelected>>", self._on_model_change)

        ttk.Label(rig, text=tr("COM-порт:")).grid(
            row=1, column=0, sticky="e", padx=(0, 6), pady=3
        )
        ttk.Combobox(
            rig, textvariable=self.port_var, values=self._port_values,
            state="readonly", width=24,
        ).grid(row=1, column=1, sticky="we", pady=3)

        ttk.Label(rig, text=tr("Скорость:")).grid(
            row=2, column=0, sticky="e", padx=(0, 6), pady=3
        )
        self.baud_combo = ttk.Combobox(
            rig, textvariable=self.baud_var,
            values=[str(baud) for baud in self.BAUDS],
            state="readonly", width=12,
        )
        self.baud_combo.grid(row=2, column=1, sticky="w", pady=3)
        self._update_bauds()

        ttk.Checkbutton(
            rig,
            text=tr("Подключаться при запуске программы"),
            variable=self.autoconnect_var,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        buttons = ttk.Frame(rig)
        buttons.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.detect_button = ttk.Button(
            buttons, text=tr("Определить порт"),
            command=lambda: self._start_worker("detect"),
        )
        self.detect_button.pack(side="left")
        self.test_button = ttk.Button(
            buttons, text=tr("Проверить связь"),
            command=lambda: self._start_worker("test"),
        )
        self.test_button.pack(side="left", padx=(6, 0))

        self.status_label = ttk.Label(
            rig, text="", style="Hint.TLabel",
            wraplength=520, justify="left",
        )
        self.status_label.grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(6, 0)
        )

        self.help_label = ttk.Label(
            container, text=self._help_text(),
            style="Hint.TLabel",
            wraplength=520,
            justify="left",
        )
        self.help_label.pack(anchor="w", pady=(10, 0))

        ttk.Label(
            container,
            text=f"{tr(KEYS[742])}{default_config_path()}",
            style="Hint.TLabel",
            justify="left",
        ).pack(anchor="w", pady=(6, 0))

        footer = ttk.Frame(container)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Button(
            footer, text=tr("Отмена"), command=self.destroy
        ).pack(side="right")
        ttk.Button(
            footer, text=tr("Сохранить"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

    # -- модель / скорость -------------------------------------------------
    @staticmethod
    def _model_key(value: str | None) -> str:
        """Приводит ключ или отображаемое имя модели к ключу ALL_RIG_PROFILES."""
        value = (value or "").strip()
        if value in ALL_RIG_PROFILES:
            return value
        for key, profile in ALL_RIG_PROFILES.items():
            if profile.name == value:
                return key
        return "g90"

    def _profile(self) -> RigProfile:
        return ALL_RIG_PROFILES[
            self._model_key(self.rig_model_var.get())
        ]  # type: ignore[return-value]

    def _help_text(self) -> str:
        profile = self._profile()
        cable = getattr(profile, "cable_hint", tr("кабель CAT (USB-COM)"))
        note = getattr(profile, "note", "")
        text = (
            f"{tr(KEYS[743])}{profile.name}{tr(KEYS[744])}"
            f"{tr(KEYS[745])}{cable}{tr(KEYS[746])}{profile.default_baud}{tr(KEYS[747])}"
        )
        if note:
            text += f"\n{note}"
        return text + (
            tr("\nБез pyserial подключение недоступно: pip install pyserial")
        )

    def _on_model_change(self, *_args) -> None:
        profile = self._profile()
        self.baud_var.set(str(profile.default_baud))
        self._update_bauds()
        try:
            self.help_label.configure(text=self._help_text())
        except (AttributeError, tk.TclError):
            pass
        self._set_status(
            f"{profile.name}{tr(KEYS[748])}{profile.default_baud}{tr(KEYS[749])}"
        )

    def _update_bauds(self) -> None:
        profile = self._profile()
        available = [
            baud for baud in self.BAUDS
            if profile.baud_min <= baud <= profile.baud_max
        ]
        if not available:
            available = [profile.default_baud]
        self.baud_combo.configure(values=[str(baud) for baud in available])
        if self._selected_baud() not in available:
            self.baud_var.set(str(profile.default_baud))

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _selected_port(self) -> str:
        value = self.port_var.get().strip()
        canon = tr_reverse(value)
        return "" if canon in ("", self.AUTO) else canon

    def _selected_baud(self) -> int:
        try:
            return int(self.baud_var.get())
        except (TypeError, ValueError):
            return 19200

    def _set_status(self, text: str, error: bool = False) -> None:
        try:
            self.status_label.configure(
                text=text,
                style="Error.TLabel" if error else "Hint.TLabel",
            )
        except tk.TclError:
            pass

    def _start_worker(self, kind: str) -> None:
        if self._busy:
            return
        self._busy = True
        try:
            self.detect_button.configure(state="disabled")
            self.test_button.configure(state="disabled")
        except tk.TclError:
            pass
        threading.Thread(
            target=self._worker,
            args=(kind, self._selected_port(), self._selected_baud()),
            daemon=True,
        ).start()

    def _worker(self, kind: str, port: str, baud: int) -> None:
        try:
            if serial is None:
                raise G90Error(
                    tr("нужен пакет pyserial:\n  pip install pyserial")
                )
            profile = self._profile()
            if kind == "detect":
                found = detect_rig_port(profile, baud)
                if not found:
                    raise G90Error(
                        f"{profile.name}{tr(KEYS[750])}"
                        + tr("Проверьте питание и кабель CAT.")
                    )
                port = found
                self._queue.put(("port", port))
                return
            client = create_rig(port, profile, baud=baud)
            client.open()
            try:
                state = client.read_state()
            finally:
                client.close()
        except Exception as exc:  # noqa: BLE001 - текст показываем пользователю
            self._queue.put(("error", str(exc) or exc.__class__.__name__))
        else:
            self._queue.put(("ok", state))

    def _poll(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            kind, payload = self._queue.get_nowait()
        except queue.Empty:
            self._job = self.after(100, self._poll)
            return

        self._job = None
        self._busy = False
        try:
            self.detect_button.configure(state="normal")
            self.test_button.configure(state="normal")
        except tk.TclError:
            pass

        if kind == "error":
            self._set_status(str(payload), error=True)
            return
        if kind == "port":
            self.port_var.set(str(payload))
            if str(payload) not in self._port_values:
                self._port_values.append(str(payload))
            self._set_status(f"{tr(KEYS[751])}{payload}{tr(KEYS[752])}")
            self._start_worker("test")
            return

        state = payload
        text = (
            f"{tr(KEYS[753])}{format_freq(state.freq_mhz)}{tr(KEYS[680])}"
            f"{state.mode}"
        )
        if state.s_meter is not None:
            text += f"{tr(KEYS[681])}{state.s_meter}"
        self._set_status(text)

    def _save(self) -> None:
        new_settings = LookupSettings(**asdict(self.settings))
        port = self._selected_port()
        baud = self._selected_baud()
        auto = bool(self.autoconnect_var.get())
        rig_model = self._model_key(self.rig_model_var.get())

        new_settings.rig_model = rig_model
        new_settings.rig_port = port
        new_settings.rig_baud = baud
        new_settings.rig_autoconnect = auto

        # Совместимость со старыми полями g90_*
        new_settings.g90_port = port
        new_settings.g90_baud = baud
        new_settings.g90_autoconnect = auto

        try:
            new_settings.save()
        except OSError as exc:
            messagebox.showerror(
                tr("Настройки трансивера"),
                f"{tr(KEYS[687])}{exc}",
                parent=self,
            )
            return
        self.settings = new_settings
        self.saved = True
        self.destroy()

    def destroy(self) -> None:
        job = getattr(self, "_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
            self._job = None
        super().destroy()


class JTDXSettingsDialog(tk.Toplevel):
    """Настройки JTDX."""

    def __init__(self, master: tk.Misc, settings: LookupSettings) -> None:
        super().__init__(master)
        self.saved = False
        self.settings = settings
        self._dark = bool(getattr(master.winfo_toplevel(), "dark_theme", True))
        self.adif_var = tk.StringVar(value=settings.jtdx_adif_path)
        self.autosave_var = tk.BooleanVar(value=settings.jtdx_autosave)

        self.title(tr("Настройки JTDX"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Control-Return>", lambda _event: self._save())

        self.update_idletasks()
        self._center(master)
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _build(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)

        jtdx = ttk.Labelframe(
            container, text=" JTDX ", padding=(10, 8)
        )
        jtdx.pack(fill="x")
        jtdx.columnconfigure(1, weight=1)

        ttk.Label(jtdx, text=tr("ADIF файл:")).grid(
            row=0, column=0, sticky="e", padx=(0, 6), pady=3
        )
        ttk.Entry(
            jtdx, textvariable=self.adif_var, width=50
        ).grid(row=0, column=1, sticky="we", pady=3)

        ttk.Button(
            jtdx, text=tr("Обзор…"), command=self._browse_adif
        ).grid(row=0, column=2, padx=(6, 0), pady=3)

        ttk.Checkbutton(
            jtdx,
            text=tr("Автоматически импортировать при запуске"),
            variable=self.autosave_var,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

        ttk.Label(
            container,
            text=(
                tr("Путь к ADIF файлу JTDX:\n"
                "Обычно: %USERPROFILE%\\JTDX\\Logs\\\\*.adi\n\n"
                "Откройте JTDX → Настройки → Журнал → ADIF файл\n"
                "или укажите полный путь к последнему .adi файлу.")
            ),
            style="Hint.TLabel",
            wraplength=450,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        footer = ttk.Frame(container)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Button(
            footer, text=tr("Отмена"), command=self.destroy
        ).pack(side="right")
        ttk.Button(
            footer, text=tr("Сохранить"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

    def _browse_adif(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title=tr("Выберите ADIF файл JTDX"),
            filetypes=[("ADIF", "*.adi"), (tr("Все файлы"), "*.*")],
            initialdir=str(Path.home()),
        )
        if path:
            self.adif_var.set(path)

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _save(self) -> None:
        self.settings.jtdx_adif_path = self.adif_var.get().strip()
        self.settings.jtdx_autosave = self.autosave_var.get()
        self.settings.save()
        self.saved = True
        self.destroy()


class UdpSettingsDialog(tk.Toplevel):
    """Настройки приёма QSO по UDP от WSJT-X / JTDX."""

    def __init__(self, master: tk.Misc, settings: LookupSettings) -> None:
        super().__init__(master)
        self.saved = False
        self.settings = settings
        self._dark = bool(getattr(master.winfo_toplevel(), "dark_theme", True))
        self.enabled_var = tk.BooleanVar(value=settings.udp_enabled)
        self.host_var = tk.StringVar(
            value=settings.udp_host or "127.0.0.1"
        )
        self.port_var = tk.StringVar(value=str(settings.udp_port or 2237))
        self.autosave_var = tk.BooleanVar(value=settings.udp_autosave)

        self.title(tr("Настройки UDP (WSJT-X / JTDX)"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Control-Return>", lambda _event: self._save())

        self.update_idletasks()
        self._center(master)
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _build(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)

        ttk.Checkbutton(
            container,
            text=tr("Слушать WSJT-X / JTDX по UDP"),
            variable=self.enabled_var,
        ).pack(anchor="w")

        box = ttk.Labelframe(container, text=tr(" UDP-сервер "), padding=(10, 8))
        box.pack(fill="x", pady=(10, 0))
        box.columnconfigure(1, weight=1)

        ttk.Label(box, text=tr("Адрес:")).grid(
            row=0, column=0, sticky="e", padx=(0, 6), pady=3
        )
        ttk.Entry(box, textvariable=self.host_var, width=20).grid(
            row=0, column=1, sticky="we", pady=3
        )
        ttk.Label(box, text=tr("Порт:")).grid(
            row=1, column=0, sticky="e", padx=(0, 6), pady=3
        )
        ttk.Entry(box, textvariable=self.port_var, width=10).grid(
            row=1, column=1, sticky="w", pady=3
        )
        ttk.Checkbutton(
            box,
            text=tr("Добавлять QSO в журнал после Log QSO"),
            variable=self.autosave_var,
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))

        ttk.Label(
            container,
            text=(
                tr("В WSJT-X: Настройки → Дополнительно → UDP Server;\n"
                "в JTDX: Настройки → Дополнительно → UDP.\n"
                "Адрес 127.0.0.1 и порт 2237 — значения по умолчанию.\n"
                "Декод подставляет позывной и локатор в форму QSO,\n"
                "а «Log QSO» сохраняет связь с проверкой дубликатов.")
            ),
            style="Hint.TLabel",
            wraplength=450,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        footer = ttk.Frame(container)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Button(
            footer, text=tr("Отмена"), command=self.destroy
        ).pack(side="right")
        ttk.Button(
            footer, text=tr("Сохранить"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _save(self) -> None:
        host = self.host_var.get().strip() or "127.0.0.1"
        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            messagebox.showerror(
                tr("Настройки UDP"), tr("Порт должен быть числом."), parent=self
            )
            return
        if not 1 <= port <= 65535:
            messagebox.showerror(
                tr("Настройки UDP"), tr("Порт должен быть от 1 до 65535."), parent=self
            )
            return
        self.settings.udp_enabled = self.enabled_var.get()
        self.settings.udp_host = host
        self.settings.udp_port = port
        self.settings.udp_autosave = self.autosave_var.get()
        self.settings.save()
        self.saved = True
        self.destroy()


class ClusterSettingsDialog(tk.Toplevel):
    """Настройки подключения к DX-кластеру по telnet."""

    def __init__(self, master: tk.Misc, settings: LookupSettings) -> None:
        super().__init__(master)
        self.saved = False
        self.settings = settings
        self._dark = bool(getattr(master.winfo_toplevel(), "dark_theme", True))
        self.enabled_var = tk.BooleanVar(value=settings.cluster_enabled)
        self.host_var = tk.StringVar(
            value=settings.cluster_host or CLUSTER_DEFAULT_HOST
        )
        self.port_var = tk.StringVar(
            value=str(settings.cluster_port or CLUSTER_DEFAULT_PORT)
        )
        self.user_var = tk.StringVar(value=settings.cluster_user)

        self.title(tr("Настройки DX-кластера"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Control-Return>", lambda _event: self._save())

        self.update_idletasks()
        self._center(master)
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _build(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)

        ttk.Checkbutton(
            container,
            text=tr("Подключаться к DX-кластеру при запуске"),
            variable=self.enabled_var,
        ).pack(anchor="w")

        box = ttk.Labelframe(container, text=tr(" Узел telnet "), padding=(10, 8))
        box.pack(fill="x", pady=(10, 0))
        box.columnconfigure(1, weight=1)

        ttk.Label(box, text=tr("Сервер:")).grid(
            row=0, column=0, sticky="e", padx=(0, 6), pady=3
        )
        ttk.Entry(box, textvariable=self.host_var, width=28).grid(
            row=0, column=1, sticky="we", pady=3
        )
        ttk.Label(box, text=tr("Порт:")).grid(
            row=1, column=0, sticky="e", padx=(0, 6), pady=3
        )
        ttk.Entry(box, textvariable=self.port_var, width=10).grid(
            row=1, column=1, sticky="w", pady=3
        )
        ttk.Label(box, text=tr("Ваш позывной:")).grid(
            row=2, column=0, sticky="e", padx=(0, 6), pady=3
        )
        ttk.Entry(box, textvariable=self.user_var, width=20).grid(
            row=2, column=1, sticky="w", pady=3
        )

        ttk.Label(
            container,
            text=(
                tr("Популярные узлы: dxc.w1nr.net:23, cluster.ham-radio.ch:23.\n"
                "Нужен интернет. Споты обновляются в фоне, буфер — последние\n"
                "200 спотов за 30 минут. Позывной отправляется по запросу\n"
                "«login:». Если поле пустое, используется позывной активного\n"
                "профиля станции, а при его отсутствии — запрос при включении.")
            ),
            style="Hint.TLabel",
            wraplength=450,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        footer = ttk.Frame(container)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Button(
            footer, text=tr("Отмена"), command=self.destroy
        ).pack(side="right")
        ttk.Button(
            footer, text=tr("Сохранить"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _save(self) -> None:
        host = self.host_var.get().strip() or CLUSTER_DEFAULT_HOST
        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            messagebox.showerror(
                tr("Настройки DX-кластера"), tr("Порт должен быть числом."), parent=self
            )
            return
        if not 1 <= port <= 65535:
            messagebox.showerror(
                tr("Настройки DX-кластера"),
                tr("Порт должен быть от 1 до 65535."), parent=self,
            )
            return
        self.settings.cluster_enabled = self.enabled_var.get()
        self.settings.cluster_host = host
        self.settings.cluster_port = port
        self.settings.cluster_user = clean_callsign(self.user_var.get())
        self.settings.save()
        self.saved = True
        self.destroy()


class ClusterLoginDialog(tk.Toplevel):
    """Запрос собственного позывного для входа в DX-кластер."""

    def __init__(self, master: tk.Misc, settings: LookupSettings) -> None:
        super().__init__(master)
        self.settings = settings
        self.saved = False
        self._dark = bool(getattr(master.winfo_toplevel(), "dark_theme", True))
        initial = (
            (settings.my_callsign or settings.active_profile or "").strip()
            if load_profiles(settings) else ""
        )
        self.callsign_var = tk.StringVar(value=initial)
        self.title(tr("Позывной для DX-кластера"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Return>", lambda _event: self._save())
        self.update_idletasks()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.callsign_entry.focus_set()
        self.callsign_entry.select_range(0, "end")

    def _build(self) -> None:
        box = ttk.Frame(self, padding=16)
        box.pack(fill="both", expand=True)
        ttk.Label(
            box,
            text=tr("Укажите свой позывной для входа в DX-кластер:"),
        ).pack(anchor="w")
        self.callsign_entry = ttk.Entry(
            box, textvariable=self.callsign_var, width=20
        )
        self.callsign_entry.pack(anchor="w", pady=(8, 0))
        ttk.Label(
            box,
            text=(
                tr("Узел использует позывной для идентификации и не выдаёт\n"
                "споты без входа. Позывной сохраняется в настройках этого\n"
                "пользователя; при повторном входе узел может добавить SSID.")
            ),
            style="Hint.TLabel",
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))
        footer = ttk.Frame(box)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Button(footer, text=tr("Отмена"), command=self.destroy).pack(
            side="right"
        )
        ttk.Button(
            footer, text=tr("Подключиться"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

    def _save(self) -> None:
        call = clean_callsign(self.callsign_var.get())
        if not valid_callsign(call):
            messagebox.showerror(
                tr("DX-кластер"),
                tr("Укажите корректный позывной (например, UD6AUO)."),
                parent=self,
            )
            return
        self.settings.cluster_user = call
        self.settings.save()
        self.saved = True
        self.destroy()


class PhoneSyncSettingsDialog(tk.Toplevel):
    """Настройки приёма полевых QSO с телефона по локальной сети."""

    def __init__(self, master: tk.Misc, settings: LookupSettings) -> None:
        super().__init__(master)
        self.saved = False
        self.settings = settings
        self._dark = bool(getattr(master.winfo_toplevel(), "dark_theme", True))
        self.enabled_var = tk.BooleanVar(value=settings.phone_sync_enabled)
        self.port_var = tk.StringVar(value=str(settings.phone_sync_port or 8765))
        self.token_var = tk.StringVar(value=settings.phone_sync_token or "")

        self.title(tr("Приём QSO с телефона"))
        self.resizable(False, False)
        self.transient(master)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Control-Return>", lambda _event: self._save())

        self.update_idletasks()
        self._center(master)
        apply_title_bar_theme(self, self._dark)
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _build(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill="both", expand=True)

        ttk.Checkbutton(
            container,
            text=tr("Принимать QSO с телефона по Wi-Fi"),
            variable=self.enabled_var,
            command=self._refresh_url,
        ).pack(anchor="w")

        box = ttk.Labelframe(container, text=tr(" Сервер журнала "), padding=(10, 8))
        box.pack(fill="x", pady=(10, 0))
        box.columnconfigure(1, weight=1)

        ttk.Label(box, text=tr("Порт:")).grid(
            row=0, column=0, sticky="e", padx=(0, 6), pady=3
        )
        ttk.Entry(box, textvariable=self.port_var, width=10).grid(
            row=0, column=1, sticky="w", pady=3
        )
        ttk.Label(box, text=tr("Токен:")).grid(
            row=1, column=0, sticky="e", padx=(0, 6), pady=3
        )
        ttk.Entry(box, textvariable=self.token_var, width=34).grid(
            row=1, column=1, sticky="we", pady=3
        )
        ttk.Button(
            box, text=tr("Новый"), width=8, command=self._new_token
        ).grid(row=1, column=2, padx=(6, 0), pady=3)

        url_frame = ttk.Frame(container)
        url_frame.pack(fill="x", pady=(10, 0))
        ttk.Label(url_frame, text=tr("Адрес для телефона:")).pack(anchor="w")
        self.url_var = tk.StringVar()
        ttk.Entry(
            url_frame, textvariable=self.url_var, width=52,
            state="readonly",
        ).pack(fill="x", pady=(4, 0))
        ttk.Button(
            url_frame, text=tr("Скопировать адрес"), command=self._copy_url
        ).pack(anchor="w", pady=(6, 0))

        qr_frame = ttk.Labelframe(
            container, text=tr(" QR-код для телефона "), padding=(10, 8)
        )
        qr_frame.pack(fill="x", pady=(10, 0))
        self.qr_canvas = tk.Canvas(
            qr_frame, width=220, height=220, background="white",
            highlightthickness=0,
        )
        self.qr_canvas.pack()
        ttk.Label(
            qr_frame,
            text=tr("Отсканируйте камерой — адрес и токен подставятся в приложении"),
            style="Hint.TLabel", wraplength=420, justify="center",
        ).pack(pady=(6, 0))

        ttk.Label(
            container,
            text=(
                tr("Установите phone_qso.apk на телефон и отсканируйте QR-код "
                "камерой — приложение откроется с уже заполненными адресом "
                "и токеном. Для iPhone или без APK скопируйте phone_qso.html "
                "на телефон и введите адрес с токеном один раз вручную.\n\n"
                "В лесу QSO пишутся в память телефона. Дома, когда ПК и "
                "телефон в одной Wi-Fi сети, нажмите «Отправить» — журнал "
                "примет ADIF и проверит дубликаты. Повторная отправка того же "
                "файла ничего не дублирует.\n\n"
                "При первом запуске Windows может спросить разрешение "
                "брандмауэра — выберите «Частная сеть».")
            ),
            style="Hint.TLabel",
            wraplength=460,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        footer = ttk.Frame(container)
        footer.pack(fill="x", pady=(12, 0))
        ttk.Button(
            footer, text=tr("Отмена"), command=self.destroy
        ).pack(side="right")
        ttk.Button(
            footer, text=tr("Сохранить"), style="Accent.TButton",
            command=self._save,
        ).pack(side="right", padx=(0, 8))

        self._refresh_url()

    def _new_token(self) -> None:
        self.token_var.set(secrets.token_urlsafe(16))
        self._refresh_url()

    def _refresh_url(self) -> None:
        try:
            token = self.token_var.get().strip()
            port = int(self.port_var.get().strip())
        except ValueError:
            port = 8765
        base = f"http://{local_lan_ip()}:{port}"
        self.url_var.set(f"{base}/app?token={token}")
        self._draw_qr(phone_setup_uri(base, self.token_var.get().strip()))

    def _draw_qr(self, payload: str) -> None:
        """Рисует QR-код на canvas; без segno показывает понятную подсказку."""
        try:
            canvas = self.qr_canvas
            canvas.delete("all")
            try:
                import segno  # необязательная зависимость только для QR
            except ImportError:
                canvas.create_text(
                    110, 110,
                    text=tr("QR недоступен\n(pip install segno)"),
                    fill="#6b7280", justify="center",
                )
                return
            matrix = segno.make(payload, error="m", boost_error=False).matrix
            count = len(matrix)
            cell = max(2, 200 // (count + 4))
            offset = (220 - cell * (count + 4)) // 2
            for row_index, row in enumerate(matrix):
                for col_index, value in enumerate(row):
                    if value:
                        x = offset + (col_index + 2) * cell
                        y = offset + (row_index + 2) * cell
                        canvas.create_rectangle(
                            x, y, x + cell, y + cell,
                            fill="black", outline="",
                        )
        except (tk.TclError, AttributeError):
            pass

    def _copy_url(self) -> None:
        try:
            self.clipboard_clear()
            self.clipboard_append(self.url_var.get())
        except tk.TclError:
            pass

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _save(self) -> None:
        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            messagebox.showerror(
                tr("Приём QSO с телефона"), tr("Порт должен быть числом."), parent=self
            )
            return
        if not 1 <= port <= 65535:
            messagebox.showerror(
                tr("Приём QSO с телефона"),
                tr("Порт должен быть от 1 до 65535."), parent=self,
            )
            return
        token = self.token_var.get().strip()
        if not token:
            token = secrets.token_urlsafe(16)
        self.settings.phone_sync_enabled = self.enabled_var.get()
        self.settings.phone_sync_port = port
        self.settings.phone_sync_token = token
        self.settings.save()
        self.saved = True
        self.destroy()


class MapWindow(tk.Toplevel):
    """Карта мира с расстоянием и азимутом до корреспондента."""

    def __init__(
        self, app: "RadioLogApp", qso: dict | None = None
    ) -> None:
        super().__init__(app.root)
        self.app = app
        self.qso = qso or {}
        self._rows: list[dict] = []
        self._origin: tuple[float, float] | None = None
        self._target: tuple[float, float] | None = None
        self._center_latlon = (0.0, 0.0)
        self._colors: dict[str, str] = {}
        self._redraw_job: str | None = None
        self._zoom_level = 2  # старт на 100%
        # Плавный зум: текущий и целевой коэффициент
        self._zoom_factor = 1.0
        self._zoom_target = 1.0
        self._zoom_animating = False
        self._map_markers: list[dict] = []  # точки на карте для интерактивности
        self._pan_moved = False
        self._pan_origin: tuple[int, int] | None = None
        self.projection_var = tk.StringVar(value="aeqd")
        self._globe_center: tuple[float, float] | None = None
        self._globe_for_qso: object = None
        self.show_all_var = tk.BooleanVar(value=True)
        self.title(tr("Карта и расстояние"))
        self.transient(app.root)
        self.minsize(760, 600)
        self.geometry("1000x760")
        self._build()
        self.update_idletasks()
        self._center(app.root)
        apply_title_bar_theme(self, bool(app.dark_theme))
        self._reload_job = self.after(80, self.reload)

    # -- интерфейс ---------------------------------------------------------
    def _build(self) -> None:
        main = ttk.Frame(self, padding=(12, 10))
        main.pack(fill="both", expand=True)

        top = ttk.Frame(main)
        top.pack(fill="x")
        ttk.Label(top, text=tr("Карта"), style="Title.TLabel").pack(side="left")
        ttk.Label(top, text=tr("Проекция:"), style="Hint.TLabel").pack(
            side="left", padx=(16, 4)
        )
        ttk.Radiobutton(
            top, text=tr("Азимутальная"), value="aeqd",
            variable=self.projection_var, command=self.redraw,
        ).pack(side="left")
        ttk.Radiobutton(
            top, text=tr("Мир"), value="world",
            variable=self.projection_var, command=self.redraw,
        ).pack(side="left", padx=(6, 0))
        ttk.Radiobutton(
            top, text=tr("Шар (3D)"), value="globe",
            variable=self.projection_var, command=self.redraw,
        ).pack(side="left", padx=(6, 0))
        ttk.Checkbutton(
            top, text=tr("Показать все QSO"), variable=self.show_all_var,
            command=self.redraw,
        ).pack(side="left", padx=(16, 0))

        ttk.Button(
            top, text=tr("Моя станция…"), command=self._edit_station
        ).pack(side="right")
        ttk.Button(
            top, text=tr("В браузере"), command=self._open_online
        ).pack(side="right", padx=(0, 6))
        ttk.Button(
            top, text=tr("Обновить"), command=self.reload
        ).pack(side="right", padx=(0, 6))

        self.canvas = tk.Canvas(
            main, highlightthickness=0, bd=0,
            background=self.app.palette["bg"],
        )
        self.canvas.pack(fill="both", expand=True, pady=(8, 6))
        self.canvas.bind("<Configure>", self._on_resize)
        self.bind("<Map>", lambda _event: self._schedule_redraw())
        self.canvas.bind("<MouseWheel>", self._on_map_mousewheel)
        try:
            self.canvas.bind("<Button-4>", self._on_map_mousewheel)
            self.canvas.bind("<Button-5>", self._on_map_mousewheel)
        except tk.TclError:
            pass
        # Подпись масштаба в правом нижнем углу
        self._zoom_label = self.canvas.create_window(
            0, 0, anchor="se", window=self._create_zoom_label()
        )
        self._is_panning = False
        # Привязки для перетаскивания карты мышкой
        self.canvas.bind("<ButtonPress-1>", self._on_map_button_press)
        self.canvas.bind("<B1-Motion>", self._on_map_drag)
        # Левый клик без перетаскивания показывает сведения о ближайшем QSO
        self.canvas.bind("<ButtonRelease-1>", self._on_map_button_release)
        self.canvas.bind("<Motion>", self._on_map_motion)
        # Клик для выбора QSO на карте
        self.canvas.bind("<Button-3>", self._on_map_click)
        self.canvas.bind("<Double-Button-1>", self._on_map_double_click)

        info = ttk.Frame(main)
        info.pack(fill="x")
        info.columnconfigure(0, weight=1)
        self.call_label = ttk.Label(
            info, text="", font=(self.app.family, 14, "bold"),
        )
        self.call_label.grid(row=0, column=0, sticky="w")
        self.distance_label = ttk.Label(
            info, text="", font=(self.app.family, 11, "bold"),
        )
        self.distance_label.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.bearing_label = ttk.Label(
            info, text="", style="Hint.TLabel"
        )
        self.bearing_label.grid(row=2, column=0, sticky="w")
        self.hint_label = ttk.Label(info, text="", style="Hint.TLabel")
        self.hint_label.grid(row=3, column=0, sticky="w")

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_width()
        height = self.winfo_height()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _create_zoom_label(self) -> ttk.Label:
        """Создаёт метку с текущим масштабом."""
        return ttk.Label(
            self.canvas, text=f"{int(self._zoom_factor * 100)}%",
            style="Hint.TLabel",
        )

    def _on_map_mousewheel(self, event) -> None:
        """Масштабирование карты колёсиком мыши (плавное)."""
        # Дискретные уровни: 25%, 50%, 100%, 200%, 400%
        factors = [0.25, 0.5, 1.0, 2.0, 4.0]
        # Нахожу текущий ближайший уровень
        current_level = min(range(len(factors)), key=lambda i: abs(factors[i] - self._zoom_factor))
        if event.delta > 0:
            next_level = min(current_level + 1, len(factors) - 1)
        else:
            next_level = max(current_level - 1, 0)
        self._zoom_target = factors[next_level]
        self._zoom_level = next_level
        self._start_zoom_animation()

    def _start_zoom_animation(self) -> None:
        """Запускает плавную анимацию зума."""
        self._zoom_animating = True
        self._animate_zoom_step()

    def _animate_zoom_step(self) -> None:
        """Один шаг анимации зума."""
        diff = self._zoom_target - self._zoom_factor
        if abs(diff) < 0.01:
            # Достили цели
            self._zoom_factor = self._zoom_target
            self._zoom_animating = False
            self._update_zoom_ui()
            self.redraw()
            return
        # Плавно приближаем к цели (20% за кадр)
        self._zoom_factor += diff * 0.2
        self._update_zoom_ui()
        self.redraw()
        # Продолжаем анимацию
        self.after(16, self._animate_zoom_step)  # ~60 FPS

    def _zoom_level_to_text(self) -> str:
        """Конвертирует уровень зума в текст: 0=25%, 1=50%, 2=100%..."""
        factors = {0: "25%", 1: "50%", 2: "100%", 3: "200%", 4: "400%"}
        return factors.get(self._zoom_level, "100%")

    def _zoom_level_to_factor(self) -> float:
        """Конвертирует уровень зума в float-коэффициент."""
        factors = {0: 0.25, 1: 0.5, 2: 1.0, 3: 2.0, 4: 4.0}
        return factors.get(self._zoom_level, 1.0)

    def _on_map_button_press(self, event) -> None:
        """Начало перетаскивания карты."""
        self._is_panning = True
        self._pan_moved = False
        self._pan_origin = (int(event.x), int(event.y))
        self.canvas.scan_mark(int(event.x), int(event.y))
        self.canvas.configure(cursor="fleur")

    def _on_map_drag(self, event) -> None:
        """Перетаскивание карты или вращение 3D-шара мышкой."""
        if self._is_panning:
            if self.projection_var.get() == "globe":
                if self._pan_origin is not None:
                    dx = event.x - self._pan_origin[0]
                    dy = event.y - self._pan_origin[1]
                    if max(abs(dx), abs(dy)) > 2:
                        self._pan_moved = True
                    clat, clon = self._globe_center or (0.0, 0.0)
                    # Перетаскивание вправо поворачивает Землю вправо.
                    clon = (clon - dx * 0.45 + 180) % 360 - 180
                    clat = max(-85.0, min(85.0, clat + dy * 0.45))
                    self._globe_center = (clat, clon)
                    self._pan_origin = (int(event.x), int(event.y))
                    self._schedule_redraw()
                return
            if self._pan_origin is not None:
                dx = abs(event.x - self._pan_origin[0])
                dy = abs(event.y - self._pan_origin[1])
                if max(dx, dy) > 3:
                    self._pan_moved = True
            self.canvas.scan_dragto(int(event.x), int(event.y), gain=1)

    def _on_map_button_release(self, event) -> None:
        """Конец перетаскивания: короткий клик показывает сведения о QSO."""
        self._is_panning = False
        self._pan_origin = None
        self._update_map_cursor()
        if not self._pan_moved:
            self._on_map_click(event)
        self._pan_moved = False

    def _on_map_motion(self, _event=None) -> None:
        """Изменение курсора при наведении на карту."""
        self._update_map_cursor()

    def _update_map_cursor(self) -> None:
        """Ставит курсор из числа поддерживаемых Tk (без grab/grabbing)."""
        if self._is_panning:
            cursor = "fleur"
        elif abs(self._zoom_factor - 1.0) > 0.001:
            cursor = "hand2"
        else:
            cursor = ""
        try:
            self.canvas.configure(cursor=cursor)
        except tk.TclError:
            pass

    def _update_zoom_ui(self) -> None:
        """Обновляет метку масштаба (вызывается во время анимации)."""
        percent = int(self._zoom_factor * 100)
        try:
            if self._zoom_label is not None:
                self.canvas.itemconfigure(
                    self._zoom_label, text=f"{percent}%",
                )
        except tk.TclError:
            pass

    def _marker_at(
        self, event
    ) -> tuple[dict | None, tuple[float, float]]:
        """Находит ближайший к клику маркер.

        Возвращает маркер и его центр в координатах canvas. При равном
        расстоянии приоритет у записи журнала (а не у своей станции),
        затем — у точки, нарисованной позже. Допуск ограничен размером
        точки, а не «первым попавшимся» маркером, поэтому в плотной
        группе выбирается именно та точка, по которой щёлкнули.
        """
        # canvas.scale() меняет координаты элементов, а canvasx/canvasy
        # учитывает прокрутку после перетаскивания карты.
        canvas_x = self.canvas.canvasx(event.x)
        canvas_y = self.canvas.canvasy(event.y)
        best_key: tuple[float, int, int] | None = None
        best_marker: dict | None = None
        best_center = (canvas_x, canvas_y)
        for order, marker in enumerate(self._map_markers):
            try:
                coords = self.canvas.coords(marker["id"])
            except (tk.TclError, IndexError):
                continue
            if not coords or len(coords) < 4:
                continue
            cx = (coords[0] + coords[2]) / 2
            cy = (coords[1] + coords[3]) / 2
            radius = max(
                (coords[2] - coords[0]) / 2,
                (coords[3] - coords[1]) / 2,
            )
            tolerance = max(8.0, radius + 4.0)
            distance = math.hypot(canvas_x - cx, canvas_y - cy)
            if distance > tolerance:
                continue
            # При равном расстоянии приоритет у настоящей записи журнала,
            # а не у маркера своей станции; из совпадающих QSO — верхний.
            is_own = 1 if marker["qso"].get("id") is None else 0
            key = (round(distance, 3), is_own, -order)
            if best_key is None or key < best_key:
                best_key = key
                best_marker = marker
                best_center = (cx, cy)
        return best_marker, best_center

    def _on_map_click(self, event) -> None:
        """Клик по карте — выбрать ближайший QSO и показать сведения."""
        marker, center = self._marker_at(event)
        if marker is None:
            return
        qso_id = marker["qso"].get("id")
        if qso_id is not None:
            for item in self.app.tree.get_children():
                qso = self.app.rows_by_id.get(int(item))
                if qso and qso.get("id") == qso_id:
                    self.app.tree.selection_set(item)
                    self.app.tree.see(item)
                    # Выбор обновляет карту и перерисовывает её, поэтому
                    # подпись показываем уже после перерисовки.
                    self.app._on_select()
                    break
        self._show_qso_info_on_map(center[0], center[1], marker["qso"])

    def _on_map_double_click(self, event) -> None:
        """Двойной левый клик — открыть запись на редактирование."""
        marker, _center = self._marker_at(event)
        if marker is None:
            return
        qso_id = marker["qso"].get("id")
        if qso_id is not None:
            self.app.edit_qso_with_id(qso_id)

    def _show_qso_info_on_map(self, x: int, y: int, qso: dict) -> None:
        """Показывает краткую информацию о QSO прямо на карте рядом с точкой."""
        # Удаляем предыдущую метку, если есть
        if hasattr(self, '_info_label_id') and self._info_label_id is not None:
            try:
                self.canvas.delete(self._info_label_id)
            except tk.TclError:
                pass

        # Формируем текст
        callsign = (qso.get("callsign") or "").strip()
        qso_date = (qso.get("qso_date") or "").strip()
        time_on = (qso.get("time_on") or "").strip()
        band = (qso.get("band") or "").strip()
        mode = (qso.get("mode") or "").strip()
        grid = (qso.get("grid") or "").strip()

        lines: list[str] = []
        if callsign:
            lines.append(callsign)
        if qso_date and time_on:
            lines.append(f"{qso_date} {time_on}")
        if band and mode:
            lines.append(f"{band} {mode}")
        elif band:
            lines.append(band)
        elif mode:
            lines.append(mode)
        if grid:
            lines.append(grid)

        text = " · ".join(lines)

        # Позиция метки (справа от точки)
        label_x = x + 15
        label_y = y - 10

        # Показываем на canvas (без масштабирования)
        self._info_label_id = self.canvas.create_text(
            label_x, label_y,
            anchor="nw",
            text=text,
            fill="#ff8a65",
            font=("Consolas", 8, "bold"),
            tags=("info_overlay", "nozoom"),
        )

        # Автоматически удаляем через 4 секунды
        self.after(4000, self._clear_info_label)

    def _clear_info_label(self) -> None:
        """Удаляет информационную метку с карты."""
        if hasattr(self, '_info_label_id') and self._info_label_id is not None:
            try:
                self.canvas.delete(self._info_label_id)
                self._info_label_id = None
            except tk.TclError:
                pass

    def _points(
        self,
    ) -> tuple[
        str,
        str,
        tuple[float, float] | None,
        tuple[float, float] | None,
    ]:
        my_grid = (self.app.settings.my_grid or "").strip().upper()
        grid = (self.qso.get("grid") or "").strip().upper()
        return (
            my_grid,
            grid,
            grid_to_latlon(my_grid),
            grid_to_latlon(grid),
        )

    def set_qso(self, qso: dict | None) -> None:
        self.qso = qso or {}
        self.reload()

    def reload(self) -> None:
        try:
            self._rows = self.app.db.query()
        except Exception:  # noqa: BLE001 - карта не должна падать
            self._rows = []
        self._update_info()
        self.redraw()

    def _update_info(self) -> None:
        qso = self.qso
        callsign = (qso.get("callsign") or "").strip()
        my_grid, grid, origin, target = self._points()
        title = callsign or tr("Нет выбранного QSO")
        qth = (qso.get("qth") or "").strip()
        if callsign and qth:
            title += f" · {qth}"
        self.call_label.configure(text=title)
        self.hint_label.configure(
            text=f"{tr(KEYS[754])}{my_grid or '—'} → {grid or '—'}"
        )

        if origin is None:
            self.distance_label.configure(
                text=tr("Укажите свой QTH-локатор в «Моя станция…»")
            )
            self.bearing_label.configure(text="")
            return
        if target is None:
            self.distance_label.configure(
                text=tr("У корреспондента не указан QTH-локатор")
            )
            self.bearing_label.configure(text="")
            return

        km = distance_km(origin[0], origin[1], target[0], target[1])
        azimuth = bearing_deg(origin[0], origin[1], target[0], target[1])
        reverse = (azimuth + 180) % 360
        self.distance_label.configure(
            text=tr("Расстояние: ") + format_distance_both(km)
        )
        self.bearing_label.configure(
            text=(
                f"{tr(KEYS[755])}{azimuth:.0f}° ({compass_point(azimuth)})"
                f"{tr(KEYS[756])}{reverse:.0f}° ({compass_point(reverse)})"
            )
        )
        self.hint_label.configure(
            text=(
                f"{tr(KEYS[754])}{my_grid} → {grid}"
                f"   ·   {format_latlon(*target)}"
            )
        )

    def _edit_station(self) -> None:
        self.app.show_station_settings()
        self.reload()

    def _open_online(self) -> None:
        _my_grid, _grid, origin, target = self._points()
        point = target or origin
        if point is None:
            messagebox.showinfo(
                tr("Карта"),
                tr("Сначала укажите QTH-локатор корреспондента "
                "или своей станции."),
                parent=self,
            )
            return
        lat, lon = point
        webbrowser.open(
            f"https://www.openstreetmap.org/#map=9/{lat:.4f}/{lon:.4f}"
        )

    # -- рисование ---------------------------------------------------------
    def _on_resize(self, _event=None) -> None:
        if self._redraw_job is not None:
            try:
                self.after_cancel(self._redraw_job)
            except tk.TclError:
                pass
        self._redraw_job = self.after(60, self.redraw)

    def _schedule_redraw(self) -> None:
        """Перерисовка в idle-цикле: без искусственной задержки и без очереди кадров."""
        if getattr(self, "_redraw_idle", None):
            return
        try:
            if not self.winfo_ismapped():
                return
        except tk.TclError:
            return
        self._redraw_idle = self.after_idle(self._run_idle_redraw)

    def _run_idle_redraw(self) -> None:
        self._redraw_idle = None
        self.redraw()

    def redraw(self) -> None:
        self._redraw_job = None
        try:
            width = self.canvas.winfo_width()
            height = self.canvas.winfo_height()
        except tk.TclError:
            return
        if width < 80:
            width = max(640, self.winfo_width() - 40)
        if height < 80:
            height = max(480, self.winfo_height() - 180)
        _my_grid, _grid, self._origin, self._target = self._points()
        self._center_latlon = (
            self._origin or self._target or (0.0, 0.0)
        )
        projection = self.projection_var.get()
        if projection == "globe":
            # При смене QSO центрируем шар заново, иначе сохраняем поворот.
            qso_key = (self.qso or {}).get("id")
            if self._globe_center is None or self._globe_for_qso != qso_key:
                self._globe_center = self._center_latlon
                self._globe_for_qso = qso_key
            self._center_latlon = self._globe_center
        self._colors = self._map_colors()
        self.canvas.delete("all")
        # Очищаем список маркеров перед перерисовкой
        self._map_markers = []
        # Восстанавливаем метку масштаба после очистки
        self._zoom_label = self.canvas.create_window(
            0, 0, anchor="se", window=self._create_zoom_label()
        )
        if projection == "globe":
            self._draw_globe(width, height)
        elif projection == "world":
            self._draw_world(width, height)
        else:
            self._draw_aeqd(width, height)

        # Применяем масштаб ко всему содержимому карты от центра.
        # Условие по модулю: масштаб работает и «от себя» (25%, 50%).
        if abs(self._zoom_factor - 1.0) > 0.001:
            self.canvas.scale("map_items", width / 2, height / 2,
                              self._zoom_factor, self._zoom_factor)

    def _map_colors(self) -> dict[str, str]:
        palette = self.app.palette
        if self.app.dark_theme:
            return {
                "bg": "#161a1f",
                "ocean": "#17232d",
                "land": "#2c3943",
                "coast": "#53616d",
                "grid": "#2b3a46",
                "ring": "#3d4d5a",
                "text": palette["fg"],
                "muted": palette["muted"],
                "accent": palette["accent"],
                "own": "#7ee2a8",
                "target": "#ff8a65",
                "path": "#ffb86c",
            }
        return {
            "bg": "#eef2f5",
            "ocean": "#d9ecf7",
            "land": "#ece7d7",
            "coast": "#a39c88",
            "grid": "#c2d6e4",
            "ring": "#9fb8c8",
            "text": palette["fg"],
            "muted": palette["muted"],
            "accent": palette["accent"],
            "own": "#1b7f3b",
            "target": "#d9480f",
            "path": "#c2410c",
        }

    @staticmethod
    def _runs(
        points: list[tuple[float, float]], limit: float
    ) -> list[list[tuple[float, float]]]:
        """Разрывает линию там, где она пересекает край карты."""
        runs: list[list[tuple[float, float]]] = []
        run: list[tuple[float, float]] = []
        previous: tuple[float, float] | None = None
        for point in points:
            if previous is not None:
                dx = point[0] - previous[0]
                dy = point[1] - previous[1]
                if dx * dx + dy * dy > limit * limit:
                    if len(run) >= 2:
                        runs.append(run)
                    run = []
            run.append(point)
            previous = point
        if len(run) >= 2:
            runs.append(run)
        return runs

    def _draw_runs(
        self,
        points: list[tuple[float, float]],
        color: str,
        limit: float,
        dash: tuple | None = None,
    ) -> None:
        for run in self._runs(points, limit):
            self.canvas.create_line(
                [coordinate for point in run for coordinate in point],
                fill=color, width=1, dash=dash,
            )

    def _aeqd_xy(
        self, lat: float, lon: float, cx: float, cy: float, radius: float
    ) -> tuple[float, float]:
        x, y = project_aeqd(
            lat, lon, self._center_latlon[0], self._center_latlon[1]
        )
        return cx + x / math.pi * radius, cy + y / math.pi * radius

    def _draw_aeqd(self, width: int, height: int) -> None:
        colors = self._colors
        family = self.app.family
        radius = max(40.0, min(width, height) / 2 - 24)
        cx, cy = width / 2, height / 2
        self.canvas.create_rectangle(
            0, 0, width, height, fill=colors["bg"], outline=""
        )
        self.canvas.create_oval(
            cx - radius, cy - radius, cx + radius, cy + radius,
            fill=colors["ocean"], outline=colors["ring"], tags=("map_items",)
        )

        for ring in world_land_rings():
            points = [
                self._aeqd_xy(lat, lon, cx, cy, radius)
                for lat, lon in ring
            ]
            runs = self._runs(points, radius * 0.5)
            if len(runs) <= 1:
                if len(points) >= 3:
                    self.canvas.create_polygon(
                        [value for point in points for value in point],
                        fill=colors["land"], outline=colors["coast"],
                        tags=("map_items",),
                    )
            else:
                for run in runs:
                    if len(run) >= 3:
                        self.canvas.create_polygon(
                            [value for point in run for value in point],
                            fill=colors["land"], outline=colors["coast"],
                            tags=("map_items",),
                        )

        for lat in range(-60, 61, 30):
            points = [
                self._aeqd_xy(lat, lon, cx, cy, radius)
                for lon in range(-180, 181, 3)
            ]
            self._draw_runs(points, colors["grid"], radius * 0.5, (1, 4))
        for lon in range(-180, 180, 30):
            points = [
                self._aeqd_xy(lat, lon, cx, cy, radius)
                for lat in range(-89, 90, 3)
            ]
            self._draw_runs(points, colors["grid"], radius * 0.5, (1, 4))

        for km in (5000, 10000, 15000):
            ring_radius = radius * km / (math.pi * 6371.0088)
            self.canvas.create_oval(
                cx - ring_radius, cy - ring_radius,
                cx + ring_radius, cy + ring_radius,
                outline=colors["ring"], dash=(3, 5),
                tags=("map_items",),
            )
            self.canvas.create_text(
                cx + ring_radius * 0.707 - 3,
                cy - ring_radius * 0.707,
                text=f"{km:,}".replace(",", " ") + tr(" км"),
                fill=colors["muted"], anchor="e",
                font=(family, 8),
                tags=("map_items",),
            )

        for index, name in enumerate(
            (tr("С"), tr("СВ"), tr("В"), tr("ЮВ"), tr("Ю"), tr("ЮЗ"), tr("З"), tr("СЗ"))
        ):
            angle = math.radians(index * 45)
            x = cx + (radius - 13) * math.sin(angle)
            y = cy - (radius - 13) * math.cos(angle)
            self.canvas.create_text(
                x, y, text=name, fill=colors["muted"],
                font=(family, 8, "bold"),
                tags=("map_items",),
            )

        my_grid, _grid, _origin, _target = self._points()
        self.canvas.create_text(
            10, 8, anchor="nw",
            text=(
                tr("Азимутальная карта · центр ") + (my_grid or "—")
                + tr(" · внешний круг 20 015 км")
            ),
            fill=colors["muted"], font=(family, 9, "bold"),
        )
        self._draw_aeqd_marks(cx, cy, radius)

    def _draw_aeqd_marks(
        self, cx: float, cy: float, radius: float
    ) -> None:
        colors = self._colors
        family = self.app.family
        my_grid = (self.app.settings.my_grid or "").strip().upper()
        callsign = (self.qso.get("callsign") or "").strip()

        if self.show_all_var.get():
            for row in self._rows:
                latlon = grid_to_latlon(str(row.get("grid") or ""))
                if latlon is None:
                    continue
                if row.get("id") == self.qso.get("id"):
                    continue
                x, y = self._aeqd_xy(
                    latlon[0], latlon[1], cx, cy, radius
                )
                tag = self.canvas.create_oval(
                    x - 2, y - 2, x + 2, y + 2,
                    fill=colors["accent"], outline="",
                    tags=("map_items",),
                )
                # Сохраняем информацию о точке
                self._map_markers.append({
                    "id": tag,
                    "bbox": (x, y, 2),
                    "qso": row,
                })

        if self._origin is not None:
            self.canvas.create_line(
                cx - 11, cy, cx + 11, cy, fill=colors["own"], width=1,
                tags=("map_items",),
            )
            self.canvas.create_line(
                cx, cy - 11, cx, cy + 11, fill=colors["own"], width=1,
                tags=("map_items",),
            )
            oval = self.canvas.create_oval(
                cx - 2, cy - 2, cx + 2, cy + 2,
                fill=colors["own"], outline=colors["bg"], width=1,
                tags=("map_items",),
            )
            # Своя станция как маркер
            own_qso = {
                "callsign": self.app.settings.my_callsign or tr("Вы"),
                "qso_date": "—",
                "time_on": "—",
                "band": "—",
                "mode": "—",
                "rst_sent": "—",
                "rst_recv": "—",
                "name": "",
                "qth": "",
                "grid": my_grid,
                "country": "",
            }
            self._map_markers.append({
                "id": oval,
                "bbox": (cx, cy, 2),
                "qso": own_qso,
            })
            self.canvas.create_text(
                cx + 12, cy + 12, anchor="nw",
                text=my_grid or tr("Вы"), fill=colors["text"],
                font=(family, 9, "bold"),
                tags=("map_items",),
            )

        if self._target is None:
            return
        if self._origin is None:
            oval = self.canvas.create_oval(
                cx - 2, cy - 2, cx + 2, cy + 2,
                fill=colors["target"], outline=colors["bg"], width=1,
                tags=("map_items",),
            )
            self._map_markers.append({
                "id": oval,
                "bbox": (cx, cy, 2),
                "qso": self.qso,
            })
            self.canvas.create_text(
                cx + 10, cy + 10, anchor="nw",
                text=callsign or tr("Корреспондент"),
                fill=colors["text"], font=(family, 9, "bold"),
                tags=("map_items",),
            )
            return

        x, y = self._aeqd_xy(
            self._target[0], self._target[1], cx, cy, radius
        )
        self.canvas.create_line(
            cx, cy, x, y, fill=colors["path"], width=2,
            tags=("map_items",),
        )
        oval = self.canvas.create_oval(
            x - 2, y - 2, x + 2, y + 2,
            fill=colors["target"], outline=colors["bg"], width=1,
            tags=("map_items",),
        )
        # Маркер корреспондента
        self._map_markers.append({
            "id": oval,
            "bbox": (x, y, 2),
            "qso": self.qso,
        })
        if callsign:
            anchor = "w" if x >= cx else "e"
            offset = 9 if x >= cx else -9
            self.canvas.create_text(
                x + offset, y, anchor=anchor, text=callsign,
                fill=colors["text"], font=(family, 9, "bold"),
                tags=("map_items",),
            )

    @staticmethod
    def _globe_xy(
        lat: float, lon: float, cx: float, cy: float, radius: float,
        clat: float, clon: float,
    ) -> tuple[float, float, bool]:
        """Ортографическая проекция точки на видимую полусферу шара."""
        phi, lam = math.radians(lat), math.radians(lon)
        phi0, lam0 = math.radians(clat), math.radians(clon)
        dlam = lam - lam0
        cosc = (math.sin(phi0) * math.sin(phi)
                + math.cos(phi0) * math.cos(phi) * math.cos(dlam))
        x = cx + radius * math.cos(phi) * math.sin(dlam)
        y = cy - radius * (
            math.cos(phi0) * math.sin(phi)
            - math.sin(phi0) * math.cos(phi) * math.cos(dlam)
        )
        return x, y, cosc >= 0

    def _draw_globe(self, width: int, height: int) -> None:
        """Векторный 3D-шар: суша, сетка, дуги и маркеры QSO."""
        colors = self._colors
        family = self.app.family
        cx, cy = width / 2, height / 2
        radius = max(60.0, min(width, height) / 2 - 34)
        clat, clon = self._center_latlon
        canvas = self.canvas

        def project(lat: float, lon: float):
            return self._globe_xy(lat, lon, cx, cy, radius, clat, clon)

        def visible_runs(samples):
            runs, current = [], []
            for x, y, visible in samples:
                if visible:
                    current.append((x, y))
                elif current:
                    runs.append(current)
                    current = []
            if current:
                runs.append(current)
            return runs

        def flat(points):
            return [value for point in points for value in point]

        canvas.create_rectangle(
            0, 0, width, height, fill=colors["bg"], outline=""
        )
        # Звёздный фон (детерминированный, без внешних ресурсов).
        for i in range(70):
            sx = abs(math.sin(i * 78.233) * 43758.5453) % 1 * width
            sy = abs(math.sin(i * 39.425 + 1.7) * 28461.1321) % 1 * height
            if math.hypot(sx - cx, sy - cy) > radius + 12:
                canvas.create_oval(
                    sx, sy, sx + 1, sy + 1,
                    fill=colors["grid"], outline="", tags=("map_items",),
                )
        for k in range(3):
            r = radius + 5 + k * 4
            canvas.create_oval(
                cx - r, cy - r, cx + r, cy + r,
                outline=colors["ring"], width=1, tags=("map_items",),
            )
        canvas.create_oval(
            cx - radius, cy - radius, cx + radius, cy + radius,
            fill=colors["ocean"], outline=colors["coast"], width=2,
            tags=("map_items",),
        )
        for lat in range(-60, 90, 30):
            for run in visible_runs(
                [project(lat, lon) for lon in range(-180, 181, 4)]
            ):
                if len(run) >= 2:
                    canvas.create_line(
                        flat(run), fill=colors["grid"], dash=(1, 4),
                        tags=("map_items",),
                    )
        for lon in range(-180, 180, 30):
            for run in visible_runs(
                [project(lat, lon) for lat in range(-88, 89, 4)]
            ):
                if len(run) >= 2:
                    canvas.create_line(
                        flat(run), fill=colors["grid"], dash=(1, 4),
                        tags=("map_items",),
                    )
        # Отсечение континентов плоскостью видимой полусферы: точка на
        # горизонте + дуга по лимбу вместо прямой хорды через весь шар.
        phi0, lam0 = math.radians(clat), math.radians(clon)
        normal = (
            math.sin(phi0) * math.cos(lam0),
            math.sin(phi0) * math.sin(lam0),
            math.cos(phi0),
        )
        right_v = (-math.sin(lam0), math.cos(lam0), 0.0)
        up_v = (
            -math.sin(phi0) * math.cos(lam0),
            -math.sin(phi0) * math.sin(lam0),
            math.cos(phi0),
        )

        def dot3(a, b):
            return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

        def unit3(v):
            length = math.sqrt(dot3(v, v)) or 1.0
            return v[0] / length, v[1] / length, v[2] / length

        def to_vec(lat, lon):
            phi, lam = math.radians(lat), math.radians(lon)
            cp = math.cos(phi)
            return cp * math.cos(lam), cp * math.sin(lam), math.sin(phi)

        def clip_to_hemisphere(ring):
            vectors = [to_vec(lat, lon) for lat, lon in ring]
            clipped = []
            count = len(vectors)
            for i in range(count):
                a, b = vectors[i], vectors[(i + 1) % count]
                da, db = dot3(a, normal), dot3(b, normal)
                if da >= 0:
                    clipped.append(a)
                if (da >= 0) != (db >= 0):
                    t = da / (da - db)
                    clipped.append(unit3(tuple(
                        a[k] + t * (b[k] - a[k]) for k in range(3)
                    )))
            if len(clipped) < 3:
                return []
            # Соседние точки на лимбе соединяем дугой, а не секущей.
            with_arc = []
            count = len(clipped)
            for i in range(count):
                p = clipped[i]
                q = clipped[(i + 1) % count]
                with_arc.append(p)
                if (abs(dot3(p, normal)) < 1e-6
                        and abs(dot3(q, normal)) < 1e-6
                        and dot3(p, q) < 0.999):
                    angle = math.acos(max(-1.0, min(1.0, dot3(p, q))))
                    steps = max(6, int(math.degrees(angle) / 3) + 1)
                    for step in range(1, steps):
                        t = step / float(steps)
                        with_arc.append(unit3(tuple(
                            p[k] * (1 - t) + q[k] * t for k in range(3)
                        )))
            return with_arc

        for ring in globe_land_rings():
            vectors = clip_to_hemisphere(ring)
            if len(vectors) < 3:
                continue
            points = [
                (cx + radius * dot3(v, right_v),
                 cy - radius * dot3(v, up_v))
                for v in vectors
            ]
            # Выравниваем направление обхода: иначе вложенные кольца с
            # противоположной ориентацией вырезают «дыры» в заливке.
            signed_area = sum(
                points[i][0] * points[(i + 1) % len(points)][1]
                - points[(i + 1) % len(points)][0] * points[i][1]
                for i in range(len(points))
            )
            if signed_area < 0:
                points.reverse()
            # Без обводки: она рисовала бы границы внутри материков.
            canvas.create_polygon(
                flat(points), fill=colors["land"], outline="",
                tags=("map_items",),
            )
        if self._origin is not None and self._target is not None:
            path = great_circle_path(
                self._origin[0], self._origin[1],
                self._target[0], self._target[1],
            )
            for run in visible_runs([project(lat, lon) for lat, lon in path]):
                if len(run) >= 2:
                    canvas.create_line(
                        flat(run), fill=colors["path"], width=2,
                        tags=("map_items",),
                    )
        canvas.create_oval(
            cx - radius, cy - radius, cx + radius, cy + radius,
            outline=colors["coast"], width=2, tags=("map_items",),
        )
        canvas.create_text(
            10, 8, anchor="nw",
            text=tr("Шар (3D) · перетаскивайте мышью для вращения"),
            fill=colors["muted"], font=(family, 9, "bold"),
            tags=("map_items",),
        )
        self._draw_globe_marks(project, width)

    def _draw_globe_marks(self, project, width: int) -> None:
        colors = self._colors
        family = self.app.family
        canvas = self.canvas
        callsign = (self.qso.get("callsign") or "").strip()
        my_grid = (self.app.settings.my_grid or "").strip().upper()

        if self.show_all_var.get():
            for row in self._rows:
                if row.get("id") == self.qso.get("id"):
                    continue
                latlon = grid_to_latlon(str(row.get("grid") or ""))
                if latlon is None:
                    continue
                x, y, visible = project(latlon[0], latlon[1])
                if not visible:
                    continue
                oval = canvas.create_oval(
                    x - 2, y - 2, x + 2, y + 2,
                    fill=colors["accent"], outline="", tags=("map_items",),
                )
                self._map_markers.append({
                    "id": oval, "bbox": (x, y, 2), "qso": row,
                })

        def mark(lat, lon, color, label, qso_data=None):
            x, y, visible = project(lat, lon)
            if not visible:
                return
            oval = canvas.create_oval(
                x - 5, y - 5, x + 5, y + 5,
                fill=color, outline=colors["bg"], width=2,
                tags=("map_items",),
            )
            if qso_data is not None:
                self._map_markers.append({
                    "id": oval, "bbox": (x, y, 5), "qso": qso_data,
                })
            if label:
                anchor = "w" if x < width / 2 else "e"
                offset = 8 if anchor == "w" else -8
                canvas.create_text(
                    x + offset, y, anchor=anchor, text=label,
                    fill=colors["text"], font=(family, 9, "bold"),
                    tags=("map_items",),
                )

        if self._origin is not None:
            own_qso = {
                "callsign": self.app.settings.my_callsign or tr("Вы"),
                "qso_date": "—", "time_on": "—", "band": "—",
                "mode": "—", "rst_sent": "—", "rst_recv": "—",
                "name": "", "qth": "", "grid": my_grid, "country": "",
            }
            mark(
                self._origin[0], self._origin[1], colors["own"],
                my_grid or tr("Вы"), qso_data=own_qso,
            )
        if self._target is not None:
            mark(
                self._target[0], self._target[1], colors["target"],
                callsign, qso_data=self.qso,
            )

    def _draw_world(self, width: int, height: int) -> None:
        colors = self._colors
        family = self.app.family
        margin = 16
        # Обрезаем Антарктиду: нижняя граница -60°, как в других
        # радиолюбительских картах. Сохраняем пропорции 360°×150°.
        lat_top, lat_bottom = 90.0, -60.0
        lat_span = lat_top - lat_bottom
        map_width = min(
            width - 2 * margin,
            (height - 2 * margin) * 360.0 / lat_span,
        )
        map_height = map_width * lat_span / 360.0
        left = (width - map_width) / 2
        top = (height - map_height) / 2
        self.canvas.create_rectangle(
            0, 0, width, height, fill=colors["bg"], outline=""
        )
        self.canvas.create_rectangle(
            left, top, left + map_width, top + map_height,
            fill=colors["ocean"], outline=colors["ring"],
            tags=("map_items",),
        )

        def project(lat: float, lon: float) -> tuple[float, float]:
            # Вертикаль жёстко ограничена диапазоном -60…+90°.
            y = top + (lat_top - lat) / lat_span * map_height
            y = min(max(y, top + 2), top + map_height - 2)
            return left + (lon + 180) / 360 * map_width, y

        for lat in range(-60, 61, 30):
            y = top + (lat_top - lat) / lat_span * map_height
            self.canvas.create_line(
                left, y, left + map_width, y,
                fill=colors["grid"], dash=(1, 4),
                tags=("map_items",),
            )
            self.canvas.create_text(
                left + 4, y - 2, anchor="sw",
                text=f"{lat}°", fill=colors["muted"],
                font=(family, 7),
                tags=("map_items",),
            )
        for lon in range(-180, 181, 30):
            x = left + (lon + 180) / 360 * map_width
            self.canvas.create_line(
                x, top, x, top + map_height,
                fill=colors["grid"], dash=(1, 4),
                tags=("map_items",),
            )
            if lon not in (-180, 180):
                self.canvas.create_text(
                    x, top + 3, anchor="n",
                    text=f"{lon}°", fill=colors["muted"],
                    font=(family, 7),
                    tags=("map_items",),
                )

        right, bottom = left + map_width, top + map_height
        for ring in world_land_rings():
            if not ring:
                continue
            if max(lat for lat, _lon in ring) < lat_bottom:
                continue  # Антарктида полностью ниже среза
            min_lon = min(lon for _lat, lon in ring)
            max_lon = max(lon for _lat, lon in ring)
            for offset in (-360, 0, 360):
                # Не рисуем копии континентов за пределами карты: иначе
                # Антарктида и краевые куски выходят за рамки окна.
                if max_lon + offset < -180 or min_lon + offset > 180:
                    continue
                points = [project(lat, lon + offset) for lat, lon in ring]
                if len(points) < 3:
                    continue
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                if max(xs) < left or min(xs) > right:
                    continue
                if max(ys) < top or min(ys) > bottom:
                    continue
                # Жёстко удерживаем контур внутри прямоугольника карты.
                # 2 px — запас на толщину линии контура (outline).
                clamped = [
                    (min(max(x, left + 2), right - 2),
                     min(max(y, top + 2), bottom - 2))
                    for x, y in points
                ]
                if len(set(clamped)) < 3:
                    continue
                self.canvas.create_polygon(
                    [value for point in clamped for value in point],
                    fill=colors["land"], outline=colors["coast"],
                    tags=("map_items",),
                )

        if self._origin is not None and self._target is not None:
            path = great_circle_path(
                self._origin[0], self._origin[1],
                self._target[0], self._target[1],
            )
            points = [project(lat, lon) for lat, lon in path]
            for run in self._runs(points, map_width * 0.4):
                self.canvas.create_line(
                    [value for point in run for value in point],
                    fill=colors["path"], width=2,
                    tags=("map_items",),
                )

        self.canvas.create_text(
            10, 8, anchor="nw", text=tr("Карта мира"),
            fill=colors["muted"], font=(family, 9, "bold"),
        )
        self._draw_world_marks(project, map_width, width)

    def _draw_world_marks(
        self,
        project,
        map_width: float,
        width: int,
    ) -> None:
        colors = self._colors
        family = self.app.family
        callsign = (self.qso.get("callsign") or "").strip()
        my_grid = (self.app.settings.my_grid or "").strip().upper()

        if self.show_all_var.get():
            for row in self._rows:
                latlon = grid_to_latlon(str(row.get("grid") or ""))
                if latlon is None:
                    continue
                if row.get("id") == self.qso.get("id"):
                    continue
                x, y = project(latlon[0], latlon[1])
                for shift in (-map_width, 0, map_width):
                    xx = x + shift
                    if -10 <= xx <= width + 10:
                        oval = self.canvas.create_oval(
                            xx - 2, y - 2, xx + 2, y + 2,
                            fill=colors["accent"], outline="",
                            tags=("map_items",),
                        )
                        self._map_markers.append({
                            "id": oval,
                            "bbox": (xx, y, 2),
                            "qso": row,
                        })

        def mark(
            lat: float, lon: float, color: str, label: str,
            qso_data: dict | None = None,
        ) -> None:
            x, y = project(lat, lon)
            for shift in (-map_width, 0, map_width):
                xx = x + shift
                if not (-20 <= xx <= width + 20):
                    continue
                oval = self.canvas.create_oval(
                    xx - 5, y - 5, xx + 5, y + 5,
                    fill=color, outline=colors["bg"], width=2,
                    tags=("map_items",),
                )
                # Сохраняем маркер
                if qso_data is not None:
                    self._map_markers.append({
                        "id": oval,
                        "bbox": (xx, y, 5),
                        "qso": qso_data,
                    })
                if label:
                    anchor = "w" if xx < width / 2 else "e"
                    offset = 8 if anchor == "w" else -8
                    self.canvas.create_text(
                        xx + offset, y, anchor=anchor, text=label,
                        fill=colors["text"], font=(family, 9, "bold"),
                        tags=("map_items",),
                    )

        if self._origin is not None:
            own_qso = {
                "callsign": self.app.settings.my_callsign or tr("Вы"),
                "qso_date": "—",
                "time_on": "—",
                "band": "—",
                "mode": "—",
                "rst_sent": "—",
                "rst_recv": "—",
                "name": "",
                "qth": "",
                "grid": my_grid,
                "country": "",
            }
            mark(
                self._origin[0], self._origin[1], colors["own"],
                my_grid or tr("Вы"),
                qso_data=own_qso,
            )
        if self._target is not None:
            mark(
                self._target[0], self._target[1], colors["target"],
                callsign,
                qso_data=self.qso,
            )

    def destroy(self) -> None:
        for name in ("_redraw_job", "_redraw_idle", "_reload_job"):
            job = getattr(self, name, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, name, None)
        if getattr(self.app, "map_window", None) is self:
            self.app.map_window = None
        super().destroy()


class StatsWindow(tk.Toplevel):
    """Окно статистики."""

    TABS = [
        ("band", "Диапазоны"),
        ("mode", "Моды"),
        ("country", "Страны"),
        ("year", "По годам"),
        ("award", "Награды"),
    ]

    def __init__(self, app: RadioLogApp) -> None:
        super().__init__(app.root)
        self.app = app
        self.title(tr("Статистика журнала"))
        self.transient(app.root)
        self.minsize(640, 560)
        self.geometry("700x650")
        self.trees: dict[str, ttk.Treeview] = {}
        self.summary_vars: dict[str, tk.StringVar] = {}
        self._build()
        self.reload()
        self.update_idletasks()
        self._center(app.root)
        apply_title_bar_theme(self, bool(getattr(app.root, "dark_theme", True)))

    def _build(self) -> None:
        main = ttk.Frame(self, padding=12)
        main.pack(fill="both", expand=True)

        header = ttk.Frame(main)
        header.pack(fill="x")
        ttk.Label(
            header, text=tr("Статистика журнала"), style="Title.TLabel"
        ).pack(side="left")
        ttk.Button(
            header, text=tr("Обновить"), command=self.reload
        ).pack(side="right")

        summary = ttk.Labelframe(main, text=tr(" Обзор "), padding=12)
        summary.pack(fill="x", pady=(10, 8))
        cards = [
            ("qso", tr("Всего QSO")),
            ("calls", tr("Уникальных позывных")),
            ("countries", tr("Стран / подтв.")),
            ("period", tr("Период")),
        ]
        for index, (key, caption) in enumerate(cards):
            row, column = divmod(index, 2)
            cell = ttk.Frame(summary)
            cell.grid(
                row=row, column=column, sticky="w",
                padx=(0, 50), pady=4,
            )
            var = tk.StringVar(value="—")
            self.summary_vars[key] = var
            if key == "period":
                ttk.Label(
                    cell, textvariable=var,
                    font=(self.app.family, 10, "bold"),
                ).pack(anchor="w")
            else:
                ttk.Label(
                    cell, textvariable=var, style="CardValue.TLabel"
                ).pack(anchor="w")
            ttk.Label(
                cell, text=caption, style="CardLabel.TLabel"
            ).pack(anchor="w")

        notebook = ttk.Notebook(main)
        notebook.pack(fill="both", expand=True)
        columns = [
            ("name", tr("Значение"), 240),
            ("count", "QSO", 90),
            ("share", tr("Доля"), 90),
        ]
        for key, title in self.TABS:
            frame = ttk.Frame(notebook)
            notebook.add(frame, text=tr(title))
            if key == "award":
                tab_columns = [
                    ("name", tr("Награда"), 240),
                    ("worked", tr("Сработано"), 110),
                    ("confirmed", tr("Подтверждено"), 120),
                ]
            else:
                tab_columns = columns
            tree = ttk.Treeview(
                frame, columns=[column[0] for column in tab_columns],
                show="headings", selectmode="none",
            )
            for column_key, column_title, width in tab_columns:
                tree.heading(column_key, text=column_title)
                tree.column(
                    column_key, width=width, anchor="w" if column_key == "name" else "center"
                )
            scroll = ttk.Scrollbar(
                frame, orient="vertical", command=tree.yview
            )
            tree.configure(yscrollcommand=scroll.set)
            tree.grid(row=0, column=0, sticky="nsew")
            scroll.grid(row=0, column=1, sticky="ns")
            frame.rowconfigure(0, weight=1)
            frame.columnconfigure(0, weight=1)
            self.trees[key] = tree

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_width()
        height = self.winfo_height()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def reload(self) -> None:
        stats = self.app.db.stats()
        total = stats["total"]
        self.summary_vars["qso"].set(str(total))
        self.summary_vars["calls"].set(str(stats["unique_calls"]))
        self.summary_vars["countries"].set(
            f"{stats['countries']} / {stats['countries_confirmed']}"
        )
        if stats["first_date"]:
            self.summary_vars["period"].set(
                f"{stats['first_date']} — {stats['last_date']}"
            )
        else:
            self.summary_vars["period"].set(tr("нет данных"))

        self._fill("band", stats["by_band"], total)
        self._fill("mode", stats["by_mode"], total)
        self._fill("country", stats["by_country"], total)
        self._fill("year", stats["by_year"], total)
        self._fill_awards(stats["awards"])

    def _fill_awards(
        self, items: list[tuple[str, int, int]]
    ) -> None:
        tree = self.trees["award"]
        children = tree.get_children()
        if children:
            tree.delete(*children)
        for name, worked, confirmed in items:
            tree.insert(
                "", "end",
                values=(name, worked, confirmed),
            )

    def _fill(self, key: str, items: list[tuple[str, int]], total: int) -> None:
        tree = self.trees[key]
        children = tree.get_children()
        if children:
            tree.delete(*children)
        for name, count in items:
            share = (count / total * 100) if total else 0
            tree.insert(
                "", "end",
                values=(name or "—", count, f"{share:.1f}%"),
            )


class ClusterPanel(ttk.Labelframe):
    """Панель спотов DX-кластера (вставляется справа от «Информация о QSO»)."""

    COLUMNS = [
        ("time", "UTC", 44, "center"),
        ("callsign", "Позывной", 80, "w"),
        ("freq", "МГц", 56, "center"),
        ("band", "Диап.", 46, "center"),
        ("status", "Статус", 120, "w"),
    ]

    def __init__(self, master: tk.Misc, app: "RadioLogApp") -> None:
        super().__init__(master, text=tr(" DX-кластер "), padding=(6, 6))
        self.app = app
        self._rows: dict[str, tuple[ClusterSpot, dict]] = {}
        self._job: str | None = None
        self._build()
        self.reload()
        self._job = self.after(1500, self._poll)

    def _build(self) -> None:
        self.status_var = tk.StringVar(value="—")
        ttk.Label(
            self, textvariable=self.status_var, style="Hint.TLabel",
            wraplength=260, justify="left",
        ).pack(fill="x", pady=(0, 4))

        filters = ttk.Frame(self)
        filters.pack(fill="x")
        filters.columnconfigure(1, weight=1)
        ttk.Label(filters, text=tr("Диап.:")).grid(row=0, column=0, sticky="e")
        values = [tr(CLUSTER_BAND_LABEL), tr(ALL), *BAND_NAMES]
        stored = (self.app.settings.cluster_band or "").strip().upper()
        initial = (
            tr(CLUSTER_BAND_LABEL) if not stored or stored == CLUSTER_BAND_AUTO
            else stored if stored in BAND_NAMES else tr(ALL)
        )
        self.band_var = tk.StringVar(value=initial)
        band_combo = ttk.Combobox(
            filters, textvariable=self.band_var, values=values,
            state="readonly", width=12,
        )
        band_combo.grid(row=0, column=1, sticky="we", padx=(4, 4))
        band_combo.bind("<<ComboboxSelected>>", self._on_filter_change)
        ttk.Button(
            filters, text=tr("Обновить"), command=self.reload
        ).grid(row=0, column=2, sticky="e")

        self.only_needed_var = tk.BooleanVar(
            value=self.app.settings.cluster_only_needed
        )
        self.only_dx_var = tk.BooleanVar(
            value=self.app.settings.cluster_only_dx
        )
        self.hide_own_var = tk.BooleanVar(
            value=self.app.settings.cluster_hide_own
        )
        checks = ttk.Frame(filters)
        checks.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        for text, var in (
            (tr("Нужные"), self.only_needed_var),
            (tr("Только DX"), self.only_dx_var),
            (tr("Скрыть свои"), self.hide_own_var),
        ):
            ttk.Checkbutton(
                checks, text=text, variable=var,
                command=self._on_filter_change,
            ).pack(side="left", padx=(0, 6))

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, pady=(6, 0))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(
            body,
            columns=[item[0] for item in self.COLUMNS],
            show="headings",
            selectmode="browse",
        )
        for key, title, width, anchor in self.COLUMNS:
            self.tree.heading(key, text=tr(title))
            self.tree.column(
                key, width=width, anchor=anchor,
                stretch=(key == "status"),
            )
        palette = self.app.palette
        self.tree.tag_configure("need", foreground=palette["accent"])
        self.tree.tag_configure("worked", foreground=palette["muted"])
        self.tree.tag_configure("own", foreground=palette["error"])

        vscroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        hscroll = ttk.Scrollbar(
            body, orient="horizontal", command=self.tree.xview
        )
        self.tree.configure(
            yscrollcommand=vscroll.set, xscrollcommand=hscroll.set
        )
        self.tree.grid(row=0, column=0, sticky="nsew")
        vscroll.grid(row=0, column=1, sticky="ns")
        hscroll.grid(row=1, column=0, sticky="ew")

        self.tree.bind("<Double-1>", lambda _event: self.apply_selected())
        self.tree.bind("<Return>", lambda _event: self.apply_selected())
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        self.detail_var = tk.StringVar(value="")
        ttk.Label(
            self, textvariable=self.detail_var, style="Hint.TLabel",
            wraplength=260, justify="left",
        ).pack(fill="x", pady=(4, 0))

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(4, 0))
        ttk.Button(
            actions, text=tr("В форму QSO"), style="Accent.TButton",
            command=self.apply_selected,
        ).pack(side="left", fill="x", expand=True)
        ttk.Button(
            actions, text="QSY",
            command=lambda: self.apply_selected(qsy=True),
        ).pack(side="left", fill="x", expand=True, padx=(4, 0))

        actions2 = ttk.Frame(self)
        actions2.pack(fill="x")
        self.toggle_button = ttk.Button(
            actions2, text=tr("Включить кластер"), command=self._toggle_cluster
        )
        self.toggle_button.pack(side="left", fill="x", expand=True)
        ttk.Button(
            actions2, text=tr("Настройки…"),
            command=self.app.show_cluster_settings,
        ).pack(side="left", fill="x", expand=True, padx=(4, 0))

    def _poll(self) -> None:
        self._job = None
        try:
            if not self.winfo_exists():
                return
            if self.winfo_ismapped() and self.app.root.winfo_ismapped():
                self.reload()
                delay = 1500
            else:
                delay = 3000  # свёрнутое окно: реже обновляем таблицу спотов
            self._job = self.after(delay, self._poll)
        except tk.TclError:
            pass

    def _on_select(self, _event=None) -> None:
        selected = self.tree.selection()
        pair = self._rows.get(selected[0]) if selected else None
        if pair is None:
            self.detail_var.set("")
            return
        spot, info = pair
        parts = [f"{tr(KEYS[698])}{spot.spotter}" if spot.spotter else ""]
        if spot.mode:
            parts.append(spot.mode)
        if info["geo"]:
            parts.append(info["geo"])
        if spot.comment:
            parts.append(spot.comment[:80])
        self.detail_var.set(" · ".join(part for part in parts if part))

    def _on_filter_change(self, *_args) -> None:
        settings = self.app.settings
        value = self.band_var.get()
        settings.cluster_band = (
            CLUSTER_BAND_AUTO if tr_reverse(value) == CLUSTER_BAND_LABEL
            else "" if tr_reverse(value) == ALL else value
        )
        settings.cluster_only_needed = bool(self.only_needed_var.get())
        settings.cluster_only_dx = bool(self.only_dx_var.get())
        settings.cluster_hide_own = bool(self.hide_own_var.get())
        try:
            settings.save()
        except OSError:
            pass
        self.reload()

    def _current_band(self) -> str:
        value = self.band_var.get()
        if tr_reverse(value) == ALL:
            return ""
        if tr_reverse(value) != CLUSTER_BAND_LABEL:
            return tr_reverse(value)
        form = getattr(self.app, "qso_form", None)
        if form is not None:
            try:
                band = form.vars["band"].get().strip()
            except (tk.TclError, AttributeError):
                band = ""
            if band in BANDS:
                return band
        state = self.app.rig.current_state()
        return state.band if state is not None else ""

    def reload(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        spots = self.app.cluster.spots_snapshot()
        index = build_cluster_worked_index(self.app.db)
        my_call = self.app.settings.my_callsign
        my_grid = self.app.settings.my_grid
        infos = {
            spot.key: cluster_spot_info(spot, index, my_call, my_grid)
            for spot in spots
        }
        rows = cluster_filter_spots(
            spots,
            infos,
            band=self._current_band(),
            only_needed=self.only_needed_var.get(),
            only_dx=self.only_dx_var.get(),
            hide_own=self.hide_own_var.get(),
        )
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        self._rows = {}
        for spot, info in rows:
            iid = repr(spot.key)
            tag = (
                "own" if info["own"]
                else "need" if info["needed"]
                else "worked"
            )
            self.tree.insert(
                "", "end", iid=iid,
                values=(
                    spot.time_utc,
                    spot.callsign,
                    format_freq(spot.freq),
                    spot.band,
                    info["status"],
                ),
                tags=(tag,),
            )
            self._rows[iid] = (spot, info)
        if selected and selected[0] in self._rows:
            self.tree.selection_set(selected[0])
        active = self.app.cluster.active
        self.toggle_button.configure(
            text=tr("Выключить кластер") if active else tr("Включить кластер")
        )
        status = (
            f"{self.app.cluster.status_text}{tr(KEYS[757])}{len(rows)}{tr(KEYS[690])}{len(spots)}"
        )
        if not active:
            status += tr(" (нажмите «Включить кластер»)")
        self.status_var.set(status)
        self._on_select()

    def _toggle_cluster(self) -> None:
        self.app.toggle_cluster()
        self.reload()

    def apply_selected(self, *, qsy: bool = False) -> None:
        selected = self.tree.selection()
        if not selected:
            return
        pair = self._rows.get(selected[0])
        if pair is not None:
            self.apply_spot(pair[0], qsy=qsy)

    def apply_spot(self, spot: ClusterSpot, *, qsy: bool = False) -> None:
        """Подставляет позывной, частоту, диапазон и моду в форму QSO."""
        form = getattr(self.app, "qso_form", None)
        if form is None:
            return
        if qsy and not self.app.qsy_to(spot.freq):
            return
        form.vars["callsign"].set(spot.callsign)
        form.vars["freq"].set(format_freq(spot.freq))
        if spot.band in BANDS:
            form.vars["band"].set(spot.band)
        if spot.mode in MODES:
            form.vars["mode"].set(spot.mode)
        form._set_status(
            f"{tr(KEYS[648])}{spot.callsign} · "
            f"{format_freq(spot.freq)}{tr(KEYS[680])}{spot.band}"
            + (" · QSY" if qsy else "")
        )
        self.app.root.lift()
        form.focus_callsign()

    def destroy(self) -> None:
        job = self._job
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
            self._job = None
        super().destroy()


class ClusterWindow(tk.Toplevel):
    """Отдельное окно панели DX-кластера (для обратной совместимости)."""

    COLUMNS = ClusterPanel.COLUMNS

    def __init__(self, app: "RadioLogApp") -> None:
        super().__init__(app.root)
        self.app = app
        self.title(tr("DX-кластер"))
        self.transient(app.root)
        self.minsize(420, 400)
        self.geometry("440x600")
        self.panel = ClusterPanel(self, app)
        self.panel.pack(fill="both", expand=True)
        self.update_idletasks()
        self._center(app.root)
        apply_title_bar_theme(self, bool(getattr(app.root, "dark_theme", True)))
        self.bind("<Escape>", lambda _event: self.destroy())

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_width()
        height = self.winfo_height()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def __getattr__(self, name: str):
        return getattr(self.panel, name)


class GuideWindow(tk.Toplevel):
    """Окно с кратким руководством пользователя."""

    def __init__(self, app: RadioLogApp) -> None:
        super().__init__(app.root)
        self.app = app
        self.palette = app.palette
        self._dark = bool(getattr(app.root, "dark_theme", True))
        self.title(f"{tr(KEYS[758])}{tr(APP_NAME)}")
        self.transient(app.root)
        self.minsize(560, 480)
        self.geometry("760x680")
        self._build()
        self.update_idletasks()
        self._center(app.root)
        apply_title_bar_theme(self, self._dark)
        self.bind("<Escape>", lambda _event: self.destroy())
        app._guide_window = self
        self._focus_job = self.after(60, self.text.focus_set)

    def _build(self) -> None:
        palette = self.palette
        main = ttk.Frame(self, padding=12)
        main.pack(fill="both", expand=True)

        header = ttk.Frame(main)
        header.pack(fill="x")
        ttk.Label(
            header, text=tr("Краткое руководство"), style="Title.TLabel"
        ).pack(side="left")
        ttk.Label(header, text=tr(APP_NAME), style="Hint.TLabel").pack(
            side="right"
        )

        frame = ttk.Frame(main)
        frame.pack(fill="both", expand=True, pady=(10, 8))
        self.text = tk.Text(
            frame, wrap="word", relief="flat", bd=0,
            padx=14, pady=10, font=(self.app.family, 10),
            background=palette["field"],
            foreground=palette["fg"],
            insertbackground=palette["fg"],
            selectbackground=palette["select_bg"],
            selectforeground=palette["select_fg"],
            highlightthickness=0,
        )
        scroll = ttk.Scrollbar(
            frame, orient="vertical", command=self.text.yview
        )
        self.text.configure(yscrollcommand=scroll.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        self._configure_tags()
        self._fill_text()
        self.text.configure(state="disabled")

        buttons = ttk.Frame(main)
        buttons.pack(fill="x")
        ttk.Label(
            buttons, text=tr("Esc — закрыть"), style="Hint.TLabel"
        ).pack(side="left")
        ttk.Button(
            buttons, text=tr("Закрыть"), command=self.destroy
        ).pack(side="right")

    def _configure_tags(self) -> None:
        palette = self.palette
        family = self.app.family
        self.text.tag_configure(
            "h1", font=(family, 16, "bold"),
            foreground=palette["accent"], spacing3=8,
        )
        self.text.tag_configure(
            "h2", font=(family, 11, "bold"),
            foreground=palette["fg"], spacing1=10, spacing3=4,
        )
        self.text.tag_configure("muted", foreground=palette["muted"])
        self.text.tag_configure(
            "key", font=(family, 10, "bold"), foreground=palette["accent"]
        )
        self.text.tag_configure(
            "bullet", lmargin1=8, lmargin2=24, spacing3=2
        )
        self.text.tag_configure("body", spacing3=3)

    def _fill_text(self) -> None:
        text = self.text

        def heading(value: str) -> None:
            text.insert("end", value + "\n", "h2")

        def paragraph(value: str) -> None:
            text.insert("end", value + "\n", "body")

        def bullet(value: str) -> None:
            text.insert("end", "•  " + value + "\n", "bullet")

        text.insert("end", f"{tr(APP_NAME)}{tr(KEYS[759])}", "h1")
        text.insert(
            "end",
            f"{tr(KEYS[760])}{APP_VERSION}{tr(KEYS[761])}"
            + tr("для повседневной работы.\n"),
            "muted",
        )

        heading(tr("1. Окно журнала"))
        bullet(
            tr("Слева — форма нового QSO, в центре — таблица связей, "
            "справа — информация о выбранной записи и панель «DX-кластер».")
        )
        bullet(
            tr("Ширину панелей можно менять, перетаскивая разделители.")
        )

        heading(tr("2. Новая связь"))
        bullet(
            tr("Заполните позывной, дату и время UTC, диапазон, частоту и моду. "
            "Частота подставляется автоматически при выборе диапазона.")
        )
        bullet(
            tr("Кнопка «Найти» ищет имя, QTH, локатор и страну по позывному. "
            "Источники настраиваются в меню «Инструменты».")
        )
        bullet(
            tr("Под полем позывного сразу видно: «Новый позывной» или "
            "«Работано: N QSO» с датой последней связи. Если страна, квадрат "
            "локатора, диапазон, мода или код награды ещё не были в журнале, "
            "они перечислены отдельно.")
        )
        bullet(
            tr("Примеры подписи: «Новый позывной · новая страна · новый квадрат», "
            "«Работано: 3 QSO · последнее 2026-11-01 (как R1ABC) · новый "
            "диапазон, новая мода». Если всё уже было, добавляется «всё уже было».")
        )
        bullet(
            tr("С включённым UDP-приёмом («Инструменты» → «Настройки UDP…») "
            "декод WSJT-X/JTDX подставляет позывной и локатор, а «Log QSO» "
            "сам добавляет связь в журнал с проверкой дубликатов (см. раздел 15).")
        )
        bullet(
            tr("В полях «RST передан» и «RST принят» по умолчанию стоит 59. "
            "Значение можно заменить, например на 599 или 57.")
        )
        bullet(
            tr("Кнопка «Из …» (например, «Из G90», «Из FT-450» или «Из uSDX») "
            "берёт частоту, диапазон и моду с подключённого трансивера.")
        )
        bullet(
            tr("Нажмите Enter или «Сохранить QSO». В поле комментария сохраняет "
            "Ctrl+Enter.")
        )
        bullet(
            tr("После сохранения поля корреспондента очищаются, а диапазон, "
            "частота и мода остаются для следующей связи.")
        )
        bullet(
            tr("Время связи фиксируется автоматически в момент сохранения "
            "(UTC). Часы в форме идут в реальном времени.")
        )
        bullet(
            tr("«Инструменты» → «Моя станция…» задаёт позывной, QTH, локатор, "
            "мощность и аппаратуру активного профиля. Позывной подставляется "
            "в новые QSO автоматически (см. раздел 13).")
        )

        heading(tr("3. Просмотр и редактирование"))
        bullet(
            tr("Выберите строку в таблице — справа появятся подробности, число "
            "связей с этим позывным и список последних связей с датой, "
            "временем, диапазоном и модой.")
        )
        bullet(
            tr("Двойной щелчок по строке или кнопка «Изменить» открывает запись "
            "в отдельном окне.")
        )
        bullet(
            tr("Кнопка «Удалить» или клавиша Delete удаляет выбранные связи.")
        )
        bullet(
            tr("Если в «Инструменты» → «Моя станция…» указан ваш QTH-локатор, "
            "справа показываются расстояние и азимут до корреспондента.")
        )
        bullet(
            tr("Кнопка «Карта» на панели инструментов или Ctrl+M открывает "
            "карту с выбранным QSO: расстояние в километрах и милях, "
            "прямой и обратный азимут, линия кратчайшего пути и все "
            "отмеченные связи. Проекцию можно переключить на «Мир».")
        )

        heading(tr("4. Поиск, фильтры и сортировка"))
        bullet(
            tr("Поле «Поиск» ищет по позывному, имени, QTH, стране, локатору "
            "и комментарию.")
        )
        bullet(
            tr("Фильтры по диапазону, моде и датам. Даты вводятся в формате "
            "ГГГГ-ММ-ДД.")
        )
        bullet(
            tr("Кнопка «Сбросить» очищает фильтры. Щелчок по заголовку столбца "
            "сортирует таблицу.")
        )

        heading(tr("5. Трансивер по CAT (Xiegu, Yaesu и uSDX)"))
        bullet(
            tr("Поддерживаются Xiegu G90 / X6100 / X6200 (CI-V), "
            "Yaesu FT-450/FT-450D и FT-710 (текстовый CAT), "
            "Yaesu FT-1000MP Mark-V, FT-600 и FT-850/FT-890 "
            "(двоичный CAT), а также uSDX / uSDX+ "
            "(Kenwood-совместимый CAT).")
        )
        bullet(
            tr("«Инструменты» → «Настройки трансивера (CAT)…» — выберите модель "
            "и COM-порт. Кнопка «Определить порт» ищет трансивер автоматически.")
        )
        bullet(
            tr("«Инструменты» → «Подключить …» — частота, мода и S-метр "
            "появятся в строке состояния, а диапазон, частота и мода "
            "автоматически подставятся в форму QSO.")
        )
        bullet(
            tr("Пока поле позывного пустое, форма следит за настройкой "
            "трансивера. Кнопка «Из …» остаётся для ручной подстановки.")
        )
        bullet(
            tr("Если порт занят другой программой, отключите трансивер и "
            "подключите снова. Для Yaesu кабель — 8N2 (два стоп-бита), "
            "по умолчанию 4800 бод; для uSDX — 8N1, по умолчанию 9600 "
            "(скорость должна совпадать с прошивкой).")
        )

        heading(tr("6. Импорт и экспорт"))
        bullet(
            tr("«Файл» → «Импорт ADIF…» — загрузить связи из другого логгера.")
        )
        bullet(
            tr("«Файл» → «Экспорт в ADIF…» — сохранить весь журнал.")
        )
        bullet(
            tr("«Файл» → «Экспорт в CSV…» — сохранить текущую выборку для Excel.")
        )

        heading(tr("7. Оформление"))
        bullet(
            tr("«Вид» → «Тёмная», «Светлая», «Nord», «Dracula», «Gruvbox», "
            "«Solarized» или «Светлая (прежняя)».")
        )
        bullet(
            tr("Ctrl+D переключает темы по кругу. Выбор запоминается.")
        )

        heading(tr("8. Горячие клавиши"))
        bullet(tr("Ctrl+N — форма нового QSO; Ctrl+E — изменить запись."))
        bullet(tr("Delete — удалить; Ctrl+F — поиск; F5 — обновить."))
        bullet(tr("Ctrl+T — статистика; Ctrl+M — карта; F1 — руководство."))
        bullet(
            tr("Ctrl+I — импорт ADIF; Ctrl+Shift+E — экспорт ADIF; "
            "Ctrl+Shift+C — экспорт CSV.")
        )
        bullet(tr("Ctrl+D — следующая тема; Ctrl+K — панель DX-кластера."))

        heading(tr("9. Данные и резервная копия"))
        bullet(
            tr("Журнал хранится в файле radio_log.db рядом с программой или exe.")
        )
        bullet(
            tr("При закрытии программа сама создаёт копию базы в папке backups "
            "рядом с radio_log.db. Хранятся последние 10 копий.")
        )
        bullet(
            tr("Копию можно сделать в любой момент: «Файл» → «Резервная копия "
            "базы…».")
        )
        bullet(
            tr("Настройки поиска и CAT — в %APPDATA%\\RadioLog\\settings.json.")
        )

        heading(tr("10. QSL-карточки"))
        bullet(
            tr("Отметки QSL ставятся в окне редактирования: двойной щелчок "
            "по строке журнала.")
        )
        bullet(
            tr("Поставьте «Отправлена» и/или «Получена» — дата подставится "
            "автоматически, её можно изменить.")
        )
        bullet(
            tr("Способ: «Бумага», «LoTW» или «eQSL». Он сохраняется "
            "и экспортируется в ADIF.")
        )
        bullet(
            tr("Фильтр «QSL» на панели инструментов: «Ожидают ответа», "
            "«Получены», «Не отправлены».")
        )
        bullet(
            tr("В таблице столбец QSL: → — карточка отправлена, "
            "✓ — ответ получен.")
        )

        heading(tr("11. Награды и прогресс"))
        bullet(
            tr("Поле «Награды» в форме QSO принимает коды через запятую: "
            "RDA: MO-01, RAFA: RA-03, IOTA: EU-001, WFF: RFF-1234.")
        )
        bullet(
            tr("Меню «Журнал» → «Статистика» — вкладка «Награды»: "
            "для DXCC, RDA, RAFA, IOTA, WFF и квадратов локатора "
            "показано «Сработано» и «Подтверждено».")
        )
        bullet(
            tr("Подтверждённой считается связь, у которой отмечена "
            "полученная QSL.")
        )
        bullet(
            tr("DXCC считается по странам, квадраты — по первым четырём "
            "знакам QTH-локатора.")
        )

        heading(tr("12. Профили станции (новое)"))
        bullet(
            tr("«Инструменты» → «Профили станции…» открывает менеджер: можно "
            "добавить профиль из текущих полей, изменить, активировать или "
            "удалить его.")
        )
        bullet(
            tr("Выпадающий список профилей на панели инструментов переключает "
            "активный профиль одним щелчком.")
        )
        bullet(
            tr("Активный профиль подставляет свой позывной в поле «Оператор» "
            "новых QSO и используется при отправке в HamLog.online.")
        )
        bullet(
            tr("В профиле хранятся позывной, QTH, локатор, мощность, аппаратура "
            "и API-ключ HamLog — это удобно, если вы работаете с нескольких "
            "позывных.")
        )
        bullet(
            tr("Удаление: в менеджере выберите профиль и нажмите «Удалить» "
            "или клавишу Delete; можно удалить и единственный профиль. "
            "То же доступно правым щелчком по списку профилей на панели.")
        )

        heading(tr("13. Отправка QSO в HamLog.online (новое)"))
        bullet(
            tr("Войдите на hamlog.online через WWPass и откройте страницу агента "
            "(кнопка «Получить ключ…» в настройках поиска позывных).")
        )
        bullet(
            tr("Сайт выдаёт ключ ссылкой hamlogagent://setapikey?apikey=… "
            "Вставьте эту ссылку целиком в поле API-ключа — журнал сам "
            "достанёт значение. Если официальный HAMLOG Agent уже установлен, "
            "нажмите «Взять ключ из агента».")
        )
        bullet(
            tr("«Проверить ключ» показывает, что ключ принят: позывной и срок "
            "действия. После этого сохраните настройки.")
        )
        bullet(
            tr("«Файл» → «Отправить в HamLog.online…» или кнопка «В HamLog» на "
            "панели отправляет выбранные QSO; если ничего не выбрано — весь журнал.")
        )
        bullet(
            tr("Отправка идёт в фоне пакетами по 50 записей. В ADIF "
            "добавляются STATION_CALLSIGN и MY_GRIDSQUARE из активного профиля.")
        )
        bullet(
            tr("QSO без позывного, даты, времени, моды и диапазона пропускаются. "
            "В конце показывается отчёт: принято / пропущено.")
        )

        heading(tr("14. WSJT-X / JTDX по UDP (новое)"))
        bullet(
            tr("Журнал умеет слушать UDP-пакеты WSJT-X и JTDX. Декод подставляет "
            "в форму позывной, локатор, частоту, диапазон и моду, а пакет "
            "«Log QSO» сразу добавляет связь в базу — переключаться между "
            "программами и перепечатывать позывные не нужно.")
        )
        bullet(
            tr("Шаг 1. В журнале откройте «Инструменты» → «Настройки UDP…», "
            "поставьте галочку «Слушать WSJT-X / JTDX по UDP» и нажмите "
            "«Сохранить». Адрес 127.0.0.1 и порт 2237 — значения по умолчанию, "
            "их можно изменить. Там же есть галочка автосохранения.")
        )
        bullet(
            tr("Шаг 2. В JTDX откройте настройки, раздел UDP/дополнительные "
            "параметры и включите отправку UDP-пакетов на адрес 127.0.0.1, "
            "порт 2237. Названия пунктов немного отличаются в разных версиях "
            "JTDX; после изменения настройки перезапустите программу.")
        )
        bullet(
            tr("Шаг 2 для WSJT-X: File → Settings → Advanced → UDP Server, "
            "включите «Accept UDP requests», укажите 127.0.0.1 и порт 2237, "
            "нажмите OK и при необходимости перезапустите WSJT-X.")
        )
        bullet(
            tr("Шаг 3. Проверьте правую часть строки состояния журнала: должно "
            "быть «UDP: 127.0.0.1:2237 · приём». Надпись «UDP: выключен» "
            "означает, что галочка в настройках журнала снята; сообщение "
            "«не удалось открыть порт» — порт уже занят другой копией журнала "
            "или другой программой.")
        )
        bullet(
            tr("Если снять галочку «Добавлять QSO в журнал после Log QSO», "
            "декоды по-прежнему будут подставляться в форму, но сохранять "
            "связи вы будете сами кнопкой «Сохранить QSO».")
        )
        bullet(
            tr("Повторные пакеты не создают дубликаты: проверка идёт по позывному, "
            "дате, времени, диапазону и моде. Импорт из .adi файла JTDX "
            "(кнопка «JTDX») остаётся запасным путём.")
        )
        bullet(
            tr("Если вы уже начали набирать позывной вручную, декод его не "
            "перезаписывает — завершите ввод и сохраните QSO обычным способом.")
        )

        heading(tr("15. Что изменилось в последних версиях"))
        bullet(
            tr("Подсказка под полем позывного: «новый / работан» с числом QSO, "
            "датой последней связи и метками новых стран, квадратов, "
            "диапазонов, мод и наград.")
        )
        bullet(
            tr("Приём QSO по UDP от WSJT-X/JTDX: декод подставляет данные в форму, "
            "пакет Log QSO сохраняет связь с проверкой дубликатов.")
        )
        bullet(
            tr("Полевой журнал на телефоне: офлайн-очередь QSO и передача ADIF "
            "в домашний журнал по локальной Wi-Fi сети; APK с иконкой из app.ico "
            "и QR-код для быстрой настройки адреса и токена.")
        )
        bullet(
            tr("Добавлены профили станции и отправка QSO в HamLog.online "
            "через официальный API агента.")
        )
        bullet(
            tr("Поддерживается импорт API-ключа из реестра HAMLOG Agent и вставка "
            "ссылки hamlogagent://setapikey?apikey=… целиком.")
        )
        bullet(
            tr("Подсистема записи голоса и воспроизведения в эфир полностью "
            "удалена — журнал снова сосредоточен на учёте QSO.")
        )
        bullet(
            tr("Улучшена отладка CAT: исправлены коды мод FT-850/FT-890 и снятие "
            "линий управления портом при закрытии.")
        )
        bullet(
            tr("Версия 2.19.2: прогноз прохождения КВ/УКВ по 85 регионам России, "
            "связанный с журналом, и проекция «Шар (3D)» в окне карты "
            "(см. разделы 17–18).")
        )
        bullet(
            tr("Версия 2.20.0: панель DX-кластера справа от «Информация о QSO» "
            "с персональным входом по позывному, удаление профилей станции "
            "(см. разделы 12 и 19).")
        )

        heading(tr("16. Полевые QSO с телефона по Wi-Fi (новое)"))
        bullet(
            tr("Для Android проще всего установить файл phone_qso.apk из папки "
            "журнала — это та же форма в отдельном приложении со своей иконкой "
            "(сгенерированной из app.ico). Разрешите установку из неизвестных "
            "источников и откройте APK. Если приложение уже установлено, просто "
            "откройте новый APK поверх старой версии — данные очереди сохранятся.")
        )
        bullet(
            tr("Для iPhone или если APK не нужен, скопируйте файл phone_qso.html "
            "из папки журнала на телефон и "
            "откройте его в браузере. Страницу можно добавить на главный экран — "
            "она будет работать как приложение и без интернета.")
        )
        bullet(
            tr("Дома откройте «Инструменты» → «Настройки приёма с телефона…». "
            "Включите приём, проверьте порт (8765) и токен. В окне появится "
            "QR-код: отсканируйте его камерой телефона — приложение откроется "
            "с уже заполненными адресом и токеном. Кнопка «Скопировать адрес» "
            "остаётся запасным вариантом. Для отрисовки QR нужна библиотека "
            "segno; если её нет, вместо кода будет текстовая подсказка.")
        )
        bullet(
            tr("Вставьте этот адрес в браузере телефона — страница откроется с "
            "уже заполненными адресом и токеном. Для работы без интернета "
            "скопируйте phone_qso.html на телефон и открывайте локальную копию: "
            "введённые адрес и токен сохраняются в ней после первого запуска.")
        )
        bullet(
            tr("В форме телефона время UTC идёт в реальном времени. Если начать "
            "править его вручную, автообновление остановится; кнопка «авто» "
            "вернёт текущее время. После добавления QSO в очередь часы идут снова.")
        )
        bullet(
            tr("В лесу заполняйте QSO и нажимайте «В очередь». Записи хранятся "
            "в телефоне, даже если сети нет. Кнопка «Экспорт ADIF» позволяет "
            "в любой момент выгрузить файл как резервную копию.")
        )
        bullet(
            tr("Когда вы дома и ПК с телефоном в одной Wi-Fi сети, нажмите "
            "«Отправить дома». Журнал примет ADIF, проверит дубликаты и "
            "покажет в строке состояния, например «Телефон: +12 QSO».")
        )
        bullet(
            tr("При первом запуске Windows может спросить разрешение брандмауэра "
            "для Python — выберите «Частная сеть». Повторная отправка того же "
            "ADIF не создаёт копии: проверка идёт по позывному, дате, времени, "
            "диапазону и моде.")
        )
        bullet(
            tr("Если адрес поменялся (роутер выдал ПК другой IP), откройте "
            "настройки приёма с телефона заново и скопируйте новый адрес.")
        )

        heading(tr("17. Прогноз прохождения КВ/УКВ по 85 регионам России"))
        bullet(
            tr("Кнопка «Прогноз» на панели инструментов или «Инструменты» → "
            "«Прогноз прохождения (КВ/УКВ)…» открывает в браузере отчёт "
            "(в готовой сборке он встроен в EXE; в исходниках лежит "
            "в папке propagation/).")
        )
        bullet(
            tr("Показываются карта-хороплет 85 регионов, MUF/LUF по 9 КВ-диапазонам "
            "и оценка УКВ (инверсия T850−T2m, спорадический E, аврора). "
            "Свой QTH берётся из настроек станции, локатор можно изменить "
            "непосредственно в отчёте.")
        )
        bullet(
            tr("Отчёт связан с журналом: по регионам видны QSO и подтверждения, "
            "список «дыр» (где проходит хорошо, а связи ещё нет) и ссылка "
            "«Прогноз до локатора →» в панели выбранного QSO.")
        )
        bullet(
            tr("Данные NOAA SWPC и Open-Meteo кэшируются; модель оценочная, "
            "не VOACAP, рельеф трассы не учитывается.")
        )

        heading(tr("18. Карта связей: проекции «Мир» и «Шар (3D)»"))
        bullet(
            tr("Ctrl+M или кнопка «Карта» открывает карту с выбранным QSO: "
            "азимутальная проекция, «Мир» (без Антарктиды) и «Шар (3D)».")
        )
        bullet(
            tr("В проекции «Шар (3D)» глобус вращается перетаскиванием мышью, "
            "колесо меняет масштаб; клик по точке выбирает связь в журнале, "
            "двойной щелчок открывает запись на редактирование.")
        )
        bullet(
            tr("Галочка «Показать все QSO» отмечает все связи с заполненным "
            "локатором; карта работает офлайн, без сторонних библиотек.")
        )

        heading(tr("19. DX-кластеры (новое)"))
        bullet(
            tr("Панель «DX-кластер» расположена в правой части главного окна "
            "сразу после «Информация о QSO». Ctrl+K или «Инструменты» → "
            "«Кластеры…» переводит на неё фокус и подключается, если приём "
            "был выключен.")
        )
        bullet(
            tr("В таблице — споты с позывным, частотой, диапазоном, временем UTC "
            "и меткой «нужный» (новый позывной/диапазон/мода по вашему логу), "
            "«работано» или «свой». Подробности спота (мода, от кого, "
            "расстояние/азимут, комментарий) — в строке под таблицей.")
        )
        bullet(
            tr("Фильтры: диапазон («Из формы QSO», «Все» или конкретный), "
            "«Нужные», «Только DX», «Скрыть свои». Двойной щелчок или кнопка "
            "«В форму QSO» подставляет позывной, частоту, диапазон и моду; "
            "«QSY» перестраивает подключённый по CAT трансивер.")
        )
        bullet(
            tr("Узел по умолчанию dxc.w1nr.net:23, настройки — «Инструменты» → "
            "«Настройки DX-кластера…». Нужен интернет; буфер хранит последние "
            "200 спотов за 30 минут.")
        )
        bullet(
            tr("Вход персональный: если поле позывного в настройках кластера "
            "пустое, при включении запрашивается ваш позывной, затем "
            "используется позывной активного профиля (при смене профиля кластер "
            "переподключается; если профилей нет, старый позывной из полей "
            "станции не подставляется). При повторном входе под тем же позывным "
            "узел может потребовать SSID — журнал добавит его автоматически.")
        )

        heading(tr("20. Интерфейс и автообновление (2.21.3)"))
        bullet(
            tr("Ctrl+P — «Быстрые действия»: начните вводить название команды "
            "и нажмите Enter. Работает в русской и английской раскладке.")
        )
        bullet(
            tr("В нижней строке индикаторы CAT, UDP, Кластер и Телефон "
            "кликабельны: цветная точка показывает состояние, щелчок "
            "включает или выключает сервис.")
        )
        bullet(
            tr("Поле позывного автодополняется из вашего лога; при выборе "
            "подставляются известные имя, QTH, локатор и страна. "
            "Подозрение на повторную связь сегодня на том же диапазоне и "
            "моде подсвечивается красным.")
        )
        bullet(
            tr("«Вид → Язык / Language» — русский или английский интерфейс; "
            "«Вид → Масштаб интерфейса» — 90/100/110/125 %; "
            "«Системная» тема следует за оформлением Windows. "
            "Смена языка или масштаба сохраняется и перезапускает журнал.")
        )
        bullet(
            tr("«Справка → Проверить обновления…» скачивает новый EXE напрямую "
            "по HTTPS, сверяет SHA256 с version.json, сохраняет .exe.bak, "
            "корректно закрывает журнал, заменяет файл и перезапускает его. "
            "При ошибке выполняется откат; база и настройки не затрагиваются.")
        )

        heading(tr("Если что-то не работает"))
        bullet(tr("Проверьте интернет и настройки поиска позывных."))
        bullet(tr("Убедитесь, что COM-порт трансивера не занят другой программой."))
        bullet(
            tr("Для UDP: адрес и порт в WSJT-X/JTDX должны совпадать с "
            "настройками журнала («Инструменты» → «Настройки UDP…»), а в строке "
            "состояния должно быть «приём». Если порт занят, закройте вторую "
            "копию журнала или выберите другой порт.")
        )
        bullet(
            tr("Для телефона: ПК и телефон должны быть в одной Wi-Fi сети, "
            "приём должен быть включён, а брандмауэр Windows не должен блокировать "
            "порт 8765. Кнопка «Проверить связь» в форме телефона показывает, "
            "виден ли журнал. Если QR-код не открывает приложение, "
            "переустановите phone_qso.apk: обработчик ссылки добавлен только "
            "в последней версии.")
        )
        bullet(
            tr("Для HamLog: проверьте ключ кнопкой «Проверить ключ» и убедитесь, "
            "что у выбранных QSO заполнены позывной, дата, время, мода и диапазон.")
        )
        bullet(
            tr("Для DX-кластера: нужен интернет и доступ к выбранному узлу "
            "(по умолчанию dxc.w1nr.net:23); введите свой позывной для входа. "
            "Если тот же позывной уже подключён, журнал сам добавит SSID (-1). "
            "Если спотов нет, проверьте фильтр диапазона в панели.")
        )
        bullet(
            tr("Данные журнала хранятся в SQLite и не пропадают при ошибках "
            "интерфейса.")
        )

        paragraph("")
        text.insert(
            "end",
            tr("Подробное описание — в файле README.md рядом с программой."),
            "muted",
        )

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_width()
        height = self.winfo_height()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def destroy(self) -> None:
        job = getattr(self, "_focus_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
            self._focus_job = None
        if getattr(self.app, "_guide_window", None) is self:
            self.app._guide_window = None
        super().destroy()


class ContestWindow(tk.Toplevel):
    """Календарь соревнований с QRZ.RU и ссылки на профильные сайты."""

    LINKS = (
        (
            "QRZ.RU — календарь соревнований",
            QRZ_CONTEST_URL,
            "российские и зарубежные контесты, положения и результаты",
        ),
        (
            "WA7BNM Contest Calendar",
            "https://www.contestcalendar.com/",
            "мировое расписание на 8 дней, 5 недель и 12 месяцев",
        ),
        (
            "ARRL Contest Calendar",
            "https://www.arrl.org/contest-calendar",
            "календарь соревнований Американской радиолюбительской лиги",
        ),
        (
            "СРР — соревнования на КВ",
            "https://srr.ru/sorevnovaniya/radiosvyaz-na-kv/"
            "tablitsa-sorevnovanij-po-radiosvyazi-kw/",
            "официальная таблица соревнований Союза радиолюбителей России",
        ),
        (
            "СРР — соревнования на УКВ",
            "https://srr.ru/sorevnovaniya/radiosvyaz-na-ukv/"
            "tablitsa-sorevnovanij-po-radiosvyazi-n/",
            "официальная таблица УКВ-соревнований",
        ),
        (
            "contest.run",
            "https://contest.run/",
            "онлайн-таблица результатов российских соревнований",
        ),
        (
            "CQ WW",
            "https://www.cqww.com/",
            "правила и результаты CQ World Wide DX Contest",
        ),
    )

    def __init__(self, app: RadioLogApp) -> None:
        super().__init__(app.root)
        self.app = app
        self.palette = app.palette
        self._dark = bool(getattr(app.root, "dark_theme", True))
        self._events: list[ContestEvent] = []
        self._queue: queue.Queue | None = None
        self._link_urls: dict[str, str] = {}
        self._poll_job = None
        self._focus_job = None
        self.title(f"{tr(KEYS[762])}{tr(APP_NAME)}")
        self.transient(app.root)
        self.minsize(620, 520)
        self.geometry("840x700")
        self._build()
        self.update_idletasks()
        self._center(app.root)
        apply_title_bar_theme(self, self._dark)
        self.bind("<Escape>", lambda _event: self.destroy())
        app._contest_window = self
        self._focus_job = self.after(60, self.text.focus_set)
        self.refresh()

    def _build(self) -> None:
        palette = self.palette
        main = ttk.Frame(self, padding=12)
        main.pack(fill="both", expand=True)

        header = ttk.Frame(main)
        header.pack(fill="x")
        ttk.Label(
            header, text=tr("Контесты и соревнования"), style="Title.TLabel"
        ).pack(side="left")
        self.refresh_button = ttk.Button(
            header, text=tr("Обновить"), command=self.refresh
        )
        self.refresh_button.pack(side="right")

        self.status_var = tk.StringVar(value=tr("Загрузка расписания с QRZ.RU…"))
        ttk.Label(
            main, textvariable=self.status_var, style="Hint.TLabel"
        ).pack(fill="x", pady=(4, 8))

        frame = ttk.Frame(main)
        frame.pack(fill="both", expand=True, pady=(0, 8))
        self.text = tk.Text(
            frame, wrap="word", relief="flat", bd=0,
            padx=14, pady=10, font=(self.app.family, 10),
            background=palette["field"],
            foreground=palette["fg"],
            insertbackground=palette["fg"],
            selectbackground=palette["select_bg"],
            selectforeground=palette["select_fg"],
            highlightthickness=0,
        )
        self.text.bind("<Button-1>", self._on_click)
        self.text.bind("<Motion>", self._on_motion)
        self.text.bind(
            "<Leave>", lambda _event: self.text.configure(cursor="")
        )
        scroll = ttk.Scrollbar(
            frame, orient="vertical", command=self.text.yview
        )
        self.text.configure(yscrollcommand=scroll.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        self._configure_tags()
        self._render(loading=True)
        self.text.configure(state="disabled")

        buttons = ttk.Frame(main)
        buttons.pack(fill="x")
        ttk.Label(
            buttons,
            text=tr("Ссылки открываются в браузере · Esc — закрыть"),
            style="Hint.TLabel",
        ).pack(side="left")
        ttk.Button(
            buttons, text=tr("Закрыть"), command=self.destroy
        ).pack(side="right")

    def _configure_tags(self) -> None:
        palette = self.palette
        family = self.app.family
        self.text.tag_configure(
            "h1", font=(family, 15, "bold"),
            foreground=palette["accent"], spacing3=6,
        )
        self.text.tag_configure(
            "h2", font=(family, 11, "bold"),
            foreground=palette["fg"], spacing1=12, spacing3=4,
        )
        self.text.tag_configure(
            "event", font=(family, 10, "bold"), foreground=palette["fg"],
        )
        self.text.tag_configure(
            "time", font=(family, 10, "bold"), foreground=palette["accent"],
        )
        self.text.tag_configure("meta", foreground=palette["muted"])
        self.text.tag_configure("muted", foreground=palette["muted"])
        self.text.tag_configure("warn", foreground=palette["error"])
        self.text.tag_configure(
            "link", foreground=palette["accent"], underline=True
        )
        self.text.tag_configure(
            "bullet", lmargin1=8, lmargin2=24, spacing3=2
        )
        self.text.tag_configure("body", spacing3=3)

    # -- загрузка расписания -----------------------------------------------
    def refresh(self) -> None:
        """Запрашивает свежий календарь QRZ.RU в фоне."""
        if self._queue is not None:
            return
        self._queue = queue.Queue()
        self.refresh_button.configure(state="disabled")
        self.status_var.set(tr("Загрузка расписания с QRZ.RU…"))
        self._render(loading=True)
        threading.Thread(target=self._load_worker, daemon=True).start()
        self._poll_job = self.after(120, self._poll)

    def _load_worker(self) -> None:
        try:
            text = _http_text(QRZ_CONTEST_ICS_URL, timeout=20)
            events = parse_contest_ics(text)
            if not events:
                raise ValueError(tr("в календаре не оказалось событий"))
        except Exception as exc:  # noqa: BLE001 - текст показываем пользователю
            message = str(exc) or exc.__class__.__name__
            self._queue.put(("error", message))
        else:
            self._queue.put(("ok", events))

    def _poll(self) -> None:
        if self._queue is None:
            return
        try:
            kind, payload = self._queue.get_nowait()
        except queue.Empty:
            self._poll_job = self.after(120, self._poll)
            return
        self._queue = None
        self._poll_job = None
        self.refresh_button.configure(state="normal")
        if kind == "ok":
            self._events = upcoming_contests(payload, limit=40)
            self.status_var.set(
                f"{tr(KEYS[763])}{now_utc():%d.%m.%Y %H:%M} UTC · "
                f"{tr(KEYS[764])}{len(payload)}"
            )
            self._render(events=self._events)
        else:
            if self._events:
                self.status_var.set(
                    tr("Не удалось обновить расписание — показаны ранее "
                    "загруженные данные.")
                )
                self._render(events=self._events)
            else:
                self.status_var.set(
                    tr("Не удалось загрузить расписание — доступны ссылки "
                    "на календари.")
                )
                self._render(
                    error=(
                        tr("Не удалось получить расписание QRZ.RU.\n") +
                        f"{payload}\n"
                        + tr("Проверьте интернет и нажмите «Обновить».")
                    )
                )

    # -- отрисовка ---------------------------------------------------------
    def _render(
        self,
        loading: bool = False,
        events: list[ContestEvent] | None = None,
        error: str = "",
    ) -> None:
        text = self.text
        self._link_urls.clear()
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("end", tr("Ближайшие соревнования\n"), "h1")

        if loading:
            text.insert("end", tr("Загрузка расписания с QRZ.RU…\n"), "muted")
        elif error:
            text.insert("end", error + "\n", "warn")
        elif not events:
            text.insert(
                "end", tr("В календаре нет предстоящих событий.\n"), "muted"
            )
        else:
            text.insert("end", tr("Источник: QRZ.RU · время UTC\n"), "muted")
            current_day = None
            for event in events:
                start = event.start.astimezone(timezone.utc)
                if start.date() != current_day:
                    current_day = start.date()
                    text.insert(
                        "end", "\n" + current_day.strftime("%d.%m.%Y") + "\n",
                        "time",
                    )
                text.insert(
                    "end", "   " + self._time_label(event), "time"
                )
                text.insert(
                    "end", "   " + (event.name or tr("Без названия")) + "\n",
                    "event",
                )
                if event.details:
                    text.insert(
                        "end", "      " + event.details + "\n", "meta"
                    )

        text.insert("end", "\n")
        text.insert("end", tr("Календари и полезные сайты\n"), "h2")
        for index, (label, url, description) in enumerate(self.LINKS):
            text.insert("end", "•  ", "bullet")
            tag = f"link_{index}"
            self._link_urls[tag] = url
            text.insert("end", tr(label), ("link", tag))
            text.insert("end", " — " + tr(description) + "\n", "muted")

        text.insert("end", "\n")
        text.insert("end", tr("Подписка на календарь\n"), "h2")
        text.insert(
            "end",
            tr("Ленту QRZ.RU можно добавить в Google Календарь, Outlook или "
            "телефон как интернет-календарь (iCalendar):\n"),
            "body",
        )
        text.insert("end", "•  ", "bullet")
        self._link_urls["link_ics"] = QRZ_CONTEST_ICS_URL
        text.insert("end", "qrz-contest.ics", ("link", "link_ics"))
        text.insert("end", " — " + QRZ_CONTEST_ICS_URL + "\n", "muted")

        text.configure(state="disabled")

    @staticmethod
    def _time_label(event: ContestEvent) -> str:
        start = event.start.astimezone(timezone.utc)
        if event.end is None:
            return start.strftime("%H:%M UTC")
        end = event.end.astimezone(timezone.utc)
        if end.date() == start.date():
            return f"{start:%H:%M}–{end:%H:%M} UTC"
        return f"{start:%H:%M} UTC – {end:%d.%m %H:%M} UTC"

    def _url_at(self, x: int, y: int) -> str:
        try:
            index = self.text.index(f"@{x},{y}")
        except tk.TclError:
            return ""
        for tag in self.text.tag_names(index):
            url = self._link_urls.get(tag)
            if url:
                return url
        return ""

    def _on_click(self, event: tk.Event) -> str | None:
        url = self._url_at(event.x, event.y)
        if not url:
            return None
        self._open(url)
        return "break"

    def _on_motion(self, event: tk.Event) -> None:
        self.text.configure(
            cursor="hand2" if self._url_at(event.x, event.y) else ""
        )

    def _open(self, url: str) -> None:
        try:
            webbrowser.open(url)
        except Exception as exc:  # noqa: BLE001 - браузер может быть недоступен
            messagebox.showerror(
                tr("Ссылка"),
                f"{tr(KEYS[765])}{exc}",
                parent=self,
            )

    def _center(self, master: tk.Misc) -> None:
        width = self.winfo_width()
        height = self.winfo_height()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + (master.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def destroy(self) -> None:
        for attribute in ("_poll_job", "_focus_job"):
            job = getattr(self, attribute, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, attribute, None)
        if getattr(self.app, "_contest_window", None) is self:
            self.app._contest_window = None
        super().destroy()


# ---------------------------------------------------------------------------
# Запуск
# ---------------------------------------------------------------------------

_INSTANCE_MUTEX = None


def _acquire_single_instance() -> bool:
    """Windows named mutex: не разрешать две копии одного и того же EXE.

    Возвращает False, если экземпляр уже запущен (защищает распаковку
    PyInstaller onefile от гонок при повторном запуске).
    """
    global _INSTANCE_MUTEX
    if sys.platform != "win32":
        return True
    try:
        target = Path(
            sys.executable if getattr(sys, "frozen", False) else sys.argv[0]
        ).resolve()
        key = hashlib.sha1(str(target).encode("utf-8")).hexdigest()[:16]
        name = f"Local\\UD6AUO_Instance_{key}"
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            return True
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        _INSTANCE_MUTEX = handle
        return True
    except Exception:  # noqa: BLE001 - не мешать запуску при сбое API
        return True


def _enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def default_db_path() -> Path:
    """Путь к базе по умолчанию: рядом с программой или exe."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().with_name(DB_FILENAME)
    return Path(__file__).resolve().with_name(DB_FILENAME)


class QuickActionsDialog(tk.Toplevel):
    """Палитра команд: фильтр по названию и запуск действия по Enter."""

    def __init__(self, app: "RadioLogApp") -> None:
        super().__init__(app.root)
        self.app = app
        self.title(tr("Быстрые действия"))
        self.resizable(False, False)
        self.transient(app.root)
        palette = app.palette
        self.configure(bg=palette["bg"])
        frame = tk.Frame(self, bg=palette["bg"], padx=10, pady=10)
        frame.pack(fill="both", expand=True)

        self.entry = tk.Entry(
            frame, bg=palette["field"], fg=palette["fg"],
            insertbackground=palette["fg"], relief="flat",
            font=(app.family, 11),
        )
        self.entry.pack(fill="x")
        self.entry.focus_set()
        hint = tk.Label(
            frame, text=tr("Введите название действия и нажмите Enter"),
            bg=palette["bg"], fg=palette["muted"], anchor="w",
        )
        hint.pack(fill="x", pady=(4, 2))

        list_frame = tk.Frame(frame, bg=palette["bg"])
        list_frame.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(
            list_frame, bg=palette["field"], fg=palette["fg"],
            selectbackground=palette["select_bg"],
            selectforeground=palette["select_fg"],
            activestyle="none", relief="flat", height=12,
            font=(app.family, 10),
        )
        self.listbox.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(list_frame, command=self.listbox.yview)
        scroll.pack(side="right", fill="y")
        self.listbox.configure(yscrollcommand=scroll.set)

        self.actions: list[tuple[str, str | Callable]] = self._build_actions()
        self.filtered = list(self.actions)
        self._render()

        self.entry.bind("<KeyRelease>", lambda _e: self._filter())
        self.entry.bind("<Down>", lambda _e: self._move(1))
        self.entry.bind("<Up>", lambda _e: self._move(-1))
        self.entry.bind("<Return>", self._run)
        self.listbox.bind("<Double-Button-1>", self._run)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<FocusOut>", lambda _e: self.destroy())
        self.update_idletasks()
        x = app.root.winfo_rootx() + (app.root.winfo_width() - self.winfo_reqwidth()) // 2
        y = app.root.winfo_rooty() + 80
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        apply_title_bar_theme(self, app.dark_theme)

    def _build_actions(self) -> list[tuple[str, Callable]]:
        app = self.app
        items = [
            ("Новое QSO", "add_qso"),
            ("Изменить QSO…", "edit_qso"),
            ("Удалить QSO", "delete_qso"),
            ("Обновить список", "refresh"),
            ("Статистика…", "show_stats"),
            ("Карта и расстояние…", "show_map"),
            ("Прогноз прохождения (КВ/УКВ)…", "show_propagation"),
            ("Моя станция…", "show_station_settings"),
            ("Профили станции…", "show_station_profiles"),
            ("Настройки поиска позывных…", "show_lookup_settings"),
            ("Настройки трансивера (CAT)…", "show_g90_settings"),
            ("Подключить / отключить CAT", "toggle_rig"),
            ("Настройки JTDX…", lambda: JTDXSettingsDialog(app.root, app.settings)),
            ("WSJT-X / JTDX UDP: включить / выключить", "toggle_udp"),
            ("Настройки UDP…", "show_udp_settings"),
            ("Приём QSO с телефона: включить / выключить", "toggle_phone_sync"),
            ("Настройки приёма с телефона…", "show_phone_sync_settings"),
            ("Кластеры…", "show_cluster"),
            ("DX-кластер: включить / выключить", "toggle_cluster"),
            ("Настройки DX-кластера…", "show_cluster_settings"),
            ("Импорт ADIF…", "import_adif"),
            ("Экспорт в ADIF…", "export_adif"),
            ("Экспорт в CSV…", "export_csv"),
            ("Отправить в HamLog.online…", "upload_to_hamlog"),
            ("Резервная копия базы…", "backup_database"),
            ("Добавить демо-данные", "load_demo"),
            ("Следующая тема", "cycle_theme"),
            ("Краткое руководство", "show_manual"),
            ("Контесты и соревнования…", "show_contests"),
            ("Проверить обновления…", lambda: app.check_updates(True)),
            ("Настройки обновлений…", "show_update_settings"),
            ("О программе", "show_about"),
            ("Выход", "on_close"),
        ]
        return [(label, command) for label, command in items]

    def _render(self) -> None:
        self.listbox.delete(0, "end")
        for label, _command in self.filtered:
            self.listbox.insert("end", tr(label))
        if self.filtered:
            self.listbox.selection_set(0)
            self.listbox.see(0)

    def _filter(self) -> None:
        query = self.entry.get().strip().casefold()
        if not query:
            self.filtered = list(self.actions)
        else:
            self.filtered = [
                (label, command) for label, command in self.actions
                if query in tr(label).casefold() or query in label.casefold()
            ]
        self._render()

    def _move(self, delta: int) -> str:
        if not self.filtered:
            return "break"
        current = self.listbox.curselection()
        index = int(current[0]) if current else 0
        size = len(self.filtered)
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set((index + delta) % size)
        self.listbox.see((index + delta) % size)
        return "break"

    def _run(self, _event=None) -> None:
        selected = self.listbox.curselection()
        if not selected:
            return
        _label, command = self.filtered[int(selected[0])]
        self.destroy()
        if isinstance(command, str):
            getattr(self.app, command)()
        else:
            command()


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if "--self-update" in args_list:
        index = args_list.index("--self-update")
        if index + 1 < len(args_list):
            return run_updater(args_list[index + 1])

    set_language(LookupSettings.load().language)
    if not _acquire_single_instance():
        try:
            ctypes.windll.user32.MessageBoxW(
                None, tr("Журнал уже запущен."), tr(APP_NAME), 0x40
            )
        except Exception:  # noqa: BLE001
            pass
        return 0
    parser = argparse.ArgumentParser(description=tr(APP_NAME))
    parser.add_argument(
        "--db", help=tr("путь к файлу базы данных SQLite "
        "(по умолчанию radio_log.db рядом с программой)")
    )
    args = parser.parse_args(argv)

    if args.db:
        db_path = Path(args.db).expanduser()
    else:
        db_path = default_db_path()

    _enable_dpi_awareness()
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72.0)
    except tk.TclError:
        pass

    try:
        app = RadioLogApp(root, db_path)
    except Exception as exc:
        messagebox.showerror(
            tr("Ошибка запуска"), f"{tr(KEYS[766])}{exc}"
        )
        root.destroy()
        return 1

    app.maybe_autoconnect()
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
