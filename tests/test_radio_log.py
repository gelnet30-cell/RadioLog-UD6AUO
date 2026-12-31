#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты журнала: проверка данных, база, ADIF и запуск интерфейса."""

import hashlib
import http.client
import io
import json
import os
import math
import socket
import sqlite3
import sys
import tempfile
import textwrap
import threading
import time
import tkinter as tk
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import auto_update as au  # noqa: E402
import radio_log as rl  # noqa: E402


class ValidationTests(unittest.TestCase):
    def test_normalize_basic(self):
        qso = rl.normalize_qso({
            "callsign": " r1abc/p ",
            "qso_date": "07.11.2026",
            "time_on": "1432",
            "band": "20M",
            "freq": "14,074",
            "mode": "ft8",
            "grid": "ko85ab",
        })
        self.assertEqual(qso["callsign"], "R1ABC/P")
        self.assertEqual(qso["qso_date"], "2026-11-07")
        self.assertEqual(qso["time_on"], "14:32")
        self.assertEqual(qso["band"], "20m")
        self.assertAlmostEqual(qso["freq"], 14.074)
        self.assertEqual(qso["mode"], "FT8")
        self.assertEqual(qso["grid"], "KO85AB")

    def test_band_derived_from_freq(self):
        qso = rl.normalize_qso({
            "callsign": "DL1ABC",
            "freq": "7.1",
            "mode": "SSB",
        })
        self.assertEqual(qso["band"], "40m")
        self.assertTrue(qso["qso_date"])
        self.assertTrue(qso["time_on"])

    def test_invalid_callsign(self):
        with self.assertRaises(ValueError):
            rl.normalize_qso({"callsign": "??", "band": "20m", "mode": "SSB"})

    def test_invalid_date(self):
        with self.assertRaises(ValueError):
            rl.normalize_qso({
                "callsign": "R1ABC", "qso_date": "2026-13-40",
                "band": "20m", "mode": "SSB",
            })

    def test_invalid_freq(self):
        with self.assertRaises(ValueError):
            rl.normalize_qso({
                "callsign": "R1ABC", "freq": "abc",
                "band": "20m", "mode": "SSB",
            })

    def test_invalid_grid(self):
        with self.assertRaises(ValueError):
            rl.normalize_qso({
                "callsign": "R1ABC", "band": "20m", "mode": "SSB",
                "grid": "123",
            })

    def test_band_from_freq_helper(self):
        self.assertEqual(rl.band_from_freq(145.5), "2m")
        self.assertEqual(rl.band_from_freq(433.5), "70cm")
        self.assertEqual(rl.band_from_freq(123.0), "")

    def test_grid_to_latlon(self):
        self.assertEqual(rl.grid_to_latlon("KO85"), (55.5, 37.0))
        lat, lon = rl.grid_to_latlon("KO85AB")
        self.assertAlmostEqual(lat, 55.0625, places=4)
        self.assertAlmostEqual(lon, 36.0417, places=4)
        self.assertIsNone(rl.grid_to_latlon("12"))

    def test_distance_bearing_and_formatting(self):
        moscow = rl.grid_to_latlon("KO85")
        berlin = rl.grid_to_latlon("JO62")
        km = rl.distance_km(*moscow, *berlin)
        self.assertAlmostEqual(km, 1595, delta=10)
        azimuth = rl.bearing_deg(*moscow, *berlin)
        self.assertAlmostEqual(azimuth, 268, delta=3)
        self.assertEqual(rl.compass_point(azimuth), "З")
        self.assertEqual(rl.format_distance(km), "1 595 км")
        self.assertEqual(rl.format_distance(4.24), "4.2 км")

    def test_qso_geo_requires_both_locators(self):
        self.assertIsNone(rl.qso_geo({"grid": "JO62"}, ""))
        self.assertIsNone(rl.qso_geo({"grid": ""}, "KO85"))
        geo = rl.qso_geo({"grid": "JO62"}, "KO85")
        self.assertIsNotNone(geo)
        self.assertAlmostEqual(geo[0], 1595, delta=10)

    def test_distance_in_miles(self):
        self.assertAlmostEqual(rl.km_to_miles(1609.344), 1000.0)
        self.assertEqual(rl.format_distance_miles(1595), "991 миля")
        self.assertEqual(rl.format_distance_miles(3.2), "2.0 мили")
        self.assertEqual(rl.format_distance_miles(8.05), "5.0 миль")
        both = rl.format_distance_both(1595)
        self.assertIn("1 595 км", both)
        self.assertIn("991 миля", both)

    def test_aeqd_projection(self):
        x, y = rl.project_aeqd(55.5, 37.0, 55.5, 37.0)
        self.assertAlmostEqual(x, 0.0)
        self.assertAlmostEqual(y, 0.0)
        x, y = rl.project_aeqd(55.5, 38.0, 55.5, 37.0)
        self.assertGreater(x, 0.0)
        self.assertLess(y, 0.0)
        x, y = rl.project_aeqd(0.0, 90.0, 0.0, 0.0)
        self.assertGreater(x, 0.0)
        self.assertAlmostEqual(y, 0.0, places=6)
        self.assertAlmostEqual(math.hypot(x, y), math.pi / 2, places=6)

    def test_great_circle_path(self):
        path = rl.great_circle_path(55.5, 37.0, 52.5, 13.4, steps=12)
        self.assertEqual(len(path), 13)
        self.assertAlmostEqual(path[0][0], 55.5, places=6)
        self.assertAlmostEqual(path[0][1], 37.0, places=6)
        self.assertAlmostEqual(path[-1][0], 52.5, places=6)
        self.assertAlmostEqual(path[-1][1], 13.4, places=6)

    def test_world_land_data(self):
        rings = rl.world_land_rings()
        self.assertGreater(len(rings), 50)
        points = [point for ring in rings for point in ring]
        self.assertGreater(len(points), 500)
        lats = [lat for lat, _lon in points]
        lons = [lon for _lat, lon in points]
        self.assertLess(min(lats), -60)
        self.assertGreater(max(lats), 60)
        self.assertLess(min(lons), -100)
        self.assertGreater(max(lons), 100)

    def test_qsl_normalization(self):
        qso = rl.normalize_qso({
            "callsign": "R1ABC", "band": "20m", "mode": "SSB",
            "qsl_sent": "да", "qsl_sent_date": "05.11.2026",
            "qsl_recv": "Y", "qsl_via": "lotw",
        })
        self.assertEqual(qso["qsl_sent"], "Y")
        self.assertEqual(qso["qsl_sent_date"], "2026-11-05")
        self.assertEqual(qso["qsl_recv"], "Y")
        self.assertEqual(qso["qsl_via"], "LoTW")

        empty = rl.normalize_qso({
            "callsign": "R1ABC", "band": "20m", "mode": "SSB",
            "qsl_via": "неизвестно",
        })
        self.assertEqual(empty["qsl_sent"], "")
        self.assertEqual(empty["qsl_via"], "")

    def test_awards_parsing(self):
        found = rl.parse_awards(
            "RDA: MO-01, IOTA=EU-001; WFF rff-1234 RAFA: RA-03"
        )
        self.assertEqual(found["RDA"], {"MO-01"})
        self.assertEqual(found["IOTA"], {"EU-001"})
        self.assertEqual(found["WFF"], {"RFF-1234"})
        self.assertEqual(found["RAFA"], {"RA-03"})
        self.assertEqual(rl.parse_awards(""), {})
        self.assertEqual(rl.parse_awards("RDA:"), {})

        qso = rl.normalize_qso({
            "callsign": "R1ABC", "band": "20m", "mode": "SSB",
            "awards": "  RDA:  MO-01   IOTA: EU-001 ",
        })
        self.assertEqual(qso["awards"], "RDA: MO-01 IOTA: EU-001")

    def test_theme_palettes_are_complete(self):
        keys = set(rl.THEMES["dark"])
        for name, palette in rl.THEMES.items():
            self.assertEqual(set(palette), keys, name)
            for key, value in palette.items():
                self.assertRegex(value, r"^#[0-9a-fA-F]{6}$", f"{name}.{key}")
        self.assertEqual(set(rl.THEME_ORDER) - {"system"}, set(rl.THEMES))
        self.assertEqual(set(rl.THEME_LABELS), set(rl.THEME_ORDER))
        for name in ("nord", "dracula", "gruvbox"):
            self.assertIn(name, rl.THEME_DARK)
        self.assertNotIn("solarized", rl.THEME_DARK)

    def test_default_db_path(self):
        self.assertEqual(rl.default_db_path().name, "radio_log.db")
        fake = Path(tempfile.gettempdir()) / "UD6AUO_V2.0.exe"
        with mock.patch.object(rl.sys, "frozen", True, create=True), \
                mock.patch.object(rl.sys, "executable", str(fake)):
            self.assertEqual(
                rl.default_db_path(),
                fake.resolve().with_name("radio_log.db"),
            )

    def test_version_comparison(self):
        self.assertTrue(rl.version_is_newer("2.1", "2.0"))
        self.assertTrue(rl.version_is_newer("2.0.1", "2.0"))
        self.assertFalse(rl.version_is_newer("2.0", "2.0"))
        self.assertFalse(rl.version_is_newer("2.0.0", "2.0"))
        self.assertFalse(rl.version_is_newer("1.9", "2.0"))

    def test_update_url_validation(self):
        self.assertEqual(
            rl.validate_update_url(" https://disk.yandex.ru/d/abc "),
            "https://disk.yandex.ru/d/abc",
        )
        with self.assertRaises(ValueError):
            rl.validate_update_url(
                "https://disk.yandex.ru/client/disk/UD6AUO_TEST_1"
            )
        with self.assertRaises(ValueError):
            rl.validate_update_url("https://example.com/file.exe")

    def test_is_latin_keysym(self):
        self.assertTrue(rl.is_latin_keysym("v"))
        self.assertTrue(rl.is_latin_keysym("C"))
        self.assertFalse(rl.is_latin_keysym("??"))
        self.assertFalse(rl.is_latin_keysym("Cyrillic_em"))
        self.assertFalse(rl.is_latin_keysym(""))

    def test_update_manifest_parsing(self):
        info = rl.parse_update_manifest(
            '{"version":"2.1","file":"Радиолюбительский_журнал_UD6AUO.exe",'
            '"notes":"Исправления","sha256":"ABC"}'
        )
        self.assertEqual(info.version, "2.1")
        self.assertEqual(info.file, "Радиолюбительский_журнал_UD6AUO.exe")
        self.assertEqual(info.notes, "Исправления")
        self.assertEqual(info.sha256, "abc")
        with self.assertRaises(ValueError):
            rl.parse_update_manifest('{"file":"x.exe"}')

    def test_pick_exe_prefers_newest_version(self):
        items = [
            {
                "type": "file", "name": "UD6AUO_V2.0.exe",
                "modified": "2026-01-01T00:00:00+00:00",
            },
            {
                "type": "file", "name": "UD6AUO_V2.2.exe",
                "modified": "2026-01-02T00:00:00+00:00",
            },
            {
                "type": "file", "name": "Радиолюбительский_журнал_UD6AUO.exe",
                "modified": "2026-01-03T00:00:00+00:00",
            },
            {
                "type": "file", "name": "radio_log.db",
                "modified": "2026-01-04T00:00:00+00:00",
            },
        ]
        self.assertEqual(
            rl._pick_exe(items)["name"], "UD6AUO_V2.2.exe"
        )

    def test_fetch_update_info_reads_manifest(self):
        items = [
            {
                "type": "file", "name": "version.json",
                "modified": "2026-01-01T00:00:00+00:00",
            },
            {
                "type": "file", "name": "Радиолюбительский_журнал_UD6AUO.exe",
                "modified": "2026-01-01T00:00:00+00:00",
            },
        ]

        def href(_key, path, timeout=12.0):
            return "href:" + path

        with mock.patch.object(
            rl, "yandex_public_items", return_value=items
        ), mock.patch.object(
            rl, "yandex_download_href", side_effect=href
        ), mock.patch.object(
            rl, "_http_text",
            return_value=(
                '{"version":"2.2","file":"Радиолюбительский_журнал_UD6AUO.exe",'
                '"notes":"fix"}'
            ),
        ):
            info = rl.fetch_update_info("https://disk.yandex.ru/d/x")
        self.assertEqual(info.version, "2.2")
        self.assertEqual(info.notes, "fix")
        self.assertEqual(info.download_url, "href:/Радиолюбительский_журнал_UD6AUO.exe")

    def test_fetch_update_info_falls_back_to_exe(self):
        items = [
            {
                "type": "file", "name": "Радиолюбительский_журнал_UD6AUO.exe",
                "modified": "2026-01-01T00:00:00+00:00",
            },
        ]
        with mock.patch.object(
            rl, "yandex_public_items", return_value=items
        ), mock.patch.object(
            rl, "yandex_download_href", return_value="href"
        ):
            info = rl.fetch_update_info("https://disk.yandex.ru/d/x")
        self.assertEqual(info.version, "")
        self.assertEqual(info.file, "Радиолюбительский_журнал_UD6AUO.exe")


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = rl.LogbookDB(Path(self.tmp.name) / "test.db")
        self.qsos = [
            rl.normalize_qso({
                "callsign": "R1ABC", "qso_date": "2026-11-01",
                "time_on": "10:00", "band": "20m", "freq": "14.074",
                "mode": "FT8", "country": "Россия",
            }),
            rl.normalize_qso({
                "callsign": "DL1ABC", "qso_date": "2026-11-02",
                "time_on": "11:00", "band": "40m", "freq": "7.1",
                "mode": "SSB", "country": "Германия",
            }),
            rl.normalize_qso({
                "callsign": "R1ABC", "qso_date": "2026-11-03",
                "time_on": "12:00", "band": "20m", "freq": "14.2",
                "mode": "SSB", "country": "Россия",
            }),
        ]

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_upper_callsign_index_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = rl.LogbookDB(Path(tmp) / "idx.db")
            names = {
                row[1] for row in db.conn.execute("PRAGMA index_list(qso)")
            }
            self.assertIn("idx_qso_call_upper", names)
            plan = db.conn.execute(
                "EXPLAIN QUERY PLAN SELECT callsign FROM qso WHERE UPPER(callsign) = ?",
                ("R1ABC",),
            ).fetchall()
            self.assertIn("idx_qso_call_upper", str([tuple(row) for row in plan]))
            db.close()

    def test_crud_and_filters(self):
        ids = [self.db.add(qso) for qso in self.qsos]
        self.assertEqual(self.db.count(), 3)
        self.assertEqual(len(self.db.query()), 3)
        self.assertEqual(len(self.db.query(search="dl1")), 1)
        self.assertEqual(len(self.db.query(band="20m")), 2)
        self.assertEqual(len(self.db.query(mode="SSB")), 2)
        self.assertEqual(self.db.count_callsign("R1ABC"), 2)
        self.assertEqual(self.db.count_callsign("r1abc"), 2)
        self.assertEqual(self.db.count_callsign("DL1ABC"), 1)
        self.assertEqual(self.db.count_callsign("N0CALL"), 0)
        self.assertEqual(self.db.count_callsign(""), 0)
        recent = self.db.recent_callsign("r1abc")
        self.assertEqual(
            [row["qso_date"] for row in recent], ["2026-11-03", "2026-11-01"]
        )
        self.assertEqual(len(self.db.recent_callsign("R1ABC", limit=1)), 1)
        self.assertEqual(self.db.recent_callsign("N0CALL"), [])
        self.assertEqual(
            len(self.db.query(date_from="2026-11-02", date_to="2026-11-03")), 2
        )

        qso = self.db.get(ids[0])
        qso["name"] = "Иван"
        self.db.update(ids[0], qso)
        self.assertEqual(self.db.get(ids[0])["name"], "Иван")

        self.assertEqual(
            len(self.db.find_similar("R1ABC", "2026-11-01", "20m", "FT8")), 1
        )
        self.assertEqual(
            len(self.db.find_similar(
                "R1ABC", "2026-11-01", "20m", "FT8", exclude_id=ids[0]
            )), 0
        )

        self.db.delete([ids[1]])
        self.assertEqual(self.db.count(), 2)

    def test_similar_and_duplicate_use_base_call(self):
        qso = rl.normalize_qso({
            "callsign": "R1ABC", "qso_date": "2026-11-05",
            "time_on": "10:00", "band": "20m", "freq": "14.074",
            "mode": "FT8",
        })
        self.db.add(qso)

        # Базовый позывной и время в формате ADIF считаются тем же QSO.
        same = dict(qso, callsign="R1ABC/P", time_on="1000")
        self.assertIsNotNone(self.db.is_duplicate(same))
        self.assertEqual(
            len(self.db.find_similar("R1ABC/P", "2026-11-05", "20m", "FT8")), 1
        )

        other_time = dict(qso, callsign="R1ABC/P", time_on="11:00")
        self.assertIsNone(self.db.is_duplicate(other_time))
        other_band = dict(qso, time_on="10:00", band="40m")
        self.assertIsNone(self.db.is_duplicate(other_band))

    def test_similar_is_not_limited_to_five(self):
        for hour in range(8):
            self.db.add(rl.normalize_qso({
                "callsign": "R1ABC", "qso_date": "2026-11-06",
                "time_on": f"{hour + 1:02d}:00", "band": "20m",
                "freq": "14.074", "mode": "FT8",
            }))
        self.assertEqual(
            len(self.db.find_similar("R1ABC", "2026-11-06", "20m", "FT8")), 8
        )

    def test_concurrent_writers_from_several_connections(self):
        """HTTP-сервер и GUI пишут в один файл без «database is locked»."""
        errors: list[Exception] = []

        def worker(index: int) -> None:
            try:
                db = rl.LogbookDB(self.db.path)
                try:
                    for number in range(10):
                        db.add(rl.normalize_qso({
                            "callsign": f"R{index}{number:02d}AA",
                            "qso_date": "2026-11-07", "time_on": "12:00",
                            "band": "20m", "freq": "14.074", "mode": "FT8",
                        }))
                finally:
                    db.close()
            except Exception as exc:  # noqa: BLE001 - тест собирает ошибки
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(index,)) for index in range(3)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertFalse(errors)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(self.db.count(), 30)

    def test_stats(self):
        for qso in self.qsos:
            self.db.add(qso)
        stats = self.db.stats()
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["unique_calls"], 2)
        self.assertEqual(stats["countries"], 2)
        self.assertEqual(stats["countries_confirmed"], 0)
        self.assertEqual(stats["by_band"][0], ("20m", 2))
        self.assertEqual(stats["first_date"], "2026-11-01")
        self.assertEqual(stats["last_date"], "2026-11-03")

    def test_awards_progress(self):
        confirmed = dict(self.qsos[0])
        confirmed.update(
            grid="KO85AB", awards="RDA: MO-01, IOTA: EU-001",
            qsl_recv="Y",
        )
        worked = dict(self.qsos[1])
        worked.update(
            grid="JO62", awards="RDA: MO-01, WFF: RFF-1234",
        )
        for qso in (confirmed, worked):
            self.db.add(qso)
        progress = {
            name: (done, confirmed_count)
            for name, done, confirmed_count in self.db.stats()["awards"]
        }
        self.assertEqual(progress["DXCC (страны)"], (2, 1))
        self.assertEqual(progress["RDA"], (1, 1))
        self.assertEqual(progress["IOTA"], (1, 1))
        self.assertEqual(progress["WFF"], (1, 0))
        self.assertEqual(progress["RAFA"], (0, 0))
        self.assertEqual(progress["Квадраты локатора"], (2, 1))

    def test_backup_copies_data_and_rotates(self):
        for qso in self.qsos:
            self.db.add(qso)
        folder = Path(self.tmp.name) / "backups"
        first = rl.create_db_backup(self.db.path, keep=2, backup_dir=folder)
        self.assertIsNotNone(first)
        self.assertTrue(first.exists())
        copy = rl.LogbookDB(first)
        try:
            self.assertEqual(copy.count(), 3)
        finally:
            copy.close()

        for _ in range(3):
            rl.create_db_backup(self.db.path, keep=2, backup_dir=folder)
        self.assertEqual(len(list(folder.glob("test_*.db"))), 2)

    def test_backup_skips_empty_db(self):
        folder = Path(self.tmp.name) / "backups"
        self.assertIsNone(
            rl.create_db_backup(self.db.path, backup_dir=folder)
        )
        self.assertFalse(folder.exists())

    def test_migration_adds_qsl_columns(self):
        path = Path(self.tmp.name) / "old.db"
        conn = sqlite3.connect(path)
        conn.execute(
            "CREATE TABLE qso ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "qso_date TEXT NOT NULL DEFAULT '',"
            "time_on TEXT NOT NULL DEFAULT '',"
            "time_off TEXT NOT NULL DEFAULT '',"
            "callsign TEXT NOT NULL DEFAULT '',"
            "band TEXT NOT NULL DEFAULT '',"
            "freq REAL,"
            "mode TEXT NOT NULL DEFAULT '',"
            "rst_sent TEXT NOT NULL DEFAULT '',"
            "rst_recv TEXT NOT NULL DEFAULT '',"
            "name TEXT NOT NULL DEFAULT '',"
            "qth TEXT NOT NULL DEFAULT '',"
            "grid TEXT NOT NULL DEFAULT '',"
            "country TEXT NOT NULL DEFAULT '',"
            "power TEXT NOT NULL DEFAULT '',"
            "operator TEXT NOT NULL DEFAULT '',"
            "comment TEXT NOT NULL DEFAULT '',"
            "created_at TEXT NOT NULL DEFAULT '')"
        )
        conn.execute(
            "INSERT INTO qso (callsign, qso_date, band, mode) "
            "VALUES ('R1ABC', '2026-11-01', '20m', 'SSB')"
        )
        conn.commit()
        conn.close()

        old_db = rl.LogbookDB(path)
        try:
            rows = old_db.query()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["callsign"], "R1ABC")
            for field in (
                "qsl_sent", "qsl_sent_date", "qsl_recv",
                "qsl_recv_date", "qsl_via", "awards",
            ):
                self.assertIn(field, rows[0])
                self.assertEqual(rows[0][field], "")
        finally:
            old_db.close()

    def test_qsl_tracking_and_filters(self):
        sent_only = dict(self.qsos[0])
        sent_only.update(
            qsl_sent="Y", qsl_sent_date="2026-11-05", qsl_via="LoTW"
        )
        received = dict(self.qsos[1])
        received.update(
            qsl_sent="Y", qsl_recv="Y", qsl_via="Бумага",
            qsl_recv_date="2026-11-06",
        )
        for qso in (sent_only, received, self.qsos[2]):
            self.db.add(qso)
        self.assertEqual(len(self.db.query(qsl="Ожидают ответа")), 1)
        self.assertEqual(len(self.db.query(qsl="Получены")), 1)
        self.assertEqual(len(self.db.query(qsl="Не отправлены")), 1)
        self.assertEqual(len(self.db.query(qsl="")), 3)


