"""Compose layer selection and override rendering contract (B04/B05/B15).

- the base+install prefix is EXACTLY the two ``-f`` layers, each argv
  element distinct — never a joined filename;
- the generated override always carries the seed-bundle digest, and only
  the fresh-start candidate arms ``APPLY_SEEDS=true``;
- LAN republises the web port with a Compose ``!override`` list; proxy adds
  no ports; only Caddy exposure adds the ``caddy`` service (80/443, named
  volumes, read-only generated Caddyfile);
- observability/skill layers appear only when selected;
- prebuilt appends the digest-only image lock and ``--no-build``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from scripts.install.compose import (
    SKILL_SANDBOX_LOCAL_IMAGE,
    build_invocation,
    locked_services,
    render_caddyfile,
    render_install_override,
    up_suffix,
)
from scripts.install.model import Exposure, InstallMode, PublicAnswers
from scripts.install.ntfy import NTFY_HOST_PORT

DIGEST = "a" * 64


class _OverrideLoader(yaml.SafeLoader):
    """Understands the Compose `!override` tag (Compose >= 2.24.4)."""


_OverrideLoader.add_constructor(
    "!override", lambda loader, node: loader.construct_sequence(node)
)


def _public(
    exposure: Exposure = Exposure.LAN,
    *,
    mode: InstallMode = InstallMode.LOCAL,
    observability: bool = False,
    skill_sandbox: bool = False,
    web_search: bool = False,
    ntfy_server: bool = False,
) -> PublicAnswers:
    return PublicAnswers(
        language="en",
        mode=mode,
        exposure=exposure,
        admin_email="admin@ops.tld",
        admin_name="Ops",
        default_language="fr",
        observability=observability,
        skill_sandbox=skill_sandbox,
        web_search=web_search,
        ntfy_server=ntfy_server,
        ntfy_domain=(
            "ntfy.example.org" if ntfy_server and exposure is not Exposure.LAN else None
        ),
        server_host="192.168.1.50" if exposure is Exposure.LAN else None,
        web_domain=None if exposure is Exposure.LAN else "lia.example.org",
        api_domain=None if exposure is Exposure.LAN else "api.example.org",
        caddy_email="acme@example.org" if exposure is Exposure.CADDY else None,
        manifest_path=None,
    )


def _render(public: PublicAnswers, *, seed_intent: bool = True, **kwargs: object) -> dict:
    text = render_install_override(
        public, seed_intent=seed_intent, seed_bundle_sha256=DIGEST, **kwargs
    )
    return yaml.load(text, Loader=_OverrideLoader)


def _api_env(parsed: dict) -> dict[str, str]:
    entries = parsed["services"]["api"]["environment"]
    return dict(entry.split("=", 1) for entry in entries)


def test_base_install_prefix_is_exactly_two_distinct_layers() -> None:
    invocation = build_invocation(_public(), root=Path("."))
    prefix = invocation.prefix()
    assert prefix[:2] == ["docker", "compose"]
    tail = prefix[2:]
    assert tail == [
        "-f",
        "docker-compose.prod.yml",
        "-f",
        "docker-compose.install.yml",
    ]


def test_override_always_carries_the_digest_and_seed_intent_gates_apply() -> None:
    armed = _api_env(_render(_public(), seed_intent=True))
    disarmed = _api_env(_render(_public(), seed_intent=False))
    assert armed["APPLY_SEEDS"] == "true"
    assert disarmed["APPLY_SEEDS"] == "false"
    assert armed["SEED_BUNDLE_SHA256"] == DIGEST
    assert disarmed["SEED_BUNDLE_SHA256"] == DIGEST


def test_lan_overrides_the_web_port_list() -> None:
    text = render_install_override(
        _public(Exposure.LAN), seed_intent=True, seed_bundle_sha256=DIGEST
    )
    assert "!override" in text
    parsed = yaml.load(text, Loader=_OverrideLoader)
    assert parsed["services"]["web"]["ports"] == ["3000:3000"]
    assert "caddy" not in parsed["services"]
    # The API port stays loopback-only (base file): no api ports override.
    assert "ports" not in parsed["services"]["api"]


def test_proxy_adds_no_ports_and_no_caddy() -> None:
    parsed = _render(_public(Exposure.PROXY))
    assert "ports" not in parsed["services"].get("web", {})
    assert "caddy" not in parsed["services"]


def test_caddy_exposure_owns_the_caddy_service_and_volumes() -> None:
    parsed = _render(_public(Exposure.CADDY))
    caddy = parsed["services"]["caddy"]
    assert caddy["image"] == "${LIA_CADDY_IMAGE:-caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0}"
    assert set(caddy["ports"]) == {"80:80", "443:443"}
    volumes = caddy["volumes"]
    assert "./infrastructure/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" in volumes
    assert any(v.startswith("caddy_data:") for v in volumes)
    assert any(v.startswith("caddy_config:") for v in volumes)
    assert set(parsed["volumes"]) == {"caddy_data", "caddy_config"}


def test_sandbox_prebuilt_pins_the_releases_sandbox_image() -> None:
    """The sandbox runs on its OWN image, pinned by digest (ADR-327 lot 2)."""
    sandbox_reference = f"ghcr.io/o/r/sandbox@sha256:{DIGEST}"
    env = _api_env(
        _render(
            _public(skill_sandbox=True, mode=InstallMode.PREBUILT),
            sandbox_image=sandbox_reference,
        )
    )
    assert env["SKILLS_SCRIPT_SANDBOX_IMAGE"] == sandbox_reference


def test_the_local_sandbox_tag_is_the_base_files_fallback() -> None:
    """A local build tags the image the base file falls back to — one name."""
    base = (Path(__file__).resolve().parents[3] / "docker-compose.prod.yml").read_text(
        encoding="utf-8"
    )
    assert (
        "SKILLS_SCRIPT_SANDBOX_IMAGE=${LIA_SKILL_SANDBOX_IMAGE:-"
        f"{SKILL_SANDBOX_LOCAL_IMAGE}}}" in base
    )


def test_layer_selection_follows_the_choices() -> None:
    plain = build_invocation(_public(), root=Path("."))
    assert plain.profiles == ()
    assert [p.name for p in plain.files] == [
        "docker-compose.prod.yml",
        "docker-compose.install.yml",
    ]

    rich = build_invocation(
        _public(observability=True, skill_sandbox=True), root=Path(".")
    )
    assert rich.profiles == ("observability",)
    assert [p.name for p in rich.files] == [
        "docker-compose.prod.yml",
        "docker-compose.install.yml",
        "docker-compose.skill-sandbox.yml",
    ]


def test_prebuilt_appends_the_image_lock_layer_and_no_build() -> None:
    prebuilt = build_invocation(
        _public(mode=InstallMode.PREBUILT), root=Path(".")
    )
    assert [p.name for p in prebuilt.files] == [
        "docker-compose.prod.yml",
        "docker-compose.install.yml",
        "docker-compose.images.yml",
    ]
    assert "--no-build" in up_suffix(prebuilt)
    assert "--no-build" not in up_suffix(build_invocation(_public(), root=Path(".")))


def test_up_suffix_never_joins_arguments() -> None:
    for suffix in (
        up_suffix(build_invocation(_public(), root=Path("."))),
        up_suffix(build_invocation(_public(mode=InstallMode.PREBUILT), root=Path("."))),
    ):
        assert all(" " not in arg for arg in suffix), suffix


def test_caddyfile_renders_both_vhosts_and_acme_email() -> None:
    rendered = render_caddyfile(_public(Exposure.CADDY))
    assert "lia.example.org" in rendered
    assert "api.example.org" in rendered
    assert "acme@example.org" in rendered
    assert "reverse_proxy web:3000" in rendered
    assert "reverse_proxy api:8000" in rendered


def test_caddyfile_requires_the_caddy_exposure() -> None:
    with pytest.raises(ValueError):
        render_caddyfile(_public(Exposure.LAN))


def test_locked_services_match_the_dependency_catalogue_and_base_file() -> None:
    import json

    from scripts.install.compose import locked_services
    from scripts.install.tests.conftest import REPO_ROOT

    catalogue = {
        entry["service"]
        for entry in json.loads(
            (REPO_ROOT / "scripts/install/self_host_dependencies.json").read_text(
                encoding="utf-8"
            )
        )
    }
    full = locked_services(
        _public(
            Exposure.CADDY,
            mode=InstallMode.PREBUILT,
            observability=True,
            web_search=True,
            ntfy_server=True,
        )
    )
    # The browser service runs the API image (ADR-059 amendment (h)): locked, never catalogued.
    assert set(full) == catalogue | {"api", "web", "browser"}
    lan = locked_services(_public(Exposure.LAN, mode=InstallMode.PREBUILT))
    assert "caddy" not in lan
    assert not any(s in lan for s in ("grafana", "prometheus", "searxng", "ntfy"))


def test_a_prebuilt_install_pins_the_browser_service_to_the_api_digest() -> None:
    """A release builds no browser image: the lock gives the service the API's own digest."""
    from scripts.install.manifest import render_image_lock
    from scripts.install.tests.render_compose_matrix import _fixture_manifest

    public = _public(Exposure.LAN, mode=InstallMode.PREBUILT)
    services = locked_services(public)
    assert {"browser", "browser-egress"} <= set(services)
    manifest = _fixture_manifest(tuple(s for s in services if s != "browser"))
    lock = render_image_lock(manifest, services)
    api_reference = next(i.reference for i in manifest.images if i.service == "api")
    assert f"  browser:\n    image: {api_reference}\n" in lock
    assert "  browser-egress:\n    image: " in lock


