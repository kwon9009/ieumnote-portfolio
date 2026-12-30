# Windows 설치 파일을 만든다.
#   powershell -ExecutionPolicy Bypass -File deploy\windows\build_release.ps1 [-Version 2026.11.05] [-Zip] [-SkipBuild] [-InstallerOnly]
#
# release\ieumnote-win-<버전>에 코드, 빌드한 화면, 내장 파이썬, AI 엔진을 모은 뒤 release\ieumnote-setup-<버전>.exe로 묶는다.
# 설치 파일을 만들려면 Inno Setup 6.3 이상이 필요하다 (https://jrsoftware.org/isdl.php)
#   -SkipBuild      frontend\dist를 다시 빌드하지 않는다
#   -InstallerOnly  이미 모은 폴더로 설치 파일만 다시 만든다. -Version이 없으면 가장 최근 폴더를 쓴다
#   -Zip            같은 내용을 zip으로도 만든다
param(
    [string]$Version = (Get-Date -Format "yyyy.MM.dd"),
    [switch]$Zip,
    [switch]$SkipBuild,
    [switch]$InstallerOnly
)
$ErrorActionPreference = "Stop"
$PyVersion = "3.12.10"
$PyMd5 = "fe8ef205f2e9c3ba44d0cf9954e1abd3"  # python.org에 공개된 'Windows embeddable package (64-bit)'의 MD5
$LlamaTag = "b12142"
$LlamaSha = "93662f543833e6b2965305d92e4aba44166bb9cc9b76d55fff0d731508765c91"  # llama-b12142-bin-win-cpu-x64.zip
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$out = Join-Path $repo "release\ieumnote-win-$Version"
$venvPy = Join-Path $repo "backend\.venv\Scripts\python.exe"
$commit = (git -C $repo rev-parse --short HEAD)
if ($InstallerOnly -and -not $PSBoundParameters.ContainsKey("Version")) {
    $latest = Get-ChildItem (Join-Path $repo "release") -Directory -Filter "ieumnote-win-*" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($latest) {
        $Version = $latest.Name.Substring("ieumnote-win-".Length)
        $out = $latest.FullName
    }
}

