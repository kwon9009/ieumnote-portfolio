"""체험판 (config.TRIAL, core/trial.py, vercel_app.py): 비밀번호 없이 들어가는 주소는 체험판에만 있고, 계정과 서버 설정을 바꾸는 요청은 받지 않으며,
서버리스에서 켜질 수 있다(임시 폴더 밖에 쓰지 않고, 음성 인식 패키지 없이, 켜질 때마다 같은 자료로)."""
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.trial import MESSAGE, TrialMiddleware, is_closed
from app.main import app
from app.models import AuditLog, Counselor
from app.routers import auth

BACKEND = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("method", "path"), [
    ("PUT", "/api/counselors/me/password"), ("PUT", "/api/counselors/me/pin"), ("POST", "/api/counselors/me/pin/remove"),
    ("POST", "/api/counselors"), ("POST", "/api/counselors/2/password"),
    ("POST", "/api/system/llm/download"), ("DELETE", "/api/system/stt/turbo"), ("POST", "/api/system/restore"), ("POST", "/api/backup"),
    ("GET", "/api/system/backup/export"),
])
def test_closed_in_the_trial(method, path):
    assert is_closed(method, path)


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/counselors"), ("GET", "/api/system/state"), ("GET", "/api/backup"),
    ("POST", "/api/students"), ("POST", "/api/runs"), ("PUT", "/api/runs/1/answers/3"), ("DELETE", "/api/notes/4"), ("PUT", "/api/settings/school"),
    ("POST", "/api/countersign"),   # 앞 글자만 같은 다른 주소
])
def test_open_in_the_trial(method, path):
    assert not is_closed(method, path)


def test_the_middleware_answers_before_the_router(client, login_as, db):
    """막은 요청은 라우터에 닿지 않는다(비밀번호가 그대로다). 나머지는 평소처럼 답한다"""
    headers = login_as("test@school.kr")
    before = db.query(Counselor).filter_by(email="test@school.kr").one().password_hash
    trial = TestClient(TrialMiddleware(app))
    refused = trial.put("/api/counselors/me/password", headers=headers, json={"current": "test-pass-1234", "password": "another-pass-1"})
    assert (refused.status_code, refused.json()) == (403, {"detail": MESSAGE})
    db.expire_all()
    assert db.query(Counselor).filter_by(email="test@school.kr").one().password_hash == before
    assert trial.get("/api/students", headers=headers).status_code == 200


def test_the_door_without_a_password_exists_only_in_the_trial(client, db, monkeypatch):
    assert client.post("/api/auth/trial").status_code == 404
    assert db.query(AuditLog).filter_by(action="login").count() == 0
    monkeypatch.setattr(auth, "TRIAL", True)
    token = client.post("/api/auth/trial").json()["access_token"]
    first = db.query(Counselor).order_by(Counselor.id).first()
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()["email"] == first.email
    assert db.query(AuditLog).filter_by(action="login").one().detail == "trial"   # 들어온 것은 접속기록에 남는다


def test_the_trial_switch_refuses_a_real_server():
    """실제 기록이 있는 서버(prod)에 TRIAL=1이 잘못 들어가면 서버가 서지 않는다"""
    env = {**os.environ, "APP_ENV": "prod", "TRIAL": "1", "JWT_SECRET": secrets.token_urlsafe(32), "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-c", "import app.core.config"], cwd=BACKEND, env=env, capture_output=True, encoding="utf-8")
    assert done.returncode != 0 and "TRIAL=1은 APP_ENV=demo에서만" in done.stderr


# 입구(vercel_app)를 다른 프로세스에서 켠다. 켜지는 동안 임시 폴더 밖에 쓴 자리를 모은다: 서버리스에서는 임시 폴더 말고는 쓸 수 없다
BOOT = """
import contextlib, io, json, os, sys, tempfile
TEMP = os.path.normcase(os.path.realpath(tempfile.gettempdir()))
outside = set()

def watch(event, args):
    if event == "open":
        path, mode, flags = args
        if not (any(letter in (mode or "") for letter in "wax+") or (flags or 0) & (os.O_WRONLY | os.O_RDWR)):
            return
    elif event in ("os.mkdir", "os.remove", "os.rename", "sqlite3.connect"):
        path = args[0]
    else:
        return
    if not isinstance(path, (str, bytes)):
        return
    text = os.fsdecode(path)
    if text != ":memory:" and "__pycache__" not in text and not os.path.normcase(os.path.realpath(text)).startswith(TEMP):
        outside.add(event + " " + text)

sys.addaudithook(watch)
with contextlib.redirect_stdout(io.StringIO()):
    from vercel_app import app
    from fastapi.testclient import TestClient
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + client.post("/api/auth/trial").json()["access_token"]}
        students = client.get("/api/students", headers=headers).json()
        closed = client.post("/api/backup", headers=headers).status_code
        speech = client.get("/api/assistant/status", headers=headers).json()["reason"]
        typo = client.post("/api/go", json={"code": "000000"})
print(json.dumps({"outside": sorted(outside), "students": [[one["id"], one["name"]] for one in students], "closed": closed, "ai": speech, "typo": [typo.status_code, typo.json()["detail"]],
                  "speech": "faster_whisper" in sys.modules}))
"""


def temp_in(folder: Path) -> dict[str, str]:
    """임시 폴더의 자리를 정하는 환경변수(운영체제마다 이름이 다르다). 입구가 만든 폴더가 시험이 끝나면 함께 지워진다"""
    return {"TMPDIR": str(folder), "TEMP": str(folder), "TMP": str(folder)}


def test_the_serverless_entry_boots_the_same_school_every_time(tmp_path):
    """두 번 켠다(서버리스는 여럿이 따로 켜질 수 있다): 학생의 번호와 이름이 같아야, 다른 서버로 간 요청도 같은 학생을 연다"""
    env = {**os.environ, "JWT_SECRET": secrets.token_urlsafe(32), "PYTHONUTF8": "1", **temp_in(tmp_path)}
    boots = [subprocess.Popen([sys.executable, "-c", BOOT], cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") for _ in range(2)]
    results = []
    for boot in boots:
        out, err = boot.communicate(timeout=120)
        assert boot.returncode == 0, err[-2000:]
        results.append(json.loads(out.strip().splitlines()[-1]))
    first, second = results
    assert first["outside"] == []
    assert len(first["students"]) > 40 and first["students"] == second["students"]
    assert first["closed"] == 403
    assert first["ai"].startswith("체험판에는 AI 모델을 넣지 않았습니다")
    assert first["typo"] == [404, "코드가 맞지 않거나 시간이 지났어요. 선생님께 확인해 주세요."]   # 어느 서버도 모르는 코드는 브라우저가 번호 없이 보낸다(visitor.ts)
    assert first["speech"] is False   # 체험판의 설치 목록(requirements.txt)에는 음성 인식 패키지가 없다


def test_the_serverless_entry_needs_a_signing_key(tmp_path):
    """JWT_SECRET을 넣지 않으면 켜지지 않는다: 켜질 때마다 키가 바뀌면 방문자의 로그인이 이유 없이 끊긴다"""
    env = {key: value for key, value in os.environ.items() if key != "JWT_SECRET"}
    env.update(temp_in(tmp_path), PYTHONUTF8="1", JWT_SECRET="")   # 빈 값: .env가 있어도 읽지 않게 이름을 남긴다
    done = subprocess.run([sys.executable, "-c", "import vercel_app"], cwd=BACKEND, env=env, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode != 0 and "JWT_SECRET 환경변수가 설정되지 않았습니다" in done.stderr
