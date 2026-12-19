"""The feed (« Fil », ADR-422): one list of cards over the person's sources.

A read-only window over other domains' records: an UPDATE reads the providers, keeps their
answers and registers the new cards' keys with the instant they were added; a DISPLAY reads
LIA's own records again, takes the kept answers, and shows only the registered keys the person
did not remove, the categories mixed within each batch added at the same instant. No model is
ever asked.
"""
