"""
Production Telegram Bot — Smart Prayer Audio Processing.

User flow:
  1. Send audio file or YouTube link
  2. Choose: 📖 تلاوة مدمجة | 📂 كل ركعة منفصلة | 🔇 تنظيف
  3. Receive processed files

No need to know rakah count — automatic detection.
"""

import logging
import os
import uuid
import asyncio
import time
import glob
from collections import defaultdict

from telegram import Update, InputFile, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, filters, ContextTypes
)
from config import TELEGRAM_BOT_TOKEN, DOWNLOADS_DIR, OUTPUT_DIR
from downloader import download_audio_from_url
from processor import PrayerProcessor
from user_settings import user_settings

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

MAX_CONCURRENT = 3 # Reduced to prevent OOM
RATE_SEC = 20 # Increased wait time to prevent spam
_sem = asyncio.Semaphore(MAX_CONCURRENT)
_rate = defaultdict(float)
_jobs = 0

def _ok_rate(uid):
    now = time.time()
    d = now - _rate[uid]
    if d < RATE_SEC:
        return False, int(RATE_SEC - d)
    _rate[uid] = now
    return True, 0

def _cleanup():
    now = time.time()
    for d in (DOWNLOADS_DIR, OUTPUT_DIR):
        for f in glob.glob(os.path.join(d, "*")):
            try:
                if os.path.isfile(f) and now - os.path.getmtime(f) > 1800:
                    os.remove(f)
            except OSError:
                pass


# ═══════════════════════════════════════
#              UI
# ═══════════════════════════════════════

WELCOME = """
🕌 *بوت استخراج التلاوات من تسجيلات الصلاة*
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

أرسل *تسجيل صلاة* أو *رابط يوتيوب*:

📖 استخراج التلاوة بدون الفاتحة ← ملف واحد نظيف
📂 كل ركعة في ملف منفصل
🔇 تنظيف الصوت فقط

✨ *ذكي تلقائياً:*
• لا تحتاج تحدد عدد الركعات
• يتعرف على الفاتحة والتكبيرات تلقائياً
• يحذف السكتات والتكبيرات
• يدمج التلاوات في ملف واحد نظيف

📎 MP3 · WAV · FLAC | 🔗 YouTube · SoundCloud
⚙️ /settings — الإعدادات
"""

HELP = """
📖 *كيف يعمل البوت؟*
━━━━━━━━━━━━━━

1️⃣ أرسل تسجيل صلاة (ملف أو رابط)
2️⃣ اختر الوضع المطلوب
3️⃣ البوت يتعرف تلقائياً على:
   • 📗 الفاتحة ← يحذفها
   • 📖 السورة ← يحفظها
   • 🔔 التكبيرات ← يحذفها
   • 🔇 السجود والركوع ← يحذفهم
4️⃣ النتيجة: تلاوة نظيفة بدون أي شيء آخر!
"""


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
        [InlineKeyboardButton(f"📖 حذف الفاتحة: {yn('remove_fatiha')}", callback_data="t:remove_fatiha")],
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
#           COMMANDS
# ═══════════════════════════════════════

async def cmd_start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    await u.message.reply_text(WELCOME, parse_mode="Markdown")

async def cmd_help(u: Update, c: ContextTypes.DEFAULT_TYPE):
    await u.message.reply_text(HELP, parse_mode="Markdown")

async def cmd_settings(u: Update, c: ContextTypes.DEFAULT_TYPE):
    s = user_settings.get(u.effective_user.id)
    await u.message.reply_text("⚙️ *الإعدادات*\n━━━━━━━━━━━━",
                                parse_mode="Markdown", reply_markup=kb_settings(s))


# ═══════════════════════════════════════
#        CALLBACK ROUTER
# ═══════════════════════════════════════

