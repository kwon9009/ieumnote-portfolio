# 이음노트 설치 (F14-b) — 상담사 PC에서 한 번. 배포 묶음 폴더 안에서 PowerShell로:
#   powershell -ExecutionPolicy Bypass -File install.ps1 [-Model turbo|small]
# 하는 일: 파이썬 3.12 확인 → backend\.venv 만들기 → 패키지 설치(wheels 폴더가 있으면 인터넷 없이) → (선택) 음성 인식 모델 받기 → 바탕화면 바로가기.
# 다시 돌려도 된다. 학교 자료(DB · 백업 · 비밀키)는 만들지 않는다 — 실행기의 '새 학교'가 만든다.
param(
    [string]$Model = ""
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
Write-Host "이음노트 설치 — $root"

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

Write-Host "2) 가상환경 — backend\.venv"
$venvPy = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    & cmd /c "$py -m venv ""$backend\.venv"""
    if (-not (Test-Path $venvPy)) { Write-Host "가상환경을 만들지 못했습니다."; exit 1 }
}

Write-Host "3) 패키지"
$wheels = Join-Path $root "wheels"
if (Test-Path $wheels) {
    & $venvPy -m pip install --no-index --find-links $wheels -r (Join-Path $backend "requirements.txt")
} else {
    & $venvPy -m pip install -r (Join-Path $backend "requirements.txt")
}
if ($LASTEXITCODE -ne 0) { Write-Host "패키지 설치 실패 — 인터넷이 막힌 PC면 wheels 폴더가 든 묶음(-Wheels로 만든 것)을 쓰세요."; exit 1 }

if ($Model) {
    Write-Host "4) 음성 인식 모델 — $Model (%LOCALAPPDATA%\ieumnote\models, 인터넷 필요)"
    $env:STT_MODEL_DIR = Join-Path $env:LOCALAPPDATA "ieumnote\models"
    Push-Location $backend
    try { & $venvPy -m app.stt_download $Model } finally { Pop-Location }
}

Write-Host "5) 바탕화면 바로가기"
$desktop = [Environment]::GetFolderPath("Desktop")
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop "이음노트.lnk"))
$shortcut.TargetPath = Join-Path $root "ieumnote.bat"
$shortcut.WorkingDirectory = $root
$shortcut.Save()

Write-Host ""
Write-Host "설치 끝. 바탕화면의 '이음노트'를 더블클릭해 '새 학교'부터 만드세요."
Write-Host "AI 도우미를 쓰려면 ollama.com 에서 Ollama를 설치한 뒤 명령 프롬프트에서: ollama pull qwen3:4b-instruct"
