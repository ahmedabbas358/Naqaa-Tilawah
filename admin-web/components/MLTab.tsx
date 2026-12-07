"use client";

import { useState } from "react";
import { Brain, Play, RefreshCw, RotateCcw } from "lucide-react";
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

export default function MLTab({
  ml,
  onUpdated,
}: {
  ml: Record<string, unknown>;
  onUpdated: (next: Record<string, unknown>) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [benchResults, setBenchResults] = useState<Array<{ name: string; ok: boolean; rakahs: number; surah_dur: number[] }>>([]);
  const [message, setMessage] = useState("");
  const [errorMsg, setErrorMsg] = useState("");

  const metrics = (ml.metrics as Record<string, TaskMetric>) || {};

  return (
    <div className="space-y-6">
      <div className="card-glass rounded-2xl p-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-[#f6f3ea] flex items-center gap-2">
            <Brain className="w-5 h-5 text-[#d4af37]" />
            مركز التعلم الآلي الذاتي (v{String(ml.version ?? 1)})
          </h2>
          <p className="text-xs text-[#8fb8a4] mt-1">
            يتعلم النموذج تلقائياً من تقييمات مستخدمي التطبيق ويختبر نفسه قبل اعتماد الأوزان الجديدة.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setMessage("");
              setErrorMsg("");
              try {
                const res = await adminApi.retrainMl();
                onUpdated(res.ml);
                setMessage("تمت إعادة التدريب وتقييم الأداء بنجاح.");
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "تعذر إعادة التدريب.");
              } finally {
                setBusy(false);
              }
            }}
            className="rounded-xl bg-[#1ca675] px-4 py-2 text-xs font-bold text-white flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            إعادة التدريب الآن
          </button>

          <button
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setErrorMsg("");
              try {
                const res = await adminApi.benchmarkMl();
                setBenchResults(res.results || []);
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "تعذر تشغيل الاختبار الحي.");
              } finally {
                setBusy(false);
              }
            }}
            className="rounded-xl bg-[#072017] border border-[#d4af37]/40 px-4 py-2 text-xs font-bold text-[#d4af37] flex items-center gap-1.5"
          >
            <Play className="w-3.5 h-3.5" />
            تشغيل اختبار حي
          </button>

          <button
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setErrorMsg("");
              try {
                const res = await adminApi.resetMl();
                onUpdated(res.ml);
                setMessage("تمت استعادة الأوزان المبدئية الموثوقة.");
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "تعذر استعادة الأوزان.");
              } finally {
                setBusy(false);
              }
            }}
            className="rounded-xl bg-[#072017] border border-red-400/35 px-4 py-2 text-xs font-bold text-red-300 flex items-center gap-1.5"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            استعادة الافتراضي
          </button>
        </div>
      </div>

      {message && (
        <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/35 px-4 py-2.5 text-xs text-emerald-200">
          {message}
        </div>
      )}

      {errorMsg && (
        <div className="rounded-xl bg-red-500/15 border border-red-400/35 px-4 py-2.5 text-xs text-red-200">
          {errorMsg}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {Object.entries(HEAD_LABELS).map(([k, title]) => {
          const m = metrics[k] || {};
          return (
            <div key={k} className="card-glass rounded-2xl p-5 space-y-3">
              <div className="font-bold text-sm text-[#f6f3ea]">{title}</div>
              <div className="text-3xl font-extrabold text-[#1ca675]">
                {((m.f1 ?? 0) * 100).toFixed(1)}% <span className="text-xs text-[#8fb8a4] font-normal">F1</span>
              </div>
              <div className="text-xs text-[#9ec4b2] space-y-1">
                <div>الدقة (Accuracy): {((m.accuracy ?? 0) * 100).toFixed(1)}%</div>
                <div>عينات حقيقية من التجارب: {m.real_samples ?? 0}</div>
                <div>إجمالي بيانات التدريب: {m.total_samples ?? 0}</div>
              </div>
            </div>
          );
        })}
      </div>

      {benchResults.length > 0 && (
        <div className="card-glass rounded-2xl p-5 space-y-3">
          <h3 className="text-sm font-bold text-[#f6f3ea]">نتائج اختبار التجارب الحية</h3>
          {benchResults.map((r) => (
            <div
              key={r.name}
              className="rounded-xl bg-[#072017] px-4 py-3 border border-[#1ca675]/20 flex items-center justify-between text-xs"
            >
              <span className="text-[#f6f3ea] font-semibold">{r.name}</span>
              <span className={r.ok ? "text-emerald-300 font-bold" : "text-red-300 font-bold"}>
                {r.ok ? `ناجح (${r.rakahs} ركعات)` : "يحتاج مراجعة"}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
