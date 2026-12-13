"""Turning one effect into something a person can read (ADR-263).

Built at CLAIM time, because that is the only moment the arguments exist: the
ledger deliberately keeps a digest rather than the call, so a label produced
later could only ever say "a tool ran".

Stored as ``{i18n_key, values}``, never as a sentence — the reader's language
is theirs at the moment they read, not ours at the moment we wrote. The same
keys are resolved by the frontend for the live card and by
``core.i18n_effects`` for the export.

Natives declare a builder; a third-party MCP tool cannot (its server names and
shapes its own tools), so its label is DERIVED from the registered name. That
is the same split as the mutation policy, for the same reason — and the
completeness assert covers exactly the declaring half.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from src.core.config import settings
from src.core.constants import MCP_TOOL_NAME_PREFIX
from src.core.i18n_effects import readable_label_key
from src.core.text_clip import clip_on_word
from src.domains.agents.effects.label_targets import item_title

if TYPE_CHECKING:
    from src.domains.agents.registry import AgentRegistry

#: A builder reads the call arguments and returns the values its wording needs.
LabelValuesBuilder = Callable[[dict[str, Any]], dict[str, Any]]

#: Prefix under which a draft executor is recorded (``draft:email``).
DRAFT_TOOL_PREFIX = "draft:"

#: Wording used when a row carries no readable label of its own.
GENERIC_LABEL_KEY = "effects.labels.generic"

#: The executor every confirmed application operation is claimed under.
APPLICATION_EXECUTOR = "draft:application_action"

#: Where each application operation names itself, by its tool (``…app.create_ticket``).
APPLICATION_LABEL_PREFIX = "effects.labels.app."

#: The wording an application row carried before each operation named itself
#: (v6.0.0): read again through the operation it recorded (ADR-263 amendment 2026-12-03).
_NAMED_APPLICATION_KEY = "effects.labels.draft.application_action_named"

#: A row the SMS settings claimed before they passed a label: the area is known from
#: its approval reference, the operation was never recorded on the row.
_SMS_SETTINGS_APPROVAL_PREFIX = "ui:sms:"
_SMS_FROM_SETTINGS_KEY = f"{APPLICATION_LABEL_PREFIX}sms_from_settings"


def application_label_key(tool_name: str) -> str:
    """The register wording of one application operation, by its tool.

    Args:
        tool_name: The operation's tool (``create_lia_reminder_tool``).

    Returns:
        ``effects.labels.app.<tool without _tool>``, a key every catalogue carries
        for every acting operation (boot-asserted).
    """
    return f"{APPLICATION_LABEL_PREFIX}{tool_name.removesuffix('_tool')}"


#: How many items of a list value a label names before counting the rest.
LIST_ITEMS_SHOWN = 3


def _text(value: Any, fallback: str = "?") -> str:
    """One readable, bounded value out of whatever the model sent."""
    if value is None or value == "":
        return fallback
    if isinstance(value, list | tuple):
        # The first three, and how many the sentence leaves out: a run that
        # reached five hosts must not read as one that reached three.
        shown = ", ".join(str(item) for item in value[:LIST_ITEMS_SHOWN])
        rest = len(value) - LIST_ITEMS_SHOWN
        value = (f"{shown}, +{rest}" if rest > 0 else shown) or fallback
    # On a word boundary with an ellipsis: a card that ended on « posture cr »
    # read as broken, not as shortened (2026-09-23). The bound is the operator's
    # (the ellipsis counts inside it), read at claim time: a paragraph fits,
    # and the card wraps it rather than stopping after a few words (2026-09-24).
    return clip_on_word(" ".join(str(value).split()), settings.effect_label_value_max_chars)


def _first(arguments: dict[str, Any], *names: str, fallback: str = "?") -> str:
    """The first named argument that carries something.

    An id names nothing a person reads: when the turn published the item it
    designates, its title is named instead (ADR-367, ``label_targets``).
    """
    for name in names:
        if arguments.get(name):
            value = arguments[name]
            if name.endswith("_id") and (title := item_title(value)):
                value = title
            return _text(value, fallback)
    return fallback


def _target(*names: str) -> LabelValuesBuilder:
    """Builder for the common ``{target}`` wording."""
    return lambda arguments: {"target": _first(arguments, *names)}


def _recipient(*names: str) -> LabelValuesBuilder:
    """Builder for the common ``{recipient}`` wording."""
    return lambda arguments: {"recipient": _first(arguments, *names)}


def _count(*names: str) -> LabelValuesBuilder:
    """Builder for a wording counting items."""

    def build(arguments: dict[str, Any]) -> dict[str, Any]:
        for name in names:
            value = arguments.get(name)
            if isinstance(value, list | tuple | set):
                return {"count": len(value)}
            if value:
                return {"count": 1}
        return {"count": 0}

    return build


def _draft_content(arguments: dict[str, Any]) -> dict[str, Any]:
    """A draft's content: an executor is called with ``{"draft": {...}}``."""
    content = arguments.get("draft")
    content = content if isinstance(content, dict) else {}
    inner = content.get("content")
    return {**content, **inner} if isinstance(inner, dict) else content


