#!/usr/bin/env python3
"""What the architecture plan measures in the repository (``architecture_plan.py``).

Every number, list and inventory the plan shows is assembled here: nothing is
typed. This module knows WHERE LIA keeps each thing, and asks three doors:

* which files the repository holds: git, through ``Tree`` — never a walk of the
  disk, so a folder left behind or a local file git ignores is not counted;
* what a Python file declares: its syntax, through ``architecture_code.py``;
* how many Prometheus metrics the code defines: the repository's own instrument,
  ``measure_metric_coverage.py``, the one the release tooling reads.

When the repository stops looking the way a reader expects (a registry filled another
way, a function renamed, a list that comes back empty), the fact is said in
``Measured.problems`` and the generation stops: a count is exact, or it does not
exist. The line to adapt is then the one that names the source.

Nothing here is a word of the page: column titles and sentences live in the plan
files (``docs/maps/architecture/plan.json``).

Standard library, and the metric instrument beside this file, which reads YAML:
run it with the API's interpreter, as ``task docs:architecture`` does.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from architecture_code import (
    AGENTS,
    API,
    FileFacts,
    chat_routes,
    key_families,
    middlewares,
    model_slots,
    scan,
    startup_steps,
    storage_roots,
    stream_chunk_types,
)
from architecture_maps import read_maps
from architecture_readers import (
    Json,
    Tree,
    between,
    class_fields,
    compose_services,
    docline,
    enum_members,
    keys_built_by,
    leaves,
    literal_alias,
    method_calls,
    parsed,
    str_constants,
    zones_of,
)
from measure_metric_coverage import metric_definitions

WEB = "apps/web/src"
LOCALE = "apps/web/locales/fr/translation.json"
# Where the French locale keeps the labels two lists are held to.
JOB_LABELS = "settings.admin.scheduler.jobs"
SLOT_LABELS = "settings.admin.llmConfig.types"
# The counts that may truly be none: every service may run at each start, and
# every decision may have its own file.
MAY_BE_ZERO = frozenset({"optional_services", "adr_without_file"})
COMPOSE = "docker-compose.prod.yml"
OBSERVABILITY = "infrastructure/observability"
PROVIDERS = API + "infrastructure/llm/providers/adapter.py"

# The enums a sub-architecture lists: the table it feeds, the file, the class.
ENUMS = (
    ("draft_types", AGENTS + "drafts/models.py", "DraftType"),
    ("registry_types", AGENTS + "data_registry/models.py", "RegistryItemType"),
    ("error_codes", AGENTS + "tools/common.py", "ToolErrorCode"),
    ("capabilities", API + "domains/feature_switches/registry.py", "PlatformCapability"),
    ("hitl_types", AGENTS + "services/hitl/protocols.py", "HitlInteractionType"),
    ("connector_types", API + "domains/connectors/models.py", "ConnectorType"),
)
# The generated tables that are a plain list of names.
PLAIN_LISTS = (
    "dashboards",
    "alerts",
    "clients",
    "tool_families",
    "taxonomy",
    "manifest_fields",
    "param_fields",
    "draft_types",
    "registry_types",
    "error_codes",
    "capabilities",
    "hitl_types",
    "dashboard_sections",
    "firmware",
    "llm_slots",
    "sse_types",
    "connector_types",
    "workflows",
    "scripts_dirs",
)


@dataclass
class Measured:
    """The repository as the plan shows it.

    Attributes:
        maps: The living maps in French: layers, bricks, journeys, themes, decisions,
            the release (``version``, ``releaseDate``) and the repository address.
        domains: One row per folder of ``domains/`` (files, tables, routes).
        infra: One row per infrastructure module (path, what it says of itself).
        packages: One row per package of the agents domain.
        core: One row per entry of ``core/`` (path, what it says of itself).
        tables: One row per declared table (owner, file, referenced tables).
        services: One row per service of the production Compose file.
        jobs: One row per scheduled job, with its French label.
        zones: Files per zone of the repository.
        tables_by_key: The generated tables a sub-architecture may show, without
            their column titles.
        counts: Every count a page may quote, by name.
        problems: What a reader could not follow.
    """

    maps: Json = field(default_factory=dict)
    domains: list[Json] = field(default_factory=list)
    infra: list[Json] = field(default_factory=list)
    packages: list[Json] = field(default_factory=list)
    core: list[Json] = field(default_factory=list)
    tables: list[Json] = field(default_factory=list)
    services: list[Json] = field(default_factory=list)
    jobs: list[Json] = field(default_factory=list)
    zones: dict[str, int] = field(default_factory=dict)
    tables_by_key: dict[str, Json] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


@dataclass
class _Read:
    """What one pass over the repository read, before it becomes counts and tables.

    Attributes:
        lists: Every plain list, by the name of the table it feeds.
        families: The Redis key families, each with the scope it declares.
        scopes: The scopes a key family may declare, in order.
        storage_roots: One row per declared storage root.
        web: The folders of the web application, each with its TypeScript files.
    """

    lists: dict[str, list[str]]
    families: list[tuple[str, str]]
    scopes: list[str]
    storage_roots: list[list[str]]
    web: dict[str, list[tuple[str, int]]]


Facts = dict[str, FileFacts]


# ------------------------------------------------------------- the inventories


def _domains(tree: Tree, facts: Facts) -> list[Json]:
    rows: list[Json] = []
    for name in tree.folders(API + "domains"):
        read = [
            facts.get(path, FileFacts()) for path in tree.under(f"{API}domains/{name}", (".py",))
        ]
        rows.append(
            {
                "n": name,
                "files": len(read),
                "tables": sum(len(file.tables) for file in read),
                "routes": sum(file.endpoints for file in read),
            }
        )
    return rows


def _tables(facts: Facts) -> list[Json]:
    """One row per table: its owner is its domain, or its top folder outside the domains."""
    rows: list[Json] = []
    for path, file in facts.items():
        parts = path[len(API) :].split("/")
        owner = parts[1] if parts[0] == "domains" else parts[0]
        rows += [
            {"n": name, "d": owner, "f": path, "fk": references} for name, references in file.tables
        ]
    return sorted(rows, key=lambda row: str(row["n"]))


def _said(tree: Tree, path: str) -> str:
    """What a module says of itself, when the repository holds it."""
    return docline(tree.text(path)) if tree.has(path) else ""


def _entries(tree: Tree, folder: str) -> list[tuple[str, str, bool]]:
    """The modules of a package: (name, path, is a folder), private ones left out, by name."""
    found = [(name, f"{folder}/{name}", True) for name in tree.folders(folder)]
    found += [
        (name[:-3], f"{folder}/{name}", False)
        for name in tree.own(folder, (".py",))
        if not name.startswith("__")
    ]
    return sorted(found)


def _infra(tree: Tree) -> list[Json]:
    rows: list[Json] = []
    for name, path, is_folder in _entries(tree, API + "infrastructure"):
        said = _said(tree, f"{path}/__init__.py") if is_folder else _said(tree, path)
        files = len(tree.under(path, (".py",))) if is_folder else 1
        rows.append({"n": name, "p": path, "doc": said, "files": files})
    return rows


def _core(tree: Tree) -> list[Json]:
    return [
        {
            "n": name,
            "p": path,
            "doc": _said(tree, f"{path}/__init__.py") if is_folder else _said(tree, path),
        }
        for name, path, is_folder in _entries(tree, API + "core")
    ]


def _jobs(labels: dict[str, str], facts: Facts, problems: list[str]) -> list[Json]:
    """The scheduled jobs: the labels of the agenda, held to the jobs the code schedules."""
    scheduled = {job for file in facts.values() for job in file.jobs}
    if scheduled != set(labels):
        apart = sorted(scheduled ^ set(labels))[:6]
        problems.append(
            f"scheduled jobs: the code schedules {len(scheduled)}, the agenda labels "
            f"{len(labels)}; they do not meet on {apart}"
        )
    return [{"id": key, "label": label} for key, label in sorted(labels.items())]


def _bounded(domains: list[Json]) -> int:
    """The bounded contexts: every folder of ``domains/`` but the shared kernel."""
    return len([domain for domain in domains if domain["n"] != "shared"])


def _disagreements(maps: Json, domains: list[Json], infra: list[Json]) -> list[str]:
    """Where the repository and the living maps do not count the same things."""
    listed = len([decision for decision in maps["adrs"] if decision["file"]])
    bounded = _bounded(domains)
    said: list[str] = []
    if listed != maps["adrFiles"]:
        said.append(
            f"decisions: the maps list {listed} with a file, their facts hold {maps['adrFiles']}"
        )
    if bounded != maps["declaredDomains"]:
        said.append(
            f"domains: the repository holds {bounded}, the maps say {maps['declaredDomains']}"
        )
    if len(infra) != maps["declaredInfra"]:
        said.append(
            f"infrastructure: the repository holds {len(infra)}, "
            f"the maps say {maps['declaredInfra']}"
        )
    return said


def _branch(data: Json, dotted: str, problems: list[str]) -> Json:
    """One branch of a JSON object, by its dotted path; an empty one, and it is said, when gone."""
    found: object = data
    for key in dotted.split("."):
        found = found.get(key) if isinstance(found, dict) else None
    if not isinstance(found, dict):
        problems.append(f"{LOCALE}: {dotted} is gone")
        return {}
    return found


def _inventories(tree: Tree, labels: dict[str, str], facts: Facts, out: Measured) -> None:
    """The row-per-thing inventories, held to what the living maps declare."""
    out.domains = _domains(tree, facts)
    out.infra = _infra(tree)
    out.problems += _disagreements(out.maps, out.domains, out.infra)
    out.packages = [
        {"n": name, "files": len(tree.under(AGENTS + name, (".py",)))}
        for name in tree.folders(AGENTS.rstrip("/"))
    ]
    out.core = _core(tree)
    out.tables = _tables(facts)
    out.services = compose_services(tree.text(COMPOSE))
    out.jobs = _jobs(labels, facts, out.problems)
    out.zones = zones_of(tree.files)


# ------------------------------------------------------------------- the lists


def _fields(catalogue: str, class_name: str, problems: list[str]) -> list[str]:
    fields = class_fields(catalogue, class_name)
    if not fields:
        problems.append(f"catalogue: the fields of {class_name} were not read")
    return fields


def _code_lists(tree: Tree, problems: list[str]) -> dict[str, list[str]]:
    """The lists read in the server's code, one file or one folder each."""
    main_source = tree.text(API + "main.py")
    catalogue = tree.text(AGENTS + "registry/catalogue.py")
    taxonomy = keys_built_by(tree.text(AGENTS + "registry/domain_taxonomy.py"), "DomainConfig")
    taxonomy += keys_built_by(
        tree.text(AGENTS + "registry/program_domain_configs.py"), "DomainConfig"
    )
    clients = tree.own(API + "domains/connectors/clients", ("_client.py",))
    lists = {
        "lifespan": startup_steps(main_source, problems),
        "middlewares": middlewares(main_source, tree.text(API + "core/middleware.py"), problems),
        "chat_routes": chat_routes(tree.text(AGENTS + "api/router.py"), problems),
        "clients": sorted(name[:-3] for name in clients if not name.startswith("base_")),
        "tool_families": sorted(name[:-9] for name in tree.own(AGENTS + "tools", ("_tools.py",))),
        "taxonomy": sorted(set(taxonomy)),
        "manifest_fields": _fields(catalogue, "ToolManifest", problems),
        "param_fields": _fields(catalogue, "ParameterSchema", problems),
        "providers": literal_alias(tree.text(PROVIDERS), "ProviderType"),
    }
    if not lists["providers"]:
        problems.append(f"providers: ProviderType was not read in {PROVIDERS}")
    for name, rel, class_name in ENUMS:
        lists[name] = enum_members(tree.text(rel), class_name)
        if not lists[name]:
            problems.append(f"enum {class_name} not read in {rel}")
    return lists


