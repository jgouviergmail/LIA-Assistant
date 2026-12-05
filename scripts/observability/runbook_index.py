#!/usr/bin/env python3
"""Which alert can fire, and where its runbook is — rendered from the rule file.

The runbook index (``docs/runbooks/README.md``) was written by hand in 2025 and
kept by hand since. On 2026-12-04 its « Alert → Runbook » table held twenty
names: nine alerts of the core, eleven names no loaded rule carried, and none of
the forty-two other alerts that could page. A reader looking for
« what can wake me, and what do I do » was told half of it, and wrong.

The table is no longer written: it is the rule file, rendered. This module
holds two facts:

* the index lists **exactly** the alerts of ``alerts-core.yml``, each with the
  severity, the component, the summary and the runbook the rule declares;
* a runbook **no rule points at** says so at its head — it is a troubleshooting
  guide, and its thresholds describe rules that no longer exist. A runbook a
  rule does point at never carries that notice.

Usage (from any directory):
    python scripts/observability/runbook_index.py          # check, exit 1 on a finding
    python scripts/observability/runbook_index.py --fix    # re-render the index

Standard library plus PyYAML. Reference: ADR-119 (amendment 2026-12-04).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
RULES = REPO_ROOT / "infrastructure" / "observability" / "prometheus" / "alerts-core.yml"
RUNBOOKS = REPO_ROOT / "docs" / "runbooks" / "alerts"
INDEX = REPO_ROOT / "docs" / "runbooks" / "README.md"

START = "<!-- alert-index:start (rendered by scripts/observability/runbook_index.py) -->"
END = "<!-- alert-index:end -->"

#: Pages of the runbook directory that are not the runbook of anything.
NOT_A_RUNBOOK = frozenset({"TEMPLATE", "PRIORITIZATION"})
#: The notice a runbook no rule points at carries in its first lines.
NO_ALERT_NOTICE = "**Status — no alert carries this name.**"
#: How far down a page the notice may sit (the title and a blank line come first).
NOTICE_WITHIN_LINES = 8

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}
_RUNBOOK_PATH = re.compile(r"^docs/runbooks/alerts/([A-Za-z0-9_-]+)\.md$")
_LABEL = re.compile(r"\{\{\s*\$labels\.(\w+)\s*\}\}")
_VALUE = re.compile(r"\{\{\s*\$value[^}]*\}\}")


def alerts() -> list[dict[str, str]]:
    """Return every alerting rule of the core file, as the index shows it."""
    document = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    found: list[dict[str, str]] = []
    for group in document.get("groups", []):
        for rule in group.get("rules", []):
            if "alert" not in rule:
                continue
            labels: dict[str, Any] = rule.get("labels", {})
            annotations: dict[str, Any] = rule.get("annotations", {})
            found.append(
                {
                    "alert": str(rule["alert"]),
                    "severity": str(labels.get("severity", "")),
                    "component": str(labels.get("component", "")),
                    "summary": _plain(str(annotations.get("summary", ""))),
                    "runbook": str(annotations.get("runbook", "")),
                }
            )
    return sorted(found, key=lambda a: (SEVERITY_ORDER.get(a["severity"], 9), a["alert"]))


def _plain(summary: str) -> str:
    """Write a rule's summary without its template syntax, safe for a table cell."""
    text = _LABEL.sub(lambda match: "{" + match.group(1) + "}", summary)
    text = _VALUE.sub("N", text)
    return text.replace("|", "\\|")


def runbook_of(alert: dict[str, str]) -> str | None:
    """Return the runbook page a rule declares, by its file stem."""
    match = _RUNBOOK_PATH.match(alert["runbook"])
    return match.group(1) if match else None


def guides_without_an_alert() -> list[str]:
    """Return the runbook pages no rule points at, by file stem."""
    pointed_at = {stem for stem in (runbook_of(alert) for alert in alerts()) if stem}
    pages = {path.stem for path in RUNBOOKS.glob("*.md")}
    return sorted(pages - pointed_at - NOT_A_RUNBOOK)


