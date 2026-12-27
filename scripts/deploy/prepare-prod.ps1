# ============================================================================
# Script de préparation des livrables de production
# Usage: .\scripts\prepare-prod.ps1
# ============================================================================

param(
    [string]$OutputDir = ".\PROD",
    [switch]$Clean = $false
)

$ErrorActionPreference = "Stop"

# Déterminer le répertoire source (racine du projet)
# Script est dans scripts/deploy/, donc on remonte de 2 niveaux
if ($PSScriptRoot) {
    $SourceDir = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
} else {
    $SourceDir = Get-Location
}

# The Firebase service account the production API will read, relative to
# apps/api -- or $null when the bundle has nothing to carry: push switched off
# (FCM_ENABLED false), or a credential the host mounts outside /app. Same
# defaults as core/config/notifications.py: push on,
# config/firebase-service-account.json. The API resolves the path from /app,
# which is apps/api in the bundle.
function Get-PushCredentialPath([string]$EnvFile) {
    $values = @{}
    if (Test-Path -LiteralPath $EnvFile) {
        foreach ($line in Get-Content -LiteralPath $EnvFile) {
            if ($line -match '^\s*(FCM_ENABLED|FIREBASE_CREDENTIALS_PATH)\s*=\s*([^#\s]*)') {
                $values[$Matches[1]] = $Matches[2].Trim([char[]]@('"', "'"))
            }
        }
    }
    # The six spellings pydantic reads as a false boolean, case-insensitive.
    if ($values['FCM_ENABLED'] -match '^(0|off|f|false|n|no)$') { return $null }
    $path = 'config/firebase-service-account.json'
    if ($values['FIREBASE_CREDENTIALS_PATH']) { $path = $values['FIREBASE_CREDENTIALS_PATH'] }
    $path = $path -replace '^/app/', '' -replace '^\./', ''
    if ($path.StartsWith('/')) { return $null }
    return $path
}

# A script is known by its CONTENT (a `#!` first line), never by its name;
# only the first two bytes are read.
function Test-IsScript([string]$Path) {
    $stream = [System.IO.File]::OpenRead($Path)
    try {
        $head = New-Object byte[] 2
        $read = $stream.Read($head, 0, 2)
        return ($read -eq 2 -and $head[0] -eq 0x23 -and $head[1] -eq 0x21)
    } finally {
        $stream.Dispose()
    }
}

# git's own list of the source tree's files (`ls-files -z ...`), read as git
# writes it: NUL-separated UTF-8, never through the console's code page, which
# PowerShell applies to a native command's output (a name with an accent does
# not survive it under Windows PowerShell 5.1). A git that cannot answer stops
# the preparation: an empty view would be a bundle without the web application.
function Get-GitPaths([string]$Repository, [string[]]$Arguments) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = "git"
    $info.Arguments = $Arguments -join " "
    $info.WorkingDirectory = $Repository
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
    try {
        $process = [System.Diagnostics.Process]::Start($info)
    } catch {
        throw "git introuvable ($($_.Exception.Message)) : prepare-prod.ps1 lit apps/web dans la vue de git."
    }
    $errors = $process.StandardError.ReadToEndAsync()
    $listing = $process.StandardOutput.ReadToEnd()
    $process.WaitForExit()
    if ($process.ExitCode -ne 0) {
        throw "git $($info.Arguments) a echoue (code $($process.ExitCode)) : $($errors.Result.Trim())"
    }
    return @($listing.Split([char]0) | Where-Object { $_ })
}

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  Preparation des livrables PRODUCTION" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# Nettoyer le répertoire de sortie si demandé
if ($Clean -and (Test-Path $OutputDir)) {
    Write-Host "[CLEAN] Suppression de $OutputDir..." -ForegroundColor Yellow
    Remove-Item -Recurse -Force $OutputDir
}

