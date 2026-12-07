# 이음노트 윈도 설치 파일 만들기 (F16 · F16-b) — 개발 PC에서 한 번. PowerShell에서 저장소 어디서든:
#   powershell -ExecutionPolicy Bypass -File deploy\windows\build_release.ps1 [-Version 2026.11.05] [-Zip] [-SkipBuild] [-InstallerOnly]
# 결과: release\ieumnote-setup-<버전>.exe (Inno Setup 6.3 이상 또는 7 필요 — https://jrsoftware.org/isdl.php) · 묶음 폴더 release\ieumnote-win-<버전>\ · (-Zip) 같은 이름의 zip.
# 묶음 = 코드 + 자료 폴더(data) + 빌드한 화면 + 내장 파이썬(python.org 임베더블 3.12 + requirements.txt 패키지) + AI 엔진(llama.cpp 서버, F16-d) + 부팅 파일(ieumnote.py). 상담사 PC엔 파이썬 · 올라마를 따로 깔지 않는다.
# F16-b: 실행기(tkinter)가 없어져 tcl/tk를 넣지 않는다 — 묶음이 더 작다.
# DB · .env · 백업 · 음성 · 모델은 넣지 않는다(학교 자료는 설치한 PC의 %LOCALAPPDATA%\ieumnote 에 생긴다).
# -SkipBuild: frontend\dist 가 최신이면 npm run build 생략. -InstallerOnly: 이미 만든 묶음 폴더로 설치 파일만 다시(Inno Setup을 나중에 깔았을 때) — -Version 을 안 주면 가장 최근 묶음 폴더.
# 내장 파이썬 zip은 release\cache 에 한 번만 받는다.
param(
    [string]$Version = (Get-Date -Format "yyyy.MM.dd"),
    [switch]$Zip,
    [switch]$SkipBuild,
    [switch]$InstallerOnly
)
$ErrorActionPreference = "Stop"
$PyVersion = "3.12.10"
$PyMd5 = "fe8ef205f2e9c3ba44d0cf9954e1abd3"   # python.org/downloads/release/python-31210 의 'Windows embeddable package (64-bit)' MD5
$LlamaTag = "b12142"                                # llama.cpp 릴리스(2026-11-06) — github.com/ggml-org/llama.cpp/releases
$LlamaSha = "93662f543833e6b2965305d92e4aba44166bb9cc9b76d55fff0d731508765c91"   # llama-b12142-bin-win-cpu-x64.zip (24.7MB) — 릴리스 자산의 digest
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$out = Join-Path $repo "release\ieumnote-win-$Version"
$venvPy = Join-Path $repo "backend\.venv\Scripts\python.exe"
$commit = (git -C $repo rev-parse --short HEAD)
if ($InstallerOnly -and -not $PSBoundParameters.ContainsKey("Version")) {
    # -Version 없이 -InstallerOnly 만 주면 가장 최근에 만든 묶음 폴더를 쓴다(날짜가 바뀐 뒤 돌릴 때 어제 폴더를 찾지 못하는 일 방지)
    $latest = Get-ChildItem (Join-Path $repo "release") -Directory -Filter "ieumnote-win-*" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($latest) {
        $Version = $latest.Name.Substring("ieumnote-win-".Length)
        $out = $latest.FullName
    }
}