class WorkedIndicatorTests(unittest.TestCase):
    """Проверка подсказки «новый / уже работан» без запуска интерфейса."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = rl.LogbookDB(Path(self.tmp.name) / "worked.db")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def _add(self, call, date, band, mode, country="", grid="", awards=""):
        self.db.add(rl.normalize_qso({
            "callsign": call, "qso_date": date, "time_on": "10:00",
            "band": band, "mode": mode, "country": country,
            "grid": grid, "awards": awards,
        }))

    def test_summary_exact_and_base_callsign(self):
        self._add("R1ABC", "2026-01-01", "20m", "FT8")
        self._add("R1ABC", "2026-02-01", "40m", "CW")
        self._add("R1ABC/P", "2026-03-01", "80m", "SSB")

        exact = self.db.worked_summary("r1abc")
        self.assertEqual(exact["count"], 2)
        self.assertEqual(exact["last"]["qso_date"], "2026-02-01")
        self.assertEqual(exact["bands"], {"20M", "40M"})
        self.assertEqual(exact["modes"], {"FT8", "CW"})

        suffix = self.db.worked_summary("R1ABC/P")
        self.assertEqual(suffix["count"], 1)
        self.assertEqual(suffix["callsign"], "R1ABC/P")

        base = self.db.worked_summary("R1ABC/QRP")
        self.assertEqual(base["count"], 2)
        self.assertEqual(base["callsign"], "R1ABC")

        empty = self.db.worked_summary("N0CALL")
        self.assertEqual(empty["count"], 0)
        self.assertIsNone(empty["last"])
        self.assertEqual(self.db.worked_summary("")["count"], 0)

    def test_known_slots_and_new_call(self):
        self._add(
            "DL1ABC", "2026-01-01", "20m", "SSB",
            "Германия", "JO30AA", "RDA: MO-01",
        )
        known = self.db.known_slots()
        self.assertIn("ГЕРМАНИЯ", known["countries"])
        self.assertIn("JO30", known["grids"])
        self.assertIn("MO-01", known["awards"]["RDA"])

        current = {
            "band": "20m", "mode": "SSB",
            "country": "Польша", "grid": "KO85AA", "awards": "RDA: MO-02",
        }
        text, kind = rl.describe_worked(
            self.db.worked_summary("SP9NEW"), known, current, "SP9NEW"
        )
        self.assertEqual(kind, "new")
        self.assertIn("Новый позывной", text)
        self.assertIn("новая страна", text)
        self.assertIn("новый квадрат", text)
        self.assertIn("новые награды: RDA MO-02", text)

    def test_worked_call_with_new_band_mode_and_all_old(self):
        self._add(
            "R1ABC", "2026-01-01", "20m", "FT8", "Россия", "KO85AA"
        )
        summary = self.db.worked_summary("R1ABC")
        known = self.db.known_slots()

        text, kind = rl.describe_worked(
            summary, known,
            {"band": "40m", "mode": "CW", "country": "Россия",
             "grid": "KO85AA", "awards": ""},
            "R1ABC",
        )
        self.assertEqual(kind, "new")
        self.assertIn("Работано: 1 QSO", text)
        self.assertIn("2026-01-01", text)
        self.assertIn("новый диапазон", text)
        self.assertIn("новая мода", text)
        self.assertNotIn("новая страна", text)

        text, kind = rl.describe_worked(
            summary, known,
            {"band": "20m", "mode": "FT8", "country": "Россия",
             "grid": "KO85AA", "awards": ""},
            "R1ABC",
        )
        self.assertEqual(kind, "worked")
        self.assertIn("всё уже было", text)

    def test_base_call_is_reported_in_text(self):
        self._add("R1ABC", "2026-01-01", "20m", "SSB", "Россия")
        text, _kind = rl.describe_worked(
            self.db.worked_summary("R1ABC/P"), self.db.known_slots(),
            {"band": "20m", "mode": "SSB", "country": "Россия",
             "grid": "", "awards": ""},
            "R1ABC/P",
        )
        self.assertIn("как R1ABC", text)


def make_udp_packet(
    kind: int, fields: dict[str, str], version: int = 1
) -> bytes:
    """Пакет в формате WSJT-X: magic, версия, тип, ADIF-поля."""
    body = "".join(
        f"<{tag}:{len(str(value))}>{value}" for tag, value in fields.items()
    )
    return (
        rl.UDP_MAGIC + bytes([version, kind]) + (body + "<EOR>").encode("utf-8")
    )


class UdpPacketTests(unittest.TestCase):
    """Разбор датаграмм WSJT-X/JTDX и настройки UDP."""

    def test_parse_decode_and_qso(self):
        packet = make_udp_packet(rl.UDP_TYPE_DECODE, {
            "CALL": "DL1ABC", "GRID": "JO30", "FREQ": "14.074", "MODE": "FT8",
        })
        parsed = rl.parse_wsjt_udp(packet)
        self.assertIsNotNone(parsed)
        kind, record = parsed
        self.assertEqual(kind, rl.UDP_TYPE_DECODE)
        self.assertEqual(record["CALL"], "DL1ABC")
        self.assertEqual(record["GRID"], "JO30")

        packet = make_udp_packet(rl.UDP_TYPE_QSO, {
            "QSO_DATE": "20261102", "TIME_ON": "120000", "CALL": "DL1ABC",
            "BAND": "20m", "MODE": "FT8", "RST_SENT": "59",
        })
        parsed = rl.parse_wsjt_udp(packet)
        self.assertEqual(parsed[0], rl.UDP_TYPE_QSO)
        self.assertEqual(parsed[1]["QSO_DATE"], "20261102")

    def test_parse_decode_and_qso_real_header(self):
        """Настоящий WSJT-X шлёт отдельные байты версии и типа."""
        raw = (
            rl.UDP_MAGIC + bytes([1, rl.UDP_TYPE_QSO])
            + b"<CALL:6>DL1ABC<EOR>"
        )
        parsed = rl.parse_wsjt_udp(raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[0], rl.UDP_TYPE_QSO)
        self.assertEqual(parsed[1]["CALL"], "DL1ABC")

        raw_v2 = make_udp_packet(rl.UDP_TYPE_DECODE, {"CALL": "R1ABC"}, 2)
        self.assertEqual(rl.parse_wsjt_udp(raw_v2)[0], rl.UDP_TYPE_DECODE)

    def test_parse_invalid_packets(self):
        self.assertIsNone(rl.parse_wsjt_udp(b""))
        self.assertIsNone(rl.parse_wsjt_udp(b"NOTWSJT"))
        self.assertIsNone(rl.parse_wsjt_udp(make_udp_packet(1, {"X": "1"})))
        # Неизвестная версия протокола не разбирается.
        self.assertIsNone(
            rl.parse_wsjt_udp(make_udp_packet(rl.UDP_TYPE_DECODE, {}, 9))
        )
        # Старый неверный формат (двухбайтный тип без версии) не поддерживается.
        self.assertIsNone(
            rl.parse_wsjt_udp(rl.UDP_MAGIC + b"\x00\x02<EOR>")
        )

    def test_phone_setup_uri(self):
        uri = rl.phone_setup_uri("http://192.168.0.10:8765", "abc 123")
        self.assertTrue(uri.startswith("radiolog://setup?"))
        self.assertIn("addr=http%3A%2F%2F192.168.0.10%3A8765", uri)
        self.assertIn("token=abc+123", uri)

    def test_settings_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            settings = rl.LookupSettings(
                udp_enabled=True, udp_host="0.0.0.0",
                udp_port=2238, udp_autosave=False,
                phone_sync_enabled=True, phone_sync_port=8766,
                phone_sync_token="abc123",
            )
            settings.save(path)
            loaded = rl.LookupSettings.load(path)
            self.assertTrue(loaded.udp_enabled)
            self.assertEqual(loaded.udp_host, "0.0.0.0")
            self.assertEqual(loaded.udp_port, 2238)
            self.assertFalse(loaded.udp_autosave)
            self.assertTrue(loaded.phone_sync_enabled)
            self.assertEqual(loaded.phone_sync_port, 8766)
            self.assertEqual(loaded.phone_sync_token, "abc123")

    def test_monitor_receives_datagram(self):
        monitor = rl.UdpMonitor("127.0.0.1", 0)
        monitor.start()
        if not monitor.active:
            self.skipTest(f"UDP недоступен: {monitor.error}")
        try:
            port = monitor.socket.getsockname()[1]
            sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sender.sendto(
                    make_udp_packet(rl.UDP_TYPE_DECODE, {"CALL": "R1ABC"}),
                    ("127.0.0.1", port),
                )
            finally:
                sender.close()
            events = []
            for _ in range(20):
                events = monitor.drain()
                if events:
                    break
                time.sleep(0.05)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0][0], rl.UDP_TYPE_DECODE)
            self.assertEqual(events[0][1]["CALL"], "R1ABC")
        finally:
            monitor.close()
            self.assertFalse(monitor.active)


class JtdxImportTests(unittest.TestCase):
    """Тесты импорта из ADIF файла JTDX."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.db = rl.LogbookDB(self.db_path)
        self.adif_path = Path(self.tmp.name) / "jtdx.adi"

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_import_jtdx_basic(self):
        """Базовый импорт из JTDX ADIF файла."""
        adif_text = (
            "<CALL:6>UT1ABC<QSO_DATE:8>20261101<TIME_ON:4>1000"
            "<FREQ:5>14.07<MODE:3>FT8<RST_SENT:2>59<RST_RCVD:2>59"
            "<GRID:4>KO85<EOR>\n"
            "<CALL:5>R1ABC<QSO_DATE:8>20261102<TIME_ON:4>1100"
            "<FREQ:4>7.07<MODE:3>SSB<RST_SENT:3>599<RST_RCVD:3>599"
            "<EOR>\n"
        )
        self.adif_path.write_text(adif_text, encoding="utf-8")

        count = self.db.import_jtdx_adif(str(self.adif_path), limit=50)
        self.assertEqual(count, 2)
        self.assertEqual(self.db.count(), 2)

    def test_import_jtdx_skips_duplicates(self):
        """Импорт пропускает дубликаты по (callsign, date, time, band, mode)."""
        adif_text = (
            "<CALL:6>UT1ABC<QSO_DATE:8>20261101<TIME_ON:4>1000"
            "<FREQ:5>14.07<MODE:3>FT8<RST_SENT:2>59<RST_RCVD:2>59"
            "<EOR>"
        )
        self.adif_path.write_text(adif_text, encoding="utf-8")

        # Добавим ту же запись напрямую
        qso = rl.normalize_qso({
            "callsign": "UT1ABC", "qso_date": "2026-11-01",
            "time_on": "10:00", "band": "20m", "freq": "14.07",
            "mode": "FT8",
        })
        self.db.add(qso)
        self.assertEqual(self.db.count(), 1)

        # Импорт не должен добавить дубликат
        count = self.db.import_jtdx_adif(str(self.adif_path), limit=50)
        self.assertEqual(count, 0)
        self.assertEqual(self.db.count(), 1)

    def test_import_jtdx_skips_base_call_and_seconds(self):
        """Дубликат с суффиксом и временем «ЧЧММСС» тоже пропускается."""
        qso = rl.normalize_qso({
            "callsign": "R1ABC", "qso_date": "2026-11-01",
            "time_on": "10:00", "band": "20m", "freq": "14.07",
            "mode": "FT8",
        })
        self.db.add(qso)
        self.adif_path.write_text(
            "<CALL:7>R1ABC/P<QSO_DATE:8>20261101<TIME_ON:6>100000"
            "<FREQ:5>14.07<MODE:3>FT8<EOR>",
            encoding="utf-8",
        )
        self.assertEqual(self.db.import_jtdx_adif(str(self.adif_path)), 0)
        self.assertEqual(self.db.count(), 1)

    def test_import_jtdx_limit(self):
        """Параметр limit ограничивает число записей."""
        lines = []
        for i in range(10):
            lines.append(
                f"<CALL:6>UT{i:02d}AB<QSO_DATE:8>202611{i+1:02d}"
                f"<TIME_ON:4>{10+i:02d}00<FREQ:5>14.0{i}<MODE:3>FT8"
                "<RST_SENT:2>59<RST_RCVD:2>59<EOR>"
            )
        adif_text = "\n".join(lines)
        self.adif_path.write_text(adif_text, encoding="utf-8")

        # limit=3: должны добавиться последние 3
        count = self.db.import_jtdx_adif(str(self.adif_path), limit=3)
        self.assertEqual(count, 3)
        self.assertEqual(self.db.count(), 3)

    def test_import_jtdx_nonexistent_file(self):
        """Импорт несуществующего файла возвращает 0."""
        count = self.db.import_jtdx_adif("/nonexistent/path.adi", limit=10)
        self.assertEqual(count, 0)

    def test_import_jtdx_empty_file(self):
        """Импорт пустого файла возвращает 0."""
        self.adif_path.write_text("", encoding="utf-8")
        count = self.db.import_jtdx_adif(str(self.adif_path), limit=10)
        self.assertEqual(count, 0)


