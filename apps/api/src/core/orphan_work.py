"""The kinds of durable work a dead worker can leave holding a resource (ADR-378 amendment 2026-12-04).

A worker killed outright runs no close: whatever durable claim it held stays open. Each
worker boot holds a PostgreSQL session lock for its whole life
(``infrastructure/database/worker_liveness.py``), and a claim the server attested at its
creation is freed by whoever next needs what it holds, once that lock is free. This is the
closed vocabulary of those claims: the label of the one counter that says each was freed
(``lia_orphan_work_recovered_total``), exported at zero for every member from boot.
"""

from enum import StrEnum


class OrphanWork(StrEnum):
    """A durable claim a dead worker can leave open, by what it holds."""

    #: A conversation graph execution: the account's one turn slot.
    CONVERSATION_GRAPH = "conversation_graph"
    #: A Live voice reservation whose unfinished work ran on dead workers.
    LIVE_SESSION = "live_session"
    #: A Focus coaching execution: the account's one coaching slot.
    FOCUS_COACHING = "focus_coaching"
    #: A training execution: the account's one training slot.
    TRAINING = "training"
    #: An account file writer, which holds back the account's erasure.
    FILE_WRITES = "file_writes"
    #: An operations run on a host, which its follower was to close and tell.
    DEVOPS_RUN = "devops_run"
    #: A turn run from an e-mail the person sent to LIA's mailbox: run once, never again.
    LIA_MAILBOX_TURN = "lia_mailbox_turn"
    #: A session of a lived-in account's holder: closed abandoned, the account wakes again.
    RESIDENT_SESSION = "resident_session"
