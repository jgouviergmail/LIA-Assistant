<#
.SYNOPSIS
    Bakes resources/splash.png, the picture shown as the device starts, into the pixels its
    panels read (resources/splash_<side>.rgb565), in the host image (which holds Python and
    Pillow). Run it after any change to the picture.

.EXAMPLE
    pwsh devices/companion/tools/splash/bake.ps1
#>
$ErrorActionPreference = 'Stop'

$tools = Split-Path -Parent $PSScriptRoot
$project = Split-Path -Parent $tools
. (Join-Path $tools 'host-image.ps1')
Initialize-HostImage -Project $project

docker run --rm -v "${project}:/src" $HostImage python3 /src/tools/splash/bake_splash.py /src
exit $LASTEXITCODE
