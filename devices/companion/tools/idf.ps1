<#
.SYNOPSIS
    Runs idf.py for the companion firmware, with every generated file outside the repository.

.DESCRIPTION
    Loads the ESP-IDF environment, then calls idf.py on devices/companion with the build tree and
    the generated sdkconfig under LIA_COMPANION_BUILD_DIR. Every argument is passed through
    unchanged: the script declares no parameter of its own, so `-p COM8` reaches idf.py as is.

    ESP-IDF's tools are not signed. A PC whose application control refuses unsigned programs
    (Windows Smart App Control switched on) cannot load them: the script then stops at ESP-IDF's
    own message, "a strategy of application control blocked this file".

    Nothing is built or flashed while a setting of sdkconfig.defaults is missing from the build's
    generated sdkconfig (tools/sdkconfig_guard.py: ESP-IDF applies a default only to an option
    that file lacks). When the defaults changed since the build was last checked, the build is
    configured first (idf.py reconfigure, about 50 s); a setting still not held stops the command
    with its name and the fix.

.EXAMPLE
    pwsh devices/companion/tools/idf.ps1 build
    pwsh devices/companion/tools/idf.ps1 -p COM8 flash
#>

$ErrorActionPreference = 'Stop'

$idfPath = if ($env:LIA_COMPANION_IDF_PATH) { $env:LIA_COMPANION_IDF_PATH } else { 'C:\Espressif\frameworks\esp-idf-v5.5.6' }
$buildDir = if ($env:LIA_COMPANION_BUILD_DIR) { $env:LIA_COMPANION_BUILD_DIR } else { 'C:\Espressif\builds\lia-companion' }
$project = Split-Path -Parent $PSScriptRoot

if (-not (Test-Path (Join-Path $idfPath 'export.ps1'))) {
    throw "ESP-IDF not found at $idfPath. Set LIA_COMPANION_IDF_PATH or follow docs/guides/GUIDE_COMPANION_DEVICE.md (§ 3)."
}

# ESP-IDF refuses to run under MSYS (a shell started from Git Bash inherits this variable).
Remove-Item Env:MSYSTEM -ErrorAction SilentlyContinue

. (Join-Path $idfPath 'export.ps1') | Out-Null
New-Item -ItemType Directory -Force $buildDir | Out-Null
$sdkconfig = Join-Path $buildDir 'sdkconfig'

# The configuration guard: 0 go on, 1 stopped (it said why), 3 configure first, then ask again.
$guard = @((Join-Path $PSScriptRoot 'sdkconfig_guard.py'), '--project', $project,
    '--build-dir', $buildDir, '--sdkconfig', $sdkconfig)
& python @guard -- @args
if ($LASTEXITCODE -eq 3) {
    # The command's own CMake entries (the defaults it names) make the same configuration.
    $defines = @()
    for ($i = 0; $i -lt $args.Count; $i++) {
        if ($args[$i] -in '-D', '--define-cache-entry' -and $i + 1 -lt $args.Count) {
            $defines += $args[$i], $args[$i + 1]
            $i++
        } elseif ($args[$i] -like '-D?*' -or $args[$i] -like '--define-cache-entry=*') {
            $defines += $args[$i]
        }
    }
    & idf.py -C $project -B $buildDir -D "SDKCONFIG=$sdkconfig" @defines reconfigure
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & python @guard --configured -- @args
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& idf.py -C $project -B $buildDir -D "SDKCONFIG=$sdkconfig" @args
exit $LASTEXITCODE
