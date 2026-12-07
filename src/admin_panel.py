"""
Internal Telegram Admin Control Panel (restricted strictly to ADMIN_IDS).

Provides full control over:
  - System stats, queue status, disk usage, FFmpeg / Groq / ML health
  - User management (search, list/filter, ban/unban, VIP role, edit settings, custom rate limit, DM)
  - ML Center (metrics, retrain from stored experiences, live benchmark suite, dataset export, reset)
  - Live bot config (maintenance mode, ML enable/weight, YouTube toggle, rate limit, concurrency, GROQ_API_KEY)
  - Job & feedback logs, cleanup, and broadcast announcements
"""

from array import array
from datetime import datetime
import glob
import html
import json
import logging
import math
import os
import random
import shutil
import sys
import tempfile
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputFile, Update
from telegram.ext import ContextTypes

from config import ADMIN_IDS, DOWNLOADS_DIR, OUTPUT_DIR
from database import db
from ml_engine import ml_engine
from processor import HOP_MS, SAMPLE_RATE, PrayerProcessor, compute_frame_db_from_pcm_chunks, frames_to_islands

logger = logging.getLogger(__name__)


def is_admin(user_id: int) -> bool:
    return db.is_admin_user(user_id)


def is_primary_owner(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def _dir_size_mb(path: str) -> float:
    total = 0
    for root, _, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total / 1048576.0


def _fmt_ts(ts: float) -> str:
    if not ts:
        return "-"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _tone_pcm(dur_ms: int, dbfs: float, noise_dbfs: float = -90.0) -> bytes:
    n = int(SAMPLE_RATE * dur_ms / 1000)
    amp = 32767.0 * (10.0 ** (dbfs / 20.0))
    noise_amp = 32767.0 * (10.0 ** (noise_dbfs / 20.0)) if noise_dbfs > -85.0 else 0.0
    rng = random.Random(77)
    arr = array("h")
    step = 2.0 * math.pi * 280.0 / SAMPLE_RATE
    for i in range(n):
        v = amp * math.sin(step * i) + (rng.uniform(-noise_amp, noise_amp) * 1.4 if noise_amp else 0.0)
        arr.append(max(-32767, min(32767, int(v))))
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def _silence_pcm(dur_ms: int, noise_dbfs: float = -90.0) -> bytes:
    n = int(SAMPLE_RATE * dur_ms / 1000)
    noise_amp = 32767.0 * (10.0 ** (noise_dbfs / 20.0)) if noise_dbfs > -85.0 else 0.0
    rng = random.Random(99)
    arr = array("h")
    for _ in range(n):
        v = int(rng.uniform(-noise_amp, noise_amp) * 1.4) if noise_amp else 0
        arr.append(max(-32767, min(32767, v)))
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def run_ml_benchmark() -> list:
    """Run live multi-scenario acoustic+ML verification tests and return result lines."""
    scenarios = [
        ("صلاة نظيفة (ركعتان + الحروف المقطعة)", -90.0, -12.0),
        ("مسجد بضجيج مكيف (-22 dB)", -22.0, -10.0),
    ]
    results = []
    proc = PrayerProcessor({"remove_fatiha": True})

    for label, noise_db, voice_db in scenarios:
        parts = [
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(500, noise_db),
            # Rakah 1: 20s Fatiha + 1.4s pause + 1.2s Muqatta'at + 1.7s pause + 28s Surah
            _tone_pcm(20000, voice_db, noise_db), _silence_pcm(1400, noise_db),
            _tone_pcm(1200, voice_db, noise_db), _silence_pcm(1700, noise_db),
            _tone_pcm(28000, voice_db, noise_db),
            # Ruku + Sujud
            _silence_pcm(400, noise_db), _tone_pcm(1000, voice_db, noise_db), _silence_pcm(5000, noise_db),
            _tone_pcm(2600, voice_db, noise_db), _silence_pcm(2000, noise_db),
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(5000, noise_db),
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(2000, noise_db),
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(5000, noise_db),
            _tone_pcm(1000, voice_db, noise_db), _silence_pcm(500, noise_db),
            # Rakah 2: 19s Fatiha + 1.4s pause + 26s Surah
            _tone_pcm(19000, voice_db, noise_db), _silence_pcm(1400, noise_db),
            _tone_pcm(26000, voice_db, noise_db),
            # Ending Ruku
            _silence_pcm(400, noise_db), _tone_pcm(1000, voice_db, noise_db), _silence_pcm(6000, noise_db),
        ]
        pcm = b"".join(parts)
        total_ms = int(len(pcm) / 2 / SAMPLE_RATE * 1000)
        chunks = [pcm[i:i + 16384] for i in range(0, len(pcm), 16384)]
        fdb = compute_frame_db_from_pcm_chunks(chunks, SAMPLE_RATE, 40, HOP_MS)
        isl = frames_to_islands(fdb, HOP_MS, total_ms)
        fatiha, surah, full = proc._run_acoustic_pipeline(fdb, isl, total_ms)
        ok = (
            len(full) == 2
            and len(fatiha) == 2
            and len(surah) == 2
            and 20500 <= surah[0][0] <= 23200
        )
        results.append({
            "name": label,
            "ok": ok,
            "rakahs": len(full),
            "surah_dur": [round((e - s) / 1000.0, 1) for s, e in surah],
        })
    return results


# ═══════════════════════════════════════
#             KEYBOARDS & VIEWS
# ═══════════════════════════════════════

def kb_admin_home():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📊 الإحصائيات والنظام", callback_data="adm:stats"),
            InlineKeyboardButton("👥 إدارة المستخدمين", callback_data="adm:users:0:all"),
        ],
        [
            InlineKeyboardButton("🧠 التعلم الآلي والتجارب", callback_data="adm:ml"),
            InlineKeyboardButton("⚙️ إعدادات البوت الحية", callback_data="adm:cfg"),
        ],
        [
            InlineKeyboardButton("📜 سجل العمليات والأخطاء", callback_data="adm:logs:all"),
            InlineKeyboardButton("📢 إذاعة جماعية", callback_data="adm:broadcast"),
        ],
        [
            InlineKeyboardButton("🧹 تنظيف الملفات المؤقتة", callback_data="adm:cleanup"),
            InlineKeyboardButton("🔙 إغلاق", callback_data="adm:close"),
        ],
    ])


