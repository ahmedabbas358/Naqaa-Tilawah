"""
Naqaa Tilawah (نقاء التلاوة) — Unified FastAPI Backend & Remote Control Server.

Powers:
  - Cross-Platform Mobile App (Flutter: Android, iOS, Web)
  - Real-time Admin Control Dashboard (Next.js on Vercel)
  - Shared DSP + ML + AI audio core (`src/`)
"""

from contextlib import asynccontextmanager
import hashlib
import hmac
import html
import ipaddress
import json
import math
import os
import shutil
import socket
import sys
import threading
import time
import uuid
from typing import Optional
from urllib.parse import quote, urlparse

import requests

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BACKEND_DIR)
SRC_DIR = os.path.join(ROOT_DIR, "src")
for _p in (ROOT_DIR, BACKEND_DIR, SRC_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from auth import (
    ADMIN_TOKEN_TTL_SEC,
    build_totp_uri,
    create_access_token,
    create_file_signature,
    create_mfa_challenge_token,
    decode_access_token,
    decode_mfa_challenge_token,
    generate_recovery_codes,
    generate_totp_secret,
    hash_password,
    hash_recovery_code,
    verify_file_signature,
    verify_password,
    verify_totp_code,
)
from billing_gateways import (
    get_payment_gateways_status,
    is_google_play_credentials_configured,
    parse_google_rtdn_notification,
    set_kv_service_account_provider,
    test_google_play_connection,
    validate_google_service_account_json,
    verify_google_play_purchase,
    verify_web_payment_signature,
)
from config import DOWNLOADS_DIR, OUTPUT_FORMAT_PRESETS
from database import db as core_db
from emailer import get_email_delivery_status, send_verification_email, validate_real_email
from errors import sanitize_public_error
from ml_benchmark import run_ml_benchmark
from ml_engine import ml_engine
from storage import (
    delete_blob_urls,
    delete_job_files,
    delete_orphaned_prefix_blobs,
    get_storage_status,
    is_trusted_storage_url,
    list_blob_objects,
    resolve_local_job_file,
    upload_bytes_blob,
)
from store import DEFAULT_REMOTE_CONFIG, app_store
from worker import count_local_tmp_debris, record_app_feedback, restore_ml_from_store, run_audio_job, sweep_local_tmp_debris, sync_ml_to_store

set_kv_service_account_provider(lambda: app_store.get_system_kv("google_play_sa_secret"))


def _ensure_ffmpeg():
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    try:
        import static_ffmpeg
        bin_root = os.path.join(os.path.dirname(static_ffmpeg.__file__), "bin")
        if os.path.isdir(bin_root):
            for root_dir, _, files in os.walk(bin_root):
                if "ffmpeg.exe" in files or "ffmpeg" in files:
                    os.environ["PATH"] = root_dir + os.pathsep + os.environ.get("PATH", "")
                    break
    except Exception:
        pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _ensure_ffmpeg()
    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
    restore_ml_from_store()
    yield


app = FastAPI(
    title="Naqaa Tilawah Control API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def _unhandled_exception_handler(_request: Request, exc: Exception):
    import logging
    logging.getLogger("naqaa.api").exception("Unhandled API exception: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"detail": sanitize_public_error(exc, "حدث خطأ داخلي في الخادم؛ يرجى المحاولة مجدداً.")},
    )

_DEFAULT_CORS_ORIGINS = [
    "https://naqaa-tilawah.vercel.app",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8080",
    "http://127.0.0.1:8080",
]
_env_origins = [
    o.strip().rstrip("/")
    for o in os.getenv("ALLOWED_ORIGINS", "").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_env_origins or _DEFAULT_CORS_ORIGINS,
    allow_origin_regex=r"^https://naqaa-tilawah(?:-[a-z0-9-]+)?\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Signature",
        "X-Release-Secret",
        "X-Naqaa-CSRF",
        "X-Client-Platform",
        "X-Client-Timestamp",
        "X-Client-Nonce",
    ],
)


_BLOCKED_PROBE_SEGMENTS = (
    "/.env",
    "/.git",
    "/wp-admin",
    "/wp-login",
    "/wp-content",
    "/phpmyadmin",
    "/xmlrpc.php",
    "/cgi-bin/",
    "/server-status",
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    path_low = (request.url.path or "").lower()
    if (
        any(seg in path_low for seg in _BLOCKED_PROBE_SEGMENTS)
        or path_low.endswith((".php", ".env", ".bak", ".sql"))
    ):
        return JSONResponse(
            status_code=403,
            content={"detail": "Forbidden"},
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/api/v1/files/"):
        response.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
    else:
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
    if (request.headers.get("x-forwarded-proto") or request.url.scheme) == "https":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=63072000; includeSubDomains; preload"
        )
    if request.url.path.startswith(("/api/v1/auth/", "/api/v1/admin/", "/api/v1/billing/", "/api/v1/webhooks/")):
        response.headers["Cache-Control"] = "no-store"
    return response


def _is_forbidden_ip(ip_obj) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _validate_public_http_url(raw_url: str) -> str:
    """Block SSRF against loopback, private RFC1918, cloud metadata, and non-HTTP schemes."""
    url = (raw_url or "").strip()
    if len(url) > 2048:
        raise HTTPException(status_code=400, detail="الرابط طويل جداً.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(status_code=400, detail="يرجى إدخال رابط صحيح يبدأ بـ http أو https.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="لا يُسمح بتضمين بيانات اعتماد داخل الرابط.")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise HTTPException(status_code=400, detail="الرابط لا يحتوي على نطاق صالح.")
    if (
        host in ("localhost", "localhost.localdomain", "metadata.google.internal", "metadata")
        or host.endswith((".local", ".internal", ".localhost", ".lan", ".home.arpa"))
    ):
        raise HTTPException(status_code=400, detail="لا يُسمح بالاتصال بعناوين الشبكة الداخلية أو المحلية.")
    try:
        ip_literal = ipaddress.ip_address(host)
        if _is_forbidden_ip(ip_literal):
            raise HTTPException(status_code=400, detail="عنوان IP غير مسموح به (شبكة داخلية/خاصة).")
        return url
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        for info in infos:
            addr_str = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr_str)
                if _is_forbidden_ip(resolved_ip):
                    raise HTTPException(status_code=400, detail="النطاق يشير إلى عنوان شبكة داخلية محظورة.")
            except ValueError:
                continue
    except HTTPException:
        raise
    except OSError:
        # DNS may be unavailable in isolated test sandboxes; literal/suffix rules above still enforced
        pass
    return url


def _client_ip(request: Optional[Request]) -> str:
    if request is None:
        return "local"
    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        return xff.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return "local"

_rate_lock = threading.Lock()
_rate_map: dict = {}


# ═══════════════════════════════════════
#   AUTH & PERMISSION DEPENDENCIES
# ═══════════════════════════════════════

ADMIN_COOKIE_NAME = "naqaa_admin_session"
_ALLOWED_ORIGIN_SET = set(_env_origins or _DEFAULT_CORS_ORIGINS)


def _is_https_request(request: Optional[Request]) -> bool:
    if request is None:
        return False
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    return proto == "https"


def _is_allowed_origin(origin: str, request: Optional[Request] = None) -> bool:
    clean = (origin or "").strip().rstrip("/")
    if not clean:
        return True
    if clean in _ALLOWED_ORIGIN_SET:
        return True
    if clean.startswith("https://naqaa-tilawah") and clean.endswith(".vercel.app"):
        return True
    if request is not None:
        req_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").strip().lower()
        orig_netloc = (urlparse(clean).netloc or "").strip().lower()
        if req_host and orig_netloc == req_host:
            return True
    return False


def _set_admin_cookie(response: Response, token: str, request: Optional[Request]):
    response.set_cookie(
        key=ADMIN_COOKIE_NAME,
        value=token,
        max_age=ADMIN_TOKEN_TTL_SEC,
        httponly=True,
        secure=_is_https_request(request),
        samesite="strict",
        path="/api",
    )


def _clear_admin_cookie(response: Response, request: Optional[Request]):
    response.delete_cookie(
        key=ADMIN_COOKIE_NAME,
        httponly=True,
        secure=_is_https_request(request),
        samesite="strict",
        path="/api",
    )


def _extract_bearer(authorization: Optional[str]) -> Optional[dict]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return decode_access_token(parts[1].strip())


def get_current_user(request: Request, authorization: Optional[str] = Header(default=None)) -> dict:
    payload = _extract_bearer(authorization)
    if not payload:
        cookie_tok = (request.cookies.get(ADMIN_COOKIE_NAME) or "").strip()
        if cookie_tok:
            # Enforce CSRF defense-in-depth on every state-changing cookie-authenticated call
            if request.method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
                if request.headers.get("x-naqaa-csrf") != "1":
                    raise HTTPException(status_code=403, detail="فشل التحقق من حماية CSRF.")
                origin = request.headers.get("origin") or ""
                if origin and not _is_allowed_origin(origin, request):
                    raise HTTPException(status_code=403, detail="مصدر الطلب غير مصرح به.")
            payload = decode_access_token(cookie_tok)
    if not payload:
        raise HTTPException(status_code=401, detail="يرجى تسجيل الدخول للمتابعة.")
    user = app_store.get_user(payload["sub"])
    if not user:
        raise HTTPException(status_code=401, detail="الحساب غير موجود.")
    token_tv = int(payload.get("tv") or 1)
    user_tv = int(user.get("token_version") or 1)
    if token_tv != user_tv:
        raise HTTPException(status_code=401, detail="انتهت صلاحية الجلسة؛ يرجى إعادة تسجيل الدخول.")
    app_store.touch_user(user["user_id"])
    return user


def get_active_user(user: dict = Depends(get_current_user)) -> dict:
    if user.get("is_banned"):
        reason = user.get("ban_reason") or "مخالفة شروط الاستخدام"
        raise HTTPException(status_code=403, detail=f"تم إيقاف حسابك: {reason}")
    return user


def require_admin(user: dict = Depends(get_active_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="هذا المسار مخصص للإدارة فقط.")
    return user


def _is_pro_user(user: dict) -> bool:
    if user.get("role") == "admin":
        return True
    if user.get("role") == "vip":
        exp = user.get("vip_expires_at")
        return exp is None or float(exp) > time.time()
    return False


def _enforce_job_gates(
    user: dict,
    is_youtube: bool = False,
    commit_rate: bool = True,
    requested_quality: Optional[str] = None,
    requested_output_format: Optional[str] = None,
):
    cfg = app_store.get_all_config()
    is_pro = _is_pro_user(user)
    monetized = bool(cfg.get("monetization_enabled", False))
    if cfg.get("maintenance_mode") and user.get("role") != "admin":
        raise HTTPException(
            status_code=503,
            detail=cfg.get("maintenance_msg") or "التطبيق في وضع الصيانة المؤقتة.",
        )
    if is_youtube and not cfg.get("allow_youtube", True) and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="التحميل من الروابط متوقف مؤقتاً من الإدارة.")

    if monetized and not is_pro and requested_quality == "high":
        raise HTTPException(
            status_code=402,
            detail="جودة الاستوديو (320 kbps) متاحة لباقة نقاء برو VIP. يمكنك المعالجة بجودة 192 kbps مجاناً أو الترقية الآن.",
        )
    if monetized and not is_pro and requested_output_format in ("flac", "wav"):
        raise HTTPException(
            status_code=402,
            detail="صيغ الاستوديو Lossless (FLAC / WAV) متاحة لباقة نقاء برو VIP. يمكنك التصدير بصيغة MP3 أو M4A أو OPUS مجاناً أو الترقية الآن.",
        )

    if user.get("role") != "admin":
        # Daily quota check first so free users hitting their limit see 402 Paywall immediately
        quota = user.get("daily_quota")
        if quota is None and not is_pro:
            quota = int(cfg.get("free_daily_quota", 5) if monetized else cfg.get("default_daily_quota", 50))
        if quota is not None:
            used_today = app_store.count_user_jobs_today(user["user_id"])
            if used_today >= int(quota):
                raise HTTPException(
                    status_code=402 if monetized and not is_pro else 429,
                    detail=(
                        f"استنفدت الحصة المجانية اليومية ({quota} تلاوات). رقِّ لباقة نقاء برو لمعالجة غير محدودة."
                        if monetized and not is_pro
                        else f"استنفدت الحد اليومي للمعالجات ({quota} عملية)."
                    ),
                )

        # Rate limiting
        custom_rate = user.get("custom_rate_sec")
        rate_sec = int(custom_rate) if custom_rate is not None else int(cfg.get("rate_limit_sec", 10))
        if is_pro and custom_rate is None:
            rate_sec = min(rate_sec, 3)
        now = time.time()
        with _rate_lock:
            last = _rate_map.get(user["user_id"], 0.0)
            if now - last < rate_sec:
                wait_s = max(1, int(rate_sec - (now - last)))
                raise HTTPException(status_code=429, detail=f"يرجى الانتظار {wait_s} ثانية قبل إرسال معالجة جديدة.")
            if commit_rate:
                _rate_map[user["user_id"]] = now


def _decorate_job_urls(job: Optional[dict]) -> Optional[dict]:
    """Attach time-bound HMAC signatures to each job audio stream path."""
    if not job:
        return job
    jid = job.get("job_id", "")
    outs = job.get("output_files") or []
    for item in outs:
        fname = item.get("filename") or ""
        if jid and fname:
            sig = create_file_signature(jid, fname)
            item["stream_path"] = f"/api/v1/files/s/{sig}/{jid}/{quote(fname, safe='')}"
    return job


def _purge_expired_free_cloud_jobs(limit: int = 100) -> int:
    """Clean expired cloud/disk audio outputs of free-tier jobs older than free_retention_days."""
    cfg = app_store.get_all_config()
    days = int(cfg.get("free_retention_days", 1) or 0)
    expired = app_store.list_expired_free_jobs(days, limit=limit)
    purged = 0
    for j in expired:
        try:
            delete_job_files(j["job_id"], j.get("output_files", []))
            app_store.mark_job_cloud_expired(j["job_id"])
            purged += 1
        except Exception:
            pass
    return purged


def run_ephemeral_hygiene_sweep(*, deep: bool = False, retrain_first: bool = False) -> dict:
    """
    Reclaim Vercel Postgres, Vercel Blob/S3, and /tmp storage cleanly:
      1) Optionally retrain ML weights from accumulated experiences before pruning.
      2) Clear absorbed/stale raw `features_json` snapshots after ML distillation.
      3) Delete expired cloud audio files and obsolete failed/canceled/aged job records.
      4) Remove orphaned chunked upload records, expired OTPs, rate-limit rows, and /tmp debris.
    """
    cfg = app_store.get_all_config()
    retrained = False
    if retrain_first:
        try:
            ml_engine.retrain(force_promote=False)
            sync_ml_to_store()
            retrained = True
        except Exception:
            pass

    purged_files = _purge_expired_free_cloud_jobs(limit=250 if deep else 60)
    ephemeral_on = bool(cfg.get("ephemeral_mode", True))
    cleared_features = app_store.clear_stale_trained_features(
        max_age_hours=(1 if deep else (6 if ephemeral_on else 24))
    )
    pruned_ml = core_db.prune_ml_experiences(
        keep_latest=int(cfg.get("ml_experience_max_rows", 150) or 150)
    )
    if retrained or pruned_ml > 0:
        sync_ml_to_store()

    abandoned_uploads = app_store.pop_abandoned_upload_chunks(max_age_sec=(300 if deep else 7200))
    abandoned_blob_urls = []
    for item in abandoned_uploads:
        abandoned_blob_urls.extend(item.get("blob_urls") or [])
        uid = os.path.basename(str(item.get("upload_id") or "").strip())
        if uid:
            shutil.rmtree(os.path.join(DOWNLOADS_DIR, "chunks", uid), ignore_errors=True)
    if abandoned_blob_urls:
        delete_blob_urls(abandoned_blob_urls)
    orphan_chunks = len(abandoned_uploads)
    purged_cloud_tmp_blobs = delete_orphaned_prefix_blobs(
        prefix="naqaa-tmp/",
        max_age_sec=(300 if deep else 7200),
    )

    expired_auth = app_store.purge_expired_verifs_and_rate_limits(max_age_sec=(3600 if deep else 86400))

    hist_days = int(cfg.get("job_history_max_days", 14) or 14)
    old_jobs = app_store.list_prunable_old_jobs(
        history_max_days=hist_days,
        failed_max_hours=(1 if deep else 48),
        limit=(200 if deep else 60),
    )
    pruned_jobs = 0
    for oj in old_jobs:
        try:
            delete_job_files(oj["job_id"], oj.get("output_files", []))
            app_store.delete_job(oj["job_id"])
            pruned_jobs += 1
        except Exception:
            pass

    active_out_ids = app_store.list_all_job_ids_with_outputs()
    tmp_cleaned = sweep_local_tmp_debris(
        max_age_sec=(60 if deep else 1800),
        active_output_job_ids=active_out_ids,
    )
    return {
        "retrained": retrained,
        "purged_cloud_files": purged_files,
        "cleared_feature_snapshots": cleared_features,
        "pruned_ml_experiences": pruned_ml,
        "purged_orphan_chunks": orphan_chunks,
        "purged_cloud_tmp_blobs": purged_cloud_tmp_blobs + len(abandoned_blob_urls),
        "purged_expired_auth_rows": expired_auth,
        "pruned_old_jobs": pruned_jobs,
        "purged_tmp_artifacts": tmp_cleaned,
    }


def _maybe_auto_purge_cloud_files():
    try:
        last_ts = float(app_store.get_system_kv("last_cloud_purge_at", 0) or 0)
        if time.time() - last_ts >= 900:
            app_store.set_system_kv("last_cloud_purge_at", time.time())
            run_ephemeral_hygiene_sweep(deep=False, retrain_first=False)
    except Exception:
        pass


def _commit_rate_hit(user: dict):
    if user.get("role") != "admin":
        with _rate_lock:
            _rate_map[user["user_id"]] = time.time()


def _content_disposition(filename: str, download: bool) -> str:
    if not download:
        return "inline"
    base = os.path.basename(filename or "naqaa_audio.mp3")
    ext = os.path.splitext(base)[1] or ".mp3"
    ascii_fallback = "".join(ch if (ch.isascii() and (ch.isalnum() or ch in "._- ")) else "_" for ch in base).strip(" _")
    if not ascii_fallback or ascii_fallback.startswith("."):
        ascii_fallback = f"naqaa_tilawah{ext}"
    elif not ascii_fallback.lower().endswith(ext.lower()):
        ascii_fallback = f"{ascii_fallback}{ext}"
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(base, safe='')}"


