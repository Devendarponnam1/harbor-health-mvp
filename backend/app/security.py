import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
import time


JWT_SECRET = os.getenv("JWT_SECRET", "local-development-secret-change-before-deploying")
TOKEN_TTL_SECONDS = 60 * 60 * 8


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    hashed = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${_b64encode(salt)}${_b64encode(hashed)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, salt_text, expected_text = stored_hash.split("$", 2)
        if algorithm != "scrypt":
            return False
        actual = hashlib.scrypt(password.encode("utf-8"), salt=_b64decode(salt_text), n=2**14, r=8, p=1)
        return hmac.compare_digest(actual, _b64decode(expected_text))
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError):
        return False


def create_access_token(user_id: int) -> str:
    now = int(time.time())
    header = _b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64encode(json.dumps({"sub": str(user_id), "iat": now, "exp": now + TOKEN_TTL_SECONDS}, separators=(",", ":")).encode())
    signature = hmac.new(JWT_SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64encode(signature)}"


def read_access_token(token: str) -> int | None:
    try:
        header, payload, signature = token.split(".")
        expected = hmac.new(JWT_SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64decode(signature)):
            return None
        token_header = json.loads(_b64decode(header))
        if token_header.get("alg") != "HS256" or token_header.get("typ") != "JWT":
            return None
        claims = json.loads(_b64decode(payload))
        if claims.get("exp", 0) <= int(time.time()):
            return None
        return int(claims["sub"])
    except (AttributeError, ValueError, KeyError, TypeError, json.JSONDecodeError, binascii.Error, UnicodeDecodeError):
        return None
