"""Media section: the TV guide, cinema and regional Stream selections.

Design: ``docs/superpowers/specs/2026-11-26-media-section-design.md``. The TV
guide is ingested from a declared registry of XMLTV sources per country
(``tv_sources``), stored by generation and switched atomically; the cinema reads
TMDB through a keyless instance connector. Stream shares that connector and the
typed film/series watchlist. The page and the assistant's tools read the same
services; ``registry`` publishes their boot-time completeness door.
"""