class AdifTests(unittest.TestCase):
    def test_roundtrip(self):
        qso = rl.normalize_qso({
            "callsign": "R1ABC", "qso_date": "2026-11-07",
            "time_on": "14:32", "time_off": "14:40", "band": "20m",
            "freq": "14.074", "mode": "FT8", "rst_sent": "599",
            "rst_recv": "579", "name": "Иван", "qth": "Москва",
            "grid": "KO85", "country": "Россия", "power": "100 Вт",
            "operator": "R1ABC", "comment": "Тестовая связь",
        })
        text = rl.export_adif([qso])
        self.assertIn("<ADIF_VER:5>3.1.4", text)
        self.assertIn("<EOH>", text)
        self.assertIn("<EOR>", text)
        self.assertIn("<CALL:5>R1ABC", text)

        records = rl.parse_adif(text)
        self.assertEqual(len(records), 1)
        restored = rl.qso_from_adif(records[0])
        for field in rl.FIELDS:
            if field == "freq":
                self.assertAlmostEqual(restored[field], qso[field])
            else:
                self.assertEqual(restored[field], qso[field])

    def test_import_usb_and_freq(self):
        text = (
            "<CALL:6>DL1ABC<QSO_DATE:8>20261107<TIME_ON:4>1432"
            "<FREQ:4>7.10<MODE:3>USB<RST_SENT:2>59<RST_RCVD:2>59"
            "<EOR>"
        )
        records = rl.parse_adif(text)
        qso = rl.qso_from_adif(records[0])
        self.assertEqual(qso["band"], "40m")
        self.assertEqual(qso["mode"], "SSB")
        self.assertEqual(qso["time_on"], "14:32")

    def test_qsl_adif_roundtrip(self):
        qso = rl.normalize_qso({
            "callsign": "R1ABC", "qso_date": "2026-11-07",
            "band": "20m", "mode": "FT8",
            "qsl_sent": "Y", "qsl_sent_date": "2026-11-08",
            "qsl_recv": "Y", "qsl_recv_date": "2026-11-09",
            "qsl_via": "LoTW",
        })
        text = rl.export_adif([qso])
        self.assertIn("<LOTW_QSL_SENT:1>Y", text)
        self.assertIn("<LOTW_QSL_RCVD:1>Y", text)
        restored = rl.qso_from_adif(rl.parse_adif(text)[0])
        self.assertEqual(restored["qsl_sent"], "Y")
        self.assertEqual(restored["qsl_recv"], "Y")
        self.assertEqual(restored["qsl_sent_date"], "2026-11-08")
        self.assertEqual(restored["qsl_recv_date"], "2026-11-09")
        self.assertEqual(restored["qsl_via"], "LoTW")

    def test_qsl_from_several_systems_is_merged(self):
        text = (
            "<CALL:5>R1ABC<QSO_DATE:8>20261107<TIME_ON:4>1432"
            "<BAND:3>20m<MODE:3>FT8"
            "<QSL_SENT:1>Y<QSLSDATE:8>20261108"
            "<LOTW_QSL_RCVD:1>Y<LOTW_QSLRDATE:8>20261109<EOR>"
        )
        qso = rl.qso_from_adif(rl.parse_adif(text)[0])
        self.assertEqual(qso["qsl_sent"], "Y")
        self.assertEqual(qso["qsl_recv"], "Y")
        self.assertEqual(qso["qsl_via"], "LoTW")
        self.assertEqual(qso["qsl_sent_date"], "2026-11-08")
        self.assertEqual(qso["qsl_recv_date"], "2026-11-09")

    def test_invalid_adif_date_is_rejected(self):
        self.assertEqual(rl._adif_date_to_iso("20261345"), "")
        text = (
            "<CALL:5>R1ABC<QSO_DATE:8>20261345<TIME_ON:4>1432"
            "<BAND:3>20m<MODE:3>FT8<EOR>"
        )
        with self.assertRaises(ValueError):
            rl.qso_from_adif(rl.parse_adif(text)[0])

    def test_import_paper_qsl(self):
        text = (
            "<CALL:5>R1ABC<QSO_DATE:8>20261107<TIME_ON:4>1432"
            "<BAND:3>20m<MODE:3>SSB"
            "<QSL_SENT:1>Y<QSLSDATE:8>20261108"
            "<QSL_RCVD:1>Y<QSLRDATE:8>20261109<EOR>"
        )
        qso = rl.qso_from_adif(rl.parse_adif(text)[0])
        self.assertEqual(qso["qsl_via"], "Бумага")
        self.assertEqual(qso["qsl_sent_date"], "2026-11-08")
        self.assertEqual(qso["qsl_recv_date"], "2026-11-09")

    def test_awards_adif_roundtrip(self):
        qso = rl.normalize_qso({
            "callsign": "R1ABC", "qso_date": "2026-11-07",
            "band": "20m", "mode": "SSB",
            "awards": "RDA: MO-01, IOTA: EU-001, WFF: RFF-1234",
        })
        text = rl.export_adif([qso])
        self.assertIn("<RDA:", text)
        self.assertIn("MO-01", text)
        restored = rl.qso_from_adif(rl.parse_adif(text)[0])
        self.assertEqual(
            rl.parse_awards(restored["awards"]),
            rl.parse_awards(qso["awards"]),
        )

        imported = rl.qso_from_adif(rl.parse_adif(
            "<CALL:5>R1ABC<QSO_DATE:8>20261107<TIME_ON:4>1432"
            "<BAND:3>20m<MODE:3>SSB<RAFA:5>RA-03<RDA:5>MO-01<EOR>"
        )[0])
        self.assertIn("RDA:MO-01", imported["awards"])
        self.assertIn("RAFA:RA-03", imported["awards"])

    def test_submode(self):
        text = (
            "<CALL:5>R1ABC<QSO_DATE:8>20261107<TIME_ON:4>1432"
            "<BAND:3>20m<MODE:4>MFSK<SUBMODE:3>FT8<EOR>"
        )
        qso = rl.qso_from_adif(rl.parse_adif(text)[0])
        self.assertEqual(qso["mode"], "FT8")

    def test_skip_record_without_date(self):
        with self.assertRaises(ValueError):
            rl.qso_from_adif({"CALL": "R1ABC", "BAND": "20m", "MODE": "SSB"})

    def test_read_cp1251(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log.adi"
            path.write_bytes("<COMMENT:5>Тест<EOR>".encode("cp1251"))
            text = rl.read_text_file(path)
            self.assertIn("Тест", text)


class ContestCalendarTests(unittest.TestCase):
    ICS = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "DTSTART:20261113T140000Z\r\n"
        "DTEND:20261113T155900Z\r\n"
        "SUMMARY:Открытые соревнования\\, \"нулевого\" района России\\,\r\n"
        " проводится с 13.11.2026 14:00 UTC по 13.11.2026 15:59 UTC\r\n"
        "LOCATION: Диапазон(ы): 160 м\\, 80 м. Модуляция: CW\\, SSB.\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\n"
        "DTSTART;TZID=Europe/Moscow:20261113T200000\r\n"
        "DTEND;TZID=Europe/Moscow:20261113T215900\r\n"
        "SUMMARY:Зоя\r\n"
        "LOCATION: Диапазон(ы): 144 МГц. Модуляция: FM.\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )

    def test_parse_ics(self):
        events = rl.parse_contest_ics(self.ICS)
        self.assertEqual(len(events), 2)
        first, second = events
        self.assertEqual(
            first.name, 'Открытые соревнования, "нулевого" района России'
        )
        self.assertIn("Диапазоны: 160 м, 80 м", first.details)
        self.assertEqual(first.start.hour, 14)
        self.assertEqual(first.end.hour, 15)

        # Europe/Moscow в календаре QRZ.RU — это UTC+3.
        self.assertEqual(second.name, "Зоя")
        self.assertEqual(second.start.hour, 20)
        self.assertEqual(
            second.start.astimezone(rl.timezone.utc).hour, 17
        )

    def test_upcoming_filter(self):
        events = rl.parse_contest_ics(self.ICS)
        now = rl.datetime(2026, 11, 13, 16, 30, tzinfo=rl.timezone.utc)
        upcoming = rl.upcoming_contests(events, now=now)
        self.assertEqual([event.name for event in upcoming], ["Зоя"])

        now = rl.datetime(2026, 11, 13, 12, 0, tzinfo=rl.timezone.utc)
        self.assertEqual(len(rl.upcoming_contests(events, now=now)), 2)

    def test_time_range(self):
        events = rl.parse_contest_ics(self.ICS)
        self.assertEqual(
            rl.contest_time_range(events[0]), "13.11 14:00–15:59 UTC"
        )

    def test_bad_lines_ignored(self):
        text = (
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
            "SUMMARY:Без времени\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        self.assertEqual(rl.parse_contest_ics(text), [])


class CallbookTests(unittest.TestCase):
    def test_parse_qrz_xml(self):
        xml = textwrap.dedent("""\
            <?xml version="1.0"?>
            <QRZDatabase version="1.0" xmlns="http://api.qrz.ru/namespace">
            <Callsign>
                <call>ua9oty</call>
                <surname>Ильюхин</surname>
                <name>Сергей</name>
                <name2>Юрьевич</name2>
                <city>Новосибирск-89,</city>
                <country>Россия</country>
                <grid>NO13</grid>
            </Callsign>
            <Session><session_id>abc</session_id></Session>
            </QRZDatabase>
        """)
        data = rl.parse_qrz_xml(xml)
        self.assertEqual(data["callsign"], "UA9OTY")
        self.assertEqual(data["name"], "Ильюхин Сергей Юрьевич")
        self.assertEqual(data["qth"], "Новосибирск-89")
        self.assertEqual(data["grid"], "NO13")
        self.assertEqual(data["country"], "Россия")

    def test_parse_qrz_xml_errors(self):
        xml_403 = (
            "<QRZDatabase><session><errorcode>403</errorcode>"
            "<error>Wrong user name or password</error></session>"
            "</QRZDatabase>"
        )
        with self.assertRaises(rl.CallbookError) as ctx:
            rl.parse_qrz_session(xml_403)
        self.assertEqual(ctx.exception.code, 403)
        self.assertIn("логин", str(ctx.exception))

        xml_404 = (
            "<QRZDatabase><session><errorcode>404</errorcode>"
            "<error>Callsign not found</error></session></QRZDatabase>"
        )
        with self.assertRaises(rl.CallbookError) as ctx:
            rl.parse_qrz_xml(xml_404)
        self.assertEqual(ctx.exception.code, 404)
        self.assertIn("не найден", str(ctx.exception))

    def test_parse_qrz_public_html(self):
        page = textwrap.dedent("""\
            <html><body>
            <img src="/images/flags/48/Russia.png" alt="Россия" title="Россия">
            <h1><b>UA9OTY</b></h1>
            <div id="infoBlock">
            <div style="font-family:Verdana,Helvetica,Arial Cyr,sans-serif;font-size:1.2em;margin:10px 0 20px 0;line-height:1.2em">
                    <b>Сергей Юрьевич И</b>
            <div style="color:gray;"><b>Sergey Yurievich I</b></div>
                    <br>
                    Новосибирск-89, Россия<br>
                <br>
                </div>
            </div>
            </body></html>
        """)
        data = rl.parse_qrz_public_html(page)
        self.assertEqual(data["callsign"], "UA9OTY")
        self.assertEqual(data["name"], "Сергей Юрьевич И")
        self.assertEqual(data["qth"], "Новосибирск-89")
        self.assertEqual(data["country"], "Россия")

        not_found = "<html><body>Позывной не найден</body></html>"
        self.assertEqual(rl.parse_qrz_public_html(not_found), {})

    def test_parse_hamqth_json(self):
        data = rl.parse_hamqth_json({
            "callbook": {
                "callsign": "dl1abc",
                "name": "Klaus Brackmann",
                "qth": "Kreiensen",
                "grid": "jo42",
                "country": "Germany",
            }
        })
        self.assertEqual(data["callsign"], "DL1ABC")
        self.assertEqual(data["name"], "Klaus Brackmann")
        self.assertEqual(data["qth"], "Kreiensen")
        self.assertEqual(data["grid"], "JO42")
        self.assertEqual(data["country"], "Germany")

    def test_parse_hamlog(self):
        page = textwrap.dedent("""\
            <p class="progress-callsign mb-4">ua9oty</p>
            <span class="progress-summary-label">HQSL</span>
            <strong class="progress-summary-value">10</strong>
            <span class="progress-summary-label">Issued awards</span>
            <strong class="progress-summary-value">0</strong>
            <span class="progress-summary-label">Activity</span>
            <strong class="progress-summary-value">23 Feb 2024</strong>
        """)
        data = rl.parse_hamlog_progress(page)
        self.assertEqual(data["callsign"], "UA9OTY")
        self.assertEqual(data["hqsl"], "10")
        self.assertEqual(data["awards"], "0")
        self.assertEqual(data["activity"], "23.02.2024")

        form = '<input type="hidden" name="csrf-progress" value="token123">'
        self.assertEqual(rl.parse_hamlog_csrf(form), "token123")
        reversed_form = '<input type="hidden" value="token456" name="csrf-progress">'
        self.assertEqual(rl.parse_hamlog_csrf(reversed_form), "token456")
        self.assertEqual(rl.parse_hamlog_csrf("<html></html>"), "")

    def test_settings_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            settings = rl.LookupSettings(
                qrz_user="user",
                qrz_password="secret",
                hamqth_user="R1ABC",
                hamqth_password="hamqth-secret",
                hamlog_enabled=False,
                dark_theme=False,
                theme="classic",
            )
            self.assertEqual(settings.save(path), path)
            loaded = rl.LookupSettings.load(path)
            self.assertEqual(loaded.qrz_user, "user")
            self.assertEqual(loaded.qrz_password, "secret")
            self.assertEqual(loaded.hamqth_user, "R1ABC")
            self.assertEqual(loaded.hamqth_password, "hamqth-secret")
            self.assertFalse(loaded.hamlog_enabled)
            self.assertTrue(loaded.qrz_public_fallback)
            self.assertFalse(loaded.dark_theme)
            self.assertEqual(loaded.theme, "classic")
            self.assertEqual(loaded.qrz_agent, f"{rl.APP_ID} {rl.APP_VERSION}")

            missing = rl.LookupSettings.load(Path(tmp) / "missing.json")
            self.assertEqual(missing.qrz_user, "")
            self.assertTrue(missing.qrz_public_fallback)
            self.assertTrue(missing.dark_theme)
            self.assertEqual(missing.theme, "")

    def test_merge_priority(self):
        result = rl.LookupResult("DL1ABC")
        result.merge({"name": "Первый", "qth": ""}, "Источник 1")
        result.merge(
            {"name": "Второй", "qth": "Город", "grid": "JO42"},
            "Источник 2",
        )
        self.assertEqual(result.name, "Первый")
        self.assertEqual(result.qth, "Город")
        self.assertEqual(result.grid, "JO42")
        self.assertEqual(result.sources, ["Источник 1", "Источник 2"])
        self.assertEqual(
            result.fields(), {"name": "Первый", "qth": "Город", "grid": "JO42"}
        )

    def test_invalid_callsign_without_network(self):
        callbook = rl.Callbook(rl.LookupSettings(
            qrz_public_fallback=False, hamlog_enabled=False
        ))
        with self.assertRaises(rl.CallbookError):
            callbook.lookup("??")


class G90Tests(unittest.TestCase):
    def test_parse_frequency(self):
        body = bytes.fromhex("03 00 50 15 14 00")
        self.assertEqual(rl.CivRig.parse_frequency(body), 14_155_000)

    def test_parse_frequency_invalid(self):
        with self.assertRaises(rl.G90Error):
            rl.CivRig.parse_frequency(b"\x03\x00\x50")
        with self.assertRaises(rl.G90Error):
            rl.CivRig.parse_frequency(bytes.fromhex("04 00 50 15 14 00"))

    def test_parse_meter(self):
        self.assertEqual(
            rl.CivRig.parse_meter(bytes.fromhex("15 02 00 59"), 0x02), 0x59
        )
        self.assertEqual(
            rl.CivRig.parse_meter(bytes.fromhex("15 02 00 6C"), 0x02), 0x6C
        )
        self.assertIsNone(
            rl.CivRig.parse_meter(bytes.fromhex("15 11 00 59"), 0x02)
        )
        self.assertIsNone(rl.CivRig.parse_meter(b"\x15\x02\x00", 0x02))

    def test_set_frequency_payload(self):
        profile = rl.RIG_PROFILES["g90"]
        client = rl.CivRig("COM1", profile)
        sent = []
        client._transact = lambda cmd, payload=b"": sent.append((cmd, payload))
        client.set_frequency(14_155_000)
        self.assertEqual(sent, [(0x00, bytes.fromhex("00 50 15 14 00"))])

    def test_detect_address_keeps_found_address(self):
        profile = rl.RIG_PROFILES["g90"]
        client = rl.CivRig("COM1", profile)
        seen = []

        def fake_read() -> int:
            seen.append(client._radio_address)
            if client._radio_address == 0x70:
                return 14_155_000
            raise rl.G90Error("нет ответа")

        client.read_frequency = fake_read  # type: ignore[method-assign]
        client._detect_address()
        self.assertEqual(seen, [0x88, 0x70])
        # Найденный адрес должен сохраниться для следующих запросов,
        # иначе G90 перестаёт отвечать после open().
        self.assertEqual(client._radio_address, 0x70)

    def test_detect_address_resets_when_not_found(self):
        profile = rl.RIG_PROFILES["g90"]
        client = rl.CivRig("COM1", profile)
        client.read_frequency = lambda: (_ for _ in ()).throw(
            rl.G90Error("нет ответа")
        )  # type: ignore[method-assign]
        with self.assertRaises(rl.G90Error):
            client._detect_address()
        self.assertEqual(client._radio_address, 0)

    @unittest.skipIf(rl.serial is None, "pyserial не установлен")
    def test_open_releases_control_lines(self):
        """DTR/RTS должны сниматься, иначе G90 переходит на передачу."""

        class FakeHandle:
            dtr = True
            rts = True

            def reset_input_buffer(self):
                pass

            def close(self):
                pass

        handle = FakeHandle()
        client = rl.CivRig("COM1", rl.RIG_PROFILES["g90"])
        with mock.patch.object(
            rl.serial, "Serial", return_value=handle
        ):
            client._open_port()
        try:
            self.assertFalse(handle.dtr)
            self.assertFalse(handle.rts)
        finally:
            client.close()

    def test_set_mode_mapping(self):
        profile = rl.RIG_PROFILES["g90"]
        client = rl.CivRig("COM1", profile)
        sent = []
        client._transact = lambda cmd, payload=b"": sent.append((cmd, payload))
        for mode in ("SSB", "CW", "AM", "LSB", "USB"):
            client.set_mode(mode)
        self.assertEqual(
            sent,
            [(0x01, b"\x01"), (0x01, b"\x03"), (0x01, b"\x02"),
             (0x01, b"\x00"), (0x01, b"\x01")],
        )
        with self.assertRaises(rl.G90Error):
            client.set_mode("FT8")

    def test_rig_state(self):
        state = rl.RigState(frequency=14_155_000, mode="USB")
        self.assertAlmostEqual(state.freq_mhz, 14.155)
        self.assertEqual(state.band, "20m")
        self.assertEqual(state.log_mode, "SSB")
        state.mode = "CWR"
        self.assertEqual(state.log_mode, "CW")
        state.mode = "LSB"
        self.assertEqual(state.log_mode, "SSB")
        state.mode = "AM"
        self.assertEqual(state.log_mode, "AM")

    def test_settings_g90_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            settings = rl.LookupSettings(
                g90_port="COM6", g90_baud=19200, g90_autoconnect=True
            )
            settings.save(path)
            loaded = rl.LookupSettings.load(path)
            self.assertEqual(loaded.g90_port, "COM6")
            self.assertEqual(loaded.g90_baud, 19200)
            self.assertTrue(loaded.g90_autoconnect)

            path.write_text(
                '{"g90_port": "COM7", "g90_baud": "38400"}', encoding="utf-8"
            )
            loaded = rl.LookupSettings.load(path)
            self.assertEqual(loaded.g90_port, "COM7")
            self.assertEqual(loaded.g90_baud, 38400)
            self.assertFalse(loaded.g90_autoconnect)


class CivRigProfileTests(unittest.TestCase):
    """Тесты для профилей трансиверов CI-V."""

    def test_g90_profile(self):
        profile = rl.RIG_PROFILES["g90"]
        self.assertEqual(profile.name, "Xiegu G90")
        self.assertEqual(profile.default_addresses, (0x88, 0x70, 0xA4))
        self.assertEqual(profile.default_baud, 19200)
        self.assertEqual(profile.write_delay, 0)
        self.assertEqual(profile.baud_min, 19200)
        self.assertEqual(profile.baud_max, 19200)

    def test_x6100_profile(self):
        profile = rl.RIG_PROFILES["x6100"]
        self.assertEqual(profile.name, "Xiegu X6100")
        self.assertEqual(profile.default_addresses, (0xA4,))
        self.assertEqual(profile.default_baud, 19200)
        self.assertAlmostEqual(profile.write_delay, 0.003)
        self.assertEqual(profile.baud_min, 300)
        self.assertEqual(profile.baud_max, 19200)

    def test_x6200_profile(self):
        profile = rl.RIG_PROFILES["x6200"]
        self.assertEqual(profile.name, "Xiegu X6200")
        self.assertEqual(profile.default_addresses, (0xA4,))
        self.assertEqual(profile.default_baud, 19200)
        self.assertAlmostEqual(profile.write_delay, 0.003)

    def test_new_settings_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            settings = rl.LookupSettings(
                rig_model="x6100",
                rig_port="COM8",
                rig_baud=9600,
                rig_autoconnect=True,
            )
            settings.save(path)
            loaded = rl.LookupSettings.load(path)
            self.assertEqual(loaded.rig_model, "x6100")
            self.assertEqual(loaded.rig_port, "COM8")
            self.assertEqual(loaded.rig_baud, 9600)
            self.assertTrue(loaded.rig_autoconnect)


class YaesuCatTests(unittest.TestCase):
    """Тесты протокола Yaesu CAT (FT-450, FT-710, FT-1000MP, FT-600, FT-850)."""

    def test_profile_registry(self):
        for key in ("ft450", "ft710", "ft1000mp", "ft600", "ft850"):
            self.assertIn(key, rl.YAESU_PROFILES)
            self.assertIn(key, rl.ALL_RIG_PROFILES)
            self.assertIsInstance(
                rl.ALL_RIG_PROFILES[key], rl.YaesuCatProfile
            )
        # CI-V профили остались на месте
        self.assertIn("g90", rl.ALL_RIG_PROFILES)
        self.assertIn("x6100", rl.ALL_RIG_PROFILES)
        self.assertIs(rl.rig_profile("ft450"), rl.YAESU_PROFILES["ft450"])
        self.assertIs(rl.rig_profile("неизвестно"), rl.RIG_PROFILES["g90"])
        self.assertIs(rl.rig_profile(None), rl.RIG_PROFILES["g90"])

    def test_profile_defaults(self):
        ft450 = rl.YAESU_PROFILES["ft450"]
        self.assertEqual(ft450.protocol, rl.PROTOCOL_YAESU_ASCII)
        self.assertEqual(ft450.default_baud, 4800)
        self.assertEqual(ft450.stopbits, 2)
        ft710 = rl.YAESU_PROFILES["ft710"]
        self.assertEqual(ft710.protocol, rl.PROTOCOL_YAESU_ASCII)
        self.assertEqual(ft710.freq_digits, 11)
        self.assertEqual(ft710.stopbits, 1)
        self.assertEqual(ft710.baud_min, 4800)
        self.assertEqual(ft710.baud_max, 115200)
        self.assertEqual(ft710.default_baud, 9600)
        ft1000mp = rl.YAESU_PROFILES["ft1000mp"]
        self.assertEqual(ft1000mp.protocol, rl.PROTOCOL_YAESU_BINARY)
        self.assertEqual(ft1000mp.status_length, 16)
        self.assertEqual(ft1000mp.default_baud, 4800)
        ft600 = rl.YAESU_PROFILES["ft600"]
        self.assertEqual(ft600.status_length, 19)
        self.assertEqual(ft600.mode_offset, 6)
        ft850 = rl.YAESU_PROFILES["ft850"]
        self.assertEqual(ft850.protocol, rl.PROTOCOL_YAESU_BINARY)
        self.assertEqual(ft850.status_length, 19)
        self.assertEqual(ft850.freq_offset, 2)
        self.assertEqual(ft850.mode_offset, 7)
        self.assertEqual(ft850.default_baud, 4800)
        self.assertEqual(ft850.stopbits, 2)

    def test_create_rig_dialects(self):
        self.assertIsInstance(
            rl.create_rig("COM1", rl.YAESU_PROFILES["ft450"]),
            rl.YaesuAsciiRig,
        )
        self.assertIsInstance(
            rl.create_rig("COM1", rl.YAESU_PROFILES["ft710"]),
            rl.YaesuAsciiRig,
        )
        self.assertIsInstance(
            rl.create_rig("COM1", rl.YAESU_PROFILES["ft1000mp"]),
            rl.YaesuBinaryRig,
        )
        self.assertIsInstance(
            rl.create_rig("COM1", rl.YAESU_PROFILES["ft600"], baud=4800),
            rl.YaesuBinaryRig,
        )
        self.assertIsInstance(
            rl.create_rig("COM1", rl.YAESU_PROFILES["ft850"], baud=4800),
            rl.YaesuBinaryRig,
        )
        self.assertIsInstance(
            rl.create_rig("COM1", rl.RIG_PROFILES["g90"]), rl.CivRig
        )

    def test_short_names(self):
        self.assertEqual(rl.rig_short_name(rl.RIG_PROFILES["g90"]), "G90")
        self.assertEqual(rl.rig_short_name(rl.YAESU_PROFILES["ft450"]), "FT-450")
        self.assertEqual(rl.rig_short_name(rl.YAESU_PROFILES["ft710"]), "FT-710")
        self.assertEqual(
            rl.rig_short_name(rl.YAESU_PROFILES["ft1000mp"]), "FT-1000MP"
        )
        self.assertEqual(rl.rig_short_name(None), "G90")
        self.assertEqual(rl.RIG_SHORT_NAMES["ft600"], "FT-600")
        self.assertEqual(rl.rig_short_name(rl.YAESU_PROFILES["ft850"]), "FT-850")

    # -- ASCII CAT (FT-450 / FT-450D) --------------------------------------
    def test_ascii_frequency(self):
        self.assertEqual(
            rl.YaesuAsciiRig.build_frequency("FA", 14_250_000),
            "FA014250000",
        )
        self.assertEqual(
            rl.YaesuAsciiRig.parse_frequency("FA014250000"), 14_250_000
        )
        self.assertEqual(
            rl.YaesuAsciiRig.parse_frequency("FA000007074000"), 7_074_000
        )
        with self.assertRaises(rl.YaesuCatError):
            rl.YaesuAsciiRig.parse_frequency("FA")

    def test_ascii_mode(self):
        self.assertEqual(rl.YaesuAsciiRig.parse_mode("MD01"), "LSB")
        self.assertEqual(rl.YaesuAsciiRig.parse_mode("MD02"), "USB")
        self.assertEqual(rl.YaesuAsciiRig.parse_mode("MD03"), "CW")
        self.assertEqual(rl.YaesuAsciiRig.parse_mode("MD05"), "AM")
        self.assertEqual(rl.YaesuAsciiRig.parse_mode("MD0A"), "DATA-USB")
        self.assertEqual(rl.YaesuAsciiRig.parse_mode("MD0Z"), "MD-Z")
        with self.assertRaises(rl.YaesuCatError):
            rl.YaesuAsciiRig.parse_mode("MD")

    def test_ascii_s_meter(self):
        self.assertEqual(rl.YaesuAsciiRig.parse_s_meter("SM0059"), 59)
        self.assertEqual(rl.YaesuAsciiRig.parse_s_meter("SM0150"), 150)
        self.assertIsNone(rl.YaesuAsciiRig.parse_s_meter("SM"))

    def test_ascii_set_commands(self):
        client = rl.YaesuAsciiRig("COM1", rl.YAESU_PROFILES["ft450"])
        sent: list[str] = []
        client._send = sent.append  # type: ignore[method-assign]
        client.set_frequency(14_250_000)
        client.set_mode("CW")
        client.set_mode("usb")
        self.assertEqual(sent, ["FA014250000", "MD03", "MD02"])
        with self.assertRaises(rl.YaesuCatError):
            client.set_mode("FT8")

    # -- текстовый CAT (FT-710, «новый» протокол Yaesu) --------------------
    def test_ft710_frequency(self):
        profile = rl.YAESU_PROFILES["ft710"]
        client = rl.YaesuAsciiRig("COM1", profile)
        sent: list[str] = []
        client._send = sent.append  # type: ignore[method-assign]
        client.set_frequency(14_250_000)
        client.set_frequency(7_074_000)
        self.assertEqual(sent, ["FA00014250000", "FA00007074000"])
        self.assertEqual(
            rl.YaesuAsciiRig.parse_frequency("FA00014250000"), 14_250_000
        )
        self.assertEqual(
            rl.YaesuAsciiRig.parse_frequency("FA00007074000"), 7_074_000
        )
        # FT-450 всё ещё использует 9 цифр — профили не должны мешать друг другу
        self.assertEqual(
            rl.YaesuAsciiRig.build_frequency("FA", 14_250_000, 9),
            "FA014250000",
        )

    def test_ft710_mode_and_meter(self):
        self.assertEqual(rl.YaesuAsciiRig.parse_mode("MD01"), "LSB")
        self.assertEqual(rl.YaesuAsciiRig.parse_mode("MD02"), "USB")
        self.assertEqual(rl.YaesuAsciiRig.parse_mode("MD0C"), "DATA-FM")
        self.assertEqual(rl.YaesuAsciiRig.parse_s_meter("SM0130"), 130)
        client = rl.YaesuAsciiRig("COM1", rl.YAESU_PROFILES["ft710"])
        sent: list[str] = []
        client._send = sent.append  # type: ignore[method-assign]
        client.set_mode("CW")
        client.set_mode("PACKET")
        self.assertEqual(sent, ["MD03", "MD0A"])

    def test_ft710_read_state(self):
        client = rl.YaesuAsciiRig("COM1", rl.YAESU_PROFILES["ft710"])
        replies = {"FA": "FA00014250000", "MD0": "MD02"}
        client._query = replies.__getitem__  # type: ignore[method-assign]
        client.read_s_meter = lambda: 130  # type: ignore[method-assign]
        state = client.read_state()
        self.assertEqual(state.frequency, 14_250_000)
        self.assertEqual(state.mode, "USB")
        self.assertEqual(state.log_mode, "SSB")
        self.assertEqual(state.band, "20m")
        self.assertEqual(state.s_meter, 130)

    def test_ft710_in_settings_dialog(self):
        self.assertIn("ft710", rl.G90SettingsDialog.RIG_MODELS)
        profile = rl.YAESU_PROFILES["ft710"]
        bauds = [
            baud for baud in rl.G90SettingsDialog.BAUDS
            if profile.baud_min <= baud <= profile.baud_max
        ]
        self.assertIn(9600, bauds)
        self.assertIn(115200, bauds)
        self.assertNotIn(2400, bauds)
        self.assertIs(rl.rig_profile("Yaesu FT-710"), profile)

    # -- двоичный CAT (FT-1000MP Mark-V) -----------------------------------
    def test_binary_bcd(self):
        self.assertEqual(
            rl.YaesuBinaryRig.encode_bcd(14_250_000), b"\x00\x50\x42\x01"
        )
        self.assertEqual(
            rl.YaesuBinaryRig.decode_bcd(b"\x00\x50\x42\x01"), 1_425_000
        )
        # В блоке статуса FT-1000MP полубайты переставлены местами
        self.assertEqual(
            rl.YaesuBinaryRig.decode_bcd(
                bytes([0x00, 0x05, 0x24, 0x10]), swap_nibbles=True
            ),
            1_425_000,
        )
        with self.assertRaises(rl.YaesuCatError):
            rl.YaesuBinaryRig.decode_bcd(b"")

    def test_ft1000mp_status_frequency(self):
        profile = rl.YAESU_PROFILES["ft1000mp"]
        raw = bytes([0x00, 0x00, 0x05, 0x24, 0x10])
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_frequency(raw, profile),
            14_250_000,
        )
        with self.assertRaises(rl.YaesuCatError):
            rl.YaesuBinaryRig.parse_status_frequency(b"\x00\x00", profile)

    def test_ft1000mp_mode(self):
        profile = rl.YAESU_PROFILES["ft1000mp"]
        raw = bytearray(profile.status_length)
        raw[7] = 0x01
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_mode(bytes(raw), profile), "USB"
        )
        raw[7] = 0x02
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_mode(bytes(raw), profile), "CW"
        )
        # Бит 7 байта 8 — инверсия боковой полосы
        raw[7] = 0x02
        raw[8] = 0x80
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_mode(bytes(raw), profile), "CWR"
        )
        with self.assertRaises(rl.YaesuCatError):
            rl.YaesuBinaryRig.parse_status_mode(b"\x00", profile)

    def test_ft1000mp_set_commands(self):
        client = rl.YaesuBinaryRig("COM1", rl.YAESU_PROFILES["ft1000mp"])
        sent: list[bytes] = []
        client._write = sent.append  # type: ignore[method-assign]
        client.set_frequency(14_250_000)
        client.set_mode("USB")
        client.set_mode("CW")
        self.assertEqual(
            sent,
            [
                b"\x00\x50\x42\x01\x0a",
                b"\x00\x00\x00\x01\x0c",
                b"\x00\x00\x00\x02\x0c",
            ],
        )
        with self.assertRaises(rl.YaesuCatError):
            client.set_mode("FT8")

    # -- двоичный CAT (FT-600 / System 600) --------------------------------
    def test_ft600_status_frequency(self):
        profile = rl.YAESU_PROFILES["ft600"]
        # 0x15BE68 * 10 = 14 250 000 Гц
        raw = bytes([0x00, 0x15, 0xBE, 0x68]) + bytes(15)
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_frequency(raw, profile),
            14_250_000,
        )
        with self.assertRaises(rl.YaesuCatError):
            rl.YaesuBinaryRig.parse_status_frequency(b"\x00\x15", profile)

    def test_ft600_mode(self):
        profile = rl.YAESU_PROFILES["ft600"]
        raw = bytearray(profile.status_length)
        raw[6] = 0x01
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_mode(bytes(raw), profile), "USB"
        )
        raw[6] = 0x04
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_mode(bytes(raw), profile), "AM"
        )
        raw[6] = 0x05
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_mode(bytes(raw), profile),
            "DATA-USB",
        )

    def test_ft600_set_commands(self):
        client = rl.YaesuBinaryRig("COM1", rl.YAESU_PROFILES["ft600"])
        sent: list[bytes] = []
        client._write = sent.append  # type: ignore[method-assign]
        client.set_frequency(14_250_000)
        client.set_mode("CW")
        client.set_mode("DATA")
        self.assertEqual(
            sent,
            [
                b"\x00\x50\x42\x01\x0a",
                b"\x00\x00\x00\x03\x0c",
                b"\x00\x00\x00\x09\x0c",
            ],
        )

    # -- двоичный CAT (FT-850 / FT-890) ------------------------------------
    def test_ft850_status_frequency(self):
        profile = rl.YAESU_PROFILES["ft850"]
        # Блок статуса 19 байт: байт 0 — номер канала, частота — байты 2–4.
        # 0x15BE68 * 10 = 14 250 000 Гц
        raw = bytes([0x00, 0x00, 0x15, 0xBE, 0x68]) + bytes(14)
        self.assertEqual(len(raw), profile.status_length)
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_frequency(raw, profile),
            14_250_000,
        )
        with self.assertRaises(rl.YaesuCatError):
            rl.YaesuBinaryRig.parse_status_frequency(b"\x00\x00\x15", profile)

    def test_ft850_mode(self):
        profile = rl.YAESU_PROFILES["ft850"]
        expected = {
            0x00: "LSB",
            0x01: "USB",
            0x02: "CW",
            0x03: "AM",
            0x04: "FM",
        }
        for code, mode in expected.items():
            raw = bytearray(profile.status_length)
            raw[7] = code
            self.assertEqual(
                rl.YaesuBinaryRig.parse_status_mode(bytes(raw), profile), mode
            )
        # Верхние биты байта режима не должны влиять на код
        raw = bytearray(profile.status_length)
        raw[7] = 0x81
        self.assertEqual(
            rl.YaesuBinaryRig.parse_status_mode(bytes(raw), profile), "USB"
        )

    def test_ft850_set_commands(self):
        client = rl.YaesuBinaryRig("COM1", rl.YAESU_PROFILES["ft850"])
        sent: list[bytes] = []
        client._write = sent.append  # type: ignore[method-assign]
        client.set_frequency(14_250_000)
        client.set_mode("CW")
        client.set_mode("FM")
        client.set_mode("RTTY")
        self.assertEqual(
            sent,
            [
                b"\x00\x50\x42\x01\x0a",
                b"\x00\x00\x00\x02\x0c",
                b"\x00\x00\x00\x06\x0c",
                b"\x00\x00\x00\x00\x0c",
            ],
        )
        with self.assertRaises(rl.YaesuCatError):
            client.set_mode("FT8")

    def test_ft850_read_state(self):
        profile = rl.YAESU_PROFILES["ft850"]
        raw = bytes([0x00, 0x00, 0x15, 0xBE, 0x68, 0x00, 0x00, 0x01])
        client = rl.YaesuBinaryRig("COM6", profile)
        client._status = lambda: raw  # type: ignore[method-assign]
        client.read_s_meter = lambda: 87  # type: ignore[method-assign]
        state = client.read_state()
        self.assertEqual(state.frequency, 14_250_000)
        self.assertEqual(state.mode, "USB")
        self.assertEqual(state.log_mode, "SSB")
        self.assertEqual(state.band, "20m")
        self.assertEqual(state.s_meter, 87)

    def test_detect_rig_port(self):
        profile = rl.YAESU_PROFILES["ft1000mp"]

        class FakeClient:
            def open(self):
                pass

            def close(self):
                pass

            def read_state(self):
                return rl.RigState(frequency=14_250_000)

        with mock.patch.object(
            rl, "create_rig", return_value=FakeClient()
        ) as factory:
            self.assertEqual(
                rl.detect_rig_port(profile, baud=4800, ports=["COM9"]),
                "COM9",
            )
        self.assertEqual(factory.call_args.args[0], "COM9")
        self.assertEqual(
            rl.detect_rig_port(profile, ports=[]),
            "",
        )

    def test_yaesu_state_log_mode(self):
        state = rl.RigState(frequency=14_250_000, mode="USB")
        self.assertEqual(state.band, "20m")
        self.assertEqual(state.log_mode, "SSB")
        state.mode = "FM"
        self.assertEqual(state.log_mode, "FM")
        state.mode = "RTTY"
        self.assertEqual(state.log_mode, "RTTY")
        state.mode = "DATA-USB"
        self.assertEqual(state.log_mode, "PACKET")

    def test_settings_yaesu_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            settings = rl.LookupSettings(
                rig_model="ft1000mp",
                rig_port="COM3",
                rig_baud=4800,
                rig_autoconnect=True,
            )
            settings.save(path)
            loaded = rl.LookupSettings.load(path)
            self.assertEqual(loaded.rig_model, "ft1000mp")
            self.assertEqual(loaded.rig_port, "COM3")
            self.assertEqual(loaded.rig_baud, 4800)
            self.assertTrue(loaded.rig_autoconnect)


