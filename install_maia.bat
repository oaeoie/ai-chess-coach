@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PYTHON_EXE="
if exist "runtime\python\python.exe" (
    set "PYTHON_EXE=%~dp0runtime\python\python.exe"
) else if exist "backend\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0backend\.venv\Scripts\python.exe"
)

if "%PYTHON_EXE%"=="" (
    echo [오류] Python 런타임을 찾지 못했습니다.
    pause
    exit /b 1
)

echo [1/2] CPU용 PyTorch를 설치합니다 (약 200MB, 인터넷 연결 필요)...
"%PYTHON_EXE%" -m pip install --no-cache-dir --no-warn-script-location --index-url https://download.pytorch.org/whl/cpu "torch>=2.8,<2.9"
if errorlevel 1 (
    echo [안내] 기본 인덱스로 재시도합니다...
)

echo [2/2] Maia-2 인간 예측 엔진을 설치합니다...
"%PYTHON_EXE%" -m pip install --no-cache-dir --no-warn-script-location --no-build-isolation maia2
if errorlevel 1 (
    echo [오류] Maia-2 설치 중 문제가 발생했습니다. 위 메시지를 확인해 주세요.
    pause
    exit /b 1
)

if not exist "data" mkdir "data"
echo installed> "data\.maia_installed"

echo.
echo [완료] Maia-2 설치가 끝났습니다! 이제 start.bat을 실행해 주세요.
pause
