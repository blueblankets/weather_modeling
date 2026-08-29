param(
    [Parameter(Mandatory = $true)][string]$LaunchManifest,
    [Parameter(Mandatory = $true)][string]$EvidenceDir,
    [Parameter(Mandatory = $true)][string]$Bundle,
    [string]$ExecutionAuthorizationArtifact,
    [string]$ServiceAccountEmail,
    [string]$Gcloud,
    [switch]$Execute
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$config = Join-Path $root 'configs/intraday_probability_forecast_adapter_v6_full_history_launch.json'
$validator = Join-Path $root 'scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py'
$zipValidator = Join-Path $root 'scripts/research/validate_v6_full_history_launch_bundle.py'

function Resolve-GcloudExecutable {
    $candidates = @(
        $Gcloud,
        $env:GCLOUD_CMD,
        'C:\Users\foodg\AppData\Local\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd',
        'E:\Projects\google-cloud-sdk\bin\gcloud.cmd'
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    $pathGcloud = Get-Command gcloud -CommandType Application -ErrorAction SilentlyContinue
    if ($pathGcloud) { return $pathGcloud.Source }
    throw 'gcloud executable not found. Pass -Gcloud or set GCLOUD_CMD.'
}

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
$gcloud = Resolve-GcloudExecutable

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
if ($manifest.verdicts.package_engineering -ne 'GO' -or
    $manifest.verdicts.source_data_readiness -ne 'GO' -or
    $manifest.verdicts.iam_runtime_readiness -ne 'GO') {
    throw 'Package, source-data, and IAM/runtime readiness must all be GO.'
}
if ($manifest.launch_readiness -ne 'NO-GO' -or
    $manifest.verdicts.execution_authorization -ne 'NO-GO') {
    throw 'Expected a readiness-only manifest whose sole remaining gate is external authorization.'
}
if (-not $ExecutionAuthorizationArtifact) { throw 'Missing execution authorization artifact.' }
$authHash = Get-Sha256 $ExecutionAuthorizationArtifact
$bundleHash = Get-Sha256 $Bundle
$cfg = Get-Content $config -Raw | ConvertFrom-Json
if (-not $ServiceAccountEmail) { throw 'Dedicated least-privilege service account is required.' }
if ($cfg.iam_contract.service_account_email -ne $ServiceAccountEmail -or -not $cfg.iam_contract.verified) {
    throw 'IAM service account has not been independently verified in the launch config.'
}
$authorization = Get-Content $ExecutionAuthorizationArtifact -Raw | ConvertFrom-Json
$requiredAuthorizationFields = @(
    'schema_version','scope','approved_at_utc','expires_at_utc','approval_identity',
    'launch_manifest_sha256','bundle_sha256','evidence_lock_sha256','output_prefix',
    'service_account_email','image_self_link','project','zone','vm_name',
    'machine_type','max_budget_usd'
)
foreach ($field in $requiredAuthorizationFields) {
    if (-not $authorization.PSObject.Properties.Name.Contains($field) -or -not $authorization.$field) {
        throw "Execution authorization artifact lacks required binding: $field"
    }
}
if ($authorization.launch_manifest_sha256 -ne $manifest.manifest_sha256 -or
    $authorization.bundle_sha256 -ne $bundleHash -or
    $authorization.evidence_lock_sha256 -ne $manifest.reviewed_evidence_lock_sha256 -or
    $authorization.service_account_email -ne $ServiceAccountEmail -or
    $authorization.image_self_link -ne $cfg.runtime_contract.vm_image.reviewed_immutable_self_link -or
    $authorization.project -ne 'kalshi-weather-research' -or
    $authorization.machine_type -ne $cfg.runtime_contract.machine_type -or
    $authorization.scope -ne 'v6_full_history_materialization') {
    throw 'Execution authorization artifact bindings do not match the reviewed launch inputs.'
}
$approvedAt = [DateTimeOffset]::Parse($authorization.approved_at_utc)
$expiresAt = [DateTimeOffset]::Parse($authorization.expires_at_utc)
if ($approvedAt -gt [DateTimeOffset]::UtcNow.AddMinutes(5) -or $expiresAt -le [DateTimeOffset]::UtcNow) {
    throw 'Execution authorization artifact is expired.'
}
if ([double]$authorization.max_budget_usd -le 0 -or [double]$authorization.max_budget_usd -gt 10) {
    throw 'Execution authorization exceeds the reviewed USD budget ceiling.'
}
$derivedRoot = $cfg.gcs.output_prefix.TrimEnd('/')
$prefix = ([string]$authorization.output_prefix).TrimEnd('/')
if (-not $prefix.StartsWith("$derivedRoot/runs/") -or $prefix -eq $derivedRoot) {
    throw 'Authorization output prefix is not a unique run beneath the reviewed derived root.'
}
if ([string]$authorization.zone -ne 'us-central1-a' -or
    [string]$authorization.vm_name -notmatch '^v6-full-history-forecast-v1-[0-9]{8}t[0-9]{6}z$') {
    throw 'Authorization VM identity or zone is outside the reviewed launch shape.'
}
if (-not $Execute) { throw 'Dry run only. Re-run with -Execute after explicit approval.' }

$bucket = $cfg.gcs.bucket
$ErrorActionPreference = 'Continue'
$existing = & $gcloud storage ls "gs://$bucket/$prefix/" 2>&1
$listExit = $LASTEXITCODE
$existingText = ($existing | Out-String)
if ($listExit -eq 0 -and $existingText.Trim()) {
    throw 'Output prefix collision: an existing launch namespace may not be reused.'
}
if ($listExit -ne 0 -and $existingText -notmatch 'matched no objects') {
    throw "Output-prefix collision check failed closed: $existingText"
}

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
& $gcloud storage cp $Bundle "gs://$bucket/$object" --if-generation-match=0
if ($LASTEXITCODE -ne 0) { throw 'Bundle upload failed.' }
$generation = (& $gcloud storage objects describe "gs://$bucket/$object" --format='value(generation)').Trim()
if (-not $generation) { throw 'Bundle generation lookup failed.' }
$authObject = "$derivedRoot/authorizations/$authHash.json"
& $gcloud storage cp $ExecutionAuthorizationArtifact "gs://$bucket/$authObject" --if-generation-match=0
if ($LASTEXITCODE -ne 0) { throw 'Execution authorization upload failed.' }
$authGeneration = (& $gcloud storage objects describe "gs://$bucket/$authObject" --format='value(generation)').Trim()
if (-not $authGeneration) { throw 'Execution authorization generation lookup failed.' }

$metadata = @(
    "V6FH_BUCKET=$bucket",
    "V6FH_BUNDLE_OBJECT=$object",
    "V6FH_BUNDLE_GENERATION=$generation",
    "V6FH_BUNDLE_SHA256=$bundleHash",
    "V6FH_AUTH_OBJECT=$authObject",
    "V6FH_AUTH_GENERATION=$authGeneration",
    "V6FH_AUTH_SHA256=$authHash",
    "V6FH_RUNNER_SHA256=$runnerHash",
    "V6FH_LAUNCH_CONFIG_SHA256=$configHash",
    "V6FH_CATALOG_SHA256=$catalogHash",
    "V6FH_OUTPUT_PREFIX=$prefix",
    "V6FH_IMAGE_IDENTITY=$image",
    "V6FH_EXPECTED_IMAGE_IDENTITY=$image"
) -join ','

& $gcloud compute instances create $authorization.vm_name `
  --project $authorization.project --zone $authorization.zone `
  --machine-type $cfg.runtime_contract.machine_type `
  --image $image `
  --boot-disk-type pd-balanced `
  --boot-disk-size "$($cfg.runtime_contract.boot_disk_size_gb)GB" `
  --no-boot-disk-auto-delete `
  --service-account $ServiceAccountEmail `
  --scopes https://www.googleapis.com/auth/cloud-platform `
  --labels purpose=v6-full-history,authorization=$($authHash.Substring(0,12)) `
  --metadata $metadata `
  --metadata-from-file "startup-script=$runner"
if ($LASTEXITCODE -ne 0) { throw 'VM creation failed.' }

[ordered]@{
    status = 'launched'
    vm_name = $authorization.vm_name
    zone = $authorization.zone
    output_prefix = "gs://$bucket/$prefix"
    bundle_uri = "gs://$bucket/$object#$generation"
    authorization_uri = "gs://$bucket/$authObject#$authGeneration"
    authorization_sha256 = $authHash
} | ConvertTo-Json -Compress
