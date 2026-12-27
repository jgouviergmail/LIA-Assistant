"""Mutants of the companion's host tests: a change to a source must turn a named test red.

    python devices/companion/tools/mutants.py tests/host/mutants/<list>.json [...]
    python devices/companion/tools/mutants.py --check tests/host/mutants/*.json
    python devices/companion/tools/mutants.py --recover

A list is a JSON array of objects, kept beside the tests it holds to account:

    {"file": "components/eyes_core/src/stage.c",   relative to devices/companion
     "original": "...",                            occurs exactly once in the file
     "mutant": "...",                              takes its place for one run
     "test": "test_round_screen",                  tools/host-test.ps1's name, which must fail
     "proves": "what the test is shown to catch"}

For each mutant the source is changed, the test run in the host image, and the source put back.
A mutant the test still passes with has SURVIVED: the test does not hold what it claims. One the
compiler refuses (a parameter it leaves unused is enough) has NO BUILD: its test never ran, and
it proves nothing until it is written so that it builds.

What keeps a run from leaving a source changed (it happened on 2026-12-22: a write refused by the
folder's sync client, `OSError: [Errno 22]`, while a source was being put back):

- before a source is touched its original is written under tests/host/out/mutants/ (ignored by
  git), with a journal naming it; `--recover` puts back what a run that died left changed;
- every write is tried again while the file is held, then read back;
- a lock refuses a second run beside the first (two runs would test each other's mutants);
- each test is run once on the sources as they are and must pass, or every one of its mutants
  would be « killed » by a test that was red already;
- at the end every source touched is compared with its original, byte for byte.

`--check` runs no test: it says whether each original is still found exactly once (a list rots
when its source is rewritten). One run at a time, and no build or test meanwhile: they would read
a mutant. About a minute a mutant.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

COMPANION = Path(__file__).resolve().parent.parent
HOST_TEST = COMPANION / "tools" / "host-test.ps1"
KEPT = COMPANION / "tests" / "host" / "out" / "mutants"
LOCK = KEPT / "run.lock"
JOURNAL = KEPT / "in-flight.json"
WRITE_ATTEMPTS = 40
# What a host test says of the sources it was run on, and what that makes of a mutant.
GREEN, RED, NO_BUILD = "green", "red", "no build"
SAID = {GREEN: "SURVIVED", RED: "killed  ", NO_BUILD: "NO BUILD"}


@dataclass(frozen=True)
class Mutant:
    """One change a test must catch."""

    file: str
    original: str
    mutant: str
    test: str
    proves: str
    source: str  # the list it comes from, for the report


def load(lists: list[Path]) -> list[Mutant]:
    """Read the lists; a malformed one stops the run before anything is touched."""
    mutants: list[Mutant] = []
    for path in lists:
        entries = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(entries, list):
            raise SystemExit(f"{path}: a list of mutants is expected")
        for number, entry in enumerate(entries, start=1):
            missing = {"file", "original", "mutant", "test", "proves"} - set(entry)
            if missing:
                raise SystemExit(f"{path}, mutant {number}: no {', '.join(sorted(missing))}")
            if entry["original"] == entry["mutant"]:
                raise SystemExit(f"{path}, mutant {number}: it changes nothing")
            mutants.append(Mutant(source=path.name, **{key: entry[key] for key in (
                "file", "original", "mutant", "test", "proves")}))
    return mutants


def as_written(text: str, content: bytes) -> bytes:
    """A list's text as the file writes its lines: a working copy is LF or CRLF, a list either."""
    encoded = text.replace("\r\n", "\n").encode("utf-8")
    return encoded.replace(b"\n", b"\r\n") if b"\r\n" in content else encoded


def write_surely(path: Path, content: bytes) -> None:
    """Write a file whole, again while something holds it, and read it back."""
    last: OSError | None = None
    for attempt in range(WRITE_ATTEMPTS):
        try:
            path.write_bytes(content)
            if path.read_bytes() == content:
                return
        except OSError as error:
            last = error
        time.sleep(0.5 + 0.25 * attempt)
    raise RuntimeError(f"{path} could not be written ({last}); its original is under {KEPT}")


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def verdict_of(test: str) -> str:
    """One host test, in the host image: GREEN, RED, or NO_BUILD when it was never run."""
    done = subprocess.run(["pwsh", "-NoProfile", "-File", str(HOST_TEST), test],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          check=False)
    if "BUILD FAILED" in done.stdout:
        return NO_BUILD
    return GREEN if done.returncode == 0 and "ALL PASSED" in done.stdout else RED


