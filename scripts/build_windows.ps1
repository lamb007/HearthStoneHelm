# Run in a fresh Windows x64 checkout. No user runtime or model files are needed.
[CmdletBinding()]
param([switch]$Unpacked)

$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$env:DOTNET_NOLOGO = '1'
$env:CSC_IDENTITY_AUTO_DISCOVERY = 'false'
function Invoke-BuildTool([string]$Tool, [string[]]$Arguments) {
    & $Tool @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Tool $Arguments failed (exit $LASTEXITCODE)"
    }
}

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    if (-not [Environment]::Is64BitOperatingSystem -or $env:OS -ne 'Windows_NT') {
        throw 'Run this script on 64-bit Windows.'
    }
    $pnpm = if (Get-Command pnpm.cmd -ErrorAction SilentlyContinue) { 'pnpm.cmd' } else { 'pnpm' }
    foreach ($tool in @('git', 'uv', 'dotnet', 'node', $pnpm)) {
        Get-Command $tool -ErrorAction Stop | Out-Null
    }
    if ((& $pnpm --version) -notmatch '^8\.') { throw 'Install pnpm 8.15.9.' }
    if (-not (Test-Path 'hearthpilot/.git')) {
        Invoke-BuildTool git @('-c', 'core.autocrlf=false', 'submodule', 'update', '--init', '--recursive')
    }
    Invoke-BuildTool uv @('run', '--no-project', '--python', '3.12', 'python', 'scripts/prepare_pilot.py')
    foreach ($project in @('hearthpilot/exp/Experiment.csproj', 'tools/WildScan/WildScan.csproj')) {
        Invoke-BuildTool dotnet @('build', $project, '-c', 'Release', '--nologo')
    }
    foreach ($project in @('frontend', 'desktop')) {
        Invoke-BuildTool $pnpm @('--dir', $project, 'install', '--frozen-lockfile')
    }
    Invoke-BuildTool node @('--experimental-strip-types', '--test', 'frontend/tests/matchOverlay.test.mjs',
        'frontend/tests/wildEvaluation.test.mjs', 'desktop/tests/windows-bootstrap.test.cjs')
    $task = if ($Unpacked) { 'pack:win' } else { 'dist:win' }
    Invoke-BuildTool $pnpm @('--dir', 'desktop', 'run', $task)

    $app = 'desktop/release/win-unpacked'
    $backend = "$app/resources/backend"
    foreach ($file in @('arriver/cards.json', 'arriver/web_runtime/wild_models.py',
        'frontend/dist/index.html', 'tools/WildScan/WildScan.csproj', 'scripts/env_bootstrap.py',
        'hearthpilot/exp/Experiment.csproj', 'hearthpilot/fasterstone/engine/SabberStoneCore/src/CardSets/Client/Sets/WildDeckOrder.cs')) {
        if (-not (Test-Path "$backend/$file" -PathType Leaf)) { throw "Missing $file in package" }
    }
    foreach ($project in @('hearthpilot/exp', 'tools/WildScan')) {
        foreach ($file in @('Experiment.dll', 'Experiment.deps.json', 'Experiment.runtimeconfig.json',
                            'SabberStoneCore.dll', 'HsSim.dll')) {
            $relative = "$project/bin/Release/net10.0/$file"
            if ((Get-FileHash "$backend/$relative").Hash -ne (Get-FileHash $relative).Hash) {
                throw "Missing or incorrect engine in package: $relative"
            }
        }
    }
    Invoke-BuildTool dotnet @("$backend/hearthpilot/exp/bin/Release/net10.0/Experiment.dll", 'advisor-live-smoke')
    $private = Get-ChildItem $backend -Recurse -Force -File -Include *.pt,*.hsm,.git,ui_config.json,wild_decks.json
    if ($private) { throw "Unexpected local data in package: $private" }
    $version = (Get-Content 'desktop/package.json' -Raw -Encoding UTF8 | ConvertFrom-Json).version
    $setup = "HearthStoneHelm-Setup-$version-win-x64.exe"
    $portable = "HearthStoneHelm-Portable-$version-win-x64.exe"
    $check = @("$app/HearthStoneHelm.exe")
    if (-not $Unpacked) { $check += "desktop/release/$portable" }
    foreach ($exe in $check) {
        $bytes = [IO.File]::ReadAllBytes((Resolve-Path $exe).Path)
        if (-not [Text.Encoding]::ASCII.GetString($bytes).Contains('requireAdministrator')) {
            throw "Missing requireAdministrator manifest in $exe"
        }
    }
    Write-Host "Verified $app/HearthStoneHelm.exe"
    if (-not $Unpacked) {
        New-Item -Path dist/win -ItemType Directory -Force | Out-Null
        $sums = foreach ($name in @($setup, $portable)) {
            Copy-Item "desktop/release/$name" "dist/win/$name" -Force
            $digest = (Get-FileHash -Algorithm SHA256 "dist/win/$name").Hash.ToLowerInvariant()
            "$digest  $name"
        }
        # The release runner verifies this file with sha256sum on Linux.
        $sumFile = Join-Path (Get-Location).Path 'dist/win/SHA256SUMS.txt'
        [IO.File]::WriteAllText($sumFile, ($sums -join "`n") + "`n", [Text.Encoding]::ASCII)
        $sums | Write-Host
    }
} finally {
    Pop-Location
}
