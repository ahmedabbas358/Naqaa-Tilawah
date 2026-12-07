"""
Production Telegram Bot — Smart Prayer Audio Processing.

User flow:
  1. Send audio/video file or YouTube/SoundCloud link
  2. Choose:
     - 📖 تلاوة مدمجة (ملف واحد نظيف)
     - 📂 كل تلاوة ركعة في ملف منفصل
     - ✂️ كل ركعة كاملة (فاتحة + سورة)
     - 🔇 تنظيف الصوت فقط
  3. Receive processed MP3 file(s)
"""

import asyncio
from collections import defaultdict
import glob
import html
import http.server
import logging
import os
import re
import shutil
import socketserver
import threading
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

from config import (
    DOWNLOADS_DIR,
    OUTPUT_DIR,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_MAX_DOWNLOAD_MB,
)
from downloader import download_audio_from_url
from processor import PrayerProcessor
from user_settings import user_settings

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

MAX_CONCURRENT = 3
RATE_SEC = 15
_sem = asyncio.Semaphore(MAX_CONCURRENT)
_rate = defaultdict(float)
_jobs = 0

SUPPORTED_DOC_EXTS = {
    ".mp3", ".wav", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wma", ".webm", ".mp4", ".mkv", ".mov",
}


def _ok_rate(uid: int) -> tuple:
    now = time.time()
    delta = now - _rate[uid]
    if delta < RATE_SEC:
        return False, max(1, int(RATE_SEC - delta))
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
    "✨ <b>يعمل تلقائياً:</b>\n"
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
    "3️⃣ استلم الملفات الجاهزة!"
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
    q = s.get("quality", "high")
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


# ═══════════════════════════════════════
#               COMMANDS
# ═══════════════════════════════════════

async def cmd_start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    await u.message.reply_text(WELCOME, parse_mode="HTML")


async def cmd_help(u: Update, c: ContextTypes.DEFAULT_TYPE):
    await u.message.reply_text(HELP, parse_mode="HTML")


async def cmd_settings(u: Update, c: ContextTypes.DEFAULT_TYPE):
    s = user_settings.get(u.effective_user.id)
    await u.message.reply_text(
        "⚙️ <b>الإعدادات</b>\n━━━━━━━━━━━━",
        parse_mode="HTML",
        reply_markup=kb_settings(s),
    )


# ═══════════════════════════════════════
#            CALLBACK ROUTER
# ═══════════════════════════════════════

