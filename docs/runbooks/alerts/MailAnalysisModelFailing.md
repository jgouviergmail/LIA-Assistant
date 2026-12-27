# MailAnalysisModelFailing

**Severity**: warning · **Component**: mail_analysis · **Rule**: `alerts-core.yml`

## What it means

Over six hours the inbox analysis sweep asked its models about mails — the sort
(`mail_analysis_sort` slot) or the brief (`mail_analysis_brief` slot) — and not one answer
was usable: the call failed, or the model answered nothing its schema reads. Each mail counts
an attempt and is tried again later (5, 30, then 180 minutes); past its attempts a mail is
said `failed` on its row, and a mail whose sort was kept shows that sort alone.

## Why it matters

Every person who turned the analysis on sees their new mails arrive unanalysed, then
« analysis failed ». The attempts that reached a provider are billed to them all the same.

## Diagnose

1. Grafana, dashboard **13 — Proactive / heartbeat**, row **Inbox analysis**:
   `mail_analysis_steps_total` by step. `failed` with no `succeeded` for the same step is this
   alert; a `read failed` rise is the mailbox's, not the model's.
2. The sweep's logs: `mail_analysis_sort_failed` and `mail_analysis_brief_failed` carry the
   error TYPE (never a mail's words). A `StructuredOutputError` is an answer the schema could
   not read; a provider error (not found, unauthorized, timeout) is the model itself.
3. The two slots' model in **Configuration LLM**: a model the provider no longer serves
   answers « not found » to every call; a key withdrawn answers « unauthorized ».
4. The structured-output door: `llm_structured_output_outcomes_total` by provider and
   outcome — `form_refused` is a schema the provider refused in every form, `call_failed` a call
   that brought no answer back.
5. The rows: `SELECT status, error_code, count(*) FROM mail_analysis_items WHERE updated_at >
   now() - interval '6 hours' GROUP BY 1, 2;` (read-only).

## Resolve

Point the failing slot at a model that answers (or restore its key). Mails still within their
attempts are analysed by the next sweeps on their own; a mail already said `failed` is
analysed again when the person asks for it to be retried.
