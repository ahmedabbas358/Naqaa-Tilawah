"""
Real Email Validation (Syntax + Disposable Domain Block + Live DNS MX Lookup)
and Transactional OTP Delivery via Resend API or SMTP (Gmail / Outlook / Custom).
"""

from email.message import EmailMessage
from html import escape
import logging
import os
import re
import smtplib
import ssl
from typing import Tuple

import requests

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)

DISPOSABLE_DOMAINS = {
    "mailinator.com", "tempmail.com", "temp-mail.org", "temp-mail.io",
    "10minutemail.com", "10minutemail.net", "guerrillamail.com", "guerrillamailblock.com",
    "sharklasers.com", "yopmail.com", "yopmail.fr", "throwawaymail.com",
    "trashmail.com", "getnada.com", "dispostable.com", "maildrop.cc",
    "fakeinbox.com", "mintemail.com", "mohmal.com", "tempail.com",
    "emailondeck.com", "burnermail.io", "inboxkitten.com",
    "example.com", "example.org", "example.net", "test.com", "localhost",
}

_PROVIDER_HOST_MAP = {
    "gmail.com": ("smtp.gmail.com", 587),
    "googlemail.com": ("smtp.gmail.com", 587),
    "outlook.com": ("smtp-mail.outlook.com", 587),
    "hotmail.com": ("smtp-mail.outlook.com", 587),
    "live.com": ("smtp-mail.outlook.com", 587),
    "yahoo.com": ("smtp.mail.yahoo.com", 587),
    "icloud.com": ("smtp.mail.me.com", 587),
    "me.com": ("smtp.mail.me.com", 587),
}


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _check_domain_mx_records(domain: str) -> Tuple[bool, str]:
    """Verify domain existence & mail exchangers via DNS-over-HTTPS (Cloudflare + Google)."""
    if os.getenv("NAQAA_SKIP_DNS_MX", "").strip() == "1":
        return True, ""

    doh_endpoints = (
        ("https://cloudflare-dns.com/dns-query", {"Accept": "application/dns-json"}),
        ("https://dns.google/resolve", {"Accept": "application/json"}),
    )

    any_network_response = False
    for rtype in ("MX", "A"):
        for base, headers in doh_endpoints:
            try:
                resp = requests.get(
                    base,
                    params={"name": domain, "type": rtype},
                    headers=headers,
                    timeout=4,
                )
                if resp.status_code != 200:
                    continue
                any_network_response = True
                data = resp.json()
                status = int(data.get("Status", -1))
                # Status 3 = NXDOMAIN (domain genuinely does not exist)
                if status == 3:
                    return False, "نطاق البريد الإلكتروني غير موجود."
                answers = data.get("Answer") or []
                if rtype == "MX":
                    valid_mx = [
                        a for a in answers
                        if int(a.get("type", 0)) == 15
                        and str(a.get("data", "")).strip() not in ("0 .", ".", "")
                    ]
                    if valid_mx:
                        return True, ""
                elif rtype == "A" and answers:
                    return True, ""
                break  # Got definitive answer from this DoH provider for rtype
            except Exception:
                continue

    if any_network_response:
        return False, "نطاق البريد الإلكتروني لا يستقبل رسائل (لا توجد سجلات MX صالحة)."
    # Only if DoH itself is completely unreachable (offline sandbox) allow syntax check to pass cleanly
    logger.warning(f"DNS MX check unavailable for {domain}; falling back to syntax check.")
    return True, ""


def validate_real_email(email: str, check_mx: bool = True) -> Tuple[bool, str, str]:
    """Validate syntax, block fake/disposable domains, and confirm DNS MX records."""
    clean = normalize_email(email)
    if not clean or len(clean) > 254:
        return False, clean, "يرجى إدخال بريد إلكتروني صحيح."
    if ".." in clean or not _EMAIL_RE.match(clean):
        return False, clean, "صيغة البريد الإلكتروني غير صحيحة."

    local, domain = clean.rsplit("@", 1)
    if len(local) > 64 or "." not in domain:
        return False, clean, "نطاق البريد الإلكتروني غير صالح."

    tld = domain.rsplit(".", 1)[-1]
    if domain in DISPOSABLE_DOMAINS or tld in ("local", "internal", "invalid", "test", "example"):
        return False, clean, "لا يُسمح باستخدام البريد المؤقت أو الوهمي؛ يرجى استخدام بريد إلكتروني حقيقي."

    if check_mx:
        mx_ok, mx_err = _check_domain_mx_records(domain)
        if not mx_ok:
            return False, clean, mx_err

    return True, clean, ""


def get_email_delivery_status() -> dict:
    """Report active transactional email transport without exposing credentials."""
    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    if resend_key:
        sender = os.getenv("EMAIL_FROM", "").strip() or "Naqaa Tilawah <onboarding@resend.dev>"
        return {"configured": True, "provider": "resend", "sender": sender}

    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    if smtp_user and smtp_pass:
        host = os.getenv("SMTP_HOST", "").strip()
        if not host and "@" in smtp_user:
            dom = smtp_user.rsplit("@", 1)[-1].lower()
            host = _PROVIDER_HOST_MAP.get(dom, ("", 587))[0]
        if host:
            sender = os.getenv("SMTP_FROM", "").strip() or smtp_user
            return {"configured": True, "provider": "smtp", "sender": sender}

    return {"configured": False, "provider": "none", "sender": ""}