# ═══════════════════════════════════════
#   REQUEST SCHEMAS
# ═══════════════════════════════════════

class RegisterIn(BaseModel):
    display_name: str = Field(min_length=2, max_length=60)
    email: str = Field(min_length=4, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    verification_code: str = ""


class SendEmailCodeIn(BaseModel):
    email: str = Field(min_length=4, max_length=120)
    purpose: str = "register"
    display_name: str = ""


class VerifyEmailCodeIn(BaseModel):
    verification_code: str = Field(min_length=4, max_length=12)


class AdminEmailTestIn(BaseModel):
    to_email: str = ""


class LoginIn(BaseModel):
    email: str
    password: str


class GuestIn(BaseModel):
    display_name: str = "زائر كريم"


class DeviceAuthIn(BaseModel):
    device_id: str = Field(min_length=8, max_length=64)
    device_secret: str = ""
    display_name: str = "قارئ"


class AdminCreateAdminIn(BaseModel):
    display_name: str = Field(min_length=2, max_length=60)
    email: str = Field(min_length=4, max_length=120)
    password: str = Field(min_length=10, max_length=128)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class MfaVerifyIn(BaseModel):
    challenge_token: str = Field(min_length=20, max_length=1024)
    code: str = Field(min_length=6, max_length=32)


class MfaEnableIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class MfaDisableIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=6, max_length=32)


class RedeemLicenseIn(BaseModel):
    license_key: str = Field(min_length=6, max_length=64)


class DeactivateSeatIn(BaseModel):
    license_key: str = Field(min_length=6, max_length=64)


class AdminReleaseSeatIn(BaseModel):
    user_id: str = Field(min_length=2, max_length=64)


class RestorePurchaseIn(BaseModel):
    license_key: str = ""
    platform: str = ""
    transaction_id: str = ""


class VerifyIapIn(BaseModel):
    platform: str = Field(pattern="^(android|ios)$")
    product_id: str = Field(min_length=2, max_length=120)
    receipt_data: str = ""
    purchase_token: str = ""
    transaction_id: str = ""
    is_subscription: Optional[bool] = None


class AdminCompGrantIn(BaseModel):
    user_id: str = Field(min_length=2, max_length=64)
    duration_days: int = Field(ge=0, le=36500, default=0)
    reason: str = Field(default="إعفاء مجاني من الإدارة", max_length=200)
    custom_daily_quota: Optional[int] = Field(default=None, ge=0, le=100000)
    custom_rate_sec: Optional[int] = Field(default=None, ge=0, le=3600)


class AdminRevokeSubIn(BaseModel):
    user_id: str = Field(min_length=2, max_length=64)
    reason: str = Field(default="إلغاء الاشتراك من لوحة التحكم", max_length=200)
    deactivate_licenses: bool = True


class AdminManualTxIn(BaseModel):
    user_id: str = ""
    gateway: str = Field(default="manual", max_length=32)
    plan_id: str = Field(default="yearly", max_length=40)
    amount_cents: int = Field(ge=0, le=100000000, default=0)
    currency: str = Field(default="USD", max_length=8)
    duration_days: int = Field(ge=0, le=36500, default=365)
    external_order_id: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=240)
    issue_license_key: bool = False
    max_devices: int = Field(ge=1, le=500, default=3)


class AdminCancelTxIn(BaseModel):
    action: str = Field(default="refunded", pattern="^(refunded|cancelled)$")
    reason: str = Field(default="", max_length=200)


class AdminEmergencyFreezeIn(BaseModel):
    freeze: bool = True
    reason: str = Field(default="", max_length=200)


class CreateLicenseIn(BaseModel):
    plan_name: str = "pro"
    duration_days: int = Field(ge=0, le=36500, default=365)
    max_devices: int = Field(ge=1, le=500, default=3)
    count: int = Field(ge=1, le=25, default=1)
    note: str = ""
    custom_code: str = ""


class LicenseToggleIn(BaseModel):
    active: bool


class AdminSetupIn(BaseModel):
    display_name: str = Field(min_length=2, max_length=60)
    email: str = Field(min_length=4, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    setup_token: str = ""
    verification_code: str = ""


class SettingsUpdateIn(BaseModel):
    quality: Optional[str] = None
    remove_fatiha: Optional[bool] = None
    silence_gap: Optional[float] = None
    output_format: Optional[str] = None


class UrlJobIn(BaseModel):
    url: str
    title: str = ""
    mode: str = "merged"
    remove_fatiha: Optional[bool] = None
    quality: Optional[str] = None
    sensitivity: Optional[str] = None
    silence_gap: Optional[float] = None
    output_format: Optional[str] = None
    trim_ranges: Optional[list] = None
    trim_start_sec: Optional[float] = None
    trim_end_sec: Optional[float] = None
    custom_merged: bool = True


class UploadInitIn(BaseModel):
    filename: str = "audio.mp3"
    total_bytes: int = Field(gt=0)
    total_chunks: int = Field(ge=1, le=500)
    mode: str = "merged"
    title: str = ""
    source_type: str = "file"
    source_url: str = ""
    remove_fatiha: Optional[bool] = None
    quality: Optional[str] = None
    sensitivity: Optional[str] = None
    silence_gap: Optional[float] = None
    output_format: Optional[str] = None
    trim_ranges: Optional[list] = None
    trim_start_sec: Optional[float] = None
    trim_end_sec: Optional[float] = None
    custom_merged: bool = True


class PlatformConfigPatchIn(BaseModel):
    active_provider: Optional[str] = None
    standby_provider: Optional[str] = None
    standby_api_base_url: Optional[str] = None
    vercel_project_id: Optional[str] = None
    vercel_team_id: Optional[str] = None
    vercel_token: Optional[str] = None
    vercel_deploy_hook_url: Optional[str] = None
    auto_sync_on_deploy: Optional[bool] = None


class SyncReleaseIn(BaseModel):
    repo: Optional[str] = None
    force_min: bool = False


class ReleaseWebhookIn(BaseModel):
    version: str
    release_notes: str = ""
    html_url: str = ""
    platform_download_urls: dict = Field(default_factory=dict)
    force_min: bool = False


class FeedbackIn(BaseModel):
    feedback: str
    retry: bool = False


class AdminUserPatchIn(BaseModel):
    role: Optional[str] = None
    is_banned: Optional[bool] = None
    ban_reason: Optional[str] = None
    daily_quota: Optional[int] = None
    custom_rate_sec: Optional[int] = None
    display_name: Optional[str] = None


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=2, max_length=100)
    body: str = Field(min_length=2, max_length=400)
    level: str = "info"


class AnnouncementToggleIn(BaseModel):
    active: bool


class TelegramBroadcastIn(BaseModel):
    title: str = Field(default="إشعار من الإدارة", max_length=100)
    body: str = Field(min_length=2, max_length=2000)


class TelegramDmIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


# ═══════════════════════════════════════
#   HEALTH & REMOTE APP CONFIG
# ═══════════════════════════════════════

@app.get("/")
@app.get("/health")
@app.get("/api/v1/health")
def health():
    return {
        "ok": True,
        "service": "naqaa-tilawah-api",
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ml_version": ml_engine.version,
        "db": "postgres" if app_store.is_postgres else "sqlite",
    }


@app.get("/api/v1/app-config")
def get_app_config(app_version: str = "1.0.0"):
    raw_cfg = app_store.get_all_config()
    # Strictly expose only allowlisted public schema keys (never internal/secret DB entries)
    cfg = {k: raw_cfg[k] for k in DEFAULT_REMOTE_CONFIG if k in raw_cfg}
    announcements = app_store.list_announcements(active_only=True, limit=10)

    def _ver_tuple(v: str) -> tuple:
        parts = []
        for p in (v or "0.0.0").split(".")[:3]:
            digits = "".join(ch for ch in p if ch.isdigit())
            parts.append(int(digits or 0))
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts)

    update_required = _ver_tuple(app_version) < _ver_tuple(cfg.get("min_app_version", "1.0.0"))
    delivery = get_email_delivery_status()
    return {
        "config": cfg,
        "update_required": update_required,
        "announcements": announcements,
        "admin_initialized": app_store.count_admins() > 0,
        "accounts_enabled": bool(cfg.get("user_accounts_enabled", False)),
        "email_verification": {
            "required": bool(cfg.get("email_verification_required", True)),
            "delivery_configured": bool(delivery.get("configured")),
            "provider": delivery.get("provider", "none"),
        },
    }


# ═══════════════════════════════════════
#   AUTHENTICATION
# ═══════════════════════════════════════

@app.post("/api/v1/auth/email/send-code")
def send_email_verification_code(body: SendEmailCodeIn, request: Request):
    ip = _client_ip(request)
    allowed, retry_s = app_store.check_auth_rate_limit("email_otp", ip, max_attempts=8, window_sec=900)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"طلبات تحقق بريدية كثيرة؛ يرجى المحاولة بعد {retry_s} ثانية.",
        )
    app_store.record_auth_failure("email_otp", ip)
    purpose = body.purpose if body.purpose in ("register", "admin_setup", "verify_account") else "register"
    valid, clean_email, err = validate_real_email(body.email, check_mx=True)
    if not valid:
        raise HTTPException(status_code=400, detail=err)

    if purpose == "register":
        cfg = app_store.get_all_config()
        if not cfg.get("user_accounts_enabled", False):
            raise HTTPException(status_code=403, detail="تم إلغاء إنشاء حسابات المستخدمين؛ التطبيق يعمل مباشرة دون حساب.")
        if app_store.get_user_with_secret_by_email(clean_email):
            raise HTTPException(status_code=409, detail="البريد الإلكتروني مستخدم بالفعل.")
    if purpose == "admin_setup" and app_store.count_admins() > 0:
        raise HTTPException(status_code=403, detail="تم إعداد حساب الإدارة مسبقاً.")

    delivery = get_email_delivery_status()
    if not delivery.get("configured"):
        raise HTTPException(
            status_code=503,
            detail="خدمة إرسال رسائل التحقق غير مفعلة على الخادم حالياً.",
        )

    code, otp_err = app_store.create_email_otp(clean_email, purpose=purpose)
    if otp_err or not code:
        raise HTTPException(status_code=429, detail=otp_err or "تعذر إصدار رمز التحقق.")

    sent, send_err = send_verification_email(
        clean_email,
        code,
        display_name=body.display_name,
        purpose=purpose,
    )
    if not sent:
        app_store.invalidate_email_otp(clean_email, purpose)
        raise HTTPException(status_code=502, detail=send_err or "تعذر إرسال رمز التحقق عبر البريد.")

    return {
        "ok": True,
        "email": clean_email,
        "expires_in_sec": 600,
        "message": "تم إرسال رمز التحقق المكون من 6 أرقام إلى بريدك الإلكتروني.",
    }


@app.post("/api/v1/auth/email/verify")
def verify_current_user_email(body: VerifyEmailCodeIn, user: dict = Depends(get_active_user)):
    email = (user.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(status_code=400, detail="لا يوجد بريد إلكتروني مرتبط بهذا الحساب.")
    if user.get("email_verified"):
        return {"ok": True, "user": user}
    ok, err = app_store.verify_email_otp(email, "verify_account", body.verification_code)
    if not ok:
        raise HTTPException(status_code=400, detail=err)
    updated = app_store.mark_email_verified(user["user_id"])
    return {"ok": True, "user": updated}


@app.post("/api/v1/auth/admin-setup")
def admin_first_setup(body: AdminSetupIn, request: Request, response: Response):
    """One-time secure initialization for the first admin account when none exist."""
    if app_store.count_admins() > 0:
        raise HTTPException(status_code=403, detail="تم إعداد حساب الإدارة مسبقاً.")
    ip = _client_ip(request)
    allowed, retry_s = app_store.check_auth_rate_limit("admin_setup", ip, max_attempts=5, window_sec=900)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"تم تجاوز عدد المحاولات المسموح بها؛ حاول بعد {retry_s} ثانية.")
    env_token = os.getenv("ADMIN_SETUP_TOKEN", "").strip()
    if env_token and not hmac.compare_digest(body.setup_token.strip(), env_token):
        app_store.record_auth_failure("admin_setup", ip)
        raise HTTPException(status_code=403, detail="رمز التهيئة الأولية غير صحيح.")
    valid, clean_email, err = validate_real_email(body.email, check_mx=True)
    if not valid:
        raise HTTPException(status_code=400, detail=err)
    if app_store.get_user_with_secret_by_email(clean_email):
        raise HTTPException(status_code=409, detail="البريد الإلكتروني مسجل بالفعل.")

    cfg = app_store.get_all_config()
    delivery = get_email_delivery_status()
    email_verified = False
    if cfg.get("email_verification_required", True) and delivery.get("configured"):
        ok, otp_err = app_store.verify_email_otp(clean_email, "admin_setup", body.verification_code)
        if not ok:
            app_store.record_auth_failure("admin_setup", ip)
            raise HTTPException(status_code=400, detail=otp_err)
        email_verified = True

    app_store.clear_auth_failures("admin_setup", ip)
    user = app_store.create_user(
        display_name=body.display_name,
        email=clean_email,
        password_hash=hash_password(body.password),
        role="admin",
        email_verified=email_verified,
    )
    token = create_access_token(
        user["user_id"], user["role"], token_version=user.get("token_version", 1)
    )
    _set_admin_cookie(response, token, request)
    return {"access_token": token, "user": user}


@app.post("/api/v1/auth/register")
def register(body: RegisterIn):
    cfg = app_store.get_all_config()
    if not cfg.get("user_accounts_enabled", False):
        raise HTTPException(status_code=403, detail="تم إلغاء حسابات المستخدمين في التطبيق؛ التطبيق يعمل مباشرة دون تسجيل.")
    valid, clean_email, err = validate_real_email(body.email, check_mx=True)
    if not valid:
        raise HTTPException(status_code=400, detail=err)
    if app_store.get_user_with_secret_by_email(clean_email):
        raise HTTPException(status_code=409, detail="البريد الإلكتروني مستخدم بالفعل.")

    need_verify = bool(cfg.get("email_verification_required", True))
    email_verified = False
    if need_verify:
        delivery = get_email_delivery_status()
        if not delivery.get("configured"):
            raise HTTPException(
                status_code=503,
                detail="التسجيل يتطلب تفعيل خدمة التحقق بالبريد على الخادم أولاً.",
            )
        ok, otp_err = app_store.verify_email_otp(clean_email, "register", body.verification_code)
        if not ok:
            raise HTTPException(status_code=400, detail=otp_err)
        email_verified = True

    user = app_store.create_user(
        display_name=body.display_name,
        email=clean_email,
        password_hash=hash_password(body.password),
        role="user",
        email_verified=email_verified,
    )
    token = create_access_token(user["user_id"], user["role"])
    return {"access_token": token, "user": user}


_DUMMY_HASH = hash_password("NaqaaConstantTimeDummy!9")


@app.post("/api/v1/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    norm_email = (body.email or "").strip().lower()
    ip = _client_ip(request)
    rl_key = f"{ip}|{norm_email}"
    allowed, retry_s = app_store.check_auth_rate_limit("login", rl_key, max_attempts=6, window_sec=900)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"تم تعليق محاولات الدخول مؤقتاً لكثرة الأخطاء؛ يرجى المحاولة بعد {retry_s} ثانية.",
        )

    row = app_store.get_user_with_secret_by_email(norm_email)
    pw_ok = verify_password(body.password, (row.get("password_hash") or _DUMMY_HASH) if row else _DUMMY_HASH)
    if not row or not pw_ok:
        app_store.record_auth_failure("login", rl_key)
        raise HTTPException(status_code=401, detail="البريد الإلكتروني أو كلمة المرور غير صحيحة.")

    app_store.clear_auth_failures("login", rl_key)
    user = app_store.get_user(row["user_id"])
    cfg = app_store.get_all_config()
    if user.get("role") != "admin" and not cfg.get("user_accounts_enabled", False):
        raise HTTPException(
            status_code=403,
            detail="تم إلغاء تسجيل دخول الحسابات في التطبيق؛ التطبيق يعمل مباشرة دون حساب.",
        )
    if user.get("is_banned") and user.get("role") == "admin":
        raise HTTPException(status_code=403, detail="تم إيقاف حساب الإدارة هذا.")

    if user.get("role") == "admin" and user.get("mfa_enabled"):
        challenge = create_mfa_challenge_token(user["user_id"], ttl_sec=300)
        return {
            "mfa_required": True,
            "mfa_challenge_token": challenge,
            "user": {"display_name": user.get("display_name", ""), "email": user.get("email", "")},
        }

    app_store.touch_user(user["user_id"])
    app_store.record_audit_log(
        "admin_login" if user.get("role") == "admin" else "user_login",
        actor_id=user["user_id"],
        actor_email=user.get("email") or "",
        ip_addr=ip,
    )
    token = create_access_token(
        user["user_id"], user["role"], token_version=user.get("token_version", 1)
    )
    if user.get("role") == "admin":
        _set_admin_cookie(response, token, request)
    return {"access_token": token, "user": user}


