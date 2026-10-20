"""Modern password hashes with verification of existing bcrypt credentials."""
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pwdlib.hashers.bcrypt import BcryptHasher

class LegacyBcryptHasher(BcryptHasher):
    def verify(self, password: str | bytes, hash: str | bytes) -> bool:
        # Passlib previously accepted long inputs using bcrypt's 72-byte limit.
        # Preserve those existing credentials; all new hashes use full-input Argon2.
        encoded = password.encode("utf-8") if isinstance(password, str) else password
        return super().verify(encoded[:72], hash)


# First hasher creates new passwords; both can verify existing hashes.
pwd_context = PasswordHash((Argon2Hasher(), LegacyBcryptHasher()))
