# ============================================================================
# Hermetic Pester (v5) tests for the prod deploy driver (audit F008).
#
# Proves the WHOLE deploy system — driver (deploy-prod.ps1), bundle builder
# (prepare-prod.ps1), generated deploy.sh and the shipped readiness-gate
# library — as ONE wired system, without ever contacting a network, Docker or
# production:
#
#   - every external tool (ssh/scp/rsync/sops, and docker/curl for the bash
#     side) is a PATH shim that logs its invocation to a file;
#   - the driver runs against a throwaway sandbox project in $TestDrive (its
#     own git repo, so provenance SHAs are real and deterministic);
#   - the sandbox copies NEVER load the developer's deploy.local.ps1 overrides
#     (running the repo script directly would — that file rewrites $SshHost
#     AFTER param binding);
#   - the generated PROD/deploy.sh is then executed under bash with docker/curl
#     shims to prove the readiness-gate wiring end-to-end (green, red→rollback,
#     rollback failure), including the provenance identity landing in the
#     release manifest.
#
# Platform coverage (audit: "Windows, pwsh Unix"): the same suite runs on
# Windows dev machines (Invoke-WithRetry `cmd /c` branch) and on the Linux CI
# runner (`sh -c` branch). Requires Pester >= 5:
#   Install-Module Pester -MinimumVersion 5.5 -Scope CurrentUser -Force
# Run:  pwsh -Command "Invoke-Pester -Path scripts/deploy -Output Detailed"
# ============================================================================
#Requires -Version 7.0

BeforeAll {
    $script:RepoDeployDir = $PSScriptRoot

    # --- bash discovery (wiring tests) --------------------------------------
    # On Windows, prefer Git Bash explicitly (cygpath available); `bash` from
    # PATH may resolve to WSL, whose /mnt/... path mapping differs.
    $script:BashExe = $null
    if ($IsWindows) {
        foreach ($candidate in @(
                (Join-Path $env:ProgramFiles "Git\bin\bash.exe"),
                (Join-Path $env:ProgramFiles "Git\usr\bin\bash.exe"))) {
            if (Test-Path $candidate) { $script:BashExe = $candidate; break }
        }
    } else {
        $script:BashExe = "bash"
    }

    function ConvertTo-BashPath([string]$Path) {
        if (-not $IsWindows) { return $Path }
        $fwd = $Path -replace '\\', '/'
        (& $script:BashExe -c "cygpath -u '$fwd'").Trim()
    }

    # --- the bundle alone, with no driver around it ----------------------------
    function Invoke-Prepare([string]$Proj) {
        Push-Location $Proj
        try {
            $out = & pwsh -NoProfile -File (Join-Path $Proj "scripts/deploy/prepare-prod.ps1") -Clean 2>&1 | Out-String
            @{ ExitCode = $LASTEXITCODE; Output = $out }
        } finally {
            Pop-Location
        }
    }

    # --- sandbox project ------------------------------------------------------
    function New-DeploySandbox([string]$Root) {
        $proj = Join-Path $Root "proj"
        New-Item -ItemType Directory -Path (Join-Path $proj "scripts/deploy/lib") -Force | Out-Null
        Copy-Item (Join-Path $RepoDeployDir "deploy-prod.ps1") (Join-Path $proj "scripts/deploy/")
        Copy-Item (Join-Path $RepoDeployDir "prepare-prod.ps1") (Join-Path $proj "scripts/deploy/")
        Copy-Item (Join-Path $RepoDeployDir "lib/deploy_readiness_gate.sh") (Join-Path $proj "scripts/deploy/lib/")
        Copy-Item (Join-Path $RepoDeployDir "lib/deploy_volume_carry.sh") (Join-Path $proj "scripts/deploy/lib/")
        # ADR-250: le pilote source cette bibliotheque au demarrage. Absente du
        # bac a sable, il refuserait de demarrer -- ce qui est le comportement
        # voulu en production, et une panne de fixture ici.
        Copy-Item (Join-Path $RepoDeployDir "lib/RemoteExit.ps1") (Join-Path $proj "scripts/deploy/lib/")
        Copy-Item (Join-Path $RepoDeployDir "lib/RemoteRun.ps1") (Join-Path $proj "scripts/deploy/lib/")
        # NOTE: deploy.local.ps1 deliberately NOT copied — hermetic defaults.

        Set-Content (Join-Path $proj "package.json") '{"version": "9.9.9-test"}'
        Set-Content (Join-Path $proj "docker-compose.prod.yml") "services: {}"
        Set-Content (Join-Path $proj "docker-compose.skill-sandbox.yml") "services: {}"
        Set-Content (Join-Path $proj "docker-compose.devops.yml") "services: {}"
        # The demonstrator's envelope and the three shell scripts the deployment
        # ships for it. `prepare-prod.ps1` marks all four REQUIRED and aborts
        # without them, so a sandbox lacking them is not a deployable tree —
        # exactly the fiction this fixture exists to avoid. Missed on
        # 2026-08-07: they became required and this suite went red unnoticed,
        # because a deployment-path change shipped without `task test:deploy`.
        Set-Content (Join-Path $proj "docker-compose.demo-instance.yml") "services: {}"
        foreach ($demoScript in @(
                "harden-demo-host.sh", "verify-demo-surface.sh", "preflight-demo-prod.sh")) {
            Copy-Item (Join-Path $RepoDeployDir $demoScript) (Join-Path $proj "scripts/deploy/")
        }
        New-Item -ItemType Directory (Join-Path $proj "infrastructure/demo-instance") -Force | Out-Null
        Set-Content (Join-Path $proj "infrastructure/demo-instance/Caddyfile") ":80 { respond 404 }"
        # Filled with the four keys the pipeline refuses to ship without, and a
        # non-localhost URL: an incomplete file makes the step decline, and a
        # step that declines measures nothing.
        Set-Content (Join-Path $proj ".env.demo-instance.prod") @"
FRONTEND_URL=https://demo.example.org
APP_URL_SERVER=https://demo.example.org
DEMO_INSTANCE_TUNNEL_TOKEN=fake-token
DEEPSEEK_API_KEY=fake-key
SECRET_KEY=fake-secret
FERNET_KEY=fake-fernet
"@
        Set-Content (Join-Path $proj ".sops.yaml") "creation_rules: []"
        # The pnpm workspace files and the patch directory: prepare-prod refuses
        # to produce a bundle without them, because the web image's build CONTEXT
        # is the PROD folder itself and `COPY patches ./patches` fails on the
        # production host otherwise (v1.25.24). A sandbox missing them is not a
        # deployable tree, so it must not stand in for one.
        Set-Content (Join-Path $proj ".npmrc") "node-linker=isolated"
        Set-Content (Join-Path $proj "pnpm-workspace.yaml") "packages:`n  - apps/*"
        Set-Content (Join-Path $proj "pnpm-lock.yaml") "lockfileVersion: '9.0'"
        New-Item -ItemType Directory (Join-Path $proj "patches") -Force | Out-Null
        Set-Content (Join-Path $proj "patches/fake@1.0.0.patch") "diff --git a/x b/x"
        Set-Content (Join-Path $proj ".env.prod") "POSTGRES_BACKUP_HOST_DIR=./backups/postgres`nSENTINEL_ENV=1"
        New-Item -ItemType Directory (Join-Path $proj "keys") -Force | Out-Null
        Set-Content (Join-Path $proj "keys/age-key-prod.txt") "AGE-SECRET-KEY-FAKE-PROD"
        Set-Content (Join-Path $proj "keys/age-key-dev.txt") "AGE-SECRET-KEY-FAKE-DEV"
        New-Item -ItemType Directory (Join-Path $proj "apps/api/src") -Force | Out-Null
        Set-Content (Join-Path $proj "apps/api/src/main.py") "# API_SENTINEL"
        Set-Content (Join-Path $proj "apps/api/Dockerfile.prod") "FROM scratch"
        Set-Content (Join-Path $proj "apps/api/docker-entrypoint.sh") "#!/bin/sh"
        Set-Content (Join-Path $proj "apps/api/requirements.txt") "fastapi"
        # Compiled gettext catalogues. The fixture must satisfy every
        # precondition prepare-prod.ps1 enforces, or the bundle is never
        # generated and the whole suite fails on a missing deploy.sh instead of
        # on the behaviour under test.
        New-Item -ItemType Directory (Join-Path $proj "apps/api/locales/fr/LC_MESSAGES") -Force | Out-Null
        Set-Content (Join-Path $proj "apps/api/locales/fr/LC_MESSAGES/messages.mo") "LOCALE_SENTINEL"
        # The Firebase service account docker-compose.prod.yml mounts into the
        # API (./apps/api/config:/app/config:ro). Git ignores it, so a bundle
        # built from a fresh worktree never had it and push died for every
        # account (v1.47.4, 2026-09-25): prepare-prod now refuses to ship push
        # without it, and a deployable tree carries it.
        New-Item -ItemType Directory (Join-Path $proj "apps/api/config") -Force | Out-Null
        Set-Content (Join-Path $proj "apps/api/config/firebase-service-account.json") '{"project_id": "FIREBASE_SENTINEL"}'
        # An extensionless host script written with CRLF, as a fresh Windows
        # checkout wrote the logwatch cron entry (2026-09-24): the bundle must
        # ship it LF. A `*.sh` filter never saw it, and bash refused its first
        # line. Non-ASCII on purpose: the normalisation must keep every byte.
        New-Item -ItemType Directory (Join-Path $proj "infrastructure/logwatch/cron") -Force | Out-Null
        Set-Content (Join-Path $proj "infrastructure/logwatch/cron/00logwatch") -NoNewline `
            "#!/bin/bash`r`nset -euo pipefail`r`necho `"État — LOGWATCH_SENTINEL 🐳`"`r`n"
        # A logwatch service script with the bytecode a test run leaves beside
        # it (the unit tests import these extensionless scripts): the bundle
        # carried the `__pycache__`, and deploy.sh's `cp services/*` stopped on
        # it at step 4/7 (2026-10-18). A developer's tree has one; so does this.
        $logwatchServices = Join-Path $proj "infrastructure/logwatch/scripts/services"
        New-Item -ItemType Directory (Join-Path $logwatchServices "__pycache__") -Force | Out-Null
        [IO.File]::WriteAllText((Join-Path $logwatchServices "cloudflared"), "#!/usr/bin/python3`nprint('LOGWATCH_SERVICE_SENTINEL')`n")
        [IO.File]::WriteAllText((Join-Path $logwatchServices "__pycache__/cloudflaredcpython-314.pyc"), "BYTECODE")
        New-Item -ItemType Directory (Join-Path $proj "apps/api/src/__pycache__") -Force | Out-Null
        [IO.File]::WriteAllText((Join-Path $proj "apps/api/src/__pycache__/main.cpython-314.pyc"), "BYTECODE")
        # Per-alert runbooks: docker-compose.prod.yml mounts ./docs/runbooks
        # read-only into the API for the self-diagnostics LLM step. Until
        # 2026-09-05 the bundle never carried them, so the mount was an empty
        # directory created by Docker and `had_runbook` was false on every
        # diagnosis ever stored in production. The sandbox ships one so the
        # bundle test can require it.
        New-Item -ItemType Directory (Join-Path $proj "docs/runbooks/alerts") -Force | Out-Null
        Set-Content (Join-Path $proj "docs/runbooks/alerts/ServiceDown.md") "# ServiceDown RUNBOOK_SENTINEL"
        Set-Content (Join-Path $proj "docs/runbooks/DATABASE_BACKUP_RESTORE.md") "# restore"
        # The egress proxy's entrypoint (ADR-298): the skill-sandbox overlay
        # bind-mounts ./infrastructure/sandbox-egress into the proxy and the
        # API waits for that proxy to be healthy. Left out of the staging
        # list, Docker created the directory EMPTY on the host, the proxy
        # restarted on "can't open entrypoint.sh" and production served 502
        # (2026-09-18, the v1.46.0 deploy).
        New-Item -ItemType Directory (Join-Path $proj "infrastructure/sandbox-egress") -Force | Out-Null
        Set-Content (Join-Path $proj "infrastructure/sandbox-egress/entrypoint.sh") "#!/bin/sh`n# EGRESS_SENTINEL"
        # The backup sidecar's metrics hook: docker-compose.prod.yml mounts it into the
        # sidecar and deploy.sh makes it executable, because run-parts ignores in silence a
        # file without the bit. Every deployable tree carries it, so this one does too.
        New-Item -ItemType Directory (Join-Path $proj "infrastructure/observability/backup") -Force | Out-Null
        [IO.File]::WriteAllText((Join-Path $proj "infrastructure/observability/backup/90-lia-backup-metrics"), "#!/bin/sh`n# BACKUP_HOOK_SENTINEL`n")
        New-Item -ItemType Directory (Join-Path $proj "apps/web/src") -Force | Out-Null
        Set-Content (Join-Path $proj "apps/web/src/page.tsx") "// WEB_SENTINEL"
        Set-Content (Join-Path $proj "apps/web/Dockerfile.prod") "FROM scratch"
        # The build command is where prepare-prod.ps1 READS the scripts to stage.
        Set-Content (Join-Path $proj "apps/web/package.json") (
            '{"version": "9.9.9-test", "scripts": {"build": "node scripts/copy-ort-runtime.mjs' +
            ' && node scripts/copy-pdf-runtime.mjs && node scripts/copy-writing-runtime.mjs' +
            ' && next build --webpack"}}')
        # The web image's `pnpm run build` runs this script before `next build`
        # (ADR-329): left out of the bundle, the production build failed on
        # "Cannot find module .../copy-ort-runtime.mjs" (2026-10-01 deploy).
        New-Item -ItemType Directory (Join-Path $proj "apps/web/scripts") -Force | Out-Null
        Set-Content (Join-Path $proj "apps/web/scripts/copy-ort-runtime.mjs") "// ORT_SENTINEL"
        Set-Content (Join-Path $proj "apps/web/scripts/copy-pdf-runtime.mjs") "// PDF_SENTINEL"
        # Same failure again, "Cannot find module .../copy-writing-runtime.mjs"
        # (2026-11-24 deploy): the build command had gained a third script.
        Set-Content (Join-Path $proj "apps/web/scripts/copy-writing-runtime.mjs") "// WRITING_SENTINEL"
        # Modules the tests under src/ import, which `next build` type-checks:
        # left out of the bundle, the build failed on "Cannot find module
        # '../../scripts/double-cast.mjs'" (2026-10-24 deploy).
        Set-Content (Join-Path $proj "apps/web/coverage-exclusions.mjs") "// COVERAGE_SENTINEL"
        Set-Content (Join-Path $proj "apps/web/scripts/decision-points.mjs") "// DECISION_SENTINEL"
        Set-Content (Join-Path $proj "apps/web/scripts/double-cast.mjs") "// CAST_SENTINEL"
        # Same failure, "Cannot find module '../../scripts/installed-lockfile.mjs'"
        # (2026-11-18 evening deploy).
        Set-Content (Join-Path $proj "apps/web/scripts/installed-lockfile.mjs") "// LOCKFILE_SENTINEL"
        # A fixture two unit tests under src/ share with the browser journeys: the
        # bundle carries src/ and never e2e/, so the build failed on "Cannot find
        # module '../../../e2e/fixtures/training'" (2026-11-18 deploy).
        New-Item -ItemType Directory (Join-Path $proj "apps/web/e2e/fixtures") -Force | Out-Null
        Set-Content (Join-Path $proj "apps/web/e2e/fixtures/training.ts") "// TRAINING_SENTINEL"
        foreach ($fixture in @("app-config", "focus-session", "language-data", "test-user", "training-live", "live")) {
            Set-Content (Join-Path $proj "apps/web/e2e/fixtures/$fixture.ts") "// SHARED_FIXTURE_$fixture"
        }
        # A name git writes in UTF-8: read through the console's code page, as
        # Windows PowerShell 5.1 reads a native command, it would not survive.
        Set-Content (Join-Path $proj "apps/web/src/accentué.ts") "// ACCENT_SENTINEL"
        # An App Router segment: brackets are a wildcard to PowerShell's cmdlets.
        [IO.Directory]::CreateDirectory((Join-Path $proj "apps/web/src/app/[lng]")) | Out-Null
        [IO.File]::WriteAllText((Join-Path $proj "apps/web/src/app/[lng]/page.tsx"), "// ROUTE_SENTINEL")
        # The filters of the two build contexts (the bundle root for the web
        # image, apps/api for the API). The bundle carried neither until
        # 2026-11-24: production images were built from unfiltered contexts, the
        # web one serving the 661 MB of development media under public/, the API
        # one holding what this very filter keeps out.
        Set-Content (Join-Path $proj ".dockerignore") "**/node_modules`napps/web/public/landing-media-dev/`n.env"
        Set-Content (Join-Path $proj "apps/api/.dockerignore") "config/firebase-service-account.json`ntests"

        # Real git repo → prepare-prod's `git rev-parse HEAD` yields a
        # deterministic, assertable provenance SHA. autocrlf off: silence
        # LF/CRLF warnings on the sandbox files.
        & git -C $proj init -q
        & git -C $proj config core.autocrlf false
        & git -C $proj add -A 2>$null
        & git -C $proj -c user.email=t@test -c user.name=t commit -qm "sandbox" | Out-Null
        $proj
    }

    function Get-SandboxSha([string]$Proj) { (& git -C $Proj rev-parse HEAD).Trim() }

    # ADR-250: the remote command travels base64-encoded, so the shim log no
    # longer shows it in clear. Asserting on the marker alone would prove the
    # driver called SOMETHING; decoding proves it called the deployment. The
    # payload is the contract -- read it, do not paraphrase it.
    function Get-LaunchPayload([string]$ShimLog) {
        $m = [regex]::Match($ShimLog, "echo ([A-Za-z0-9+/=]+) \| base64 -d")
        if (-not $m.Success) { return "" }
        [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($m.Groups[1].Value))
    }

    # --- PATH shims -----------------------------------------------------------
    # Each tool gets a Windows .bat AND a POSIX sh shim; both append their
    # invocation to $env:SHIM_LOG. ssh is scriptable via SSH_MODE:
    #   ok (default) | fail_twice (RETRY_COUNTER) | always_fail | fail_deploy
    #   | drop_deploy (ADR-250: ssh answers 255 when the driver LAUNCHES the
    #     detached deployment -- the TRANSPORT died, and since the host may
    #     already have forked the work, that says NOTHING about the deployment)
    #   | drop_poll (ADR-250: the launch lands, every subsequent poll loses the
    #     connection -- the work is running and unobserved, which is `Unknown`,
    #     never a failure)
    #   | busy_deploy | interrupted_deploy (the two remaining detached verdicts)
    #   | bad_perms (SEC-013: hardening reports modes that were NOT applied)
    #   | empty_transfer (the transport moved nothing and said nothing)
    #
    # ADR-250 note: step 9 no longer runs `./deploy.sh` through a blocking ssh
    # session. It launches it DETACHED and then polls a verdict file, so the
    # shim answers two extra phases. The phases are matched on the plain-text
    # `lia-deploy-launch` / `lia-deploy-poll` marker the driver puts beside the
    # encoded payload -- the payload itself is base64 by construction, and a
    # fixture that could read it would be relying on what production cannot.
    #
    # The shim also answers the transfer postcondition: the driver asks the host
    # how many entries landed in the staging directory, because a transport can
    # fail and still report success (measured 2026-08-24 on a real deployment --
    # rsync exited 255 from WSL, zero bytes moved, and four further steps ran
    # before one noticed). `empty_transfer` returns the 0 that must stop it.
    #
    # The shim answers the permission-hardening step with the `stat` readback
    # the driver parses. `bad_perms` returns the modes an unreported chmod
    # failure would leave behind — world-readable secrets — which is what the
    # driver must now refuse to deploy on.
    #
    # It also answers the operations kit's update (ADR-408) with the ONE word
    # the kit's own update.sh ends on. KIT_MODE scripts it, apart from SSH_MODE:
    #   (unset) KIT_CURRENT | failed KIT_FAILED | absent KIT_ABSENT | updated KIT_UPDATED
    function New-ShimSet([string]$Root) {
        $bin = Join-Path $Root "bin"
        New-Item -ItemType Directory $bin -Force | Out-Null

        # NOTE: no EnableDelayedExpansion here — it eats `!` characters from the
        # logged command line (the cleanup step's `.[!.]*` glob), truncating the
        # shim log. goto-based flow avoids parenthesized blocks entirely.
        $sshBat = @'
@echo off
echo ssh %* >> "%SHIM_LOG%"
echo %* | findstr /C:"wc -l" >nul && goto :verify
if "%SSH_MODE%"=="always_fail" exit /b 9
echo %* | findstr /C:"lia-deploy-launch" >nul && goto :launch
echo %* | findstr /C:"lia-deploy-poll" >nul && goto :poll
if "%SSH_MODE%"=="fail_twice" goto :failtwice
goto :ok
:launch
if "%SSH_MODE%"=="drop_deploy" exit /b 255
exit /b 0
:poll
if "%SSH_MODE%"=="drop_poll" exit /b 255
if "%SSH_MODE%"=="fail_deploy" echo RC=5
if "%SSH_MODE%"=="busy_deploy" echo RC=DEPLOY_BUSY
if "%SSH_MODE%"=="interrupted_deploy" echo RC=
if not "%SSH_MODE%"=="fail_deploy" if not "%SSH_MODE%"=="busy_deploy" if not "%SSH_MODE%"=="interrupted_deploy" echo RC=0
echo ALIVE=0
echo ---LOG---
echo [remote] readiness gate green
exit /b 0
:failtwice
set N=0
if exist "%RETRY_COUNTER%" set /p N=<"%RETRY_COUNTER%"
set /a N=N+1
(echo %N%)>"%RETRY_COUNTER%"
if %N% LSS 3 exit /b 7
:ok
echo BACKUP_CREATED
if "%KIT_MODE%"=="" echo KIT_CURRENT
if "%KIT_MODE%"=="failed" echo KIT_FAILED
if "%KIT_MODE%"=="absent" echo KIT_ABSENT
if "%KIT_MODE%"=="updated" echo KIT_UPDATED
if "%SSH_MODE%"=="bad_perms" goto :badperms
echo PERMS_ENV=600
echo PERMS_DIR=700
echo PERMS_DEMO=600
exit /b 0
:badperms
echo PERMS_ENV=644
echo PERMS_DIR=755
echo PERMS_DEMO=600
exit /b 0
:verify
if "%SSH_MODE%"=="empty_transfer" echo 0
if not "%SSH_MODE%"=="empty_transfer" echo 12
exit /b 0
'@
        $sshSh = @'
#!/bin/sh
echo "ssh $@" >> "$SHIM_LOG"
case "$*" in
  *"wc -l"*)
    if [ "$SSH_MODE" = "empty_transfer" ]; then echo 0; else echo 12; fi
    exit 0
    ;;
esac
[ "$SSH_MODE" = "always_fail" ] && exit 9
case "$*" in
  *lia-deploy-launch*)
    [ "$SSH_MODE" = "drop_deploy" ] && exit 255
    exit 0
    ;;
  *lia-deploy-poll*)
    [ "$SSH_MODE" = "drop_poll" ] && exit 255
    case "$SSH_MODE" in
      fail_deploy) echo "RC=5" ;;
      busy_deploy) echo "RC=DEPLOY_BUSY" ;;
      interrupted_deploy) echo "RC=" ;;
      *) echo "RC=0" ;;
    esac
    echo "ALIVE=0"
    echo "---LOG---"
    echo "[remote] readiness gate green"
    exit 0
    ;;