def test_the_instance_ntfy_server_starts_its_profile_on_a_pinned_image() -> None:
    # ADR-391: off unless the operator asks; on, a prebuilt install pins its image.
    on = _public(Exposure.LAN, mode=InstallMode.PREBUILT, ntfy_server=True)
    off = _public(Exposure.LAN, mode=InstallMode.PREBUILT)
    assert "ntfy" in build_invocation(on, root=Path(".")).profiles
    assert "ntfy" not in build_invocation(off, root=Path(".")).profiles
    assert "ntfy" in locked_services(on)
    assert "ntfy" not in locked_services(off)


def test_a_lan_ntfy_server_is_published_to_the_network_beside_the_web() -> None:
    # The base file publishes loopback only, as for the web: phones on the LAN
    # reach the server on the host, a proxy or Caddy reaches it from the host.
    parsed = _render(_public(Exposure.LAN, ntfy_server=True))
    assert parsed["services"]["ntfy"]["ports"] == [f"{NTFY_HOST_PORT}:80"]
    for exposure in (Exposure.PROXY, Exposure.CADDY):
        assert "ntfy" not in _render(_public(exposure, ntfy_server=True))["services"]
    assert "ntfy" not in _render(_public(Exposure.LAN))["services"]


def test_the_base_file_publishes_ntfy_on_the_installers_port_loopback_only() -> None:
    from scripts.install.compose import BASE_COMPOSE
    from scripts.install.tests.conftest import REPO_ROOT

    services = yaml.safe_load((REPO_ROOT / BASE_COMPOSE).read_text(encoding="utf-8"))["services"]
    assert services["ntfy"]["ports"] == [f"127.0.0.1:{NTFY_HOST_PORT}:80"]


