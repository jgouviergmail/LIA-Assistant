"""Compact envelope previews with complete, local message disclosures.

Identity, subject, date and state remain visible; recipients, digest, body and
attachments stay reachable without another fetch. Collection presentation folds
after the shared email limit without removing any selected message.
"""

from __future__ import annotations

from typing import Any

from src.core.constants import HTML_EMAIL_SNIPPET_MAX_CHARS
from src.core.i18n_cards import CardLabel, card_label
from src.core.i18n_classification import classification_label
from src.core.i18n_drafts import get_draft_preview_labels
from src.core.i18n_v3 import V3Messages
from src.core.mail_reply_state import REPLY_STATE_KEY
from src.domains.agents.display.components.base import (
    BaseComponent,
    RenderContext,
    compact_html,
    escape_html,
    format_date,
    format_email_body,
    render_attachments,
    render_chip,
    render_chip_row,
    render_collapsible,
    render_d_row,
    render_desc_block,
    render_section_header,
    truncate,
    wrap_with_response,
)
from src.domains.agents.display.components.card_content import (
    render_linked_title,
    render_text_content,
)
from src.domains.agents.display.components.classification_badges import (
    classification_badges,
    is_urgent,
)
from src.domains.agents.display.components.email_body import render_email_body
from src.domains.agents.display.components.email_parties import render_email_parties
from src.domains.agents.display.components.reply_state_chips import (
    conversation_size,
    is_answered,
    reply_state_chips,
)
from src.domains.agents.display.icons import Icons
from src.domains.agents.display.mailbox_draft import is_mailbox_draft
from src.domains.agents.display.values import list_values, nonnegative_integer, scalar_text
from src.infrastructure.email.recipients import read_recipients


def _envelope_tone(is_unread: bool, is_important: bool) -> str:
    """The envelope's colour, from the mail's states: unread, important, both.

    Args:
        is_unread: The mailbox says the mail was not read.
        is_important: The mailbox marks the mail important.

    Returns:
        The illustration tone: red, green, amber or gray.
    """
    if is_unread and is_important:
        return "red"
    if is_unread:
        return "green"
    return "amber" if is_important else "gray"


def _signal(symbol: str, title: str) -> str:
    """One signal: the conversation chip's shape, its glyph, named by its title."""
    return (
        f'<span class="lia-chip lia-chip--thread lia-email__signal" title="{escape_html(title)}">'
        f'<span class="material-symbols-outlined">{escape_html(symbol)}</span></span>'
    )


def _star_names(data: dict[str, Any], is_important: bool, language: str) -> list[str]:
    """What the one star says: starred by the person, marked important, or both."""
    names = []
    if "STARRED" in list_values(data.get("labelIds")):
        names.append(card_label("email_starred", language))
    if is_important:
        names.append(V3Messages.get_important(language))
    return names


def _render_signals(
    data: dict[str, Any],
    is_unread: bool,
    is_important: bool,
    thread_count: int,
    language: str,
) -> str:
    """The mail's signals, at the top right of its head (owner requests 2026-11-24).

    Unread, the star, urgency and the size of its conversation read in ONE
    shape, the conversation chip's: a tinted chip and its glyph. Starred and
    important are ONE star, named by its title; urgency is a red « ! ».

    Args:
        data: The received message (its labels, its classification).
        is_unread: The mailbox says the mail was not read.
        is_important: The mailbox marks it important.
        thread_count: How many messages its conversation holds.
        language: The reader's language, for the signals' names.

    Returns:
        The signals' HTML, or "" when the mail carries none.
    """
    signals = []
    if is_unread:
        signals.append(
            _signal(Icons.MARK_EMAIL_UNREAD, V3Messages.get_unread(language).capitalize())
        )
    star = _star_names(data, is_important, language)
    if star:
        signals.append(_signal(Icons.STAR, " · ".join(star)))
    if is_urgent(data.get("classification")):
        signals.append(
            '<span class="lia-chip lia-chip--red lia-email__signal" '
            f'title="{escape_html(classification_label("urgent", language))}">'
            '<span class="lia-email__signal-mark" aria-hidden="true">!</span></span>'
        )
    if thread_count > 1:
        signals.append(render_chip(f"{thread_count}", "thread", Icons.FORUM))
    return f'<span class="lia-email__signals">{"".join(signals)}</span>' if signals else ""


