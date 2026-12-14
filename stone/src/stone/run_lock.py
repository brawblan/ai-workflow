"""`stone run`: one run for each ticket. The lock is a file with the process id, next to the journal (D154)."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path


class Locked(Exception):
    """Another run holds the lock."""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@contextlib.contextmanager
def hold(journal: Path) -> Iterator[None]:
    """Hold the lock of the journal until the block ends. A lock of a dead process does not count."""
    lock = journal.with_suffix(".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.is_file() and lock.read_text().strip().isdigit() and _alive(int(lock.read_text())):
        raise Locked(f"process {lock.read_text().strip()} runs this ticket. Wait for it, or stop it.")
    lock.write_text(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)
