"""The draft renderers import FIRST in a fresh interpreter (2026-10-13).

A module-level import cycle only shows when one of its members is the first
thing a process imports — which is what a script, a worker or a test outside
the application does. ``drafts/summary_renderer`` → ``application/draft_rendering``
→ the journal consolidation EXECUTION module → the journals services →
``agents.services`` → the HITL interactions → ``drafts/preview_renderer`` →
``application/draft_rendering``, still half-built: ``ImportError``. A script had
to import ``src.domains.agents.services`` first. The pure canonical checks now
live with their schemas, as the other operations' do (``canonical_habit``,
``canonical_open_loop``), and the renderer imports no executor.
"""

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "module",
    [
        "src.domains.agents.drafts.summary_renderer",
        "src.domains.agents.drafts.preview_renderer",
        # The head every draft's card and its result share, and the result
        # that redraws its draft's card (owner rule 2026-12-08).
        "src.domains.agents.drafts.card_head",
        "src.domains.agents.drafts.result_renderer",
        "src.domains.agents.application.draft_rendering",
        # The declared cards (ADR-410): read by the renderers above, by the
        # preparation of every command and by the outcome of a draft. The door
        # imports every family's views, and the views their domains' own words
        # (the routine schedule, the habit domains, the weather vocabulary).
        "src.domains.agents.application.cards.door",
        "src.domains.agents.application.cards.views_routines",
        # The knowledge spaces' own table of re-created documents, the export's
        # schema, and the one Markdown-flattening door the engine reads.
        "src.domains.agents.application.cards.views_knowledge",
        "src.domains.agents.application.cards.views_files",
        # The meetings' views read core's template contracts, never the domain
        # (it imports agents: the edge would close a cycle).
        "src.domains.agents.application.cards.views_meetings",
        "src.domains.agents.application.cards.views_mcp",
        "src.domains.agents.application.cards.views_skills",
        "src.domains.agents.application.cards.engine",
        "src.domains.agents.application.cards.completeness",
        "src.domains.agents.application.action_preparation",
        "src.domains.agents.services.draft_execution_result",
    ],
)
def test_imports_first_in_a_fresh_interpreter(module: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        cwd=Path(__file__).parents[5],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]
