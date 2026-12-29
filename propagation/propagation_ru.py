#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Оценка прохождения КВ и УКВ по регионам России.

Программа:
  * берёт реальные данные NOAA SWPC (F10.7, число солнечных пятен, Kp) и
    Open-Meteo (температура у земли и на 850 гПа, влажность) с кэшированием;
  * считает геометрию трассы, освещённость, MUF/LUF, механизмы УКВ;
  * выдаёт интерактивный HTML-отчёт и CSV.

Это ОЦЕНОЧНАЯ модель, а не VOACAP/ITU-R. Она годится для быстрой оценки
"куда сегодня стоит направить антенну", но не заменяет точный расчёт.

Использование:
  python propagation_ru.py
  python propagation_ru.py --locator KO85 --offset 3
  python propagation_ru.py --lat 55.75 --lon 37.62 --offline
  python propagation_ru.py --region "Мурманская область" --out report.html
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:  # корректный вывод кириллицы в консоли Windows
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = Path(__file__).resolve().parent
REGIONS_FILE = BASE / "regions.json"
CONFIG_FILE = BASE / "config.json"
CACHE_DIR = BASE / "cache"

HF_BANDS = [
    (1.8, "160м"), (3.6, "80м"), (7.1, "40м"), (10.1, "30м"), (14.2, "20м"),
    (18.1, "17м"), (21.2, "15м"), (24.9, "12м"), (28.5, "10м"),
]
VHF_BANDS = [(50.0, "6м"), (144.0, "2м"), (432.0, "70см")]

DEFAULT_SFI = 110.0
DEFAULT_SSN = 60.0
DEFAULT_KP = 2.0
EARTH_R = 6371.0

UA = "ham-propagation-ru/1.0 (+amateur radio propagation estimate)"


def log(msg: str) -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------------------
# Сеть и кэш
# ---------------------------------------------------------------------------

def http_json(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def cached(name: str, url: str, max_age: int, offline: bool = False):
    """Загружает JSON, кэшируя его в ./cache. При ошибке использует кэш."""
    CACHE_DIR.mkdir(exist_ok=True)
    path = CACHE_DIR / name
    now = datetime.now(timezone.utc).timestamp()

    if path.exists():
        age = now - path.stat().st_mtime
        if age <= max_age or offline:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass

    if offline:
        return None

    try:
        data = http_json(url)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return data
    except Exception as exc:
        log(f"  ! {name}: не удалось обновить ({exc})")
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return None


# ---------------------------------------------------------------------------
# Вспомогательная геометрия и астрономия
# ---------------------------------------------------------------------------

def locator_to_latlon(locator: str) -> tuple[float, float]:
    """QRA (Maidenhead) -> широта/долгота центра квадрата."""
    s = locator.strip().upper()
    if len(s) < 4:
        raise ValueError("локator должен содержать минимум 4 символа, например KO85")
    f1, f2, s1, s2 = s[0], s[1], s[2], s[3]
    t1 = s[4] if len(s) > 4 else "M"
    t2 = s[5] if len(s) > 5 else "M"

    def sq(ch: str) -> int:
        return ord(ch) - 48 if ch.isdigit() else ord(ch) - 65

    lon = -180.0 + (ord(f1) - 65) * 20.0 + sq(s1) * 2.0 + (ord(t1) - 65) / 12.0 + 1.0 / 24.0
    lat = -90.0 + (ord(f2) - 65) * 10.0 + sq(s2) * 1.0 + (ord(t2) - 65) / 24.0 + 1.0 / 48.0
    return lat, lon


def great_circle(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    dp = p2 - p1
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    dist = 2 * EARTH_R * math.asin(min(1.0, math.sqrt(a)))
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    bearing = (math.degrees(math.atan2(y, x)) + 360) % 360
    return dist, bearing


def interp(lat1: float, lon1: float, lat2: float, lon2: float, f: float) -> tuple[float, float]:
    p1, p2, l1, l2 = map(math.radians, (lat1, lon1, lat2, lon2))
    d = 2 * math.asin(min(1.0, math.sqrt(
        math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin((l2 - l1) / 2) ** 2
    )))
    if d < 1e-9:
        return lat1, lon1
    a, b = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
    x = a * math.cos(p1) * math.cos(l1) + b * math.cos(p2) * math.cos(l2)
    y = a * math.cos(p1) * math.sin(l1) + b * math.cos(p2) * math.sin(l2)
    z = a * math.sin(p1) + b * math.sin(p2)
    return math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))


def solar_elevation(lat: float, lon: float, dt: datetime) -> float:
    """Высота Солнца в градусах (упрощённый алгоритм NOAA)."""
    jd = dt.timestamp() / 86400.0 + 2440587.5
    n = jd - 2451545.0
    mean_lon = (280.460 + 0.9856474 * n) % 360
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = math.radians(mean_lon + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    eps = math.radians(23.439 - 0.0000004 * n)
    dec = math.asin(math.sin(eps) * math.sin(lam))
    ra = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))) % 360
    eot = ((mean_lon - ra + 180) % 360) - 180  # градусы
    minutes = dt.hour * 60 + dt.minute
    hour_angle = math.radians(((minutes + eot * 4) / 4.0 + lon - 180) % 360)
    phi = math.radians(lat)
    cos_z = math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(hour_angle)
    return math.degrees(math.asin(max(-1.0, min(1.0, cos_z))))


def path_light(p1, p2, dt) -> dict:
    day = grey = night = 0
    elevations = []
    for i in range(9):
        la, lo = interp(p1[0], p1[1], p2[0], p2[1], i / 8.0)
        e = solar_elevation(la, lo, dt)
        elevations.append(e)
        if e > 0:
            day += 1
        elif e > -12:
            grey += 1
        else:
            night += 1
    return {
        "day": round(day / 9, 2),
        "grey": round(grey / 9, 2),
        "night": round(night / 9, 2),
        "terminator": day > 0 and night > 0,
        "mid_elev": round(elevations[4], 1),
    }


# ---------------------------------------------------------------------------
# Данные
# ---------------------------------------------------------------------------

def get_space_weather(offline: bool) -> dict:
    log("Данные: NOAA SWPC ...")
    kp_data = cached(
        "kp.json",
        "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json",
        3 * 3600,
        offline,
    )
    kp, a_index, kp_time = DEFAULT_KP, None, None
    if isinstance(kp_data, list):
        for row in reversed(kp_data):
            if isinstance(row, list) and len(row) >= 3 and isinstance(row[1], (int, float)):
                kp_time, kp, a_index = row[0], float(row[1]), row[2]
                break

    solar = cached(
        "solar.json",
        "https://services.swpc.noaa.gov/json/solar-cycle/observed-solar-cycle-indices.json",
        6 * 3600,
        offline,
    )
    sfi, ssn, solar_time = DEFAULT_SFI, DEFAULT_SSN, None
    if isinstance(solar, list):
        for row in reversed(solar):
            flux = row.get("f10.7", -1)
            if isinstance(flux, (int, float)) and flux > 0:
                sfi = float(flux)
                ssn = float(row.get("observed_swpc_ssn") or row.get("ssn") or 0)
                solar_time = row.get("time-tag")
                break

    result = {
        "kp": round(kp, 1), "a_index": a_index, "kp_time": kp_time,
        "sfi": round(sfi, 1), "ssn": round(ssn, 1), "solar_time": solar_time,
        "source": "живые данные" if (kp_time or solar_time) else "значения по умолчанию",
    }
    log(f"  F10.7={result['sfi']}  SSN={result['ssn']}  Kp={result['kp']}  ({result['source']})")
    return result