def _draft(*names: str, key: str = "target") -> LabelValuesBuilder:
    """Builder reading inside a draft's content rather than the arguments."""
    return lambda arguments: {key: _first(_draft_content(arguments), *names)}


def _sms_recipients(arguments: dict[str, Any]) -> dict[str, Any]:
    """A confirmed SMS draft names whom it went to, as its card named them."""
    recipients = _draft_content(arguments).get("recipients")
    names = [
        str(item.get("name") or item.get("line") or "")
        for item in recipients or []
        if isinstance(item, dict)
    ]
    return {"recipient": ", ".join(filter(None, names)) or None}


def _nothing(_arguments: dict[str, Any]) -> dict[str, Any]:
    """Builder for a wording that names nothing (the sandbox)."""
    return {}


#: Every capability that CLAIMS an effect declares how it reads. Keys are the
#: registered tool name, or ``draft:<type>`` for a confirmed draft's executor.
#: Completeness is asserted at boot — an omission is refused, never inferred.
EFFECT_LABEL_BUILDERS: dict[str, LabelValuesBuilder] = {
    # --- acting tools -------------------------------------------------------
    "control_hue_light_tool": _target("light_name", "name", "room", "target"),
    "control_hue_room_tool": _target("room_name", "room", "name", "target"),
    "activate_hue_scene_tool": _target("scene_name", "scene", "name"),
    "apply_labels_tool": _count("label_ids", "labels", "message_ids"),
    "remove_labels_tool": _count("label_ids", "labels", "message_ids"),
    "complete_task_tool": _target("title", "task_title", "task_id"),
    "rename_task_list_tool": _target("title"),
    "move_task_tool": _target("title", "task_id"),
    # A reminder created by conversation WRITES; it declared  and was
    # therefore recorded nowhere until 2026-09-06 (ADR-268). The label names
    # what the reader asked to be reminded of, never the whole request.
    "create_reminder_tool": _target("content", "original_message"),
    # LIA calls the account holder (phone-as-a-channel, lot 3): the objective
    # is what the row can name; an empty one reads as a catch-up in the wording.
    "call_me_tool": _target("objective"),
    # An e-mail to the account holder themselves (ADR-314): the subject is what
    # the row names — the recipient is always the reader.
    "send_email_to_me_tool": _target("subject", "content_instruction"),
    # The person's own mailbox drafts (ADR-344), saved, edited or trashed with no
    # confirmation. A reply's call names nothing readable (the message it answers
    # is an id), and a deletion may select its drafts by a query: both say what
    # was done, never a "?".
    "create_mailbox_draft_tool": _target("subject", "to", "content_instruction", "body"),
    "create_mailbox_reply_draft_tool": _nothing,
    "create_mailbox_forward_draft_tool": _target("to"),
    "update_mailbox_draft_tool": _target("subject", "instructions", "to", "body"),
    "delete_mailbox_drafts_tool": _nothing,
    # ADR-369: read / unread on any provider — the label counts, never names.
    "set_email_read_state_tool": _count("message_ids"),
    "send_peer_message_tool": _recipient("recipient_name"),
    # ADR-369, lot 4: the sort counts, and a folder is named as the person named it.
    "organize_emails_tool": _count("message_ids"),
    "manage_mail_folder_tool": _target("name", "folder"),
    # ADR-369, lot 6: named as the person named it, else by its id.
    "manage_files_tool": _target("name", "file_name", "file_id"),
    "toggle_scheduled_action_tool": _target("name", "action_name", "action_id"),
    # Media, lot G: one film kept on the watch list or taken out. Its call carries
    # TMDB's number, which a line never shows: the film is named by its title when
    # the turn showed it (``_NAMED_VARIANTS``), and the way is said (``_WAY_VARIANTS``).
    "update_watchlist_tool": _nothing,
    "update_series_watchlist_tool": _nothing,
    # Workboard (ADR-276). `create` names the title it was given; the three
    # others name the ticket as the person referred to it — an id or a
    # title, whichever they said, because that is what they will recognise.
    "create_ticket_tool": _target("title"),
    "update_ticket_tool": _target("ticket", "title"),
    "comment_ticket_tool": _target("ticket"),
    "browser_task_tool": _target("task", "instruction", "url"),
    "activate_skill_tool": _target("skill_name", "name", "skill_id"),
    # Rows recorded while the chat tool installed by itself; since ADR-327 it only
    # proposes, and the card's click is recorded as `skill_proposal_install`.
    "import_user_skill": _target("skill_name", "name", "source"),
    "set_current_item": _target("reference", "item_id", "domain"),
    "generate_image": _target("prompt", "description"),
    "edit_image": _target("prompt", "instruction", "image_id"),
    "generate_document": _target("title", "filename", "subject"),
    "generate_interactive_page": _target("title", "filename"),
    "run_python_tool": _nothing,
    # ADR-298: a NETWORK sandbox run is a distinct act — it reached hosts.
    "python_sandbox_network": _target("hosts"),
    "run_skill_script": _target("skill_name", "script", "name"),
    # ADR-327 lot 2: a skill's own shell command, in the throwaway container.
    "run_skill_command": _target("skill_name", "name"),
    # ADR-327 lot 3: a skill's command that reached hosts — a network act of its own.
    "skill_command_network": _target("hosts"),
    # --- confirmed drafts ---------------------------------------------------
    "draft:application_action": _nothing,
    "draft:email": _draft("to", "recipient", key="recipient"),
    "draft:email_reply": _draft("to", "recipient", key="recipient"),
    "draft:email_forward": _draft("to", "recipient", key="recipient"),
    "draft:email_delete": _draft("subject", "message_id"),
    # A mailbox draft sent (ADR-344): whoever it reached first.
    "draft:mailbox_draft_send": _draft("to", "cc", "bcc", key="recipient"),
    "draft:browser_commitment": _draft("label"),
    # A sign-in with a kept login (ADR-419): the site alone, never the identifier.
    "draft:browser_sign_in": _draft("site"),
    "draft:email_filter": _nothing,
    "draft:email_filter_delete": _nothing,
    "draft:vacation_responder": _nothing,
    "draft:event": _draft("summary", "title"),
    "draft:event_answer": _draft("summary"),
    "draft:file_share": _draft("name", "file_id"),
    "draft:event_update": _draft("summary", "title", "event_id"),
    "draft:event_delete": _draft("summary", "title", "event_id"),
    "draft:contact": _draft("name", "display_name"),
    "draft:contact_update": _draft("name", "display_name", "contact_id"),
    "draft:contact_delete": _draft("name", "display_name", "contact_id"),
    "draft:task": _draft("title", "name"),
    "draft:task_update": _draft("title", "name", "task_id"),
    "draft:task_delete": _draft("title", "name", "task_id"),
    "draft:reminder_delete": _draft("content", "title", "reminder_id"),
    # Workboard (ADR-276): the tool builds a draft and never acts; the
    # executor is what claims the effect, so the label lives on the draft.
    "draft:ticket_delete": _draft("title", "ticket_id"),
    "draft:scheduled_action": _draft("name", "title", "instruction"),
    "draft:file_delete": _draft("name", "filename", "file_id"),
    "draft:label_delete": _draft("name", "label_name", "label_id"),
    "draft:document_append": _draft("document_title", "title", "file_id"),
    "draft:document_replace": _draft("document_title", "title", "file_id"),
    "draft:spreadsheet_write": _draft("spreadsheet_title", "title", "file_id"),
    "draft:peer_message": _draft("recipient_name", "to", "peer_id", key="recipient"),
    "draft:phone_call": _draft("callee_name", "phone", "to", key="recipient"),
    # An SMS handed to the person's iPhone (spec 2026-11-18, § 5.8): whom it went to.
    "draft:sms": _sms_recipients,
    "draft:devops_task": _draft("server", "target", "command"),
}


