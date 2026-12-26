$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[안내] .env 파일을 생성했습니다. Gemini 해설을 쓰려면 .env에 GEMINI_API_KEY를 입력해 주세요." -ForegroundColor Yellow
}

$pythonExe = Join-Path $PSScriptRoot "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) {
    Write-Host "[안내] backend\.venv가 없습니다. README.md의 설치 단계를 먼저 실행해 주세요." -ForegroundColor Red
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

Set-Location (Join-Path $PSScriptRoot "backend")
& $pythonExe -m uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8000
