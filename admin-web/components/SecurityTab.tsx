"use client";

import { useState } from "react";
import { CheckCircle2, Copy, KeyRound, Lock, LogOut, RefreshCw, ShieldAlert, ShieldCheck, Smartphone } from "lucide-react";
import { adminApi, AuditLogEntry, SecurityPosture } from "@/lib/api";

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
  admin_comp_vip_grant: "منح إعفاء اشتراك مجاني VIP",
  admin_subscription_revoke: "إلغاء وسحب اشتراك مستخدم",
  admin_manual_payment: "تسجيل دفعة مالية يدوية",
  admin_payment_cancel_refund: "إلغاء أو استرداد دفعة مالية",
  admin_payments_emergency_freeze: "تجميد وإغلاق جميع المدفوعات",
  admin_payments_unfreeze: "فك تجميد بوابات الدفع",
  google_play_purchase_verified: "التحقق من شراء Google Play",
  logout_all_sessions: "إبطال جميع الجلسات النشطة",
  admin_password_changed: "تغيير كلمة مرور الإدارة",
  admin_mfa_login: "تسجيل دخول إداري بـ MFA",
  admin_mfa_enabled: "تفعيل المصادقة الثنائية MFA",
  admin_mfa_disabled: "تعطيل المصادقة الثنائية MFA",
};