# Créer le répertoire de sortie
if (-not (Test-Path $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir | Out-Null
}
# Absolute, for the .NET calls: they resolve a relative path against the
# process's directory, which is not PowerShell's location.
# `.ProviderPath`, not `.Path`: a drive PowerShell names (`Name:\`) is no path to .NET.
$OutputRoot = (Resolve-Path -LiteralPath $OutputDir).ProviderPath

Write-Host "[INFO] Source: $SourceDir" -ForegroundColor Gray
Write-Host "[INFO] Destination: $OutputDir" -ForegroundColor Gray
Write-Host ""

# ============================================================================
# Fichiers racine
# ============================================================================
Write-Host "[1/9] Copie des fichiers racine..." -ForegroundColor Green

# Chemins racine embarques dans le dossier PROD, qui est le CONTEXTE de build
# de l'image web. La CI construit depuis le depot entier et ne voit donc jamais
# un oubli ici : seule cette liste decide de ce que `docker build` trouvera.
#
# `Required` = son absence casse le build. Un simple avertissement jaune est
# precisement ce qui a laisse passer `patches/` (ADR-157) : la preparation
# reussissait, et l'echec ne survenait que dix minutes plus tard, sur le Pi,
# dans `COPY patches ./patches`. La garde
# `apps/api/tests/unit/test_prepare_prod_build_context_guard.py` derive cette
# liste des instructions COPY du Dockerfile de production.
$rootPaths = @(
    @{ Path = ".npmrc";                  Required = $true;  Recurse = $false },
    @{ Path = "package.json";            Required = $true;  Recurse = $false },
    @{ Path = "pnpm-workspace.yaml";     Required = $true;  Recurse = $false },
    @{ Path = "pnpm-lock.yaml";          Required = $true;  Recurse = $false },
    # `pnpm.patchedDependencies` pointe dessus : sans ce repertoire,
    # `pnpm install --frozen-lockfile` echoue d'emblee.
    @{ Path = "patches";                 Required = $true;  Recurse = $true  },
    @{ Path = "docker-compose.prod.yml"; Required = $true;  Recurse = $false },
    @{ Path = "docker-compose.skill-sandbox.yml"; Required = $true;  Recurse = $false },
    @{ Path = "docker-compose.devops.yml"; Required = $true;  Recurse = $false },
    # The public demonstrator, SHIPPED but never started by a deployment:
    # putting an instance in front of the Internet is a decision
    # (task demo:prod:up), not a side effect. Required, because a host that
    # holds the env file and not the envelope is a host where `demo:prod:up`
    # fails with a message about a missing file rather than about a decision.
    @{ Path = "docker-compose.demo-instance.yml"; Required = $true; Recurse = $false },
    @{ Path = ".sops.yaml";              Required = $false; Recurse = $false }
)

$missingRequired = @()
foreach ($entry in $rootPaths) {
    $src = Join-Path $SourceDir $entry.Path
    if (Test-Path $src) {
        if ($entry.Recurse) {
            Copy-Item $src -Destination $OutputDir -Recurse -Force
        } else {
            Copy-Item $src -Destination $OutputDir
        }
        Write-Host "  + $($entry.Path)" -ForegroundColor DarkGray
    } elseif ($entry.Required) {
        $missingRequired += $entry.Path
        Write-Host "  X $($entry.Path) (REQUIS, introuvable)" -ForegroundColor Red
    } else {
        Write-Host "  ! $($entry.Path) (optionnel, non trouve)" -ForegroundColor Yellow
    }
}

if ($missingRequired.Count -gt 0) {
    throw "Chemins racine requis absents de la source : $($missingRequired -join ', '). " +
          "Le build Docker echouerait sur le Pi ; la preparation s'arrete ici."
}

# ============================================================================
# Apps API
# ============================================================================
Write-Host "[2/9] Copie de apps/api..." -ForegroundColor Green

$apiDir = Join-Path $OutputDir "apps\api"
New-Item -ItemType Directory -Path $apiDir -Force | Out-Null

# Fichiers API à copier
$apiFiles = @(
    "Dockerfile.prod",
    "docker-entrypoint.sh",
    "requirements.txt",
    "requirements.lock.txt",
    "alembic.ini",
    # The skill sandbox image (ADR-327 lot 2): built on the host beside the API.
    "Dockerfile.sandbox",
    "requirements-sandbox.lock.txt"
)

foreach ($file in $apiFiles) {
    $src = Join-Path $SourceDir "apps\api\$file"
    if (Test-Path $src) {
        Copy-Item $src -Destination $apiDir
        Write-Host "  + apps/api/$file" -ForegroundColor DarkGray
    }
}

# Copier le code source API (src/)
$apiSrcDir = Join-Path $SourceDir "apps\api\src"
if (Test-Path $apiSrcDir) {
    Copy-Item $apiSrcDir -Destination $apiDir -Recurse
    Write-Host "  + apps/api/src/" -ForegroundColor DarkGray
}

# Copier les catalogues gettext compiles (i18n backend, 6 langues).
# Sans eux, `core.i18n` renvoie le msgid brut pour chaque traduction, dans
# toutes les langues, en silence : le dev ne le voit jamais (il monte
# ./apps/api en entier), la prod l'a subi jusqu'au 2026-08-05.
# Exigence tenue par apps/api/tests/unit/test_prepare_prod_api_runtime_dirs_guard.py.
$localesDir = Join-Path $SourceDir "apps\api\locales"
if (Test-Path $localesDir) {
    Copy-Item $localesDir -Destination $apiDir -Recurse
    Write-Host "  + apps/api/locales/" -ForegroundColor DarkGray
} else {
    throw "apps/api/locales introuvable : l'i18n backend serait muette en production."
}

# Copier les migrations Alembic
$alembicDir = Join-Path $SourceDir "apps\api\alembic"
if (Test-Path $alembicDir) {
    Copy-Item $alembicDir -Destination $apiDir -Recurse
    Write-Host "  + apps/api/alembic/" -ForegroundColor DarkGray
}

# Copier les scripts operationnels (create_admin, create_grafana_reader — le
# runbook prod du role Grafana lecture seule s'execute DANS le conteneur api :
# sans cette copie, `python -m scripts.data.create_grafana_reader` echoue en
# ModuleNotFoundError sur le Pi, constate au deploiement v1.26.2).
$apiScriptsDir = Join-Path $SourceDir "apps\api\scripts"
if (Test-Path $apiScriptsDir) {
    Copy-Item $apiScriptsDir -Destination $apiDir -Recurse
    Write-Host "  + apps/api/scripts/" -ForegroundColor DarkGray
}

# Copier le répertoire config (Firebase service account, etc.)
# docker-compose.prod.yml mounts it into the API (./apps/api/config:/app/config:ro)
# and git ignores it. Built from a fresh worktree, the v1.47.4 bundle had none,
# and this script only said so in yellow: push died for every account for two
# days (2026-09-25 -> 27). When the production environment switches push on,
# the credential it names is a precondition of the bundle, like the gettext
# catalogues.
$configDir = Join-Path $SourceDir "apps\api\config"
if (Test-Path $configDir) {
    Copy-Item $configDir -Destination $apiDir -Recurse
    Write-Host "  + apps/api/config/" -ForegroundColor DarkGray
}
$pushCredential = Get-PushCredentialPath (Join-Path $SourceDir ".env.prod")
if ($pushCredential) {
    if (-not (Test-Path -LiteralPath (Join-Path $SourceDir "apps/api/$pushCredential"))) {
        throw ("apps/api/$pushCredential introuvable alors que le push est actif (FCM_ENABLED) : " +
            "l'API partirait sans notifications. Un worktree neuf ne porte pas ce fichier ignore " +
            "par git : copiez-le depuis l'arbre principal, ou mettez FCM_ENABLED=false.")
    }
    Write-Host "  + apps/api/$pushCredential (identifiant du push)" -ForegroundColor DarkGray
}

# ============================================================================
# Apps Web
# ============================================================================
Write-Host "[3/9] Copie de apps/web..." -ForegroundColor Green

# apps/web travels as git holds it, which is how CI builds it: every file git
# keeps as source, tracked or new, never one it ignores. Six deployments broke
# between 2026-10-01 and 2026-11-24 on a file the web image's build needed and
# the lists kept here had not caught up with: a script the build command runs
# (twice), a module a test under src/ imports (three times), a fixture's own
# dependency. CI builds from the whole repository and never saw one missing.
#
# public/ also carries what git ignores there: an operator places in it what
# the public repository must not hold and the site must serve (a search console
# verification page). Except what .dockerignore drops from the build context
# by its path: that never reaches the image, so it does not travel (the 661 MB
# of development media under public/landing-media-dev, which production served
# until 2026-11-24, the bundle carrying no .dockerignore). A pattern is left to
# Docker, which reads the same file on the host: this reading can ship more
# than the image keeps, never less.
$webDropped = @()
$webKept = @()
$contextFilter = Join-Path $SourceDir ".dockerignore"
if (Test-Path -LiteralPath $contextFilter) {
    $rules = @(Get-Content -LiteralPath $contextFilter -Encoding UTF8 | ForEach-Object { $_.Trim() } |
        Where-Object { $_ -and -not $_.StartsWith('#') })
    $webDropped = @($rules | ForEach-Object { $_.TrimStart('/').TrimEnd('/') } |
        Where-Object { $_.StartsWith('apps/web/', [StringComparison]::Ordinal) -and $_ -notmatch '[*?\[\]\\!]' })
    # A `!` rule puts back what an earlier one dropped: Docker lets the last match win.
    $webKept = @($rules | Where-Object { $_.StartsWith('!') } |
        ForEach-Object { $_.Substring(1).Trim().TrimStart('/').TrimEnd('/') })
}
$webListed = @(Get-GitPaths $SourceDir @("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "apps/web")) +
    @(Get-GitPaths $SourceDir @("ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", "apps/web/public"))
$webStaged = 0
$webManifestStaged = $false
foreach ($relative in $webListed) {
    $dropped = $false
    foreach ($droppedPath in $webDropped) {
        if ($relative -ceq $droppedPath -or $relative.StartsWith("$droppedPath/", [StringComparison]::Ordinal)) {
            $dropped = $true
            break
        }
    }
    # Matched loosely on purpose (`-like`, any case): a file kept here that Docker
    # drops costs a few bytes, one dropped here that Docker keeps breaks the build.
    foreach ($keptPath in $(if ($dropped) { $webKept } else { @() })) {
        if ($relative -like $keptPath -or $relative.StartsWith("$keptPath/", [StringComparison]::Ordinal)) {
            $dropped = $false
            break
        }
    }
    # .NET paths, never a cmdlet's: a route directory such as `[lng]` is a
    # wildcard to PowerShell.
    $source = [System.IO.Path]::Combine($SourceDir, $relative)
    if (-not $dropped -and [System.IO.Directory]::Exists($source)) {
        throw ("$relative est liste par git comme une seule entree et c'est un dossier (un sous-module " +
            "ou un lien vers un dossier) : la preparation copie des fichiers, et le build de l'image " +
            "web ne trouverait pas ce qu'il contient.")
    }
    # `--cached` still names a file the working tree has deleted.
    if ($dropped -or -not [System.IO.File]::Exists($source)) { continue }
    $destination = [System.IO.Path]::Combine($OutputRoot, $relative)
    [System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($destination)) | Out-Null
    [System.IO.File]::Copy($source, $destination, $true)
    $webStaged++
    if ($relative -ceq "apps/web/package.json") { $webManifestStaged = $true }
}
# Asked of what THIS run copied: a previous bundle left without -Clean holds one too.
if (-not $webManifestStaged) {
    throw ("apps/web/package.json absent de la vue de git sur apps/web : la premiere etape de " +
        "l'image web le copie, et une vue qui ne le tient pas n'est pas l'application web.")
}
Write-Host "  + apps/web/ ($webStaged fichiers : ce que git tient pour source, et ce que l'operateur depose dans public/)" -ForegroundColor DarkGray

# ============================================================================
# Infrastructure
# ============================================================================
Write-Host "[4/9] Copie de infrastructure..." -ForegroundColor Green

$infraDir = Join-Path $OutputDir "infrastructure"
New-Item -ItemType Directory -Path $infraDir -Force | Out-Null

# Sous-dossiers infrastructure nécessaires
$infraDirs = @(
    "docker",
    "logwatch",
    "observability",
    "pgadmin",
    "database",
    "claude-cli",
    # Caddyfile (the edge allowlist), squid.conf (the egress allowlist), the
    # OTel and Prometheus configuration. The demonstrator's envelope mounts
    # all four read-only; without them it starts and serves nothing.
    "demo-instance",
    # The sandbox egress proxy's entrypoint, CA template and bootstrap ruleset
    # (ADR-298): docker-compose.skill-sandbox.yml bind-mounts the directory
    # into the proxy and the API waits for that proxy to be healthy. Left out,
    # Docker creates the directory EMPTY on the host, the proxy restarts on a
    # missing entrypoint and the API never starts — measured on production,
    # 2026-09-18. deploy-prod.Tests.ps1 now reads the compose files and
    # refuses any mounted infrastructure/ directory this list forgets.
    "sandbox-egress",
    # The instance's web search (ADR-382): the optional `searxng` service of
    # docker-compose.prod.yml (profile `searxng`) bind-mounts its settings.yml
    # read-only. Left out, an operator who opts in starts SearXNG on a
    # directory Docker created empty, not on LIA's settings.
    "searxng",
    # The browser service's seccomp profile (ADR-059 amendment (h)): without
    # it the service cannot start, its security_opt names a missing file.
    "browser",
    # The browser service's egress proxy configuration (squid.conf): without
    # it squid starts on an empty directory and the browser reaches nothing.
    "browser-egress"
)

foreach ($dir in $infraDirs) {
    $src = Join-Path $SourceDir "infrastructure\$dir"
    if (Test-Path $src) {
        Copy-Item $src -Destination $infraDir -Recurse
        Write-Host "  + infrastructure/$dir/" -ForegroundColor DarkGray
    }
}

# Host-isolation script for the demonstrator.
#
# Docker's `internal` networks do not cover the bridge gateway, and that
# gateway is the host: a container on five internal networks still reaches
# anything the host listens for on 0.0.0.0 (measured 2026-08-07 with
# disposable containers). This script closes it with idempotent iptables
# rules, and the deployment runs it on every pass.
$hardenScript = Join-Path $SourceDir "scripts\deploy\harden-demo-host.sh"
$verifyScript = Join-Path $SourceDir "scripts\deploy\verify-demo-surface.sh"
$preflightScript = Join-Path $SourceDir "scripts\deploy\preflight-demo-prod.sh"
if (Test-Path $hardenScript) {
    $deployScriptsDir = Join-Path $OutputDir "scripts\deploy"
    New-Item -ItemType Directory -Path $deployScriptsDir -Force | Out-Null
    Copy-Item $hardenScript -Destination $deployScriptsDir
    Write-Host "  + scripts/deploy/harden-demo-host.sh" -ForegroundColor DarkGray
    if (Test-Path $verifyScript) {
        Copy-Item $verifyScript -Destination $deployScriptsDir
        Write-Host "  + scripts/deploy/verify-demo-surface.sh" -ForegroundColor DarkGray
    } else {
        throw "scripts/deploy/verify-demo-surface.sh introuvable : task demo:prod:verify ne pourrait pas mesurer la surface fermee."
    }
    if (Test-Path $preflightScript) {
        Copy-Item $preflightScript -Destination $deployScriptsDir
        Write-Host "  + scripts/deploy/preflight-demo-prod.sh" -ForegroundColor DarkGray
    } else {
        throw "scripts/deploy/preflight-demo-prod.sh introuvable : task demo:prod:up demarrerait sans verifier ses prerequis."
    }
} else {
    throw "scripts/deploy/harden-demo-host.sh introuvable : le demonstrateur ne pourrait pas etre isole de son hote."
}

# ============================================================================
# Clés de chiffrement (optionnel)
# ============================================================================
Write-Host "[5/9] Copie des cles de chiffrement..." -ForegroundColor Green

$keysDir = Join-Path $OutputDir "keys"
New-Item -ItemType Directory -Path $keysDir -Force | Out-Null

$keyFile = Join-Path $SourceDir "keys\age-key-prod.txt"
if (Test-Path $keyFile) {
    Copy-Item $keyFile -Destination $keysDir
    Write-Host "  + keys/age-key-prod.txt" -ForegroundColor DarkGray
} else {
    Write-Host "  ! keys/age-key-prod.txt (non trouve)" -ForegroundColor Yellow
}

# ============================================================================
# Fichier .env.prod ou .env.prod.encrypted
# ============================================================================
Write-Host "[6/9] Copie des fichiers d'environnement..." -ForegroundColor Green

$envFiles = @(".env.prod", ".env.prod.encrypted")
foreach ($file in $envFiles) {
    $src = Join-Path $SourceDir $file
    if (Test-Path $src) {
        Copy-Item $src -Destination $OutputDir
        Write-Host "  + $file" -ForegroundColor DarkGray
    }
}

# ============================================================================
# Skills système (livrés avec l'application, read-only en prod)
# ============================================================================
Write-Host "[7/9] Copie des skills systeme..." -ForegroundColor Green

$skillsSystemSrc = Join-Path $SourceDir "data\skills\system"
if (Test-Path $skillsSystemSrc) {
    $skillsDataDir = Join-Path $OutputDir "data\skills"
    New-Item -ItemType Directory -Path $skillsDataDir -Force | Out-Null
    Copy-Item $skillsSystemSrc -Destination $skillsDataDir -Recurse
    $skillCount = (Get-ChildItem $skillsSystemSrc -Directory).Count
    Write-Host "  + data/skills/system/ ($skillCount skills)" -ForegroundColor DarkGray
} else {
    Write-Host "  ! data/skills/system/ (non trouve - skills systeme indisponibles en prod)" -ForegroundColor Yellow
}

# ============================================================================
# Knowledge files for System RAG (FAQ) — bind-mounted read-only in prod
# ============================================================================
Write-Host "[8/9] Copie des fichiers knowledge (System RAG)..." -ForegroundColor Green

$knowledgeSrc = Join-Path $SourceDir "docs\knowledge"
if (Test-Path $knowledgeSrc) {
    $knowledgeDir = Join-Path $OutputDir "docs\knowledge"
    New-Item -ItemType Directory -Path $knowledgeDir -Force | Out-Null
    Copy-Item "$knowledgeSrc\*" -Destination $knowledgeDir -Recurse
    $fileCount = (Get-ChildItem $knowledgeSrc -File -Filter "*.md").Count
    Write-Host "  + docs/knowledge/ ($fileCount files)" -ForegroundColor DarkGray
} else {
    Write-Host "  ! docs/knowledge/ (non trouve - System RAG FAQ indisponible en prod)" -ForegroundColor Yellow
}

# ============================================================================
# Per-alert runbooks for the self-diagnostics LLM step — bind-mounted read-only
# (docker-compose.prod.yml: ./docs/runbooks:/app/docs/runbooks:ro)
# ============================================================================
# Until 2026-09-05 this directory was never staged: Docker created the mount
# point EMPTY and every diagnosis ever stored in production carried
# `had_runbook=false` — the one piece of curated operations knowledge the
# diagnostician had never reached it. Pinned by deploy-prod.Tests.ps1.
Write-Host "[8b/9] Copie des runbooks (self-diagnostics)..." -ForegroundColor Green

$runbooksSrc = Join-Path $SourceDir "docs\runbooks"
if (Test-Path $runbooksSrc) {
    $runbooksDir = Join-Path $OutputDir "docs\runbooks"
    New-Item -ItemType Directory -Path $runbooksDir -Force | Out-Null
    Copy-Item "$runbooksSrc\*" -Destination $runbooksDir -Recurse
    $alertRunbooks = Join-Path $runbooksSrc "alerts"
    $alertCount = if (Test-Path $alertRunbooks) {
        (Get-ChildItem $alertRunbooks -File -Filter "*.md").Count
    } else { 0 }
    Write-Host "  + docs/runbooks/ ($alertCount alert runbooks)" -ForegroundColor DarkGray
} else {
    Write-Host "  ! docs/runbooks/ (non trouve - diagnostics sans runbook en prod)" -ForegroundColor Yellow
}

# ============================================================================
# Création du script de déploiement
# ============================================================================
Write-Host "[9/9] Creation du script de deploiement..." -ForegroundColor Green

$deployScript = @'
#!/bin/bash
# ============================================================================
# Script de deploiement LIA - Raspberry Pi
# ============================================================================

set -e

# Build provenance computed at prepare time (F030/F008): version, commit SHA and
# build date. Exported so `docker compose build` injects them (build args) and
# the release manifest records exactly what was deployed.
[ -f "provenance.env" ] && . ./provenance.env

# --- provenance-upsert-begin ---
# F030 regression (v1.31.0 shipped as 0.0.0-dev): compose `env_file: .env`
# overrides the image's provenance ENV at `up`, and the real .env carried dead
# example defaults. Make .env agree with provenance.env so the container and
# the image tell the same story. Replace-or-append, newline-safe, idempotent.
if [ -f "provenance.env" ] && [ -f ".env" ]; then
    # `if` form on purpose: under `set -e`, a bare `[ cond ] && cmd` kills the
    # script whenever cond is false (the list's status is 1).
    if [ -n "$(tail -c1 .env)" ]; then printf '\n' >> .env; fi
    for kv in "APP_VERSION=$APP_VERSION" "GIT_COMMIT_SHA=$GIT_COMMIT_SHA" "BUILD_DATE=$BUILD_DATE"; do
        k="${kv%%=*}"
        if grep -q "^${k}=" .env; then
            sed -i "s|^${k}=.*|${kv}|" .env
        else
            printf '%s\n' "${kv}" >> .env
        fi
    done
fi
# --- provenance-upsert-end ---

echo "============================================"
echo "  Deploiement LIA - Production"
echo "============================================"

# Verifier si .env existe, sinon decrypter
if [ ! -f ".env" ]; then
    if [ -f ".env.prod.encrypted" ] && [ -f "keys/age-key-prod.txt" ]; then
        echo "[1/7] Decryptage des secrets..."
        export SOPS_AGE_KEY_FILE=./keys/age-key-prod.txt
        sops --decrypt --input-type dotenv --output-type dotenv .env.prod.encrypted > .env
        echo "  -> .env cree depuis .env.prod.encrypted"
    elif [ -f ".env.prod" ]; then
        echo "[1/7] Copie de .env.prod vers .env..."
        cp .env.prod .env
    else
        echo "ERREUR: Aucun fichier .env trouve!"
        exit 1
    fi
else
    echo "[1/7] .env existe deja"
fi

# Fixer les permissions des scripts (CRLF -> LF deja gere dans Dockerfile)
echo "[2/7] Verification des permissions..."
chmod +x apps/api/docker-entrypoint.sh 2>/dev/null || true
# Le hook du sidecar de backup est lance par run-parts, qui ignore EN SILENCE un
# fichier non executable : un bundle prepare sous Windows n'a pas ce bit.
chmod 755 infrastructure/observability/backup/90-lia-backup-metrics

# Grafana's non-owner UID must traverse these public bind-mounted directories.
# A fresh staging transfer can leave them 0700; normalize before Compose starts.
# Minimal bundles without the dashboard provider do not require Grafana files.
GRAFANA_PROVIDER=infrastructure/observability/grafana/provisioning/dashboards/dashboards.yml
if [ -e "$GRAFANA_PROVIDER" ] || [ -L "$GRAFANA_PROVIDER" ]; then
    # Check every ancestor before chmod: a substituted parent must not redirect
    # the permission change outside the public configuration tree.
    for grafana_path in infrastructure infrastructure/observability \
        infrastructure/observability/grafana \
        infrastructure/observability/grafana/dashboards \
        infrastructure/observability/grafana/provisioning \
        infrastructure/observability/grafana/provisioning/dashboards; do
        if [ -L "$grafana_path" ] || [ ! -d "$grafana_path" ]; then
            echo "ERREUR: chemin public Grafana invalide: $grafana_path" >&2
            exit 1
        fi
    done
    if [ -L "$GRAFANA_PROVIDER" ] || [ ! -f "$GRAFANA_PROVIDER" ]; then
        echo "ERREUR: provider Grafana invalide: $GRAFANA_PROVIDER" >&2
        exit 1
    fi
    for grafana_public_dir in infrastructure/observability/grafana/dashboards \
        infrastructure/observability/grafana/provisioning \
        infrastructure/observability/grafana/provisioning/dashboards; do
        chmod 755 "$grafana_public_dir"
        if [ "$(stat -c '%a' "$grafana_public_dir")" != 755 ]; then
            echo "ERREUR: permissions publiques Grafana invalides: $grafana_public_dir" >&2
            exit 1
        fi
    done
fi

# Repertoire des backups PostgreSQL (ADR-109) : cree AVANT le up pour eviter
# qu'un bind mount cree par Docker (root, 755) n'expose les dumps.
echo "[3/7] Preparation du repertoire de backups PostgreSQL..."
BACKUP_DIR=$(grep -E '^POSTGRES_BACKUP_HOST_DIR=' .env | tail -1 | cut -d= -f2- | awk '{print $1}')
BACKUP_DIR=${BACKUP_DIR:-../lia-data/postgres-backups}
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
echo "  -> $BACKUP_DIR (chmod 700)"

# Un repertoire de dumps situe DANS l'arborescence deployee est efface a chaque
# deploiement (l'ancien defaut `./backups/postgres` l'etait : constate le
# 2026-08-05, repertoire vide et horodate a l'heure exacte du deploiement). On
# ne corrige pas le .env de l'exploitant en silence, mais le deploiement le dit.
case "$BACKUP_DIR" in
    /*|~/*) ;;                      # chemin absolu: hors de portee du deploiement
    ../*)   ;;                      # remonte au-dessus du repertoire deploye
    *)
        echo "  -> ATTENTION: '$BACKUP_DIR' est DANS le repertoire deploye." >&2
        echo "     Chaque deploiement remplace cette arborescence: les dumps n'y survivent pas." >&2
        echo "     Corrigez POSTGRES_BACKUP_HOST_DIR dans .env.prod (ex. ../lia-data/postgres-backups)," >&2
        echo "     puis relancez le deploiement. Voir docs/runbooks/DATABASE_BACKUP_RESTORE.md." >&2
        ;;
esac

# Install/update logwatch configuration
echo "[4/7] Installation de la configuration logwatch..."
if [ -d "infrastructure/logwatch" ]; then
    # Install logwatch if not present
    if ! command -v logwatch &> /dev/null; then
        echo "  -> Installation de logwatch..."
        sudo apt-get install -y logwatch > /dev/null 2>&1
    fi

    # Render logwatch.conf from template, substituting mail addresses from .env
    # (keeps personal addresses out of the public repo — see .env LOGWATCH_*).
    LOGWATCH_MAILTO=$(grep -E '^LOGWATCH_MAILTO=' .env | tail -1 | cut -d= -f2- | awk '{print $1}')
    LOGWATCH_MAILFROM=$(grep -E '^LOGWATCH_MAILFROM=' .env | tail -1 | cut -d= -f2- | awk '{print $1}')
    if [ -z "$LOGWATCH_MAILTO" ] || [ -z "$LOGWATCH_MAILFROM" ]; then
        echo "  -> WARN: LOGWATCH_MAILTO/LOGWATCH_MAILFROM unset in .env — keeping existing logwatch.conf"
    else
        sed -e "s|\${LOGWATCH_MAILTO}|${LOGWATCH_MAILTO}|g" \
            -e "s|\${LOGWATCH_MAILFROM}|${LOGWATCH_MAILFROM}|g" \
            infrastructure/logwatch/conf/logwatch.conf.template \
            | sudo tee /etc/logwatch/conf/logwatch.conf > /dev/null
    fi

    # Deploy logfile overrides
    sudo mkdir -p /etc/logwatch/conf/logfiles
    sudo cp infrastructure/logwatch/conf/logfiles/*.conf /etc/logwatch/conf/logfiles/

    # Deploy service configs
    sudo mkdir -p /etc/logwatch/conf/services
    sudo cp infrastructure/logwatch/conf/services/*.conf /etc/logwatch/conf/services/

    # Deploy custom scripts: the REGULAR files of the directory, nothing else.
    # `cp services/*` also matched the `__pycache__` a test run had left beside
    # the scripts: cp exits 1 on a directory, and `set -e` stopped the whole
    # deployment at this step (2026-10-18).
    # A loop rather than `find -exec`: the deploy tests run this block under
    # Git Bash too, whose find refuses `-exec` ("environment too large").
    # --- logwatch-scripts-begin ---
    sudo mkdir -p /etc/logwatch/scripts/services
    for script in infrastructure/logwatch/scripts/services/*; do
        if [ -f "$script" ]; then
            sudo cp "$script" /etc/logwatch/scripts/services/
            sudo chmod +x "/etc/logwatch/scripts/services/${script##*/}"
        fi
    done
    # --- logwatch-scripts-end ---

    # The tunnel, read for the alerting chain (ADR-119 amendment 2026-11-20):
    # a timer runs the cloudflared service script installed above in exporter
    # mode every minute, node-exporter's textfile collector serves what it
    # writes. On 2026-11-19 the tunnel answered 849 server errors and saw three
    # outages while every rule stayed silent: Prometheus never saw the tunnel.
    # The units carry no shebang, so the bundle's LF pass never sees them:
    # they are installed without a single carriage return. Installed only
    # where cloudflared runs: elsewhere (a self-hosted install behind another
    # proxy) a timer would report a blind source every minute, so a former one
    # is removed. Every step is checked (no pipefail here: a missing source
    # would have installed an EMPTY unit), and a failure is SAID without
    # stopping the deployment — TunnelMetricsStale watches the file after it.
    # --- tunnel-metrics-begin ---
    tunnel_metrics_install() {
        for unit in lia-tunnel-metrics.service lia-tunnel-metrics.timer; do
            [ -f "infrastructure/logwatch/systemd/$unit" ] || return 1
            tr -d '\r' < "infrastructure/logwatch/systemd/$unit" | sudo tee "/etc/systemd/system/$unit" > /dev/null || return 1
            sudo chmod 644 "/etc/systemd/system/$unit" || return 1
        done
        sudo systemctl daemon-reload || return 1
        sudo systemctl enable --now lia-tunnel-metrics.timer || return 1
        sudo systemctl start lia-tunnel-metrics.service || return 2
    }
    if [ -d "infrastructure/logwatch/systemd" ]; then
        if sudo systemctl cat cloudflared.service > /dev/null 2>&1; then
            tunnel_status=0
            tunnel_metrics_install || tunnel_status=$?
            case "$tunnel_status" in
                0) echo "  -> Metriques du tunnel : minuteur lia-tunnel-metrics actif, premier releve ecrit" ;;
                2) echo "  -> ATTENTION: premier releve du tunnel en echec (journalctl -u lia-tunnel-metrics)" >&2 ;;
                *) echo "  -> ATTENTION: minuteur lia-tunnel-metrics NON installe (systemctl status lia-tunnel-metrics.timer)" >&2 ;;
            esac
        else
            sudo systemctl disable --now lia-tunnel-metrics.timer > /dev/null 2>&1 || true
            sudo rm -f /var/lib/node_exporter/textfile_collector/lia_tunnel.prom
            echo "  -> Pas de cloudflared sur cet hote : metriques du tunnel non installees"
        fi
    fi
    # --- tunnel-metrics-end ---

    # Deploy custom cron script (MIME-encoded HTML to avoid line-length SMTP errors)
    if [ -f "infrastructure/logwatch/cron/00logwatch" ]; then
        sudo cp infrastructure/logwatch/cron/00logwatch /etc/cron.daily/00logwatch
        sudo chmod +x /etc/cron.daily/00logwatch
        echo "  -> Cron custom 00logwatch deploye (MIME base64)"
    fi

    echo "  -> Logwatch configure (configs + scripts custom deployes)"