esac
if [ "$SSH_MODE" = "fail_twice" ]; then
  N=0; [ -f "$RETRY_COUNTER" ] && N=$(cat "$RETRY_COUNTER")
  N=$((N+1)); echo $N > "$RETRY_COUNTER"
  [ $N -lt 3 ] && exit 7
fi
echo BACKUP_CREATED
case "${KIT_MODE:-}" in
  failed) echo KIT_FAILED ;;
  absent) echo KIT_ABSENT ;;
  updated) echo KIT_UPDATED ;;
  *) echo KIT_CURRENT ;;
esac
if [ "$SSH_MODE" = "bad_perms" ]; then
  echo PERMS_ENV=644
  echo PERMS_DIR=755
else
  echo PERMS_ENV=600
  echo PERMS_DIR=700
fi
echo PERMS_DEMO=600
exit 0
'@
        $logOnlyBat = @'
@echo off
echo {TOOL} %* >> "%SHIM_LOG%"
exit /b 0
'@
        $logOnlySh = @'
#!/bin/sh
echo "{TOOL} $@" >> "$SHIM_LOG"
exit 0
'@
        $sopsBat = @'
@echo off
echo sops %* >> "%SHIM_LOG%"
echo FAKE=encrypted_by_shim
exit /b 0
'@
        $sopsSh = @'
#!/bin/sh
echo "sops $@" >> "$SHIM_LOG"
echo FAKE=encrypted_by_shim
exit 0
'@
        $utf8 = New-Object System.Text.UTF8Encoding($false)
        [IO.File]::WriteAllText((Join-Path $bin "ssh.bat"), $sshBat, $utf8)
        [IO.File]::WriteAllText((Join-Path $bin "ssh"), ($sshSh -replace "`r`n", "`n"), $utf8)
        foreach ($tool in "scp", "rsync") {
            [IO.File]::WriteAllText((Join-Path $bin "$tool.bat"), ($logOnlyBat -replace '\{TOOL\}', $tool), $utf8)
            [IO.File]::WriteAllText((Join-Path $bin $tool), (($logOnlySh -replace '\{TOOL\}', $tool) -replace "`r`n", "`n"), $utf8)
        }
        [IO.File]::WriteAllText((Join-Path $bin "sops.bat"), $sopsBat, $utf8)
        [IO.File]::WriteAllText((Join-Path $bin "sops"), ($sopsSh -replace "`r`n", "`n"), $utf8)
        if (-not $IsWindows) { & chmod +x (Join-Path $bin "ssh") (Join-Path $bin "scp") (Join-Path $bin "rsync") (Join-Path $bin "sops") }
        $bin
    }

    # docker/curl/sudo sh shims for executing the GENERATED deploy.sh under
    # bash. docker is scripted via HAS_ROLLBACK; curl via CURL_MODE
    # (green | red | red_then_green + CURL_FAILS/CURL_COUNTER).
    function New-BashShimSet([string]$Root) {
        $bin = Join-Path $Root "bash-bin"
        New-Item -ItemType Directory $bin -Force | Out-Null
        $docker = @'
#!/bin/sh
echo "docker $*" >> "$SHIM_LOG"
# The NEW image declares its durable storage roots the way a real one does
# (ADR-395, scripts/storage_roots.py): a silent image is a refused carry-over.
case "$*" in
  *"python -m scripts.storage_roots"*)
    printf 'STORAGE_ROOT\t/app/data/rag_uploads\nSTORAGE_ROOT\t/app/data/exports\n'
    exit 0 ;;
  # The stack the recreation lists (recreate_services_collectors_last): the
  # collector last, once the others, its receiver among them, are back.
  *"compose config --services")
    printf 'postgres\nprometheus\nloki\npromtail\ntempo\napi\nweb\n'
    exit 0 ;;
esac
if [ "${CARRY_CASE:-empty}" != empty ]; then
  case "$*" in
    *" ps -a -q api") echo old-api; exit 0 ;;
    *" stop api")
      mkdir -p "$CARRY_LAB/source/rag_uploads"
      printf 'last shutdown write' > "$CARRY_LAB/source/rag_uploads/final.txt"
      echo stopped > "$CARRY_LAB/state"
      exit 0 ;;
    "inspect --format "*)
      if [ -f "$CARRY_LAB/state" ]; then echo 'false false'; else echo 'true false'; fi
      exit 0 ;;
    "diff old-api") echo 'A /app/data/rag_uploads/final.txt'; exit 0 ;;
    "cp old-api:/app/data/rag_uploads -") tar -c -C "$CARRY_LAB/source" rag_uploads; exit $? ;;
    *"api tar -x -C /app/data")
      [ "$CARRY_CASE" = fail_restore ] && exit 1
      mkdir -p "$CARRY_LAB/target"
      tar -x -C "$CARRY_LAB/target"
      exit $? ;;
    *"up -d --force-recreate --wait "*)
      # A real API may write as soon as it starts. Never admit it before the
      # shutdown's final write is present in the target volume.
      [ -f "$CARRY_LAB/target/rag_uploads/final.txt" ] || exit 91 ;;
  esac
fi
if [ "$1" = "image" ] && [ "$2" = "inspect" ]; then
  case "$*" in
    *--format*) echo "sha256:fakeimageid"; exit 0 ;;
    *__rollback*) [ "$HAS_ROLLBACK" = "1" ] && exit 0 || exit 1 ;;
    *) exit 0 ;;
  esac
fi
exit 0
'@
        $curl = @'
#!/bin/sh
echo "curl $*" >> "$SHIM_LOG"
case "$CURL_MODE" in
  green) exit 0 ;;
  red) exit 1 ;;
  red_then_green)
    N=0; [ -f "$CURL_COUNTER" ] && N=$(cat "$CURL_COUNTER")
    N=$((N+1)); echo $N > "$CURL_COUNTER"
    [ $N -le "${CURL_FAILS:-2}" ] && exit 1
    exit 0 ;;
esac
exit 0
'@
        $sudo = @'
#!/bin/sh
echo "sudo $*" >> "$SHIM_LOG"
exit 0
'@
        $utf8 = New-Object System.Text.UTF8Encoding($false)
        [IO.File]::WriteAllText((Join-Path $bin "docker"), ($docker -replace "`r`n", "`n"), $utf8)
        [IO.File]::WriteAllText((Join-Path $bin "curl"), ($curl -replace "`r`n", "`n"), $utf8)
        [IO.File]::WriteAllText((Join-Path $bin "sudo"), ($sudo -replace "`r`n", "`n"), $utf8)
        if (-not $IsWindows) { & chmod +x (Join-Path $bin "docker") (Join-Path $bin "curl") (Join-Path $bin "sudo") }
        $bin
    }

    # --- driver invocation (child pwsh: the script calls `exit`) --------------
    function Invoke-DeployProd {
        param(
            [string]$Proj,
            [string]$ShimBin,
            [string[]]$Arguments = @(),
            [hashtable]$EnvOverrides = @{}
        )
        $scriptPath = Join-Path $Proj "scripts/deploy/deploy-prod.ps1"
        $saved = @{}
        foreach ($k in @("PATH", "USERPROFILE", "HOME", "SHIM_LOG", "SSH_MODE", "KIT_MODE", "RETRY_COUNTER")) {
            $saved[$k] = [Environment]::GetEnvironmentVariable($k)
        }
        try {
            if ($ShimBin) {
                $env:PATH = "$ShimBin$([IO.Path]::PathSeparator)$($env:PATH)"
            }
            # Hermetic home: step 8 must never see the developer's real
            # ~/.claude/.credentials.json.
            $env:USERPROFILE = $Proj
            $env:HOME = $Proj
            foreach ($k in $EnvOverrides.Keys) {
                [Environment]::SetEnvironmentVariable($k, $EnvOverrides[$k])
            }
            Push-Location $Proj
            $output = & pwsh -NoProfile -File $scriptPath @Arguments 2>&1 | Out-String
            [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = $output }
        } finally {
            Pop-Location
            foreach ($k in $saved.Keys) {
                [Environment]::SetEnvironmentVariable($k, $saved[$k])
            }
            foreach ($k in $EnvOverrides.Keys) {
                if (-not $saved.ContainsKey($k)) {
                    [Environment]::SetEnvironmentVariable($k, $null)
                }
            }
        }
    }

    function Test-HasCrlf([string]$File) {
        ([IO.File]::ReadAllBytes($File) -contains [byte]13)
    }
}

