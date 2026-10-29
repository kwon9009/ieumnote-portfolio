"""F5-1a: 학생 기록 칸 암호화 함수 · DATA_KEY 읽기 · DB 엔진 설정(지운 글 덮어쓰기 · 오류에 값 안 싣기) 시험.

키는 conftest가 넣은 무작위 DATA_KEY — 개발 PC의 진짜 키(.env)는 쓰지 않는다.
"""
import base64
import secrets

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.core import crypto
from app.core.config import DATA_KEY, _read_data_key
from app.database import make_engine

AAD = "session_notes.content"
SECRET = "SECRET-NOTE-7f3a 학생이 쓴 말"


def test_round_trip_keeps_bytes_and_hides_text():
    plain = SECRET.encode("utf-8")
    token = crypto.encrypt(plain, AAD)
    assert token.startswith("enc:v1:") and "=" not in token
    assert "SECRET" not in token and "학생" not in token
    # 길이 = 머리 + base64url(nonce 12 + 평문 + 태그 16), '=' 없이
    assert len(token) == len(crypto.PREFIX) + (4 * (crypto.NONCE_BYTES + len(plain) + crypto.TAG_BYTES) + 2) // 3
    assert crypto.decrypt(token, AAD) == plain
    assert crypto.is_token(token) and not crypto.is_token(SECRET) and not crypto.is_token(None)
    assert crypto._aad(AAD) == b"ieumnote:v1:" + AAD.encode("ascii")   # 이름표에 형식 · 버전 머리까지 — v2 값을 v1로 풀지 못하게


def test_same_text_becomes_different_each_time():
    """nonce가 매번 새로 — 같은 일지 글이 두 번 저장돼도 암호문으로는 같은 글인지 알 수 없다"""
    first, second = crypto.encrypt(b"same", AAD), crypto.encrypt(b"same", AAD)
    assert first != second
    assert crypto.decrypt(first, AAD) == crypto.decrypt(second, AAD) == b"same"


def test_other_column_or_other_key_cannot_open():
    token = crypto.encrypt(b"x", AAD)
    others = [
        ("session_notes.next_plan", crypto.FIELD_KEY),                                    # 다른 칸으로 옮겨 붙인 값
        (AAD, crypto.derive_key(secrets.token_bytes(32), b"ieumnote/field/v1")),           # 다른 DATA_KEY
        (AAD, DATA_KEY),                                                                   # 용도별 키를 만들지 않고 DATA_KEY 그대로
        (AAD, crypto.derive_key(DATA_KEY, b"ieumnote/backup/v1")),                         # 같은 DATA_KEY의 다른 용도(백업) 키
    ]
    for aad, key in others:
        with pytest.raises(crypto.DecryptError):
            crypto.decrypt(token, aad, key)


def test_changed_or_malformed_values_fail_without_leaking():
    token = crypto.encrypt(SECRET.encode("utf-8"), AAD)
    at = len(crypto.PREFIX) + 20   # 가운데 글자 하나를 바꾼다(끝 글자는 안 쓰는 비트일 수 있다)
    changed = token[:at] + ("A" if token[at] != "A" else "Q") + token[at + 1:]
    bad_values = [changed, token[:20], token[len(crypto.PREFIX):], "enc:v1:", "enc:v1:@@@@", "enc:v1:" + "A" * 41, "enc:v1:" + "A" * 44,
                  "enc:v1:AAAA", "enc:v1:AA",   # 28바이트(nonce + 태그)보다 짧게 풀리는 값 — 길이 검사가 없으면 라이브러리의 ValueError가 그대로 올라온다
                  SECRET, "", None, 123]
    for bad in bad_values:
        with pytest.raises(crypto.DecryptError) as caught:
            crypto.decrypt(bad, AAD)
        message = str(caught.value)
        assert AAD in message and "SECRET" not in message
        assert caught.value.__cause__ is None and caught.value.__context__ is None   # 원인 예외(평문 조각이 들 수 있는)가 이어 붙지 않는다


def test_decrypt_error_is_not_a_value_error():
    """입력 검사용 'except ValueError'가 복호화 실패를 조용히 삼키지 않게"""
    assert not issubclass(crypto.DecryptError, ValueError)


def test_pack_hides_length_and_keeps_type():
    """결정 32: 위험도 · 관심군 · 자살위험 · 총점처럼 값이 몇 가지뿐인 칸은 암호문 길이가 모두 같아야 한다 — 풀면 원래 타입 그대로"""
    values = [None, True, False, 0, 27, "none", "watch", "elevated", "crisis", "general", "priority"]
    tokens = [crypto.encrypt(crypto.pack(value, 16), "cases.risk_level") for value in values]
    assert len({len(token) for token in tokens}) == 1
    for value, token in zip(values, tokens):
        back = crypto.unpack(crypto.decrypt(token, "cases.risk_level"))
        assert back == value and type(back) is type(value)


def test_pack_refuses_values_longer_than_the_block():
    with pytest.raises(ValueError) as caught:
        crypto.pack("x" * 20, 16)
    assert "xxxx" not in str(caught.value)


def test_pad_and_growing_pack():
    """pad: 길이를 block의 배수로(JSON 칸 — 검사 응답). pack(grow=True): block을 넘는 글은 다음 배수로 — 수준 이름 · 알림 내용(F5-1b)"""
    assert crypto.pad(b"[1]", 8) == b"[1]     " and crypto.pad(b"12345678", 8) == b"12345678" and crypto.pad(b"123456789", 8) == b"123456789" + b" " * 7
    long_label = "아주 긴 등록 검사 이름" * 10   # JSON으로 300바이트 남짓
    packed = crypto.pack(long_label, 160, grow=True)
    assert len(packed) % 160 == 0 and len(packed) > 160 and crypto.unpack(packed) == long_label
    assert len(crypto.pack("짧은 이름", 160, grow=True)) == 160   # 넘지 않으면 grow와 상관없이 block 그대로
    with pytest.raises(ValueError):
        crypto.pack(long_label, 160)


def test_read_data_key_accepts_only_the_generated_shape():
    jwt_secret = secrets.token_urlsafe(48)
    good = secrets.token_urlsafe(32)
    key = _read_data_key(good, jwt_secret)
    assert key == base64.urlsafe_b64decode(good + "=") and len(key) == 32
    assert len(DATA_KEY) == 32
    for bad in [None, "", f'"{good}"', good + "A", good[:-1], good[:-1] + " ", secrets.token_hex(32)]:
        with pytest.raises(RuntimeError) as caught:
            _read_data_key(bad, jwt_secret)
        assert not bad or bad not in str(caught.value)   # 넣은 값을 오류 문장에 싣지 않는다
    with pytest.raises(RuntimeError):
        _read_data_key(jwt_secret[:43], jwt_secret[:43])   # JWT_SECRET과 같은 값은 거절


def test_engine_overwrites_deleted_text_and_checks_foreign_keys(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'pragma.db'}")
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA secure_delete")).scalar() == 1
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
    engine.dispose()


def test_sql_errors_do_not_carry_the_values(tmp_path):
    """저장 중 오류 하나로 학생 글이 서버 기록(터미널 · journald)에 남지 않게 — 엔진의 hide_parameters"""
    engine = make_engine(f"sqlite:///{tmp_path / 'hidden.db'}")
    with engine.connect() as conn, pytest.raises(OperationalError) as caught:
        conn.execute(text("INSERT INTO no_such_table (note) VALUES (:note)"), {"note": SECRET})
    message = str(caught.value)
    assert "SECRET" not in message and "hide_parameters" in message
    engine.dispose()
