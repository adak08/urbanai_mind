param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000,
    [switch]$DeliverAccountMail
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Create the project .venv and install backend/requirements.txt first.'
}
Push-Location -LiteralPath $root
try {
    if ($DeliverAccountMail) {
        & $python -m scripts.manage_accounts deliver --development-only
    } else {
        & $python -m uvicorn backend.src.main:create_app --factory --host 127.0.0.1 --port $Port
    }
    $apiExit = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $apiExit
