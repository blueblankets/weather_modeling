param(
    [Parameter(Mandatory = $true)][string]$LaunchManifest,
    [Parameter(Mandatory = $true)][string]$EvidenceDir,
    [Parameter(Mandatory = $true)][string]$Bundle,
    [string]$ExecutionAuthorizationArtifact,
    [string]$ServiceAccountEmail,
    [switch]$Execute
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$config = Join-Path $root 'configs/intraday_probability_forecast_adapter_v6_full_history_launch.json'
$validator = Join-Path $root 'scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py'
$zipValidator = Join-Path $root 'scripts/research/validate_v6_full_history_launch_bundle.py'
$gcloud = 'E:\Projects\google-cloud-sdk\bin\gcloud.cmd'

function Resolve-PythonExecutable {
    $candidates = @(
        $env:KALSHI_PYTHON,
        (Join-Path $root '.venv/Scripts/python.exe'),
        $(if ($env:CONDA_PREFIX) { Join-Path $env:CONDA_PREFIX 'python.exe' })
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    $pathPython = Get-Command python -CommandType Application -ErrorAction SilentlyContinue
    if ($pathPython) { return $pathPython.Source }
    throw 'Python executable not found. Set KALSHI_PYTHON or create the repository .venv.'
}

$python = Resolve-PythonExecutable

function Get-Sha256([string]$Path) {
    $stream = [System.IO.File]::OpenRead((Resolve-Path $Path))
    try {
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try { return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-', '').ToLower() }
        finally { $sha.Dispose() }
    }
    finally { $stream.Dispose() }
}

& $python $validator --config $config --manifest $LaunchManifest --evidence-dir $EvidenceDir
if ($LASTEXITCODE -ne 0) { throw 'Independent launch-package validator failed.' }
$zipValidationJson = (& $python $zipValidator --bundle $Bundle | Out-String)
if ($LASTEXITCODE -ne 0) { throw 'Independent ZIP validator failed.' }
$zipValidation = $zipValidationJson | ConvertFrom-Json
$externalManifestHash = Get-Sha256 $LaunchManifest
if ($zipValidation.launch_manifest_sha256 -ne $externalManifestHash) {
    throw 'External launch manifest is not byte-identical to the manifest reviewed inside the bundle.'
}

$manifest = Get-Content $LaunchManifest -Raw | ConvertFrom-Json
if ($manifest.launch_readiness -ne 'GO') { throw 'NO-GO manifest cannot create a VM.' }
if ($manifest.verdicts.execution_authorization -ne 'GO') { throw 'Separate execution authorization is required.' }
if (-not $ExecutionAuthorizationArtifact) { throw 'Missing execution authorization artifact.' }
$authHash = Get-Sha256 $ExecutionAuthorizationArtifact
$bundleHash = Get-Sha256 $Bundle
$cfg = Get-Content $config -Raw | ConvertFrom-Json
if ($cfg.execution_contract.execution_authorization_artifact.expected_sha256 -ne $authHash) {
    throw 'Execution authorization artifact hash mismatch.'
}
if (-not $ServiceAccountEmail) { throw 'Dedicated least-privilege service account is required.' }
if ($cfg.iam_contract.service_account_email -ne $ServiceAccountEmail -or -not $cfg.iam_contract.verified) {
    throw 'IAM service account has not been independently verified in the launch config.'
}
$authorization = Get-Content $ExecutionAuthorizationArtifact -Raw | ConvertFrom-Json
$requiredAuthorizationFields = @('launch_manifest_sha256','bundle_sha256','evidence_lock_sha256','output_prefix','service_account_email','image_self_link','expires_at_utc','approval_identity')
foreach ($field in $requiredAuthorizationFields) {
    if (-not $authorization.PSObject.Properties.Name.Contains($field) -or -not $authorization.$field) {
        throw "Execution authorization artifact lacks required binding: $field"
    }
}
if ($authorization.launch_manifest_sha256 -ne $manifest.manifest_sha256 -or
    $authorization.bundle_sha256 -ne $bundleHash -or
    $authorization.evidence_lock_sha256 -ne $manifest.reviewed_evidence_lock_sha256 -or
    $authorization.output_prefix -ne $cfg.gcs.output_prefix -or
    $authorization.service_account_email -ne $ServiceAccountEmail -or
    $authorization.image_self_link -ne $cfg.runtime_contract.vm_image.reviewed_immutable_self_link) {
    throw 'Execution authorization artifact bindings do not match the reviewed launch inputs.'
}
if ([DateTimeOffset]::Parse($authorization.expires_at_utc) -le [DateTimeOffset]::UtcNow) {
    throw 'Execution authorization artifact is expired.'
}
if (-not $Execute) { throw 'Dry run only. Re-run with -Execute after explicit approval.' }

$bucket = $cfg.gcs.bucket
$prefix = $cfg.gcs.output_prefix.TrimEnd('/')
$existing = & $gcloud storage ls "gs://$bucket/$prefix/" 2>$null
if ($LASTEXITCODE -eq 0 -and $existing) { throw 'Output prefix collision: an existing launch namespace may not be reused.' }

$runner = Join-Path $root 'scripts/research/gcp_v6_full_history_startup.sh'
$runnerHash = Get-Sha256 $runner
$configHash = Get-Sha256 $config
$catalogHash = Get-Sha256 (Join-Path $root 'configs/intraday_data_foundation_v1_stations.txt')

$image = [string]$cfg.runtime_contract.vm_image.reviewed_immutable_self_link
if (-not $image -or $image -match '/family/' -or $image -match 'latest') {
    throw 'A separately reviewed immutable VM image selfLink is required; image families are forbidden.'
}
if ($cfg.runtime_contract.vm_image.family) { throw 'Mutable VM image families are forbidden.' }
$object = "$($cfg.gcs.bundle_prefix)/$bundleHash.zip"
& $gcloud storage cp $Bundle "gs://$bucket/$object"
if ($LASTEXITCODE -ne 0) { throw 'Bundle upload failed.' }
$generation = (& $gcloud storage objects describe "gs://$bucket/$object" --format='value(generation)').Trim()
if (-not $generation) { throw 'Bundle generation lookup failed.' }

$metadata = @(
    "V6FH_BUCKET=$bucket",
    "V6FH_BUNDLE_OBJECT=$object",
    "V6FH_BUNDLE_GENERATION=$generation",
    "V6FH_BUNDLE_SHA256=$bundleHash",
    "V6FH_RUNNER_SHA256=$runnerHash",
    "V6FH_LAUNCH_CONFIG_SHA256=$configHash",
    "V6FH_CATALOG_SHA256=$catalogHash",
    "V6FH_OUTPUT_PREFIX=$prefix",
    "V6FH_IMAGE_IDENTITY=$image",
    "V6FH_EXPECTED_IMAGE_IDENTITY=$image"
) -join ','

& $gcloud compute instances create 'v6-full-history-forecast-v1-1' `
  --project kalshi-weather-research --zone us-east1-b `
  --machine-type $cfg.runtime_contract.machine_type `
  --image $image `
  --boot-disk-size "$($cfg.runtime_contract.boot_disk_size_gb)GB" `
  --no-boot-disk-auto-delete `
  --service-account $ServiceAccountEmail `
  --scopes https://www.googleapis.com/auth/devstorage.read_write `
  --metadata $metadata `
  --metadata-from-file "startup-script=$runner"
if ($LASTEXITCODE -ne 0) { throw 'VM creation failed.' }
