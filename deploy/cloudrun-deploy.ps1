<#
.SYNOPSIS
    Deploy CodeFlight / BugForge Enterprise to Google Cloud Run from Windows PowerShell.

.DESCRIPTION
    Supports two topologies:
      - unified (default, recommended): Single Cloud Run service serving React SPA + FastAPI + WebSockets.
      - split: Two Cloud Run services (bugforge-backend + bugforge-frontend nginx proxy).

    Supports two persistence modes:
      - local (default for immediate deploy): SQLite on single warm Gen2 instance (min=1, max=1).
      - gcp (durable production): Cloud Firestore + Google Cloud Storage bucket.

.EXAMPLE
    # Immediate unified deployment (first time, enables APIs & creates Artifact Registry repo):
    .\deploy\cloudrun-deploy.ps1 -ProjectId "my-gcp-project" -Region "us-central1" -Bootstrap

.EXAMPLE
    # Production deployment with Firestore + GCS persistence:
    .\deploy\cloudrun-deploy.ps1 -ProjectId "my-gcp-project" -Region "us-central1" -Persistence gcp -MinInstances 1 -MaxInstances 5
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,

    [string]$Region = "us-central1",

    [ValidateSet("unified", "split")]
    [string]$Mode = "unified",

    [ValidateSet("local", "gcp")]
    [string]$Persistence = "local",

    [string]$ArtifactRepo = "codeflight",
    [string]$ServiceName = "codeflight",
    [string]$GcsBucket = "",
    [string]$GeminiSecretName = "bugforge-gemini-api-key",
    [string]$AntigravitySecretName = "bugforge-antigravity-key",
    [string]$AdkModel = "gemini-2.5-flash",

    [int]$MinInstances = 1,
    [int]$MaxInstances = 1,
    [string]$Cpu = "2",
    [string]$Memory = "4Gi",

    [switch]$Bootstrap,
    [switch]$AllowNoGeminiKey,
    [switch]$SkipBuild
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-Gcloud {
    param([Parameter(Mandatory = $true)][string[]]$ArgsList)
    Write-Host "  > gcloud $($ArgsList -join ' ')" -ForegroundColor DarkGray
    & gcloud @ArgsList
    if ($LASTEXITCODE -ne 0) {
        throw "gcloud command failed with exit code $LASTEXITCODE"
    }
}

function Test-SecretExists {
    param([string]$SecretName)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & gcloud secrets describe $SecretName --project $ProjectId 2>$null | Out-Null
    $exists = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prev
    return $exists
}

# Verify repo root
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $RepoRoot