if ($InstallerOnly) {
    if (-not (Test-Path (Join-Path $out "python\python.exe"))) { throw "묶음 폴더가 없습니다($out). -InstallerOnly 없이 먼저 실행하세요." }
    Write-Host "이미 있는 묶음 폴더를 씁니다: $out"
} else {
    if (-not (Test-Path $venvPy)) { throw "backend\.venv가 없습니다. 개발 환경부터 만드세요." }
    $baseVersion = (& $venvPy -c "import sys; print('%d.%d' % sys.version_info[:2])").Trim()
    if ($baseVersion -ne "3.12") { throw "backend\.venv의 파이썬이 3.12가 아닙니다($baseVersion). 내장 파이썬과 버전이 같아야 합니다." }

    Write-Host "1) 화면 빌드"
    if (-not $SkipBuild) {
        Push-Location (Join-Path $repo "frontend")
        try {
            npm run build
            if ($LASTEXITCODE -ne 0) { throw "npm run build 실패" }
        } finally { Pop-Location }
    }
    if (-not (Test-Path (Join-Path $repo "frontend\dist\index.html"))) { throw "frontend\dist\index.html이 없습니다." }

    Write-Host "2) 묶음 폴더: $out"
    if (Test-Path $out) { Remove-Item -Recurse -Force $out }
    New-Item -ItemType Directory -Force (Join-Path $out "backend") | Out-Null
    foreach ($name in @("app", "alembic", "data")) {
        robocopy (Join-Path $repo "backend\$name") (Join-Path $out "backend\$name") /E /XD __pycache__ .pytest_cache /NFL /NDL /NJH /NJS | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "복사 실패: backend\$name" }
    }
    # 자료 파일이 빠지면 설치한 PC에서 서버가 켜지지 않는다
    foreach ($need in @("backend\data\assessments\phq_a.json", "backend\data\neis_types.json", "backend\data\holidays.json")) {
        if (-not (Test-Path (Join-Path $out $need))) { throw "묶음에 자료 파일이 없습니다: $need" }
    }
    Copy-Item (Join-Path $repo "backend\alembic.ini") (Join-Path $out "backend")
    Copy-Item (Join-Path $repo "backend\requirements.txt"), (Join-Path $repo "backend\requirements-stt.txt") (Join-Path $out "backend")
    Copy-Item (Join-Path $repo "backend\.env.example") (Join-Path $out "backend")
    New-Item -ItemType Directory -Force (Join-Path $out "frontend") | Out-Null
    robocopy (Join-Path $repo "frontend\dist") (Join-Path $out "frontend\dist") /E /NFL /NDL /NJH /NJS | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "복사 실패: frontend\dist" }
    foreach ($name in @("ieumnote.py", "install.ps1", "README.md", "ieumnote.bat", "ieumnote.ico")) {
        Copy-Item (Join-Path $PSScriptRoot $name) $out
    }
    Set-Content -Path (Join-Path $out "VERSION") -Value "$Version $commit" -Encoding ascii

    Write-Host "3) 내장 파이썬 $PyVersion"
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
        throw "내장 파이썬 zip의 MD5가 다릅니다($md5). 받은 파일을 지웠으니 다시 실행하세요."
    }
    $py = Join-Path $out "python"
    Expand-Archive -Path $zipFile -DestinationPath $py
    # 임베더블 파이썬은 ._pth에 적힌 경로에서만 모듈을 찾는다
    Set-Content -Path (Join-Path $py "python312._pth") -Value @("python312.zip", ".", "Lib\site-packages", "..\backend", "import site") -Encoding ascii

    Write-Host "4) 패키지 설치 (몇 분 걸립니다)"
    $site = Join-Path $py "Lib\site-packages"
    New-Item -ItemType Directory -Force $site | Out-Null
    & $venvPy -m pip install -r (Join-Path $repo "backend\requirements-stt.txt") --target $site --only-binary=:all: --no-warn-script-location --disable-pip-version-check --quiet
    if ($LASTEXITCODE -ne 0) { throw "패키지 설치 실패" }
    if (Test-Path (Join-Path $site "bin")) { Remove-Item -Recurse -Force (Join-Path $site "bin") }
    Get-ChildItem $site -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

    Write-Host "5) AI 엔진 (llama.cpp $LlamaTag)"
    $llamaZip = Join-Path $cache "llama-$LlamaTag-bin-win-cpu-x64.zip"
    if (-not (Test-Path $llamaZip)) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri "https://github.com/ggml-org/llama.cpp/releases/download/$LlamaTag/llama-$LlamaTag-bin-win-cpu-x64.zip" -OutFile $llamaZip
    }
    $llamaHash = (Get-FileHash -Algorithm SHA256 $llamaZip).Hash.ToLower()
    if ($llamaHash -ne $LlamaSha) {
        Remove-Item -Force $llamaZip
        throw "llama.cpp zip의 SHA-256이 다릅니다($llamaHash). 받은 파일을 지웠으니 다시 실행하세요."
    }
    $llamaDir = Join-Path $out "llama"
    Expand-Archive -Path $llamaZip -DestinationPath $llamaDir
    if (-not (Test-Path (Join-Path $llamaDir "llama-server.exe"))) {
        $nested = Get-ChildItem $llamaDir -Recurse -Filter "llama-server.exe" | Select-Object -First 1
        if (-not $nested) { throw "llama.cpp zip 안에 llama-server.exe가 없습니다." }
        Get-ChildItem $nested.DirectoryName | Move-Item -Destination $llamaDir -Force
    }
    Get-ChildItem $llamaDir -Filter "*.exe" | Where-Object { $_.Name -ne "llama-server.exe" } | Remove-Item -Force

    Write-Host "6) 내장 파이썬 확인"
    Push-Location (Join-Path $out "backend")
    try {
        & (Join-Path $py "python.exe") -c "import sqlite3, ctypes, fastapi, uvicorn, alembic, sqlalchemy, cryptography, argon2, jwt, faster_whisper, huggingface_hub, cv2, openpyxl, app, app.profiles; print('fastapi', fastapi.__version__)"
        if ($LASTEXITCODE -ne 0) { throw "내장 파이썬이 패키지를 읽지 못합니다. 위의 오류를 확인하세요." }
    } finally {
        Pop-Location
    }
}

Write-Host "7) 설치 파일"
# Inno Setup 컴파일러를 .iss 파일 연결(레지스트리)에서 찾고, 없으면 기본 설치 폴더에서 찾는다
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
    if ($LASTEXITCODE -ne 0) { throw "설치 파일을 만들지 못했습니다. 위의 오류를 확인하세요." }
    Write-Host "설치 파일: release\ieumnote-setup-$Version.exe"
} else {
    Write-Host "Inno Setup이 없어 설치 파일을 만들지 못했습니다. https://jrsoftware.org/isdl.php 에서 설치한 뒤 -InstallerOnly로 다시 실행하세요."
}

if ($Zip) {
    Write-Host "8) zip"
    if (Test-Path "$out.zip") { Remove-Item -Force "$out.zip" }
    Compress-Archive -Path $out -DestinationPath "$out.zip"
    Write-Host "zip: $out.zip"
}
Write-Host "끝. 버전 $Version, 커밋 $commit"
