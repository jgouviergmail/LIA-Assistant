"""Relation-family canonical checks; their cards are declared (``cards/views_relations``, ADR-410)."""

from src.domains.agents.application.relation_context_refresh import (
    canonical_relation_context_refresh,
)
from src.domains.agents.application.relation_debrief_build import canonical_relation_debrief_build
from src.domains.agents.application.relation_favorite import canonical_relation_favorite
from src.domains.agents.application.relation_grouping import canonical_relation_grouping

RELATION_CANONICAL = {
    "relation_context.refresh": canonical_relation_context_refresh,
    "relation_favorite.update": canonical_relation_favorite,
    "relation_grouping.update": canonical_relation_grouping,
    "relation_debrief.build": canonical_relation_debrief_build,
}
