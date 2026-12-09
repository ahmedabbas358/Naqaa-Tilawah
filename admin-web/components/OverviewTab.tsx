"use client";

import { Users, CheckCircle2, Sparkles, Clock, Gauge, Activity, Download } from "lucide-react";
import { OverviewStats, RemoteConfig } from "@/lib/api";

const MODE_AR: Record<string, string> = {
  merged: "تلاوة مدمجة",
  separate: "تلاوات منفصلة",
  rakahs: "كل ركعة كاملة",
  clean: "تنظيف الصوت فقط",
};

export default function OverviewTab({
  overview,
  config,
  ml,
}: {
  overview: OverviewStats;
  config: RemoteConfig;
  ml: Record<string, unknown>;
}) {
  const purity = Math.max(0, Math.min(100, Math.round(overview.avg_purity || 0)));
  const radius = 44;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - purity / 100);

  function exportOverviewReport() {
    const payload = {
      generated_at: new Date().toISOString(),
      overview,
      runtime_policy: {
        maintenance_mode: config.maintenance_mode,
        default_output_format: config.default_output_format || "mp3",
        monetization_enabled: Boolean(config.monetization_enabled),
        payments_frozen: Boolean(config.payments_frozen),
        bot_enabled: config.bot_enabled !== false,
        allow_youtube: config.allow_youtube,
      },
      ml_summary: ml,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `naqaa_overview_${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const cards = [
    {
      label: "إجمالي المستخدمين",
      value: overview.users_total,
      sub: `تطبيق: ${overview.users_app ?? overview.users_total} · تيليجرام: ${overview.users_telegram ?? 0} · VIP: ${overview.users_vip} (تراخيص: ${overview.licenses_redeemptions ?? 0})`,
      icon: Users,
      accent: "from-[#1db983] to-[#0f7751]",
    },
    {
      label: "المعالجات المكتملة",
      value: overview.jobs_completed,
      sub: `قيد التنفيذ: ${overview.jobs_active} · أخطاء: ${overview.jobs_failed}`,
      icon: CheckCircle2,
      accent: "from-[#4ce0a8] to-[#12704e]",
    },
    {
      label: "متوسط النقاء الصوتي",
      value: `${purity}%`,
      sub: `إجمالي العمليات: ${overview.jobs_total}`,
      icon: Sparkles,
      accent: "from-[#dfb953] to-[#9a7218]",
    },
    {
      label: "دقائق التلاوة المعالجة",
      value: `${overview.total_audio_min} د`,
      sub: `إصدار التعلم الآلي: v${String(ml.version ?? 1)}`,
      icon: Clock,
      accent: "from-[#38bdf8] to-[#0284c7]",
    },
  ];

  const modeEntries = Object.entries(overview.modes || {});
  const maxMode = Math.max(1, ...modeEntries.map(([, v]) => v));

  return (
    <div className="space-y-6 animate-reveal">
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {cards.map((c) => (
          <div
            key={c.label}
            className="card-glass rounded-2xl p-5 flex flex-col justify-between gap-3 hover:border-[#dfb953]/45 transition"
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[#9ac3b0]">{c.label}</span>
              <div className={`w-9 h-9 rounded-xl bg-gradient-to-br ${c.accent} flex items-center justify-center shadow-md`}>
                <c.icon className="w-4 h-4 text-white" />
              </div>
            </div>
            <div className="text-3xl font-extrabold text-[#f7f4ec] tabular-nums">{c.value}</div>
            <div className="text-xs text-[#8cb6a3]">{c.sub}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Interactive Purity Radial Sanctuary Gauge */}
        <div className="lg:col-span-4 card-sanctuary-glow rounded-2xl p-6 flex flex-col items-center justify-between gap-4 text-center">
          <div className="flex items-center gap-2 text-xs font-bold text-[#f4df9b]">
            <Gauge className="w-4 h-4" />
            <span>مؤشر جودة التنقية الإجمالي</span>
          </div>

          <div className="relative w-32 h-32 flex items-center justify-center">
            <svg viewBox="0 0 110 110" className="w-full h-full -rotate-90">
              <defs>
                <linearGradient id="naqaaPurityGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stopColor="#66edb9" />
                  <stop offset="55%" stopColor="#1db983" />
                  <stop offset="100%" stopColor="#dfb953" />
                </linearGradient>
              </defs>
              <circle
                cx="55"
                cy="55"
                r={radius}
                fill="none"
                stroke="rgba(223,185,83,0.14)"
                strokeWidth="10"
              />
              <circle
                cx="55"
                cy="55"
                r={radius}
                fill="none"
                stroke="url(#naqaaPurityGrad)"
                strokeWidth="10"
                strokeLinecap="round"
                strokeDasharray={circumference}
                strokeDashoffset={dashOffset}
                className="transition-all duration-700"
              />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-2xl font-extrabold text-[#f7f4ec] tabular-nums">{purity}%</span>
              <span className="text-[10px] text-[#9ac3b0]">نقاء صوتي</span>
            </div>
          </div>

          <div className="w-full grid grid-cols-2 gap-2 text-xs">
            <div className="rounded-xl bg-[#041811]/70 border border-[#dfb953]/20 py-2 px-3">
              <div className="text-[#8cb6a3]">مكتملة</div>
              <div className="font-bold text-[#4ce0a8] tabular-nums">{overview.jobs_completed}</div>
            </div>
            <div className="rounded-xl bg-[#041811]/70 border border-[#dfb953]/20 py-2 px-3">
              <div className="text-[#8cb6a3]">مُتعثّرة</div>
              <div className="font-bold text-rose-300 tabular-nums">{overview.jobs_failed}</div>
            </div>
          </div>
        </div>

        {/* Mode Distribution */}
        <div className="lg:col-span-4 card-glass rounded-2xl p-6 space-y-4">
          <h3 className="text-sm font-bold text-[#f4df9b] flex items-center gap-2">
            <Activity className="w-4 h-4" />
            <span>توزيع أنماط المعالجة المستخدمة</span>
          </h3>
          {modeEntries.length === 0 ? (
            <p className="text-xs text-[#8cb6a3]">لا توجد معالجات مسجلة حتى الآن.</p>
          ) : (
            <div className="space-y-3.5">
              {modeEntries.map(([mode, count]) => (
                <div key={mode} className="space-y-1.5">
                  <div className="flex justify-between text-xs">
                    <span className="text-[#f7f4ec] font-semibold">{MODE_AR[mode] || mode}</span>
                    <span className="text-[#f4df9b] font-bold tabular-nums">{count}</span>
                  </div>
                  <div className="h-2.5 rounded-full bg-[#041811] overflow-hidden border border-[#dfb953]/15">
                    <div
                      className="h-full rounded-full bg-gradient-to-l from-[#dfb953] via-[#1db983] to-[#0f7751]"
                      style={{ width: `${Math.max(8, Math.round((count / maxMode) * 100))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* System Health */}
        <div className="lg:col-span-4 card-glass rounded-2xl p-6 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-[#f4df9b]">الحالة الحية للتطبيق</h3>
            <button
              type="button"
              onClick={exportOverviewReport}
              className="rounded-lg bg-[#0b3828] border border-[#dfb953]/35 px-2.5 py-1 text-[11px] font-bold text-[#f4df9b] hover:bg-[#104934] flex items-center gap-1"
            >
              <Download className="w-3.5 h-3.5" />
              تصدير التقرير JSON
            </button>
          </div>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div className="rounded-xl bg-[#051a13] p-3.5 border border-[#1db983]/20">
              <div className="text-xs text-[#8cb6a3]">وضع الصيانة</div>
              <div className={`font-bold mt-1 text-xs ${config.maintenance_mode ? "text-amber-400" : "text-emerald-400"}`}>
                {config.maintenance_mode ? "مفعّل الآن" : "التطبيق يعمل طبيعياً"}
              </div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3.5 border border-[#1db983]/20">
              <div className="text-xs text-[#8cb6a3]">أدنى إصدار / الأحدث</div>
              <div className="font-bold mt-1 text-[#f7f4ec] text-xs tabular-nums" dir="ltr">
                v{config.min_app_version} / v{config.latest_app_version}
              </div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3.5 border border-[#1db983]/20">
              <div className="text-xs text-[#8cb6a3]">بوت تيليجرام وجلب يوتيوب</div>
              <div className="font-bold mt-1 text-[#f7f4ec] text-xs">
                {config.bot_enabled !== false ? "البوت نشط" : "البوت متوقف"} · {config.allow_youtube ? "يوتيوب ✓" : "يوتيوب ✗"}
              </div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3.5 border border-[#1db983]/20">
              <div className="text-xs text-[#8cb6a3]">المحظورون / التصدير</div>
              <div className="font-bold mt-1 text-rose-300 text-xs tabular-nums">
                {overview.users_banned} محظور · {(config.default_output_format || "mp3").toUpperCase()}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
