"use client";

import { useState } from "react";
import { Lock, ShieldCheck, Sparkles } from "lucide-react";
import { adminApi, setStoredToken, AdminUser } from "@/lib/api";

interface AuthGateProps {
  needsSetup: boolean;
  requireSetupOtp?: boolean;
  onAuthenticated: (user: AdminUser) => void;
}

export default function AuthGate({ needsSetup, requireSetupOtp = false, onAuthenticated }: AuthGateProps) {
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [setupToken, setSetupToken] = useState("");
  const [verificationCode, setVerificationCode] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [infoMsg, setInfoMsg] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setInfoMsg("");
    setLoading(true);
    try {
      if (needsSetup && requireSetupOtp && !otpSent) {
        const res = await adminApi.sendEmailCode({
          email,
          purpose: "admin_setup",
          display_name: displayName,
        });
        setOtpSent(true);
        setInfoMsg(res.message);
        return;
      }
      const res = needsSetup
        ? await adminApi.adminSetup({
            display_name: displayName,
            email,
            password,
            setup_token: setupToken,
            verification_code: verificationCode,
          })
        : await adminApi.login(email, password);
      if (res.user.role !== "admin") {
        throw new Error("هذا الحساب لا يملك صلاحيات الإدارة.");
      }
      setStoredToken(res.access_token);
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تسجيل الدخول.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <div className="card-glass gold-border rounded-3xl max-w-md w-full p-8 space-y-6">
        <div className="flex flex-col items-center text-center space-y-3">
          <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-[#1ca675] to-[#0a3c2b] border border-[#d4af37]/50 flex items-center justify-center shadow-lg">
            {needsSetup ? (
              <Sparkles className="w-8 h-8 text-[#d4af37]" />
            ) : (
              <ShieldCheck className="w-8 h-8 text-[#d4af37]" />
            )}
          </div>
          <h1 className="text-2xl font-bold text-[#f6f3ea]">نقاء التلاوة — لوحة التحكم</h1>
          <p className="text-sm text-[#a6c9b8]">
            {needsSetup
              ? "تهيئة حساب المدير الرئيسي لأول مرة. يُغلق هذا الخيار تلقائياً بعد الإنشاء."
              : "سجّل الدخول بحساب الإدارة لإدارة التطبيق والمستخدمين عن بُعد."}
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {needsSetup && (
            <div>
              <label className="block text-xs text-[#a6c9b8] mb-1.5">الاسم</label>
              <input
                type="text"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="مدير المنصة"
                className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/35 px-4 py-2.5 text-sm text-[#f6f3ea] focus:outline-none focus:border-[#d4af37]"
              />
            </div>
          )}

          <div>
            <label className="block text-xs text-[#a6c9b8] mb-1.5">البريد الإلكتروني</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="admin@domain.com"
              className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/35 px-4 py-2.5 text-sm text-[#f6f3ea] focus:outline-none focus:border-[#d4af37]"
              dir="ltr"
            />
          </div>

          <div>
            <label className="block text-xs text-[#a6c9b8] mb-1.5">كلمة المرور</label>
            <input
              type="password"
              required
              minLength={needsSetup ? 8 : 6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/35 px-4 py-2.5 text-sm text-[#f6f3ea] focus:outline-none focus:border-[#d4af37]"
              dir="ltr"
            />
          </div>

          {needsSetup && (
            <div>
              <label className="block text-xs text-[#a6c9b8] mb-1.5">
                رمز التهيئة الاختياري (إذا تم ضبط ADMIN_SETUP_TOKEN)
              </label>
              <input
                type="password"
                value={setupToken}
                onChange={(e) => setSetupToken(e.target.value)}
                placeholder="اتركه فارغاً إذا لم تحدده في البيئة"
                className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/35 px-4 py-2.5 text-sm text-[#f6f3ea] focus:outline-none focus:border-[#d4af37]"
                dir="ltr"
              />
            </div>
          )}

          {needsSetup && otpSent && (
            <div>
              <label className="block text-xs text-[#a6c9b8] mb-1.5">رمز التحقق المرسل للبريد (6 أرقام)</label>
              <input
                type="text"
                required
                maxLength={6}
                value={verificationCode}
                onChange={(e) => setVerificationCode(e.target.value)}
                placeholder="123456"
                className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/35 px-4 py-2.5 text-center tracking-widest text-sm text-[#e7ca6b] font-bold focus:outline-none focus:border-[#d4af37]"
                dir="ltr"
              />
            </div>
          )}

          {infoMsg && (
            <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/40 px-4 py-2.5 text-xs text-emerald-200">
              {infoMsg}
            </div>
          )}

          {error && (
            <div className="rounded-xl bg-red-500/15 border border-red-400/40 px-4 py-2.5 text-xs text-red-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-xl bg-gradient-to-l from-[#1ca675] to-[#12704e] hover:brightness-110 transition text-white font-semibold py-3 text-sm flex items-center justify-center gap-2 disabled:opacity-50"
          >
            <Lock className="w-4 h-4" />
            {loading
              ? "جاري التحقق..."
              : needsSetup
              ? requireSetupOtp && !otpSent
                ? "إرسال رمز التحقق لبريد الإدارة"
                : "إنشاء حساب الإدارة والبدء"
              : "دخول إلى لوحة التحكم"}
          </button>
        </form>
      </div>
    </div>
  );
}
