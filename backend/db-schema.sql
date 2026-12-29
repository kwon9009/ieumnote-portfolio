-- 이음노트 표 구조 (SQLite)
-- 기준은 backend/app/models.py와 backend/alembic/versions/(마이그레이션)이고, 이 파일은 한눈에 보려고 적은 글이다.
-- 표와 칸의 이름, 필수인지, 가리키는 표가 모델과 같은지는 backend/tests/test_schema_memo.py가 본다. 타입과 설명은 사람이 맞춘다.
-- 칸 암호화: '암호화'라고 적은 칸은 'enc:v1:...' 글자로 저장한다(backend/app/core/encrypted_types.py). 선언한 타입은 그대로 두었다. SQLite는 선언과 상관없이 글자를 담는다.
-- 외래 키 검사: SQLite는 기본으로 꺼져 있어 연결마다 PRAGMA foreign_keys=ON을 켠다(backend/app/database.py).
-- 시각: 사람이 보는 시각은 서버가 한국 시간으로 넣고, DB가 채우는 created_at은 UTC다.

-- 상담사 계정
CREATE TABLE counselors (
    id            INTEGER PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,                      -- Argon2 (pwdlib). 원문은 어디에도 저장하지 않는다
    name          TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'counselor',  -- counselor | admin
    ledger_until  TEXT,                               -- 상담관리대장을 '결재 올림'한 기간의 끝 날짜 — 다음 대장은 그 다음 날부터. NULL = 아직 없음
    neis_category    TEXT,                            -- 나이스 파일의 상담분류: 전문상담 | 순회상담. NULL = 전문상담
    neis_affiliation TEXT,                            -- 나이스 파일의 상담사소속: 전문상담교사 · 전문상담사 · 임상심리사 · 직접. NULL = 전문상담교사
    key_wrap      TEXT,                               -- 열쇠(DATA_KEY)를 이 상담사의 비밀번호로 싼 글자. 백업 파일 머리에 들어간다. NULL = 다음 로그인 때 채운다
    pin_hash      TEXT,                               -- 잠금 해제 PIN의 해시. NULL = PIN 없음(잠금은 비밀번호로만 풀린다). 원문은 저장하지 않는다
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))   -- DB가 채움 — UTC (맨 위 '시각' 참고)
);

-- 학생 (이름과 자리: 학년도, 학년, 반, 번호. 학생 코드 '2-1-07'은 저장하지 않고 자리에서 계산한다)
-- 같은 학년도의 같은 자리는 한 명(uq_students_seat). 이름은 유니크가 아니다 — 동명이인. 생년월일은 선택(만 14세 판정 · 진급 때 잇기)
--   자리    이 표에는 지금 자리(학년도, 학년, 반, 번호)만 있다. 지난 학년도의 자리와 학적(재학, 전출, 졸업 등)은 아래 student_enrollments에 있고,
--           지금 학년도의 줄은 이 표와 늘 같은 값이다
--   암호화  concern_group · suicide_risk. 자리, 이름, 생년월일은 평문이다. 자리는 '자리 하나에 한 명' 규칙과
--           정렬에 SQL이 쓴다. 평문 칸은 디스크 암호화(BitLocker)로 보호한다
CREATE TABLE students (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    school_year   INTEGER NOT NULL,                   -- 학년도 (3월 1일 시작)
    grade         INTEGER NOT NULL,
    class_no      INTEGER NOT NULL,
    number        INTEGER NOT NULL,
    birth_date    TEXT,                               -- 선택 (만 14세 판정 · 진급 때 같은 학생 잇기)
    concern_group TEXT,                               -- 정서 · 행동특성검사 관심군: general(일반관리군) | priority(우선관리군) | NULL(해당 없음)
    suicide_risk  INTEGER NOT NULL DEFAULT 0,         -- 같은 검사의 자살위험군 표시 — 앱은 암호문으로 쓴다. DB 기본값 0은 원문 SQL로 넣는 행만
    consent_at    TEXT,                               -- 상담 동의일. NULL = 확인 전(머리 태그, 저장은 막지 않음)
    phone         TEXT,                               -- 학생 연락처 — 암호화
    guardians     TEXT,                               -- 보호자 여러 명 JSON [{relation, name, phone}] — 암호화. NULL = 없음
    agencies      TEXT,                               -- 연계기관 이력 JSON [{kind, name, contact, phone, referred_on, note}] — 암호화. NULL = 없음
    gender        TEXT,                               -- 성별 M | F
    memo          TEXT,                               -- 학생 메모 — 암호화
    recording_consent_at   TEXT,                      -- 보호자 녹음 동의일. NULL = 확인 전 → 축어록 음성을 올릴 수 없다
    recording_consent_note TEXT,                      -- 녹음 동의의 목적 · 활용 범위 · 보관 기간 한 줄 — 암호화
    consent_by    TEXT,                               -- student(학생 본인) | guardian(보호자 · 법정대리인) — 만 14세 미만은 guardian만. 동의일과 함께 있거나 함께 NULL
    counselor_id  INTEGER REFERENCES counselors(id),  -- NULL = 담당 없음(명단으로만 올린 학생). 상담이나 검사를 처음 시작한 상담사가 담당이 된다
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (school_year, grade, class_no, number)     -- uq_students_seat
);

