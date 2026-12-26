@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo [안내] .env 파일을 생성했습니다. Gemini 해설을 쓰려면 .env에 GEMINI_API_KEY를 입력해 주세요.
)

if not exist "backend\.venv\Scripts\python.exe" (
    echo [안내] Python 가상환경이 없습니다. README.md의 초기 설치 단계를 먼저 실행해 주세요.
    pause
    exit /b 1
)

if not exist "backend\static\index.html" (
    echo [안내] 프론트엔드 빌드가 없습니다. frontend 폴더에서 "npm install && npm run build"를 먼저 실행해 주세요.
    pause
    exit /b 1
)

echo AI 체스 코치를 시작합니다: http://127.0.0.1:8000
powershell -NoProfile -WindowStyle Hidden -Command "for ($i=0; $i -lt 40; $i++) { try { $r = Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/api/health -TimeoutSec 1; if ($r.StatusCode -eq 200) { Start-Process 'http://127.0.0.1:8000'; break } } catch {}; Start-Sleep -Milliseconds 300 }" &

cd backend
.venv\Scripts\python.exe -m uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8000
