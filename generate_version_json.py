# -*- mode: python ; coding: utf-8 -*-
"""Генерирует version.json после сборки EXE.

Вызывается из build.bat автоматически, либо вручную:
    python generate_version_json.py "Заметки о версии"
"""

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

# Определяем рабочий каталог — там, где лежит сам скрипт
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = _SCRIPT_DIR  # Скрипт лежит в корне проекта
_SOURCE_FILE = os.path.join(_PROJECT_ROOT, "radio_log.py")
_DIST_DIR = os.path.join(_PROJECT_ROOT, "dist")


def extract_version(source_file: str) -> str:
    """Читает APP_VERSION из исходного кода."""
    with open(source_file, "r", encoding="utf-8") as f:
        content = f.read()
    match = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', content)
    if not match:
        raise ValueError("Не удалось найти APP_VERSION в radio_log.py")
    return match.group(1)


def get_exe_hash(exe_path: str) -> str:
    """Вычисляет SHA256 хеш EXE файла."""
    sha256 = hashlib.sha256()
    with open(exe_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def get_latest_exe(dist_dir: str) -> str | None:
    """Находит EXE приложения в папке dist.

    Сначала ищется основной файл с русским именем, затем — старые
    сборки вида UD6AUO_V2.1.exe (берётся самая новая по версии).
    """
    if not os.path.isdir(dist_dir):
        return None

    canonical = "Радиолюбительский_журнал_UD6AUO.exe"
    if os.path.isfile(os.path.join(dist_dir, canonical)):
        return canonical

    # Имена EXE в dist могли быть испорчены кодировкой консоли.
    # Берём любой EXE с UD6AUO в имени, самый свежий по времени.
    exes = [
        name for name in os.listdir(dist_dir)
        if name.lower().endswith(".exe") and "ud6auo" in name.lower()
    ]
    if not exes:
        return None

    def modified(name: str) -> float:
        return os.path.getmtime(os.path.join(dist_dir, name))

    return max(exes, key=modified)


def generate_version_json(
    dist_dir: str,
    version: str,
    notes: str = "",
) -> str:
    """Генерирует version.json и возвращает путь к нему."""
    latest_exe = get_latest_exe(dist_dir)
    if not latest_exe:
        raise FileNotFoundError(
            f"В папке {dist_dir} не найден UD6AUO_*.exe. Сначала соберите проект."
        )

    exe_path = os.path.join(dist_dir, latest_exe)
    sha256 = get_exe_hash(exe_path)

    now = datetime.now(timezone.utc)
    modified = now.strftime("%Y-%m-%d")

    version_info = {
        "version": version,
        "file": latest_exe,
        "sha256": sha256,
        "notes": notes,
        "modified": modified,
    }

    version_json_path = os.path.join(dist_dir, "version.json")
    with open(version_json_path, "w", encoding="utf-8") as f:
        json.dump(version_info, f, ensure_ascii=False, indent=2)
        f.write("\n")

    return version_json_path


def main():
    """Основная функция."""
    # Заметки передаются первым аргументом или через переменную окружения
    notes = (
        sys.argv[1]
        if len(sys.argv) > 1 and sys.argv[1]
        else os.environ.get("PYINSTALLER_NOTES", "")
    )

    if not notes:
        notes = "Автоматическая сборка."

    try:
        version = extract_version(_SOURCE_FILE)
        version_json_path = generate_version_json(_DIST_DIR, version, notes)

        # Считаем обратно, чтобы вывести содержимое
        with open(version_json_path, "r", encoding="utf-8") as f:
            version_info = json.load(f)

        print("=" * 60)
        print("version.json успешно обновлён!")
        print("=" * 60)
        print(f"  Версия:    {version_info['version']}")
        print(f"  Файл:      {version_info['file']}")
        print(f"  SHA256:    {version_info['sha256']}")
        print(f"  Дата:      {version_info['modified']}")
        print(f"  Заметки:   {notes}")
        print("-" * 60)
        print(f"  Путь:      {version_json_path}")
        print("=" * 60)
        print()
        print("Следующие шаги:")
        print("  1. Загрузите UD6AUO_V*.exe и version.json на Яндекс.Диск")
        print("     в папку: https://disk.yandex.ru/d/_m8COmF1I2e2rA")
        print("  2. Старые версии автоматически предложат обновление при запуске.")
        print()

    except Exception as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
