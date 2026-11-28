# Capture the current Docker UI with handwritten demo fixtures, never account data.
# Review output/playwright/public-screenshots, then rerun with -Publish to copy it.
param(
    [string]$WebContainer = 'lia-web-dev',
    [ValidateRange(1024, 65535)][int]$Port = 3130,
    [ValidatePattern('^\.next-[a-zA-Z0-9-]+$')]
    [string]$DistDirectory = '.next-public-screenshots',
    [switch]$Publish,
    [switch]$SkipBuild,
    [ValidateRange(10, 900)][int]$ReadySeconds = 180
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$output = Join-Path $repo 'output/playwright/public-screenshots'
$browser = 'lia-public-screenshots-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$dist = $DistDirectory
$serverPid = $null
$sourceCommit = (& git -C $repo rev-parse HEAD).Trim()
$sourceChanges = [bool](& git -C $repo status --porcelain)
$campaigns = @(
    @{ Runner = 'run-public-screenshots.mjs'; Output = '/capture/output' },
    @{ Runner = 'run-landing-proof.mjs'; Output = '/capture/output/proof' },
    @{ Runner = 'run-extended-screenshots.mjs'; Output = '/capture/output/extended' }
)

function Invoke-Docker {
    param([string[]]$DockerArgs)
    & docker @DockerArgs
    if ($LASTEXITCODE -ne 0) { throw "Docker command failed ($LASTEXITCODE)." }
}

try {
    if (-not $Publish) {
        Invoke-Docker -DockerArgs @('exec', $WebContainer, 'node', '-e',
            "require('node:net').createServer().once('error',()=>process.exit(1)).listen($Port,()=>process.exit(0))")
        if (-not $SkipBuild) {
            Invoke-Docker -DockerArgs @('exec', '-w', '/monorepo/apps/web',
                '-e', 'NODE_ENV=production', '-e', 'NEXT_BUILD_CPUS=4',
                '-e', "NEXT_DIST_DIR=$dist", '-e', 'NEXT_TELEMETRY_DISABLED=1',
                '-e', 'NEXT_PUBLIC_API_URL=', '-e', 'NEXT_PUBLIC_PRODUCT_TELEMETRY=false',
                '-e', 'API_URL_SERVER=http://127.0.0.1:1', '-e', 'API_URL_SERVER_HTTP=http://127.0.0.1:1',
                '-e', 'NEXT_PUBLIC_WEB_VITALS_SAMPLE_RATE=0', $WebContainer, 'pnpm', 'build')
        }
        Invoke-Docker -DockerArgs @('exec', '-w', '/monorepo/apps/web', $WebContainer, 'sh', '-c',
            "cp -r $dist/static $dist/standalone/apps/web/$dist/; cp -r public $dist/standalone/apps/web/")
        Invoke-Docker -DockerArgs @('exec', '-d', '-w', "/monorepo/apps/web/$dist/standalone/apps/web",
            $WebContainer, 'sh', '-c',
            "PORT=$Port HOSTNAME=0.0.0.0 NODE_ENV=production API_URL_SERVER=http://127.0.0.1:1 API_URL_SERVER_HTTP=http://127.0.0.1:1 LANDING_MEDIA_BASE_URL= node server.js > /tmp/public-screenshots-$Port.log 2>&1 & echo `$! > /tmp/public-screenshots-$Port.pid; wait")
        $serverPid = (Invoke-Docker -DockerArgs @('exec', $WebContainer, 'cat',
            "/tmp/public-screenshots-$Port.pid")) | Select-Object -Last 1
        if ($serverPid -notmatch '^\d+$') { throw 'Missing isolated server PID.' }
    }
    Invoke-Docker -DockerArgs @('run', '--rm', '-d', '--name', $browser,
        '--network', "container:$WebContainer", '-v', "${repo}:/repo", '-w', '/capture',
        '-e', "LANDING_PROOF_SOURCE_COMMIT=$sourceCommit", '-e', "LANDING_PROOF_LOCAL_CHANGES=$($sourceChanges.ToString().ToLowerInvariant())",
        'mcr.microsoft.com/playwright:v1.64.0-noble', 'sleep', 'infinity')
    # Install in the disposable container; leave the repository's node_modules alone.
    Invoke-Docker -DockerArgs @('exec', $browser, 'sh', '-c',
        'cp /repo/apps/web/e2e/package*.json /capture/; cp -r /repo/apps/web/e2e/capture /repo/apps/web/e2e/fixtures /repo/apps/web/e2e/scripts /capture/; npm ci --no-audit --no-fund')
    if (-not $Publish) {
        # A cold standalone server loads its modules over the host bind mount: measured
        # 2026-11-28, its port opened after 15 s and its first page answered after 32 s.
        & docker exec $browser node -e "(async()=>{const end=Date.now()+$ReadySeconds*1000;while(Date.now()<end){try{await fetch('http://127.0.0.1:$Port/en',{signal:AbortSignal.timeout(Math.max(1000,end-Date.now()))});return}catch{await new Promise(r=>setTimeout(r,500))}}process.exit(1)})()"
        if ($LASTEXITCODE -ne 0) {
            & docker exec $WebContainer tail -n 40 "/tmp/public-screenshots-$Port.log"
            throw "The isolated server did not answer on port $Port within $ReadySeconds s."
        }
        foreach ($campaign in $campaigns) {
            Invoke-Docker -DockerArgs @('exec', $browser, 'node', "/capture/capture/$($campaign.Runner)",
                'capture', '/repo', $campaign.Output, "http://127.0.0.1:$Port")
        }
        New-Item -ItemType Directory -Force -Path $output | Out-Null
        Invoke-Docker -DockerArgs @('cp', "${browser}:/capture/output/.", $output)
        Write-Host "Review all PNGs in $output. Then run this script with -Publish."
    } else {
        if (-not (Test-Path (Join-Path $output 'capture-report.json'))) {
            throw 'Capture and visually review the images before publishing them.'
        }
        Invoke-Docker -DockerArgs @('cp', $output, "${browser}:/capture/output")
        # Check all campaigns before replacing the first public asset.
        foreach ($campaign in $campaigns) {
            Invoke-Docker -DockerArgs @('exec', $browser, 'node', "/capture/capture/$($campaign.Runner)",
                'validate', '/repo', $campaign.Output)
        }
        foreach ($campaign in $campaigns) {
            Invoke-Docker -DockerArgs @('exec', $browser, 'node', "/capture/capture/$($campaign.Runner)",
                'publish', '/repo', $campaign.Output)
        }
    }
} finally {
    if ($serverPid -match '^\d+$') {
        & docker exec $WebContainer kill $serverPid | Out-Null
    }
    & docker stop $browser 2>$null | Out-Null
}
