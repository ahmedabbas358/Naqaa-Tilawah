"use client";

import { useState } from "react";
import { Trash2 } from "lucide-react";
import { adminApi, AppJob } from "@/lib/api";

const STATUS_STYLE: Record<string, string> = {
  completed: "bg-emerald-500/20 text-emerald-300",
  processing: "bg-amber-500/20 text-amber-300",
  queued: "bg-sky-500/20 text-sky-300",
  failed: "bg-red-500/20 text-red-300",
  canceled: "bg-zinc-500/20 text-zinc-300",
};

export default function JobsTab({
  jobs,
  statusFilter,
  onFilterChange,
  onReload,
}: {
  jobs: AppJob[];
  statusFilter: string;
  onFilterChange: (s: string) => void;
  onReload: () => void;
}) {
  const [errorMsg, setErrorMsg] = useState("");
  return (
    <div className="space-y-4">
      {errorMsg && (
        <div className="rounded-xl bg-red-500/15 border border-red-400/35 px-4 py-2.5 text-xs text-red-200">
          {errorMsg}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {[
          { id: "all", label: "الكل" },
          { id: "completed", label: "مكتملة" },
          { id: "processing", label: "قيد المعالجة" },
          { id: "failed", label: "أخطاء" },
        ].map((f) => (
          <button
            key={f.id}
            onClick={() => onFilterChange(f.id)}
            className={`px-3.5 py-1.5 rounded-xl text-xs font-semibold ${
              statusFilter === f.id
                ? "bg-[#1ca675] text-white"
                : "card-glass text-[#a6c9b8]"
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="card-glass rounded-2xl overflow-x-auto">
        <table className="w-full text-right text-xs">
          <thead>
            <tr className="border-b border-[#1ca675]/20 text-[#8fb8a4]">
              <th className="p-3.5">العنوان / المعرف</th>
              <th className="p-3.5">الوضع</th>
              <th className="p-3.5">الركعات / النقاء</th>
              <th className="p-3.5">التقييم</th>
              <th className="p-3.5">الحالة</th>
              <th className="p-3.5">حذف</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1ca675]/10">
            {jobs.map((j) => (
              <tr key={j.job_id} className="hover:bg-[#103629]/35">
                <td className="p-3.5">
                  <div className="font-bold text-[#f6f3ea]">{j.title}</div>
                  <div className="text-[11px] text-[#7da793]" dir="ltr">
                    {j.job_id} · {j.engine_used || j.source_type}
                  </div>
                </td>
                <td className="p-3.5 text-[#cce3d8]">{j.mode}</td>
                <td className="p-3.5 text-[#cce3d8]">
                  {j.rakahs_detected} ركعة · {j.purity_score}%
                </td>
                <td className="p-3.5 text-[#d4af37]">{j.feedback || "-"}</td>
                <td className="p-3.5">
                  <span className={`px-2.5 py-1 rounded-full text-[11px] font-bold ${STATUS_STYLE[j.status] || ""}`}>
                    {j.status} {j.progress < 100 && j.status === "processing" ? `(${j.progress}%)` : ""}
                  </span>
                  {j.error_msg && <div className="text-[11px] text-red-300 mt-1">{j.error_msg}</div>}
                </td>
                <td className="p-3.5">
                  <button
                    onClick={async () => {
                      setErrorMsg("");
                      try {
                        await adminApi.deleteJob(j.job_id);
                        onReload();
                      } catch (err) {
                        setErrorMsg(err instanceof Error ? err.message : "تعذر حذف العملية.");
                      }
                    }}
                    className="p-1.5 rounded-lg text-red-300 hover:bg-red-500/15"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