def _render_from(sender_name: str, sender_email: str) -> str:
    """Who wrote, under the envelope on the card's own edge (owner request 2026-11-24).

    The name links to the address it wrote from; the address is said on its own
    line only when it says more than the name.

    Args:
        sender_name: The sender's name, or the address when none was given.
        sender_email: The address it wrote from ("" when unknown).

    Returns:
        The sender block's HTML.
    """
    name = escape_html(sender_name)
    sender = (
        f'<a class="lia-email__sender" href="mailto:{escape_html(sender_email)}">{name}</a>'
        if sender_email
        else f'<span class="lia-email__sender">{name}</span>'
    )
    if sender_email and sender_email.lower() != sender_name.lower():
        sender += f'<span class="lia-email__address">{escape_html(sender_email)}</span>'
    return f'<div class="lia-email__from">{sender}</div>'


class EmailCard(BaseComponent):
    """
    Compact envelope with visible source identity and complete local disclosures.
    """

    def render(
        self,
        data: dict[str, Any],
        ctx: RenderContext,
        assistant_comment: str | None = None,
        suggested_actions: list[dict[str, str]] | None = None,
        with_wrapper: bool = True,
        is_first_item: bool = True,
        is_last_item: bool = True,
    ) -> str:
        """
        Render email as modern card with optional wrapper.

        Args:
            data: Email data dict
            ctx: Render context (viewport, language, timezone)
            assistant_comment: Optional LLM comment to display above card
            suggested_actions: Optional action buttons (defaults to reply/forward)
            with_wrapper: If True, wrap with response zones
            is_first_item: If True, add top separator (for list rendering)
            is_last_item: If True, add bottom separator (for list rendering)

        Returns:
            HTML string
        """
        # Extract data with safe defaults
        subject = scalar_text(data.get("subject")) or V3Messages.get_no_subject(ctx.language)
        is_draft = is_mailbox_draft(data)
        # A draft's sender is always the person: it is headed by its recipients.
        sender_name, sender_email = (
            (self._draft_heading(data, ctx.language), "")
            if is_draft
            else (self._get_sender(data), self._get_sender_email(data))
        )
        date_raw = data.get("date") or data.get("internalDate", "")
        snippet = scalar_text(data.get("snippet"))
        is_unread = self._is_unread(data)
        attachments = [
            item for item in list_values(data.get("attachments")) if isinstance(item, dict)
        ]
        has_attachments = bool(attachments) or data.get("hasAttachment") is True
        is_important = data.get("isImportant") is True or "IMPORTANT" in list_values(
            data.get("labelIds")
        )
        # The conversation's size as its mailbox told it (ADR-379), else a count a
        # producer wrote on the message.
        thread_count = (
            conversation_size(data.get(REPLY_STATE_KEY))
            or nonnegative_integer(data.get("threadCount"))
            or 1
        )

        # Build email web URL (provider-aware: Gmail has per-message URLs, Apple does not)
        url = self._build_email_web_url(data)

        # Format date with full date + time (using format_date with relative for recent, short for older)
        date_formatted = format_date(
            date_raw,
            language=ctx.language,
            timezone=ctx.timezone,
            format_type="relative",
            include_time=True,
        )

        # Unified render - CSS handles responsive adaptation
        card_html = self._render_card(
            subject=subject,
            url=url,
            sender_name=sender_name,
            sender_email=sender_email,
            date_formatted=date_formatted,
            snippet=snippet,
            is_unread=is_unread,
            has_attachments=has_attachments,
            is_important=is_important,
            thread_count=thread_count,
            attachments=attachments,
            ctx=ctx,
            data=data,
        )

        # Wrap with response zones if requested
        if with_wrapper:
            # A draft offers no « Reply » nor « Forward »: they would answer
            # the person's own unsent message (ADR-344).
            actions = (
                suggested_actions
                if suggested_actions is not None
                else ([] if is_draft else self._get_actions(ctx.language))
            )
            return wrap_with_response(
                card_html=card_html,
                assistant_comment=assistant_comment,
                suggested_actions=actions,
                domain="email",
                with_top_separator=is_first_item,
                with_bottom_separator=is_last_item,
            )

        return card_html

    def _render_card(
        self,
        subject: str,
        url: str,
        sender_name: str,
        sender_email: str,
        date_formatted: str,
        snippet: str,
        is_unread: bool,
        has_attachments: bool,
        is_important: bool,
        thread_count: int,
        attachments: list[dict[str, Any]],
        ctx: RenderContext,
        data: dict[str, Any],
    ) -> str:
        """Unified email card using Design System v4 components."""
        unread_class = "lia-email--unread" if is_unread else "lia-email--read"
        important_class = "lia-email--important" if is_important else ""
        nested_class = self._nested_class(ctx)

        # --- Card top: the envelope, and beside it the subject then the date ---
        initials = self._get_initials(sender_name)

        illus_color = _envelope_tone(is_unread, is_important)

        # When the mail came, under the subject.
        date_line = escape_html(date_formatted)

        # The subject is the card's title: beside the envelope, with room for two
        # lines, then the date below it (owner request 2026-11-24).
        subject_html = render_linked_title(
            subject, url, class_name="lia-card-top__title lia-email__subject"
        )
        date_html = f'<div class="lia-card-top__subtitle">{date_line}</div>' if date_line else ""
        # Above it, as an event's: what the mail is and where it stands, its
        # signals pinned to the top right corner, the marks wrapping beside them.
        marks_html = self._render_marks(data, ctx)
        signals_html = _render_signals(data, is_unread, is_important, thread_count, ctx.language)
        overline_html = (
            # The signals lead: a float stands where it starts, so first is top right.
            f'<div class="lia-card-top__overline">{signals_html}'
            + (f'<span class="lia-email__marks">{marks_html}</span>' if marks_html else "")
            + "</div>"
            if marks_html or signals_html
            else ""
        )
        card_top_html = compact_html(f"""
            <div class="lia-card-top lia-email__head">
                <div class="lia-illus lia-illus--{illus_color}">
                    <span>{escape_html(initials)}</span>
                </div>
                <div class="lia-card-top__info">
                    {overline_html}
                    {subject_html}
                    {date_html}
                </div>
            </div>
        """)

        from_html = _render_from(sender_name, sender_email)

        # --- What the mail holds, under the sender: each file by its name (owner request
        # 2026-12-02); a mail said to hold files none of which is listed keeps one chip ---
        files_html = self._render_files(attachments, has_attachments, ctx)

        # --- Snippet ---
        snippet_html = (
            f'<p class="lia-email__snippet">'
            f"{escape_html(truncate(snippet, HTML_EMAIL_SNIPPET_MAX_CHARS))}</p>"
            if snippet
            else ""
        )

        # --- Digest (detail=summary, ADR-287): drawn instead of a body ---
        digest_html = self._render_digest(data, ctx)

        # One local disclosure keeps the complete received message accessible; its files stand
        # on the card itself, named, never a second time here.
        details = digest_html + self._render_body_content(data, ctx)
        body_html = (
            render_collapsible(
                trigger_text=V3Messages.get_see_more(ctx.language),
                content_html=details,
                initially_open=False,
                with_separator=False,
            )
            if details
            else ""
        )

        return compact_html(f"""
            <div class="lia-card lia-email {unread_class} {important_class} {nested_class}">
                <div class="lia-email__overview">
                    {card_top_html}
                    {from_html}
                    {files_html}
                    {snippet_html}
                </div>
                {body_html}
            </div>
        """)

    @staticmethod
    def _render_files(
        attachments: list[dict[str, Any]], has_attachments: bool, ctx: RenderContext
    ) -> str:
        """The mail's files on the card itself, each by its name (owner request 2026-12-02).

        A file the mailbox lets LIA fetch opens from its chip; a mail its mailbox says holds
        files without listing them keeps the one chip that says so.

        Args:
            attachments: The files the message lists.
            has_attachments: The mailbox says it holds files.
            ctx: Render context (language).

        Returns:
            The files' HTML, or "" for a mail with none.
        """
        if attachments:
            return render_attachments(attachments, max_attachments=len(attachments))
        if has_attachments:
            return render_chip_row(
                render_chip(
                    card_label("attachments_unlisted", ctx.language), "attach", Icons.ATTACHMENT
                )
            )
        return ""

    def _render_marks(self, data: dict[str, Any], ctx: RenderContext) -> str:
        """What the mail is and where it stands, read above its subject.

        As an event's (owner request 2026-11-24): its category and the labels it
        carries, then its states (a draft says so in words, never by colour
        alone; a mailbox state; the answer its conversation received).

        Args:
            data: The received message.
            ctx: Render context (language).

        A mail that carries none reads « Normal » (owner request 2026-11-25), so
        every head holds its line of marks; an urgent one says so by its signal
        and is never called normal beside it.

        Returns:
            The marks' HTML, or "" for an urgent mail that carries no other mark.
        """
        reply_state = data.get(REPLY_STATE_KEY)
        marks = [
            classification_badges(
                data.get("classification"),
                ctx.language,
                answered=is_answered(reply_state),
                without=frozenset({"urgent"}),
            ),
            *(
                render_chip(label, "indigo")
                for label in self._get_user_label_names(data.get("labelIds"))
            ),
        ]
        if is_mailbox_draft(data):
            marks.append(
                render_chip(card_label("mailbox_draft", ctx.language), "amber", Icons.EDIT)
            )
        marks.extend(self._source_state_chips(data, ctx))
        marks.extend(reply_state_chips(reply_state, ctx.language))
        drawn = " ".join(mark for mark in marks if mark)
        if drawn or is_urgent(data.get("classification")):
            return drawn
        return render_chip(card_label("email_normal", ctx.language))

    def _source_state_chips(self, data: dict[str, Any], ctx: RenderContext) -> list[str]:
        """Keep received mailbox states distinct from the importance advisory.

        A sent mail is said by its sender line, the person's own: the « Sent »
        mark said it twice and was withdrawn (owner decision 2026-11-24).
        """
        labels = list_values(data.get("labelIds"))
        states: tuple[tuple[str, CardLabel, str, str], ...] = (
            ("TRASH", "email_trash", "gray", Icons.DELETE),
            ("SPAM", "email_spam", "amber", "report"),
        )
        return [
            render_chip(card_label(label, ctx.language), tone, symbol)
            for source, label, tone, symbol in states
            if source in labels
        ]

    def _render_digest(self, data: dict[str, Any], ctx: RenderContext) -> str:
        """Draw the digest a condensed message carries: gist, key points, actions.

        Under ``detail=summary`` the message reaches the card with these fields
        instead of a body (ADR-287). Empty lists draw no row; a message with no
        digest draws nothing.
        """
        gist = scalar_text(data.get("gist")).strip()
        parts: list[str] = (
            [
                render_section_header(
                    V3Messages.get_digest(ctx.language), Icons.NOTE, "indigo", first=True
                ),
                render_desc_block(escape_html(gist)),
            ]
            if gist
            else []
        )
        for label, icon_name, key in (
            (V3Messages.get_key_points(ctx.language), Icons.CHECKLIST, "key_points"),
            (V3Messages.get_actions(ctx.language), Icons.TASK, "actions"),
        ):
            items = [
                text for item in list_values(data.get(key)) if (text := scalar_text(item).strip())
            ]
            if not items:
                continue
            parts.append(render_section_header(label, icon_name, "indigo"))
            parts.extend(render_d_row(icon_name, escape_html(item)) for item in items)
        return "".join(parts)

    def _render_body_content(
        self,
        data: dict[str, Any],
        ctx: RenderContext,
    ) -> str:
        """Render complete parties and body for the message disclosure.

        Includes received To/Cc/Bcc/Reply-To with name+email per line, then
        the whole excerpt when the card had to cut it, then body content
        without blue left border.
        """
        content_parts: list[str] = []

        parties = (
            ("to", V3Messages.get_to(ctx.language), Icons.PERSON),
            ("cc", V3Messages.get_cc(ctx.language), Icons.GROUP),
            ("bcc", get_draft_preview_labels(ctx.language)["bcc"], Icons.GROUP),
            ("reply_to", card_label("email_reply_to", ctx.language), Icons.REPLY),
        )
        for field, label, symbol in parties:
            rows = render_email_parties(data.get(field))
            if rows:
                content_parts.append(
                    render_section_header(label, symbol, "indigo", first=not content_parts) + rows
                )

        body = scalar_text(data.get("body") or data.get("bodyPreview"))
        # The card shows the excerpt whole up to its length cap, its line never
        # clamped: below the cap, the fold repeating it said it twice (owner
        # request 2026-11-24). A longer excerpt is cut on the card, so its whole
        # text stays reachable here, unless the complete body already holds it;
        # it reads before the content it previews (owner request, same day).
        snippet = scalar_text(data.get("snippet"))
        if len(snippet) > HTML_EMAIL_SNIPPET_MAX_CHARS and (
            snippet not in format_email_body(body, max_length=None, preserve_links=True)[0]
        ):
            content_parts.append(
                render_section_header(
                    card_label("excerpt", ctx.language), Icons.DESCRIPTION, "indigo"
                )
                + render_text_content(snippet)
            )

        if body:
            email_content_label = V3Messages.get_email_content(ctx.language)
            content_parts.append(
                render_section_header(email_content_label, Icons.DESCRIPTION, "indigo")
                + self._original_layout(data, render_email_body(body, ctx))
            )

        return "".join(content_parts)

    @staticmethod
    def _original_layout(data: dict[str, Any], text_html: str) -> str:
        """The message's text in the marker the web chat opens as the Tools show it (owner,
        2026-11-14): its original layout, read on demand under the card's own source proof. The
        text stays inside, the fallback of every surface and every failure; a message with no id
        has nothing to name and stays text."""
        message_id = scalar_text(data.get("id"))
        if not message_id:
            return text_html
        return (
            f'<div class="lia-email-original" data-message-id="{escape_html(message_id)}">'
            f"{text_html}</div>"
        )

    # =========================================================================
    # Rendering Helpers
    # =========================================================================

    def _get_initials(self, name: str) -> str:
        """Extract initials from name (max 2 chars)."""
        if not name:
            return "?"
        parts = name.split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        return name[0].upper()

    def _render_user_labels(self, label_ids: list[str]) -> str:
        """Render user-defined Gmail labels (excluding system labels)."""
        if not label_ids:
            return ""

        # System labels to exclude
        system_labels = {
            "INBOX",
            "SENT",
            "DRAFT",
            "TRASH",
            "SPAM",
            "UNREAD",
            "STARRED",
            "IMPORTANT",
            "CATEGORY_PERSONAL",
            "CATEGORY_SOCIAL",
            "CATEGORY_PROMOTIONS",
            "CATEGORY_UPDATES",
            "CATEGORY_FORUMS",
        }

        user_labels = [
            label.replace("/", " › ")
            for label in label_ids
            if label not in system_labels and not label.startswith("CATEGORY_")
        ]

        if not user_labels:
            return ""

        labels_parts = [
            f'<span class="lia-email__label">{escape_html(label)}</span>' for label in user_labels
        ]
        return f'<div class="lia-email__labels">{" ".join(labels_parts)}</div>'

    def _get_user_label_names(self, label_ids: object) -> list[str]:
        """Extract user-defined Gmail label names (excluding system labels)."""
        if not label_ids:
            return []
        system_labels = {
            "INBOX",
            "SENT",
            "DRAFT",
            "TRASH",
            "SPAM",
            "UNREAD",
            "STARRED",
            "IMPORTANT",
            "CATEGORY_PERSONAL",
            "CATEGORY_SOCIAL",
            "CATEGORY_PROMOTIONS",
            "CATEGORY_UPDATES",
            "CATEGORY_FORUMS",
        }
        return [
            label.replace("/", " › ")
            for label in list_values(label_ids)
            if isinstance(label, str)
            and label not in system_labels
            and not label.startswith("CATEGORY_")
        ]

    def _format_recipients_list(self, recipients: list[Any] | Any) -> str:
        """Format list of recipients as comma-separated string."""
        if not recipients:
            return ""

        if not isinstance(recipients, list):
            recipients = [recipients]

        formatted = [self._format_recipient(r) for r in recipients[:5]]
        result = ", ".join(formatted)

        if len(recipients) > 5:
            result += f" (+{len(recipients) - 5})"

        return result

    def _get_actions(self, language: str) -> list[dict[str, str]]:
        """Get localized action buttons."""
        return [
            {"icon": Icons.REPLY, "label": V3Messages.get_reply(language), "action": "reply"},
            {"icon": Icons.FORWARD, "label": V3Messages.get_forward(language), "action": "forward"},
            {
                "icon": Icons.DELETE,
                "label": V3Messages.get_delete(language),
                "action": "delete_email",
            },
        ]

    # =========================================================================
    # Data Extraction Helpers
    # =========================================================================

    def _build_email_web_url(self, data: dict[str, Any]) -> str:
        """Build web URL for an email message (provider-aware).

        - Gmail: direct link to message in Gmail web UI
        - Microsoft Outlook: webLink from Microsoft Graph API
        - Apple: empty string (iCloud Mail has no per-message URL)
        """
        provider = data.get("_provider")
        message_id = data.get("id", "")
        if not message_id:
            return ""
        if provider == "apple":
            return ""
        if provider == "microsoft":
            return str(data.get("webLink", ""))
        # Default: Gmail — a draft opens in its compose window.
        if is_mailbox_draft(data):
            return f"https://mail.google.com/mail/u/0/#drafts?compose={message_id}"
        return f"https://mail.google.com/mail/u/0/#all/{message_id}"

    def _format_recipient(self, recipient: Any) -> str:
        """Format a recipient (dict or string) for display."""
        if isinstance(recipient, dict):
            return recipient.get("name") or recipient.get("email", "")  # type: ignore[no-any-return]
        recipient_str = str(recipient)
        if "<" in recipient_str:
            name = recipient_str.split("<")[0].strip().strip('"')
            if name:
                return name
            return recipient_str.split("<")[1].rstrip(">").strip()
        return recipient_str

    def _extract_recipient_email(self, recipient: Any) -> str:
        """Extract email address from a recipient (dict or string)."""
        if isinstance(recipient, dict):
            return recipient.get("email", "")  # type: ignore[no-any-return]
        recipient_str = str(recipient)
        if "<" in recipient_str:
            # Format: "Name <email@example.com>"
            return recipient_str.split("<")[1].rstrip(">").strip()
        # If it looks like an email (contains @), return it
        if "@" in recipient_str:
            return recipient_str.strip()
        return ""

    def _draft_heading(self, data: dict[str, Any], language: str) -> str:
        """The people a draft is for — its first recipient, then how many others."""
        field = scalar_text(data.get("to"))
        names = [name or address for name, address in read_recipients(field)]
        if not names:
            return field or card_label("no_recipient", language)
        return f"{names[0]} +{len(names) - 1}" if len(names) > 1 else names[0]

    def _get_sender(self, data: dict) -> str:
        """Extract sender name. Falls back to email if name is empty."""
        sender = data.get("from") or data.get("sender", "")
        if isinstance(sender, dict):
            return sender.get("name") or sender.get("email", "")  # type: ignore[no-any-return]
        if isinstance(sender, str) and "<" in sender:
            name = sender.split("<")[0].strip().strip('"')
            if name:
                return name
            return sender.split("<")[1].rstrip(">").strip()
        return str(sender)

    def _get_sender_email(self, data: dict) -> str:
        """Extract sender email address."""
        sender = data.get("from") or data.get("sender", "")
        if isinstance(sender, dict):
            return sender.get("email", "")  # type: ignore[no-any-return]
        if isinstance(sender, str) and "<" in sender:
            return sender.split("<")[1].rstrip(">").strip()
        if isinstance(sender, str) and "@" in sender:
            return sender
        return ""

    def _is_unread(self, data: dict) -> bool:
        """Check if email is unread."""
        if data.get("unread"):
            return True
        labels = list_values(data.get("labelIds"))
        return "UNREAD" in labels
