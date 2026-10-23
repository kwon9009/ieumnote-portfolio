"""seed 안전장치 (P5-1): 설치형(prod) DB는 비우지 않고, demo · prod에선 기본 데모 비밀번호를 거부한다 — 표를 건드리기 전에 멈춘다."""
import pytest

from app import seed


@pytest.fixture(autouse=True)
def never_touch_the_db(monkeypatch):
    """안전장치가 안 걸리면 개발 DB를 지우게 되므로, 세션 공장 자체를 막아 둔다."""
    def refuse():
        raise AssertionError("seed가 DB를 건드렸다 — 안전장치가 먼저 멈춰야 한다")
    monkeypatch.setattr(seed, "SessionLocal", refuse)


def test_seed_refuses_a_production_db(monkeypatch):
    monkeypatch.setattr(seed, "APP_ENV", "prod")
    monkeypatch.setattr(seed, "DEMO_PASSWORD", "something-else")
    monkeypatch.delenv("SEED_FORCE", raising=False)
    with pytest.raises(SystemExit, match="prod"):
        seed.run()


@pytest.mark.parametrize("password", ["maum1234!", ""])
def test_seed_refuses_the_default_password_outside_dev(monkeypatch, password):
    monkeypatch.setattr(seed, "APP_ENV", "demo")
    monkeypatch.setattr(seed, "DEMO_PASSWORD", password)
    with pytest.raises(SystemExit, match="DEMO_PASSWORD"):
        seed.run()
