"""Strict complete payloads and deterministic passage publication."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.domains.journals.consolidation_output import (
    PortraitClaim,
    PortraitSupport,
    grounded_portraits,
    parse_maintenance_output,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "raw",
    [
        '{"actions":[],"actions":[]}',
        '{"actions":[],"valid":true}',
        '{"actions":[],"unknown":"ignored before"}',
        '{"actions":[],"portrait_claims":[{"facet":"interaction","text":"A natural sentence.","supports":[{"source":"habits","source":"memories","quote":"- item"}]}]}',
        '{"actions":[]} trailing commentary',
        'Here is the batch:\n```json\n{"actions":[]}\n```',
        '```json\n{"actions":[]}\n```\nDone.',
        '```json\n{"actions":[]}\nDone.',
        '```json\n{"actions":[]}',
        '{"actions":[]}\n```',
        '```json\n{"actions":[]}\n```\n```json\n{"actions":[]}\n```',
        '```json\n{"actions":[],"actions":[]}\n```',
        '```python\n{"actions":[]}\n```',
    ],
)
def test_ambiguous_or_noncontract_complete_payload_is_invalid(raw):
    assert not parse_maintenance_output(raw).valid


@pytest.mark.parametrize(
    "raw",
    [
        '```json\n{"actions":[]}\n```',
        '```\n{"actions":[]}\n```',
        '```JSON\r\n{"actions":[]}\r\n```',
        '\n```json\n{\n  "actions": []\n}\n```\n',
    ],
)
def test_an_answer_wrapped_in_one_markdown_fence_is_read_as_the_object_it_holds(raw):
    """Measured 2026-12-22: one model of three wrapped its answer that way in four
    passes of twenty-two, and the whole paid pass was refused each time. The fence is
    taken off and what it holds is decoded as strictly as before (ADR-184)."""
    output = parse_maintenance_output(raw)

    assert output.valid and output.actions == [] and output.error is None


def test_what_a_fence_holds_is_read_action_by_action_like_any_answer():
    entry_id = str(uuid4())
    payload = {
        "actions": [
            {"action": "update", "entry_id": entry_id, "title": "A clearer title"},
            {"action": "update", "entry_id": str(uuid4()), "content": "rule", "ignored": "field"},
        ]
    }

    output = parse_maintenance_output(f"```json\n{json.dumps(payload, indent=2)}\n```")

    assert output.valid
    assert [action.entry_id for action in output.actions] == [entry_id]
    assert [item["action_index"] for item in output.rejected_actions] == [1]


@pytest.mark.parametrize(
    "fields",
    [
        {"action": "update"},
        {"action": "update", "content": "rule", "ignored": "field"},
        {"action": "delete", "content": "not deleted content"},
        {"action": "delete", "support_ids": [str(uuid4())]},
        {"action": "merge", "merge_source_ids": [str(uuid4())], "content": "ignored rewrite"},
        {"action": "merge", "merge_source_ids": [str(uuid4())], "support_ids": [str(uuid4())]},
    ],
)
def test_fields_must_belong_to_the_requested_operation(fields):
    action = {"entry_id": str(uuid4()), **fields}
    assert not parse_maintenance_output(json.dumps({"actions": [action]})).valid


def test_duplicate_action_json_keys_do_not_select_arbitrary_last_operation():
    identifier = uuid4()
    raw = '{"actions":[{"action":"update","action":"delete",' f'"entry_id":"{identifier}"' "}]}"
    assert not parse_maintenance_output(raw).valid


def test_an_invalid_passage_is_dropped_and_the_valid_claims_still_publish():
    entry = SimpleNamespace(
        id=uuid4(),
        content="WHEN urgent -> DO state one next action BECAUSE explicitly requested.",
        level="L1",
        confidence="medium",
        contradiction_count=0,
        theme="self_reflection",
        revision=1,
        evidence_count=0,
    )
    valid = PortraitClaim(
        facet="interaction",
        text="Pour une demande urgente, privilégier la prochaine action qu'il demande.",
        supports=[PortraitSupport(source=f"journal:{entry.id}", quote=entry.content)],
        placement="brief",
    )
    invalid = PortraitClaim(
        facet="context",
        text="Son activité semble suivre un rythme régulier.",
        supports=[PortraitSupport(source="habits", quote="- invented habit")],
    )
    published = []
    # The invented habit proves nothing: that claim is dropped, the proven one is published.
    full, brief = grounded_portraits([valid, invalid], [entry], {}, published=published)
    assert (full, brief) == (None, valid.text)
    assert [claim.text for claim in published] == [valid.text]


def test_the_brief_is_written_from_its_own_claims_never_from_the_full(monkeypatch):
    from src.core.config import settings

    quote = "- Explicit preference: one next step when urgently requested."
    support = PortraitSupport(source="memories", quote=quote)
    full_claim = PortraitClaim(
        facet="interaction",
        text="Pour une demande urgente, il souhaite une prochaine action plutôt qu'un développement prolongé.",
        supports=[support],
    )
    brief_claim = PortraitClaim(
        facet="interaction",
        placement="brief",
        text="En urgence, une prochaine action, pas un développement.",
        supports=[support],
    )
    monkeypatch.setattr(settings, "journal_portrait_full_max_tokens", 400)
    monkeypatch.setattr(settings, "journal_portrait_brief_max_tokens", 70)
    published = []
    full, brief = grounded_portraits(
        [full_claim, brief_claim], [], {"memories": quote}, published=published
    )
    assert full == full_claim.text and brief == brief_claim.text
    assert [claim.placement for claim in published] == ["full", "brief"]


def test_no_brief_claims_leaves_the_brief_empty():
    quote = "- Explicit preference: one next step when urgently requested."
    claim = PortraitClaim(
        facet="interaction",
        text="Pour une demande urgente, il souhaite une prochaine action concrète.",
        supports=[PortraitSupport(source="memories", quote=quote)],
    )
    full, brief = grounded_portraits([claim], [], {"memories": quote})
    assert full == claim.text and brief is None


def test_every_proven_claim_is_published_whatever_its_size(monkeypatch):
    from src.core.config import settings

    quote = "- Explicit preference: one next step when urgently requested."
    claim = PortraitClaim(
        facet="interaction",
        placement="brief",
        text="Un résumé bien trop long pour tenir dans le budget du résumé. " * 10,
        supports=[PortraitSupport(source="memories", quote=quote)],
    )
    monkeypatch.setattr(settings, "journal_portrait_brief_max_tokens", 10)
    published = []
    # The budget is the target the prompt states, never a clamp: the synthesis is complete.
    assert grounded_portraits([claim], [], {"memories": quote}, published=published) == (
        None,
        claim.text,
    )
    assert published == [claim]


def test_a_reading_may_cite_every_item_it_rests_on_up_to_the_published_cap():
    from src.domains.journals.consolidation_output import PORTRAIT_CLAIM_SUPPORTS_MAX

    supports = [
        PortraitSupport(source="memories", item_id=f"pi_{i:04d}")
        for i in range(PORTRAIT_CLAIM_SUPPORTS_MAX)
    ]
    claim = PortraitClaim(
        facet="posture", text="Une lecture fondée sur beaucoup.", supports=supports
    )
    assert len(claim.supports) == PORTRAIT_CLAIM_SUPPORTS_MAX
    with pytest.raises(ValueError):
        PortraitClaim(
            facet="posture",
            text="Une de trop.",
            supports=[*supports, PortraitSupport(source="memories", item_id="pi_more")],
        )


@pytest.mark.parametrize(
    "facet", ["posture", "focus", "context", "rhythm", "tension", "interaction", "uncertainty"]
)
def test_the_seven_analytical_facets_are_accepted(facet):
    claim = PortraitClaim(
        facet=facet,
        text="Une lecture.",
        supports=[PortraitSupport(source="memories", item_id="pi_a")],
    )
    assert claim.facet == facet
    with pytest.raises(ValueError):
        PortraitClaim(
            facet="inventory",
            text="x",
            supports=[PortraitSupport(source="memories", item_id="pi_a")],
        )


def test_an_unreadable_claim_is_rejected_alone_and_the_batch_stays_valid():
    # A claim-level fault (here an extra field) used to void the whole paid run,
    # maintenance actions included (review 2026-10-12 b): it is counted, never fatal.
    raw = (
        '{"actions":[],"portrait_claims":[{"facet":"interaction","text":"A natural sentence.",'
        '"supports":[{"source":"habits","quote":"- item"}],"explanation":"ignored"}]}'
    )
    result = parse_maintenance_output(raw)
    assert result.valid and result.portrait_claims == []
    assert result.rejected_claims == [
        {"claim_index": 0, "reason": "unreadable portrait claim", "codes": ["extra_forbidden"]}
    ]


def test_supports_past_the_cap_are_cut_and_duplicates_folded_never_the_batch_refused():
    from src.domains.journals.consolidation_output import PORTRAIT_CLAIM_SUPPORTS_MAX

    supports = [
        {"source": "memories", "item_id": f"pi_{i:04d}"}
        for i in range(PORTRAIT_CLAIM_SUPPORTS_MAX + 5)
    ]
    supports.insert(0, dict(supports[0]))  # the same item cited twice is one support
    result = parse_maintenance_output(
        json.dumps(
            {
                "actions": [],
                "portrait_claims": [
                    {"facet": "posture", "text": "Une lecture.", "supports": supports}
                ],
            }
        )
    )
    assert result.valid and result.rejected_claims == []
    assert len(result.portrait_claims[0].supports) == PORTRAIT_CLAIM_SUPPORTS_MAX
    assert result.portrait_claims[0].supports[0].item_id == "pi_0000"


def test_claims_past_the_cap_are_counted_not_fatal():
    from src.domains.journals.consolidation_output import PORTRAIT_CLAIMS_MAX

    claims = [
        {
            "facet": "focus",
            "text": f"Lecture numéro {'x' * (i + 1)}.",
            "supports": [{"source": "memories", "item_id": "pi_a"}],
        }
        for i in range(PORTRAIT_CLAIMS_MAX + 1)
    ]
    result = parse_maintenance_output(json.dumps({"actions": [], "portrait_claims": claims}))
    assert result.valid and len(result.portrait_claims) == PORTRAIT_CLAIMS_MAX
    assert result.rejected_claims == [
        {"claim_index": PORTRAIT_CLAIMS_MAX, "reason": "beyond the claims cap"}
    ]


# Recurrence (J7): what the person said again, in the history the consolidation read, is
# evidence about an unchanged rule. The parser reads its shape; the admission resolves it.


def _update(**fields: object) -> dict[str, object]:
    return {"action": "update", "entry_id": str(uuid4()), **fields}


def _parsed(*actions: dict[str, object]):
    return parse_maintenance_output(json.dumps({"actions": list(actions)}))


def test_a_recurrence_cites_the_exchanges_of_an_unchanged_rule():
    output = _parsed(_update(recurrence_outcome="evidence", recurrence_refs=["x1", "x3"]))

    assert output.valid
    (action,) = output.actions
    assert (action.recurrence_outcome, action.recurrence_refs) == ("evidence", ["x1", "x3"])


def test_a_recurrence_may_ask_for_the_confidence_it_brings():
    output = _parsed(
        _update(confidence="high", recurrence_outcome="contradiction", recurrence_refs=["x2"])
    )

    assert output.valid and output.actions[0].recurrence_outcome == "contradiction"


def test_references_past_the_published_cap_are_cut_and_repeated_ones_folded():
    from src.domains.journals.constants import JOURNAL_RECURRENCE_REFS_MAX

    refs = ["x1", "x1"] + [f"x{index}" for index in range(2, JOURNAL_RECURRENCE_REFS_MAX + 3)]

    output = _parsed(_update(recurrence_outcome="evidence", recurrence_refs=refs))

    assert output.valid
    assert output.actions[0].recurrence_refs == [
        f"x{index}" for index in range(1, JOURNAL_RECURRENCE_REFS_MAX + 1)
    ]


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"recurrence_outcome": "evidence"}, id="an outcome with no exchange"),
        pytest.param(
            {"recurrence_outcome": "evidence", "title": "A clearer title"},
            id="an outcome with no exchange beside a real edit",
        ),
        pytest.param({"recurrence_refs": ["x1"]}, id="exchanges with no outcome"),
        pytest.param(
            {"recurrence_outcome": "maybe", "recurrence_refs": ["x1"]}, id="an unknown outcome"
        ),
        pytest.param(
            {"recurrence_outcome": "evidence", "recurrence_refs": ["1"]}, id="not a reference"
        ),
        pytest.param(
            {"recurrence_outcome": "evidence", "recurrence_refs": ["x0"]}, id="reference zero"
        ),
        pytest.param(
            {"recurrence_outcome": "evidence", "recurrence_refs": ["x1"], "content": "New words"},
            id="new words start without evidence",
        ),
        pytest.param(
            {"recurrence_outcome": "evidence", "recurrence_refs": ["x1"], "level": "L2"},
            id="a new level starts without evidence",
        ),
        pytest.param(
            {"recurrence_outcome": "evidence", "recurrence_refs": ["x1"], "theme": "learnings"},
            id="a new theme starts without evidence",
        ),
    ],
)
def test_a_recurrence_that_cannot_be_trusted_is_refused(fields):
    output = _parsed(_update(**fields))

    assert not output.valid


@pytest.mark.parametrize(
    "action",
    [
        pytest.param(
            {
                "action": "create",
                "theme": "learnings",
                "title": "A rule",
                "content": "WHEN a -> DO b BECAUSE c",
                "recurrence_outcome": "evidence",
                "recurrence_refs": ["x1"],
            },
            id="create",
        ),
        pytest.param(
            {
                "action": "delete",
                "entry_id": str(uuid4()),
                "recurrence_outcome": "contradiction",
                "recurrence_refs": ["x1"],
            },
            id="delete",
        ),
        pytest.param(
            {
                "action": "merge",
                "entry_id": str(uuid4()),
                "merge_source_ids": [str(uuid4())],
                "recurrence_outcome": "evidence",
                "recurrence_refs": ["x1"],
            },
            id="merge",
        ),
    ],
)
def test_only_an_update_cites_a_recurrence(action):
    assert not _parsed(action).valid


def test_a_refused_recurrence_leaves_the_rest_of_the_batch():
    output = _parsed(
        _update(recurrence_outcome="evidence", recurrence_refs=["x1"], content="New words"),
        _update(title="A clearer title"),
    )

    assert output.valid and len(output.actions) == 1
    assert output.rejected_actions[0]["action_index"] == 0


def test_maintenance_still_cannot_invent_a_reaction_event():
    """A reaction is the extraction's to observe, even beside a real edit."""
    assert not _parsed(_update(evidence_outcome="evidence", title="A clearer title")).valid