async def on_cb(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    await q.answer()
    d = q.data
    uid = u.effective_user.id

    if d == "nav:modes":
        await q.edit_message_text("⚙️ *اختر وضع المعالجة:*",
                                   parse_mode="Markdown", reply_markup=kb_mode())
        return

    if d == "nav:settings":
        s = user_settings.get(uid)
        await q.edit_message_text("⚙️ *الإعدادات*\n━━━━━━━━━━━━",
                                   parse_mode="Markdown", reply_markup=kb_settings(s))
        return

    if d == "nav:quality":
        await q.edit_message_text("🔊 *اختر الجودة:*",
                                   parse_mode="Markdown", reply_markup=kb_quality())
        return

    if d.startswith("m:"):
        fp = c.user_data.get("pending_file")
        title = c.user_data.get("pending_title", "")
        if not fp or not os.path.exists(fp):
            await q.edit_message_text("⚠️ لا يوجد ملف. أرسل ملفاً جديداً.")
            return
        await _process(q, c, fp, d[2:], uid, title)
        return

    if d.startswith("t:"):
        k = d[2:]
        s = user_settings.get(uid)
        user_settings.set(uid, k, not s.get(k, True))
        s = user_settings.get(uid)
        await q.edit_message_text("⚙️ *الإعدادات*\n━━━━━━━━━━━━",
                                   parse_mode="Markdown", reply_markup=kb_settings(s))
        return

    if d.startswith("q:"):
        user_settings.set(uid, "quality", d[2:])
        s = user_settings.get(uid)
        await q.edit_message_text("⚙️ *الإعدادات*\n━━━━━━━━━━━━",
                                   parse_mode="Markdown", reply_markup=kb_settings(s))
        return

    if d == "act:reset":
        user_settings.reset(uid)
        s = user_settings.get(uid)
        await q.edit_message_text("✅ *تمت إعادة الضبط*",
                                   parse_mode="Markdown", reply_markup=kb_settings(s))
        return


# ═══════════════════════════════════════
#        FILE / LINK HANDLERS
# ═══════════════════════════════════════

async def on_audio(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg = u.message
    uid = u.effective_user.id
    ok, wait = _ok_rate(uid)
    if not ok:
        await msg.reply_text(f"⏳ انتظر {wait} ثانية.")
        return

    fid, fname = None, ""
    if msg.audio:
        fid = msg.audio.file_id
        fname = msg.audio.title or msg.audio.file_name or ""
    elif msg.voice:
        fid = msg.voice.file_id
    elif msg.document:
        fid = msg.document.file_id
        fname = msg.document.file_name or ""
        
    if not fid:
        return

    status = await msg.reply_text("📥 جاري التنزيل...")
    try:
        tg = await c.bot.get_file(fid)
        ext = os.path.splitext(fname)[1] if fname else ".mp3"
        if not ext: ext = ".mp3"
        path = os.path.join(DOWNLOADS_DIR, f"{uuid.uuid4().hex}{ext}")
        await tg.download_to_drive(path)
    except Exception as e:
        logger.error(f"Download: {e}")
        await status.edit_text("❌ فشل التنزيل.")
        return

    title = os.path.splitext(fname)[0] if fname else ""
    c.user_data["pending_file"] = path
    c.user_data["pending_title"] = title
    sz = os.path.getsize(path) / 1048576

    await status.edit_text(
        f"✅ *تم استلام الملف!*\n"
        f"📦 {sz:.1f} MB\n"
        + (f"📝 *العنوان:* {title}\n" if title else "") +
        f"\n⚙️ *اختر وضع المعالجة:*",
        parse_mode="Markdown", reply_markup=kb_mode()
    )


async def on_link(u: Update, c: ContextTypes.DEFAULT_TYPE):
    url = u.message.text.strip()
    uid = u.effective_user.id
    if not url.startswith("http"):
        await u.message.reply_text("📎 أرسل رابطاً أو ملفاً صوتياً.")
        return
    ok, wait = _ok_rate(uid)
    if not ok:
        await u.message.reply_text(f"⏳ انتظر {wait} ثانية.")
        return

    status = await u.message.reply_text("🔗 جاري التنزيل من الرابط...")
    try:
        result = await asyncio.to_thread(download_audio_from_url, url)
    except Exception as e:
        logger.error(f"Download error: {e}", exc_info=True)
        await status.edit_text(f"❌ *خطأ في التنزيل:*\n`{str(e)[:200]}`", parse_mode="Markdown")
        return
    if not result:
        await status.edit_text(
            "❌ *فشل تنزيل الرابط*\n\n"
            "جميع طرق التنزيل فشلت.\n\n"
            "💡 *الحل البديل:*\n"
            "1️⃣ حمّل الملف الصوتي على جهازك\n"
            "2️⃣ أرسله مباشرة كملف للبوت\n\n"
            "📎 يدعم: MP3 · WAV · FLAC · OGG · M4A",
            parse_mode="Markdown"
        )
        return

    c.user_data["pending_file"] = result["path"]
    c.user_data["pending_title"] = result.get("title", "")
    sz = os.path.getsize(result["path"]) / 1048576
    title = result.get("title", "")

    await status.edit_text(
        f"✅ *تم التنزيل!*\n📦 {sz:.1f} MB\n📝 *العنوان:* {title}\n\n"
        f"⚙️ *اختر وضع المعالجة:*",
        parse_mode="Markdown", reply_markup=kb_mode()
    )


# ═══════════════════════════════════════
#           PROCESSING
# ═══════════════════════════════════════

async def _process(query, ctx, filepath, mode, uid, title):
    global _jobs

    labels = {
        "merged": "📖 تلاوة مدمجة",
        "separate": "📂 تلاوات منفصلة",
        "rakahs": "✂️ ركعات كاملة",
        "clean": "🔇 تنظيف",
    }
    chat_id = query.message.chat_id
    settings = user_settings.get(uid)

    if _jobs >= MAX_CONCURRENT:
        await query.edit_message_text(
            f"🔄 *الخادم مشغول!* ({_jobs} طلب). حاول بعد دقيقة.",
            parse_mode="Markdown")
        return

    await query.edit_message_text(
        f"⏳ *جاري المعالجة...*\n━━━━━━━━━━━━\n"
        f"📌 {labels.get(mode, mode)}\n"
        f"📝 {title or '-'}\n"
        f"📖 حذف الفاتحة: {'نعم' if settings.get('remove_fatiha', True) else 'لا'}\n\n"
        f"⏱️ _يتم تحليل الصوت وتصنيف المقاطع..._",
        parse_mode="Markdown"
    )

    _jobs += 1
    processor = PrayerProcessor(settings)

    try:
        async with _sem:
            if mode == "merged":
                files = await asyncio.to_thread(
                    processor.process_recitation_only, filepath, title, OUTPUT_DIR, True
                )
            elif mode == "separate":
                files = await asyncio.to_thread(
                    processor.process_recitation_only, filepath, title, OUTPUT_DIR, False
                )
            elif mode == "rakahs":
                files = await asyncio.to_thread(
                    processor.process_split_rakahs, filepath, title, OUTPUT_DIR
                )
            elif mode == "clean":
                files = await asyncio.to_thread(
                    processor.process_clean, filepath, title, OUTPUT_DIR
                )
            else:
                files = await asyncio.to_thread(
                    processor.process_recitation_only, filepath, title, OUTPUT_DIR, True
                )
    except Exception as e:
        _jobs -= 1
        logger.error(f"Error: {e}", exc_info=True)
        await query.edit_message_text(
            f"❌ *خطأ:*\n`{str(e)[:300]}`", parse_mode="Markdown")
        return

    _jobs -= 1

    if not files:
        await query.edit_message_text("❌ لم يتم إنتاج ملفات.")
        return

    await query.edit_message_text(
        f"📤 *جاري رفع {len(files)} ملف...*", parse_mode="Markdown")

    for fpath in files:
        fname = os.path.basename(fpath)
        caption = f"🕌 {os.path.splitext(fname)[0]}"
        for attempt in range(2):
            try:
                with open(fpath, 'rb') as f:
                    if attempt == 0:
                        await ctx.bot.send_audio(
                            chat_id=chat_id,
                            audio=InputFile(f, filename=fname),
                            title=os.path.splitext(fname)[0],
                            caption=caption)
                    else:
                        await ctx.bot.send_document(
                            chat_id=chat_id,
                            document=InputFile(f, filename=fname),
                            caption=caption)
                break
            except Exception as e:
                logger.error(f"Send {attempt+1}: {e}")

    await ctx.bot.send_message(
        chat_id=chat_id,
        text=(f"🎉 *اكتملت المعالجة!*\n━━━━━━━━━━━━\n"
              f"📌 {labels.get(mode)}\n📁 {len(files)} ملف\n📝 {title or '-'}"),
        parse_mode="Markdown")
    _cleanup()


import http.server
import socketserver
import threading

def run_dummy_server():
    """Start a blocking dummy web server to keep Railway happy in a separate thread."""
    port_str = os.environ.get("PORT", "8000")
    try:
        port = int(port_str)
    except ValueError:
        port = 8000

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-type', 'text/plain')
            self.end_headers()
            self.wfile.write(b"OK")

    try:
        socketserver.TCPServer.allow_reuse_address = True
        with socketserver.TCPServer(("", port), Handler) as httpd:
            logger.info(f"Dummy web server started on port {port}")
            httpd.serve_forever()
    except Exception as e:
        logger.error(f"Failed to start dummy server: {e}")
# ═══════════════════════════════════════
#              MAIN
# ═══════════════════════════════════════

def main():
    if not TELEGRAM_BOT_TOKEN:
        logger.error("❌ Set TELEGRAM_BOT_TOKEN in .env")
        return
    app = (Application.builder().token(TELEGRAM_BOT_TOKEN)
           .read_timeout(300).write_timeout(300)
           .connect_timeout(60).pool_timeout(60)
           .concurrent_updates(True).build())

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("settings", cmd_settings))
    app.add_handler(CallbackQueryHandler(on_cb))
    app.add_handler(MessageHandler(filters.AUDIO | filters.VOICE | filters.Document.ALL, on_audio))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_link))

    logger.info("🕌 Bot started!")
    
    # Critical fix for Railway: Force cleanup of any existing webhooks or pending updates
    # before starting long polling. This prevents the Conflict error.
    import requests
    try:
        requests.get(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/deleteWebhook?drop_pending_updates=True", timeout=10)
        logger.info("Webhook deleted and pending updates dropped.")
    except Exception as e:
        logger.warning(f"Could not drop webhook: {e}")
    
    # Wait 5 seconds for old Railway container to fully shut down before we start polling.
    # This eliminates the "Conflict: terminated by other getUpdates request" error.
    import time as _time
    logger.info("Waiting 5s for old container to shut down...")
    _time.sleep(5)
        
    # Start the dummy web server as a background thread
    threading.Thread(target=run_dummy_server, daemon=True).start()

    # Start long polling
    logger.info("Starting long polling...")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True, close_loop=False)

if __name__ == "__main__":
    main()
