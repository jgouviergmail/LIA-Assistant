"""Guard for the architecture plan (``scripts/audit/architecture_plan.py``).

The plan is worth keeping only if it cannot lie: a diagram naming a file the tree
no longer holds, a brick nobody draws, a package or a zone of the repository no
sub-architecture claims must each stop the generation, by name. These tests pin
that contract on a synthetic plan (so every rule is proven to BITE), the readers
on source text written as the repository writes it, and the whole measure on a
miniature repository small enough to count by hand.

The real plan is deliberately NOT checked here: its counts move with every file
added, so it is regenerated at a release (``task docs:architecture``), not gated
on every commit.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests._repo_paths import repo_root_or_skip

REPO_ROOT = repo_root_or_skip()
AUDIT_DIR = REPO_ROOT / "scripts" / "audit"

pytestmark = pytest.mark.unit


def _load(name: str) -> ModuleType:
    # The scripts import their siblings by name, as they do when run from
    # scripts/audit/: out of tree, that directory joins the path first.
    if str(AUDIT_DIR) not in sys.path:
        sys.path.insert(0, str(AUDIT_DIR))
    spec = importlib.util.spec_from_file_location(name, AUDIT_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# In the order they import one another.
readers = _load("architecture_readers")
code_tool = _load("architecture_code")
measure = _load("architecture_measure")
page_tool = _load("architecture_page")
plan_tool = _load("architecture_plan")

CACHE = "apps/api/src/infrastructure/cache"


def _measured() -> Any:
    maps = {
        "layers": [
            {
                "id": "l.a",
                "icon": "cpu",
                "tone": "blue",
                "name": "Couche",
                "summary": "Une.",
            }
        ],
        "bricks": [
            {
                "id": "t.one",
                "layer": "l.a",
                "icon": "cpu",
                "name": "Cache",
                "role": "Retenir.",
                "stack": ["Redis"],
                "paths": [CACHE],
                "gone": [],
                "domains": ["alpha"],
                "infra": ["cache"],
                "deps": [],
            }
        ],
        "flows": [],
        "groups": [
            {
                "id": "g.a",
                "icon": "brain",
                "tone": "blue",
                "name": "Famille",
                "summary": "Une.",
            }
        ],
        "fbricks": [
            {
                "id": "f.one",
                "group": "g.a",
                "icon": "brain",
                "name": "Un",
                "role": "Le rôle.",
                "goal": "",
                "domains": ["alpha"],
                "surfaces": [],
                "deps": [],
            }
        ],
        "fflows": [],
        "themes": [{"id": "platform", "icon": "rocket", "tone": "slate", "name": "Plateforme"}],
        "adrs": [
            {
                "n": 1,
                "date": "2026-01-02",
                "theme": "platform",
                "title": "Un titre",
                "sum": "Un résumé.",
                "t": ["t.one"],
                "f": ["f.one"],
                "file": "docs/architecture/ADR-001-First.md",
            }
        ],
        "version": "1.0.0",
        "releaseDate": "2026-01-03",
        "adrFiles": 1,
        "declaredDomains": 1,
        "declaredInfra": 1,
        "repo": "https://example.test/",
    }
    return measure.Measured(
        maps=maps,
        domains=[{"n": "alpha", "files": 3, "tables": 1, "routes": 2}],
        infra=[{"n": "cache", "p": CACHE, "doc": "Keeps.", "files": 1}],
        packages=[{"n": "nodes", "files": 4}],
        core=[
            {
                "n": "constants",
                "p": "apps/api/src/core/constants.py",
                "doc": "Defaults.",
            }
        ],
        tables=[
            {
                "n": "users",
                "d": "alpha",
                "f": "apps/api/src/domains/alpha/models.py",
                "fk": [],
            }
        ],
        services=[],
        jobs=[],
        zones={"apps/api/src": 10, "docs": 2},
        tables_by_key={
            "jobs": {"chips": ["sweep"]},
            "steps": {"rows": [["1", "boot"]], "mono": [1]},
        },
        counts={"domains": 1234, "adr": 1},
        problems=[],
    )


def _plan() -> dict[str, Any]:
    master = {
        "id": "architecture",
        "nav": "Architecture",
        "icon": "network",
        "title": "Architecture",
        "lede": "Tout le système.",
        "wide": True,
        "facts": [["domains", "domaines"]],
        "bricks": [],
        "tables": [],
        "diagrams": [
            {
                "caption": "Le tout.",
                "nodes": [
                    {
                        "id": "api",
                        "c": 0,
                        "r": 0,
                        "t": "API",
                        "icon": "server",
                        "brick": "t.one",
                    }
                ],
                "zones": [],
                "edges": [],
                "scenarios": [],
            }
        ],
        "rules": [],
    }
    focus = {
        "id": "serveur",
        "nav": "Serveur",
        "icon": "server",
        "title": "L'API : le socle",
        "lede": "Le serveur.",
        "facts": [],
        "bricks": ["t.one", "f.one"],
        "tables": [{"key": "jobs", "title": "Tâches", "note": "Lues dans le code."}],
        "diagrams": [
            {
                "caption": "Le cache.",
                "nodes": [
                    {
                        "id": "cache",
                        "c": 0,
                        "r": 0,
                        "t": "Cache",
                        "icon": "layers",
                        "brick": "t.one",
                        "bricks": ["f.one"],
                        "path": [CACHE],
                        "adr": [1],
                    },
                    {"id": "db", "c": 1, "r": 0, "t": "Base", "icon": "database"},
                ],
                "zones": [{"id": "store", "t": "Magasin", "nodes": ["cache"]}],
                "edges": [
                    {"a": "cache", "b": "db", "l": "lit"},
                    {"a": "z:store", "b": "db"},
                ],
                "scenarios": [
                    {
                        "id": "read",
                        "t": "Lire",
                        "nodes": ["cache", "db"],
                        "note": "Une lecture.",
                    }
                ],
            }
        ],
        "rules": [
            {
                "t": "Une règle",
                "d": "Dite.",
                "door": "cache.get",
                "file": f"{CACHE}/__init__.py",
                "adr": [1],
                "sym": ["get"],
            }
        ],
    }
    return {
        "master": "architecture",
        "overviews": [],
        "nav": [
            {
                "t": "Vues",
                "items": ["architecture", "serveur", "principes", "couverture"],
            }
        ],
        "aliases": {"plan-global": "architecture"},
        "layerPlan": {"l.a": "serveur"},
        "connectors": {"uses": "s'appuie sur"},
        "staticViews": [
            {
                "id": "couverture",
                "nav": "Couverture",
                "icon": "badge-check",
                "title": "Couverture",
                "lede": ".",
            }
        ],
        "doctrine": {
            "id": "principes",
            "nav": "Principes",
            "icon": "scale",
            "title": "Principes",
            "lede": "Les règles.",
            "principles": [{"t": "Un fait, une porte", "d": "Une fonction.", "adr": [1]}],
            "doors": [
                {
                    "area": "Serveur",
                    "s": "Le cache",
                    "door": "cache.get",
                    "file": f"{CACHE}/__init__.py",
                }
            ],
        },
        "claims": {
            "agentsPackages": {"nodes": "serveur"},
            "coreRules": [[".*", "serveur"]],
            "repoAreas": {"apps/api/src": "serveur", "docs": "=Documentation"},
            "domainPlan": {},
        },
        "chromeIcons": ["search"],
        "words": {
            "coreService": "socle",
            "tables": {"steps": ["Ordre", "Étape"]},
            "coverage": [{"id": line, "l": f"Ligne {line}"} for line in page_tool.COVERAGE_LINES],
        },
        "plans": [master, focus],
    }


def _findings(
    plan: dict[str, Any],
    measured: Any = None,
    gone: frozenset[str] = frozenset(),
    unknown: frozenset[str] = frozenset(),
) -> list[str]:
    findings: list[str] = plan_tool.check_plan(
        plan,
        measured or _measured(),
        exists=lambda path: path not in gone,
        has_symbol=lambda _file, symbol: symbol not in unknown,
    )
    return findings


def _focus(plan: dict[str, Any]) -> dict[str, Any]:
    focused: dict[str, Any] = plan["plans"][1]
    return focused


def _disk_tree(root: Path) -> Any:
    """Every file under a folder, as the tree of a repository that held them all."""
    files = [path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()]
    return readers.Tree(root, files)


def _named(findings: list[str], *words: str) -> bool:
    return any(all(word in finding for word in words) for finding in findings)


class TestADiagramNamesOnlyWhatExists:
    def test_a_consistent_plan_has_no_finding(self) -> None:
        assert _findings(_plan()) == []

    def test_an_arrow_to_a_box_nobody_drew_is_a_finding(self) -> None:
        plan = _plan()
        _focus(plan)["diagrams"][0]["edges"].append({"a": "cache", "b": "ghost"})
        assert _named(_findings(plan), "serveur", "ghost")

    def test_a_zone_holding_a_box_nobody_drew_is_a_finding(self) -> None:
        plan = _plan()
        _focus(plan)["diagrams"][0]["zones"][0]["nodes"].append("ghost")
        assert _named(_findings(plan), "Magasin", "ghost")

    def test_a_scenario_through_a_box_nobody_drew_is_a_finding(self) -> None:
        plan = _plan()
        _focus(plan)["diagrams"][0]["scenarios"][0]["nodes"].append("ghost")
        assert _named(_findings(plan), "read", "ghost")

    def test_two_boxes_under_one_name_are_a_finding(self) -> None:
        plan = _plan()
        nodes = _focus(plan)["diagrams"][0]["nodes"]
        nodes.append(copy.deepcopy(nodes[1]))
        assert _named(_findings(plan), "serveur", "db", "twice")

    def test_a_brick_the_maps_do_not_hold_is_a_finding(self) -> None:
        plan = _plan()
        _focus(plan)["diagrams"][0]["nodes"][1]["brick"] = "t.ghost"
        assert _named(_findings(plan), "t.ghost")

    def test_a_path_the_tree_no_longer_holds_is_a_finding(self) -> None:
        assert _named(_findings(_plan(), gone=frozenset({CACHE})), CACHE, "cache")

    def test_a_file_the_tree_no_longer_holds_is_a_finding(self) -> None:
        door = f"{CACHE}/__init__.py"
        findings = _findings(_plan(), gone=frozenset({door}))
        assert _named(findings, "serveur rule 1", door, "does not exist")
        assert _named(findings, "door 1", door, "does not exist")

    def test_a_brick_of_a_perimeter_the_maps_do_not_hold_is_a_finding(self) -> None:
        plan = _plan()
        _focus(plan)["bricks"].append("t.ghost")
        assert _named(_findings(plan), "serveur", "t.ghost", "perimeter")

    def test_a_symbol_its_file_does_not_hold_is_a_finding(self) -> None:
        assert _named(
            _findings(_plan(), unknown=frozenset({"get"})),
            "get",
            f"{CACHE}/__init__.py",
        )

    def test_a_symbol_without_its_file_is_a_finding(self) -> None:
        plan = _plan()
        del _focus(plan)["rules"][0]["file"]
        assert _named(_findings(plan), "get", "no file")

    def test_a_decision_that_does_not_exist_is_a_finding(self) -> None:
        plan = _plan()
        plan["doctrine"]["principles"][0]["adr"] = [99]
        assert _named(_findings(plan), "ADR-99")

    def test_a_table_nobody_generates_is_a_finding(self) -> None:
        plan = _plan()
        _focus(plan)["tables"][0]["key"] = "nope"
        assert _named(_findings(plan), "nope", "serveur")

    def test_a_count_nobody_measures_is_a_finding(self) -> None:
        plan = _plan()
        plan["plans"][0]["facts"] = [["unicorns", "licornes"]]
        assert _named(_findings(plan), "unicorns")


class TestAMalformedPlanIsRefusedByName:
    def test_a_box_without_its_column_is_named(self) -> None:
        plan = _plan()
        del _focus(plan)["diagrams"][0]["nodes"][1]["c"]
        assert _named(_findings(plan), "serveur#0", "box 2 (db)", "`c`")

    def test_a_box_without_an_id_is_named_by_its_position(self) -> None:
        plan = _plan()
        del _focus(plan)["diagrams"][0]["nodes"][1]["id"]
        assert _named(_findings(plan), "serveur#0", "box 2", "`id`")

    def test_an_arrow_without_an_end_is_named(self) -> None:
        plan = _plan()
        del _focus(plan)["diagrams"][0]["edges"][0]["b"]
        assert _named(_findings(plan), "serveur#0", "arrow 1", "`b`")

    @pytest.mark.parametrize(
        ("where", "key", "named"),
        [
            (lambda plan: _focus(plan), "title", ("serveur", "`title`")),
            (lambda plan: _focus(plan)["diagrams"][0], "edges", ("serveur#0", "`edges`")),
            (lambda plan: _focus(plan)["diagrams"][0]["zones"][0], "nodes", ("zone 1", "`nodes`")),
            (lambda plan: _focus(plan)["diagrams"][0]["scenarios"][0], "t", ("scenario 1", "`t`")),
            (lambda plan: _focus(plan)["rules"][0], "d", ("serveur", "rule 1", "`d`")),
            (lambda plan: _focus(plan)["tables"][0], "title", ("serveur", "table 1", "`title`")),
            (lambda plan: plan["doctrine"], "lede", ("doctrine", "`lede`")),
            (lambda plan: plan["doctrine"]["doors"][0], "door", ("door 1", "`door`")),
            (lambda plan: plan["doctrine"]["principles"][0], "d", ("principle 1", "`d`")),
            (lambda plan: plan["staticViews"][0], "icon", ("view 1 (couverture)", "`icon`")),
            (lambda plan: plan["nav"][0], "items", ("navigation", "group 1", "`items`")),
            (lambda plan: plan["claims"], "repoAreas", ("claims", "`repoAreas`")),
            (lambda plan: plan["words"], "coreService", ("words", "`coreService`")),
            (lambda plan: plan["words"]["coverage"][0], "l", ("coverage line 1", "`l`")),
            (lambda plan: plan, "master", ("plan.json", "`master`")),
        ],
        ids=[
            "a plan's title",
            "a diagram's arrows",
            "a zone's boxes",
            "a scenario's title",
            "a rule's sentence",
            "a table's title",
            "the doctrine's lede",
            "a door's name",
            "a principle's sentence",
            "a view's icon",
            "a navigation group's items",
            "the claims on the repository",
            "the word for a core service",
            "a coverage line's sentence",
            "the global diagram",
        ],
    )
    def test_whatever_the_page_draws_from_is_required(
        self, where: Any, key: str, named: tuple[str, ...]
    ) -> None:
        plan = _plan()
        del where(plan)[key]
        assert _named(_findings(plan), "lacks", *named)

    def test_what_is_not_an_object_is_named(self) -> None:
        plan = _plan()
        _focus(plan)["diagrams"][0]["nodes"][1] = "db"
        assert _named(_findings(plan), "serveur#0", "box 2", "not an object")

    def test_a_core_rule_is_a_pattern_that_compiles_and_its_plan(self) -> None:
        plan = _plan()
        plan["claims"]["coreRules"] = [["^only_a_pattern"], ["(unclosed", "serveur"]]
        findings = _findings(plan)
        assert _named(findings, "core rule 1", "a pattern and its plan")
        assert _named(findings, "core rule 2", "not a pattern")

    def test_a_fact_is_a_value_and_its_label(self) -> None:
        plan = _plan()
        plan["plans"][0]["facts"] = [["domains"]]
        assert _named(_findings(plan), "architecture", "fact 1", "label")

    def test_a_malformed_plan_is_measured_no_further(self) -> None:
        # Every other rule reads the keys the shape guarantees: none may crash on their absence.
        plan = _plan()
        del _focus(plan)["diagrams"][0]["nodes"][1]["id"]
        del plan["claims"]["coreRules"]
        findings = _findings(plan)
        assert len(findings) == 2 and all("lacks" in finding for finding in findings)

    def test_a_file_that_is_not_json_is_named(self, tmp_path: Path) -> None:
        (tmp_path / "plans").mkdir()
        (tmp_path / "plan.json").write_text('{"plans": ["serveur"]}', encoding="utf-8")
        (tmp_path / "plans" / "serveur.json").write_text('{"id": "serveur",}', encoding="utf-8")
        with pytest.raises(ValueError, match=r"serveur\.json is not valid JSON"):
            plan_tool.load_plan(tmp_path)

    def test_a_sub_architecture_whose_file_is_missing_is_named(self, tmp_path: Path) -> None:
        (tmp_path / "plan.json").write_text('{"plans": ["absent"]}', encoding="utf-8")
        with pytest.raises(ValueError, match=r"absent\.json"):
            plan_tool.load_plan(tmp_path)

    def test_a_file_under_another_id_is_named(self, tmp_path: Path) -> None:
        (tmp_path / "plans").mkdir()
        (tmp_path / "plan.json").write_text('{"plans": ["serveur"]}', encoding="utf-8")
        (tmp_path / "plans" / "serveur.json").write_text('{"id": "other"}', encoding="utf-8")
        with pytest.raises(ValueError, match=r"serveur\.json carries the id 'other'"):
            plan_tool.load_plan(tmp_path)

    def test_a_plan_json_without_its_list_is_named(self, tmp_path: Path) -> None:
        (tmp_path / "plan.json").write_text('{"master": "serveur"}', encoding="utf-8")
        with pytest.raises(ValueError, match=r"plan\.json lacks `plans`"):
            plan_tool.load_plan(tmp_path)

    def test_the_command_says_a_plan_it_cannot_read_and_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        plan_dir = tmp_path / plan_tool.PLAN_DIR
        (plan_dir / "plans").mkdir(parents=True)
        (plan_dir / "plan.json").write_text('{"plans": ["serveur"]}', encoding="utf-8")
        (plan_dir / "plans" / "serveur.json").write_text("not json", encoding="utf-8")
        (tmp_path / plan_tool.OUTPUT).parent.mkdir(parents=True)
        monkeypatch.setattr(plan_tool, "measure", lambda _root: _measured())
        assert plan_tool.main([str(tmp_path)]) == 1
        assert "serveur.json is not valid JSON" in capsys.readouterr().out
        assert not (tmp_path / plan_tool.OUTPUT).exists()


class TestTheWordsOfThePageAreInThePlan:
    @staticmethod
    def _with_steps() -> dict[str, Any]:
        plan = _plan()
        _focus(plan)["tables"].append({"key": "steps", "title": "Étapes"})
        return plan

    def test_a_table_of_rows_shown_with_its_titles_has_no_finding(self) -> None:
        assert _findings(self._with_steps()) == []

    def test_a_table_of_rows_without_its_column_titles_is_a_finding(self) -> None:
        plan = self._with_steps()
        del plan["words"]["tables"]["steps"]
        assert _named(_findings(plan), "serveur", "steps", "column titles")

    def test_column_titles_that_do_not_fit_the_rows_are_a_finding(self) -> None:
        plan = self._with_steps()
        plan["words"]["tables"]["steps"] = ["Ordre"]
        assert _named(_findings(plan), "steps", "1 column title", "2")

    def test_a_coverage_line_nobody_words_is_a_finding(self) -> None:
        plan = _plan()
        dropped = plan["words"]["coverage"].pop()["id"]
        assert _named(_findings(plan), "coverage", dropped, "no sentence")

    def test_a_coverage_line_nobody_computes_is_a_finding(self) -> None:
        plan = _plan()
        plan["words"]["coverage"].append({"id": "unicorns", "l": "Licornes"})
        assert _named(_findings(plan), "coverage", "unicorns", "computes")

    def test_a_coverage_sentence_naming_no_count_is_a_finding(self) -> None:
        plan = _plan()
        plan["words"]["coverage"][0]["l"] = "Les {unicorns} briques"
        assert _named(_findings(plan), "coverage", "unicorns", "no count")

    def test_a_coverage_line_worded_twice_is_a_finding(self) -> None:
        plan = _plan()
        twice = plan["words"]["coverage"][0]
        plan["words"]["coverage"].append(dict(twice))
        assert _named(_findings(plan), "coverage", twice["id"], "two sentences")

    @pytest.mark.parametrize(
        ("sentence", "said"),
        [
            ("Les {domains briques", "brace"),
            ("Les } briques", "brace"),
            ("Les {} briques", "no count"),
            ("Les {domains:>9} briques", "as it was measured"),
            ("Les {domains!r} briques", "as it was measured"),
        ],
        ids=["never closed", "never opened", "unnamed", "formatted", "converted"],
    )
    def test_a_coverage_sentence_the_page_could_not_write_is_a_finding(
        self, sentence: str, said: str
    ) -> None:
        plan = _plan()
        line = plan["words"]["coverage"][0]
        line["l"] = sentence
        assert _named(_findings(plan), "coverage", line["id"], said)


class TestTheCommandWritesAllOrNothing:
    @staticmethod
    def _repository(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan: dict[str, Any], stale_icon: bool
    ) -> Path:
        """A tree holding what the synthetic plan cites, its templates and its icons."""
        measured = _measured()
        plan_dir = tmp_path / plan_tool.PLAN_DIR
        plan_dir.mkdir(parents=True)
        TestThePageIsOneFile._templates(plan_dir)
        held = {
            name: [["path", {"d": "M4 4h16v16H4z"}]]
            for name in page_tool.icon_names(plan, measured)
        }
        if stale_icon:
            held["no-longer-drawn"] = [["path", {"d": "M0 0h1"}]]
        (plan_dir / "icons.json").write_text(json.dumps(held), encoding="utf-8")
        (tmp_path / plan_tool.OUTPUT).parent.mkdir(parents=True)
        (tmp_path / CACHE).mkdir(parents=True)
        (tmp_path / CACHE / "__init__.py").write_text("def get():\n    pass\n", encoding="utf-8")
        monkeypatch.setattr(plan_tool, "load_plan", lambda _directory: plan)
        monkeypatch.setattr(plan_tool, "measure", lambda _tree: measured)
        monkeypatch.setattr(
            readers.Tree, "of_repository", classmethod(lambda _cls, root: _disk_tree(root))
        )
        return tmp_path

    @staticmethod
    def _icons(root: Path) -> set[str]:
        held = json.loads((root / plan_tool.PLAN_DIR / "icons.json").read_text(encoding="utf-8"))
        return set(held)

    def test_a_true_plan_writes_the_page_and_drops_the_icon_nothing_draws(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self._repository(tmp_path, monkeypatch, _plan(), stale_icon=True)
        assert plan_tool.main([str(root)]) == 0
        assert "window.ready = true;" in (root / plan_tool.OUTPUT).read_text(encoding="utf-8")
        assert "no-longer-drawn" not in self._icons(root)
        assert "written" in capsys.readouterr().out

    def test_a_check_writes_nothing_and_says_the_icons_are_stale(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self._repository(tmp_path, monkeypatch, _plan(), stale_icon=True)
        assert plan_tool.main([str(root), "--check"]) == 1
        assert not (root / plan_tool.OUTPUT).exists()
        assert "no-longer-drawn" in self._icons(root)
        assert "icons.json" in capsys.readouterr().out

    def test_a_check_of_a_true_plan_passes_and_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self._repository(tmp_path, monkeypatch, _plan(), stale_icon=False)
        assert plan_tool.main([str(root), "--check"]) == 0
        assert not (root / plan_tool.OUTPUT).exists()
        assert "consistent" in capsys.readouterr().out

    def test_a_finding_leaves_the_tree_as_it_was(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        plan = _plan()
        _focus(plan)["diagrams"][0]["edges"].append({"a": "cache", "b": "ghost"})
        root = self._repository(tmp_path, monkeypatch, plan, stale_icon=True)
        assert plan_tool.main([str(root)]) == 1
        assert not (root / plan_tool.OUTPUT).exists()
        # Not even the icons: a finding writes nothing.
        assert "no-longer-drawn" in self._icons(root)
        assert "ghost" in capsys.readouterr().out

    def test_the_page_may_be_written_outside_the_repository(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self._repository(tmp_path / "repo", monkeypatch, _plan(), stale_icon=False)
        elsewhere = tmp_path / "elsewhere.html"
        assert plan_tool.main([str(root), "--out", str(elsewhere)]) == 0
        assert elsewhere.exists() and not (root / plan_tool.OUTPUT).exists()
        assert "elsewhere.html" in capsys.readouterr().out

    def test_a_repository_git_cannot_list_is_said_and_nothing_is_written(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self._repository(tmp_path, monkeypatch, _plan(), stale_icon=False)

        def unlisted(_cls: object, _root: Path) -> Any:
            raise readers.Unreadable("git did not list the files: not a repository")

        monkeypatch.setattr(readers.Tree, "of_repository", classmethod(unlisted))
        assert plan_tool.main([str(root)]) == 1
        assert not (root / plan_tool.OUTPUT).exists()
        assert "not a repository" in capsys.readouterr().out

    def test_icons_that_are_not_json_are_named_and_nothing_is_written(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self._repository(tmp_path, monkeypatch, _plan(), stale_icon=False)
        (root / plan_tool.PLAN_DIR / "icons.json").write_text("{half", encoding="utf-8")
        assert plan_tool.main([str(root)]) == 1
        assert not (root / plan_tool.OUTPUT).exists()
        assert "icons.json is not valid JSON" in capsys.readouterr().out

    def test_a_missing_template_is_named_and_nothing_is_written(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self._repository(tmp_path, monkeypatch, _plan(), stale_icon=True)
        (root / plan_tool.PLAN_DIR / "plan.css").unlink()
        assert plan_tool.main([str(root)]) == 1
        assert not (root / plan_tool.OUTPUT).exists()
        # Not even the icons: the page is built before anything is written.
        assert "no-longer-drawn" in self._icons(root)
        assert "plan.css" in capsys.readouterr().out

    def test_a_source_the_measurement_reads_and_no_longer_finds_is_named(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self._repository(tmp_path, monkeypatch, _plan(), stale_icon=False)

        def gone(tree: Any) -> Any:
            return tree.text("apps/api/src/moved_away.py")

        monkeypatch.setattr(plan_tool, "measure", gone)
        assert plan_tool.main([str(root)]) == 1
        assert not (root / plan_tool.OUTPUT).exists()
        assert "moved_away.py" in capsys.readouterr().out


class TestASymbolIsLookedForAsItIsWritten:
    @staticmethod
    def _tree(tmp_path: Path) -> Any:
        package = tmp_path / "pkg"
        (package / "__tests__").mkdir(parents=True)
        (package / "oauth.py").write_text("def refresh_token():\n    pass\n", encoding="utf-8")
        (package / "notes.txt").write_text("fresh_only_here\n", encoding="utf-8")
        (package / "__tests__" / "oauth.test.ts").write_text("only_in_a_test()\n", encoding="utf-8")
        return _disk_tree(tmp_path)

    def test_a_whole_identifier_in_its_own_case(self, tmp_path: Path) -> None:
        tree = self._tree(tmp_path)
        assert plan_tool.has_symbol(tree, "pkg/oauth.py", "refresh_token")
        assert not plan_tool.has_symbol(tree, "pkg/oauth.py", "Refresh_Token")
        assert not plan_tool.has_symbol(tree, "pkg/oauth.py", "refresh")

    def test_a_folder_is_searched_through_its_sources_never_its_tests(self, tmp_path: Path) -> None:
        tree = self._tree(tmp_path)
        assert plan_tool.has_symbol(tree, "pkg", "refresh_token")
        assert not plan_tool.has_symbol(tree, "pkg", "fresh_only_here")
        assert not plan_tool.has_symbol(tree, "pkg", "only_in_a_test")
        assert not plan_tool.has_symbol(tree, "absent", "refresh_token")


class TestEveryViewIsReachable:
    def test_navigation_to_a_view_that_does_not_exist_is_a_finding(self) -> None:
        plan = _plan()
        plan["nav"][0]["items"].append("nowhere")
        assert _named(_findings(plan), "nowhere")

    def test_a_view_absent_from_the_navigation_is_a_finding(self) -> None:
        plan = _plan()
        plan["nav"][0]["items"].remove("serveur")
        assert _named(_findings(plan), "serveur", "navigation")

    def test_an_old_link_to_a_view_that_does_not_exist_is_a_finding(self) -> None:
        plan = _plan()
        plan["aliases"]["vieux"] = "nowhere"
        assert _named(_findings(plan), "vieux", "nowhere")

    def test_a_layer_sending_to_a_plan_that_does_not_exist_is_a_finding(self) -> None:
        plan = _plan()
        plan["layerPlan"]["l.a"] = "nowhere"
        assert _named(_findings(plan), "l.a", "nowhere")

    def test_a_global_diagram_that_is_no_plan_is_a_finding(self) -> None:
        plan = _plan()
        plan["master"] = "nowhere"
        assert _named(_findings(plan), "global diagram", "nowhere")


class TestNothingIsLeftUnclaimed:
    def test_a_package_of_the_agents_domain_nobody_claims_is_a_hole(self) -> None:
        measured = _measured()
        measured.packages.append({"n": "tools", "files": 9})
        assert _named(_findings(_plan(), measured), "HOLE", "tools")

    def test_a_claim_on_a_package_that_is_gone_is_a_finding(self) -> None:
        plan = _plan()
        plan["claims"]["agentsPackages"]["graphs"] = "serveur"
        assert _named(_findings(plan), "graphs", "gone")

    def test_a_core_entry_no_rule_claims_is_a_hole(self) -> None:
        plan = _plan()
        plan["claims"]["coreRules"] = [["^i18n", "serveur"]]
        assert _named(_findings(plan), "HOLE", "constants")

    def test_a_zone_nobody_claims_is_a_hole(self) -> None:
        measured = _measured()
        measured.zones["tools/motion"] = 7
        assert _named(_findings(_plan(), measured), "HOLE", "tools/motion")

    def test_a_zone_is_claimed_by_the_closest_area_that_names_it(self) -> None:
        plan = _plan()
        plan["claims"]["repoAreas"]["apps/api"] = "=Outillage"
        built = page_tool.build(plan, _measured(), {})
        assert [(a["p"], a.get("plan"), a.get("note")) for a in built["data"]["areas"]] == [
            ("apps/api/src", "serveur", None),
            ("docs", None, "Documentation"),
        ]

    def test_a_claim_sending_to_a_plan_that_does_not_exist_is_a_finding(self) -> None:
        plan = _plan()
        plan["claims"]["repoAreas"]["docs"] = "nowhere"
        assert _named(_findings(plan), "nowhere")

    def test_a_technical_brick_no_sub_architecture_draws_is_a_hole(self) -> None:
        plan = _plan()
        del _focus(plan)["diagrams"][0]["nodes"][0]["brick"]
        assert _named(_findings(plan), "HOLE", "t.one", "sub-architecture")

    def test_a_technical_brick_absent_from_the_global_diagram_is_a_hole(self) -> None:
        plan = _plan()
        del plan["plans"][0]["diagrams"][0]["nodes"][0]["brick"]
        assert _named(_findings(plan), "HOLE", "t.one", "global")

    def test_a_functional_brick_no_sub_architecture_draws_is_a_hole(self) -> None:
        plan = _plan()
        del _focus(plan)["diagrams"][0]["nodes"][0]["bricks"]
        assert _named(_findings(plan), "HOLE", "f.one")

    def test_the_global_diagram_does_not_count_as_a_sub_architecture(self) -> None:
        plan = _plan()
        del _focus(plan)["diagrams"][0]["nodes"][0]["brick"]
        plan["plans"][0]["diagrams"][0]["nodes"][0]["bricks"] = ["f.one"]
        assert _named(_findings(plan), "HOLE", "t.one", "sub-architecture")

    def test_a_backend_domain_no_sub_architecture_covers_is_a_hole(self) -> None:
        measured = _measured()
        measured.domains.append({"n": "beta", "files": 1, "tables": 0, "routes": 0})
        assert _named(_findings(_plan(), measured), "HOLE", "beta")

    def test_an_infrastructure_module_no_sub_architecture_covers_is_a_hole(
        self,
    ) -> None:
        measured = _measured()
        measured.infra.append(
            {
                "n": "fresh",
                "p": "apps/api/src/infrastructure/fresh.py",
                "doc": "",
                "files": 1,
            }
        )
        assert _named(_findings(_plan(), measured), "HOLE", "fresh")

    def test_a_functional_brick_in_no_perimeter_is_a_hole(self) -> None:
        plan = _plan()
        _focus(plan)["bricks"].remove("f.one")
        assert _named(_findings(plan), "HOLE", "f.one", "perimeter")

    def test_a_claim_on_an_area_the_tree_does_not_hold_is_a_finding(self) -> None:
        assert _named(_findings(_plan(), gone=frozenset({"docs"})), "area", "docs")

    def test_a_domain_no_brick_claims_is_covered_by_the_plan_that_declares_it(self) -> None:
        measured = _measured()
        measured.domains.append({"n": "shared", "files": 2, "tables": 0, "routes": 0})
        plan = _plan()
        assert _named(_findings(plan, measured), "HOLE", "shared")
        plan["claims"]["domainPlan"] = {"shared": "serveur"}
        assert not _named(_findings(plan, measured), "shared")
        assert page_tool.build(plan, measured, {})["data"]["domains"][1]["plans"] == ["serveur"]

    def test_what_the_tree_could_not_tell_is_a_finding(self) -> None:
        measured = _measured()
        measured.problems.append("model slots: loop not read at line 12")
        assert "model slots: loop not read at line 12" in _findings(_plan(), measured)


class TestThePageSaysWhatWasMeasured:
    def test_authored_text_takes_french_typography(self) -> None:
        built = page_tool.build(_plan(), _measured(), {})
        assert built["plans"]["plans"][1]["title"] == "L\u2019API\u00a0: le socle"

    def test_the_prose_of_the_maps_takes_it_too_and_their_identifiers_do_not(
        self,
    ) -> None:
        measured = _measured()
        measured.maps["bricks"][0]["role"] = "Retenir l'état : vite."
        measured.maps["adrs"][0]["title"] = "L'outil d'abord"
        brick = page_tool.build(_plan(), measured, {})["data"]["bricks"][0]
        assert brick["role"] == "Retenir l\u2019état\u00a0: vite."
        assert (brick["id"], brick["paths"], brick["domains"]) == (
            "t.one",
            [CACHE],
            ["alpha"],
        )
        assert (
            page_tool.build(_plan(), measured, {})["data"]["adrs"][0]["title"]
            == "L\u2019outil d\u2019abord"
        )
        # The maps stay as they were read: the page writes its typography, it changes no source.
        assert measured.maps["bricks"][0]["role"] == "Retenir l'état : vite."

    def test_the_title_and_the_description_of_the_page_take_it_too(self) -> None:
        plan = _plan()
        plan["page"] = {
            "title": "Plan d'architecture",
            "description": "Une page : un plan.",
        }
        assert page_tool.build(plan, _measured(), {})["page"] == {
            "title": "Plan d\u2019architecture",
            "description": "Une page\u00a0: un plan.",
        }

    def test_a_fact_shows_the_measured_count(self) -> None:
        built = page_tool.build(_plan(), _measured(), {})
        assert built["plans"]["plans"][0]["facts"] == [{"v": "1\u202f234", "l": "domaines"}]

    def test_a_generated_table_comes_with_its_rows_and_their_count(self) -> None:
        built = page_tool.build(_plan(), _measured(), {})
        assert built["plans"]["plans"][1]["tables"] == [
            {
                "title": "Tâches",
                "note": "Lues dans le code.",
                "chips": ["sweep"],
                "count": 1,
            }
        ]

    def test_a_table_of_rows_takes_its_column_titles_from_the_plan(self) -> None:
        plan = _plan()
        plan["words"]["tables"]["steps"] = ["Ordre", "Ce qu'elle fait"]
        _focus(plan)["tables"].append({"key": "steps", "title": "Étapes"})
        table = page_tool.build(plan, _measured(), {})["plans"]["plans"][1]["tables"][1]
        assert table == {
            "title": "Étapes",
            "note": "",
            # A title is typed plainly, and leaves in French typography.
            "cols": ["Ordre", "Ce qu\u2019elle fait"],
            "rows": [["1", "boot"]],
            "mono": [1],
            "count": 1,
        }

    def test_a_core_service_is_named_in_the_words_of_the_plan(self) -> None:
        measured = _measured()
        measured.tables_by_key["services"] = {
            "rows": [["api", "img", "", ""], ["grafana", "img", "observability", "3000"]],
            "mono": [0],
            "core": 2,
        }
        plan = _plan()
        plan["words"]["tables"]["services"] = ["Service", "Image", "Profil", "Ports"]
        _focus(plan)["tables"].append({"key": "services", "title": "Services"})
        rows = page_tool.build(plan, measured, {})["plans"]["plans"][1]["tables"][1]["rows"]
        # Only the profile has a word for "none": a service with no port shows none.
        assert rows == [["api", "img", "socle", ""], ["grafana", "img", "observability", "3000"]]
        # What was measured stays as it was measured.
        assert measured.tables_by_key["services"]["rows"][0][2] == ""

    def test_the_coverage_view_says_each_line_in_the_words_of_the_plan(self) -> None:
        plan = _plan()
        plan["words"]["coverage"][3]["l"] = "Les {domains} domaines : couverts"
        coverage = page_tool.build(plan, _measured(), {})["data"]["coverage"]
        assert [line["l"] for line in coverage][:4] == [
            "Ligne tech_drawn",
            "Ligne tech_global",
            "Ligne func_drawn",
            "Les 1\u202f234 domaines\u00a0: couverts",
        ]
        assert coverage[0] == {"l": "Ligne tech_drawn", "n": 1, "of": 1}
        assert len(coverage) == len(page_tool.COVERAGE_LINES)

    def test_a_coverage_line_says_how_many_hold_out_of_how_many(self) -> None:
        packages = page_tool.COVERAGE_LINES.index("packages")
        before = page_tool.build(_plan(), _measured(), {})["data"]["coverage"][packages]
        measured = _measured()
        measured.packages.append({"n": "claimed_by_nobody", "files": 1})
        after = page_tool.build(_plan(), measured, {})["data"]["coverage"][packages]
        assert (after["n"], after["of"]) == (before["n"], before["of"] + 1)
        assert after["n"] < after["of"]

    def test_a_domain_names_the_sub_architectures_that_cover_it(self) -> None:
        built = page_tool.build(_plan(), _measured(), {})
        assert built["data"]["domains"][0]["plans"] == ["serveur"]

    def test_every_icon_a_page_draws_is_asked_for(self) -> None:
        names = page_tool.icon_names(_plan(), _measured())
        assert {
            "layers",
            "database",
            "server",
            "search",
            "scale",
            "badge-check",
            "cpu",
            "brain",
            "rocket",
        } <= names


class TestThePageIsOneFile:
    @staticmethod
    def _templates(tmp_path: Path) -> Path:
        (tmp_path / "page.html").write_text(
            "<!DOCTYPE html><title>@@TITLE@@</title>"
            '<meta name="description" content="@@DESCRIPTION@@"><style>@@CSS@@</style>'
            '<script type="application/json" id="plan-data">@@DATA@@</script><script>@@JS@@</script>',
            encoding="utf-8",
        )
        (tmp_path / "plan.css").write_text("body { margin: 0; }\n", encoding="utf-8")
        (tmp_path / "plan.js").write_text("window.ready = true;\n", encoding="utf-8")
        return tmp_path

    def test_style_script_and_data_are_inside_the_page(self, tmp_path: Path) -> None:
        payload = page_tool.build(_plan(), _measured(), {})
        page = page_tool.render(payload, self._templates(tmp_path))
        assert "body { margin: 0; }" in page and "window.ready = true;" in page
        assert not re.search(r"<script[^>]+src=|<link[^>]+rel=\"stylesheet\"", page)
        island = re.search(r'id="plan-data">(.*?)</script>', page, re.S)
        assert island is not None and json.loads(island.group(1)) == payload

    def test_the_title_and_the_description_are_written_as_html_text(self, tmp_path: Path) -> None:
        plan = _plan()
        plan["page"] = {"title": "Plans & <schémas>", "description": 'Un "plan" & ses <vues>'}
        page = page_tool.render(page_tool.build(plan, _measured(), {}), self._templates(tmp_path))
        assert "<title>Plans &amp; &lt;schémas&gt;</title>" in page
        assert 'content="Un &quot;plan&quot; &amp; ses &lt;vues&gt;"' in page

    def test_a_text_cannot_close_the_script_that_carries_it(self, tmp_path: Path) -> None:
        plan = _plan()
        plan["plans"][1]["lede"] = "Un texte </script><b>gras</b>."
        payload = page_tool.build(plan, _measured(), {})
        page = page_tool.render(payload, self._templates(tmp_path))
        island = re.search(r'id="plan-data">(.*?)</script>', page, re.S)
        assert island is not None and "<" not in island.group(1)
        assert (
            json.loads(island.group(1))["plans"]["plans"][1]["lede"]
            == "Un texte </script><b>gras</b>."
        )


class TestTheTreeIsReadAsItIsWritten:
    def test_a_registry_is_read_through_its_literal_its_loops_and_its_assignments(
        self,
    ) -> None:
        source = (
            'from constants import MAIL\nLOCAL = "local_slot"\n'
            'REGISTRY: dict[str, Meta] = {\n    "router": Meta(tier=LOW),\n    MAIL: Meta(tier=HIGH),\n'
            "    LOCAL: Meta(),\n}\n"
            'for _slot, _name in (("jev_a", "A"), ("jev_b", "B")):\n    REGISTRY[_slot] = Meta(name=_name)\n'
            'REGISTRY["late"] = Meta()\n'
        )
        problems: list[str] = []
        keys = readers.registry_keys(source, "REGISTRY", {"MAIL": "mail_sort"}, problems)
        assert [key for key, _ in keys] == [
            "router",
            "mail_sort",
            "local_slot",
            "jev_a",
            "jev_b",
            "late",
        ]
        assert problems == []

    def test_a_registry_value_gives_the_name_it_carries(self) -> None:
        source = 'FAMILIES = {\n    "chat:run": KeyScope.CONVERSATION,\n    "world": KeyScope.GLOBAL,\n}\n'
        assert readers.registry_keys(source, "FAMILIES", {}, []) == [
            ("chat:run", "CONVERSATION"),
            ("world", "GLOBAL"),
        ]

    @pytest.mark.parametrize(
        "extra",
        [
            "REGISTRY.update(OTHER)\n",
            "REGISTRY[compute()] = Meta()\n",
            "for k in KEYS:\n    REGISTRY[k] = Meta()\n",
        ],
        ids=["an update", "a computed key", "a loop over a variable"],
    )
    def test_a_registry_filled_in_a_way_nobody_follows_is_said(self, extra: str) -> None:
        problems: list[str] = []
        readers.registry_keys(
            'REGISTRY = {\n    "a": Meta(),\n}\n' + extra, "REGISTRY", {}, problems
        )
        assert len(problems) == 1 and "REGISTRY" in problems[0]

    def test_foreign_keys_are_read_composite_constraints_included(self) -> None:
        block = (
            "class Token(Base):\n"
            '    __tablename__ = "tokens"\n'
            '    user_id = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))\n'
            '    parent_id = mapped_column(ForeignKey("tokens.id"))\n'
            "    __table_args__ = (\n"
            "        ForeignKeyConstraint(\n"
            '            ["user_id", "grant_id"],\n'
            '            ["grants.user_id", "grants.id"],\n'
            '            ondelete="CASCADE",\n'
            "        ),\n"
            "    )\n"
        )
        problems: list[str] = []
        assert readers.foreign_keys(block, "tokens", problems) == ["grants", "users"]
        assert problems == []

    def test_a_foreign_key_written_another_way_is_said(self) -> None:
        problems: list[str] = []
        readers.foreign_keys("    owner = mapped_column(ForeignKey(User.id))\n", "things", problems)
        assert len(problems) == 1 and "things" in problems[0]

    def test_files_are_grouped_by_zone(self) -> None:
        tracked = [
            "README.md",
            "apps/api/pyproject.toml",
            "apps/api/src/main.py",
            "apps/api/src/core/constants.py",
            "apps/api/tests/unit/test_x.py",
            "apps/web/src/app/page.tsx",
            "docs/INDEX.md",
            "docs/maps/README.md",
            "scripts/audit/doc_maps.py",
        ]
        assert readers.zones_of(tracked) == {
            "apps/api": 1,
            "apps/api/src": 2,
            "apps/api/tests": 1,
            "apps/web": 1,
            "docs": 1,
            "docs/maps": 1,
            "scripts/audit": 1,
        }

    def test_an_enum_member_gives_its_text_or_its_name(self) -> None:
        source = (
            "class Kind(str, Enum):\n"
            '    """Doc."""\n\n'
            '    MAIL = "mail"\n'
            '    EVENT = "event"  # an appointment\n'
            "    BARE = auto()\n"
            # A value black wrapped: read as "(", it was shown as a member named "(".
            '    LONG = (\n        "long_value"  # why it is long\n    )\n\n'
            "    def label(self) -> str:\n        return self.value\n\n\n"
            'class Other(Enum):\n    NOPE = "nope"\n'
        )
        assert readers.enum_members(source, "Kind") == ["mail", "event", "BARE", "long_value"]
        assert readers.enum_members(source, "Absent") == []

    def test_the_fields_of_a_class_are_read_in_order_methods_left_out(self) -> None:
        source = (
            "@dataclass\nclass Manifest:\n"
            '    """Doc.\n\n    Attributes:\n        name: Not a field, a sentence.\n    """\n\n'
            "    name: str\n"
            "    parameters: list[\n        Parameter\n    ] = field(default_factory=list)\n\n"
            "    def key(self) -> str:\n        local: int = 1\n        return self.name\n\n\n"
            "class Other:\n    elsewhere: int\n"
        )
        assert readers.class_fields(source, "Manifest") == ["name", "parameters"]
        assert readers.class_fields(source, "Absent") == []

    def test_the_keys_a_call_builds_are_read_from_every_dict(self) -> None:
        source = (
            'A = {\n    "mail": DomainConfig(name="mail"),\n    "other": Something(),\n}\n'
            "B: dict[str, DomainConfig] = {\n"
            '    "event": DomainConfig(\n        name="event",\n    ),\n}\n'
        )
        assert readers.keys_built_by(source, "DomainConfig") == ["mail", "event"]

    def test_the_text_between_two_markers_or_nothing(self) -> None:
        source = "def a():\n    yield\n\ndef b():\n    yield\n"
        assert readers.between(source, "def a", "def b") == "def a():\n    yield\n\n"
        assert readers.between(source, "def b", None) == "def b():\n    yield\n"
        # The end is looked for AFTER the start: the first `yield` of the file is not b's.
        assert readers.between(source, "def b", "    yield\n") == "def b():\n"
        assert readers.between(source, "def c", "def b") is None
        assert readers.between(source, "def a", "def z") is None

    def test_middlewares_come_in_the_order_a_request_meets_them(self) -> None:
        setup = (
            "def setup_middleware(app):\n"
            "    app.add_middleware(ErrorHandlerMiddleware)\n"
            "    app.add_middleware(\n        CORSMiddleware,\n        allow_origins=origins,\n    )\n"
            "    app.add_middleware(RequestIDMiddleware)\n"
        )
        main = "app = FastAPI()\nsetup_middleware(app)\napp.add_middleware(PrometheusMiddleware)\n"
        problems: list[str] = []
        # The last one added wraps the others, so a request meets it first.
        assert code_tool.middlewares(main, setup, problems) == [
            "PrometheusMiddleware",
            "RequestIDMiddleware",
            "CORSMiddleware",
            "ErrorHandlerMiddleware",
        ]
        assert problems == []

    def test_a_middleware_setup_nobody_calls_is_said(self) -> None:
        setup = "def setup_middleware(app):\n    app.add_middleware(RequestIDMiddleware)\n"
        problems: list[str] = []
        code_tool.middlewares("app = FastAPI()\n", setup, problems)
        assert len(problems) == 1 and "middlewares" in problems[0]

    def test_startup_steps_stop_where_the_application_serves(self) -> None:
        main = (
            "async def other():\n    yield\n\n"
            "async def lifespan(app):\n"
            "    logger.info('boot')\n"
            "    await registries.import_domain_models()\n"
            # A call black wrapped, a step behind a switch, a call that is only an argument.
            "    cache = caches.warm(\n        app,\n        settings.read_ttl(),\n    )\n"
            "    if settings.mcp_enabled:\n        await integrations.init_mcp(app)\n"
            "    log_startup()\n"
            "    yield\n"
            "    await shutdown.close_all()\n"
        )
        problems: list[str] = []
        assert code_tool.startup_steps(main, problems) == [
            "registries.import_domain_models",
            "caches.warm",
            "integrations.init_mcp",
        ]
        assert problems == []
        code_tool.startup_steps("def nothing():\n    pass\n", problems)
        assert len(problems) == 1 and "lifespan" in problems[0]

    def test_startup_steps_follow_the_text_through_every_block(self) -> None:
        main = (
            "async def lifespan(app):\n"
            # A helper defined on the way runs only where it is called.
            "    async def helper():\n"
            "        await never.called_here()\n\n"
            "    try:\n"
            "        await first.start()\n"
            "    except StartupError:\n"
            "        await second.recover()\n"
            "    else:\n"
            "        third.confirm()\n"
            "    finally:\n"
            "        fourth.settle()\n"
            "    async with fifth.session():\n"
            "        await sixth.warm()\n"
            "    try:\n"
            "        yield\n"
            "    finally:\n"
            "        await shutdown.close_all()\n"
        )
        problems: list[str] = []
        assert code_tool.startup_steps(main, problems) == [
            "first.start",
            "second.recover",
            "third.confirm",
            "fourth.settle",
            "sixth.warm",
        ]
        assert problems == []

    def test_a_lifespan_that_never_serves_is_said(self) -> None:
        problems: list[str] = []
        steps = code_tool.startup_steps("async def lifespan(app):\n    await a.b()\n", problems)
        assert steps == ["a.b"]
        assert len(problems) == 1 and "never yields" in problems[0]

    def test_the_tasks_of_the_taskfile_stop_at_the_next_section(self) -> None:
        taskfile = (
            'version: "3"\n\n'
            "vars:\n  API_DIR: apps/api\n\n"
            "tasks:\n"
            "  dev:\n    cmds:\n      - echo dev\n\n"
            # A banner at the margin is no section: the tasks go on below it.
            "# ==== Documentation ====\n\n"
            "  lint:docs:\n    desc: Docs\n    cmds:\n      - echo lint\n\n"
            "includes:\n  extra:\n    taskfile: other.yml\n"
        )
        assert measure._task_names(taskfile) == ["dev", "lint:docs"]
        assert measure._task_names('version: "3"\n') == []

    def test_compose_services_give_image_profile_networks_and_ports(self) -> None:
        text = (
            "services:\n"
            "  api:\n"
            "    image: ${LIA_API_IMAGE:-lia-api:local}\n"
            "    networks:\n"
            "      - lia-network\n"
            "    ports:\n"
            '      - "127.0.0.1:${API_PORT:-8000}:8000"\n'
            "  redis:\n"
            "    image: redis:7.4.11-alpine@sha256:abc\n"
            '    profiles: ["cache", "full"]\n'
            # The same key written as a block: read the same, never as a core service.
            "  grafana:\n"
            "    image: grafana/grafana:12.4.11\n"
            "    profiles:\n"
            "      - observability\n"
            "volumes:\n"
            "  data:\n"
        )
        assert readers.compose_services(text) == [
            {
                "n": "api",
                "image": "lia-api:local",
                "profile": "",
                "nets": ["lia-network"],
                "ports": ["127.0.0.1:8000:8000"],
            },
            {
                "n": "redis",
                "image": "redis:7.4.11-alpine",
                "profile": "cache, full",
                "nets": [],
                "ports": [],
            },
            {
                "n": "grafana",
                "image": "grafana/grafana:12.4.11",
                "profile": "observability",
                "nets": [],
                "ports": [],
            },
        ]


class TestTheRepositoryIsWhatGitHolds:
    @staticmethod
    def _tree() -> Any:
        components = "apps/web/src/components"
        return readers.Tree(
            Path("."),
            [
                "README.md",
                f"{components}/index.ts",
                f"{components}/chat/Bubble.tsx",
                f"{components}/chat/__tests__/Bubble.test.tsx",
                f"{components}/ui/button.tsx",
                "apps/api/src/core/__init__.py",
                "apps/api/src/core/constants.py",
            ],
        )

    def test_a_folder_exists_when_it_holds_a_file(self) -> None:
        tree = self._tree()
        assert tree.folders("apps/web/src/components") == ["chat", "ui"]
        # A private folder is no folder of the inventory, and nothing is no folder.
        assert tree.folders("apps/web/src/components/chat") == []
        assert tree.folders("apps/web/src/components/provenance") == []

    def test_files_are_listed_below_a_folder_or_directly_inside_it(self) -> None:
        tree = self._tree()
        components = "apps/web/src/components"
        assert tree.under(components, (".tsx",)) == [
            f"{components}/chat/Bubble.tsx",
            f"{components}/chat/__tests__/Bubble.test.tsx",
            f"{components}/ui/button.tsx",
        ]
        assert tree.own(components) == ["index.ts"]
        assert tree.own("apps/api/src/core", (".py",)) == ["__init__.py", "constants.py"]
        # A folder is never matched by the start of a longer name.
        assert tree.under("apps/web/src/comp") == []

    def test_a_path_is_a_file_or_a_folder_that_holds_one(self) -> None:
        tree = self._tree()
        assert tree.has("README.md")
        assert tree.has("apps/web/src/components") and tree.has("apps/web/src/components/")
        assert not tree.has("apps/web/src/comp")
        assert not tree.has("apps/web/src/components/provenance")
        assert not tree.has("README")

    def test_a_folder_git_cannot_list_is_said(self, tmp_path: Path) -> None:
        with pytest.raises(readers.Unreadable, match="git did not list"):
            readers.Tree.of_repository(tmp_path / "no-such-folder")

    def test_a_file_that_is_gone_is_named_by_its_repository_path(self, tmp_path: Path) -> None:
        tree = readers.Tree(tmp_path, ["apps/api/src/moved.py"])
        with pytest.raises(readers.Unreadable, match=r"apps/api/src/moved\.py could not be read"):
            tree.text("apps/api/src/moved.py")

    def test_a_file_git_does_not_hold_is_never_read(self, tmp_path: Path) -> None:
        # A local file an ignore rule hides: nothing of it may reach a public page.
        (tmp_path / ".env").write_text("TOKEN=local\n", encoding="utf-8")
        (tmp_path / "README.md").write_text("# Read me\n", encoding="utf-8")
        tree = readers.Tree(tmp_path, ["README.md"])
        assert tree.text("README.md") == "# Read me\n"
        with pytest.raises(readers.Unreadable, match=r"\.env is not a file of the repository"):
            tree.text(".env")

    def test_a_json_file_of_the_repository_is_read_and_named_by_its_path(
        self, tmp_path: Path
    ) -> None:
        data = tmp_path / "apps" / "web" / "data"
        data.mkdir(parents=True)
        (data / "facts.json").write_text('{"n": 1}', encoding="utf-8")
        (data / "local.json").write_text('{"n": 2}', encoding="utf-8")
        (data / "half.json").write_text('{"n": ', encoding="utf-8")
        tree = readers.Tree(tmp_path, ["apps/web/data/facts.json", "apps/web/data/half.json"])
        assert tree.json("apps/web/data/facts.json") == {"n": 1}
        with pytest.raises(readers.Unreadable, match=r"^apps/web/data/local\.json is not a file"):
            tree.json("apps/web/data/local.json")
        with pytest.raises(readers.Unreadable, match=r"^apps/web/data/half\.json is not valid"):
            tree.json("apps/web/data/half.json")

    @pytest.mark.parametrize(
        ("text", "said"),
        [("{half", "is not valid JSON"), ("[1, 2]", "is not a JSON object"), (None, "read")],
        ids=["not JSON", "not an object", "missing"],
    )
    def test_a_json_file_that_cannot_be_read_is_named(
        self, tmp_path: Path, text: str | None, said: str
    ) -> None:
        path = tmp_path / "maps" / "facts.json"
        path.parent.mkdir()
        if text is not None:
            path.write_text(text, encoding="utf-8")
        with pytest.raises(readers.Unreadable, match=said) as raised:
            readers.load_json(path)
        assert "maps/facts.json" in str(raised.value)

    def test_git_decides_what_a_file_of_the_repository_is(self, tmp_path: Path) -> None:
        def git(*arguments: str) -> None:
            subprocess.run(
                ["git", "-C", str(tmp_path), *arguments], check=True, capture_output=True
            )

        git("init", "--quiet")
        (tmp_path / "pkg").mkdir()
        (tmp_path / "pkg" / "kept.py").write_text("x = 1\n", encoding="utf-8")
        (tmp_path / "pkg" / "deleted.py").write_text("x = 2\n", encoding="utf-8")
        (tmp_path / ".gitignore").write_text("*.log\nghost/\n", encoding="utf-8")
        git("add", "--all")
        # Tracked but gone, new and not ignored, ignored, a folder left with a cache only,
        # and a name git would quote without -z.
        (tmp_path / "pkg" / "deleted.py").unlink()
        (tmp_path / "pkg" / "new.py").write_text("x = 3\n", encoding="utf-8")
        (tmp_path / "pkg" / "local.log").write_text("noise\n", encoding="utf-8")
        (tmp_path / "ghost" / "__pycache__").mkdir(parents=True)
        (tmp_path / "ghost" / "__pycache__" / "old.pyc").write_bytes(b"\0")
        (tmp_path / "été").mkdir()
        (tmp_path / "été" / "note.md").write_text("é\n", encoding="utf-8")

        tree = readers.Tree.of_repository(tmp_path)

        assert tree.files == [".gitignore", "pkg/kept.py", "pkg/new.py", "été/note.md"]
        assert not tree.has("ghost") and tree.has("été")
        assert tree.text("été/note.md") == "é\n"


class TestPythonIsReadBySyntax:
    def test_a_route_is_a_decorator_or_a_registering_call(self) -> None:
        source = (
            "router = APIRouter()\n\n"
            '@router.get("/items")\nasync def list_items(): ...\n\n'
            '@admin_router.post(\n    "/items",\n    response_model=Item,\n)\n'
            "async def create(): ...\n\n"
            "@app.websocket(PATH)\nasync def live(ws): ...\n\n"
            '"""A text that names @router.get("/never") declares nothing."""\n'
            '# @router.delete("/never")\n'
            'router.add_api_route("/alias", list_items, methods=["GET"])\n'
            "value = cache.get(key)\n"
        )
        problems: list[str] = []
        module = readers.parsed(source, "x.py", problems)
        assert readers.declared_routes(module, "x.py", problems) == [
            ("GET", "/items"),
            ("POST", "/items"),
            ("WEBSOCKET", ""),
            ("ROUTE", "/alias"),
        ]
        assert problems == []

    def test_a_route_on_an_object_nobody_knows_is_said(self) -> None:
        problems: list[str] = []
        module = readers.parsed('@gateway.get("/x")\ndef handler(): ...\n', "x.py", problems)
        assert readers.declared_routes(module, "x.py", problems) == []
        assert len(problems) == 1 and "gateway" in problems[0] and "x.py" in problems[0]

    def test_a_decorator_that_declares_no_route_is_left_alone(self) -> None:
        source = (
            '@router.get("/limited")\n'
            '@limiter.limit("5/minute")\n'
            '@cache.cached("/key")\n'
            "async def limited(): ...\n\n"
            '@pytest.mark.parametrize("value", [1])\n'
            "def test_it(value): ...\n"
        )
        problems: list[str] = []
        module = readers.parsed(source, "x.py", problems)
        assert readers.declared_routes(module, "x.py", problems) == [("GET", "/limited")]
        assert problems == []

    def test_every_way_a_route_is_declared_counts(self) -> None:
        by_method = ("head", "options", "trace")
        by_argument = ("api_route", "websocket_route", "route")
        source = "".join(
            f'@router.{name}("/{name}")\nasync def handle_{name}(): ...\n\n'
            for name in (*by_method, *by_argument)
        )
        problems: list[str] = []
        module = readers.parsed(source, "x.py", problems)
        assert readers.declared_routes(module, "x.py", problems) == [
            ("HEAD", "/head"),
            ("OPTIONS", "/options"),
            ("TRACE", "/trace"),
            # Its methods are an argument: it reads like a registering call.
            ("ROUTE", "/api_route"),
            ("ROUTE", "/websocket_route"),
            ("ROUTE", "/route"),
        ]
        assert problems == []

    def test_routes_come_in_the_order_of_the_text(self) -> None:
        # The call sits deeper in the syntax tree than the decorator below it.
        source = (
            'router.add_api_route("/first", handler)\n\n'
            '@router.get("/second")\nasync def second(): ...\n\n'
            "if settings.extra:\n"
            '    router.add_api_route("/third", handler)\n'
        )
        module = readers.parsed(source, "x.py", [])
        assert readers.declared_routes(module, "x.py", []) == [
            ("ROUTE", "/first"),
            ("GET", "/second"),
            ("ROUTE", "/third"),
        ]

    def test_a_source_that_is_not_python_is_said(self) -> None:
        problems: list[str] = []
        assert readers.parsed("def broken(:\n", "pkg/broken.py", problems) is None
        assert len(problems) == 1 and "pkg/broken.py" in problems[0]

    def test_a_source_that_is_not_python_declares_nothing_and_stops_no_reader(self) -> None:
        # A file another hand is in the middle of editing: the scan names it, and
        # the reader of one of its lists finds nothing instead of raising.
        broken = "class Half(:\n"
        assert readers.enum_members(broken, "Half") == []
        assert readers.class_fields(broken, "Half") == []
        assert readers.keys_built_by(broken, "Half") == []
        assert readers.literal_alias(broken, "Half") == []
        assert readers.str_constants(broken) == {}
        unread: list[str] = []
        assert readers.registry_keys(broken, "REGISTRY", {}, unread) == []
        assert code_tool.storage_roots(broken, unread) == []
        assert code_tool.stream_chunk_types(broken, unread) == []
        assert len(unread) == 3

    def test_a_method_is_counted_where_it_is_called(self) -> None:
        source = (
            '"""graph.add_node("in a docstring") adds nothing."""\n'
            "graph.add_node('a', a)\n"
            "self.graph.add_node('b', b)\n"
            "add_node('a function, not a method')\n"
            "# graph.add_node('commented')\n"
        )
        module = readers.parsed(source, "graph.py", [])
        assert readers.method_calls(module, "add_node") == 2

    def test_a_constructor_is_counted_where_it_is_called_never_where_it_is_named(self) -> None:
        source = (
            '"""ToolManifest(name=...) is how a tool is declared."""\n'
            "class ToolManifest:\n    pass\n\n"
            "# ToolManifest(name='commented')\n"
            "A = ToolManifest(name='a')\n"
            "B = [ToolManifest(name='b'), other.ToolManifest(name='c')]\n"
        )
        module = readers.parsed(source, "x.py", [])
        counted = readers.constructor_calls(module, ("ToolManifest", "AgentManifest"))
        assert counted == {"ToolManifest": 2}

    def test_a_literal_alias_gives_its_texts(self) -> None:
        source = (
            'ProviderType = Literal["openai", "anthropic"]\n'
            'Level: TypeAlias = typing.Literal["low"]\n'
            "Other = list[str]\n"
        )
        assert readers.literal_alias(source, "ProviderType") == ["openai", "anthropic"]
        assert readers.literal_alias(source, "Level") == ["low"]
        assert readers.literal_alias(source, "Other") == []
        assert readers.literal_alias(source, "Absent") == []
        # Texts between brackets are a closed list only under ``Literal``.
        annotated = 'Shape = Annotated["circle", "meta"]\n'
        assert readers.literal_alias(annotated, "Shape") == []

    def test_a_table_is_a_model_class_that_names_it(self) -> None:
        source = (
            "class Base(DeclarativeBase):\n    pass\n\n\n"
            "class User(Base):\n"
            '    __tablename__ = "users"\n'
            "    id = mapped_column(primary_key=True)\n\n\n"
            "class Token(Base):\n"
            '    """A token.\n\nclass Fake:\n    __tablename__ = "never"\n    """\n\n'
            '    __tablename__: str = "tokens"\n'
            '    user_id = mapped_column(ForeignKey("users.id"))\n'
        )
        problems: list[str] = []
        module = readers.parsed(source, "models.py", problems)
        assert readers.table_classes(source, module, "models.py", problems) == [
            ("users", []),
            ("tokens", ["users"]),
        ]
        assert problems == []

    def test_a_table_name_that_is_not_a_text_is_said(self) -> None:
        source = "class Odd(Base):\n    __tablename__ = PREFIX + 'odd'\n"
        problems: list[str] = []
        module = readers.parsed(source, "models.py", problems)
        assert readers.table_classes(source, module, "models.py", problems) == []
        assert len(problems) == 1 and "models.py" in problems[0]

    def test_the_first_sentence_a_module_says_of_itself(self) -> None:
        assert readers.docline('# header\n"""Keeps a key.  It never expires.\n\nMore.\n"""\n') == (
            "Keeps a key."
        )
        assert readers.docline("x = 1\n") == ""


class TestInventoriesComeFromTheRepositoryFiles:
    SRC = "apps/api/src"

    def _write(self, root: Path, files: dict[str, str]) -> Any:
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        return _disk_tree(root)

    def test_a_domain_row_counts_its_files_its_tables_and_its_routes(self, tmp_path: Path) -> None:
        domains = f"{self.SRC}/domains"
        tree = self._write(
            tmp_path,
            {
                f"{domains}/alpha/models.py": "",
                f"{domains}/alpha/api/router.py": "",
                f"{domains}/alpha/notes.md": "",
                f"{domains}/beta/__init__.py": "",
            },
        )
        facts = {
            f"{domains}/alpha/models.py": code_tool.FileFacts(tables=[("users", []), ("keys", [])]),
            f"{domains}/alpha/api/router.py": code_tool.FileFacts(endpoints=3),
        }
        assert measure._domains(tree, facts) == [
            {"n": "alpha", "files": 2, "tables": 2, "routes": 3},
            {"n": "beta", "files": 1, "tables": 0, "routes": 0},
        ]

    def test_a_table_row_names_its_owner_its_file_and_what_it_references(self) -> None:
        facts = {
            f"{self.SRC}/domains/alpha/models.py": code_tool.FileFacts(tables=[("users", [])]),
            f"{self.SRC}/infrastructure/store/models.py": code_tool.FileFacts(
                tables=[("items", ["users"])]
            ),
        }
        assert measure._tables(facts) == [
            {
                "n": "items",
                "d": "infrastructure",
                "f": f"{self.SRC}/infrastructure/store/models.py",
                "fk": ["users"],
            },
            {"n": "users", "d": "alpha", "f": f"{self.SRC}/domains/alpha/models.py", "fk": []},
        ]

    def test_an_infrastructure_module_is_a_folder_or_a_file_and_says_what_it_is(
        self, tmp_path: Path
    ) -> None:
        infra = f"{self.SRC}/infrastructure"
        tree = self._write(
            tmp_path,
            {
                f"{infra}/__init__.py": '"""The package itself is no module."""\n',
                f"{infra}/cache/__init__.py": '"""Keeps a key. Longer story."""\n',
                f"{infra}/cache/redis.py": "",
                f"{infra}/cache/notes.md": "",
                f"{infra}/single_flight.py": '"""One act for two callers."""\n',
            },
        )
        assert measure._infra(tree) == [
            {"n": "cache", "p": f"{infra}/cache", "doc": "Keeps a key.", "files": 2},
            {
                "n": "single_flight",
                "p": f"{infra}/single_flight.py",
                "doc": "One act for two callers.",
                "files": 1,
            },
        ]

    def test_an_entry_of_core_is_a_folder_or_a_python_file(self, tmp_path: Path) -> None:
        core = f"{self.SRC}/core"
        tree = self._write(
            tmp_path,
            {
                f"{core}/__init__.py": "",
                f"{core}/constants.py": '"""Defaults."""\n',
                f"{core}/config/__init__.py": '"""Settings, by module."""\n',
                f"{core}/README.md": "",
            },
        )
        assert measure._core(tree) == [
            {"n": "config", "p": f"{core}/config", "doc": "Settings, by module."},
            {"n": "constants", "p": f"{core}/constants.py", "doc": "Defaults."},
        ]

    def test_the_jobs_of_the_agenda_are_the_jobs_the_code_schedules(self) -> None:
        labels = {"sweep": "Balayage", "purge": "Purge"}
        facts = {
            "a.py": code_tool.FileFacts(jobs=["sweep"]),
            "b.py": code_tool.FileFacts(jobs=["purge", "sweep"]),
        }
        problems: list[str] = []
        assert measure._jobs(labels, facts, problems) == [
            {"id": "purge", "label": "Purge"},
            {"id": "sweep", "label": "Balayage"},
        ]
        assert problems == []

    @pytest.mark.parametrize(
        ("labels", "scheduled"),
        [({"sweep": "Balayage"}, ["sweep", "ghost"]), ({"sweep": "S", "ghost": "G"}, ["sweep"])],
        ids=["a job nobody labels", "a label nothing schedules"],
    )
    def test_a_job_and_a_label_that_do_not_meet_are_said(
        self, labels: dict[str, str], scheduled: list[str]
    ) -> None:
        problems: list[str] = []
        measure._jobs(labels, {"a.py": code_tool.FileFacts(jobs=scheduled)}, problems)
        assert len(problems) == 1 and "ghost" in problems[0]

    def test_the_inventories_are_held_to_what_the_maps_declare(self) -> None:
        maps = {
            "adrs": [{"file": "ADR-001.md"}, {"file": ""}],
            "adrFiles": 1,
            "declaredDomains": 1,
            "declaredInfra": 1,
        }
        domains, infra = [{"n": "alpha"}, {"n": "shared"}], [{"n": "cache"}]
        assert measure._disagreements(maps, domains, infra) == []
        for key, word in (
            ("adrFiles", "decisions"),
            ("declaredDomains", "domains"),
            ("declaredInfra", "infrastructure"),
        ):
            said = measure._disagreements({**maps, key: 2}, domains, infra)
            assert len(said) == 1 and word in said[0], key

    def test_a_call_counted_in_one_file_is_said_when_it_is_gone(self, tmp_path: Path) -> None:
        tree = self._write(
            tmp_path, {"graph.py": "graph.add_node('a', a)\n", "moved.py": "x = 1\n"}
        )
        problems: list[str] = []
        assert measure._calls(tree, "graph.py", "add_node", problems) == 1
        assert problems == []
        assert measure._calls(tree, "moved.py", "add_node", problems) == 0
        assert len(problems) == 1 and "moved.py" in problems[0]

    def test_a_list_or_a_count_that_comes_back_empty_is_said(self) -> None:
        lists = {"alerts": ["HighLatency"], "clients": []}
        counts = {"tables": 3, "prompts": 0, "optional_services": 0, "adr_without_file": 0}
        said = measure._silences(lists, counts)
        assert len(said) == 2
        assert "clients" in said[0] and "prompts" in said[1]

    def test_a_branch_of_the_locale_that_is_gone_is_said(self) -> None:
        locale = {"settings": {"admin": {"scheduler": {"jobs": {"sweep": "Balayage"}}}}}
        problems: list[str] = []
        found = measure._branch(locale, "settings.admin.scheduler.jobs", problems)
        assert found == {"sweep": "Balayage"} and problems == []
        assert measure._branch(locale, "settings.admin.llmConfig.types", problems) == {}
        assert len(problems) == 1 and "settings.admin.llmConfig" in problems[0]


class TestTheServerCodeIsReadOnce:
    @staticmethod
    def _facts(source: str, problems: list[str] | None = None) -> Any:
        constants = {"JOB_SWEEP": "sweep"}
        return code_tool.read_file(
            source, "pkg/module.py", constants, [] if problems is None else problems
        )

    def test_one_file_gives_its_routes_tables_constructors_and_jobs(self) -> None:
        source = (
            '@router.get("/a")\nasync def a(): ...\n\n'
            'router.add_api_route("/b", a)\n\n'
            'class Row(Base):\n    __tablename__ = "rows"\n\n'
            "M = [ToolManifest(name='x'), ToolManifest(name='y'), AgentManifest(name='z')]\n"
            "scheduler.add_job(run, 'interval', id=JOB_SWEEP)\n"
            "scheduler.add_job(run, id='literal')\n"
            # The id is read by its name, wherever it stands among the keywords.
            "scheduler.add_job(run, trigger='cron', name='Nightly', id='late')\n"
        )
        facts = self._facts(source)
        assert facts.endpoints == 2
        assert facts.tables == [("rows", [])]
        assert facts.built == {"ToolManifest": 2, "AgentManifest": 1}
        assert facts.jobs == ["sweep", "literal", "late"]

    @pytest.mark.parametrize(
        "call",
        [
            "scheduler.add_job(run, 'interval', seconds=60)\n",
            "scheduler.add_job(run, id=f'job_{n}')\n",
        ],
        ids=["no id", "an id nobody can read"],
    )
    def test_a_job_whose_id_cannot_be_read_is_said(self, call: str) -> None:
        problems: list[str] = []
        assert self._facts(call, problems).jobs == []
        assert len(problems) == 1 and "pkg/module.py" in problems[0]

    def test_a_file_that_is_not_python_gives_nothing_and_is_said(self) -> None:
        problems: list[str] = []
        facts = self._facts("def broken(:\n", problems)
        assert (facts.endpoints, facts.tables, facts.built, facts.jobs) == (0, [], {}, [])
        assert len(problems) == 1


class TestTheKeyFamiliesOfEveryTableAreRead:
    SOURCE = (
        "class KeyScope(StrEnum):\n"
        '    GLOBAL = "global"\n'
        '    USER_CACHE = "user_cache"\n\n\n'
        "KEY_FAMILIES: dict[str, KeyScope] = {\n"
        '    "radio:article": KeyScope.GLOBAL,\n'
        "    PREFIX_FEED: KeyScope.USER_CACHE,\n"
        "}\n"
        'BARE_PREFIX_FAMILIES: dict[str, KeyScope] = {"price_": KeyScope.GLOBAL}\n'
        "_USER_SCOPED: frozenset[KeyScope] = frozenset({KeyScope.USER_CACHE})\n"
    )

    def test_a_family_is_read_from_every_table_typed_as_one(self) -> None:
        problems: list[str] = []
        families, scopes = code_tool.key_families(self.SOURCE, {"PREFIX_FEED": "feed"}, problems)
        assert families == [
            ("radio:article", "GLOBAL"),
            ("feed", "USER_CACHE"),
            ("price_", "GLOBAL"),
        ]
        assert scopes == ["GLOBAL", "USER_CACHE"]
        assert problems == []

    def test_a_scoped_entry_in_a_table_nobody_reads_is_said(self) -> None:
        problems: list[str] = []
        source = self.SOURCE + 'LATE_FAMILIES = {"late": KeyScope.GLOBAL}\n'
        families, _ = code_tool.key_families(source, {"PREFIX_FEED": "feed"}, problems)
        assert len(families) == 3
        assert len(problems) == 1 and "LATE_FAMILIES" in problems[0]

    def test_a_scope_no_family_may_declare_is_said(self) -> None:
        problems: list[str] = []
        source = self.SOURCE.replace(
            "KeyScope.GLOBAL,\n    PREFIX", "KeyScope.ELSEWHERE,\n    PREFIX"
        )
        code_tool.key_families(source, {"PREFIX_FEED": "feed"}, problems)
        assert any("ELSEWHERE" in problem for problem in problems)


class TestOneSourceGivesOneList:
    def test_the_routes_of_the_chat_come_with_their_method(self) -> None:
        source = (
            '@router.post("/chat/stream")\nasync def stream(): ...\n\n\n'
            '@router.get("/chat/{run_id}")\nasync def status(): ...\n'
        )
        problems: list[str] = []
        assert code_tool.chat_routes(source, problems) == [
            "POST /chat/stream",
            "GET /chat/{run_id}",
        ]
        assert problems == []

    @pytest.mark.parametrize(
        "source",
        [
            "@router.get(PATH)\nasync def a(): ...\n",
            'router.add_api_route("/x", a)\n',
            "x = 1\n",
        ],
        ids=["a path that is no text", "a registering call", "no route at all"],
    )
    def test_a_chat_route_that_cannot_be_shown_is_said(self, source: str) -> None:
        problems: list[str] = []
        assert code_tool.chat_routes(source, problems) == []
        assert len(problems) == 1 and "chat routes" in problems[0]

    SLOTS = (
        "LLM_TYPES_REGISTRY: dict[str, Meta] = {\n"
        '    "planner": Meta(),\n'
        "    VOICE_SLOT: Meta(),\n"
        "}\n"
        'for _slot in ("router",):\n'
        "    LLM_TYPES_REGISTRY[_slot] = Meta()\n"
    )

    def test_the_model_slots_are_held_to_their_labels(self) -> None:
        labelled = {"planner", "voice", "router", "title", "description"}
        problems: list[str] = []
        slots = code_tool.model_slots(self.SLOTS, labelled, {"VOICE_SLOT": "voice"}, problems)
        assert slots == ["planner", "router", "voice"]
        assert problems == []

    @pytest.mark.parametrize(
        ("labelled", "apart"),
        [({"planner", "voice"}, "router"), ({"planner", "voice", "router", "ghost"}, "ghost")],
        ids=["a slot nobody labels", "a label no slot carries"],
    )
    def test_a_slot_and_a_label_that_do_not_meet_are_said(
        self, labelled: set[str], apart: str
    ) -> None:
        problems: list[str] = []
        code_tool.model_slots(self.SLOTS, labelled, {"VOICE_SLOT": "voice"}, problems)
        assert len(problems) == 1 and apart in problems[0]

    def test_a_slot_whose_key_cannot_be_read_is_said(self) -> None:
        problems: list[str] = []
        source = self.SLOTS.replace("VOICE_SLOT: Meta()", "slot_name(): Meta()")
        code_tool.model_slots(source, {"planner", "router"}, {}, problems)
        assert any("model slots" in problem and "not read" in problem for problem in problems)

    def test_a_storage_root_gives_its_setting_its_durability_and_its_layout(self) -> None:
        source = (
            "ROOTS = (\n"
            '    StorageRoot(setting="attachments_dir", durability=Durability.DURABLE,'
            " layout=Layout.PER_ACCOUNT),\n"
            '    StorageRoot(setting="tmp_dir", durability=Durability.EPHEMERAL,'
            ' layout=Layout.FLAT, reason="scratch"),\n'
            ")\n"
        )
        problems: list[str] = []
        assert code_tool.storage_roots(source, problems) == [
            ["attachments_dir", "durable", "per_account"],
            ["tmp_dir", "ephemeral", "flat"],
        ]
        assert problems == []

    def test_a_storage_root_declared_another_way_is_said(self) -> None:
        problems: list[str] = []
        source = "ROOT = StorageRoot(SETTING, durability=Durability.DURABLE, layout=Layout.FLAT)\n"
        assert code_tool.storage_roots(source, problems) == []
        assert len(problems) == 2 and "line 1" in problems[0] and "nothing read" in problems[1]

    def test_the_types_of_a_stream_chunk_come_from_its_annotation(self) -> None:
        source = (
            "class Other(BaseModel):\n"
            '    type: Literal["never"]\n\n\n'
            "class ChatStreamChunk(BaseModel):\n"
            '    type: Literal["token", "done"]\n'
            "    content: str\n"
        )
        problems: list[str] = []
        assert code_tool.stream_chunk_types(source, problems) == ["token", "done"]
        assert problems == []
        unread = "class ChatStreamChunk:\n    type: str\n"
        assert code_tool.stream_chunk_types(unread, problems) == []
        assert len(problems) == 1 and "chunk" in problems[0]


SRC = "apps/api/src"
AGENTS = f"{SRC}/domains/agents"
MAPS = "apps/web/src/data/maps"
PAGES = "apps/web/src/app/[lng]"


def _maps() -> dict[str, Any]:
    """The living maps and the French locale of the miniature repository, by file."""
    return {
        f"{MAPS}/technical.json": {
            "repo": "https://example.org/lia",
            "layers": [{"id": "l.api", "icon": "server", "tone": "blue"}],
            "bricks": [
                {
                    "id": "t.cache",
                    "layer": "l.api",
                    "icon": "database",
                    "paths": [f"{SRC}/infrastructure/cache", f"{SRC}/gone"],
                    "infra": ["cache"],
                }
            ],
            "flows": [{"id": "f.turn", "icon": "route", "steps": ["t.cache"]}],
        },
        f"{MAPS}/text/technical.fr.json": {
            "layers": {"l.api": {"name": "API", "role": "Sert"}},
            "bricks": {"t.cache": {"name": "Cache", "role": "Garde", "stack": ["Redis"]}},
            "flows": {"f.turn": {"name": "Tour", "summary": "Un tour", "steps": ["lit"]}},
        },
        f"{MAPS}/functional.json": {
            "groups": [{"id": "g.chat", "icon": "bot", "tone": "violet"}],
            "bricks": [{"id": "f.chat", "group": "g.chat", "icon": "bot"}],
            "flows": [{"id": "ff.ask", "icon": "route", "steps": ["f.chat"]}],
        },
        f"{MAPS}/text/functional.fr.json": {
            "groups": {"g.chat": {"name": "Chat"}},
            "bricks": {"f.chat": {"name": "Chat", "role": "Parle"}},
            "flows": {"ff.ask": {"name": "Demander", "summary": "Une demande", "steps": ["dit"]}},
        },
        f"{MAPS}/history.json": {
            "themes": [{"id": "h.core", "icon": "milestone", "tone": "slate"}],
            "entries": [
                {"adr": 1, "date": "2026-01-01", "theme": "h.core", "technical": ["t.cache"]},
                {"adr": 8, "theme": "h.core"},
            ],
        },
        f"{MAPS}/text/history.fr.json": {
            "themes": {"h.core": {"name": "Socle"}},
            "entries": {"1": {"title": "Un", "summary": "Premier"}},
        },
        f"{MAPS}/facts.json": {
            "version": "1.0.0",
            "releaseDate": "2026-01-01",
            "adrFiles": {"1": "ADR-001-one.md"},
            "domains": 4,
            "infra": 5,
        },
        "apps/web/locales/fr/translation.json": {
            "common": {"ok": "OK"},
            "settings": {
                "admin": {
                    "scheduler": {"jobs": {"sweep": "Balayage", "purge": "Purge"}},
                    "llmConfig": {
                        "types": {"title": "Créneaux", "planner": "Planificateur", "voice": "Voix"}
                    },
                }
            },
        },
    }


def _server() -> dict[str, str]:
    """The server of the miniature repository: one small source per thing LIA keeps a list in."""
    return {
        f"{SRC}/main.py": (
            "app = FastAPI()\n"
            "setup_middleware(app)\n"
            "app.add_middleware(OuterMiddleware)\n\n\n"
            "async def lifespan(app):\n"
            "    registries.import_domain_models()\n"
            "    if settings.cache_enabled:\n"
            "        await caches.warm()\n"
            '    logger.info("ready")\n'
            "    yield\n"
            "    await shutdown.close()\n\n\n"
            '@app.get("/")\nasync def root(): ...\n'
        ),
        f"{SRC}/core/__init__.py": "",
        f"{SRC}/core/constants.py": '"""Defaults."""\n\nJOB_SWEEP = "sweep"\nVOICE_SLOT = "voice"\n',
        f"{SRC}/core/middleware.py": (
            "def setup_middleware(app):\n"
            "    app.add_middleware(InnerMiddleware)\n"
            "    app.add_middleware(CorsMiddleware)\n"
        ),
        f"{SRC}/core/storage_roots.py": (
            'ROOTS = (StorageRoot(setting="attachments_dir", durability=Durability.DURABLE,'
            " layout=Layout.PER_ACCOUNT),)\n"
        ),
        f"{SRC}/core/config/__init__.py": "",
        f"{SRC}/core/config/agents.py": "",
        f"{SRC}/core/config/llm.py": "",
        f"{SRC}/core/i18n_cards.py": "",
        f"{SRC}/api/v1/routes.py": (
            "api_router.include_router(a)\n"
            "api_router.include_router(b)\n"
            "api_router.include_router(c)\n"
        ),
        f"{AGENTS}/graph.py": 'graph.add_node("router", router)\ngraph.add_node("planner", plan)\n',
        f"{AGENTS}/api/router.py": '@router.post("/chat/stream")\nasync def stream(): ...\n',
        f"{AGENTS}/api/schemas.py": (
            'class ChatStreamChunk(BaseModel):\n    type: Literal["token", "done", "error"]\n'
        ),
        f"{AGENTS}/registry/catalogue.py": (
            "class ParameterSchema:\n    name: str\n\n\n"
            "class ToolManifest:\n    name: str\n    agent: str\n"
        ),
        f"{AGENTS}/registry/domain_taxonomy.py": (
            'DOMAIN_REGISTRY = {"contact": DomainConfig(), "email": DomainConfig()}\n'
        ),
        f"{AGENTS}/registry/program_domain_configs.py": 'PROGRAMS = {"mcp": DomainConfig()}\n',
        f"{AGENTS}/drafts/models.py": (
            'class DraftType(StrEnum):\n    EMAIL = "email"\n    EVENT = "event"\n'
        ),
        f"{AGENTS}/data_registry/models.py": (
            'class RegistryItemType(StrEnum):\n    CONTACT = "contact"\n'
        ),
        f"{AGENTS}/tools/common.py": (
            "class ToolErrorCode(StrEnum):\n"
            '    NOT_FOUND = "not_found"\n'
            '    INVALID_INPUT = "invalid_input"\n'
            '    TIMEOUT = "timeout"\n'
        ),
        f"{AGENTS}/tools/emails_tools.py": (
            'MANIFESTS = [ToolManifest(name="send"), ToolManifest(name="read")]\n'
            'AGENT = AgentManifest(name="emails")\n'
        ),
        f"{AGENTS}/tools/calendar_tools.py": 'MANIFEST = ToolManifest(name="create")\n',
        f"{AGENTS}/services/hitl/protocols.py": (
            'class HitlInteractionType(StrEnum):\n    CLARIFICATION = "clarification"\n'
        ),
        f"{AGENTS}/semantic/core_types.py": (
            'TYPES = [SemanticType("email"), SemanticType("date"),'
            ' SemanticType("place"), SemanticType("person")]\n'
        ),
        f"{AGENTS}/prompts/v1/planner.txt": "Plan.\n",
        f"{AGENTS}/prompts/v1/response.txt": "Answer.\n",
        f"{SRC}/domains/feature_switches/registry.py": (
            'class PlatformCapability(StrEnum):\n    VOICE = "voice"\n    RADIO = "radio"\n'
        ),
        f"{SRC}/domains/connectors/models.py": (
            'class ConnectorType(StrEnum):\n    GMAIL = "gmail"\n\n\n'
            'class Connector(Base):\n    __tablename__ = "connectors"\n\n\n'
            "class ConnectorKey(Base):\n"
            '    __tablename__ = "connector_keys"\n'
            '    connector_id = mapped_column(ForeignKey("connectors.id"))\n'
        ),
        f"{SRC}/domains/connectors/router.py": (
            '@router.get("/connectors")\nasync def listed(): ...\n\n\n'
            'router.add_api_route("/connectors/x", listed)\n'
        ),
        f"{SRC}/domains/connectors/clients/base_client.py": "",
        f"{SRC}/domains/connectors/clients/gmail_client.py": "",
        f"{SRC}/domains/connectors/clients/outlook_client.py": "",
        f"{SRC}/domains/llm_config/constants.py": (
            'LLM_TYPES_REGISTRY: dict[str, Meta] = {"planner": Meta(), VOICE_SLOT: Meta()}\n'
        ),
        f"{SRC}/domains/shared/__init__.py": "",
        f"{SRC}/infrastructure/__init__.py": "",
        f"{SRC}/infrastructure/cache/__init__.py": '"""Keeps keys."""\n',
        f"{SRC}/infrastructure/cache/key_families.py": (
            'class KeyScope(StrEnum):\n    GLOBAL = "global"\n    USER_CACHE = "user_cache"\n\n\n'
            "KEY_FAMILIES: dict[str, KeyScope] = {\n"
            '    "radio:article": KeyScope.GLOBAL,\n'
            '    "feed": KeyScope.USER_CACHE,\n'
            "}\n"
            'BARE_PREFIX_FAMILIES: dict[str, KeyScope] = {"price_": KeyScope.GLOBAL}\n'
        ),
        f"{SRC}/infrastructure/llm/providers/adapter.py": (
            'ProviderType = Literal["openai", "anthropic"]\n'
        ),
        f"{SRC}/infrastructure/observability/metrics.py": (
            'REQUESTS = Counter("lia_requests_total", "Requests served")\n'
            'LATENCY = Histogram("lia_latency_seconds", "Latency")\n'
        ),
        f"{SRC}/infrastructure/startup/schedulers.py": (
            'scheduler.add_job(run, "interval", id=JOB_SWEEP)\n'
            'scheduler.add_job(run, "cron", id="purge")\n'
        ),
        f"{SRC}/infrastructure/single_flight.py": '"""One act for two callers."""\n',
    }


def _around() -> dict[str, str]:
    """What the miniature repository holds around its server."""
    return {
        "README.md": "# Miniature\n",
        "apps/api/alembic/versions/0001_init.py": "",
        "apps/api/alembic/versions/0002_more.py": "",
        "apps/api/tests/unit/test_a.py": "",
        "apps/api/tests/unit/helpers.py": "",
        "apps/api/tests/integration/test_b.py": "",
        f"{PAGES}/dashboard/chat/page.tsx": "",
        f"{PAGES}/dashboard/settings/page.tsx": "",
        f"{PAGES}/(auth)/login/page.tsx": "",
        f"{PAGES}/faq/page.tsx": "",
        "apps/web/src/components/chat/Bubble.tsx": "",
        "apps/web/src/components/chat/Bubble.test.tsx": "",
        "apps/web/src/components/ui/button.tsx": "",
        "apps/web/src/lib/api/client.ts": "",
        "apps/web/src/hooks/useChat.ts": "",
        "apps/web/src/hooks/useChat.test.ts": "",
        "apps/web/src/hooks/__tests__/deep.test.ts": "",
        "apps/web/src/stores/chat.ts": "",
        "apps/web/src/stores/theme.ts": "",
        "apps/web/e2e/smoke/chat.spec.ts": "",
        "apps/web/e2e/smoke/helpers.ts": "",
        "apps/web/locales/en/translation.json": "{}",
        "docker-compose.prod.yml": (
            "services:\n"
            "  api:\n"
            "    image: ${API_IMAGE:-lia/api:1.0}@sha256:abc\n"
            "    networks:\n"
            "      - internal\n"
            "    ports:\n"
            '      - "8000:8000"\n'
            "  grafana:\n"
            "    image: grafana/grafana:11\n"
            '    profiles: ["observability"]\n'
            "    networks:\n"
            "      - internal\n"
        ),
        "Taskfile.yml": (
            'version: "3"\n\ntasks:\n'
            "  dev:\n    cmds:\n      - echo dev\n\n"
            "  lint:\n    cmds:\n      - echo lint\n"
        ),
        "infrastructure/observability/grafana/dashboards/overview.json": "{}",
        "infrastructure/observability/prometheus/alerts-core.yml": (
            "groups:\n  - name: core\n    rules:\n"
            "      - alert: HighLatency\n        expr: x\n"
            "      - alert: Down\n        expr: y\n"
        ),
        "docs/runbooks/a.md": "",
        "docs/runbooks/deep/b.md": "",
        "docs/runbooks/notes.txt": "",
        ".github/workflows/ci.yml": "",
        "devices/companion/components/display/display.c": "",
        "devices/companion/components/audio/audio.c": "",
        "scripts/audit/x.py": "",
        "scripts/release/y.py": "",
    }


def _miniature(root: Path, extra: dict[str, str] | None = None) -> Any:
    """Write the miniature repository and return its tree."""
    files = {**_server(), **_around(), **(extra or {})}
    files.update({path: json.dumps(data) for path, data in _maps().items()})
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return _disk_tree(root)


class TestTheMeasureOfAMiniatureRepository:
    """The whole measure, on a repository small enough to count by hand."""

    def test_every_count_is_the_one_the_repository_holds(self, tmp_path: Path) -> None:
        out = measure.measure(_miniature(tmp_path))
        python = [path for path in _server() if path.endswith(".py")]
        typescript = [path for path in _around() if path.endswith((".ts", ".tsx"))]
        assert out.problems == []
        assert out.counts == {
            "domains": 4,
            "infra": 5,
            "adr": 1,
            "adr_without_file": 1,
            "migrations": 2,
            "tables": 2,
            "routers": 3,
            "routes": 4,
            "prompts": 2,
            "dashboards": 1,
            "alerts": 2,
            "runbooks": 2,
            "metrics": 2,
            "api_tests": 2,
            "web_tests": 3,
            "web_journeys": 1,
            "dashboard_sections": 2,
            "graph_nodes": 2,
            "providers": 2,
            "core_services": 1,
            "optional_services": 1,
            "services": 2,
            "tech_bricks": 1,
            "func_bricks": 1,
            "layers": 1,
            "groups": 1,
            "flows": 1,
            "fflows": 1,
            "locales": 2,
            "locale_keys": 6,
            "jobs": 2,
            "lifespan": 2,
            "middlewares": 3,
            "tool_families": 2,
            "tool_manifests": 3,
            "agent_manifests": 1,
            "taxonomy": 3,
            "semantic_types": 4,
            "manifest_fields": 2,
            "draft_types": 2,
            "registry_types": 1,
            "error_codes": 3,
            "capabilities": 2,
            "config_modules": 2,
            "i18n_modules": 1,
            "core_entries": 5,
            "agents_packages": 8,
            "agents_files": len([path for path in python if path.startswith(AGENTS)]),
            "api_files": len(python),
            "web_files": len([path for path in typescript if path.startswith("apps/web/src")]),
            "connector_clients": 2,
            "firmware": 2,
            "llm_slots": 2,
            "key_families": 3,
            "key_scopes": 2,
            "storage_roots": 1,
            "sse_types": 3,
            "connector_types": 1,
            "workflows": 1,
            "tasks": 2,
            "web_components": 2,
            "web_lib": 1,
            "web_hooks": 1,
            "web_stores": 2,
            "web_folders": 9,
        }

    def test_the_inventories_name_what_the_repository_holds(self, tmp_path: Path) -> None:
        out = measure.measure(_miniature(tmp_path))
        assert [domain["n"] for domain in out.domains] == [
            "agents",
            "connectors",
            "feature_switches",
            "llm_config",
            "shared",
        ]
        assert out.domains[1] == {"n": "connectors", "files": 5, "tables": 2, "routes": 2}
        assert [module["n"] for module in out.infra] == [
            "cache",
            "llm",
            "observability",
            "single_flight",
            "startup",
        ]
        assert [entry["n"] for entry in out.core] == [
            "config",
            "constants",
            "i18n_cards",
            "middleware",
            "storage_roots",
        ]
        assert [(table["n"], table["d"], table["fk"]) for table in out.tables] == [
            ("connector_keys", "connectors", ["connectors"]),
            ("connectors", "connectors", []),
        ]
        assert out.jobs == [{"id": "purge", "label": "Purge"}, {"id": "sweep", "label": "Balayage"}]
        assert out.packages[0] == {"n": "api", "files": 2}
        brick = out.maps["bricks"][0]
        assert brick["paths"] == [f"{SRC}/infrastructure/cache"]
        assert brick["gone"] == [f"{SRC}/gone"]
        assert out.zones["apps/api/src"] == len(_server())

    def test_the_generated_tables_carry_what_was_read(self, tmp_path: Path) -> None:
        tables = measure.measure(_miniature(tmp_path)).tables_by_key
        assert tables["lifespan"] == {
            "rows": [["1", "registries.import_domain_models"], ["2", "caches.warm"]],
            "mono": [1],
        }
        assert tables["middlewares"]["rows"] == [
            ["1", "OuterMiddleware"],
            ["2", "CorsMiddleware"],
            ["3", "InnerMiddleware"],
        ]
        assert tables["chat_routes"]["rows"] == [["POST /chat/stream"]]
        assert tables["services"] == {
            "rows": [
                ["api", "lia/api:1.0", "", "internal", "8000:8000"],
                ["grafana", "grafana/grafana:11", "observability", "internal", ""],
            ],
            "mono": [0, 1, 4],
            "core": 2,
        }
        assert tables["key_families"]["rows"] == [
            ["global", "2", "price_, radio:article"],
            ["user_cache", "1", "feed"],
        ]
        assert tables["storage_roots"]["rows"] == [["attachments_dir", "durable", "per_account"]]
        assert tables["jobs"]["rows"] == [["purge", "Purge"], ["sweep", "Balayage"]]
        assert tables["web_src"]["rows"] == [
            ["app", "4"],
            ["components", "3"],
            ["data", "0"],
            ["hooks", "3"],
            ["lib", "1"],
            ["stores", "2"],
        ]
        assert tables["web_components"] == {"chips": ["chat · 2", "ui · 1"]}
        assert tables["public_pages"] == {"chips": ["faq", "login"]}
        assert tables["clients"] == {"chips": ["gmail_client", "outlook_client"]}
        assert tables["tool_families"] == {"chips": ["calendar", "emails"]}
        assert tables["taxonomy"] == {"chips": ["contact", "email", "mcp"]}
        assert tables["llm_slots"] == {"chips": ["planner", "voice"]}
        assert tables["alerts"] == {"chips": ["HighLatency", "Down"]}
        assert tables["scripts_dirs"] == {"chips": ["audit", "release"]}

    def test_a_file_somebody_is_editing_is_named_and_stops_nothing(self, tmp_path: Path) -> None:
        tree = _miniature(tmp_path, {f"{AGENTS}/half_written.py": "def half(:\n"})
        problems = measure.measure(tree).problems
        assert problems and "half_written.py" in problems[0]

    def test_a_source_that_moved_is_said_by_its_count(self, tmp_path: Path) -> None:
        _miniature(tmp_path)
        (tmp_path / "docs/runbooks/a.md").unlink()
        (tmp_path / "docs/runbooks/deep/b.md").unlink()
        problems = measure.measure(_disk_tree(tmp_path)).problems
        assert len(problems) == 1 and "runbooks" in problems[0]
