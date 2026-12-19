"""Account data outside what the archive reads, and why the archive carries none of it.

The archive reads the tables ``user_data_map`` classifies, the users row
(``user_column_export``) and the per-account file roots (``file_roots``). Two stores keep
account data beside them: Redis, whose families declare their scope
(``infrastructure/cache/key_families.py``), and LangGraph's own tables
(``user_data_map.EXTERNAL_TABLES``). Each states here why the archive carries none of its
content (ADR-145 amendment 2026-12-16, guarded by
``tests/unit/domains/account_export/test_other_stores.py``): what LIA learns about the
person in a new family cannot stay out of their archive by silence. A family that one day
holds the only copy of something about the person is carried, through a reader of its
own, instead of being listed here.
"""

from typing import Final

from src.infrastructure.cache.key_families import KeyScope

#: What LIA keeps about the person in Redis across resets (``USER_LEARNING``), by family.
LEARNING_FAMILIES_OUT_OF_THE_ARCHIVE: Final[dict[str, str]] = {
    "recurrence": (
        "An index of the person's requests by domain and day, rebuilt from the exported "
        "``product_outcomes`` (the habits ledger seed)."
    ),
    "presence": (
        "An hour throttle and the last-presence instant; the hours themselves are the "
        "exported ``user_activity_days``."
    ),
    "psyche:state": (
        "A family no code writes any more; the psyche's state is the exported ``psyche_states``."
    ),
    "briefing:v2:lastgood": (
        "The last briefing section that rendered, kept for a failing source: a copy of what "
        "the providers and LIA's records hold, never the record."
    ),
    "adaptive": "The tuning of one of LIA's thresholds for the account: no data about the person.",
    "gmail_history_anchor": "The mail provider's change cursor: no data about the person.",
    "heartbeat:wake": (
        "The heartbeat's pending wakes and cool-downs: bookkeeping, no data about the person."
    ),
}

#: Every other Redis scope, decided by what it is.
SCOPES_OUT_OF_THE_ARCHIVE: Final[dict[KeyScope, str]] = {
    KeyScope.CONVERSATION: "A discussion's runtime state; what was said is the exported messages.",
    KeyScope.USER_CACHE: (
        "Copies with a time to live of what providers or the database hold; never the record."
    ),
    KeyScope.USER_RUNTIME: (
        "Sessions, rate limits, registries and one-time tokens: the server's own bookkeeping."
    ),
    KeyScope.GLOBAL: "The instance's, not an account's.",
}

#: LangGraph's own tables, beside the classified metadata.
EXTERNAL_TABLES_OUT_OF_THE_ARCHIVE: Final[dict[str, str]] = {
    "checkpoints": "A turn's graph state; what was said is the exported messages.",
    "checkpoint_writes": "The pending writes of that state: the graph's own bookkeeping.",
    "checkpoint_blobs": "The serialized values of that state; what was said is the exported messages.",
    "store": (
        "What earlier turns' tools showed, kept for later turns: a copy of what providers hold; "
        "what LIA answered is the exported messages."
    ),
    "store_vectors": "The embeddings of that store: derived.",
    "alembic_version": "The schema's revision: the instance's, not an account's.",
}
