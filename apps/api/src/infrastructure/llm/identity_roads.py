"""What each model call is told of who the person is — declared, never inferred (ADR-412).

On 2026-12-08 a proactive discussion told the account owner that a friend had sent them
the landing page THEY had sent that day: no model call about the person was told who the
person was. A memory had held their full name for months; retrieval is not a declaration.

Which calls must be told cannot be read from a file: the block may reach a prompt through
a builder two modules away. So it is written down, keyed exactly like ``LLM_SPEND_ROADS``
(every module that calls a model), and ``test_owner_identity_roads`` holds it complete and
true. Four roads:

- :attr:`IdentityRoad.STATED` — the model is told who the person is:
  ``owner_identity_block`` reaches its prompt through the builders ``via`` names, each of
  which calls it.
- :attr:`IdentityRoad.PROJECTED` — the side the person is on reaches the model through a
  projection of the module's own, held by ``via``: a mail's authorship annotation, the inbox
  analysis' reader. That side is all the call reads; the block would add nothing to it.
- :attr:`IdentityRoad.OUTWARD` — the model writes to someone else. It is never told the
  block: a number or an address it is told is one it may hand a stranger. What the act needs
  of the person reaches it from a step that was told (the planner's instruction), and the
  signature's name from the account.
- :attr:`IdentityRoad.UNNEEDED` — nothing the call reads or writes depends on who the
  person is: catalogue text, a transcription, a closed decision with a fallback that is
  told, LIA's own state.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final


class IdentityRoad(StrEnum):
    """What a model call is told of who the person is."""

    STATED = "stated"
    PROJECTED = "projected"
    OUTWARD = "outward"
    UNNEEDED = "unneeded"


@dataclass(frozen=True, slots=True)
class IdentityDeclaration:
    """One module's road.

    Attributes:
        road: What its calls are told.
        reason: Why, in words one can check against the module.
        via: For ``STATED``, the builders that render the block; for ``PROJECTED``, the
            module holding the projection.
    """

    road: IdentityRoad
    reason: str
    via: tuple[str, ...] = ()


_PROMPTS: Final = "domains/agents/prompts/__init__.py"


def _stated(reason: str, *via: str) -> IdentityDeclaration:
    return IdentityDeclaration(IdentityRoad.STATED, reason, via)


def _projected(reason: str, *via: str) -> IdentityDeclaration:
    return IdentityDeclaration(IdentityRoad.PROJECTED, reason, via)


def _outward(reason: str) -> IdentityDeclaration:
    return IdentityDeclaration(IdentityRoad.OUTWARD, reason)


def _unneeded(reason: str) -> IdentityDeclaration:
    return IdentityDeclaration(IdentityRoad.UNNEEDED, reason)


#: Every module of ``src`` that calls a model (the keys of ``LLM_SPEND_ROADS``) → its road.
OWNER_IDENTITY_ROADS: Final[Mapping[str, IdentityDeclaration]] = MappingProxyType(
    {
        # --- The chat's turn ---------------------------------------------------------
        "domains/agents/nodes/response_node.py": _stated(
            "the answer the person reads, written over their own mail, events and calls",
            _PROMPTS,
        ),
        "domains/agents/nodes/react_nodes.py": _stated(
            "the ReAct loop decides and answers over the person's records like the pipeline",
            "domains/agents/nodes/react_context.py",
        ),
        "domains/agents/services/smart_planner_service.py": _stated(
            "the planner fills parameters such as « send it to my work address » or « me »",
            _PROMPTS,
        ),
        "domains/agents/services/planner/strategies/single_domain.py": _stated(
            "a single-domain plan is the planner's prompt, built by the planner's builder",
            _PROMPTS,
        ),
        "domains/agents/services/planner/strategies/multi_domain.py": _stated(
            "a multi-domain plan is the planner's prompt, built by the planner's builder",
            _PROMPTS,
        ),
        "domains/agents/services/query_analyzer_service.py": _stated(
            "the analysis reads « me », « my number » and names that may be the person's own",
            "domains/agents/services/query_analyzer_service.py",
        ),
        "domains/agents/nodes/initiative_node.py": _stated(
            "an initiative reads the turn's results, mails and events the person may have written",
            "domains/agents/nodes/initiative_node.py",
        ),
        "domains/agents/services/streaming/followup_call.py": _stated(
            "the chips are the person's next words, written over their results and memories",
            "domains/agents/nodes/initiative_node.py",
        ),
        "domains/agents/orchestration/semantic_validator.py": _stated(
            "the validator judges a plan sending to the person's own address, never an invention",
            "domains/agents/orchestration/semantic_validator.py",
        ),
        "domains/agents/services/memory_extractor.py": _stated(
            "a memory is about the person: their own name, address or number is never a stranger",
            "domains/agents/services/memory_extraction_context.py",
        ),
        "domains/agents/services/analysis/memory_resolver.py": _unneeded(
            "it lists the relational expressions a query uses (« my wife », « the neighbour »); "
            "resolving them is the next call's, which is told who the person is",
        ),
        "domains/agents/services/memory_reference_resolution_service.py": _stated(
            "resolving the person's references to people needs to know which one is the person",
            "domains/agents/services/memory_reference_resolution_service.py",
        ),
        "domains/agents/services/compaction_service.py": _stated(
            "a summary of the conversation keeps who wrote what, the person among the others",
            "domains/agents/services/compaction_service.py",
        ),
        "domains/agents/services/fallback_response.py": _unneeded(
            "it tells the person the information was not found and suggests a rephrase; no "
            "record whose side or owner matters is read",
        ),
        "domains/agents/services/hitl/question_generator.py": _stated(
            "the question asked to the person may concern their own contact, address or event",
            "domains/agents/services/hitl/question_generator.py",
        ),
        "domains/agents/services/hitl/item_filter.py": _stated(
            "an exclusion such as « drop the ones I sent » selects the person's own items",
            "domains/agents/services/hitl/item_filter.py",
        ),
        "domains/agents/tools/react_runner.py": _outward(
            "a sub-agent acting outside on untrusted ground (the browser's pages, an MCP "
            "server, a skill): what the task needs of the person reaches it in the parent's "
            "instruction, and what it is never told a planted page cannot draw out of it; the "
            "holder of a lived-in account is told whose account it holds by its wake "
            "(``resident/wake_packet``), never as somebody it serves; a proactive work is told "
            "whom it works for by its caller's prompt values (the heartbeat's stated road)",
        ),
        "domains/agents/emails/writing_style.py": _stated(
            "learning how the person writes tells their own sign-off from quoted strangers",
            "domains/agents/emails/writing_style.py",
        ),
        "domains/document_generation/service.py": _outward(
            "a document is made to leave (a letter, a résumé the person sends on): what it "
            "must carry of the person reaches it in the planner's instruction, never more",
        ),
        "domains/interactive_pages/service.py": _outward(
            "a page is an artefact the person may share: what it must show of them reaches "
            "it in the planner's instruction, never more",
        ),
        "domains/interests/services/extraction_service.py": _stated(
            "an interest is the person's: their own name, company or address is not a subject",
            "domains/interests/services/extraction_service.py",
        ),
        "domains/agents/emails/digest.py": _projected(
            "a digest reads one mail and says whom it asks to act: the annotation says the person "
            "wrote it, which is all the digest reads of them",
            "domains/agents/emails/digest.py",
        ),
        "domains/agents/emails/content_generation.py": _outward(
            "the body and subject of a mail to its recipients: the planner's instruction carries "
            "what the act needs, the signature's name comes from the account",
        ),
        "domains/agents/emails/reply_drafting.py": _outward(
            "the reply a mailbox draft holds, read by its recipients: never the person's number "
            "or addresses unless the instruction carries them; whether the person wrote the "
            "e-mail it answers reaches it as the mailbox's mark (mail_authorship)",
        ),
        "domains/agents/sms/writing.py": _outward(
            "a text message to its recipient: what the act needs reaches it in the planner's "
            "instruction, never the person's own details",
        ),
        "domains/agents/services/hitl/draft_modifier.py": _outward(
            "it rewrites a draft as the person's words ask — one another person reads (a mail, "
            "an invitation, a text message, an auto-reply) or one of their own (a routine, a "
            "filter, a document) — and their own details reach it only through those words",
        ),
        "domains/agents/emails/attachment_content.py": _unneeded(
            "it transcribes what one attachment holds for the turn; the answer reading the "
            "transcription is the call told who the person is",
        ),
        "domains/agents/image_generation/prompt_enhancement.py": _unneeded(
            "it rewrites an image prompt into a better one; who the person is changes no "
            "picture and must never be drawn into one",
        ),
        "domains/agents/services/hitl_classifier.py": _unneeded(
            "it classifies the person's answer to a question into a closed decision "
            "(approve, reject, edit); no record's side is read",
        ),
        "domains/agents/authority/message_waiver.py": _unneeded(
            "it reads whether the person's own message waives one act's confirmation, a "
            "closed verdict on their words; who they are changes no reading of them",
        ),
        "domains/agents/services/semantic_pivot_service.py": _unneeded(
            "it translates the request into English for matching; who the person is changes "
            "no word of a translation",
        ),
        "domains/document_ocr/transcription.py": _unneeded(
            "it transcribes the words a scanned page shows, line by line; a transcription "
            "reads no record whose side matters",
        ),
        "domains/rag_spaces/datasets/transcription.py": _unneeded(
            "it names the fields a set of documents gives and copies each document's values "
            "as written; who the person is changes no field and no value of a transcription",
        ),
        "domains/voice/service.py": _unneeded(
            "it comments aloud an answer already written for the person, whose words already "
            "know who the person is",
        ),
        # --- Out of turn, about the person ---------------------------------------------
        "infrastructure/proactive/discussion_llm.py": _stated(
            "a proactive discussion interprets, decides and writes from the person's own mail, "
            "events and messages: the incident this road was written for",
            "infrastructure/proactive/discussion_llm.py",
        ),
        "domains/heartbeat/prompts.py": _stated(
            "the heartbeat decides and writes a notification from the person's mail and agenda; "
            "its work (``heartbeat/work``) states it in the agents' loop's prompt",
            "domains/heartbeat/prompts.py",
            "domains/heartbeat/work.py",
        ),
        "domains/interests/writer.py": _stated(
            "an interest notification opens from the conversation and speaks to the person",
            "domains/interests/writer.py",
        ),
        "infrastructure/scheduler/reminder_notification.py": _stated(
            "the reminder speaks to the person of their own note, which may name them or others",
            "infrastructure/scheduler/reminder_notification.py",
        ),
        "infrastructure/scheduler/peer_message_delivery.py": _stated(
            "a relayed message may name its recipient: the person is told it is them it names",
            "infrastructure/scheduler/peer_message_delivery.py",
        ),
        "domains/agents/services/open_loop_extractor.py": _stated(
            "an open loop is owed by the person or awaited from someone: who wrote decides which",
            "domains/agents/services/open_loop_extractor.py",
        ),
        "domains/journals/extraction_service.py": _stated(
            "LIA's journal reflects on the person: their own name and details are never a third",
            "domains/journals/prompt_builders.py",
        ),
        "domains/journals/consolidation_service.py": _stated(
            "the journal's consolidation writes the portrait of the person from their records",
            "domains/journals/prompt_builders.py",
        ),
        "domains/briefing/llm.py": _stated(
            "the briefing greets the person and tells their day: their own mail and events",
            "domains/briefing/llm.py",
        ),
        "domains/relations/debrief/llm.py": _stated(
            "a relationship debrief reads mail and events exchanged between the person and one "
            "contact: which side each is on is the whole debrief",
            "domains/relations/debrief/llm.py",
        ),
        "domains/telephony/return_synthesis.py": _stated(
            "the synthesis of a call to a third party is told to the person, who may be named",
            "domains/telephony/return_synthesis.py",
        ),
        "domains/meetings/synthesis.py": _stated(
            "a meeting's synthesis tells the person what they said and committed to among others",
            "domains/meetings/synthesis.py",
        ),
        "domains/radio/adapters.py": _projected(
            "the radio's facts say which items the listener wrote (a note mailed to themself is "
            "told as theirs) and its host knows their first name alone: a voice heard aloud, a "
            "public session included, is never handed their number or addresses",
            "domains/radio/personal.py",
        ),
        "domains/tool_assists/llm.py": _projected(
            "an assist reading mail says which messages the person wrote (the authorship "
            "annotation, its « Written by » line); an assist writing a mail for them is told "
            "nothing more of them",
            "domains/tool_assists/mail.py",
        ),
        "domains/workboard/contract_judge.py": _stated(
            "a contract such as « send me the report » is fulfilled by an act aimed at the person",
            "domains/workboard/contract_judge.py",
        ),
        "domains/mail_analysis/sort.py": _projected(
            "the inbox analysis reads received mail only and names the reader's role in each, "
            "the conversation's own messages included, by a projection of its own",
            "domains/mail_analysis/thread.py",
        ),
        "domains/mail_analysis/brief.py": _projected(
            "the brief of a received mail names the reader and their role in it, and the "
            "reader's own earlier messages, by the analysis' own projection",
            "domains/mail_analysis/thread.py",
        ),
        "domains/meetings/template_resolution.py": _unneeded(
            "it chooses the template a meeting is written in from the template library and the "
            "meeting's kind; nothing of who the person is decides it",
        ),
        "domains/meetings/transcript_rewrite.py": _unneeded(
            "it rewrites each turn of a transcript as it was said, its speakers labelled by the "
            "transcription; who the person is changes no word",
        ),
        "domains/psyche/service.py": _unneeded(
            "it writes LIA's own state and bond with the person from figures; no record whose "
            "side or owner matters is read",
        ),
        "domains/focus/coach.py": _unneeded(
            "it coaches the person's own focus session from its own notes; nothing there "
            "belongs to anyone else",
        ),
        "domains/training/invoke.py": _unneeded(
            "a private rehearsal on fictional material, which never enters an ordinary turn: "
            "its scenes and partners are the rehearsal's own",
        ),
        "domains/media/ai/llm.py": _unneeded(
            "it proposes and explains programmes from the person's stated tastes; no record "
            "whose side or owner matters is read",
        ),
        "domains/writing/assist_model.py": _unneeded(
            "it rewrites the text the person selected as the operation asks (shorter, clearer, "
            "translated); who the person is changes no word of it",
        ),
        "domains/writing/figure_model.py": _unneeded(
            "it draws a chart from the figures of the person's text; no record whose side or "
            "owner matters is read",
        ),
        "infrastructure/llm/jev_runtime.py": _unneeded(
            "closed decisions on a declared vocabulary (a relevance, a presence, a category); "
            "an uncertain one falls back to the path it previews, and none writes what the "
            "person reads",
        ),
        "infrastructure/scheduler/voice_relay.py": _unneeded(
            "it turns the person's own spoken words into the message they would have typed: "
            "the speaker is the person by construction of an owner session",
        ),
        "infrastructure/scheduler/interest_subject_clustering.py": _unneeded(
            "it groups interest subjects by meaning; a subject's wording owes nothing to who "
            "the person is",
        ),
        "infrastructure/scheduler/news_model.py": _unneeded(
            "it reads and sorts news articles for the magazine; no record whose side or owner "
            "matters is read",
        ),
        # --- The instance pays: catalogue content, for nobody in particular ------------
        "domains/diagnostics/diagnosis.py": _unneeded(
            "self-diagnosis reads the instance's own incidents for the operator; it runs for "
            "no account",
        ),
        "domains/notifications/broadcast_service.py": _unneeded(
            "it translates a broadcast written once for every account; no person is its " "subject",
        ),
        "domains/personalities/translation_service.py": _unneeded(
            "it translates the instance's personality catalogue, which belongs to no account",
        ),
        "domains/skills/description_translation.py": _unneeded(
            "it translates a skill's description for every future reader in every language",
        ),
        "domains/user_mcp/description_generation.py": _unneeded(
            "it describes what an MCP server's tools do so a planner can route to them; no "
            "record of the person is read",
        ),
        "domains/world/translation.py": _unneeded(
            "it translates the world's shared texts, which belong to no account in particular",
        ),
    }
)

__all__ = ["OWNER_IDENTITY_ROADS", "IdentityDeclaration", "IdentityRoad"]
