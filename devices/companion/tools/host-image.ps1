# The container image the host tools run in (the PC tests, the browser simulator), in one place.
# Dot-source this file, then call Initialize-HostImage with the project's folder.

$HostImage = 'lia-companion-host:2'

function Initialize-HostImage {
    <#
    .SYNOPSIS
        Builds the host image from tests/host/Dockerfile unless it already exists.
    #>
    param([Parameter(Mandatory)][string]$Project)

    docker image inspect $HostImage *> $null
    if ($LASTEXITCODE -ne 0) {
        docker build -t $HostImage (Join-Path $Project 'tests/host')
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
}
