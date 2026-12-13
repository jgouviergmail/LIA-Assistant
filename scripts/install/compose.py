"""Compose layer selection and generated-override rendering (B04/B05/B15).

The generated ``docker-compose.install.yml`` is the ONLY writer of
install-specific Compose state: seed gating (always the digest, APPLY_SEEDS
armed only for the fresh start), LAN port republication (``!override`` list,
Compose >= 2.24.4), and — exclusively under the Caddy exposure — the
``caddy`` service with its named volumes and the generated read-only
Caddyfile. YAML is rendered as plain text: the wizard is stdlib-only.
"""

from __future__ import annotations

import string
from pathlib import Path

from scripts.install.model import (
    ComposeInvocation,
    Exposure,
    InstallMode,
    PublicAnswers,
)
from scripts.install.ntfy import NTFY_HOST_PORT

BASE_COMPOSE = "docker-compose.prod.yml"
INSTALL_COMPOSE = "docker-compose.install.yml"
IMAGES_COMPOSE = "docker-compose.images.yml"
SKILL_SANDBOX_COMPOSE = "docker-compose.skill-sandbox.yml"
#: The tag a LOCAL build gives the skill sandbox image (ADR-327 lot 2) — the
#: base file's fallback for SKILLS_SCRIPT_SANDBOX_IMAGE, held equal by a test.
SKILL_SANDBOX_LOCAL_IMAGE = "lia-skill-sandbox:local"
#: Its build, relative to the install root: context, then Dockerfile.
SKILL_SANDBOX_BUILD = ("apps/api", "apps/api/Dockerfile.sandbox")

_CADDYFILE_TEMPLATE_RELPATH = ("infrastructure", "caddy", "Caddyfile.template")
#: The ntfy server's site, appended when the instance runs one (ADR-391).
_CADDYFILE_NTFY_TEMPLATE_RELPATH = ("infrastructure", "caddy", "Caddyfile.ntfy.template")


def build_invocation(
    public: PublicAnswers, *, root: Path, project_name: str | None = None
) -> ComposeInvocation:
    """Select the exact Compose layers and profiles for these answers."""
    files = [root / BASE_COMPOSE, root / INSTALL_COMPOSE]
    if public.skill_sandbox:
        files.append(root / SKILL_SANDBOX_COMPOSE)
    if public.mode is InstallMode.PREBUILT:
        files.append(root / IMAGES_COMPOSE)
    profiles: list[str] = []
    if public.observability:
        profiles.append("observability")
    if public.web_search:
        profiles.append("searxng")
    if public.ntfy_server:
        profiles.append("ntfy")
    return ComposeInvocation(
        files=tuple(files),
        profiles=tuple(profiles),
        mode=public.mode,
        project_name=project_name,
        env={"LIA_INSTALL_CADDY": "1" if public.exposure is Exposure.CADDY else ""},
    )


#: Dependency services always started (no profile) in the base file.
BASE_DEPENDENCY_SERVICES: tuple[str, ...] = ("postgres", "postgres-backup", "redis")
#: The browser agent's core services (ADR-059 amendment (h)): ``browser`` runs the API's
#: image under its own entrypoint, ``browser-egress`` its pinned egress proxy. Both start
#: with every install, so a prebuilt install pins them like the API and the base services.
BROWSER_SERVICES: tuple[str, ...] = ("browser", "browser-egress")

#: Dependency services behind the ``observability`` profile in the base file.
OBSERVABILITY_SERVICES: tuple[str, ...] = (
    "tempo",
    "prometheus",
    "alertmanager",
    "blackbox-exporter",
    "grafana",
    "loki",
    "promtail",
    "node-exporter",
    "cadvisor",
    "postgres-exporter",
    "redis-exporter",
    "portainer",
)

#: The instance's keyless web search (ADR-382), behind the ``searxng`` profile.
WEB_SEARCH_SERVICES: tuple[str, ...] = ("searxng",)

#: The instance's own ntfy server (ADR-391), behind the ``ntfy`` profile.
NTFY_SERVICES: tuple[str, ...] = ("ntfy",)

#: The services each optional profile starts. Compose never counts a disabled
#: profile's containers as orphans, so turning a profile off must stop these by
#: name; a test holds every profile :func:`build_invocation` emits here.
PROFILE_SERVICES: dict[str, tuple[str, ...]] = {
    "observability": OBSERVABILITY_SERVICES,
    "searxng": WEB_SEARCH_SERVICES,
    "ntfy": NTFY_SERVICES,
}

#: The generated Caddyfile Caddy reads once at start (bind-mounted, no watch).
CADDYFILE_NAME = "Caddyfile"