#: Builds the values of a ``_named`` wording; None when the item is not known.
NamedValuesBuilder = Callable[[dict[str, Any]], dict[str, Any] | None]


def _shown_item(
    argument: str, recipient: str | None = None, *, field: str | None = None
) -> NamedValuesBuilder:
    """The item an id argument designates, by the words the turn showed it with.

    ``field`` names the payload field a provider's NUMBER lives under (a film's
    ``tmdb_id``): a bare number is looked up there and nowhere else.
    """

    def build(arguments: dict[str, Any]) -> dict[str, Any] | None:
        title = item_title(arguments.get(argument), field=field)
        if title is None:
            return None
        values = {"target": _text(title)}
        return {**values, "recipient": _first(arguments, recipient)} if recipient else values

    return build


def _shown_items(argument: str) -> NamedValuesBuilder:
    """Several items an id list designates — named only when EVERY one is known.

    Naming the known half of a deletion would read as the whole of it.
    """

    def build(arguments: dict[str, Any]) -> dict[str, Any] | None:
        identifiers = arguments.get(argument)
        if not isinstance(identifiers, list) or not identifiers:
            return None
        titles = [item_title(identifier) for identifier in identifiers]
        if any(title is None for title in titles):
            return None
        return {"target": _text(titles)}

    return build


