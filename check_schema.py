#!/usr/bin/env python3
"""Печатает схему базы журнала.

Использование:
    python check_schema.py                # radio_log.db рядом со скриптом
    python check_schema.py path/to/db.db
"""

import sqlite3
import sys
from pathlib import Path


def main() -> None:
    path = (
        Path(sys.argv[1]).expanduser()
        if len(sys.argv) > 1
        else Path(__file__).resolve().with_name("radio_log.db")
    )
    conn = sqlite3.connect(str(path))
    try:
        tables = conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='table'"
        ).fetchall()
        for name, sql in tables:
            print(f"=== {name} ===")
            print(sql)
            print(name)
            for column in conn.execute(f"PRAGMA table_info({name})"):
                print(column)
            print("---")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
