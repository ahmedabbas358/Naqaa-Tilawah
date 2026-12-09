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
TOKEN_TTL_SEC = 60 * 60 * 24 * 30  # 30 days for device sessions
ADMIN_TOKEN_TTL_SEC = 60 * 60 * 24 * 7  # 7 days for admin dashboard sessions


def set_runtime_jwt_secret(secret_str: str):
    """Synchronize runtime signing secret from persistent DB when JWT_SECRET env var is unset."""
    global _JWT_SECRET
    if os.getenv("JWT_SECRET", "").strip():
        return
    clean = (secret_str or "").strip()
    if len(clean) >= 24:
        _JWT_SECRET = clean.encode("utf-8")


def get_jwt_secret_bytes() -> bytes:
    return _JWT_SECRET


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


def _derive_domain_key(purpose: str) -> bytes:
    """Derive a domain-separated HMAC subkey from the master JWT secret."""
    return hmac.new(_JWT_SECRET, f"naqaa:kdf:v2:{purpose}".encode("ascii"), hashlib.sha256).digest()


def _jwt_key_for_role(role: str) -> bytes:
    return _derive_domain_key("jwt:admin" if role == "admin" else "jwt:user")


def create_access_token(
    user_id: str,
    role: str,
    ttl_sec: Optional[int] = None,
    token_version: int = 1,
) -> str:
    now = int(time.time())
    effective_ttl = ttl_sec if ttl_sec is not None else (ADMIN_TOKEN_TTL_SEC if role == "admin" else TOKEN_TTL_SEC)
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url_encode(
        json.dumps(
            {
                "iss": "naqaa-tilawah-api",
                "sub": user_id,
                "role": role,
                "tv": int(token_version or 1),
                "jti": secrets.token_hex(8),
                "v": 2,
                "iat": now,
                "exp": now + effective_ttl,
            },
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(_jwt_key_for_role(role), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Optional[dict]:
    if not token or token.count(".") != 2:
        return None
    try:
        header_b64, payload_b64, sig_b64 = token.split(".", 2)
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if header.get("alg") != "HS256" or header.get("typ") != "JWT":
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if payload.get("iss") != "naqaa-tilawah-api":
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if not payload.get("sub"):
            return None

        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        actual_sig = _b64url_decode(sig_b64)
        role = str(payload.get("role") or "")
        # Primary: domain-separated v2 subkey (prevents cross-domain key confusion)
        v2_sig = hmac.new(_jwt_key_for_role(role), signing_input, hashlib.sha256).digest()
        if hmac.compare_digest(actual_sig, v2_sig):
            return payload
        # Backward compatibility for active v1 tokens already issued before key separation
        if payload.get("v") != 2:
            v1_sig = hmac.new(_JWT_SECRET, signing_input, hashlib.sha256).digest()
            if hmac.compare_digest(actual_sig, v1_sig):
                return payload
        return None
    except Exception:
        return None


def create_file_signature(job_id: str, filename: str, ttl_sec: int = 604800) -> str:
    """Mint a compact URL-safe domain-separated HMAC signature bound to job_id, filename, and expiry."""
    exp = int(time.time()) + max(60, int(ttl_sec))
    msg = f"{job_id}:{filename}:{exp}".encode("utf-8")
    mac = hmac.new(_derive_domain_key("file:sig"), msg, hashlib.sha256).digest()
    return f"{exp}.{_b64url_encode(mac)}"


def verify_file_signature(job_id: str, filename: str, sig_token: str) -> bool:
    """Verify time-bound HMAC signature on streamed/downloaded audio URLs."""
    try:
        if not sig_token or "." not in sig_token:
            return False
        exp_str, mac_b64 = sig_token.split(".", 1)
        exp = int(exp_str)
        if exp < int(time.time()):
            return False
        msg = f"{job_id}:{filename}:{exp}".encode("utf-8")
        actual = _b64url_decode(mac_b64)
        expected_v2 = hmac.new(_derive_domain_key("file:sig"), msg, hashlib.sha256).digest()
        if hmac.compare_digest(actual, expected_v2):
            return True
        expected_v1 = hmac.new(_JWT_SECRET, msg, hashlib.sha256).digest()
        return hmac.compare_digest(actual, expected_v1)
    except Exception:
        return False