def _shown_work(kind: Literal["movie", "tv"]) -> NamedValuesBuilder:
    """Name the typed work; historical film and broadcast-film carriers predate kind."""

    def build(arguments: dict[str, object]) -> dict[str, object] | None:
        title = item_title(
            arguments.get("tmdb_id"),
            field="tmdb_id",
            matches=lambda carrier: carrier.get("kind", "movie") == kind,
        )
        return {"target": _text(title)} if title is not None else None

    return build


def _sent_reply(arguments: dict[str, Any]) -> dict[str, Any] | None:
    """A confirmed reply or forward: the message it answered, and whom it reached.

    The draft copied the original's subject when it was built; one that did not
    is named by the message the turn showed.
    """
    content = _draft_content(arguments)
    title = content.get("original_subject") or item_title(content.get("message_id"))
    if not isinstance(title, str) or not title.strip():
        return None
    return {"target": _text(title), "recipient": _first(content, "to", "recipient")}


#: Acts on ONE item (or a list of them) whose call names it by an id: the
#: ``_named`` variant of their key names it when known (ADR-367) — the reply the
#: incident of 2026-10-29 drafted said « a reply draft was saved » and never to
#: WHICH message. Keys follow ``EFFECT_LABEL_BUILDERS``.
_NAMED_VARIANTS: dict[str, NamedValuesBuilder] = {
    "create_mailbox_reply_draft_tool": _shown_item("message_id"),
    "create_mailbox_forward_draft_tool": _shown_item("message_id", recipient="to"),
    "update_mailbox_draft_tool": _shown_item("mailbox_draft_id"),
    "delete_mailbox_drafts_tool": _shown_items("mailbox_draft_ids"),
    "update_watchlist_tool": _shown_work("movie"),
    "update_series_watchlist_tool": _shown_work("tv"),
    "draft:email_reply": _sent_reply,
    "draft:email_forward": _sent_reply,
}


@dataclass(frozen=True, slots=True)
class _TwoWay:
    """An act that goes one of two ways, said by a boolean argument of its call."""

    argument: str
    on: str
    off: str

    @property
    def ways(self) -> tuple[str, str]:
        """The two suffixes the act's wording can take."""
        return (self.on, self.off)

    def way(self, arguments: dict[str, Any]) -> str | None:
        """Which way this call goes; None when it does not say.

        Only a real boolean says it: a value nobody validated (``"true"``, ``1``)
        is never read as a way, and the wording that says neither stays.
        """
        value = arguments.get(self.argument)
        if not isinstance(value, bool):
            return None
        return self.on if value else self.off


