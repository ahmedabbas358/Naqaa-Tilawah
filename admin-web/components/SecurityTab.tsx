"use client";

import { useState } from "react";
import { CheckCircle2, KeyRound, Lock, LogOut, RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import { adminApi, AuditLogEntry, SecurityPosture, setStoredToken } from "@/lib/api";

interface Props {
  posture: SecurityPosture | null;
  logs: AuditLogEntry[];
  onReload: () => Promise<void>;
}

const ACTION_LABELS: Record<string, string> = {
  admin_login: "تسجيل دخول إداري",
  admin_config_update: "تحديث إعدادات المنصة",
  admin_user_update: "تعديل صلاحيات/حالة مستخدم",
  admin_create_operator: "إضافة مشرف جديد",
  admin_license_create: "توليد مفاتيح ترخيص",
  admin_license_toggle: "تفعيل/تعطيل ترخيص",
  admin_license_delete: "حذف ترخيص",
  admin_license_release_seat: "تحرير مقعد جهاز",
  license_seat_released: "تحرير مقعد ذاتي من الجهاز",
  billing_webhook_revoke: "إلغاء ترخيص تلقائي (استرداد دفع)",
  logout_all_sessions: "إبطال جميع الجلسات النشطة",
  admin_password_changed: "تغيير كلمة مرور الإدارة",
};

export default function SecurityTab({ posture, logs, onReload }: Props) {
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [pwMsg, setPwMsg] = useState("");
  const [pwErr, setPwErr] = useState("");

  const checks = posture
    ? [
        { label: "مفتاح JWT مستقل في متغيرات البيئة", ok: posture.jwt_secret_env_configured, critical: true },
        { label: "عزل مفاتيح التوقيع (KDF v2: Admin / User / Files)", ok: posture.domain_separated_kdf, critical: true },
        { label: "تقييد سياسة CORS للنطاقات المصرح بها", ok: posture.cors_restricted, critical: true },
        { label: "حماية SSRF ضد العناوين الداخلية والبيانات الوصفية", ok: posture.ssrf_url_guard_enabled, critical: true },
        { label: "تشغيل حاوية الخادم بمستخدم غير جذري (Non-Root)", ok: posture.non_root_container, critical: true },
        { label: "روابط صوتية موقّعة زمنياً (HMAC Signed URLs)", ok: posture.signed_audio_urls, critical: true },
        { label: "فلترة الإعدادات العامة لمنع تسرب الأسرار", ok: Boolean(posture.public_config_allowlist_enforced), critical: true },
        { label: "إبطال الجلسات الفوري عبر token_version", ok: Boolean(posture.token_version_session_revocation), critical: true },
        { label: "تحديد حجم الرفع المجزأ وفحص امتدادات الوسائط", ok: Boolean(posture.chunk_upload_bounds_enforced), critical: true },
        { label: "قاعدة بيانات PostgreSQL موحّدة", ok: posture.postgres_unified_db, critical: false },
        { label: "تخزين كائنات Vercel Blob", ok: posture.blob_storage_configured, critical: false },
        { label: "سر مزامنة إصدارات GitHub (RELEASE_SYNC_SECRET)", ok: posture.release_sync_secret_configured, critical: false },
        { label: "توقيع بوابة الدفع (BILLING_WEBHOOK_SECRET)", ok: posture.billing_webhook_configured, critical: false },
        { label: "التحقق المباشر من Apple StoreKit", ok: posture.apple_iap_configured, critical: false },
        { label: "خدمة البريد والـ OTP (Resend / SMTP)", ok: Boolean(posture.email_delivery?.configured), critical: false },
      ]
    : [];

  const passedCount = checks.filter((c) => c.ok).length;
  const filteredLogs = logs.filter((entry) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return (
      entry.action.toLowerCase().includes(q) ||
      (entry.actor_email || "").toLowerCase().includes(q) ||
      (entry.target || "").toLowerCase().includes(q) ||
      (entry.ip_addr || "").toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6 animate-reveal">
      <div className="card-sanctuary-glow rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3.5">
          <div className="w-12 h-12 rounded-2xl bg-emerald-500/15 border border-[#dfb953]/35 flex items-center justify-center">
            <ShieldCheck className="w-6 h-6 text-[#4ce0a8]" />
          </div>
          <div>
            <h2 className="text-base font-extrabold text-[#f7f4ec]">درع الأمان والمراقبة الحية</h2>
            <p className="text-xs text-[#9ac3b0]">
              تقييم مباشر لإعدادات التحصين وسجل التدقيق الإداري غير القابل للتلاعب (دون تسجيل أي أسرار أو كلمات مرور).
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          {posture && (
            <div className="px-3.5 py-2 rounded-xl bg-[#041811]/80 border border-[#dfb953]/30 text-xs font-bold text-[#f4df9b] tabular-nums">
              {passedCount} / {checks.length} معيار مفعّل · مشرفون: {posture.admin_count}
            </div>
          )}
          <button
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onReload();
              } finally {
                setBusy(false);
              }
            }}
            className="btn-emerald rounded-xl px-3.5 py-2 text-xs font-bold text-white flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`} />
            تحديث الفحص
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
        {checks.map((chk) => (
          <div
            key={chk.label}
            className={`card-glass rounded-xl p-3.5 flex items-start gap-2.5 border ${
              chk.ok
                ? "border-emerald-400/25"
                : chk.critical
                ? "border-red-400/40"
                : "border-amber-400/25"
            }`}
          >
            {chk.ok ? (
              <CheckCircle2 className="w-4 h-4 text-[#4ce0a8] shrink-0 mt-0.5" />
            ) : (
              <ShieldAlert className={`w-4 h-4 shrink-0 mt-0.5 ${chk.critical ? "text-red-400" : "text-amber-300"}`} />
            )}
            <div className="text-xs leading-relaxed">
              <div className="font-bold text-[#f7f4ec]">{chk.label}</div>
              <div className={`text-[11px] mt-0.5 ${chk.ok ? "text-[#4ce0a8]" : "text-amber-300"}`}>
                {chk.ok ? "مفعّل ومؤمّن" : "اختياري / يحتاج تفعيل متغير البيئة"}
              </div>
            </div>
          </div>
        ))}
      </div>

      <div className="card-glass rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-[#dfb953]" />
            <h3 className="text-sm font-extrabold text-[#f7f4ec]">إدارة الجلسات وتدوير كلمة مرور الإدارة</h3>
          </div>
          <button
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setPwErr("");
              setPwMsg("");
              try {
                await adminApi.logoutAllSessions();
                setStoredToken("");
                window.dispatchEvent(new CustomEvent("naqaa-admin-unauthorized"));
              } catch (e) {
                setPwErr(e instanceof Error ? e.message : "تعذر إنهاء الجلسات.");
              } finally {
                setBusy(false);
              }
            }}
            className="rounded-xl px-3 py-1.5 text-xs font-bold bg-red-500/15 text-red-300 border border-red-400/30 hover:bg-red-500/25 flex items-center gap-1.5"
          >
            <LogOut className="w-3.5 h-3.5" />
            إبطال كافة الجلسات النشطة (Logout All)
          </button>
        </div>

        <form
          className="grid grid-cols-1 md:grid-cols-3 gap-3"
          onSubmit={async (e) => {
            e.preventDefault();
            setPwErr("");
            setPwMsg("");
            if (newPw.length < 10) {
              setPwErr("يجب ألا تقل كلمة المرور الجديدة عن 10 أحرف.");
              return;
            }
            setBusy(true);
            try {
              const res = await adminApi.changeAdminPassword(curPw, newPw);
              setStoredToken(res.access_token);
              setCurPw("");
              setNewPw("");
              setPwMsg("تم تحديث كلمة المرور وإبطال كافة الجلسات السابقة بنجاح ✓");
              await onReload();
            } catch (err) {
              setPwErr(err instanceof Error ? err.message : "تعذر تغيير كلمة المرور.");
            } finally {
              setBusy(false);
            }
          }}
        >
          <input
            type="password"
            required
            value={curPw}
            onChange={(e) => setCurPw(e.target.value)}
            placeholder="كلمة المرور الحالية"
            className="bg-[#041811]/90 border border-[#dfb953]/25 rounded-xl px-3 py-2 text-xs text-[#f7f4ec]"
          />
          <input
            type="password"
            required
            minLength={10}
            value={newPw}
            onChange={(e) => setNewPw(e.target.value)}
            placeholder="كلمة المرور الجديدة (10 أحرف فأكثر)"
            className="bg-[#041811]/90 border border-[#dfb953]/25 rounded-xl px-3 py-2 text-xs text-[#f7f4ec]"
          />
          <button
            type="submit"
            disabled={busy}
            className="btn-emerald rounded-xl px-4 py-2 text-xs font-bold text-white"
          >
            تغيير كلمة المرور وإبطال الجلسات القديمة
          </button>
        </form>
        {pwErr && <div className="text-xs text-red-300">{pwErr}</div>}
        {pwMsg && <div className="text-xs text-[#4ce0a8] font-bold">{pwMsg}</div>}
      </div>

      <div className="card-glass rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Lock className="w-4 h-4 text-[#dfb953]" />
            <h3 className="text-sm font-extrabold text-[#f7f4ec]">سجل التدقيق الإداري والأمني (Audit Trail)</h3>
            <span className="text-[11px] text-[#8cb6a3] tabular-nums">({filteredLogs.length})</span>
          </div>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="تصفية حسب العملية أو البريد أو IP..."
            className="bg-[#041811]/90 border border-[#dfb953]/25 rounded-xl px-3 py-1.5 text-xs text-[#f7f4ec] w-64 focus:outline-none focus:border-[#4ce0a8]"
          />
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-right">
            <thead>
              <tr className="text-[#8cb6a3] border-b border-[#1ca675]/20">
                <th className="py-2.5 px-3">التوقيت</th>
                <th className="py-2.5 px-3">العملية</th>
                <th className="py-2.5 px-3">المنفّذ</th>
                <th className="py-2.5 px-3">الهدف</th>
                <th className="py-2.5 px-3">IP</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1ca675]/10">
              {filteredLogs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-8 text-center text-[#8cb6a3]">
                    لا توجد سجلات مطابقة بعد.
                  </td>
                </tr>
              ) : (
                filteredLogs.map((log) => (
                  <tr key={log.id} className="hover:bg-[#0d2f23]/45">
                    <td className="py-2.5 px-3 text-[#9ac3b0] whitespace-nowrap tabular-nums">
                      {new Date(log.created_at * 1000).toLocaleString("ar-EG")}
                    </td>
                    <td className="py-2.5 px-3 font-bold text-[#f4df9b] whitespace-nowrap">
                      {ACTION_LABELS[log.action] || log.action}
                    </td>
                    <td className="py-2.5 px-3 text-[#f7f4ec]">
                      {log.actor_email || log.actor_id || "system"}
                    </td>
                    <td className="py-2.5 px-3 text-[#4ce0a8] font-mono text-[11px]">
                      {log.target || "—"}
                    </td>
                    <td className="py-2.5 px-3 text-[#8cb6a3] font-mono text-[11px]">
                      {log.ip_addr || "—"}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