else
    echo "  -> infrastructure/logwatch/ absent, skip"
fi

# Readiness gate + operational rollback + release manifest (F008), and the ONE
# recreation of the stack, the collectors last (ADR-211 amendment 2026-11-25).
# Sourcing the shipped library keeps the tested logic (scripts/deploy/lib) and
# the deploy in sync. Mandatory: a missing or incomplete library stops the
# deployment here, before the build, never at the switch.
if [ ! -r "deploy_readiness_gate.sh" ]; then
    echo "ERREUR: deploy_readiness_gate.sh absent ou illisible -- deploiement interrompu." >&2
    exit 1
fi
. ./deploy_readiness_gate.sh
if ! command -v run_readiness_gate >/dev/null 2>&1 || ! command -v recreate_services_collectors_last >/dev/null 2>&1; then
    echo "ERREUR: deploy_readiness_gate.sh incomplet -- deploiement interrompu." >&2
    exit 1
fi
# Carry-over of the durable directories the running API kept in its own
# filesystem (ADR-395). This is a mandatory data-preservation boundary: a
# missing or incomplete library must stop deployment before the first switch.
if [ ! -r "deploy_volume_carry.sh" ]; then
    echo "ERREUR: deploy_volume_carry.sh absent ou illisible -- deploiement interrompu." >&2
    exit 1
