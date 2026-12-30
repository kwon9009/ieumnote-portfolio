; 이음노트 설치 파일. build_release.ps1이 실행한다
; 관리자 권한 없이 %LOCALAPPDATA%\Programs\ieumnote에 설치한다. 학교 자료(%LOCALAPPDATA%\ieumnote)는 설치하거나 제거해도 그대로 남는다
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
; Inno Setup 7에는 Korean.isl이 들어 있다. 6이면 공식 사이트에서 받아 이 폴더에 둔다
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
Name: "{autoprograms}\이음노트"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\ieumnote.py"""; WorkingDir: "{app}"; IconFilename: "{app}\ieumnote.ico"; Comment: "이음노트"
Name: "{autodesktop}\이음노트"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\ieumnote.py"""; WorkingDir: "{app}"; IconFilename: "{app}\ieumnote.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\ieumnote.py"""; WorkingDir: "{app}"; Description: "이음노트 실행"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; __pycache__처럼 설치한 뒤에 생긴 파일도 지운다
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\frontend"
