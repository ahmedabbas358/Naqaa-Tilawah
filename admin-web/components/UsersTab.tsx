"use client";

import { useState } from "react";
import { Ban, CheckCircle, Crown, PlusCircle, Search, Shield, Sliders } from "lucide-react";
import { adminApi, AdminUser } from "@/lib/api";

const ROLE_LABELS: Record<string, string> = {
  device: "جهاز تلقائي",
  guest: "زائر",
  user: "مستخدم",
  vip: "VIP",
  admin: "مدير",
};

export default function UsersTab({
  users,
  search,
  filterType,
  onFilterChange,
  onReload,
}: {
  users: AdminUser[];
  search: string;
  filterType: string;
  onFilterChange: (s: string, f: string) => void;
  onReload: () => void;
}) {
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [quotaInput, setQuotaInput] = useState("");
  const [rateInput, setRateInput] = useState("");
  const [banReason, setBanReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [addingAdmin, setAddingAdmin] = useState(false);
  const [newAdminName, setNewAdminName] = useState("");
  const [newAdminEmail, setNewAdminEmail] = useState("");
  const [newAdminPass, setNewAdminPass] = useState("");

  async function patchUser(userId: string, body: Record<string, unknown>) {
    setBusy(true);
    setErrorMsg("");
    try {
      await adminApi.patchUser(userId, body);
      onReload();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "تعذر تحديث بيانات المستخدم.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="card-glass rounded-2xl p-4 flex flex-wrap items-center gap-3 justify-between">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-[#7da793] absolute right-3 top-3" />
          <input
            value={search}
            onChange={(e) => onFilterChange(e.target.value, filterType)}
            placeholder="بحث بالاسم أو البريد أو المعرف..."
            className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/30 pr-9 pl-4 py-2 text-xs text-[#f6f3ea]"
          />
        </div>
        <div className="flex flex-wrap gap-2">
          {[
            { id: "all", label: "الكل" },
            { id: "guest", label: "الأجهزة" },
            { id: "vip", label: "VIP" },
            { id: "admin", label: "الإدارة" },
            { id: "banned", label: "المحظورون" },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => onFilterChange(search, tab.id)}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${
                filterType === tab.id
                  ? "bg-[#1ca675] text-white"
                  : "bg-[#072017] text-[#a6c9b8] border border-[#1ca675]/25"
              }`}
            >
              {tab.label}
            </button>
          ))}
          <button
            type="button"
            onClick={() => {
              setErrorMsg("");
              setAddingAdmin(true);
            }}
            className="px-3 py-1.5 rounded-xl text-xs font-bold bg-[#0d2f23] border border-[#dfb953]/45 text-[#f4df9b] hover:border-[#dfb953] inline-flex items-center gap-1"
          >
            <PlusCircle className="w-3.5 h-3.5" />
            إضافة مدير
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl bg-red-500/15 border border-red-400/40 px-4 py-2.5 text-xs text-red-200">
          {errorMsg}
        </div>
      )}

      <div className="card-glass rounded-2xl overflow-x-auto">
        <table className="w-full text-right text-xs">
          <thead>
            <tr className="border-b border-[#1ca675]/20 text-[#8fb8a4]">
              <th className="p-3.5">المستخدم</th>
              <th className="p-3.5">الصلاحية</th>
              <th className="p-3.5">العمليات / الدقائق</th>
              <th className="p-3.5">القيود الخاصة</th>
              <th className="p-3.5">الحالة</th>
              <th className="p-3.5">تحكم</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1ca675]/10">
            {users.map((u) => (
              <tr key={u.user_id} className="hover:bg-[#103629]/35">
                <td className="p-3.5">
                  <div className="font-bold text-[#f6f3ea]">{u.display_name}</div>
                  <div className="text-[11px] text-[#7da793] flex items-center gap-1.5" dir="ltr">
                    <span>{u.email || u.user_id}</span>
                    {u.email && (
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                          u.email_verified
                            ? "bg-emerald-500/20 text-emerald-300"
                            : "bg-amber-500/20 text-amber-300"
                        }`}
                      >
                        {u.email_verified ? "موثّق ✓" : "غير موثّق"}
                      </span>
                    )}
                  </div>
                </td>
                <td className="p-3.5">
                  <span
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-bold ${
                      u.role === "admin"
                        ? "bg-amber-500/20 text-amber-300"
                        : u.role === "vip"
                        ? "bg-emerald-500/20 text-emerald-300"
                        : "bg-slate-600/25 text-slate-300"
                    }`}
                  >
                    {u.role === "admin" ? <Shield className="w-3 h-3" /> : u.role === "vip" ? <Crown className="w-3 h-3" /> : null}
                    {ROLE_LABELS[u.role] || u.role.toUpperCase()}
                  </span>
                </td>
                <td className="p-3.5 text-[#cce3d8]">
                  {u.jobs_count} عملية · {(u.total_audio_sec / 60).toFixed(1)} د
                </td>
                <td className="p-3.5 text-[#9ec4b2]">
                  {u.daily_quota != null ? `حصة ${u.daily_quota}/يوم` : "افتراضي"} ·{" "}
                  {u.custom_rate_sec != null ? `${u.custom_rate_sec}ث` : "تلقائي"}
                </td>
                <td className="p-3.5">
                  {u.is_banned ? (
                    <span className="text-red-300 font-semibold">محظور: {u.ban_reason || "-"}</span>
                  ) : (
                    <span className="text-emerald-300">نشط</span>
                  )}
                </td>
                <td className="p-3.5">
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      disabled={busy}
                      onClick={() => patchUser(u.user_id, { role: u.role === "vip" ? "user" : "vip" })}
                      className="px-2.5 py-1 rounded-lg bg-[#072017] border border-[#1ca675]/30 text-[#d4af37] hover:bg-[#103629]"
                    >
                      {u.role === "vip" ? "إلغاء VIP" : "ترقية VIP"}
                    </button>
                    <button
                      disabled={busy}
                      onClick={() => {
                        setEditing(u);
                        setQuotaInput(u.daily_quota != null ? String(u.daily_quota) : "");
                        setRateInput(u.custom_rate_sec != null ? String(u.custom_rate_sec) : "");
                        setBanReason(u.ban_reason || "");
                      }}
                      className="px-2.5 py-1 rounded-lg bg-[#072017] border border-[#1ca675]/30 text-[#e6f0eb] hover:bg-[#103629] inline-flex items-center gap-1"
                    >
                      <Sliders className="w-3 h-3" />
                      ضبط
                    </button>
                    <button
                      disabled={busy}
                      onClick={() =>
                        patchUser(u.user_id, {
                          is_banned: !u.is_banned,
                          ban_reason: !u.is_banned ? "إيقاف إداري" : "",
                        })
                      }
                      className={`px-2.5 py-1 rounded-lg inline-flex items-center gap-1 ${
                        u.is_banned
                          ? "bg-emerald-500/20 text-emerald-300"
                          : "bg-red-500/20 text-red-300"
                      }`}
                    >
                      {u.is_banned ? <CheckCircle className="w-3 h-3" /> : <Ban className="w-3 h-3" />}
                      {u.is_banned ? "فك الحظر" : "حظر"}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {editing && (
        <div className="fixed inset-0 bg-black/65 flex items-center justify-center p-4 z-50">
          <div className="card-glass gold-border rounded-2xl max-w-md w-full p-6 space-y-4">
            <h3 className="text-base font-bold text-[#f6f3ea]">تعديل صلاحيات وحدود: {editing.display_name}</h3>
            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-[#8fb8a4] mb-1">الدور</label>
                <select
                  value={editing.role}
                  onChange={(e) => setEditing({ ...editing, role: e.target.value as AdminUser["role"] })}
                  className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/30 px-3 py-2 text-[#f6f3ea]"
                >
                  <option value="device">device (جهاز)</option>
                  <option value="vip">vip</option>
                  <option value="admin">admin</option>
                  <option value="user">user</option>
                  <option value="guest">guest</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[#8fb8a4] mb-1">الحصة اليومية</label>
                  <input
                    type="number"
                    value={quotaInput}
                    onChange={(e) => setQuotaInput(e.target.value)}
                    placeholder="اتركه فارغاً للافتراضي"
                    className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/30 px-3 py-2 text-[#f6f3ea]"
                  />
                </div>
                <div>
                  <label className="block text-[#8fb8a4] mb-1">الانتظار بالثواني</label>
                  <input
                    type="number"
                    value={rateInput}
                    onChange={(e) => setRateInput(e.target.value)}
                    placeholder="اتركه فارغاً للافتراضي"
                    className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/30 px-3 py-2 text-[#f6f3ea]"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[#8fb8a4] mb-1">سبب الحظر (إن وجد)</label>
                <input
                  value={banReason}
                  onChange={(e) => setBanReason(e.target.value)}
                  className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/30 px-3 py-2 text-[#f6f3ea]"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => setEditing(null)}
                className="px-4 py-2 rounded-xl bg-[#072017] text-xs text-[#9ec4b2]"
              >
                إلغاء
              </button>
              <button
                onClick={async () => {
                  await patchUser(editing.user_id, {
                    role: editing.role,
                    daily_quota: quotaInput.trim() ? Number(quotaInput) : null,
                    custom_rate_sec: rateInput.trim() ? Number(rateInput) : null,
                    ban_reason: banReason,
                  });
                  setEditing(null);
                }}
                className="px-4 py-2 rounded-xl bg-[#1ca675] text-xs font-bold text-white"
              >
                حفظ التغييرات
              </button>
            </div>
          </div>
        </div>
      )}
      {addingAdmin && (
        <div className="fixed inset-0 bg-black/65 flex items-center justify-center p-4 z-50">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              setErrorMsg("");
              try {
                await adminApi.createAdmin({
                  display_name: newAdminName.trim(),
                  email: newAdminEmail.trim(),
                  password: newAdminPass,
                });
                setAddingAdmin(false);
                setNewAdminName("");
                setNewAdminEmail("");
                setNewAdminPass("");
                onReload();
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "تعذر إنشاء حساب الإدارة.");
              } finally {
                setBusy(false);
              }
            }}
            className="card-glass gold-border rounded-2xl max-w-md w-full p-6 space-y-4"
          >
            <h3 className="text-base font-bold text-[#f6f3ea]">إضافة حساب مدير جديد للوحة التحكم</h3>
            <p className="text-xs text-[#8fb8a4]">
              تم إلغاء الحسابات العامة في التطبيق؛ يمكن إضافة مشرفي الإدارة هنا فقط بصلاحيات كاملة.
            </p>
            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-[#8fb8a4] mb-1">اسم المشرف</label>
                <input
                  required
                  minLength={2}
                  value={newAdminName}
                  onChange={(e) => setNewAdminName(e.target.value)}
                  className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/30 px-3 py-2 text-[#f6f3ea]"
                />
              </div>
              <div>
                <label className="block text-[#8fb8a4] mb-1">البريد الإلكتروني الحقيقي</label>
                <input
                  type="email"
                  required
                  dir="ltr"
                  value={newAdminEmail}
                  onChange={(e) => setNewAdminEmail(e.target.value)}
                  className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/30 px-3 py-2 text-[#f6f3ea]"
                />
              </div>
              <div>
                <label className="block text-[#8fb8a4] mb-1">كلمة المرور (10 أحرف على الأقل)</label>
                <input
                  type="password"
                  required
                  minLength={10}
                  dir="ltr"
                  value={newAdminPass}
                  onChange={(e) => setNewAdminPass(e.target.value)}
                  className="w-full rounded-xl bg-[#072017] border border-[#1ca675]/30 px-3 py-2 text-[#f6f3ea]"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setAddingAdmin(false)}
                className="px-4 py-2 rounded-xl bg-[#072017] text-xs text-[#9ec4b2]"
              >
                إلغاء
              </button>
              <button
                type="submit"
                disabled={busy}
                className="px-4 py-2 rounded-xl bg-[#1ca675] text-xs font-bold text-white disabled:opacity-50"
              >
                {busy ? "جاري الإنشاء..." : "إنشاء المدير"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