fi
. ./deploy_volume_carry.sh
if ! command -v capture_unmounted_data >/dev/null 2>&1 || ! command -v restore_unmounted_data >/dev/null 2>&1; then
    echo "ERREUR: deploy_volume_carry.sh incomplet -- deploiement interrompu." >&2
    exit 1
fi

# Capture the CURRENT images as a rollback point BEFORE the build overwrites them.
command -v capture_rollback_point >/dev/null 2>&1 && capture_rollback_point

# Build des images. Il tourne depuis le repertoire de STAGING : le repertoire
# vivant est intact pendant ces ~10 minutes, donc les conteneurs qui servent
# encore gardent tous leurs bind mounts valides.
echo "[5/7] Build des images Docker..."
# Chaine mainteneur (ADR-215) : base + sandbox skills (socket) + devops
# (acces de l'API au kit d'operations de l'hote, ADR-408) ; un self-host
# generique ne charge jamais ces overlays.
docker compose -f docker-compose.prod.yml -f docker-compose.skill-sandbox.yml -f docker-compose.devops.yml build
# L'image du bac a sable des skills (ADR-327 lot 2) : chaque execution de
# script, de commande ou de Python ephemere part d'elle -- sans client Docker ni
# code applicatif. Ce n'est pas un service compose (un conteneur ponctuel fait
# echouer `up --wait`, mesure le 2026-09-30) : elle est construite ici, sous le
# tag que lit SKILLS_SCRIPT_SANDBOX_IMAGE.
docker build -t lia-skill-sandbox:local -f apps/api/Dockerfile.sandbox apps/api