#: Acts that go one of two ways and whose CALL says which: the ``_<way>`` variant of
#: their key says it — a line reading « watch list updated » would withhold a fact
#: the register holds. An act whose call does not know the way keeps one wording for
#: both (the routine switch inverts the state it observes). Keys follow
#: ``EFFECT_LABEL_BUILDERS``; the neutral key stays, for the rows written before a
#: way was said and for a call that does not say it.
_WAY_VARIANTS: dict[str, _TwoWay] = {
    "update_watchlist_tool": _TwoWay("keep", on="kept", off="removed"),
    "update_series_watchlist_tool": _TwoWay("keep", on="kept", off="removed"),
    "set_email_read_state_tool": _TwoWay("read", on="read", off="unread"),
}

#: Confirmed application operations that go one of two ways, and where their INTENT
#: says which (the record holding the boolean, then the boolean): the ``_<way>``
#: variant of the operation's wording names the act — « Canal de messagerie
#: désactivé », never « activé ou désactivé » — in the register and in the headline
#: of the result card, which reads the register's sentence (ADR-410). The neutral
#: wording stays for a row written before the way was said.
_APPLICATION_WAYS: dict[str, tuple[str, _TwoWay]] = {
    "channel_binding.update": (
        "channel_binding",
        _TwoWay("is_active", on="enabled", off="disabled"),
    ),
    "discussion_context.use": (
        "discussion_context_use",
        _TwoWay("usable", on="restored", off="excluded"),
    ),
    "generated_assets.retention.update": (
        "asset_retention.request",
        _TwoWay("kept", on="kept", off="released"),
    ),
    "memories.pin": ("memory_pin", _TwoWay("pinned", on="pinned", off="unpinned")),
    "peer_block.update": (
        "peer_block.request",
        _TwoWay("blocked", on="blocked", off="unblocked"),
    ),
    "personal_mcp.state.update": (
        "personal_mcp_state.request",
        _TwoWay("enabled", on="enabled", off="disabled"),
    ),
    "relation_favorite.update": (
        "relation_favorite",
        _TwoWay("starred", on="starred", off="unstarred"),
    ),
    "routine_state.update": ("routine_state", _TwoWay("enabled", on="enabled", off="paused")),
    "shared_mcp_preferences.update": (
        "shared_mcp_server",
        _TwoWay("enabled_for_user", on="enabled", off="disabled"),
    ),
    "sms_sender_block.update": (
        "sms_sender_block",
        _TwoWay("blocked", on="blocked", off="unblocked"),
    ),
}


def _application_way(operation: str, intent: object) -> str | None:
    """Which way a confirmed two-way operation goes, as its intent says; None otherwise."""
    entry = _APPLICATION_WAYS.get(operation)
    if entry is None:
        return None
    path, two_way = entry
    record = intent
    for part in path.split("."):
        record = record.get(part) if isinstance(record, dict) else None
    return two_way.way(record) if isinstance(record, dict) else None


def _varied(
    tool_name: str, key: str, arguments: dict[str, Any]
) -> tuple[str, dict[str, Any] | None]:
    """The key an act's variants choose, and the values of its ``_named`` one.

    The way first, then the item: « kept », then « “Inception” kept ».

    Args:
        tool_name: Registered tool name, or ``draft:<type>``.
        key: The act's own key.
        arguments: The call arguments, by name.

    Returns:
        The key to store, and the named variant's values — None when the item is
        not known, the act's own builder then filling the wording.
    """
    two_way = _WAY_VARIANTS.get(tool_name)
    way = two_way.way(arguments) if two_way is not None else None
    if way is not None:
        key = f"{key}_{way}"
    variant = _NAMED_VARIANTS.get(tool_name)
    named = variant(arguments) if variant is not None else None
    return (f"{key}_named", named) if named is not None else (key, None)


