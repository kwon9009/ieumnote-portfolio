# 이음노트

학교 상담사가 학생 상담과 심리검사를 기록하고 관리하는 웹 앱입니다.
상담 일정, 상담일지, 심리검사, 위기 알림, 서류 만들기를 한 흐름으로 이었습니다. 한 번 적은 기록이 화면과 채점과 서류에 모두 쓰입니다.

- 체험판: https://ieumnote.cloud (로그인 없이 버튼 하나로 들어갑니다)
- 들어 있는 학교, 학생, 상담 기록은 모두 가상입니다.

| 홈 | 학생의 케이스 |
|---|---|
| ![홈 화면](screenshots/home.webp) | ![케이스 화면](screenshots/case.webp) |
| **종이 검사지를 사진으로 읽은 화면** | **학생이 보는 검사 화면** |
| ![종이 검사지 판독 화면](screenshots/sheet.webp) | ![학생 검사 화면](screenshots/take.webp) |

## 핵심 기능과 코드

| 기능 | 어떻게 만들었나 | 코드 |
|---|---|---|
| 종이 검사지 판독 | 휴대폰 사진에서 모서리 표식 네 개(ArUco)를 찾아 종이를 반듯하게 펴고, 동그라미 안이 얼마나 어두운지 같은 줄의 빈 칸과 견줍니다. 애매한 문항은 짐작하지 않고 상담사에게 확인을 청합니다 | [paper.py](backend/app/services/paper.py) |
| 검사 실시와 채점 | 검사를 JSON 정의 파일로 두고, 화면과 종이와 다른 기기와 학급 실시를 모두 같은 채점 함수로 채점합니다 | [scoring.py](backend/app/services/scoring.py), [runs.py](backend/app/routers/runs.py), [정의 파일](backend/data/assessments) |
| 위기 응답 알림 | 답을 저장하는 순간 규칙으로 판단해 상담사에게 알립니다. AI를 쓰지 않고, 학생 화면은 아무 반응도 하지 않습니다 | [runs.py](backend/app/routers/runs.py), [alerts.py](backend/app/routers/alerts.py) |
| 학생 기록 암호화 | 민감한 칸을 AES-256-GCM으로 암호화해 저장합니다. SQLAlchemy의 열 타입으로 만들어 라우터 코드는 평문처럼 다룹니다 | [crypto.py](backend/app/core/crypto.py), [encrypted_types.py](backend/app/core/encrypted_types.py) |
| 로그인과 잠금 | JWT와 Argon2를 씁니다. 자리를 비우거나 로그인이 만료되면 화면 위에 잠금 창을 덮어, 쓰던 상담일지가 사라지지 않습니다 | [security.py](backend/app/core/security.py), [auth.py](backend/app/routers/auth.py), [api.ts](frontend/src/api.ts), [SessionExpired.tsx](frontend/src/components/SessionExpired.tsx) |
| 다른 기기와 학급 실시 | 6자리 코드로 학생 기기를 연결합니다. 학생용 토큰으로는 그 검사 하나에 답하는 일만 할 수 있습니다 | [remote.py](backend/app/routers/remote.py), [classroom.py](backend/app/routers/classroom.py) |
| 축어록 | 녹음 파일을 PC 안에서 글로 바꿉니다(faster-whisper). 자신 없는 구간에는 '확인 필요'를 붙이고 상담사가 검수해야 확정됩니다 | [stt.py](backend/app/services/stt.py), [transcripts.py](backend/app/routers/transcripts.py) |
| AI 도우미 | 상담일지 초안을 PC 안에서 도는 언어 모델로 씁니다(llama.cpp). 보내기 전에 이름을 가리고, 초안은 상담사가 고쳐 저장해야 기록이 됩니다 | [assistant.py](backend/app/services/assistant.py), [engine.py](backend/app/services/engine.py), [llm.py](backend/app/services/llm.py) |
| 백업과 복원 | 켜진 채로 일관된 사본을 떠서 암호화하고, 다시 열어 확인한 뒤에만 백업으로 인정합니다. 비밀번호로 감싼 열쇠가 함께 있어 다른 PC에서도 복원됩니다 | [backups.py](backend/app/core/backups.py), [keywrap.py](backend/app/core/keywrap.py), [restores.py](backend/app/core/restores.py) |
| 서류 | 상담 기록에서 나이스 업로드 파일(xlsx), 상담관리대장, 확인서, 실적 집계를 만들고 A4로 인쇄합니다 | [exports.py](backend/app/services/exports.py), [neis.py](backend/app/services/neis.py) |

## 구조

```mermaid
flowchart LR
  A["상담사 화면<br/>React, TypeScript"] -->|"/api, JWT"| B["FastAPI 라우터"]
  S["학생 기기"] -->|"6자리 코드, 학생용 토큰"| B
  B --> C["services<br/>채점, 판독, 서류, 음성, AI"]
  B --> D["SQLAlchemy 모델<br/>칸 암호화"]
  C --> D
  D --> E[("SQLite")]
  E --> F["암호화한 백업"]
```