def get_weather(points: list, target: datetime, offline: bool) -> list:
    """Один запрос Open-Meteo на все midpoints трасс."""
    if not points:
        return []
    log(f"Данные: Open-Meteo ({len(points)} точек) ...")
    lats = ",".join(f"{p[0]:.3f}" for p in points)
    lons = ",".join(f"{p[1]:.3f}" for p in points)
    url = (
        "https://api.open-meteo.com/v1/forecast?latitude=" + lats
        + "&longitude=" + lons
        + "&hourly=temperature_2m,temperature_850hPa,relative_humidity_2m"
        + "&forecast_days=2&timezone=UTC"
    )
    data = cached("weather.json", url, 3600, offline)
    if not data:
        log("  ! погода недоступна —inversion/тропосфера не учитываются")
        return [None] * len(points)
    if isinstance(data, dict):
        data = [data]

    target_str = target.strftime("%Y-%m-%dT%H:00")
    out = []
    for i in range(len(points)):
        if i >= len(data):
            out.append(None)
            continue
        hourly = data[i].get("hourly", {})
        times = hourly.get("time", [])
        idx = times.index(target_str) if target_str in times else 0

        def pick(key):
            arr = hourly.get(key, [])
            return arr[idx] if idx < len(arr) else None

        out.append({
            "t2m": pick("temperature_2m"),
            "t850": pick("temperature_850hPa"),
            "rh": pick("relative_humidity_2m"),
        })
    return out


# ---------------------------------------------------------------------------
# Модели прохождения
# ---------------------------------------------------------------------------

def assess_hf(dist: float, mid_elev: float, light: dict, sfi: float,
              kp: float, month: int, mid_lat: float) -> dict:
    """Упрощённая оценка ионосферного прохождения (F2)."""
    dayf = max(0.0, min(1.0, (mid_elev + 6.0) / 36.0))

    fof2_day = 4.5 + 0.05 * sfi                      # дневная критическая частота
    fof2 = fof2_day * (0.35 + 0.65 * dayf)           # ночной спад
    if mid_lat > 35:                                  # зимняя аномалия (мало)
        fof2 *= 1.0 + 0.08 * math.cos(math.radians((month - 1) * 30))

    hops = max(1, math.ceil(dist / 3500.0))
    hop_len = dist / hops
    h_eff = 300.0
    secant = math.sqrt(1.0 + (hop_len / (2 * h_eff)) ** 2)
    muf = fof2 * secant

    luf = 2.4 + 6.0 * dayf
    if abs(mid_lat) > 60:
        luf += max(0.0, kp - 3.0) * 1.6               # авроральное поглощение
    luf = max(1.8, luf)

    f_opt = 0.85 * muf
    bands = []
    best_score, best_band, best_why = -1.0, "", ""

    for freq, name in HF_BANDS:
        if freq > muf * 1.05:
            score, why = 0.0, "выше MUF — ионосфера не отражает"
        elif freq < luf * 0.85:
            score, why = 0.08, "ниже LUF — сильное поглощение/шум"
        else:
            score = max(0.15, 1.0 - abs(freq - f_opt) / max(f_opt, 1.0) * 1.40)
            why = "в рабочем диапазоне"
            if name in ("160м", "80м", "40м") and light["terminator"] and light["grey"] >= 0.30:
                score = min(0.96, score + 0.10)
                why += " + терминатор (gray line)"
            if name in ("160м", "80м") and abs(mid_lat) > 60 and kp >= 5:
                score *= 0.5
                why += " + авроральное поглощение"
        score = round(max(0.0, min(1.0, score)), 2)
        bands.append({"band": name, "freq": freq, "score": score, "why": why})
        if score > best_score:
            best_score, best_band, best_why = score, name, why

    if best_score <= 0.05:
        best_band, best_why = "—", "прохождения не ожидается"

    return {
        "score": round(best_score, 2), "best": best_band, "why": best_why,
        "muf": round(muf, 1), "luf": round(luf, 1), "fof2": round(fof2, 1),
        "hops": hops, "bands": bands,
    }


def gauss(x: float, mu: float, sigma: float) -> float:
    return math.exp(-0.5 * ((x - mu) / sigma) ** 2)


def assess_vhf(dist: float, mid_lat: float, kp: float, month: int, hour: float,
               weather: dict, tx_h: float, rx_h: float) -> dict:
    """Оценка УКВ: LOS, тропосферная инверсия, Es, аврора."""
    horizon = 4.12 * (math.sqrt(max(0.0, tx_h)) + math.sqrt(max(0.0, rx_h)))
    los = max(0.0, min(1.0, (horizon * 1.15 - dist) / max(horizon * 1.15, 1.0))) if dist > 0 else 1.0

    inversion = None
    humidity = None
    if weather:
        t2, t8 = weather.get("t2m"), weather.get("t850")
        humidity = weather.get("rh")
        if isinstance(t2, (int, float)) and isinstance(t8, (int, float)):
            inversion = round(t8 - t2, 1)

    tropo = 0.0
    if inversion is not None:
        strength = max(0.0, inversion - 1.5)
        humid = 1.0 if humidity is None or humidity >= 65 else max(0.35, humidity / 65.0)
        d_far = max(0.0, min(1.0, (dist - 80) / 500.0))
        d_near = max(0.0, min(1.0, (1900 - dist) / 700.0))
        tropo = min(1.0, strength / 7.0) * humid * d_far * d_near * 0.9

    es_season = max(gauss(month, 6.5, 1.1), 0.55 * gauss(month, 12.3, 1.2))
    es_day = 1.0 if 6 <= hour <= 20 else 0.35
    es = es_season * es_day
    es_dist = max(0.0, min(1.0, (dist - 300) / 500.0)) * max(0.0, min(1.0, (2400 - dist) / 700.0))

    aurora = max(0.0, min(1.0, (kp - 4.0) / 4.0)) if (mid_lat >= 60 and kp >= 4) else 0.0

    bands = []
    best_score, best_band, best_mech = -1.0, "", ""
    for freq, name in VHF_BANDS:
        mechs = {
            "Прямая видимость": los * 0.95,
            "Тропосферная инверсия": tropo * (0.55 if freq == 50 else 0.85 if freq == 144 else 0.85),
            "Спорадический E": es * es_dist * (0.85 if freq == 50 else 0.50 if freq == 144 else 0.0),
            "Аврора": aurora * (0.45 if freq == 50 else 0.85 if freq == 144 else 0.70),
        }
        score = max(mechs.values())
        mech = max(mechs, key=mechs.get)
        score = round(max(0.0, min(1.0, score)), 2)
        bands.append({"band": name, "freq": freq, "score": score, "mech": mech})
        if score > best_score:
            best_score, best_band, best_mech = score, name, mech

    if best_score <= 0.05:
        best_band, best_mech = "—", "—"

    return {
        "score": round(best_score, 2), "best": best_band, "mech": best_mech,
        "los": round(los, 2), "tropo": round(tropo, 2),
        "es": round(es * es_dist, 2), "aurora": round(aurora, 2),
        "inversion": inversion, "humidity": humidity, "horizon": round(horizon, 0),
        "bands": bands,
    }


