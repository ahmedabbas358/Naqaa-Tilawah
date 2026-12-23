"use client";

import { useState } from "react";
import { Brain, RefreshCw, Activity, RotateCcw, Sparkles } from "lucide-react";
import { adminApi } from "@/lib/api";

interface TaskMetric {
  accuracy?: number;
  precision?: number;
  recall?: number;
  f1?: number;
  real_samples?: number;
  total_samples?: number;
}

const HEAD_LABELS: Record<string, string> = {
  transition: "مصنّف التكبيرات والفواصل",
  rakah_boundary: "مكتشف حدود الركعات",
  fatiha_split: "محدّد نهاية الفاتحة بعد آمين",
};

function MetricBar({ label, value, colorClass }: { label: string; value?: number; colorClass: string }) {
  const pct = Math.max(0, Math.min(100, (value ?? 0) * 100));
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-[11px]">
        <span className="text-[#9ac3b0]">{label}</span>
        <span className="font-bold text-[#f7f4ec] tabular-nums">{pct.toFixed(1)}%</span>
      </div>
      <div className="h-1.5 rounded-full bg-[#041811] overflow-hidden border border-white/5">
        <div className={`h-full rounded-full ${colorClass}`} style={{ width: `${Math.max(4, pct)}%` }} />
      </div>
    </div>
  );
}

