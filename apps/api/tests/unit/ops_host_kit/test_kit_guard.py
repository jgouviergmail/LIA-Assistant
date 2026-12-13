"""What the kit must stay, to run on a host that has nothing of LIA installed.

It is copied root-owned onto a production host and run by the host's own
Python: standard library only, no syntax newer than the oldest interpreter a
supported host ships, every entry isolated from the account's Python settings.
"""

from __future__ import annotations

import ast
import shutil
import sys
from pathlib import Path

import pytest
from lia_ops import MINIMUM_PYTHON, PROTOCOL, kit_fingerprint
from lia_ops.request import LIMITS

pytestmark = pytest.mark.unit

_ENTRIES = ("lia-ops-gate", "lia-ops-run", "lia-ops-hook", "lia-ops-get")


def _python_sources(kit_dir: Path) -> list[Path]:
    return [
        *sorted((kit_dir / "lia_ops").glob("*.py")),
        *(kit_dir / "bin" / name for name in _ENTRIES),
    ]


def test_every_source_parses_on_the_oldest_supported_python(kit_dir: Path) -> None:
    sources = _python_sources(kit_dir)

    assert len(sources) >= 12
    for source in sources:
        ast.parse(source.read_text(encoding="utf-8"), str(source), feature_version=MINIMUM_PYTHON)


def test_the_stand_in_cli_parses_on_the_oldest_supported_python() -> None:
    """The installer's proof runs it with a host's own Python, not with LIA's.

    This file is formatted for LIA's interpreter, and a formatter aimed at it
    writes forms an older one refuses (``except A, B:`` without parentheses).
    """
    stand_in = Path(__file__).with_name("fake_claude.py")

    ast.parse(stand_in.read_text(encoding="utf-8"), str(stand_in), feature_version=MINIMUM_PYTHON)


def test_the_kit_imports_the_standard_library_and_itself_only(kit_dir: Path) -> None:
    """A host has no virtual environment of LIA's: a third-party import would not start."""
    allowed = sys.stdlib_module_names | {"lia_ops"}
    for source in _python_sources(kit_dir):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                assert name.split(".")[0] in allowed, f"{source.name} imports {name}"


@pytest.mark.parametrize("entry", _ENTRIES)
def test_every_entry_runs_isolated_and_finds_the_kit_by_its_own_place(
    kit_dir: Path, entry: str
) -> None:
    """``-I``: no ``PYTHON*`` variable, no user site and no current directory decide what loads."""
    text = (kit_dir / "bin" / entry).read_text(encoding="utf-8")

    assert text.startswith("#!/usr/bin/python3 -I\n")
    assert "sys.path.insert(0, str(Path(__file__).resolve().parent.parent))" in text


class TestTheKitsFingerprint:
    """One name for the kit as installed: a self-test is kept with it."""

    def _copy(self, kit_dir: Path, tmp_path: Path) -> Path:
        copy = tmp_path / "kit"
        shutil.copytree(
            kit_dir, copy, ignore=shutil.ignore_patterns("__pycache__", "tests", "install.sh")
        )
        return copy

    def test_it_names_the_checkout_as_it_names_a_copy_of_it(
        self, kit_dir: Path, tmp_path: Path
    ) -> None:
        assert kit_fingerprint(self._copy(kit_dir, tmp_path)) == kit_fingerprint(kit_dir)

    @pytest.mark.parametrize(
        "changed",
        ["policy.json", "context.md", "selftest_prompt.txt", "lia_ops/hook.py", "bin/lia-ops-hook"],
    )
    def test_a_changed_rule_prompt_or_source_is_another_kit(
        self, kit_dir: Path, tmp_path: Path, changed: str
    ) -> None:
        copy = self._copy(kit_dir, tmp_path)
        with open(copy / changed, "ab") as file:
            file.write(b"\n# changed\n")

        assert kit_fingerprint(copy) != kit_fingerprint(kit_dir)

    def test_a_checkout_with_other_line_endings_is_the_same_kit(
        self, kit_dir: Path, tmp_path: Path
    ) -> None:
        """A Windows checkout and the host's copy (line endings normalised at install) agree."""
        copy = self._copy(kit_dir, tmp_path)
        for path in (copy / "policy.json", copy / "lia_ops" / "hook.py"):
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))

        assert kit_fingerprint(copy) == kit_fingerprint(kit_dir)

    def test_compiled_files_are_not_the_kit(self, kit_dir: Path, tmp_path: Path) -> None:
        """The installer compiles the kit: what the interpreter caches changes nothing."""
        copy = self._copy(kit_dir, tmp_path)
        cache = copy / "lia_ops" / "__pycache__"
        cache.mkdir()
        (cache / "hook.cpython-313.pyc").write_bytes(b"\x00")

        assert kit_fingerprint(copy) == kit_fingerprint(kit_dir)