# The settings, judged by the NEW image, BEFORE anything is switched. On
# 2026-11-09 a value above its bound in .env restarted the API in a loop for 53
# minutes: nothing confronted the file with the code before the running version
# was cut, and the rollback restores images, not the environment. Here the
# image and the environment are both known and nothing has changed yet: a
# refusal leaves the serving version untouched. The check builds the real
# Settings (no database, no network), names the offending field and never its
# value. Same compose files as the start: the environment and the mounts are
# the service's own. The LIVE project (-p): started from the staging directory,
# compose would otherwise create a network and volumes named after it.
# </dev/null: a child reading stdin would eat the rest of a script fed by a
# pipe.
LIVE_PROJECT=$(basename "${PWD%.staging}" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-')
echo "  -> Controle des reglages par la nouvelle image..."
if ! docker compose -p "$LIVE_PROJECT" -f docker-compose.prod.yml -f docker-compose.skill-sandbox.yml -f docker-compose.devops.yml run --rm --no-deps -T --entrypoint "" api python -m scripts.validate_settings </dev/null; then
    echo "ERREUR: les reglages sont refuses par la nouvelle image -- deploiement interrompu." >&2
    echo "        La version en service continue de tourner : rien n a ete bascule." >&2
    echo "        Corriger .env.prod (les champs sont nommes ci-dessus), puis redeployer." >&2
    exit 1
fi

# What the old API keeps in its OWN filesystem under a path the new release
# mounts as a volume (ADR-395): stop it gracefully, then capture its final
# writes. Restore through a one-shot container before any new API starts. Until
# ADR-395 the originals of the knowledge-space documents, the plugins and the
# account exports lived there and died at every deployment. Same live project
# as the check above. After capture starts, failures may leave the API stopped;
# its old container and any unrestored archives remain available for recovery.
echo "  -> Repertoires durables hors volume dans l'API en service..."
if ! CARRY_PROJECT="$LIVE_PROJECT" capture_unmounted_data; then
    echo "ERREUR: transfert des repertoires durables impossible -- deploiement interrompu." >&2
    echo "        Aucune bascule ; verifier l'etat de l'ancienne API, qui peut etre arretee." >&2
    exit 1
fi

# ---- SWAP_MARKER : bascule atomique staging -> vivant ----
# Un bind mount est resolu vers un INODE a la creation du conteneur. `mv` est un
# RENOMMAGE : il preserve l'inode, donc les conteneurs encore en vie continuent
# de lire le contenu qu'ils ont monte jusqu'a leur recreation deliberee, juste
# apres. C'est ce qui remplace le `rm -rf` qui, lui, detruisait les inodes sous
# les conteneurs en service (constate le 2026-08-05 : /app/config,
# /app/docs/knowledge et /app/data/skills/system vides en pleine production).
# Le shell garde un descripteur ouvert sur ce script : le renommage ne l'invalide
# pas non plus, l'inode etant inchange.
echo "[6/7] Bascule atomique du repertoire de deploiement..."
STAGING_DIR="$(pwd)"
LIVE_DIR="${STAGING_DIR%.staging}"
if [ "$STAGING_DIR" = "$LIVE_DIR" ]; then
    # Execution hors pipeline (relance manuelle depuis le repertoire vivant, par
    # exemple pour redemarrer les services). Il n'y a alors rien a basculer :
    # echouer ici priverait l'exploitant de la relance la plus simple, au pire
    # moment. On enchaine directement sur le demarrage.
    echo "  -> pas de repertoire de staging (execution directe): aucune bascule"
else
    PREV_DIR="${LIVE_DIR}.prev.$(date +%Y%m%d-%H%M%S)"
    if [ -d "$LIVE_DIR" ]; then
        if ! mv "$LIVE_DIR" "$PREV_DIR"; then
            echo "ERREUR: impossible d'ecarter le repertoire vivant -- deploiement interrompu." >&2
            exit 1
        fi
    fi
    if ! mv "$STAGING_DIR" "$LIVE_DIR"; then
        echo "ERREUR: bascule interrompue -- restauration du repertoire precedent." >&2
        [ -d "$PREV_DIR" ] && mv "$PREV_DIR" "$LIVE_DIR"
        exit 1
    fi
    cd "$LIVE_DIR" || exit 1
    echo "  -> $LIVE_DIR bascule (precedent conserve: $PREV_DIR)"

    # Retention: on garde les 2 generations les plus recentes pour un rollback
    # manuel; au-dela le disque de la carte SD se remplit en silence.
    ls -1dt "${LIVE_DIR}".prev.* 2>/dev/null | tail -n +3 | while IFS= read -r old; do
        [ -n "$old" ] && sudo rm -rf "$old" && echo "  -> purge de $old"
    done
fi

# Restore while the API is still stopped. Starting it first would let startup
# jobs and requests observe empty volumes or race with extraction (ADR-395).
# A failure leaves the old stopped container and all archives intact: resuming
# the restore is safe, and no readiness manifest can call this a deployment.
if ! restore_unmounted_data; then
    echo "ERREUR: restauration incomplete -- API laissee arretee, deploiement en ECHEC." >&2
    echo "        Reprise avant tout redemarrage : . ./deploy_volume_carry.sh && restore_unmounted_data" >&2
    exit 1
fi

# Demarrage des services : tout est recree (force-recreate recharge les volumes),
# les collecteurs en dernier, une fois leurs destinataires revenus (ADR-211,
# amendement 2026-11-25). --wait bloque jusqu'a ce que les healthchecks passent.
echo "[7/7] Demarrage des services (collecteurs en dernier)..."
recreate_services_collectors_last --wait

# Readiness gate with operational rollback + release manifest (F008): polls
# /ready; on failure rolls back to the previous image (recreated the same way)
# and re-validates; on success writes release-manifest.json.
run_readiness_gate || exit 1

echo ""
echo "============================================"
echo "  Deploiement termine (readiness verifiee)!"
echo "============================================"
echo ""
echo "Services disponibles:"
echo "  - API:      http://localhost:8000"
echo "  - Web:      http://localhost:3000"
echo "  - Grafana:  http://localhost:3001"
echo "  - Langfuse: http://localhost:3002"
echo ""
echo "Commandes utiles:"
echo "  docker compose -f docker-compose.prod.yml logs -f"
echo "  docker compose -f docker-compose.prod.yml ps"
echo "  docker compose -f docker-compose.prod.yml down"
'@

$deployScriptPath = Join-Path $OutputDir "deploy.sh"
$deployScript | Out-File -FilePath $deployScriptPath -Encoding utf8 -NoNewline
# Convertir CRLF en LF pour Linux
(Get-Content $deployScriptPath -Raw) -replace "`r`n", "`n" | Set-Content $deployScriptPath -NoNewline
Write-Host "  + deploy.sh" -ForegroundColor DarkGray

# Build provenance (F030/F008): capture version + commit SHA + build date at
# prepare time and ship them so `docker compose build` injects them and the
# release manifest records exactly what was deployed.
$gitSha = (& git rev-parse HEAD 2>$null)
if (-not $gitSha) { $gitSha = "unknown" }
$buildDate = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$appVersion = "unknown"
foreach ($pkgRel in @("package.json", "apps/web/package.json")) {
    $pkg = Join-Path $SourceDir $pkgRel
    if ($appVersion -eq "unknown" -and (Test-Path $pkg)) {
        try { $appVersion = (Get-Content $pkg -Raw | ConvertFrom-Json).version } catch {}
    }
}
$provenancePath = Join-Path $OutputDir "provenance.env"
"export APP_VERSION=$appVersion`nexport GIT_COMMIT_SHA=$gitSha`nexport BUILD_DATE=$buildDate`n" |
    Out-File -FilePath $provenancePath -Encoding utf8 -NoNewline
(Get-Content $provenancePath -Raw) -replace "`r`n", "`n" | Set-Content $provenancePath -NoNewline
$shaShort = if ($gitSha.Length -ge 12) { $gitSha.Substring(0, 12) } else { $gitSha }
Write-Host "  + provenance.env ($appVersion / $shaShort)" -ForegroundColor DarkGray

# Ship the tested deploy libraries: the readiness gate (F008: release manifest
# + rollback, and the stack's one recreation, collectors last) and the carry-over
# of durable directories (ADR-395). deploy.sh requires both: a missing one is
# refused here, before anything leaves, not on the host.
foreach ($libName in @("deploy_readiness_gate.sh", "deploy_volume_carry.sh")) {
    $libSource = Join-Path $PSScriptRoot "lib/$libName"
    if (-not (Test-Path $libSource)) {
        throw "scripts/deploy/lib/$libName introuvable : deploy.sh l'exige et s'arreterait sur l'hote."
    }
    $libDest = Join-Path $OutputDir $libName
    Copy-Item $libSource -Destination $libDest
    (Get-Content $libDest -Raw) -replace "`r`n", "`n" | Set-Content $libDest -NoNewline
    Write-Host "  + $libName" -ForegroundColor DarkGray
}

# The filter of each build context travels with it. Docker reads the
# .dockerignore at the root of the context it builds from (the bundle root for
# the web image, apps/api for the API). The bundle carried none until
# 2026-11-24, and the host built both images from unfiltered contexts: the web
# image held and served the 661 MB of development media under public/, the API
# image what its own filter keeps out. Every filter git holds whose directory
# is in the bundle travels as it is.
foreach ($relative in @(Get-GitPaths $SourceDir @("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*dockerignore"))) {
    $leaf = [System.IO.Path]::GetFileName($relative)
    if (-not ($leaf -ceq ".dockerignore" -or $leaf.EndsWith(".dockerignore", [StringComparison]::Ordinal))) { continue }
    $source = [System.IO.Path]::Combine($SourceDir, $relative)
    $destination = [System.IO.Path]::Combine($OutputRoot, $relative)
    if (-not [System.IO.File]::Exists($source) -or
        -not [System.IO.Directory]::Exists([System.IO.Path]::GetDirectoryName($destination))) { continue }
    [System.IO.File]::Copy($source, $destination, $true)
    Write-Host "  + $relative (filtre du contexte de build)" -ForegroundColor DarkGray
}

# Bytecode is build output, never a deliverable. A test run imports the
# extensionless logwatch scripts and left their `__pycache__` beside them; the
# bundle carried it, and deploy.sh's install of those scripts stopped on the
# directory at step 4/7 (2026-10-18). Pruned from the whole bundle, after every
# copy, rather than filtered copy by copy: `Copy-Item -Exclude` with `-Recurse`
# filters the top level only under Windows PowerShell 5.1.
$bytecodeDirs = @(Get-ChildItem -Path $OutputDir -Recurse -Force -Directory -Filter "__pycache__")
foreach ($dir in $bytecodeDirs) {
    Remove-Item -LiteralPath $dir.FullName -Recurse -Force
}
$bytecodeFiles = @(Get-ChildItem -Path $OutputDir -Recurse -Force -File -Include "*.pyc", "*.pyo")
foreach ($file in $bytecodeFiles) {
    Remove-Item -LiteralPath $file.FullName -Force
}
if ($bytecodeDirs.Count -gt 0 -or $bytecodeFiles.Count -gt 0) {
    Write-Host "  - bytecode retire du livrable : $($bytecodeDirs.Count) __pycache__, $($bytecodeFiles.Count) .pyc/.pyo isole(s)" -ForegroundColor DarkGray
}

# Belt-and-braces: every script shipped in the bundle must be LF — CRLF
# breaks bash/sh on the production host, and Windows checkouts can drift
# (core.autocrlf). Catches any future generated/copied script the per-file
# normalizations above would miss. A script is known by its shebang, never by
# its name: filtered on `*.sh`, this pass shipped the extensionless logwatch
# cron entry with CRLF and the daily report died four mornings in a row
# (2026-09-24 -> 27). The rewrite is byte-exact whatever the PowerShell version
# and the system code page: ISO-8859-1 maps each byte to one character and back.
# Get-/Set-Content decode and re-encode through the ANSI code page under Windows
# PowerShell 5.1 (which runs `task deploy:prod`): lossless on cp1252 (measured),
# not on a multi-byte code page.
$byteExact = [System.Text.Encoding]::GetEncoding(28591)
Get-ChildItem -Path $OutputDir -Recurse -File | Where-Object { Test-IsScript $_.FullName } | ForEach-Object {
    $text = $byteExact.GetString([System.IO.File]::ReadAllBytes($_.FullName))
    if ($text.Contains("`r`n")) {
        [System.IO.File]::WriteAllBytes($_.FullName, $byteExact.GetBytes($text.Replace("`r`n", "`n")))
        Write-Host "  ~ normalized to LF: $($_.FullName)" -ForegroundColor DarkGray
    }
}

# ============================================================================
# Résumé
# ============================================================================
Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  Preparation terminee!" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# Calculer la taille
$size = (Get-ChildItem $OutputDir -Recurse | Measure-Object -Property Length -Sum).Sum / 1MB
Write-Host "Repertoire: $OutputDir" -ForegroundColor White
Write-Host "Taille: $([math]::Round($size, 2)) MB" -ForegroundColor White
Write-Host ""
Write-Host "Pour deployer sur le Raspberry Pi:" -ForegroundColor Yellow
Write-Host "  1. Copier le dossier PROD sur le Raspberry" -ForegroundColor Gray
Write-Host "  2. cd PROD && chmod +x deploy.sh && ./deploy.sh" -ForegroundColor Gray
Write-Host ""
