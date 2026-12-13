"""Owned browser refusals; provider and page text never choose their meaning."""

from enum import Enum


class BrowserRefusalReason(Enum):
    UNHEALTHY = ("DEPENDENCY_ERROR", "Browser pool is not healthy")
    CAPACITY = ("RATE_LIMIT_EXCEEDED", "Maximum concurrent browser sessions reached")
    SESSION_MOVED = ("DEPENDENCY_ERROR", "Browser session ownership changed during allocation")
    COORDINATION_UNSUPPORTED = (
        "DEPENDENCY_ERROR",
        "Browser coordination requires Redis hash-field expiry support",
    )
    NAVIGATION_LIMIT = ("RATE_LIMIT_EXCEEDED", "Max navigations per session reached")
    BLOCKED_URL = ("INVALID_INPUT", "URL blocked by the browser security policy")
    NO_PAGE = ("DEPENDENCY_ERROR", "No page is currently open")
    SCOPE_UNAVAILABLE = ("CONFIGURATION_ERROR", "Browser requires an owned conversation runtime")
    MISSING_ELEMENT = (
        "NOT_FOUND",
        "No element of the current page has this reference; take one from the latest view",
    )
    DIALOG_PENDING = (
        "CONSTRAINT_VIOLATION",
        "A dialog blocks the page; answer it with browser_handle_dialog_tool first",
    )
    NO_DIALOG = ("INVALID_INPUT", "No dialog is waiting for an answer")
    SECRET_FIELD = (
        "CONSTRAINT_VIOLATION",
        "This field takes a secret (a password, a card, a one-time code): you never type one. "
        "On a site's sign-in page, call browser_sign_in_tool: LIA signs in itself with the "
        "login the person kept for that site, if they kept one. Otherwise leave it to the "
        "person",
    )
    SECRET_VALUE = (
        "CONSTRAINT_VIOLATION",
        "This value is a payment card's number: the browser never types one, whatever the "
        "field; leave it to the person",
    )
    NOT_A_LIST = (
        "INVALID_INPUT",
        "This element is no list of options: click it to open it, then click the option",
    )
    NO_SUCH_OPTION = (
        "NOT_FOUND",
        "The list has no option with this label; its options are listed under it in the view",
    )
    COVERED = (
        "CONSTRAINT_VIOLATION",
        "Another element covers this one (a banner, a dialog, an overlay): close it first",
    )
    NO_HISTORY = ("INVALID_INPUT", "This tab has no previous page to go back to")
    NO_TAB = ("INVALID_INPUT", "No open tab has this index; list them with browser_tabs_tool")
    MALFORMED_REF = (
        "INVALID_INPUT",
        "An element reference looks like e12, or f1e3; copy it from the latest view",
    )
    BLOCKED_KEY = ("INVALID_INPUT", "This keyboard key is not allowed")
    DOWNLOAD_REFUSED = (
        "CONSTRAINT_VIOLATION",
        "The address serves a file, not a page the browser can read",
    )
    COMMITMENT_PENDING = (
        "CONSTRAINT_VIOLATION",
        "An act waits for the person's confirmation: the page stays as it is until they "
        "answer. Act on it no more; report what you found and that this step awaits them",
    )
    HANDED_OVER = (
        "CONSTRAINT_VIOLATION",
        "The page was handed to the person: it is theirs until they give it back. Act on "
        "it no more; end your turn with your report — the task goes on once they are done",
    )
    FORM_POST_REFUSED = (
        "CONSTRAINT_VIOLATION",
        "What the page sent would act in the person's name, outside any act they can "
        "confirm: it was held and nothing left. If the page has a submit button or a link "
        "for this step, use it (its sending then waits for their confirmation); otherwise "
        "report that this step needs the person",
    )

    @property
    def code(self) -> str:
        return self.value[0]

    @property
    def message(self) -> str:
        return self.value[1]


class BrowserRefusal(ValueError):
    """A refusal raised by our browser layer, with a closed vocabulary."""

    def __init__(self, reason: BrowserRefusalReason) -> None:
        self.reason = reason
        super().__init__(reason.message)
