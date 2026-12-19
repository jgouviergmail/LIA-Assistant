<#
.SYNOPSIS
    Builds and runs the firmware's host tests in a container (no compiler needed on the PC).

.EXAMPLE
    pwsh devices/companion/tools/host-test.ps1
    pwsh devices/companion/tools/host-test.ps1 test_spring test_shape
#>
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Tests
)

$ErrorActionPreference = 'Stop'

$project = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'host-image.ps1')
Initialize-HostImage -Project $project

docker run --rm -v "${project}:/src:ro" $HostImage sh /src/tests/host/run.sh @Tests
exit $LASTEXITCODE