@app.post("/api/v1/auth/mfa/verify")
def verify_admin_mfa_login(body: MfaVerifyIn, request: Request, response: Response):
    """Complete admin login with 6-digit TOTP code or one-time recovery code."""
    ip = _client_ip(request)
    payload = decode_mfa_challenge_token(body.challenge_token)
    if not payload:
        raise HTTPException(status_code=401, detail="انتهت صلاحية جلسة التحقق الثنائي؛ أعد تسجيل الدخول.")
    uid = payload["sub"]
    rl_key = f"{ip}|{uid}"
    allowed, retry_s = app_store.check_auth_rate_limit("mfa_verify", rl_key, max_attempts=6, window_sec=900)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"محاولات تحقق كثيرة؛ حاول بعد {retry_s} ثانية.")

    mfa_rec = app_store.get_user_mfa_record(uid)
    user = app_store.get_user(uid)
    if not user or not mfa_rec or not mfa_rec.get("mfa_enabled"):
        raise HTTPException(status_code=401, detail="التحقق الثنائي غير مفعل لهذا الحساب.")
    if user.get("is_banned"):
        raise HTTPException(status_code=403, detail="تم إيقاف حساب الإدارة هذا.")

    code_raw = body.code.strip()
    valid = verify_totp_code(mfa_rec.get("mfa_secret", ""), code_raw)
    used_recovery = False
    if not valid:
        used_recovery = app_store.consume_mfa_recovery_hash(uid, hash_recovery_code(code_raw))
        valid = used_recovery
    if not valid:
        app_store.record_auth_failure("mfa_verify", rl_key)
        raise HTTPException(status_code=401, detail="رمز التحقق الثنائي أو رمز الاسترداد غير صحيح.")

    app_store.clear_auth_failures("mfa_verify", rl_key)
    app_store.touch_user(uid)
    app_store.record_audit_log(
        "admin_mfa_login",
        actor_id=uid,
        actor_email=user.get("email") or "",
        details={"used_recovery_code": used_recovery},
        ip_addr=ip,
    )
    token = create_access_token(
        user["user_id"], user["role"], token_version=user.get("token_version", 1)
    )
    _set_admin_cookie(response, token, request)
    return {"access_token": token, "user": user}


@app.post("/api/v1/auth/logout")
def logout_cookie_session(request: Request, response: Response):
    """Clear HttpOnly admin session cookie cleanly with CSRF protection."""
    if request.cookies.get(ADMIN_COOKIE_NAME) and request.headers.get("x-naqaa-csrf") != "1":
        raise HTTPException(status_code=403, detail="فشل التحقق من حماية CSRF.")
    _clear_admin_cookie(response, request)
    return {"ok": True}


@app.post("/api/v1/auth/logout-all")
def logout_all_sessions(request: Request, response: Response, user: dict = Depends(get_current_user)):
    """Immediately revoke all issued JWT tokens for the current user across all devices."""
    updated = app_store.bump_token_version(user["user_id"])
    _clear_admin_cookie(response, request)
    app_store.record_audit_log(
        "logout_all_sessions",
        actor_id=user["user_id"],
        actor_email=user.get("email") or "",
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "token_version": updated.get("token_version") if updated else None}


@app.post("/api/v1/admin/change-password")
def admin_change_password(
    body: ChangePasswordIn,
    request: Request,
    response: Response,
    admin_user: dict = Depends(require_admin),
):
    """Rotate admin password safely and revoke all previous admin sessions immediately."""
    row = app_store.get_user_with_secret_by_email(admin_user.get("email") or "")
    if not row or not verify_password(body.current_password, row.get("password_hash") or _DUMMY_HASH):
        raise HTTPException(status_code=401, detail="كلمة المرور الحالية غير صحيحة.")
    if body.current_password == body.new_password:
        raise HTTPException(status_code=400, detail="يجب أن تختلف كلمة المرور الجديدة عن الحالية.")
    updated = app_store.update_user_password(admin_user["user_id"], hash_password(body.new_password))
    app_store.record_audit_log(
        "admin_password_changed",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        ip_addr=_client_ip(request),
    )
    new_token = create_access_token(
        updated["user_id"], updated["role"], token_version=updated.get("token_version", 1)
    )
    _set_admin_cookie(response, new_token, request)
    return {"ok": True, "access_token": new_token, "user": updated}


@app.post("/api/v1/admin/mfa/setup")
def admin_mfa_setup(admin_user: dict = Depends(require_admin)):
    """Generate a new RFC 6238 TOTP secret for authenticator app enrollment."""
    secret = generate_totp_secret()
    app_store.set_mfa_pending_secret(admin_user["user_id"], secret)
    uri = build_totp_uri(secret, admin_user.get("email") or admin_user["user_id"])
    return {"secret": secret, "otpauth_uri": uri}


@app.post("/api/v1/admin/mfa/enable")
def admin_mfa_enable(body: MfaEnableIn, request: Request, admin_user: dict = Depends(require_admin)):
    """Verify the authenticator app's 6-digit code and activate MFA with 8 one-time recovery codes."""
    rec = app_store.get_user_mfa_record(admin_user["user_id"])
    pending = (rec or {}).get("mfa_pending_secret") or ""
    if not pending:
        raise HTTPException(status_code=400, detail="يرجى بدء إعداد المصادقة الثنائية أولاً.")
    if not verify_totp_code(pending, body.code):
        raise HTTPException(status_code=400, detail="رمز التحقق المكون من 6 أرقام غير صحيح.")
    recovery_codes = generate_recovery_codes(8)
    hashes = [hash_recovery_code(c) for c in recovery_codes]
    updated = app_store.enable_user_mfa(admin_user["user_id"], pending, hashes)
    app_store.record_audit_log(
        "admin_mfa_enabled",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "recovery_codes": recovery_codes, "user": updated}


@app.post("/api/v1/admin/mfa/disable")
def admin_mfa_disable(
    body: MfaDisableIn,
    request: Request,
    response: Response,
    admin_user: dict = Depends(require_admin),
):
    """Disable admin MFA after verifying current password and TOTP/recovery code."""
    row = app_store.get_user_with_secret_by_email(admin_user.get("email") or "")
    if not row or not verify_password(body.current_password, row.get("password_hash") or _DUMMY_HASH):
        raise HTTPException(status_code=401, detail="كلمة المرور الحالية غير صحيحة.")
    rec = app_store.get_user_mfa_record(admin_user["user_id"])
    if not rec or not rec.get("mfa_enabled"):
        return {"ok": True, "user": admin_user}
    code_raw = body.code.strip()
    valid = verify_totp_code(rec.get("mfa_secret", ""), code_raw) or app_store.consume_mfa_recovery_hash(
        admin_user["user_id"], hash_recovery_code(code_raw)
    )
    if not valid:
        raise HTTPException(status_code=401, detail="رمز التحقق الثنائي أو الاسترداد غير صحيح.")
    updated = app_store.disable_user_mfa(admin_user["user_id"])
    app_store.record_audit_log(
        "admin_mfa_disabled",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        ip_addr=_client_ip(request),
    )
    new_token = create_access_token(
        updated["user_id"], updated["role"], token_version=updated.get("token_version", 1)
    )
    _set_admin_cookie(response, new_token, request)
    return {"ok": True, "access_token": new_token, "user": updated}


@app.post("/api/v1/auth/device")
def device_session(body: DeviceAuthIn, request: Request):
    """Accountless seamless device authentication so users enter the app directly."""
    ip = _client_ip(request)
    if not body.device_secret.strip():
        allowed, retry_s = app_store.check_auth_rate_limit("device_reg", ip, max_attempts=30, window_sec=900)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=f"طلبات تسجيل أجهزة كثيرة من هذا العنوان؛ حاول بعد {retry_s} ثانية.",
            )
    user, issued_secret, err = app_store.get_or_create_device_user(
        device_id=body.device_id,
        device_secret=body.device_secret,
        display_name=body.display_name,
    )
    if not user:
        app_store.record_auth_failure("device_reg", ip)
        raise HTTPException(status_code=403, detail=err or "تعذر مصادقة الجهاز.")
    if issued_secret:
        app_store.record_auth_failure("device_reg", ip)
    token = create_access_token(
        user["user_id"], user["role"], token_version=user.get("token_version", 1)
    )
    return {"access_token": token, "user": user, "device_secret": issued_secret}


@app.post("/api/v1/auth/guest")
def guest_login(body: GuestIn, request: Request):
    cfg = app_store.get_all_config()
    if not cfg.get("guest_enabled", True):
        raise HTTPException(status_code=403, detail="وضع الزائر معطّل حالياً من الإدارة.")
    ip = _client_ip(request)
    allowed, retry_s = app_store.check_auth_rate_limit("guest_reg", ip, max_attempts=15, window_sec=900)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"يرجى الانتظار {retry_s} ثانية قبل إنشاء جلسة جديدة.")
    app_store.record_auth_failure("guest_reg", ip)
    user = app_store.create_user(display_name=body.display_name, role="guest")
    token = create_access_token(
        user["user_id"], user["role"], token_version=user.get("token_version", 1)
    )
    return {"access_token": token, "user": user}


@app.get("/api/v1/auth/me")
def get_me(user: dict = Depends(get_current_user)):
    used_today = app_store.count_user_jobs_today(user["user_id"])
    cfg = app_store.get_all_config()
    is_pro = _is_pro_user(user)
    monetized = bool(cfg.get("monetization_enabled", False))
    effective_quota = (
        None if is_pro
        else user.get("daily_quota") if user.get("daily_quota") is not None
        else (cfg.get("free_daily_quota", 5) if monetized else cfg.get("default_daily_quota", 50))
    )
    return {
        "user": user,
        "quota": {"used_today": used_today, "daily_limit": effective_quota},
    }