def _application_label(arguments: dict[str, Any]) -> dict[str, Any] | None:
    """Name a registered confirmed operation without copying its payload.

    Each acting operation has its own wording, in every language (boot-asserted):
    a person reads « Jeton SMS créé », never the tool's technical name, which in
    French read « Action dans l'application : create lia sms ingestion token »
    (ADR-263 amendment 2026-12-03). The operation registry is the authority; read
    operations cannot claim an act. Native card titles can be generic, so they
    cannot distinguish the action. Nothing from title, intent, proofs or
    before/after enters the label's values; the one boolean a two-way operation's
    intent declares (``_APPLICATION_WAYS``) only chooses which of its two wordings
    is stored. A malformed payload keeps the legacy key.
    """
    from src.domains.agents.application.operation_spec import OperationKind
    from src.domains.agents.application.registry import APPLICATION_OPERATIONS

    content = arguments.get("draft")
    if not isinstance(content, dict):
        return None
    if isinstance(content.get("content"), dict):
        content = content["content"]
    operation = content.get("operation_id")
    title = content.get("title")
    if not isinstance(operation, str) or not isinstance(title, str) or not title.strip():
        return None
    try:
        spec = APPLICATION_OPERATIONS.get(operation)
    except KeyError:
        return None
    if spec.kind == OperationKind.READ:
        return None
    key = application_label_key(spec.tool_name)
    if (way := _application_way(spec.operation_id, content.get("intent"))) is not None:
        key = f"{key}_{way}"
    return {"i18n_key": key, "values": {"operation": spec.operation_id}}