-- 학적 이력: 학생 한 명에 학년도마다 한 줄. 그해의 자리(학년, 반, 번호)와 학적, 다닌 기간.
-- 학생 표의 자리는 '지금' 하나뿐이라 진급하면 덮어쓰였다. 지난해의 자리를 이 표가 맡는다(학년도를 골라 찾기, 그해 같은 반이던 학생 찾기).
-- 지금 학년도의 줄은 학생 표와 늘 같은 값이다. 앱의 어느 길로 학생을 넣거나 자리를 고쳐도 모델의 이벤트(models.py)가 맞춘다.
-- 새 학년도 명단을 올리면 지난해 학생과 이어져 한 줄이 더해지고, 줄은 학생 정보 창에서 보고 지울 수 있다
--   암호화  없음. 자리는 students와 같은 까닭으로 평문이고(찾기와 정렬에 SQL이 쓴다), 학적도 평문이다(재학 중인 학생만 고르는 데 SQL이 쓴다)
CREATE TABLE student_enrollments (
    id            INTEGER PRIMARY KEY,
    student_id    INTEGER NOT NULL REFERENCES students(id),
    school_year   INTEGER NOT NULL,
    grade         INTEGER NOT NULL,
    class_no      INTEGER NOT NULL,
    number        INTEGER NOT NULL,
    status        TEXT NOT NULL DEFAULT 'enrolled',   -- enrolled(재학) | transferred(전출) | on_leave(휴학) | exempted(면제) | deferred(유예) | removed(제적) | withdrawn(자퇴) | expelled(퇴학) | graduated(졸업). DB 칸에도 기본값
    started_on    TEXT,                               -- NULL = 그 학년도의 처음부터 (전입한 날을 적는 칸)
    ended_on      TEXT,                               -- NULL = 끝까지 (전출일, 졸업일처럼 학적이 바뀐 날을 적는 칸)
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (student_id, school_year)                  -- uq_student_enrollments_year: 한 학생에 학년도마다 한 줄
);
CREATE INDEX ix_student_enrollments_class ON student_enrollments (school_year, grade, class_no);   -- 그해 그 반의 학생 찾기

-- 상담 케이스 (학생 1명이 시기를 달리해 여러 케이스를 가질 수 있음). 위험 수준은 사람이 아니라 '이 시기'에 붙는다
--   암호화  summary · risk_level. status는 평문 — '진행 중 하나' 규칙(부분 유니크 인덱스)에 SQL이 쓴다
CREATE TABLE cases (
    id            INTEGER PRIMARY KEY,
    student_id    INTEGER NOT NULL REFERENCES students(id),
    opened_at     TEXT NOT NULL DEFAULT (datetime('now')),
    closed_at     TEXT,                               -- NULL = 진행 중
    status        TEXT NOT NULL DEFAULT 'open',       -- open | monitoring | closed
    risk_level    TEXT NOT NULL DEFAULT 'none',       -- none | watch | elevated | crisis
    summary       TEXT,                               -- 종결 요약 (상담사 작성) — 암호화
    case_no       TEXT UNIQUE,                        -- 고유번호 '2026-001'(학년도-순번) — 상담을 시작할 때 자동
    formulation   TEXT                                -- 사례개념화 아홉 칸 JSON — 암호화
);
-- 학생마다 진행 중(종결 아님) 케이스는 하나 — 두 창에서 동시에 '접수'를 눌러도 둘째는 막힌다
CREATE UNIQUE INDEX uq_cases_one_active_per_student ON cases (student_id) WHERE status != 'closed';