def _render_home_text(active_jobs: int) -> str:
    stats = db.get_dashboard_stats()
    cfg = db.get_all_config()
    ml = ml_engine.get_summary()
    maint = "🛠️ مفعّل" if cfg.get("maintenance_mode") else "🟢 طبيعي"
    ml_st = "🧠 نشط" if cfg.get("ml_enabled") else "⏸️ معطّل"
    groq_st = "✅ متصل" if os.environ.get("GROQ_API_KEY", "").strip() else "⚪ غير مضاف (الوضع الصوتي+ML)"

    return (
        "🛡️ <b>لوحة التحكم الإدارية الداخلية</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"• وضع التشغيل: {maint} | العمليات الجارية: <b>{active_jobs}</b>\n"
        f"• نموذج التعلم الآلي: {ml_st} (<code>v{ml['version']}</code>)\n"
        f"• Groq AI: {groq_st}\n"
        f"• المستخدمون: <b>{stats['users_total']}</b> (نشط 24س: {stats['users_24h']} | VIP: {stats['users_vip']} | محظور: {stats['users_banned']})\n"
        f"• العمليات: <b>{stats['jobs_total']}</b> (ناجح: {stats['jobs_success']} | أخطاء: {stats['jobs_error']})\n"
        f"• إجمالي الصوت المعالج: <b>{stats['total_audio_min']} دقيقة</b>"
    )


