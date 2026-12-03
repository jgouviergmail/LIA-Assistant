"""Read and shrink the exact inherited semantic debt, never accept new gaps."""

import json
import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class DebtUpdateOwner:
    """One non-reclaimable local update claim, identified by a unique token."""

    path: Path
    content: str

    def is_current(self) -> bool:
        try:
            return self.path.read_text(encoding="utf-8") == self.content
        except FileNotFoundError:
            return False

    def assert_current(self) -> None:
        if not self.is_current():
            raise RuntimeError("Semantic debt lock ownership changed; update refused")


@contextmanager
def update_lock(path: Path) -> Iterator[DebtUpdateOwner]:
    """Refuse concurrent updates; a crashed owner's lock is never stolen by age."""
    lock = path.with_name(path.name + ".lock")
    claim = DebtUpdateOwner(
        lock, json.dumps({"token": uuid4().hex, "pid": os.getpid()})
    )
    owner = lock.open("x", encoding="utf-8")
    try:
        with owner:
            owner.write(claim.content)
        yield claim
    finally:
        if claim.is_current():
            lock.unlink()


def read_debt(path: Path) -> dict[str, str]:
    """Validate the baseline's shape before it grants any exemption."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("Invalid semantic debt format")
    fields = payload.get("fields")
    if not isinstance(fields, dict):
        raise ValueError("Invalid semantic debt fields")
    result: dict[str, str] = {}
    for key, value in fields.items():
        if (
            not isinstance(key, str)
            or not isinstance(value, str)
            or not re.fullmatch(r"[0-9a-f]{64}", value)
        ):
            raise ValueError("Invalid semantic debt entry")
        identity = json.loads(key)
        if not isinstance(identity, list) or len(identity) != 5:
            raise ValueError("Invalid semantic field identity")
        result[key] = value
    return result


def write_debt(path: Path, fields: dict[str, str]) -> None:
    """Atomically publish a validated reduction, called only after comparison."""
    payload = (
        json.dumps({"version": 1, "fields": fields}, ensure_ascii=False, indent=2)
        + "\n"
    )
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
