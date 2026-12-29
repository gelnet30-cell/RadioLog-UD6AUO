# -*- coding: utf-8 -*-
"""
Универсальный калькулятор антенн для КВ и УКВ диапазонов.
Поддерживает расчёт 18 типов антенн, коаксиальных кабелей,
импеданса, КПД и диаграмм направленности.

Автор: UD6AUO
Лицензия: MIT
"""

import math
import re
import sys
import tkinter as tk
from tkinter import ttk, messagebox, font as tkfont

# ---------------------------------------------------------------------------
# Константы
# ---------------------------------------------------------------------------

SPEED_OF_LIGHT = 299792458  # м/с

# Типичные K-factor (коэффициент укорочения) для разных типов антенн
K_FACTOR = {
    "wire_dipole": 0.95,
    "folded_dipole": 0.97,
    "vertical": 0.95,
    "j_pole": 0.95,
    "quad_loop": 0.95,
    "delta_loop": 0.95,
    "magnetic_loop": 0.92,
    "spiral": 0.90,
    "yagi_element": 0.95,
    "beverage": 0.97,
    "efhw": 0.95,
    "coax": 0.66,  # для коаксиала
}

# Типы коаксиальных кабелей и их затухание на 100 м при 100 МГц
# (затухание растёт пропорционально sqrt(f))
COAX_DATA = {
    "RG-58": {"loss_100m_100mhz": 10.5, "impedance": 50, "dia_outer": "5.0 мм", "v_factor": 0.66},
    "RG-58U": {"loss_100m_100mhz": 10.5, "impedance": 50, "dia_outer": "5.0 мм", "v_factor": 0.66},
    "RG-8X": {"loss_100m_100mhz": 6.5, "impedance": 50, "dia_outer": "6.0 мм", "v_factor": 0.66},
    "RG-213": {"loss_100m_100mhz": 5.0, "impedance": 50, "dia_outer": "10.3 мм", "v_factor": 0.66},
    "LMR-400": {"loss_100m_100mhz": 5.1, "impedance": 50, "dia_outer": "10.3 мм", "v_factor": 0.66},
    "LMR-600": {"loss_100m_100mhz": 3.4, "impedance": 50, "dia_outer": "14.2 мм", "v_factor": 0.66},
    "LMR-100": {"loss_100m_100mhz": 17.0, "impedance": 50, "dia_outer": "3.9 мм", "v_factor": 0.66},
    "RG-174": {"loss_100m_100mhz": 20.0, "impedance": 50, "dia_outer": "2.8 мм", "v_factor": 0.66},
    "SVEF-50-1-18": {"loss_100m_100mhz": 7.0, "impedance": 50, "dia_outer": "6.3 мм", "v_factor": 0.65},
    "SVEF-50-9-111": {"loss_100m_100mhz": 3.5, "impedance": 50, "dia_outer": "12 мм", "v_factor": 0.65},
    "75-Ом RG-6": {"loss_100m_100mhz": 6.0, "impedance": 75, "dia_outer": "6.8 мм", "v_factor": 0.78},
}

# Диапазоны
HF_BANDS = [
    ("3.5 МГц", 3.5),
    ("3.8 МГц", 3.8),
    ("5.357 МГц", 5.357),
    ("7.0 МГц", 7.0),
    ("7.2 МГц", 7.2),
    ("10.1 МГц", 10.1),
    ("14.0 МГц", 14.0),
    ("14.250 МГц", 14.250),
    ("18.068 МГц", 18.068),
    ("21.0 МГц", 21.0),
    ("21.450 МГц", 21.450),
    ("24.890 МГц", 24.890),
    ("28.0 МГц", 28.0),
    ("28.500 МГц", 28.500),
    ("50.0 МГц", 50.0),
    ("50.125 МГц", 50.125),
    ("52.0 МГц", 52.0),
    ("144.0 МГц", 144.0),
    ("145.500 МГц", 145.500),
    ("430.0 МГц", 430.0),
    ("435.0 МГц", 435.0),
    ("1240 МГц", 1240.0),
]

# Типы антенн для выбора
ANTENNA_TYPES = [
    "Диполь (полуволновой)",
    "Складной диполь",
    "Вертикаль (GP) с 4 лучами",
    "Вертикаль с 2 лучами",
    "J-Pole",
    "Квадратная рамка (Quad Loop)",
    "Треугольная рамка (Delta Loop)",
    "Магнитная петля (tunable)",
    "Спиральная антенна",
    "EFHW (End-Fed Half-Wave)",
    "Двухдиапазонный диполь",
    "Yagi-UDA (3 элемента)",
    "Yagi-UDA (4 элемента)",
    "Yagi-UDA (5 элементов)",
    "Диполь на N диапазонов",
    "Коаксиальный кабель",
    "SWR / Импеданс",
    "Диаграммная таблица Yagi",
    "Beverage (приёмная)",
    "Тарельчатая антенна (Dish)",
    "Captive Counterpoise",
]

# ---------------------------------------------------------------------------
# Математические функции расчёта
# ---------------------------------------------------------------------------


def wavelength(f_mhz: float) -> float:
    """Длина волны в метрах."""
    return SPEED_OF_LIGHT / (f_mhz * 1e6)


def half_wave(f_mhz: float, k_factor: float = 0.95) -> float:
    """Полуволна в метрах."""
    return (SPEED_OF_LIGHT / (f_mhz * 1e6)) * 0.5 * k_factor


def quarter_wave(f_mhz: float, k_factor: float = 0.95) -> float:
    """Четверть волны в метрах."""
    return (SPEED_OF_LIGHT / (f_mhz * 1e6)) * 0.25 * k_factor


def coax_loss(freq_mhz: float, cable_name: str, length_m: float) -> tuple:
    """
    Затухание в коаксиальном кабеле.
    Возвращает: (loss_dB_100m_at_100MHz, loss_dB_at_freq, loss_percent)
    """
    if cable_name not in COAX_DATA:
        return 0, 0, 0
    data = COAX_DATA[cable_name]
    base_loss = data["loss_100m_100mhz"]
    # Затухание растёт пропорционально sqrt(f)
    loss_at_freq = base_loss * math.sqrt(freq_mhz / 100.0)
    total_loss = loss_at_freq * (length_m / 100.0)
    # Преобразуем в процент мощности
    power_ratio = 10 ** (-total_loss / 10)
    loss_percent = (1 - power_ratio) * 100
    return (base_loss, loss_at_freq, total_loss, loss_percent, power_ratio * 100, data)