def recover() -> int:
    """Put back what a run that died left changed, from its journal."""
    if JOURNAL.exists():
        journal = json.loads(JOURNAL.read_text(encoding="utf-8"))
        source = COMPANION / journal["file"]
        original = (KEPT / journal["kept"]).read_bytes()
        if digest(original) != journal["sha256"]:
            print(f"the original kept for {journal['file']} is not the one the journal names")
            return 1
        write_surely(source, original)
        JOURNAL.unlink()
        print(f"put back: {journal['file']}")
    else:
        print("no source was left changed")
    LOCK.unlink(missing_ok=True)
    return 0


def check(mutants: list[Mutant]) -> int:
    """Whether each original is still found exactly once; nothing is run or written."""
    stale = 0
    for mutant in mutants:
        path = COMPANION / mutant.file
        found = path.read_bytes().count(as_written(mutant.original, path.read_bytes())) \
            if path.is_file() else -1
        if found != 1:
            stale += 1
            where = "no such file" if found < 0 else f"found {found} times"
            print(f"STALE  {mutant.source}: {mutant.file}: {mutant.proves} ({where})")
    print(f"{len(mutants) - stale} of {len(mutants)} mutants still apply")
    return 1 if stale else 0


def run(mutants: list[Mutant]) -> int:
    """Each mutant in turn; 0 when every one was killed and every source is its original."""
    KEPT.mkdir(parents=True, exist_ok=True)
    try:
        with LOCK.open("x", encoding="utf-8") as lock:
            lock.write(time.strftime("%Y-%m-%d %H:%M:%S"))
    except FileExistsError:
        print(f"a run is under way, or one died (see {LOCK}). If none is running: --recover")
        return 1
    originals: dict[Path, str] = {}
    failures = 0
    try:
        for test in sorted({mutant.test for mutant in mutants}):
            if verdict_of(test) != GREEN:
                print(f"RED BEFORE ANY MUTANT  {test}: nothing can be told from its mutants")
                return 1
        for mutant in mutants:
            path = COMPANION / mutant.file
            kept = path.read_bytes()
            old = as_written(mutant.original, kept)
            if kept.count(old) != 1:
                print(f"NOT FOUND  {mutant.file}: {mutant.proves}", flush=True)
                failures += 1
                continue
            originals.setdefault(path, digest(kept))
            copy = KEPT / (mutant.file.replace("/", "__") + ".orig")
            copy.write_bytes(kept)
            JOURNAL.write_text(json.dumps({"file": mutant.file, "kept": copy.name,
                                           "sha256": digest(kept)}), encoding="utf-8")
            try:
                write_surely(path, kept.replace(old, as_written(mutant.mutant, kept)))
                verdict = verdict_of(mutant.test)
            finally:
                write_surely(path, kept)
                JOURNAL.unlink()
            print(f"{SAID[verdict]}  {mutant.test}: {mutant.proves}", flush=True)
            failures += 0 if verdict == RED else 1
        changed = [path for path, was in originals.items() if digest(path.read_bytes()) != was]
        for path in changed:
            print(f"NOT ITS ORIGINAL  {path}")
        print(f"{len(mutants) - failures} of {len(mutants)} killed; "
              f"{len(originals) - len(changed)} of {len(originals)} sources are their originals")
        return 1 if failures or changed else 0
    finally:
        if not JOURNAL.exists():  # a journal left means a source may be changed: --recover
            LOCK.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("lists", nargs="*", type=Path, help="lists of mutants (JSON)")
    parser.add_argument("--check", action="store_true",
                        help="say which mutants no longer apply; run nothing")
    parser.add_argument("--recover", action="store_true",
                        help="put back what a run that died left changed")
    arguments = parser.parse_args()
    if arguments.recover:
        return recover()
    if not arguments.lists:
        parser.error("a list of mutants is needed")
    mutants = load(arguments.lists)
    return check(mutants) if arguments.check else run(mutants)


if __name__ == "__main__":
    sys.exit(main())
