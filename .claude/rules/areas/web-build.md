---
paths:
  - "apps/web/src/styles/globals.css"
  - "apps/web/src/styles/__tests__/tailwind-source-scope.test.ts"
  - "apps/web/tsconfig*.json"
  - "apps/web/next.config.ts"
  - "apps/web/Dockerfile.{dev,prod}"
  - "docker-compose.dev.yml"
  - "scripts/audit/tsconfig_dist_dirs.py"
---

# Building and serving the web app

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Tailwind never auto-detects its sources**: `globals.css` opens with `@import 'tailwindcss' source(none)` + an explicit `@source` bounded to `src/`, because automatic detection walks the whole working directory and declares EVERY file it finds as a webpack dependency; over a bind mount where one `stat()` costs ~1.5-2.8 ms, that is the single most expensive thing in the dev loop. Guarded by `src/styles/__tests__/tailwind-source-scope.test.ts` (shrink-only file cap, and a lower bound so a collapsed scan is caught too).
- **What an unscoped scan cost** (measured 2026-08-23, three leftover `.next-e2e*` proof dists in place): 35 331 files scanned (96 % of them build artefacts), 449 s to compile `src/styles/globals.css`, 10 min 32 s for the first page against ~20 s once scoped, and a stylesheet carrying 333 phantom selectors extracted from minified bundles.
- **The tsconfigs enumerate, and the build checks the shipped code**: `tsconfig.json` enumerates its `include` instead of globbing `**/*.ts`, for the same reason; a dist dir other than `.next` is refused there (`scripts/audit/tsconfig_dist_dirs.py`). `next build` checks `tsconfig.build.json`, the shipped code, tests out (`lib/__tests__/build-type-check.guard.test.ts`): build under the CI's 4 GB heap, never more.
- **A host edit only reaches the container in polling mode, and the interval is load-bearing**: the bind mount forwards no filesystem events on Windows and macOS (measured: zero `fs.watch` events for an edit whose content was already visible on disk), so Fast Refresh needs `WATCHPACK_POLLING` (`WEB_WATCH_POLL_MS`, **5000 ms**, in `docker-compose.dev.yml`); before it, every frontend change required `docker restart lia-web-dev`. If an edit still seems invisible, check the variable reached the container before doubting the component.
- **A shorter interval is NOT more responsive** (`docker-compose.dev.yml`): polling stats the tree over a transport costing ~3 ms per stat, and at 1000 ms webpack's graph never settles, so every page view pays a rebuild. Three consecutive hits on an ALREADY COMPILED `/dashboard`, nothing edited in between: **44.5 s / 3406 ms / 1958 ms at 1000 ms, against 5.6 s / 313 ms / 200 ms at 5000 ms**, the short interval reproducing the very « compiling on every page » symptom it was meant to fix.
- **Change the interval (`docker-compose.dev.yml`) only from a fresh measurement of BOTH navigation and reload**, never from reload latency alone: it is 12.4 s at 5000 ms (4.8-14 s at 1000 ms).