def _task_names(taskfile: str) -> list[str]:
    """The tasks of a Taskfile: the keys of its ``tasks:`` section, up to the next section.

    A section starts with a key at the margin; a comment at the margin is a banner
    between two tasks, never the end of them.
    """
    section = between(taskfile, "\ntasks:\n", None) or ""
    own = re.split(r"^(?=[A-Za-z_])", section[len("\ntasks:\n") :], maxsplit=1, flags=re.M)[0]
    return re.findall(r"^  ([A-Za-z0-9:_-]+):\s*$", own, re.M)


def _surface_lists(tree: Tree) -> dict[str, list[str]]:
    """The lists read around the server: screens, dashboards, firmware, automation."""
    pages = WEB + "/app/[lng]"
    dashboards = tree.own(OBSERVABILITY + "/grafana/dashboards", (".json",))
    return {
        "dashboards": sorted(name[:-5] for name in dashboards),
        "alerts": re.findall(
            r"^\s*- alert:\s*(\w+)",
            tree.text(OBSERVABILITY + "/prometheus/alerts-core.yml"),
            re.M,
        ),
        "public_pages": [d for d in tree.folders(pages) if d not in ("dashboard", "(auth)")],
        "auth_pages": tree.folders(pages + "/(auth)"),
        "dashboard_sections": tree.folders(pages + "/dashboard"),
        "firmware": tree.folders("devices/companion/components"),
        "workflows": sorted(tree.own(".github/workflows", (".yml", ".yaml"))),
        "tasks": _task_names(tree.text("Taskfile.yml")),
        "scripts_dirs": tree.folders("scripts"),
    }


