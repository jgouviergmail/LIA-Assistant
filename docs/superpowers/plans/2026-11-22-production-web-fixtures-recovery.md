# Production web build recovery — 2026-11-22

## Failure and correction

The production build failed with TS2307 because
`src/lib/live/__tests__/training-close.test.ts` imports
`e2e/fixtures/training-live.ts`, which the preparation allowlist omitted.
That fixture also imports `e2e/fixtures/live.ts`. Both are required by the
unchanged TypeScript check, even though browser journeys are not deployed.

`scripts/deploy/prepare-prod.ps1` now stages both files. The existing Python
guard follows local imports transitively and terminates on cycles. A failing
fixture proves that the former scan missed the indirect dependency. The
hermetic PowerShell deployment project and its staged-file assertions include
both fixtures.

## Deployment isolation

The preserved `PROD/` bundle was created at 15:45 Europe/Paris, before the
ongoing document-writing implementation. Its provenance records
`2026-11-22T14:45:28Z`. It was copied to the local ignored directory
`.tmp-codex/deploy-fixtures-20261122/source/`.

The deployment driver and Taskfile run from that isolated source. Application
code, migrations, manifests, locales and infrastructure come from the preserved
bundle, not from the changing working tree. Only the two required fixture
inputs were added. Local deployment configuration and credentials are supplied
to the normal deployment driver; their values are never printed in this journal.

The regenerated payload was compared by SHA-256 with the failed bundle:
**11,173 non-secret files, no changed or removed files, exactly the two fixture
files added**. Provenance timestamps and secret carriers are excluded from the
comparison. Writing-domain sources, its migration, settings and UI are absent.
The comparison is retained locally in `payload-delta.json`; the source manifest
is in `snapshot-manifest.json` in the same ignored task directory.

The application working tree and its in-progress work are not reset or edited
by the deployment. No repository Git mutation is performed.

## Verification

- Before the fix, the import guard and new transitive/cycle regression failed:
  **2 failed, 2 passed**.
- Updated preparation guards on the working tree: **11 passed**, exit 0.
- Web imports and root build-context guards against the isolated source:
  **8 passed**, exit 0. These filesystem-only tests use `--noconftest` and an
  explicit unit marker to avoid unrelated application fixture initialization.
- Non-incremental TypeScript on the isolated source: exit 0.
- `task test:frontend -- src/lib/live/__tests__/training-close.test.ts` from
  the isolated source, with the existing Vitest configuration supplied for
  testing only: **16 passed**, exit 0.
- `task deploy:prepare` from the isolated source: exit 0; the payload comparison
  above was performed on its actual output.
- `task lint` on the shared working tree: exit 1 on import ordering in the
  ongoing writing implementation (`infrastructure/database/registry.py` and
  `tests/integration/domains/writing/test_export_receipt.py`). These changes
  are absent from the deployment snapshot and were left to their owner.
- The API runtime-directory guard expects a full checkout including `typings`;
  its stale-exemption assertion fails on a deliberately reduced deployment
  bundle. It passes on the working tree. No guard or exemption was weakened.

- `task test:deploy` with Git Bash on PATH: both Bash suites pass, then
  **189 Pester tests pass**, 0 failures/skips, exit 0 (160.63 s for Pester).
  The first run correctly exposed the two missing fixtures in the hermetic
  test project; its setup and expected contents were updated before this pass.
- Strict MyPy with the repository's typed-test import policy: exit 0,
  no issues in the modified Python guard. Black and Ruff pass.
- `task lint:docs:preview`: links and quoted facts pass; the living-map check
  stops on the new writing domain, not yet claimed by the in-progress maps.

## Production execution

`task deploy:prod` ran from the verified isolated source and completed with
**exit 0**. The production manifest records version `5.1.0`, build date
`2026-11-22T15:56:27Z`, and deployment at `2026-11-22T16:13:00Z`
(17:13 Europe/Paris), status `deployed`.

- The ARM64 web build compiled successfully, passed TypeScript, and generated
  its pages. The original TS2307 failure did not recur.
- The API, web and PostgreSQL backup containers are healthy. `/ready` returns
  `ready`, with Redis and the database both healthy.
- `https://lia.jeyswork.com/` responds HTTP 200.
- A read-only comparison verified 21 deployed source files against the frozen
  snapshot, including the shared configuration, routing, navigation and six
  locales. The selected API sources inside the running container also match.
  Writing sources, configuration, migration and UI remain absent on the server.
- Production backup: `~/lia-backups/backup-2026-11-22_165633`.
- The normal driver removed its temporary prepared payload. The extra local
  copies of production/demo environment files, encryption keys and Firebase
  credentials were removed from the isolated source, along with its temporary
  dependency junction. Original workspace credentials and the original failed
  bundle were left intact.

The manifest's Git SHA is inherited provenance, not a claim that this local
bundle is identical to a committed tree. The file comparison above identifies
the actual delivered inputs. Local command logs remain in the ignored task
directory, including `deploy.log`, `deploy-tests-final.log`,
`snapshot-guards-final.log`, `snapshot-tsc.final.log` and
`frontend-test-final.log`.