# ============================================================================
# Parameter validation — the driver refuses unsafe inputs before doing anything
# ============================================================================
Describe "deploy-prod.ps1 parameter validation" {
    BeforeAll {
        $proj = New-DeploySandbox $TestDrive
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-validation.log"
    }

    It "<script> aims at the host its operator typed, else at the file's" -ForEach @(
        @{ script = "deploy-prod.ps1" }, @{ script = "demo-prod.ps1" }) {
        # The file is sourced AFTER parameter binding: a typed -SshHost used to be
        # replaced without a word, and the act reached the other machine. Read from
        # the script's own opening lines, up to the first library it needs.
        $source = Get-Content -Raw (Join-Path $RepoDeployDir $script)
        $dir = Join-Path $TestDrive ("target-" + [IO.Path]::GetFileNameWithoutExtension($script))
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
        $opening = $source.Substring(0, $source.IndexOf('$remoteExitLib ='))
        Set-Content (Join-Path $dir "opening.ps1") ($opening + "`n" + 'Write-Output "TARGET=$SshUser@${SshHost}:$SshPort/$RemoteDir"')
        Set-Content (Join-Path $dir "deploy.local.ps1") '$SshHost = "file.example"; $SshPort = 2022; $SshUser = "filer"'
        $needed = if ($script -eq "demo-prod.ps1") { @("-Action", "status") } else { @() }

        $file = & pwsh -NoProfile -File (Join-Path $dir "opening.ps1") @needed | Out-String
        $file.Trim() | Should -Be "TARGET=filer@file.example:2022/lia"
        $typed = & pwsh -NoProfile -File (Join-Path $dir "opening.ps1") @needed -SshHost typed.example -SshPort 2200 | Out-String
        $typed.Trim() | Should -Be "TARGET=filer@typed.example:2200/lia"
    }

    It "rejects an empty SshHost (exit 1)" {
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-SshHost", "", "-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $log }
        $r.ExitCode | Should -Be 1
        $r.Output | Should -Match "SshHost"
    }

    It "rejects an out-of-range SshPort (exit 1)" {
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-SshPort", "0", "-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $log }
        $r.ExitCode | Should -Be 1
        $r.Output | Should -Match "SshPort invalide"
    }

    It "rejects an SshUser containing shell metacharacters (exit 1)" {
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-SshUser", "evil;user", "-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $log }
        $r.ExitCode | Should -Be 1
        $r.Output | Should -Match "SshUser invalide"
    }

    It "rejects an SshHost containing shell metacharacters (exit 1)" {
        # $sshTarget is "$SshUser@$SshHost" and lands in the same `cmd /c`
        # string as the username, which WAS checked — the host was not.
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-SshHost", "1.2.3.4;id", "-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $log }
        $r.ExitCode | Should -Be 1
        $r.Output | Should -Match "SshHost invalide"
    }

    # ------------------------------------------------------------------------
    # SEC-038 — RemoteDir feeds `sudo rm -rf ~/$RemoteDir/*`. Each value below
    # is destructive on a real host, and NONE of them needs a shell
    # metacharacter to be so; the previous denylist accepted all but the last
    # two. The assertion on the exit code alone would be satisfied by a check
    # placed anywhere in the script, so every case also proves the shim log
    # stayed empty: the driver died before reaching the backup step, which is
    # the first place the value was interpolated.
    # ------------------------------------------------------------------------
    It "rejects the RemoteDir value <Why> (exit 1, no ssh invoked)" -ForEach @(
        @{ Value = ".."; Why = "'..' (would expand to `sudo rm -rf ~/../*` — every home dir)" }
        @{ Value = "."; Why = "'.' (would expand to `sudo rm -rf ~/./*` — the whole home dir)" }
        @{ Value = "lia foo"; Why = "'lia foo' (a space yields two rm targets)" }
        @{ Value = "lia;rm -rf /"; Why = "'lia;rm -rf /' (command separator)" }
        @{ Value = "/"; Why = "'/' (filesystem root)" }
        @{ Value = "~"; Why = "'~' (home shorthand)" }
        @{ Value = ""; Why = "the empty string (would expand to `sudo rm -rf ~//*`)" }
        @{ Value = "lia/prod"; Why = "'lia/prod' (more than one path segment)" }
        @{ Value = "../../etc"; Why = "'../../etc' (traversal above the home dir)" }
        @{ Value = "-rf"; Why = "'-rf' (a leading dash is read as an option by rm/cp)" }
        @{ Value = ".ssh"; Why = "'.ssh' (a dotfile directory holding the host's own keys)" }
        @{ Value = "lia`$(whoami)"; Why = "a command substitution" }
        @{ Value = "lia`nid"; Why = "an embedded newline (terminates the remote command)" }
    ) {
        $caseLog = Join-Path $TestDrive "shim-remotedir-$([Guid]::NewGuid().ToString('N')).log"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-RemoteDir", $Value, "-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $caseLog }
        $r.ExitCode | Should -Be 1 -Because "'$Value' must never reach a remote command"
        $r.Output | Should -Match "RemoteDir invalide"
        (Test-Path $caseLog) | Should -BeFalse -Because "validation must precede the first interpolation"
    }

    It "rejects a RemoteDir ending in a newline (`\z` anchor, not `$`)" {
        # .NET's `$` ALSO matches immediately before a trailing newline, so an
        # `^...$` anchor would accept "lia`n" — which closes the remote command
        # line early. This case is what forces \A..\z. Guarded rather than
        # merged into the table above: if the value cannot survive the process
        # boundary intact the test says so instead of passing vacuously.
        $value = "lia`n"
        $caseLog = Join-Path $TestDrive "shim-remotedir-newline.log"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-RemoteDir", $value, "-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $caseLog }
        $r.ExitCode | Should -Be 1
        $r.Output | Should -Match "RemoteDir invalide"
        (Test-Path $caseLog) | Should -BeFalse
    }

    It "still accepts a legitimate RemoteDir (no false rejection)" {
        # The counterpart every allowlist owes: proof it did not simply become
        # a wall. Letters, digits, dash, underscore and an inner dot all pass.
        $caseLog = Join-Path $TestDrive "shim-remotedir-ok.log"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-RemoteDir", "lia-prod_2.v3", "-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $caseLog }
        $r.ExitCode | Should -Be 0
        $r.Output | Should -Not -Match "RemoteDir invalide"
        $r.Output | Should -Match "lia-prod_2\.v3"
    }

    It "keeps the default RemoteDir valid (the shipped value)" {
        $caseLog = Join-Path $TestDrive "shim-remotedir-default.log"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $caseLog }
        $r.ExitCode | Should -Be 0
        $r.Output | Should -Not -Match "RemoteDir invalide"
    }
}

# ============================================================================
# DryRun — a simulation must not mutate ANYTHING, locally or remotely
# ============================================================================
Describe "deploy-prod.ps1 -DryRun" {
    BeforeAll {
        $proj = New-DeploySandbox $TestDrive
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-dryrun.log"
        # Pre-created PROD with sensitive content: DryRun must leave it intact.
        New-Item -ItemType Directory (Join-Path $proj "PROD/keys") -Force | Out-Null
        Set-Content (Join-Path $proj "PROD/keys/sentinel.txt") "MUST_SURVIVE"
        Set-Content (Join-Path $proj "PROD/.env.prod") "MUST_SURVIVE=1"
        $script:r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "ok" }
    }

    It "exits 0 and announces the simulation for every step" {
        $r.ExitCode | Should -Be 0
        $r.Output | Should -Match "DRY RUN"
        $r.Output | Should -Match "\[DRY RUN\] sops --encrypt"
        $r.Output | Should -Match "\[DRY RUN\] ssh"
    }

    It "never invokes ssh/scp/rsync/sops (shim log stays empty)" {
        (Test-Path $log) | Should -BeFalse
    }

    It "leaves the pre-existing PROD dir (including keys) untouched" {
        (Join-Path $proj "PROD/keys/sentinel.txt") | Should -Exist
        (Join-Path $proj "PROD/.env.prod") | Should -Exist
    }

    It "creates no encrypted files" {
        (Join-Path $proj ".env.prod.encrypted") | Should -Not -Exist
        (Join-Path $proj ".env.encrypted") | Should -Not -Exist
    }
}

# ============================================================================
# Operations kit and CLI token (ADR-408). The Claude CLI of an operations task
# runs ON the host, under a dedicated account and a root-owned kit; its
# credential is LIA's to send with each run (a long-lived token: the
# administration's, else CLAUDE_CODE_OAUTH_TOKEN in .env.prod). The deployment
# therefore holds NOTHING of the CLI's: no session file (2026-10-02: the deploy
# used to scp the developer's ~/.claude/.credentials.json, one OAuth session on
# two machines, dead on the server at the first refresh on the workstation), no
# state directory, no CLI in the image.
# ============================================================================
Describe "deploy-prod.ps1 operations kit and CLI token" {
    It "never copies a developer's Claude session file (static)" {
        $src = Get-Content (Join-Path $RepoDeployDir "deploy-prod.ps1") -Raw
        $src | Should -Not -Match 'scp[^\r\n]*\.credentials\.json' `
            -Because "a copied session dies at the first refresh on either machine"
    }

    It "creates and hardens no Claude state directory on the host (static)" {
        $src = Get-Content (Join-Path $RepoDeployDir "deploy-prod.ps1") -Raw
        $code = ($src -split "`r?`n" | Where-Object { $_ -notmatch '^\s*#' }) -join "`n"
        $code | Should -Not -Match '~/\.claude' `
            -Because "the CLI's state is the operations account's, on the host: the deployment owns none of it"
    }

    It "tells a kit that could not be updated, with the command, and deploys all the same" {
        # Operations are optional, a deployment is not: a host whose operator
        # cannot become root without a password keeps its kit, and is told.
        $proj = New-DeploySandbox (Join-Path $TestDrive "kit-failed")
        $bin = New-ShimSet (Join-Path $TestDrive "kit-failed")
        $log = Join-Path $TestDrive "kit-failed.log"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "fail_deploy"; KIT_MODE = "failed" }
        $r.Output | Should -Match "kit d'operations de l'hote n'a PAS ete mis a jour"
        $r.Output | Should -Match ([regex]::Escape("sudo sh ~/lia/infrastructure/claude-cli/host/install.sh"))
        # It went on to the deployment itself (which this fixture then fails).
        (Get-Content $log -Raw) | Should -Match "lia-deploy-launch"
    }

    It "says so, without alarm, when the host has no kit" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "kit-absent")
        $bin = New-ShimSet (Join-Path $TestDrive "kit-absent")
        $log = Join-Path $TestDrive "kit-absent.log"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "fail_deploy"; KIT_MODE = "absent" }
        $r.Output | Should -Match "Aucun kit d'operations sur l'hote"
        $r.Output | Should -Not -Match "n'a PAS ete mis a jour"
    }

    It "leaves the host's kit alone when operations are switched off" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "kit-off")
        $bin = New-ShimSet (Join-Path $TestDrive "kit-off")
        $log = Join-Path $TestDrive "kit-off.log"
        Add-Content (Join-Path $proj ".env.prod") "`nDEVOPS_ENABLED=false"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "fail_deploy" }
        $sent = Get-Content $log -Raw
        $sent | Should -Not -Match "update\.sh"
        $sent | Should -Match "lia-deploy-launch"
    }

    It "changes nothing on the host in a dry run" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "kit-dry")
        $bin = New-ShimSet (Join-Path $TestDrive "kit-dry")
        $log = Join-Path $TestDrive "kit-dry.log"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-DryRun") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "ok" }
        $r.ExitCode | Should -Be 0
        $r.Output | Should -Match ([regex]::Escape("[DRY RUN]"))
        $r.Output | Should -Match "update\.sh"
        $sent = if (Test-Path $log) { Get-Content $log -Raw } else { "" }
        $sent | Should -Not -Match "update\.sh|mkdir -p ~/\.config/lia-ops"
    }

    It "warns when DevOps is on without CLAUDE_CODE_OAUTH_TOKEN" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "devops-no-token")
        $bin = New-ShimSet (Join-Path $TestDrive "devops-no-token")
        Add-Content (Join-Path $proj ".env.prod") "`nDEVOPS_ENABLED=true"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-DryRun") `
            -EnvOverrides @{ SSH_MODE = "ok" }
        $r.ExitCode | Should -Be 0
        $r.Output | Should -Match "CLAUDE_CODE_OAUTH_TOKEN"
    }

    It "stays silent when the token is set" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "devops-token")
        $bin = New-ShimSet (Join-Path $TestDrive "devops-token")
        Add-Content (Join-Path $proj ".env.prod") "`nDEVOPS_ENABLED=true`nCLAUDE_CODE_OAUTH_TOKEN=sk-test-token"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-DryRun") `
            -EnvOverrides @{ SSH_MODE = "ok" }
        $r.ExitCode | Should -Be 0
        $r.Output | Should -Not -Match "CLAUDE_CODE_OAUTH_TOKEN"
    }

    It "stays silent when DevOps is off, and a commented token is no token" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "devops-off")
        $bin = New-ShimSet (Join-Path $TestDrive "devops-off")
        Add-Content (Join-Path $proj ".env.prod") "`nDEVOPS_ENABLED=false`n# CLAUDE_CODE_OAUTH_TOKEN="
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin -Arguments @("-DryRun") `
            -EnvOverrides @{ SSH_MODE = "ok" }
        $r.Output | Should -Not -Match "DEVOPS_ENABLED sans"

        $proj2 = New-DeploySandbox (Join-Path $TestDrive "devops-commented")
        $bin2 = New-ShimSet (Join-Path $TestDrive "devops-commented")
        Add-Content (Join-Path $proj2 ".env.prod") "`nDEVOPS_ENABLED=true`n# CLAUDE_CODE_OAUTH_TOKEN=sk-test-token"
        $r2 = Invoke-DeployProd -Proj $proj2 -ShimBin $bin2 -Arguments @("-DryRun") `
            -EnvOverrides @{ SSH_MODE = "ok" }
        $r2.Output | Should -Match "DEVOPS_ENABLED sans"
    }
}

