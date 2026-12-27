---
paths:
  - "apps/web/src/lib/landing/**"
  - "apps/web/src/components/{landing,shortcuts}/**"
  - "apps/web/src/lib/{page-freshness,settings-sections}.ts"
  - "apps/web/src/hooks/useFloatingDrag.ts"
  - "apps/web/src/lib/{public-page-metadata,public-pages,site-origin}.ts"
  - "apps/web/src/app/{sitemap,robots}.ts"
  - "apps/web/src/app/*/page.tsx"
  - "apps/web/src/app/*/{changelog,demo,faq}/**"
  - "apps/web/src/app/*/*/{login,register}/page.tsx"
  - "apps/web/scripts/build-article-images.mjs"
  - "apps/web/src/{lib,components,data}/user-guide/**"
  - "apps/web/src/app/*/dashboard/faq/**"
---

# Web surfaces

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Landing media** (ADR-330): blog illustrations are pre-generated (`scripts/build-article-images.mjs`), never the image optimizer; the video with sound is the OPERATOR's (`LANDING_MEDIA_BASE_URL`), ONE `<video>` element for the visit (`LandingVideoHost`, `lib/landing/player-routes.ts`); a chapter's muted film is a repository file (`lib/landing/companion-film.ts`, amendment 2026-12-19). A value written at every frame goes on the element that reads it (`BEATING`, `lib/landing/beat-sync.ts`), never on the document: inherited, it restyled the whole page, ten pictures a second.
- **The avatars' film** (ADR-330, amendment 2026-12-20): ONE film for the six languages, no word drawn in it; the page says each part in the reader's language from the record beside it (`lib/landing/avatars-film.ts`, `avatars-film.guard.test.ts`), and `render.mjs` shoots it again from the published models.
- **A page and its server** (ADR-411, `docs/runbooks/alerts/WebAnswerRefused.md`): every production build is stamped (`NEXT_PUBLIC_BUILD_STAMP`, `GET /api/build-stamp`), so a page opened before a deployment says so, offers the reload and is not counted (`lib/page-freshness.ts`); the channel's notices are `ChannelNotice`; a display-page decoder reads `display_fields`, never the raw row.
- **Settings dock** (ADR-277): WHAT is pinned is the ACCOUNT's (`users.settings_shortcuts`, the list riding the profile), WHERE the dock sits the DEVICE's (`lia_shortcuts_dock_prefs`); the backend keeps the tokens' SHAPE, the vocabulary is `SettingsSectionToken` (`lib/settings-sections.ts`); ONE floating mechanic, `useFloatingDrag` (`hooks/useFloatingDrag.ts`).
- **A public page names addresses that answer** (ADR-230 amendment 2026-11-14): its head comes from `publicPageMetadata` (`lib/public-page-metadata.ts`: canonical, six alternates plus `x-default`, share card), a prefixed home is `/{lng}` and never `/{lng}/` (that form answers 308), the sitemap announces every language version with the day the page changed, structured data describes only what the page shows, and a route of `NON_INDEXED_SEGMENTS` says `noindex` on the wire (`public-pages.test.ts`, `site-origin.test.ts`).
- **The user guide never writes a screen's name** (`docs/technical/USER_GUIDE.md`): a text of `data/user-guide/text/` refers to it (`[[page:…]]`, `[[setting:…]]`, `[[label:…]]`), and a new page, setting or help section enters a chapter of `lib/user-guide/chapters.ts` or `GUIDE_LEFT_OUT` with its reason (`coverage.guard.test.ts`); a function with neither replaces a case there, or is a step or a tip, for a chapter stays short. French is the source: a changed part is translated in the five other languages, then stamped (`scripts/user-guide-stamp.mjs`).
