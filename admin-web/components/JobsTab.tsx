"use client";

import React, { useState } from "react";
import { Trash2, Search, ChevronDown, ChevronUp, Volume2, Download } from "lucide-react";
import { adminApi, AppJob, resolveApiUrl } from "@/lib/api";

const STATUS_STYLE: Record<string, string> = {
  completed: "bg-emerald-500/20 text-emerald-300 border border-emerald-400/25",
  processing: "bg-amber-500/20 text-amber-300 border border-amber-400/25",
  queued: "bg-sky-500/20 text-sky-300 border border-sky-400/25",
  failed: "bg-rose-500/20 text-rose-300 border border-rose-400/25",
  canceled: "bg-zinc-500/20 text-zinc-300 border border-zinc-400/25",
};

const SOURCE_LABELS: Record<string, string> = {
  youtube_local: "يوتيوب محلي (تطبيق)",
  youtube: "يوتيوب (خادم)",
  url: "رابط مباشر (تطبيق)",
  file: "ملف صوتي (تطبيق)",
  telegram_file: "بوت تيليجرام (ملف)",
  telegram_youtube: "بوت تيليجرام (يوتيوب)",
  telegram_url: "بوت تيليجرام (رابط)",
};

interface JobSegment {
  rakah?: number;
  surah?: string;
  fatiha_start_sec?: number | null;
  fatiha_end_sec?: number | null;
  surah_start_sec?: number | null;
  surah_end_sec?: number | null;
}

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
  const [busyId, setBusyId] = useState("");
  const [query, setQuery] = useState("");
  const [expandedId, setExpandedId] = useState<string>("");
  const [errorMsg, setErrorMsg] = useState("");

  const visibleJobs = jobs.filter((j) => {
    if (!query.trim()) return true;
    const q = query.trim().toLowerCase();
    return (
      j.title.toLowerCase().includes(q) ||
      j.job_id.toLowerCase().includes(q) ||
      j.user_id.toLowerCase().includes(q) ||
      j.surahs.some((s) => s.toLowerCase().includes(q))
    );
  });

  return (
    <div className="space-y-4 animate-reveal">
      <div className="flex flex-wrap items-center justify-between gap-3">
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
              className={`px-3.5 py-2 rounded-xl text-xs font-bold transition ${
                statusFilter === f.id
                  ? "bg-gradient-to-l from-[#1db983] to-[#0f7751] text-white border border-[#f4df9b]/35 shadow"
                  : "card-glass text-[#9ac3b0] hover:border-[#dfb953]/35"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>

        <div className="relative min-w-[220px] flex-1 sm:flex-initial">
          <Search className="w-4 h-4 text-[#8cb6a3] absolute right-3 top-1/2 -translate-y-1/2" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="بحث بالعنوان، السورة، أو المعرّف..."
            className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 pr-9 pl-3 py-2 text-xs text-[#f7f4ec] focus:outline-none focus:border-[#dfb953]"
          />
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl bg-rose-500/15 border border-rose-500/35 px-4 py-2.5 text-xs text-rose-200 font-semibold">
          {errorMsg}
        </div>
      )}

      <div className="card-glass rounded-2xl overflow-x-auto">
        <table className="w-full text-right text-sm">
          <thead>
            <tr className="border-b border-[#dfb953]/15 text-xs text-[#8cb6a3] bg-[#041811]/55">
              <th className="p-3.5">التلاوة</th>
              <th className="p-3.5">النمط / المصدر</th>
              <th className="p-3.5">الركعات والنقاء</th>
              <th className="p-3.5">الحالة</th>
              <th className="p-3.5">التغذية</th>
              <th className="p-3.5">إجراءات</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1db983]/10">
            {visibleJobs.map((j) => {
              const isOpen = expandedId === j.job_id;
              const analysis = (j.analysis || {}) as Record<string, unknown>;
              const snrDb = typeof analysis.snr_db === "number" ? analysis.snr_db : null;
              const keptSec = typeof analysis.kept_sec === "number" ? analysis.kept_sec : null;
              const removedSec = typeof analysis.removed_sec === "number" ? analysis.removed_sec : null;
              const segments = Array.isArray(analysis.segments) ? (analysis.segments as JobSegment[]) : [];
              const firstFile = j.output_files && j.output_files.length > 0 ? j.output_files[0] : null;
              const audioUrl = firstFile
                ? resolveApiUrl(firstFile.blob_url || firstFile.stream_path || `/api/v1/files/${j.job_id}/${firstFile.filename}`)
                : "";

              return (
                <React.Fragment key={j.job_id}>
                  <tr className="hover:bg-[#0d2f23]/45 transition-colors">
                    <td className="p-3.5">
                      <div className="font-bold text-[#f7f4ec]">{j.title}</div>
                      <div className="text-[11px] text-[#8cb6a3]" dir="ltr">
                        {j.job_id} · {j.user_id}
                      </div>
                    </td>
                    <td className="p-3.5 text-xs text-[#b5d6c6]">
                      <div>{j.mode}</div>
                      <div className="text-[11px] text-[#8cb6a3]">
                        {SOURCE_LABELS[j.source_type] || j.source_type}
                      </div>
                    </td>
                    <td className="p-3.5 text-xs">
                      <div className="font-bold text-[#f4df9b] tabular-nums">{j.rakahs_detected} ركعة</div>
                      <div className="text-[#4ce0a8] tabular-nums">نقاء {j.purity_score}%</div>
                    </td>
                    <td className="p-3.5">
                      <span className={`px-2.5 py-1 rounded-full text-[11px] font-bold ${STATUS_STYLE[j.status] || ""}`}>
                        {j.status} {j.progress < 100 && j.status === "processing" ? `(${j.progress}%)` : ""}
                      </span>
                      {j.error_msg && <div className="text-[11px] text-rose-300 mt-1 max-w-xs">{j.error_msg}</div>}
                    </td>
                    <td className="p-3.5 text-xs text-[#9ac3b0]">{j.feedback || "—"}</td>
                    <td className="p-3.5">
                      <div className="flex items-center gap-1.5">
                        <button
                          onClick={() => setExpandedId(isOpen ? "" : j.job_id)}
                          className="rounded-lg bg-[#051a13] border border-[#dfb953]/25 px-2.5 py-1.5 text-[11px] font-bold text-[#f4df9b] hover:border-[#dfb953] flex items-center gap-1"
                        >
                          {isOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                          التفاصيل
                        </button>
                        <button
                          disabled={busyId === j.job_id}
                          onClick={async () => {
                            if (!confirm("حذف هذه المعالجة وملفاتها؟")) return;
                            setBusyId(j.job_id);
                            setErrorMsg("");
                            try {
                              await adminApi.deleteJob(j.job_id);
                              onReload();
                            } catch (err) {
                              setErrorMsg(err instanceof Error ? err.message : "تعذر حذف المعالجة.");
                            } finally {
                              setBusyId("");
                            }
                          }}
                          className="p-2 rounded-lg text-rose-300 hover:bg-rose-500/15"
                          title="حذف"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </td>
                  </tr>

                  {isOpen && (
                    <tr className="bg-[#041710]/90">
                      <td colSpan={6} className="p-4 border-t border-[#dfb953]/20">
                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 text-xs">
                          <div className="space-y-2">
                            <div className="font-bold text-[#f4df9b]">المعايير الهندسية</div>
                            <div className="grid grid-cols-2 gap-2">
                              <div className="rounded-xl bg-[#072017] p-2.5 border border-[#1db983]/15">
                                <div className="text-[#8cb6a3]">الإشارة للضجيج (SNR)</div>
                                <div className="font-bold text-[#4ce0a8] mt-0.5 tabular-nums">
                                  {snrDb !== null ? `${snrDb.toFixed(1)} dB` : "—"}
                                </div>
                              </div>
                              <div className="rounded-xl bg-[#072017] p-2.5 border border-[#1db983]/15">
                                <div className="text-[#8cb6a3]">المحرك والزمن</div>
                                <div className="font-bold text-[#f7f4ec] mt-0.5 tabular-nums">
                                  {j.engine_used || "dsp"} · {j.processing_ms}ms
                                </div>
                              </div>
                              <div className="rounded-xl bg-[#072017] p-2.5 border border-[#1db983]/15">
                                <div className="text-[#8cb6a3]">صافي التلاوة</div>
                                <div className="font-bold text-emerald-300 mt-0.5 tabular-nums">
                                  {keptSec !== null ? `${keptSec.toFixed(1)} ث` : "—"}
                                </div>
                              </div>
                              <div className="rounded-xl bg-[#072017] p-2.5 border border-[#1db983]/15">
                                <div className="text-[#8cb6a3]">التكبير والصمت المُزال</div>
                                <div className="font-bold text-amber-300 mt-0.5 tabular-nums">
                                  {removedSec !== null ? `${removedSec.toFixed(1)} ث` : "—"}
                                </div>
                              </div>
                            </div>
                          </div>

                          <div className="space-y-2">
                            <div className="font-bold text-[#f4df9b]">السور والركعات المكتشفة</div>
                            {segments.length > 0 ? (
                              <div className="flex flex-wrap gap-1.5">
                                {segments.map((seg, idx) => (
                                  <span
                                    key={idx}
                                    className="rounded-lg bg-[#0a2d21] border border-[#dfb953]/25 px-2.5 py-1 text-[11px] text-[#f7f4ec]"
                                  >
                                    ركعة {seg.rakah ?? idx + 1}: {seg.surah || "تلاوة"}
                                  </span>
                                ))}
                              </div>
                            ) : j.surahs.length > 0 ? (
                              <div className="flex flex-wrap gap-1.5">
                                {j.surahs.map((s, idx) => (
                                  <span
                                    key={idx}
                                    className="rounded-lg bg-[#0a2d21] border border-[#dfb953]/25 px-2.5 py-1 text-[11px] text-[#f7f4ec]"
                                  >
                                    {s}
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <div className="text-[#8cb6a3]">لا توجد فواصل ركعات مسجلة.</div>
                            )}
                          </div>

                          <div className="space-y-2">
                            <div className="font-bold text-[#f4df9b] flex items-center gap-1.5">
                              <Volume2 className="w-4 h-4" />
                              <span>معاينة المخرج الصوتي</span>
                            </div>
                            {audioUrl && firstFile ? (
                              <div className="space-y-2 rounded-xl bg-[#072017] p-3 border border-[#1db983]/20">
                                <audio controls preload="none" src={audioUrl} className="w-full h-9" />
                                <div className="flex items-center justify-between text-[11px]">
                                  <span className="text-[#9ac3b0] truncate max-w-[180px]" dir="ltr">
                                    {firstFile.filename}
                                  </span>
                                  <a
                                    href={resolveApiUrl(
                                      firstFile.stream_path
                                        ? `${firstFile.stream_path}${firstFile.stream_path.includes("?") ? "&" : "?"}download=1`
                                        : `/api/v1/files/${j.job_id}/${firstFile.filename}?download=1`
                                    )}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="text-[#f4df9b] hover:underline flex items-center gap-1 font-bold"
                                  >
                                    <Download className="w-3.5 h-3.5" />
                                    تنزيل
                                  </a>
                                </div>
                              </div>
                            ) : (
                              <div className="rounded-xl bg-[#072017] p-3 border border-white/10 text-[#8cb6a3]">
                                لا يتوفر ملف صوتي جاهز للمعاينة.
                              </div>
                            )}
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              );
            })}
            {visibleJobs.length === 0 && (
              <tr>
                <td colSpan={6} className="p-8 text-center text-xs text-[#8cb6a3]">
                  لا توجد عمليات مطابقة للبحث أو الفلتر الحالي.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