export default function MLTab({
  ml,
  onUpdated,
}: {
  ml: Record<string, unknown>;
  onUpdated: (next: Record<string, unknown>) => void;
}) {
  const [busy, setBusy] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [benchResults, setBenchResults] = useState<Array<{ name: string; ok: boolean; rakahs: number }>>([]);

  const metrics = (ml.metrics as Record<string, TaskMetric>) || {};
  const totalRealSamples = Object.values(HEAD_LABELS).length
    ? Object.keys(HEAD_LABELS).reduce((acc, k) => acc + (metrics[k]?.real_samples ?? 0), 0)
    : 0;

  return (
    <div className="space-y-5 animate-reveal">
      <div className="card-sanctuary-glow rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-[#f4df9b] font-bold">
            <Brain className="w-5 h-5" />
            <span>مركز التعلم الآلي الذاتي (v{String(ml.version ?? 1)})</span>
          </div>
          <p className="text-xs text-[#9ac3b0]">
            يدرّب النظام نفسه على بصمات تلاوات وتجارب المستخدمين المحفوظة في قاعدة البيانات.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="hidden md:inline-flex items-center gap-1.5 rounded-xl bg-[#041811]/80 border border-[#dfb953]/25 px-3 py-2 text-xs text-[#f4df9b] font-semibold">
            <Sparkles className="w-3.5 h-3.5" />
            عينات الخبرة الحية: {totalRealSamples}
          </span>
          <button
            disabled={!!busy}
            onClick={async () => {
              setBusy("retrain");
              setStatusMsg("");
              setErrorMsg("");
              try {
                const res = await adminApi.retrainMl();
                onUpdated(res.ml);
                setStatusMsg("تمت إعادة تدريب النماذج الثلاثة وحفظ الأوزان.");
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "تعذر إعادة تدريب النموذج.");
              } finally {
                setBusy("");
              }
            }}
            className="btn-emerald px-4 py-2 rounded-xl text-white text-xs font-bold flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy === "retrain" ? "animate-spin" : ""}`} />
            إعادة التدريب الآن
          </button>

          <button
            disabled={!!busy}
            onClick={async () => {
              setBusy("bench");
              setStatusMsg("");
              setErrorMsg("");
              try {
                const res = await adminApi.benchmarkMl();
                setBenchResults(res.results || []);
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "تعذر تنفيذ اختبار الموثوقية.");
              } finally {
                setBusy("");
              }
            }}
            className="card-glass border border-[#dfb953]/40 px-4 py-2 rounded-xl text-[#f4df9b] text-xs font-bold flex items-center gap-1.5 hover:border-[#dfb953]"
          >
            <Activity className="w-3.5 h-3.5" />
            اختبار الموثوقية (Benchmark)
          </button>

          <button
            disabled={!!busy}
            onClick={async () => {
              if (!confirm("إعادة بناء أوزان التعلم الآلي مع الاحتفاظ بعينات الخبرة المحفوظة؟")) return;
              setBusy("reset");
              setStatusMsg("");
              setErrorMsg("");
              try {
                const res = await adminApi.resetMl(false);
                onUpdated(res.ml);
                setStatusMsg("تمت إعادة بناء أوزان النموذج من البداية مع الحفاظ على عينات الخبرة.");
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "تعذر تصفير النموذج.");
              } finally {
                setBusy("");
              }
            }}
            className="rounded-xl bg-amber-500/15 hover:bg-amber-500/25 px-3 py-2 text-xs text-amber-200 font-bold flex items-center gap-1 border border-amber-500/25"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            تصفير الأوزان
          </button>

          <button
            disabled={!!busy}
            onClick={async () => {
              if (!confirm("تصفير شامل لحالة المصنع؟ سيؤدي ذلك إلى مسح جميع عينات الخبرة المتراكمة وإعادة ضبط النموذج بالكامل.")) return;
              setBusy("factory_reset");
              setStatusMsg("");
              setErrorMsg("");
              try {
                const res = await adminApi.resetMl(true);
                onUpdated(res.ml);
                setStatusMsg("تم التصفير الشامل وحذف عينات الخبرة القديمة والعودة لنسخة المصنع ✓");
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "تعذر التصفير الشامل.");
              } finally {
                setBusy("");
              }
            }}
            className="rounded-xl bg-rose-500/15 hover:bg-rose-500/25 px-3 py-2 text-xs text-rose-300 font-bold flex items-center gap-1 border border-rose-500/25"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            تصفير شامل
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="rounded-xl bg-emerald-500/15 border border-emerald-500/35 px-4 py-3 text-xs text-emerald-200 font-semibold">
          {statusMsg}
        </div>
      )}

      {errorMsg && (
        <div className="rounded-xl bg-rose-500/15 border border-rose-500/35 px-4 py-3 text-xs text-rose-200 font-semibold">
          {errorMsg}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {Object.entries(HEAD_LABELS).map(([k, title]) => {
          const m = metrics[k] || {};
          return (
            <div key={k} className="card-glass rounded-2xl p-5 space-y-4">
              <div className="flex items-start justify-between gap-2">
                <div className="font-bold text-sm text-[#f7f4ec] leading-snug">{title}</div>
                <span className="rounded-lg bg-[#041811] border border-[#dfb953]/25 px-2 py-0.5 text-[11px] font-bold text-[#f4df9b] tabular-nums shrink-0">
                  {((m.f1 ?? 0) * 100).toFixed(1)}% F1
                </span>
              </div>

              <div className="space-y-2.5">
                <MetricBar
                  label="درجة F1 التوازنية"
                  value={m.f1}
                  colorClass="bg-gradient-to-l from-[#f4df9b] to-[#dfb953]"
                />
                <MetricBar
                  label="الدقة الكلية (Accuracy)"
                  value={m.accuracy}
                  colorClass="bg-gradient-to-l from-[#66edb9] to-[#1db983]"
                />
                <MetricBar
                  label="الضبط (Precision)"
                  value={m.precision}
                  colorClass="bg-gradient-to-l from-[#4ce0a8] to-[#0f7751]"
                />
                <MetricBar
                  label="الاستدعاء (Recall)"
                  value={m.recall}
                  colorClass="bg-gradient-to-l from-[#38bdf8] to-[#0284c7]"
                />
              </div>

              <div className="pt-2 border-t border-white/10 grid grid-cols-2 gap-2 text-[11px]">
                <div className="rounded-lg bg-[#041811]/70 px-2.5 py-1.5">
                  <div className="text-[#8cb6a3]">عينات حقيقية</div>
                  <div className="font-bold text-[#4ce0a8] tabular-nums">{m.real_samples ?? 0}</div>
                </div>
                <div className="rounded-lg bg-[#041811]/70 px-2.5 py-1.5">
                  <div className="text-[#8cb6a3]">إجمالي التدريب</div>
                  <div className="font-bold text-[#f7f4ec] tabular-nums">{m.total_samples ?? 0}</div>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {benchResults.length > 0 && (
        <div className="card-glass rounded-2xl p-5 space-y-3">
          <h3 className="text-sm font-bold text-[#f4df9b]">نتائج اختبار التجارب الحية</h3>
          {benchResults.map((r) => (
            <div
              key={r.name}
              className="rounded-xl bg-[#051a13] px-4 py-3 border border-[#1db983]/20 flex items-center justify-between text-xs"
            >
              <span className="text-[#f7f4ec] font-semibold">{r.name}</span>
              <span className={r.ok ? "text-emerald-300 font-bold" : "text-rose-300 font-bold"}>
                {r.ok ? `ناجح (${r.rakahs} ركعات)` : "يحتاج مراجعة"}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