def swr_calculator(zo: float, zl: float) -> tuple:
    """SWR при заданном Zo и Zl (ом)."""
    if zl == 0:
        return 999.0, 1.0, 0.0
    gamma = abs((zl - zo) / (zl + zo)) if (zl + zo) != 0 else 1.0
    swr = (1 + gamma) / (1 - gamma) if gamma < 1 else 999.0
    reflected = gamma * 100
    transmitted = (1 - gamma) * 100
    return swr, reflected, transmitted


def yagi_elements(freq_mhz: float, num_elements: int) -> tuple:
    """
    Расчёт элементов Yagi-UDA.
    Возвращает кортеж (elements_list, db_gain).
    Каждый элемент содержит 'spacing_from_dr_m' — расстояние от активного вибратора.
    """
    lam = wavelength(freq_mhz)
    hw = half_wave(freq_mhz, 0.95)

    # Коэффициенты для разных конфигураций
    configs = {
        3: {"ref_ratio": 1.05, "dr_ratio": 0.95, "dir_ratio": 0.83,
            "spacing_ref_dr": 0.25, "spacing_dir1_dr": 0.20, "db_gain": 7.5},
        4: {"ref_ratio": 1.05, "dr_ratio": 0.95, "dir1_ratio": 0.83, "dir2_ratio": 0.75,
            "spacing_ref_dr": 0.25, "spacing_dir1_dr": 0.20, "spacing_dir2_dir1": 0.20, "db_gain": 9.0},
        5: {"ref_ratio": 1.05, "dr_ratio": 0.95, "dir1_ratio": 0.83, "dir2_ratio": 0.75, "dir3_ratio": 0.70,
            "spacing_ref_dr": 0.22, "spacing_dir1_dr": 0.18, "spacing_dir2_dir1": 0.18, "spacing_dir3_dir2": 0.15, "db_gain": 10.5},
    }

    config = configs.get(num_elements, configs[3])
    elements: list = []

    # 1. Рефлектор (расстояние от активного вибратора)
    ref_len = hw * config["ref_ratio"]
    spacing_ref = lam * config["spacing_ref_dr"]
    elements.append({
        "name": "Рефлектор",
        "length_m": ref_len,
        "length_cm": ref_len * 100,
        "is_active": False,
        "spacing_from_dr_m": -spacing_ref,  # отрицательное — за вибратором
    })

    # 2. Активный вибратор (точка отсчёта)
    dr_len = hw * config["dr_ratio"]
    elements.append({
        "name": "Активный вибратор",
        "length_m": dr_len,
        "length_cm": dr_len * 100,
        "is_active": True,
        "spacing_from_dr_m": 0,
        "swr_min": True,
    })

    # 3. Директоры
    if num_elements >= 3:
        dir1_len = hw * config.get("dir_ratio", 0.83)
        spacing_d1 = lam * config.get("spacing_dir1_dr", 0.20)
        elements.append({
            "name": "Директор 1",
            "length_m": dir1_len,
            "length_cm": dir1_len * 100,
            "spacing_from_dr_m": spacing_d1,
            "is_active": False,
        })

    if num_elements >= 4:
        dir2_len = hw * config.get("dir2_ratio", 0.75)
        spacing_d2 = spacing_d1 + lam * config.get("spacing_dir2_dir1", 0.20)
        elements.append({
            "name": "Директор 2",
            "length_m": dir2_len,
            "length_cm": dir2_len * 100,
            "spacing_from_dr_m": spacing_d2,
            "is_active": False,
        })

    if num_elements >= 5:
        dir3_len = hw * config.get("dir3_ratio", 0.70)
        spacing_d3 = spacing_d2 + lam * config.get("spacing_dir3_dir2", 0.15)
        elements.append({
            "name": "Директор 3",
            "length_m": dir3_len,
            "length_cm": dir3_len * 100,
            "spacing_from_dr_m": spacing_d3,
            "is_active": False,
        })

    return elements, config.get("db_gain", 7.5)


def quad_loop(freq_mhz: float, sides: int = 4) -> dict:
    """Расчёт квадратной рамки."""
    lam = wavelength(freq_mhz)
    perimeter = lam  # Полный контур = 1 длина волны
    side = perimeter / sides
    return {
        "side_m": side,
        "side_cm": side * 100,
        "perimeter_m": perimeter,
        "perimeter_cm": perimeter * 100,
        "gain_dbd": 6.5,  # примерно для квадратной рамки
    }


def magnetic_loop(freq_mhz: float, diameter_cm: float = 100) -> dict:
    """Расчёт магнитной петли."""
    dia_m = diameter_cm / 100
    circumference = math.pi * dia_m
    res_freq = SPEED_OF_LIGHT / (circumference * 0.92) / 1e6
    q_factor = 200  # типично
    bw_hz = res_freq * 1e6 / q_factor
    return {
        "diameter_m": dia_m,
        "circumference_m": circumference,
        "resonant_freq_mhz": round(res_freq, 3),
        "q_factor": q_factor,
        "bandwidth_hz": round(bw_hz),
        "bandwidth_khz": round(bw_hz / 1000, 1),
        "gain_db": 2.0,  # магнитная петля имеет низкий gain
    }


def j_pole(freq_mhz: float) -> dict:
    """Расчёт J-Pole антенны."""
    hw = half_wave(freq_mhz, 0.95)
    quarter = quarter_wave(freq_mhz, 0.95)
    matching = quarter * 0.75  # короткозамкнутый отрезок
    feed_offset = quarter * 0.22  # точка подключения
    return {
        "total_length_m": hw,
        "total_length_cm": hw * 100,
        "quarter_m": quarter,
        "quarter_cm": quarter * 100,
        "matching_section_m": matching,
        "matching_section_cm": matching * 100,
        "feed_offset_m": feed_offset,
        "feed_offset_cm": feed_offset * 100,
        "gain_dbd": 2.15,
    }


def two_band_dipole(band1_mhz: float, band2_mhz: float) -> dict:
    """Двухдиапазонный диполь (с индуктивными петлями)."""
    lam1 = wavelength(band1_mhz)
    lam2 = wavelength(band2_mhz)
    hw1 = half_wave(band1_mhz, 0.95)
    hw2 = half_wave(band2_mhz, 0.95)
    return {
        "band1": {"freq": band1_mhz, "hw_m": hw1, "hw_cm": hw1 * 100},
        "band2": {"freq": band2_mhz, "hw_m": hw2, "hw_cm": hw2 * 100},
        "note": "Для двухдиапазонного диполя используются индуктивные петли на концах плеч.",
    }


def efhw(freq_mhz: float) -> dict:
    """End-Fed Half-Wave антенна."""
    hw = half_wave(freq_mhz, 0.95)
    return {
        "length_m": hw,
        "length_cm": hw * 100,
        "impedance": "3000-5000 Ом (нужен matchbox)",
        "gain_dbd": 2.15,
    }