try {
    if (-not (Get-Command gcloud -ErrorAction SilentlyContinue)) {
        throw "gcloud CLI not found. Install Google Cloud CLI first: https://cloud.google.com/sdk/docs/install"
    }

    if (-not $GcsBucket) {
        $GcsBucket = "codeflight-artifacts-$ProjectId"
    }

    if ($Persistence -eq "local" -and $MaxInstances -gt 1) {
        Write-Warning "PERSISTENCE_BACKEND=local uses container-local SQLite and workspaces. Clamping MaxInstances to 1 (use -Persistence gcp for multi-instance metadata)."
        $MaxInstances = 1
    }

    Write-Host "`n=== CodeFlight / BugForge Enterprise -> Google Cloud Run ===" -ForegroundColor Cyan
    Write-Host "  Project     : $ProjectId"
    Write-Host "  Region      : $Region"
    Write-Host "  Mode        : $Mode"
    Write-Host "  Persistence : $Persistence"
    Write-Host "  Scaling     : min=$MinInstances, max=$MaxInstances ($Cpu vCPU / $Memory)"

    # Optional one-time GCP bootstrap
    if ($Bootstrap) {
        Write-Host "`n==> [Bootstrap] Enabling required Google Cloud APIs..." -ForegroundColor Yellow
        $apis = @(
            "run.googleapis.com",
            "cloudbuild.googleapis.com",
            "artifactregistry.googleapis.com",
            "secretmanager.googleapis.com"
        )
        if ($Persistence -eq "gcp") {
            $apis += @("firestore.googleapis.com", "storage.googleapis.com")
        }
        Invoke-Gcloud (@("services", "enable") + $apis + @("--project", $ProjectId))

        Write-Host "==> [Bootstrap] Ensuring Artifact Registry repository '$ArtifactRepo' exists..." -ForegroundColor Yellow
        $prev = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        & gcloud artifacts repositories describe $ArtifactRepo --location $Region --project $ProjectId 2>$null | Out-Null
        $repoExists = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = $prev
        if (-not $repoExists) {
            Invoke-Gcloud @(
                "artifacts", "repositories", "create", $ArtifactRepo,
                "--repository-format=docker",
                "--location=$Region",
                "--description=CodeFlight / BugForge Enterprise container images",
                "--project=$ProjectId"
            )
        }

        Write-Host "==> [Bootstrap] Granting Secret Manager & persistence IAM roles to default Cloud Run service account..." -ForegroundColor Yellow
        $projectNumber = (& gcloud projects describe $ProjectId --format="value(projectNumber)").Trim()
        $runtimeSa = "$projectNumber-compute@developer.gserviceaccount.com"
        Invoke-Gcloud @(
            "projects", "add-iam-policy-binding", $ProjectId,
            "--member=serviceAccount:$runtimeSa",
            "--role=roles/secretmanager.secretAccessor",
            "--quiet"
        )
        if ($Persistence -eq "gcp") {
            Invoke-Gcloud @(
                "projects", "add-iam-policy-binding", $ProjectId,
                "--member=serviceAccount:$runtimeSa",
                "--role=roles/datastore.user",
                "--quiet"
            )
            Invoke-Gcloud @(
                "projects", "add-iam-policy-binding", $ProjectId,
                "--member=serviceAccount:$runtimeSa",
                "--role=roles/storage.objectAdmin",
                "--quiet"
            )
            Write-Host "==> [Bootstrap] Ensuring GCS bucket gs://$GcsBucket exists..." -ForegroundColor Yellow
            $prev = $ErrorActionPreference
            $ErrorActionPreference = "Continue"
            & gcloud storage buckets describe "gs://$GcsBucket" --project $ProjectId 2>$null | Out-Null
            $bucketExists = ($LASTEXITCODE -eq 0)
            $ErrorActionPreference = $prev
            if (-not $bucketExists) {
                Invoke-Gcloud @(
                    "storage", "buckets", "create", "gs://$GcsBucket",
                    "--location=$Region",
                    "--uniform-bucket-level-access",
                    "--project=$ProjectId"
                )
            }
        }
    }

    # Resolve available Secret Manager bindings
    $secretBindings = @()
    if (Test-SecretExists $GeminiSecretName) {
        $secretBindings += "GEMINI_API_KEY=${GeminiSecretName}:latest"
    } elseif (-not $AllowNoGeminiKey) {
        throw @"
Secret '$GeminiSecretName' was not found in Secret Manager for project '$ProjectId'.
Create it first (never put raw API keys in deploy flags):
  echo -n "YOUR_GEMINI_API_KEY" | gcloud secrets create $GeminiSecretName --data-file=- --project=$ProjectId
(In PowerShell:
  [System.IO.File]::WriteAllText("`$env:TEMP\gemini.key", "YOUR_GEMINI_API_KEY")
  gcloud secrets create $GeminiSecretName --data-file="`$env:TEMP\gemini.key" --project=$ProjectId
  Remove-Item "`$env:TEMP\gemini.key"
)
Or pass -AllowNoGeminiKey to deploy in deterministic offline-fallback mode.
"@
    } else {
        Write-Warning "Deploying without GEMINI_API_KEY (-AllowNoGeminiKey). Live Gemini AI & ADK LLM features will use deterministic fallback."
    }

    if (Test-SecretExists $AntigravitySecretName) {
        $secretBindings += "ANTIGRAVITY_API_KEY=${AntigravitySecretName}:latest"
    }

    # Build env vars
    $envPairs = @(
        "ENVIRONMENT=production",
        "PERSISTENCE_BACKEND=$Persistence",
        "SQLITE_DB_PATH=/var/bugforge/control/bugforge.db",
        "PLANE_A_ROOT=/var/bugforge/control",
        "PLANE_B_ROOT=/var/bugforge/workspaces",
        "TEMPLATES_ROOT=/app/templates",
        "ADK_DEFAULT_MODEL=$AdkModel"
    )
    if ($Persistence -eq "gcp") {
        $envPairs += "GCP_PROJECT_ID=$ProjectId"
        $envPairs += "GCS_ARTIFACTS_BUCKET=$GcsBucket"
    }

    $tag = Get-Date -Format "yyyyMMdd-HHmmss"

    if ($Mode -eq "unified") {
        $envPairs += "FRONTEND_DIST_DIR=/app/frontend_dist"
        $image = "$Region-docker.pkg.dev/$ProjectId/$ArtifactRepo/${ServiceName}:$tag"

        if (-not $SkipBuild) {
            Write-Host "`n==> Building & pushing unified container image via Cloud Build: $image" -ForegroundColor Yellow
            Invoke-Gcloud @(
                "builds", "submit",
                "--project=$ProjectId",
                "--region=$Region",
                "--config=deploy/cloudbuild.yaml",
                "--substitutions=_IMAGE=$image",
                "."
            )
        } else {
            $image = "$Region-docker.pkg.dev/$ProjectId/$ArtifactRepo/${ServiceName}:latest"
        }

        Write-Host "`n==> Deploying unified Cloud Run service '$ServiceName'..." -ForegroundColor Yellow
        $deployArgs = @(
            "run", "deploy", $ServiceName,
            "--project=$ProjectId",
            "--region=$Region",
            "--image=$image",
            "--execution-environment=gen2",
            "--port=8080",
            "--cpu=$Cpu",
            "--memory=$Memory",
            "--timeout=3600",
            "--session-affinity",
            "--no-cpu-throttling",
            "--concurrency=20",
            "--min-instances=$MinInstances",
            "--max-instances=$MaxInstances",
            "--set-env-vars=$($envPairs -join ',')",
            "--allow-unauthenticated"
        )
        if ($secretBindings.Count -gt 0) {
            $deployArgs += "--set-secrets=$($secretBindings -join ',')"
        }
        Invoke-Gcloud $deployArgs

        $serviceUrl = (& gcloud run services describe $ServiceName --project $ProjectId --region $Region --format "value(status.url)").Trim()

        Write-Host "`n==> Verifying live /ready probe..." -ForegroundColor Yellow
        $readyResp = Invoke-RestMethod -Uri "$serviceUrl/ready" -Method Get -TimeoutSec 30
        Write-Host "  /ready -> $($readyResp | ConvertTo-Json -Compress)" -ForegroundColor Green

        Write-Host "`n============================================================" -ForegroundColor Green
        Write-Host "  Deployment Complete! (Unified Single-Service Mode)" -ForegroundColor Green
        Write-Host "  App URL           : $serviceUrl" -ForegroundColor White
        Write-Host "  Organizer Console : $serviceUrl/organizer" -ForegroundColor White
        Write-Host "  Candidate Portal  : $serviceUrl/candidate" -ForegroundColor White
        Write-Host "  Health Check      : $serviceUrl/health" -ForegroundColor White
        Write-Host "============================================================`n" -ForegroundColor Green
    } else {
        # Split 2-service deployment
        $backendName = "$ServiceName-backend"
        $frontendName = "$ServiceName-frontend"
        $backendImg = "$Region-docker.pkg.dev/$ProjectId/$ArtifactRepo/${backendName}:$tag"
        $frontendImg = "$Region-docker.pkg.dev/$ProjectId/$ArtifactRepo/${frontendName}:$tag"

        if (-not $SkipBuild) {
            Write-Host "`n==> Building & pushing backend image: $backendImg" -ForegroundColor Yellow
            Invoke-Gcloud @(
                "builds", "submit",
                "--project=$ProjectId",
                "--region=$Region",
                "--config=deploy/cloudbuild.backend.yaml",
                "--substitutions=_IMAGE=$backendImg",
                "."
            )
        }

        Write-Host "`n==> Deploying backend service '$backendName'..." -ForegroundColor Yellow
        $backendArgs = @(
            "run", "deploy", $backendName,
            "--project=$ProjectId",
            "--region=$Region",
            "--image=$backendImg",
            "--execution-environment=gen2",
            "--port=8080",
            "--cpu=$Cpu",
            "--memory=$Memory",
            "--timeout=3600",
            "--session-affinity",
            "--no-cpu-throttling",
            "--concurrency=20",
            "--min-instances=$MinInstances",
            "--max-instances=$MaxInstances",
            "--set-env-vars=$($envPairs -join ',')",
            "--allow-unauthenticated"
        )
        if ($secretBindings.Count -gt 0) {
            $backendArgs += "--set-secrets=$($secretBindings -join ',')"
        }
        Invoke-Gcloud $backendArgs

        $backendUrl = (& gcloud run services describe $backendName --project $ProjectId --region $Region --format "value(status.url)").Trim()

        if (-not $SkipBuild) {
            Write-Host "`n==> Building & pushing frontend image: $frontendImg" -ForegroundColor Yellow
            Invoke-Gcloud @(
                "builds", "submit",
                "--project=$ProjectId",
                "--region=$Region",
                "--config=deploy/cloudbuild.frontend.yaml",
                "--substitutions=_IMAGE=$frontendImg",
                "."
            )
        }

        Write-Host "`n==> Deploying frontend nginx proxy service '$frontendName'..." -ForegroundColor Yellow
        Invoke-Gcloud @(
            "run", "deploy", $frontendName,
            "--project=$ProjectId",
            "--region=$Region",
            "--image=$frontendImg",
            "--port=8080",
            "--cpu=1",
            "--memory=512Mi",
            "--timeout=3600",
            "--session-affinity",
            "--min-instances=$MinInstances",
            "--max-instances=10",
            "--set-env-vars=BACKEND_URL=$backendUrl",
            "--allow-unauthenticated"
        )

        $frontendUrl = (& gcloud run services describe $frontendName --project $ProjectId --region $Region --format "value(status.url)").Trim()
        Write-Host "`n============================================================" -ForegroundColor Green
        Write-Host "  Deployment Complete! (Split 2-Service Mode)" -ForegroundColor Green
        Write-Host "  Frontend URL : $frontendUrl" -ForegroundColor White
        Write-Host "  Backend URL  : $backendUrl" -ForegroundColor White
        Write-Host "============================================================`n" -ForegroundColor Green
    }
} finally {
    Pop-Location
}
