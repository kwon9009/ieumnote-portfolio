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
    assert token.startswith("enc:v1:")
    assert "=" not in token
    assert "SECRET" not in token
    assert "학생" not in token
    # 머리 + base64url(nonce 12 + 평문 + 태그 16), '=' 없음
    assert len(token) == len(crypto.PREFIX) + (4 * (crypto.NONCE_BYTES + len(plain) + crypto.TAG_BYTES) + 2) // 3
    assert crypto.decrypt(token, AAD) == plain
    assert crypto.is_token(token)
    assert not crypto.is_token(SECRET)
    assert not crypto.is_token(None)
    assert crypto._aad(AAD) == b"ieumnote:v1:" + AAD.encode("ascii")


def test_same_text_becomes_different_each_time():
    first, second = crypto.encrypt(b"same", AAD), crypto.encrypt(b"same", AAD)
    assert first != second
    assert crypto.decrypt(first, AAD) == crypto.decrypt(second, AAD) == b"same"


def test_other_column_or_other_key_cannot_open():
    token = crypto.encrypt(b"x", AAD)
    others = [
        ("session_notes.next_plan", crypto.FIELD_KEY),
        (AAD, crypto.derive_key(secrets.token_bytes(32), b"ieumnote/field/v1")),
        (AAD, DATA_KEY),
        (AAD, crypto.derive_key(DATA_KEY, b"ieumnote/backup/v1")),
    ]
    for aad, key in others:
        with pytest.raises(crypto.DecryptError):
            crypto.decrypt(token, aad, key)


def test_changed_or_malformed_values_fail_without_leaking():
    token = crypto.encrypt(SECRET.encode("utf-8"), AAD)
    at = len(crypto.PREFIX) + 20
    changed = token[:at] + ("A" if token[at] != "A" else "Q") + token[at + 1 :]
    bad_values = [
        changed,
        token[:20],
        token[len(crypto.PREFIX) :],
        "enc:v1:",
        "enc:v1:@@@@",
        "enc:v1:" + "A" * 41,
        "enc:v1:" + "A" * 44,
        "enc:v1:AAAA",
        "enc:v1:AA",
        SECRET,
        "",
        None,
        123,
    ]
    for bad in bad_values:
        with pytest.raises(crypto.DecryptError) as caught:
            crypto.decrypt(bad, AAD)
        message = str(caught.value)
        assert AAD in message
        assert "SECRET" not in message
        assert caught.value.__cause__ is None
        assert caught.value.__context__ is None


def test_decrypt_error_is_not_a_value_error():
    """입력을 확인하는 except ValueError가 복호화 실패까지 잡지 않게 한다."""
    assert not issubclass(crypto.DecryptError, ValueError)


def test_pack_hides_length_and_keeps_type():
    """값이 몇 가지뿐인 칸은 암호문의 길이로 값을 짐작할 수 없어야 한다."""
    values = [None, True, False, 0, 27, "none", "watch", "elevated", "crisis", "general", "priority"]
    tokens = [crypto.encrypt(crypto.pack(value, 16), "cases.risk_level") for value in values]
    assert len({len(token) for token in tokens}) == 1
    for value, token in zip(values, tokens):
        back = crypto.unpack(crypto.decrypt(token, "cases.risk_level"))
        assert back == value
        assert type(back) is type(value)


def test_pack_refuses_values_longer_than_the_block():
    with pytest.raises(ValueError) as caught:
        crypto.pack("x" * 20, 16)
    assert "xxxx" not in str(caught.value)


def test_pad_and_growing_pack():
    assert crypto.pad(b"[1]", 8) == b"[1]     "
    assert crypto.pad(b"12345678", 8) == b"12345678"
    assert crypto.pad(b"123456789", 8) == b"123456789" + b" " * 7
    long_label = "아주 긴 등록 검사 이름" * 10
    packed = crypto.pack(long_label, 160, grow=True)
    assert len(packed) % 160 == 0
    assert len(packed) > 160
    assert crypto.unpack(packed) == long_label
    assert len(crypto.pack("짧은 이름", 160, grow=True)) == 160
    with pytest.raises(ValueError):
        crypto.pack(long_label, 160)


def test_read_data_key_accepts_only_the_generated_shape():
    jwt_secret = secrets.token_urlsafe(48)
    good = secrets.token_urlsafe(32)
    key = _read_data_key(good, jwt_secret)
    assert key == base64.urlsafe_b64decode(good + "=")
    assert len(key) == 32
    assert len(DATA_KEY) == 32
    for bad in [None, "", f'"{good}"', good + "A", good[:-1], good[:-1] + " ", secrets.token_hex(32)]:
        with pytest.raises(RuntimeError) as caught:
            _read_data_key(bad, jwt_secret)
        assert not bad or bad not in str(caught.value)
    with pytest.raises(RuntimeError):
        _read_data_key(jwt_secret[:43], jwt_secret[:43])


def test_engine_overwrites_deleted_text_and_checks_foreign_keys(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'pragma.db'}")
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA secure_delete")).scalar() == 1
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
    engine.dispose()


def test_sql_errors_do_not_carry_the_values(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'hidden.db'}")
    with engine.connect() as conn, pytest.raises(OperationalError) as caught:
        conn.execute(text("INSERT INTO no_such_table (note) VALUES (:note)"), {"note": SECRET})
    message = str(caught.value)
    assert "SECRET" not in message
    assert "hide_parameters" in message
    engine.dispose()