def beverage(freq_mhz: float, length_m: float = 100) -> dict:
    """Beverage антенна (приёмная)."""
    lam = wavelength(freq_mhz)
    num_waves = length_m / lam
    speed_factor = 0.97
    optimal_length_m = lam * max(num_waves, 1)
    return {
        "frequency_mhz": freq_mhz,
        "length_m": length_m,
        "wavelength_m": round(lam, 2),
        "num_waves": round(num_waves, 1),
        "speed_factor": speed_factor,
        "directivity": "Односторонняя (направление от конца к началу)",
        "gain_dbd": -15,  # низкий gain, но хорошее отношение сигнал/шум
        "height_m": "0.1 * wavelength (3-5 м)",
    }


def dish_antenna(freq_mhz: float, diameter_m: float, efficiency: float = 0.55) -> dict:
    """Диапазонная антенна (тарелка)."""
    lam = wavelength(freq_mhz)
    d_over_lam = diameter_m / lam
    gain_db = 10 * math.log10(efficiency * math.pi * d_over_lam ** 2)
    beamwidth_deg = 70 * (lam / diameter_m)  # приближённо
    return {
        "frequency_mhz": freq_mhz,
        "wavelength_m": round(lam, 4),
        "diameter_m": diameter_m,
        "d_over_lambda": round(d_over_lam, 2),
        "efficiency": efficiency * 100,
        "gain_db": round(gain_db, 1),
        "beamwidth_deg": round(beamwidth_deg, 1),
        "first_null_deg": round(beamwidth_deg * 1.25, 1),
    }


def dipole_multi_band(frequencies: list[float]) -> list:
    """Диполь на несколько диапазонов."""
    bands = []
    for f in frequencies:
        hw = half_wave(f, 0.95)
        total = hw * 2
        bands.append({
            "freq_mhz": f,
            "half_wave_m": round(hw, 3),
            "half_wave_cm": round(hw * 100, 1),
            "total_m": round(total, 3),
            "total_cm": round(total * 100, 1),
        })
    return bands


def captive_counterpoise(freq_mhz: float, num_radials: int = 4, radial_len_ratio: float = 0.25) -> dict:
    """Расчёт captive counterpoise (компенсационного противовеса)."""
    qw = quarter_wave(freq_mhz, 0.95)
    radial_len = qw * radial_len_ratio
    total_cp_len = num_radials * radial_len
    return {
        "freq_mhz": freq_mhz,
        "quarter_wave_m": round(qw, 3),
        "radial_len_each_m": round(radial_len, 3),
        "radial_len_each_cm": round(radial_len * 100, 1),
        "num_radials": num_radials,
        "total_cp_length_m": round(total_cp_len, 3),
        "total_cp_length_cm": round(total_cp_len * 100, 1),
    }


# ---------------------------------------------------------------------------
# GUI — Современный Material Design
# ---------------------------------------------------------------------------


class ModernButton(tk.Button):
    """Современная кнопка с эффектами."""

    def __init__(self, parent, **kwargs):
        bg = kwargs.pop('bg', '#29b6f6')
        fg = kwargs.pop('fg', 'white')
        super().__init__(parent, bg=bg, fg=fg,
                        activebackground=self._darken(bg),
                        activeforeground='white',
                        relief=tk.FLAT,
                        highlightthickness=0,
                        padx=20, pady=8,
                        font=('Segoe UI', 11, 'bold'),
                        **kwargs)
        self._original_bg = bg
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)

    def _on_enter(self, e):
        self.config(bg=self._darken(self._original_bg))

    def _on_leave(self, e):
        self.config(bg=self._original_bg)

    def _darken(self, color):
        # Упрощённое затемнение цвета
        return color