-- 회기별 상담 기록
--   암호화  content · next_plan
CREATE TABLE session_notes (
    id            INTEGER PRIMARY KEY,
    student_id    INTEGER NOT NULL REFERENCES students(id),  -- 어느 학생의 기록인가 — 늘 있다
    case_id       INTEGER REFERENCES cases(id),              -- NULL = 케이스 없이 적은 '기록 한 줄' — 접수하면 그 케이스 번호가 들어간다
    pre_intake    INTEGER NOT NULL DEFAULT 0,                -- 케이스 없이 적은 기록이었나 — 붙은 뒤에도 남아 '접수 전 기록'으로 보이고 회기를 세지 않는다
    counselor_id  INTEGER NOT NULL REFERENCES counselors(id),  -- 작성자 — 요청이 아니라 로그인 토큰에서 정한다
    held_at       TEXT NOT NULL,                      -- 상담 일시 (한국 시간, 시간대 표시 없음)
    kind          TEXT NOT NULL DEFAULT 'student',    -- 누구와: student(학생 — 회기를 센다) · guardian(보호자) · teacher(담임/교사) · other(기타). DB 칸에도 기본값
    content       TEXT NOT NULL,                      -- 회기 내용
    next_plan     TEXT,                               -- 다음 회기 계획
    method        TEXT NOT NULL DEFAULT 'in_person',  -- 방법: in_person(대면) · phone(전화) · online(온라인) — 나이스 상담매체
    minutes       INTEGER,                            -- 걸린 시간(분) — 나이스 상담시간. NULL = 아직 안 채움
    neis_type     TEXT,                               -- 나이스 상담구분('자해 및 자살' 등) — 암호화(값 칸: 비어 있음도 암호문). 목록은 backend/data/neis_types.json
    neis_line     TEXT,                               -- 나이스 상담내용 한 줄(이름 없이) — 암호화. NULL = 내보낼 때 자동 문장
    neis_title    TEXT,                               -- 나이스 상담제목 '20261029_1' — 업로드 파일을 만들 때 한 번 매기고 고정. 평문
    neis_uploaded_at TEXT,                            -- '나이스에 올렸음'을 누른 시각 — NULL = 아직 안 올린 줄(내보내기 기본 범위)
    school_year   INTEGER,                            -- 그날의 자리(학년도 · 학년 · 반) — 진급해도 지난 대장 · 나이스 줄이 바뀌지 않게. 이행 전 일지는 같은 학년도일 때만 채움
    grade         INTEGER,
    class_no      INTEGER,
    schedule_id   INTEGER UNIQUE REFERENCES schedule_items(id),  -- 짝이 되는 일정: 새 일지는 늘 일정 하나와 함께. 이행 전 일지는 NULL일 수 있다
    discarded_at  TEXT,                               -- 지운 시각 = 폐기 대기. NULL이면 살아 있는 일지. 완전히 지우는 주소는 없다
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 검사 정의: 2계층 구조
--   기본 제공(owner_id IS NULL): 무료 공개 도구, backend/data/assessments/*.json 을 builtin_assessments.py 가 올린다
--   등록 검사(owner_id 있음): 자격·사용권 보유 상담사가 직접 등록 (나중에, 검사 등록기)
-- definition JSON: 문항·보기(scale)·채점 규칙(scoring: method, min/max, bands, cutoff_note, missing_rule)·위기 규칙(crisis_rule)
CREATE TABLE assessments (
    id                TEXT PRIMARY KEY,               -- 'phq_a', 'gad_7' 등 (파일 이름 = id)
    name              TEXT NOT NULL,
    definition        TEXT NOT NULL,                  -- 정의 JSON 전체 — 채점 엔진이 읽는다
    version           TEXT NOT NULL,
    owner_id          INTEGER REFERENCES counselors(id),  -- NULL = 기본 제공
    visibility        TEXT NOT NULL DEFAULT 'builtin',    -- builtin | private | shared
    status            TEXT NOT NULL DEFAULT 'active',     -- draft | active | retired (파일이 사라진 기본 검사는 지우지 않고 retired)
    license_confirmed INTEGER NOT NULL DEFAULT 0,     -- 사용 조건 확인을 마쳤는가 (0/1)
    license_note      TEXT,                           -- 사용권 근거 메모
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 검사 실시 기록. 시작할 때 만들어지고, 문항마다 저장한 뒤 제출하면 점수가 채워진다
--   암호화  responses · total_score · band_label · crisis_flag
CREATE TABLE assessment_runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id     INTEGER NOT NULL REFERENCES students(id),   -- 검사는 케이스가 아니라 학생에게 붙는다
    assessment_id  TEXT NOT NULL REFERENCES assessments(id),
    mode           TEXT NOT NULL,                     -- paper(A 종이 후 입력) | onscreen(B 1:1 화면) | class(C 학급)
    battery_run_id INTEGER,                           -- 여러 검사를 묶어 실시할 때의 묶음 번호. 지금은 비어 있음
    responses      TEXT,                              -- 문항별 응답 JSON: [{"no":1,"value":2,"at":"...","note":"...","history":[...]}, {"no":9,"skipped":true,"at":"..."}]
    total_score    INTEGER,                           -- 제출하면 채점 엔진이 채운다. 건너뛴 문항이 무응답 규칙 밖이면 NULL(산출 불가)
    band_label     TEXT,                              -- "중간 수준" 등. 총점이 없으면 NULL
    crisis_flag    INTEGER NOT NULL DEFAULT 0,        -- 최종 답 기준 위기 규칙 발동 여부 (0/1)
    started_at     TEXT NOT NULL,                     -- 한국 시간 — 주소(API)에서 채운다
    finished_at    TEXT,                              -- NULL = 아직 제출 전
    session_id     INTEGER REFERENCES class_sessions(id)   -- 학급 실시에서 만든 실시면 그 세션 번호. 혼자 한 실시는 NULL. 없는 세션의 번호는 DB가 막는다
);

-- 다른 기기 실시의 코드: 한 실시에 1회용 6자리 코드. 학생이 쓰는 교내 기기는 이 코드로만 들어온다(상담사의 토큰은 가지 않는다).
-- 2시간 뒤 만료, 한 번 열리면(opened_at) 다른 기기는 거절한다. 코드를 다시 만들면 이 줄을 지우고 새로 넣는다(옛 토큰도 무효).
-- 학급 실시로 만든 실시도 한 줄을 가진다: 코드는 빈 글자이고(세션 코드로 들어오므로) 학생 기기의 토큰에 품는 무작위 값만 쓴다. 만료는 세션의 만료 시각
--   암호화  없음(학생 정보가 아니다)
CREATE TABLE run_codes (
    id            INTEGER PRIMARY KEY,
    run_id        INTEGER NOT NULL UNIQUE REFERENCES assessment_runs(id),   -- 한 실시에 코드 하나
    code          TEXT NOT NULL,                      -- 6자리. 학급 실시의 줄은 '' (빈 글자). 색인 ix_run_codes_code
    key           TEXT NOT NULL,                      -- 토큰에 품는 무작위 값. 코드를 다시 만들면 바뀌어 옛 토큰이 맞지 않는다
    expires_at    TEXT NOT NULL,                      -- 한국 시간
    opened_at     TEXT,                               -- 학생 기기가 연 시각. NULL = 아직 열지 않음
    created_by    INTEGER NOT NULL REFERENCES counselors(id),   -- 코드를 만든 상담사(학급 실시는 세션을 연 상담사)
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_run_codes_code ON run_codes (code);

-- 학급 실시의 세션: 한 반에 세션 코드 하나. 컴퓨터실 PC마다 코드를 치고 출석번호를 고르면 그 학생의 실시(assessment_runs.session_id)가 생긴다.
-- 3시간 뒤 만료, '세션 닫기'로 끝낸다. 참여한 학생은 세션을 연 상담사의 담당이 된다
--   암호화  없음
CREATE TABLE class_sessions (
    id            INTEGER PRIMARY KEY,
    counselor_id  INTEGER NOT NULL REFERENCES counselors(id),   -- 세션을 연 상담사
    assessment_id TEXT NOT NULL REFERENCES assessments(id),
    school_year   INTEGER NOT NULL,                   -- 어느 반인가 (학년도, 학년, 반)
    grade         INTEGER NOT NULL,
    class_no      INTEGER NOT NULL,
    code          TEXT NOT NULL,                      -- 세션 코드 6자리. 색인 ix_class_sessions_code
    expires_at    TEXT NOT NULL,                      -- 한국 시간
    closed_at     TEXT,                               -- '세션 닫기'를 누른 시각. NULL = 닫지 않음
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_class_sessions_code ON class_sessions (code);

-- 학급 실시에 참여할 학생: 반의 일부만 골라 연 세션에만 줄이 있다. 줄이 없는 세션은 반 전체다(전부터 있던 세션도 그렇다)
--   암호화  없음(번호 둘뿐이다)
CREATE TABLE class_session_students (
    session_id    INTEGER NOT NULL REFERENCES class_sessions(id),
    student_id    INTEGER NOT NULL REFERENCES students(id),
    PRIMARY KEY (session_id, student_id)
);

-- 외부 실시 검사 결과 (MMPI 등 문항 전산화가 금지된 검사). 검사지·문항은 저장하지 않고, 실시 사실과 결과만 기록한다
--   암호화  summary. scores · 첨부 파일도
CREATE TABLE external_results (
    id              INTEGER PRIMARY KEY,
    student_id      INTEGER NOT NULL REFERENCES students(id),
    test_name       TEXT NOT NULL,                    -- 'MMPI-A' 등
    administered_at TEXT NOT NULL,                    -- 실시일
    administered_by TEXT,                             -- 실시 기관/플랫폼
    scores          TEXT,                             -- 척도별 점수 JSON: [{"scale":"D","t":71},...]
    summary         TEXT,                             -- 해석 요약
    attachment_path TEXT,                             -- 결과지 파일 경로 (파일도 암호화해 저장한다)
    recorded_by     INTEGER NOT NULL REFERENCES counselors(id),
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 그림검사 기록: HTP · KFD는 채점할 문항이 없다 — 그림 이미지 · 사후질문의 질문과 답 · 관찰 · 소견을 남긴다. AI 해석 없음.
CREATE TABLE drawing_records (
    id           INTEGER PRIMARY KEY,
    student_id   INTEGER NOT NULL REFERENCES students(id),
    counselor_id INTEGER NOT NULL REFERENCES counselors(id),   -- 기록한 상담사
    kind         TEXT NOT NULL,                                -- htp | kfd
    tested_on    TEXT NOT NULL,                                -- 실시일
    minutes      INTEGER,                                      -- 걸린 시간(분)
    layout       TEXT NOT NULL,                                -- combined(통합형 한 장) | separate(개별형 장마다) | single(KFD 한 장)
    inquiry      TEXT,                                         -- 사후질문 JSON {"house": "질문 – 답", ...} (암호)
    observation  TEXT,                                         -- 관찰 (암호)
    opinion      TEXT,                                         -- 상담사 소견 (암호)
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT
);
CREATE TABLE drawing_images (
    id           INTEGER PRIMARY KEY,
    record_id    INTEGER NOT NULL REFERENCES drawing_records(id),
    part         TEXT NOT NULL,                                -- combined | house | tree | person1 | person2 | family (종이마다 한 장)
    content_type TEXT NOT NULL,                                -- image/jpeg | image/png | image/webp (파일 머리로 정한다)
    size         INTEGER NOT NULL,                             -- 바이트
    data         TEXT NOT NULL,                                -- 그림 바이트 (암호, base64url)
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 축어록: 회기(상담일지)마다 하나. 음성 파일을 올리면 이 PC 안에서 글로 옮기고(faster-whisper) 상담사가 검수해 확정한다.
--   음성    표 밖(AUDIO_DIR/번호.enc)에 통째 암호화해 확정할 때까지만 둔다 — 확정하면 지우고 audio_deleted_at에 시각. 평문 음성은 디스크에 쓰지 않는다
CREATE TABLE transcripts (
    id               INTEGER PRIMARY KEY,
    note_id          INTEGER NOT NULL UNIQUE REFERENCES session_notes(id),   -- uq_transcripts_note
    counselor_id     INTEGER NOT NULL REFERENCES counselors(id),             -- 올린 사람
    source           TEXT NOT NULL,                    -- audio(음성 파일) | typed(직접 입력)
    status           TEXT NOT NULL,                    -- queued → running → done → confirmed / failed
    file_name        TEXT,                             -- 올린 파일 이름 — 암호화
    audio_path       TEXT,                             -- 암호화한 음성 파일 자리 — 지운 뒤에도 남고 audio_deleted_at으로 구분
    audio_seconds    INTEGER,                          -- 음성 길이(초)
    audio_deleted_at TEXT,
    progress         INTEGER NOT NULL DEFAULT 0,       -- 0~100 (running)
    error            TEXT,                             -- failed의 까닭 한 줄(음성 · 글 조각 없음)
    segments         TEXT,                             -- 발화 목록 JSON [{no, start, end, speaker, text, flag, done}] — 암호화. flag = 확인 필요, done = 확인함
    language         TEXT NOT NULL DEFAULT 'ko',
    model_name       TEXT,                             -- 어느 모델로 옮겼나 (turbo · small)
    transcribed_at   TEXT,
    confirmed_at     TEXT,
    confirmed_by     INTEGER REFERENCES counselors(id),
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 위기 알림: "알림이 갔는가"(created_at)와 "사람이 확인했는가"(acknowledged_*)를 분리해 기록. 알림은 지우지 않는다
--   암호화  detail
CREATE TABLE risk_alerts (
    id               INTEGER PRIMARY KEY,
    student_id       INTEGER NOT NULL REFERENCES students(id),
    run_id           INTEGER REFERENCES assessment_runs(id),  -- 어느 검사 실시에서 나왔나 (검사 밖의 신호면 NULL)
    item_no          INTEGER,                         -- 어느 문항에서 — 같은 실시·같은 문항·같은 종류는 알림 한 번
    source           TEXT NOT NULL,                   -- assessment_item(위기 응답) | crisis_item_skipped(위기 문항 건너뜀) | keyword_gate | classifier
    detail           TEXT NOT NULL,                   -- 감지 내용 (예: "PHQ-A 9번 문항 · 며칠 동안 (1점)")
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),  -- 검사 알림은 주소(API)가 한국 시간으로 직접 넣는다
    acknowledged_by  INTEGER REFERENCES counselors(id),
    acknowledged_at  TEXT                             -- NULL = 아직 아무도 확인 안 함
);

-- 민감정보 열람 감사 로그 (누가 언제 무엇을 봤는가). 남기기만 하고, 고치거나 지우는 주소는 일부러 없다
-- 누가, 언제, 어디에서, 무엇을 했는지 적는다. 모아 보는 명령은 python -m app.audit_report
CREATE TABLE audit_logs (
    id            INTEGER PRIMARY KEY,
    counselor_id  INTEGER REFERENCES counselors(id),  -- 누가. 없는 이메일로 로그인에 실패했을 땐 NULL(이메일은 detail에)
    action        TEXT NOT NULL,                      -- 아래 목록
    target_type   TEXT NOT NULL,                      -- case | run | student | note(일지) | counselor(홈, 알림 창, 학생 목록, 명단 올리기, 로그인처럼 한 사람의 화면) | db(DB 통째: 백업과 복구)
                                                      -- | transcript | drawing | result(외부 검사 결과) | session(학급 세션) | assessment(검사 정의) | form(문서 양식) | settings(학교 설정과 직인) | system(설치본 관리)
    target_id     INTEGER,                            -- 없는 이메일의 로그인 실패는 NULL
    ip            TEXT,                               -- 접속지 (IPv6까지 45자). 요청 밖(seed · 명령)은 NULL
    detail        TEXT,                               -- 로그인 실패 때 시도한 이메일 · 로그아웃 까닭(idle = 자리 비움 잠금 · lock = 머리말 '잠금' 단추)
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
-- action (코드가 적는 86가지 전부. 이 목록이 코드와 같은지는 backend/tests/test_schema_memo.py가 본다):
--   열람        view_dashboard, view_alerts, list_students, view_student, view_case, list_notes, list_runs, view_run, view_results, view_ledger,
--               view_transcript, play_audio, view_drawing_image
--   학생과 케이스  create_student, update_student, import_students, claim_student, delete_enrollment, open_case, update_case, close_case
--   일지와 축어록  discard_note, restore_note, upload_transcript, retry_transcript, edit_transcript, confirm_transcript, delete_transcript, delete_audio,
--               ai_draft, ai_summary
--   검사        delete_run, create_code, open_code, create_session, join_session, close_session, create_result, update_result, delete_result,
--               create_drawing, update_drawing, delete_drawing, add_drawing_image, delete_drawing_image, edit_assessment
--   서류        export_neis, export_ledger, export_record, export_certificate, export_results, export_summary, mark_neis, mark_ledger, edit_form, print_seal
--   접속과 계정   login, login_failed, logout, set_pin, remove_pin, create_counselor, reset_password
--   설정과 설치본  edit_settings, school_create, school_switch, school_import, school_restore, lan_on, lan_off, llm_download, llm_select, llm_remove,
--               llm_engine_on, llm_engine_off, stt_download, stt_select, stt_remove, backup_folder, backup_export, recovery_code
--   백업과 복구   backup, check_backup, restore_check, restore_db, reindex_db
--   덧붙임: 빈 실시만 지운다(delete_run). 학생 기기가 한 일(open_code, join_session)은 코드를 만들거나 세션을 연 상담사의 이름으로 남는다.
--          직인을 넣어 인쇄한 일(print_seal)의 덧붙임은 서류 이름이다. 백업과 복구의 줄은 누구가 비면 서버나 명령이 한 일이다.
--   기록하지 않는 것: 알림 폴링(/alerts/pending, 수와 번호만), 전교생 명단 찾기(이름과 자리뿐이고 점수가 없다), 백업 상태 보기(학생 정보 없음)

-- 상담 일정. 대시보드 '오늘 일정' · 학생 표 '다음 일정' · 월간 일정이 같이 쓴다
-- 학생이 있는 일정(개인상담 · 보호자 상담 · 재검사)과 없는 일정(학급 검사 · 연계 회의)을 한 표에 — 하루 일정을 시각순으로 한 번에 읽으려고
-- 집단 프로그램(회차 · 참가 · 출석)은 ⑪을 만들 때 따로 (programs 표) — 지금은 kind='other' + title로 한 줄 적어 둘 수 있다
--   암호화  note · title. 일시 · 종류 · 상태는 평문(달력 · 홈 계산)
CREATE TABLE schedule_items (
    id            INTEGER PRIMARY KEY,
    counselor_id  INTEGER NOT NULL REFERENCES counselors(id),   -- 누구의 일정인가 (대시보드는 내 일정만)
    student_id    INTEGER REFERENCES students(id),              -- NULL = 학생 없는 일정 (학급 검사 · 회의)
    relation      TEXT,                               -- 내담자별 일정의 관계: student(학생 본인) | guardian(보호자) | teacher(교사) | other(기타). 짝이 되는 상담일지의 kind와 같다. 다른 유형의 일정은 NULL
    kind          TEXT NOT NULL,                      -- counseling(개인상담) | guardian(보호자 상담) | retest(재검사) | class_test(학급 검사) | meeting(연계 회의) | other
    title         TEXT,                               -- 학생 없는 일정의 이름 ("Wee센터 연계 회의"). 학생 일정은 비워 두면 화면이 "2-1-07 · 개인상담"으로 만든다
    assessment_id TEXT REFERENCES assessments(id),    -- 재검사 · 학급 검사의 검사
    starts_at     TEXT NOT NULL,                      -- 한국 시간. 범위는 오늘에서 앞뒤 1년. 교시 칩은 화면에서 시각으로 바꿔 넣는다
    ends_at       TEXT,
    note          TEXT,                               -- 한 줄 ("검사 먼저 — PHQ-A 재검사", "전화", "컴퓨터실 · 세션 코드 발급 예정")
    status        TEXT NOT NULL DEFAULT 'planned',    -- planned | done | cancelled
    neis_group    TEXT,                               -- 학생 없는 일정의 나이스 중분류 — 학급 검사 '심리검사' · 연계 회의 '교내외의뢰' · 행정 업무는 고름. 평문(모둠 · 교사 · 기관 일의 분류)
    neis_type     TEXT,                               -- 나이스 상담구분 — 그 중분류의 목록(backend/data/neis_types.json tree)에서. 평문
    minutes       INTEGER,                            -- 걸린 시간(분)
    headcount     INTEGER,                            -- 상담인원(명)
    neis_line     TEXT,                               -- 나이스 상담내용 한 줄 — 암호화(자유 글, note · title과 같은 까닭)
    neis_title    TEXT,                               -- 나이스 상담제목 · 올린 시각 — 일지와 같은 규칙
    neis_uploaded_at TEXT,
    done_at       TEXT,                               -- 완료한 시각: 홈 '지난 일정'에 오늘 완료한 것을 흐리게 남기려고. 다시 예정 · 취소면 비운다
    source        TEXT NOT NULL DEFAULT 'manual',     -- manual(직접 등록) | retest_rule(검사 결과 수준에 따라 자동 등록 — 날짜는 바꿀 수 있다)
    source_run_id INTEGER REFERENCES assessment_runs(id),  -- 자동 등록이면 어느 검사 결과에서 나왔나
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 메모: 대시보드의 체크 목록. 상담사 개인용, 학생 연결 없음 — 필요해지면 student_id를 더한다
--   암호화  content
CREATE TABLE memos (
    id            INTEGER PRIMARY KEY,
    counselor_id  INTEGER NOT NULL REFERENCES counselors(id),
    content       TEXT NOT NULL,                      -- 자유 글
    done_at       TEXT,                               -- NULL = 아직 안 함 (체크하면 시각이 들어간다)
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 문서 양식: 상담사가 화면에서 고친 양식 — 문서마다 한 줄, 학교 공용. 줄이 없으면 공식 기본 양식(backend/app/services/forms.py)
--   kind   ledger(상담관리대장) | record(학생별 상담기록) | certificate(상담 사실 확인서)
--   spec   JSON — 제목 · 묶음(칸: 자료 키 · 이름 · 보임 · 윗줄 묶음) · 문구. 칸 이름뿐이라 암호화하지 않는다
CREATE TABLE form_templates (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL UNIQUE,
    spec          TEXT NOT NULL,
    updated_by    INTEGER REFERENCES counselors(id),   -- 마지막으로 고친 상담사
    updated_at    TEXT NOT NULL                        -- 한국 시간
);

-- 학교 설정: 학교 공용 한 줄(id = 1). 줄이 없으면 기본값(backend/app/services/settings.py) — 처음 저장할 때 생긴다.
CREATE TABLE school_settings (
    id               INTEGER PRIMARY KEY,               -- 늘 1
    name             TEXT NOT NULL,                     -- 학교 이름 (확인서 '학교' 칸 · 대장 '(학교)-학년-반'). '' = 아직 안 적음
    wee              TEXT NOT NULL,                     -- Wee클래스 | Wee센터 — 나이스 파일의 Wee설치여부
    second_term_from TEXT NOT NULL,                     -- 2학기 시작일 'MM-DD' (기본 09-01)
    periods          TEXT NOT NULL,                     -- 교시 시작 시각 JSON ["09:00", …] 1~10개 — 일정 · 상담일지의 교시 버튼
    updated_by       INTEGER REFERENCES counselors(id), -- 마지막으로 고친 상담사
    updated_at       TEXT NOT NULL                      -- 한국 시간
);

-- 학교 직인 그림: 학교 공용 한 줄(id = 1). 올리기 전에는 줄이 없다. 서류 맺음 부분의 '학교장 (직인)' 자리에 넣어 인쇄할 그림.
CREATE TABLE school_seals (
    id           INTEGER PRIMARY KEY,               -- 늘 1
    content_type TEXT NOT NULL,                     -- image/png | image/jpeg | image/webp (파일 머리로 정한다). 화면은 긴 변 600px PNG로 바꿔 올린다
    size         INTEGER NOT NULL,                  -- 바이트 (서버 상한 1MB)
    data         TEXT NOT NULL,                     -- 그림 바이트 (암호, base64url)
    uploaded_by  INTEGER REFERENCES counselors(id), -- 올린 상담사
    uploaded_at  TEXT NOT NULL                      -- 한국 시간
);