# ============================================================================
# Hermetic real run, stopped at the remote-deploy step — the local bundle and
# the ssh/scp/rsync sequence are then inspectable (PROD not yet deleted)
# ============================================================================
Describe "deploy-prod.ps1 bundle + transfer sequence (hermetic, deploy step fails)" {
    BeforeAll {
        $proj = New-DeploySandbox $TestDrive
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-bundle.log"
        $script:sha = Get-SandboxSha $proj
        # SSH_MODE=fail_deploy: every remote op succeeds, the detached job
        # LAUNCHES, and the verdict file it writes carries 5 (ADR-250: the code
        # comes from the server, so this is the one state where the driver may
        # speak of a failed deployment) → the driver exits 1 at step 9 and the local
        # PROD bundle survives for inspection.
        $script:r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "fail_deploy" }
        $script:prod = Join-Path $proj "PROD"
        $script:shimLog = if (Test-Path $log) { Get-Content $log -Raw } else { "" }
    }

    It "fails at the remote deploy step (proof the exit code propagates)" {
        $r.ExitCode | Should -Not -Be 0
        $r.Output | Should -Match "Echec du deploiement"
    }

    It "actually copied the code bundle (API + web sentinels present)" {
        (Join-Path $prod "apps/api/src/main.py") | Should -Exist
        (Join-Path $prod "apps/web/src/page.tsx") | Should -Exist
        (Join-Path $prod "apps/api/Dockerfile.prod") | Should -Exist
        (Join-Path $prod "docker-compose.prod.yml") | Should -Exist
    }

    It "stages the per-alert runbooks the compose file mounts into the API" {
        # docker-compose.prod.yml: ./docs/runbooks:/app/docs/runbooks:ro. A
        # bundle without them leaves the diagnostician with `had_runbook=false`
        # forever — measured on every production diagnosis until 2026-09-05.
        (Join-Path $prod "docs/runbooks/alerts/ServiceDown.md") | Should -Exist
        (Join-Path $prod "docs/runbooks/DATABASE_BACKUP_RESTORE.md") | Should -Exist
        Get-Content (Join-Path $prod "docs/runbooks/alerts/ServiceDown.md") -Raw |
            Should -Match "RUNBOOK_SENTINEL"
    }

    It "stages the egress proxy's entrypoint the skill-sandbox overlay mounts" {
        # docker-compose.skill-sandbox.yml: ./infrastructure/sandbox-egress:/opt/lia-egress:ro.
        # Without it the proxy has no entrypoint, the API never comes up.
        (Join-Path $prod "infrastructure/sandbox-egress/entrypoint.sh") | Should -Exist
        Get-Content (Join-Path $prod "infrastructure/sandbox-egress/entrypoint.sh") -Raw |
            Should -Match "EGRESS_SENTINEL"
    }

    It "stages the scripts the web image's build runs" {
        (Join-Path $prod "apps/web/scripts/copy-ort-runtime.mjs") | Should -Exist
        Get-Content (Join-Path $prod "apps/web/scripts/copy-ort-runtime.mjs") -Raw |
            Should -Match "ORT_SENTINEL"
        Get-Content (Join-Path $prod "apps/web/scripts/copy-pdf-runtime.mjs") -Raw |
            Should -Match "PDF_SENTINEL"
        Get-Content (Join-Path $prod "apps/web/scripts/copy-writing-runtime.mjs") -Raw |
            Should -Match "WRITING_SENTINEL"
    }

    It "stages every file git holds under apps/web, the modules src/ imports among them" {
        # `next build` type-checks the tests under src/ too, so what they import
        # must travel: a list of those modules broke four deployments
        # (2026-10-24, 2026-11-18 twice, 2026-11-22). The bundle now carries
        # apps/web as git holds it, as CI builds it.
        Get-Content (Join-Path $prod "apps/web/coverage-exclusions.mjs") -Raw |
            Should -Match "COVERAGE_SENTINEL"
        Get-Content (Join-Path $prod "apps/web/scripts/decision-points.mjs") -Raw |
            Should -Match "DECISION_SENTINEL"
        Get-Content (Join-Path $prod "apps/web/scripts/double-cast.mjs") -Raw |
            Should -Match "CAST_SENTINEL"
        Get-Content (Join-Path $prod "apps/web/scripts/installed-lockfile.mjs") -Raw |
            Should -Match "LOCKFILE_SENTINEL"
        Get-Content (Join-Path $prod "apps/web/e2e/fixtures/training.ts") -Raw |
            Should -Match "TRAINING_SENTINEL"
        foreach ($fixture in @("app-config", "focus-session", "language-data", "test-user", "training-live", "live")) {
            Get-Content (Join-Path $prod "apps/web/e2e/fixtures/$fixture.ts") -Raw |
                Should -Match "SHARED_FIXTURE_$fixture"
        }
        Get-Content -LiteralPath (Join-Path $prod "apps/web/src/accentué.ts") -Raw |
            Should -Match "ACCENT_SENTINEL"
        [IO.File]::ReadAllText((Join-Path $prod "apps/web/src/app/[lng]/page.tsx")) |
            Should -Match "ROUTE_SENTINEL"
    }

    It "keeps no list of its own of what apps/web holds" {
        # Six deployments broke on a file one of these lists had not caught up
        # with (2026-10-01 to 2026-11-24). git's view of the tree is the list.
        $repoRoot = (Resolve-Path (Join-Path $script:RepoDeployDir "../..")).Path
        $prepare = Get-Content (Join-Path $repoRoot "scripts/deploy/prepare-prod.ps1") -Raw
        foreach ($list in @("webFiles", "webScripts", "webImportedModules", "webDirs")) {
            ($prepare -match ('\$' + $list + '\s*=\s*@\(')) |
                Should -BeFalse -Because "prepare-prod.ps1 must not keep `$$list beside git's view"
        }
        ($prepare -match 'ls-files') | Should -BeTrue -Because "apps/web is read from git's view"
    }

    It "carries the filter of each build context, byte for byte" {
        # Without them the host built the web image from an unfiltered context
        # (661 MB of development media served by production, measured
        # 2026-11-24) and the API image with what its filter excludes.
        $source = Split-Path $prod -Parent
        foreach ($filter in @(".dockerignore", "apps/api/.dockerignore")) {
            (Join-Path $prod $filter) | Should -Exist
            [IO.File]::ReadAllBytes((Join-Path $prod $filter)) |
                Should -Be ([IO.File]::ReadAllBytes((Join-Path $source $filter)))
        }
    }

    It "stages every infrastructure/ directory a shipped compose file bind-mounts" {
        # The staging list is hand-maintained; the compose files are the
        # authority on what production mounts. Read both from the REPOSITORY
        # (not the fixture) and refuse any mounted directory the list forgets —
        # the third copy of this knowledge (bundle, installer, deploy) is
        # exactly where the sandbox-egress omission hid.
        $repoRoot = (Resolve-Path (Join-Path $script:RepoDeployDir "../..")).Path
        $prepare = Get-Content (Join-Path $repoRoot "scripts/deploy/prepare-prod.ps1") -Raw
        # The list ends on a line holding the closing parenthesis alone: a
        # comment inside the block may carry parentheses of its own.
        $block = [regex]::Match($prepare, '(?m)\$infraDirs = @\((?<body>[\s\S]*?)^\)').Groups['body'].Value
        $staged = @()
        $staged = [regex]::Matches($block, '"(?<name>[A-Za-z0-9_.-]+)"') | ForEach-Object { $_.Groups['name'].Value }
        $staged | Should -Contain "observability"
        $staged | Should -Contain "demo-instance"
        $mounted = @()
        foreach ($compose in @("docker-compose.prod.yml", "docker-compose.skill-sandbox.yml", "docker-compose.devops.yml")) {
            $text = Get-Content (Join-Path $repoRoot $compose) -Raw
            foreach ($m in [regex]::Matches($text, '(?m)^\s*-\s*\./infrastructure/(?<dir>[A-Za-z0-9_.-]+)')) {
                $mounted += $m.Groups['dir'].Value
            }
        }
        $mounted | Should -Contain "sandbox-egress"
        foreach ($dir in ($mounted | Sort-Object -Unique)) {
            $staged | Should -Contain $dir
        }
    }

    It "generated deploy.sh with the readiness-gate wiring in the right order" {
        $deploySh = Get-Content (Join-Path $prod "deploy.sh") -Raw
        $deploySh | Should -Match '\[ -f "provenance\.env" \] && \. \./provenance\.env'
        $deploySh | Should -Match '(?m)^\. \./deploy_readiness_gate\.sh$'
        $deploySh | Should -Match 'deploy_readiness_gate\.sh incomplet'
        $iCapture = $deploySh.IndexOf("capture_rollback_point")
        $iBuild = $deploySh.IndexOf("docker compose -f docker-compose.prod.yml -f docker-compose.skill-sandbox.yml -f docker-compose.devops.yml build")
        $iUp = $deploySh.IndexOf("recreate_services_collectors_last --wait")
        $iGate = $deploySh.IndexOf("run_readiness_gate || exit 1")
        $iCapture | Should -BeGreaterThan 0
        $iBuild | Should -BeGreaterThan $iCapture
        $iUp | Should -BeGreaterThan $iBuild
        $iGate | Should -BeGreaterThan $iUp
    }

    It "generated deploy.sh carries the unmounted durable directories around the switch (ADR-395)" {
        $deploySh = Get-Content (Join-Path $prod "deploy.sh") -Raw
        $deploySh | Should -Match '(?m)^\. \./deploy_volume_carry\.sh$'
        $iSettings = $deploySh.IndexOf("python -m scripts.validate_settings")
        $iCarryOut = $deploySh.IndexOf('CARRY_PROJECT="$LIVE_PROJECT" capture_unmounted_data')
        $iSwap = $deploySh.IndexOf("SWAP_MARKER")
        $iUp = $deploySh.IndexOf("recreate_services_collectors_last --wait")
        $iCarryIn = $deploySh.IndexOf("if ! restore_unmounted_data; then")
        $iGate = $deploySh.IndexOf("run_readiness_gate || exit 1")
        # Out of the stopped OLD container before the switch, into the NEW
        # volumes before startup, then judge the running service's readiness.
        $iCarryOut | Should -BeGreaterThan $iSettings
        $iSwap | Should -BeGreaterThan $iCarryOut
        $iCarryIn | Should -BeGreaterThan $iSwap
        $iUp | Should -BeGreaterThan $iCarryIn
        $iGate | Should -BeGreaterThan $iUp
    }

    It "kept the heredoc literal (bash dollar-constructs not expanded by PowerShell)" {
        $deploySh = Get-Content (Join-Path $prod "deploy.sh") -Raw
        $deploySh | Should -Match ([regex]::Escape('BACKUP_DIR=$(grep -E '))
        $deploySh | Should -Match ([regex]::Escape('${LOGWATCH_MAILTO}'))
    }

    It "shipped LF-only bash artifacts (deploy.sh, gate lib, provenance.env)" {
        Test-HasCrlf (Join-Path $prod "deploy.sh") | Should -BeFalse
        Test-HasCrlf (Join-Path $prod "deploy_readiness_gate.sh") | Should -BeFalse
        Test-HasCrlf (Join-Path $prod "deploy_volume_carry.sh") | Should -BeFalse
        Test-HasCrlf (Join-Path $prod "provenance.env") | Should -BeFalse
    }

    It "ships an extensionless host script LF-only, known by its shebang, byte for byte" {
        # The logwatch cron entry has no extension: the bundle's LF pass used to
        # filter on `*.sh` and shipped it with CRLF — the daily report died four
        # mornings in a row (2026-09-24 -> 27). A script is known by its content,
        # and normalising it must not re-encode a single non-ASCII byte.
        $cron = Join-Path $prod "infrastructure/logwatch/cron/00logwatch"
        $expected = [Text.Encoding]::UTF8.GetBytes(
            "#!/bin/bash`nset -euo pipefail`necho `"État — LOGWATCH_SENTINEL 🐳`"`n")
        $cron | Should -Exist
        Test-HasCrlf $cron | Should -BeFalse
        [IO.File]::ReadAllBytes($cron) | Should -Be $expected
    }

    It "ships no bytecode: the __pycache__ a test run leaves beside the logwatch scripts stays home" {
        # The bundle carried it, and deploy.sh's install of the logwatch scripts
        # stopped on the directory at step 4/7 (2026-10-18).
        (Join-Path $prod "infrastructure/logwatch/scripts/services/cloudflared") | Should -Exist
        @(Get-ChildItem -Path $prod -Recurse -Force -Directory -Filter "__pycache__").Count | Should -Be 0
        @(Get-ChildItem -Path $prod -Recurse -Force -File -Include "*.pyc", "*.pyo").Count | Should -Be 0
    }

    It "installs the logwatch service scripts as regular files only, whatever sits beside them" {
        # `sudo cp infrastructure/logwatch/scripts/services/* ...` met the
        # `__pycache__` a test run had left there: cp exits 1 on a directory and
        # `set -e` stopped deploy.sh at step 4/7 (2026-10-18). The block runs as
        # shipped, against a lab standing for the host, whose tree carries a
        # bytecode directory on purpose: the install must hold even where the
        # bundle's pruning did not happen.
        $deploySh = Get-Content (Join-Path $prod "deploy.sh") -Raw
        $begin = $deploySh.IndexOf('# --- logwatch-scripts-begin ---')
        $end = $deploySh.IndexOf('# --- logwatch-scripts-end ---')
        $begin | Should -BeGreaterThan 0
        $end | Should -BeGreaterThan $begin
        $block = $deploySh.Substring($begin, $end - $begin)

        $lab = Join-Path $TestDrive "logwatch-lab"
        $services = Join-Path $lab "infrastructure/logwatch/scripts/services"
        New-Item -ItemType Directory (Join-Path $services "__pycache__") -Force | Out-Null
        [IO.File]::WriteAllText((Join-Path $services "cloudflared"), "#!/usr/bin/python3`n")
        [IO.File]::WriteAllText((Join-Path $services "lia-supervision"), "#!/usr/bin/python3`n")
        [IO.File]::WriteAllText((Join-Path $services "__pycache__/cloudflaredcpython-314.pyc"), "BYTECODE")
        $labBash = ConvertTo-BashPath $lab
        # The lab is the host: `sudo` runs its command as is, /etc/logwatch is the lab's.
        $runSh = "set -e`nsudo() { `"`$@`"; }`n" +
            $block.Replace("/etc/logwatch/", "$labBash/etc/logwatch/") +
            "`necho LOGWATCH_SCRIPTS_INSTALLED`n"
        [IO.File]::WriteAllText((Join-Path $lab "run.sh"), $runSh)

        $out = & $script:BashExe -c "cd '$labBash' && bash ./run.sh" 2>&1 | Out-String
        $LASTEXITCODE | Should -Be 0 -Because $out
        $out | Should -Match "LOGWATCH_SCRIPTS_INSTALLED"
        $installed = Join-Path $lab "etc/logwatch/scripts/services"
        (Join-Path $installed "cloudflared") | Should -Exist
        (Join-Path $installed "lia-supervision") | Should -Exist
        (Join-Path $installed "__pycache__") | Should -Not -Exist
    }

    Context "the tunnel metrics timer (ADR-119 amendment 2026-11-20)" {
        BeforeAll {
            # The block runs as shipped against a lab standing for the host: CRLF
            # sources on purpose (the units carry no shebang, the bundle's LF pass
            # never sees them), `sudo` running its command as is, and a systemctl
            # that records its calls and answers what each case needs.
            function Invoke-TunnelMetricsBlock([string]$Name, [int]$CatRc, [int]$EnableRc, [int]$StartRc) {
                $deploySh = Get-Content (Join-Path $prod "deploy.sh") -Raw
                $begin = $deploySh.IndexOf('# --- tunnel-metrics-begin ---')
                $end = $deploySh.IndexOf('# --- tunnel-metrics-end ---')
                $begin | Should -BeGreaterThan 0
                $end | Should -BeGreaterThan $begin
                $block = $deploySh.Substring($begin, $end - $begin)

                $lab = Join-Path $TestDrive $Name
                $units = Join-Path $lab "infrastructure/logwatch/systemd"
                New-Item -ItemType Directory $units -Force | Out-Null
                New-Item -ItemType Directory (Join-Path $lab "etc/systemd/system") -Force | Out-Null
                New-Item -ItemType Directory (Join-Path $lab "var/lib/node_exporter/textfile_collector") -Force | Out-Null
                [IO.File]::WriteAllText((Join-Path $lab "var/lib/node_exporter/textfile_collector/lia_tunnel.prom"), "stale`n")
                [IO.File]::WriteAllText((Join-Path $units "lia-tunnel-metrics.service"),
                    "[Service]`r`nExecStart=/usr/bin/python3 -I x --state-dir /var/lib/y`r`n")
                [IO.File]::WriteAllText((Join-Path $units "lia-tunnel-metrics.timer"),
                    "[Timer]`r`nUnit=lia-tunnel-metrics.service`r`n")
                $labBash = ConvertTo-BashPath $lab
                $runSh = "set -e`nsudo() { `"`$@`"; }`n" +
                    "systemctl() { echo `"`$*`" >> '$labBash/systemctl.calls'; case `"`$1`" in " +
                    "cat) return $CatRc ;; enable) return $EnableRc ;; start) return $StartRc ;; esac; }`n" +
                    $block.Replace("/etc/systemd/system/", "$labBash/etc/systemd/system/").Replace(
                        "/var/lib/node_exporter/", "$labBash/var/lib/node_exporter/") +
                    "`necho TUNNEL_METRICS_BLOCK_DONE`n"
                [IO.File]::WriteAllText((Join-Path $lab "run.sh"), $runSh)
                $out = & $script:BashExe -c "cd '$labBash' && bash ./run.sh" 2>&1 | Out-String
                return @{ Lab = $lab; Out = $out; Rc = $LASTEXITCODE }
            }
        }

        It "installs the units without a carriage return where cloudflared runs, and says a failed first run" {
            $run = Invoke-TunnelMetricsBlock "tunnel-present" 0 0 1
            $run.Rc | Should -Be 0 -Because $run.Out
            $run.Out | Should -Match "TUNNEL_METRICS_BLOCK_DONE"
            $run.Out | Should -Match "ATTENTION: premier releve du tunnel en echec"
            foreach ($name in @("lia-tunnel-metrics.service", "lia-tunnel-metrics.timer")) {
                $installed = Join-Path $run.Lab "etc/systemd/system/$name"
                $installed | Should -Exist
                Test-HasCrlf $installed | Should -BeFalse
            }
            (Get-Content (Join-Path $run.Lab "systemctl.calls")) | Should -Be @(
                "cat cloudflared.service",
                "daemon-reload",
                "enable --now lia-tunnel-metrics.timer",
                "start lia-tunnel-metrics.service"
            )
        }

        It "installs nothing where no cloudflared runs, and removes a former timer and its file" {
            $run = Invoke-TunnelMetricsBlock "tunnel-absent" 1 0 0
            $run.Rc | Should -Be 0 -Because $run.Out
            $run.Out | Should -Match "Pas de cloudflared sur cet hote"
            (Join-Path $run.Lab "etc/systemd/system/lia-tunnel-metrics.timer") | Should -Not -Exist
            (Join-Path $run.Lab "var/lib/node_exporter/textfile_collector/lia_tunnel.prom") | Should -Not -Exist
            (Get-Content (Join-Path $run.Lab "systemctl.calls")) | Should -Be @(
                "cat cloudflared.service",
                "disable --now lia-tunnel-metrics.timer"
            )
        }

        It "says an install that systemd refused, and the deployment goes on" {
            $run = Invoke-TunnelMetricsBlock "tunnel-refused" 0 1 0
            $run.Rc | Should -Be 0 -Because $run.Out
            $run.Out | Should -Match "TUNNEL_METRICS_BLOCK_DONE"
            $run.Out | Should -Match "minuteur lia-tunnel-metrics NON installe"
            (Get-Content (Join-Path $run.Lab "systemctl.calls")) | Should -Not -Contain "start lia-tunnel-metrics.service"
        }
    }

    It "stages the Firebase credential the compose file mounts into the API" {
        # ./apps/api/config:/app/config:ro. Absent from a worktree deploy, push
        # died for every account (v1.47.4, 2026-09-25 -> 27).
        $credential = Join-Path $prod "apps/api/config/firebase-service-account.json"
        $credential | Should -Exist
        Get-Content $credential -Raw | Should -Match "FIREBASE_SENTINEL"
    }

    It "recorded the sandbox commit SHA and version in provenance.env" {
        $prov = Get-Content (Join-Path $prod "provenance.env") -Raw
        $prov | Should -Match "GIT_COMMIT_SHA=$sha"
        $prov | Should -Match "APP_VERSION=9.9.9-test"
    }

    It "deploy.sh upserts the provenance keys into .env (env_file must not erase the image identity)" {
        # F030 regression seen at v1.31.0: the image carried the right
        # APP_VERSION/GIT_COMMIT_SHA build args, but compose `env_file: .env`
        # overrode them at `up` with dead example defaults. The generated
        # deploy.sh must therefore make .env agree with provenance.env, after
        # sourcing it and before the build.
        $deploySh = Get-Content (Join-Path $prod "deploy.sh") -Raw
        $iSource = $deploySh.IndexOf('. ./provenance.env')
        $iBegin = $deploySh.IndexOf('# --- provenance-upsert-begin ---')
        $iEnd = $deploySh.IndexOf('# --- provenance-upsert-end ---')
        $iBuild = $deploySh.IndexOf('docker compose -f docker-compose.prod.yml')
        $iBegin | Should -BeGreaterThan $iSource
        $iEnd | Should -BeGreaterThan $iBegin
        $iBuild | Should -BeGreaterThan $iEnd
    }

    It "the upsert block replaces, appends, survives a missing final newline, and is idempotent" {
        $deploySh = Get-Content (Join-Path $prod "deploy.sh") -Raw
        $begin = $deploySh.IndexOf('# --- provenance-upsert-begin ---')
        $end = $deploySh.IndexOf('# --- provenance-upsert-end ---')
        $block = $deploySh.Substring($begin, $end - $begin)

        $lab = Join-Path $TestDrive "upsert-lab"
        New-Item -ItemType Directory -Path $lab -Force | Out-Null
        Copy-Item (Join-Path $prod "provenance.env") (Join-Path $lab "provenance.env")
        # Fixture: one key to REPLACE, two absent keys to APPEND, one foreign
        # key to preserve — and NO final newline (the append edge case).
        [IO.File]::WriteAllText((Join-Path $lab ".env"), "APP_VERSION=0.0.0-dev`nOTHER_KEY=keep-me")
        # `set -e` mirrors the real deploy.sh: the block must survive every
        # false condition (LF-terminated .env, key already up to date...).
        [IO.File]::WriteAllText((Join-Path $lab "run.sh"), "set -e`n. ./provenance.env`n$block`n")

        $labBash = ConvertTo-BashPath $lab
        & $script:BashExe -c "cd '$labBash' && sh ./run.sh" | Out-Null
        $LASTEXITCODE | Should -Be 0
        $envText = Get-Content (Join-Path $lab ".env") -Raw
        $envText | Should -Match "(?m)^APP_VERSION=9\.9\.9-test$"
        $envText | Should -Match "(?m)^GIT_COMMIT_SHA=$sha$"
        $envText | Should -Match "(?m)^BUILD_DATE="
        $envText | Should -Match "(?m)^OTHER_KEY=keep-me$"
        ($envText -split "`n" | Where-Object { $_ -match "^APP_VERSION=" }).Count | Should -Be 1

        # Idempotent: a second run must leave the file byte-identical.
        & $script:BashExe -c "cd '$labBash' && sh ./run.sh" | Out-Null
        (Get-Content (Join-Path $lab ".env") -Raw) | Should -Be $envText

        # Without .env the block is a silent no-op (first deploy decrypts later).
        # -Force: on Linux runners a dotfile is a HIDDEN file — plain Remove-Item
        # throws "item is hidden" there while passing on Windows.
        Remove-Item (Join-Path $lab ".env") -Force
        & $script:BashExe -c "cd '$labBash' && sh ./run.sh" | Out-Null
        $LASTEXITCODE | Should -Be 0
        (Join-Path $lab ".env") | Should -Not -Exist
    }

    It "scrubbed the sensitive files from the bundle (keys, .sops.yaml)" {
        (Join-Path $prod "keys") | Should -Not -Exist
        (Join-Path $prod ".sops.yaml") | Should -Not -Exist
    }

    It "renamed .env.prod to .env inside the bundle, then scrubbed it (SEC-040)" {
        # L'oracle a DEMENAGE, il n'a pas ete affaibli. Avant SEC-040 ce test
        # lisait `PROD/.env` a la fin de l'execution ; ce fichier est desormais
        # retire sur tout chemin de sortie, parce qu'il contient la production
        # EN CLAIR. La preuve du renommage est donc prise sur ce qui survit :
        # la source a disparu, et le nettoyage final NOMME `.env` parmi ce
        # qu'il a retire -- ce qui etablit a la fois qu'il a existe et qu'il ne
        # traine plus. C'est strictement plus d'information que "il existe".
        (Join-Path $prod ".env.prod") | Should -Not -Exist
        (Join-Path $prod ".env") | Should -Not -Exist
        $r.Output | Should -Match "SEC-040.*\.env"
    }

    It "drove the remote sequence: backup, cleanup, transfer, then deploy" {
        $shimLog | Should -Match "lia-backups"
        $shimLog | Should -Match "sudo rm -rf"
        $shimLog | Should -Match "rsync .*-avz.*--partial"
        # ADR-250: decoded, because the payload is what the host executes.
        (Get-LaunchPayload $shimLog) | Should -Match ([regex]::Escape("chmod +x deploy.sh && ./deploy.sh"))
    }

    It "launched the deployment DETACHED, not inside the ssh session (ADR-250)" {
        # The three properties measured on the real host on 2026-08-29. A
        # regression on any of them silently restores the old coupling: the
        # work dies with the connection (SIGPIPE, exit 141, within seconds).
        $payload = Get-LaunchPayload $shimLog
        $payload | Should -Match "nohup"          # detached
        $payload | Should -Match ">/dev/null"     # stdout off the channel
        $payload | Should -Match "</dev/null"     # stdin off the channel
        $payload | Should -Match "flock -n"       # one deployment at a time
        # The verdict is WRITTEN by the remote, which is the whole point: the
        # driver reads it instead of deducing it from an ssh exit code.
        $payload | Should -Match ([regex]::Escape('echo $? > $HOME/.lia-deploy/deploy.'))
        # ...and it is written OUTSIDE the directory `deploy.sh` renames onto
        # the live one. Measured 2026-08-29: with the artifacts inside it, a
        # deployment that had fully succeeded stayed invisible to its own driver
        # from the atomic swap onward.
        $payload | Should -Not -Match ([regex]::Escape('> deploy.20260829'))
    }

    It "polled for the verdict instead of holding the session open (ADR-250)" {
        $shimLog | Should -Match "lia-deploy-launch"
        $shimLog | Should -Match "lia-deploy-poll"
        $iLaunch = $shimLog.IndexOf("lia-deploy-launch")
        $iPoll = $shimLog.IndexOf("lia-deploy-poll")
        $iPoll | Should -BeGreaterThan $iLaunch
    }

    It "streamed the remote log to the operator" {
        # A detached job writes to a file; if the driver did not relay it, the
        # operator would watch eleven minutes of nothing.
        $r.Output | Should -Match ([regex]::Escape("[remote] readiness gate green"))
    }

    It "hardens the remote secret permissions before deploy (SEC-013)" {
        # Step 8.5 chmods the finalized .env to 0600 inside a 0700 dir over ssh,
        # AFTER the DOCKER_GID write (step 8) and BEFORE ./deploy.sh (step 9).
        $shimLog | Should -Match ([regex]::Escape("chmod 600"))
        $shimLog | Should -Match "\.env"
        $iHarden = $shimLog.IndexOf("stat -c")
        $iDeploy = $shimLog.IndexOf("lia-deploy-launch")
        $iHarden | Should -BeGreaterThan 0
        $iDeploy | Should -BeGreaterThan $iHarden
    }

    It "verifies the modes it obtained instead of announcing success (SEC-013)" {
        # The step used to end in a bare `echo PERMS_HARDENED`, which runs
        # whether or not a single chmod succeeded — the driver matched that
        # string and reported success, so the control could not fail. It must
        # now read the modes back.
        $shimLog | Should -Match ([regex]::Escape("stat -c"))
        $r.Output | Should -Match "Permissions secrets durcies et verifiees"
    }

    It "keeps the host's operations kit equal to the one it ships, before the deployment (ADR-408)" {
        # The Claude CLI of an operations task runs ON the host, under a kit the
        # API of this very deployment drives: a host left on the previous kit
        # would refuse the new API's protocol, or keep rules the new one closed.
        # The kit's own update.sh decides (same kit: nothing; another: the
        # installer, with the settings of its first run); it is run from the
        # STAGING tree, the one this deployment ships.
        $update = "sh ~/lia.staging/infrastructure/claude-cli/host/update.sh"
        $shimLog | Should -Match ([regex]::Escape($update))
        $shimLog | Should -Not -Match ([regex]::Escape("sh ~/lia/infrastructure/claude-cli/host/update.sh"))
        $shimLog.IndexOf($update) | Should -BeLessThan $shimLog.IndexOf("lia-deploy-launch")
        $r.Output | Should -Match "Kit d'operations de l'hote a jour"
    }

    It "gives the overlay's read-only mount a directory the operator owns" {
        # docker-compose.devops.yml mounts ~/.config/lia-ops into the API. A
        # source Docker had to create would be root's, and the kit's installer
        # — run later, by hand — could no longer be told who owns it.
        $shimLog | Should -Match ([regex]::Escape("mkdir -p ~/.config/lia-ops"))
        $shimLog.IndexOf("mkdir -p ~/.config/lia-ops") | Should -BeLessThan $shimLog.IndexOf("lia-deploy-launch")
    }

    It "writes DOCKER_GID into the STAGING .env — the file the swap promotes" {
        # Step 8 used to append DOCKER_GID to the retired live .env
        # (~/lia/.env); the ADR-215 staging swap then promoted a fresh .env
        # WITHOUT it, so `group_add` fell back to 999, the API container lost
        # the Docker socket and every container-sandboxed skill script died
        # with EACCES (prod 2026-08-08 → 2026-08-15, skill widgets KO).
        $shimLog | Should -Match ([regex]::Escape("/var/run/docker.sock >> ~/lia.staging/.env"))
        $shimLog | Should -Not -Match ([regex]::Escape("/var/run/docker.sock >> ~/lia/.env"))
    }

    It "rewrites DOCKER_GID from the host socket even when the .env already carries one" {
        # Production, observed 2026-10-02 → 2026-10-08: .env.prod carried DOCKER_GID=999,
        # copied from the example; step 8 only tested the key's PRESENCE, kept
        # the 999 (the host docker group was 984) and the API lost the Docker
        # socket — every sandboxed script died on EACCES. The value belongs to
        # the HOST: it is rewritten on every deploy. Runs the command the driver
        # actually sent, against a lab .env and a lab socket.
        $sent = [regex]::Match($shimLog, "sed -i '/\^DOCKER_GID=/d' ~/lia\.staging/\.env.*?echo DOCKER_GID set")
        $sent.Success | Should -BeTrue

        $lab = Join-Path $TestDrive "docker-gid-lab"
        New-Item -ItemType Directory -Path $lab -Force | Out-Null
        # A stale value to replace, keys to keep, and NO final newline.
        [IO.File]::WriteAllText((Join-Path $lab ".env"), "A=1`nDOCKER_GID=999`nB=2")
        [IO.File]::WriteAllText((Join-Path $lab "docker.sock"), "")
        $labBash = ConvertTo-BashPath $lab
        $cmd = $sent.Value.Replace("~/lia.staging/.env", "$labBash/.env").Replace("/var/run/docker.sock", "$labBash/docker.sock")
        $hostGid = (& $script:BashExe -c "stat -c '%g' '$labBash/docker.sock'").Trim()

        foreach ($pass in 1, 2) {
            # The second pass proves a retried step leaves one value, not two.
            & $script:BashExe -c $cmd | Out-Null
            $LASTEXITCODE | Should -Be 0
            $gidLines = @(Get-Content (Join-Path $lab ".env") | Where-Object { $_ -match "^DOCKER_GID=" })
            $gidLines | Should -Be @("DOCKER_GID=$hostGid")
        }
        $envText = Get-Content (Join-Path $lab ".env") -Raw
        $envText | Should -Match "(?m)^A=1$"
        $envText | Should -Match "(?m)^B=2$"
    }
}