def _web_folders(tree: Tree) -> dict[str, list[tuple[str, int]]]:
    def counted(folder: str) -> list[tuple[str, int]]:
        return [
            (name, len(tree.under(f"{folder}/{name}", (".ts", ".tsx"))))
            for name in tree.folders(folder)
        ]

    return {
        "web_src": counted(WEB),
        "web_components": counted(WEB + "/components"),
        "web_lib": counted(WEB + "/lib"),
    }


# ---------------------------------------------------------- counts and tables


def _calls(tree: Tree, path: str, method: str, problems: list[str]) -> int:
    """How many times one file calls ``x.method(...)``; none at all is said."""
    module = parsed(tree.text(path), path, problems)
    found = method_calls(module, method) if module else 0
    if not found:
        problems.append(f"{path}: no call to {method}() was read")
    return found


def _own(tree: Tree, folder: str, suffixes: tuple[str, ...]) -> int:
    """The source files directly inside a folder: no test, no private module."""
    names = tree.own(folder, suffixes)
    return len([name for name in names if ".test." not in name and not name.startswith("__")])


def _starting(names: list[str], prefix: str) -> int:
    """How many names start with a prefix."""
    return len([name for name in names if name.startswith(prefix)])


def _built(facts: Facts, constructor: str) -> int:
    """How many times the server's code calls one counted constructor."""
    return sum(file.built.get(constructor, 0) for file in facts.values())


