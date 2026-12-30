-- 이음노트 테이블 구조 (SQLite)
-- 전체 구조를 한눈에 보려고 정리한 문서다. 실제 테이블은 alembic/versions의 마이그레이션이 만든다.
-- 테이블, 칸, NOT NULL, 외래 키가 app/models.py와 같은지는 tests/test_schema_memo.py가 확인한다.
--
-- [암호화] 칸은 AES-256-GCM으로 암호화한 문자열(enc:v1:...)로 저장한다. 타입은 복호화한 값 기준으로 적었다.
-- created_at은 DB가 UTC로, 나머지 시각은 서버가 한국 시간으로 넣는다.

-- 상담사 계정
CREATE TABLE counselors (
    id               INTEGER PRIMARY KEY,
    email            TEXT NOT NULL UNIQUE,
    password_hash    TEXT NOT NULL,                      -- Argon2
    name             TEXT NOT NULL,
    role             TEXT NOT NULL DEFAULT 'counselor',  -- counselor | admin
    ledger_until     TEXT,                               -- 결재를 올린 상담관리대장 기간의 끝
    neis_category    TEXT,                               -- 나이스 상담분류: 전문상담 | 순회상담
    neis_affiliation TEXT,                               -- 나이스 상담사소속. NULL이면 전문상담교사
    key_wrap         TEXT,                               -- 비밀번호로 감싼 DATA_KEY. 백업 파일에 함께 넣는다
    pin_hash         TEXT,                               -- 잠금 해제 PIN. NULL이면 비밀번호로만 푼다
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 학생. 지금 학년도의 자리(학년, 반, 번호)를 가진다
-- 자리는 유일성 제약과 정렬에 쓰여 암호화하지 않는다
CREATE TABLE students (
    id                     INTEGER PRIMARY KEY,
    name                   TEXT NOT NULL,
    school_year            INTEGER NOT NULL,              -- 3월 1일 시작
    grade                  INTEGER NOT NULL,
    class_no               INTEGER NOT NULL,
    number                 INTEGER NOT NULL,
    birth_date             TEXT,
    concern_group          TEXT,                          -- [암호화] 정서행동특성검사 general(일반관리군) | priority(우선관리군)
    suicide_risk           INTEGER NOT NULL DEFAULT 0,    -- [암호화] 같은 검사의 자살위험군
    consent_at             TEXT,                          -- 상담 동의일
    consent_by             TEXT,                          -- student | guardian. 만 14세 미만은 guardian만
    phone                  TEXT,                          -- [암호화]
    guardians              TEXT,                          -- [암호화] [{relation, name, phone}]
    agencies               TEXT,                          -- [암호화] 연계기관 [{kind, name, contact, phone, referred_on, note}]
    gender                 TEXT,                          -- M | F
    memo                   TEXT,                          -- [암호화]
    recording_consent_at   TEXT,                          -- 보호자 녹음 동의일. 있어야 음성을 올릴 수 있다
    recording_consent_note TEXT,                          -- [암호화]
    counselor_id           INTEGER REFERENCES counselors(id),  -- 담당 상담사. 명단으로만 올린 학생은 NULL
    created_at             TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (school_year, grade, class_no, number)
);

-- 학적 이력. 학생마다 학년도별로 한 줄
CREATE TABLE student_enrollments (
    id          INTEGER PRIMARY KEY,
    student_id  INTEGER NOT NULL REFERENCES students(id),
    school_year INTEGER NOT NULL,
    grade       INTEGER NOT NULL,
    class_no    INTEGER NOT NULL,
    number      INTEGER NOT NULL,
    status      TEXT NOT NULL DEFAULT 'enrolled',  -- enrolled(재학) | transferred(전출) | on_leave(휴학) | exempted(면제) | deferred(유예)
                                                   -- | removed(제적) | withdrawn(자퇴) | expelled(퇴학) | graduated(졸업)
    started_on  TEXT,                              -- 학년도 중간에 전입한 날
    ended_on    TEXT,                              -- 전출이나 졸업처럼 학적이 바뀐 날
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (student_id, school_year)
);
CREATE INDEX ix_student_enrollments_class ON student_enrollments (school_year, grade, class_no);

-- 상담 케이스. 한 학생이 시기를 달리해 여러 번 접수할 수 있다
CREATE TABLE cases (
    id          INTEGER PRIMARY KEY,
    student_id  INTEGER NOT NULL REFERENCES students(id),
    opened_at   TEXT NOT NULL DEFAULT (datetime('now')),
    closed_at   TEXT,
    status      TEXT NOT NULL DEFAULT 'open',      -- open | monitoring | closed
    risk_level  TEXT NOT NULL DEFAULT 'none',      -- [암호화] none | watch | elevated | crisis
    summary     TEXT,                              -- [암호화] 종결 요약
    case_no     TEXT UNIQUE,                       -- '2026-001' (학년도-순번)
    formulation TEXT                               -- [암호화] 사례개념화
);
-- 진행 중인 케이스는 학생마다 하나
CREATE UNIQUE INDEX uq_cases_one_active_per_student ON cases (student_id) WHERE status != 'closed';

-- 상담일지
CREATE TABLE session_notes (
    id               INTEGER PRIMARY KEY,
    student_id       INTEGER NOT NULL REFERENCES students(id),
    case_id          INTEGER REFERENCES cases(id),       -- 접수 전 기록이면 NULL
    pre_intake       INTEGER NOT NULL DEFAULT 0,         -- 케이스 없이 쓴 기록. 접수한 뒤에도 회기로 세지 않는다
    counselor_id     INTEGER NOT NULL REFERENCES counselors(id),
    held_at          TEXT NOT NULL,                      -- 상담 일시
    kind             TEXT NOT NULL DEFAULT 'student',    -- student | guardian | teacher | other
    content          TEXT NOT NULL,                      -- [암호화]
    next_plan        TEXT,                               -- [암호화]
    method           TEXT NOT NULL DEFAULT 'in_person',  -- in_person | phone | online
    minutes          INTEGER,
    neis_type        TEXT,                               -- [암호화] 나이스 상담구분. 목록은 data/neis_types.json
    neis_line        TEXT,                               -- [암호화] 나이스 상담내용. NULL이면 내보낼 때 자동으로 채운다
    neis_title       TEXT,                               -- 나이스 상담제목 '20261029_1'
    neis_uploaded_at TEXT,
    school_year      INTEGER,                            -- 상담 당시의 학년도, 학년, 반
    grade            INTEGER,
    class_no         INTEGER,
    schedule_id      INTEGER UNIQUE REFERENCES schedule_items(id),
    discarded_at     TEXT,                               -- 삭제한 시각. DB에서 지우지는 않는다
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 검사 정의. 기본 제공 검사는 data/assessments/*.json에서 읽어 넣는다
CREATE TABLE assessments (
    id                TEXT PRIMARY KEY,                -- 'phq_a', 'gad_7'
    name              TEXT NOT NULL,
    definition        TEXT NOT NULL,                   -- 문항, 보기, 채점 규칙, 위기 규칙 JSON
    version           TEXT NOT NULL,
    owner_id          INTEGER REFERENCES counselors(id),  -- 기본 제공 검사는 NULL
    visibility        TEXT NOT NULL DEFAULT 'builtin',    -- builtin | private | shared
    status            TEXT NOT NULL DEFAULT 'active',     -- draft | active | retired
    license_confirmed INTEGER NOT NULL DEFAULT 0,
    license_note      TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 검사 실시
CREATE TABLE assessment_runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id     INTEGER NOT NULL REFERENCES students(id),
    assessment_id  TEXT NOT NULL REFERENCES assessments(id),
    mode           TEXT NOT NULL,                      -- paper | onscreen | class
    battery_run_id INTEGER,                            -- 검사 묶음용. 아직 쓰지 않는다
    responses      TEXT,                               -- [암호화] [{no, value, at, note, history}, {no, skipped, at}]
    total_score    INTEGER,                            -- [암호화] 산출할 수 없으면 NULL
    band_label     TEXT,                               -- [암호화] '중간 수준'
    crisis_flag    INTEGER NOT NULL DEFAULT 0,         -- [암호화]
    started_at     TEXT NOT NULL,
    finished_at    TEXT,                               -- 제출 전이면 NULL
    session_id     INTEGER REFERENCES class_sessions(id)  -- 학급 실시로 만든 검사일 때만
);

-- 다른 기기에서 실시할 때 쓰는 1회용 코드. 2시간 뒤 만료된다
CREATE TABLE run_codes (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER NOT NULL UNIQUE REFERENCES assessment_runs(id),
    code       TEXT NOT NULL,                          -- 6자리. 학급 실시는 세션 코드를 쓰므로 빈 문자열
    key        TEXT NOT NULL,                          -- 토큰에 넣는 무작위 값. 코드를 다시 만들면 이전 토큰이 무효가 된다
    expires_at TEXT NOT NULL,
    opened_at  TEXT,                                   -- 학생 기기가 연 시각. 그 뒤로는 다른 기기를 거절한다
    created_by INTEGER NOT NULL REFERENCES counselors(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_run_codes_code ON run_codes (code);

-- 학급 실시. 학생은 세션 코드와 출석번호로 참여한다. 3시간 뒤 만료된다
CREATE TABLE class_sessions (
    id            INTEGER PRIMARY KEY,
    counselor_id  INTEGER NOT NULL REFERENCES counselors(id),
    assessment_id TEXT NOT NULL REFERENCES assessments(id),
    school_year   INTEGER NOT NULL,
    grade         INTEGER NOT NULL,
    class_no      INTEGER NOT NULL,
    code          TEXT NOT NULL,
    expires_at    TEXT NOT NULL,
    closed_at     TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_class_sessions_code ON class_sessions (code);

-- 학급의 일부만 참여할 때 그 학생들. 전체가 참여하면 비어 있다
CREATE TABLE class_session_students (
    session_id INTEGER NOT NULL REFERENCES class_sessions(id),
    student_id INTEGER NOT NULL REFERENCES students(id),
    PRIMARY KEY (session_id, student_id)
);

-- 외부에서 실시한 검사의 결과 (MMPI 등)
CREATE TABLE external_results (
    id              INTEGER PRIMARY KEY,
    student_id      INTEGER NOT NULL REFERENCES students(id),
    test_name       TEXT NOT NULL,
    administered_at TEXT NOT NULL,
    administered_by TEXT,
    scores          TEXT,                              -- [암호화] [{scale, t}]
    summary         TEXT,                              -- [암호화]
    attachment_path TEXT,
    recorded_by     INTEGER NOT NULL REFERENCES counselors(id),
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 그림검사(HTP, KFD) 기록
CREATE TABLE drawing_records (
    id           INTEGER PRIMARY KEY,
    student_id   INTEGER NOT NULL REFERENCES students(id),
    counselor_id INTEGER NOT NULL REFERENCES counselors(id),
    kind         TEXT NOT NULL,                        -- htp | kfd
    tested_on    TEXT NOT NULL,
    minutes      INTEGER,
    layout       TEXT NOT NULL,                        -- combined | separate | single
    inquiry      TEXT,                                 -- [암호화] 사후질문 {house, tree, ...}
    observation  TEXT,                                 -- [암호화]
    opinion      TEXT,                                 -- [암호화]
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT
);

CREATE TABLE drawing_images (
    id           INTEGER PRIMARY KEY,
    record_id    INTEGER NOT NULL REFERENCES drawing_records(id),
    part         TEXT NOT NULL,                        -- combined | house | tree | person1 | person2 | family
    content_type TEXT NOT NULL,                        -- image/jpeg | image/png | image/webp
    size         INTEGER NOT NULL,
    data         TEXT NOT NULL,                        -- [암호화]
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 축어록. 상담일지마다 하나
CREATE TABLE transcripts (
    id               INTEGER PRIMARY KEY,
    note_id          INTEGER NOT NULL UNIQUE REFERENCES session_notes(id),
    counselor_id     INTEGER NOT NULL REFERENCES counselors(id),
    source           TEXT NOT NULL,                    -- audio | typed
    status           TEXT NOT NULL,                    -- queued | running | done | confirmed | failed
    file_name        TEXT,                             -- [암호화]
    audio_path       TEXT,                             -- 암호화한 음성 파일. 확정하면 지운다
    audio_seconds    INTEGER,
    audio_deleted_at TEXT,
    progress         INTEGER NOT NULL DEFAULT 0,       -- 퍼센트
    error            TEXT,
    segments         TEXT,                             -- [암호화] [{no, start, end, speaker, text, flag, done}]
    language         TEXT NOT NULL DEFAULT 'ko',
    model_name       TEXT,
    transcribed_at   TEXT,
    confirmed_at     TEXT,
    confirmed_by     INTEGER REFERENCES counselors(id),
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 위기 알림. 실시와 문항마다 하나
CREATE TABLE risk_alerts (
    id              INTEGER PRIMARY KEY,
    student_id      INTEGER NOT NULL REFERENCES students(id),
    run_id          INTEGER REFERENCES assessment_runs(id),
    item_no         INTEGER,
    source          TEXT NOT NULL,                     -- assessment_item(위기 응답) | crisis_item_skipped(위기 문항 무응답)
    detail          TEXT NOT NULL,                     -- [암호화] 'PHQ-A 9번 문항 며칠 동안(1점)'
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    acknowledged_by INTEGER REFERENCES counselors(id),
    acknowledged_at TEXT                               -- 확인 전이면 NULL
);

-- 접속기록. 추가만 하고 수정하거나 삭제하지 않는다
CREATE TABLE audit_logs (
    id           INTEGER PRIMARY KEY,
    counselor_id INTEGER REFERENCES counselors(id),    -- 없는 이메일로 로그인에 실패하면 NULL
    action       TEXT NOT NULL,                        -- 아래 목록
    target_type  TEXT NOT NULL,                        -- case | run | student | note | transcript | drawing | result | session
                                                       -- | assessment | form | settings | counselor | db | system
    target_id    INTEGER,
    ip           TEXT,
    detail       TEXT,                                 -- 실패한 로그인의 이메일, 로그아웃 사유, 인쇄한 서류 이름 등
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
-- action (모두 86가지):
--   열람            view_dashboard, view_alerts, list_students, view_student, view_case, list_notes, list_runs, view_run, view_results, view_ledger,
--                   view_transcript, play_audio, view_drawing_image
--   학생과 케이스   create_student, update_student, import_students, claim_student, delete_enrollment, open_case, update_case, close_case
--   일지와 축어록   discard_note, restore_note, upload_transcript, retry_transcript, edit_transcript, confirm_transcript, delete_transcript, delete_audio,
--                   ai_draft, ai_summary
--   검사            delete_run, create_code, open_code, create_session, join_session, close_session, create_result, update_result, delete_result,
--                   create_drawing, update_drawing, delete_drawing, add_drawing_image, delete_drawing_image, edit_assessment
--   서류            export_neis, export_ledger, export_record, export_certificate, export_results, export_summary, mark_neis, mark_ledger, edit_form, print_seal
--   접속과 계정     login, login_failed, logout, set_pin, remove_pin, create_counselor, reset_password
--   설정            edit_settings, school_create, school_switch, school_import, school_restore, lan_on, lan_off, llm_download, llm_select, llm_remove,
--                   llm_engine_on, llm_engine_off, stt_download, stt_select, stt_remove, backup_folder, backup_export, recovery_code
--   백업과 복원     backup, check_backup, restore_check, restore_db, reindex_db

-- 상담 일정
CREATE TABLE schedule_items (
    id               INTEGER PRIMARY KEY,
    counselor_id     INTEGER NOT NULL REFERENCES counselors(id),
    student_id       INTEGER REFERENCES students(id),    -- 학급 검사, 회의처럼 학생이 없는 일정이면 NULL
    kind             TEXT NOT NULL,                      -- student | program | admin | other
    relation         TEXT,                               -- student | guardian | teacher | other. 짝이 되는 일지의 kind와 같다
    title            TEXT,                               -- [암호화]
    assessment_id    TEXT REFERENCES assessments(id),
    starts_at        TEXT NOT NULL,
    ends_at          TEXT,
    note             TEXT,                               -- [암호화]
    status           TEXT NOT NULL DEFAULT 'planned',    -- planned | done | cancelled
    done_at          TEXT,
    neis_group       TEXT,                               -- 학생 없는 일정을 나이스에 올릴 때 쓰는 칸 (중분류, 상담구분, 시간, 인원, 내용)
    neis_type        TEXT,
    minutes          INTEGER,
    headcount        INTEGER,
    neis_line        TEXT,                               -- [암호화]
    neis_title       TEXT,
    neis_uploaded_at TEXT,
    source           TEXT NOT NULL DEFAULT 'manual',     -- manual | retest_rule(검사 결과에 따라 자동 등록)
    source_run_id    INTEGER REFERENCES assessment_runs(id),
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 대시보드의 메모
CREATE TABLE memos (
    id           INTEGER PRIMARY KEY,
    counselor_id INTEGER NOT NULL REFERENCES counselors(id),
    content      TEXT NOT NULL,                          -- [암호화]
    done_at      TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 상담사가 고친 문서 양식. 고치지 않은 문서는 기본 양식(app/services/forms.py)을 쓴다
CREATE TABLE form_templates (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL UNIQUE,                     -- ledger | record | certificate
    spec       TEXT NOT NULL,                            -- 제목, 칸, 문구 JSON
    updated_by INTEGER REFERENCES counselors(id),
    updated_at TEXT NOT NULL
);

-- 학교 설정 (한 줄만)
CREATE TABLE school_settings (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL,
    wee              TEXT NOT NULL,                      -- Wee클래스 | Wee센터
    second_term_from TEXT NOT NULL,                      -- 2학기 시작일 'MM-DD'
    periods          TEXT NOT NULL,                      -- 교시 시작 시각 ["09:00", ...]
    updated_by       INTEGER REFERENCES counselors(id),
    updated_at       TEXT NOT NULL
);

-- 학교 직인 그림 (한 줄만)
CREATE TABLE school_seals (
    id           INTEGER PRIMARY KEY,
    content_type TEXT NOT NULL,
    size         INTEGER NOT NULL,
    data         TEXT NOT NULL,                          -- [암호화]
    uploaded_by  INTEGER REFERENCES counselors(id),
    uploaded_at  TEXT NOT NULL
);