Describe "prepare-prod.ps1 never ships push without its credential" {
    # v1.47.4 (2026-09-25): built from a fresh worktree, the bundle had no
    # apps/api/config — git ignores the Firebase service account — and the
    # script only printed a yellow line. Push died for every account for two
    # days. The production environment says whether push is on; when it is,
    # the credential it names is a precondition of the bundle, like the locales.
    It "refuses to build the bundle when push is on and the credential is missing" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "no-credential")
        Remove-Item (Join-Path $proj "apps/api/config") -Recurse -Force

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Not -Be 0
        $r.Output | Should -Match "firebase-service-account\.json"
        (Join-Path $proj "PROD/deploy.sh") | Should -Not -Exist
    }

    It "builds without it when the production environment switches push off" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "push-off")
        Remove-Item (Join-Path $proj "apps/api/config") -Recurse -Force
        Add-Content (Join-Path $proj ".env.prod") "`nFCM_ENABLED=false  # no push on this instance"

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Be 0
        (Join-Path $proj "PROD/deploy.sh") | Should -Exist
    }

    It "checks the path the production environment declares, not the default" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "declared-path")
        Remove-Item (Join-Path $proj "apps/api/config/firebase-service-account.json") -Force
        Set-Content (Join-Path $proj "apps/api/config/other-project.json") '{"project_id": "OTHER"}'
        Add-Content (Join-Path $proj ".env.prod") "`nFIREBASE_CREDENTIALS_PATH=config/other-project.json"

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Be 0
        (Join-Path $proj "PROD/apps/api/config/other-project.json") | Should -Exist
    }
}

Describe "prepare-prod.ps1 ships apps/web as git holds it" {
    # Six deployments broke between 2026-10-01 and 2026-11-24 on a file the web
    # image's build needed and the bundle's hand-kept lists did not carry: a
    # script of the build command (twice), a module a test under src/ imports
    # (three times), a fixture's own dependency. CI builds from the whole
    # repository and never saw one missing. The bundle now carries apps/web as
    # git holds it, plus what an operator placed in public/; and the copy of
    # public/ that carried everything also carried 661 MB of development media
    # the image then served.
    BeforeAll {
        function New-WebSandbox([string]$Name, [string[]]$GitIgnore = @()) {
            $proj = New-DeploySandbox (Join-Path $TestDrive $Name)
            if ($GitIgnore.Count -gt 0) {
                Set-Content (Join-Path $proj ".gitignore") ($GitIgnore -join "`n")
            }
            $proj
        }
        function Set-WebFile([string]$Proj, [string]$Relative, [string]$Content) {
            $path = Join-Path $Proj $Relative
            New-Item -ItemType Directory (Split-Path $path -Parent) -Force | Out-Null
            Set-Content -LiteralPath $path $Content
        }
    }

    It "ships what git holds with no list to bring up to date" {
        $proj = New-WebSandbox "git-holds"
        # A script a `prebuild` runs (pnpm runs it before `build`), one nested
        # below scripts/, a fixture a test imports, a browser journey, a config.
        Set-Content (Join-Path $proj "apps/web/package.json") (
            '{"version": "9.9.9-test", "scripts": {"prebuild": "node scripts/copy-new-runtime.mjs",' +
            ' "build": "node scripts/vendor/copy-nested.mjs && next build --webpack"}}')
        Set-WebFile $proj "apps/web/scripts/copy-new-runtime.mjs" "// NEW_SENTINEL"
        Set-WebFile $proj "apps/web/scripts/vendor/copy-nested.mjs" "// NESTED_SENTINEL"
        Set-WebFile $proj "apps/web/e2e/fixtures/new-fixture.ts" "// FIXTURE_SENTINEL"
        Set-WebFile $proj "apps/web/e2e/smoke/journey.spec.ts" "// JOURNEY_SENTINEL"
        Set-WebFile $proj "apps/web/vitest.config.mts" "// CONFIG_SENTINEL"

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Be 0 -Because $r.Output
        $web = Join-Path $proj "PROD/apps/web"
        Get-Content (Join-Path $web "scripts/copy-new-runtime.mjs") -Raw | Should -Match "NEW_SENTINEL"
        Get-Content (Join-Path $web "scripts/vendor/copy-nested.mjs") -Raw | Should -Match "NESTED_SENTINEL"
        Get-Content (Join-Path $web "e2e/fixtures/new-fixture.ts") -Raw | Should -Match "FIXTURE_SENTINEL"
        Get-Content (Join-Path $web "e2e/smoke/journey.spec.ts") -Raw | Should -Match "JOURNEY_SENTINEL"
        Get-Content (Join-Path $web "vitest.config.mts") -Raw | Should -Match "CONFIG_SENTINEL"
        Get-Content (Join-Path $web "package.json") -Raw | Should -Match "prebuild"
    }

    It "leaves at home what git ignores outside public/" {
        $proj = New-WebSandbox "git-ignores" @("apps/web/.env.local", "apps/web/coverage/", ".next/")
        Set-WebFile $proj "apps/web/.env.local" "SECRET=LOCAL_ENV_SENTINEL"
        Set-WebFile $proj "apps/web/coverage/report.json" "{}"
        Set-WebFile $proj "apps/web/.next/cache/chunk.js" "// BUILD_OUTPUT"

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Be 0 -Because $r.Output
        $web = Join-Path $proj "PROD/apps/web"
        (Join-Path $web ".env.local") | Should -Not -Exist
        (Join-Path $web "coverage") | Should -Not -Exist
        (Join-Path $web ".next") | Should -Not -Exist
    }

    It "carries what an operator placed in public/ though git ignores it" {
        # A search-console verification page: the public repository must not
        # hold it, the production site must serve it.
        $proj = New-WebSandbox "operator-file" @("google*.html", "apps/web/public/ort/")
        Set-WebFile $proj "apps/web/public/google0000000000000000.html" "VERIFICATION_SENTINEL"
        # A runtime the build copies there again: carried as before, harmless.
        Set-WebFile $proj "apps/web/public/ort/1.0.0/ort.wasm" "WASM_SENTINEL"

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Be 0 -Because $r.Output
        Get-Content (Join-Path $proj "PROD/apps/web/public/google0000000000000000.html") -Raw |
            Should -Match "VERIFICATION_SENTINEL"
        (Join-Path $proj "PROD/apps/web/public/ort/1.0.0/ort.wasm") | Should -Exist
    }

    It "leaves at home what the build context drops by its path" {
        # Docker reads the same .dockerignore on the host: a path it names never
        # reaches the image, so it does not travel either. A pattern is left to
        # Docker: this reading can ship more than the image needs, never less.
        $proj = New-WebSandbox "context-drops" @("apps/web/public/landing-media-dev/")
        Set-Content (Join-Path $proj ".dockerignore") (
            "**/node_modules`napps/web/public/landing-media-dev/`n/apps/web/public/word`n**/*.log")
        Set-WebFile $proj "apps/web/public/landing-media-dev/clip.mp4" "DEV_MEDIA_SENTINEL"
        Set-WebFile $proj "apps/web/public/word/engine.mjs" "// WORD_SENTINEL"
        Set-WebFile $proj "apps/web/public/wordsmith.txt" "SIBLING_SENTINEL"
        Set-WebFile $proj "apps/web/public/debug.log" "PATTERN_SENTINEL"

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Be 0 -Because $r.Output
        $public = Join-Path $proj "PROD/apps/web/public"
        (Join-Path $public "landing-media-dev") | Should -Not -Exist
        (Join-Path $public "word") | Should -Not -Exist
        # A sibling whose name merely starts like a dropped path still travels.
        (Join-Path $public "wordsmith.txt") | Should -Exist
        (Join-Path $public "debug.log") | Should -Exist
    }

    It "refuses the bundle when git cannot list apps/web" {
        $proj = New-WebSandbox "no-git"
        Remove-Item (Join-Path $proj ".git") -Recurse -Force
        # Never a repository above the sandbox: git stops at its parent.
        $saved = $env:GIT_CEILING_DIRECTORIES
        $env:GIT_CEILING_DIRECTORIES = Split-Path $proj -Parent
        try {
            $r = Invoke-Prepare $proj
        } finally {
            $env:GIT_CEILING_DIRECTORIES = $saved
        }

        # git's own failure, said as such: an empty listing read as an empty tree
        # would ship a bundle without its filters.
        $r.ExitCode | Should -Not -Be 0
        # pwsh frames an uncaught error at its console's width, narrower on a CI
        # runner than on a workstation: the message is read with its frame removed.
        ($r.Output -replace '\r?\n\s*\|\s*', ' ') | Should -Match "git ls-files .* a echoue"
        (Join-Path $proj "PROD/deploy.sh") | Should -Not -Exist
    }

    It "refuses the bundle when git's view of apps/web has no package.json" {
        # The web image's first stage copies apps/web/package.json: a view
        # without it is not apps/web, whatever went wrong.
        $proj = New-WebSandbox "no-manifest"
        Remove-Item (Join-Path $proj "apps/web/package.json") -Force

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Not -Be 0
        $r.Output | Should -Match "apps/web/package\.json"
        (Join-Path $proj "PROD/deploy.sh") | Should -Not -Exist
    }

    It "ships what a negation of the context filter puts back under a dropped path" {
        # Docker lets the last rule win: a `!` line puts a file back into the build
        # context, so it travels even under a directory the filter drops.
        $proj = New-WebSandbox "context-negation"
        Set-Content (Join-Path $proj ".dockerignore") (
            "apps/web/public/word/`n!apps/web/public/word/LICENSE.txt`n!**/keep.me")
        Set-WebFile $proj "apps/web/public/word/engine.mjs" "// WORD_SENTINEL"
        Set-WebFile $proj "apps/web/public/word/LICENSE.txt" "LICENSE_SENTINEL"
        Set-WebFile $proj "apps/web/public/word/fonts/keep.me" "KEEP_SENTINEL"

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Be 0 -Because $r.Output
        $word = Join-Path $proj "PROD/apps/web/public/word"
        (Join-Path $word "engine.mjs") | Should -Not -Exist
        (Join-Path $word "LICENSE.txt") | Should -Exist
        (Join-Path $word "fonts/keep.me") | Should -Exist
    }

    It "reads a negation as Docker does: a slash at either end, a space after the bang" {
        # Docker trims the text after `!`, then cleans the path: `! /apps/web/x/`
        # puts back what `!apps/web/x` does. Read literally, such a rule would match
        # nothing, and a file the image keeps would be left out of the bundle.
        $proj = New-WebSandbox "context-negation-spelling"
        Set-Content (Join-Path $proj ".dockerignore") (
            "apps/web/public/word/`n!/apps/web/public/word/LICENSE.txt`n" +
            "!apps/web/public/word/fonts/`n! apps/web/public/word/NOTICE.txt")
        Set-WebFile $proj "apps/web/public/word/engine.mjs" "// WORD_SENTINEL"
        Set-WebFile $proj "apps/web/public/word/LICENSE.txt" "LICENSE_SENTINEL"
        Set-WebFile $proj "apps/web/public/word/fonts/body.woff2" "FONT_SENTINEL"
        Set-WebFile $proj "apps/web/public/word/NOTICE.txt" "NOTICE_SENTINEL"

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Be 0 -Because $r.Output
        $word = Join-Path $proj "PROD/apps/web/public/word"
        (Join-Path $word "engine.mjs") | Should -Not -Exist
        (Join-Path $word "LICENSE.txt") | Should -Exist -Because "a leading slash names the context's root"
        (Join-Path $word "fonts/body.woff2") | Should -Exist -Because "a trailing slash names the same directory"
        (Join-Path $word "NOTICE.txt") | Should -Exist -Because "Docker trims the text after the bang"
    }

    It "builds into an output folder named through a PowerShell drive" {
        # The .NET calls resolve a path PowerShell's drive names: a `Name:\` path
        # is no path to them.
        $proj = New-WebSandbox "drive-output"
        $out = Join-Path $TestDrive "drive-out"
        New-Item -ItemType Directory $out -Force | Out-Null
        $prepare = Join-Path $proj "scripts/deploy/prepare-prod.ps1"
        Push-Location $proj
        try {
            $text = & pwsh -NoProfile -Command (
                "New-PSDrive -Name LiaOut -PSProvider FileSystem -Root '$out' | Out-Null; " +
                "& '$prepare' -OutputDir 'LiaOut:\PROD' -Clean") 2>&1 | Out-String
            $code = $LASTEXITCODE
        } finally {
            Pop-Location
        }

        $code | Should -Be 0 -Because $text
        (Join-Path $out "PROD/apps/web/package.json") | Should -Exist
    }

    It "refuses an empty view of apps/web even over a leftover package.json" {
        # Asked of the output folder, a package.json left there stood in for the one
        # git did not list. (A second run without -Clean stops earlier, on apps/api.)
        $proj = New-WebSandbox "stale-output"
        New-Item -ItemType Directory (Join-Path $proj "PROD/apps/web") -Force | Out-Null
        Set-Content (Join-Path $proj "PROD/apps/web/package.json") '{"version": "0.0.0-leftover"}'
        # A git that answers, exit 0, with a view that holds nothing: an empty
        # repository that excludes everything, over the same tree.
        $elsewhere = Join-Path $TestDrive "elsewhere"
        & git init -q $elsewhere
        Set-Content (Join-Path $elsewhere ".git/info/exclude") "*"
        $saved = @{ GIT_DIR = $env:GIT_DIR; GIT_WORK_TREE = $env:GIT_WORK_TREE }
        Push-Location $proj
        try {
            $env:GIT_DIR = Join-Path $elsewhere ".git"
            $env:GIT_WORK_TREE = $proj
            $text = & pwsh -NoProfile -File (Join-Path $proj "scripts/deploy/prepare-prod.ps1") 2>&1 | Out-String
            $code = $LASTEXITCODE
        } finally {
            $env:GIT_DIR = $saved.GIT_DIR
            $env:GIT_WORK_TREE = $saved.GIT_WORK_TREE
            Pop-Location
        }

        $code | Should -Not -Be 0
        $text | Should -Match "apps/web/package\.json"
    }

    It "refuses an entry of apps/web that git lists and that is a directory" {
        # A submodule, or a link to a directory: this staging copies files, and the
        # build would not find what it holds.
        $proj = New-WebSandbox "gitlink"
        New-Item -ItemType Directory (Join-Path $proj "apps/web/vendored") -Force | Out-Null
        Set-Content (Join-Path $proj "apps/web/vendored/inner.ts") "// INNER_SENTINEL"
        & git -C $proj update-index --add --cacheinfo "160000,0123456789abcdef0123456789abcdef01234567,apps/web/vendored"

        $r = Invoke-Prepare $proj

        $r.ExitCode | Should -Not -Be 0
        $r.Output | Should -Match "apps/web/vendored"
        (Join-Path $proj "PROD/deploy.sh") | Should -Not -Exist
    }
}

