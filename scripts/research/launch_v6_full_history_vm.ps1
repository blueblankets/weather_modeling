param(
    [Parameter(Mandatory = $true)][string]$LaunchManifest,
    [Parameter(Mandatory = $true)][string]$Bundle,
    [switch]$Execute
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$config = Join-Path $root 'configs/intraday_probability_forecast_adapter_v6_full_history_launch.json'
$validator = Join-Path $root 'scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py'
$python = Join-Path $root '.venv/Scripts/python.exe'

& $python $validator --config $config --manifest $LaunchManifest
if ($LASTEXITCODE -ne 0) { throw 'Independent launch-package validator failed.' }
$manifest = Get-Content $LaunchManifest -Raw | ConvertFrom-Json
if ($manifest.launch_readiness -ne 'GO') { throw 'NO-GO manifest cannot create a VM.' }
if (-not $Execute) { throw 'Dry run only. Re-run with -Execute after explicit approval.' }

$cfg = Get-Content $config -Raw | ConvertFrom-Json
$bucket = $cfg.gcs.bucket
$prefix = $cfg.gcs.output_prefix.TrimEnd('/')
$existing = & 'E:\Projects\google-cloud-sdk\bin\gcloud.cmd' storage ls "gs://$bucket/$prefix/" 2>$null
if ($LASTEXITCODE -eq 0 -and $existing) { throw 'Output prefix collision: an existing launch namespace may not be reused.' }
$bundleHash = (Get-FileHash -Algorithm SHA256 $Bundle).Hash.ToLower()
$runner = Join-Path $root 'scripts/research/gcp_v6_full_history_startup.sh'
$runnerHash = (Get-FileHash -Algorithm SHA256 $runner).Hash.ToLower()
$configHash = (Get-FileHash -Algorithm SHA256 $config).Hash.ToLower()
$catalogHash = (Get-FileHash -Algorithm SHA256 (Join-Path $root 'configs/intraday_data_foundation_v1_stations.txt')).Hash.ToLower()

# Upload only the immutable package bundle. This helper never uploads a raw
# source archive and leaves the VM stopped on all terminal states via runner.
$object = "$($cfg.gcs.bundle_prefix)/$bundleHash.zip"
& 'E:\Projects\google-cloud-sdk\bin\gcloud.cmd' storage cp $Bundle "gs://$bucket/$object"
if ($LASTEXITCODE -ne 0) { throw 'Bundle upload failed.' }
$generation = (& 'E:\Projects\google-cloud-sdk\bin\gcloud.cmd' storage objects describe "gs://$bucket/$object" --format='value(generation)').Trim()
if (-not $generation) { throw 'Bundle generation lookup failed.' }

$metadata = @(
    "V6FH_BUCKET=$bucket", "V6FH_BUNDLE_OBJECT=$object", "V6FH_BUNDLE_GENERATION=$generation",
    "V6FH_BUNDLE_SHA256=$bundleHash", "V6FH_RUNNER_SHA256=$runnerHash",
    "V6FH_LAUNCH_CONFIG_SHA256=$configHash", "V6FH_CATALOG_SHA256=$catalogHash",
    "V6FH_OUTPUT_PREFIX=$prefix"
) -join ','
& 'E:\Projects\google-cloud-sdk\bin\gcloud.cmd' compute instances create 'v6-full-history-forecast-v1-1' `
  --project kalshi-weather-research --zone us-east1-b --machine-type e2-standard-4 `
  --scopes https://www.googleapis.com/auth/devstorage.read_write `
  --metadata $metadata --metadata-from-file "startup-script=$runner"
if ($LASTEXITCODE -ne 0) { throw 'VM creation failed.' }
