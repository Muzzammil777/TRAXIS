$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv-models\Scripts\python.exe'
$worker = Join-Path $PSScriptRoot 'camera_worker.py'
$api = 'https://traxis-muzzammil-api-u7rr.onrender.com'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Host 'Camera worker environment is missing. Set up .venv-models using README.md.'
    exit 1
}
if (-not (Test-Path -LiteralPath $worker -PathType Leaf)) {
    Write-Host 'camera_worker.py is missing. Run this launcher from the TRAXIS checkout.'
    exit 1
}

$secret = Read-Host 'Paste TRAXIS_INGEST_TOKEN from the Render API service and press Enter' -AsSecureString
$env:TRAXIS_INGEST_TOKEN = [System.Net.NetworkCredential]::new('', $secret).Password.Trim()
$secret.Dispose()

try {
    if (-not $env:TRAXIS_INGEST_TOKEN) {
        Write-Host 'No token was entered. Open the launcher again and paste the token at the prompt.'
        exit 1
    }

    Write-Host 'Checking Render camera worker access...'
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "$api/api/agent/cameras" `
            -Headers @{ Authorization = "Bearer $env:TRAXIS_INGEST_TOKEN" } `
            -MaximumRedirection 0 -TimeoutSec 75
        if ([int]$response.StatusCode -ne 200) {
            Write-Host "The Render API returned HTTP $([int]$response.StatusCode)."
            exit 1
        }
    } catch {
        if (-not $_.Exception.Response) {
            Write-Host 'Could not reach the Render API. Check your internet connection and try again.'
        } elseif ([int]$_.Exception.Response.StatusCode -eq 401) {
            Write-Host 'Render rejected the token (HTTP 401). Copy TRAXIS_INGEST_TOKEN from the deployed API service.'
        } elseif ([int]$_.Exception.Response.StatusCode -eq 503) {
            Write-Host 'The API is starting or its database is unavailable. Check /api/ready and the deployed schema.'
        } else {
            Write-Host "The Render API returned HTTP $([int]$_.Exception.Response.StatusCode)."
        }
        exit 1
    }

    Write-Host 'Render accepted the token. Starting the camera worker...'
    $env:TRAXIS_CAMERA_SPOOL = Join-Path $repo 'data\evidence\pending-render'
    & $python -u $worker --api $api --wait-for-api 60
    exit $LASTEXITCODE
} finally {
    Remove-Item Env:TRAXIS_INGEST_TOKEN -ErrorAction SilentlyContinue
}