@app.get("/api/v1/billing/status")
def get_billing_status(user: dict = Depends(get_active_user)):
    """Return full Pro entitlement status, bound license seats, and localized plan catalog."""
    cfg = app_store.get_all_config()
    is_pro = _is_pro_user(user)
    exp = user.get("vip_expires_at")
    days_remaining = None
    if is_pro and exp is not None:
        days_remaining = max(0, int((float(exp) - time.time()) // 86400))
    used_today = app_store.count_user_jobs_today(user["user_id"])
    licenses = app_store.get_user_licenses(user["user_id"])
    monetized = bool(cfg.get("monetization_enabled", False))
    plans = [
        {
            "id": "pro_monthly",
            "tier": "monthly",
            "title_ar": "نقاء برو الشهري",
            "title_en": "Naqaa Pro Monthly",
            "price_label": cfg.get("pro_price_monthly_label", "$2.99 / شهرياً"),
            "duration_days": 30,
            "max_devices": 3,
            "badge": "",
            "google_play_sku": cfg.get("google_play_sku_monthly", "naqaa_pro_monthly"),
            "apple_sku": cfg.get("apple_sku_monthly", "com.naqaatilawah.pro.monthly"),
            "checkout_url": cfg.get("pro_checkout_monthly_url") or cfg.get("pro_checkout_url", ""),
        },
        {
            "id": "pro_yearly",
            "tier": "yearly",
            "title_ar": "نقاء برو السنوي",
            "title_en": "Naqaa Pro Yearly",
            "price_label": cfg.get("pro_price_yearly_label", "$19.99 / سنوياً"),
            "duration_days": 365,
            "max_devices": 3,
            "badge": "الأكثر توفيراً 44%",
            "google_play_sku": cfg.get("google_play_sku_yearly", "naqaa_pro_yearly"),
            "apple_sku": cfg.get("apple_sku_yearly", "com.naqaatilawah.pro.yearly"),
            "checkout_url": cfg.get("pro_checkout_yearly_url") or cfg.get("pro_checkout_url", ""),
        },
        {
            "id": "pro_lifetime",
            "tier": "lifetime",
            "title_ar": "رخصة مدى الحياة",
            "title_en": "Lifetime Studio License",
            "price_label": cfg.get("pro_price_lifetime_label", "$39.99 مدى الحياة"),
            "duration_days": 0,
            "max_devices": 3,
            "badge": "دفعة واحدة",
            "google_play_sku": cfg.get("google_play_sku_lifetime", "naqaa_pro_lifetime"),
            "apple_sku": cfg.get("apple_sku_lifetime", "com.naqaatilawah.pro.lifetime"),
            "checkout_url": cfg.get("pro_checkout_lifetime_url") or cfg.get("pro_checkout_url", ""),
        },
        {
            "id": "pro_mosque_b2b",
            "tier": "b2b",
            "title_ar": "باقة المساجد والقُراء (5 أجهزة)",
            "title_en": "Mosque & Reciter Studio (5 Seats)",
            "price_label": cfg.get("pro_price_b2b_label", "$79 / سنوياً"),
            "duration_days": 365,
            "max_devices": 5,
            "badge": "للمؤسسات B2B",
            "google_play_sku": cfg.get("google_play_sku_b2b", "naqaa_pro_mosque_b2b"),
            "apple_sku": "",
            "checkout_url": cfg.get("pro_checkout_b2b_url") or cfg.get("pro_checkout_url", ""),
        },
    ]
    payments_frozen = bool(cfg.get("payments_frozen", False))
    return {
        "is_pro": is_pro,
        "is_comp_free": bool(user.get("is_comp_free", False)),
        "comp_reason": str(user.get("comp_reason") or ""),
        "vip_source": str(user.get("vip_source") or ""),
        "vip_plan": str(user.get("vip_plan") or ""),
        "role": user.get("role", "device"),
        "vip_expires_at": exp,
        "days_remaining": days_remaining,
        "monetization_enabled": monetized and not payments_frozen,
        "payments_frozen": payments_frozen,
        "gateways": {
            "google_play_enabled": bool(cfg.get("google_play_enabled", False)) and not payments_frozen,
            "apple_iap_enabled": bool(cfg.get("apple_iap_enabled", False)) and not payments_frozen,
            "web_checkout_enabled": bool(cfg.get("web_checkout_enabled", False)) and not payments_frozen,
            "license_keys_enabled": bool(cfg.get("license_keys_enabled", True)),
            "web_payment_provider": str(cfg.get("web_payment_provider") or "lemonsqueezy"),
        },
        "licenses": licenses,
        "limits": {
            "used_today": used_today,
            "free_daily_quota": int(cfg.get("free_daily_quota", 5)),
            "free_offline_limit": int(cfg.get("free_offline_limit", 5)),
            "free_retention_days": int(cfg.get("free_retention_days", 7)),
            "pro_retention_days": int(cfg.get("pro_retention_days", 365)),
        },
        "checkout_url": cfg.get("pro_checkout_url", ""),
        "contact_url": cfg.get("pro_contact_url", ""),
        "plans": plans,
    }


@app.post("/api/v1/billing/deactivate-seat")
def deactivate_my_license_seat(
    body: DeactivateSeatIn,
    request: Request,
    user: dict = Depends(get_active_user),
):
    """Allow a Pro device to release its own license seat cleanly for transfer to a new device."""
    updated, err = app_store.deactivate_license_seat(body.license_key, user["user_id"])
    if not updated:
        raise HTTPException(status_code=400, detail=err or "تعذر تحرير مقعد الترخيص.")
    app_store.record_audit_log(
        "license_seat_released",
        actor_id=user["user_id"],
        target=body.license_key.strip().upper(),
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "user": updated, "message": "تم تحرير مقعد هذا الجهاز بنجاح ويمكنك تفعيل الرمز على جهاز آخر."}


@app.post("/api/v1/billing/restore-purchases")
def restore_purchases(
    body: RestorePurchaseIn,
    request: Request,
    user: dict = Depends(get_active_user),
):
    """Restore existing Pro entitlement via bound license or verified store transaction."""
    if body.license_key.strip():
        return redeem_license_key(RedeemLicenseIn(license_key=body.license_key.strip()), request, user)
    if body.platform in ("ios", "android") and body.transaction_id.strip():
        tx_key = f"iap_tx:{body.platform}:{body.transaction_id.strip()[:120]}"
        tx = app_store.get_system_kv(tx_key)
        if isinstance(tx, dict) and tx.get("user_id") == user["user_id"]:
            return {"ok": True, "restored": True, "user": user, "message": "اشتراك نقاء برو فعّال بالفعل على هذا الجهاز."}
    if _is_pro_user(user):
        return {"ok": True, "restored": True, "user": user, "message": "اشتراك نقاء برو فعّال بالفعل على هذا الجهاز ✓"}
    active_lics = [l for l in app_store.get_user_licenses(user["user_id"]) if l.get("active")]
    if active_lics:
        updated = app_store.grant_vip_subscription(user["user_id"], duration_days=int(active_lics[0].get("duration_days", 365)))
        return {"ok": True, "restored": True, "user": updated, "message": "تمت استعادة ترخيص نقاء برو بنجاح ✓"}
    return {
        "ok": False,
        "restored": False,
        "user": user,
        "message": "لم يُعثر على اشتراك مرتبط بهذا الجهاز بعد؛ أدخل رمز الترخيص NQ-PRO-XXXX للاستعادة الفورية.",
    }


@app.post("/api/v1/billing/redeem-license")
def redeem_license_key(body: RedeemLicenseIn, request: Request, user: dict = Depends(get_active_user)):
    cfg = app_store.get_all_config()
    if not cfg.get("license_keys_enabled", True):
        raise HTTPException(status_code=403, detail="تفعيل مفاتيح التراخيص موقوف مؤقتاً من لوحة التحكم.")
    rl_key = f"{user['user_id']}:{_client_ip(request)}"
    allowed, retry_s = app_store.check_auth_rate_limit("license_redeem", rl_key, max_attempts=6, window_sec=900)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"محاولات متكررة لإدخال رموز الترخيص. يرجى الانتظار {retry_s} ثانية.",
        )
    updated, err = app_store.redeem_license_key(body.license_key, user["user_id"])
    if not updated:
        app_store.record_auth_failure("license_redeem", rl_key)
        raise HTTPException(status_code=400, detail=err or "تعذر تفعيل رمز الترخيص.")
    app_store.clear_auth_failures("license_redeem", rl_key)
    lic = app_store.get_license_key(body.license_key)
    app_store.record_payment_transaction(
        user_id=user["user_id"],
        platform=str(user.get("platform") or "app"),
        gateway="license_key",
        plan_id=str((lic or {}).get("plan_name") or "pro"),
        amount_cents=0,
        currency="USD",
        status="completed",
        license_key=body.license_key.strip().upper(),
        note=f"تفعيل مفتاح ترخيص ({(lic or {}).get('note') or 'VIP'})",
    )
    return {
        "ok": True,
        "user": updated,
        "message": "تم تفعيل باقة نقاء برو (VIP) بنجاح!",
    }


@app.post("/api/v1/billing/verify-iap")
def verify_store_iap(body: VerifyIapIn, request: Request, user: dict = Depends(get_active_user)):
    """Verify Google Play / Apple App Store receipt server-side with admin toggle & replay protection."""
    cfg = app_store.get_all_config()
    if cfg.get("payments_frozen", False):
        raise HTTPException(status_code=403, detail="المدفوعات مجمدة حالياً من لوحة التحكم الإدارية.")

    raw_token = (body.purchase_token or body.receipt_data or "").strip()
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()[:40] if raw_token else ""
    tx_key_id = (body.transaction_id or token_hash or "").strip()[:120]
    if tx_key_id:
        existing_tx = app_store.get_system_kv(f"iap_tx:{body.platform}:{tx_key_id}")
        if isinstance(existing_tx, dict) and existing_tx.get("user_id") != user["user_id"]:
            raise HTTPException(status_code=409, detail="هذا الإيصال مستخدم بالفعل على جهاز آخر.")

    sku_low = body.product_id.lower()
    is_lifetime = "lifetime" in sku_low or "permanent" in sku_low
    dur_days = 0 if is_lifetime else (365 if ("year" in sku_low or "b2b" in sku_low or "mosque" in sku_low) else 30)
    plan_id = "lifetime" if is_lifetime else ("b2b" if ("b2b" in sku_low or "mosque" in sku_low) else ("yearly" if "year" in sku_low else "monthly"))
    est_cents = {"monthly": 299, "yearly": 1999, "lifetime": 3499, "b2b": 7900}.get(plan_id, 1999)

    if body.platform == "ios":
        if not cfg.get("apple_iap_enabled", False):
            raise HTTPException(
                status_code=403,
                detail="الدفع عبر Apple App Store مغلق حالياً من لوحة التحكم حتى نشر التطبيق.",
            )
        apple_secret = os.getenv("APPLE_SHARED_SECRET", "").strip()
        if not apple_secret:
            raise HTTPException(
                status_code=501,
                detail="التحقق المباشر من متجر Apple غير مفعّل بعد؛ أضف APPLE_SHARED_SECRET أو استخدم رمز ترخيص NQ-PRO.",
            )
        if not body.receipt_data.strip():
            raise HTTPException(status_code=400, detail="بيانات الإيصال مفقودة.")
        for endpoint in ("https://buy.itunes.apple.com/verifyReceipt", "https://sandbox.itunes.apple.com/verifyReceipt"):
            resp = requests.post(
                endpoint,
                json={"receipt-data": body.receipt_data.strip(), "password": apple_secret, "exclude-old-transactions": True},
                timeout=12,
            )
            data = resp.json() if resp.ok else {}
            status = int(data.get("status", -1))
            if status == 21007:
                continue
            if status != 0:
                raise HTTPException(status_code=402, detail=f"تعذر التحقق من إيصال App Store (رمز {status}).")
            if tx_key_id:
                app_store.set_system_kv(f"iap_tx:{body.platform}:{tx_key_id}", {"user_id": user["user_id"], "at": time.time()})
            updated = app_store.grant_vip_subscription(
                user["user_id"], duration_days=dur_days, vip_source="apple_iap", vip_plan=plan_id
            )
            app_store.record_payment_transaction(
                user_id=user["user_id"],
                platform="ios",
                gateway="apple_iap",
                plan_id=plan_id,
                amount_cents=est_cents,
                currency="USD",
                status="completed",
                external_order_id=body.transaction_id or tx_key_id,
                purchase_token_hash=token_hash,
                note=f"Apple IAP verified ({body.product_id})",
            )
            return {"ok": True, "user": updated, "message": "تم التحقق من الشراء وتفعيل باقة نقاء برو ✓"}
        raise HTTPException(status_code=402, detail="فشل التحقق من إيصال App Store.")

    # Google Play Billing (Android) — strictly locked until admin enables `google_play_enabled`
    if not cfg.get("google_play_enabled", False):
        raise HTTPException(
            status_code=403,
            detail="الدفع عبر Google Play مغلق حالياً من لوحة التحكم حتى نشر التطبيق على المتجر.",
        )

    is_sub = (not is_lifetime) if body.is_subscription is None else bool(body.is_subscription)
    pkg = str(cfg.get("google_play_package_name") or "com.naqaatilawah.naqaa_tilawah")
    ok, details, gp_err = verify_google_play_purchase(
        package_name=pkg,
        product_id=body.product_id,
        purchase_token=body.purchase_token,
        is_subscription=is_sub,
    )
    if not ok:
        raise HTTPException(status_code=int(details.get("code") or 402), detail=gp_err)

    order_id = str(details.get("order_id") or body.transaction_id or tx_key_id)
    if tx_key_id:
        app_store.set_system_kv(
            f"iap_tx:android:{tx_key_id}",
            {"user_id": user["user_id"], "order_id": order_id, "at": time.time()},
        )
    updated = app_store.grant_vip_subscription(
        user["user_id"],
        duration_days=int(details.get("duration_days") if details.get("duration_days") is not None else dur_days),
        vip_source="google_play",
        vip_plan=plan_id,
        expires_at=details.get("expires_at"),
    )
    app_store.record_payment_transaction(
        user_id=user["user_id"],
        platform="android",
        gateway="google_play",
        plan_id=plan_id,
        amount_cents=est_cents,
        currency="USD",
        status="completed",
        external_order_id=order_id,
        purchase_token_hash=token_hash,
        note=f"Google Play verified ({body.product_id})",
    )
    app_store.record_audit_log(
        "google_play_purchase_verified",
        actor_id=user["user_id"],
        target=order_id[:80],
        details={"product_id": body.product_id, "plan": plan_id},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "user": updated, "order_id": order_id, "message": "تم التحقق من شراء Google Play وتفعيل نقاء برو ✓"}


@app.post("/api/v1/webhooks/payment")
async def billing_payment_webhook(
    request: Request,
    x_signature: Optional[str] = Header(default=None),
    paddle_signature: Optional[str] = Header(default=None),
    stripe_signature: Optional[str] = Header(default=None),
    x_paymob_hmac: Optional[str] = Header(default=None),
):
    """Cryptographically verified webhook for LemonSqueezy / Paddle / Paymob / Moyasar / Stripe."""
    secret = os.getenv("BILLING_WEBHOOK_SECRET", "").strip()
    if not secret:
        raise HTTPException(status_code=503, detail="BILLING_WEBHOOK_SECRET غير مضبوط في الخادم.")

    raw_body = await request.body()
    sig_ok, detected_gw = verify_web_payment_signature(
        raw_body,
        secret,
        x_signature=x_signature,
        paddle_signature=paddle_signature,
        stripe_signature=stripe_signature,
        paymob_hmac=x_paymob_hmac,
    )
    if not sig_ok:
        raise HTTPException(status_code=401, detail="توقيع إشعار الدفع غير صالح.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="صيغة JSON غير صالحة.")

    meta_custom = (payload.get("meta") or {}).get("custom_data") or payload.get("custom_data") or {}
    attrs = (payload.get("data") or {}).get("attributes") or payload
    order_id = str(payload.get("order_id") or (payload.get("data") or {}).get("id") or attrs.get("identifier") or "").strip()
    if not order_id:
        raise HTTPException(status_code=400, detail="معرّف الطلب order_id مفقود.")

    existing = app_store.get_system_kv(f"billing_order:{order_id}")
    event_name = str(
        (payload.get("meta") or {}).get("event_name")
        or payload.get("event_name")
        or payload.get("event")
        or "order_created"
    ).strip().lower()
    if any(k in event_name for k in ("refund", "chargeback", "cancel", "revok")):
        app_store.mark_order_transactions_refunded(order_id, reason=f"Webhook: {event_name}")
        if isinstance(existing, dict) and existing.get("license"):
            revoked_users = app_store.revoke_license_and_users(existing["license"])
            app_store.set_system_kv(
                f"billing_order:{order_id}",
                {**existing, "revoked": True, "revoked_at": time.time(), "event": event_name},
            )
            app_store.record_audit_log(
                "billing_webhook_revoke",
                actor_id="webhook",
                target=existing["license"],
                details={"order_id": order_id, "event": event_name, "affected_users": revoked_users},
                ip_addr=_client_ip(request),
            )
            return {"ok": True, "revoked": True, "order_id": order_id, "license": existing["license"]}
        return {"ok": True, "revoked": False, "order_id": order_id}

    cfg = app_store.get_all_config()
    if cfg.get("payments_frozen", False):
        raise HTTPException(status_code=403, detail="المدفوعات الجديدة مجمدة مؤقتاً من لوحة التحكم.")

    if isinstance(existing, dict) and existing.get("processed"):
        return {"ok": True, "idempotent": True, "license": existing.get("license"), "order_id": order_id}

    plan = str(meta_custom.get("plan") or attrs.get("variant_name") or "yearly").lower()
    dur_days = 0 if ("lifetime" in plan or "permanent" in plan) else (30 if "month" in plan else 365)
    max_devices = int(meta_custom.get("max_devices") or (5 if "mosque" in plan or "b2b" in plan else 3))
    amount_cents = int(
        attrs.get("total")
        or attrs.get("amount_cents")
        or payload.get("amount_cents")
        or (3499 if dur_days == 0 else (299 if dur_days == 30 else (7900 if "b2b" in plan or "mosque" in plan else 1999)))
    )
    currency = str(attrs.get("currency") or payload.get("currency") or "USD").upper()[:8]
    gw_name = str(cfg.get("web_payment_provider") or detected_gw or "web_checkout")

    lic = app_store.create_license_key(
        plan_name=plan[:32] or "pro",
        duration_days=dur_days,
        max_devices=max(1, min(100, max_devices)),
        note=f"Webhook Order #{order_id[:40]}",
    )
    upgraded_user = None
    target_uid = str(meta_custom.get("user_id") or "").strip()
    target_did = str(meta_custom.get("device_id") or "").strip()
    if not target_uid and target_did:
        u_by_dev = app_store.get_user_by_device_id(target_did)
        if u_by_dev:
            target_uid = u_by_dev["user_id"]
    if target_uid:
        upgraded_user, _ = app_store.redeem_license_key(lic["key_code"], target_uid)

    app_store.record_payment_transaction(
        user_id=target_uid,
        platform="web",
        gateway=gw_name,
        plan_id=plan[:40] or "yearly",
        amount_cents=amount_cents,
        currency=currency,
        status="completed",
        external_order_id=order_id,
        license_key=lic["key_code"],
        note=f"Web checkout webhook ({gw_name})",
    )
    app_store.set_system_kv(
        f"billing_order:{order_id}",
        {"processed": True, "license": lic["key_code"], "user_id": target_uid, "at": time.time()},
    )
    return {
        "ok": True,
        "order_id": order_id,
        "license": lic["key_code"],
        "upgraded_user_id": upgraded_user["user_id"] if upgraded_user else None,
    }


@app.post("/api/v1/webhooks/google-play")
async def google_play_rtdn_webhook(
    request: Request,
    token: Optional[str] = None,
    x_goog_channel_token: Optional[str] = Header(default=None),
):
    """Receive Google Play Real-Time Developer Notifications (Cloud Pub/Sub) for renewals & cancellations."""
    expected_tok = os.getenv("GOOGLE_PLAY_RTDN_SECRET", "").strip()
    if expected_tok:
        provided = (x_goog_channel_token or token or "").strip()
        if not provided or not hmac.compare_digest(provided, expected_tok):
            raise HTTPException(status_code=401, detail="رمز توثيق Google Play RTDN غير صالح.")

    raw_body = await request.body()
    ev = parse_google_rtdn_notification(raw_body)
    if not ev:
        raise HTTPException(status_code=400, detail="حمولة إشعار Google Play غير صالحة.")

    if ev.get("kind") == "test" or not ev.get("purchase_token"):
        return {"ok": True, "acknowledged": True, "kind": "test"}

    cfg = app_store.get_all_config()
    pkg = ev.get("package_name") or str(cfg.get("google_play_package_name") or "com.naqaatilawah.naqaa_tilawah")
    ntype = int(ev.get("notification_type", 0))
    ptoken = ev["purchase_token"]
    sku = ev.get("product_id") or str(cfg.get("google_play_sku_yearly") or "naqaa_pro_yearly")
    tok_hash = hashlib.sha256(ptoken.encode("utf-8")).hexdigest()[:40]

    # Google Play RTDN types: 3=CANCELED, 12=REVOKED, 13=EXPIRED (and 20=SUBSCRIPTION_PENDING_PURCHASE_CANCELED)
    if ev["kind"] == "subscription" and ntype in (3, 12, 13):
        tx = app_store.find_latest_transaction_by_token_hash(tok_hash)
        revoked_uid = ""
        if tx and tx.get("user_id"):
            revoked_uid = tx["user_id"]
            if tx.get("status") == "completed":
                app_store.cancel_or_refund_transaction(
                    tx["tx_id"],
                    action="refunded" if ntype == 12 else "cancelled",
                    reason=f"Google Play RTDN (#{ntype})",
                    actor_admin="google_play_rtdn",
                )
            else:
                app_store.revoke_user_subscription(
                    revoked_uid,
                    reason=f"Google Play RTDN (#{ntype})",
                    actor_admin="google_play_rtdn",
                )
        app_store.record_audit_log(
            "google_play_rtdn_revoke",
            actor_id="google_play_rtdn",
            target=revoked_uid or sku,
            details={"notification_type": ntype, "product_id": sku},
            ip_addr=_client_ip(request),
        )
        return {"ok": True, "action": "revoked", "user_id": revoked_uid}

    # Renewals / Recoveries / Re-purchases (1=RECOVERED, 2=RENEWED, 4=PURCHASED, 7=RESTARTED)
    if ev["kind"] == "subscription" and ntype in (1, 2, 4, 7):
        ok, details, _ = verify_google_play_purchase(
            package_name=pkg,
            product_id=sku,
            purchase_token=ptoken,
            is_subscription=True,
        )
        tx = app_store.find_latest_transaction_by_token_hash(tok_hash)
        if ok and tx and tx.get("user_id"):
            app_store.grant_vip_subscription(
                tx["user_id"],
                duration_days=int(details.get("duration_days") or 30),
                vip_source="google_play",
                vip_plan=tx.get("plan_id") or "yearly",
                expires_at=details.get("expires_at"),
            )
            return {"ok": True, "action": "extended", "user_id": tx["user_id"]}

    return {"ok": True, "acknowledged": True, "notification_type": ntype}


@app.put("/api/v1/users/me/settings")
def update_my_settings(body: SettingsUpdateIn, user: dict = Depends(get_active_user)):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    updated = app_store.update_user_settings(user["user_id"], updates)
    return {"user": updated}


@app.delete("/api/v1/users/me/data")
def delete_my_ephemeral_data(request: Request, user: dict = Depends(get_active_user)):
    """Google Play Data Deletion Compliance: erase all user's server jobs and cloud files immediately."""
    if user.get("role") == "admin":
        raise HTTPException(status_code=400, detail="حذف البيانات الفوري مخصص لأجهزة وتلاوات المستخدمين.")
    jobs = app_store.list_user_all_jobs(user["user_id"])
    for j in jobs:
        delete_job_files(j["job_id"], j.get("output_files", []))
    deleted_count = app_store.delete_user_all_jobs(user["user_id"])
    app_store.record_audit_log(
        "user_self_data_delete",
        actor_id=user["user_id"],
        target=user["user_id"],
        details={"deleted_jobs": deleted_count},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "deleted_jobs": deleted_count, "message": "تم مسح جميع ملفاتك وسجل معالجاتك من الخادم نهائياً ✓"}


# ═══════════════════════════════════════
#   AUDIO JOBS, STREAMING & FEEDBACK
# ═══════════════════════════════════════

_ALLOWED_UPLOAD_EXTS = {
    ".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac",
    ".wma", ".webm", ".mp4", ".mkv", ".mov", ".amr", ".3gp", ".aiff", ".aif", ".alac", ".m4b", ".caf",
}


def _safe_media_ext(filename: str) -> str:
    raw_name = os.path.basename(filename or "audio.mp3")
    ext = os.path.splitext(raw_name)[1].lower() or ".mp3"
    if ext not in _ALLOWED_UPLOAD_EXTS:
        raise HTTPException(status_code=400, detail="صيغة الملف غير مدعومة؛ يُسمح بملفات الصوت والفيديو فقط.")
    return ext


def _is_trusted_blob_url(raw_url: str) -> bool:
    return is_trusted_storage_url(raw_url)


_ALLOWED_JOB_MODES = {"merged", "separate", "rakahs", "clean", "custom"}


def _parse_job_mode(raw_mode: str) -> str:
    m = (raw_mode or "merged").strip().lower()
    if m not in _ALLOWED_JOB_MODES:
        raise HTTPException(
            status_code=400,
            detail="وضع المعالجة غير مدعوم؛ الأوضاع المتاحة: merged, separate, rakahs, clean, custom.",
        )
    return m


def _parse_trim_ranges(
    raw_ranges,
    start_sec: Optional[float] = None,
    end_sec: Optional[float] = None,
) -> list:
    items = []
    if isinstance(raw_ranges, str) and raw_ranges.strip():
        try:
            decoded = json.loads(raw_ranges)
            if isinstance(decoded, list):
                items = decoded
            else:
                raise ValueError("must be list")
        except Exception:
            raise HTTPException(status_code=400, detail="صيغة نطاقات القص trim_ranges غير صالحة (يجب أن تكون مصفوفة JSON).")
    elif isinstance(raw_ranges, list):
        items = raw_ranges

    if not items and (start_sec is not None or end_sec is not None):
        if start_sec is None or end_sec is None:
            raise HTTPException(status_code=400, detail="يجب تحديد وقت البداية والنهاية معاً للقص المخصص.")
        items = [{"start_sec": float(start_sec), "end_sec": float(end_sec)}]

    cleaned = []
    for entry in items[:40]:
        if not isinstance(entry, dict):
            continue
        try:
            if entry.get("start_ms") is not None and entry.get("end_ms") is not None:
                s_val = float(entry["start_ms"]) / 1000.0
                e_val = float(entry["end_ms"]) / 1000.0
            else:
                s_val = float(entry.get("start_sec", entry.get("start")))
                e_val = float(entry.get("end_sec", entry.get("end")))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(s_val) and math.isfinite(e_val)):
            continue
        if s_val < 0 or e_val <= s_val or (e_val - s_val) < 0.3:
            continue
        cleaned.append({"start_sec": round(s_val, 3), "end_sec": round(e_val, 3)})
    return cleaned


def _fetch_trusted_blob_bytes(blob_url: str, max_redirects: int = 2) -> requests.Response:
    """Download mirrored chunk from Vercel Blob / S3, validating host on every redirect hop."""
    cur_url = str(blob_url)
    for _ in range(max_redirects + 1):
        if not _is_trusted_blob_url(cur_url):
            raise HTTPException(status_code=400, detail="مصدر الجزء السحابي غير موثوق.")
        resp = requests.get(cur_url, timeout=60, allow_redirects=False)
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("location") or ""
            if not loc:
                raise HTTPException(status_code=400, detail="تعذر متابعة تحويل التخزين السحابي.")
            cur_url = loc
            continue
        return resp
    raise HTTPException(status_code=400, detail="تجاوز التخزين السحابي حد التحويلات المسموح.")


@app.post("/api/v1/jobs/upload")
async def create_upload_job(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    mode: str = Form("merged"),
    title: str = Form(""),
    source_type: str = Form("file"),
    source_url: str = Form(""),
    remove_fatiha: Optional[str] = Form(default=None),
    quality: Optional[str] = Form(default=None),
    sensitivity: str = Form("normal"),
    silence_gap: Optional[float] = Form(default=None),
    output_format: Optional[str] = Form(default=None),
    trim_ranges: Optional[str] = Form(default=None),
    trim_start_sec: Optional[float] = Form(default=None),
    trim_end_sec: Optional[float] = Form(default=None),
    custom_merged: Optional[str] = Form(default="true"),
    user: dict = Depends(get_active_user),
):
    eff_mode = _parse_job_mode(mode)
    parsed_ranges = _parse_trim_ranges(trim_ranges, trim_start_sec, trim_end_sec)
    if eff_mode == "custom" and not parsed_ranges:
        raise HTTPException(status_code=400, detail="يرجى تحديد نطاق قص واحد على الأقل (البداية أقل من النهاية).")
    eff_custom_merged = str(custom_merged if custom_merged is not None else "true").lower() in ("true", "1", "yes")

    clean_src = source_type if source_type in ("file", "youtube_local", "url_local") else "file"
    req_fmt = (output_format or user["settings"].get("output_format") or "mp3").strip().lower()
    _enforce_job_gates(
        user,
        is_youtube=(clean_src in ("youtube_local", "url_local")),
        commit_rate=False,
        requested_quality=quality or user["settings"].get("quality"),
        requested_output_format=req_fmt,
    )
    cfg = app_store.get_all_config()
    max_mb = int(cfg.get("max_upload_mb", 120))

    raw_name = os.path.basename(file.filename or "audio.mp3")
    ext = _safe_media_ext(raw_name)
    job_id = uuid.uuid4().hex[:10]
    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
    input_path = os.path.join(DOWNLOADS_DIR, f"app_{job_id}{ext}")

    total_bytes = 0
    limit_bytes = max_mb * 1024 * 1024
    with open(input_path, "wb") as out_fh:
        while True:
            chunk = await file.read(1024 * 256)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > limit_bytes:
                out_fh.close()
                try:
                    os.remove(input_path)
                except OSError:
                    pass
                raise HTTPException(
                    status_code=413,
                    detail=f"حجم الملف يتجاوز الحد الأقصى المسموح ({max_mb} MB).",
                )
            out_fh.write(chunk)

    _commit_rate_hit(user)
    clean_title = (title or os.path.splitext(raw_name)[0]).strip()[:80] or "تلاوة صلاة"
    eff_settings = dict(user["settings"])
    if remove_fatiha is not None:
        eff_settings["remove_fatiha"] = str(remove_fatiha).lower() in ("true", "1", "yes")
    if quality in ("high", "medium", "low"):
        eff_settings["quality"] = quality
    if silence_gap is not None:
        eff_settings["silence_gap"] = max(0.2, min(3.0, float(silence_gap)))
    if output_format and output_format.strip().lower() in OUTPUT_FORMAT_PRESETS:
        eff_settings["output_format"] = output_format.strip().lower()
    eff_sens = sensitivity if sensitivity in ("normal", "missed_fatiha", "clipped_surah", "kept_takbeer") else "normal"

    job = app_store.create_job(
        job_id,
        user["user_id"],
        clean_title,
        eff_mode,
        source_type=clean_src,
        source_url=(source_url or "")[:400],
    )
    background_tasks.add_task(
        run_audio_job,
        job_id,
        input_path,
        clean_title,
        eff_mode,
        "file",
        "",
        eff_settings,
        eff_sens,
        True,
        parsed_ranges,
        eff_custom_merged,
    )
    return {"job": job}


@app.post("/api/v1/jobs/upload/init")
def init_chunked_upload(body: UploadInitIn, user: dict = Depends(get_active_user)):
    """Initialize a chunked upload so large audio files bypass Vercel's 4.5MB per-request limit."""
    eff_mode = _parse_job_mode(body.mode)
    parsed_ranges = _parse_trim_ranges(body.trim_ranges, body.trim_start_sec, body.trim_end_sec)
    if eff_mode == "custom" and not parsed_ranges:
        raise HTTPException(status_code=400, detail="يرجى تحديد نطاق قص واحد على الأقل (البداية أقل من النهاية).")

    clean_src = body.source_type if body.source_type in ("file", "youtube_local", "url_local") else "file"
    req_fmt = (body.output_format or user["settings"].get("output_format") or "mp3").strip().lower()
    _enforce_job_gates(
        user,
        is_youtube=(clean_src in ("youtube_local", "url_local")),
        commit_rate=False,
        requested_quality=body.quality or user["settings"].get("quality"),
        requested_output_format=req_fmt,
    )
    cfg = app_store.get_all_config()
    max_mb = int(cfg.get("max_upload_mb", 120))
    if body.total_bytes > max_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"حجم الملف يتجاوز الحد الأقصى المسموح ({max_mb} MB).",
        )
    upload_id = uuid.uuid4().hex[:14]
    raw_name = os.path.basename(body.filename or "audio.mp3")
    _safe_media_ext(raw_name)
    eff_settings = dict(user["settings"])
    if body.remove_fatiha is not None:
        eff_settings["remove_fatiha"] = body.remove_fatiha
    if body.quality in ("high", "medium", "low"):
        eff_settings["quality"] = body.quality
    if body.silence_gap is not None:
        eff_settings["silence_gap"] = max(0.2, min(3.0, float(body.silence_gap)))
    if body.output_format and body.output_format.strip().lower() in OUTPUT_FORMAT_PRESETS:
        eff_settings["output_format"] = body.output_format.strip().lower()
    eff_sens = body.sensitivity if body.sensitivity in ("normal", "missed_fatiha", "clipped_surah", "kept_takbeer") else "normal"

    meta = {
        "upload_id": upload_id,
        "user_id": user["user_id"],
        "filename": raw_name,
        "total_bytes": int(body.total_bytes),
        "total_chunks": int(body.total_chunks),
        "mode": eff_mode,
        "title": (body.title or os.path.splitext(raw_name)[0]).strip()[:80] or "تلاوة صلاة",
        "source_type": clean_src,
        "source_url": (body.source_url or "")[:400],
        "settings": eff_settings,
        "sensitivity": eff_sens,
        "trim_ranges": parsed_ranges,
        "custom_merged": bool(body.custom_merged),
        "blob_urls": {},
        "created_at": time.time(),
    }
    app_store.set_system_kv(f"upload:{upload_id}", meta)
    os.makedirs(os.path.join(DOWNLOADS_DIR, "chunks", upload_id), exist_ok=True)
    return {"upload_id": upload_id, "chunk_size": 2 * 1024 * 1024}