def _metrics(tree: Tree, problems: list[str]) -> int:
    """The Prometheus metrics the code defines, by the repository's own instrument.

    The instrument refuses a tree it cannot parse whole: its refusal is said.
    """
    try:
        return len(metric_definitions(tree.root / API))
    except RuntimeError as refusal:
        problems.append(f"metrics: {refusal}")
        return 0


def _counts(tree: Tree, out: Measured, read: _Read, facts: Facts, locale: Json) -> dict[str, int]:
    """Every count a page may quote. The order is the order the page receives."""
    maps, lists, problems = out.maps, read.lists, out.problems
    core = API + "core"
    tests = [path.rsplit("/", 1)[-1] for path in tree.under("apps/api/tests", (".py",))]
    optional = len([service for service in out.services if service["profile"]])
    return {
        "domains": _bounded(out.domains),
        "infra": len(out.infra),
        "adr": maps["adrFiles"],
        "adr_without_file": len([a for a in maps["adrs"] if not a["file"]]),
        "migrations": _own(tree, "apps/api/alembic/versions", (".py",)),
        "tables": len(out.tables),
        "routers": _calls(tree, API + "api/v1/routes.py", "include_router", problems),
        "routes": sum(file.endpoints for file in facts.values()),
        "prompts": len(tree.under(AGENTS + "prompts/v1")),
        "dashboards": len(lists["dashboards"]),
        "alerts": len(lists["alerts"]),
        "runbooks": len(tree.under("docs/runbooks", (".md",))),
        "metrics": _metrics(tree, problems),
        "api_tests": _starting(tests, "test_"),
        "web_tests": len(tree.under(WEB, (".test.ts", ".test.tsx"))),
        "web_journeys": len(tree.under("apps/web/e2e", (".spec.ts",))),
        "dashboard_sections": len(lists["dashboard_sections"]),
        "graph_nodes": _calls(tree, AGENTS + "graph.py", "add_node", problems),
        "providers": len(lists["providers"]),
        "core_services": len(out.services) - optional,
        "optional_services": optional,
        "services": len(out.services),
        "tech_bricks": len(maps["bricks"]),
        "func_bricks": len(maps["fbricks"]),
        "layers": len(maps["layers"]),
        "groups": len(maps["groups"]),
        "flows": len(maps["flows"]),
        "fflows": len(maps["fflows"]),
        "locales": len(tree.folders("apps/web/locales")),
        "locale_keys": leaves(locale),
        "jobs": len(out.jobs),
        "lifespan": len(lists["lifespan"]),
        "middlewares": len(lists["middlewares"]),
        "tool_families": len(lists["tool_families"]),
        "tool_manifests": _built(facts, "ToolManifest"),
        "agent_manifests": _built(facts, "AgentManifest"),
        "taxonomy": len(lists["taxonomy"]),
        "semantic_types": _built(facts, "SemanticType"),
        "manifest_fields": len(lists["manifest_fields"]),
        "draft_types": len(lists["draft_types"]),
        "registry_types": len(lists["registry_types"]),
        "error_codes": len(lists["error_codes"]),
        "capabilities": len(lists["capabilities"]),
        "config_modules": _own(tree, core + "/config", (".py",)),
        "i18n_modules": _starting([*tree.folders(core), *tree.own(core)], "i18n"),
        "core_entries": len(out.core),
        "agents_packages": len(out.packages),
        "agents_files": len(tree.under(AGENTS.rstrip("/"), (".py",))),
        "api_files": len(tree.under(API.rstrip("/"), (".py",))),
        "web_files": len(tree.under(WEB, (".ts", ".tsx"))),
        "connector_clients": len(lists["clients"]),
        "firmware": len(lists["firmware"]),
        "llm_slots": len(lists["llm_slots"]),
        "key_families": len(read.families),
        "key_scopes": len(read.scopes),
        "storage_roots": len(read.storage_roots),
        "sse_types": len(lists["sse_types"]),
        "connector_types": len(lists["connector_types"]),
        "workflows": len(lists["workflows"]),
        "tasks": len(lists["tasks"]),
        "web_components": len(read.web["web_components"]),
        "web_lib": len(read.web["web_lib"]),
        "web_hooks": _own(tree, WEB + "/hooks", (".ts", ".tsx")),
        "web_stores": _own(tree, WEB + "/stores", (".ts", ".tsx")),
        "web_folders": sum(len(rows) for rows in read.web.values()),
    }


