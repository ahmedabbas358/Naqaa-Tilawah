"use client";

import { useState } from "react";
import { Check, Copy, Download, KeyRound, MessageSquare, Plus, Power, Search, Trash2 } from "lucide-react";
import { adminApi, LicenseKeyItem } from "@/lib/api";

export default function LicensesTab({
  licenses,
  onReload,
}: {
  licenses: LicenseKeyItem[];
  onReload: () => void;
}) {
  const [durationDays, setDurationDays] = useState(365);
  const [maxDevices, setMaxDevices] = useState(3);
  const [count, setCount] = useState(1);
  const [note, setNote] = useState("");
  const [customCode, setCustomCode] = useState("");
  const [search, setSearch] = useState("");
  const [filterMode, setFilterMode] = useState("all");
  const [busy, setBusy] = useState(false);
  const [busyCode, setBusyCode] = useState("");
  const [copiedCode, setCopiedCode] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");

  async function generateKeys(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setStatusMsg("");
    setErrorMsg("");
    try {
      const res = await adminApi.createLicenses({
        plan_name: durationDays <= 0 ? "lifetime" : durationDays <= 31 ? "monthly" : "yearly",
        duration_days: durationDays,
        max_devices: maxDevices,
        count: customCode.trim() ? 1 : count,
        note,
        custom_code: customCode.trim(),
      });
      setNote("");
      setCustomCode("");
      setStatusMsg(`تم إصدار ${res.licenses.length} مفتاح ترخيص برو بنجاح.`);
      onReload();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "تعذر إصدار مفتاح الترخيص.");
    } finally {
      setBusy(false);
    }
  }

  function exportCsv() {
    const header = "key_code,plan_name,duration_days,max_devices,redeemed_count,active,note\n";
    const rows = filtered
      .map((l) =>
        [
          l.key_code,
          l.plan_name,
          l.duration_days,
          l.max_devices,
          l.redeemed_count,
          l.active ? "active" : "disabled",
          `"${(l.note || "").replace(/"/g, '""')}"`,
        ].join(",")
      )
      .join("\n");
    const blob = new Blob([header + rows], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `naqaa_pro_licenses_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function copyActivationInvite(lic: LicenseKeyItem) {
    const durLabel = lic.duration_days <= 0 ? "مدى الحياة" : `${lic.duration_days} يوماً`;
    const msg =
      `🕌 تفعيل باقة «نقاء برو VIP»\n` +
      `━━━━━━━━━━━━━━\n` +
      `🔑 مفتاح الترخيص: ${lic.key_code}\n` +
      `⏳ الصلاحية: ${durLabel} (حتى ${lic.max_devices} أجهزة)\n\n` +
      `📱 للتطبيق: الإعدادات ← باقة نقاء برو VIP ← ألصق المفتاح.\n` +
      `🤖 لبوت تيليجرام: أرسل /vip ${lic.key_code}`;
    navigator.clipboard?.writeText(msg);
    setCopiedCode(`invite:${lic.key_code}`);
    setTimeout(() => setCopiedCode(""), 2200);
  }

  const filtered = licenses.filter((l) => {
    if (filterMode === "active" && !l.active) return false;
    if (filterMode === "disabled" && l.active) return false;
    if (filterMode === "full" && l.redeemed_count < l.max_devices) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      return (
        l.key_code.toLowerCase().includes(q) ||
        (l.note || "").toLowerCase().includes(q) ||
        l.plan_name.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="space-y-5 animate-reveal">
      <form onSubmit={generateKeys} className="card-sanctuary-glow rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-[#f4df9b] font-bold">
            <KeyRound className="w-5 h-5" />
            <span>مولّد مفاتيح وتراخيص باقة «نقاء برو VIP» وباقات المساجد (B2B)</span>
          </div>
          {licenses.length > 0 && (
            <button
              type="button"
              onClick={exportCsv}
              className="rounded-xl bg-[#051a13] border border-[#dfb953]/35 px-3 py-1.5 text-xs font-bold text-[#f4df9b] hover:border-[#dfb953] flex items-center gap-1.5"
            >
              <Download className="w-3.5 h-3.5" />
              تصدير CSV
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 text-xs">
          <div>
            <label className="block text-[#9ac3b0] mb-1">مدة الصلاحية</label>
            <select
              value={durationDays}
              onChange={(e) => setDurationDays(Number(e.target.value))}
              className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec]"
            >
              <option value={30}>شهر واحد (30 يوماً)</option>
              <option value={365}>سنة كاملة (365 يوماً)</option>
              <option value={0}>مدى الحياة (دائم)</option>
            </select>
          </div>
          <div>
            <label className="block text-[#9ac3b0] mb-1">الأجهزة المسموحة</label>
            <input
              type="number"
              min={1}
              max={500}
              value={maxDevices}
              onChange={(e) => setMaxDevices(Number(e.target.value))}
              className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec]"
            />
          </div>
          <div>
            <label className="block text-[#9ac3b0] mb-1">عدد المفاتيح</label>
            <input
              type="number"
              min={1}
              max={25}
              disabled={customCode.trim().length > 0}
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
              className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec] disabled:opacity-45"
            />
          </div>
          <div>
            <label className="block text-[#9ac3b0] mb-1">رمز مخصص B2B (اختياري)</label>
            <input
              dir="ltr"
              value={customCode}
              onChange={(e) => setCustomCode(e.target.value.toUpperCase())}
              placeholder="NQ-MASJID-2026"
              className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f4df9b] font-mono"
            />
          </div>
          <div className="lg:col-span-2">
            <label className="block text-[#9ac3b0] mb-1">ملاحظة (اسم العميل / المسجد / الدفعة)</label>
            <div className="flex gap-2">
              <input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="مثال: جامع التقوى أو عميل #104"
                className="flex-1 rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec]"
              />
              <button
                type="submit"
                disabled={busy}
                className="btn-emerald px-4 py-2 rounded-xl text-white font-bold flex items-center gap-1 whitespace-nowrap"
              >
                <Plus className="w-4 h-4" />
                إصدار
              </button>
            </div>
          </div>
        </div>

        {statusMsg && (
          <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/35 px-4 py-2 text-xs text-emerald-200 font-semibold">
            {statusMsg}
          </div>
        )}
        {errorMsg && (
          <div className="rounded-xl bg-rose-500/15 border border-rose-400/35 px-4 py-2 text-xs text-rose-200 font-semibold">
            {errorMsg}
          </div>
        )}
      </form>

      {/* Filter & Search Bar */}
      <div className="card-glass rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-4 h-4 text-[#8cb6a3] absolute right-3 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="بحث برمز الترخيص أو الملاحظة..."
            className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 pr-9 pl-3 py-2 text-xs text-[#f7f4ec]"
          />
        </div>
        <div className="flex flex-wrap gap-2">
          {[
            { id: "all", label: "الكل" },
            { id: "active", label: "فعّال" },
            { id: "full", label: "مكتمل الأجهزة" },
            { id: "disabled", label: "موقوف" },
          ].map((f) => (
            <button
              key={f.id}
              onClick={() => setFilterMode(f.id)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition ${
                filterMode === f.id
                  ? "bg-[#1ca675] text-white"
                  : "bg-[#051a13] text-[#9ac3b0] border border-[#1db983]/20"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      <div className="card-glass rounded-2xl overflow-x-auto">
        <table className="w-full text-right text-xs">
          <thead>
            <tr className="border-b border-[#dfb953]/15 text-[#8cb6a3] bg-[#041811]/55">
              <th className="p-3.5">رمز الترخيص</th>
              <th className="p-3.5">المدة</th>
              <th className="p-3.5">الأجهزة المفعّلة</th>
              <th className="p-3.5">الملاحظة</th>
              <th className="p-3.5">الحالة</th>
              <th className="p-3.5">تحكم</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1db983]/10">
            {filtered.map((lic) => (
              <tr key={lic.key_code} className="hover:bg-[#0d2f23]/45">
                <td className="p-3.5 font-mono font-bold text-[#f4df9b]" dir="ltr">
                  <div className="flex items-center justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard?.writeText(lic.key_code);
                        setCopiedCode(lic.key_code);
                        setTimeout(() => setCopiedCode(""), 1800);
                      }}
                      className="text-[#9ac3b0] hover:text-white"
                      title="نسخ الرمز فقط"
                    >
                      {copiedCode === lic.key_code ? (
                        <Check className="w-3.5 h-3.5 text-emerald-300" />
                      ) : (
                        <Copy className="w-3.5 h-3.5" />
                      )}
                    </button>
                    <span>{lic.key_code}</span>
                  </div>
                </td>
                <td className="p-3.5 text-[#f7f4ec]">
                  {lic.duration_days <= 0 ? "مدى الحياة" : `${lic.duration_days} يوماً`}
                </td>
                <td className="p-3.5 text-[#4ce0a8] font-bold tabular-nums">
                  {lic.redeemed_count} / {lic.max_devices}
                </td>
                <td className="p-3.5 text-[#9ac3b0]">{lic.note || "—"}</td>
                <td className="p-3.5">
                  <span
                    className={`px-2.5 py-1 rounded-full text-[11px] font-bold ${
                      lic.active
                        ? "bg-emerald-500/20 text-emerald-300"
                        : "bg-rose-500/20 text-rose-300"
                    }`}
                  >
                    {lic.active ? "فعّال" : "موقوف"}
                  </span>
                </td>
                <td className="p-3.5 flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => copyActivationInvite(lic)}
                    className="p-1.5 rounded-lg bg-[#051a13] border border-[#1db983]/25 text-sky-300 hover:border-sky-400"
                    title="نسخ رسالة التفعيل جاهزة للعميل"
                  >
                    {copiedCode === `invite:${lic.key_code}` ? (
                      <Check className="w-3.5 h-3.5 text-emerald-300" />
                    ) : (
                      <MessageSquare className="w-3.5 h-3.5" />
                    )}
                  </button>
                  <button
                    disabled={busyCode === lic.key_code}
                    onClick={async () => {
                      setBusyCode(lic.key_code);
                      setErrorMsg("");
                      try {
                        await adminApi.toggleLicense(lic.key_code, !lic.active);
                        onReload();
                      } catch (err) {
                        setErrorMsg(err instanceof Error ? err.message : "تعذر تحديث حالة المفتاح.");
                      } finally {
                        setBusyCode("");
                      }
                    }}
                    className="p-1.5 rounded-lg bg-[#051a13] border border-[#1db983]/25 text-[#f4df9b] disabled:opacity-50"
                    title={lic.active ? "تعطيل" : "تفعيل"}
                  >
                    <Power className="w-3.5 h-3.5" />
                  </button>
                  <button
                    disabled={busyCode === lic.key_code}
                    onClick={async () => {
                      if (!confirm(`حذف المفتاح ${lic.key_code}؟`)) return;
                      setBusyCode(lic.key_code);
                      setErrorMsg("");
                      try {
                        await adminApi.deleteLicense(lic.key_code);
                        onReload();
                      } catch (err) {
                        setErrorMsg(err instanceof Error ? err.message : "تعذر حذف المفتاح.");
                      } finally {
                        setBusyCode("");
                      }
                    }}
                    className="p-1.5 rounded-lg text-rose-300 hover:bg-rose-500/15 disabled:opacity-50"
                    title="حذف"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={6} className="p-8 text-center text-[#8cb6a3]">
                  لا توجد مفاتيح مطابقة للبحث الحالي.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
