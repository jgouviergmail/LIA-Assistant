"""LIA's own mailbox (spec 2026-12-23).

A Gmail account the person creates for LIA and connects once. The person writes to it
and LIA answers as it would in the discussion; LIA writes from it to the person, and to
nobody else; everything else that arrives there is moved to its trash. The connection
itself — which Google account may be LIA's — belongs to the connectors domain
(``connectors/lia_mailbox_connection.py``); this domain holds what the mailbox does.
"""
