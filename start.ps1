param(
    [switch]$SkipUpdate
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $SkipUpdate) {
    $updater = Join-Path $PSScriptRoot "updater.ps1"
    if (Test-Path $updater) {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $updater -Auto
        if ($LASTEXITCODE -eq 10) {
            Write-Host "[업데이트] 새 버전으로 앱을 시작합니다..." -ForegroundColor Green
            & (Join-Path $PSScriptRoot "start.ps1") -SkipUpdate
            exit $LASTEXITCODE
        }
    }
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[안내] .env 파일을 생성했습니다. Gemini 해설을 쓰려면 .env에 GEMINI_API_KEY를 입력해 주세요." -ForegroundColor Yellow
}

$portablePy = Join-Path $PSScriptRoot "runtime\python\python.exe"
$venvPy = Join-Path $PSScriptRoot "backend\.venv\Scripts\python.exe"

if (Test-Path $portablePy) {
    $pythonExe = $portablePy
} elseif (Test-Path $venvPy) {
    $pythonExe = $venvPy
} else {
    Write-Host "[안내] Python 런타임(runtime\python 또는 backend\.venv)을 찾지 못했습니다. README.md를 확인해 주세요." -ForegroundColor Red
    exit 1
}

$staticIndex = Join-Path $PSScriptRoot "backend\static\index.html"
if (-not (Test-Path $staticIndex)) {
    Write-Host "[안내] 프론트엔드 빌드가 없습니다. frontend 폴더에서 'npm install && npm run build'를 먼저 실행해 주세요." -ForegroundColor Red
    exit 1
}

Write-Host "AI 체스 코치를 시작합니다: http://127.0.0.1:8000" -ForegroundColor Green

Start-Job -ScriptBlock {
    for ($i = 0; $i -lt 40; $i++) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8000/api/health" -TimeoutSec 1
            if ($r.StatusCode -eq 200) {
                Start-Process "http://127.0.0.1:8000"
                break
            }
        } catch {}
        Start-Sleep -Milliseconds 300
    }
} | Out-Null

$env:PYTHONUTF8 = "1"
$env:PYTHONPATH = Join-Path $PSScriptRoot "backend"
Set-Location (Join-Path $PSScriptRoot "backend")
& $pythonExe -m uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8000
