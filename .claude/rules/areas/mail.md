---
paths:
  - "apps/api/src/domains/agents/{emails,sms}/**"
  - "apps/api/src/domains/{sms,mail_analysis,email_share,writing_style}/**"
  - "apps/api/src/infrastructure/email/**"
  - "apps/api/src/domains/connectors/clients/*mail*.py"
  - "apps/api/src/infrastructure/scheduler/mail_analysis_runs.py"
---

# Mail, SMS and the person's writing

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **The person's voice** (ADR-383, `docs/technical/WRITING_STYLE.md`): every e-mail writer READS one door (`agents/emails/writing_style.writing_style_for`); the style is learned only when the person asks (the settings' button through the assists' door, or the assistant's confirmed card), never its facts. Whatever writes to someone passes ONE authorship door (`agents/emails/authorship.settle_words`): the words the person marked are kept, any other text goes to LIA's writer as what to say (amendment 2026-11-16).
- **E-mail to oneself** (ADR-314): `send_email_to_me_tool` (`emails/self_send_manifest.py`) has no recipient parameter and is `reversible`: the connected mailbox's own address (`get_own_address`), else LIA's relay to the VERIFIED address; a typed own address in `send_email_tool` still asks. A draft refused unattended names its stand-in (`ToolManifest.stands_in_unattended_for`).
- **Sending by e-mail** (ADR-321): ONE outgoing MIME (`infrastructure/email/outgoing.py`), `send_email(…, attachments)` on the three clients, Gmail's upload URI for a file; each road publishes its limit (`OUTGOING_FILE_MAX_BYTES`); the click is the confirmation; committed before the send; `PlatformCapability.EMAIL_SHARE`.
- **An SMS leaves through the person's iPhone** (ADR-394): a command e-mail from their own mailbox (subject = the account's code, line 1 = E.164, then the text) that their Shortcut sends; ONE door (`sms/sending.send_sms`) settles `emailed` (never « sent »), `failed` or `unknown` (never resent); LIA's command e-mails are set aside by SHAPE in every mail lister (`MAIL_LISTERS.command_mail`); a sending act is offered only behind `smsSendingAvailable`.
- **The inbox analysis judges each mail once** (ADR-399, `docs/technical/MAIL_ANALYSIS.md`): one claimed, encrypted row per mail, sorted then briefed out of turn; the category is derived at every READING (`mail_analysis/rules.displayed_category`), the person's correction first; panel, chip, assistant and settings read that one judgement. A record made from a mail keeps it (`record_sources`, ADR-369 amendment 2026-11-25).
- **Reading a mail attachment** (ADR-296, `docs/technical/REACT_EXECUTION_MODE.md`): `download_attachment` on the three clients, ONE selection (`clients/email_attachments.select_attachment`); a Gmail handle EXPIRES between two reads, so resolve by name and pass both; magic bytes decide the route (`agents/emails/attachment_content.py`), text or the `vision_analysis` slot.
- **Mailbox drafts** (ADR-344, `emails/mailbox_drafts_manifests.py`): kept, edited and trashed with no confirmation (`reversible`), sent only through `DraftType.MAILBOX_DRAFT_SEND`, whose executor refuses a draft changed since it was shown.
