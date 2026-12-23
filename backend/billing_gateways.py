"""
Payment Gateways & Store Billing Verification Engine for Naqaa Tilawah.

Provides:
  1. Google Play Developer API v3 (Android Publisher) server-side receipt/token
     verification using OAuth2 Service Account RS256 JWT assertion.
  2. Multi-provider cryptographic webhook signature verification
     (LemonSqueezy, Paddle, Stripe, Paymob, Moyasar, generic HMAC-SHA256)
     with constant-time comparison and timestamp anti-replay where supported.
  3. Safe gateway readiness inspection (never exposes secret values).
"""

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Optional

import requests

GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_ANDROID_PUBLISHER_SCOPE = "https://www.googleapis.com/auth/androidpublisher"
GOOGLE_API_BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"

SUPPORTED_WEB_PROVIDERS = (
    "lemonsqueezy",
    "paddle",
    "paymob",
    "moyasar",
    "stripe",
    "custom",
)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


_KV_SA_PROVIDER = None


def set_kv_service_account_provider(fn):
    """Register optional vault/KV callback for loading admin-uploaded Google Play SA JSON."""
    global _KV_SA_PROVIDER
    _KV_SA_PROVIDER = fn


def validate_google_service_account_json(raw_json: str) -> tuple[Optional[dict], str]:
    """Parse and cryptographically validate a Google Play Service Account JSON key."""
    clean = (raw_json or "").strip()
    if not clean:
        return None, "محتوى حساب خدمة Google Play فارغ."
    try:
        parsed = json.loads(clean)
    except Exception:
        return None, "صيغة JSON غير صالحة لملف حساب الخدمة."
    if not isinstance(parsed, dict) or not parsed.get("client_email") or not parsed.get("private_key"):
        return None, "يجب أن يحتوي الملف على client_email و private_key."
    try:
        from cryptography.hazmat.primitives import serialization
        pem = str(parsed["private_key"]).replace("\\n", "\n").encode("utf-8")
        serialization.load_pem_private_key(pem, password=None)
    except Exception:
        return None, "المفتاح الخاص RSA داخل ملف الخدمة غير صالح."
    return parsed, ""