def _render_user_card(u: dict) -> tuple:
    uid = u["user_id"]
    uname = f"@{html.escape(u['username'])}" if u.get("username") else "-"
    name = html.escape(" ".join(x for x in (u.get("first_name", ""), u.get("last_name", "")) if x) or "مستخدم")
    role_lbl = {"admin": "👑 أدمن", "vip": "⭐ VIP", "user": "👤 عادي"}.get(u.get("role", "user"), "👤 عادي")
    ban_lbl = "🚫 محظور" if u.get("is_banned") else "✅ نشط"
    s = u.get("settings", {})
    rate = f"{u['custom_rate_sec']}ث" if u.get("custom_rate_sec") is not None else "افتراضي"
    aud_min = round(float(u.get("total_audio_sec", 0.0)) / 60.0, 1)

    text = (
        f"👤 <b>بطاقة المستخدم</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• المعرف: <code>{uid}</code>\n"
        f"• الاسم: {name} ({uname})\n"
        f"• الرتبة: {role_lbl} | الحالة: {ban_lbl}\n"
        f"• العمليات: <b>{u.get('jobs_count', 0)}</b> | المدة: <b>{aud_min} د</b>\n"
        f"• مهلة الانتظار: <b>{rate}</b>\n"
        f"• الجودة: <b>{s.get('quality', 'high')}</b> | حذف الفاتحة: <b>{'✅' if s.get('remove_fatiha', True) else '❌'}</b>\n"
        f"• آخر ظهور: {_fmt_ts(u.get('last_seen', 0))}"
    )

    is_adm = uid in ADMIN_IDS
    next_q = {"high": "medium", "medium": "low", "low": "high"}.get(s.get("quality", "high"), "high")
    rows = []
    if not is_adm:
        ban_btn = (
            InlineKeyboardButton("✅ فك الحظر", callback_data=f"adm:u_ban:{uid}:0")
            if u.get("is_banned")
            else InlineKeyboardButton("🚫 حظر", callback_data=f"adm:u_ban:{uid}:1")
        )
        role_btn = (
            InlineKeyboardButton("👤 إزالة VIP", callback_data=f"adm:u_role:{uid}:user")
            if u.get("role") == "vip"
            else InlineKeyboardButton("⭐ ترقية VIP", callback_data=f"adm:u_role:{uid}:vip")
        )
        rows.append([ban_btn, role_btn])
        admin_btn = (
            InlineKeyboardButton("⬇️ إزالة من الأدمن", callback_data=f"adm:u_role:{uid}:user")
            if u.get("role") == "admin"
            else InlineKeyboardButton("👑 تعيين كأدمن", callback_data=f"adm:u_role:{uid}:admin")
        )
        rows.append([admin_btn])

    rows.append([
        InlineKeyboardButton(f"🔊 الجودة ({s.get('quality','high')}→{next_q})", callback_data=f"adm:u_qual:{uid}:{next_q}"),
        InlineKeyboardButton(f"📖 الفاتحة: {'✅' if s.get('remove_fatiha', True) else '❌'}", callback_data=f"adm:u_fat:{uid}"),
    ])
    rows.append([
        InlineKeyboardButton("⏱️ تعديل المهلة", callback_data=f"adm:u_rate_menu:{uid}"),
        InlineKeyboardButton("🔄 ضبط إعداداته", callback_data=f"adm:u_reset:{uid}"),
    ])
    rows.append([
        InlineKeyboardButton("📜 عملياته", callback_data=f"adm:u_jobs:{uid}"),
        InlineKeyboardButton("💬 إرسال رسالة له", callback_data=f"adm:u_dm:{uid}"),
    ])
    rows.append([InlineKeyboardButton("🔙 قائمة المستخدمين", callback_data="adm:users:0:all")])
    return text, InlineKeyboardMarkup(rows)


def _render_ml_text() -> str:
    s = ml_engine.get_summary()
    m = s.get("metrics", {})
    ds = s.get("dataset", {})
    by_task = ds.get("by_task", {})
    fb = ds.get("feedback_counts", {})

    task_names = {
        "transition": "عزل التكبيرات والركوع",
        "rakah_boundary": "فواصل الركعات",
        "fatiha_split": "قص الفاتحة (بعد آمين)",
    }
    lines = [
        "🧠 <b>مركز التعلم الآلي والتجارب</b>",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        f"• إصدار النموذج: <b>v{s['version']}</b> | آخر تدريب: <code>{_fmt_ts(s['last_trained_at'])}</code>",
        "",
        "<b>دقة النماذج الحالية (Validation Metrics):</b>",
    ]
    for tk, label in task_names.items():
        tm = m.get(tk, {})
        src_map = by_task.get(tk, {})
        real_n = sum(v for k, v in src_map.items() if k != "bootstrap")
        lines.append(
            f"• {label}: دقة <b>{tm.get('accuracy', 0)*100:.1f}%</b> | F1: <b>{tm.get('f1', 0)*100:.1f}%</b> "
            f"(عينات حقيقية: {real_n})"
        )

    lines.append("")
    lines.append(
        "<b>تغذية المستخدمين:</b> "
        f"✅ {fb.get('good', 0)} | "
        f"⚠️ فاتحة {fb.get('missed_fatiha', 0)} | "
        f"⚠️ قص {fb.get('clipped_surah', 0)} | "
        f"⚠️ تكبير {fb.get('kept_takbeer', 0)}"
    )
    return "\n".join(lines)


def kb_ml():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🏋️ إعادة التدريب الآن", callback_data="adm:ml_retrain"),
            InlineKeyboardButton("🧪 تشغيل حزمة التجارب", callback_data="adm:ml_bench"),
        ],
        [
            InlineKeyboardButton("📥 تصدير بيانات التجارب", callback_data="adm:ml_export"),
            InlineKeyboardButton("👎 التقييمات السلبية", callback_data="adm:logs:bad"),
        ],
        [
            InlineKeyboardButton("🔄 استعادة النموذج الافتراضي", callback_data="adm:ml_reset"),
            InlineKeyboardButton("🔙 الرئيسية", callback_data="adm:home"),
        ],
    ])