@app.post("/api/v1/jobs/upload/{upload_id}/chunk")
async def upload_chunk_part(
    upload_id: str,
    index: int,
    file: UploadFile = File(...),
    user: dict = Depends(get_active_user),
):
    safe_uid = os.path.basename(upload_id)
    meta = app_store.get_system_kv(f"upload:{safe_uid}")
    if not meta or meta.get("user_id") != user["user_id"]:
        raise HTTPException(status_code=404, detail="جلسة الرفع غير موجودة.")
    total_chunks = int(meta.get("total_chunks", 1))
    if index < 0 or index >= total_chunks:
        raise HTTPException(status_code=400, detail="رقم الجزء غير صالح.")

    max_chunk_bytes = 4 * 1024 * 1024
    data = await file.read(max_chunk_bytes + 1)
    if len(data) > max_chunk_bytes:
        raise HTTPException(status_code=413, detail="حجم الجزء يتجاوز الحد المسموح (4 MB).")

    chunk_dir = os.path.join(DOWNLOADS_DIR, "chunks", safe_uid)
    os.makedirs(chunk_dir, exist_ok=True)
    part_path = os.path.join(chunk_dir, f"{index:05d}.part")
    with open(part_path, "wb") as fh:
        fh.write(data)

    # Mirror to Vercel Blob temp object if configured so multi-container routing stays resilient
    blob_url = upload_bytes_blob(f"naqaa-tmp/{safe_uid}/{index:05d}.part", data)
    if blob_url:
        meta.setdefault("blob_urls", {})[str(index)] = blob_url
        app_store.set_system_kv(f"upload:{safe_uid}", meta)

    return {"ok": True, "index": index, "received_bytes": len(data)}


@app.delete("/api/v1/jobs/upload/{upload_id}")
def abort_chunked_upload(
    upload_id: str,
    user: dict = Depends(get_active_user),
):
    """Immediately delete local chunks, mirrored Vercel Blob/S3 parts, and KV state when an upload is canceled."""
    safe_uid = os.path.basename(upload_id)
    meta = app_store.get_system_kv(f"upload:{safe_uid}")
    if not meta:
        return {"ok": True, "deleted_blobs": 0}
    if meta.get("user_id") != user["user_id"] and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="غير مصرح بإلغاء جلسة الرفع هذه.")
    blob_urls = list((meta.get("blob_urls") or {}).values()) if isinstance(meta.get("blob_urls"), dict) else []
    shutil.rmtree(os.path.join(DOWNLOADS_DIR, "chunks", safe_uid), ignore_errors=True)
    if blob_urls:
        delete_blob_urls(blob_urls)
    app_store.delete_system_kv(f"upload:{safe_uid}")
    return {"ok": True, "deleted_blobs": len(blob_urls)}


@app.post("/api/v1/jobs/upload/{upload_id}/complete")
def complete_chunked_upload(
    upload_id: str,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_active_user),
):
    safe_uid = os.path.basename(upload_id)
    meta = app_store.get_system_kv(f"upload:{safe_uid}")
    if not meta or meta.get("user_id") != user["user_id"]:
        raise HTTPException(status_code=404, detail="جلسة الرفع غير موجودة.")
    if meta.get("completed"):
        raise HTTPException(status_code=409, detail="تم إتمام جلسة الرفع هذه مسبقاً.")

    clean_src = meta.get("source_type") if meta.get("source_type") in ("file", "youtube_local", "url_local") else "file"
    eff_settings = meta.get("settings") or dict(user["settings"])
    _enforce_job_gates(
        user,
        is_youtube=(clean_src in ("youtube_local", "url_local")),
        commit_rate=True,
        requested_quality=eff_settings.get("quality"),
        requested_output_format=eff_settings.get("output_format"),
    )
    meta["completed"] = True
    app_store.set_system_kv(f"upload:{safe_uid}", meta)
    background_tasks.add_task(_maybe_auto_purge_cloud_files)
    raw_name = meta.get("filename", "audio.mp3")
    ext = _safe_media_ext(raw_name)
    cfg = app_store.get_all_config()
    max_total_bytes = int(cfg.get("max_upload_mb", 120)) * 1024 * 1024
    job_id = uuid.uuid4().hex[:10]
    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
    input_path = os.path.join(DOWNLOADS_DIR, f"app_{job_id}{ext}")

    chunk_dir = os.path.join(DOWNLOADS_DIR, "chunks", safe_uid)
    total_chunks = int(meta.get("total_chunks", 1))
    blob_urls = meta.get("blob_urls") or {}
    assembled_bytes = 0

    try:
        with open(input_path, "wb") as out_fh:
            for idx in range(total_chunks):
                part_path = os.path.join(chunk_dir, f"{idx:05d}.part")
                if os.path.isfile(part_path):
                    part_sz = os.path.getsize(part_path)
                    assembled_bytes += part_sz
                    if assembled_bytes > max_total_bytes:
                        raise HTTPException(status_code=413, detail="حجم الملف المجمّع يتجاوز الحد الأقصى المسموح.")
                    with open(part_path, "rb") as pf:
                        shutil.copyfileobj(pf, out_fh)
                elif str(idx) in blob_urls:
                    resp = _fetch_trusted_blob_bytes(str(blob_urls[str(idx)]))
                    if not resp.ok:
                        raise HTTPException(status_code=400, detail=f"تعذر استعادة الجزء {idx + 1} من السحابة.")
                    assembled_bytes += len(resp.content)
                    if assembled_bytes > max_total_bytes:
                        raise HTTPException(status_code=413, detail="حجم الملف المجمّع يتجاوز الحد الأقصى المسموح.")
                    out_fh.write(resp.content)
                else:
                    raise HTTPException(status_code=400, detail=f"الجزء {idx + 1} مفقود؛ أعد رفع الملف.")
    except Exception:
        if os.path.exists(input_path):
            try:
                os.remove(input_path)
            except OSError:
                pass
        raise
    finally:
        shutil.rmtree(chunk_dir, ignore_errors=True)
        if blob_urls:
            delete_blob_urls(list(blob_urls.values()))
        app_store.delete_system_kv(f"upload:{safe_uid}")

    clean_title = meta.get("title") or "تلاوة صلاة"
    eff_mode = _parse_job_mode(meta.get("mode", "merged"))
    job = app_store.create_job(
        job_id,
        user["user_id"],
        clean_title,
        eff_mode,
        source_type=clean_src,
        source_url=meta.get("source_url", ""),
    )
    background_tasks.add_task(
        run_audio_job,
        job_id,
        input_path,
        clean_title,
        eff_mode,
        "file",
        "",
        eff_settings,
        meta.get("sensitivity", "normal"),
        True,
        meta.get("trim_ranges") or [],
        bool(meta.get("custom_merged", True)),
    )
    return {"job": job}