def _silences(lists: dict[str, list[str]], counts: dict[str, int]) -> list[str]:
    """What came back empty: a list nothing was read into, a count of zero.

    A source that moved gives an empty list and a zero where a number was: the
    page would then state it. Only the counts of ``MAY_BE_ZERO`` can truly be none.
    """
    said = [
        f"list {name}: nothing was read (its source moved, or its reader no longer finds it)"
        for name, items in lists.items()
        if not items
    ]
    said += [
        f"count {name}: zero (its source moved, or its reader no longer finds it)"
        for name, count in counts.items()
        if not count and name not in MAY_BE_ZERO
    ]
    return said


def _numbered(steps: list[str]) -> Json:
    return {"rows": [[str(index + 1), step] for index, step in enumerate(steps)], "mono": [1]}


def _counted(rows: list[tuple[str, int]]) -> Json:
    return {"chips": [f"{name} · {count}" for name, count in rows]}


def _generated_tables(out: Measured, read: _Read) -> dict[str, Json]:
    """The tables a sub-architecture may show, by the key a plan file names.

    A table is a plain list (``chips``) or rows; the titles of its columns are
    words of the page, kept in ``plan.json``.
    """
    lists = read.lists
    by_scope: dict[str, list[str]] = {}
    for family, scope in read.families:
        by_scope.setdefault(scope, []).append(family)
    tables: dict[str, Json] = {name: {"chips": lists[name]} for name in PLAIN_LISTS}
    tables["public_pages"] = {"chips": lists["public_pages"] + lists["auth_pages"]}
    tables["jobs"] = {"rows": [[job["id"], job["label"]] for job in out.jobs], "mono": [0]}
    tables["lifespan"] = _numbered(lists["lifespan"])
    tables["middlewares"] = _numbered(lists["middlewares"])
    tables["chat_routes"] = {"rows": [[route] for route in lists["chat_routes"]], "mono": [0]}
    tables["services"] = {
        "rows": [
            [s["n"], s["image"], s["profile"], ", ".join(s["nets"]), ", ".join(s["ports"])]
            for s in out.services
        ],
        "mono": [0, 1, 4],
        # The column whose empty cell means: every start runs this service.
        "core": 2,
    }
    tables["key_families"] = {
        "rows": [
            [
                scope.lower(),
                str(len(by_scope.get(scope, []))),
                ", ".join(sorted(by_scope.get(scope, []))),
            ]
            for scope in read.scopes
        ],
        "mono": [0, 2],
    }
    tables["storage_roots"] = {"rows": read.storage_roots, "mono": [0]}
    tables["web_src"] = {
        "rows": [
            [name, f"{count:,}".replace(",", "\u202f")] for name, count in read.web["web_src"]
        ],
        "mono": [0],
    }
    tables["web_components"] = _counted(read.web["web_components"])
    tables["web_lib"] = _counted(read.web["web_lib"])
    return tables