def build_effect_label(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """The stored label of one effect.

    Never raises and never returns ``None``: a register that drops a line
    because a wording was missing would be less trustworthy than one that says
    "an action ran".

    Args:
        tool_name: Registered tool name, or ``draft:<type>`` for an executor.
        arguments: The call arguments, by name.

    Returns:
        ``{"i18n_key": ..., "values": {...}}``, ready to be encrypted.
    """
    builder = EFFECT_LABEL_BUILDERS.get(tool_name)
    if builder is not None:
        key = (
            f"effects.labels.draft.{tool_name[len(DRAFT_TOOL_PREFIX):]}"
            if tool_name.startswith(DRAFT_TOOL_PREFIX)
            else f"effects.labels.{tool_name}"
        )
        try:
            if tool_name == APPLICATION_EXECUTOR:
                if (application := _application_label(arguments)) is not None:
                    return application
            else:
                key, named = _varied(tool_name, key, arguments)
                if named is not None:
                    return {"i18n_key": key, "values": named}
            return {"i18n_key": key, "values": builder(arguments)}
        except Exception:  # noqa: BLE001 - a wording must never break an effect
            return {"i18n_key": key, "values": {}}

    if tool_name.startswith(f"{MCP_TOOL_NAME_PREFIX}_"):
        from src.domains.agents.effects.confirmation import readable_tool_name

        return {
            "i18n_key": "effects.labels.mcp",
            "values": {"tool": readable_tool_name(tool_name)},
        }

    from src.domains.agents.effects.confirmation import readable_tool_name

    return {
        "i18n_key": "effects.labels.generic",
        "values": {"tool": readable_tool_name(tool_name)},
    }


def readable_label(row: Any) -> tuple[str, dict[str, Any]]:
    """What one ledger row says it did, as a key and its values (ADR-263).

    The single reader shared by every consumer — the card under a bubble, the
    debug panel, the endpoint and the export — so none of them can describe the
    same row differently. A row written before its operation named itself is read
    through the operation it recorded, and a row whose label is absent or
    unreadable (written by an older version, or a rotated key) still yields a
    line a person can read: never a raw tool name (ADR-263 amendment 2026-12-03).

    Args:
        row: An ``AgentEffect`` row.

    Returns:
        ``(i18n key, values)``.
    """
    from src.domains.agents.effects.repository import EffectLedgerRepository

    label = EffectLedgerRepository.decrypted_label(row) or {}
    key = str(label.get("i18n_key") or "")
    values = label.get("values")
    if not key:
        key, readable = _unlabelled(row)
    else:
        readable = values if isinstance(values, dict) else {}
        if key == _NAMED_APPLICATION_KEY:
            key = _application_key_of(readable) or key
        elif key == GENERIC_LABEL_KEY and "tool" not in readable:
            readable = {**readable, "tool": _humanised_tool(row)}
    # A notification is read by the wording of its kind (the exports read it so too).
    return (readable_label_key(key, readable), readable)


def _application_key_of(values: dict[str, Any]) -> str | None:
    """The wording of the application operation a legacy row recorded, if still known."""
    from src.domains.agents.application.registry import APPLICATION_OPERATIONS

    operation = values.get("operation")
    if not isinstance(operation, str):
        return None
    try:
        return application_label_key(APPLICATION_OPERATIONS.get(operation).tool_name)
    except KeyError:
        return None


def _unlabelled(row: Any) -> tuple[str, dict[str, Any]]:
    """Name a row written without a label from what the row itself still says.

    An application row of the SMS settings is known by its approval reference; any
    other application row says an application action was confirmed; any other tool
    is named by its humanised name, never its registered one.
    """
    if str(getattr(row, "tool_name", "") or "") == APPLICATION_EXECUTOR:
        approval = str(getattr(row, "approval_ref", "") or "")
        if approval.startswith(_SMS_SETTINGS_APPROVAL_PREFIX):
            return _SMS_FROM_SETTINGS_KEY, {}
        return "effects.labels.draft.application_action", {}
    return GENERIC_LABEL_KEY, {"tool": _humanised_tool(row)}


def _humanised_tool(row: Any) -> str:
    """The row's tool as words a person can read (``draft:email`` → ``email``)."""
    from src.domains.agents.effects.confirmation import readable_tool_name

    tool = str(getattr(row, "tool_name", "") or "")
    return readable_tool_name(tool.removeprefix(DRAFT_TOOL_PREFIX))


def assert_effect_label_completeness(registry: AgentRegistry | None = None) -> None:
    """Assert every capability that can claim an effect has a label (ADR-085).

    Covers the DECLARING half only: a third-party MCP tool derives its label
    from its registered name, exactly as it derives its mutation policy.

    Raises:
        AssertionError: Listing every capability with no label builder.
    """
    from src.domains.agents.registry import get_global_registry
    from src.domains.agents.registry.catalogue import ACTING_POLICIES, MCP_TOOL_NAME_PREFIX
    from src.domains.agents.services.draft_executor_types import (
        EXECUTOR_REGISTRY,
        UNGATED_EXECUTORS,
    )

    missing: list[str] = []

    if registry is None:
        registry = get_global_registry()
    for manifest in registry.list_tool_manifests():
        name = str(getattr(manifest, "name", ""))
        if name.startswith(f"{MCP_TOOL_NAME_PREFIX}_"):
            continue
        policy = getattr(manifest, "mutation_policy", None)
        # ``draft`` tools do not claim: their executor does, and it is checked
        # below under its own name.
        if policy in ACTING_POLICIES - {"draft"} and name not in EFFECT_LABEL_BUILDERS:
            missing.append(name)

    for draft_type in EXECUTOR_REGISTRY:
        # An executor that claims no effect of its own needs no label for one.
        if draft_type in UNGATED_EXECUTORS:
            continue
        if f"{DRAFT_TOOL_PREFIX}{draft_type}" not in EFFECT_LABEL_BUILDERS:
            missing.append(f"{DRAFT_TOOL_PREFIX}{draft_type}")

    missing.extend(_application_operations_without_wording())

    if missing:
        raise AssertionError(
            f"{len(missing)} capability(ies) can claim an effect with no label "
            f"builder: {sorted(missing)}. Add one to EFFECT_LABEL_BUILDERS and its "
            "wording to core/i18n_effects.py, in all six languages (an application "
            "operation: effects.labels.app.<tool>)."
        )


def _application_operations_without_wording() -> list[str]:
    """Every acting application operation whose register wording a language lacks."""
    from src.core.i18n_effects import EFFECT_LABELS
    from src.domains.agents.application.operation_spec import OperationKind
    from src.domains.agents.application.registry import APPLICATION_OPERATIONS

    missing: list[str] = []
    for spec in APPLICATION_OPERATIONS.all():
        if spec.kind == OperationKind.READ:
            continue
        key = application_label_key(spec.tool_name)
        entry = _APPLICATION_WAYS.get(spec.operation_id)
        ways = entry[1].ways if entry is not None else ()
        missing.extend(
            f"{worded} ({language})"
            for worded in (key, *(f"{key}_{way}" for way in ways))
            for language, table in EFFECT_LABELS.items()
            if worded not in table
        )
    return missing
