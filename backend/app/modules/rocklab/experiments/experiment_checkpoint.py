"""Checkpoints atómicos, bloqueo de campaña y bandera de cancelación.

El candado de `core.jobs` es por proceso y no protege un CLI separado del servidor;
por eso la campaña usa un archivo con PID y detección de bloqueo obsoleto.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from ..paths import cancel_flag, lock_path


class LockBusy(RuntimeError):
    pass


class CancelledByUser(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_json(path: Path, data: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp-{os.getpid()}")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return sha256_file(path)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        SYNCHRONIZE = 0x00100000
        handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return ctypes.windll.kernel32.GetLastError() == 5  # acceso denegado: existe
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class CampaignLock:
    def __init__(self, path: Path | None = None, stale_after_s: int = 24 * 3600):
        self.path = path or lock_path()
        self.stale_after_s = stale_after_s
        self._fd: int | None = None

    def __enter__(self) -> "CampaignLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(2):
            try:
                self._fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self._fd, json.dumps({"pid": os.getpid(), "inicio": time.time()}).encode("ascii"))
                return self
            except FileExistsError:
                info = {}
                try:
                    info = json.loads(self.path.read_text(encoding="ascii"))
                except (OSError, ValueError):
                    pass
                pid = int(info.get("pid") or 0)
                age = time.time() - self.path.stat().st_mtime
                if _pid_alive(pid) and age < self.stale_after_s:
                    raise LockBusy(
                        f"Ya hay una campaña en curso (PID {pid}, {age / 60:.1f} min). "
                        "Si está seguro de que el proceso murió, borre data/rocklab/campaign.lock.")
                try:
                    self.path.unlink()
                except OSError:
                    pass
                if attempt == 1:
                    raise
        raise LockBusy("No se pudo adquirir el bloqueo de campaña.")

    def __exit__(self, *exc) -> None:
        if self._fd is not None:
            try:
                os.close(self._fd)
            finally:
                self._fd = None
        try:
            self.path.unlink()
        except OSError:
            pass


def request_cancel(reason: str = "Cancelación solicitada por el usuario.") -> None:
    cancel_flag().parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(cancel_flag(), {"requested_at": time.time(), "pid": os.getpid(), "reason": reason})


def cancel_requested() -> bool:
    return cancel_flag().is_file()


def clear_cancel() -> None:
    try:
        cancel_flag().unlink()
    except OSError:
        pass


def check_cancel() -> None:
    if cancel_requested():
        raise CancelledByUser("Cancelación solicitada: la campaña se detiene entre experimentos/pliegues.")
