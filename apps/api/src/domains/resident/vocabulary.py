"""The resident's closed vocabularies (spec 2026-12-22).

Each word is PRODUCED somewhere and READ somewhere else (ADR-303): a wake's reason is
written by whoever makes the wake due and told to the session it starts; a session's end
is written by the session itself, or by whoever frees the claim of a worker that died,
and read at the next wake, in the administration's journal and by the metrics.
"""

from enum import StrEnum


class WakeTrigger(StrEnum):
    """Why a session started."""

    #: The first wake of an account, once an administrator declared it lived in.
    BIRTH = "birth"
    #: The instant the resident asked for when it last rested.
    CLOCK = "clock"
    #: Something arrived for it: a message of LIA's in one of its discussions, a notice.
    ARRIVAL = "arrival"
    #: A mail reached the account's mailbox, where the instance receives the push.
    MAIL = "mail"
    #: An administrator asked for a wake now.
    MANUAL = "manual"


class SessionEnd(StrEnum):
    """How a session ended."""

    #: It asked for a rest: the ordinary end.
    RESTED = "rested"
    #: It reached the step cap, or what its model can hold, before resting.
    STEP_CAP = "step_cap"
    #: The model answered in words where a gesture was expected.
    NO_GESTURE = "no_gesture"
    #: A ceiling of the account or of the instance refused the next call.
    QUOTA_BLOCKED = "quota_blocked"
    #: The provider declined to answer.
    REFUSED = "refused"
    #: The provider cut the answer at its output budget.
    TRUNCATED = "truncated"
    #: A call failed or timed out.
    FAILED = "failed"
    #: The account may no longer run: paused, switched off, or no longer lived in.
    STOPPED = "stopped"
    #: The worker stopped mid-session, or died holding it.
    ABANDONED = "abandoned"


class ResidentState(StrEnum):
    """Where a declared account stands, as an administrator reads it."""

    #: A session is running.
    IN_SESSION = "in_session"
    #: The switch is off, or the account can no longer be lived in (deactivated,
    #: deleted, an administrator's).
    OFF = "off"
    #: An administrator paused it.
    PAUSED = "paused"
    #: A ceiling of the account or of the instance refuses its next session.
    BLOCKED = "blocked"
    #: It may run and waits for its next wake.
    ASLEEP = "asleep"


class NoteCode(StrEnum):
    """What became of a gesture on the notebook: produced by it, read by the gestures."""

    #: A note was added at the end.
    KEPT = "kept"
    #: A note was replaced in its place.
    REWRITTEN = "rewritten"
    #: A note was removed; the ones after it moved up by one number.
    DROPPED = "dropped"
    #: Refused: the notebook would exceed its bound. The outcome says by how much.
    OVER_LIMIT = "over_limit"
    #: Refused: no note carries that number.
    NO_SUCH_NOTE = "no_such_note"
    #: Refused: a note holds words.
    EMPTY = "empty"
    #: Refused: the account has no notebook to write in (never declared, or being removed).
    UNAVAILABLE = "unavailable"