if ($InstallerOnly) {
    if (-not (Test-Path (Join-Path $out "python\python.exe"))) { throw "묶음 폴더가 없습니다($out) — -InstallerOnly 없이 먼저 만드세요" }
    Write-Host "1~5) 건너뜀 — 있는 묶음 폴더로 설치 파일만: $out"
} else {
    if (-not (Test-Path $venvPy)) { throw "backend\.venv 가 없습니다 — 개발 환경부터 만드세요" }
    $baseVersion = (& $venvPy -c "import sys; print('%d.%d' % sys.version_info[:2])").Trim()
    if ($baseVersion -ne "3.12") { throw "backend\.venv 의 파이썬이 3.12가 아닙니다($baseVersion) — 내장 파이썬 3.12와 같아야 패키지가 맞습니다" }

    Write-Host "1) 화면 빌드 — frontend: npm run build"
    if (-not $SkipBuild) {
        Push-Location (Join-Path $repo "frontend")
        try {
            npm run build
            if ($LASTEXITCODE -ne 0) { throw "npm run build 실패" }
        } finally { Pop-Location }
    }
    if (-not (Test-Path (Join-Path $repo "frontend\dist\index.html"))) { throw "frontend\dist\index.html 이 없습니다" }

    Write-Host "2) 묶음 폴더 — $out"
    if (Test-Path $out) { Remove-Item -Recurse -Force $out }
    New-Item -ItemType Directory -Force (Join-Path $out "backend") | Out-Null
    foreach ($name in @("app", "alembic")) {
        robocopy (Join-Path $repo "backend\$name") (Join-Path $out "backend\$name") /E /XD __pycache__ .pytest_cache /NFL /NDL /NJH /NJS | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "복사 실패: backend\$name" }
    }
    # 자료 폴더 (F25-d): 기본 제공 검사(data\assessments), 나이스 분류 목록, 공휴일 표. 서버는 backend 옆의 data 폴더에서 읽는다.
    # 이 폴더가 없으면 서버가 시작할 때 검사 정의를 읽지 못해 서지 않는다(F18-b부터. 전에는 묶음에 넣지 않았다)
    robocopy (Join-Path $repo "data") (Join-Path $out "data") /E /NFL /NDL /NJH /NJS | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "복사 실패: data" }
    foreach ($need in @("data\assessments\phq_a.json", "data\neis_types.json", "data\holidays.json")) {
        if (-not (Test-Path (Join-Path $out $need))) { throw "묶음에 자료 파일이 없습니다: $need" }
    }
    Copy-Item (Join-Path $repo "backend\alembic.ini") (Join-Path $out "backend")
    Copy-Item (Join-Path $repo "backend\requirements.txt") (Join-Path $out "backend")
    Copy-Item (Join-Path $repo "backend\.env.example") (Join-Path $out "backend")
    New-Item -ItemType Directory -Force (Join-Path $out "frontend") | Out-Null
    robocopy (Join-Path $repo "frontend\dist") (Join-Path $out "frontend\dist") /E /NFL /NDL /NJH /NJS | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "복사 실패: frontend\dist" }
    foreach ($name in @("ieumnote.py", "install.ps1", "README.md", "ieumnote.bat", "ieumnote.ico")) {
        Copy-Item (Join-Path $PSScriptRoot $name) $out
    }
    Set-Content -Path (Join-Path $out "VERSION") -Value "$Version $commit" -Encoding ascii

    Write-Host "3) 내장 파이썬 $PyVersion — python\"
    $cache = Join-Path $repo "release\cache"
    New-Item -ItemType Directory -Force $cache | Out-Null
    $zipFile = Join-Path $cache "python-$PyVersion-embed-amd64.zip"
    if (-not (Test-Path $zipFile)) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-embed-amd64.zip" -OutFile $zipFile
    }
    $md5 = (Get-FileHash -Algorithm MD5 $zipFile).Hash.ToLower()
    if ($md5 -ne $PyMd5) {
        Remove-Item -Force $zipFile
        throw "내장 파이썬 zip의 MD5가 다릅니다($md5) — 받은 파일을 지웠으니 다시 실행하세요"
    }
    $py = Join-Path $out "python"
    Expand-Archive -Path $zipFile -DestinationPath $py
    # 경로 파일(._pth): 표준 라이브러리 zip · 이 폴더 · Lib\site-packages(패키지) · ..\backend(app · alembic) · import site
    Set-Content -Path (Join-Path $py "python312._pth") -Value @("python312.zip", ".", "Lib\site-packages", "..\backend", "import site") -Encoding ascii

    Write-Host "4) 패키지 — requirements.txt 를 python\Lib\site-packages 에 (wheel만, 수백 MB — 몇 분)"
    $site = Join-Path $py "Lib\site-packages"
    New-Item -ItemType Directory -Force $site | Out-Null
    & $venvPy -m pip install -r (Join-Path $repo "backend\requirements.txt") --target $site --only-binary=:all: --no-warn-script-location --disable-pip-version-check --quiet
    if ($LASTEXITCODE -ne 0) { throw "pip install --target 실패" }
    if (Test-Path (Join-Path $site "bin")) { Remove-Item -Recurse -Force (Join-Path $site "bin") }   # --target 이 만드는 명령 스크립트 — 안 쓴다
    Get-ChildItem $site -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

    Write-Host "4-b) AI 엔진 — llama.cpp 서버(MIT) $LlamaTag → llama\"
    $llamaZip = Join-Path $cache "llama-$LlamaTag-bin-win-cpu-x64.zip"
    if (-not (Test-Path $llamaZip)) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri "https://github.com/ggml-org/llama.cpp/releases/download/$LlamaTag/llama-$LlamaTag-bin-win-cpu-x64.zip" -OutFile $llamaZip
    }
    $llamaHash = (Get-FileHash -Algorithm SHA256 $llamaZip).Hash.ToLower()
    if ($llamaHash -ne $LlamaSha) {
        Remove-Item -Force $llamaZip
        throw "llama.cpp zip의 SHA-256이 다릅니다($llamaHash) — 받은 파일을 지웠으니 다시 실행하세요"
    }
    $llamaDir = Join-Path $out "llama"
    Expand-Archive -Path $llamaZip -DestinationPath $llamaDir
    if (-not (Test-Path (Join-Path $llamaDir "llama-server.exe"))) {
        $nested = Get-ChildItem $llamaDir -Recurse -Filter "llama-server.exe" | Select-Object -First 1
        if (-not $nested) { throw "llama-server.exe 가 zip 안에 없습니다" }
        Get-ChildItem $nested.DirectoryName | Move-Item -Destination $llamaDir -Force
    }
    Get-ChildItem $llamaDir -Filter "*.exe" | Where-Object { $_.Name -ne "llama-server.exe" } | Remove-Item -Force   # 서버만 쓴다(cli · quantize 등은 뺀다)

    Write-Host "5) 내장 파이썬 확인"
    Push-Location (Join-Path $out "backend")
    try {
        & (Join-Path $py "python.exe") -c "import sqlite3, ctypes, fastapi, uvicorn, alembic, sqlalchemy, cryptography, argon2, jwt, faster_whisper, huggingface_hub, cv2, openpyxl, app, app.profiles; print('embedded python ok — fastapi', fastapi.__version__)"
        if ($LASTEXITCODE -ne 0) { throw "내장 파이썬이 패키지를 못 읽습니다 — 위 오류를 보세요" }
    } finally {
        Pop-Location
    }
}

