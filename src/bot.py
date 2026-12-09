"""
Production Telegram Bot — Smart Prayer Audio Processing + Self-Training ML + Admin Panel.

User flow:
  1. Send audio/video file or YouTube/SoundCloud link
  2. Choose mode (merged / separate / full rakahs / clean)
  3. Receive processed MP3 file(s) & optionally submit accuracy feedback
     to continuously train the ML segmentation model.

Admin flow (ADMIN_IDS, including 1339627053):
  - /admin opens the full internal control panel.
"""

import asyncio
from collections import defaultdict
import glob
import html
import logging
import os
import re
import shutil
import sys
import time
import uuid

from telegram import Update, InputFile, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from admin_panel import (
    cmd_admin,
    handle_admin_callback,
    handle_admin_text_input,
    is_admin,
)
from config import (
    ADMIN_IDS,
    ADMIN_PANEL_URL,
    DOWNLOADS_DIR,
    OUTPUT_DIR,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_MAX_DOWNLOAD_MB,
)
from database import db
from downloader import download_audio_from_url
from errors import sanitize_public_error
from ml_engine import ml_engine
from processor import PrayerProcessor
from user_settings import user_settings

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

_rate = defaultdict(float)
_vip_failures = defaultdict(list)
_jobs = 0

_ALLOWED_MODES = {"merged", "separate", "rakahs", "clean"}
_ALLOWED_FEEDBACK = {"good", "missed_fatiha", "clipped_surah", "kept_takbeer"}
_ALLOWED_TOGGLES = {"remove_fatiha"}
_ALLOWED_QUALITIES = {"low", "medium", "high"}

SUPPORTED_DOC_EXTS = {
    ".mp3", ".wav", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wma", ".webm", ".mp4", ".mkv", ".mov",
}


def _sync_user(u: Update) -> dict:
    tg_user = u.effective_user
    return db.upsert_user(
        tg_user.id,
        username=tg_user.username or "",
        first_name=tg_user.first_name or "",
        last_name=tg_user.last_name or "",
    )


def _check_access(user_rec: dict) -> tuple:
    """Return (allowed, error_message)."""
    uid = user_rec["user_id"]
    if user_rec.get("is_banned"):
        return False, "🚫 عذراً، حسابك موقوف عن استخدام المنصة."

    user_is_admin = is_admin(uid)
    is_pro = user_is_admin or bool(user_rec.get("is_pro")) or user_rec.get("role") == "vip"
    cfg = db.get_all_config()

    if cfg.get("maintenance_mode", False) and not is_pro:
        msg = cfg.get(
            "maintenance_msg",
            "🛠️ المنصة في وضع الصيانة المؤقتة. حاول لاحقاً.",
        )
        return False, str(msg)

    if not cfg.get("bot_enabled", True) and not user_is_admin:
        msg = cfg.get(
            "bot_maintenance_msg",
            "🤖 بوت تيليجرام متوقف مؤقتاً للصيانة؛ يمكنك استخدام تطبيق نقاء التلاوة أو المحاولة لاحقاً.",
        )
        return False, str(msg)

    monetized = bool(cfg.get("monetization_enabled", False))
    quota = user_rec.get("daily_quota")
    if quota is None and monetized and not is_pro:
        quota = int(cfg.get("free_daily_quota", 5))
    if quota is not None and not is_pro:
        used = db.count_user_jobs_today(uid)
        if used >= int(quota):
            if monetized:
                return False, (
                    f"⏳ استنفدت الحصة المجانية اليومية ({quota} تلاوات).\n"
                    "💎 لتفعيل باقة نقاء برو VIP أرسل: /vip NQ-PRO-XXXX"
                )
            return False, f"⏳ بلغت الحد اليومي المسموح لك ({quota} عملية يومياً)."

    return True, ""


def _ok_rate(user_rec: dict) -> tuple:
    uid = user_rec["user_id"]
    if is_admin(uid):
        return True, 0
    if user_rec.get("custom_rate_sec") is not None:
        rate_sec = int(user_rec["custom_rate_sec"])
    elif user_rec.get("is_pro") or user_rec.get("role") == "vip":
        rate_sec = 0
    else:
        rate_sec = int(db.get_config("rate_limit_sec", 15))

    if rate_sec <= 0:
        return True, 0

    now = time.time()
    delta = now - _rate[uid]
    if delta < rate_sec:
        return False, max(1, int(rate_sec - delta))
    _rate[uid] = now
    return True, 0