def test_the_api_and_the_kit_speak_the_same_protocol() -> None:
    """LIA's API refuses a kit of another protocol: its constant IS the kit's."""
    from src.core.constants import DEVOPS_GATE_PROTOCOL

    assert DEVOPS_GATE_PROTOCOL == PROTOCOL


def test_every_rule_of_the_kit_has_its_reason_in_every_language_and_no_other() -> None:
    """A person reads why a command was refused in their language (``REFUSAL_REASONS``).
    The rules are the kit's: its hard rules and the four its verdict names. A rule left
    out would be shown in English to whoever asked in another language; a reason left
    behind by a removed rule is a sentence nobody reads."""
    from lia_ops import stream
    from lia_ops.policy import load_policy

    from src.core.i18n import SUPPORTED_LANGUAGES
    from src.core.i18n_devops import REFUSAL_REASONS

    rules = {rule.id for rule in load_policy().hard} | {
        stream.RULE_CLI_REFUSED,
        stream.RULE_UNCHECKED,
        stream.RULE_NOT_ONE_LINE,
        stream.RULE_TOO_LONG,
    }

    assert set(REFUSAL_REASONS) == set(SUPPORTED_LANGUAGES)
    for language, reasons in REFUSAL_REASONS.items():
        assert set(reasons) == rules, f"{language}: {sorted(set(reasons) ^ rules)}"
        assert all(reason.strip() for reason in reasons.values()), language


def _refusal_codes_of_the_gate(kit_dir: Path) -> set[str]:
    """Every code the kit's gate refuses with: the literals its source raises or emits."""
    tree = ast.parse((kit_dir / "lia_ops" / "gate.py").read_text(encoding="utf-8"))
    codes: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_Refusal":
            codes |= {
                leaf.value
                for leaf in ast.walk(node.args[0])
                if isinstance(leaf, ast.Constant) and isinstance(leaf.value, str)
            }
        if isinstance(node, ast.Dict):
            pairs = {
                key.value: value.value
                for key, value in zip(node.keys, node.values, strict=True)
                if isinstance(key, ast.Constant) and isinstance(value, ast.Constant)
            }
            if pairs.get("t") == "error" and isinstance(pairs.get("code"), str):
                codes.add(pairs["code"])
    return codes


def test_every_failure_code_has_its_sentence_in_every_language(kit_dir: Path) -> None:
    """A run that failed says why in the person's language (``FAILURE_REASONS``).

    The codes are stated in four places — the kit's verdict, the kit's gate, the
    API's gate client and the API's own services — and a code left out of the
    table would be read as « the task failed (code) ». ``run_exists`` and
    ``bad_request`` are the two the API never shows: the first is a start that
    already succeeded, the second a verb line the API does not write.
    """
    from lia_ops import gate, request, runner, stream

    from src.core.constants import DEVOPS_ABANDONED_CODE
    from src.core.i18n import SUPPORTED_LANGUAGES
    from src.core.i18n_devops import FAILURE_REASONS
    from src.domains.devops import admin_service, servers, service, verdict
    from src.infrastructure.devops import gate as gate_client

    stated = (
        {
            stream.ERROR_AUTH,
            stream.ERROR_CLI,
            stream.ERROR_POLICY_INACTIVE,
            stream.ERROR_PROVIDER,
            stream.ERROR_RATE_LIMITED,
            stream.ERROR_TIMEOUT,
            runner.ERROR_LAUNCH,
            gate.ERROR_INTERRUPTED,
            gate.CODE_CLI_ERROR,
            gate.CODE_CLI_UNUSABLE,
            request.CODE_INVALID,
            request.CODE_PROTOCOL,
        }
        | (_refusal_codes_of_the_gate(kit_dir) - {"run_exists", "bad_request"})
        | {value for name, value in vars(gate_client).items() if name.startswith("CODE_")}
        | {service.NO_CREDENTIAL, service.SELFTEST_FAILED, verdict.ERROR_PROTOCOL}
        | {
            admin_service.PROTOCOL_MISMATCH,
            admin_service.BUSY,
            admin_service.CLI_ERROR,
            admin_service.CLI_UNUSABLE,
        }
        | {servers.CODE_NO_SERVER, servers.CODE_UNKNOWN_SERVER, servers.CODE_SERVERS_INVALID}
        | {DEVOPS_ABANDONED_CODE}
    )

    assert {"busy", "cli_missing", "selftest_required", "unknown_run", "gate_failed"} <= stated
    assert set(FAILURE_REASONS) == set(SUPPORTED_LANGUAGES)
    for language, reasons in FAILURE_REASONS.items():
        assert set(reasons) == stated | {
            "fallback"
        }, f"{language}: {sorted(set(reasons) ^ (stated | {'fallback'}))}"
        assert all(reason.strip() for reason in reasons.values()), language
        assert "{code}" in reasons["fallback"], language


