"""Telephony bounded context — agentic outbound calls.

Per-user connector (one vendor of the telephony seam per account — ADR-393,
``vendors.py``) + draft-gated `place_phone_call` tool + post-call webhook return. See
docs/superpowers/specs/2026-07-07-telephony-agentic-calls-design.md (v5).
"""