async def on_cb(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    await q.answer()
    d = q.data
    uid = u.effective_user.id

    if d == "nav:modes":
        fp = c.user_data.get("pending_file")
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
        fp = c.user_data.get("pending_file")
        title = c.user_data.get("pending_title", "")
        if not fp or not os.path.exists(fp):
            await q.edit_message_text("⚠️ انتهت صلاحية الملف أو لم يعد موجوداً. أرسل ملفاً أو رابطاً جديداً.")
            return
        await _process(q, c, fp, d[2:], uid, title)
        return

    if d.startswith("t:"):
        k = d[2:]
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
        user_settings.set(uid, "quality", d[2:])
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
    uid = u.effective_user.id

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

    ok, wait = _ok_rate(uid)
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
        err_str = str(e).lower()
        if "too big" in err_str:
            await status.edit_text(
                f"❌ الملف أكبر من حد تليجرام ({TELEGRAM_MAX_DOWNLOAD_MB} MB). أرسل رابط يوتيوب أو ملفاً أصغر."
            )
        else:
            await status.edit_text("❌ فشل تنزيل الملف من تليجرام.")
        return

    title = os.path.splitext(fname)[0] if fname and fname != "voice.ogg" else ""
    c.user_data["pending_file"] = path
    c.user_data["pending_title"] = title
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
    url = _extract_url(u.message.text)
    uid = u.effective_user.id
    if not url:
        await u.message.reply_text("📎 أرسل رابطاً صحيحاً (YouTube / SoundCloud) أو ملفاً صوتياً.")
        return

    ok, wait = _ok_rate(uid)
    if not ok:
        await u.message.reply_text(f"⏳ انتظر {wait} ثانية ثم حاول مجدداً.")
        return

    status = await u.message.reply_text("🔗 جاري التنزيل من الرابط...")
    try:
        result = await asyncio.to_thread(download_audio_from_url, url)
    except Exception as e:
        logger.error(f"Download error: {e}", exc_info=True)
        await status.edit_text(
            f"❌ <b>خطأ في التنزيل:</b>\n<code>{html.escape(str(e)[:250])}</code>",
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

async def _process(query, ctx, filepath, mode, uid, title):
    global _jobs

    labels = {
        "merged": "📖 تلاوة مدمجة",
        "separate": "📂 تلاوات منفصلة",
        "rakahs": "✂️ كل ركعة كاملة (فاتحة + سورة)",
        "clean": "🔇 تنظيف الصوت",
    }
    chat_id = query.message.chat_id
    settings = user_settings.get(uid)

    if _jobs >= MAX_CONCURRENT:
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

    try:
        await query.edit_message_text(
            f"⏳ <b>جاري المعالجة...</b>\n━━━━━━━━━━━━\n"
            f"📌 {labels.get(mode, html.escape(mode))}\n"
            f"📝 {safe_title_html}\n"
            f"📖 حذف الفاتحة: {fatiha_note}\n\n"
            f"⏱️ <i>يتم تحليل الصوت وتقطيع المقاطع وتنقيتها...</i>",
            parse_mode="HTML",
        )
    except Exception:
        pass

    job_dir = os.path.join(OUTPUT_DIR, f"job_{uuid.uuid4().hex[:8]}")
    os.makedirs(job_dir, exist_ok=True)

    _jobs += 1
    processor = PrayerProcessor(settings)

    try:
        async with _sem:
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
        logger.error(f"Processing error: {e}", exc_info=True)
        try:
            await query.edit_message_text(
                f"❌ <b>خطأ أثناء المعالجة:</b>\n<code>{html.escape(str(e)[:300])}</code>",
                parse_mode="HTML",
            )
        except Exception:
            pass
        shutil.rmtree(job_dir, ignore_errors=True)
        return
    finally:
        _jobs = max(0, _jobs - 1)

    if not files:
        await query.edit_message_text("❌ لم يتم إنتاج أي ملفات صالحة من هذا التسجيل.")
        shutil.rmtree(job_dir, ignore_errors=True)
        return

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
        for attempt in range(2):
            try:
                with open(fpath, "rb") as f:
                    if attempt == 0:
                        await ctx.bot.send_audio(
                            chat_id=chat_id,
                            audio=InputFile(f, filename=fname),
                            title=stem,
                            caption=caption,
                        )
                    else:
                        await ctx.bot.send_document(
                            chat_id=chat_id,
                            document=InputFile(f, filename=fname),
                            caption=caption,
                        )
                sent_count += 1
                break
            except Exception as e:
                logger.error(f"Send attempt {attempt + 1} failed for {fname}: {e}")

    shutil.rmtree(job_dir, ignore_errors=True)
    _cleanup()

    if sent_count > 0:
        await ctx.bot.send_message(
            chat_id=chat_id,
            text=(
                f"🎉 <b>اكتملت المعالجة!</b>\n━━━━━━━━━━━━\n"
                f"📌 {labels.get(mode, html.escape(mode))}\n"
                f"📁 تم إرسال {sent_count} من {len(files)} ملف\n"
                f"📝 {safe_title_html}"
            ),
            parse_mode="HTML",
        )
    else:
        await ctx.bot.send_message(
            chat_id=chat_id,
            text="❌ تعذر رفع الملفات الناتجة إلى تليجرام. حاول بجودة أقل من /settings.",
        )


def run_dummy_server():
    """Start a non-blocking HTTP healthcheck server for Railway."""
    port_str = os.environ.get("PORT", "8000")
    try:
        port = int(port_str)
    except ValueError:
        port = 8000

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-type", "text/plain")
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, format, *args):
            pass

    try:
        socketserver.TCPServer.allow_reuse_address = True
        with socketserver.TCPServer(("", port), Handler) as httpd:
            logger.info(f"Dummy web server started on port {port}")
            httpd.serve_forever()
    except Exception as e:
        logger.error(f"Failed to start dummy server: {e}")


# ═══════════════════════════════════════
#                 MAIN
# ═══════════════════════════════════════

def main():
    if not TELEGRAM_BOT_TOKEN:
        logger.error("❌ Set TELEGRAM_BOT_TOKEN in .env")
        return

    groq_ready = bool(os.environ.get("GROQ_API_KEY", "").strip())
    logger.info(f"Processing mode: {'Hybrid AI + Acoustic' if groq_ready else 'Pure Acoustic (no GROQ_API_KEY)'}")

    threading.Thread(target=run_dummy_server, daemon=True).start()

    app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .read_timeout(300)
        .write_timeout(300)
        .connect_timeout(60)
        .pool_timeout(60)
        .concurrent_updates(True)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("settings", cmd_settings))
    app.add_handler(CallbackQueryHandler(on_cb))
    app.add_handler(
        MessageHandler(filters.AUDIO | filters.VOICE | filters.VIDEO | filters.Document.ALL, on_audio)
    )
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_link))

    import requests
    try:
        requests.get(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/deleteWebhook?drop_pending_updates=True",
            timeout=10,
        )
        logger.info("Webhook deleted and pending updates dropped.")
    except Exception as e:
        logger.warning(f"Could not drop webhook: {e}")

    logger.info("Waiting 3s for old container shutdown...")
    time.sleep(3)

    logger.info("🕌 Bot started! Starting long polling...")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True, close_loop=False)


if __name__ == "__main__":
    main()