@app.post("/api/v1/jobs/url")
def create_url_job(
    body: UrlJobIn,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_active_user),
):
    eff_mode = _parse_job_mode(body.mode)
    parsed_ranges = _parse_trim_ranges(body.trim_ranges, body.trim_start_sec, body.trim_end_sec)
    if eff_mode == "custom" and not parsed_ranges:
        raise HTTPException(status_code=400, detail="يرجى تحديد نطاق قص واحد على الأقل (البداية أقل من النهاية).")

    req_fmt = (body.output_format or user["settings"].get("output_format") or "mp3").strip().lower()
    _enforce_job_gates(
        user,
        is_youtube=True,
        commit_rate=False,
        requested_quality=body.quality or user["settings"].get("quality"),
        requested_output_format=req_fmt,
    )
    url = _validate_public_http_url(body.url)

    _commit_rate_hit(user)
    job_id = uuid.uuid4().hex[:10]
    clean_title = body.title.strip()[:80] or "تلاوة من رابط"
    eff_settings = dict(user["settings"])
    if body.remove_fatiha is not None:
        eff_settings["remove_fatiha"] = body.remove_fatiha
    if body.quality in ("high", "medium", "low"):
        eff_settings["quality"] = body.quality
    if body.silence_gap is not None:
        eff_settings["silence_gap"] = max(0.2, min(3.0, float(body.silence_gap)))
    if body.output_format and body.output_format.strip().lower() in OUTPUT_FORMAT_PRESETS:
        eff_settings["output_format"] = body.output_format.strip().lower()
    eff_sens = body.sensitivity if body.sensitivity in ("normal", "missed_fatiha", "clipped_surah", "kept_takbeer") else "normal"

    job = app_store.create_job(job_id, user["user_id"], clean_title, eff_mode, source_type="url", source_url=url)
    background_tasks.add_task(
        run_audio_job,
        job_id,
        "",
        clean_title,
        eff_mode,
        "url",
        url,
        eff_settings,
        eff_sens,
        True,
        parsed_ranges,
        bool(body.custom_merged),
    )
    return {"job": job}


@app.get("/api/v1/jobs")
def list_my_jobs(status: str = "all", limit: int = 40, user: dict = Depends(get_active_user)):
    jobs = [_decorate_job_urls(j) for j in app_store.list_jobs(user_id=user["user_id"], status=status, limit=min(100, limit))]
    return {"jobs": jobs}


@app.get("/api/v1/jobs/{job_id}")
def get_my_job(job_id: str, user: dict = Depends(get_active_user)):
    job = app_store.get_job(job_id)
    if not job or (job["user_id"] != user["user_id"] and user.get("role") != "admin"):
        raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
    return {"job": _decorate_job_urls(job)}


@app.post("/api/v1/jobs/{job_id}/cancel")
def cancel_my_job(job_id: str, user: dict = Depends(get_active_user)):
    job = app_store.get_job(job_id)
    if not job or (job["user_id"] != user["user_id"] and user.get("role") != "admin"):
        raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
    app_store.cancel_job(job_id)
    return {"ok": True}


@app.delete("/api/v1/jobs/{job_id}")
def delete_my_job(job_id: str, user: dict = Depends(get_active_user)):
    job = app_store.get_job(job_id)
    if not job or (job["user_id"] != user["user_id"] and user.get("role") != "admin"):
        raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
    delete_job_files(job_id, job.get("output_files", []))
    app_store.delete_job(job_id)
    return {"ok": True}


@app.post("/api/v1/jobs/{job_id}/feedback")
def submit_feedback(job_id: str, body: FeedbackIn, user: dict = Depends(get_active_user)):
    job = app_store.get_job(job_id)
    if not job or (job["user_id"] != user["user_id"] and user.get("role") != "admin"):
        raise HTTPException(status_code=404, detail="المهمة غير موجودة.")
    allowed = {"good", "missed_fatiha", "clipped_surah", "kept_takbeer"}
    if body.feedback not in allowed:
        raise HTTPException(status_code=400, detail="نوع التقييم غير مدعوم.")
    learned = record_app_feedback(job_id, body.feedback)
    return {"ok": True, "learned_samples": learned}


@app.get("/api/v1/analytics/me")
def get_my_analytics(user: dict = Depends(get_active_user)):
    return {"analytics": app_store.get_user_analytics(user["user_id"])}


def _serve_verified_job_file(job_id: str, filename: str, request: Request, download: bool = False):
    job = app_store.get_job(job_id)
    if job:
        for item in job.get("output_files", []):
            if item.get("filename") == filename and item.get("blob_url"):
                target = item["blob_url"]
                if download:
                    sep = "&" if "?" in target else "?"
                    target = f"{target}{sep}download=1"
                return RedirectResponse(url=target, status_code=307)

    path = resolve_local_job_file(job_id, filename)
    if not path:
        raise HTTPException(status_code=404, detail="الملف غير متوفر.")

    file_size = os.path.getsize(path)
    range_header = request.headers.get("range")
    disposition = _content_disposition(filename, download)
    ext_key = os.path.splitext(filename)[1].lower().lstrip(".")
    mime_type = (OUTPUT_FORMAT_PRESETS.get(ext_key) or {}).get("mime") or "audio/mpeg"

    if range_header and range_header.startswith("bytes="):
        try:
            byte_range = range_header.replace("bytes=", "").split("-", 1)
            start = int(byte_range[0]) if byte_range[0] else 0
            end = int(byte_range[1]) if len(byte_range) > 1 and byte_range[1] else file_size - 1
            start = max(0, start)
            end = min(file_size - 1, end)
            length = end - start + 1

            def _iter_file():
                with open(path, "rb") as fh:
                    fh.seek(start)
                    rem = length
                    while rem > 0:
                        data = fh.read(min(65536, rem))
                        if not data:
                            break
                        rem -= len(data)
                        yield data

            return StreamingResponse(
                _iter_file(),
                status_code=206,
                media_type=mime_type,
                headers={
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(length),
                    "Content-Disposition": disposition,
                },
            )
        except Exception:
            pass

    return FileResponse(
        path,
        media_type=mime_type,
        headers={"Accept-Ranges": "bytes", "Content-Disposition": disposition},
    )


@app.get("/api/v1/files/s/{sig}/{job_id}/{filename}")
def stream_signed_output_file(sig: str, job_id: str, filename: str, request: Request, download: bool = False):
    """Serve processed audio via time-bound HMAC signed URL."""
    if not verify_file_signature(job_id, filename, sig):
        raise HTTPException(status_code=403, detail="رابط الصوت منتهي الصلاحية أو غير صالح.")
    return _serve_verified_job_file(job_id, filename, request, download=download)


@app.get("/api/v1/files/{job_id}/{filename}")
def stream_output_file(
    job_id: str,
    filename: str,
    request: Request,
    download: bool = False,
    sig: Optional[str] = None,
    authorization: Optional[str] = Header(default=None),
):
    """Serve processed audio only to verified job owner, admin, or valid HMAC signature."""
    authorized = bool(sig and verify_file_signature(job_id, filename, sig))
    if not authorized:
        payload = _extract_bearer(authorization)
        if not payload:
            raise HTTPException(status_code=401, detail="يلزم تفويض صالح أو توقيع وقتي للوصول إلى الملف.")
        req_user = app_store.get_user(payload["sub"])
        job = app_store.get_job(job_id)
        if not req_user or req_user.get("is_banned"):
            raise HTTPException(status_code=403, detail="غير مصرح بالوصول.")
        if req_user.get("role") != "admin" and (not job or job.get("user_id") != req_user["user_id"]):
            raise HTTPException(status_code=403, detail="لا تملك صلاحية الوصول إلى هذا الملف.")
    return _serve_verified_job_file(job_id, filename, request, download=download)


# ═══════════════════════════════════════
#   ADMIN CONTROL PLANE
# ═══════════════════════════════════════

@app.get("/api/v1/admin/overview")
def admin_overview(_admin: dict = Depends(require_admin)):
    return {
        "overview": app_store.get_admin_overview(),
        "ml": ml_engine.get_summary(),
        "config": app_store.get_all_config(),
        "email_delivery": get_email_delivery_status(),
        "telegram_bot_configured": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),
    }


@app.post("/api/v1/admin/email/test")
def admin_test_email(body: AdminEmailTestIn, admin_user: dict = Depends(require_admin)):
    target = (body.to_email or admin_user.get("email") or "").strip().lower()
    valid, clean_email, err = validate_real_email(target, check_mx=True)
    if not valid:
        raise HTTPException(status_code=400, detail=err)
    delivery = get_email_delivery_status()
    if not delivery.get("configured"):
        raise HTTPException(
            status_code=503,
            detail="خدمة البريد غير مفعلة على الخادم حالياً.",
        )
    ok, send_err = send_verification_email(
        clean_email,
        "123456",
        display_name=admin_user.get("display_name", "مدير المنصة"),
        purpose="verify_account",
    )
    if not ok:
        raise HTTPException(status_code=502, detail=send_err)
    return {"ok": True, "to_email": clean_email, "provider": delivery.get("provider")}


@app.get("/api/v1/admin/config")
def admin_get_config(_admin: dict = Depends(require_admin)):
    return {"config": app_store.get_all_config(), "schema_keys": list(DEFAULT_REMOTE_CONFIG.keys())}


@app.patch("/api/v1/admin/config")
def admin_patch_config(updates: dict, request: Request, admin_user: dict = Depends(require_admin)):
    updated = app_store.update_config(updates)
    app_store.record_audit_log(
        "admin_config_update",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target="app_config",
        details={"keys": list(updates.keys())[:25]},
        ip_addr=_client_ip(request),
    )
    return {"config": updated}


@app.get("/api/v1/admin/announcements")
def admin_list_announcements(_admin: dict = Depends(require_admin)):
    return {"announcements": app_store.list_announcements(active_only=False, limit=50)}


@app.post("/api/v1/admin/announcements")
def admin_create_announcement(body: AnnouncementIn, _admin: dict = Depends(require_admin)):
    ann = app_store.create_announcement(body.title, body.body, body.level)
    return {"announcement": ann}


@app.patch("/api/v1/admin/announcements/{ann_id}")
def admin_toggle_announcement(ann_id: str, body: AnnouncementToggleIn, _admin: dict = Depends(require_admin)):
    app_store.toggle_announcement(ann_id, body.active)
    return {"ok": True}


@app.delete("/api/v1/admin/announcements/{ann_id}")
def admin_delete_announcement(ann_id: str, _admin: dict = Depends(require_admin)):
    app_store.delete_announcement(ann_id)
    return {"ok": True}


def _send_telegram_bot_message(chat_id: int, html_text: str) -> tuple[bool, str]:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        return False, "خدمة تيليجرام غير مهيأة على الخادم."
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": int(chat_id), "text": html_text, "parse_mode": "HTML"},
            timeout=6,
        )
        if resp.status_code == 200 and resp.json().get("ok"):
            return True, ""
        return False, f"تعذر الإرسال عبر بوابة تيليجرام (HTTP {resp.status_code})."
    except Exception as exc:
        return False, sanitize_public_error(exc, "تعذر الاتصال بخدمة تيليجرام.")


@app.post("/api/v1/admin/telegram/broadcast")
def admin_telegram_broadcast(body: TelegramBroadcastIn, _admin: dict = Depends(require_admin)):
    if not os.getenv("TELEGRAM_BOT_TOKEN", "").strip():
        raise HTTPException(
            status_code=503,
            detail="بوت تيليجرام غير مربوط بعد في إعدادات بيئة السيرفر.",
        )
    tg_ids = app_store.list_telegram_active_ids()
    msg_html = f"📢 <b>{html.escape(body.title.strip())}</b>\n\n{html.escape(body.body.strip())}"
    sent = 0
    failed = 0
    for cid in tg_ids:
        ok, _ = _send_telegram_bot_message(cid, msg_html)
        if ok:
            sent += 1
        else:
            failed += 1
    return {"ok": True, "total": len(tg_ids), "sent": sent, "failed": failed}


@app.post("/api/v1/admin/telegram/dm/{user_id}")
def admin_telegram_dm(user_id: str, body: TelegramDmIn, _admin: dict = Depends(require_admin)):
    if not os.getenv("TELEGRAM_BOT_TOKEN", "").strip():
        raise HTTPException(
            status_code=503,
            detail="بوت تيليجرام غير مربوط بعد في إعدادات بيئة السيرفر.",
        )
    user = app_store.get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود.")
    raw_tg = str(user.get("telegram_id") or "").strip()
    if not raw_tg and str(user_id).startswith("tg_"):
        raw_tg = str(user_id)[3:]
    if not raw_tg.lstrip("-").isdigit():
        raise HTTPException(status_code=400, detail="هذا الحساب ليس مستخدم بوت تيليجرام.")
    ok, err = _send_telegram_bot_message(
        int(raw_tg),
        f"📩 <b>رسالة من إدارة نقاء التلاوة:</b>\n\n{html.escape(body.message.strip())}",
    )
    if not ok:
        raise HTTPException(status_code=502, detail=err or "تعذر إرسال الرسالة عبر تيليجرام.")
    return {"ok": True}


@app.get("/api/v1/admin/users")
def admin_list_users(search: str = "", filter_type: str = "all",
                     limit: int = 50, offset: int = 0, _admin: dict = Depends(require_admin)):
    users, total = app_store.list_users(search=search, filter_type=filter_type, limit=limit, offset=offset)
    return {"users": users, "total": total}


@app.patch("/api/v1/admin/users/{user_id}")
def admin_patch_user(user_id: str, body: AdminUserPatchIn, request: Request, admin_user: dict = Depends(require_admin)):
    if user_id == admin_user["user_id"] and (body.is_banned or (body.role and body.role != "admin")):
        raise HTTPException(status_code=400, detail="لا يمكن حظر أو تخفيض صلاحية حسابك الإداري الحالي.")
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    updated = app_store.update_user_admin(user_id, updates)
    if not updated:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود.")
    app_store.record_audit_log(
        "admin_user_update",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=user_id,
        details=updates,
        ip_addr=_client_ip(request),
    )
    return {"user": updated}


@app.post("/api/v1/admin/users/admin")
def admin_create_colleague(body: AdminCreateAdminIn, request: Request, admin_user: dict = Depends(require_admin)):
    """Securely provision an additional verified admin operator from the dashboard."""
    valid, clean_email, err = validate_real_email(body.email, check_mx=True)
    if not valid:
        raise HTTPException(status_code=400, detail=err)
    if app_store.get_user_with_secret_by_email(clean_email):
        raise HTTPException(status_code=409, detail="البريد الإلكتروني مسجل بالفعل.")
    created = app_store.create_user(
        display_name=body.display_name,
        email=clean_email,
        password_hash=hash_password(body.password),
        role="admin",
        email_verified=True,
    )
    app_store.record_audit_log(
        "admin_create_operator",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=created["user_id"],
        details={"new_admin_email": clean_email},
        ip_addr=_client_ip(request),
    )
    return {"user": created}


@app.get("/api/v1/admin/licenses")
def admin_list_licenses(_admin: dict = Depends(require_admin)):
    return {"licenses": app_store.list_license_keys()}


@app.post("/api/v1/admin/licenses")
def admin_create_licenses(body: CreateLicenseIn, request: Request, admin_user: dict = Depends(require_admin)):
    created = []
    qty = 1 if body.custom_code.strip() else body.count
    for _ in range(qty):
        created.append(
            app_store.create_license_key(
                plan_name=body.plan_name,
                duration_days=body.duration_days,
                max_devices=body.max_devices,
                note=body.note,
                custom_code=body.custom_code,
            )
        )
    app_store.record_audit_log(
        "admin_license_create",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=",".join(c["key_code"] for c in created[:5]),
        details={"count": len(created), "plan": body.plan_name, "days": body.duration_days, "max_devices": body.max_devices},
        ip_addr=_client_ip(request),
    )
    return {"licenses": created}


@app.patch("/api/v1/admin/licenses/{key_code}")
def admin_toggle_license(key_code: str, body: LicenseToggleIn, request: Request, admin_user: dict = Depends(require_admin)):
    app_store.toggle_license_key(key_code, body.active)
    app_store.record_audit_log(
        "admin_license_toggle",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=key_code.upper(),
        details={"active": body.active},
        ip_addr=_client_ip(request),
    )
    return {"ok": True}