def _cleanup():
    now = time.time()
    for d in (DOWNLOADS_DIR, OUTPUT_DIR):
        for entry in glob.glob(os.path.join(d, "*")):
            try:
                if os.path.isfile(entry) and now - os.path.getmtime(entry) > 1800:
                    os.remove(entry)
                elif os.path.isdir(entry) and now - os.path.getmtime(entry) > 1800:
                    shutil.rmtree(entry, ignore_errors=True)
            except OSError:
                pass


# ═══════════════════════════════════════
#                  UI
# ═══════════════════════════════════════

WELCOME = (
    "🕌 <b>بوت استخراج التلاوات من تسجيلات الصلاة</b>\n"
    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
    "أرسل <b>تسجيل صلاة</b> أو <b>رابط يوتيوب</b>:\n\n"
    "📖 استخراج التلاوة بدون الفاتحة ← ملف واحد نظيف\n"
    "📂 كل تلاوة ركعة في ملف منفصل\n"
    "✂️ كل ركعة كاملة (فاتحة + سورة)\n"
    "🔇 تنظيف الصوت وموازنته فقط\n\n"
    "✨ <b>يعمل بالذكاء الصوتي والتعلم الآلي:</b>\n"
    "• يتعرف على الركعات تلقائياً دون تحديد عددها\n"
    "• يزيل الفاتحة والتكبيرات والركوع والسجود\n"
    "• ينقّي الصوت ويزيل التشويش ويوازن المستوى\n\n"
    "📎 MP3 · WAV · FLAC · M4A · OGG | 🔗 YouTube · SoundCloud\n"
    "⚙️ /settings — الإعدادات"
)

HELP = (
    "📖 <b>كيف يعمل البوت؟</b>\n"
    "━━━━━━━━━━━━━━\n\n"
    "1️⃣ أرسل تسجيل صلاة (ملف حتى 20 MB أو رابط يوتيوب لأي مدة)\n"
    "2️⃣ اختر الوضع المطلوب:\n"
    "   • 📖 <b>تلاوة مدمجة</b>: يحذف الفاتحة والتكبير والركوع والسجود ويدمج التلاوات.\n"
    "   • 📂 <b>تلاوات منفصلة</b>: ملف لكل ركعة (بدون الفاتحة).\n"
    "   • ✂️ <b>كل ركعة كاملة</b>: ملف لكل ركعة (فاتحة + سورة) بدون ركوع أو سجود.\n"
    "   • 🔇 <b>تنظيف الصوت</b>: إزالة الضجيج وموازنة الصوت فقط.\n"
    "3️⃣ استلم الملفات الجاهزة وقيّم النتيجة لتحسين النموذج تلقائياً!"
)


def kb_mode():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📖 تلاوة مدمجة (ملف واحد نظيف)", callback_data="m:merged")],
        [InlineKeyboardButton("📂 كل تلاوة ركعة في ملف منفصل", callback_data="m:separate")],
        [InlineKeyboardButton("✂️ كل ركعة كاملة (فاتحة + سورة)", callback_data="m:rakahs")],
        [InlineKeyboardButton("🔇 تنظيف الصوت فقط", callback_data="m:clean")],
        [InlineKeyboardButton("⚙️ إعدادات", callback_data="nav:settings")],
    ])


def kb_settings(s: dict):
    yn = lambda k, d=True: "✅" if s.get(k, d) else "❌"
    q = s.get("quality", "medium")
    ql = {"high": "🟢 عالية", "medium": "🟡 متوسطة", "low": "🔴 خفيفة"}.get(q, q)
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🔊 الجودة: {ql}", callback_data="nav:quality")],
        [InlineKeyboardButton(f"📖 حذف الفاتحة (في وضع التلاوة): {yn('remove_fatiha')}", callback_data="t:remove_fatiha")],
        [InlineKeyboardButton("🔄 إعادة ضبط", callback_data="act:reset")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="nav:modes")],
    ])


def kb_quality():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🟢 عالية 320k", callback_data="q:high")],
        [InlineKeyboardButton("🟡 متوسطة 192k", callback_data="q:medium")],
        [InlineKeyboardButton("🔴 خفيفة 128k", callback_data="q:low")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="nav:settings")],
    ])


def kb_feedback(job_id: str):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ ممتاز ودقيق", callback_data=f"fb:{job_id}:good"),
            InlineKeyboardButton("⚠️ لم يحذف الفاتحة", callback_data=f"fb:{job_id}:missed_fatiha"),
        ],
        [
            InlineKeyboardButton("⚠️ قص من السورة", callback_data=f"fb:{job_id}:clipped_surah"),
            InlineKeyboardButton("⚠️ بقي تكبير/ركوع", callback_data=f"fb:{job_id}:kept_takbeer"),
        ],
    ])