def test_caddy_serves_the_ntfy_domain_only_when_the_server_runs() -> None:
    served = render_caddyfile(_public(Exposure.CADDY, ntfy_server=True))
    assert re.search(r"^ntfy\.example\.org \{\n\treverse_proxy ntfy:80\n\}$", served, re.M)
    assert "lia.example.org" in served and "api.example.org" in served
    alone = render_caddyfile(_public(Exposure.CADDY))
    assert "ntfy" not in alone


def test_the_instance_web_search_starts_its_profile_on_a_pinned_image() -> None:
    # ADR-382: the answer selects the `searxng` profile of the base file, and a
    # prebuilt install pins its image like any other service it starts.
    on = _public(Exposure.LAN, mode=InstallMode.PREBUILT, web_search=True)
    off = _public(Exposure.LAN, mode=InstallMode.PREBUILT)
    assert "searxng" in build_invocation(on, root=Path(".")).profiles
    assert "searxng" not in build_invocation(off, root=Path(".")).profiles
    assert "searxng" in locked_services(on)
    assert "searxng" not in locked_services(off)


def test_every_profile_names_exactly_the_services_it_starts() -> None:
    # Turning a profile off stops these by name, since Compose never counts a
    # disabled profile's containers as orphans: a name missing here keeps a
    # container running, a name that is not a service fails the `rm`.
    from scripts.install.compose import BASE_COMPOSE, PROFILE_SERVICES
    from scripts.install.tests.conftest import REPO_ROOT

    services = yaml.safe_load((REPO_ROOT / BASE_COMPOSE).read_text(encoding="utf-8"))["services"]
    for profile, names in PROFILE_SERVICES.items():
        declared = {
            name for name, spec in services.items() if profile in (spec.get("profiles") or [])
        }
        assert set(names) == declared, profile
    for observability in (False, True):
        for web_search in (False, True):
            for ntfy_server in (False, True):
                invocation = build_invocation(
                    _public(
                        observability=observability,
                        web_search=web_search,
                        ntfy_server=ntfy_server,
                    ),
                    root=Path("."),
                )
                assert set(invocation.profiles) <= set(PROFILE_SERVICES)
