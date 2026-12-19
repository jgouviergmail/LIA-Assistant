"""The configuration guard: nothing is built or flashed while a setting asked by the defaults is
missing from the build's generated sdkconfig.

ESP-IDF applies a line of `sdkconfig.defaults` only to an option the generated `sdkconfig` lacks:
"used when creating a new config from scratch, or when any new config value hasn't yet been set
in the sdkconfig file" (ESP-IDF, build-system.rst). An option it already holds keeps its value;
a name ESP-IDF does not know, or whose dependencies are off, is never applied; both in silence.
On 2026-12-19 a build tree configured on the 17th built a firmware without `CONFIG_PM_ENABLE=y`.

`tools/idf.ps1` calls this script before each call to idf.py:
  - a command that never builds (monitor, menuconfig, fullclean, a crash read…) passes;
  - when the defaults have changed since this build's configuration was last checked (their
    files' contents, fingerprinted in the build folder), or the build is new, it answers
    EXIT_CONFIGURE_FIRST: idf.ps1 runs `idf.py reconfigure`, then calls it again with
    `--configured`;
  - every setting of the defaults must then be held by the generated sdkconfig with the same
    value, or it answers EXIT_STOPPED with each setting asked and held, and the fix.

The defaults are found as ESP-IDF finds them: SDKCONFIG_DEFAULTS from the command (-D), else as
the build remembers it (CMakeCache.txt), else from the environment, else `sdkconfig.defaults`; a
relative name is the project's; each file is followed by its target's variant when it exists; a
later file overrides an earlier one. A value is compared as ESP-IDF writes it: a default written
in another form (a number in another base) reads as a difference.

Usage (idf.ps1 does it):
    python sdkconfig_guard.py --project DIR --build-dir DIR --sdkconfig FILE [--configured]
        -- <idf.py arguments>
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

EXIT_OK = 0
EXIT_STOPPED = 1
EXIT_CONFIGURE_FIRST = 3

NOT_SET = "n"
STAMP_NAME = "sdkconfig.guard"

# Commands that never build: the guard stands aside, so that a configuration can be repaired
# and a device read whatever the configuration says. (The size commands build first: guarded.)
NEVER_BUILD = frozenset({
    "monitor", "menuconfig", "confserver", "save-defconfig", "reconfigure", "set-target",
    "fullclean", "clean", "python-clean", "erase-flash", "erase_flash", "erase-otadata",
    "coredump-info", "coredump-debug", "docs", "gdb", "gdbgui", "gdbtui", "openocd",
})
HELP = frozenset({"-h", "--help"})
# idf.py's options that take a value: the word after one of them is a value, not a command.
OPTIONS_WITH_A_VALUE = frozenset({
    "-C", "--project-dir", "-B", "--build-dir", "-G", "--generator", "-D",
    "--define-cache-entry", "-p", "--port", "-b", "--baud",
})

_SETTING = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.*)$")
_NOT_SET = re.compile(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$")
_CACHED_DEFAULTS = re.compile(r"^SDKCONFIG_DEFAULTS:[A-Z]+=(.*)$")
_CACHED_TARGET = re.compile(r"^IDF_TARGET:[A-Z]+=(.*)$")


def read_settings(text: str) -> dict[str, str]:
    """The settings of a defaults file or a generated sdkconfig; « is not set » reads as `n`."""
    settings: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        found = _SETTING.match(line)
        if found:
            settings[found.group(1)] = found.group(2)
            continue
        found = _NOT_SET.match(line)
        if found:
            settings[found.group(1)] = NOT_SET
    return settings


def settings_of(files: Sequence[Path]) -> dict[str, str]:
    """The settings the files ask for together, in order: a later file overrides an earlier."""
    settings: dict[str, str] = {}
    for path in files:
        settings.update(read_settings(path.read_text(encoding="utf-8")))
    return settings


def _defines(args: Sequence[str]) -> list[str]:
    """The NAME=VALUE entries the command gives CMake (-D, attached or not)."""
    entries: list[str] = []
    for i, arg in enumerate(args):
        if arg in ("-D", "--define-cache-entry") and i + 1 < len(args):
            entries.append(args[i + 1])
        elif arg.startswith("--define-cache-entry="):
            entries.append(arg.split("=", 1)[1])
        elif arg.startswith("-D") and len(arg) > 2:
            entries.append(arg[2:])
    return entries


def _cached(cache: Path, pattern: re.Pattern[str]) -> str | None:
    if not cache.is_file():
        return None
    for line in cache.read_text(encoding="utf-8", errors="replace").splitlines():
        found = pattern.match(line.strip())
        if found:
            return found.group(1)
    return None


def defaults_list(args: Sequence[str], cache: Path, environ: Mapping[str, str]) -> list[str]:
    """The names in SDKCONFIG_DEFAULTS, from where ESP-IDF takes it, in that order of precedence:
    the command, the build's cache, the environment; else the project's `sdkconfig.defaults`."""
    value = None
    for entry in _defines(args):
        if entry.startswith("SDKCONFIG_DEFAULTS="):
            value = entry.split("=", 1)[1]
    if value is None:
        value = _cached(cache, _CACHED_DEFAULTS)
    if value is None:
        value = environ.get("SDKCONFIG_DEFAULTS")
    if not value:
        return ["sdkconfig.defaults"]
    return [name for name in value.split(";") if name]


def defaults_files(project: Path, names: Sequence[str],
                   target: str | None) -> tuple[list[Path], list[Path]]:
    """The files ESP-IDF loads, in its order (each, then its target's variant when it exists),
    and those listed that do not exist."""
    found: list[Path] = []
    missing: list[Path] = []
    for name in names:
        path = Path(name)
        path = path if path.is_absolute() else project / path
        if path.is_file():
            found.append(path)
        else:
            missing.append(path)
        if target:
            variant = path.with_name(f"{path.name}.{target}")
            if variant.is_file():
                found.append(variant)
    return found, missing


def guard_applies(args: Sequence[str]) -> bool:
    """Whether the command may build: with no command idf.py builds; a help builds nothing."""
    if any(arg in HELP for arg in args):
        return False
    commands: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg in OPTIONS_WITH_A_VALUE:
            skip = True
        elif not arg.startswith("-"):
            commands.append(arg)
    return not commands or any(command not in NEVER_BUILD for command in commands)


def drift(wanted: Mapping[str, str],
          held: Mapping[str, str]) -> list[tuple[str, str, str | None]]:
    """Each setting asked and not held as asked: (name, asked, held or None when absent)."""
    return [(name, value, held.get(name)) for name, value in wanted.items()
            if held.get(name) != value]


def fingerprint(files: Sequence[Path]) -> str:
    """What the defaults are, files and contents: a change of either changes it."""
    digest = hashlib.sha256()
    for path in files:
        digest.update(str(path).encode("utf-8") + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def _target(cache: Path, sdkconfig: Path, base: Sequence[Path],
            environ: Mapping[str, str]) -> str | None:
    """The build's target: its cache's, else its configuration's, else the defaults', else the
    environment's; it names the defaults' variants."""
    target = _cached(cache, _CACHED_TARGET)
    if target:
        return target
    sources = [settings_of(base)]
    if sdkconfig.is_file():
        sources.insert(0, read_settings(sdkconfig.read_text(encoding="utf-8")))
    for settings in sources:
        if "CONFIG_IDF_TARGET" in settings:
            return settings["CONFIG_IDF_TARGET"].strip('"')
    return environ.get("IDF_TARGET")


def _stopped(lines: Sequence[str]) -> int:
    print("configuration guard: " + lines[0])
    for line in lines[1:]:
        print("  " + line)
    print("  Nothing was built or flashed.")
    return EXIT_STOPPED


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Stops a build whose generated sdkconfig misses a setting of the defaults.")
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--sdkconfig", type=Path, required=True)
    parser.add_argument("--configured", action="store_true",
                        help="the configuration was just made: check it, never ask for it again")
    parser.add_argument("args", nargs="*", help="the arguments given to idf.py, after --")
    options = parser.parse_args(argv)
    if not guard_applies(options.args):
        return EXIT_OK

    cache = options.build_dir / "CMakeCache.txt"
    names = defaults_list(options.args, cache, os.environ)
    base, _ = defaults_files(options.project, names, None)
    target = _target(cache, options.sdkconfig, base, os.environ)
    files, missing = defaults_files(options.project, names, target)
    if missing:
        return _stopped(["a defaults file the build is told to read does not exist:",
                         *[str(path) for path in missing]])

    stamp = options.build_dir / STAMP_NAME
    current = fingerprint(files)
    if not options.configured:
        seen = stamp.read_text(encoding="utf-8").strip() if stamp.is_file() else None
        if not options.sdkconfig.is_file() or seen != current:
            print("configuration guard: the defaults changed since this build was checked "
                  "(or the build is new): configured first")
            return EXIT_CONFIGURE_FIRST
    if not options.sdkconfig.is_file():
        return _stopped([f"no configuration was made in {options.build_dir}."])

    held = read_settings(options.sdkconfig.read_text(encoding="utf-8"))
    differing = drift(settings_of(files), held)
    if differing:
        return _stopped([
            f"{len(differing)} setting(s) of the defaults not held by {options.sdkconfig}",
            f"(defaults: {'; '.join(str(path) for path in files)}):",
            *[f"  {name}: asked {asked}, " + (f"held {got}" if got is not None else
                                              "absent (a name ESP-IDF does not know, or an "
                                              "option whose dependencies are off)")
              for name, asked, got in differing],
            "ESP-IDF applies a default only to an option the generated sdkconfig lacks. To take",
            "the defaults again, delete it, then run the same command:",
            f'  Remove-Item "{options.sdkconfig}"',
        ])
    stamp.write_text(current + "\n", encoding="utf-8")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