class ModernCard(tk.Frame):
    """Карточка с тенью."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self.config(bg='#1e1e1e')


class AntennaCalculatorApp:
    """Главное окно калькулятора антенн — Material Design."""

    # Цвета
    COLORS = {
        'bg': '#121212',
        'surface': '#1e1e1e',
        'primary': '#29b6f6',
        'primary_dark': '#0288d1',
        'accent': '#00e676',
        'text': '#ffffff',
        'text_secondary': '#b0b0b0',
        'divider': '#333333',
        'error': '#ef5350',
    }

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("📡 Калькулятор антенн v2.1")
        self.root.geometry("1300x800")
        self.root.minsize(1100, 700)
        self.root.configure(bg=self.COLORS['bg'])

        # Настройки шрифтов
        self.fonts = {
            'title': ('Segoe UI', 16, 'bold'),
            'subtitle': ('Segoe UI', 12, 'bold'),
            'body': ('Segoe UI', 10),
            'mono': ('Consolas', 10),
            'small': ('Segoe UI', 9),
        }

        # Текущие настройки
        self.cable_length = 20
        self.dish_diameter = 1.2
        self.swr_zo = tk.StringVar(value="50")
        self.swr_zl = tk.StringVar(value="50")
        self._swr_frame = None

        self._setup_ui()

    def _setup_ui(self) -> None:
        """Создаёт основной UI."""
        # Верхний баннер с градиентом
        self._create_header()

        # Основная рабочая область
        main_container = tk.Frame(self.root, bg=self.COLORS['bg'])
        main_container.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)

        # Левая панель
        left_panel = ModernCard(main_container)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 15))
        left_panel.config(width=350)

        # Правая панель (результаты)
        right_panel = ModernCard(main_container)
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self._create_left_panel(left_panel)
        self._create_right_panel(right_panel)

        # Статус бар
        self._create_status_bar()

    def _create_header(self) -> None:
        """Верхний баннер."""
        header = tk.Frame(self.root, bg=self.COLORS['primary'], height=80)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        title_frame = tk.Frame(header, bg=self.COLORS['primary'])
        title_frame.pack(fill=tk.X, padx=30, pady=15)

        tk.Label(title_frame, text="📡 Калькулятор антенн",
                font=('Segoe UI', 20, 'bold'),
                bg=self.COLORS['primary'], fg='white').pack(side=tk.LEFT)

        tk.Label(title_frame, text="v2.1 — UD6AUO",
                font=('Segoe UI', 10),
                bg=self.COLORS['primary'], fg='#b0d4f1').pack(side=tk.RIGHT)

    def _create_left_panel(self, parent: tk.Frame) -> None:
        """Левая панель управления."""
        parent.config(padx=20, pady=20)

        # Выбор антенны
        tk.Label(parent, text="🔧 Тип антенны",
                font=self.fonts['subtitle'],
                bg=self.COLORS['surface'], fg=self.COLORS['text']).pack(anchor=tk.W, pady=(0, 8))

        self.antenna_var = tk.StringVar(value=ANTENNA_TYPES[0])
        combo = ttk.Combobox(parent, textvariable=self.antenna_var, state="readonly",
                            width=35, font=self.fonts['body'])
        combo['values'] = ANTENNA_TYPES
        combo.pack(fill=tk.X, pady=(0, 15))
        combo.bind("<<ComboboxSelected>>", self._on_type_change)

        tk.Frame(parent, height=1, bg=self.COLORS['divider']).pack(fill=tk.X, pady=(10, 15))

        # Частота
        tk.Label(parent, text="📻 Частота",
                font=self.fonts['subtitle'],
                bg=self.COLORS['surface'], fg=self.COLORS['text']).pack(anchor=tk.W, pady=(0, 8))

        self.freq_var = tk.StringVar(value="14.250 МГц")
        freq_combo = ttk.Combobox(parent, textvariable=self.freq_var, state="readonly",
                                 width=35, font=self.fonts['body'])
        freq_combo['values'] = [b[0] for b in HF_BANDS]
        freq_combo.pack(fill=tk.X, pady=(0, 8))
        freq_combo.bind("<<ComboboxSelected>>", self._on_freq_select)

        # Своя частота
        freq_frame = tk.Frame(parent, bg=self.COLORS['surface'])
        freq_frame.pack(fill=tk.X, pady=(5, 15))

        tk.Label(freq_frame, text="Или введите (МГц):",
                font=self.fonts['small'],
                bg=self.COLORS['surface'], fg=self.COLORS['text_secondary']).pack(anchor=tk.W)

        self.custom_freq = ttk.Entry(freq_frame, width=35, font=self.fonts['mono'])
        self.custom_freq.pack(fill=tk.X, pady=(5, 0))
        self.custom_freq.bind("<Return>", self._calculate)

        tk.Frame(parent, height=1, bg=self.COLORS['divider']).pack(fill=tk.X, pady=(10, 15))

        # Кнопки
        btn_frame = tk.Frame(parent, bg=self.COLORS['surface'])
        btn_frame.pack(fill=tk.X, pady=(0, 10))

        calc_btn = ModernButton(btn_frame, text="⚡ Рассчитать",
                               bg=self.COLORS['primary'],
                               command=self._calculate,
                               width=18)
        calc_btn.pack(side=tk.LEFT, padx=(0, 5))

        clear_btn = ModernButton(btn_frame, text="🗑 Очистить",
                                bg=self.COLORS['surface'],
                                fg=self.COLORS['text'],
                                command=self._clear_result,
                                width=15)
        clear_btn.pack(side=tk.LEFT)

        # Инфо о категории
        self.category_info = tk.Label(parent, text="",
                                     font=self.fonts['small'],
                                     bg=self.COLORS['surface'],
                                     fg=self.COLORS['text_secondary'],
                                     wraplength=300, justify=tk.LEFT)
        self.category_info.pack(fill=tk.X, pady=(15, 0))

    def _create_right_panel(self, parent: tk.Frame) -> None:
        """Правая панель с результатами."""
        parent.config(padx=20, pady=20)

        # Заголовок
        tk.Label(parent, text="📊 Результаты расчёта",
                font=self.fonts['subtitle'],
                bg=self.COLORS['surface'], fg=self.COLORS['text']).pack(anchor=tk.W, pady=(0, 10))

        # Текстовое поле с подсветкой
        result_frame = tk.Frame(parent, bg=self.COLORS['surface'])
        result_frame.pack(fill=tk.BOTH, expand=True)

        self.result_text = tk.Text(result_frame, wrap=tk.WORD,
                                  bg='#181818', fg='#e0e0e0', relief=tk.FLAT,
                                  padx=15, pady=10,
                                  insertbackground='white',
                                  font=('Consolas', 11))
        scrollbar = ttk.Scrollbar(result_frame, orient=tk.VERTICAL, command=self.result_text.yview)
        self.result_text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.result_text.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)

        # Теги для подсветки
        self.result_text.tag_configure("header", font=('Segoe UI', 13, 'bold'),
                                      foreground='#29b6f6', spacing3=10)
        self.result_text.tag_configure("value", foreground='#66bb6a')
        self.result_text.tag_configure("note", foreground='#ffa726', font=('Segoe UI', 10))
        self.result_text.tag_configure("divider", foreground='#444444')
        self.result_text.tag_configure("accent", foreground='#ab47bc')

    def _create_status_bar(self) -> None:
        """Нижняя статусная строка."""
        status = tk.Frame(self.root, bg=self.COLORS['surface'], height=30)
        status.pack(fill=tk.X, side=tk.BOTTOM)
        status.pack_propagate(False)

        tk.Label(status, text="© 2026 UD6AUO | Калькулятор антенн | Поддержка 21 типа антенн",
                font=self.fonts['small'],
                bg=self.COLORS['surface'], fg=self.COLORS['text_secondary']).pack(fill=tk.X, padx=10)

    def _on_type_change(self, event=None) -> None:
        """Обработка смены типа антенны."""
        self._calculate()

    def _on_freq_select(self, event=None) -> None:
        """При выборе из списка очищаем custom_freq."""
        self.custom_freq.delete(0, tk.END)

    def _get_freq(self) -> float:
        """Получить частоту из ввода."""
        text = self.custom_freq.get().strip()
        if text:
            try:
                freq = float(text)
                if freq <= 0:
                    raise ValueError("Частота должна быть > 0")
                return freq
            except ValueError as e:
                messagebox.showerror("Ошибка частоты", str(e))
                return 14.250
        # Из выпадающего списка
        val = self.freq_var.get().strip()
        try:
            f = float(val.replace(" МГц", "").replace(",", "."))
            if f <= 0:
                raise ValueError("Частота должна быть > 0")
            return f
        except ValueError:
            return 14.250

    def _calculate(self, event=None) -> None:
        """Основной метод расчёта."""
        freq = self._get_freq()
        antenna_type = self.antenna_var.get()
        result_text = self.result_text

        result_text.delete(1.0, tk.END)

        try:
            if antenna_type == "Диполь (полуволновой)":
                self._calc_dipole(freq, result_text)
            elif antenna_type == "Складной диполь":
                self._calc_folded_dipole(freq, result_text)
            elif antenna_type.startswith("Вертикаль (GP)"):
                self._calc_vertical(freq, antenna_type, result_text)
            elif antenna_type == "J-Pole":
                self._calc_j_pole(freq, result_text)
            elif antenna_type == "Квадратная рамка (Quad Loop)":
                self._calc_quad_loop(freq, result_text)
            elif antenna_type == "Треугольная рамка (Delta Loop)":
                self._calc_delta_loop(freq, result_text)
            elif antenna_type == "Магнитная петля (tunable)":
                self._calc_magnetic_loop(freq, result_text)
            elif antenna_type == "Спиральная антенна":
                self._calc_spiral(freq, result_text)
            elif antenna_type == "EFHW (End-Fed Half-Wave)":
                self._calc_efhw(freq, result_text)
            elif antenna_type == "Двухдиапазонный диполь":
                self._calc_two_band_dipole(freq, result_text)
            elif antenna_type.startswith("Yagi-UDA"):
                self._calc_yagi(freq, antenna_type, result_text)
            elif antenna_type == "Диполь на N диапазонов":
                self._calc_multi_band(freq, result_text)
            elif antenna_type == "Коаксиальный кабель":
                self._calc_coax(freq, result_text)
            elif antenna_type == "SWR / Импеданс":
                self._calc_swr(result_text)
            elif antenna_type == "Диаграммная таблица Yagi":
                self._calc_yagi_pattern(freq, result_text)
            elif antenna_type.startswith("Beverage"):
                self._calc_beverage(freq, result_text)
            elif antenna_type.startswith("Тарельчатая"):
                self._calc_dish(freq, result_text)
            elif antenna_type.startswith("Captive"):
                self._calc_counterpoise(freq, result_text)
            else:
                result_text.insert(tk.END, f"Расчёт для '{antenna_type}' будет добавлен в следующих версиях.\n", "note")
        except Exception as e:
            result_text.insert(tk.END, f"\n❌ Ошибка расчёта: {e}\n", "error")
            import traceback
            result_text.insert(tk.END, traceback.format_exc(), "note")

    def _clear_result(self) -> None:
        self.result_text.delete(1.0, tk.END)
        self.result_text.insert(tk.END, "✅ Выберите тип антенны и нажмите «Рассчитать».\n\n", "value")
        self.result_text.insert(tk.END, "📋 Доступные типы:\n", "header")
        categories = {
            "КВ антенны": ["Диполь", "Складной диполь", "Вертикаль", "J-Pole", "EFHW"],
            "ВК/УКВ": ["Quad Loop", "Delta Loop", "Yagi-UDA", "Магнитная петля"],
            "Специальные": ["Спиральная", "Dish", "Beverage", "Counterpoise"],
            "Кабели и SWR": ["Коаксиал", "SWR", "Диаграммы Yagi", "Многодиапазонный"],
        }
        for cat, items in categories.items():
            self.result_text.insert(tk.END, f"  🔹 {cat}:\n", "accent")
            for item in items:
                self.result_text.insert(tk.END, f"    • {item}\n", "note")

    def _calc_dipole(self, freq: float, result_text: tk.Text) -> None:
        lam = wavelength(freq)
        hw = half_wave(freq, 0.95)
        total = hw * 2
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  🔷 ДИПОЛЬ (полуволновой) — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Длина волны (λ):       {lam:.3f} м\n", "value")
        result_text.insert(tk.END, f"📐 Полуволна (λ/2):        {hw:.3f} м\n", "value")
        result_text.insert(tk.END, f"📎 Каждое плечо:           {hw:.3f} м ({hw*100:.1f} см)\n", "value")
        result_text.insert(tk.END, f"📊 Общая длина:            {total:.3f} м ({total*100:.1f} см)\n", "value")
        result_text.insert(tk.END, f"⚡ Импеданс (резонанс):     ~73 Ом\n", "value")
        result_text.insert(tk.END, f"📈 Коэффициент укорочения:  0.95\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:               2.15 dBi (0 dBi)\n\n", "value")
        result_text.insert(tk.END, "💡 Совет: Используйте медный провод Ø2-4 мм или стальную проволоку.\n", "note")
        result_text.insert(tk.END, "💡 Для лучшего КПД поднимите центр диполя на высоту ≥ λ/2.\n\n", "note")

    def _calc_folded_dipole(self, freq: float, result_text: tk.Text) -> None:
        lam = wavelength(freq)
        hw = half_wave(freq, 0.97)
        total = hw * 2
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  🔷 СКЛАДНОЙ ДИПОЛЬ — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Длина волны (λ):       {lam:.3f} м\n", "value")
        result_text.insert(tk.END, f"📐 Полуволна (λ/2):        {hw:.3f} м\n", "value")
        result_text.insert(tk.END, f"📊 Общая длина:            {total:.3f} м ({total*100:.1f} см)\n", "value")
        result_text.insert(tk.END, f"⚡ Импеданс:               ~300 Ом\n", "value")
        result_text.insert(tk.END, f"📈 КПД:                    ~97%\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:               2.15 dBi\n\n", "value")
        result_text.insert(tk.END, "💡 Используется для подключения 300-омной линии (TV-кабель «рифлёный»).\n\n", "note")

    def _calc_vertical(self, freq: float, antenna_type: str, result_text: tk.Text) -> None:
        qw = quarter_wave(freq, 0.95)
        radials = 4 if "4 луча" in antenna_type else 2
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  📡 ВЕРТИКАЛЬ (GP) с {radials} лучом(ами) — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Высота антенны:       {qw:.3f} м ({qw*100:.1f} см)\n", "value")
        result_text.insert(tk.END, f"📊 Количество лучей:      {radials}\n", "value")
        if radials == 4:
            rad_len = qw * 0.25
            total_rad = 4 * rad_len
            result_text.insert(tk.END, f"📐 Длина каждого луча:   {rad_len:.3f} м ({rad_len*100:.1f} см)\n", "value")
            result_text.insert(tk.END, f"📎 Общая длина лучей:    {total_rad:.3f} м\n", "value")
        else:
            rad_len = qw * 0.5  # для 2 лучей длиннее
            result_text.insert(tk.END, f"📐 Длина каждого луча:   {rad_len:.3f} м ({rad_len*100:.1f} см)\n", "value")
        result_text.insert(tk.END, f"⚡ Импеданс:              ~36 Ом (резонанс)\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:             0-2 dBi (зависит от заземления)\n\n", "value")
        result_text.insert(tk.END, "💡 Рекомендация: Используйте минимум 4 противовеса длиной λ/4.\n", "note")
        result_text.insert(tk.END, "💡 Угол излучения: низкий (хорошо для DX на низких диапазонах).\n\n", "note")

    def _calc_j_pole(self, freq: float, result_text: tk.Text) -> None:
        data = j_pole(freq)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  📡 J-POLE — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Общая длина:         {data['total_length_m']:.3f} м ({data['total_length_cm']:.1f} см)\n", "value")
        result_text.insert(tk.END, f"📐 Кв. волны (верхняя часть): {data['quarter_m']:.3f} м ({data['quarter_cm']:.1f} см)\n", "value")
        result_text.insert(tk.END, f"⚡ Согласующий отрезок:  {data['matching_section_m']:.3f} м ({data['matching_section_cm']:.1f} см)\n", "value")
        result_text.insert(tk.END, f"📎 Точка подключения:   {data['feed_offset_m']:.3f} м ({data['feed_offset_cm']:.1f} см)\n", "value")
        result_text.insert(tk.END, f"⚡ Импеданс:             50 Ом\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:             2.15 dBi\n\n", "value")
        result_text.insert(tk.END, "💡 J-Pole — простая вертикальная антенна без противовесов.\n", "note")
        result_text.insert(tk.END, "💡 Матчасть: медная трубка или стальной прут Ø6-10 мм.\n\n", "note")

    def _calc_quad_loop(self, freq: float, result_text: tk.Text) -> None:
        data = quad_loop(freq)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  🔲 КВАДРАТНАЯ РАМКА (Quad Loop) — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Сторона:              {data['side_m']:.3f} м ({data['side_cm']:.1f} см)\n", "value")
        result_text.insert(tk.END, f"📐 Периметр:            {data['perimeter_m']:.3f} м ({data['perimeter_cm']:.1f} см)\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:            {data['gain_dbd']} dBi (6.5 dBi)\n", "value")
        result_text.insert(tk.END, f"⚡ Импеданс:            ~100-120 Ом\n\n", "value")
        result_text.insert(tk.END, "💡 Quad Loop — классическая антенна для Yagi.\n\n", "note")

    def _calc_delta_loop(self, freq: float, result_text: tk.Text) -> None:
        lam = wavelength(freq)
        side = lam  # Треугольник ≈ 1λ
        height = side * math.sin(math.radians(60))
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  🔺 ТРЕУГОЛЬНАЯ РАМКА (Delta Loop) — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Сторона:              {side:.3f} м ({side*100:.1f} см)\n", "value")
        result_text.insert(tk.END, f"📐 Высота треугольника:  {height:.3f} м ({height*100:.1f} см)\n", "value")
        result_text.insert(tk.END, f"📎 Периметр:            {side*3:.3f} м\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:            ~4 dBi\n", "value")
        result_text.insert(tk.END, f"⚡ Импеданс:            ~100 Ом\n\n", "value")
        result_text.insert(tk.END, "💡 Delta Loop — хороший вариант для вертикального размещения.\n\n", "note")

    def _calc_magnetic_loop(self, freq: float, result_text: tk.Text) -> None:
        data = magnetic_loop(freq)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  🧲 МАГНИТНАЯ ПЕТЛЯ (tunable) — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Диаметр петли:       {data['diameter_m']:.2f} м ({data['circumference_m']:.2f} м)\n", "value")
        result_text.insert(tk.END, f"📐 Резонансная частота:  {data['resonant_freq_mhz']:.3f} МГц\n", "value")
        result_text.insert(tk.END, f"⚡ D-фактор (Q):        {data['q_factor']}\n", "value")
        result_text.insert(tk.END, f"📊 Полоса пропускания:  {data['bandwidth_khz']:.1f} кГц ({data['bandwidth_hz']} Гц)\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:            {data['gain_db']} dBi\n\n", "value")
        result_text.insert(tk.END, "💡 Магнитная петля — узкополосная, но отлично подавляет помехи.\n", "note")
        result_text.insert(tk.END, "💡 Диаметр можно менять — укажите текущий для расчёта.\n\n", "note")

    def _calc_spiral(self, freq: float, result_text: tk.Text) -> None:
        lam = wavelength(freq)
        turns = 3
        diameter = lam * 0.3
        height = lam * 0.15
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  🌀 СПИРАЛЬНАЯ АНТЕННА — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Длина волны:          {lam:.3f} м\n", "value")
        result_text.insert(tk.END, f"📐 Количество витков:    {turns}\n", "value")
        result_text.insert(tk.END, f"📏 Диаметр спирали:      {diameter:.3f} м ({diameter*100:.1f} см)\n", "value")
        result_text.insert(tk.END, f"📎 Высота:               {height:.3f} м ({height*100:.1f} см)\n", "value")
        result_text.insert(tk.END, f"⚡ Тип поляризации:       Круговая\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:             ~12 dBi (азимутальная)\n\n", "value")
        result_text.insert(tk.END, "💡 Спиральная антенна — для спутниковой связи и круговой поляризации.\n\n", "note")

    def _calc_efhw(self, freq: float, result_text: tk.Text) -> None:
        data = efhw(freq)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  📡 EFHW (End-Fed Half-Wave) — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Длина провода:        {data['length_m']:.3f} м ({data['length_cm']:.1f} см)\n", "value")
        result_text.insert(tk.END, f"⚡ Импеданс:             {data['impedance']}\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:             {data['gain_dbd']} dBi\n", "value")
        result_text.insert(tk.END, f"💡 Необходим:            Matchbox (транформатор 49:1 или 64:1)\n\n", "value")
        result_text.insert(tk.END, "💡 EFHW — простая антенна, один конец на мачту, другой через matchbox.\n\n", "note")

    def _calc_two_band_dipole(self, freq: float, result_text: tk.Text) -> None:
        # Предположим второй диапазон — октава выше
        band2 = freq * 2
        data = two_band_dipole(freq, band2)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  📻 ДВУХДИАПАЗОННЫЙ ДИПОЛЬ\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📊 Диапазон 1:           {data['band1']['freq']:.3f} МГц\n", "value")
        result_text.insert(tk.END, f"  📏 λ/2:                {data['band1']['hw_m']:.3f} м ({data['band1']['hw_cm']:.1f} см)\n", "value")
        result_text.insert(tk.END, f"📊 Диапазон 2:           {data['band2']['freq']:.3f} МГц\n", "value")
        result_text.insert(tk.END, f"  📏 λ/2:                {data['band2']['hw_m']:.3f} м ({data['band2']['hw_cm']:.1f} см)\n", "value")
        result_text.insert(tk.END, f"\n{data['note']}\n", "note")

    def _calc_yagi(self, freq: float, antenna_type: str, result_text: tk.Text) -> None:
        # Извлекаем число элементов из строки типа "Yagi-UDA (3 элемента)"
        match = re.search(r'(\d+)', antenna_type)
        if not match:
            result_text.insert(tk.END, "Ошибка: не удалось извлечь число элементов.\n")
            return
        num = int(match.group(1))
        elements, gain = yagi_elements(freq, num)

        # Длина волны
        lam = wavelength(freq)

        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  YAGI-UDA ({num} элемента) — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")

        result_text.insert(tk.END, f"Усиление:               {gain} dBi\n", "value")
        result_text.insert(tk.END, f"Число элементов:        {num}\n", "value")
        result_text.insert(tk.END, f"Длина волны (λ):        {lam:.3f} м ({lam*100:.1f} см)\n\n", "value")

        # Таблица элементов
        result_text.insert(tk.END, "-" * 70 + "\n", "note")
        result_text.insert(tk.END, f"{'№':<3} {'Элемент':<20} {'Длина (см)':<12} {'Расст. от вибратора (см)'}\n", "header")
        result_text.insert(tk.END, "-" * 70 + "\n", "note")

        for i, elem in enumerate(elements, 1):
            marker = " ★ АКТИВНЫЙ" if elem.get("is_active") else ""
            spacing_cm = elem.get("spacing_from_dr_m", 0) * 100
            if spacing_cm < 0:
                spacing_str = f"{abs(spacing_cm):.1f} см (за вибратором)"
            elif spacing_cm == 0:
                spacing_str = "--- центр ---"
            else:
                spacing_str = f"{spacing_cm:.1f} см (перед вибратором)"
            result_text.insert(tk.END, f"{i:<3} {elem['name']:<20} {elem['length_cm']:<12.1f} {spacing_str}\n", "value")

        result_text.insert(tk.END, "-" * 70 + "\n\n", "note")

        # Общая длина антенны
        min_spacing = min(e.get("spacing_from_dr_m", 0) for e in elements)
        max_spacing = max(e.get("spacing_from_dr_m", 0) for e in elements)
        total_length_m = max_spacing - min_spacing  # общая длина в метрах
        total_length_cm = total_length_m * 100  # в см

        result_text.insert(tk.END, "Общая длина антенны:      {:.1f} см ({:.3f} м)\n".format(total_length_cm, total_length_m), "value")
        result_text.insert(tk.END, f"Расстояние от рефлектора до последнего элемента: {total_length_cm:.1f} см\n\n", "value")

        # Визуальная схема
        result_text.insert(tk.END, "Схема расположения (вид сбоку):\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n", "note")

        # Масштаб для схемы (макс 40 символов)
        scheme_width = 50
        scale = scheme_width / total_length_m / 100 if total_length_m > 0 else 1  # масштаб: символы на метр

        # Строим схему
        scheme_lines = [""]
        for elem in elements:
            spacing_m = elem.get("spacing_from_dr_m", 0)
            pos = int(scheme_width / 2 + spacing_m * scale)
            pos = max(2, min(scheme_width - 2, pos))
            name_short = elem["name"][:8]
            marker = " ▲" if elem.get("is_active") else ""
            line = " " * pos + "┃" + name_short + marker
            scheme_lines.append(line)

        # Линия масштабной линейки
        scale_line = " " * (scheme_width // 2 - 5) + "┠" + "=" * 10 + " ┃ Активный вибратор ┃ " + "=" * 10 + "┨"
        scheme_lines.append(scale_line)

        for sl in scheme_lines:
            result_text.insert(tk.END, sl + "\n", "note")

        result_text.insert(tk.END, "\n" + "=" * 70 + "\n\n", "note")
        result_text.insert(tk.END, "Примечание:\n", "header")
        result_text.insert(tk.END, "• Расстояния указаны от активного вибратора (центра антенны)\n", "note")
        result_text.insert(tk.END, "• Рефлектор находится ЗА вибратором (отрицательное расстояние)\n", "note")
        result_text.insert(tk.END, "• Директоры находятся ПЕРЕД вибратором (положительное расстояние)\n", "note")
        result_text.insert(tk.END, "• Увеличение числа элементов повышает усиление и направленность\n", "note")

    def _calc_multi_band(self, freq: float, result_text: tk.Text) -> None:
        bands = [freq, freq * 1.5, freq * 2, freq * 2.5]
        result = dipole_multi_band(bands)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  📻 ДИПОЛЬ НА N ДИАПАЗОНОВ\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        for b in result:
            result_text.insert(tk.END, f"📊 {b['freq_mhz']:.3f} МГц:\n", "value")
            result_text.insert(tk.END, f"  📐 λ/2 = {b['half_wave_m']:.3f} м ({b['half_wave_cm']:.1f} см)\n", "value")
            result_text.insert(tk.END, f"  📎 Полная длина = {b['total_m']:.3f} м ({b['total_cm']:.1f} см)\n\n", "note")

    def _calc_coax(self, freq: float, result_text: tk.Text) -> None:
        # Покажем таблицу для разных кабелей
        length_m = max(self.cable_length, 1)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  🔌 КОАКСИАЛЬНЫЙ КАБЕЛЬ — {freq:.1f} МГц (длина: {length_m} м)\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")

        result_text.insert(tk.END, f"{'Кабель':<20} {'Затух. на 100м':>15} {'Потери (дБ)':>12} {'% мощности':>12}\n", "header")
        result_text.insert(tk.END, "-" * 70 + "\n")

        for name, data in COAX_DATA.items():
            base_loss = data["loss_100m_100mhz"]
            loss_at_freq = base_loss * math.sqrt(freq / 100.0)
            total_loss = loss_at_freq * (length_m / 100.0)
            power_left = 10 ** (-total_loss / 10) * 100

            result_text.insert(tk.END, f"{name:<20} {loss_at_freq:>13.2f} дБ/100м {total_loss:>11.3f} дБ {power_left:>10.1f}%\n", "value")

        result_text.insert(tk.END, "\n💡 Для вашей длины кабеля умножьте затухание на (длина_м / 100).\n\n", "note")

    def _calc_swr(self, result_text: tk.Text) -> None:
        """SWR калькулятор с inline-вводом."""
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  ⚡ SWR / ИМПЕДАНС КАЛЬКУЛЯТОР\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n", "value")
        result_text.insert(tk.END, "💡 Введите Zo и Zl внизу слева и нажмите «Рассчитать SWR».\n\n", "note")

        # Уничтожаем старый фрейм если есть
        if hasattr(self, '_swr_frame') and self._swr_frame:
            self._swr_frame.destroy()

        # Поля ввода прямо в левой панели
        self._swr_frame = ttk.Frame(self.root)
        self._swr_frame.place(relx=0, rely=0.55, relwidth=0.3)  # внизу слева

        ttk.Label(self._swr_frame, text="Zo (Ом):").pack(side=tk.LEFT, padx=2)
        self.swr_zo = tk.StringVar(value="50")
        ttk.Entry(self._swr_frame, textvariable=self.swr_zo, width=8).pack(side=tk.LEFT, padx=2)

        ttk.Label(self._swr_frame, text="Zl (Ом):").pack(side=tk.LEFT, padx=2)
        self.swr_zl = tk.StringVar(value="50")
        ttk.Entry(self._swr_frame, textvariable=self.swr_zl, width=8).pack(side=tk.LEFT, padx=2)

        ttk.Button(self._swr_frame, text="SWR", command=self._calc_swr_button).pack(side=tk.LEFT, padx=2)

    def _calc_swr_button(self) -> None:
        try:
            zo_val = float(self.swr_zo.get())
            zl_val = float(self.swr_zl.get())
            swr, refl, trans = swr_calculator(zo_val, zl_val)
            gamma = (swr - 1) / (swr + 1) if swr > 1 else 0.0

            result_text = self.result_text
            result_text.delete(1.0, tk.END)
            result_text.insert(tk.END, f"Zo = {zo_val:.1f} Ом, Zl = {zl_val:.1f} Ом\n\n", "value")
            result_text.insert(tk.END, f"SWR:                    {swr:.2f}:1\n", "value")
            result_text.insert(tk.END, f"Коэффициент отражения:  {gamma:.1f}\n", "value")
            result_text.insert(tk.END, f"Отражённая мощность:    {refl:.1f}%\n", "value")
            result_text.insert(tk.END, f"Передаваемая мощность:   {trans:.1f}%\n", "value")
            result_text.insert(tk.END, "\nОценка:\n", "header")
            if swr < 1.5:
                result_text.insert(tk.END, "  Отличное согласование! 🟢\n", "note")
            elif swr < 2.0:
                result_text.insert(tk.END, "  Хорошее согласование. 🟡\n", "note")
            elif swr < 3.0:
                result_text.insert(tk.END, "  Допустимо для большинства трансиверов. 🟠\n", "note")
            else:
                result_text.insert(tk.END, "  Нужно согласование! 🔴\n", "note")
        except ValueError:
            messagebox.showerror("Ошибка", "Введите числа в поля Zo и Zl.")

    def _calc_yagi_pattern(self, freq: float, result_text: tk.Text) -> None:
        lam = wavelength(freq)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  📊 ДИАГРАММНАЯ ТАБЛИЦА Yagi\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📻 Частота:               {freq:.3f} МГц\n", "value")
        result_text.insert(tk.END, f"📏 Длина волны:           {lam:.3f} м ({lam*100:.1f} см)\n\n", "value")
        result_text.insert(tk.END, "💡 Эмпирические формулы для F/B и beamwidth:\n\n", "note")
        result_text.insert(tk.END, "Элементы    F/B (дБ)    Beamwidth (град)\n", "header")
        result_text.insert(tk.END, "-" * 70 + "\n")
        for n in range(2, 7):
            fb = 10 + (n - 2) * 5
            bw = 120 - (n - 2) * 15
            result_text.insert(tk.END, f"   {n}              {fb:>4}         {bw:>6}\n", "value")

    def _calc_beverage(self, freq: float, result_text: tk.Text) -> None:
        data = beverage(freq)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  📻 BEVERAGE — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Длина:                {data['length_m']} м\n", "value")
        result_text.insert(tk.END, f"📏 Длина волны:          {data['wavelength_m']} м\n", "value")
        result_text.insert(tk.END, f"📊 Количество волн:      {data['num_waves']}\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:             {data['gain_dbd']} dBi\n", "value")
        result_text.insert(tk.END, f"📡 Направленность:       {data['directivity']}\n", "value")
        result_text.insert(tk.END, f"📐 Рекомендуемая высота: {data['height_m']}\n\n", "value")
        result_text.insert(tk.END, "💡 Beverage — приёмная антенна для DX на КВ.\n", "note")
        result_text.insert(tk.END, "💡 Оптимальная длина ≥ 1λ, лучше 2-3λ.\n\n", "note")

    def _calc_dish(self, freq: float, result_text: tk.Text) -> None:
        data = dish_antenna(freq, 1.2)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  📡 ТАРЕЛЬЧАТАЯ АНТЕННА (Dish) — {freq:.0f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📏 Длина волны:          {data['wavelength_m']} м\n", "value")
        result_text.insert(tk.END, f"📐 Диаметр:              {data['diameter_m']} м\n", "value")
        result_text.insert(tk.END, f"📊 D/λ:                  {data['d_over_lambda']}\n", "value")
        result_text.insert(tk.END, f"⚡ КПД:                  {data['efficiency']}%\n", "value")
        result_text.insert(tk.END, f"🏆 Усиление:             {data['gain_db']} dBi\n", "value")
        result_text.insert(tk.END, f"📐 Ширина луча:          {data['beamwidth_deg']}°\n", "value")
        result_text.insert(tk.END, f"📎 Первый_null:          {data['first_null_deg']}°\n\n", "value")
        result_text.insert(tk.END, "💡 Для другой диаметра или КПД введите значения ниже.\n\n", "note")

    def _calc_counterpoise(self, freq: float, result_text: tk.Text) -> None:
        data = captive_counterpoise(freq)
        result_text.insert(tk.END, "=" * 70 + "\n", "header")
        result_text.insert(tk.END, f"  📡 CAPTIVE COUNTERPOISE — {freq:.3f} МГц\n", "header")
        result_text.insert(tk.END, "=" * 70 + "\n\n")
        result_text.insert(tk.END, f"📐 λ/4 антенны:         {data['quarter_wave_m']:.3f} м\n", "value")
        result_text.insert(tk.END, f"📏 Каждый луч:           {data['radial_len_each_cm']:.1f} см\n", "value")
        result_text.insert(tk.END, f"📊 Количество лучей:     {data['num_radials']}\n", "value")
        result_text.insert(tk.END, f"📎 Общая длина:          {data['total_cp_length_cm']:.1f} см\n", "value")

    def _clear_result(self) -> None:
        self.result_text.delete(1.0, tk.END)
        self.result_text.insert(tk.END, "Выберите тип антенны и нажмите «Рассчитать».\n\n")
        self.result_text.insert(tk.END, "Доступные типы:\n", "header")
        for i, at in enumerate(ANTENNA_TYPES, 1):
            self.result_text.insert(tk.END, f"  {i}. {at}\n", "note")


# ---------------------------------------------------------------------------
# Тесты
# ---------------------------------------------------------------------------


def run_tests() -> None:
    """Простые проверки формул."""
    # Диполь 14 МГц
    hw = half_wave(14.0)
    assert 10.0 < hw < 11.0, f"Dipole 14MHz: {hw}"

    # Волна
    lam = wavelength(14.0)
    assert 20.0 < lam < 22.0, f"Wavelength 14MHz: {lam}"

    # SWR 50/50 = 1:1
    swr, refl, trans = swr_calculator(50, 50)
    assert swr == 1.0, f"SWR 50/50: {swr}"
    assert refl == 0.0, f"Reflection 50/50: {refl}"

    # SWR 50/100
    swr2, _, _ = swr_calculator(50, 100)
    assert 1.5 < swr2 < 2.5, f"SWR 50/100: {swr2}"

    print("OK: All tests passed!")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    root = tk.Tk()

    # Системные шрифты Windows
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    app = AntennaCalculatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    if "--test" in sys.argv:
        run_tests()
    else:
        main()
