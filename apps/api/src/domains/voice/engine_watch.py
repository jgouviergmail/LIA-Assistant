"""Whether a speech engine is down for one stream, judged in time (ADR-082 amendment 2026-12-04).

One failed sentence is a blip: its slot is skipped and the next sentence is still sent,
as it always was — measured in dev on 2026-12-04, an engine still loading its model
failed one sentence on its timeout, then spoke the three that followed. A sentence sent
once a failure was KNOWN that fails too says the engine is down: nothing more is sent
to it for the stream, and the turn's voice does not ask it the answer again. A sentence
that succeeds in between clears the failure.

Sentences sent BEFORE a failure became known do not count against the engine: in the
progressive stream several are in flight at once, and a glitch fails them together.
"""

from dataclasses import dataclass


@dataclass(slots=True)
class EngineFailureWatch:
    """The failures of one stream's sentences, read in the order they were sent.

    Attributes:
        failure_known_at: How many sentences had been sent when the pending failure
            became known; a failed sentence at or past that position means down.
        down: Whether the engine is down for this stream; it never comes back up.
    """

    failure_known_at: int | None = None
    down: bool = False

    def failed(self, position: int, sent: int) -> None:
        """Count one failed sentence.

        Args:
            position: The failed sentence's place in the stream, from 0.
            sent: How many sentences the stream has sent so far.
        """
        if self.failure_known_at is None:
            self.failure_known_at = sent
        elif position >= self.failure_known_at:
            self.down = True

    def succeeded(self) -> None:
        """The engine answered: whatever failed before it was a blip."""
        self.failure_known_at = None
