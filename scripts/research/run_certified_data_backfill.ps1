param(
    [string]$Workspace = "",
    [double]$KalshiDelaySeconds = 0.2,
    [int]$NoaaWorkers = 4
)

$ErrorActionPreference = "Stop"
if (-not $Workspace) {
    $Workspace = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
}

$python = Join-Path $Workspace ".venv\Scripts\python.exe"
$research = Join-Path $Workspace "scripts\research"
$dataDir = Join-Path $Workspace "data\intraday_weather_model_backfill"
$marketDir = Join-Path $Workspace "data\market_candles"
$logDir = Join-Path $dataDir "logs"
$statePath = Join-Path $dataDir "certified_backfill_coordinator_state.json"
New-Item -ItemType Directory -Force -Path $logDir, $marketDir | Out-Null

function Write-State([string]$Phase, [string]$Error = "") {
    $state = [ordered]@{
        updated_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        phase = $Phase
        error = $Error
        noaa_progress = (Join-Path $dataDir "noaa_native_kord_progress.json")
        strict_candles = (Join-Path $marketDir "kalshi_strict_candles.csv")
    }
    $state | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8
}

try {
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        Write-State "kalshi_repair_attempt_$attempt"
        & $python (Join-Path $research "repair_kalshi_candle_lineage.py") --delay $KalshiDelaySeconds
        if ($LASTEXITCODE -ne 0) { throw "Kalshi repair collector failed with exit code $LASTEXITCODE" }
        $repairState = Get-Content -Raw -LiteralPath (Join-Path $marketDir "kalshi_api_candle_repair_state.json") | ConvertFrom-Json
        if ([int]$repairState.errors_this_run -eq 0) { break }
    }

    Write-State "kalshi_materialization"
    & $python (Join-Path $research "materialize_kalshi_strict_candles.py")
    if ($LASTEXITCODE -ne 0) { throw "Kalshi strict materialization failed with exit code $LASTEXITCODE" }

    for ($attempt = 1; $attempt -le 3; $attempt++) {
        Write-State "noaa_native_backfill_attempt_$attempt"
        & $python (Join-Path $research "collect_noaa_native_kord_intraday.py") --from-kalshi-candles --start 2026-04-23T00:00 --end 2026-06-29T11:00 --models hrrr_conus,gfs_025 --forecast-hours 48 --workers $NoaaWorkers --delay 0.05 --progress-file (Join-Path $dataDir "noaa_native_kord_progress.json")
        if ($LASTEXITCODE -ne 0) { throw "NOAA native collector failed with exit code $LASTEXITCODE" }
        & $python (Join-Path $research "materialize_noaa_native_kord_canonical.py")
        if ($LASTEXITCODE -ne 0) { throw "NOAA canonicalization failed with exit code $LASTEXITCODE" }
        $nativeManifest = Get-Content -Raw -LiteralPath (Join-Path $dataDir "noaa_native_snapshots_kord_canonical_manifest.json") | ConvertFrom-Json
        if (@($nativeManifest.incomplete_runs_excluded).Count -eq 0) { break }
    }

    Write-State "noaa_canonicalization"
    & $python (Join-Path $research "materialize_noaa_native_kord_canonical.py")
    if ($LASTEXITCODE -ne 0) { throw "NOAA canonicalization failed with exit code $LASTEXITCODE" }

    Write-State "asof_materialization"
    & $python (Join-Path $research "build_kord_noaa_asof_features.py")
    if ($LASTEXITCODE -ne 0) { throw "KORD as-of materialization failed with exit code $LASTEXITCODE" }

    Write-State "strict_audit"
    & $python (Join-Path $research "audit_noaa_native_kord_asof.py")
    if ($LASTEXITCODE -ne 0) { throw "KORD native audit failed with exit code $LASTEXITCODE" }

    Write-State "complete"
}
catch {
    Write-State "error" $_.Exception.ToString()
    throw
}
