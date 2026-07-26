param(
    [int]$NoaaFallbackCycles = 0,
    [int]$NoaaWorkers = 24
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$python = Join-Path $root '.venv\Scripts\python.exe'
$research = Join-Path $root 'scripts\research'
$logDir = Join-Path $root 'logs\locked_t24_native_pipeline'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

function Invoke-Stage([string]$name, [string[]]$arguments) {
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss K'
    "[$stamp] START $name" | Tee-Object -FilePath (Join-Path $logDir 'runner.log') -Append
    & $python @arguments 2>&1 | Tee-Object -FilePath (Join-Path $logDir "$name.log") -Append
    if ($LASTEXITCODE -ne 0) { throw "$name failed with exit code $LASTEXITCODE" }
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss K'
    "[$stamp] COMPLETE $name" | Tee-Object -FilePath (Join-Path $logDir 'runner.log') -Append
}

Set-Location $root
Invoke-Stage 'kalshi_candles' @(
    (Join-Path $research 'collect_locked_t24_kalshi_candles.py'),
    '--start', '2025-09-01', '--end', '2026-06-30', '--enumerate-api'
)
Invoke-Stage 'noaa_features' @(
    (Join-Path $research 'collect_locked_t24_noaa_features.py'),
    '--fallback-cycles', "$NoaaFallbackCycles",
    '--workers', "$NoaaWorkers",
    '--include-daily-training',
    '--training-start', '2025-09-01',
    '--training-end', '2026-06-30'
)
Invoke-Stage 'evaluation' @(
    (Join-Path $research 'evaluate_locked_t24_native_policy.py'),
    '--warmup-start', '2025-09-01',
    '--start', '2026-05-01',
    '--end', '2026-06-30'
)
