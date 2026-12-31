#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Direct self-update support for the UD6AUO logbook.

Two distribution formats are supported:
  * ``exe`` — single EXE (legacy onefile build);
  * ``dir`` — onedir folder packed as a ZIP archive (current build).

The updater is the same executable launched with ``--self-update <job.json>``:
it waits for the main process to exit, swaps the EXE or folder with a backup
and relaunch, rolling back on any failure. Database, settings and backups are
never lost.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from i18n import tr

MAX_UPDATE_SIZE = 250 * 1024 * 1024
DOWNLOAD_TIMEOUT = 60.0
DOWNLOAD_DEADLINE = 180.0
CHUNK_SIZE = 256 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

PRESERVE_FILES = (
    "radio_log.db", "radio_log.db-wal", "radio_log.db-shm",
    "contest_log.db", "version.json", "phone_qso.apk",
    "phone_qso.html", "README.md",
)
PRESERVE_DIRS = ("backups",)


class UpdateError(Exception):
    """Recoverable error during download or installation of an update."""


def current_exe_path() -> Path | None:
    """Path to the running EXE, or None when running from source."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return None


def can_write_dir(path: Path) -> bool:
    """Check that we can create and remove temporary files next to the EXE."""
    try:
        probe = path / f".ud6auo_write_{os.getpid()}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_update(
    url: str,
    expected_sha256: str,
    target: str | Path,
    *,
    timeout: float = DOWNLOAD_TIMEOUT,
    deadline: float = DOWNLOAD_DEADLINE,
    max_size: int = MAX_UPDATE_SIZE,
    opener: Callable | None = None,
    user_agent: str = "UD6AUO",
) -> Path:
    """Stream `url` into `target.part`, verify SHA256 and atomically stage it."""
    expected = (expected_sha256 or "").strip().lower()
    if not expected:
        raise UpdateError(tr("В version.json не указан SHA256 обновления."))
    if not SHA256_RE.fullmatch(expected):
        raise UpdateError(tr("Некорректный SHA256 в version.json."))
    if not url:
        raise UpdateError(tr("Сервер не вернул ссылку на файл обновления."))

    target = Path(target)
    part = target.with_name(target.name + ".part")
    opener = opener or urllib.request.urlopen
    request = urllib.request.Request(
        url, headers={"User-Agent": user_agent}
    )
    digest = hashlib.sha256()
    size = 0
    started = time.monotonic()
    try:
        with opener(request, timeout=timeout) as response, part.open("wb") as out:
            while True:
                if time.monotonic() - started > deadline:
                    raise UpdateError(tr("Превышено время загрузки обновления."))
                chunk = response.read(CHUNK_SIZE)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_size:
                    raise UpdateError(tr("Файл обновления слишком большой."))
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest().lower() != expected:
            raise UpdateError(
                tr("SHA256 скачанного файла не совпадает с version.json. "
                   "Обновление отменено.")
            )
        os.replace(part, target)
    except Exception:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return target


def extract_archive(archive: str | Path, dest: str | Path) -> Path:
    """Unpack a distribution ZIP into `dest`, stripping one common root folder."""
    dest = Path(dest)
    with zipfile.ZipFile(archive) as zf:
        names = [name for name in zf.namelist() if not name.endswith("/")]
        if not names:
            raise UpdateError("empty update archive")
        roots = {name.split("/", 1)[0] for name in names}
        root = next(iter(roots))
        if root in ("..", "."):
            raise UpdateError("unsafe path in update archive")
        prefix = root + "/" if len(roots) == 1 and "/" in names[0] else ""
        for item in zf.infolist():
            rel = item.filename[len(prefix):] if prefix and item.filename.startswith(prefix) else item.filename
            if not rel or rel.endswith("/"):
                continue
            if ".." in Path(rel).parts or Path(rel).is_absolute():
                raise UpdateError("unsafe path in update archive")
            target = (dest / rel).resolve()
            if not str(target).startswith(str(dest.resolve()) + os.sep):
                raise UpdateError("unsafe path in update archive")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(item) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
    return dest


def copy_user_data(src_dir: Path, dst_dir: Path) -> None:
    """Per-user files that must survive a folder replacement."""
    for name in PRESERVE_FILES:
        src = src_dir / name
        if not src.is_file():
            continue
        # Database files always come from the existing installation;
        # other files only if the new release does not bundle them.
        if name.startswith("radio_log.db") or not (dst_dir / name).exists():
            shutil.copy2(src, dst_dir / name)
    for name in PRESERVE_DIRS:
        src = src_dir / name
        if src.is_dir():
            shutil.copytree(src, dst_dir / name, dirs_exist_ok=True)


def write_job(path: str | Path, job: dict) -> Path:
    path = Path(path)
    path.write_text(
        json.dumps(job, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return path


def updater_command(job_path: str | Path) -> list[str]:
    """Command line that launches the updater mode of the same program."""
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve()), "--self-update", str(job_path)]
    script = Path(__file__).resolve().with_name("radio_log.py")
    return [sys.executable, str(script), "--self-update", str(job_path)]


def _detached_popen(cmd: list[str]) -> subprocess.Popen:
    if sys.platform == "win32":
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
        return subprocess.Popen(cmd, creationflags=flags, close_fds=True)
    return subprocess.Popen(cmd, start_new_session=True, close_fds=True)


def spawn_updater(job_path: str | Path) -> subprocess.Popen:
    """Launch the updater; for folder replacements run it from %TEMP% so the
    running executable does not lock the application folder being renamed."""
    cmd = updater_command(job_path)
    try:
        job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        job = {}
    if str(job.get("mode") or "exe") == "dir" and getattr(sys, "frozen", False):
        import tempfile

        temp_exe = Path(tempfile.gettempdir()) / f"ud6auo_updater_{os.getpid()}.exe"
        shutil.copy2(sys.executable, temp_exe)
        cmd = [str(temp_exe), "--self-update", str(job_path)]
    return _detached_popen(cmd)


def pid_alive(pid: int) -> bool:
    """True while the given process is still running."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        process = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not process:
            return False
        try:
            code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(
                process, ctypes.byref(code)
            ):
                return code.value == 259  # STILL_ACTIVE
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(process)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _wait_for_exit(pid: int, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while pid_alive(pid) and time.monotonic() < deadline:
        time.sleep(0.2)
    if pid_alive(pid):
        raise UpdateError("timed out waiting for logbook to exit")


def _say(log_path: Path | None, message: str) -> None:
    if log_path is None:
        return
    try:
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(
                time.strftime("%Y-%m-%d %H:%M:%S") + " " + message + "\n"
            )
    except OSError:
        pass


def _cleanup(path: Path, *, is_dir: bool = False) -> None:
    try:
        if not path.exists():
            return
        if is_dir:
            shutil.rmtree(path)
        else:
            path.unlink()
    except OSError:
        pass


def _run_updater_exe(job: dict, job_path: Path, log_path: Path | None, say: Callable) -> int:
    pid = int(job["pid"])
    exe = Path(job["exe"])
    staged = Path(job["staged"])
    backup = Path(job["backup"])
    wait_timeout = float(job.get("wait_timeout", 60))
    restart_args = list(job.get("restart_args") or [])
    swap_started = False
    try:
        _wait_for_exit(pid, wait_timeout)
        if not staged.is_file():
            raise UpdateError("staged update file is missing")
        swap_started = True
        for attempt in range(12):
            try:
                if exe.exists() and not backup.exists():
                    os.replace(exe, backup)
                os.replace(staged, exe)
                break
            except OSError:
                if attempt == 11:
                    raise
                time.sleep(0.5)
        _detached_popen([str(exe)] + restart_args)
        say("update applied, logbook relaunched")
        return 0
    except Exception as exc:  # noqa: BLE001
        say(f"ERROR: {exc}")
        try:
            if backup.exists() and not exe.exists():
                os.replace(backup, exe)
            _cleanup(backup)
            _cleanup(staged)
        except OSError as cleanup_exc:
            say(f"rollback error: {cleanup_exc}")
        if swap_started and exe.exists():
            _detached_popen([str(exe)] + restart_args)
            say("rolled back and relaunched previous version")
        return 1
    finally:
        _cleanup(job_path)


def _run_updater_dir(job: dict, job_path: Path, log_path: Path | None, say: Callable) -> int:
    pid = int(job["pid"])
    app_dir = Path(job["app_dir"])
    staged_zip = Path(job["staged"])
    backup = Path(job["backup"])
    exe_name = str(job.get("exe_name") or "")
    if not exe_name:
        running_exe = current_exe_path()
        exe_name = running_exe.name if running_exe else ""
    wait_timeout = float(job.get("wait_timeout", 60))
    restart_args = list(job.get("restart_args") or [])
    staging = app_dir.parent / (app_dir.name + ".update_dir")
    swap_started = False
    try:
        _wait_for_exit(pid, wait_timeout)
        if not staged_zip.is_file():
            raise UpdateError("staged update archive is missing")
        if not exe_name:
            raise UpdateError("executable name is missing")
        _cleanup(staging, is_dir=True)
        extract_archive(staged_zip, staging)
        if not (staging / exe_name).is_file():
            raise UpdateError("updated executable is missing in archive")
        if app_dir.is_dir():
            copy_user_data(app_dir, staging)
        swap_started = True
        for attempt in range(12):
            try:
                if app_dir.exists() and not backup.exists():
                    os.replace(app_dir, backup)
                os.replace(staging, app_dir)
                break
            except OSError:
                if attempt == 11:
                    raise
                time.sleep(0.5)
        _cleanup(staged_zip)
        _detached_popen([str(app_dir / exe_name)] + restart_args)
        say("update applied, logbook relaunched")
        return 0
    except Exception as exc:  # noqa: BLE001
        say(f"ERROR: {exc}")
        try:
            if backup.exists() and not app_dir.exists():
                os.replace(backup, app_dir)
            _cleanup(staging, is_dir=True)
            _cleanup(staged_zip)
        except OSError as cleanup_exc:
            say(f"rollback error: {cleanup_exc}")
        if swap_started and (app_dir / exe_name).is_file():
            _detached_popen([str(app_dir / exe_name)] + restart_args)
            say("rolled back and relaunched previous version")
        return 1
    finally:
        _cleanup(job_path)


def run_updater(job_path: str | Path) -> int:
    """Wait for the logbook to exit, replace its EXE/folder and relaunch it."""
    job_path = Path(job_path)
    try:
        job = json.loads(job_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 1

    log_path = Path(job["log"]) if job.get("log") else None
    say = lambda message: _say(log_path, message)  # noqa: E731
    say("updater started")
    mode = str(job.get("mode") or "exe")
    try:
        if mode == "dir":
            return _run_updater_dir(job, job_path, log_path, say)
        return _run_updater_exe(job, job_path, log_path, say)
    except (KeyError, TypeError, ValueError):
        return 1