def render() -> str:
    """Render the index block: the alerts that can fire, then the guides no alert reads."""
    rows = alerts()
    lines = [
        START,
        "",
        f"The {len(rows)} alerts Prometheus loads (`alerts-core.yml`, ADR-119), critical first.",
        "Nothing else can fire.",
        "",
        "| Alert | Severity | Component | What it says | Runbook |",
        "|-------|----------|-----------|--------------|---------|",
    ]
    for alert in rows:
        stem = runbook_of(alert)
        link = f"[{stem}.md](alerts/{stem}.md)" if stem else "—"
        lines.append(
            f"| **{alert['alert']}** | {alert['severity'].capitalize()} | "
            f"{alert['component']} | {alert['summary']} | {link} |"
        )
    guides = guides_without_an_alert()
    lines += [
        "",
        "### Troubleshooting guides no alert points at",
        "",
        f"{len(guides)} pages describe a failure no rule watches under that name. Each says so",
        "at its head; its thresholds and expressions describe rule files removed on 2026-12-04.",
        "",
    ]
    lines += [f"- [{stem}.md](alerts/{stem}.md)" for stem in guides]
    lines += ["", END]
    return "\n".join(lines)


def _shown(path: Path) -> str:
    """Name a file by its path in the repository, or by its name outside of it."""
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


def _current_block(text: str) -> str | None:
    start, end = text.find(START), text.find(END)
    if start < 0 or end < 0 or end < start:
        return None
    return text[start : end + len(END)]


def findings() -> list[str]:
    """Return what the index or a runbook states that the rule file does not."""
    problems: list[str] = []
    text = INDEX.read_text(encoding="utf-8").replace("\r\n", "\n")
    block = _current_block(text)
    if block is None:
        problems.append(f"{_shown(INDEX)}: no rendered alert index (run --fix)")
    elif block != render():
        problems.append(f"{_shown(INDEX)}: the alert index is not the rule file's (run --fix)")
    for alert in alerts():
        stem = runbook_of(alert)
        if stem is None:
            problems.append(f"{alert['alert']}: its runbook is not a page of docs/runbooks/alerts")
        elif not (RUNBOOKS / f"{stem}.md").is_file():
            problems.append(f"{alert['alert']}: its runbook {stem}.md does not exist")
        elif _carries_the_notice(stem):
            problems.append(f"{stem}.md says no alert carries its name, and {alert['alert']} does")
    for stem in guides_without_an_alert():
        if not _carries_the_notice(stem):
            problems.append(
                f"{stem}.md: no rule points at this runbook and its head does not say so "
                f"(« {NO_ALERT_NOTICE} » within its first {NOTICE_WITHIN_LINES} lines)"
            )
    return problems


def _carries_the_notice(stem: str) -> bool:
    head = (RUNBOOKS / f"{stem}.md").read_text(encoding="utf-8").splitlines()[:NOTICE_WITHIN_LINES]
    return any(NO_ALERT_NOTICE in line for line in head)


def fix() -> bool:
    """Re-render the index block in place. Return whether the file changed."""
    raw = INDEX.read_bytes()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    block = _current_block(text)
    if block is None:
        raise SystemExit(
            f"{_shown(INDEX)}: put the two markers where the index goes first:\n{START}\n{END}"
        )
    rendered = text.replace(block, render())
    if rendered == text:
        return False
    data = (rendered.replace("\n", "\r\n") if crlf else rendered).encode("utf-8")
    temporary = INDEX.with_name(INDEX.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, INDEX)
    return True


def main() -> int:
    """Check the index and the runbooks' notices, or re-render the index."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fix", action="store_true", help="re-render the index block")
    arguments = parser.parse_args()
    if arguments.fix:
        changed = fix()
        print("runbook index: re-rendered" if changed else "runbook index: already current")
    problems = findings()
    for problem in problems:
        print(f"FINDING: {problem}")
    if problems:
        return 1
    print(
        f"runbook index: {len(alerts())} alerts listed with their runbooks, "
        f"{len(guides_without_an_alert())} guides marked as watched by no alert"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
