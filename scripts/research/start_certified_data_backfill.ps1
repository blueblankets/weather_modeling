param(
    [string]$Workspace = "",
    [double]$KalshiDelaySeconds = 0.2,
    [int]$NoaaWorkers = 4
)

$ErrorActionPreference = "Stop"
if (-not $Workspace) {
    $Workspace = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
}

$dataDir = Join-Path $Workspace "data\intraday_weather_model_backfill"
$logDir = Join-Path $dataDir "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd_HHmmss")
$runner = Join-Path $PSScriptRoot "run_certified_data_backfill.ps1"
$stdout = Join-Path $logDir "certified_backfill_$stamp.out.log"
$stderr = Join-Path $logDir "certified_backfill_$stamp.err.log"
$arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$runner`" -Workspace `"$Workspace`" -KalshiDelaySeconds $KalshiDelaySeconds -NoaaWorkers $NoaaWorkers"
$process = Start-Process -FilePath "powershell.exe" -ArgumentList $arguments -WorkingDirectory $Workspace -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
$manifest = [ordered]@{
    started_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    pid = $process.Id
    stdout_log = $stdout
    stderr_log = $stderr
    coordinator_state = (Join-Path $dataDir "certified_backfill_coordinator_state.json")
    noaa_progress = (Join-Path $dataDir "noaa_native_kord_progress.json")
}
$manifestPath = Join-Path $dataDir "certified_backfill_background.json"
$manifest | ConvertTo-Json | Set-Content -LiteralPath $manifestPath -Encoding UTF8
$manifest | ConvertTo-Json
