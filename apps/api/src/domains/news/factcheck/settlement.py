"""What the code keeps of a fact-check's two answers: pure rules, no model, no network.

The owner's method names what a verdict may rest on; these functions hold it:

- a claim is kept when the article really states it: its quotation is found in the block it
  names, else the claim is withdrawn and counted;
- a passage is evidence when its page really holds it AND its source may establish a fact
  (a comparison tool, a lead or an index never does): else it is set aside and counted;
- « confirmed » and « false » need one primary source or two independent ones; with less the
  verdict is lowered one step and says so; with nothing left it is « unverifiable »;
- a confidence is capped by the same evidence;
- a date is shown only when the passage or its page's title carries its year.

Nothing here rejects a whole answer for one weak item: what cannot be kept is removed, what
remains is shown with the count of what was removed (ADR-184: repair before reporting).
"""

import re
from collections.abc import Mapping, Sequence

from src.core.constants import (
    NEWS_FACT_CLAIMS_CHECKED_MAX,
    NEWS_FACT_CLAIMS_LISTED_MAX,
    NEWS_FACT_QUERIES_PER_CLAIM_MAX,
    NEWS_FACT_SOURCES_PER_CLAIM_MAX,
    NEWS_FACT_SOURCES_PER_CLAIM_MIN,
)
from src.domains.news.ai.quotes import locate_quote
from src.domains.news.ai.validation import NewsAnswerRefused
from src.domains.news.factcheck.registry import (
    EVIDENTIAL,
    FACT_SOURCES,
    FactDomain,
    SourceNature,
    sources_of,
)
from src.domains.news.factcheck.schemas import (
    FactConfidence,
    FactLowering,
    FactVerdict,
    NewsClaimsAnswer,
    NewsClaimsResult,
    NewsFactCheckAnswer,
    NewsFactCheckResult,
    NewsFactClaim,
    NewsFactClaimDraft,
    NewsFactDocument,
    NewsFactEvidence,
    NewsFactEvidenceDraft,
    NewsFactInputs,
    NewsFactVerdict,
    NewsFactVerdictDraft,
)
from src.infrastructure.web_content.html import NewsBlock

_YEAR = re.compile(r"(?<!\d)(1[89]\d\d|20\d\d)(?!\d)")
#: A verdict that settles a fact, and the one it becomes when the evidence cannot settle it.
_LOWERED: Mapping[FactVerdict, FactVerdict] = {
    "confirmed": "mostly_confirmed",
    "false": "mostly_false",
}
_CONFIDENCE_ORDER: Sequence[FactConfidence] = ("low", "medium", "high")


def _chosen_sources(draft: NewsFactClaimDraft) -> tuple[str, ...]:
    """The claim's sources: the declared ones it named in its domains, completed to the floor.

    A key the referential does not hold, or a source of another domain, is dropped. Where
    fewer than the floor remain, the claim's domains supply their first sources able to
    establish a fact, in the referential's order.
    """
    domains = tuple(dict.fromkeys(draft.domains))
    kept: list[str] = []
    for key in draft.sources:
        source = FACT_SOURCES.get(key)
        if source is not None and source.domain in domains and key not in kept:
            kept.append(key)
    for domain in domains:
        for source in sources_of(domain):
            if len(kept) >= NEWS_FACT_SOURCES_PER_CLAIM_MIN:
                break
            if source.key not in kept and source.nature in EVIDENTIAL:
                kept.append(source.key)
    return tuple(kept[:NEWS_FACT_SOURCES_PER_CLAIM_MAX])


def _admitted(
    draft: NewsFactClaimDraft, blocks: Mapping[str, str], number: int
) -> NewsFactClaim | None:
    """A listed claim as the code keeps it, or None when the article does not state it."""
    text = blocks.get(draft.block)
    literal = locate_quote(text, draft.quote) if text is not None else None
    queries = tuple(dict.fromkeys(query.strip() for query in draft.queries if query.strip()))
    if literal is None or not queries or not draft.statement.strip():
        return None
    return NewsFactClaim(
        id=number,
        statement=draft.statement.strip(),
        kind=draft.kind,
        block=draft.block,
        quote=literal,
        domains=tuple(dict.fromkeys(FactDomain(domain) for domain in draft.domains)),
        sources=_chosen_sources(draft),
        queries=queries[:NEWS_FACT_QUERIES_PER_CLAIM_MAX],
    )


def admit_claims(
    answer: NewsClaimsAnswer, article_blocks: Sequence[NewsBlock], *, language: str
) -> NewsClaimsResult:
    """Keep the claims the article really states, in the model's order of importance.

    Args:
        answer: The claims a model listed.
        article_blocks: The article's exact blocks, as the model was given them.
        language: The reader's canonical language.

    Returns:
        The claims one check verifies, with the exact counts of what the list held, what
        the check leaves out and what the code withdrew. An article with no testable claim
        is a legitimate, empty result.

    Raises:
        NewsAnswerRefused: The answer is not in the reader's language.
    """
    if answer.language != language:
        raise NewsAnswerRefused("news_fact_target_language")
    blocks = {block.id: block.text for block in article_blocks}
    admitted: list[NewsFactClaim] = []
    for draft in answer.claims:
        claim = _admitted(draft, blocks, len(admitted) + 1)
        if claim is not None:
            admitted.append(claim)
    checked = tuple(admitted[:NEWS_FACT_CLAIMS_CHECKED_MAX])
    return NewsClaimsResult(
        language=language,
        claims=checked,
        checked_max=NEWS_FACT_CLAIMS_CHECKED_MAX,
        listed=len(answer.claims),
        unchecked=len(admitted) - len(checked),
        withdrawn=len(answer.claims) - len(admitted),
        capped=len(answer.claims) >= NEWS_FACT_CLAIMS_LISTED_MAX,
    )