def score_class(value: float) -> str:
    if value >= 0.65:
        return "s-good"
    if value >= 0.35:
        return "s-mid"
    if value > 0.05:
        return "s-low"
    return "s-zero"


# ---------------------------------------------------------------------------
# Отчёт
# ---------------------------------------------------------------------------

HTML_TEMPLATE = r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Оценка прохождения КВ и УКВ по регионам России</title>
<style>
:root{--bg:#0f1419;--panel:#171d24;--line:#2b3540;--text:#e6edf3;--muted:#8b98a5;--acc:#58a6ff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 -apple-system,Segoe UI,Roboto,Arial,sans-serif}
header{padding:20px 26px;background:linear-gradient(135deg,#12202e,#171d24);border-bottom:1px solid var(--line)}
h1{margin:0 0 6px;font-size:21px}
.meta{color:var(--muted);font-size:13px}
.meta b{color:var(--text);font-weight:600}
.wrap{padding:18px 26px 40px;max-width:1500px;margin:0 auto}
.controls{display:flex;gap:10px;flex-wrap:wrap;margin:0 0 14px}
input,select,button{background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:7px;padding:8px 11px;font:inherit}
input{min-width:260px}
button{cursor:pointer}
button:hover{border-color:var(--acc)}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);border-radius:9px;overflow:hidden}
th{position:sticky;top:0;background:#1c252f;text-align:left;padding:9px 10px;font-size:12px;color:var(--muted);cursor:pointer;white-space:nowrap;border-bottom:1px solid var(--line)}
th:hover{color:var(--text)}
td{padding:8px 10px;border-bottom:1px solid #232d37;white-space:nowrap}
tr.row{cursor:pointer}
tr.row:hover{background:#1e2833}
.num{font-variant-numeric:tabular-nums}
.badge{display:inline-block;min-width:42px;text-align:center;padding:2px 7px;border-radius:11px;font-weight:600;font-size:12px}
.s-good{background:#173d2a;color:#5ee08a}
.s-mid{background:#40391a;color:#f0cf66}
.s-low{background:#3c2a1a;color:#e3a45f}
.s-zero{background:#332027;color:#a77b83}
.note{color:var(--muted);font-size:11px}
#detail{margin-top:16px;background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:16px;display:none}
#detail h2{margin:0 0 4px;font-size:17px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-top:12px}
@media(max-width:900px){.grid{grid-template-columns:1fr}}
.mini{width:100%;border:1px solid var(--line);border-radius:6px;overflow:hidden}
.mini th,.mini td{padding:5px 8px;font-size:12px}
.disclaimer{margin-top:16px;color:var(--muted);font-size:12px;line-height:1.6}
.legend{display:flex;gap:8px;align-items:center;color:var(--muted);font-size:12px;margin-bottom:10px}
#mapsec{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:12px;margin-bottom:14px}
.maphead{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:8px}
.maphead h2{margin:0;font-size:16px}
button.active{border-color:var(--acc);background:#1e3a5f}
button.tiny{padding:4px 10px;font-size:12px}
#map{width:100%;height:auto;display:block;background:#101923;border-radius:6px}
.maplegend{display:flex;gap:14px;align-items:center;margin-top:8px;color:var(--muted);font-size:12px;flex-wrap:wrap}
.sw{width:13px;height:13px;border-radius:3px;display:inline-block;vertical-align:middle;margin-right:4px}
#holes,#qso-check{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:10px 14px;margin-bottom:14px;font-size:13px}
#holes b,#qso-check b{color:var(--text)}
.chip{display:inline-block;background:#1e2b38;border:1px solid var(--line);border-radius:12px;padding:2px 9px;margin:3px 4px 0 0;font-size:12px;cursor:pointer}
.chip:hover{border-color:var(--acc)}
.l-ok{color:#5ee08a}.l-part{color:#f0cf66}.l-none{color:#a77b83}
</style>
</head>
<body>
<header>
  <h1>Оценка прохождения КВ и УКВ по регионам России</h1>
  <div class="meta">__GEN__ · QTH: <b id="qth-label">__QTH__</b> (<span id="loc-label">__LOC__</span>) · время: <b>__UTC__</b> · F10.7 <b>__SFI__</b> · SSN <b>__SSN__</b> · Kp <b>__KP__</b> · источник: __SRC__</div>
</header>
<div class="wrap">
  <div class="controls">
    <input id="q" placeholder="Поиск региона или центра..." oninput="render()">
    <input id="loc" value="__LOC__" placeholder="QTH локатор, напр. KO85" style="min-width:170px" onkeydown="if(event.key==='Enter')recalc()">
    <button onclick="recalc()">Пересчитать</button>
    <span id="loc-status" class="note"></span>
    <select id="band" onchange="render()">
      <option value="all">Все диапазоны</option>
      <option value="hf">Только КВ</option>
      <option value="vhf">Только УКВ</option>
    </select>
    <select id="logfilter" onchange="render()" style="display:none">
      <option value="all">Лог: все регионы</option>
      <option value="holes">Дыры: хорошо проходит, нет QSO</option>
      <option value="have">Есть QSO</option>
      <option value="none">Нет QSO</option>
    </select>
    <button onclick="downloadCsv()">Скачать CSV</button>
    <span class="legend">
      <span class="badge s-good">хорошо</span>
      <span class="badge s-mid">средне</span>
      <span class="badge s-low">слабо</span>
      <span class="badge s-zero">нет</span>
    </span>
  </div>
  <div id="holes" style="display:none"></div>
  <div id="qso-check" style="display:none"></div>
  <section id="mapsec">
    <div class="maphead">
      <h2>Карта прохождения</h2>
      <div class="controls" style="margin:0">
        <button class="tiny active" id="m-hf" onclick="setMetric('hf')">КВ</button>
        <button class="tiny" id="m-vhf" onclick="setMetric('vhf')">УКВ</button>
        <label class="legend" style="margin:0"><input type="checkbox" id="rays" checked onchange="drawMap()"> лучи из QTH</label>
      </div>
    </div>
    <svg id="map" viewBox="0 0 1000 520" preserveAspectRatio="xMidYMid meet"></svg>
    <div class="maplegend">
      <span><i class="sw" style="background:#2ea043"></i>отлично</span>
      <span><i class="sw" style="background:#b89b2e"></i>средне</span>
      <span><i class="sw" style="background:#9a6230"></i>слабо</span>
      <span><i class="sw" style="background:#28333e"></i>нет прохождения</span>
      <span style="color:#ff7b7b">● QTH</span>
      <span id="loglegend" style="display:none"><i class="sw" style="background:#5ee08a;border-radius:50%"></i>есть QSO и подтверждение<i class="sw" style="background:#f0cf66;border-radius:50%;margin-left:8px"></i>есть QSO без подтверждения</span>
      <span class="note">клик по региону на карте — карточка трассы ниже</span>
    </div>
  </section>
  <table>
    <thead><tr>
      <th data-k="name">Регион</th><th data-k="center">Центр</th>
      <th data-k="dist">км</th><th data-k="bearing">азимут</th>
      <th data-k="hf">КВ</th><th data-k="best">лучший КВ</th>
      <th data-k="muf">MUF</th><th data-k="luf">LUF</th>
      <th data-k="vhf">УКВ</th><th data-k="mech">механизм УКВ</th>
      <th data-k="inv">инверсия, °C</th><th data-k="log">журнал</th><th data-k="light">день/сумерки/ночь</th>
    </tr></thead>
    <tbody id="tbody"></tbody>
  </table>
  <div id="detail"></div>
  <div class="disclaimer">
    Модель оценочная: MUF/LUF считаются по упрощённой F2-модели с реальным F10.7 и Kp,
    УКВ — по радиогоризонту, температурной инверсии (T850 − T2m), сезонности спорадического E
    и авроре. Топография трассы не учитывается. Для точного планирования используйте VOACAP,
    ITU-R P.452 или SRTM-профиль. Данные: NOAA SWPC и Open-Meteo.
  </div>
</div>
<script>
const DATA = __DATA__;
const META = __META__;
const MAP = __MAPDATA__;
const LOG_STATUS = __LOG_STATUS__;
let sortKey = 'hf', sortDir = -1, metric = 'hf';

function mcolor(v){return v>=0.65?'#2ea043':v>=0.35?'#b89b2e':v>0.05?'#9a6230':'#28333e';}
function project(lon,lat){
  let x=lon; while(x<15)x+=360; while(x>192)x-=360;
  return [(x-15)/(192-15)*MAP.w, (82-lat)/(82-40)*MAP.h];
}
function drawMap(){
  const svg=document.getElementById('map');
  const q=project(META.qth_lon,META.qth_lat);
  const showRays=document.getElementById('rays').checked;
  let s='';
  if(showRays){
    MAP.paths.forEach(p=>{
      const r=DATA.find(x=>x.name===p.region); if(!r) return;
      const v=r[metric].score; if(v<=0.05) return;
      s+='<line x1="'+q[0]+'" y1="'+q[1]+'" x2="'+p.c[0]+'" y2="'+p.c[1]+
         '" stroke="'+mcolor(v)+'" stroke-width="'+(0.5+v*1.2).toFixed(1)+
         '" opacity="'+(0.10+v*0.22).toFixed(2)+'"/>';
    });
  }
  MAP.paths.forEach(p=>{
    const r=DATA.find(x=>x.name===p.region); if(!r) return;
    const v=r[metric].score;
    const tip=esc(p.region)+': '+v.toFixed(2)+' ('+esc(r[metric].best)+')';
    if(p.point){
      s+='<circle cx="'+p.c[0]+'" cy="'+p.c[1]+'" r="3.5" fill="'+mcolor(v)+
         '" stroke="#e6edf3" stroke-width="0.5"><title>'+tip+'</title></circle>';
      return;
    }
    s+='<path d="'+p.d+'" fill="'+mcolor(v)+'" fill-opacity="0.92" fill-rule="evenodd"'+
       ' stroke="#0f1419" stroke-width="0.7" style="cursor:pointer" data-region="'+esc(p.region)+'">'+
       '<title>'+tip+'</title></path>';
  });
  if(LOG_STATUS){
    MAP.paths.forEach(p=>{
      const st=logOf(p.region);
      if(!st || !st.qso) return;
      const col=st.confirmed>0?'#5ee08a':'#f0cf66';
      s+='<circle cx="'+p.c[0]+'" cy="'+p.c[1]+'" r="2.2" fill="'+col+
         '" stroke="#0f1419" stroke-width="0.4" pointer-events="none"><title>'+
         esc(p.region)+': '+st.qso+' QSO, подтв. '+st.confirmed+'</title></circle>';
    });
  }
  s+='<circle cx="'+q[0]+'" cy="'+q[1]+'" r="5" fill="#ff5c5c" stroke="#ffffff" stroke-width="1.2">'+
     '<title>QTH: '+esc(META.qth_label)+'</title></circle>';
  svg.innerHTML=s;
  svg.querySelectorAll('path[data-region]').forEach(el=>{
    el.onclick=()=>{
      const idx=filtered().findIndex(r=>r.name===el.dataset.region);
      if(idx>=0){showDetail(idx);document.getElementById('detail').scrollIntoView({behavior:'smooth'});}
    };
  });
}
function setMetric(m){
  metric=m;
  document.getElementById('m-hf').className='tiny'+(m==='hf'?' active':'');
  document.getElementById('m-vhf').className='tiny'+(m==='vhf'?' active':'');
  drawMap();
}

/* --- пересчёт по новому QTH-локатору (всё считается в браузере) --- */
const R = 6371.0;
const HF = [[1.8,'160м'],[3.6,'80м'],[7.1,'40м'],[10.1,'30м'],[14.2,'20м'],
            [18.1,'17м'],[21.2,'15м'],[24.9,'12м'],[28.5,'10м']];
const VH = [[50,'6м'],[144,'2м'],[432,'70см']];

function locatorToLatLon(s){
  s=(s||'').trim().toUpperCase();
  if(s.length<4) throw new Error('Меньше 4 символов');
  const f1=s.charCodeAt(0)-65, f2=s.charCodeAt(1)-65;
  const sq = c => (c.charCodeAt(0)>=48 && c.charCodeAt(0)<=57) ? c.charCodeAt(0)-48 : c.charCodeAt(0)-65;
  const s1=sq(s[2]), s2=sq(s[3]);
  const t1=s.length>4 ? s.charCodeAt(4)-65 : 12;
  const t2=s.length>5 ? s.charCodeAt(5)-65 : 12;
  return [-90+f2*10+s2+t2/24+1/48, -180+f1*20+s1*2+t1/12+1/24];
}
function gc(lat1,lon1,lat2,lon2){
  const p1=lat1*Math.PI/180,p2=lat2*Math.PI/180,dl=(lon2-lon1)*Math.PI/180,dp=p2-p1;
  const a=Math.sin(dp/2)**2+Math.cos(p1)*Math.cos(p2)*Math.sin(dl/2)**2;
  const d=2*R*Math.asin(Math.min(1,Math.sqrt(a)));
  const y=Math.sin(dl)*Math.cos(p2), x=Math.cos(p1)*Math.sin(p2)-Math.sin(p1)*Math.cos(p2)*Math.cos(dl);
  return [d,(Math.atan2(y,x)*180/Math.PI+360)%360];
}
function interp(lat1,lon1,lat2,lon2,f){
  const p1=lat1*Math.PI/180,p2=lat2*Math.PI/180,l1=lon1*Math.PI/180,l2=lon2*Math.PI/180;
  const d=2*Math.asin(Math.min(1,Math.sqrt(Math.sin((p2-p1)/2)**2+Math.cos(p1)*Math.cos(p2)*Math.sin((l2-l1)/2)**2)));
  if(d<1e-9) return [lat1,lon1];
  const a=Math.sin((1-f)*d)/Math.sin(d), b=Math.sin(f*d)/Math.sin(d);
  const x=a*Math.cos(p1)*Math.cos(l1)+b*Math.cos(p2)*Math.cos(l2);
  const y=a*Math.cos(p1)*Math.sin(l1)+b*Math.cos(p2)*Math.sin(l2);
  const z=a*Math.sin(p1)+b*Math.sin(p2);
  return [Math.atan2(z,Math.hypot(x,y))*180/Math.PI, Math.atan2(y,x)*180/Math.PI];
}
function solarElev(lat,lon){
  const dt=new Date(META.target_iso);
  const jd=dt.getTime()/86400000+2440587.5, n=jd-2451545;
  const L=(280.460+0.9856474*n)%360;
  const g=(357.528+0.9856003*n)%360*Math.PI/180;
  const lam=(L+1.915*Math.sin(g)+0.020*Math.sin(2*g))*Math.PI/180;
  const eps=(23.439-0.0000004*n)*Math.PI/180;
  const dec=Math.asin(Math.sin(eps)*Math.sin(lam));
  const ra=((Math.atan2(Math.cos(eps)*Math.sin(lam),Math.cos(lam))*180/Math.PI)%360+360)%360;
  const eot=((L-ra+180)%360+360)%360-180;
  const minutes=dt.getUTCHours()*60+dt.getUTCMinutes();
  const H=((((minutes+eot*4)/4+lon-180)%360)+360)%360*Math.PI/180;
  const phi=lat*Math.PI/180;
  const cosz=Math.sin(phi)*Math.sin(dec)+Math.cos(phi)*Math.cos(dec)*Math.cos(H);
  return Math.asin(Math.max(-1,Math.min(1,cosz)))*180/Math.PI;
}
function pathLight(q,r){
  let day=0,grey=0,night=0,mid=0;
  for(let i=0;i<9;i++){
    const p=interp(q[0],q[1],r[0],r[1],i/8), e=solarElev(p[0],p[1]);
    if(i===4) mid=+e.toFixed(1);
    if(e>0) day++; else if(e>-12) grey++; else night++;
  }
  return {day:+(day/9).toFixed(2),grey:+(grey/9).toFixed(2),night:+(night/9).toFixed(2),
          terminator:day>0&&night>0,mid_elev:+mid.toFixed(1)};
}
function assessHF(dist,midE,light,sfi,kp,month,midLat){
  const dayf=Math.max(0,Math.min(1,(midE+6)/36));
  let fof2=(4.5+0.05*sfi)*(0.35+0.65*dayf);
  if(midLat>35) fof2*=1+0.08*Math.cos((month-1)*30*Math.PI/180);
  const hops=Math.max(1,Math.ceil(dist/3500));
  const muf=fof2*Math.sqrt(1+((dist/hops)/600)**2);
  let luf=Math.max(1.8,2.4+6*dayf+(Math.abs(midLat)>60?Math.max(0,kp-3)*1.6:0));
  const fopt=0.85*muf, bands=[];
  let bestS=-1,bestB='—',bestWhy='';
  HF.forEach(([freq,name])=>{
    let s,why;
    if(freq>muf*1.05){s=0;why='выше MUF — ионосфера не отражает';}
    else if(freq<luf*0.85){s=0.08;why='ниже LUF — сильное поглощение/шум';}
    else{
      s=Math.max(0.15,1-Math.abs(freq-fopt)/Math.max(fopt,1)*1.4);
      why='в рабочем диапазоне';
      if(['160м','80м','40м'].includes(name)&&light.terminator&&light.grey>=0.30){s=Math.min(0.96,s+0.10);why+=' + терминатор (gray line)';}
      if(['160м','80м'].includes(name)&&Math.abs(midLat)>60&&kp>=5){s*=0.5;why+=' + авроральное поглощение';}
    }
    s=+Math.max(0,Math.min(1,s)).toFixed(2);
    bands.push({band:name,freq:freq,score:s,why:why});
    if(s>bestS){bestS=s;bestB=name;bestWhy=why;}
  });
  if(bestS<=0.05){bestB='—';bestWhy='прохождения не ожидается';}
  return {score:+bestS.toFixed(2),best:bestB,why:bestWhy,muf:+muf.toFixed(1),luf:+luf.toFixed(1),
          fof2:+fof2.toFixed(1),hops:hops,bands:bands};
}
function assessVHF(dist,midLat,kp,month,hour,inv,rh,txH,rxH){
  const horizon=4.12*(Math.sqrt(Math.max(0,txH))+Math.sqrt(Math.max(0,rxH)));
  const los=Math.max(0,Math.min(1,(horizon*1.15-dist)/Math.max(horizon*1.15,1)));
  let tropo=0;
  if(inv!==null&&inv!==undefined){
    const humid=(rh===null||rh===undefined||rh>=65)?1:Math.max(0.35,rh/65);
    const df=Math.max(0,Math.min(1,(dist-80)/500))*Math.max(0,Math.min(1,(1900-dist)/700));
    tropo=Math.min(1,Math.max(0,inv-1.5)/7)*humid*df*0.9;
  }
  const gauss=(x,m,s)=>Math.exp(-0.5*((x-m)/s)**2);
  const esSeason=Math.max(gauss(month,6.5,1.1),0.55*gauss(month,12.3,1.2));
  const es=esSeason*(hour>=6&&hour<=20?1:0.35);
  const esDist=Math.max(0,Math.min(1,(dist-300)/500))*Math.max(0,Math.min(1,(2400-dist)/700));
  const aurora=(midLat>=60&&kp>=4)?Math.max(0,Math.min(1,(kp-4)/4)):0;
  const bands=[];
  let bestS=-1,bestB='—',bestM='—';
  VH.forEach(([freq,name])=>{
    const m={'Прямая видимость':los*0.95,
             'Тропосферная инверсия':tropo*(freq===50?0.55:0.85),
             'Спорадический E':es*esDist*(freq===50?0.85:freq===144?0.5:0),
             'Аврора':aurora*(freq===50?0.45:freq===144?0.85:0.7)};
    let s=0,mech='—';
    Object.keys(m).forEach(k=>{if(m[k]>s){s=m[k];mech=k;}});
    s=+Math.max(0,Math.min(1,s)).toFixed(2);
    bands.push({band:name,freq:freq,score:s,mech:mech});
    if(s>bestS){bestS=s;bestB=name;bestM=mech;}
  });
  if(bestS<=0.05){bestB='—';bestM='—';}
  return {score:+bestS.toFixed(2),best:bestB,mech:bestM,los:+los.toFixed(2),tropo:+tropo.toFixed(2),
          es:+(es*esDist).toFixed(2),aurora:+aurora.toFixed(2),inversion:inv===undefined?null:inv,
          humidity:rh===undefined?null:rh,horizon:+horizon.toFixed(0),bands:bands};
}
async function fetchWeather(mids){
  try{
    const lats=mids.map(p=>p[0].toFixed(3)).join(',');
    const lons=mids.map(p=>p[1].toFixed(3)).join(',');
    const url='https://api.open-meteo.com/v1/forecast?latitude='+lats+'&longitude='+lons+
      '&hourly=temperature_2m,temperature_850hPa,relative_humidity_2m&forecast_days=2&timezone=UTC';
    const res=await fetch(url);
    if(!res.ok) return null;
    const raw=await res.json(), arr=Array.isArray(raw)?raw:[raw];
    const target=META.target_iso.slice(0,13)+':00';
    return mids.map((_,i)=>{
      const h=arr[i]&&arr[i].hourly?arr[i].hourly:{};
      const j=h.time?Math.max(0,h.time.indexOf(target)):0;
      const t2=h.temperature_2m?h.temperature_2m[j]:null;
      const t8=h.temperature_850hPa?h.temperature_850hPa[j]:null;
      return {inv:(typeof t2==='number'&&typeof t8==='number')?+(t8-t2).toFixed(1):null,
              rh:(h.relative_humidity_2m?h.relative_humidity_2m[j]:null)};
    });
  }catch(e){return null;}
}
async function recalc(){
  const st=document.getElementById('loc-status');
  const val=document.getElementById('loc').value.trim().toUpperCase();
  let q;
  try{ q=locatorToLatLon(val); }catch(e){ st.textContent='Введите локатор от 4 символов (например KO85)'; return; }
  st.textContent='Считаю...';
  const mids=DATA.map(r=>interp(q[0],q[1],r.lat,r.lon,0.5));
  const wx=await fetchWeather(mids);
  DATA.forEach((r,i)=>{
    const dest=[r.lat,r.lon];
    const geo=gc(q[0],q[1],dest[0],dest[1]);
    const light=pathLight(q,dest);
    const w=wx&&wx[i]?wx[i]:{inv:r.vhf.inversion,rh:r.vhf.humidity};
    r.dist=+geo[0].toFixed(1); r.bearing=+geo[1].toFixed(1); r.light=light;
    r.hf=assessHF(geo[0],light.mid_elev,light,META.sfi,META.kp,META.month,mids[i][0]);
    r.vhf=assessVHF(geo[0],mids[i][0],META.kp,META.month,META.hour,w.inv,w.rh,META.tx_h,META.rx_h);
  });
  DATA.sort((a,b)=>b.hf.score-a.hf.score);
  META.qth_lat=+q[0].toFixed(4); META.qth_lon=+q[1].toFixed(4);
  META.qth_label='locator '+val; META.locator=val;
  document.getElementById('qth-label').textContent=META.qth_label;
  document.getElementById('loc-label').textContent=val;
  document.getElementById('detail').style.display='none';
  render(); drawMap();
  const inMap = q[1]>=15 && q[1]<=192 && q[0]>=40 && q[0]<=82;
  st.textContent='Готово · '+(wx?'погода обновлена':'погода из кэша отчёта')+(inMap?'':' · QTH вне карты');
}

function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function badge(v){return '<span class="badge '+(v>=0.65?'s-good':v>=0.35?'s-mid':v>0.05?'s-low':'s-zero')+'">'+v.toFixed(2)+'</span>';}

function logOf(name){
  return (LOG_STATUS && LOG_STATUS.regions && LOG_STATUS.regions[name]) || null;
}
function hasQso(name){const s=logOf(name);return !!(s && s.qso>0);}
function logBadge(name){
  const s=logOf(name);
  if(!s || !s.qso) return '<span class="l-none">нет QSO</span>';
  return '<span class="'+(s.confirmed>0?'l-ok':'l-part')+'">'+s.qso+' QSO'+
         (s.confirmed>0?' · '+s.confirmed+' подтв.':'')+'</span>'+
         '<div class="note">'+esc((s.bands||[]).join(', '))+(s.last?' · '+esc(s.last):'')+'</div>';
}
function filtered(){
  const q = document.getElementById('q').value.trim().toLowerCase();
  const band = document.getElementById('band').value;
  const lf = document.getElementById('logfilter').value;
  let rows = DATA.filter(r => {
    if(q && !(r.name.toLowerCase().includes(q) || r.center.toLowerCase().includes(q))) return false;
    if(band === 'hf' && r.hf.score <= 0.05) return false;
    if(band === 'vhf' && r.vhf.score <= 0.05) return false;
    if(lf === 'holes' && !(r.hf.score>=0.6 && !hasQso(r.name))) return false;
    if(lf === 'have' && !hasQso(r.name)) return false;
    if(lf === 'none' && hasQso(r.name)) return false;
    return true;
  });
  rows.sort((a,b)=>{
    let x,y;
    if(sortKey === 'hf') {x=a.hf.score;y=b.hf.score;}
    else if(sortKey === 'vhf'){x=a.vhf.score;y=b.vhf.score;}
    else if(sortKey === 'muf'){x=a.hf.muf;y=b.hf.muf;}
    else if(sortKey === 'luf'){x=a.hf.luf;y=b.hf.luf;}
    else if(sortKey === 'dist'){x=a.dist;y=b.dist;}
    else if(sortKey === 'bearing'){x=a.bearing;y=b.bearing;}
    else if(sortKey === 'inv'){x=(a.vhf.inversion===null?-99:a.vhf.inversion);y=(b.vhf.inversion===null?-99:b.vhf.inversion);}
    else if(sortKey === 'log'){x=hasQso(a.name)?1:0;y=hasQso(b.name)?1:0;}
    else if(sortKey === 'light'){x=a.light.day;y=b.light.day;}
    else if(sortKey === 'best'){x=a.hf.best;y=b.hf.best;}
    else if(sortKey === 'mech'){x=a.vhf.mech;y=b.vhf.mech;}
    else {x=a[sortKey]||'';y=b[sortKey]||'';}
    if(typeof x === 'string') return x.localeCompare(y,'ru')*sortDir;
    return (x-y)*sortDir;
  });
  return rows;
}

function render(){
  const rows = filtered();
  const html = rows.map((r,i)=>{
    const l = r.light;
    return '<tr class="row" data-i="'+i+'" onclick="showDetail('+i+')">'+
      '<td>'+esc(r.name)+'<div class="note">'+esc(r.district)+'</div></td>'+
      '<td>'+esc(r.center)+'</td>'+
      '<td class="num">'+Math.round(r.dist)+'</td>'+
      '<td class="num">'+Math.round(r.bearing)+'°</td>'+
      '<td>'+badge(r.hf.score)+'</td>'+
      '<td>'+esc(r.hf.best)+' <span class="note">'+esc(r.hf.why)+'</span></td>'+
      '<td class="num">'+r.hf.muf+'</td>'+
      '<td class="num">'+r.hf.luf+'</td>'+
      '<td>'+badge(r.vhf.score)+'</td>'+
      '<td>'+esc(r.vhf.mech)+' <span class="note">'+esc(r.vhf.best)+'</span></td>'+
      '<td class="num">'+(r.vhf.inversion===null?'—':r.vhf.inversion)+'</td>'+
      '<td>'+logBadge(r.name)+'</td>'+
      '<td class="num">'+l.day+'/'+l.grey+'/'+l.night+'</td>'+
      '</tr>';
  }).join('');
  document.getElementById('tbody').innerHTML = html || '<tr><td colspan="13">Ничего не найдено</td></tr>';
  renderHoles();
}
function renderHoles(){
  const box=document.getElementById('holes');
  if(!LOG_STATUS){box.style.display='none';return;}
  const holes=DATA.filter(r=>r.hf.score>=0.6 && !hasQso(r.name));
  box.style.display='block';
  const chips=holes.slice(0,12).map(r=>'<span class="chip" onclick="showHoleDetail(\''+esc(r.name).replace(/'/g,"\\'")+'\')">'+esc(r.name)+' · '+esc(r.hf.best)+' ('+r.hf.score.toFixed(2)+')</span>').join('');
  box.innerHTML='<b>Дыры в журнале:</b> '+holes.length+' регионов, где прохождение хорошее, но нет QSO'+
    ' <span class="note">· всего QSO в журнале: '+LOG_STATUS.total_qso+', обновлено '+esc(LOG_STATUS.updated||'')+'</span>'+
    (chips?'<div>'+chips+'</div>':'');
}
function showHoleDetail(name){
  document.getElementById('q').value=name;
  document.getElementById('logfilter').value='all';
  render();
  const idx=filtered().findIndex(r=>r.name===name);
  if(idx>=0){showDetail(idx);document.getElementById('detail').scrollIntoView({behavior:'smooth'});}
}

function showDetail(i){
  const r = filtered()[i];
  if(!r) return;
  const hfRows = r.hf.bands.map(b=>'<tr><td>'+b.band+'</td><td class="num">'+b.freq+'</td><td>'+badge(b.score)+'</td><td class="note">'+esc(b.why)+'</td></tr>').join('');
  const vhRows = r.vhf.bands.map(b=>'<tr><td>'+b.band+'</td><td class="num">'+b.freq+'</td><td>'+badge(b.score)+'</td><td>'+esc(b.mech)+'</td></tr>').join('');
  const st=logOf(r.name);
  const logLine=st&&st.qso
    ? '<div class="meta">Журнал: <b>'+st.qso+' QSO</b>, подтверждено '+st.confirmed+
      ', диапазоны '+esc((st.bands||[]).join(', '))+(st.last?', последняя '+esc(st.last):'')+
      (st.calls&&st.calls.length?', позывные: '+esc(st.calls.join(', ')):'')+'</div>'
    : '<div class="meta">Журнал: <span class="l-none">нет QSO по этому региону</span></div>';
  const d = document.getElementById('detail');
  d.style.display='block';
  d.innerHTML = '<h2>'+esc(r.name)+' <span class="note">— '+esc(r.center)+'</span></h2>'+
    '<div class="meta">_trassa_: '+Math.round(r.dist)+' км, азимут '+Math.round(r.bearing)+'°, скачков '+r.hf.hops+
    ', foF2 '+r.hf.fof2+' МГц, радиогоризонт '+r.vhf.horizon+' км, освещённость '+r.light.day+'/'+r.light.grey+'/'+r.light.night+
    ', инверсия '+(r.vhf.inversion===null?'—':r.vhf.inversion)+' °C, влажность '+(r.vhf.humidity===null?'—':r.vhf.humidity)+'%</div>'+
    logLine+
    '<div class="grid"><div><h3>КВ</h3><table class="mini"><tr><th>диапазон</th><th>МГц</th><th>оценка</th><th>комментарий</th></tr>'+hfRows+'</table></div>'+
    '<div><h3>УКВ</h3><table class="mini"><tr><th>диапазон</th><th>МГц</th><th>оценка</th><th>механизм</th></tr>'+vhRows+'</table>'+
    '<div class="meta" style="margin-top:8px">LOS '+r.vhf.los+' · тропо '+r.vhf.tropo+' · Es '+r.vhf.es+' · аврора '+r.vhf.aurora+'</div></div></div>'+
    '<p class="note">Клик по другой строке — другая трасса. Сортировка — по заголовкам таблицы.</p>';
}

document.querySelectorAll('th[data-k]').forEach(th=>{
  th.onclick = ()=>{
    const k = th.dataset.k;
    if(sortKey === k) sortDir *= -1;
    else {sortKey = k; sortDir = (k === 'name' || k === 'center' || k === 'best' || k === 'mech') ? 1 : -1;}
    render();
  };
});

function downloadCsv(){
  const rows = filtered();
  const head = ['Регион','Центр','Фед.округ','км','азимут','КВ оценка','Лучший КВ','MUF','LUF','УКВ оценка','Лучший УКВ','Механизм УКВ','Инверсия','День','Сумерки','Ночь','QSO','Подтверждено'];
  const esc = v => '"'+String(v).replace(/"/g,'""')+'"';
  const lines = [head.map(esc).join(';')].concat(rows.map(r=>[
    r.name,r.center,r.district,Math.round(r.dist),Math.round(r.bearing),r.hf.score,r.hf.best,r.hf.muf,r.hf.luf,
    r.vhf.score,r.vhf.best,r.vhf.mech,r.vhf.inversion,r.light.day,r.light.grey,r.light.night,
    (logOf(r.name)||{}).qso||0,(logOf(r.name)||{}).confirmed||0
  ].map(esc).join(';')));
  const blob = new Blob(['\ufeff'+lines.join('\r\n')],{type:'text/csv;charset=utf-8'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'propagation_ru.csv';
  a.click();
  URL.revokeObjectURL(a.href);
}
async function showTargetCheck(grid){
  const box=document.getElementById('qso-check');
  let dest;
  try{ dest=locatorToLatLon(grid); }catch(e){ return; }
  const q=[META.qth_lat,META.qth_lon];
  const geo=gc(q[0],q[1],dest[0],dest[1]);
  const mid=interp(q[0],q[1],dest[0],dest[1],0.5);
  const light=pathLight(q,dest);
  const wx=await fetchWeather([mid]);
  const w=wx&&wx[0]?wx[0]:{inv:null,rh:null};
  const hf=assessHF(geo[0],light.mid_elev,light,META.sfi,META.kp,META.month,mid[0]);
  const vhf=assessVHF(geo[0],mid[0],META.kp,META.month,META.hour,w.inv,w.rh,META.tx_h,META.rx_h);
  const hfRows=hf.bands.map(b=>'<span class="chip">'+esc(b.band)+': '+b.score.toFixed(2)+'</span>').join('');
  box.style.display='block';
  box.innerHTML='<b>Прогноз до '+esc(grid)+'</b> <span class="note">(на текущее время, F10.7 '+META.sfi+', Kp '+META.kp+')</span>'+
    '<div class="meta">'+Math.round(geo[0])+' км, азимут '+Math.round(geo[1])+'°, MUF '+hf.muf+' МГц, LUF '+hf.luf+' МГц, '+
    'лучший КВ '+esc(hf.best)+' ('+hf.score.toFixed(2)+'), УКВ '+esc(vhf.best)+' ('+vhf.score.toFixed(2)+', '+esc(vhf.mech)+')</div>'+
    '<div>'+hfRows+'</div>';
  drawMap();
  const pt=project(dest[1],dest[0]);
  document.getElementById('map').insertAdjacentHTML('beforeend',
    '<circle cx="'+pt[0]+'" cy="'+pt[1]+'" r="5" fill="#b06cff" stroke="#ffffff" stroke-width="1.2">'+
    '<title>Локатор '+esc(grid)+'</title></circle>');
}
render();
drawMap();
/* открытие из журнала: #loc=KO85, #target=KN94BN */
(async function(){
  if(LOG_STATUS){
    document.getElementById('logfilter').style.display='';
    document.getElementById('loglegend').style.display='';
  }
  const h=location.hash;
  const m=h.match(/loc=([A-Za-z0-9]+)/i);
  const t=h.match(/target=([A-Za-z0-9]+)/i);
  if(m){
    document.getElementById('loc').value=m[1].toUpperCase();
    await recalc();
  }
  if(t){ await showTargetCheck(t[1].toUpperCase()); }
})();
</script>
</body>
</html>
"""


def write_report(rows: list, meta: dict, out_path: Path, csv_path: Path, map_json: str) -> None:
    generated = meta["generated"].strftime("%d.%m.%Y %H:%M UTC")
    html = (HTML_TEMPLATE
            .replace("__DATA__", json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
            .replace("__META__", json.dumps(meta, ensure_ascii=False, default=str))
            .replace("__MAPDATA__", map_json)
            .replace("__LOG_STATUS__", "null")
            .replace("__GEN__", generated)
            .replace("__QTH__", meta["qth_label"])
            .replace("__LOC__", meta["locator"])
            .replace("__UTC__", meta["target"].strftime("%d.%m.%Y %H:%M UTC"))
            .replace("__SFI__", str(meta["sfi"]))
            .replace("__SSN__", str(meta["ssn"]))
            .replace("__KP__", str(meta["kp"]))
            .replace("__SRC__", meta["source"]))
    out_path.write_text(html, encoding="utf-8")

    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow([
            "Регион", "Центр", "Фед.округ", "Расстояние, км", "Азимут, °",
            "КВ оценка", "Лучший КВ диапазон", "MUF, МГц", "LUF, МГц",
            "УКВ оценка", "Лучший УКВ диапазон", "Механизм УКВ",
            "Инверсия T850-T2m, °C", "День", "Сумерки", "Ночь", "Освещённость середины, °",
        ])
        for r in rows:
            writer.writerow([
                r["name"], r["center"], r["district"], round(r["dist"]), round(r["bearing"]),
                r["hf"]["score"], r["hf"]["best"], r["hf"]["muf"], r["hf"]["luf"],
                r["vhf"]["score"], r["vhf"]["best"], r["vhf"]["mech"],
                r["vhf"]["inversion"], r["light"]["day"], r["light"]["grey"],
                r["light"]["night"], r["light"]["mid_elev"],
            ])


# ---------------------------------------------------------------------------
# Главная
# ---------------------------------------------------------------------------

def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception as exc:
            log(f"! config.json не прочитан: {exc}")
    return {}


def main() -> int:
    cfg = load_config()
    parser = argparse.ArgumentParser(description="Оценка прохождения КВ и УКВ по регионам России")
    parser.add_argument("--lat", type=float, default=cfg.get("qth_lat"))
    parser.add_argument("--lon", type=float, default=cfg.get("qth_lon"))
    parser.add_argument("--locator", default=cfg.get("locator"))
    parser.add_argument("--region", help="использовать координаты административного центра региона")
    parser.add_argument("--call", default=cfg.get("call", ""))
    parser.add_argument("--offset", type=float, default=cfg.get("offset_hours", 0),
                        help="сдвиг времени от текущего, часы (например 3)")
    parser.add_argument("--offline", action="store_true", default=bool(cfg.get("offline", False)),
                        help="только кэш, без обращений к сети")
    parser.add_argument("--out", default=str(BASE / "propagation_report.html"))
    args = parser.parse_args()

    try:
        regions = json.loads(REGIONS_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        log(f"! Не удалось прочитать regions.json: {exc}")
        return 1
    log(f"Регионов загружено: {len(regions)}")

    qth_lat, qth_lon, qth_label = args.lat, args.lon, "заданные координаты"
    if args.region:
        found = [r for r in regions if args.region.lower() in r["name"].lower()]
        if not found:
            log(f"! Регион '{args.region}' не найден")
            return 1
        region = found[0]
        qth_lat, qth_lon = region["lat"], region["lon"]
        qth_label = f"{region['name']} / {region['center']}"
    elif args.locator:
        try:
            qth_lat, qth_lon = locator_to_latlon(args.locator)
            qth_label = f"locator {args.locator.upper()}"
        except Exception as exc:
            log(f"! {exc}")
            return 1
    if qth_lat is None or qth_lon is None:
        qth_lat, qth_lon = 55.7558, 37.6173
        qth_label = "Москва (по умолчанию)"

    generated = datetime.now(timezone.utc)
    target = (generated + timedelta(hours=args.offset)).replace(minute=0, second=0, microsecond=0)
    log(f"QTH: {qth_label} ({qth_lat:.3f}, {qth_lon:.3f}) · время: {target:%Y-%m-%d %H:%M} UTC")

    space = get_space_weather(args.offline)

    qth = (qth_lat, qth_lon)
    mids = []
    prepared = []
    for region in regions:
        dest = (region["lat"], region["lon"])
        dist, bearing = great_circle(qth[0], qth[1], dest[0], dest[1])
        mid = interp(qth[0], qth[1], dest[0], dest[1], 0.5)
        light = path_light(qth, dest, target)
        mids.append(mid)
        prepared.append((region, dist, bearing, mid, light))

    weather = get_weather(mids, target, args.offline)

    tx_h = float(cfg.get("tx_antenna_height_m", 10))
    rx_h = float(cfg.get("rx_antenna_height_m", 10))

    rows = []
    for i, (region, dist, bearing, mid, light) in enumerate(prepared):
        hf = assess_hf(dist, light["mid_elev"], light, space["sfi"], space["kp"],
                       target.month, mid[0])
        vhf = assess_vhf(dist, mid[0], space["kp"], target.month, target.hour + args.offset % 1,
                         weather[i] or {}, tx_h, rx_h)
        rows.append({
            "name": region["name"], "center": region["center"],
            "district": region.get("district", ""),
            "lat": region["lat"], "lon": region["lon"],
            "dist": round(dist, 1), "bearing": round(bearing, 1),
            "hf": hf, "vhf": vhf, "light": light,
        })

    rows.sort(key=lambda r: r["hf"]["score"], reverse=True)
    meta = {
        "generated": generated, "target": target,
        "qth_label": qth_label, "qth_lat": round(qth_lat, 4), "qth_lon": round(qth_lon, 4),
        "locator": (args.locator or "").upper() or f"{qth_lat:.2f},{qth_lon:.2f}",
        "target_iso": target.isoformat(), "month": target.month, "hour": target.hour,
        "tx_h": tx_h, "rx_h": rx_h,
        "call": args.call, "sfi": space["sfi"], "ssn": space["ssn"], "kp": space["kp"],
        "source": space["source"], "region_count": len(rows),
    }
    map_path = BASE / "map_data.json"
    if map_path.exists():
        map_json = map_path.read_text(encoding="utf-8")
    else:
        log("! map_data.json не найден — карта будет пустой (запустите tools/build_map_data.py)")
        map_json = json.dumps({"w": 1000, "h": 520, "paths": []})

    out_path = Path(args.out)
    csv_path = out_path.with_name("propagation_report.csv")
    write_report(rows, meta, out_path, csv_path, map_json)

    best_hf = rows[:5]
    log("")
    log("Лучшие направления по КВ:")
    for r in best_hf:
        log(f"  {r['name']:<45} КВ {r['hf']['score']:.2f} ({r['hf']['best']}), "
            f"MUF {r['hf']['muf']} МГц, УКВ {r['vhf']['score']:.2f} ({r['vhf']['mech']})")
    log("")
    log(f"Отчёт: {out_path}")
    log(f"CSV:   {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