def _render_cfg_view() -> tuple:
    cfg = db.get_all_config()
    groq_ok = "✅ مضاف" if os.environ.get("GROQ_API_KEY", "").strip() else "❌ غير مضاف"
    text = (
        "⚙️ <b>إعدادات البوت الحية</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• وضع الصيانة: <b>{'🛠️ مفعّل' if cfg['maintenance_mode'] else '🟢 متوقف'}</b>\n"
        f"• نموذج التعلم الآلي: <b>{'🧠 مفعّل' if cfg['ml_enabled'] else '⏸️ معطّل'}</b> (وزن الدمج: <b>{cfg['ml_blend_weight']:.2f}</b>)\n"
        f"• تحميل يوتيوب والروابط: <b>{'✅ مفعّل' if cfg['allow_youtube'] else '🚫 معطّل'}</b>\n"
        f"• مهلة الانتظار العامة: <b>{cfg['rate_limit_sec']} ثانية</b>\n"
        f"• الحد الأقصى للعمليات المتزامنة: <b>{cfg['max_concurrent']}</b>\n"
        f"• مفتاح Groq AI: <b>{groq_ok}</b>"
    )
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                f"🛠️ الصيانة: {'إيقاف' if cfg['maintenance_mode'] else 'تفعيل'}",
                callback_data="adm:cfg_tog:maintenance_mode",
            ),
            InlineKeyboardButton(
                f"🧠 التعلم الآلي: {'إيقاف' if cfg['ml_enabled'] else 'تفعيل'}",
                callback_data="adm:cfg_tog:ml_enabled",
            ),
        ],
        [
            InlineKeyboardButton(
                f"🔗 يوتيوب: {'إيقاف' if cfg['allow_youtube'] else 'تفعيل'}",
                callback_data="adm:cfg_tog:allow_youtube",
            ),
            InlineKeyboardButton(f"⚖️ وزن ML: {cfg['ml_blend_weight']:.2f}", callback_data="adm:cfg_mlw"),
        ],
        [
            InlineKeyboardButton(f"⏱️ المهلة: {cfg['rate_limit_sec']}ث", callback_data="adm:cfg_rate"),
            InlineKeyboardButton(f"⚡ التزامن: {cfg['max_concurrent']}", callback_data="adm:cfg_conc"),
        ],
        [
            InlineKeyboardButton("🔑 ضبط مفتاح GROQ_API_KEY", callback_data="adm:cfg_groq"),
            InlineKeyboardButton("🔙 الرئيسية", callback_data="adm:home"),
        ],
    ])
    return text, kb


# ═══════════════════════════════════════
#           COMMAND & CALLBACK HANDLERS
# ═══════════════════════════════════════

async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE, active_jobs: int = 0):
    uid = update.effective_user.id
    if not is_admin(uid):
        # Strictly silent: pretend nothing happened and give zero indication to non-admins
        return
    context.user_data.pop("admin_awaiting", None)
    await update.message.reply_text(
        _render_home_text(active_jobs),
        parse_mode="HTML",
        reply_markup=kb_admin_home(),
    )


