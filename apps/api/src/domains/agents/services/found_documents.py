"""The documents a turn found join its analysis when the turn builds something (ADR-428).

The analysis names a turn's domains from the person's words, and words rarely say where the
data is: « a page with every movement of the current account » names a page and nothing else.
An answer does not suffer from it, since the passages the turn retrieved are in its context
with what they cover. A plan does: its catalogue holds the tools of the domains named, and
the writer of an artefact never sees what the turn retrieved. Measured 2026-12-24, three
analyses of fourteen real requests for a page left the documents out: one plan made a page
from no data, another looked for a club's evaluation sheets in the person's memories, and
the third ran in the loop, which found them on its own.

The turn already knows better. Its own retrieval, started beside the analysis for this very
message, served passages of the person's documents: when it did, and the turn makes something
that can be built on a dataset of documents, their domain joins the analysis. No model is
asked and nothing is fetched again. What is built on documents is read from the declarations,
so a new artefact is one of them the day it declares its parameter.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from src.core.context import get_request_tool_manifests
from src.domains.agents.analysis.query_intelligence import QueryIntelligence
from src.domains.agents.constants import DOMAIN_DOCUMENT
from src.domains.agents.documents.dataset_manifest import DOCUMENT_DATASET_ID
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.domain_taxonomy import home_domain
from src.domains.agents.services.response_context import peek_response_context
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

__all__ = ["document_builders", "with_found_documents"]


def document_builders(manifests: Iterable[ToolManifest]) -> frozenset[str]:
    """The domains offering a tool that builds something on a dataset of documents.

    Args:
        manifests: The turn's catalogue.

    Returns:
        The domain of each tool taking the reference of such a dataset. Never the domain
        of the documents: its transcription takes one to add documents to it.
    """
    builders = {
        home_domain(manifest.agent)
        for manifest in manifests
        if any(parameter.semantic_type == DOCUMENT_DATASET_ID for parameter in manifest.parameters)
    }
    return frozenset(builders - {DOMAIN_DOCUMENT})


async def with_found_documents(intelligence: QueryIntelligence, run_id: str) -> QueryIntelligence:
    """The analysis, with the person's documents when the turn needs and has found them.

    Args:
        intelligence: The turn's analysis.
        run_id: The run whose prefetched context holds what was retrieved.

    Returns:
        The analysis with the domain of the documents last; the SAME object when the turn
        is not planned, already has them, builds nothing on documents, may not read them,
        or found none.
    """
    if not intelligence.requires_planner() or DOMAIN_DOCUMENT in intelligence.domains:
        return intelligence
    manifests = get_request_tool_manifests()
    if document_builders(manifests).isdisjoint(intelligence.domains):
        return intelligence
    if not any(home_domain(manifest.agent) == DOMAIN_DOCUMENT for manifest in manifests):
        return intelligence
    found = await peek_response_context(run_id)
    if found is None or not found.rag_context:
        return intelligence
    logger.info(
        "found_documents_joined_analysis", run_id=run_id, domains=list(intelligence.domains)
    )
    return replace(intelligence, domains=[*intelligence.domains, DOMAIN_DOCUMENT])