def measure(tree: Tree) -> Measured:
    """Measure the repository for the architecture plan.

    Args:
        tree: The files of the repository.

    Returns:
        Everything the plan shows of it, and what could not be read.
    """
    out = Measured()
    problems = out.problems
    out.maps = read_maps(tree)
    locale = tree.json(LOCALE)
    constants = str_constants(tree.text(API + "core/constants.py"))
    facts = scan(tree, constants, problems)
    _inventories(tree, _branch(locale, JOB_LABELS, problems), facts, out)

    lists = {**_code_lists(tree, problems), **_surface_lists(tree)}
    lists["llm_slots"] = model_slots(
        tree.text(API + "domains/llm_config/constants.py"),
        set(_branch(locale, SLOT_LABELS, problems)),
        constants,
        problems,
    )
    lists["sse_types"] = stream_chunk_types(tree.text(AGENTS + "api/schemas.py"), problems)
    families, scopes = key_families(
        tree.text(API + "infrastructure/cache/key_families.py"), constants, problems
    )
    read = _Read(
        lists=lists,
        families=families,
        scopes=scopes,
        storage_roots=storage_roots(tree.text(API + "core/storage_roots.py"), problems),
        web=_web_folders(tree),
    )
    out.counts = _counts(tree, out, read, facts, locale)
    problems += _silences(lists, out.counts)
    out.tables_by_key = _generated_tables(out, read)
    return out