async def handle_admin_callback(q, context: ContextTypes.DEFAULT_TYPE, active_jobs: int = 0):
    uid = q.from_user.id
    if not is_admin(uid):
        return

    data = q.data

    if data == "adm:close":
        context.user_data.pop("admin_awaiting", None)
        await q.edit_message_text("✅ تم إغلاق لوحة الإدارة. أرسل /admin لفتحها مجدداً.")
        return

    if data == "adm:home":
        context.user_data.pop("admin_awaiting", None)
        await q.edit_message_text(_render_home_text(active_jobs), parse_mode="HTML", reply_markup=kb_admin_home())
        return

    if data == "adm:stats":
        st = db.get_dashboard_stats()
        ml = ml_engine.get_summary()
        ffmpeg_ok = "✅ متاح" if shutil.which("ffmpeg") else "❌ غير متاح"
        dl_mb = _dir_size_mb(DOWNLOADS_DIR)
        out_mb = _dir_size_mb(OUTPUT_DIR)
        modes_str = " | ".join(f"{k}: {v}" for k, v in st["modes"].items()) or "لا توجد بعد"
        succ_pct = (st["jobs_success"] / st["jobs_total"] * 100.0) if st["jobs_total"] else 0.0
        txt = (
            "📊 <b>إحصائيات البوت والنظام</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👥 <b>المستخدمون:</b> إجمالي {st['users_total']} | 24س: {st['users_24h']} | 7أيام: {st['users_7d']}\n"
            f"   • VIP: {st['users_vip']} | محظورين: {st['users_banned']}\n\n"
            f"⚙️ <b>المعالجات:</b> {st['jobs_total']} (نجاح {succ_pct:.1f}%)\n"
            f"   • الأوضاع: <code>{html.escape(modes_str)}</code>\n"
            f"   • دقائق الصوت المعالجة: <b>{st['total_audio_min']} دقيقة</b>\n\n"
            f"🖥️ <b>النظام:</b> FFmpeg {ffmpeg_ok} | ML v{ml['version']} | متزامن الآن: {active_jobs}\n"
            f"💾 <b>التخزين المؤقت:</b> downloads {dl_mb:.1f} MB | output {out_mb:.1f} MB"
        )
        await q.edit_message_text(
            txt,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 الرئيسية", callback_data="adm:home")]]),
        )
        return

    # ── User Management ──
    if data.startswith("adm:users:"):
        _, _, off_s, ftype = data.split(":", 3)
        offset = max(0, int(off_s))
        limit = 6
        users, total = db.list_users(offset=offset, limit=limit, filter_type=ftype)
        rows = [
            [
                InlineKeyboardButton("الكل", callback_data="adm:users:0:all"),
                InlineKeyboardButton("👑 الأدمن", callback_data="adm:users:0:admin"),
                InlineKeyboardButton("⭐ VIP", callback_data="adm:users:0:vip"),
                InlineKeyboardButton("🚫 المحظورين", callback_data="adm:users:0:banned"),
            ],
            [
                InlineKeyboardButton("🔍 بحث عن مستخدم", callback_data="adm:search_user"),
                InlineKeyboardButton("➕ إضافة أدمن بالـ ID", callback_data="adm:add_admin"),
            ],
        ]
        for u in users:
            tag = "👑" if u["user_id"] in ADMIN_IDS else ("🚫" if u["is_banned"] else ("⭐" if u["role"] == "vip" else "👤"))
            lbl = u.get("username") or u.get("first_name") or str(u["user_id"])
            rows.append([
                InlineKeyboardButton(
                    f"{tag} {lbl[:20]} ({u['user_id']}) — {u.get('jobs_count', 0)} عملية",
                    callback_data=f"adm:user:{u['user_id']}",
                )
            ])
        nav = []
        if offset > 0:
            nav.append(InlineKeyboardButton("⬅️ السابق", callback_data=f"adm:users:{max(0, offset - limit)}:{ftype}"))
        if offset + limit < total:
            nav.append(InlineKeyboardButton("التالي ➡️", callback_data=f"adm:users:{offset + limit}:{ftype}"))
        if nav:
            rows.append(nav)
        rows.append([InlineKeyboardButton("🔙 الرئيسية", callback_data="adm:home")])
        await q.edit_message_text(
            f"👥 <b>إدارة المستخدمين</b> ({total} إجمالاً — تصفية: <code>{ftype}</code>)",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(rows),
        )
        return

    if data == "adm:search_user":
        context.user_data["admin_awaiting"] = {"action": "search_user"}
        await q.edit_message_text(
            "🔍 أرسل الآن <b>ID المستخدم</b> أو <b>@username</b> أو اسمه للبحث:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ إلغاء", callback_data="adm:users:0:all")]]),
        )
        return

    if data == "adm:add_admin":
        context.user_data["admin_awaiting"] = {"action": "add_admin"}
        await q.edit_message_text(
            "👑 أرسل الآن <b>Telegram ID</b> للشخص الذي تريد إضافته كأدمن:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ إلغاء", callback_data="adm:users:0:admin")]]),
        )
        return

    if data.startswith("adm:user:"):
        target_id = int(data.split(":")[2])
        u = db.get_user(target_id)
        if not u:
            await q.answer("المستخدم غير موجود.", show_alert=True)
            return
        txt, kb = _render_user_card(u)
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data.startswith("adm:u_ban:"):
        _, _, tid, flag = data.split(":")
        target_id = int(tid)
        db.set_user_ban(target_id, flag == "1", reason="بقرار الإدارة")
        u = db.get_user(target_id)
        txt, kb = _render_user_card(u)
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data.startswith("adm:u_role:"):
        _, _, tid, role = data.split(":")
        target_id = int(tid)
        db.set_user_role(target_id, role)
        if role in ("vip", "admin"):
            db.set_user_limits(target_id, 0, None)
        else:
            db.set_user_limits(target_id, None, None)
        u = db.get_user(target_id)
        txt, kb = _render_user_card(u)
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data.startswith("adm:u_qual:"):
        _, _, tid, qual = data.split(":")
        target_id = int(tid)
        db.update_user_settings(target_id, {"quality": qual})
        u = db.get_user(target_id)
        txt, kb = _render_user_card(u)
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data.startswith("adm:u_fat:"):
        target_id = int(data.split(":")[2])
        s = db.get_user_settings(target_id)
        db.update_user_settings(target_id, {"remove_fatiha": not s.get("remove_fatiha", True)})
        u = db.get_user(target_id)
        txt, kb = _render_user_card(u)
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data.startswith("adm:u_reset:"):
        target_id = int(data.split(":")[2])
        db.reset_user_settings(target_id)
        u = db.get_user(target_id)
        txt, kb = _render_user_card(u)
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data.startswith("adm:u_rate_menu:"):
        target_id = int(data.split(":")[2])
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("0 ث (فوري)", callback_data=f"adm:u_rate_set:{target_id}:0"),
                InlineKeyboardButton("5 ث", callback_data=f"adm:u_rate_set:{target_id}:5"),
                InlineKeyboardButton("15 ث", callback_data=f"adm:u_rate_set:{target_id}:15"),
            ],
            [
                InlineKeyboardButton("30 ث", callback_data=f"adm:u_rate_set:{target_id}:30"),
                InlineKeyboardButton("60 ث", callback_data=f"adm:u_rate_set:{target_id}:60"),
                InlineKeyboardButton("افتراضي", callback_data=f"adm:u_rate_set:{target_id}:default"),
            ],
            [InlineKeyboardButton("🔙 رجوع", callback_data=f"adm:user:{target_id}")],
        ])
        await q.edit_message_text(f"⏱️ اختر مهلة الانتظار للمستخدم <code>{target_id}</code>:", parse_mode="HTML", reply_markup=kb)
        return

    if data.startswith("adm:u_rate_set:"):
        _, _, tid, val = data.split(":")
        target_id = int(tid)
        db.set_user_limits(target_id, None if val == "default" else int(val))
        u = db.get_user(target_id)
        txt, kb = _render_user_card(u)
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data.startswith("adm:u_jobs:"):
        target_id = int(data.split(":")[2])
        jobs = db.list_recent_jobs(limit=8, user_id=target_id)
        lines = [f"📜 <b>آخر عمليات المستخدم</b> <code>{target_id}</code>:\n"]
        if not jobs:
            lines.append("لا توجد عمليات مسجلة بعد.")
        for j in jobs:
            st_ic = "✅" if j["status"] == "success" else "❌"
            fb = f" | تقييم: {j['feedback']}" if j.get("feedback") else ""
            lines.append(
                f"{st_ic} <code>{j['mode']}</code> | {j['duration_sec']:.0f}ث | "
                f"{j['rakahs_detected']} ركعة{fb} — {_fmt_ts(j['created_at'])}"
            )
        await q.edit_message_text(
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 البطاقة", callback_data=f"adm:user:{target_id}")]]),
        )
        return

    if data.startswith("adm:u_dm:"):
        target_id = int(data.split(":")[2])
        context.user_data["admin_awaiting"] = {"action": "dm_user", "target_id": target_id}
        await q.edit_message_text(
            f"💬 أرسل الرسالة التي تريد إيصالها إلى المستخدم <code>{target_id}</code>:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ إلغاء", callback_data=f"adm:user:{target_id}")]]),
        )
        return

    # ── ML Center ──
    if data == "adm:ml":
        await q.edit_message_text(_render_ml_text(), parse_mode="HTML", reply_markup=kb_ml())
        return

    if data == "adm:ml_retrain":
        await q.edit_message_text("🏋️ جاري إعادة تدريب الشبكة العصبية على كافة التجارب المسجلة...", parse_mode="HTML")
        report = ml_engine.retrain(force_promote=False)
        lines = ["✅ <b>اكتمل التدريب والتقييم:</b>\n"]
        for tk, m in report.items():
            prom = "✅ اعتُمد" if m.get("promoted") else "🛡️ رُفض (حماية الدقة)"
            lines.append(
                f"• <code>{tk}</code>: دقة <b>{m['accuracy']*100:.1f}%</b> | F1: <b>{m['f1']*100:.1f}%</b> "
                f"(حقيقية: {m.get('real_samples', 0)}/{m.get('total_samples', 0)}) — {prom}"
            )
        lines.append("\n" + _render_ml_text())
        await q.edit_message_text("\n".join(lines), parse_mode="HTML", reply_markup=kb_ml())
        return

    if data == "adm:ml_bench":
        await q.edit_message_text("🧪 جاري تشغيل حزمة التجارب الميدانية...", parse_mode="HTML")
        res = run_ml_benchmark()
        lines = ["🧪 <b>نتائج التجارب الميدانية للنموذج:</b>\n"]
        for r in res:
            ic = "✅" if r["ok"] else "❌"
            lines.append(f"{ic} <b>{r['name']}</b> — ركعات: {r['rakahs']} | السور(ث): {r['surah_dur']}")
        await q.edit_message_text("\n".join(lines), parse_mode="HTML", reply_markup=kb_ml())
        return

    if data == "adm:ml_reset":
        ml_engine.reset_to_bootstrap()
        await q.edit_message_text("🔄 تمت استعادة أوزان النموذج المرجعية.\n\n" + _render_ml_text(), parse_mode="HTML", reply_markup=kb_ml())
        return

    if data == "adm:ml_export":
        payload = {
            "summary": ml_engine.get_summary(),
            "experiences": db.get_ml_experiences(limit=2000),
            "recent_jobs": db.list_recent_jobs(limit=100),
        }
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".json", prefix="ml_dataset_")
        tmp_path = tmp.name
        tmp.close()
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            with open(tmp_path, "rb") as f:
                await context.bot.send_document(
                    chat_id=q.message.chat_id,
                    document=InputFile(f, filename=f"naqaa_ml_dataset_{datetime.now().strftime('%Y%m%d')}.json"),
                    caption="📥 تصدير بيانات التدريب والتجارب",
                )
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        return

    # ── Live Config ──
    if data == "adm:cfg":
        txt, kb = _render_cfg_view()
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data.startswith("adm:cfg_tog:"):
        key = data.split(":")[2]
        cur = bool(db.get_config(key, False))
        db.set_config(key, not cur)
        txt, kb = _render_cfg_view()
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data == "adm:cfg_rate":
        cur = int(db.get_config("rate_limit_sec", 15))
        cycle = [5, 10, 15, 30, 60]
        nxt = cycle[(cycle.index(cur) + 1) % len(cycle)] if cur in cycle else 15
        db.set_config("rate_limit_sec", nxt)
        txt, kb = _render_cfg_view()
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data == "adm:cfg_conc":
        cur = int(db.get_config("max_concurrent", 3))
        cycle = [1, 2, 3, 5]
        nxt = cycle[(cycle.index(cur) + 1) % len(cycle)] if cur in cycle else 3
        db.set_config("max_concurrent", nxt)
        txt, kb = _render_cfg_view()
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data == "adm:cfg_mlw":
        cur = round(float(db.get_config("ml_blend_weight", 0.55)), 2)
        cycle = [0.35, 0.55, 0.75, 0.90]
        nxt = cycle[(cycle.index(cur) + 1) % len(cycle)] if cur in cycle else 0.55
        db.set_config("ml_blend_weight", nxt)
        txt, kb = _render_cfg_view()
        await q.edit_message_text(txt, parse_mode="HTML", reply_markup=kb)
        return

    if data == "adm:cfg_groq":
        context.user_data["admin_awaiting"] = {"action": "set_groq_key"}
        await q.edit_message_text(
            "🔑 أرسل مفتاح <code>GROQ_API_KEY</code> (أو أرسل <code>clear</code> لمسحه):",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ إلغاء", callback_data="adm:cfg")]]),
        )
        return

    # ── Logs / Cleanup / Broadcast ──
    if data.startswith("adm:logs:"):
        kind = data.split(":")[2]
        jobs = db.list_recent_jobs(
            limit=10,
            only_errors=(kind == "err"),
            only_bad_feedback=(kind == "bad"),
        )
        lines = [f"📜 <b>سجل العمليات ({kind})</b>\n━━━━━━━━━━━━━━━━━━━━"]
        if not jobs:
            lines.append("لا توجد سجلات مطابقة.")
        for j in jobs:
            ic = "✅" if j["status"] == "success" else "❌"
            err = f"\n   ⚠️ <code>{html.escape(j['error_msg'][:90])}</code>" if j.get("error_msg") else ""
            fb = f" | تقييم: <b>{j['feedback']}</b>" if j.get("feedback") else ""
            lines.append(
                f"{ic} <code>{j['user_id']}</code> | {j['mode']} | {j['duration_sec']:.0f}ث | "
                f"{j['rakahs_detected']} ركعة ({j['engine_used']}){fb}{err}"
            )
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("الكل", callback_data="adm:logs:all"),
                InlineKeyboardButton("❌ الأخطاء", callback_data="adm:logs:err"),
                InlineKeyboardButton("👎 التقييمات السلبية", callback_data="adm:logs:bad"),
            ],
            [InlineKeyboardButton("🔙 الرئيسية", callback_data="adm:home")],
        ])
        await q.edit_message_text("\n".join(lines), parse_mode="HTML", reply_markup=kb)
        return

    if data == "adm:cleanup":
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
        await q.edit_message_text(
            f"🧹 تم تنظيف <b>{removed}</b> عنصر مؤقت.\n\n" + _render_home_text(active_jobs),
            parse_mode="HTML",
            reply_markup=kb_admin_home(),
        )
        return

    if data == "adm:broadcast":
        context.user_data["admin_awaiting"] = {"action": "broadcast"}
        await q.edit_message_text(
            "📢 أرسل نص الإذاعة التي تريد إرسالها لجميع المستخدمين النشطين:",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ إلغاء", callback_data="adm:home")]]),
        )
        return

    if data == "adm:bcast_go":
        btext = context.user_data.pop("admin_broadcast_text", "")
        context.user_data.pop("admin_awaiting", None)
        if not btext:
            await q.edit_message_text("⚠️ لا يوجد نص للإرسال.", reply_markup=kb_admin_home())
            return
        uids = db.get_active_user_ids()
        await q.edit_message_text(f"📤 جاري إرسال الإذاعة إلى {len(uids)} مستخدم...")
        sent = failed = 0
        for target in uids:
            try:
                await context.bot.send_message(chat_id=target, text=f"📢 <b>إشعار من الإدارة:</b>\n\n{html.escape(btext)}", parse_mode="HTML")
                sent += 1
            except Exception:
                failed += 1
        await context.bot.send_message(
            chat_id=q.message.chat_id,
            text=f"✅ اكتملت الإذاعة: نجح <b>{sent}</b> | فشل <b>{failed}</b>",
            parse_mode="HTML",
            reply_markup=kb_admin_home(),
        )
        return