class KenwoodCatTests(unittest.TestCase):
    """Тесты Kenwood-совместимого CAT (uSDX / uSDX+)."""

    def test_profile_registry(self):
        self.assertIn("usdx", rl.KENWOOD_PROFILES)
        self.assertIn("usdx", rl.ALL_RIG_PROFILES)
        self.assertIsInstance(
            rl.ALL_RIG_PROFILES["usdx"], rl.KenwoodCatProfile
        )
        self.assertIs(
            rl.rig_profile("usdx"), rl.KENWOOD_PROFILES["usdx"]
        )
        # Старые профили никуда не делись
        self.assertIn("g90", rl.ALL_RIG_PROFILES)
        self.assertIn("ft1000mp", rl.ALL_RIG_PROFILES)
        # Диалог настроек знает uSDX и по ключу, и по отображаемому имени
        self.assertIn("usdx", rl.G90SettingsDialog.RIG_MODELS)
        self.assertEqual(rl.G90SettingsDialog._model_key("usdx"), "usdx")
        self.assertEqual(
            rl.G90SettingsDialog._model_key(
                "uSDX / uSDX+ (Kenwood CAT)"
            ),
            "usdx",
        )

    def test_profile_defaults(self):
        profile = rl.KENWOOD_PROFILES["usdx"]
        self.assertEqual(profile.protocol, rl.PROTOCOL_KENWOOD_ASCII)
        self.assertEqual(profile.default_baud, 9600)
        self.assertEqual(profile.stopbits, 1)
        self.assertEqual(profile.freq_digits, 11)
        self.assertFalse(profile.smeter)
        self.assertIn("uSDX", profile.name)

    def test_create_rig(self):
        client = rl.create_rig("COM1", rl.KENWOOD_PROFILES["usdx"])
        self.assertIsInstance(client, rl.KenwoodAsciiRig)
        self.assertEqual(client.baud, 9600)
        self.assertIsInstance(
            rl.create_rig("COM1", rl.RIG_PROFILES["g90"]), rl.CivRig
        )

    def test_short_name(self):
        self.assertEqual(
            rl.rig_short_name(rl.KENWOOD_PROFILES["usdx"]), "uSDX"
        )
        self.assertEqual(rl.RIG_SHORT_NAMES["usdx"], "uSDX")

    def test_frequency(self):
        self.assertEqual(
            rl.KenwoodAsciiRig.build_frequency("FA", 14_250_000),
            "FA00014250000",
        )
        self.assertEqual(
            rl.KenwoodAsciiRig.parse_frequency("FA00014250000"),
            14_250_000,
        )
        self.assertEqual(
            rl.KenwoodAsciiRig.parse_frequency("FA00007074000"),
            7_074_000,
        )
        with self.assertRaises(rl.KenwoodCatError):
            rl.KenwoodAsciiRig.parse_frequency("FA")
        with self.assertRaises(rl.KenwoodCatError):
            rl.KenwoodAsciiRig.parse_frequency("FA00000000000")

    def test_mode(self):
        self.assertEqual(rl.KenwoodAsciiRig.parse_mode("MD1"), "LSB")
        self.assertEqual(rl.KenwoodAsciiRig.parse_mode("MD2"), "USB")
        self.assertEqual(rl.KenwoodAsciiRig.parse_mode("MD3"), "CW")
        self.assertEqual(rl.KenwoodAsciiRig.parse_mode("MD4"), "FM")
        self.assertEqual(rl.KenwoodAsciiRig.parse_mode("MD5"), "AM")
        self.assertEqual(rl.KenwoodAsciiRig.parse_mode("MD7"), "CWR")
        self.assertEqual(rl.KenwoodAsciiRig.parse_mode("MDZ"), "MD-Z")
        with self.assertRaises(rl.KenwoodCatError):
            rl.KenwoodAsciiRig.parse_mode("MD")

    def test_id_and_s_meter(self):
        self.assertEqual(rl.KenwoodAsciiRig.parse_id("ID020"), "020")
        self.assertEqual(rl.KenwoodAsciiRig.parse_s_meter("SM0059"), 59)
        self.assertIsNone(rl.KenwoodAsciiRig.parse_s_meter("SM"))
        with self.assertRaises(rl.KenwoodCatError):
            rl.KenwoodAsciiRig.parse_id("ID")

    def test_set_commands(self):
        client = rl.KenwoodAsciiRig("COM1", rl.KENWOOD_PROFILES["usdx"])
        sent: list[str] = []
        client._send = sent.append  # type: ignore[method-assign]
        client.set_frequency(14_250_000)
        client.set_mode("CW")
        client.set_mode("usb")
        client.set_mode("CWR")
        self.assertEqual(
            sent, ["FA00014250000", "MD3", "MD2", "MD3"]
        )
        with self.assertRaises(rl.KenwoodCatError):
            client.set_mode("FT8")

    @unittest.skipIf(rl.serial is None, "pyserial не установлен")
    def test_open_releases_control_lines(self):
        class FakeHandle:
            dtr = True
            rts = True

            def reset_input_buffer(self):
                pass

            def close(self):
                pass

        handle = FakeHandle()
        client = rl.KenwoodAsciiRig("COM1", rl.KENWOOD_PROFILES["usdx"])
        with mock.patch.object(
            rl.serial, "Serial", return_value=handle
        ):
            client.open()
        try:
            self.assertFalse(handle.dtr)
            self.assertFalse(handle.rts)
        finally:
            client.close()

    def test_no_s_meter_query(self):
        profile = rl.KENWOOD_PROFILES["usdx"]
        client = rl.KenwoodAsciiRig("COM1", profile)
        queried: list[str] = []

        def fake_query(command: str) -> str:
            queried.append(command)
            return "FA00014250000"

        client._query = fake_query  # type: ignore[method-assign]
        self.assertIsNone(client.read_s_meter())
        self.assertEqual(queried, [])

    def test_state_log_mode(self):
        state = rl.RigState(frequency=14_250_000, mode="USB")
        self.assertEqual(state.band, "20m")
        self.assertEqual(state.log_mode, "SSB")
        state.mode = "CW"
        self.assertEqual(state.log_mode, "CW")
        state.mode = "FM"
        self.assertEqual(state.log_mode, "FM")
        state.mode = "AM"
        self.assertEqual(state.log_mode, "AM")

    def test_settings_usdx_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            settings = rl.LookupSettings(
                rig_model="usdx",
                rig_port="COM5",
                rig_baud=9600,
                rig_autoconnect=True,
            )
            settings.save(path)
            loaded = rl.LookupSettings.load(path)
            self.assertEqual(loaded.rig_model, "usdx")
            self.assertEqual(loaded.rig_port, "COM5")
            self.assertEqual(loaded.rig_baud, 9600)
            self.assertTrue(loaded.rig_autoconnect)

    def test_detect_rig_port(self):
        profile = rl.KENWOOD_PROFILES["usdx"]

        class FakeClient:
            def open(self):
                pass

            def close(self):
                pass

            def read_state(self):
                return rl.RigState(frequency=14_250_000)

        with mock.patch.object(
            rl, "create_rig", return_value=FakeClient()
        ) as factory:
            self.assertEqual(
                rl.detect_rig_port(profile, baud=9600, ports=["COM4"]),
                "COM4",
            )
        self.assertEqual(factory.call_args.args[0], "COM4")
        self.assertEqual(factory.call_args.kwargs["baud"], 9600)


class FakeRig:
    """Заглушка G90Monitor для тестов интерфейса."""

    def __init__(self, state=None, drain_events=None):
        self.state = state
        self.port = "COM6"
        self.connected = state is not None
        self.events = list(drain_events or [])

    def current_state(self):
        return self.state

    def drain(self):
        events, self.events = self.events, []
        return events

    def disconnect(self):
        self.connected = False


class FakeUdp:
    """Заглушка UdpMonitor для тестов интерфейса."""

    def __init__(self, events=()):
        self.active = True
        self.error = ""
        self.events = list(events)
        self.host = "127.0.0.1"
        self.port = 2237

    def start(self):
        self.active = True

    def drain(self):
        events, self.events = self.events, []
        return events

    def close(self):
        self.active = False


class _FakeWidget:
    def __init__(self):
        self.events = []

    def event_generate(self, name):
        self.events.append(name)


class _FakeKeyEvent:
    def __init__(self, keysym, keycode, state=0, widget=None):
        self.keysym = keysym
        self.keycode = keycode
        self.state = state
        self.widget = widget