# ═══════════════════════════════════════
#               COMMANDS
# ═══════════════════════════════════════

async def cmd_start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    user_rec = _sync_user(u)
    ok, msg = _check_access(user_rec)
    if not ok:
        await u.message.reply_text(msg)
        return
    markup = (
        InlineKeyboardMarkup([
            [InlineKeyboardButton("🌐 لوحة الإدارة الموحدة", url=ADMIN_PANEL_URL)],
            [InlineKeyboardButton("📊 ملخص حالة البوت", callback_data="adm:home")],
        ])
        if is_admin(u.effective_user.id)
        else None
    )
    await u.message.reply_text(WELCOME, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True)


async def cmd_vip(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Redeem a unified NQ-PRO-... license key inside Telegram with brute-force throttling."""
    _sync_user(u)
    uid = u.effective_user.id
    key = " ".join(c.args).strip() if c.args else ""
    if not key:
        await u.message.reply_text(
            "💎 <b>تفعيل باقة نقاء برو VIP</b>\n\n"
            "أرسل الأمر متبوعاً برمز الترخيص الموحّد:\n"
            "<code>/vip NQ-PRO-XXXX-XXXX-XXXX</code>",
            parse_mode="HTML",
        )
        return
    now = time.time()
    recent_fails = [t for t in _vip_failures[uid] if now - t < 900]
    _vip_failures[uid] = recent_fails
    if len(recent_fails) >= 5:
        await u.message.reply_text("⏳ محاولات متكررة لإدخال رموز الترخيص؛ يرجى الانتظار 15 دقيقة.")
        return
    updated, err = db.redeem_license_key(key, uid)
    if not updated:
        _vip_failures[uid].append(now)
        await u.message.reply_text(f"❌ {html.escape(err)}")
        return
    _vip_failures.pop(uid, None)
    await u.message.reply_text(
        "✅ <b>تم تفعيل باقة نقاء برو VIP على حسابك بنجاح!</b>\n"
        "استمتع بجودة الاستوديو 320 kbps والذكاء الهجين والمعالجات المفتوحة.",
        parse_mode="HTML",
    )


async def cmd_help(u: Update, c: ContextTypes.DEFAULT_TYPE):
    _sync_user(u)
    await u.message.reply_text(HELP, parse_mode="HTML")


async def cmd_settings(u: Update, c: ContextTypes.DEFAULT_TYPE):
    user_rec = _sync_user(u)
    ok, msg = _check_access(user_rec)
    if not ok:
        await u.message.reply_text(msg)
        return
    s = user_settings.get(u.effective_user.id)
    await u.message.reply_text(
        "⚙️ <b>الإعدادات</b>\n━━━━━━━━━━━━",
        parse_mode="HTML",
        reply_markup=kb_settings(s),
    )


async def cmd_admin_route(u: Update, c: ContextTypes.DEFAULT_TYPE):
    _sync_user(u)
    await cmd_admin(u, c, active_jobs=_jobs)


# ═══════════════════════════════════════
#            CALLBACK ROUTER
# ═══════════════════════════════════════

async def on_cb(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    await q.answer()
    d = q.data
    uid = u.effective_user.id
    user_rec = _sync_user(u)

    if d.startswith("adm:"):
        await handle_admin_callback(q, c, active_jobs=_jobs)
        return

    ok, err_msg = _check_access(user_rec)
    if not ok:
        await q.edit_message_text(err_msg)
        return

    if d == "nav:modes":
        fp = c.user_data.get("pending_file")
        if not fp or not os.path.exists(fp):
            db_fp, db_title, db_src = db.get_user_pending(uid)
            if db_fp and os.path.exists(db_fp):
                fp = db_fp
                c.user_data["pending_file"] = db_fp
                c.user_data["pending_title"] = db_title
                c.user_data["pending_source"] = db_src
        if not fp or not os.path.exists(fp):
            await q.edit_message_text("⚠️ لا يوجد ملف حالي. أرسل ملفاً أو رابطاً جديداً.")
            return
        await q.edit_message_text(
            "⚙️ <b>اختر وضع المعالجة:</b>",
            parse_mode="HTML",
            reply_markup=kb_mode(),
        )
        return

    if d == "nav:settings":
        s = user_settings.get(uid)
        await q.edit_message_text(
            "⚙️ <b>الإعدادات</b>\n━━━━━━━━━━━━",
            parse_mode="HTML",
            reply_markup=kb_settings(s),
        )
        return

    if d == "nav:quality":
        await q.edit_message_text(
            "🔊 <b>اختر الجودة:</b>",
            parse_mode="HTML",
            reply_markup=kb_quality(),
        )
        return

    if d.startswith("m:"):
        chosen_mode = d[2:]
        if chosen_mode not in _ALLOWED_MODES:
            return
        fp = c.user_data.get("pending_file")
        title = c.user_data.get("pending_title", "")
        source_type = c.user_data.get("pending_source", "file")
        if not fp or not os.path.exists(fp):
            db_fp, db_title, db_src = db.get_user_pending(uid)
            if db_fp and os.path.exists(db_fp):
                fp, title, source_type = db_fp, db_title, db_src
                c.user_data["pending_file"] = fp
                c.user_data["pending_title"] = title
                c.user_data["pending_source"] = source_type
        if not fp or not os.path.exists(fp):
            await q.edit_message_text("⚠️ انتهت صلاحية الملف أو لم يعد موجوداً. أرسل ملفاً أو رابطاً جديداً.")
            return
        await _process(q, c, fp, chosen_mode, uid, title, source_type=source_type)
        return

    if d.startswith("fb:"):
        parts = d.split(":", 2)
        if len(parts) != 3:
            return
        _, job_id, fb_type = parts
        if fb_type not in _ALLOWED_FEEDBACK:
            return
        db_job = db.get_job(job_id)
        if db_job and str(db_job.get("user_id", "")) not in (str(uid), f"tg_{uid}") and not is_admin(uid):
            return
        learned = await asyncio.to_thread(ml_engine.learn_from_feedback, job_id, fb_type)
        if fb_type == "good":
            await q.edit_message_text(
                f"✅ شكراً لتقييمك! تم حفظ هذه التجربة لتعزيز دقة النموذج ({learned} سمة تدريبية).",
            )
        else:
            job_ctx = (c.user_data.get("last_jobs") or {}).get(job_id)
            can_retry = bool(job_ctx and os.path.exists(job_ctx["filepath"]))
            if not can_retry:
                db_fp, _, _ = db.get_user_pending(uid)
                can_retry = bool(db_fp and os.path.exists(db_fp) and db_job)
            kb = (
                InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        "🔄 إعادة المعالجة الآن بضبط مخصص",
                        callback_data=f"retry:{job_id}:{fb_type}",
                    )
                ]])
                if can_retry
                else None
            )
            await q.edit_message_text(
                f"🧠 تم تسجيل ملاحظتك وتحديث بيانات تدريب النموذج ({learned} سمة).\n"
                + ("يمكنك إعادة المعالجة فوراً بالضغط بالأسفل:" if can_retry else ""),
                reply_markup=kb,
            )
        return

    if d.startswith("retry:"):
        parts = d.split(":", 2)
        if len(parts) != 3:
            return
        _, job_id, sens = parts
        if sens not in _ALLOWED_FEEDBACK:
            return
        job_ctx = (c.user_data.get("last_jobs") or {}).get(job_id)
        if not job_ctx or not os.path.exists(job_ctx["filepath"]):
            db_fp, db_title, db_src = db.get_user_pending(uid)
            db_job = db.get_job(job_id)
            if (
                db_fp
                and os.path.exists(db_fp)
                and db_job
                and (str(db_job.get("user_id", "")) in (str(uid), f"tg_{uid}") or is_admin(uid))
            ):
                job_ctx = {
                    "filepath": db_fp,
                    "mode": db_job.get("mode", "merged"),
                    "title": db_job.get("title") or db_title,
                    "source_type": db_job.get("source_type") or db_src,
                }
        if not job_ctx or not os.path.exists(job_ctx["filepath"]):
            await q.edit_message_text("⚠️ الملف المؤقت انتهت صلاحيته. أرسل الملف أو الرابط من جديد.")
            return
        await _process(
            q, c, job_ctx["filepath"], job_ctx["mode"], uid,
            job_ctx["title"], source_type=job_ctx.get("source_type", "file"),
            sensitivity=sens,
        )
        return

    if d.startswith("t:"):
        k = d[2:]
        if k not in _ALLOWED_TOGGLES:
            return
        s = user_settings.get(uid)
        user_settings.set(uid, k, not s.get(k, True))
        s = user_settings.get(uid)
        await q.edit_message_text(
            "⚙️ <b>الإعدادات</b>\n━━━━━━━━━━━━",
            parse_mode="HTML",
            reply_markup=kb_settings(s),
        )
        return

    if d.startswith("q:"):
        chosen_q = d[2:]
        if chosen_q not in _ALLOWED_QUALITIES:
            return
        monetized = bool(db.get_config("monetization_enabled", False))
        is_pro = is_admin(uid) or bool(user_rec.get("is_pro")) or user_rec.get("role") == "vip"
        if chosen_q == "high" and monetized and not is_pro:
            await q.edit_message_text(
                "💎 <b>جودة الاستوديو 320 kbps مخصصة لمشتركي نقاء برو VIP.</b>\n"
                "يمكنك استخدام 192 kbps مجاناً، أو التفعيل عبر:\n"
                "<code>/vip NQ-PRO-XXXX-XXXX-XXXX</code>",
                parse_mode="HTML",
                reply_markup=kb_quality(),
            )
            return
        user_settings.set(uid, "quality", chosen_q)
        s = user_settings.get(uid)
        await q.edit_message_text(
            "⚙️ <b>الإعدادات</b>\n━━━━━━━━━━━━",
            parse_mode="HTML",
            reply_markup=kb_settings(s),
        )
        return

    if d == "act:reset":
        user_settings.reset(uid)
        s = user_settings.get(uid)
        await q.edit_message_text(
            "✅ <b>تمت إعادة الضبط</b>",
            parse_mode="HTML",
            reply_markup=kb_settings(s),
        )
        return


# ═══════════════════════════════════════
#           FILE / LINK HANDLERS
# ═══════════════════════════════════════

async def on_audio(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg = u.message
    user_rec = _sync_user(u)
    allowed, err_msg = _check_access(user_rec)
    if not allowed:
        await msg.reply_text(err_msg)
        return

    fid, fname, fsize = None, "", 0
    if msg.audio:
        fid = msg.audio.file_id
        fname = msg.audio.title or msg.audio.file_name or ""
        fsize = msg.audio.file_size or 0
    elif msg.voice:
        fid = msg.voice.file_id
        fname = "voice.ogg"
        fsize = msg.voice.file_size or 0
    elif msg.video:
        fid = msg.video.file_id
        fname = msg.video.file_name or "video.mp4"
        fsize = msg.video.file_size or 0
    elif msg.document:
        fname = msg.document.file_name or ""
        ext = os.path.splitext(fname)[1].lower()
        mime = (msg.document.mime_type or "").lower()
        if not (mime.startswith("audio/") or mime.startswith("video/") or ext in SUPPORTED_DOC_EXTS):
            await msg.reply_text("⚠️ يُرجى إرسال ملف صوتي/فيديو صالح (MP3, WAV, FLAC, M4A, OGG) أو رابط يوتيوب.")
            return
        fid = msg.document.file_id
        fsize = msg.document.file_size or 0

    if not fid:
        return

    if fsize and fsize > TELEGRAM_MAX_DOWNLOAD_MB * 1024 * 1024:
        sz_mb = fsize / 1048576.0
        await msg.reply_text(
            f"⚠️ حجم الملف ({sz_mb:.1f} MB) يتجاوز حد تليجرام لتنزيل البوتات ({TELEGRAM_MAX_DOWNLOAD_MB} MB).\n\n"
            "💡 أرسل <b>رابط يوتيوب</b> بدلاً من الملف، أو ضغط/تقسيم الملف الصوتي أولاً.",
            parse_mode="HTML",
        )
        return

    ok, wait = _ok_rate(user_rec)
    if not ok:
        await msg.reply_text(f"⏳ انتظر {wait} ثانية ثم حاول مجدداً.")
        return

    status = await msg.reply_text("📥 جاري التنزيل...")
    try:
        tg = await c.bot.get_file(fid)
        ext = os.path.splitext(fname)[1] if fname else ".mp3"
        if not ext:
            ext = ".mp3"
        path = os.path.join(DOWNLOADS_DIR, f"{uuid.uuid4().hex}{ext}")
        await tg.download_to_drive(path)
    except Exception as e:
        logger.error(f"Download: {e}")
        if "too big" in str(e).lower():
            await status.edit_text(
                f"❌ الملف أكبر من حد تليجرام ({TELEGRAM_MAX_DOWNLOAD_MB} MB). أرسل رابط يوتيوب أو ملفاً أصغر."
            )
        else:
            await status.edit_text("❌ فشل تنزيل الملف من تليجرام.")
        return

    title = os.path.splitext(fname)[0] if fname and fname != "voice.ogg" else ""
    c.user_data["pending_file"] = path
    c.user_data["pending_title"] = title
    c.user_data["pending_source"] = "file"
    db.set_user_pending(user_rec["user_id"], path, title, "file")
    sz = os.path.getsize(path) / 1048576.0

    title_line = f"📝 <b>العنوان:</b> {html.escape(title)}\n" if title else ""
    await status.edit_text(
        f"✅ <b>تم استلام الملف!</b>\n"
        f"📦 {sz:.1f} MB\n"
        f"{title_line}\n"
        f"⚙️ <b>اختر وضع المعالجة:</b>",
        parse_mode="HTML",
        reply_markup=kb_mode(),
    )


def _extract_url(text: str) -> str:
    if not text:
        return ""
    m = re.search(r'https?://[^\s<>"\']+', text.strip())
    if not m:
        return ""
    return m.group(0).rstrip(".,;!?)")


async def on_link(u: Update, c: ContextTypes.DEFAULT_TYPE):
    user_rec = _sync_user(u)
    if await handle_admin_text_input(u, c):
        return

    allowed, err_msg = _check_access(user_rec)
    if not allowed:
        await u.message.reply_text(err_msg)
        return

    url = _extract_url(u.message.text)
    if not url:
        await u.message.reply_text("📎 أرسل رابطاً صحيحاً (YouTube / SoundCloud) أو ملفاً صوتياً.")
        return

    if not db.get_config("allow_youtube", True) and not is_admin(u.effective_user.id):
        await u.message.reply_text("🚫 التنزيل من الروابط متوقف مؤقتاً من الإدارة. يمكنك إرسال الملف الصوتي مباشرة.")
        return

    ok, wait = _ok_rate(user_rec)
    if not ok:
        await u.message.reply_text(f"⏳ انتظر {wait} ثانية ثم حاول مجدداً.")
        return

    status = await u.message.reply_text("🔗 جاري التنزيل من الرابط...")
    try:
        result = await asyncio.to_thread(download_audio_from_url, url)
    except Exception as e:
        logger.error(f"Download error: {e}", exc_info=True)
        safe_msg = sanitize_public_error(e, "تعذر تنزيل الصوت من الرابط حالياً. تأكد من سلامة الرابط أو ارفع الملف مباشرة.")
        await status.edit_text(
            f"❌ <b>خطأ في التنزيل:</b>\n<code>{html.escape(safe_msg)}</code>",
            parse_mode="HTML",
        )
        return

    if not result:
        await status.edit_text(
            "❌ <b>فشل تنزيل الرابط</b>\n\n"
            "قد يكون الفيديو محمياً أو محظوراً على خوادم التحميل السحابية.\n\n"
            "💡 <b>الحل البديل:</b>\n"
            "1️⃣ حمّل الملف الصوتي على جهازك (MP3/M4A)\n"
            "2️⃣ أرسله مباشرة للبوت (حتى 20 MB)\n\n"
            "📎 يدعم: MP3 · WAV · FLAC · OGG · M4A",
            parse_mode="HTML",
        )
        return

    c.user_data["pending_file"] = result["path"]
    c.user_data["pending_title"] = result.get("title", "")
    c.user_data["pending_source"] = "youtube" if "youtu" in url.lower() else "url"
    db.set_user_pending(
        user_rec["user_id"],
        result["path"],
        c.user_data["pending_title"],
        c.user_data["pending_source"],
    )
    sz = os.path.getsize(result["path"]) / 1048576.0
    title = result.get("title", "")

    await status.edit_text(
        f"✅ <b>تم التنزيل!</b>\n"
        f"📦 {sz:.1f} MB\n"
        f"📝 <b>العنوان:</b> {html.escape(title)}\n\n"
        f"⚙️ <b>اختر وضع المعالجة:</b>",
        parse_mode="HTML",
        reply_markup=kb_mode(),
    )


# ═══════════════════════════════════════
#             PROCESSING
# ═══════════════════════════════════════

async def _process(query, ctx, filepath, mode, uid, title,
                   source_type: str = "file", sensitivity: str = "normal"):
    global _jobs

    labels = {
        "merged": "📖 تلاوة مدمجة",
        "separate": "📂 تلاوات منفصلة",
        "rakahs": "✂️ كل ركعة كاملة (فاتحة + سورة)",
        "clean": "🔇 تنظيف الصوت",
    }
    chat_id = query.message.chat_id
    settings = dict(user_settings.get(uid))
    cfg = db.get_all_config()
    u_rec = db.get_user(uid) or {}
    is_pro = is_admin(uid) or bool(u_rec.get("is_pro")) or u_rec.get("role") == "vip"
    monetized = bool(cfg.get("monetization_enabled", False))
    if monetized and not is_pro:
        if settings.get("quality") == "high":
            settings["quality"] = "medium"
        settings["allow_ai"] = False
    else:
        settings["allow_ai"] = bool(cfg.get("allow_ai", True))
    max_conc = int(cfg.get("bot_max_concurrent", cfg.get("max_concurrent", 3)))

    if _jobs >= max_conc:
        await query.edit_message_text(
            f"🔄 <b>الخادم مشغول!</b> ({_jobs} طلب قيد المعالجة). حاول بعد دقيقة.",
            parse_mode="HTML",
        )
        return

    fatiha_note = (
        "نعم" if (mode != "rakahs" and settings.get("remove_fatiha", True))
        else ("لا (مشمولة)" if mode == "rakahs" else "لا")
    )
    safe_title_html = html.escape(title or "-")
    retry_tag = " (إعادة بضبط مخصص)" if sensitivity != "normal" else ""

    try:
        await query.edit_message_text(
            f"⏳ <b>جاري المعالجة{retry_tag}...</b>\n━━━━━━━━━━━━\n"
            f"📌 {labels.get(mode, html.escape(mode))}\n"
            f"📝 {safe_title_html}\n"
            f"📖 حذف الفاتحة: {fatiha_note}\n\n"
            f"⏱️ <i>يتم تحليل الصوت بنموذج التعلم الآلي وتنقية المقاطع...</i>",
            parse_mode="HTML",
        )
    except Exception:
        pass

    job_id = uuid.uuid4().hex[:10]
    job_dir = os.path.join(OUTPUT_DIR, f"job_{job_id}")
    os.makedirs(job_dir, exist_ok=True)

    _jobs += 1
    t_start = time.time()
    processor = PrayerProcessor({**settings, "sensitivity": sensitivity})

    try:
        if mode == "merged":
            files = await asyncio.to_thread(
                processor.process_recitation_only, filepath, title, job_dir, True
            )
        elif mode == "separate":
            files = await asyncio.to_thread(
                processor.process_recitation_only, filepath, title, job_dir, False
            )
        elif mode == "rakahs":
            files = await asyncio.to_thread(
                processor.process_split_rakahs, filepath, title, job_dir
            )
        elif mode == "clean":
            files = await asyncio.to_thread(
                processor.process_clean, filepath, title, job_dir
            )
        else:
            files = await asyncio.to_thread(
                processor.process_recitation_only, filepath, title, job_dir, True
            )
    except Exception as e:
        proc_ms = int((time.time() - t_start) * 1000)
        logger.error(f"Processing error: {e}", exc_info=True)
        db.log_job(
            job_id=job_id, user_id=uid, mode=mode, title=title, source_type=source_type,
            processing_ms=proc_ms, status="error",
            error_msg=sanitize_public_error(e, "تعذرت معالجة هذا الملف الصوتي."),
        )
        try:
            logger.exception("Processing error for job %s", job_id)
            await query.edit_message_text(
                "❌ <b>تعذرت معالجة هذا الملف الصوتي.</b>\n"
                "تأكد من سلامة الملف أو جرّب جودة أخرى من /settings.",
                parse_mode="HTML",
            )
        except Exception:
            pass
        shutil.rmtree(job_dir, ignore_errors=True)
        return
    finally:
        _jobs = max(0, _jobs - 1)

    proc_ms = int((time.time() - t_start) * 1000)
    meta = processor.last_run_meta

    if not files:
        db.log_job(
            job_id=job_id, user_id=uid, mode=mode, title=title, source_type=source_type,
            duration_sec=meta.get("duration_sec", 0.0), rakahs_detected=meta.get("rakahs_detected", 0),
            engine_used=meta.get("engine_used", ""), processing_ms=proc_ms,
            status="error", error_msg="No output files produced",
        )
        await query.edit_message_text("❌ لم يتم إنتاج أي ملفات صالحة من هذا التسجيل.")
        shutil.rmtree(job_dir, ignore_errors=True)
        return

    db.log_job(
        job_id=job_id,
        user_id=uid,
        mode=mode,
        title=title,
        source_type=source_type,
        duration_sec=meta.get("duration_sec", 0.0),
        rakahs_detected=meta.get("rakahs_detected", 0),
        engine_used=meta.get("engine_used", ""),
        surahs=meta.get("surahs", []),
        processing_ms=proc_ms,
        status="success",
        features_snapshot=meta.get("features_snapshot", {}),
    )

    if meta.get("engine_used") == "hybrid_ai" and meta.get("features_snapshot"):
        await asyncio.to_thread(
            ml_engine.record_teacher_from_job,
            job_id,
            meta["features_snapshot"],
            meta.get("fatiha_ranges", []),
            meta.get("surah_ranges", []),
        )

    last_jobs = ctx.user_data.setdefault("last_jobs", {})
    last_jobs[job_id] = {
        "filepath": filepath,
        "mode": mode,
        "title": title,
        "source_type": source_type,
    }
    if len(last_jobs) > 5:
        oldest_key = next(iter(last_jobs))
        del last_jobs[oldest_key]

    try:
        await query.edit_message_text(
            f"📤 <b>جاري رفع {len(files)} ملف...</b>",
            parse_mode="HTML",
        )
    except Exception:
        pass

    sent_count = 0
    for fpath in files:
        fname = os.path.basename(fpath)
        stem = os.path.splitext(fname)[0]
        caption = f"🕌 {stem}"
        dur_sec = int(round(processor._get_duration_ms(fpath) / 1000.0))
        for attempt in range(3):
            try:
                with open(fpath, "rb") as f:
                    if attempt < 2:
                        await ctx.bot.send_audio(
                            chat_id=chat_id,
                            audio=InputFile(f, filename=fname),
                            title=stem,
                            performer="نقاء التلاوة",
                            duration=dur_sec if dur_sec > 0 else None,
                            caption=caption,
                            write_timeout=600,
                            read_timeout=600,
                        )
                    else:
                        await ctx.bot.send_document(
                            chat_id=chat_id,
                            document=InputFile(f, filename=fname),
                            caption=caption,
                            write_timeout=600,
                            read_timeout=600,
                        )
                sent_count += 1
                break
            except Exception as e:
                logger.error(f"Send attempt {attempt + 1} failed for {fname}: {e}")
                if attempt < 2:
                    await asyncio.sleep(2)

    shutil.rmtree(job_dir, ignore_errors=True)
    _cleanup()

    if sent_count > 0:
        surahs_txt = ""
        if meta.get("surahs"):
            surahs_txt = f"\n📖 السور: {html.escape('، '.join(meta['surahs']))}"
        rakahs_txt = f"\n🔢 الركعات: {meta['rakahs_detected']}" if meta.get("rakahs_detected") else ""

        await ctx.bot.send_message(
            chat_id=chat_id,
            text=(
                f"🎉 <b>اكتملت المعالجة!</b>\n━━━━━━━━━━━━\n"
                f"📌 {labels.get(mode, html.escape(mode))}\n"
                f"📁 تم إرسال {sent_count} من {len(files)} ملف{rakahs_txt}{surahs_txt}\n"
                f"📝 {safe_title_html}\n\n"
                f"💡 <i>قيّم جودة القص بالأسفل لتدريب النموذج وتحسينه تلقائياً:</i>"
            ),
            parse_mode="HTML",
            reply_markup=kb_feedback(job_id) if mode != "clean" else None,
        )
    else:
        await ctx.bot.send_message(
            chat_id=chat_id,
            text="❌ تعذر رفع الملفات الناتجة إلى تليجرام. حاول بجودة أقل من /settings.",
        )


def _ensure_local_ffmpeg():
    """Ensure ffmpeg/ffprobe are available on PATH when running locally."""
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    try:
        import static_ffmpeg
        static_ffmpeg.add_paths()
        logger.info("Loaded FFmpeg/FFprobe via static-ffmpeg.")
    except ImportError:
        logger.warning("FFmpeg not found on PATH; install FFmpeg or static-ffmpeg.")


# ═══════════════════════════════════════
#                 MAIN
# ═══════════════════════════════════════

def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if not TELEGRAM_BOT_TOKEN:
        logger.error("❌ Set TELEGRAM_BOT_TOKEN in .env")
        return

    _ensure_local_ffmpeg()

    groq_ready = bool(os.environ.get("GROQ_API_KEY", "").strip())
    ml_ver = ml_engine.version
    logger.info(
        f"Processing mode: {'Hybrid AI + ML + Acoustic' if groq_ready else f'ML v{ml_ver} + Acoustic'}"
    )
    logger.info("Configured static admin count: %d", len(ADMIN_IDS))

    app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .read_timeout(600)
        .write_timeout(600)
        .media_write_timeout(600)
        .connect_timeout(60)
        .pool_timeout(60)
        .concurrent_updates(True)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("settings", cmd_settings))
    app.add_handler(CommandHandler("vip", cmd_vip))
    app.add_handler(CommandHandler("admin", cmd_admin_route))
    app.add_handler(CallbackQueryHandler(on_cb))
    app.add_handler(
        MessageHandler(filters.AUDIO | filters.VOICE | filters.VIDEO | filters.Document.ALL, on_audio)
    )
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_link))

    logger.info("🕌 Local bot started! Starting long polling...")
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True, close_loop=False)


if __name__ == "__main__":
    main()
