"""
Public Error Sanitization Helpers for Naqaa Tilawah.

Prevents internal stack traces, local file paths, database errors,
environment variable names, or bearer/API tokens from ever reaching
end-user HTTP responses, job status records, or Telegram replies.
"""

import re
from typing import Any

_SENSITIVE_PATTERNS = re.compile(
    r"(traceback\s*\(most recent|file\s+\"|/var/|/tmp/|/home/|/app/|[a-zA-Z]:\\"
    r"|psycopg|sqlite3|integrityerror|syntaxerror|attributeerror|keyerror|typeerror"
    r"|database_url|postgres_|jwt_secret|groq_api_key|resend_api_key|smtp_pass"
    r"|vercel_token|vercel_deploy|telegram_bot_token|s3_secret|blob_read_write"
    r"|bearer\s+[a-zA-Z0-9._-]+|sk_[a-zA-Z0-9_]+|re_[a-zA-Z0-9_]+|ghp_[a-zA-Z0-9_]+"
    r"|https?://[^\s]*?(token|key|secret|password)=)",
    re.IGNORECASE,
)


def sanitize_public_error(err: Any, fallback: str = "تعذر إكمال العملية المطلوبة. يرجى المحاولة مرة أخرى.") -> str:
    """Return a clean, user-safe Arabic error message without leaking system internals."""
    raw = str(err or "").strip()
    if not raw:
        return fallback

    low = raw.lower()
    if "sign in" in low or "confirm you’re not a bot" in low or "not a bot" in low or "po token" in low:
        return "تعذر سحب المقطع تلقائياً من يوتيوب عبر الخادم؛ استخدم السحب المحلي من التطبيق أو ارفع الملف مباشرة."
    if "http error 403" in low or "forbidden" in low:
        return "رفض المصدر الخارجي الوصول مؤقتاً؛ حاول السحب المحلي من جهازك أو اختر ملفاً صوتياً."
    if "timed out" in low or "timeout" in low:
        return "انتهت مهلة الاتصال أو المعالجة؛ يرجى المحاولة مرة أخرى."
    if "max_filesize" in low or "too big" in low or "حجم الملف يتجاوز" in low:
        return "حجم الملف يتجاوز الحد الأقصى المسموح به."
    if "no output files" in low or "لم ينتج أي ملف" in low:
        return "لم ينتج أي مقطع تلاوة صالح من هذا التسجيل؛ جرّب خيار حساسية مختلف أو وضع تنظيف الصوت."
    if "ffprobe" in low or "ffmpeg" in low or "invalid data found" in low or "moov atom not found" in low:
        return "تعذر فك ترميز الملف الصوتي أو صيغته غير مكتملة؛ تأكد من سلامة الملف."

    if _SENSITIVE_PATTERNS.search(raw):
        return fallback

    # Keep short curated Arabic/user-facing messages that passed sensitivity screening
    first_line = raw.splitlines()[0].strip()
    if 4 <= len(first_line) <= 180 and any("\u0600" <= ch <= "\u06FF" for ch in first_line):
        return first_line

    return fallback