def _purpose_labels(purpose: str) -> tuple[str, str]:
    if purpose == "admin_setup":
        return "تفعيل حساب الإدارة", "لإتمام تهيئة حساب المدير الرئيسي"
    if purpose == "verify_account":
        return "توثيق البريد الإلكتروني", "لتوثيق بريدك الإلكتروني في نقاء التلاوة"
    return "تأكيد التسجيل الجديد", "لإتمام إنشاء حسابك في نقاء التلاوة"


def send_verification_email(to_email: str, code: str, display_name: str = "",
                            purpose: str = "register") -> Tuple[bool, str]:
    """Deliver a 6-digit OTP verification email via Resend API or SMTP."""
    title_ar, reason_ar = _purpose_labels(purpose)
    safe_name = escape((display_name or "أخي الكريم").strip())
    safe_code = escape(code.strip())
    subject = f"رمز التحقق ({code}) — {title_ar} | نقاء التلاوة"

    plain_body = (
        f"السلام عليكم {display_name or ''}\n\n"
        f"رمز التحقق الخاص بك {reason_ar} هو:\n\n"
        f"    {code}\n\n"
        "صلاحية الرمز: 10 دقائق فقط، ولا تشاركه مع أي شخص.\n\n"
        "نقاء التلاوة — معاً نحو تلاوة أصفى"
    )

    html_body = f"""<!doctype html>
<html lang="ar" dir="rtl">
<body style="margin:0;padding:24px;background:#051710;font-family:Tahoma,Arial,sans-serif;color:#f5f3ea;">
  <div style="max-width:520px;margin:0 auto;background:#0b291e;border:1px solid rgba(212,175,55,0.4);border-radius:20px;padding:28px;text-align:right;">
    <div style="font-size:20px;font-weight:800;color:#d4af37;margin-bottom:8px;">نقاء التلاوة</div>
    <div style="font-size:15px;font-weight:700;color:#ffffff;margin-bottom:16px;">{title_ar}</div>
    <p style="font-size:14px;line-height:1.7;color:#cde4d8;margin:0 0 18px;">
      السلام عليكم {safe_name}،<br/>
      استخدم رمز التحقق التالي {reason_ar}:
    </p>
    <div style="background:#061b14;border:1px solid #1ca675;border-radius:14px;padding:18px;text-align:center;margin:18px 0;">
      <span style="font-size:32px;font-weight:800;letter-spacing:10px;color:#e7ca6b;direction:ltr;display:inline-block;">{safe_code}</span>
    </div>
    <p style="font-size:12px;line-height:1.6;color:#9ac2b0;margin:0;">
      تنتهي صلاحية هذا الرمز خلال <strong>10 دقائق</strong>. إذا لم تطلب هذا الرمز فيمكنك تجاهل الرسالة بأمان.
    </p>
  </div>
</body>
</html>"""

    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    if resend_key:
        sender = os.getenv("EMAIL_FROM", "").strip() or "Naqaa Tilawah <onboarding@resend.dev>"
        try:
            resp = requests.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {resend_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": sender,
                    "to": [to_email],
                    "subject": subject,
                    "html": html_body,
                    "text": plain_body,
                },
                timeout=15,
            )
            if 200 <= resp.status_code < 300:
                return True, ""
            try:
                detail = resp.json().get("message") or resp.text[:180]
            except Exception:
                detail = resp.text[:180]
            logger.error(f"Resend email error ({resp.status_code}): {detail}")
            return False, f"تعذر إرسال رسالة التحقق عبر مزود البريد: {detail}"
        except Exception as exc:
            logger.error(f"Resend request exception: {exc}")
            return False, "تعذر الاتصال بخدمة البريد لإرسال رمز التحقق."

    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port_raw = os.getenv("SMTP_PORT", "").strip()

    if not smtp_host and "@" in smtp_user:
        dom = smtp_user.rsplit("@", 1)[-1].lower()
        default_host, default_port = _PROVIDER_HOST_MAP.get(dom, ("", 587))
        smtp_host = default_host
    else:
        default_port = 587

    if smtp_user and smtp_pass and smtp_host:
        port = int(smtp_port_raw) if smtp_port_raw.isdigit() else default_port
        sender = os.getenv("SMTP_FROM", "").strip() or f"نقاء التلاوة <{smtp_user}>"
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = to_email
        msg.set_content(plain_body)
        msg.add_alternative(html_body, subtype="html")

        try:
            ctx = ssl.create_default_context()
            if port == 465:
                with smtplib.SMTP_SSL(smtp_host, port, timeout=15, context=ctx) as server:
                    server.login(smtp_user, smtp_pass)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(smtp_host, port, timeout=15) as server:
                    server.ehlo()
                    server.starttls(context=ctx)
                    server.ehlo()
                    server.login(smtp_user, smtp_pass)
                    server.send_message(msg)
            return True, ""
        except smtplib.SMTPAuthenticationError:
            logger.error("SMTP authentication failed during OTP dispatch")
            return False, "بيانات خادم البريد (SMTP) غير صحيحة أو مرفوضة."
        except Exception as exc:
            logger.error(f"SMTP send failed: {exc}")
            return False, f"فشل إرسال البريد عبر SMTP: {exc}"

    return False, (
        "خدمة إرسال رمز التحقق غير مفعلة على الخادم بعد. "
        "أضف RESEND_API_KEY أو إعدادات SMTP (SMTP_USER + SMTP_PASS) في متغيرات بيئة Vercel."
    )
