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
import zipfile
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


def get_latest_zip(dist_dir: str) -> str | None:
    """Находит архив дистрибутива UD6AUO_V*.zip в папке dist."""
    if not os.path.isdir(dist_dir):
        return None
    zips = [
        name for name in os.listdir(dist_dir)
        if name.lower().endswith(".zip") and name.lower().startswith("ud6auo_v")
    ]
    if not zips:
        return None
    return max(zips, key=lambda name: os.path.getmtime(os.path.join(dist_dir, name)))


def make_release_zip(dist_dir: str, folder_name: str, version: str) -> str:
    """Упаковывает папку onedir-сборки в UD6AUO_V<version>.zip."""
    source = os.path.join(dist_dir, folder_name)
    if not os.path.isdir(source):
        raise FileNotFoundError(f"Папка сборки не найдена: {source}")
    target = os.path.join(dist_dir, f"UD6AUO_V{version}.zip")
    skip_files = {"radio_log.db", "radio_log.db-wal", "radio_log.db-shm",
                  "updater.log", "version.json"}
    skip_dirs = {"backups"}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(source):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for name in files:
                if name in skip_files or name.endswith(".bak"):
                    continue
                full = os.path.join(root, name)
                rel = os.path.relpath(full, dist_dir).replace(os.sep, "/")
                zf.write(full, rel)
    return os.path.basename(target)


def get_bridge_exe(dist_dir: str) -> str | None:
    """Находит переходный onefile-EXE для обновления старых установок."""
    if not os.path.isdir(dist_dir):
        return None
    bridges = [
        name for name in os.listdir(dist_dir)
        if name.lower().startswith("ud6auo_v") and name.lower().endswith("_bridge.exe")
    ]
    return max(bridges, key=lambda name: os.path.getmtime(os.path.join(dist_dir, name))) if bridges else None


def generate_version_json(
    dist_dir: str,
    version: str,
    notes: str = "",
) -> str:
    """Генерирует version.json (EXE-мост + ZIP onedir) и возвращает путь к нему."""
    bridge = get_bridge_exe(dist_dir)
    archive = get_latest_zip(dist_dir)
    if not bridge or not archive:
        raise FileNotFoundError(
            f"В папке {dist_dir} нет EXE-моста или ZIP-сборки. Сначала соберите проект."
        )

    now = datetime.now(timezone.utc)
    modified = now.strftime("%Y-%m-%d")

    version_info = {
        "version": version,
        "file": bridge,
        "sha256": get_exe_hash(os.path.join(dist_dir, bridge)),
        "dir_file": archive,
        "dir_sha256": get_exe_hash(os.path.join(dist_dir, archive)),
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
        if os.path.isdir(os.path.join(_DIST_DIR, "Радиолюбительский_журнал_UD6AUO")):
            make_release_zip(_DIST_DIR, "Радиолюбительский_журнал_UD6AUO", version)
        version_json_path = generate_version_json(_DIST_DIR, version, notes)

        # Считаем обратно, чтобы вывести содержимое
        with open(version_json_path, "r", encoding="utf-8") as f:
            version_info = json.load(f)

        print("=" * 60)
        print("version.json успешно обновлён!")
        print("=" * 60)
        print(f"  Версия:    {version_info['version']}")
        print(f"  Мост EXE:  {version_info['file']}")
        print(f"  SHA256:    {version_info['sha256']}")
        print(f"  onedir ZIP:{version_info['dir_file']}")
        print(f"  SHA256:    {version_info['dir_sha256']}")
        print(f"  Дата:      {version_info['modified']}")
        print(f"  Заметки:   {notes}")
        print("-" * 60)
        print(f"  Путь:      {version_json_path}")
        print("=" * 60)
        print()
        print("Следующие шаги:")
        print("  1. Загрузите EXE-мост, onedir ZIP и version.json на Яндекс.Диск")
        print("     в папку: https://disk.yandex.ru/d/_m8COmF1I2e2rA")
        print("  2. Старые версии автоматически предложат обновление при запуске.")
        print()

    except Exception as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