Describe "prepare-prod.ps1 runs under Windows PowerShell 5.1" {
    # `task deploy:prod` runs the driver — and prepare-prod.ps1 — through
    # powershell.exe 5.1, while this suite runs under pwsh 7. The static check
    # below knows ONE 5.1 incompatibility (the 3-argument Join-Path); running
    # the script under the real interpreter knows them all. Skipped where no
    # Windows PowerShell exists (the Linux CI runner).
    It "builds the bundle and normalises a CRLF script byte for byte" -Skip:(-not (Get-Command powershell.exe -ErrorAction SilentlyContinue)) {
        $proj = New-DeploySandbox (Join-Path $TestDrive "ps51")
        Push-Location $proj
        try {
            $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass `
                -File (Join-Path $proj "scripts/deploy/prepare-prod.ps1") -Clean 2>&1 | Out-String
            $code = $LASTEXITCODE
        } finally {
            Pop-Location
        }

        $code | Should -Be 0 -Because $out
        (Join-Path $proj "PROD/deploy.sh") | Should -Exist
        (Join-Path $proj "PROD/apps/api/config/firebase-service-account.json") | Should -Exist
        Get-Content -LiteralPath (Join-Path $proj "PROD/apps/web/src/accentué.ts") -Raw |
            Should -Match "ACCENT_SENTINEL"
        $expected = [Text.Encoding]::UTF8.GetBytes(
            "#!/bin/bash`nset -euo pipefail`necho `"État — LOGWATCH_SENTINEL 🐳`"`n")
        [IO.File]::ReadAllBytes((Join-Path $proj "PROD/infrastructure/logwatch/cron/00logwatch")) |
            Should -Be $expected
    }
}

# ============================================================================
# SEC-013 — a hardening that did not take must stop the deployment
# ============================================================================
Describe "deploy-prod.ps1 refuses to deploy on unhardened secrets (SEC-013)" {
    BeforeAll {
        $proj = New-DeploySandbox (Join-Path $TestDrive "badperms")
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-badperms.log"
        # Every remote op succeeds, but the permission readback reports the
        # modes an unnoticed chmod failure leaves behind: a world-readable .env.
        $script:r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "bad_perms" }
        $script:shimLog = if (Test-Path $log) { Get-Content $log -Raw } else { "" }
    }

    It "exits non-zero and names both offending modes" {
        $r.ExitCode | Should -Be 1
        $r.Output | Should -Match "Durcissement des permissions ECHOUE"
        $r.Output | Should -Match "644"
        $r.Output | Should -Match "755"
    }

    It "never reaches docker compose — the platform does not start on leaked secrets" {
        # The assertion that matters: the .env holds every application secret,
        # so starting the stack anyway would knowingly run production with them
        # readable by any user on the host.
        $shimLog | Should -Not -Match ([regex]::Escape("chmod +x deploy.sh"))
    }
}

# ============================================================================
# Happy path end-to-end + step-8 home portability (pwsh/Unix)
# ============================================================================
Describe "deploy-prod.ps1 refuses a transfer that moved nothing" {
    # The defect this pins cost a real deployment on 2026-08-24: WSL had no
    # route to the host, rsync exited 255 having moved zero bytes, and the
    # driver printed "Fichiers copies avec rsync" and carried on. Four steps
    # later it failed on a missing deploy.sh -- by which point it had already
    # wiped the staging directory and pushed secrets to the host.
    #
    # Absence of an exception is not proof of delivery: the transfer is a
    # promise, and this is the postcondition that makes it one.
    BeforeAll {
        $proj = New-DeploySandbox $TestDrive
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-empty-transfer.log"
        $script:emptyLog = $log
        $script:r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "empty_transfer" }
    }

    It "exits non-zero instead of announcing a successful copy" {
        $r.ExitCode | Should -Not -Be 0
        $r.Output | Should -Match "Transfert INCOMPLET"
    }

    It "says the production was not touched" {
        $r.Output | Should -Match "n'a PAS ete touchee"
    }

    It "never reaches the remote deploy step" {
        # The whole point: stopping BEFORE the swap, not after it. Asserted on
        # the INVOCATION (`chmod +x`), not on the file name -- the verification
        # probe names deploy.sh too, which is precisely how it checks.
        (Get-Content $emptyLog -Raw) | Should -Not -Match "chmod \+x deploy"
    }
}

Describe "deploy-prod.ps1 full happy path (hermetic)" {
    BeforeAll {
        $proj = New-DeploySandbox $TestDrive
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-happy.log"
        $script:proj = $proj
        $script:r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "ok" }
    }

    It "exits 0 and reports success" {
        $r.ExitCode | Should -Be 0
        $r.Output | Should -Match "DEPLOIEMENT TERMINE AVEC SUCCES"
    }

    It "removes the local PROD bundle after a successful deploy" {
        (Join-Path $proj "PROD") | Should -Not -Exist
    }

    It "survives an unset USERPROFILE (pwsh/Unix home fallback, step 8)" {
        # Simulates the Linux pwsh environment where USERPROFILE does not
        # exist: the driver must fall back to HOME instead of crashing on
        # Join-Path with an empty path.
        $proj2 = New-DeploySandbox (Join-Path $TestDrive "nohome")
        $log2 = Join-Path $TestDrive "shim-nohome.log"
        $saved = $env:USERPROFILE
        try {
            $r2 = Invoke-DeployProd -Proj $proj2 -ShimBin $bin `
                -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0") `
                -EnvOverrides @{ SHIM_LOG = $log2; SSH_MODE = "ok"; USERPROFILE = "" }
            $r2.ExitCode | Should -Be 0
        } finally {
            $env:USERPROFILE = $saved
        }
    }
}

# ============================================================================
# Retry with exponential backoff
# ============================================================================
# ============================================================================
# A lost connection is not a failed deployment (ADR-250).
#
# `ssh` propagates the remote exit code faithfully for every value EXCEPT 255,
# which it also uses for every transport failure of its own (measured: remote
# `exit 7` -> 7, `exit 1` -> 1, `exit 255` -> 255, unreachable host -> 255,
# broken ProxyCommand -> 255). So on 255, and on 255 alone, the driver knows
# strictly nothing about what happened on the server.
#
# This is not a corner case: `task deploy:prod` ends on a reset SSH session
# even when the deployment SUCCEEDS -- the lia-deploy-prod skill documents it
# under "the exit code lies" and asks the operator to disregard the error. A
# prose instruction telling a human to ignore an error message is the trap;
# the driver must say what it actually knows.
#
# Measured 2026-08-29 on the real host: killing the ssh client mid-run makes
# the remote script die of SIGPIPE (exit 141) within seconds, so a 255 can
# ALSO mean a deployment interrupted halfway -- which is precisely why the
# driver must not guess in either direction.
#
# Since the deployment runs DETACHED, this 255 lands on the LAUNCH call. That
# is the one place where the ambiguity survives the redesign: the host may have
# forked the work before the channel died, so "nothing started" is exactly as
# unprovable as "it failed". Every LATER loss of contact is a poll, and a poll
# that does not connect is simply retried.
# ============================================================================
Describe "deploy-prod.ps1 does not call a lost connection a failed deployment (ADR-250)" {
    BeforeAll {
        $proj = New-DeploySandbox $TestDrive
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-drop.log"
        $script:rDrop = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "drop_deploy" }
    }

    It "still exits non-zero (the local run did NOT complete its steps)" {
        # Honesty cuts both ways: we do not know it failed, and we do not know
        # it succeeded either. Claiming success here would be the mirror defect.
        $rDrop.ExitCode | Should -Not -Be 0
    }

    It "does NOT claim the deployment failed" {
        $rDrop.Output | Should -Not -Match "Echec du deploiement"
    }

    It "names what actually happened: contact lost, verdict unknown" {
        $rDrop.Output | Should -Match "ADR-250"
        $rDrop.Output | Should -Match "(?i)contact perdu"
        $rDrop.Output | Should -Match "(?i)inconnu"
    }

    It "warns that the remote deployment may still be running" {
        # The operator's most dangerous reflex is to re-run immediately: the
        # staging directory would be wiped under a build still in flight.
        $rDrop.Output | Should -Match "(?i)(en cours|peut encore)"
    }

    It "tells the operator how to find out, instead of leaving them guessing" {
        $rDrop.Output | Should -Match "docker compose"
    }

    It "scrubbed the secret on this path too (SEC-040 covers it)" {
        (Join-Path $proj "PROD/.env") | Should -Not -Exist
    }
}

# ============================================================================
# The three verdicts a detached deployment adds (ADR-250).
#
# Their whole value is that none of them is a failure, and the driver must not
# round them to one. `Busy` means the deployment did not happen; `Interrupted`
# means it stopped somewhere without writing a verdict; `Unknown` means we
# stopped watching. Reporting any of the three as "Echec du deploiement" is the
# invented diagnosis this ADR exists to remove -- and each of them must also
# suppress the operator's most dangerous reflex, which is to re-run: step 7
# would wipe the staging directory under a build still in flight.
# ============================================================================
Describe "deploy-prod.ps1 reports the detached verdicts without inventing a failure (ADR-250)" {
    BeforeAll {
        $bin = New-ShimSet $TestDrive

        function Invoke-WithVerdict([string]$Mode, [string[]]$Extra = @()) {
            $proj = New-DeploySandbox (Join-Path $TestDrive $Mode)
            Invoke-DeployProd -Proj $proj -ShimBin $bin `
                -Arguments (@("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") + $Extra) `
                -EnvOverrides @{ SHIM_LOG = (Join-Path $TestDrive "$Mode.log"); SSH_MODE = $Mode }
        }

        $script:rBusy = Invoke-WithVerdict "busy_deploy"
        $script:rInterrupted = Invoke-WithVerdict "interrupted_deploy"
        # Budget 0: the first poll loses the connection and the watching window
        # is already spent, so the loop reaches `Unknown` without sleeping.
        $script:rUnknown = Invoke-WithVerdict "drop_poll" @("-DeployBudgetSeconds", "0", "-DeployPollSeconds", "1")
    }

    It "a refused deployment is not a failed one (Busy)" {
        $rBusy.Output | Should -Not -Match "Echec du deploiement"
        $rBusy.Output | Should -Match "(?i)deja en cours"
        $rBusy.Output | Should -Match "(?i)n'a PAS eu lieu"
        $rBusy.ExitCode | Should -Not -Be 0
    }

    It "an interrupted deployment is an absence of verdict, and says so" {
        $rInterrupted.Output | Should -Not -Match "Echec du deploiement"
        $rInterrupted.Output | Should -Match "ADR-250"
        $rInterrupted.Output | Should -Match "(?i)inconnu"
        $rInterrupted.Output | Should -Match "(?i)NE PAS relancer"
    }

    It "an exhausted watching budget says the work is still RUNNING" {
        $rUnknown.Output | Should -Not -Match "Echec du deploiement"
        $rUnknown.Output | Should -Match "(?i)budget de scrutation"
        $rUnknown.Output | Should -Match "(?i)tourne ENCORE"
        # The prudence must be adjustable, or an operator learns to read a
        # cautious verdict as a breakage.
        $rUnknown.Output | Should -Match "DeployBudgetSeconds"
    }

    It "a poll that cannot connect is RETRIED, never turned into a verdict" {
        # The launch landed; only the polls lost contact. Announcing a lost
        # contact here would re-import the very deduction the ADR removes.
        $rUnknown.Output | Should -Not -Match "(?i)contact perdu"
    }

    It "scrubs the production secret on all three paths (SEC-040)" {
        foreach ($mode in @("busy_deploy", "interrupted_deploy", "drop_poll")) {
            (Join-Path $TestDrive "$mode/proj/PROD/.env") | Should -Not -Exist
        }
    }
}

