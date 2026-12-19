<#
.SYNOPSIS
    Builds the browser simulator of the companion's eyes: one self-contained page.

.DESCRIPTION
    The engine's C sources are compiled to WebAssembly in the host image and embedded in
    tools/sim/index.html. The result, tools/sim/out/companion-sim.html, opens with a double
    click: no server, no network needed beyond the page's font.

.EXAMPLE
    pwsh devices/companion/tools/sim/build-web.ps1
#>
$ErrorActionPreference = 'Stop'

$tools = Split-Path -Parent $PSScriptRoot
$project = Split-Path -Parent $tools
. (Join-Path $tools 'host-image.ps1')
Initialize-HostImage -Project $project

$out = Join-Path $PSScriptRoot 'out'
New-Item -ItemType Directory -Force $out | Out-Null

docker run --rm -v "${project}:/src:ro" -v "${out}:/out" $HostImage sh /src/tools/sim/build.sh
exit $LASTEXITCODE
