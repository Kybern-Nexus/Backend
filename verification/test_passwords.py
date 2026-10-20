"""Password compatibility checks for the Python runtime upgrade."""

import bcrypt
from api.v1.utils.passwords import pwd_context


def test_new_passwords_use_argon2_and_verify():
    password = "A-long-development-password!" * 5
    hashed = pwd_context.hash(password)
    assert hashed.startswith("$argon2id$")
    assert pwd_context.verify(password, hashed)
    assert not pwd_context.verify("wrong-password", hashed)


def test_existing_bcrypt_hashes_remain_valid():
    password = "Existing-user-password!"
    legacy = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()
    assert pwd_context.verify(password, legacy)
    assert not pwd_context.verify("wrong-password", legacy)


def test_long_legacy_password_preserves_bcrypt_byte_limit():
    password = "Existing-legacy-password!" * 5
    legacy = bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt(rounds=4)).decode()
    assert pwd_context.verify(password, legacy)
