<#
.SYNOPSIS
    Films the companion's eyes for the landing page: one film per language of the site.

.DESCRIPTION
    Builds the simulator's engine (build-web.ps1, in the host image), then runs render-video.mjs:
    every conversation state, gesture, mood and scene of the device's own engine, frame by frame,
    its notices in each language. Writes apps/web/public/landing/companion/: the films (WebM and
    MP4), their posters and companion-eyes.json, the revision of each file the landing names.
    Needs Node 24 and ffmpeg (libvpx-vp9, libx264, libwebp) on the PATH.

.EXAMPLE
    pwsh devices/companion/tools/sim/render-video.ps1
#>
$ErrorActionPreference = 'Stop'

& (Join-Path $PSScriptRoot 'build-web.ps1')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$repository = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)))
$engine = Join-Path $PSScriptRoot 'out/companion-sim.wasm'
$films = Join-Path $repository 'apps/web/public/landing/companion'

node (Join-Path $PSScriptRoot 'render-video.mjs') $engine $films fr en de es it zh
exit $LASTEXITCODE
