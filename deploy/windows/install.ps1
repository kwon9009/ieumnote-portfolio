# zip으로 받은 이음노트를 설치한다. zip을 푼 폴더에서 실행한다.
#   powershell -ExecutionPolicy Bypass -File install.ps1 [-Model turbo|small]
# 내장 파이썬이 없는 묶음이면 파이썬 3.12로 가상환경을 만들고 패키지를 설치한다
param(
    [string]$Model = ""
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
Write-Host "이음노트 설치: $root"

$embedded = Join-Path $root "python\python.exe"
if (Test-Path $embedded) {
    Write-Host "1) 내장 파이썬 있음, 패키지 설치 생략"
    $runPy = $embedded
} else {
    Write-Host "1) 파이썬 3.12"
    $py = $null
    foreach ($candidate in @("py -3.12", "python")) {
        try {
            $version = & cmd /c "$candidate -c ""import sys; print(sys.version_info[0], sys.version_info[1])"" 2>nul"
            if ("$version".Trim() -eq "3 12") { $py = $candidate; break }
        } catch { }
    }
    if (-not $py) {
        Write-Host "파이썬 3.12가 없습니다. https://www.python.org/downloads/windows/ 에서 3.12를 받아 설치하고('Add python.exe to PATH' 켜기) 이 파일을 다시 실행하세요."
        exit 1
    }
    Write-Host "2) 가상환경: backend\.venv"
    $venvPy = Join-Path $backend ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPy)) {
        & cmd /c "$py -m venv ""$backend\.venv"""
        if (-not (Test-Path $venvPy)) { Write-Host "가상환경을 만들지 못했습니다."; exit 1 }
    }
    Write-Host "3) 패키지"
    $wheels = Join-Path $root "wheels"
    if (Test-Path $wheels) {
        & $venvPy -m pip install --no-index --find-links $wheels -r (Join-Path $backend "requirements-stt.txt")
    } else {
        & $venvPy -m pip install -r (Join-Path $backend "requirements-stt.txt")
    }
    if ($LASTEXITCODE -ne 0) { Write-Host "패키지 설치 실패. 인터넷이 막힌 PC면 설치 파일(ieumnote-setup-<버전>.exe)을 쓰세요."; exit 1 }
    $runPy = $venvPy
}

if ($Model) {
    Write-Host "4) 음성 인식 모델: $Model (%LOCALAPPDATA%\ieumnote\models, 인터넷 필요)"
    $env:STT_MODEL_DIR = Join-Path $env:LOCALAPPDATA "ieumnote\models"
    Push-Location $backend
    try { & $runPy -m app.stt_download $Model } finally { Pop-Location }
}

Write-Host "5) 바탕화면 바로가기"
$desktop = [Environment]::GetFolderPath("Desktop")
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop "이음노트.lnk"))
$shortcut.TargetPath = Join-Path $root "ieumnote.bat"
$shortcut.WorkingDirectory = $root
$icon = Join-Path $root "ieumnote.ico"
if (Test-Path $icon) { $shortcut.IconLocation = $icon }
$shortcut.Save()

Write-Host ""
Write-Host "설치 끝. 바탕화면의 '이음노트'를 더블클릭하면 처음엔 '우리 학교'를 만들어 켜고 첫 등록 화면이 열립니다. AI 도우미와 음성 인식 모델은 왼쪽 메뉴의 '설정'에서 받습니다."
