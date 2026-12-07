"""
Authentication & JWT token helpers using Python stdlib (`hashlib.scrypt` + `hmac`).
Avoids native bcrypt/cryptography wheel issues while remaining production-grade.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Optional

from config import SETTINGS_DIR


def _resolve_jwt_secret() -> bytes:
    """Resolve JWT signing key from env or an auto-generated local dev key file."""
    env_secret = os.getenv("JWT_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    key_path = os.path.join(SETTINGS_DIR, ".jwt_dev_secret")
    if os.path.exists(key_path):
        with open(key_path, "r", encoding="utf-8") as fh:
            raw = fh.read().strip()
            if raw:
                return raw.encode("utf-8")
    generated = secrets.token_urlsafe(48)
    try:
        with open(key_path, "w", encoding="utf-8") as fh:
            fh.write(generated)
    except OSError:
        pass
    return generated.encode("utf-8")


_JWT_SECRET = _resolve_jwt_secret()
TOKEN_TTL_SEC = 60 * 60 * 24 * 30  # 30 days


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, salt_b64, digest_b64 = encoded.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode())
        expected = base64.urlsafe_b64decode(digest_b64.encode())
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii"))


def create_access_token(user_id: str, role: str, ttl_sec: int = TOKEN_TTL_SEC) -> str:
    now = int(time.time())
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url_encode(
        json.dumps({"sub": user_id, "role": role, "iat": now, "exp": now + ttl_sec}, separators=(",", ":")).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(_JWT_SECRET, signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Optional[dict]:
    if not token or token.count(".") != 2:
        return None
    try:
        header_b64, payload_b64, sig_b64 = token.split(".", 2)
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(_JWT_SECRET, signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None
