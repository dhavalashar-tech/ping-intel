"""Encrypt the Google refresh key before it goes into the database (Fernet: AES with an integrity check).

The encryption key lives only in the app's secrets (TOKEN_KEY), never in the database, so a copy of the
database alone can't be used to reach anyone's YouTube account. Make a key once with:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""
from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


class SecureError(RuntimeError):
    pass


def _f(key: str) -> Fernet:
    if not key:
        raise SecureError("TOKEN_KEY is not set")
    return Fernet(key.encode())


def encrypt(text: str, key: str) -> str:
    return _f(key).encrypt(text.encode()).decode()


def decrypt(blob: str, key: str) -> str:
    try:
        return _f(key).decrypt(blob.encode()).decode()
    except InvalidToken as e:
        raise SecureError("stored key can't be decrypted (TOKEN_KEY changed?)") from e