def locked_services(public: PublicAnswers) -> tuple[str, ...]:
    """Exact service names the prebuilt image lock must pin for these answers.

    Passing the selected layers' own names (never a superset) keeps the lock
    from introducing Caddy into a LAN/proxy scenario.
    """
    services = ["api", "web", *BROWSER_SERVICES, *BASE_DEPENDENCY_SERVICES]
    if public.observability:
        services.extend(OBSERVABILITY_SERVICES)
    if public.web_search:
        services.extend(WEB_SEARCH_SERVICES)
    if public.ntfy_server:
        services.extend(NTFY_SERVICES)
    if public.exposure is Exposure.CADDY:
        services.append("caddy")
    return tuple(services)


def up_suffix(invocation: ComposeInvocation) -> list[str]:
    """``up`` arguments after the prefix; prebuilt NEVER builds."""
    suffix = ["up", "-d", "--remove-orphans"]
    if invocation.mode is InstallMode.PREBUILT:
        suffix.append("--no-build")
    return suffix


def render_install_override(
    public: PublicAnswers,
    *,
    seed_intent: bool,
    seed_bundle_sha256: str,
    sandbox_image: str | None = None,
) -> str:
    """Render ``docker-compose.install.yml`` for these answers.

    Args:
        public: Validated public answers.
        seed_intent: True ONLY for the fresh-start candidate; the installer
            rewrites the file with False right after the first ``/ready``.
        seed_bundle_sha256: Always carried — the entrypoint refuses to seed
            under a divergent identity.
        sandbox_image: Locked reference of the release's sandbox image
            (required when the sandbox is enabled in prebuilt mode, where the
            base file's ``lia-skill-sandbox:local`` fallback is a tag a
            prebuilt host never builds — ADR-327 lot 2).
    """
    lines = [
        "# Generated by the LIA installer (ADR-215) — do not edit by hand.",
        "services:",
        "  api:",
        "    environment:",
        f"      - APPLY_SEEDS={'true' if seed_intent else 'false'}",
        f"      - SEED_BUNDLE_SHA256={seed_bundle_sha256}",
    ]
    if sandbox_image is not None:
        lines.append(f"      - SKILLS_SCRIPT_SANDBOX_IMAGE={sandbox_image}")
    if public.exposure is Exposure.LAN:
        lines += [
            "  web:",
            "    ports: !override",
            # The base file publishes loopback-only; LAN must serve the
            # network. Only the web port opens — the API stays loopback
            # (browsers reach it same-origin through the web proxy).
            '      - "3000:3000"',
        ]
        if public.ntfy_server:
            # Phones on the network subscribe to the ntfy server on the host,
            # as browsers reach the web (ADR-391).
            lines += [
                "  ntfy:",
                "    ports: !override",
                f'      - "{NTFY_HOST_PORT}:80"',
            ]
    if public.exposure is Exposure.CADDY:
        lines += [
            "  caddy:",
            "    image: ${LIA_CADDY_IMAGE:-caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0}",
            "    container_name: lia-caddy-prod",
            "    restart: unless-stopped",
            "    ports:",
            '      - "80:80"',
            '      - "443:443"',
            "    volumes:",
            "      - ./infrastructure/caddy/Caddyfile:/etc/caddy/Caddyfile:ro",
            "      - caddy_data:/data",
            "      - caddy_config:/config",
            "    depends_on:",
            "      - web",
            "      - api",
            "    networks:",
            "      - lia-network",
            "volumes:",
            "  caddy_data:",
            "  caddy_config:",
        ]
    return "\n".join(lines) + "\n"


def render_caddyfile(public: PublicAnswers, *, template_root: Path | None = None) -> str:
    """Render the generated Caddyfile from the repository templates.

    The ntfy server's site follows the application's when the instance runs one.
    """
    if public.exposure is not Exposure.CADDY:
        raise ValueError("caddyfile_requires_caddy_exposure")
    if template_root is None:
        template_root = Path(__file__).resolve().parents[2]
    sites = [
        _substitute(
            template_root,
            _CADDYFILE_TEMPLATE_RELPATH,
            WEB_DOMAIN=str(public.web_domain),
            API_DOMAIN=str(public.api_domain),
            CADDY_EMAIL=str(public.caddy_email),
        )
    ]
    if public.ntfy_server:
        sites.append(
            _substitute(
                template_root,
                _CADDYFILE_NTFY_TEMPLATE_RELPATH,
                NTFY_DOMAIN=str(public.ntfy_domain),
            )
        )
    return "\n".join(sites)


def _substitute(root: Path, relpath: tuple[str, ...], **values: str) -> str:
    template = string.Template(root.joinpath(*relpath).read_text(encoding="utf-8"))
    return template.substitute(**values)
