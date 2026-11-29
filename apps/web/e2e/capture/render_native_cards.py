"""Generate public capture fixtures through the production HTML renderer.

Run with the backend virtualenv. No provider, account, backend server or .env
is needed. All payloads below are fictional; socket connections are forbidden.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from datetime import datetime
from unittest.mock import patch

FIXTURE_TIME = "2026-10-12T07:30:00Z"


def event(title: str, start: str, end: str, location: str, description: str) -> dict:
    """A complete synthetic Calendar event in the real provider wire shape."""
    return {
        "id": title.lower().replace(" ", "-"),
        "summary": title,
        "start": {"dateTime": start, "timeZone": "Europe/Paris"},
        "end": {"dateTime": end, "timeZone": "Europe/Paris"},
        "location": location,
        "description": description,
        "status": "confirmed",
        "visibility": "private",
        "transparency": "opaque",
        "htmlLink": "https://example.test/calendar/" + title.lower().replace(" ", "-"),
        "organizer": {"displayName": "Morgan Demo", "email": "morgan@example.test"},
        "attendees": [
            {
                "displayName": "Alex Demo",
                "email": "alex@example.test",
                "self": True,
                "responseStatus": "accepted",
            },
            {
                "displayName": "Morgan Demo",
                "email": "morgan@example.test",
                "responseStatus": "accepted",
                "organizer": True,
            },
            {
                "displayName": "Sam Demo",
                "email": "sam@example.test",
                "responseStatus": "tentative",
            },
        ],
        "reminders": {
            "useDefault": False,
            "overrides": [{"method": "popup", "minutes": 15}],
        },
        "guestsCanModify": False,
        "guestsCanInviteOthers": True,
        "guestsCanSeeOtherGuests": True,
    }


def payloads() -> dict:
    agenda = [
        event(
            "Design review",
            "2026-10-12T10:00:00+02:00",
            "2026-10-12T11:00:00+02:00",
            "Demo Studio — meeting room A",
            "Review the new concept, collect feedback and agree on the next design iteration. Bring the annotated prototype and the accessibility checklist.",
        ),
        event(
            "Project check-in",
            "2026-10-12T14:30:00+02:00",
            "2026-10-12T15:00:00+02:00",
            "Video call",
            "Share progress, surface blockers and confirm the owners of this week’s follow-ups. Demonstration meeting; no invitation has been sent.",
        ),
    ]
    files = [
        {
            "id": "proof-brief",
            "name": "Launch plan.pdf",
            "mimeType": "application/pdf",
            "size": 420000,
            "modifiedTime": "2026-10-09T12:00:00Z",
            "owners": [
                {"displayName": "Alex Demo", "emailAddress": "alex@example.test"}
            ],
            "shared": True,
            "webViewLink": "https://example.test/documents/launch-plan",
            "parentPath": "Project Atlas / Planning",
            "description": "Approved scope and launch checklist. Target delivery: 19 October. Supplier confirmation is still required.",
        },
    ]
    email = {
        "id": "proof-supplier-date",
        "_provider": "microsoft",
        "webLink": "https://example.test/mail/supplier-date",
        "from": {"name": "Studio North", "email": "studio@example.test"},
        "to": [{"name": "Alex Demo", "email": "alex@example.test"}],
        "subject": "Supplier delivery — updated schedule",
        "date": "2026-10-12T05:10:00Z",
        "snippet": "We can confirm delivery on 22 October, subject to your approval. We hold the slot until 17:00 today.",
        "body": "Hello Alex,\n\nWe can confirm delivery on 22 October, subject to your approval. We hold the slot until 17:00 today; after that, the next window opens on 29 October. The agreed scope and checklist remain unchanged.\n\nThank you,\nStudio North",
        "labelIds": ["INBOX"],
        "unread": False,
        "threadCount": 2,
    }
    review = event(
        "Atlas launch review",
        "2026-10-12T10:00:00+02:00",
        "2026-10-12T10:30:00+02:00",
        "Demo Studio — meeting room A",
        "Confirm the supplier delivery date: the brief targets 19 October; the supplier proposes 22 October. Review Morgan’s revised launch checklist before sharing a commitment.",
    )
    return {
        "publicAgenda": {"events": agenda},
        "dossier": {
            "files": {"files": files},
            "emails": {"emails": [email]},
        },
        "meetingContext": {"events": [review]},
    }


#: The composed answers of the chat captures: the model's own words, in the directive's
#: vocabulary, one file each.
ANSWERS_DIRECTORY = "apps/web/e2e/capture/answers"


def _settled_answers(repo: Path, normalize) -> dict:
    """The composed answers, as the response node would archive them.

    Each answer goes through the production normaliser
    (``normalize_response_structure``), which holds an HTML answer to the declared
    vocabulary. A capture shows what a person would see, so an answer the normaliser
    has to repair is refused rather than shown repaired.

    Args:
        repo: The repository root.
        normalize: ``normalize_response_structure``.

    Returns:
        Each answer by its file's stem.

    Raises:
        RuntimeError: When an answer is not conformant.
    """
    answers = {}
    for source in sorted((repo / ANSWERS_DIRECTORY).glob("*.html")):
        text = source.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
        settled, repairs = normalize(text)
        if repairs or settled != text:
            raise RuntimeError(
                f"{source.name} is not held to the response vocabulary: {dict(repairs)}"
            )
        answers[source.stem] = settled
    if not answers:
        raise RuntimeError(f"No composed answer found in {ANSWERS_DIRECTORY}")
    return answers


#: What the skill frame of the captures passes through, hashed beside the renderers.
SKILL_FRAME_SOURCES = (
    "apps/web/e2e/capture/render_trip_budget.py",
    "apps/api/src/domains/skills/output_builder.py",
    "apps/api/src/domains/skills/script_output.py",
    "apps/api/src/domains/shared/frame_policy.py",
)


def _served_skill_frame(repo: Path, inputs: dict, build, parse) -> dict:
    """The trip-budget frame as the API serves it to the chat.

    The fixture's stdout goes through the skill runner's parser and the production
    output builder (a user skill: content policy and auto-resize injected), so the
    captured frame sizes itself to its content as it does for a person.

    Args:
        repo: The repository root.
        inputs: The fixture payloads; the emitted envelope is recorded there.
        build: ``build_skill_app_output``.
        parse: ``parse_skill_stdout``.

    Returns:
        The served frame: its title, aspect ratio and HTML.
    """
    source = repo / SKILL_FRAME_SOURCES[0]
    spec = importlib.util.spec_from_file_location("render_trip_budget", source)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {source}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    emitted = module.envelope()
    inputs["skill"] = emitted
    output = build(
        parse(json.dumps(emitted, ensure_ascii=False)), "weekend-budget-studio", False
    )
    (item,) = output.registry_updates.values()
    payload = item.payload
    if not payload.get("html_content") or "size-changed" not in payload["html_content"]:
        raise RuntimeError("The skill frame must be served with its auto-resize bridge")
    return {
        "title": payload["title"],
        "aspect_ratio": payload["aspect_ratio"],
        "html": payload["html_content"],
    }


def render(repo: Path) -> dict:
    # Imports happen only after main() removed inherited credentials and moved
    # into an empty directory; settings cannot discover a workspace .env.
    from src.domains.agents.display.config import DisplayConfig
    from src.domains.agents.display.html_renderer import HtmlRenderer
    from src.domains.agents.display.components.base import RenderContext
    from src.domains.agents.display.components.place_card import PlaceCard
    from src.domains.agents.display.components.location_card import LocationCard
    from src.domains.agents.display.components.route_card import RouteCard
    from src.domains.agents.display.response_structure import normalize_response_structure
    from src.domains.meetings.template_catalogue import BUILTIN_TEMPLATES, builtin_summary
    from src.domains.skills.output_builder import build_skill_app_output
    from src.domains.skills.script_output import parse_skill_stdout

    class CaptureDateTimeMeta(type):
        def __instancecheck__(cls, instance):
            # Provider parsing returns ordinary datetime objects. Keep the
            # renderer's real type checks valid while freezing only now().
            return isinstance(instance, datetime)

    class CaptureDateTime(datetime, metaclass=CaptureDateTimeMeta):
        @classmethod
        def now(cls, tz=None):
            frozen = datetime.fromisoformat(FIXTURE_TIME.replace("Z", "+00:00"))
            return frozen.astimezone(tz) if tz else frozen.replace(tzinfo=None)

    inputs = payloads()
    renderer = HtmlRenderer()
    config = DisplayConfig(
        language="en", timezone="Europe/Paris", max_items_per_domain=5
    )
    with patch("src.domains.agents.display.components.base.datetime", CaptureDateTime):
        agenda = renderer.render("events", inputs["publicAgenda"], config)
        dossier = renderer.render_multi(inputs["dossier"], config)
        geographic_data = json.loads(
            (repo / "apps/web/e2e/fixtures/maps/cards.json").read_text(encoding="utf-8")
        )["data"]
        context = RenderContext(language="en", timezone="Europe/Paris")
        geography = {
            "places": PlaceCard().render(geographic_data["places"][0], context),
            "maps": LocationCard().render(geographic_data["maps"], context),
            "routes": RouteCard().render(geographic_data["routes"], context),
        }
    if "10:00 AM - 11:00 AM" not in agenda or "2:30 PM - 3:00 PM" not in agenda:
        raise RuntimeError(
            "Native appointment time formatting must match the real renderer"
        )
    skill_frame = _served_skill_frame(
        repo, inputs, build_skill_app_output, parse_skill_stdout
    )
    answers = _settled_answers(repo, normalize_response_structure)
    # The builtin minutes templates as `GET /meetings/templates` lists them, in English.
    meeting_templates = [
        builtin_summary(template.key, "en").model_dump(mode="json")
        for template in BUILTIN_TEMPLATES
    ]
    sources = (
        sorted((repo / "apps/api/src/domains/agents/display").rglob("*.py"))
        + [repo / source for source in SKILL_FRAME_SOURCES]
        + sorted((repo / ANSWERS_DIRECTORY).glob("*.html"))
        + sorted((repo / "apps/api/src/domains/meetings/template_catalogue").glob("*.py"))
        + [repo / "apps/api/src/core/i18n_meeting_templates.py"]
    )
    return {
        "fixtureTime": FIXTURE_TIME,
        "language": "en",
        "timezone": "Europe/Paris",
        "publicAgendaHtml": agenda,
        "dossierHtml": dossier,
        "geography": geography,
        "skillFrame": skill_frame,
        "answers": answers,
        "meetingTemplates": meeting_templates,
        "payloads": inputs,
        "renderers": [
            {
                "source": source.relative_to(repo).as_posix(),
                "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            }
            for source in sources
        ],
        "policy": "Production HtmlRenderer.render(events) and HtmlRenderer.render_multi(files/emails), without editing their HTML; the skill frame through parse_skill_stdout and build_skill_app_output (user skill). Fictional complete provider-shaped inputs. The capture clock is fixed; inherited environment removed; empty cwd; socket connections forbidden. No account, provider call, backend server, credential file or .env read.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the committed fixture without writing it",
    )
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[4]
    target = repo / "apps/web/e2e/fixtures/native-cards.json"
    sys.path.insert(0, str(repo / "apps/api"))
    retained = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP"}
    }
    os.environ.clear()
    os.environ.update(retained)
    os.environ.update(
        SECRET_KEY="public-capture-placeholder-key-000000000000",
        FERNET_KEY=base64.urlsafe_b64encode(bytes(32)).decode(),
        DATABASE_URL="postgresql+asyncpg://capture:capture@127.0.0.1:1/capture",
        REDIS_URL="redis://127.0.0.1:1/0",
        ENVIRONMENT="test",
        OTEL_SDK_DISABLED="true",
    )

    def deny_connection(*_args, **_kwargs):
        raise RuntimeError(
            "Network connections are forbidden while rendering capture fixtures"
        )

    temporary_root = repo / ".tmp"
    temporary_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="lia-native-cards-", dir=temporary_root
    ) as empty:
        if not Path(empty).resolve().is_relative_to(temporary_root.resolve()):
            raise RuntimeError("Temporary renderer directory escaped the workspace")
        previous_cwd = Path.cwd()
        try:
            os.chdir(empty)
            with patch.object(socket.socket, "connect", deny_connection), patch.object(
                socket, "create_connection", deny_connection
            ):
                rendered = render(repo)
        finally:
            os.chdir(previous_cwd)
        encoded = json.dumps(rendered, ensure_ascii=False, indent=2) + "\n"
        if args.check:
            if target.read_text(encoding="utf-8") != encoded:
                raise SystemExit(
                    "Native card fixtures differ; rerun render_native_cards.py"
                )
            print("Native cards reproduce exactly through the production renderer.")
        else:
            target.write_text(encoded, encoding="utf-8", newline="\n")
            print(f"Generated {target}")


if __name__ == "__main__":
    main()