def test_the_api_tells_a_command_to_write_again_by_the_kits_own_two_rules() -> None:
    """A refused command the kit names « not one line » or « too long » can be proposed again
    in another form; every other refusal is final. The API reads that from the rule's id."""
    from lia_ops import stream

    from src.domains.devops.verdict import REWRITE_RULES

    assert REWRITE_RULES == {stream.RULE_NOT_ONE_LINE, stream.RULE_TOO_LONG}


def test_what_the_api_lets_a_person_confirm_the_kit_accepts() -> None:
    """A confirmation the kit then refused would be a card that can never run.

    The API states its own bounds to the model (ADR-184) and the kit enforces
    its own, whatever the API checked: each of the API's must fit the kit's.
    """
    from src.core.constants import (
        DEVOPS_ACT_COMMANDS_MAX,
        DEVOPS_COMMAND_MAX_CHARS,
        DEVOPS_RUN_TIMEOUT_MAX_SECONDS,
        DEVOPS_RUN_TIMEOUT_MIN_SECONDS,
        DEVOPS_TASK_MAX_CHARS,
    )
    from src.domains.agents.devops.prompts import act_prompt, inspect_prompt

    assert DEVOPS_ACT_COMMANDS_MAX <= LIMITS["approved_max"]
    assert DEVOPS_COMMAND_MAX_CHARS <= LIMITS["command_max_chars"]
    assert LIMITS["timeout_min_seconds"] <= DEVOPS_RUN_TIMEOUT_MIN_SECONDS
    assert DEVOPS_RUN_TIMEOUT_MAX_SECONDS <= LIMITS["timeout_max_seconds"]
    longest_task = "x" * DEVOPS_TASK_MAX_CHARS
    longest_commands = ["x" * DEVOPS_COMMAND_MAX_CHARS] * DEVOPS_ACT_COMMANDS_MAX
    assert len(inspect_prompt(longest_task, "zh-CN")) <= LIMITS["prompt_max_chars"]
    assert len(act_prompt(longest_commands, longest_task, "zh-CN")) <= LIMITS["prompt_max_chars"]


def test_a_credential_an_administrator_may_set_is_one_the_kit_carries() -> None:
    """A credential the kit refused at a run would be a screen that accepted what can
    never work: the API's contract IS the kit's, character class and both lengths."""
    from lia_ops import request

    from src.core.constants import (
        DEVOPS_CREDENTIAL_MAX_CHARS,
        DEVOPS_CREDENTIAL_MIN_CHARS,
        DEVOPS_CREDENTIAL_PATTERN,
    )

    assert request._CREDENTIAL.pattern == (
        f"{DEVOPS_CREDENTIAL_PATTERN.removesuffix('+')}"
        f"{{{DEVOPS_CREDENTIAL_MIN_CHARS},{DEVOPS_CREDENTIAL_MAX_CHARS}}}"
    )


def test_a_cli_version_an_administrator_may_ask_for_is_one_the_kit_accepts() -> None:
    """The version becomes one argument of the CLI on the host: the API's contract IS
    the kit's, so nothing the screen sends is refused there — or worse, read as an
    option."""
    from lia_ops import gate

    from src.core.constants import DEVOPS_CLI_VERSION_PATTERN

    assert gate._VERSION.pattern == DEVOPS_CLI_VERSION_PATTERN


def test_every_rule_the_self_test_measures_is_worded_on_the_administration_screen(
    kit_dir: Path,
) -> None:
    """A failed self-test lists what did not hold. A check the kit adds and the screen
    does not word would be shown as its raw name; one the screen kept after the kit
    dropped it is a sentence nobody reads. The reference locale is held equal to the
    kit's own checks (the five other languages follow by key parity)."""
    import json

    from lia_ops import selftest

    measured = set(selftest.evaluate({})["checks"])
    locale = kit_dir.parents[2] / "apps" / "web" / "locales" / "en" / "translation.json"
    worded = json.loads(locale.read_text(encoding="utf-8"))["settings"]["admin"]["operations"]

    assert len(measured) == 5
    assert set(worded["hosts"]["checks"]) == measured


def test_a_reader_role_the_kit_names_is_one_a_migration_creates(kit_dir: Path) -> None:
    """R64: the kit reads a ``psql`` session as a role it names; a role nobody created
    would leave every database read waiting for an approval. The migration states the
    role it creates; the policy names it."""
    from lia_ops.policy import load_policy

    roles = load_policy(kit_dir / "policy.json").sql_reader_roles
    versions = kit_dir.parents[2] / "apps" / "api" / "alembic" / "versions"
    sources = [path.read_text(encoding="utf-8") for path in versions.glob("*.py")]

    def created(role: str) -> bool:
        return any(
            f'_ROLE = "{role}"' in source and "CREATE ROLE {_ROLE} LOGIN" in source
            for source in sources
        )

    assert roles, "the kit names no reader role"
    assert all(created(role) for role in roles), roles
    assert not created("nobody_reads_here")
