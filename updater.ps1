param(
    [switch]$Auto,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = $PSScriptRoot
$defaultRepo = "oaeoie/ai-chess-coach"
$defaultTag = "latest"
$defaultAsset = "ai-chess-coach-windows.zip"

function Get-AutoUpdateEnabled {
    $envFile = Join-Path $root ".env"
    if (-not (Test-Path $envFile)) {
        return $true
    }
    foreach ($line in Get-Content -Path $envFile -Encoding UTF8) {
        $trimmed = $line.Trim()
        if ($trimmed -match "^AUTO_UPDATE\s*=\s*(.+)$") {
            $val = $Matches[1].Trim().ToLowerInvariant()
            if ($val -in @("0", "false", "no", "off")) {
                return $false
            }
            return $true
        }
    }
    return $true
}

if ($Auto -and -not $Force) {
    if (-not (Get-AutoUpdateEnabled)) {
        exit 0
    }
    # Skip automatic overwrite inside a developer git checkout without VERSION.json
    if ((Test-Path (Join-Path $root ".git")) -and -not (Test-Path (Join-Path $root "VERSION.json"))) {
        exit 0
    }
}

$localVersionPath = Join-Path $root "VERSION.json"
$localVersion = $null
if (Test-Path $localVersionPath) {
    try {
        $localVersion = Get-Content -Path $localVersionPath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        $localVersion = $null
    }
}

$repo = if ($localVersion -and $localVersion.repo) { [string]$localVersion.repo } else { $defaultRepo }
$tag = if ($localVersion -and $localVersion.release_tag) { [string]$localVersion.release_tag } else { $defaultTag }
$versionUrl = "https://github.com/$repo/releases/download/$tag/version.json"

Write-Host "[업데이트] 최신 버전 확인 중..." -ForegroundColor Cyan

$remoteVersion = $null
try {
    $remoteVersion = Invoke-RestMethod -Uri $versionUrl -UseBasicParsing -TimeoutSec 4 -Headers @{ "User-Agent" = "ai-chess-coach-updater" }
} catch {
    if ($Auto -and -not $Force) {
        Write-Host "[업데이트] 오프라인이거나 확인에 실패해 현재 버전으로 바로 시작합니다." -ForegroundColor DarkGray
        exit 0
    }
    Write-Host "[오류] 업데이트 정보를 가져오지 못했습니다: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

$remoteCommit = [string]$remoteVersion.commit
$remoteShort = if ($remoteVersion.short_sha) { [string]$remoteVersion.short_sha } else { $remoteCommit.Substring(0, [Math]::Min(7, $remoteCommit.Length)) }
$localCommit = if ($localVersion -and $localVersion.commit) { [string]$localVersion.commit } else { "" }

if (-not $remoteCommit) {
    if ($Auto -and -not $Force) { exit 0 }
    Write-Host "[오류] 원격 version.json 형식이 올바르지 않습니다." -ForegroundColor Red
    exit 1
}

if (-not $Force -and $localCommit -and ($localCommit -eq $remoteCommit)) {
    Write-Host "[업데이트] 이미 최신 버전입니다 ($remoteShort)." -ForegroundColor DarkGray
    exit 0
}

$assetName = if ($remoteVersion.asset_name) { [string]$remoteVersion.asset_name } else { $defaultAsset }
$zipUrl = "https://github.com/$repo/releases/download/$tag/$assetName"

Write-Host "[업데이트] 새 버전($remoteShort)을 발견했습니다! 자동으로 내려받는 중..." -ForegroundColor Yellow

$tmpDir = Join-Path $root "_update_tmp"
$zipFile = Join-Path $tmpDir "release.zip"
$extractDir = Join-Path $tmpDir "extracted"

try {
    if (Test-Path $tmpDir) { Remove-Item -Recurse -Force $tmpDir }
    New-Item -ItemType Directory -Force -Path $extractDir | Out-Null

    Invoke-WebRequest -Uri $zipUrl -OutFile $zipFile -UseBasicParsing -TimeoutSec 300 -Headers @{ "User-Agent" = "ai-chess-coach-updater" }

    Write-Host "[업데이트] 압축을 풀고 검증하는 중..." -ForegroundColor Cyan
    Expand-Archive -Path $zipFile -DestinationPath $extractDir -Force

    if (-not (Test-Path (Join-Path $extractDir "backend\app\main.py")) -or -not (Test-Path (Join-Path $extractDir "backend\static\index.html"))) {
        throw "다운로드한 업데이트 파일이 완전하지 않습니다."
    }

    # 1. Replace backend/app, backend/static, and backend/pyproject.toml (never touch data/ or .env)
    New-Item -ItemType Directory -Force -Path (Join-Path $root "backend") | Out-Null
    foreach ($sub in @("backend\app", "backend\static")) {
        $src = Join-Path $extractDir $sub
        $dst = Join-Path $root $sub
        if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
        Copy-Item -Path $src -Destination $dst -Recurse -Force
    }
    if (Test-Path (Join-Path $extractDir "backend\pyproject.toml")) {
        Copy-Item -Path (Join-Path $extractDir "backend\pyproject.toml") -Destination (Join-Path $root "backend\pyproject.toml") -Force
    }

    # 2. Update Stockfish binary if included
    $srcSf = Join-Path $extractDir "bin\stockfish.exe"
    if (Test-Path $srcSf) {
        New-Item -ItemType Directory -Force -Path (Join-Path $root "bin") | Out-Null
        Copy-Item -Path $srcSf -Destination (Join-Path $root "bin\stockfish.exe") -Force
    }

    # 3. Smart runtime/python update: preserve existing runtime (including Maia-2!) when deps_hash is unchanged
    $localDepsHash = if ($localVersion -and $localVersion.deps_hash) { [string]$localVersion.deps_hash } else { "" }
    $remoteDepsHash = if ($remoteVersion.deps_hash) { [string]$remoteVersion.deps_hash } else { "" }
    $runtimePyExe = Join-Path $root "runtime\python\python.exe"
    $srcRuntime = Join-Path $extractDir "runtime\python"
    $needRuntimeUpdate = (-not (Test-Path $runtimePyExe)) -or (-not $localDepsHash) -or ($localDepsHash -ne $remoteDepsHash)

    if ($needRuntimeUpdate -and (Test-Path $srcRuntime)) {
        Write-Host "[업데이트] Python 런타임 의존성이 변경되어 runtime\python을 업데이트합니다..." -ForegroundColor Cyan
        New-Item -ItemType Directory -Force -Path (Join-Path $root "runtime") | Out-Null
        $dstRuntime = Join-Path $root "runtime\python"
        if (Test-Path $dstRuntime) { Remove-Item -Recurse -Force $dstRuntime }
        Copy-Item -Path $srcRuntime -Destination $dstRuntime -Recurse -Force
        if (Test-Path (Join-Path $root "data\.maia_installed")) {
            Write-Host "[안내] Python 런타임이 교체되었습니다. Maia-2를 사용 중이라면 install_maia.bat을 한 번 다시 실행해 주세요." -ForegroundColor Yellow
        }
    } else {
        Write-Host "[업데이트] Python 의존성이 동일해 기존 런타임(Maia-2 포함)을 그대로 유지합니다." -ForegroundColor DarkGray
    }

    # 4. Update root scripts, docs, and VERSION.json (never overwrite .env or data/)
    foreach ($fileName in @("start.ps1", "updater.ps1", "update.bat", "install_maia.bat", ".env.example", "README.md", "VERSION.json")) {
        $srcFile = Join-Path $extractDir $fileName
        if (Test-Path $srcFile) {
            Copy-Item -Path $srcFile -Destination (Join-Path $root $fileName) -Force
        }
    }
    $srcStartBat = Join-Path $extractDir "start.bat"
    $dstStartBat = Join-Path $root "start.bat"
    if (Test-Path $srcStartBat) {
        $sameBat = $false
        if (Test-Path $dstStartBat) {
            $sameBat = ((Get-FileHash $srcStartBat -Algorithm SHA256).Hash -eq (Get-FileHash $dstStartBat -Algorithm SHA256).Hash)
        }
        if (-not $sameBat) {
            Copy-Item -Path $srcStartBat -Destination $dstStartBat -Force
        }
    }

    Write-Host "[업데이트] $remoteShort 버전으로 업데이트 완료! (.env 및 레퍼토리 DB 유지)" -ForegroundColor Green
    exit 10
} catch {
    if ($Auto -and -not $Force) {
        Write-Host "[업데이트] 자동 업데이트 중 문제가 발생해 기존 버전으로 시작합니다: $($_.Exception.Message)" -ForegroundColor Yellow
        exit 0
    }
    Write-Host "[오류] 업데이트 적용 실패: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if (Test-Path $tmpDir) {
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $tmpDir
    }
}