def _load_google_service_account() -> Optional[dict]:
    """Load Google Play Service Account credentials from env or encrypted admin KV vault."""
    raw = os.getenv("GOOGLE_PLAY_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        b64 = os.getenv("GOOGLE_PLAY_SERVICE_ACCOUNT_B64", "").strip()
        if b64:
            try:
                raw = base64.b64decode(b64).decode("utf-8")
            except Exception:
                return None
    if not raw and callable(_KV_SA_PROVIDER):
        try:
            kv_val = _KV_SA_PROVIDER()
            if isinstance(kv_val, dict) and kv_val.get("client_email") and kv_val.get("private_key"):
                return kv_val
            if isinstance(kv_val, str) and kv_val.strip():
                raw = kv_val.strip()
        except Exception:
            pass
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and parsed.get("client_email") and parsed.get("private_key"):
            return parsed
    except Exception:
        return None
    return None


def is_google_play_credentials_configured() -> bool:
    return _load_google_service_account() is not None


def test_google_play_connection() -> tuple[bool, dict, str]:
    """Verify live RS256 OAuth2 token exchange against Google Play Publisher API."""
    sa = _load_google_service_account()
    if not sa:
        return False, {}, "لم يتم ضبط بيانات حساب خدمة Google Play (من Vercel Env أو لوحة التحكم) بعد."
    email = str(sa.get("client_email") or "")
    masked = email
    if "@" in email:
        local, dom = email.split("@", 1)
        masked = f"{local[:4]}***@{dom}"
    tok, err = _fetch_google_access_token(sa)
    if not tok:
        return False, {"service_account_hint": masked}, err
    return True, {"service_account_hint": masked, "token_acquired": True}, "تم الاتصال بمصادقة Google Play بنجاح ✓"


def parse_google_rtdn_notification(raw_body: bytes) -> Optional[dict]:
    """Decode Google Cloud Pub/Sub Real-Time Developer Notification payload safely."""
    try:
        envelope = json.loads(raw_body.decode("utf-8"))
        msg = envelope.get("message") or {}
        b64_data = str(msg.get("data") or "").strip()
        if not b64_data:
            return None
        pad = "=" * ((4 - len(b64_data) % 4) % 4)
        decoded = json.loads(base64.b64decode(b64_data + pad).decode("utf-8"))
        if not isinstance(decoded, dict):
            return None
        pkg = str(decoded.get("packageName") or "").strip()
        sub_notif = decoded.get("subscriptionNotification")
        prod_notif = decoded.get("oneTimeProductNotification")
        if isinstance(sub_notif, dict):
            return {
                "kind": "subscription",
                "package_name": pkg,
                "notification_type": int(sub_notif.get("notificationType", 0)),
                "purchase_token": str(sub_notif.get("purchaseToken") or "").strip(),
                "product_id": str(sub_notif.get("subscriptionId") or "").strip(),
            }
        if isinstance(prod_notif, dict):
            return {
                "kind": "one_time",
                "package_name": pkg,
                "notification_type": int(prod_notif.get("notificationType", 0)),
                "purchase_token": str(prod_notif.get("purchaseToken") or "").strip(),
                "product_id": str(prod_notif.get("sku") or "").strip(),
            }
        return {"kind": "test", "package_name": pkg, "notification_type": 0, "purchase_token": "", "product_id": ""}
    except Exception:
        return None


def _sign_rs256_jwt(header: dict, claims: dict, private_key_pem: str) -> str:
    """Sign an OAuth2 JWT assertion with RS256 using cryptography (OpenSSL)."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    key_bytes = private_key_pem.replace("\\n", "\n").encode("utf-8")
    private_key = serialization.load_pem_private_key(key_bytes, password=None)
    h_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    c_b64 = _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{c_b64}".encode("ascii")
    sig = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{h_b64}.{c_b64}.{_b64url(sig)}"


def _fetch_google_access_token(sa: dict) -> tuple[Optional[str], str]:
    """Exchange signed RS256 Service Account JWT for a short-lived Google OAuth2 access token."""
    now = int(time.time())
    claims = {
        "iss": sa["client_email"],
        "scope": GOOGLE_ANDROID_PUBLISHER_SCOPE,
        "aud": GOOGLE_OAUTH_TOKEN_URL,
        "iat": now,
        "exp": now + 3500,
    }
    try:
        assertion = _sign_rs256_jwt({"alg": "RS256", "typ": "JWT"}, claims, sa["private_key"])
    except Exception as exc:
        return None, f"تعذر توقيع مفتاح حساب خدمة Google Play: {exc}"

    try:
        resp = requests.post(
            GOOGLE_OAUTH_TOKEN_URL,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
            timeout=12,
        )
        if not resp.ok:
            return None, f"رفض خادم مصادقة Google OAuth2 الطلب (HTTP {resp.status_code})."
        tok = (resp.json() or {}).get("access_token")
        if not tok:
            return None, "لم يرجع Google OAuth2 رمز وصول صالحاً."
        return str(tok), ""
    except Exception as exc:
        return None, f"تعذر الاتصال بخادم مصادقة Google Play: {exc}"


def _parse_rfc3339_epoch(ts_str: str) -> Optional[float]:
    """Parse RFC 3339 timestamps returned by Google Play (e.g. 2027-01-15T12:00:00.123Z)."""
    if not ts_str:
        return None
    try:
        from datetime import datetime, timezone

        clean = ts_str.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def verify_google_play_purchase(
    *,
    package_name: str,
    product_id: str,
    purchase_token: str,
    is_subscription: bool = True,
) -> tuple[bool, dict, str]:
    """
    Verify a Google Play purchase token server-side via Android Publisher API v3.

    Returns (ok, details_dict, arabic_error_msg).
    details_dict includes: order_id, expires_at (epoch or None), duration_days,
    acknowledged, raw_state.
    """
    sa = _load_google_service_account()
    if not sa:
        return (
            False,
            {"code": 501},
            "التحقق المباشر من Google Play غير مضبوط بعد؛ أضف GOOGLE_PLAY_SERVICE_ACCOUNT_JSON في متغيرات Vercel.",
        )

    clean_pkg = (package_name or "").strip()
    clean_sku = (product_id or "").strip()
    clean_tok = (purchase_token or "").strip()
    if not clean_pkg or not clean_sku or len(clean_tok) < 10:
        return False, {"code": 400}, "بيانات إيصال Google Play غير مكتملة."

    access_token, tok_err = _fetch_google_access_token(sa)
    if not access_token:
        return False, {"code": 502}, tok_err

    headers = {"Authorization": f"Bearer {access_token}"}

    try:
        if is_subscription:
            url = f"{GOOGLE_API_BASE}/{clean_pkg}/purchases/subscriptionsv2/tokens/{clean_tok}"
            resp = requests.get(url, headers=headers, timeout=14)
            if not resp.ok:
                return (
                    False,
                    {"code": 402},
                    f"تعذر التحقق من اشتراك Google Play (HTTP {resp.status_code}).",
                )
            data = resp.json() or {}
            state = str(data.get("subscriptionState") or "")
            valid_states = {
                "SUBSCRIPTION_STATE_ACTIVE",
                "SUBSCRIPTION_STATE_IN_GRACE_PERIOD",
            }
            if state not in valid_states:
                return (
                    False,
                    {"code": 402},
                    f"اشتراك Google Play غير نشط حالياً ({state or 'UNKNOWN'}).",
                )
            line_items = data.get("lineItems") or []
            expires_at = None
            for li in line_items:
                exp = _parse_rfc3339_epoch(str(li.get("expiryTime") or ""))
                if exp and (expires_at is None or exp > expires_at):
                    expires_at = exp
            order_id = str(data.get("latestOrderId") or "").strip()
            ack_state = str(data.get("acknowledgementState") or "")
            acknowledged = ack_state == "ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED"
            if not acknowledged:
                # Best-effort server acknowledgement so Google Play does not auto-refund in 3 days
                ack_url = f"{GOOGLE_API_BASE}/{clean_pkg}/purchases/subscriptions/{clean_sku}/tokens/{clean_tok}:acknowledge"
                try:
                    requests.post(ack_url, headers=headers, json={}, timeout=8)
                    acknowledged = True
                except Exception:
                    pass
            dur_days = 365 if "year" in clean_sku.lower() or "b2b" in clean_sku.lower() else 30
            if expires_at and expires_at > time.time():
                dur_days = max(1, int((expires_at - time.time()) / 86400) + 1)
            return (
                True,
                {
                    "order_id": order_id,
                    "expires_at": expires_at,
                    "duration_days": dur_days,
                    "acknowledged": acknowledged,
                    "raw_state": state,
                },
                "",
            )

        # One-time managed product (e.g. lifetime studio license)
        url = f"{GOOGLE_API_BASE}/{clean_pkg}/purchases/products/{clean_sku}/tokens/{clean_tok}"
        resp = requests.get(url, headers=headers, timeout=14)
        if not resp.ok:
            return (
                False,
                {"code": 402},
                f"تعذر التحقق من عملية شراء Google Play (HTTP {resp.status_code}).",
            )
        data = resp.json() or {}
        if int(data.get("purchaseState", -1)) != 0:
            return False, {"code": 402}, "عملية الشراء في Google Play ملغاة أو قيد الانتظار."
        order_id = str(data.get("orderId") or "").strip()
        acknowledged = int(data.get("acknowledgementState", 0)) == 1
        if not acknowledged:
            try:
                requests.post(f"{url}:acknowledge", headers=headers, json={}, timeout=8)
                acknowledged = True
            except Exception:
                pass
        return (
            True,
            {
                "order_id": order_id,
                "expires_at": None,
                "duration_days": 0,
                "acknowledged": acknowledged,
                "raw_state": "PURCHASED",
            },
            "",
        )
    except Exception as exc:
        return False, {"code": 502}, f"خطأ أثناء التحقق من Google Play API: {exc}"


def verify_web_payment_signature(
    raw_body: bytes,
    secret: str,
    *,
    x_signature: Optional[str] = None,
    paddle_signature: Optional[str] = None,
    stripe_signature: Optional[str] = None,
    paymob_hmac: Optional[str] = None,
    max_skew_sec: int = 300,
) -> tuple[bool, str]:
    """
    Verify webhook authenticity across LemonSqueezy, Paddle, Stripe, Paymob, Moyasar, or generic HMAC-SHA256.
    Returns (valid, detected_gateway_hint).
    """
    sec_bytes = secret.encode("utf-8")

    # 1. Paddle v2 (`Paddle-Signature: ts=1671552777;h1=...`)
    if paddle_signature and "h1=" in paddle_signature:
        parts = {}
        for item in paddle_signature.split(";"):
            if "=" in item:
                k, v = item.split("=", 1)
                parts[k.strip()] = v.strip()
        ts_str = parts.get("ts", "")
        h1 = parts.get("h1", "")
        if ts_str.isdigit() and h1:
            if abs(time.time() - int(ts_str)) <= max_skew_sec:
                signed = f"{ts_str}:".encode("utf-8") + raw_body
                exp = hmac.new(sec_bytes, signed, hashlib.sha256).hexdigest()
                if hmac.compare_digest(h1.lower(), exp.lower()):
                    return True, "paddle"
        return False, "paddle"

    # 2. Stripe (`Stripe-Signature: t=...,v1=...`)
    if stripe_signature and "v1=" in stripe_signature:
        ts_str = ""
        sigs = []
        for item in stripe_signature.split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                if k.strip() == "t":
                    ts_str = v.strip()
                elif k.strip() == "v1":
                    sigs.append(v.strip())
        if ts_str.isdigit() and sigs and abs(time.time() - int(ts_str)) <= max_skew_sec:
            signed = f"{ts_str}.".encode("utf-8") + raw_body
            exp = hmac.new(sec_bytes, signed, hashlib.sha256).hexdigest()
            for candidate in sigs:
                if hmac.compare_digest(candidate.lower(), exp.lower()):
                    return True, "stripe"
        return False, "stripe"

    # 3. LemonSqueezy / Paymob / Moyasar / Generic `X-Signature` (SHA-256 hex or `sha256=<hex>`)
    provided = (x_signature or paymob_hmac or "").strip().lower().removeprefix("sha256=")
    if not provided:
        return False, "web_checkout"
    expected_hex = hmac.new(sec_bytes, raw_body, hashlib.sha256).hexdigest()
    ok = hmac.compare_digest(provided, expected_hex.lower())
    return ok, ("paymob" if paymob_hmac and not x_signature else "web_checkout")


def get_payment_gateways_status(cfg: dict) -> dict:
    """Return safe, zero-secret payment gateway readiness metadata for Admin Console."""
    sa = _load_google_service_account()
    sa_email = str(sa.get("client_email") or "") if sa else ""
    masked_sa = ""
    if sa_email and "@" in sa_email:
        local, dom = sa_email.split("@", 1)
        masked_sa = f"{local[:4]}***@{dom}"
    return {
        "monetization_enabled": bool(cfg.get("monetization_enabled", False)),
        "payments_frozen": bool(cfg.get("payments_frozen", False)),
        "google_play": {
            "enabled": bool(cfg.get("google_play_enabled", False)),
            "credentials_configured": sa is not None,
            "service_account_hint": masked_sa,
            "package_name": str(cfg.get("google_play_package_name") or "com.naqaatilawah.naqaa_tilawah"),
            "skus": {
                "monthly": str(cfg.get("google_play_sku_monthly") or "naqaa_pro_monthly"),
                "yearly": str(cfg.get("google_play_sku_yearly") or "naqaa_pro_yearly"),
                "lifetime": str(cfg.get("google_play_sku_lifetime") or "naqaa_pro_lifetime"),
                "b2b": str(cfg.get("google_play_sku_b2b") or "naqaa_pro_mosque_b2b"),
            },
        },
        "apple_iap": {
            "enabled": bool(cfg.get("apple_iap_enabled", False)),
            "credentials_configured": bool(os.getenv("APPLE_SHARED_SECRET", "").strip()),
            "skus": {
                "monthly": str(cfg.get("apple_sku_monthly") or "com.naqaatilawah.pro.monthly"),
                "yearly": str(cfg.get("apple_sku_yearly") or "com.naqaatilawah.pro.yearly"),
                "lifetime": str(cfg.get("apple_sku_lifetime") or "com.naqaatilawah.pro.lifetime"),
            },
        },
        "web_checkout": {
            "enabled": bool(cfg.get("web_checkout_enabled", False)),
            "provider": str(cfg.get("web_payment_provider") or "lemonsqueezy"),
            "webhook_secret_configured": bool(os.getenv("BILLING_WEBHOOK_SECRET", "").strip()),
            "checkout_url": str(cfg.get("pro_checkout_url") or ""),
            "checkout_urls": {
                "monthly": str(cfg.get("pro_checkout_monthly_url") or ""),
                "yearly": str(cfg.get("pro_checkout_yearly_url") or ""),
                "lifetime": str(cfg.get("pro_checkout_lifetime_url") or ""),
                "b2b": str(cfg.get("pro_checkout_b2b_url") or ""),
            },
        },
        "license_keys": {
            "enabled": bool(cfg.get("license_keys_enabled", True)),
        },
    }
