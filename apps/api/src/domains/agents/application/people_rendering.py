"""Relations and Connections canonical checks; their cards are declared (``cards/views_peers``,
``cards/views_relations``, ADR-410)."""

from src.domains.agents.application.peer_block import canonical_peer_block
from src.domains.agents.application.peer_image import canonical_peer_image
from src.domains.agents.application.peer_removal import canonical_peer_removal
from src.domains.agents.application.peer_request import canonical_peer_request
from src.domains.agents.application.peer_response import canonical_peer_response
from src.domains.agents.application.peer_share import canonical_peer_share
from src.domains.agents.application.relation_rendering import RELATION_CANONICAL

PEOPLE_CANONICAL = {
    **RELATION_CANONICAL,
    "peer_connection.request": canonical_peer_request,
    "peer_connection.respond": canonical_peer_response,
    "peer_share.update": canonical_peer_share,
    "peer_connection.remove": canonical_peer_removal,
    "peer_block.update": canonical_peer_block,
    "peer_image.share": canonical_peer_image,
}
