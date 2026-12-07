"use client";

import { Activity, Award, Clock, Crown, ShieldAlert, Users } from "lucide-react";
import { OverviewStats, RemoteConfig } from "@/lib/api";

const MODE_LABELS: Record<string, string> = {
  merged: "تلاوة مدمجة",
  separate: "تلاوات منفصلة",
  rakahs: "كل ركعة كاملة",
  clean: "تنظيف الصوت",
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
  const cards = [
    {
      label: "إجمالي المستخدمين",
      value: overview.users_total,
      sub: `نشط اليوم: ${overview.users_24h} · VIP: ${overview.users_vip}`,
      icon: Users,
      accent: "text-[#1ca675]",
    },
    {
      label: "العمليات المكتملة",
      value: overview.jobs_completed,
      sub: `قيد التنفيذ: ${overview.jobs_active} · أخطاء: ${overview.jobs_failed}`,
      icon: Activity,
      accent: "text-[#d4af37]",
    },
    {
      label: "متوسط درجة النقاء",
      value: `${overview.avg_purity || 0}%`,
      sub: "محسوب فعلياً من عزل الضجيج والفواصل",
      icon: Award,
      accent: "text-emerald-300",
    },
    {
      label: "إجمالي الصوت المعالج",
      value: `${overview.total_audio_min} د`,
      sub: `إصدار التعلم الآلي: v${String(ml.version ?? 1)}`,
      icon: Clock,
      accent: "text-amber-300",
    },
  ];

  const modeEntries = Object.entries(overview.modes || {});
  const maxMode = Math.max(1, ...modeEntries.map(([, v]) => v));

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        {cards.map((c) => (
          <div key={c.label} className="card-glass rounded-2xl p-5 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs text-[#9ec4b2]">{c.label}</span>
              <c.icon className={`w-5 h-5 ${c.accent}`} />
            </div>
            <div className="text-3xl font-extrabold text-[#f6f3ea]">{c.value}</div>
            <div className="text-xs text-[#7da793]">{c.sub}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="card-glass rounded-2xl p-6 space-y-4">
          <h3 className="text-base font-bold text-[#f6f3ea] flex items-center gap-2">
            <Crown className="w-4 h-4 text-[#d4af37]" />
            توزيع أوضاع المعالجة
          </h3>
          {modeEntries.length === 0 ? (
            <p className="text-sm text-[#89b19e]">لا توجد عمليات مسجلة حتى الآن.</p>
          ) : (
            <div className="space-y-3">
              {modeEntries.map(([mode, count]) => (
                <div key={mode} className="space-y-1">
                  <div className="flex justify-between text-xs text-[#cce3d8]">
                    <span>{MODE_LABELS[mode] || mode}</span>
                    <span>{count} عملية</span>
                  </div>
                  <div className="h-2.5 rounded-full bg-[#061b14] overflow-hidden">
                    <div
                      className="h-full rounded-full bg-gradient-to-l from-[#1ca675] to-[#d4af37]"
                      style={{ width: `${Math.round((count / maxMode) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card-glass rounded-2xl p-6 space-y-4">
          <h3 className="text-base font-bold text-[#f6f3ea] flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-[#1ca675]" />
            حالة التحكم اللحظية بالتطبيق
          </h3>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div className="rounded-xl bg-[#072017] p-3.5 border border-[#1ca675]/20">
              <div className="text-xs text-[#89b19e]">وضع الصيانة</div>
              <div className={`font-bold mt-1 ${config.maintenance_mode ? "text-amber-400" : "text-emerald-400"}`}>
                {config.maintenance_mode ? "مفعّل الآن" : "التطبيق يعمل طبيعياً"}
              </div>
            </div>
            <div className="rounded-xl bg-[#072017] p-3.5 border border-[#1ca675]/20">
              <div className="text-xs text-[#89b19e]">أقل إصدار مطلوب</div>
              <div className="font-bold mt-1 text-[#f6f3ea]" dir="ltr">
                v{config.min_app_version} / v{config.latest_app_version}
              </div>
            </div>
            <div className="rounded-xl bg-[#072017] p-3.5 border border-[#1ca675]/20">
              <div className="text-xs text-[#89b19e]">استيراد يوتيوب والروابط</div>
              <div className="font-bold mt-1 text-[#f6f3ea]">{config.allow_youtube ? "مسموح" : "متوقف"}</div>
            </div>
            <div className="rounded-xl bg-[#072017] p-3.5 border border-[#1ca675]/20">
              <div className="text-xs text-[#89b19e]">المحظورون حالياً</div>
              <div className="font-bold mt-1 text-red-300">{overview.users_banned} حساب</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