# ============================================================================
# The decrypted production secret must not outlive the run (SEC-040).
#
# `PROD/.env` is the production environment file IN CLEAR: step 4 renames the
# decrypted `.env.prod` into it, and step 10 removes the whole bundle -- but
# step 10 only runs on the happy path. The driver has 14 early exits (11 `exit`
# + 3 `throw`) and no top-level `finally`, so every failure left a plaintext
# copy of every production credential on the developer's machine.
#
# This is not hypothetical: `task deploy:prod` ends with a reset SSH session on
# a SUCCESSFUL deployment (documented in the lia-deploy-prod skill: "the exit
# code lies"), so the driver takes a failure path -- and leaks -- on runs that
# actually worked. Measured 2026-07-28: a 434 MB PROD directory survived a
# deployment that had in fact succeeded.
#
# The scrub must be surgical, not a glob: `provenance.env` sits in the same
# directory, is NOT a secret, and four tests above read it. The bundle stays
# inspectable on purpose -- a failed deploy is something an operator debugs.
# ============================================================================
Describe "deploy-prod.ps1 scrubs the decrypted secret from PROD on failure paths" {
    BeforeAll {
        $proj = New-DeploySandbox $TestDrive
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-scrub-deploy.log"
        # fail_deploy: everything succeeds until `./deploy.sh`, which exits 5.
        # The secret is already in place by then (step 4 ran at step 4).
        $script:rFail = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "fail_deploy" }
        $script:prodFail = Join-Path $proj "PROD"
    }

    It "took a failure path (guard: the rest of this block would be vacuous)" {
        $rFail.ExitCode | Should -Not -Be 0
    }

    It "left NO decrypted .env behind" {
        # Garde anti-vacuite : l'absence seule ne prouve rien -- a la premiere
        # passe ce test etait VERT parce qu'une erreur de factorisation
        # supprimait `.env.prod` avant que l'etape 4 puisse le renommer, si
        # bien que `.env` n'avait jamais existe. Le message de nettoyage doit
        # donc nommer `.env` : il a bien ete cree, puis retire.
        $rFail.Output | Should -Match "SEC-040.*\.env"
        (Join-Path $prodFail ".env") | Should -Not -Exist
    }

    It "left no other secret-bearing artifact behind" {
        (Join-Path $prodFail ".env.prod") | Should -Not -Exist
        (Join-Path $prodFail "keys") | Should -Not -Exist
        (Join-Path $prodFail ".env.prod.encrypted") | Should -Not -Exist
        (Join-Path $prodFail ".sops.yaml") | Should -Not -Exist
    }

    It "kept the bundle inspectable (a failed deploy is something one debugs)" {
        (Join-Path $prodFail "deploy.sh") | Should -Exist
        (Join-Path $prodFail "provenance.env") | Should -Exist
        (Join-Path $prodFail "apps/api/src/main.py") | Should -Exist
    }

    It "says what it scrubbed, so the operator is not left guessing" {
        # Matched on the SEC-040 marker, not on the word "secret": the driver
        # already prints "Fichier de secrets du demonstrateur" at step 8, so a
        # looser pattern passed BEFORE this feature existed -- a green test
        # proving nothing. Falsified: this assertion failed on the red run only
        # after the marker was made specific.
        $rFail.Output | Should -Match "SEC-040"
    }
}

Describe "deploy-prod.ps1 scrubs the secret when a retried operation gives up (throw path)" {
    BeforeAll {
        $proj = New-DeploySandbox $TestDrive
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-scrub-throw.log"
        # always_fail makes Invoke-WithRetry exhaust its attempts and THROW.
        # `throw` and `exit` are different termination paths; PowerShell runs
        # `finally` for both (verified on powershell 5.1 and pwsh 7), and this
        # test is what keeps that true.
        $script:rThrow = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "always_fail" }
        $script:prodThrow = Join-Path $proj "PROD"
    }

    It "terminated abnormally (guard)" {
        $rThrow.ExitCode | Should -Not -Be 0
    }

    It "left NO decrypted .env behind" {
        (Join-Path $prodThrow ".env") | Should -Not -Exist
    }
}

Describe "deploy-prod.ps1 retry behavior" {
    BeforeAll {
        $bin = New-ShimSet $TestDrive
    }

    It "retries a transient ssh failure and succeeds on the 3rd attempt" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "retry-ok")
        $log = Join-Path $TestDrive "shim-retry.log"
        $counter = Join-Path $TestDrive "retry-counter.txt"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "3") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "fail_twice"; RETRY_COUNTER = $counter }
        $r.ExitCode | Should -Be 0
        $r.Output | Should -Match "Tentative 3/3"
    }

    It "gives up after MaxRetries and exits non-zero" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "retry-fail")
        $log = Join-Path $TestDrive "shim-retry-fail.log"
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "2") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "always_fail" }
        $r.ExitCode | Should -Not -Be 0
        $r.Output | Should -Match "echoue apres 2 tentatives"
    }
}

# ============================================================================
# Encrypt path — crash-safe: the developer's secrets file is never mutated
# ============================================================================
Describe "deploy-prod.ps1 SOPS encryption (shimmed)" {
    It "encrypts via a temp copy and leaves the source .env.prod byte-identical" {
        $proj = New-DeploySandbox (Join-Path $TestDrive "encrypt")
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-encrypt.log"
        $envProd = Join-Path $proj ".env.prod"
        $before = Get-Content $envProd -Raw
        $r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-RetryDelaySeconds", "0") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "ok" }
        $r.ExitCode | Should -Be 0
        # .env.prod is copied into PROD then renamed — but the SOURCE remains.
        (Get-Content $envProd -Raw) | Should -Be $before
        (Join-Path $proj ".env.prod.encrypted") | Should -Exist
        (Get-Content (Join-Path $proj ".env.prod.encrypted") -Raw) | Should -Match "encrypted_by_shim"
        (Join-Path $proj ".env.prod.sops.tmp") | Should -Not -Exist
    }
}

# ============================================================================
# Windows PowerShell 5.1 compatibility (static) — `task deploy:prod` invokes
# the driver through powershell.exe 5.1, while THIS suite runs under pwsh 7+.
# PS6+-only constructs therefore pass every hermetic test here yet crash in
# real use (seen live: 3-positional-argument Join-Path — -AdditionalChildPath
# does not exist in 5.1 — broke step 8 of a prod deploy). Guard statically.
# ============================================================================
Describe "deploy hardens every secret it ships (SEC-013, static)" {
    It "hardens the Firebase service-account key" {
        # Found at 0775 in production on 2026-07-24 while .env was correctly 0600:
        # the hardening step listed .env and the Claude credentials but not this
        # file. It is a Google service-account PRIVATE KEY, bind-mounted into the
        # API container — so any process there, including a skill script, could
        # read it. The 0700 parent only protects it from other HOST users.
        $src = Get-Content (Join-Path $RepoDeployDir "deploy-prod.ps1") -Raw
        $src | Should -Match 'apps/api/config' `
            -Because "the Firebase key directory must be hardened like the other secrets"
        $src | Should -Match "chmod 600 \{\}|chmod 600 .*\.json" `
            -Because "the service-account key must end up owner-readable only"
    }
}

Describe "deploy scripts SSH host authenticity (SEC-014, static)" {
    It "never disables host key checking" {
        # `StrictHostKeyChecking=no` accepted ANY host key on every run. This
        # flow ships the sources and the production .env, then runs deploy.sh
        # remotely: a spoofed host (DNS/ARP) would receive the secrets and could
        # return arbitrary output. `accept-new` pins on first contact and fails
        # when the key changes.
        $scripts = Get-ChildItem $RepoDeployDir -Filter *.ps1 |
            Where-Object Name -notlike "*.Tests.ps1"
        foreach ($script in $scripts) {
            $src = Get-Content $script.FullName -Raw
            $src | Should -Not -Match 'StrictHostKeyChecking\s*=\s*no' `
                -Because "$($script.Name) must not disable SSH host authenticity"
        }
    }

    It "never throws the pinned host key away" {
        # `UserKnownHostsFile=/dev/null` discarded the pin after each run, so a
        # substituted host was undetectable even on the second deployment.
        $scripts = Get-ChildItem $RepoDeployDir -Filter *.ps1 |
            Where-Object Name -notlike "*.Tests.ps1"
        foreach ($script in $scripts) {
            $src = Get-Content $script.FullName -Raw
            $src | Should -Not -Match 'UserKnownHostsFile\s*=\s*/dev/null' `
                -Because "$($script.Name) must keep a persistent known_hosts"
        }
    }
}

Describe "deploy scripts remote command substitution (static)" {
    It "never sends a `$(...) that the LOCAL shell would expand first" {
        # `Invoke-WithRetry` runs its command string through `cmd /c` on Windows
        # and `sh -c` on Linux/macOS. Only the second expands `$(...)`, so a
        # command substitution intended for the REMOTE shell is resolved locally
        # on a Unix host — silently, and only there.
        #
        # Both known cases were real: `chown -R $(whoami):$(whoami)` became
        # `chown -R runner:runner` in CI (the GitHub runner's account, applied to
        # the production server), and `echo PERMS_ENV=$(stat -c '%a' ...)` became
        # `PERMS_ENV=missing`, which made the SEC-013 hardening check fail every
        # deployment from a Unix host while passing from Windows.
        #
        # The fix is never an escape — no single string escapes correctly for
        # both shells. Interpolate the value in PowerShell when it is known
        # (`$SshUser`), or restructure so no substitution is needed at all
        # (`printf 'K='; cmd` instead of `echo K=$(cmd)`).
        # Matched on the BACKTICK-escaped form only. `$(...)` unescaped is a
        # PowerShell sub-expression, evaluated before the string ever leaves the
        # process and therefore harmless; ``$(...)`` is a dollar deliberately
        # protected FROM PowerShell, i.e. one meant for a shell — exactly the
        # construct that behaves differently on the two platforms. Comment lines
        # are skipped so this rationale can name the pattern it forbids.
        $scripts = Get-ChildItem $RepoDeployDir -Filter *.ps1 |
            Where-Object Name -notlike "*.Tests.ps1"
        foreach ($script in $scripts) {
            $offending = Get-Content $script.FullName |
                Where-Object { $_ -notmatch '^\s*#' } |
                Where-Object { $_ -match '`\$\(' }
            $offending | Should -BeNullOrEmpty `
                -Because ("$($script.Name) must not embed a shell command substitution: " +
                          "cmd /c leaves it literal, sh -c expands it locally")
        }
    }
}

Describe "deploy scripts Windows PowerShell 5.1 compatibility (static)" {
    It "uses no 3-positional-argument Join-Path (PS6+-only -AdditionalChildPath)" {
        $scripts = Get-ChildItem $RepoDeployDir -Filter *.ps1 |
            Where-Object Name -notlike "*.Tests.ps1"
        foreach ($script in $scripts) {
            $src = Get-Content $script.FullName -Raw
            # Two whitespace-separated quoted literals after Join-Path on one
            # line = a third positional argument. [ \t]+ (not \s+) so the gap
            # between the literals cannot silently span a line break on -Raw.
            $src | Should -Not -Match 'Join-Path\s+[^\r\n]*"[^"]*"[ \t]+"[^"]*"' `
                -Because "$($script.Name) must run under Windows PowerShell 5.1 (task deploy:prod)"
        }
    }
}

# ============================================================================
# Wiring: the GENERATED deploy.sh executed under bash with docker/curl shims —
# green readiness, red readiness with rollback, and unrecoverable failure.
# This is the "one system" proof: prepare-prod's heredoc + shipped gate lib.
# ============================================================================
# NOTE: no "<->" in the Describe name — Pester 6 fails parsing such names
# ("The term '$-' is not recognized").
Describe "generated deploy.sh Grafana public directory permissions (bash)" {
    BeforeAll {
        if (-not $script:BashExe -or -not (Get-Command $script:BashExe -ErrorAction SilentlyContinue)) {
            Set-ItResult -Skipped -Because "no usable bash on this machine"
        }

        function Invoke-GrafanaPermissionDeploy {
            param([switch]$NoProvider, [switch]$FailChmod, [string]$SymlinkPath)
            $lab = Join-Path $TestDrive ([guid]::NewGuid().ToString("N"))
            $proj = New-DeploySandbox $lab
            if (-not $NoProvider) {
                $grafana = Join-Path $proj "infrastructure/observability/grafana"
                New-Item -ItemType Directory (Join-Path $grafana "dashboards") -Force | Out-Null
                New-Item -ItemType Directory (Join-Path $grafana "provisioning/dashboards") -Force | Out-Null
                Set-Content (Join-Path $grafana "dashboards/04-http-api.json") '{"uid":"04-http-api"}'
                Set-Content (Join-Path $grafana "provisioning/dashboards/dashboards.yml") "apiVersion: 1"
            }
            Push-Location $proj
            try {
                & pwsh -NoProfile -File (Join-Path $proj "scripts/deploy/prepare-prod.ps1") -Clean | Out-Null
                $LASTEXITCODE | Should -Be 0
            } finally {
                Pop-Location
            }
            $prod = Join-Path $proj "PROD"
            Move-Item (Join-Path $prod ".env.prod") (Join-Path $prod ".env")
            $bin = New-BashShimSet $lab
            # Audit the real chmod boundary; only its failure branch is faked.
            # Git Bash on NTFS cannot represent mode0700, so Linux additionally
            # checks real modes below instead of claiming Windows proved them.
            $chmod = @'
#!/bin/sh
echo "chmod $*" >> "$SHIM_LOG"
if [ "$FAIL_PUBLIC_CHMOD" = 1 ] && [ "$1" = 755 ]; then exit 55; fi
exec /usr/bin/chmod "$@"
'@
            [IO.File]::WriteAllText((Join-Path $bin "chmod"), ($chmod -replace "`r`n", "`n"), (New-Object Text.UTF8Encoding($false)))
            $prodBash = ConvertTo-BashPath $prod
            $binBash = ConvertTo-BashPath $bin
            $log = Join-Path $lab "permissions.log"
            $logBash = ConvertTo-BashPath $log
            $publicDirs = @("dashboards", "provisioning", "provisioning/dashboards")
            $initial = "cd '$prodBash' && /usr/bin/chmod +x '$binBash'/* && /usr/bin/chmod 600 .env && /usr/bin/chmod 700 . apps/api/config"
            if (-not $NoProvider) {
                foreach ($dir in $publicDirs) { $initial += " && /usr/bin/chmod 700 infrastructure/observability/grafana/$dir" }
            }
            & $script:BashExe -c $initial
            $LASTEXITCODE | Should -Be 0
            if ($SymlinkPath) {
                $unsafe = [IO.Path]::GetFullPath((Join-Path $prod $SymlinkPath))
                $unsafe.StartsWith($prod + [IO.Path]::DirectorySeparatorChar) | Should -BeTrue
                $target = Join-Path $prod "private-target"
                Move-Item -LiteralPath $unsafe -Destination $target
                if ($IsWindows) {
                    New-Item -ItemType Junction -Path $unsafe -Target $target | Out-Null
                } else {
                    & $script:BashExe -c "ln -s '$target' '$unsafe'"
                    $LASTEXITCODE | Should -Be 0
                }
            }
            $fail = if ($FailChmod) { "1" } else { "0" }
            $command = "cd '$prodBash' && export PATH='$binBash':`$PATH SHIM_LOG='$logBash' FAIL_PUBLIC_CHMOD=$fail " +
                "READY_RETRIES=1 READY_SLEEP=0 CURL_MODE=green HAS_ROLLBACK=1 && bash ./deploy.sh"
            $output = & $script:BashExe -c $command 2>&1 | Out-String
            $exitCode = $LASTEXITCODE
            $modes = & $script:BashExe -c "cd '$prodBash' && stat -c '%a' .env . apps/api/config" | Out-String
            @{
                ExitCode = $exitCode
                Output = $output
                ShimLog = if (Test-Path $log) { Get-Content $log -Raw } else { "" }
                SecretModes = $modes.Trim()
                PublicModes = if (-not $NoProvider -and -not $SymlinkPath) {
                    (& $script:BashExe -c "cd '$prodBash' && stat -c '%a' infrastructure/observability/grafana/dashboards infrastructure/observability/grafana/provisioning infrastructure/observability/grafana/provisioning/dashboards" | Out-String).Trim()
                } else { "" }
            }
        }
    }

    It "normalizes only the three public directories before Compose and preserves secret modes" {
        $r = Invoke-GrafanaPermissionDeploy
        $r.ExitCode | Should -Be 0
        # The backup hook is made executable too (run-parts skips it otherwise); the public
        # normalisation is the three Grafana directories, and nothing else of Grafana.
        $r.ShimLog | Should -Match '(?m)^chmod 755 infrastructure/observability/backup/90-lia-backup-metrics\r?$'
        $calls = @($r.ShimLog -split "`r?`n" | Where-Object { $_ -match '^chmod 755 infrastructure/observability/grafana' })
        $calls | Should -HaveCount 3
        $calls | Should -Contain "chmod 755 infrastructure/observability/grafana/dashboards"
        $calls | Should -Contain "chmod 755 infrastructure/observability/grafana/provisioning"
        $calls | Should -Contain "chmod 755 infrastructure/observability/grafana/provisioning/dashboards"
        $r.ShimLog | Should -Not -Match 'chmod -R'
        $r.ShimLog.IndexOf($calls[-1]) | Should -BeLessThan $r.ShimLog.IndexOf("docker compose")
        if (-not $IsWindows) {
            $r.PublicModes -replace "`r", "" | Should -Be "755`n755`n755"
            $r.SecretModes -replace "`r", "" | Should -Be "600`n700`n700"
        }
    }

    It "keeps minimal deployments without the Grafana provider working" {
        $r = Invoke-GrafanaPermissionDeploy -NoProvider
        $r.ExitCode | Should -Be 0
        $r.ShimLog | Should -Not -Match '(?m)^chmod 755 infrastructure/observability/grafana'
    }

    It "refuses to reach Compose when a public chmod fails" {
        $r = Invoke-GrafanaPermissionDeploy -FailChmod
        $r.ExitCode | Should -Not -Be 0
        $r.ShimLog | Should -Not -Match 'docker compose'
    }

    It "rejects a substituted <Unsafe> directory before any public chmod" -ForEach @(
        @{ Unsafe = "infrastructure/observability/grafana/dashboards" },
        @{ Unsafe = "infrastructure/observability/grafana" }
    ) {
        $r = Invoke-GrafanaPermissionDeploy -SymlinkPath $Unsafe
        $r.ExitCode | Should -Not -Be 0
        $r.ShimLog | Should -Not -Match 'chmod 755 infrastructure/observability/grafana|docker compose'
    }
}