class G90GuiTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk

        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        self.root.withdraw()
        self.tmp = tempfile.TemporaryDirectory()
        self.app = rl.RadioLogApp(
            self.root, Path(self.tmp.name) / "g90.db"
        )

    def tearDown(self):
        try:
            self.app.on_close()
        finally:
            self.tmp.cleanup()

    def test_status_line_from_rig(self):
        state = rl.RigState(
            frequency=14_155_000, mode="USB", s_meter=59, updated=0.0
        )
        self.app.rig = FakeRig(state)
        self.app._rig_poll()
        text = self.app.rig_label.cget("text")
        self.assertIn("14.155", text)
        self.assertIn("USB", text)
        self.assertIn("S-метр 59", text)
        form = self.app.qso_form
        self.assertEqual(form.vars["freq"].get(), "14.155")
        self.assertEqual(form.vars["band"].get(), "20m")
        self.assertEqual(form.vars["mode"].get(), "SSB")

    def test_rig_autofill_pauses_while_callsign_entered(self):
        form = self.app.qso_form
        form.vars["callsign"].set("R1ABC")
        form.vars["band"].set("40m")
        form.vars["freq"].set("7.1")
        form.vars["mode"].set("CW")
        self.app.rig = FakeRig(
            rl.RigState(frequency=14_155_000, mode="USB")
        )
        self.app._rig_poll()
        self.assertEqual(form.vars["band"].get(), "40m")
        self.assertEqual(form.vars["freq"].get(), "7.1")
        self.assertEqual(form.vars["mode"].get(), "CW")

        form.vars["callsign"].set("")
        self.app.after_qso_saved()
        self.assertEqual(form.vars["freq"].get(), "14.155")
        self.assertEqual(form.vars["band"].get(), "20m")
        self.assertEqual(form.vars["mode"].get(), "SSB")

    def test_rig_autofill_skips_when_no_frequency(self):
        form = self.app.qso_form
        form.vars["band"].set("40m")
        form.vars["freq"].set("7.1")
        form.vars["mode"].set("CW")
        self.app.rig = FakeRig(rl.RigState(frequency=0, mode=""))
        self.app._rig_poll()
        self.assertEqual(form.vars["band"].get(), "40m")
        self.assertEqual(form.vars["freq"].get(), "7.1")
        self.assertEqual(form.vars["mode"].get(), "CW")

    def test_backup_creates_file_on_demand(self):
        self.app.db.add(rl.normalize_qso({
            "callsign": "R1ABC", "qso_date": "2026-11-08",
            "time_on": "10:00", "band": "20m", "mode": "SSB",
        }))
        target = self.app.backup_database(silent=True)
        self.assertIsNotNone(target)
        self.assertTrue(target.exists())
        self.assertEqual(target.parent.name, "backups")
        copy = rl.LogbookDB(target)
        try:
            self.assertEqual(copy.count(), 1)
        finally:
            copy.close()

    def test_details_show_qsl(self):
        qso_id = self.app.db.add(rl.normalize_qso({
            "callsign": "R1ABC", "qso_date": "2026-11-08",
            "time_on": "10:00", "band": "20m", "mode": "SSB",
            "qsl_sent": "Y", "qsl_sent_date": "2026-11-09",
            "qsl_via": "LoTW",
        }))
        self.app.refresh()
        iid = str(qso_id)
        self.app.tree.selection_set(iid)
        self.app._on_select()
        details = self.app.detail_text.get("1.0", "end")
        self.assertIn("QSL", details)
        self.assertIn("Отправлена", details)
        self.assertIn("2026-11-09", details)
        self.assertIn("LoTW", details)

    def test_qsl_filter(self):
        sent = rl.normalize_qso({
            "callsign": "R1ABC", "qso_date": "2026-11-08",
            "band": "20m", "mode": "SSB", "qsl_sent": "Y",
        })
        received = rl.normalize_qso({
            "callsign": "DL1ABC", "qso_date": "2026-11-08",
            "band": "20m", "mode": "SSB",
            "qsl_sent": "Y", "qsl_recv": "Y",
        })
        self.app.db.add_many([sent, received])
        self.app.qsl_var.set("Ожидают ответа")
        self.app.refresh()
        self.assertEqual(len(self.app.tree.get_children()), 1)
        only = self.app.tree.get_children()[0]
        self.assertEqual(self.app.rows_by_id[int(only)]["callsign"], "R1ABC")
        self.app.reset_filters()
        self.assertEqual(len(self.app.tree.get_children()), 2)

    def test_details_show_distance_and_azimuth(self):
        qso_id = self.app.db.add(rl.normalize_qso({
            "callsign": "DL1ABC", "qso_date": "2026-11-08",
            "time_on": "10:00", "band": "20m", "mode": "SSB",
            "grid": "JO62",
        }))
        self.app.settings.my_grid = "KO85"
        self.app.refresh()
        iid = str(qso_id)
        self.app.tree.selection_set(iid)
        self.app._on_select()
        details = self.app.detail_text.get("1.0", "end")
        self.assertIn("Расстояние", details)
        self.assertIn("1 595 км", details)
        self.assertIn("991", details)
        self.assertIn("мил", details)
        self.assertIn("Азимут", details)
        self.assertIn("З", details)

    def test_map_window_shows_distance_and_projection(self):
        qso_id = self.app.db.add(rl.normalize_qso({
            "callsign": "DL1ABC", "qso_date": "2026-11-08",
            "time_on": "10:00", "band": "20m", "mode": "SSB",
            "grid": "JO62",
        }))
        self.app.settings.my_grid = "KO85"
        self.app.refresh()
        self.app.tree.selection_set(str(qso_id))
        self.app._on_select()
        self.app.show_map()
        window = self.app.map_window
        self.assertIsNotNone(window)
        try:
            window.geometry("900x700")
            window.update()
            window.reload()
            distance = window.distance_label.cget("text")
            self.assertIn("1 595", distance)
            self.assertIn("991", distance)
            self.assertIn("мил", distance)
            self.assertIn("JO62", window.hint_label.cget("text"))
            self.assertIn("268", window.bearing_label.cget("text"))
            self.assertGreater(len(window.canvas.find_all()), 10)
            window.projection_var.set("world")
            window.redraw()
            self.assertGreater(len(window.canvas.find_all()), 10)
            window.projection_var.set("globe")
            window.redraw()
            self.assertGreater(len(window.canvas.find_all()), 10)
            self.assertIsNotNone(window._globe_center)
            before = window._globe_center
            window._is_panning = True
            window._pan_origin = (100, 100)
            window._on_map_drag(types.SimpleNamespace(x=140, y=120))
            self.assertNotEqual(window._globe_center, before)
            window.redraw()
            self.assertGreater(len(window.canvas.find_all()), 10)
        finally:
            window.destroy()
        self.assertIsNone(self.app.map_window)

    # -- карта: кликабельность точек ------------------------------------
    def _open_map_with(self, grids):
        """Создаёт QSO с указанными локаторами и открывает карту."""
        ids = []
        for index, grid in enumerate(grids):
            ids.append(self.app.db.add(rl.normalize_qso({
                "callsign": f"R{index}AA", "qso_date": "2026-11-08",
                "time_on": f"{index:02d}:00", "band": "20m",
                "mode": "SSB", "grid": grid,
            })))
        self.app.settings.my_grid = "KO85"
        self.app.refresh()
        self.app.tree.selection_set(str(ids[0]))
        self.app._on_select()
        self.app.show_map()
        window = self.app.map_window
        self.assertIsNotNone(window)
        window.geometry("900x700")
        window.update()
        window.reload()
        window.update()
        return window, ids

    @staticmethod
    def _marker_center(window, marker):
        coords = window.canvas.coords(marker["id"])
        if len(coords) < 4:
            return None
        return ((coords[0] + coords[2]) / 2, (coords[1] + coords[3]) / 2)

    def test_map_click_all_points_select_their_qso(self):
        window, _ids = self._open_map_with(
            ["FN31", "PM95", "IO91", "QF56", "CM87"]
        )
        try:
            shown = []
            with mock.patch.object(
                window, "_show_qso_info_on_map",
                side_effect=lambda x, y, qso: shown.append(
                    qso.get("callsign")
                ),
            ), mock.patch.object(self.app, "_on_select"):
                for projection in ("aeqd", "world"):
                    window.projection_var.set(projection)
                    window.redraw()
                    self.assertTrue(window._map_markers)
                    for marker in window._map_markers:
                        center = self._marker_center(window, marker)
                        if center is None:
                            continue
                        shown.clear()
                        window._on_map_click(
                            types.SimpleNamespace(x=center[0], y=center[1])
                        )
                        self.assertEqual(
                            shown, [marker["qso"]["callsign"]],
                            f"{projection}: клик по точке "
                            f"{marker['qso']['callsign']} выбрал {shown}",
                        )
        finally:
            window.destroy()

    def test_map_click_chooses_nearest_point(self):
        window, _ids = self._open_map_with(["FN31", "PM95"])
        try:
            target = next(
                m for m in window._map_markers
                if m["qso"].get("callsign") == "R0AA"
            )
            other = next(
                m for m in window._map_markers
                if m["qso"].get("callsign") == "R1AA"
            )
            tx, ty = self._marker_center(window, target)
            ox, oy = self._marker_center(window, other)
            # Ставим чужую точку в 12 px от целевой: старый код брал
            # первый маркер в квадрате ±16 px и выбирал не тот QSO.
            window.canvas.move(other["id"], tx + 12 - ox, ty - oy)
            shown = []
            with mock.patch.object(
                window, "_show_qso_info_on_map",
                side_effect=lambda x, y, qso: shown.append(
                    qso.get("callsign")
                ),
            ), mock.patch.object(self.app, "_on_select"):
                window._on_map_click(
                    types.SimpleNamespace(x=tx, y=ty)
                )
            self.assertEqual(shown, ["R0AA"])
        finally:
            window.destroy()

    def test_map_qso_has_priority_over_own_station(self):
        window, _ids = self._open_map_with(["KO85"])
        try:
            shown = []
            with mock.patch.object(
                window, "_show_qso_info_on_map",
                side_effect=lambda x, y, qso: shown.append(
                    qso.get("callsign")
                ),
            ), mock.patch.object(self.app, "_on_select"):
                for marker in window._map_markers:
                    if not marker["qso"].get("id"):
                        continue
                    center = self._marker_center(window, marker)
                    shown.clear()
                    window._on_map_click(
                        types.SimpleNamespace(x=center[0], y=center[1])
                    )
                    self.assertEqual(shown, ["R0AA"])
        finally:
            window.destroy()

    def test_map_left_click_shows_info_but_drag_pans(self):
        window, _ids = self._open_map_with(["FN31"])
        try:
            marker = next(
                m for m in window._map_markers if m["qso"].get("id")
            )
            x, y = self._marker_center(window, marker)
            shown = []
            with mock.patch.object(
                window, "_show_qso_info_on_map",
                side_effect=lambda cx, cy, qso: shown.append(
                    qso.get("callsign")
                ),
            ), mock.patch.object(self.app, "_on_select"):
                window._on_map_button_press(
                    types.SimpleNamespace(x=x, y=y)
                )
                window._on_map_button_release(
                    types.SimpleNamespace(x=x, y=y)
                )
                self.assertEqual(shown, [marker["qso"]["callsign"]])

                shown.clear()
                window._on_map_button_press(
                    types.SimpleNamespace(x=x, y=y)
                )
                window._on_map_drag(
                    types.SimpleNamespace(x=x + 40, y=y + 20)
                )
                window._on_map_button_release(
                    types.SimpleNamespace(x=x + 40, y=y + 20)
                )
                self.assertEqual(shown, [])
        finally:
            window.destroy()

    def test_map_double_click_opens_nearest_qso(self):
        window, _ids = self._open_map_with(["FN31"])
        try:
            marker = next(
                m for m in window._map_markers if m["qso"].get("id")
            )
            x, y = self._marker_center(window, marker)
            own = next(
                m for m in window._map_markers if not m["qso"].get("id")
            )
            ox, oy = self._marker_center(window, own)
            edited = []
            with mock.patch.object(
                self.app, "edit_qso_with_id",
                side_effect=edited.append,
            ):
                window._on_map_double_click(
                    types.SimpleNamespace(x=x, y=y)
                )
                self.assertEqual(edited, [marker["qso"]["id"]])
                edited.clear()
                window._on_map_double_click(
                    types.SimpleNamespace(x=ox, y=oy)
                )
                self.assertEqual(edited, [])
        finally:
            window.destroy()

    def test_map_uses_valid_cursors_and_zoom_out(self):
        window, _ids = self._open_map_with(["FN31", "PM95"])
        try:
            window._on_map_motion(types.SimpleNamespace(x=10, y=10))
            self.assertEqual(window.canvas.cget("cursor"), "")
            window._zoom_factor = 2.0
            window._on_map_motion(types.SimpleNamespace(x=10, y=10))
            self.assertEqual(window.canvas.cget("cursor"), "hand2")
            window._is_panning = True
            window._on_map_motion(types.SimpleNamespace(x=10, y=10))
            self.assertEqual(window.canvas.cget("cursor"), "fleur")
            window._is_panning = False

            window._zoom_factor = 1.0
            window._zoom_level = 2
            window.redraw()
            before = [
                window.canvas.coords(m["id"])
                for m in window._map_markers
            ]
            window._zoom_factor = 0.5
            window._zoom_level = 1
            window.redraw()
            after = [
                window.canvas.coords(m["id"])
                for m in window._map_markers
            ]
            self.assertNotEqual(before, after, "зум 50% не применяется")
            label = window._create_zoom_label().cget("text")
            self.assertEqual(label, "50%")
            window.canvas.delete("all")
        finally:
            window.destroy()

    def test_station_profile_fills_new_qso(self):
        self.app.settings.my_callsign = "UD6AUO"
        self.app.qso_form.clear()
        form = self.app.qso_form
        self.assertEqual(form.vars["operator"].get(), "UD6AUO")
        self.assertNotIn("power", form.vars)
        self.assertRegex(form.time_var.get(), r"^\d{2}:\d{2}:\d{2}$")

    def test_station_dialog_saves_profile(self):
        settings = rl.LookupSettings()
        dialog = rl.StationDialog(self.root, settings)
        try:
            dialog.vars["my_callsign"].set("ud6auo")
            dialog.vars["my_qth"].set("Москва")
            dialog.vars["my_grid"].set("ko85")
            dialog.vars["my_power"].set("100 Вт")
            dialog.vars["my_rig"].set("Xiegu G90")
            with mock.patch.object(
                rl.LookupSettings, "save", return_value=Path("settings.json")
            ):
                dialog._save()
            self.assertTrue(dialog.saved)
        finally:
            try:
                dialog.destroy()
            except rl.tk.TclError:
                pass
        self.assertEqual(settings.my_callsign, "UD6AUO")
        self.assertEqual(settings.my_qth, "Москва")
        self.assertEqual(settings.my_grid, "KO85")
        self.assertEqual(settings.my_power, "100 Вт")
        self.assertEqual(settings.my_rig, "Xiegu G90")

    def test_themes_can_be_changed(self):
        with mock.patch.object(
            rl.LookupSettings, "save", return_value=Path("settings.json")
        ):
            self.app.set_theme("dark")

        self.assertEqual(self.app.theme, "dark")
        self.assertEqual(self.app.theme_var.get(), "dark")
        self.assertTrue(self.app.dark_theme)
        self.assertEqual(self.app.palette["bg"], rl.THEMES["dark"]["bg"])
        self.assertTrue(self.app.menubar_frame.winfo_manager())

        with mock.patch.object(
            rl.LookupSettings, "save", return_value=Path("settings.json")
        ):
            self.app.set_theme("light")

        self.assertEqual(self.app.theme, "light")
        self.assertFalse(self.app.dark_theme)
        self.assertEqual(self.app.theme_var.get(), "light")
        self.assertEqual(self.app.settings.theme, "light")
        self.assertFalse(self.app.settings.dark_theme)
        self.assertEqual(self.app.palette["bg"], rl.THEMES["light"]["bg"])
        self.assertEqual(
            str(self.app.tree.tk.call(
                self.app.tree._w, "tag", "configure", "odd", "-background"
            )),
            rl.THEMES["light"]["row_alt"],
        )
        self.assertTrue(self.app._separators)
        for separator in self.app._separators:
            self.assertEqual(
                separator.cget("background"),
                rl.THEMES["light"]["border"],
            )

        with mock.patch.object(
            rl.LookupSettings, "save", return_value=Path("settings.json")
        ):
            self.app.set_theme("classic")

        self.assertEqual(self.app.theme, "classic")
        self.assertFalse(self.app.dark_theme)
        self.assertEqual(self.app.palette["bg"], rl.THEMES["classic"]["bg"])
        self.assertEqual(
            str(self.app.root.cget("menu")), str(self.app.native_menubar)
        )
        self.assertEqual(self.app.menubar_frame.winfo_manager(), "")
        for separator in self.app._separators:
            self.assertEqual(
                separator.cget("background"),
                rl.THEMES["classic"]["border"],
            )

        with mock.patch.object(
            rl.LookupSettings, "save", return_value=Path("settings.json")
        ):
            self.app.cycle_theme()

        self.assertEqual(self.app.theme, "dark")
        self.assertTrue(self.app.dark_theme)
        self.assertTrue(self.app.menubar_frame.winfo_manager())
        self.assertEqual(str(self.app.root.cget("menu")), "")

    def test_additional_themes_apply(self):
        for name in ("nord", "dracula", "gruvbox", "solarized"):
            with mock.patch.object(
                rl.LookupSettings, "save", return_value=Path("settings.json")
            ):
                self.app.set_theme(name)
            self.assertEqual(self.app.theme, name)
            self.assertEqual(self.app.theme_var.get(), name)
            self.assertEqual(self.app.palette["bg"], rl.THEMES[name]["bg"])
            self.assertEqual(self.app.dark_theme, name in rl.THEME_DARK)
            self.assertTrue(self.app.menubar_frame.winfo_manager())

    def test_theme_settings_migration(self):
        self.assertEqual(
            rl.theme_from_settings(rl.LookupSettings(dark_theme=True)), "dark"
        )
        self.assertEqual(
            rl.theme_from_settings(rl.LookupSettings(dark_theme=False)), "light"
        )
        self.assertEqual(
            rl.theme_from_settings(rl.LookupSettings(theme="classic")),
            "classic",
        )
        for name in ("nord", "dracula", "gruvbox", "solarized"):
            self.assertEqual(
                rl.theme_from_settings(rl.LookupSettings(theme=name)), name
            )
        self.assertEqual(
            rl.theme_from_settings(rl.LookupSettings(theme="unknown")),
            "dark",
        )

    def test_qso_form_saves_and_prepares_next(self):
        form = self.app.qso_form
        self.assertEqual(form.vars["rst_sent"].get(), "59")
        self.assertEqual(form.vars["rst_recv"].get(), "59")
        form.vars["callsign"].set("dl1abc")
        form.vars["qso_date"].set("2026-11-08")
        form.vars["band"].set("40m")
        form.vars["freq"].set("7.1")
        form.vars["mode"].set("SSB")
        form.vars["name"].set("Klaus")
        form.comment_text.insert("1.0", "Тест")

        saved = form.save()
        self.assertIsNotNone(saved)
        qso = self.app.db.get(saved)
        self.assertEqual(qso["callsign"], "DL1ABC")
        self.assertEqual(qso["band"], "40m")
        self.assertEqual(qso["name"], "Klaus")
        self.assertEqual(qso["rst_sent"], "59")
        self.assertEqual(qso["rst_recv"], "59")
        self.assertRegex(qso["time_on"], r"^\d{2}:\d{2}$")
        self.assertEqual(qso["time_off"], "")

        self.assertEqual(form.vars["callsign"].get(), "")
        self.assertEqual(form.vars["name"].get(), "")
        self.assertEqual(form.comment_text.get("1.0", "end-1c"), "")
        self.assertEqual(form.vars["band"].get(), "40m")
        self.assertEqual(form.vars["freq"].get(), "7.1")
        self.assertEqual(form.vars["mode"].get(), "SSB")
        self.assertEqual(form.vars["rst_sent"].get(), "59")
        self.assertEqual(form.vars["rst_recv"].get(), "59")
        self.assertIn("Сохранено", form.status_label.cget("text"))
        self.assertIn(str(saved), self.app.tree.get_children())

    def _flush_worked_indicator(self, indicator):
        """Дать сработать задержке подсказки и обработать события Tk."""
        self.assertIsNotNone(indicator._job)
        time.sleep(0.18)
        self.root.update()

    def test_qso_form_worked_indicator(self):
        form = self.app.qso_form
        self.app.db.add(rl.normalize_qso({
            "callsign": "R1ABC", "qso_date": "2026-11-01",
            "time_on": "10:00", "band": "20m", "mode": "FT8",
            "country": "Россия", "grid": "KO85AA",
        }))

        form.vars["callsign"].set("R1ABC")
        form.vars["mode"].set("FT8")
        self._flush_worked_indicator(form.worked)
        text = form.worked.label.cget("text")
        self.assertIn("Работано: 1 QSO", text)
        self.assertIn("2026-11-01", text)
        self.assertIn("всё уже было", text)

        form.vars["band"].set("40m")
        self._flush_worked_indicator(form.worked)
        self.assertIn(
            "новый диапазон", form.worked.label.cget("text")
        )

        form.vars["callsign"].set("SP9NEW")
        self._flush_worked_indicator(form.worked)
        self.assertIn(
            "Новый позывной", form.worked.label.cget("text")
        )

        form.vars["callsign"].set("R")
        self._flush_worked_indicator(form.worked)
        self.assertEqual(form.worked.label.cget("text"), "")

    def test_qso_dialog_has_worked_indicator(self):
        self.app.db.add(rl.normalize_qso({
            "callsign": "DL1ABC", "qso_date": "2026-11-02",
            "time_on": "11:00", "band": "20m", "mode": "SSB",
            "country": "Германия",
        }))
        dialog = rl.QsoDialog(self.root, self.app.db)
        try:
            dialog.vars["callsign"].set("DL1ABC")
            self._flush_worked_indicator(dialog.worked)
            self.assertIn(
                "Работано: 1 QSO", dialog.worked.label.cget("text")
            )
        finally:
            dialog.destroy()

    def test_udp_decode_prefills_form(self):
        form = self.app.qso_form
        record = {
            "CALL": "DL1ABC", "GRID": "JO30",
            "FREQ": "14.074", "MODE": "FT8",
        }
        self.app.udp = FakeUdp([(rl.UDP_TYPE_DECODE, record)])
        self.app._udp_tick()
        self.assertEqual(form.vars["callsign"].get(), "DL1ABC")
        self.assertEqual(form.vars["grid"].get(), "JO30")
        self.assertEqual(form.vars["band"].get(), "20m")
        self.assertEqual(form.vars["mode"].get(), "FT8")

        # Ручной ввод не перезаписывается декодом.
        form.vars["callsign"].set("R1XYZ")
        self.app.udp = FakeUdp([(rl.UDP_TYPE_DECODE, record)])
        self.app._udp_tick()
        self.assertEqual(form.vars["callsign"].get(), "R1XYZ")

    def test_udp_logged_qso_saved_once(self):
        record = {
            "QSO_DATE": "20261102", "TIME_ON": "120000", "CALL": "DL1ABC",
            "BAND": "20m", "FREQ": "14.074", "MODE": "FT8",
            "RST_SENT": "59", "RST_RCVD": "57", "GRIDSQUARE": "JO30AA",
        }
        self.app.udp = FakeUdp([(rl.UDP_TYPE_QSO, record)])
        self.app._udp_tick()
        self.assertEqual(self.app.db.count(), 1)
        qso = self.app.db.query()[0]
        self.assertEqual(qso["callsign"], "DL1ABC")
        self.assertEqual(qso["time_on"], "12:00")
        self.assertEqual(qso["grid"], "JO30AA")
        self.assertIn("DL1ABC", self.app.udp_label.cget("text"))

        # Повторный пакет не создаёт дубликат.
        self.app.udp = FakeUdp([(rl.UDP_TYPE_QSO, record)])
        self.app._udp_tick()
        self.assertEqual(self.app.db.count(), 1)

    def test_udp_autosave_can_be_disabled(self):
        self.app.settings.udp_autosave = False
        record = {
            "QSO_DATE": "20261102", "TIME_ON": "120000", "CALL": "DL1ABC",
            "BAND": "20m", "MODE": "FT8",
        }
        self.app.udp = FakeUdp([(rl.UDP_TYPE_QSO, record)])
        self.app._udp_tick()
        self.assertEqual(self.app.db.count(), 0)
        self.assertIn("без автосохранения", self.app.udp_label.cget("text"))

    def test_phone_sync_accepts_adif_and_dedups(self):
        adif = (
            "RadioLog field export\n<ADIF_VER:5>3.1.4<EOH>\n"
            "<QSO_DATE:8>20261128<TIME_ON:6>120000<CALL:5>R1ABC"
            "<BAND:3>20m<FREQ:6>14.074<MODE:3>FT8"
            "<RST_SENT:2>59<RST_RCVD:2>57<GRIDSQUARE:4>KO85"
            "<RDA:5>MO-01<EOR>\n"
        )
        self.assertEqual(self.app.phone_process_adif(adif), (1, 0, 0))
        qso = self.app.db.query()[0]
        self.assertEqual(qso["callsign"], "R1ABC")
        self.assertEqual(qso["time_on"], "12:00")
        self.assertIn("RDA", qso["awards"])

        self.assertEqual(self.app.phone_process_adif(adif), (0, 1, 0))
        self.assertEqual(self.app.db.count(), 1)

    def test_phone_settings_dialog_draws_qr(self):
        dialog = rl.PhoneSyncSettingsDialog(self.root, self.app.settings)
        try:
            self.root.update()
            self.assertGreater(len(dialog.qr_canvas.find_all()), 0)
            self.assertIn("token=", dialog.url_var.get())
        finally:
            dialog.destroy()

    def test_phone_http_server(self):
        token = "test-token"
        page = Path(rl.__file__).with_name("phone_qso.html")
        server = rl.PhoneSyncServer(self.app, token, str(page))
        server.start("127.0.0.1", 0)
        if not server.active:
            self.skipTest(f"HTTP-сервер недоступен: {server.error}")
        try:
            port = server.httpd.server_address[1]
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
            try:
                conn.request("GET", "/ping")
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertTrue(json.loads(response.read())["ok"])

                conn.request("GET", "/app")
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn(b"UD6AUO", response.read())

                adif = (
                    "<QSO_DATE:8>20261128<TIME_ON:6>130000"
                    "<CALL:6>DL1ABC<BAND:3>40m<MODE:3>FT8<EOR>\n"
                )
                conn.request(
                    "POST", "/adi?token=" + token, body=adif,
                    headers={"Content-Type": "text/plain"},
                )
                response = conn.getresponse()
                payload = json.loads(response.read())
                self.assertEqual(response.status, 200)
                self.assertEqual(payload["added"], 1)

                conn.request(
                    "POST", "/adi?token=wrong", body=adif,
                    headers={"Content-Type": "text/plain"},
                )
                response = conn.getresponse()
                self.assertEqual(response.status, 403)
                response.read()

                # Вообще без токена доступ тоже закрыт.
                conn.request(
                    "POST", "/adi", body=adif,
                    headers={"Content-Type": "text/plain"},
                )
                response = conn.getresponse()
                self.assertEqual(response.status, 403)
                response.read()
            finally:
                conn.close()
        finally:
            server.close()
        self.assertEqual(self.app.db.count(), 1)
        self.assertFalse(server.active)

    def test_phone_http_server_rejects_empty_token(self):
        page = Path(rl.__file__).with_name("phone_qso.html")
        server = rl.PhoneSyncServer(self.app, "", str(page))
        server.start("127.0.0.1", 0)
        if not server.active:
            self.skipTest(f"HTTP-сервер недоступен: {server.error}")
        try:
            port = server.httpd.server_address[1]
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
            try:
                conn.request(
                    "POST", "/adi?token=", body="<EOR>",
                    headers={"Content-Type": "text/plain"},
                )
                response = conn.getresponse()
                self.assertEqual(response.status, 403)
                response.read()
            finally:
                conn.close()
        finally:
            server.close()

    def test_qso_form_rst_can_be_changed(self):
        form = self.app.qso_form
        form.vars["callsign"].set("R1ABC")
        form.vars["rst_sent"].set("599")
        form.vars["rst_recv"].set("57")
        saved = form.save()
        self.assertIsNotNone(saved)
        qso = self.app.db.get(saved)
        self.assertEqual(qso["rst_sent"], "599")
        self.assertEqual(qso["rst_recv"], "57")
        # Следующая связь снова начинается с рапорта по умолчанию.
        self.assertEqual(form.vars["rst_sent"].get(), "59")
        self.assertEqual(form.vars["rst_recv"].get(), "59")

    def test_qso_form_lookup_and_theme(self):
        form = self.app.qso_form
        form._apply_lookup_result(rl.LookupResult(
            "R1ABC", name="Иван", qth="Москва", grid="KO85",
            country="Россия", sources=["Тест"],
        ))
        self.assertEqual(form.vars["name"].get(), "Иван")
        self.assertEqual(form.vars["qth"].get(), "Москва")
        self.assertEqual(form.vars["grid"].get(), "KO85")

        with mock.patch.object(
            rl.LookupSettings, "save", return_value=Path("settings.json")
        ):
            self.app.set_theme("light")

        self.assertEqual(
            form.comment_text.cget("background"),
            rl.THEMES["light"]["field"],
        )
        self.assertEqual(
            str(form.canvas.cget("background")), rl.THEMES["light"]["bg"]
        )

    def test_qso_form_fills_from_rig(self):
        form = self.app.qso_form
        form.rig = FakeRig(
            rl.RigState(frequency=14_155_000, mode="USB", s_meter=59)
        )
        with mock.patch.object(
            rl.messagebox, "askyesno", return_value=True
        ) as ask:
            form.fill_from_rig()
        self.assertTrue(ask.called)
        self.assertEqual(form.vars["freq"].get(), "14.155")
        self.assertEqual(form.vars["band"].get(), "20m")
        self.assertEqual(form.vars["mode"].get(), "SSB")
        self.assertIn("Из G90", form.status_label.cget("text"))

    def test_main_layout_has_form_left_details_right(self):
        panes = self.app.paned.panes()
        self.assertEqual(len(panes), 4)
        form_frame = self.app.paned.nametowidget(panes[0])
        table_frame = self.app.paned.nametowidget(panes[1])
        right_frame = self.app.paned.nametowidget(panes[2])
        cluster_panel = self.app.paned.nametowidget(panes[3])
        self.assertIs(form_frame, self.app.qso_form.master)
        self.assertIs(table_frame, self.app.tree.master)
        self.assertIs(right_frame, self.app.clock_card.master)
        self.assertIs(right_frame, self.app.detail_text.master.master)
        self.assertIs(cluster_panel, self.app.cluster_panel)

    def test_clipboard_works_in_russian_layout(self):
        widget = _FakeWidget()
        event = _FakeKeyEvent("??", 86, widget=widget)
        self.assertEqual(self.app._clipboard_by_keycode(event), "break")
        self.assertEqual(widget.events, ["<<Paste>>"])

    def test_clipboard_skips_latin_layout(self):
        widget = _FakeWidget()
        event = _FakeKeyEvent("v", 86, widget=widget)
        self.assertIsNone(self.app._clipboard_by_keycode(event))
        self.assertEqual(widget.events, [])

    def test_accelerators_work_in_russian_layout(self):
        event = _FakeKeyEvent("??", 78)
        with mock.patch.object(self.app, "add_qso") as add:
            self.app._accel_by_keycode(event)
        add.assert_called_once_with()

    def test_update_prompt_for_new_version(self):
        self.app._update_checking = True
        self.app._update_manual = True
        self.app._update_queue.put((
            "ok",
            rl.UpdateInfo(
                version="9.9",
                notes="Тестовая версия",
                download_url="https://example.com/Радиолюбительский_журнал_UD6AUO.exe",
            ),
        ))
        with mock.patch.object(
            rl.messagebox, "askyesno", return_value=False
        ) as ask:
            self.app._poll_update()
        self.assertTrue(ask.called)
        self.assertFalse(self.app._update_checking)

    def test_clock_sits_above_qso_details(self):
        right_frame = self.app.clock_card.master
        self.assertIs(right_frame, self.app.detail_text.master.master)
        self.assertIs(right_frame.pack_slaves()[0], self.app.clock_card)
        self.assertRegex(
            self.app.clock_time_label.cget("text"), r"^\d{2}:\d{2}:\d{2}$"
        )
        self.assertIn("UTC", self.app.clock_date_label.cget("text"))
        self.assertIn("28", self.app.clock_time_label.cget("font"))

    def test_add_qso_selects_callsign(self):
        form = self.app.qso_form
        form.vars["callsign"].set("R1ABC")
        self.app.add_qso()
        self.assertEqual(form.callsign_entry.selection_get(), "R1ABC")

    def test_manual_window_contains_guide(self):
        self.app.show_manual()
        guide = self.app._guide_window
        self.assertIsNotNone(guide)
        try:
            content = guide.text.get("1.0", "end")
            self.assertIn("Краткое руководство", content)
            self.assertIn("Новая связь", content)
            self.assertIn("Экспорт в ADIF", content)
            self.assertIn("F1", content)
            self.assertIn("Профили станции", content)
            self.assertIn("HamLog.online", content)
            self.assertIn("hamlogagent://setapikey", content)
            self.app.show_manual()
            self.assertIs(self.app._guide_window, guide)
        finally:
            guide.destroy()
        self.assertIsNone(self.app._guide_window)

    def test_contest_window_contains_schedule_and_links(self):
        ics = (
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
            "DTSTART:20991113T140000Z\r\n"
            "DTEND:20991113T155900Z\r\n"
            "SUMMARY:Тестовый контест\r\n"
            "LOCATION: Диапазон(ы): 20 м. Модуляция: CW.\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        with mock.patch.object(rl, "_http_text", return_value=ics):
            self.app.show_contests()
            window = self.app._contest_window
            self.assertIsNotNone(window)
            try:
                deadline = time.time() + 3
                while window._queue is not None and time.time() < deadline:
                    self.root.update()
                    time.sleep(0.01)
                content = window.text.get("1.0", "end")
                self.assertIn("Тестовый контест", content)
                self.assertIn("Календари и полезные сайты", content)
                self.assertIn("WA7BNM Contest Calendar", content)
                self.assertIn("qrz-contest.ics", content)
                self.app.show_contests()
                self.assertIs(self.app._contest_window, window)
            finally:
                window.destroy()
        self.assertIsNone(self.app._contest_window)

    def test_details_show_callsign_count(self):
        for day, time_on in (("01", "10:00"), ("02", "11:00")):
            self.app.db.add(rl.normalize_qso({
                "callsign": "R1ABC", "qso_date": f"2026-11-{day}",
                "time_on": time_on, "band": "20m", "mode": "FT8",
            }))
        self.app.db.add(rl.normalize_qso({
            "callsign": "DL1ABC", "qso_date": "2026-11-03",
            "time_on": "12:00", "band": "40m", "mode": "SSB",
        }))
        self.app.refresh()
        qso = next(
            row for row in self.app.rows if row["callsign"] == "R1ABC"
        )
        self.app._show_details(qso)
        text = self.app.detail_text.get("1.0", "end")
        self.assertIn("Связей с корреспондентом: 2", text)
        self.assertIn("Последние связи:", text)
        self.assertIn("02.11.2026 11:00", text)
        self.assertIn("01.11.2026 10:00", text)
        self.assertIn("← текущая", text)

        other = next(
            row for row in self.app.rows if row["callsign"] == "DL1ABC"
        )
        self.app._show_details(other)
        text = self.app.detail_text.get("1.0", "end")
        self.assertIn("Связей с корреспондентом: 1", text)

    def test_lookup_settings_keep_other_fields(self):
        settings = rl.LookupSettings(
            g90_port="COM6", dark_theme=False, theme="classic"
        )
        dialog = rl.LookupSettingsDialog(self.root, settings)
        try:
            with mock.patch.object(
                rl.LookupSettings, "save", return_value=Path("settings.json")
            ):
                dialog._save()
        finally:
            if dialog.winfo_exists():
                dialog.destroy()
        self.assertTrue(dialog.saved)
        self.assertEqual(dialog.settings.g90_port, "COM6")
        self.assertFalse(dialog.settings.dark_theme)
        self.assertEqual(dialog.settings.theme, "classic")

    def test_dialog_fills_from_rig(self):
        state = rl.RigState(frequency=14_155_000, mode="USB", s_meter=59)
        dialog = rl.QsoDialog(
            self.root, self.app.db, rig=FakeRig(state)
        )
        try:
            with mock.patch.object(
                rl.messagebox, "askyesno", return_value=True
            ) as ask:
                dialog.fill_from_rig()
            self.assertTrue(ask.called)
            self.assertEqual(dialog.vars["freq"].get(), "14.155")
            self.assertEqual(dialog.vars["band"].get(), "20m")
            self.assertEqual(dialog.vars["mode"].get(), "SSB")
            self.assertIn("Из G90", dialog.lookup_status.cget("text"))
        finally:
            dialog.destroy()

    def test_dialog_keeps_fields_when_declined(self):
        state = rl.RigState(frequency=7_100_000, mode="LSB")
        dialog = rl.QsoDialog(
            self.root, self.app.db, rig=FakeRig(state)
        )
        try:
            with mock.patch.object(
                rl.messagebox, "askyesno", return_value=False
            ):
                dialog.fill_from_rig()
            self.assertEqual(dialog.vars["freq"].get(), "14.074")
            self.assertEqual(dialog.vars["band"].get(), "20m")
            self.assertEqual(dialog.vars["mode"].get(), "SSB")
        finally:
            dialog.destroy()

    def test_dialog_without_rig(self):
        dialog = rl.QsoDialog(self.root, self.app.db, rig=FakeRig())
        try:
            with mock.patch.object(rl.messagebox, "showinfo") as info:
                dialog.fill_from_rig()
            self.assertTrue(info.called)
            self.assertEqual(dialog.vars["freq"].get(), "14.074")
        finally:
            dialog.destroy()


class GuiSmokeTests(unittest.TestCase):
    def test_guide_includes_new_features(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            app = rl.RadioLogApp(root, Path(tmp.name) / "guide.db")
            guide = rl.GuideWindow(app)
            content = guide.text.get("1.0", "end")
            for phrase in (
                "17. Прогноз прохождения",
                "18. Карта связей",
                "19. DX-кластеры",
                "Ctrl+K",
                "Удаление: в менеджере",
                "Вход персональный",
            ):
                self.assertIn(phrase, content)
            guide.destroy()
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()

    def test_about_hides_database_path(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            app = rl.RadioLogApp(root, Path(tmp.name) / "about.db")
            with mock.patch("radio_log.messagebox.showinfo") as shown:
                app.show_about()
            message = shown.call_args.args[1]
            self.assertNotIn("База данных", message)
            self.assertNotIn(str(app.db.path), message)
            self.assertIn(f"Версия {rl.APP_VERSION}", message)
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()

    def test_app_and_dialog(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            app = rl.RadioLogApp(root, Path(tmp.name) / "gui.db")
            app.db.add(rl.normalize_qso({
                "callsign": "R1ABC", "qso_date": "2026-11-07",
                "time_on": "10:00", "band": "20m", "mode": "FT8",
            }))
            app.refresh()
            root.update()
            self.assertEqual(len(app.tree.get_children()), 1)

            dialog = rl.QsoDialog(root, app.db)
            self.assertEqual(dialog.lookup_button.cget("text"), "Найти")
            dialog._apply_lookup_result(rl.LookupResult(
                "DL1ABC", name="Klaus", qth="Kreiensen", grid="JO42",
                country="Germany", sources=["Тест"],
            ))
            self.assertEqual(dialog.vars["name"].get(), "Klaus")
            self.assertEqual(dialog.vars["grid"].get(), "JO42")
            dialog.vars["callsign"].set("DL1ABC")
            dialog.vars["qso_date"].set("2026-11-07")
            dialog.vars["time_on"].set("11:00")
            dialog.vars["band"].set("40m")
            dialog.vars["freq"].set("7.1")
            dialog.vars["mode"].set("SSB")
            dialog._save()
            root.update()
            self.assertIsNotNone(dialog.saved_id)
            saved = app.db.get(dialog.saved_id)
            self.assertEqual(saved["time_on"], "11:00")
            self.assertEqual(saved["time_off"], "")
            self.assertEqual(app.db.count(), 2)

            app.refresh()
            self.assertEqual(len(app.tree.get_children()), 2)

            app.search_var.set("DL1")
            app.refresh()
            self.assertEqual(len(app.tree.get_children()), 1)
            app.search_var.set("")
            app.refresh()
            self.assertEqual(len(app.tree.get_children()), 2)

            first = app.tree.get_children()[0]
            app.tree.selection_set(first)
            root.update()
            details = app.detail_text.get("1.0", "end")
            selected_call = app.rows_by_id[int(first)]["callsign"]
            self.assertIn(selected_call, details)

            app.sort_by("callsign")
            app.sort_by("callsign")
            self.assertEqual(app._sort_col, "callsign")

            stats = rl.StatsWindow(app)
            stats.reload()
            root.update()
            self.assertEqual(stats.summary_vars["qso"].get(), "2")
            self.assertEqual(
                tuple(stats.trees["award"]["columns"]),
                ("name", "worked", "confirmed"),
            )
            self.assertEqual(len(stats.trees["award"].get_children()), 6)
            stats.destroy()
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()


class StationProfileTests(unittest.TestCase):
    def test_profiles_roundtrip(self):
        settings = rl.LookupSettings(
            my_callsign="R1ABC", my_qth="Москва", my_grid="KO85"
        )
        profiles = rl.load_profiles(settings)
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0]["my_callsign"], "R1ABC")

        settings.my_callsign = "R2XYZ"
        settings.my_qth = "Санкт-Петербург"
        profiles.append(rl.profile_from_settings(settings))
        settings.station_profiles = json.dumps(profiles, ensure_ascii=False)

        self.assertTrue(rl.apply_profile(settings, "r1abc"))
        self.assertEqual(settings.my_callsign, "R1ABC")
        self.assertEqual(settings.my_grid, "KO85")
        self.assertEqual(settings.active_profile, "R1ABC")
        self.assertFalse(rl.apply_profile(settings, "R9ZZZ"))

        settings.my_qth = "Москва-обл"
        rl.sync_active_profile(settings)
        saved = rl.load_profiles(settings)
        self.assertEqual(
            next(p["my_qth"] for p in saved if p["my_callsign"] == "R1ABC"),
            "Москва-обл",
        )

    def test_load_profiles_empty_after_delete(self):
        settings = rl.LookupSettings(my_callsign="R1ABC")
        settings.station_profiles = "[]"
        self.assertEqual(rl.load_profiles(settings), [])
        settings.station_profiles = ""
        self.assertEqual(len(rl.load_profiles(settings)), 1)

    def test_delete_last_profile_in_dialog(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        try:
            with mock.patch.object(
                rl, "default_config_path",
                return_value=Path(tmp.name) / "settings.json",
            ):
                settings = rl.LookupSettings(
                    my_callsign="UD6AUO", active_profile="UD6AUO"
                )
                dialog = rl.StationProfilesDialog(root, settings, lambda: None)
                self.assertEqual(dialog.listbox.size(), 1)
                with mock.patch.object(
                    rl.messagebox, "askyesno", return_value=True
                ) as ask:
                    dialog._delete()
                self.assertTrue(ask.called)
                self.assertEqual(dialog.listbox.size(), 0)
                self.assertEqual(rl.load_profiles(settings), [])
                self.assertEqual(settings.active_profile, "")
                self.assertEqual(json.loads(
                    (Path(tmp.name) / "settings.json").read_text(encoding="utf-8")
                )["station_profiles"], "[]")
                dialog.destroy()
        finally:
            tmp.cleanup()

    def test_delete_profile_from_toolbar(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            with mock.patch.object(
                rl, "default_config_path",
                return_value=Path(tmp.name) / "settings.json",
            ):
                app = rl.RadioLogApp(root, Path(tmp.name) / "profiles.db")
                app.settings.my_callsign = "UD6AUO"
                app.settings.my_grid = "KN94BN"
                profiles = [
                    rl.profile_from_settings(app.settings),
                    {
                        "my_callsign": "R1ABC", "my_qth": "Москва",
                        "my_grid": "KO85", "my_power": "100",
                        "my_rig": "FT-450", "hamlog_api_key": "",
                    },
                ]
                rl.save_profiles(app.settings, profiles, "UD6AUO")
                app._refresh_profile_ui()
                self.assertEqual(len(app.profile_combo["values"]), 2)

                app.profile_var.set("R1ABC")
                with mock.patch.object(
                    rl.messagebox, "askyesno", return_value=False
                ):
                    app._delete_selected_profile()
                self.assertEqual(len(app.profile_combo["values"]), 2)

                with mock.patch.object(
                    rl.messagebox, "askyesno", return_value=True
                ):
                    app._delete_selected_profile()
                self.assertEqual(list(app.profile_combo["values"]), ["UD6AUO"])
                self.assertEqual(app.settings.active_profile, "UD6AUO")

                # контекстное меню содержит удаление и добавление
                with mock.patch.object(rl.tk, "Menu") as menu_cls:
                    menu = menu_cls.return_value
                    app._profile_context_menu(
                        types.SimpleNamespace(x_root=10, y_root=10)
                    )
                    labels = [
                        call.kwargs.get("label")
                        for call in menu.add_command.call_args_list
                    ]
                    self.assertTrue(any("Удалить" in (x or "") for x in labels))
                    self.assertTrue(any("Добавить" in (x or "") for x in labels))

                # удаление последнего профиля очищает список
                with mock.patch.object(
                    rl.messagebox, "askyesno", return_value=True
                ):
                    app._delete_selected_profile()
                self.assertEqual(list(app.profile_combo["values"]), [])
                self.assertEqual(app.profile_var.get(), "")
                self.assertEqual(rl.load_profiles(app.settings), [])
                app._add_current_profile()
                self.assertEqual(list(app.profile_combo["values"]), ["UD6AUO"])
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()

    def test_profile_dialog(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            app = rl.RadioLogApp(root, Path(tmp.name) / "profiles.db")
            dialog = rl.StationProfilesDialog(root, app.settings, lambda: None)
            root.update()
            self.assertGreaterEqual(dialog.listbox.size(), 1)
            dialog.destroy()
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()


class HamLogUploadTests(unittest.TestCase):
    def setUp(self):
        self.settings = rl.LookupSettings(
            my_callsign="R1ABC", my_grid="KO85", hamlog_api_key="TESTKEY"
        )
        self.qso = {
            "callsign": "UA1ABC", "qso_date": "2026-11-23",
            "time_on": "1200", "band": "20m", "mode": "SSB",
        }

    def test_adif_contains_station_fields(self):
        text = rl.export_adif_for_hamlog([self.qso], self.settings)
        self.assertIn("STATION_CALLSIGN", text)
        self.assertIn("R1ABC", text)
        self.assertIn("MY_GRIDSQUARE", text)
        self.assertIn("KO85", text)

    def test_ready_to_upload(self):
        self.assertTrue(rl.qso_ready_to_upload(self.qso))
        self.assertFalse(rl.qso_ready_to_upload({"callsign": "UA1ABC"}))

    def test_upload_batches(self):
        calls = []

        def _fake(payload):
            calls.append(payload)
            return {"STATUS": "OK"}

        qsos = [dict(self.qso, callsign=f"UA{i}ABC") for i in range(5)]
        with mock.patch.object(rl, "hamlog_request", side_effect=_fake):
            sent, skipped = rl.hamlog_upload(
                qsos, self.settings, batch_size=2
            )
        self.assertEqual((sent, skipped), (5, 0))
        self.assertEqual(len(calls), 3)
        self.assertIn("ADIFADD", calls[0])
        self.assertIn("ADIFDATA", calls[0]["ADIFADD"])

    def test_upload_requires_key(self):
        self.settings.hamlog_api_key = ""
        with self.assertRaises(ValueError):
            rl.hamlog_upload([self.qso], self.settings)

    def test_read_agent_key_no_crash(self):
        self.assertIsInstance(rl.read_hamlog_agent_key(), str)

    def test_read_agent_key_from_registry(self):
        if sys.platform != "win32":
            self.skipTest("Только Windows")
        fake_key = mock.MagicMock()
        fake_key.__enter__.return_value = fake_key
        with mock.patch("winreg.OpenKey", return_value=fake_key) as opened, \
             mock.patch("winreg.QueryValueEx", return_value=("TESTKEY", 1)):
            self.assertEqual(rl.read_hamlog_agent_key(), "TESTKEY")
        self.assertIn("hamlog", str(opened.call_args))

    def test_normalize_hamlog_key(self):
        url = "hamlogagent://setapikey?apikey=ABC%20123"
        self.assertEqual(rl.normalize_hamlog_key(url), "ABC 123")
        self.assertEqual(rl.normalize_hamlog_key("  RAWKEY "), "RAWKEY")
        self.assertEqual(rl.normalize_hamlog_key(""), "")

    def test_hamlog_error(self):
        self.assertEqual(
            rl._hamlog_error({"ERROR": "Not found"}), "Not found"
        )
        self.assertEqual(
            rl._hamlog_error({"ADIFADD": {"ERROR": "Bad key"}}), "Bad key"
        )


class ClusterTests(unittest.TestCase):
    """Тесты DX-кластера: разбор спотов, буфер, фильтры и окно."""

    @staticmethod
    def _spot(line, timestamp=1000.0):
        return rl.parse_cluster_spot(line, timestamp=timestamp)

    def test_parse_standard_spot(self):
        spot = self._spot("DX de W3RGA:     14074.0  K1ABC   FT8    1234Z")
        self.assertIsNotNone(spot)
        self.assertEqual(spot.callsign, "K1ABC")
        self.assertEqual(spot.freq, 14.074)
        self.assertEqual(spot.band, "20m")
        self.assertEqual(spot.mode, "FT8")
        self.assertEqual(spot.spotter, "W3RGA")
        self.assertEqual(spot.time_utc, "12:34")
        self.assertEqual(spot.comment, "FT8")

    def test_parse_spot_with_grid_and_comment(self):
        spot = self._spot("DX de UA1XYZ: 28450.0 DL1ABC # CQ DX KO85 1545Z")
        self.assertIsNotNone(spot)
        self.assertEqual(spot.callsign, "DL1ABC")
        self.assertEqual(spot.freq, 28.45)
        self.assertEqual(spot.band, "10m")
        self.assertEqual(spot.grid, "KO85")
        self.assertEqual(spot.time_utc, "15:45")
        self.assertIn("CQ DX", spot.comment)

    def test_parse_lower_case_comma_and_no_z(self):
        spot = self._spot("dx de r1abc: 7,074 R2XYZ cw 0815")
        self.assertIsNotNone(spot)
        self.assertEqual((spot.callsign, spot.freq, spot.band), ("R2XYZ", 7.074, "40m"))
        self.assertEqual((spot.mode, spot.time_utc), ("CW", "08:15"))

    def test_parse_rejects_noise_and_bad_data(self):
        for line in (
            "To ALL: DE W1AW CQ CQ",
            "DX de W3RGA: 99999999.0 K1ABC 1234Z",
            "DX de W3RGA: 14.074 ??? 1234Z",
            "",
        ):
            self.assertIsNone(self._spot(line), line)

    def test_monitor_buffer_dedup_ttl_and_limit(self):
        base = time.time()
        monitor = rl.ClusterMonitor(max_spots=3, ttl=30)
        first = "DX de W3RGA: 14074.0 K1ABC FT8 1234Z"
        self.assertIsNotNone(monitor.feed_line(first, timestamp=base))
        self.assertIsNone(monitor.feed_line(first, timestamp=base + 1))
        self.assertIsNotNone(
            monitor.feed_line(
                "DX de W3RGA: 14074.0 DL1ABC FT8 1235Z", timestamp=base + 2
            )
        )
        self.assertIsNotNone(
            monitor.feed_line(
                "DX de W3RGA: 14074.0 UA1XYZ FT8 1236Z", timestamp=base + 3
            )
        )
        self.assertIsNotNone(
            monitor.feed_line(
                "DX de W3RGA: 14074.0 JA1XYZ CW 1237Z", timestamp=base + 4
            )
        )
        self.assertEqual(len(monitor.spots_snapshot()), 3)
        self.assertEqual(monitor.spots_snapshot()[0].callsign, "JA1XYZ")
        self.assertEqual(monitor.last_update, base + 4)
        # всё старше TTL удаляется при следующем чтении
        with mock.patch.object(rl.time, "time", return_value=base + 1000):
            self.assertEqual(monitor.spots_snapshot(), [])

    def test_monitor_reconnect_with_fake_socket(self):
        class _FakeSocket:
            def __init__(self, lines):
                self.data = b"Welcome to test cluster\r\nlogin: "
                self.spots = "".join(lines).encode("utf-8")
                self.sent = []
                self.closed = False

            def settimeout(self, _value):
                pass

            def sendall(self, data):
                self.sent.append(data)
                self.data += self.spots

            def recv(self, _size):
                chunk, self.data = self.data[:1024], self.data[1024:]
                return chunk

            def close(self):
                self.closed = True

        fake = _FakeSocket([
            "Welcome to test cluster\r\n",
            "DX de W3RGA: 14074.0 K1ABC FT8 1234Z\r\n",
            "DX de DL1ABC: 28450.0 JA1XYZ CW 1235Z\r\n",
        ])
        attempts = []

        def factory(_address, timeout=None):
            attempts.append(timeout)
            if len(attempts) == 1:
                raise OSError("узел недоступен")
            return fake

        monitor = rl.ClusterMonitor(
            "test.cluster", 23, user="UD6AUO",
            reconnect_delay=0.01, connect_factory=factory,
        )
        monitor.start()
        deadline = time.time() + 3.0
        while (
            len(monitor.spots_snapshot()) < 2 and time.time() < deadline
        ):
            time.sleep(0.02)
        try:
            self.assertGreaterEqual(len(attempts), 2)
            self.assertTrue(fake.sent)
            self.assertTrue(all(item == b"UD6AUO\r\n" for item in fake.sent))
            spots = monitor.spots_snapshot()
            self.assertEqual([s.callsign for s in spots], ["JA1XYZ", "K1ABC"])
            self.assertIn(monitor.state, ("connected", "error"))
        finally:
            monitor.close()
        self.assertFalse(monitor.active)
        self.assertEqual(monitor.spots_snapshot(), [])

    def test_monitor_switches_to_ssid_on_duplicate_login(self):
        class _FakeSocket:
            def __init__(self, number):
                self.number = number
                self.data = b"login: "
                self.sent = []

            def settimeout(self, _value):
                pass

            def sendall(self, data):
                self.sent.append(data)
                if self.number == 1:
                    self.data += (
                        b"Sorry UD6AUO you are connected to me on another port\r\n"
                    )
                else:
                    self.data += (
                        b"DX de W3RGA: 14074.0 K1ABC FT8 1234Z\r\n"
                    )

            def recv(self, _size):
                chunk, self.data = self.data[:1024], self.data[1024:]
                return chunk

            def close(self):
                pass

        sockets = []

        def factory(_address, timeout=None):
            sockets.append(_FakeSocket(len(sockets) + 1))
            return sockets[-1]

        monitor = rl.ClusterMonitor(
            "test.cluster", 23, user="UD6AUO",
            reconnect_delay=0.01, connect_factory=factory,
        )
        monitor.start()
        deadline = time.time() + 3.0
        while not monitor.spots_snapshot() and time.time() < deadline:
            time.sleep(0.02)
        try:
            self.assertGreaterEqual(len(sockets), 2)
            self.assertEqual(sockets[0].sent, [b"UD6AUO\r\n"])
            self.assertEqual(sockets[-1].sent, [b"UD6AUO-1\r\n"])
            self.assertEqual(monitor.spots_snapshot()[0].callsign, "K1ABC")
        finally:
            monitor.close()

    def test_worked_index_and_spot_info(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            db = rl.LogbookDB(Path(tmp.name) / "cluster.db")
            try:
                db.add(rl.normalize_qso({
                    "callsign": "R1ABC", "qso_date": "2026-11-07",
                    "time_on": "10:00", "band": "20m", "mode": "FT8",
                }))
                db.add(rl.normalize_qso({
                    "callsign": "UA1XYZ/P", "qso_date": "2026-11-07",
                    "time_on": "11:00", "band": "40m", "mode": "SSB",
                }))
                index = rl.build_cluster_worked_index(db)
            finally:
                db.close()
        finally:
            tmp.cleanup()

        self.assertEqual(index["R1ABC"]["count"], 1)
        self.assertEqual(index["UA1XYZ/P"]["count"], 1)
        self.assertEqual(index["UA1XYZ"]["count"], 1)
        self.assertEqual(index["UA1XYZ"]["bands"], {"40M"})

        at = lambda call, freq, mode="FT8", grid="": rl.ClusterSpot(
            call, freq, rl.band_from_freq(freq), "W3RGA", "",
            "12:34", 1000.0, mode, grid,
        )
        worked = rl.cluster_spot_info(
            at("UA1XYZ", 14.074), index, "UD6AUO", "KO85"
        )
        self.assertEqual(worked["worked"], 1)
        self.assertTrue(worked["new_band"])
        self.assertFalse(worked["own"])

        new_band = rl.cluster_spot_info(
            at("R1ABC", 21.074, "CW"), index, "UD6AUO", "KO85"
        )
        self.assertTrue(new_band["needed"])
        self.assertTrue(new_band["new_band"])
        self.assertTrue(new_band["new_mode"])

        dx = rl.cluster_spot_info(
            at("DL1ABC", 14.074, "FT8", "JO42"), index, "UD6AUO", "KO85"
        )
        self.assertTrue(dx["needed"])
        self.assertTrue(dx["dx"])
        self.assertTrue(dx["geo"])
        self.assertIn("новый позывной", dx["status"])

        own = rl.cluster_spot_info(
            at("UD6AUO/P", 14.074), index, "UD6AUO", "KO85"
        )
        self.assertTrue(own["own"])
        self.assertEqual(own["status"], "свой")

        local = rl.cluster_spot_info(
            at("UA1ABC", 14.074), index, "UD6AUO", ""
        )
        self.assertFalse(local["dx"])

    def test_filter_spots(self):
        spot_a = rl.ClusterSpot(
            "DL1ABC", 14.074, "20m", "W3RGA", "", "12:34", 1.0, "FT8"
        )
        spot_b = rl.ClusterSpot(
            "R1ABC", 7.074, "40m", "W3RGA", "", "12:35", 2.0, "CW"
        )
        spot_c = rl.ClusterSpot(
            "UD6AUO", 14.074, "20m", "DL1ABC", "", "12:36", 3.0, "FT8"
        )
        infos = {
            spot_a.key: {"needed": True, "dx": True, "own": False},
            spot_b.key: {"needed": False, "dx": False, "own": False},
            spot_c.key: {"needed": False, "dx": False, "own": True},
        }
        spots = [spot_a, spot_b, spot_c]
        self.assertEqual(
            rl.cluster_filter_spots(spots, infos, band="20m"),
            [(spot_a, infos[spot_a.key]), (spot_c, infos[spot_c.key])],
        )
        self.assertEqual(
            rl.cluster_filter_spots(
                spots, infos, only_needed=True, only_dx=True, hide_own=True
            ),
            [(spot_a, infos[spot_a.key])],
        )
        self.assertEqual(
            len(rl.cluster_filter_spots(spots, infos, band=rl.ALL)), 3
        )

    def test_settings_cluster_roundtrip(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            path = Path(tmp.name) / "settings.json"
            settings = rl.LookupSettings(
                cluster_enabled=True,
                cluster_host="cluster.ham-radio.ch",
                cluster_port=7300,
                cluster_user="UD6AUO",
                cluster_band="20m",
                cluster_only_needed=True,
                cluster_only_dx=False,
                cluster_hide_own=True,
            )
            settings.save(path)
            loaded = rl.LookupSettings.load(path)
            self.assertTrue(loaded.cluster_enabled)
            self.assertEqual(loaded.cluster_host, "cluster.ham-radio.ch")
            self.assertEqual(loaded.cluster_port, 7300)
            self.assertEqual(loaded.cluster_user, "UD6AUO")
            self.assertEqual(loaded.cluster_band, "20m")
            self.assertTrue(loaded.cluster_only_needed)
            self.assertFalse(loaded.cluster_only_dx)
            self.assertTrue(loaded.cluster_hide_own)
        finally:
            tmp.cleanup()

    def test_show_cluster_autostarts_monitor(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            with mock.patch.object(
                rl, "default_config_path",
                return_value=Path(tmp.name) / "settings.json",
            ):
                app = rl.RadioLogApp(root, Path(tmp.name) / "autostart.db")
                app.settings.my_callsign = "UD6AUO"
                app.cluster.reconnect_delay = 0.01
                app.cluster.connect_factory = (
                    lambda *_a, **_k: (_ for _ in ()).throw(OSError("offline"))
                )
                self.assertFalse(app.cluster.active)
                app.show_cluster()
                self.assertTrue(app.cluster.active)
                self.assertIsNone(app.cluster_window)
                self.assertIsNotNone(app.cluster_panel)
                panes = app.paned.panes()
                self.assertEqual(len(panes), 4)
                self.assertEqual(panes[-1], str(app.cluster_panel))
                self.assertEqual(
                    app.cluster_panel.toggle_button.cget("text"),
                    "Выключить кластер",
                )
                app.cluster_panel._toggle_cluster()
                self.assertFalse(app.cluster.active)
                self.assertEqual(
                    app.cluster_panel.toggle_button.cget("text"),
                    "Включить кластер",
                )
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()

    def test_cluster_login_prompts_for_own_callsign(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            with mock.patch.object(
                rl, "default_config_path",
                return_value=Path(tmp.name) / "settings.json",
            ):
                app = rl.RadioLogApp(root, Path(tmp.name) / "login.db")
                app.cluster.reconnect_delay = 0.01
                app.cluster.connect_factory = (
                    lambda *_a, **_k: (_ for _ in ()).throw(OSError("offline"))
                )
                self.assertEqual(app._cluster_login_callsign(), "")

                real_dialog = rl.ClusterLoginDialog
                instances = []

                def _make_dialog(*args, **kwargs):
                    dialog = real_dialog(*args, **kwargs)
                    instances.append(dialog)
                    return dialog

                with mock.patch.object(
                    rl, "ClusterLoginDialog", side_effect=_make_dialog
                ):
                    root.after(
                        40,
                        lambda: (
                            setattr(instances[-1], "saved", False),
                            instances[-1].destroy(),
                        ),
                    )
                    app.toggle_cluster()
                    self.assertFalse(app.cluster.active)
                    self.assertFalse(app.settings.cluster_enabled)

                    def _accept():
                        instances[-1].callsign_var.set("R1ABC")
                        instances[-1]._save()

                    root.after(40, _accept)
                    app.toggle_cluster()
                self.assertEqual(app.cluster.user, "R1ABC")
                self.assertTrue(app.cluster.active)
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()

    def test_cluster_login_ignores_stale_callsign_without_profile(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            with mock.patch.object(
                rl, "default_config_path",
                return_value=Path(tmp.name) / "settings.json",
            ):
                app = rl.RadioLogApp(root, Path(tmp.name) / "no_profile.db")
                app.settings.my_callsign = "UD6AUO"
                app.settings.station_profiles = "[]"
                app.settings.cluster_user = ""
                self.assertEqual(app._cluster_login_callsign(), "")
                self.assertFalse(app.start_cluster(interactive=False))
                self.assertFalse(app.cluster.active)
                dialog = rl.ClusterLoginDialog(root, app.settings)
                self.assertEqual(dialog.callsign_var.get(), "")
                dialog.destroy()
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()

    def test_cluster_login_follows_active_profile(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            with mock.patch.object(
                rl, "default_config_path",
                return_value=Path(tmp.name) / "settings.json",
            ):
                app = rl.RadioLogApp(root, Path(tmp.name) / "profile_login.db")
                app.settings.my_callsign = "UD6AUO"
                app.settings.cluster_user = ""
                app.cluster.reconnect_delay = 0.01
                app.cluster.connect_factory = (
                    lambda *_a, **_k: (_ for _ in ()).throw(OSError("offline"))
                )
                profiles = [
                    rl.profile_from_settings(app.settings),
                    {
                        "my_callsign": "R1ABC", "my_qth": "Москва",
                        "my_grid": "KO85", "my_power": "100",
                        "my_rig": "FT-450", "hamlog_api_key": "",
                    },
                ]
                rl.save_profiles(app.settings, profiles, "UD6AUO")
                app._refresh_profile_ui()
                self.assertTrue(app.start_cluster())
                self.assertEqual(app.cluster.user, "UD6AUO")

                app.profile_var.set("R1ABC")
                app._on_profile_selected()
                self.assertEqual(app.cluster.user, "R1ABC")
                self.assertTrue(app.cluster.active)
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()

    def test_rig_set_frequency_for_qsy(self):
        monitor = rl.G90Monitor()
        client = mock.MagicMock()
        monitor._client = client
        monitor._state = rl.RigState(frequency=14_074_000, mode="USB")
        monitor.set_frequency(14_200_000)
        client.set_frequency.assert_called_once_with(14_200_000)
        self.assertEqual(monitor.current_state().frequency, 14_200_000)
        monitor._client = None
        with self.assertRaises(rl.G90Error):
            monitor.set_frequency(14_200_000)

    def test_cluster_window_and_settings_dialog(self):
        import tkinter as tk

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter недоступен: {exc}")
        root.withdraw()
        tmp = tempfile.TemporaryDirectory()
        settings_path = Path(tmp.name) / "settings.json"
        app = None
        try:
            with mock.patch.object(
                rl, "default_config_path", return_value=settings_path
            ):
                app = rl.RadioLogApp(root, Path(tmp.name) / "cluster_gui.db")
                app.settings.my_callsign = "UD6AUO"
                app.settings.my_grid = "KO85"
                app.cluster.feed_line(
                    "DX de W3RGA: 14074.0 DL1ABC FT8 1234Z"
                )
                app.cluster.feed_line(
                    "DX de W3RGA: 14074.0 UD6AUO/P FT8 1235Z"
                )
                window = rl.ClusterWindow(app)
                window.reload()
                root.update()
                self.assertEqual(len(window.tree.get_children()), 2)
                self.assertIn("показано 2", window.status_var.get())

                window.hide_own_var.set(True)
                window.reload()
                children = window.tree.get_children()
                self.assertEqual(len(children), 1)
                window.tree.selection_set(children[0])
                spot, _info = window._rows[children[0]]
                window.apply_spot(spot)
                self.assertEqual(app.qso_form.vars["callsign"].get(), "DL1ABC")
                self.assertEqual(app.qso_form.vars["freq"].get(), "14.074")
                self.assertEqual(app.qso_form.vars["band"].get(), "20m")
                self.assertEqual(app.qso_form.vars["mode"].get(), "FT8")

                with mock.patch.object(app.rig, "set_frequency") as set_freq:
                    window.apply_spot(spot, qsy=True)
                set_freq.assert_called_once_with(14_074_000)

                settings = rl.LookupSettings.load(settings_path)
                dialog = rl.ClusterSettingsDialog(root, settings)
                dialog.host_var.set("cluster.ham-radio.ch")
                dialog.port_var.set("7300")
                dialog.enabled_var.set(True)
                dialog._save()
                self.assertTrue(dialog.saved)
                self.assertEqual(settings.cluster_host, "cluster.ham-radio.ch")
                self.assertEqual(settings.cluster_port, 7300)
                self.assertTrue(settings.cluster_enabled)

                app.cluster.reconnect_delay = 0.01
                app.cluster.connect_factory = (
                    lambda *_a, **_k: (_ for _ in ()).throw(OSError("offline"))
                )
                app.toggle_cluster()
                self.assertTrue(app.cluster.active)
                self.assertTrue(app.settings.cluster_enabled)
                app.toggle_cluster()
                self.assertFalse(app.cluster.active)
                self.assertFalse(app.settings.cluster_enabled)
                window.destroy()
        finally:
            if app is not None:
                app.on_close()
            tmp.cleanup()


class I18nTests(unittest.TestCase):
    def tearDown(self):
        rl.set_language("ru")

    def test_settings_language_roundtrip(self):
        settings = rl.LookupSettings(language="en")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            settings.save(path)
            loaded = rl.LookupSettings.load(path)
            self.assertEqual(loaded.language, "en")
            self.assertEqual(rl.LookupSettings.load().language, "ru")

    def test_translate_core_strings_and_reverse(self):
        self.assertEqual(rl.set_language("en"), "en")
        self.assertEqual(rl.get_language(), "en")
        self.assertEqual(rl.tr("Новое QSO"), "New QSO")
        self.assertEqual(rl.tr("Сохранить QSO"), "Save QSO")
        self.assertEqual(rl.tr("Файл"), "File")
        self.assertEqual(rl.tr("Бумага"), "Paper")
        self.assertEqual(rl.tr_reverse("Paper"), "Бумага")
        self.assertEqual(rl.tr_reverse("LoTW"), "LoTW")
        self.assertEqual(rl.tr("Ожидают ответа"), "Awaiting reply")
        self.assertEqual(rl.tr(rl.KEYS[679]), "Saved: ")
        rl.set_language("ru")
        self.assertEqual(rl.tr("Новое QSO"), "Новое QSO")

    def test_catalog_covers_keys(self):
        catalog_path = Path(rl.__file__).resolve().parent / "i18n" / "en.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        for key in rl.KEYS:
            self.assertIn(key, catalog)
        translated = sum(1 for value in catalog.values() if value)
        self.assertGreater(translated, len(rl.KEYS) * 0.95)

    def test_english_gui_starts_with_language_menu(self):
        import tkinter as tk
        settings = rl.LookupSettings(language="en")
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            with mock.patch.object(rl.LookupSettings, "load", return_value=settings):
                root = tk.Tk()
                root.withdraw()
                app = rl.RadioLogApp(root, Path(tmp.name) / "en.db")
                self.assertEqual(rl.get_language(), "en")
                menu_labels = [
                    self._menu_label(app.native_menubar, i)
                    for i in range(app.native_menubar.index("end") + 1)
                ]
                self.assertIn("File", menu_labels)
                self.assertIn("View", menu_labels)
                self.assertIn("Tools", menu_labels)
                self.assertIn("Help", menu_labels)
                view = app._menus[2]
                last = view.index("end")
                self.assertEqual(view.type(last - 1), "cascade")
                self.assertEqual(view.type(last), "cascade")
                self.assertEqual(view.entrycget(last - 1, "label"), "Language / Language")
                self.assertEqual(view.entrycget(last, "label"), "Interface Scale")
                self.assertEqual(app.language_var.get(), "en")
                lang = app.lang_menu
                self.assertEqual(lang.entrycget(0, "label"), "Language: Russian")
                self.assertEqual(lang.entrycget(1, "label"), "Language: English")
                button = app.menubar_frame.winfo_children()[2]
                app._dropdown.post(view, button)
                self.assertEqual(app._dropdown._menu, view)
                app._dropdown.close()
        finally:
            if app is not None:
                app.on_close()
            rl.set_language("ru")
            tmp.cleanup()

    @staticmethod
    def _menu_label(menu, index):
        import tkinter as tk
        try:
            return menu.entrycget(index, "label")
        except tk.TclError:
            return None


class AutoUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def _opener(payload):
        return lambda _request, timeout=None: io.BytesIO(payload)

    def test_download_stages_valid_file(self):
        payload = b"NEW-EXE-DATA" * 64
        digest = hashlib.sha256(payload).hexdigest()
        target = self.dir / "app.exe.update"
        with mock.patch("auto_update.urllib.request.Request", return_value="REQ"):
            result = au.download_update(
                "https://example.invalid/app.exe",
                digest,
                target,
                opener=self._opener(payload),
            )
        self.assertEqual(result, target)
        self.assertEqual(target.read_bytes(), payload)
        self.assertFalse((self.dir / "app.exe.update.part").exists())

    def test_download_rejects_sha256_mismatch(self):
        target = self.dir / "app.exe.update"
        with mock.patch("auto_update.urllib.request.Request", return_value="REQ"):
            with self.assertRaises(au.UpdateError):
                au.download_update(
                    "https://example.invalid/app.exe",
                    "0" * 64,
                    target,
                    opener=self._opener(b"different"),
                )
        self.assertFalse(target.exists())
        self.assertFalse((self.dir / "app.exe.update.part").exists())

    def test_download_rejects_missing_or_bad_hash_and_oversize(self):
        target = self.dir / "app.exe.update"
        with mock.patch("auto_update.urllib.request.Request", return_value="REQ"):
            with self.assertRaises(au.UpdateError):
                au.download_update("https://x", "", target, opener=self._opener(b"x"))
            with self.assertRaises(au.UpdateError):
                au.download_update("https://x", "bad", target, opener=self._opener(b"x"))
            with self.assertRaises(au.UpdateError):
                au.download_update(
                    "https://x", hashlib.sha256(b"12345").hexdigest(), target,
                    max_size=3, opener=self._opener(b"12345"),
                )
        self.assertFalse(target.exists())

    def test_can_write_dir(self):
        self.assertTrue(au.can_write_dir(self.dir))
        self.assertFalse(au.can_write_dir(self.dir / "missing"))

    def test_run_updater_replaces_and_relaunches(self):
        exe = self.dir / "app.exe"
        staged = self.dir / "app.exe.update"
        backup = exe.with_name(exe.name + ".bak")
        job_path = self.dir / "job.json"
        log_path = self.dir / "updater.log"
        exe.write_bytes(b"OLD")
        staged.write_bytes(b"NEW")
        au.write_job(job_path, {
            "pid": 999999,
            "exe": str(exe),
            "staged": str(staged),
            "backup": str(backup),
            "log": str(log_path),
            "restart_args": ["--db", "log.db"],
            "wait_timeout": 1,
        })
        with mock.patch.object(au, "pid_alive", return_value=False), \
             mock.patch.object(au, "_detached_popen") as popen:
            code = au.run_updater(job_path)
        self.assertEqual(code, 0)
        self.assertEqual(exe.read_bytes(), b"NEW")
        self.assertEqual(backup.read_bytes(), b"OLD")
        self.assertFalse(staged.exists())
        self.assertFalse(job_path.exists())
        self.assertIn("update applied", log_path.read_text(encoding="utf-8"))
        popen.assert_called_once_with([str(exe), "--db", "log.db"])

    def test_run_updater_rolls_back_on_replace_failure(self):
        exe = self.dir / "app.exe"
        staged = self.dir / "app.exe.update"
        backup = exe.with_name(exe.name + ".bak")
        job_path = self.dir / "job.json"
        log_path = self.dir / "updater.log"
        exe.write_bytes(b"OLD")
        staged.write_bytes(b"NEW")
        au.write_job(job_path, {
            "pid": 999999, "exe": str(exe), "staged": str(staged),
            "backup": str(backup), "log": str(log_path), "wait_timeout": 1,
        })
        real_replace = os.replace

        def fail_second(src, dst):
            if Path(src) == staged:
                raise OSError("blocked")
            return real_replace(src, dst)

        with mock.patch.object(au, "pid_alive", return_value=False), \
             mock.patch.object(au.time, "sleep"), \
             mock.patch.object(au.os, "replace", side_effect=fail_second), \
             mock.patch.object(au, "_detached_popen") as popen:
            code = au.run_updater(job_path)
        self.assertEqual(code, 1)
        self.assertEqual(exe.read_bytes(), b"OLD")
        self.assertFalse(backup.exists())
        self.assertFalse(staged.exists())
        popen.assert_called_once()
        self.assertIn("ERROR", log_path.read_text(encoding="utf-8"))

    def test_run_updater_timeout_keeps_old_exe(self):
        exe = self.dir / "app.exe"
        staged = self.dir / "app.exe.update"
        backup = exe.with_name(exe.name + ".bak")
        job_path = self.dir / "job.json"
        exe.write_bytes(b"OLD")
        staged.write_bytes(b"NEW")
        au.write_job(job_path, {
            "pid": 4242, "exe": str(exe), "staged": str(staged),
            "backup": str(backup), "wait_timeout": 0.1,
        })
        with mock.patch.object(au, "pid_alive", return_value=True), \
             mock.patch.object(au.time, "sleep"), \
             mock.patch.object(au, "_detached_popen") as popen:
            code = au.run_updater(job_path)
        self.assertEqual(code, 1)
        self.assertEqual(exe.read_bytes(), b"OLD")
        popen.assert_not_called()

    def test_gui_install_flow(self):
        self._gui_install_flow("app.exe")

    def test_gui_install_flow_zip(self):
        self._gui_install_flow("UD6AUO_V9.9.9.zip")

    def test_spawn_updater_dir_mode_runs_from_temp_copy(self):
        job_path = self.dir / "job.json"
        au.write_job(job_path, {"mode": "dir", "pid": 1})
        with mock.patch.object(au.sys, "frozen", True, create=True), \
             mock.patch.object(au.sys, "executable", str(self.dir / "app.exe")), \
             mock.patch.object(au.shutil, "copy2") as copy2, \
             mock.patch.object(au, "_detached_popen") as popen:
            au.spawn_updater(job_path)
        copy2.assert_called_once()
        cmd = popen.call_args[0][0]
        self.assertIn("ud6auo_updater_", cmd[0])
        self.assertEqual(cmd[1:], ["--self-update", str(job_path)])

    def test_parse_update_manifest_dir_fields(self):
        manifest = json.dumps({
            "version": "2.21.4",
            "file": "UD6AUO_V2.21.4_bridge.exe",
            "sha256": "a" * 64,
            "dir_file": "UD6AUO_V2.21.4.zip",
            "dir_sha256": "b" * 64,
            "notes": "test",
        })
        info = rl.parse_update_manifest(manifest)
        self.assertEqual(info.file, "UD6AUO_V2.21.4_bridge.exe")
        self.assertEqual(info.sha256, "a" * 64)
        self.assertEqual(info.dir_file, "UD6AUO_V2.21.4.zip")
        self.assertEqual(info.dir_sha256, "b" * 64)

    def test_needs_dir_migration(self):
        info = rl.UpdateInfo(
            version="2.21.4", file="bridge.exe", sha256="a" * 64,
            dir_file="app.zip", dir_sha256="b" * 64,
            dir_download_url="https://example.invalid/app.zip",
        )
        onefile = self.dir / "app" / "UD6AUO.exe"
        onefile.parent.mkdir()
        onefile.write_bytes(b"X")
        with mock.patch.object(rl, "current_exe_path", return_value=onefile):
            self.assertTrue(rl.needs_dir_migration(info))
        (onefile.parent / "_internal").mkdir()
        with mock.patch.object(rl, "current_exe_path", return_value=onefile):
            self.assertFalse(rl.needs_dir_migration(info))

    def test_gui_migration_flow_same_version(self):
        import tkinter as tk
        payload = b"ZIP-DATA"
        info = rl.UpdateInfo(
            version=rl.APP_VERSION,
            file="UD6AUO_V2.21.4_bridge.exe",
            sha256="a" * 64,
            download_url="https://example.invalid/bridge.exe",
            dir_file="UD6AUO_V2.21.4.zip",
            dir_sha256=hashlib.sha256(payload).hexdigest(),
            dir_download_url="https://example.invalid/app.zip",
        )
        onefile = self.dir / "app" / "UD6AUO.exe"
        onefile.parent.mkdir()
        onefile.write_bytes(b"OLD")
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            settings = rl.LookupSettings(
                update_url="https://disk.yandex.ru/d/test",
                update_auto_check=False,
            )
            with mock.patch.object(rl.LookupSettings, "load", return_value=settings), \
                 mock.patch.object(rl, "fetch_update_info", return_value=info), \
                 mock.patch.object(rl, "current_exe_path", return_value=onefile), \
                 mock.patch.object(rl, "can_write_dir", return_value=True), \
                 mock.patch.object(rl.messagebox, "askyesno", return_value=True), \
                 mock.patch.object(rl, "download_update", side_effect=lambda u, h, t, **kw: (
                     Path(t).write_bytes(payload) or Path(t)
                 )), \
                 mock.patch.object(rl, "spawn_updater") as spawn:
                root = tk.Tk()
                root.withdraw()
                app = rl.RadioLogApp(root, Path(tmp.name) / "gui.db")
                with mock.patch.object(app, "on_close") as close:
                    app.check_updates(manual=True)
                    deadline = time.monotonic() + 5
                    while not close.called and time.monotonic() < deadline:
                        root.update()
                        time.sleep(0.02)
                    self.assertTrue(close.called)
                    self.assertTrue(spawn.called)
                    job = json.loads(
                        Path(spawn.call_args[0][0]).read_text(encoding="utf-8")
                    )
                    self.assertEqual(job["mode"], "dir")
                    self.assertEqual(job["app_dir"], str(onefile.parent))
        finally:
            if app is not None:
                app._update_checking = False
                app.on_close()
            tmp.cleanup()

    def test_single_instance_guard_blocks_second_launch(self):
        with mock.patch.object(rl.sys, "platform", "win32"), \
             mock.patch.object(rl.ctypes.windll.kernel32, "CreateMutexW", return_value=123), \
             mock.patch.object(rl.ctypes.windll.kernel32, "GetLastError", return_value=183), \
             mock.patch.object(rl.ctypes.windll.kernel32, "CloseHandle"), \
             mock.patch.object(rl.ctypes.windll.user32, "MessageBoxW") as box:
            self.assertEqual(rl.main([]), 0)
            box.assert_called_once()

    def test_extract_archive_strips_root_and_rejects_traversal(self):
        import zipfile
        archive = self.dir / "update.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("UD6AUO_V9.9.9/app.exe", b"NEW")
            zf.writestr("UD6AUO_V9.9.9/_internal/i18n/en.json", b"{}")
        dest = self.dir / "staged"
        au.extract_archive(archive, dest)
        self.assertEqual((dest / "app.exe").read_bytes(), b"NEW")
        self.assertTrue((dest / "_internal" / "i18n" / "en.json").is_file())

        bad = self.dir / "bad.zip"
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("../escape.exe", b"X")
        with self.assertRaises(au.UpdateError):
            au.extract_archive(bad, self.dir / "bad_dest")

    def test_run_updater_dir_mode_preserves_database(self):
        import zipfile
        app_dir = self.dir / "UD6AUO"
        app_dir.mkdir()
        exe = app_dir / "app.exe"
        exe.write_bytes(b"OLD")
        (app_dir / "radio_log.db").write_bytes(b"USER-DATA")
        (app_dir / "backups").mkdir()
        (app_dir / "backups" / "b1.db").write_bytes(b"BACKUP")
        staged_zip = self.dir / "UD6AUO.update.zip"
        with zipfile.ZipFile(staged_zip, "w") as zf:
            zf.writestr("UD6AUO/app.exe", b"NEW")
            zf.writestr("UD6AUO/_internal/lib.dll", b"DLL")
        backup = self.dir / "UD6AUO.bak"
        job_path = self.dir / "job.json"
        log_path = self.dir / "updater.log"
        au.write_job(job_path, {
            "mode": "dir", "pid": 999999, "app_dir": str(app_dir),
            "staged": str(staged_zip), "backup": str(backup),
            "exe_name": "app.exe", "log": str(log_path),
            "restart_args": ["--db", "my.db"], "wait_timeout": 1,
        })
        with mock.patch.object(au, "pid_alive", return_value=False), \
             mock.patch.object(au, "_detached_popen") as popen:
            code = au.run_updater(job_path)
        self.assertEqual(code, 0)
        self.assertEqual((app_dir / "app.exe").read_bytes(), b"NEW")
        self.assertEqual((app_dir / "radio_log.db").read_bytes(), b"USER-DATA")
        self.assertEqual((app_dir / "backups" / "b1.db").read_bytes(), b"BACKUP")
        self.assertTrue((app_dir / "_internal" / "lib.dll").is_file())
        self.assertEqual((backup / "app.exe").read_bytes(), b"OLD")
        popen.assert_called_once_with([str(app_dir / "app.exe"), "--db", "my.db"])

    def test_main_dispatches_self_update_flag(self):
        job = self.dir / "job.json"
        with mock.patch("radio_log.run_updater", return_value=0) as runner:
            self.assertEqual(rl.main(["--self-update", str(job)]), 0)
        runner.assert_called_once_with(str(job))

    def _gui_install_flow(self, file_name: str):
        import tkinter as tk
        payload = b"NEW-EXE"
        info = rl.UpdateInfo(
            version="9.9.9", file=file_name, sha256=hashlib.sha256(payload).hexdigest(),
            download_url="https://example.invalid/" + file_name,
        )
        exe = self.dir / "app.exe"
        exe.write_bytes(b"OLD")
        tmp = tempfile.TemporaryDirectory()
        app = None
        try:
            settings = rl.LookupSettings(
                update_url="https://disk.yandex.ru/d/test",
                update_auto_check=False,
            )
            with mock.patch.object(rl.LookupSettings, "load", return_value=settings), \
                 mock.patch.object(rl, "fetch_update_info", return_value=info), \
                 mock.patch.object(rl, "update_is_available", return_value=True), \
                 mock.patch.object(rl.messagebox, "askyesno", return_value=True), \
                 mock.patch.object(rl, "current_exe_path", return_value=exe), \
                 mock.patch.object(rl, "can_write_dir", return_value=True), \
                 mock.patch.object(rl, "download_update", side_effect=lambda u, h, t, **kw: (
                     Path(t).write_bytes(payload) or Path(t)
                 )), \
                 mock.patch.object(rl, "spawn_updater") as spawn, \
                 mock.patch.object(rl, "webbrowser") as browser:
                root = tk.Tk()
                root.withdraw()
                app = rl.RadioLogApp(root, Path(tmp.name) / "gui.db")
                with mock.patch.object(app, "on_close") as close:
                    app.check_updates(manual=True)
                    deadline = time.monotonic() + 5
                    while not close.called and time.monotonic() < deadline:
                        root.update()
                        time.sleep(0.02)
                    self.assertTrue(close.called)
                    self.assertTrue(spawn.called)
                    browser.open.assert_not_called()
                    job_path = Path(spawn.call_args[0][0])
                    job = json.loads(job_path.read_text(encoding="utf-8"))
                    self.assertEqual(job["pid"], os.getpid())
                    self.assertEqual(Path(job["staged"]).read_bytes(), payload)
                    if file_name.lower().endswith(".zip"):
                        self.assertEqual(job["mode"], "dir")
                        self.assertEqual(job["app_dir"], str(exe.parent))
                        self.assertEqual(job["exe_name"], "app.exe")
                    else:
                        self.assertEqual(job["mode"], "exe")
                        self.assertEqual(job["exe"], str(exe))
        finally:
            if app is not None and not app._update_checking:
                app.on_close()
            elif app is not None:
                app._update_checking = False
                app.on_close()
            tmp.cleanup()


class GuiEnhancementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = rl.RadioLogApp(
            self.root, Path(self.tmp.name) / "ui.db"
        )

    def tearDown(self):
        self.app.on_close()
        self.tmp.cleanup()
        rl.set_language("ru")

    def test_quick_actions_filters_and_runs(self):
        rl.set_language("en")
        dialog = self.app.show_quick_actions()
        dialog = self.app._quick_actions
        self.assertEqual(dialog.title(), "Quick Actions")
        dialog.entry.delete(0, "end")
        dialog.entry.insert(0, "stat")
        dialog._filter()
        self.assertEqual(dialog.filtered[0][0], "Статистика…")
        self.assertEqual(dialog.listbox.get(0), "Statistics…")
        with mock.patch.object(self.app, "show_stats") as run:
            dialog._run()
            run.assert_called_once()
        self.assertFalse(dialog.winfo_exists())

    def test_status_indicators_are_clickable(self):
        self.assertEqual(
            set(self.app.status_indicators), {"phone", "udp", "cluster", "rig"}
        )
        self.assertTrue(
            self.app.udp_label.cget("text").startswith("○ ")
        )
        self.app.root.deiconify()
        self.app.root.update()
        with mock.patch.object(self.app, "toggle_udp") as toggle:
            self.app.udp_label.event_generate("<Button-1>")
            self.app.root.update()
            toggle.assert_called_once()

    def test_callsign_autocomplete_and_duplicate_highlight(self):
        today = rl.today_iso()
        self.app.db.add({
            "qso_date": today, "time_on": "10:00", "callsign": "R1ABC",
            "band": "20m", "mode": "SSB", "name": "Ivan", "qth": "Moscow",
            "grid": "KO85", "country": "Russia",
        })
        form = self.app.qso_form
        form.vars["callsign"].set("R1A")
        self.assertIn("R1ABC", form._on_callsign_type() or form.callsign_entry["values"])
        form.callsign_entry.event_generate("<<ComboboxSelected>>")
        form.vars["callsign"].set("R1ABC")
        form.vars["band"].set("20m")
        form.vars["mode"].set("SSB")
        form.worked.refresh()
        self.assertIn("дубль", form.worked.label.cget("text"))

    def test_runtime_translation_of_table_headings_and_filters(self):
        self.app.on_close()
        rl.set_language("en")
        with mock.patch.object(
            rl.LookupSettings, "load",
            return_value=rl.LookupSettings(language="en"),
        ):
            root = tk.Tk()
            root.withdraw()
            self.app = rl.RadioLogApp(root, Path(self.tmp.name) / "en.db")
        headings = [
            self.app.tree.heading(c, "text") for c in self.app.tree["columns"]
        ]
        self.assertIn("Date", " ".join(headings))
        self.assertIn("Callsign", " ".join(headings))
        self.assertNotIn("Дата", " ".join(headings))
        self.assertEqual(
            (self.app.band_var.get(), self.app.mode_var.get(), self.app.qsl_var.get()),
            ("All", "All", "All"),
        )
        panel = self.app.cluster_panel
        cluster_headings = [
            panel.tree.heading(c, "text") for c in panel.tree["columns"]
        ]
        self.assertIn("Callsign", " ".join(cluster_headings))
        self.assertEqual(panel.band_var.get(), "All")
        self.assertEqual(rl.compass_point(0), "N")
        stats = rl.StatsWindow(self.app)
        notebook = None
        def find(w):
            nonlocal notebook
            for child in w.winfo_children():
                if child.winfo_class() == "TNotebook":
                    notebook = child
                    return
                find(child)
        find(stats)
        self.assertIsNotNone(notebook)
        self.assertIn("Bands", [notebook.tab(i, "text") for i in range(len(notebook.tabs()))])
        stats.destroy()
        self.app.reset_filters()
        self.assertEqual(self.app.band_var.get(), "All")

    def test_background_timers_throttle_when_hidden(self):
        with mock.patch.object(self.app.root, "winfo_ismapped", return_value=False), \
             mock.patch.object(self.app, "_rig_poll") as rig, \
             mock.patch.object(self.app, "_drain_phone_events") as phone:
            self.app._tick()
            rig.assert_not_called()
            phone.assert_called_once()
        panel = self.app.cluster_panel
        with mock.patch.object(panel, "winfo_ismapped", return_value=False), \
             mock.patch.object(panel, "reload") as reload:
            panel._poll()
            reload.assert_not_called()
        if panel._job is not None:
            try:
                panel.after_cancel(panel._job)
            except tk.TclError:
                pass

    def test_theme_and_scale_settings(self):
        self.app.set_theme("system")
        self.assertIn(self.app.theme, rl.THEMES)
        self.assertEqual(self.app.settings.theme, "system")
        self.app.set_theme("dark")
        self.assertEqual(self.app.theme, "dark")
        self.assertEqual(
            set(rl.UI_SCALES), {90, 100, 110, 125}
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

