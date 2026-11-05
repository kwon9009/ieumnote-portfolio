# 이음노트 설치형 (Windows) — 상담사 PC에 설치하기

학교 자료가 PC를 떠나지 않는 설치형입니다. 서버(FastAPI)와 화면이 이 PC 안에서 돌고, 브라우저로 `http://127.0.0.1:포트`에 접속합니다.
순회 상담교사는 학교마다 '프로필'을 두고 실행기에서 골라 씁니다(결정 24: 학교 = DB 파일 하나, 한 번에 하나만 켬).

## 준비물

- Windows 10 · 11 PC. 램 8GB 이상(축어록 · AI 도우미를 쓰려면 16GB 권장).
- 파이썬 3.12 — https://www.python.org/downloads/windows/ 에서 받아 설치할 때 **'Add python.exe to PATH'**를 켭니다.
- (선택) AI 도우미: https://ollama.com 의 Windows 설치 파일을 설치한 뒤 명령 프롬프트에서 `ollama pull qwen3:4b-instruct`(2.5GB).
- 배포 묶음 폴더 `ieumnote-win-<버전>` (개발 PC에서 `deploy\windows\build_release.ps1`로 만든 zip을 풀어 둔 것).

## 설치 (한 번, 5~10분)

묶음 폴더에서 PowerShell을 열고:

```
powershell -ExecutionPolicy Bypass -File install.ps1
```

축어록 음성 인식까지 쓰려면 모델도 받습니다(1.6GB, 인터넷 필요):

```
powershell -ExecutionPolicy Bypass -File install.ps1 -Model turbo
```

인터넷이 막힌 PC면 `-Wheels`로 만든 묶음(wheels 폴더가 들어 있음)을 쓰면 패키지는 인터넷 없이 깔립니다. 모델은 다른 PC에서 받은 `models\turbo` 폴더를 `%LOCALAPPDATA%\ieumnote\models\turbo`에 복사합니다.

설치가 끝나면 바탕화면에 **이음노트** 바로가기가 생깁니다.

## 처음 쓰기

1. 바탕화면의 **이음노트**를 더블클릭 → 실행기 창.
2. **새 학교** → 학교 이름, 첫 상담사의 이메일(로그인 아이디) · 이름 · 비밀번호(8자 이상). 표를 만들고 계정을 만드는 데 몇 초 걸립니다.
3. 학교를 고르고 **시작** → 브라우저가 열리고 로그인 화면이 보입니다. 처음엔 1분쯤 걸릴 수 있습니다.
4. 다 쓰면 실행기에서 **중지**(또는 창 닫기).

상담사를 더 만들거나 비밀번호를 바꾸려면 명령 프롬프트에서(묶음 폴더의 backend에서):

```
set IEUMNOTE_PASSWORD=새비밀번호
.venv\Scripts\python.exe -m app.counselor add --email b@school.kr --name 박지훈 --password-env IEUMNOTE_PASSWORD
.venv\Scripts\python.exe -m app.counselor reset --email b@school.kr --password-env IEUMNOTE_PASSWORD
```

이 명령은 실행기의 환경변수가 없으면 어느 DB인지 모릅니다. 실행기에서 그 학교의 **폴더 열기**를 눌러 폴더 위치를 보고, `set DATABASE_URL=sqlite:///C:/Users/.../ieumnote.db`와 비밀키 둘을 같이 넣어야 합니다. 번거로우니 실행기에 계정 추가 창을 다음 판에 넣을 예정입니다.

## 자료가 있는 곳

`%LOCALAPPDATA%\ieumnote\profiles\<학교>\` (예: `C:\Users\홍길동\AppData\Local\ieumnote\profiles\대전-중학교\`)

| 파일 · 폴더 | 무엇 |
|---|---|
| `ieumnote.db` | 학생 기록 DB(민감한 칸은 암호화) |
| `secret.bin` | 암호화 키 · 로그인 토큰 비밀 — 이 Windows 계정만 풀 수 있게 잠겨 있음(DPAPI). **다른 PC로 옮기면 못 풀고, 이 파일을 잃으면 DB를 열 수 없습니다** |
| `backups\` | 자동 백업(서버를 켤 때마다, 암호문) |
| `audio\` | 축어록 변환 전 음성(암호문, 확정하면 지워짐) |
| `profile.json` | 학교 이름 · 포트 |
| `server.log` | 서버 기록 |

모델은 학교와 상관없이 `%LOCALAPPDATA%\ieumnote\models\`에 하나.

**복구 코드**: '새 학교'를 만들면 43자 복구 코드가 뜹니다. 적어서 학교 개인정보 보호책임자와 상담사가 한 부씩 보관하세요. `secret.bin`은 이 PC의 이 윈도 계정에서만 풀리므로, PC를 바꾸거나 윈도 계정이 바뀌면 복구 코드로만 기록을 열 수 있습니다. 나중에 보려면 실행기의 **복구 코드 보기**.

**PC를 바꿀 때**: ① 옛 PC에서 실행기 '중지' 뒤 그 학교 폴더의 `ieumnote.db`를 USB로 복사(또는 `backups\`의 최신 `.inbak`도 함께). ② 새 PC에 설치 → 실행기 **학교 가져오기** → 학교 이름 · 복구 코드 · 복사해 온 `ieumnote.db` 고르기. 코드가 그 DB의 키인지 확인한 뒤 프로필이 생기고, 계정 · 비밀번호는 옮겨 온 그대로입니다. ③ 옛 PC의 폴더는 완전삭제. 백업 파일에서 되살리려면 가져온 뒤 `python -m app.restore`(명령, `보안 기록`).

## 교내망에서 열기 (다른 기기 실시 · 학급 실시)

실행기의 **'교내망에서 열기'**를 켜고 시작하면 같은 교내망의 태블릿 · 컴퓨터실 PC가 `http://<이 PC 주소>:<포트>/go`에서 6자리 코드로 검사를 열 수 있습니다. 주소는 시작 뒤 실행기 창에 보입니다. 처음 켤 때 Windows 방화벽이 "허용할까요"를 물으면 **개인 네트워크**를 허용합니다.

지금은 HTTP입니다(교내망 안에서만, 학생 기기에는 상담사 정보가 가지 않고 실시 토큰은 문항 · 저장 · 제출만). 교내망 HTTPS는 기기마다 인증서를 깔아야 해서 정식 배포 뒤에 정합니다(결정 84).

## 새 판으로 바꾸기

새 묶음 폴더를 풀고 `install.ps1`을 다시 돌립니다. 학교 자료(`%LOCALAPPDATA%\ieumnote`)는 그대로이고, 실행기가 **시작**할 때 표를 새 판에 맞춥니다(alembic upgrade head). 옛 묶음 폴더는 지워도 됩니다.

## 문제가 생기면

- 실행기가 "서버가 바로 꺼졌습니다": 그 학교 폴더의 `server.log` 끝부분을 봅니다.
- "다른 AI 작업이 진행 중" · "AI 도우미 서버에 연결할 수 없습니다": Ollama 상태(트레이 아이콘)와 `ollama list`에 `qwen3:4b-instruct`가 있는지.
- 포트가 겹침: `profile.json`의 `port`를 비어 있는 번호로 고칩니다.
