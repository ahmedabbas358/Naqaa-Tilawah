"""
Unified Admin Portal Bridge for Telegram (eliminates duplicate control panels).

All user management, Pro licenses, feature toggles, broadcasts, analytics, and ML
training are managed exclusively through the single Web Control Plane:
    https://naqaa-tilawah.vercel.app/

In Telegram, `/admin` remains completely silent for non-admins and presents verified
admins with a read-only live status summary + direct link to the Web Admin Console
plus a local bot-host disk cleanup shortcut when hosted outside Vercel.
"""

import glob
import html
import logging
import os
import shutil

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from config import ADMIN_IDS, ADMIN_PANEL_URL, DOWNLOADS_DIR, OUTPUT_DIR
from database import db
from ml_benchmark import run_ml_benchmark  # noqa: F401 - re-exported for test suite
from ml_engine import ml_engine

logger = logging.getLogger(__name__)


def is_admin(user_id: int) -> bool:
    return db.is_admin_user(user_id)


def is_primary_owner(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def _portal_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🌐 فتح لوحة الإدارة الموحدة", url=ADMIN_PANEL_URL)],
        [
            InlineKeyboardButton("🧹 تنظيف ملفات البوت المؤقتة", callback_data="adm:cleanup"),
            InlineKeyboardButton("🔄 تحديث", callback_data="adm:home"),
        ],
    ])


def _render_portal_text(active_jobs: int = 0) -> str:
    stats = db.get_dashboard_stats()
    cfg = db.get_all_config()
    ml = ml_engine.get_summary()
    app_state = "🛠️ صيانة عامة" if cfg.get("maintenance_mode") else "🟢 يعمل"
    bot_state = "🟢 نشط" if cfg.get("bot_enabled", True) else "⏸️ متوقف"
    monetize_state = "💎 مفعّل (Freemium)" if cfg.get("monetization_enabled") else "🆓 مفتوح"
    sync_mode = "PostgreSQL السحابي الموحد" if db.is_postgres else "SQLite + مزامنة الويب"

    return (
        "🌐 <b>بوابة الإدارة الموحدة — نقاء التلاوة</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "تُدار المنصة بالكامل (التطبيق وبوت تيليجرام، المستخدمون، التراخيص، "
        "الإذاعة، والتعلم الآلي) من لوحة تحكم واحدة فقط:\n"
        f"🔗 <code>{html.escape(ADMIN_PANEL_URL)}</code>\n\n"
        f"• حالة المنصة: {app_state} | البوت: {bot_state}\n"
        f"• وضع الباقات: {monetize_state}\n"
        f"• ربط البيانات: <b>{sync_mode}</b>\n"
        f"• نموذج ML: <code>v{ml['version']}</code> | الجارية بالبوت: <b>{active_jobs}</b>\n"
        f"• الإجمالي: <b>{stats['users_total']}</b> مستخدم (VIP: {stats['users_vip']}) | "
        f"<b>{stats['jobs_total']}</b> معالجة ({stats['total_audio_min']} د)"
    )


def _cleanup_local_bot_temp() -> int:
    removed = 0
    for d in (DOWNLOADS_DIR, OUTPUT_DIR):
        for entry in glob.glob(os.path.join(d, "*")):
            try:
                if os.path.isfile(entry):
                    os.remove(entry)
                    removed += 1
                elif os.path.isdir(entry):
                    shutil.rmtree(entry, ignore_errors=True)
                    removed += 1
            except OSError:
                pass
    return removed


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE, active_jobs: int = 0):
    """Show the single-portal link to verified admins in private chat only; silent otherwise."""
    uid = update.effective_user.id if update.effective_user else 0
    chat = update.effective_chat
    chat_type = getattr(chat, "type", None) if chat is not None else None
    if isinstance(chat_type, str) and chat_type not in ("private", ""):
        return
    if not is_admin(uid):
        return
    await update.message.reply_text(
        _render_portal_text(active_jobs),
        parse_mode="HTML",
        reply_markup=_portal_markup(),
        disable_web_page_preview=True,
    )


async def handle_admin_callback(query, context: ContextTypes.DEFAULT_TYPE, active_jobs: int = 0):
    """Handle portal refresh or local bot temp cleanup in private chat; silent otherwise."""
    uid = query.from_user.id if query.from_user else 0
    msg_chat = getattr(getattr(query, "message", None), "chat", None)
    chat_type = getattr(msg_chat, "type", None) if msg_chat is not None else None
    if isinstance(chat_type, str) and chat_type not in ("private", ""):
        return
    if not is_admin(uid):
        return

    data = query.data or ""
    if data == "adm:close":
        await query.delete_message()
        return

    if data == "adm:cleanup":
        removed = _cleanup_local_bot_temp()
        await query.edit_message_text(
            f"🧹 تم تنظيف <b>{removed}</b> عنصر مؤقت من مضيف البوت.\n\n" + _render_portal_text(active_jobs),
            parse_mode="HTML",
            reply_markup=_portal_markup(),
            disable_web_page_preview=True,
        )
        return

    await query.edit_message_text(
        _render_portal_text(active_jobs),
        parse_mode="HTML",
        reply_markup=_portal_markup(),
        disable_web_page_preview=True,
    )


async def handle_admin_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """No duplicate text-based admin prompts inside Telegram."""
    return False
