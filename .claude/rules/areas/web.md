---
paths:
  - "apps/web/src/lib/landing/**"
  - "apps/web/src/components/{landing,eyes,shortcuts}/**"
  - "apps/web/src/lib/page-freshness.ts"
  - "apps/web/scripts/build-article-images.mjs"
---

# Web surfaces

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Landing media** (ADR-330): blog illustrations are pre-generated (`scripts/build-article-images.mjs`), never the image optimizer; the video with sound is the OPERATOR's (`LANDING_MEDIA_BASE_URL`), ONE `<video>` element for the visit (`LandingVideoHost`, `lib/landing/player-routes.ts`); a chapter's muted film is a repository file (`lib/landing/companion-film.ts`, amendment 2026-12-19). A value written at every frame goes on the element that reads it (`BEATING`, `lib/landing/beat-sync.ts`), never on the document: inherited, it restyled the whole page, ten pictures a second.
- **A page and its server** (ADR-411, `docs/runbooks/alerts/WebAnswerRefused.md`): every production build is stamped (`NEXT_PUBLIC_BUILD_STAMP`, `GET /api/build-stamp`), so a page opened before a deployment says so, offers the reload and is not counted (`lib/page-freshness.ts`); the channel's notices are `ChannelNotice`; a display-page decoder reads `display_fields`, never the raw row.
- **Settings dock** (ADR-277): WHAT is pinned is the ACCOUNT's (`users.settings_shortcuts`, the list riding the profile), WHERE the dock sits the DEVICE's (`lia_shortcuts_dock_prefs`); the backend keeps the tokens' SHAPE, the vocabulary is `SettingsSectionToken`; ONE floating mechanic, `useFloatingDrag`.
- **A 3D companion** (ADR-425, `docs/technical/COMPANION_3D.md`): the rig stays the ONE engine, and a model is one more `RigWriter` (`eyes/model/writer.ts`), one WebGL picture per frame of the shared clock, never a loop of its own. A new channel is read or declared unread (`every-channel.test.ts`); its mouth is one stroke that never opens, its brows never touch its eyes (owner rules); its files are immutable and written by `scripts/assets/bip3d/`.
- **An avatar style is the DEVICE's** (ADR-342, amendment 2026-12-19): the ids of `eyes/eye-styles.ts` live in the browser's `lia_eyes_widget_prefs`, never in an account column. The operator's one lever is a runtime campaign (`lib/runtime-ui.ts`: `AVATAR_STYLE_ROLLOUT_ID` and the style it selects), applied once per browser; a new style needs a new id.
- **The expressive face** (ADR-264, ADR-294): the moving hold is a PIXEL budget; couplings are ABSOLUTE contributions, never `+=`; a `SketchClock` the host keeps counts resting time; speech is generated (`rig/speech.ts`), never rewound; every tape module shares `rig/choreo.ts`.