Describe "generated deploy.sh to readiness-gate wiring (bash)" {
    BeforeAll {
        if (-not $script:BashExe -or -not (Get-Command $script:BashExe -ErrorAction SilentlyContinue)) {
            Set-ItResult -Skipped -Because "no usable bash on this machine"
        }
        $proj = New-DeploySandbox $TestDrive
        $bashBin = New-BashShimSet $TestDrive
        # Build the bundle directly (prepare-prod) — the driver tests above
        # already prove the driver invokes it.
        Push-Location $proj
        try {
            & pwsh -NoProfile -File (Join-Path $proj "scripts/deploy/prepare-prod.ps1") -Clean | Out-Null
        } finally {
            Pop-Location
        }
        $script:prod = Join-Path $proj "PROD"
        # The driver normally renames .env.prod -> .env (step 4); do it here.
        if (Test-Path (Join-Path $prod ".env.prod")) {
            Move-Item (Join-Path $prod ".env.prod") (Join-Path $prod ".env") -Force
        }
        $script:sha = Get-SandboxSha $proj
        $script:prodPosix = ConvertTo-BashPath $prod
        $script:binPosix = ConvertTo-BashPath $bashBin
        & $script:BashExe -c "chmod +x '$binPosix'/* '$prodPosix/deploy.sh' 2>/dev/null || true"
    }

    # Runs PROD/deploy.sh hermetically; returns @{ ExitCode; Output; ShimLog }.
    # (Defined here, not in the top BeforeAll, because it captures $prodPosix.)
    BeforeEach {
        $script:runDeploySh = {
            param([string]$Mode, [string]$HasRollback, [string]$LogName, [string]$CarryCase = "empty")
            $log = Join-Path $TestDrive $LogName
            $logPosix = ConvertTo-BashPath $log
            $counter = ConvertTo-BashPath (Join-Path $TestDrive "$LogName.curlcount")
            $lab = Join-Path $TestDrive "$LogName.carry"
            New-Item -ItemType Directory -Path $lab -Force | Out-Null
            $labPosix = ConvertTo-BashPath $lab
            $cmd = "cd '$prodPosix' && export PATH='$binPosix':`$PATH SHIM_LOG='$logPosix' " +
            "READY_RETRIES=1 READY_SLEEP=0 CURL_MODE=$Mode CURL_FAILS=2 CURL_COUNTER='$counter' " +
            "HAS_ROLLBACK=$HasRollback CARRY_CASE=$CarryCase CARRY_LAB='$labPosix' CARRY_DIR='$labPosix/archives' && bash ./deploy.sh"
            $out = & $script:BashExe -c $cmd 2>&1 | Out-String
            @{
                ExitCode = $LASTEXITCODE
                Output   = $out
                ShimLog  = if (Test-Path $log) { Get-Content $log -Raw } else { "" }
                CarryLab = $lab
            }
        }
    }

    It "green readiness: exit 0, manifest carries the provenance identity" {
        $r = & $runDeploySh "green" "1" "wiring-green.log"
        $r.ExitCode | Should -Be 0
        $r.Output | Should -Match "API prete"
        $r.ShimLog | Should -Match "docker compose -f docker-compose.prod.yml -f docker-compose.skill-sandbox.yml -f docker-compose.devops.yml build"
        $r.ShimLog | Should -Match "up -d --force-recreate --wait postgres prometheus loki api web"
        $iOthers = $r.ShimLog.IndexOf("up -d --force-recreate --wait postgres prometheus loki api web")
        $iCollector = $r.ShimLog.IndexOf("up -d --force-recreate --no-deps --wait promtail tempo")
        $iCollector | Should -BeGreaterThan $iOthers
        # ADR-395: the NEW image was asked for its durable roots, under the live
        # project, and with no API container in place nothing was carried.
        $r.ShimLog | Should -Match ([regex]::Escape("python -m scripts.storage_roots"))
        $r.Output | Should -Match "rien a transferer"
        $manifest = Get-Content (Join-Path $prod "release-manifest.json") -Raw
        $manifest | Should -Match """git_commit_sha"": ""$sha"""
        $manifest | Should -Match '"app_version": "9.9.9-test"'
        $manifest | Should -Match '"status": "deployed"'
        # rollback never triggered on the green path
        $r.ShimLog | Should -Not -Match "docker tag lia-api:__rollback"
    }

    It "red readiness: automatic rollback to the previous image, exit 1" {
        Remove-Item (Join-Path $prod "release-manifest.json") -ErrorAction SilentlyContinue
        $r = & $runDeploySh "red_then_green" "1" "wiring-red.log"
        $r.ExitCode | Should -Be 1
        $r.Output | Should -Match "Rollback reussi"
        $r.ShimLog | Should -Match "docker tag lia-api:__rollback lia-api:local"
        (Join-Path $prod "release-manifest.json") | Should -Not -Exist
    }

    It "red readiness + no rollback point: critical failure, exit 1" {
        Remove-Item (Join-Path $prod "release-manifest.json") -ErrorAction SilentlyContinue
        $r = & $runDeploySh "red" "0" "wiring-critical.log"
        $r.ExitCode | Should -Be 1
        $r.Output | Should -Match "ERREUR CRITIQUE"
        (Join-Path $prod "release-manifest.json") | Should -Not -Exist
    }

    It "restores the final shutdown write before admitting the new API" {
        $r = & $runDeploySh "green" "1" "wiring-carry.log" "files"
        $r.ExitCode | Should -Be 0
        Get-Content (Join-Path $r.CarryLab "target/rag_uploads/final.txt") -Raw | Should -Be "last shutdown write"
        $r.ShimLog | Should -Match "stop api"
        $r.ShimLog | Should -Match "up -d --force-recreate --wait"
        (Join-Path $r.CarryLab "archives/carried.tsv") | Should -Not -Exist
    }

    It "keeps the API stopped and the archives available when restoration fails" {
        $r = & $runDeploySh "green" "1" "wiring-carry-failure.log" "fail_restore"
        $r.ExitCode | Should -Be 1
        Get-Content (Join-Path $r.CarryLab "state") | Should -Be stopped
        $r.ShimLog | Should -Not -Match "up -d"
        (Join-Path $r.CarryLab "archives/carried.tsv") | Should -Exist
        (Join-Path $r.CarryLab "archives/root-1.tar") | Should -Exist
    }

    It "refuses a missing storage migration library before replacing the API" {
        $library = Join-Path $prod "deploy_volume_carry.sh"
        $saved = [IO.File]::ReadAllBytes($library)
        try {
            Remove-Item -LiteralPath $library
            $r = & $runDeploySh "green" "1" "wiring-missing-carry.log"
        } finally {
            [IO.File]::WriteAllBytes($library, $saved)
        }
        $r.ExitCode | Should -Be 1
        $r.Output | Should -Match "deploy_volume_carry.sh"
        $r.ShimLog | Should -Not -Match "up -d|stop api|devops.yml build"
    }
}

# ============================================================================
# A2 — the live directory must survive the build
#
# Bind mounts resolve to an INODE at container creation. `rm -rf ~/lia/*`
# therefore breaks every directory mount of the CONTAINERS THAT ARE STILL
# SERVING, for the whole duration of the remote build (~10 min): the running
# API loses /app/config (Firebase credentials), /app/docs/knowledge (system RAG)
# and /app/data/skills/system. Observed live on 2026-08-05, mid-deployment:
#
#   docker exec lia-api-prod ls /app/config        -> empty
#   docker exec lia-api-prod ls /app/docs/knowledge -> empty
#
# while the host directories were fully populated. They came back only at
# `up --force-recreate`. This is the mechanism behind the recurring
# `firebase_init_failed` and `system_rag_startup_error` entries.
#
# The fix stages into a SEPARATE directory and swaps with `mv`: a rename keeps
# the inode alive, so the running containers hold valid mounts until they are
# recreated on purpose.
# ============================================================================
Describe "deploy-prod.ps1 keeps the live directory intact during the build (A2)" {
    BeforeAll {
        $proj = New-DeploySandbox (Join-Path $TestDrive "atomic")
        $bin = New-ShimSet $TestDrive
        $log = Join-Path $TestDrive "shim-atomic.log"
        $script:r = Invoke-DeployProd -Proj $proj -ShimBin $bin `
            -Arguments @("-SkipEncrypt", "-RetryDelaySeconds", "0", "-MaxRetries", "1") `
            -EnvOverrides @{ SHIM_LOG = $log; SSH_MODE = "fail_deploy" }
        $script:prod = Join-Path $proj "PROD"
        $script:shimLog = if (Test-Path $log) { Get-Content $log -Raw } else { "" }
        $script:deploySh = Get-Content (Join-Path $script:prod "deploy.sh") -Raw
    }

    It "never wipes the live directory" {
        # The wipe is legitimate, but only against the staging directory that no
        # container mounts.
        $shimLog | Should -Not -Match ([regex]::Escape("rm -rf ~/lia/*"))
        $shimLog | Should -Not -Match ([regex]::Escape("rm -rf ~/lia/.[!.]*"))
    }

    It "wipes and fills a staging directory instead" {
        $shimLog | Should -Match ([regex]::Escape("rm -rf ~/lia.staging"))
        $shimLog | Should -Match ([regex]::Escape("lia.staging"))
    }

    It "runs the remote deploy from the staging directory" {
        # ADR-250: the command now travels base64-encoded inside the detached
        # launch payload, so the staging path is asserted where it is actually
        # written -- decoded -- rather than on a shim line that no longer
        # carries it.
        (Get-LaunchPayload $shimLog) |
            Should -Match ([regex]::Escape("cd ~/lia.staging && chmod +x deploy.sh && ./deploy.sh"))
    }

    It "stages the demonstrator secrets BEFORE the swap consumes the directory" {
        # `deploy.sh` RENAMES the staging directory into the live one. A file
        # copied into the staging path afterwards lands nowhere: scp fails, the
        # warning scrolls past, and `task demo:prod:up` then refuses on an
        # absent file. Measured 2026-08-07 — a green deployment left ~/lia
        # without .env.demo-instance.prod.
        # The SCP specifically. Matching the file name alone measured the
        # hardening step's `chmod`, which names it too and always precedes the
        # deploy — so the assertion held whatever the order, and proved nothing
        # (caught by re-injecting the defect, 2026-08-07).
        $push = [regex]::Match($shimLog, "(?m)^scp .*\.env\.demo-instance\.prod")
        # ADR-250: the swap is now triggered by the detached launch, whose
        # plain-text marker is what the shim log carries.
        $swap = $shimLog.IndexOf("lia-deploy-launch")

        $push.Success | Should -BeTrue -Because "the pipeline must push the demonstrator secrets itself"
        $swap | Should -BeGreaterThan -1
        $push.Index | Should -BeLessThan $swap -Because "the swap consumes the staging directory the push targets"
    }

    It "swaps by renaming, never by deleting the live directory" {
        # `mv` preserves the inode of the directory being replaced, which is what
        # keeps the still-running containers' mounts valid. The paths are DERIVED
        # from the working directory rather than hard-coded, so the swap follows
        # a custom -RemoteDir automatically; the assertions match that derivation.
        $deploySh | Should -Match ([regex]::Escape('LIVE_DIR="${STAGING_DIR%.staging}"'))
        $deploySh | Should -Match ([regex]::Escape('mv "$STAGING_DIR" "$LIVE_DIR"'))
        $deploySh | Should -Not -Match "rm -rf .*LIVE_DIR"
    }

    It "runs unchanged outside the pipeline (manual relaunch)" {
        # A manual `./deploy.sh` from the live directory has nothing to swap.
        # Failing there would deny the operator the simplest restart, at the
        # worst possible moment.
        $deploySh | Should -Match ([regex]::Escape('aucune bascule'))
    }

    It "swaps AFTER the build and BEFORE the services are recreated" {
        $iBuild = $deploySh.IndexOf("docker compose -f docker-compose.prod.yml -f docker-compose.skill-sandbox.yml -f docker-compose.devops.yml build")
        $iSwap = $deploySh.IndexOf("SWAP_MARKER")
        $iUp = $deploySh.IndexOf("recreate_services_collectors_last --wait")
        $iBuild | Should -BeGreaterThan 0
        $iSwap | Should -BeGreaterThan $iBuild
        $iUp | Should -BeGreaterThan $iSwap
    }

    It "validates the settings in the NEW image, after the build and before the swap" {
        # 2026-11-09: a value above its bound in .env looped the API for 53
        # minutes. The image and the environment are both known once the build
        # is done; refusing HERE leaves the running version untouched.
        $iBuild = $deploySh.IndexOf("docker build -t lia-skill-sandbox:local")
        $iCheck = $deploySh.IndexOf("python -m scripts.validate_settings")
        $iSwap = $deploySh.IndexOf("SWAP_MARKER")
        $iBuild | Should -BeGreaterThan 0
        $iCheck | Should -BeGreaterThan $iBuild
        $iSwap | Should -BeGreaterThan $iCheck
    }

    It "runs that check as the service would start, touching nothing that serves" {
        $line = ($deploySh -split "`n" | Where-Object { $_ -match 'scripts\.validate_settings' -and $_ -match 'docker compose' })
        @($line).Count | Should -Be 1
        # The same three compose files as the start, so the environment and the
        # mounts are the service's own; the LIVE project, so no network or
        # volume is created under the staging directory's name.
        $line | Should -Match ([regex]::Escape('-p "$LIVE_PROJECT"'))
        $line | Should -Match ([regex]::Escape('-f docker-compose.prod.yml -f docker-compose.skill-sandbox.yml -f docker-compose.devops.yml'))
        $line | Should -Match ([regex]::Escape('run --rm --no-deps -T --entrypoint ""'))
        # A child that reads stdin would eat the rest of a script fed by a pipe.
        $line | Should -Match ([regex]::Escape('</dev/null'))
        $deploySh | Should -Match ([regex]::Escape('LIVE_PROJECT=$(basename "${PWD%.staging}"'))
    }

    It "refuses the deployment when the check fails, and says nothing was changed" {
        $deploySh | Should -Match ([regex]::Escape('ERREUR: les reglages sont refuses par la nouvelle image'))
        $deploySh | Should -Match ([regex]::Escape('rien n a ete bascule'))
        # From the check to the switch, however long: the refusal exits there.
        $iCheck = $deploySh.IndexOf("python -m scripts.validate_settings")
        $iSwap = $deploySh.IndexOf("SWAP_MARKER")
        $iSwap | Should -BeGreaterThan $iCheck
        $block = $deploySh.Substring($iCheck, $iSwap - $iCheck)
        $block.IndexOf("exit 1") | Should -BeGreaterThan 0
    }

    It "warns when the dumps sit inside the tree the deploy replaces" {
        # The operator's .env overrides the compose default, so shipping a safe
        # default is not enough — the deployment itself has to say it.
        $deploySh | Should -Match ([regex]::Escape('est DANS le repertoire deploye'))
        $deploySh | Should -Match ([regex]::Escape('../lia-data/postgres-backups'))
    }

    It "keeps the previous directory for rollback, with retention" {
        $deploySh | Should -Match ([regex]::Escape('PREV_DIR="${LIVE_DIR}.prev.'))
        # Unbounded generations would silently fill the SD card of the Pi.
        $deploySh | Should -Match ([regex]::Escape('tail -n +3'))
    }
}