```
backend/
  app/main.py        서버가 켜질 때 하는 일, 라우터 등록, 빌드한 화면 내보내기
  app/routers/       주소마다 하는 일. 권한을 확인하고 저장한다
  app/services/      채점, 사진 판독, 서류, 음성 인식, AI처럼 화면과 상관없는 계산
  app/core/          암호화, 토큰, 백업, 설정
  app/models.py      표 21개. 한눈에 보려면 db-schema.sql
  alembic/versions/  표 구조가 바뀌어 온 기록
  data/              검사 정의, 공휴일, 나이스 분류 목록
  tests/             서버 테스트
  vercel_app.py      체험판 서버의 입구
frontend/
  src/pages/         화면 하나에 파일 하나
  src/components/    여러 화면이 함께 쓰는 부품
  src/api.ts         서버에 보내는 모든 요청이 지나는 곳
  e2e/               브라우저를 직접 눌러 보는 검사
deploy/              리눅스 서버 설치 스크립트, 윈도우 설치 파일 만들기
vercel.json          체험판 배포 설정
```

| 쓴 것 | 까닭 |
|---|---|
| FastAPI, SQLAlchemy, Alembic | 요청과 응답의 모양을 타입으로 정하고, 표 구조의 변화를 파일로 남기려고 |
| SQLite | 상담실 PC 한 대에 깔아 쓰는 것이 기본이라 DB 서버를 따로 두지 않으려고 |
| React, TypeScript, Vite | 화면 스물여섯 개가 같은 부품과 타입을 나눠 쓰게 하려고. 상태 관리와 화면 부품 라이브러리는 쓰지 않았습니다 |
| OpenCV, faster-whisper, llama.cpp | 학생 기록이 PC 밖으로 나가지 않도록 모두 PC 안에서 돌리려고 |

## 실행

Python 3.12와 Node 22 이상이 필요합니다. PowerShell 기준입니다.

```
git clone <이 저장소의 주소>
cd <받은 폴더>\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env
```

`Activate.ps1`에서 "스크립트를 실행할 수 없습니다"라고 나오면 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`를 한 번 실행한 뒤 다시 합니다.

`.env`의 `JWT_SECRET`과 `DATA_KEY`에 넣을 값을 만듭니다. 아래 명령을 두 번 돌려 나온 서로 다른 값을 하나씩 넣습니다.

```
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

```
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload
```

터미널을 하나 더 열어 화면을 켭니다.

```
cd <받은 폴더>\frontend
npm ci
npm run dev
```

http://localhost:5173 을 열고 `seoyeon@school.kr`, 비밀번호 `maum1234!`로 들어갑니다. API 문서는 http://localhost:8000/docs 에 있습니다.
음성 인식과 AI 모델은 용량이 커서 저장소에 없습니다. 받는 법은 `backend/.env.example`에 적었습니다.

## 테스트

```
cd backend
pytest
```

- 서버 테스트 975개: 채점, 권한, 암호화, 백업과 복원, 표 구조 이행, 서류의 내용
- 화면 검사 16가지: 상담사의 하루를 처음부터 끝까지 눌러 보고, 화면 46개의 넘침과 글자 대비, 인쇄물의 배치를 잽니다. 방법은 [frontend/e2e/README.md](frontend/e2e/README.md)

## 배포

- 체험판(Vercel): `vercel.json`에 화면과 API가 정해져 있습니다. 저장소를 연결하고 환경변수 `JWT_SECRET` 하나만 넣으면 됩니다. 서버가 여러 대 켜지는데 서로 나눠 쓰는 저장소가 없으므로, 방문자마다 가상 데이터가 든 DB를 따로 주고 그 DB를 암호화해 방문자의 브라우저가 들고 다니게 했습니다([visitors.py](backend/app/core/visitors.py), [visitor.ts](frontend/src/visitor.ts)). 휴대폰 여러 대가 함께 답해 서버마다 달라진 DB는, 줄마다 나중에 고친 쪽을 남겨 합칩니다([merging.py](backend/app/core/merging.py)). 음성 인식과 AI 도우미는 돌지 않습니다.
- 리눅스 서버: [deploy/README.md](deploy/README.md)
- 상담사 PC에 까는 윈도우 설치 파일: [deploy/windows/README.md](deploy/windows/README.md)

## 한계

- 실제 학교에서 실제 학생에게 써 본 적은 없습니다. 모든 확인은 가상 데이터로 했습니다.
- 검사는 선별 참고용이고 진단이 아닙니다. PHQ-A, CATS-2, PC-PTSD-5의 한국어 문항은 원판을 직접 번역한 것이라 국내에서 타당화되지 않았습니다.
- 사진 판독은 이 앱이 인쇄한 검사지만 읽습니다.
- 이름, 학년, 반, 번호는 찾기와 정렬에 쓰여 암호화하지 않습니다. 디스크 암호화(BitLocker)로 보호하는 것을 전제로 합니다.

## 만든 방식

2026년 10월 6일부터 12월 11일까지 만들고, 12월 말에 체험판을 더했습니다.
처음 2주(로그인, 학생 목록, 케이스 화면, 상담일지)는 개념을 익히며 직접 코드를 썼습니다. 10월 20일부터는 AI 코딩 도구가 코드를 쓰고, 저는 무엇을 왜 만들지 정하고, 화면을 직접 써 보며 고칠 점을 찾고, 변경 내용을 검토해 커밋했습니다.

주석의 `F5-1`, `결정 98` 같은 표시는 개발할 때 쓴 작업 번호입니다. 그렇게 한 까닭은 주석 안에 함께 적혀 있습니다.

## 사용 조건

코드에는 라이선스를 붙이지 않았습니다. 글꼴은 SIL Open Font License를 따르고([frontend/public/fonts](frontend/public/fonts)), 검사 문항의 출처와 사용 조건은 각 [정의 파일](backend/data/assessments)의 `license_note`에 적었습니다.