export default function SecurityTab({ posture, logs, onReload }: Props) {
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [pwMsg, setPwMsg] = useState("");
  const [pwErr, setPwErr] = useState("");
  const [mfaSecret, setMfaSecret] = useState("");
  const [mfaUri, setMfaUri] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [mfaRecovery, setMfaRecovery] = useState<string[]>([]);
  const [disablePw, setDisablePw] = useState("");
  const [disableCode, setDisableCode] = useState("");
  const [mfaMsg, setMfaMsg] = useState("");
  const [mfaErr, setMfaErr] = useState("");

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
        { label: "جلسة الإدارة عبر HttpOnly Cookie + حماية CSRF", ok: Boolean(posture.httponly_cookie_csrf_guard), critical: true },
        { label: "المصادقة الثنائية (TOTP MFA) مفعّلة لحسابك", ok: Boolean(posture.admin_mfa_enabled), critical: false },
        { label: "قاعدة بيانات PostgreSQL موحّدة", ok: posture.postgres_unified_db, critical: false },
        { label: "تخزين كائنات Vercel Blob / S3-R2", ok: posture.blob_storage_configured, critical: false },
        { label: "سر مزامنة إصدارات GitHub (RELEASE_SYNC_SECRET)", ok: posture.release_sync_secret_configured, critical: false },
        { label: "توقيع بوابة الدفع (BILLING_WEBHOOK_SECRET)", ok: posture.billing_webhook_configured, critical: false },
        { label: "ربط Google Play Service Account", ok: Boolean(posture.google_play_configured), critical: false },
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
              تقييم مباشر لإعدادات التحصين وسجل التدقيق الإداري · الاستضافة الحالية:{" "}
              <span className="font-mono text-[#f4df9b]">
                {(posture?.hosting_platform || "vercel").toUpperCase()}
              </span>{" "}
              · قاعدة:{" "}
              <span className="font-mono text-[#4ce0a8]">
                {posture?.postgres_unified_db ? "PostgreSQL" : "SQLite"}
              </span>{" "}
              · التخزين:{" "}
              <span className="font-mono text-sky-300">
                {(posture?.storage_provider || "vercel_blob").toUpperCase()}
              </span>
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
              await adminApi.changeAdminPassword(curPw, newPw);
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
            <Smartphone className="w-4 h-4 text-[#4ce0a8]" />
            <h3 className="text-sm font-extrabold text-[#f7f4ec]">المصادقة الثنائية للإدارة (TOTP MFA — RFC 6238)</h3>
          </div>
          <span
            className={`px-2.5 py-1 rounded-full text-[11px] font-bold border ${
              posture?.admin_mfa_enabled
                ? "bg-emerald-500/15 text-[#4ce0a8] border-emerald-400/35"
                : "bg-amber-500/15 text-amber-300 border-amber-400/35"
            }`}
          >
            {posture?.admin_mfa_enabled ? "مفعّلة ومحمية ✓" : "غير مفعّلة بعد"}
          </span>
        </div>

        {!posture?.admin_mfa_enabled ? (
          <div className="space-y-3">
            {!mfaSecret ? (
              <button
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  setMfaErr("");
                  setMfaMsg("");
                  try {
                    const res = await adminApi.setupMfa();
                    setMfaSecret(res.secret);
                    setMfaUri(res.otpauth_uri);
                  } catch (err) {
                    setMfaErr(err instanceof Error ? err.message : "تعذر بدء إعداد MFA.");
                  } finally {
                    setBusy(false);
                  }
                }}
                className="btn-emerald rounded-xl px-4 py-2 text-xs font-bold text-white"
              >
                بدء تفعيل المصادقة الثنائية (Google Authenticator / Authy)
              </button>
            ) : (
              <div className="space-y-3 rounded-xl bg-[#041811]/85 border border-[#dfb953]/30 p-4">
                <p className="text-xs text-[#9ac3b0]">
                  1. أضف المفتاح السري التالي داخل تطبيق المصادقة (Google Authenticator / Authy / 1Password):
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <code className="px-3 py-1.5 rounded-lg bg-[#082219] border border-[#1db983]/35 text-[#f4df9b] text-xs font-mono tracking-wider">
                    {mfaSecret}
                  </code>
                  <button
                    type="button"
                    onClick={() => navigator.clipboard?.writeText(mfaSecret)}
                    className="px-2.5 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 text-xs text-[#cce3d8] flex items-center gap-1"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    نسخ المفتاح
                  </button>
                  {mfaUri && (
                    <button
                      type="button"
                      onClick={() => navigator.clipboard?.writeText(mfaUri)}
                      className="px-2.5 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 text-xs text-[#cce3d8]"
                    >
                      نسخ رابط otpauth
                    </button>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <input
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value)}
                    maxLength={6}
                    placeholder="أدخل الرمز المكون من 6 أرقام"
                    className="bg-[#082219] border border-[#dfb953]/30 rounded-xl px-3 py-2 text-xs text-[#f7f4ec] w-56 text-center tracking-widest font-bold"
                    dir="ltr"
                  />
                  <button
                    disabled={busy || mfaCode.trim().length < 6}
                    onClick={async () => {
                      setBusy(true);
                      setMfaErr("");
                      setMfaMsg("");
                      try {
                        const res = await adminApi.enableMfa(mfaCode.trim());
                        setMfaRecovery(res.recovery_codes || []);
                        setMfaSecret("");
                        setMfaUri("");
                        setMfaCode("");
                        setMfaMsg("تم تفعيل المصادقة الثنائية بنجاح! احفظ رموز الاسترداد بالأسفل في مكان آمن.");
                        await onReload();
                      } catch (err) {
                        setMfaErr(err instanceof Error ? err.message : "فشل تفعيل MFA.");
                      } finally {
                        setBusy(false);
                      }
                    }}
                    className="btn-emerald rounded-xl px-4 py-2 text-xs font-bold text-white"
                  >
                    تأكيد وتفعيل MFA
                  </button>
                </div>
              </div>
            )}
          </div>
        ) : (
          <form
            className="grid grid-cols-1 md:grid-cols-3 gap-3"
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              setMfaErr("");
              setMfaMsg("");
              try {
                await adminApi.disableMfa(disablePw, disableCode.trim());
                setDisablePw("");
                setDisableCode("");
                setMfaMsg("تم تعطيل المصادقة الثنائية وإبطال الجلسات السابقة.");
                await onReload();
              } catch (err) {
                setMfaErr(err instanceof Error ? err.message : "تعذر تعطيل MFA.");
              } finally {
                setBusy(false);
              }
            }}
          >
            <input
              type="password"
              required
              value={disablePw}
              onChange={(e) => setDisablePw(e.target.value)}
              placeholder="كلمة مرور الإدارة الحالية"
              className="bg-[#041811]/90 border border-[#dfb953]/25 rounded-xl px-3 py-2 text-xs text-[#f7f4ec]"
            />
            <input
              type="text"
              required
              value={disableCode}
              onChange={(e) => setDisableCode(e.target.value)}
              placeholder="رمز TOTP أو رمز استرداد"
              className="bg-[#041811]/90 border border-[#dfb953]/25 rounded-xl px-3 py-2 text-xs text-[#f7f4ec]"
              dir="ltr"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded-xl px-4 py-2 text-xs font-bold bg-red-500/15 text-red-300 border border-red-400/30 hover:bg-red-500/25"
            >
              تعطيل المصادقة الثنائية
            </button>
          </form>
        )}

        {mfaRecovery.length > 0 && (
          <div className="rounded-xl bg-amber-500/10 border border-amber-400/40 p-4 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-extrabold text-amber-200">
                رموز الاسترداد الاحتياطية (تظهر مرة واحدة فقط — احفظها فوراً):
              </span>
              <button
                type="button"
                onClick={() => navigator.clipboard?.writeText(mfaRecovery.join("\n"))}
                className="text-xs text-[#f4df9b] hover:underline flex items-center gap-1"
              >
                <Copy className="w-3.5 h-3.5" />
                نسخ الكل
              </button>
            </div>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-2 font-mono text-[11px] text-[#f7f4ec]" dir="ltr">
              {mfaRecovery.map((rc) => (
                <div key={rc} className="px-2.5 py-1.5 rounded-lg bg-[#041811] border border-amber-400/25 text-center">
                  {rc}
                </div>
              ))}
            </div>
          </div>
        )}
        {mfaErr && <div className="text-xs text-red-300">{mfaErr}</div>}
        {mfaMsg && <div className="text-xs text-[#4ce0a8] font-bold">{mfaMsg}</div>}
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
