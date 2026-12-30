#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Direct self-update support for the UD6AUO logbook.

The updater is the same executable launched with `--self-update <job.json>`:
it waits for the main process to exit, swaps the EXE with a backup and
relaunch, rolling back on any failure. Database, settings and backups are
never touched.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Callable

from i18n import tr

MAX_UPDATE_SIZE = 250 * 1024 * 1024
DOWNLOAD_TIMEOUT = 60.0
DOWNLOAD_DEADLINE = 180.0
CHUNK_SIZE = 256 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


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
    return _detached_popen(updater_command(job_path))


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


def run_updater(job_path: str | Path) -> int:
    """Wait for the logbook to exit, replace its EXE and relaunch it.

    Designed to run as a standalone detached process. Returns 0 on success,
    1 on failure (with rollback to the backup when possible).
    """
    job_path = Path(job_path)
    try:
        job = json.loads(job_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 1

    try:
        pid = int(job["pid"])
        exe = Path(job["exe"])
        staged = Path(job["staged"])
        backup = Path(job["backup"])
        log_path = Path(job["log"]) if job.get("log") else None
        wait_timeout = float(job.get("wait_timeout", 60))
        restart_args = list(job.get("restart_args") or [])
    except (KeyError, TypeError, ValueError):
        return 1

    def say(message: str) -> None:
        if log_path is None:
            return
        try:
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(
                    time.strftime("%Y-%m-%d %H:%M:%S") + " " + message + "\n"
                )
        except OSError:
            pass

    say("updater started")
    swap_started = False
    try:
        deadline = time.monotonic() + wait_timeout
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.2)
        if pid_alive(pid):
            raise UpdateError("timed out waiting for logbook to exit")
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
    except Exception as exc:  # noqa: BLE001 - updater must never crash silently
        say(f"ERROR: {exc}")
        try:
            if backup.exists() and not exe.exists():
                os.replace(backup, exe)
            if backup.exists():
                backup.unlink()
            if staged.exists():
                staged.unlink()
        except OSError as cleanup_exc:
            say(f"rollback error: {cleanup_exc}")
        if swap_started:
            try:
                if exe.exists():
                    _detached_popen([str(exe)] + restart_args)
                    say("rolled back and relaunched previous version")
            except OSError as relaunch_exc:
                say(f"relaunch error: {relaunch_exc}")
        return 1
    finally:
        try:
            job_path.unlink(missing_ok=True)
        except OSError:
            pass
