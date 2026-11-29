"""Small local storage primitives shared by the Understat source and API facade."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import time


ROOT = Path(__file__).resolve().parents[2]
# A live refresh makes at most three requests with 10-second timeouts; five minutes is far beyond it.
STALE_LOCK_SECONDS = 300


@dataclass
class Dataset:
    data: dict | None
    fetched_at: str | None
    error: str | None = None
    stale: bool = False
    error_code: str | None = None


class LockUnavailable(RuntimeError):
    """Another local process is already refreshing this resource."""


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def _lock_age(lock):
    try:
        return time.time() - lock.stat().st_mtime
    except FileNotFoundError:
        return math.inf


@contextmanager
def exclusive_run(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / "refresh.lock"
    try:
        handle = lock.open("x", encoding="utf-8")
    except FileExistsError:
        # A process killed mid-refresh never reaches the cleanup below; a lock older
        # than any bounded refresh is abandoned and is replaced once.
        if _lock_age(lock) < STALE_LOCK_SECONDS:
            raise LockUnavailable("Another local Understat refresh is already running.") from None
        lock.unlink(missing_ok=True)
        try:
            handle = lock.open("x", encoding="utf-8")
        except FileExistsError:
            raise LockUnavailable("Another local Understat refresh is already running.") from None
    try:
        with handle:
            handle.write(str(os.getpid()))
        yield
    finally:
        lock.unlink(missing_ok=True)
