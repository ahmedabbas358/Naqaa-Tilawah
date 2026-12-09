"use client";

import { useState } from "react";
import { Check, Copy, KeyRound, Plus, Power, Trash2 } from "lucide-react";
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
  const [busy, setBusy] = useState(false);
  const [copiedCode, setCopiedCode] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  async function generateKeys(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setStatusMsg("");
    try {
      const res = await adminApi.createLicenses({
        plan_name: durationDays <= 0 ? "lifetime" : durationDays <= 31 ? "monthly" : "yearly",
        duration_days: durationDays,
        max_devices: maxDevices,
        count,
        note,
      });
      setNote("");
      setStatusMsg(`تم إصدار ${res.licenses.length} مفتاح ترخيص برو بنجاح.`);
      onReload();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5 animate-reveal">
      <form onSubmit={generateKeys} className="card-sanctuary-glow rounded-2xl p-5 space-y-4">
        <div className="flex items-center gap-2 text-[#f4df9b] font-bold">
          <KeyRound className="w-5 h-5" />
          <span>مولّد مفاتيح وتراخيص باقة «نقاء برو VIP»</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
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
            <label className="block text-[#9ac3b0] mb-1">الحد الأقصى للأجهزة</label>
            <input
              type="number"
              min={1}
              max={100}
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
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
              className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec]"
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
      </form>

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
            {licenses.map((lic) => (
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
                      title="نسخ"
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
                    onClick={async () => {
                      await adminApi.toggleLicense(lic.key_code, !lic.active);
                      onReload();
                    }}
                    className="p-1.5 rounded-lg bg-[#051a13] border border-[#1db983]/25 text-[#f4df9b]"
                    title={lic.active ? "تعطيل" : "تفعيل"}
                  >
                    <Power className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={async () => {
                      if (!confirm(`حذف المفتاح ${lic.key_code}؟`)) return;
                      await adminApi.deleteLicense(lic.key_code);
                      onReload();
                    }}
                    className="p-1.5 rounded-lg text-rose-300 hover:bg-rose-500/15"
                    title="حذف"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </td>
              </tr>
            ))}
            {licenses.length === 0 && (
              <tr>
                <td colSpan={6} className="p-8 text-center text-[#8cb6a3]">
                  لم يتم إصدار مفاتيح ترخيص بعد. استخدم النموذج أعلاه لإصدار أول مفتاح.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
