param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root '.venv/Scripts/python.exe'
$settingsFile = Join-Path $root '.env'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Create the project .venv and install backend/requirements.txt first.'
}
if (-not (Test-Path -LiteralPath $settingsFile -PathType Leaf)) {
    throw 'Create the project .env with POSTGRES_PASSWORD before starting the API.'
}

$settings = @{}
foreach ($line in Get-Content -LiteralPath $settingsFile) {
    if ($line -match '^([A-Z][A-Z0-9_]*)=(.*)$') {
        $settings[$Matches[1]] = $Matches[2].Trim()
    }
}
if (-not $settings.POSTGRES_PASSWORD) {
    throw 'Set POSTGRES_PASSWORD in the project .env before starting the API.'
}

$password = [uri]::EscapeDataString($settings.POSTGRES_PASSWORD)
$env:DATABASE_URL = "postgresql+pg8000://urbanmind:$password@127.0.0.1:5432/urbanmind"
foreach ($name in 'REPORT_JWT_SECRET', 'REPORT_PHOTO_STORAGE', 'CLOUDINARY_CLOUD_NAME',
    'CLOUDINARY_API_KEY', 'CLOUDINARY_API_SECRET', 'ENABLE_LOCAL_PM25_SAMPLE',
    'OPENAQ_API_KEY', 'REPORT_EMBEDDING_MODEL_PATH', 'LLM_PROVIDER', 'LLM_MODEL', 'GEMINI_API_KEY', 'TESSDATA_PREFIX',
    'APP_ENV', 'APP_PUBLIC_ORIGIN', 'ACCOUNT_CRYPTO_KEY', 'ACCOUNT_LOCAL_MAIL_DIR', 'ACCOUNT_MAIL_FROM',
    'BREVO_API_KEY',
    'GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET') {
    if ($settings.ContainsKey($name)) {
        [Environment]::SetEnvironmentVariable($name, $settings[$name], 'Process')
    }
}

Push-Location -LiteralPath $root
try {
    & $python -m uvicorn backend.main:create_app --factory --host 127.0.0.1 --port $Port
    $apiExit = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $apiExit