async def handle_admin_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Handle pending admin text prompts. Returns True if consumed."""
    uid = update.effective_user.id
    if not is_admin(uid):
        return False
    pending = context.user_data.get("admin_awaiting")
    if not pending:
        return False

    text = (update.message.text or "").strip()
    action = pending.get("action")
    context.user_data.pop("admin_awaiting", None)

    if action == "add_admin":
        cleaned = text.strip()
        if not cleaned.lstrip("-").isdigit():
            await update.message.reply_text(
                "❌ المعرف يجب أن يكون رقماً صحيحاً (Telegram User ID).",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 قائمة الأدمن", callback_data="adm:users:0:admin")]]),
            )
            return True
        new_id = int(cleaned)
        db.set_user_role(new_id, "admin")
        db.set_user_limits(new_id, 0, None)
        u = db.get_user(new_id)
        txt, kb = _render_user_card(u)
        await update.message.reply_text("✅ تم تعيينه كأدمن.\n\n" + txt, parse_mode="HTML", reply_markup=kb)
        return True

    if action == "search_user":
        matches = db.search_users(text, limit=10)
        if not matches:
            await update.message.reply_text(
                "❌ لم يتم العثور على مستخدم مطابق.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 لوحة الإدارة", callback_data="adm:home")]]),
            )
            return True
        if len(matches) == 1:
            u = db.get_user(matches[0]["user_id"])
            txt, kb = _render_user_card(u)
            await update.message.reply_text(txt, parse_mode="HTML", reply_markup=kb)
            return True
        rows = [
            [InlineKeyboardButton(f"{u.get('username') or u.get('first_name') or u['user_id']} ({u['user_id']})", callback_data=f"adm:user:{u['user_id']}")]
            for u in matches
        ]
        rows.append([InlineKeyboardButton("🔙 لوحة الإدارة", callback_data="adm:home")])
        await update.message.reply_text(f"🔍 نتائج البحث ({len(matches)}):", reply_markup=InlineKeyboardMarkup(rows))
        return True

    if action == "dm_user":
        target_id = pending["target_id"]
        try:
            await context.bot.send_message(
                chat_id=target_id,
                text=f"📩 <b>رسالة من إدارة البوت:</b>\n\n{html.escape(text)}",
                parse_mode="HTML",
            )
            await update.message.reply_text(
                f"✅ تم إرسال الرسالة إلى <code>{target_id}</code>.",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بطاقة المستخدم", callback_data=f"adm:user:{target_id}")]]),
            )
        except Exception as e:
            await update.message.reply_text(f"❌ تعذر الإرسال: <code>{html.escape(str(e)[:200])}</code>", parse_mode="HTML")
        return True

    if action == "set_groq_key":
        if text.lower() == "clear":
            os.environ["GROQ_API_KEY"] = ""
            db.set_config("groq_api_key", "")
        else:
            os.environ["GROQ_API_KEY"] = text
            db.set_config("groq_api_key", text)
        txt, kb = _render_cfg_view()
        await update.message.reply_text("✅ تم تحديث المفتاح.\n\n" + txt, parse_mode="HTML", reply_markup=kb)
        return True

    if action == "broadcast":
        context.user_data["admin_broadcast_text"] = text
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ تأكيد الإرسال الآن", callback_data="adm:bcast_go"),
                InlineKeyboardButton("❌ إلغاء", callback_data="adm:home"),
            ]
        ])
        await update.message.reply_text(
            f"📢 <b>معاينة الإذاعة:</b>\n\n{html.escape(text)}",
            parse_mode="HTML",
            reply_markup=kb,
        )
        return True

    return False
