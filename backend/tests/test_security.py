from app.core.security import hash_password, verify_password


def test_hash_is_not_the_password():
    hashed = hash_password("maum1234!")

    assert hashed != "maum1234!"
    assert hashed.startswith("$argon2id$")


def test_same_password_gives_different_hash():
    assert hash_password("maum1234!") != hash_password("maum1234!")


def test_verify_password():
    hashed = hash_password("maum1234!")

    assert verify_password("maum1234!", hashed) is True
    assert verify_password("maum1234", hashed) is False
