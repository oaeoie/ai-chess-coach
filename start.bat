@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo [안내] .env 파일을 생성했습니다. Gemini 해설을 쓰려면 .env에 GEMINI_API_KEY를 입력해 주세요.
)

set "PYTHON_EXE="
if exist "runtime\python\python.exe" (
    set "PYTHON_EXE=%~dp0runtime\python\python.exe"
) else if exist "backend\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0backend\.venv\Scripts\python.exe"
)

if "%PYTHON_EXE%"=="" (
    echo [안내] Python 런타임을 찾지 못했습니다.
    echo - GitHub Releases의 ai-chess-coach-windows.zip을 받으시거나,
    echo - README.md 안내에 따라 backend\.venv를 먼저 생성해 주세요.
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

set "PYTHONUTF8=1"
set "PYTHONPATH=%~dp0backend"
cd /d "%~dp0backend"
"%PYTHON_EXE%" -m uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8000