@app.post("/api/v1/admin/licenses/{key_code}/release-seat")
def admin_release_license_seat(
    key_code: str,
    body: AdminReleaseSeatIn,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    updated, err = app_store.deactivate_license_seat(key_code, body.user_id)
    if not updated:
        raise HTTPException(status_code=400, detail=err or "تعذر تحرير المقعد.")
    app_store.record_audit_log(
        "admin_license_release_seat",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=key_code.upper(),
        details={"released_user_id": body.user_id},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "user": updated}


@app.delete("/api/v1/admin/licenses/{key_code}")
def admin_delete_license(key_code: str, request: Request, admin_user: dict = Depends(require_admin)):
    app_store.delete_license_key(key_code)
    app_store.record_audit_log(
        "admin_license_delete",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=key_code.upper(),
        ip_addr=_client_ip(request),
    )
    return {"ok": True}


# ═══════════════════════════════════════
#   ADMIN SUBSCRIPTIONS, PAYMENTS & REPORTS HUB
# ═══════════════════════════════════════

def _csv_safe_cell(val: object) -> str:
    """Neutralize CSV formula injection (=, +, -, @, tab, CR) and quote safely."""
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        s = "'" + s
    escaped = s.replace('"', '""')
    return f'"{escaped}"'


@app.get("/api/v1/admin/billing/dashboard")
def admin_billing_dashboard(
    days: int = 30,
    sub_filter: str = "all_pro",
    sub_search: str = "",
    tx_status: str = "all",
    tx_gateway: str = "all",
    tx_search: str = "",
    _admin: dict = Depends(require_admin),
):
    """Unified admin snapshot for subscriptions, comp grants, gateways, transactions, and financial reports."""
    cfg = app_store.get_all_config()
    return {
        "reports": app_store.get_billing_reports(days=days),
        "gateways": get_payment_gateways_status(cfg),
        "subscribers": app_store.list_subscribers(filter_mode=sub_filter, search=sub_search, limit=120),
        "transactions": app_store.list_payment_transactions(
            status=tx_status, gateway=tx_gateway, search=tx_search, limit=150
        ),
        "licenses": app_store.list_license_keys(limit=200),
        "config": cfg,
    }


@app.post("/api/v1/admin/billing/comp-grant")
def admin_grant_comp_free_subscription(
    body: AdminCompGrantIn,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    """Grant complete free VIP exemption to any chosen user/device/Telegram user with full audit trail."""
    target_user = app_store.get_user(body.user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود.")
    if target_user.get("role") == "admin":
        raise HTTPException(status_code=400, detail="حساب الإدارة يملك صلاحيات كاملة بالفعل.")

    updated = app_store.grant_comp_free_vip(
        body.user_id,
        duration_days=body.duration_days,
        reason=body.reason,
        granted_by=admin_user.get("email") or admin_user["user_id"],
        custom_daily_quota=body.custom_daily_quota,
        custom_rate_sec=body.custom_rate_sec,
    )
    app_store.record_audit_log(
        "admin_comp_vip_grant",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=body.user_id,
        details={"duration_days": body.duration_days, "reason": body.reason[:120]},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "user": updated, "message": "تم منح الاشتراك المجاني VIP بنجاح ✓"}


@app.post("/api/v1/admin/billing/revoke-subscription")
def admin_revoke_user_subscription(
    body: AdminRevokeSubIn,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    """Cancel/revoke a user's Pro/Comp subscription immediately with audit logging."""
    target_user = app_store.get_user(body.user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود.")
    if target_user.get("role") == "admin":
        raise HTTPException(status_code=400, detail="لا يمكن سحب صلاحية حساب إدارة من هنا.")

    updated = app_store.revoke_user_subscription(
        body.user_id,
        reason=body.reason,
        actor_admin=admin_user.get("email") or admin_user["user_id"],
        deactivate_licenses=body.deactivate_licenses,
    )
    app_store.record_audit_log(
        "admin_subscription_revoke",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=body.user_id,
        details={"reason": body.reason[:120], "deactivate_licenses": body.deactivate_licenses},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "user": updated, "message": "تم إلغاء الاشتراك وسحب صلاحية VIP بنجاح."}


@app.post("/api/v1/admin/billing/transactions/manual")
def admin_record_manual_transaction(
    body: AdminManualTxIn,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    """Record a manual/bank/B2B mosque payment and optionally activate VIP or issue a B2B key."""
    actor = admin_user.get("email") or admin_user["user_id"]
    issued_key = ""
    upgraded_user = None
    if body.issue_license_key:
        lic = app_store.create_license_key(
            plan_name=body.plan_id[:32] or "b2b",
            duration_days=body.duration_days,
            max_devices=body.max_devices,
            note=body.note or f"Manual {body.gateway}",
        )
        issued_key = lic["key_code"]

    target_uid = body.user_id.strip()
    if target_uid:
        target = app_store.get_user(target_uid)
        if not target:
            raise HTTPException(status_code=404, detail="المستخدم المحدد غير موجود.")
        if issued_key:
            upgraded_user, _ = app_store.redeem_license_key(issued_key, target_uid)
        else:
            upgraded_user = app_store.grant_vip_subscription(
                target_uid,
                duration_days=body.duration_days,
                vip_source=body.gateway or "manual",
                vip_plan=body.plan_id or "yearly",
            )

    tx = app_store.record_payment_transaction(
        user_id=target_uid,
        platform=str((upgraded_user or {}).get("platform") or "admin"),
        gateway=body.gateway or "manual",
        plan_id=body.plan_id or "yearly",
        amount_cents=body.amount_cents,
        currency=body.currency,
        status="completed",
        external_order_id=body.external_order_id,
        license_key=issued_key,
        note=body.note or "دفعة يدوية مسجلة من الإدارة",
        actor_admin=actor,
    )
    app_store.record_audit_log(
        "admin_manual_payment",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=tx["tx_id"],
        details={"amount_cents": body.amount_cents, "currency": body.currency, "user_id": target_uid, "license_key": issued_key},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "transaction": tx, "license_key": issued_key, "user": upgraded_user}


@app.post("/api/v1/admin/billing/transactions/{tx_id}/cancel")
def admin_cancel_or_refund_transaction(
    tx_id: str,
    body: AdminCancelTxIn,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    """Cancel or refund a recorded payment transaction and revoke its linked license & VIP access."""
    tx, affected, err = app_store.cancel_or_refund_transaction(
        tx_id,
        action=body.action,
        reason=body.reason,
        actor_admin=admin_user.get("email") or admin_user["user_id"],
    )
    if err and not tx:
        raise HTTPException(status_code=404, detail=err)
    if err:
        raise HTTPException(status_code=400, detail=err)
    app_store.record_audit_log(
        "admin_payment_cancel_refund",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=tx_id,
        details={"action": body.action, "affected_users": affected, "reason": body.reason[:120]},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "transaction": tx, "affected_users": affected}


@app.post("/api/v1/admin/billing/emergency-freeze")
def admin_emergency_payments_freeze(
    body: AdminEmergencyFreezeIn,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    """One-click kill-switch to immediately shut down all payments & monetization gateways."""
    if body.freeze:
        updated = app_store.update_config(
            {
                "payments_frozen": True,
                "monetization_enabled": False,
                "google_play_enabled": False,
                "apple_iap_enabled": False,
                "web_checkout_enabled": False,
            }
        )
    else:
        updated = app_store.update_config({"payments_frozen": False})
    app_store.record_audit_log(
        "admin_payments_emergency_freeze" if body.freeze else "admin_payments_unfreeze",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target="billing_gateways",
        details={"freeze": body.freeze, "reason": body.reason[:120]},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "config": updated, "gateways": get_payment_gateways_status(updated)}


@app.get("/api/v1/admin/billing/reports/export.csv")
def admin_export_billing_csv(
    status: str = "all",
    gateway: str = "all",
    _admin: dict = Depends(require_admin),
):
    """Export sanitized UTF-8 BOM CSV financial report safe from Excel formula injection."""
    txs = app_store.list_payment_transactions(status=status, gateway=gateway, limit=500)
    header = "tx_id,date_utc,user_id,user_name,platform,gateway,plan_id,amount,currency,status,external_order_id,license_key,actor_admin,note\n"
    lines = [header]
    for t in txs:
        dt_str = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(float(t.get("created_at") or 0)))
        amt = f"{int(t.get('amount_cents') or 0) / 100.0:.2f}"
        row = ",".join(
            _csv_safe_cell(v)
            for v in (
                t.get("tx_id"),
                dt_str,
                t.get("user_id"),
                t.get("user_display_name"),
                t.get("platform"),
                t.get("gateway"),
                t.get("plan_id"),
                amt,
                t.get("currency"),
                t.get("status"),
                t.get("external_order_id"),
                t.get("license_key"),
                t.get("actor_admin"),
                t.get("note"),
            )
        )
        lines.append(row + "\n")
    csv_bytes = ("\ufeff" + "".join(lines)).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="naqaa_financial_report.csv"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/v1/admin/audit-logs")
def admin_audit_logs(limit: int = 80, _admin: dict = Depends(require_admin)):
    return {"logs": app_store.list_audit_logs(limit=limit)}


def _detect_hosting_platform() -> str:
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        return "vercel"
    if os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RAILWAY_PROJECT_ID"):
        return "railway"
    if os.getenv("RENDER") or os.getenv("RENDER_SERVICE_ID"):
        return "render"
    if os.getenv("FLY_APP_NAME"):
        return "fly.io"
    if os.path.exists("/.dockerenv"):
        return "docker"
    return "local"


@app.get("/api/v1/admin/security-posture")
def admin_security_posture(admin_user: dict = Depends(require_admin)):
    """Read-only live security posture checklist (never exposes secret values)."""
    st_info = get_storage_status()
    return {
        "posture": {
            "jwt_secret_env_configured": bool(os.getenv("JWT_SECRET", "").strip()),
            "domain_separated_kdf": True,
            "cors_restricted": True,
            "ssrf_url_guard_enabled": True,
            "non_root_container": True,
            "signed_audio_urls": True,
            "public_config_allowlist_enforced": True,
            "token_version_session_revocation": True,
            "chunk_upload_bounds_enforced": True,
            "httponly_cookie_csrf_guard": True,
            "totp_mfa_supported": True,
            "admin_mfa_enabled": bool(admin_user.get("mfa_enabled")),
            "admin_setup_token_configured": bool(os.getenv("ADMIN_SETUP_TOKEN", "").strip()),
            "billing_webhook_configured": bool(os.getenv("BILLING_WEBHOOK_SECRET", "").strip()),
            "google_play_configured": is_google_play_credentials_configured(),
            "apple_iap_configured": bool(os.getenv("APPLE_SHARED_SECRET", "").strip()),
            "release_sync_secret_configured": bool(os.getenv("RELEASE_SYNC_SECRET", "").strip()),
            "blob_storage_configured": bool(st_info["vercel_blob_configured"] or st_info["s3_configured"]),
            "storage_provider": st_info["provider"],
            "s3_compatible_configured": st_info["s3_configured"],
            "hosting_platform": _detect_hosting_platform(),
            "postgres_unified_db": app_store.is_postgres,
            "email_delivery": get_email_delivery_status(),
            "admin_count": app_store.count_admins(),
        }
    }


@app.get("/api/v1/admin/jobs")
def admin_list_jobs(status: str = "all", limit: int = 50, _admin: dict = Depends(require_admin)):
    return {"jobs": [_decorate_job_urls(j) for j in app_store.list_jobs(user_id=None, status=status, limit=min(100, limit))]}


@app.get("/api/v1/admin/storage/status")
def admin_get_storage_status(_admin: dict = Depends(require_admin)):
    """Inspect real-time DB debris, ML buffer size, local temp/orphan artifacts, and cloud tmp leftovers."""
    debris = app_store.get_storage_debris_metrics()
    active_out_ids = app_store.list_all_job_ids_with_outputs()
    debris["ml_experience_rows"] = core_db.count_ml_experiences()
    debris["tmp_artifacts_count"] = count_local_tmp_debris(active_output_job_ids=active_out_ids)
    debris["cloud_tmp_blobs_count"] = len(list_blob_objects(prefix="naqaa-tmp/", limit=200))
    cfg = app_store.get_all_config()
    return {
        "storage": get_storage_status(),
        "debris": debris,
        "policy": {
            "ephemeral_mode": bool(cfg.get("ephemeral_mode", True)),
            "free_retention_days": int(cfg.get("free_retention_days", 1) or 0),
            "ml_experience_max_rows": int(cfg.get("ml_experience_max_rows", 150) or 150),
            "job_history_max_days": int(cfg.get("job_history_max_days", 14) or 14),
        },
    }


@app.post("/api/v1/admin/storage/purge-expired")
def admin_purge_expired_storage(
    body: Optional[dict] = None,
    _admin: dict = Depends(require_admin),
):
    """Run deep ephemeral hygiene: optional ML retrain, ML buffer pruning, feature wiping & leftover cleanup."""
    opts = body or {}
    report = run_ephemeral_hygiene_sweep(
        deep=bool(opts.get("deep", True)),
        retrain_first=bool(opts.get("retrain_first", True)),
    )
    debris = app_store.get_storage_debris_metrics()
    active_out_ids = app_store.list_all_job_ids_with_outputs()
    debris["ml_experience_rows"] = core_db.count_ml_experiences()
    debris["tmp_artifacts_count"] = count_local_tmp_debris(active_output_job_ids=active_out_ids)
    debris["cloud_tmp_blobs_count"] = len(list_blob_objects(prefix="naqaa-tmp/", limit=200))
    return {
        "ok": True,
        "purged_jobs": report["purged_cloud_files"] + report["pruned_old_jobs"],
        "report": report,
        "debris": debris,
    }


@app.post("/api/v1/admin/billing/set-mode")
def admin_set_billing_mode(
    body: dict,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    """Unified billing mode switch: 'free_open' | 'web_and_licenses' | 'google_play_live'."""
    mode = str((body or {}).get("mode") or "").strip().lower()
    if mode not in ("free_open", "web_and_licenses", "google_play_live"):
        raise HTTPException(status_code=400, detail="وضع الفوترة غير معروف.")

    if mode == "free_open":
        patch = {
            "monetization_enabled": False,
            "payments_frozen": True,
            "google_play_enabled": False,
            "apple_iap_enabled": False,
            "web_checkout_enabled": False,
        }
    elif mode == "web_and_licenses":
        patch = {
            "monetization_enabled": True,
            "payments_frozen": False,
            "google_play_enabled": False,
            "apple_iap_enabled": False,
            "web_checkout_enabled": True,
            "license_keys_enabled": True,
        }
    else:
        patch = {
            "monetization_enabled": True,
            "payments_frozen": False,
            "google_play_enabled": True,
            "license_keys_enabled": True,
        }

    updated = app_store.update_config(patch)
    app_store.record_audit_log(
        "admin_billing_mode_switch",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target="billing_gateways",
        details={"mode": mode},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "mode": mode, "config": updated, "gateways": get_payment_gateways_status(updated)}


@app.post("/api/v1/admin/billing/google-play/credentials")
def admin_save_google_play_credentials(
    body: dict,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    """Save or clear Google Play Service Account JSON inside Admin KV vault securely (never leaked back)."""
    action = str((body or {}).get("action") or "save").strip().lower()
    if action == "clear":
        app_store.delete_system_kv("google_play_sa_secret")
        app_store.record_audit_log(
            "admin_google_play_sa_clear",
            actor_id=admin_user["user_id"],
            actor_email=admin_user.get("email") or "",
            target="google_play",
            ip_addr=_client_ip(request),
        )
        return {"ok": True, "gateways": get_payment_gateways_status(app_store.get_all_config()), "message": "تم مسح مفتاح Google Play من الخزنة."}

    raw_json = str((body or {}).get("service_account_json") or "").strip()
    parsed, err = validate_google_service_account_json(raw_json)
    if not parsed:
        raise HTTPException(status_code=400, detail=err)

    app_store.set_system_kv("google_play_sa_secret", parsed)
    app_store.record_audit_log(
        "admin_google_play_sa_save",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target="google_play",
        details={"client_email_prefix": str(parsed.get("client_email", ""))[:12]},
        ip_addr=_client_ip(request),
    )
    return {
        "ok": True,
        "gateways": get_payment_gateways_status(app_store.get_all_config()),
        "message": "تم حفظ حساب خدمة Google Play والتحقق من المفتاح الخاص بنجاح ✓",
    }


@app.post("/api/v1/admin/billing/google-play/test")
def admin_test_google_play_api(admin_user: dict = Depends(require_admin)):
    """Test real OAuth2 JWT signing & token exchange with Google Play Publisher API."""
    ok, info, msg = test_google_play_connection()
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "info": info, "message": msg}


@app.post("/api/v1/admin/billing/google-play/verify-manual")
def admin_verify_google_play_manual(
    body: dict,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    """Admin helper to verify and receive a Google Play purchase token onto any user account directly."""
    uid = str((body or {}).get("user_id") or "").strip()
    sku = str((body or {}).get("product_id") or "").strip()
    ptoken = str((body or {}).get("purchase_token") or "").strip()
    is_sub = bool((body or {}).get("is_subscription", True))
    if not uid or not sku or len(ptoken) < 10:
        raise HTTPException(status_code=400, detail="أدخل معرّف المستخدم، SKU الباقة، ورمز الشراء purchase_token بشكل صحيح.")
    target = app_store.get_user(uid)
    if not target:
        raise HTTPException(status_code=404, detail="المستخدم المحدد غير موجود.")

    cfg = app_store.get_all_config()
    pkg = str(cfg.get("google_play_package_name") or "com.naqaatilawah.naqaa_tilawah")
    ok, details, gp_err = verify_google_play_purchase(
        package_name=pkg,
        product_id=sku,
        purchase_token=ptoken,
        is_subscription=is_sub,
    )
    if not ok:
        raise HTTPException(status_code=int(details.get("code") or 402), detail=gp_err)

    tok_hash = hashlib.sha256(ptoken.encode("utf-8")).hexdigest()[:40]
    order_id = str(details.get("order_id") or f"gp_{tok_hash[:12]}")
    sku_low = sku.lower()
    plan_id = "lifetime" if ("lifetime" in sku_low) else ("b2b" if ("b2b" in sku_low or "mosque" in sku_low) else ("yearly" if "year" in sku_low else "monthly"))
    est_cents = {"monthly": 299, "yearly": 1999, "lifetime": 3499, "b2b": 7900}.get(plan_id, 1999)

    updated = app_store.grant_vip_subscription(
        uid,
        duration_days=int(details.get("duration_days") or 30),
        vip_source="google_play",
        vip_plan=plan_id,
        expires_at=details.get("expires_at"),
    )
    tx = app_store.record_payment_transaction(
        user_id=uid,
        platform="android",
        gateway="google_play",
        plan_id=plan_id,
        amount_cents=est_cents,
        currency="USD",
        status="completed",
        external_order_id=order_id,
        purchase_token_hash=tok_hash,
        note=f"Google Play Verified by Admin ({sku})",
        actor_admin=admin_user.get("email") or admin_user["user_id"],
    )
    app_store.record_audit_log(
        "admin_google_play_verify_manual",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target=uid,
        details={"product_id": sku, "order_id": order_id},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "user": updated, "transaction": tx, "order_id": order_id, "message": "تم التحقق من إيصال Google Play واستلام الاشتراك بنجاح ✓"}


@app.delete("/api/v1/admin/jobs/{job_id}")
def admin_delete_job(job_id: str, _admin: dict = Depends(require_admin)):
    job = app_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="العملية غير موجودة.")
    delete_job_files(job_id, job.get("output_files", []))
    app_store.delete_job(job_id)
    return {"ok": True}


@app.get("/api/v1/admin/ml")
def admin_ml_summary(_admin: dict = Depends(require_admin)):
    return {"ml": ml_engine.get_summary()}


@app.post("/api/v1/admin/ml/retrain")
def admin_ml_retrain(_admin: dict = Depends(require_admin)):
    report = ml_engine.retrain(force_promote=False)
    sync_ml_to_store()
    return {"report": report, "ml": ml_engine.get_summary()}


@app.post("/api/v1/admin/ml/benchmark")
def admin_ml_benchmark(_admin: dict = Depends(require_admin)):
    results = run_ml_benchmark()
    return {"results": results}


@app.post("/api/v1/admin/ml/reset")
def admin_ml_reset(body: Optional[dict] = None, _admin: dict = Depends(require_admin)):
    clear_exp = bool((body or {}).get("clear_experiences", False))
    report = ml_engine.reset_to_bootstrap(clear_experiences=clear_exp)
    sync_ml_to_store()
    return {"report": report, "cleared_experiences": clear_exp, "ml": ml_engine.get_summary()}


def _clean_semver(tag: str) -> str:
    cleaned = (tag or "").strip().lstrip("vV")
    parts = []
    for p in cleaned.split(".")[:3]:
        digits = "".join(ch for ch in p if ch.isdigit())
        if digits:
            parts.append(str(int(digits)))
    return ".".join(parts) if parts else "1.0.0"


def _extract_platform_downloads(assets: list, fallback_url: str) -> dict:
    urls = {}
    for asset in assets or []:
        name = str(asset.get("name", "")).lower()
        dl = str(asset.get("browser_download_url", "")).strip()
        if not dl:
            continue
        if name.endswith(".apk"):
            if "universal" in name or "android" not in urls:
                urls["android"] = dl
        elif name.endswith(".aab"):
            urls["android_aab"] = dl
        elif "windows" in name or name.endswith((".exe", ".msix")):
            urls["windows"] = dl
        elif "linux" in name or name.endswith((".appimage", ".tar.gz")):
            urls["linux"] = dl
        elif "ios" in name or name.endswith(".ipa"):
            urls["ios"] = dl
        elif "macos" in name or name.endswith(".dmg"):
            urls["macos"] = dl
        elif "web" in name:
            urls["web"] = dl
    if fallback_url and "release" not in urls:
        urls["release"] = fallback_url
    return urls


@app.post("/api/v1/admin/releases/sync-github")
def admin_sync_github_release(body: SyncReleaseIn, _admin: dict = Depends(require_admin)):
    cfg = app_store.get_all_config()
    repo = (body.repo or cfg.get("github_repo") or "ahmedabbas358/Naqaa-Tilawah").strip().strip("/")
    if repo.count("/") != 1:
        raise HTTPException(status_code=400, detail="صيغة المستودع يجب أن تكون owner/repo.")

    try:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "Naqaa-Tilawah-Control"}
        gh_tok = os.getenv("GITHUB_TOKEN", "").strip()
        if gh_tok:
            headers["Authorization"] = f"Bearer {gh_tok}"
        resp = requests.get(
            f"https://api.github.com/repos/{repo}/releases/latest",
            headers=headers,
            timeout=12,
        )
        if resp.status_code == 404:
            raise HTTPException(status_code=404, detail="لا توجد إصدارات منشورة في GitHub Releases حتى الآن.")
        if not resp.ok:
            raise HTTPException(status_code=502, detail=f"تعذر جلب الإصدار من GitHub ({resp.status_code}).")
        rel = resp.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=sanitize_public_error(exc, "تعذر الاتصال بـ GitHub لجلب أحدث الإصدارات."),
        )

    version = _clean_semver(str(rel.get("tag_name") or rel.get("name") or "1.0.0"))
    html_url = str(rel.get("html_url") or f"https://github.com/{repo}/releases/latest")
    notes = str(rel.get("body") or "").strip()[:1200]
    platform_urls = _extract_platform_downloads(rel.get("assets") or [], html_url)

    updates = {
        "github_repo": repo,
        "latest_app_version": version,
        "force_update_url": html_url,
        "release_notes": notes,
        "platform_download_urls": platform_urls,
    }
    if body.force_min:
        updates["min_app_version"] = version
    updated_cfg = app_store.update_config(updates)
    return {"config": updated_cfg, "synced_version": version, "assets_count": len(platform_urls)}


@app.post("/api/v1/releases/github-webhook")
def github_release_webhook(
    body: ReleaseWebhookIn,
    x_release_secret: Optional[str] = Header(default=None, alias="X-Release-Secret"),
):
    """Allow GitHub Actions release pipeline to automatically publish release metadata to Vercel."""
    expected = os.getenv("RELEASE_SYNC_SECRET", "").strip()
    if not expected or not x_release_secret or not hmac.compare_digest(x_release_secret, expected):
        raise HTTPException(status_code=401, detail="Unauthorized release sync webhook.")
    version = _clean_semver(body.version)
    updates = {
        "latest_app_version": version,
        "release_notes": (body.release_notes or "").strip()[:1200],
    }
    if body.html_url:
        updates["force_update_url"] = body.html_url.strip()
    if body.platform_download_urls:
        updates["platform_download_urls"] = body.platform_download_urls
    if body.force_min:
        updates["min_app_version"] = version
    updated_cfg = app_store.update_config(updates)
    return {"ok": True, "config": updated_cfg}


def _mask_secret_hint(raw: str, prefix_len: int = 8, suffix_len: int = 4) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if len(val) <= prefix_len + suffix_len:
        return "••••••••"
    return f"{val[:prefix_len]}••••{val[-suffix_len:]}"


def _load_platform_hosting_cfg() -> dict:
    raw = app_store.get_system_kv("platform_hosting_cfg")
    stored = raw if isinstance(raw, dict) else {}
    return {
        "active_provider": stored.get("active_provider") or _detect_hosting_platform(),
        "standby_provider": stored.get("standby_provider") or "railway",
        "standby_api_base_url": stored.get("standby_api_base_url") or "",
        "vercel_project_id": stored.get("vercel_project_id") or os.getenv("VERCEL_PROJECT_ID", ""),
        "vercel_team_id": stored.get("vercel_team_id") or os.getenv("VERCEL_ORG_ID", ""),
        "vercel_token": stored.get("vercel_token") or os.getenv("VERCEL_TOKEN", ""),
        "vercel_deploy_hook_url": stored.get("vercel_deploy_hook_url") or os.getenv("VERCEL_DEPLOY_HOOK_URL", ""),
        "auto_sync_on_deploy": stored.get("auto_sync_on_deploy", True),
    }


def _masked_platform_response(cfg: dict) -> dict:
    st_info = get_storage_status()
    detected = _detect_hosting_platform()
    has_obj_storage = bool(st_info["vercel_blob_configured"] or st_info["s3_configured"])
    db_ephemeral_warn = (detected in ("vercel", "render") and not app_store.is_postgres)
    storage_ephemeral_warn = (detected in ("vercel", "render") and not has_obj_storage)
    ephemeral_warn = db_ephemeral_warn or storage_ephemeral_warn
    env_readiness = [
        {
            "key": "STORAGE_DATABASE",
            "label": "قاعدة البيانات الدائمة (PostgreSQL)",
            "configured": app_store.is_postgres,
            "required": True,
        },
        {
            "key": "OBJECT_STORAGE",
            "label": "التخزين السحابي للصوتيات (Vercel Blob / S3 R2)",
            "configured": has_obj_storage,
            "required": True,
        },
        {
            "key": "JWT_SIGNING",
            "label": "مفتاح توقيع الجلسات والروابط",
            "configured": bool(os.getenv("JWT_SECRET", "").strip()),
            "required": True,
        },
        {
            "key": "FFMPEG_AUDIO",
            "label": "محرك FFmpeg لمعالجة الصيغ (MP3/M4A/FLAC/OPUS/WAV)",
            "configured": bool(shutil.which("ffmpeg")),
            "required": True,
        },
        {
            "key": "HYBRID_WHISPER_AI",
            "label": "محرك الذكاء الصوتي الهجين (Groq Whisper)",
            "configured": bool(os.getenv("GROQ_API_KEY", "").strip()),
            "required": False,
        },
        {
            "key": "EMAIL_DELIVERY",
            "label": "خدمة التحقق بالبريد الإلكتروني",
            "configured": bool(get_email_delivery_status().get("configured")),
            "required": False,
        },
        {
            "key": "TELEGRAM_BOT",
            "label": "تكامل بوت تيليجرام الموحّد",
            "configured": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),
            "required": False,
        },
        {
            "key": "VERCEL_DEPLOY_CONTROL",
            "label": "ربط النشر التلقائي مع Vercel (Token / Deploy Hook)",
            "configured": bool(cfg.get("vercel_token") or cfg.get("vercel_deploy_hook_url")),
            "required": False,
        },
    ]

    deployments = []
    if cfg.get("vercel_token") and cfg.get("vercel_project_id"):
        try:
            q_url = f"https://api.vercel.com/v6/deployments?projectId={quote(cfg['vercel_project_id'])}&limit=5"
            if cfg.get("vercel_team_id"):
                q_url += f"&teamId={quote(cfg['vercel_team_id'])}"
            r_v = requests.get(
                q_url,
                headers={"Authorization": f"Bearer {cfg['vercel_token']}"},
                timeout=6,
            )
            if r_v.ok:
                for dep in (r_v.json().get("deployments") or [])[:5]:
                    deployments.append({
                        "uid": dep.get("uid", ""),
                        "url": dep.get("url", ""),
                        "state": dep.get("state", ""),
                        "target": dep.get("target") or "preview",
                        "created_at": (dep.get("created") or 0) / 1000.0,
                        "commit_msg": ((dep.get("meta") or {}).get("githubCommitMessage") or "")[:100],
                    })
        except Exception:
            pass

    return {
        "config": {
            "active_provider": cfg["active_provider"],
            "standby_provider": cfg["standby_provider"],
            "standby_api_base_url": cfg["standby_api_base_url"],
            "vercel_project_id": cfg["vercel_project_id"],
            "vercel_team_id": cfg["vercel_team_id"],
            "auto_sync_on_deploy": bool(cfg["auto_sync_on_deploy"]),
            "has_vercel_token": bool(cfg.get("vercel_token")),
            "vercel_token_masked": _mask_secret_hint(cfg.get("vercel_token", "")),
            "has_deploy_hook": bool(cfg.get("vercel_deploy_hook_url")),
            "deploy_hook_masked": _mask_secret_hint(cfg.get("vercel_deploy_hook_url", ""), prefix_len=28, suffix_len=6),
        },
        "diagnostics": {
            "detected_provider": detected,
            "storage_provider": st_info["provider"],
            "db_engine": "postgres" if app_store.is_postgres else "sqlite",
            "vercel_env": os.getenv("VERCEL_ENV") or ("production" if detected == "vercel" else "local"),
            "region": os.getenv("VERCEL_REGION") or "default",
            "ephemeral_warning": ephemeral_warn,
            "db_ephemeral_warning": db_ephemeral_warn,
            "storage_ephemeral_warning": storage_ephemeral_warn,
            "env_readiness": env_readiness,
            "supported_output_formats": list(OUTPUT_FORMAT_PRESETS.keys()),
        },
        "vercel_deployments": deployments,
    }


@app.get("/api/v1/admin/platform")
def admin_get_platform_status(_admin: dict = Depends(require_admin)):
    return _masked_platform_response(_load_platform_hosting_cfg())


@app.patch("/api/v1/admin/platform")
def admin_patch_platform_status(
    body: PlatformConfigPatchIn,
    request: Request,
    admin_user: dict = Depends(require_admin),
):
    allowed_providers = {"vercel", "railway", "render", "fly.io", "docker", "cloudflare", "local"}
    raw = app_store.get_system_kv("platform_hosting_cfg")
    stored = dict(raw) if isinstance(raw, dict) else {}

    if body.active_provider is not None and body.active_provider in allowed_providers:
        stored["active_provider"] = body.active_provider
    if body.standby_provider is not None and body.standby_provider in allowed_providers:
        stored["standby_provider"] = body.standby_provider
    if body.standby_api_base_url is not None:
        clean_sb = body.standby_api_base_url.strip()
        stored["standby_api_base_url"] = _validate_public_http_url(clean_sb) if clean_sb else ""
    if body.vercel_project_id is not None:
        stored["vercel_project_id"] = body.vercel_project_id.strip()[:80]
    if body.vercel_team_id is not None:
        stored["vercel_team_id"] = body.vercel_team_id.strip()[:80]
    if body.auto_sync_on_deploy is not None:
        stored["auto_sync_on_deploy"] = bool(body.auto_sync_on_deploy)
    if body.vercel_token is not None and body.vercel_token.strip():
        stored["vercel_token"] = body.vercel_token.strip()[:256]
    if body.vercel_deploy_hook_url is not None and body.vercel_deploy_hook_url.strip():
        hook = body.vercel_deploy_hook_url.strip()
        if not hook.startswith("https://api.vercel.com/v1/integrations/deploy/"):
            raise HTTPException(
                status_code=400,
                detail="يجب أن يبدأ رابط Deploy Hook بـ https://api.vercel.com/v1/integrations/deploy/",
            )
        stored["vercel_deploy_hook_url"] = hook[:320]

    app_store.set_system_kv("platform_hosting_cfg", stored)
    app_store.record_audit_log(
        "admin_platform_update",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target="platform_hosting",
        details={"active_provider": stored.get("active_provider"), "standby_provider": stored.get("standby_provider")},
        ip_addr=_client_ip(request),
    )
    return _masked_platform_response(_load_platform_hosting_cfg())


@app.post("/api/v1/admin/platform/deploy")
def admin_trigger_vercel_deploy(request: Request, admin_user: dict = Depends(require_admin)):
    cfg = _load_platform_hosting_cfg()
    hook = (cfg.get("vercel_deploy_hook_url") or "").strip()
    if not hook or not hook.startswith("https://api.vercel.com/v1/integrations/deploy/"):
        raise HTTPException(
            status_code=400,
            detail="يرجى حفظ رابط Vercel Deploy Hook الصحيح أولاً في إعدادات المنصة.",
        )
    try:
        resp = requests.post(hook, timeout=10)
        if not resp.ok:
            raise HTTPException(status_code=502, detail=f"تعذر تشغيل إعادة النشر على Vercel (HTTP {resp.status_code}).")
        data = resp.json() if resp.content else {}
        job_obj = data.get("job") if isinstance(data, dict) else {}
        job_id = str((job_obj or {}).get("id") or "queued")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=sanitize_public_error(exc, "تعذر الاتصال بواجهة Vercel Deploy Hook."))

    app_store.record_audit_log(
        "admin_trigger_deploy",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target="vercel_deploy",
        details={"job_id": job_id},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "job_id": job_id}


@app.post("/api/v1/admin/panic-lock")
def admin_panic_safe_store_lock(request: Request, admin_user: dict = Depends(require_admin)):
    """One-click emergency lock: closes all store/web payments & locks monetization safely."""
    updated = app_store.update_config({
        "monetization_enabled": False,
        "google_play_enabled": False,
        "apple_iap_enabled": False,
        "web_checkout_enabled": False,
        "payments_frozen": True,
    })
    app_store.record_audit_log(
        "admin_panic_store_lock",
        actor_id=admin_user["user_id"],
        actor_email=admin_user.get("email") or "",
        target="app_config",
        details={"safe_store_lock": True},
        ip_addr=_client_ip(request),
    )
    return {"ok": True, "config": updated}
