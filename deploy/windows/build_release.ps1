# 이음노트 윈도 배포 묶음 만들기 (F14-b) — 개발 PC에서 한 번. PowerShell에서 저장소 어디서든:
#   powershell -ExecutionPolicy Bypass -File deploy\windows\build_release.ps1 [-Version 2026.11.05] [-Wheels]
# 결과: release\ieumnote-win-<버전>\ 와 같은 이름의 .zip — 상담사 PC로 옮겨 README.md 대로 설치한다.
# -Wheels: 인터넷이 막힌 학교용으로 파이썬 패키지(wheel)를 같이 넣는다(backend\.venv의 pip로 받는다, 수백 MB).
# 묶음엔 코드 · 빌드한 화면 · 실행기만 들어간다. DB · .env · 백업 · 음성 · 모델은 넣지 않는다(학교 자료는 설치한 PC의 %LOCALAPPDATA%\ieumnote 에 생긴다).
param(
    [string]$Version = (Get-Date -Format "yyyy.MM.dd"),
    [switch]$Wheels
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$out = Join-Path $repo "release\ieumnote-win-$Version"

Write-Host "1) 화면 빌드 — frontend: npm run build"
Push-Location (Join-Path $repo "frontend")
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "npm run build 실패" }
} finally { Pop-Location }
if (-not (Test-Path (Join-Path $repo "frontend\dist\index.html"))) { throw "frontend\dist\index.html 이 없습니다" }

Write-Host "2) 묶음 폴더 — $out"
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Force (Join-Path $out "backend") | Out-Null
foreach ($name in @("app", "alembic")) {
    robocopy (Join-Path $repo "backend\$name") (Join-Path $out "backend\$name") /E /XD __pycache__ .pytest_cache /NFL /NDL /NJH /NJS | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "복사 실패: backend\$name" }
}
Copy-Item (Join-Path $repo "backend\alembic.ini") (Join-Path $out "backend")
Copy-Item (Join-Path $repo "backend\requirements.txt") (Join-Path $out "backend")
Copy-Item (Join-Path $repo "backend\.env.example") (Join-Path $out "backend")
New-Item -ItemType Directory -Force (Join-Path $out "frontend") | Out-Null
robocopy (Join-Path $repo "frontend\dist") (Join-Path $out "frontend\dist") /E /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "복사 실패: frontend\dist" }
foreach ($name in @("launcher.py", "install.ps1", "README.md", "ieumnote.bat")) {
    Copy-Item (Join-Path $PSScriptRoot $name) $out
}
$commit = (git -C $repo rev-parse --short HEAD)
Set-Content -Path (Join-Path $out "VERSION") -Value "$Version $commit" -Encoding ascii

if ($Wheels) {
    Write-Host "3) 오프라인 설치용 wheel 받기 — wheels\"
    & (Join-Path $repo "backend\.venv\Scripts\python.exe") -m pip download -r (Join-Path $repo "backend\requirements.txt") -d (Join-Path $out "wheels") --only-binary=:all:
    if ($LASTEXITCODE -ne 0) { throw "pip download 실패" }
}

Write-Host "4) zip"
if (Test-Path "$out.zip") { Remove-Item -Force "$out.zip" }
Compress-Archive -Path $out -DestinationPath "$out.zip"
Write-Host "끝: $out.zip  (버전 $Version, 커밋 $commit)"
