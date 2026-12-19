<#
.SYNOPSIS
    Bakes resources/texts.json into the texts and glyph sources of the firmware, in the host
    image (which holds Python, Pillow and the fonts). Run it after any change to the texts.

.EXAMPLE
    pwsh devices/companion/tools/glyphs/bake.ps1
#>
$ErrorActionPreference = 'Stop'

$tools = Split-Path -Parent $PSScriptRoot
$project = Split-Path -Parent $tools
. (Join-Path $tools 'host-image.ps1')
Initialize-HostImage -Project $project

docker run --rm -v "${project}:/src" $HostImage python3 /src/tools/glyphs/bake_glyphs.py /src
exit $LASTEXITCODE
