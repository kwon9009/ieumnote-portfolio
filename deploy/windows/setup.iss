; 이음노트 설치 파일 (F16, 결정 85) — build_release.ps1 이 ISCC 로 돌린다: /DAppVersion=버전 /DStageDir=묶음 폴더 /DOutDir=release
; 관리자 권한 없이 %LOCALAPPDATA%\Programs\ieumnote 에 깐다. 학교 자료(%LOCALAPPDATA%\ieumnote — DB · 백업 · 비밀키)는 설치 · 제거가 건드리지 않는다.
; 한국어 마법사 문구: Inno Setup 7이면 자동(공식 Korean.isl 포함), 6이면 누리집의 Korean.isl 을 이 폴더에 둔다(없으면 영어).
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef StageDir
  #define StageDir "..\..\release\ieumnote-win-" + AppVersion
#endif
#ifndef OutDir
  #define OutDir "..\..\release"
#endif

[Setup]
AppId={{7C1E2B64-9D0A-4C1F-8E2B-1E0A9D3F5C16}
AppName=이음노트
AppVersion={#AppVersion}
AppVerName=이음노트 {#AppVersion}
AppPublisher=이음노트
DefaultDirName={localappdata}\Programs\ieumnote
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutDir}
OutputBaseFilename=ieumnote-setup-{#AppVersion}
SetupIconFile=ieumnote.ico
UninstallDisplayIcon={app}\ieumnote.ico
UninstallDisplayName=이음노트
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
; 한국어 마법사: Inno Setup 7은 Languages\Korean.isl을 같이 깐다(공식 번역). 6이면 누리집의 Korean.isl을 이 폴더에 둔다. 둘 다 없으면 영어
#ifexist "Korean.isl"
Name: "korean"; MessagesFile: "Korean.isl"
#elif FileExists(AddBackslash(CompilerPath) + "Languages\Korean.isl")
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
#else
Name: "english"; MessagesFile: "compiler:Default.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\이음노트"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launcher.py"""; WorkingDir: "{app}"; IconFilename: "{app}\ieumnote.ico"; Comment: "이음노트 실행기"
Name: "{autodesktop}\이음노트"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launcher.py"""; WorkingDir: "{app}"; IconFilename: "{app}\ieumnote.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launcher.py"""; WorkingDir: "{app}"; Description: "이음노트 실행"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 프로그램 파일만(__pycache__ 등 설치 뒤 생긴 것 포함). 학교 자료는 {localappdata}\ieumnote 에 있어 남는다
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\frontend"