def _dated(draft: NewsFactEvidenceDraft, document: NewsFactDocument, passage: str) -> str | None:
    """The date a passage is given, kept only when the page carries its year."""
    stated = draft.date.strip()
    years = set(_YEAR.findall(stated))
    if not stated or not years:
        return None
    carried = set(_YEAR.findall(passage)) | set(_YEAR.findall(document.title))
    return stated if years <= carried else None


def _kept_evidence(
    drafts: Sequence[NewsFactEvidenceDraft], documents: Mapping[int, NewsFactDocument]
) -> list[tuple[NewsFactEvidence, NewsFactDocument]]:
    """The passages really found in their page, from a source that may establish a fact."""
    kept: list[tuple[NewsFactEvidence, NewsFactDocument]] = []
    for draft in drafts:
        document = documents.get(draft.document)
        if document is None or FACT_SOURCES[document.source].nature not in EVIDENTIAL:
            continue
        passage = next((block.text for block in document.blocks if block.id == draft.block), None)
        literal = locate_quote(passage, draft.quote) if passage is not None else None
        if passage is None or literal is None or not draft.fact.strip():
            continue
        kept.append(
            (
                NewsFactEvidence(
                    document=document.id,
                    block=draft.block,
                    quote=literal,
                    fact=draft.fact.strip(),
                    value=draft.value.strip() or None,
                    date=_dated(draft, document, passage),
                ),
                document,
            )
        )
    return kept


def _settles(documents: Sequence[NewsFactDocument]) -> bool:
    """Whether the evidence can settle a fact: one primary source, or two independent ones."""
    sources = {document.source for document in documents}
    return len(sources) >= 2 or any(
        FACT_SOURCES[source].nature == SourceNature.PRIMARY for source in sources
    )


def _settled_verdict(
    stated: FactVerdict, documents: Sequence[NewsFactDocument]
) -> tuple[FactVerdict, FactLowering | None]:
    """The verdict the evidence left allows, and why it says less than the model's."""
    if stated == "unverifiable":
        return stated, None
    if not documents:
        return "unverifiable", "no_evidence"
    if stated in _LOWERED and not _settles(documents):
        return _LOWERED[stated], "single_source"
    return stated, None


def _settled_confidence(
    stated: FactConfidence, verdict: FactVerdict, documents: Sequence[NewsFactDocument]
) -> FactConfidence:
    """The confidence the evidence left allows: never above what it rests on."""
    if verdict == "unverifiable" or not documents:
        ceiling: FactConfidence = "low"
    elif _settles(documents) and any(document.read == "page" for document in documents):
        ceiling = "high"
    else:
        ceiling = "medium"
    return _CONFIDENCE_ORDER[min(_CONFIDENCE_ORDER.index(stated), _CONFIDENCE_ORDER.index(ceiling))]


def _settle(
    claim: NewsFactClaim,
    draft: NewsFactVerdictDraft | None,
    documents: Mapping[int, NewsFactDocument],
) -> NewsFactVerdict:
    """One claim's verdict after the rules; a claim the model skipped is unverifiable."""
    if draft is None:
        return NewsFactVerdict(
            claim=claim.id,
            verdict="unverifiable",
            stated=None,
            lowered="no_answer",
            confidence="low",
            confidence_stated=None,
        )
    kept = _kept_evidence(draft.evidence, documents)
    resting = [document for _, document in kept]
    verdict, lowered = _settled_verdict(draft.verdict, resting)
    return NewsFactVerdict(
        claim=claim.id,
        verdict=verdict,
        stated=draft.verdict,
        lowered=lowered,
        evidence=tuple(evidence for evidence, _ in kept),
        withdrawn=len(draft.evidence) - len(kept),
        context=draft.context.strip() or None,
        confidence=_settled_confidence(draft.confidence, verdict, resting),
        confidence_stated=draft.confidence,
        confidence_reason=draft.confidence_reason.strip() or None,
        unverified=draft.unverified.strip() or None,
    )


def settle_fact_check(
    answer: NewsFactCheckAnswer, inputs: NewsFactInputs, *, language: str
) -> NewsFactCheckResult:
    """Hold a model's verdicts to the evidence the research really returned.

    Args:
        answer: The verdicts a model wrote.
        inputs: The claims and the research the model was given.
        language: The reader's canonical language.

    Returns:
        One verdict per claim, in the claims' order.

    Raises:
        NewsAnswerRefused: The answer is not in the reader's language.
    """
    if answer.language != language:
        raise NewsAnswerRefused("news_fact_target_language")
    documents = {document.id: document for document in inputs.research.documents}
    drafts: dict[int, NewsFactVerdictDraft] = {}
    for draft in answer.verdicts:
        drafts.setdefault(draft.claim, draft)
    return NewsFactCheckResult(
        language=language,
        verdicts=tuple(_settle(claim, drafts.get(claim.id), documents) for claim in inputs.claims),
    )