Write-Host "6) 설치 파일 — Inno Setup"
# 컴파일러 찾기: 설치가 등록한 .iss 연결(레지스트리) → 흔한 폴더(6 · 7, 64비트 · 32비트 · 사용자 설치)
$iscc = $null
foreach ($hive in @("HKLM:", "HKCU:")) {
    try {
        $command = (Get-ItemProperty -Path "$hive\SOFTWARE\Classes\InnoSetupScriptFile\shell\Compile\command" -ErrorAction Stop).'(default)'
        if ($command -match '^"([^"]+)"') {
            $candidate = Join-Path (Split-Path -Parent $Matches[1]) "ISCC.exe"
            if (Test-Path $candidate) { $iscc = $candidate; break }
        }
    } catch { }
}
if (-not $iscc) {
    $candidates = @()
    foreach ($ver in @("7", "6")) {
        $candidates += "${env:ProgramFiles}\Inno Setup $ver\ISCC.exe"
        $candidates += "${env:ProgramFiles(x86)}\Inno Setup $ver\ISCC.exe"
        $candidates += "${env:LOCALAPPDATA}\Programs\Inno Setup $ver\ISCC.exe"
    }
    $iscc = $candidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
}
if ($iscc) {
    Write-Host "컴파일러: $iscc"
    & $iscc /Q "/DAppVersion=$Version" "/DStageDir=$out" "/DOutDir=$(Join-Path $repo 'release')" (Join-Path $PSScriptRoot "setup.iss")
    if ($LASTEXITCODE -ne 0) { throw "ISCC 실패(위 메시지)" }
    Write-Host "설치 파일: release\ieumnote-setup-$Version.exe"
} else {
    Write-Host "Inno Setup이 없어 설치 파일은 건너뜁니다 — https://jrsoftware.org/isdl.php 에서 설치한 뒤 -InstallerOnly 로 다시 실행하세요."
}

if ($Zip) {
    Write-Host "7) zip (설치 파일을 못 쓰는 PC용 — install.ps1 로 바로가기만)"
    if (Test-Path "$out.zip") { Remove-Item -Force "$out.zip" }
    Compress-Archive -Path $out -DestinationPath "$out.zip"
    Write-Host "zip: $out.zip"
}
Write-Host "끝 (버전 $Version, 커밋 $commit) — 묶음 폴더 $out"
