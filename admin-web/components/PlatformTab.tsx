"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cloud,
  Copy,
  ExternalLink,
  HardDrive,
  RefreshCw,
  Rocket,
  Save,
  Server,
  ShieldAlert,
  Sparkles,
  Terminal,
  Trash2,
} from "lucide-react";
import { adminApi, PlatformStatusPayload, StorageDebrisStatus } from "@/lib/api";

const PROVIDERS = [
  { id: "vercel", label: "Vercel Serverless", note: "الاستضافة الرئيسية الحالية (FastAPI + Admin Web)" },
  { id: "railway", label: "Railway Container", note: "بديل حاوية Docker مستمرة للمعالجات الثقيلة" },
  { id: "render", label: "Render Web Service", note: "استضافة سحابية مرنة مع قرص دائم" },
  { id: "fly.io", label: "Fly.io MicroVM", note: "نشر قريب جغرافياً مع معالجة صوتية منخفضة الكمون" },
  { id: "docker", label: "VPS / Docker Self-Hosted", note: "خادم خاص عبر Dockerfile وPostgres" },
  { id: "local", label: "خادم تطوير محلي", note: "بيئة فحص محلية فقط" },
];

export default function PlatformTab() {
  const [data, setData] = useState<PlatformStatusPayload | null>(null);
  const [storageStats, setStorageStats] = useState<StorageDebrisStatus | null>(null);
  const [purging, setPurging] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [deploying, setDeploying] = useState(false);
  const [banner, setBanner] = useState("");
  const [error, setError] = useState("");
  const [copiedKey, setCopiedKey] = useState("");

  const [activeProvider, setActiveProvider] = useState("vercel");
  const [standbyProvider, setStandbyProvider] = useState("railway");
  const [standbyUrl, setStandbyUrl] = useState("");
  const [vercelProjectId, setVercelProjectId] = useState("");
  const [vercelTeamId, setVercelTeamId] = useState("");
  const [vercelTokenInput, setVercelTokenInput] = useState("");
  const [deployHookInput, setDeployHookInput] = useState("");
  const [autoSyncOnDeploy, setAutoSyncOnDeploy] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [res, st] = await Promise.all([
        adminApi.getPlatformStatus(),
        adminApi.getStorageStatus().catch(() => null),
      ]);
      setData(res);
      setStorageStats(st);
      setActiveProvider(res.config.active_provider || "vercel");
      setStandbyProvider(res.config.standby_provider || "railway");
      setStandbyUrl(res.config.standby_api_base_url || "");
      setVercelProjectId(res.config.vercel_project_id || "");
      setVercelTeamId(res.config.vercel_team_id || "");
      setAutoSyncOnDeploy(Boolean(res.config.auto_sync_on_deploy));
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر جلب حالة منصة الاستضافة.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function savePlatform(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setBanner("");
    setError("");
    try {
      const payload: Parameters<typeof adminApi.updatePlatformStatus>[0] = {
        active_provider: activeProvider,
        standby_provider: standbyProvider,
        standby_api_base_url: standbyUrl.trim(),
        vercel_project_id: vercelProjectId.trim(),
        vercel_team_id: vercelTeamId.trim(),
        auto_sync_on_deploy: autoSyncOnDeploy,
      };
      if (vercelTokenInput.trim()) payload.vercel_token = vercelTokenInput.trim();
      if (deployHookInput.trim()) payload.vercel_deploy_hook_url = deployHookInput.trim();

      const res = await adminApi.updatePlatformStatus(payload);
      setData(res);
      setVercelTokenInput("");
      setDeployHookInput("");
      setBanner("تم حفظ إعدادات المنصة وربط Vercel بأمان وتوثيقها في سجل المراجعة.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر حفظ إعدادات المنصة.");
    } finally {
      setSaving(false);
    }
  }

  async function triggerDeploy() {
    setDeploying(true);
    setBanner("");
    setError("");
    try {
      const res = await adminApi.triggerVercelDeploy();
      setBanner(`تم تشغيل إعادة النشر على Vercel بنجاح (معرّف المهمة: ${res.job_id}).`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تشغيل النشر التلقائي على Vercel.");
    } finally {
      setDeploying(false);
    }
  }

  function copySnippet(key: string, text: string) {
    navigator.clipboard.writeText(text).then(() => {
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(""), 2000);
    });
  }

  async function runDeepPurge() {
    setPurging(true);
    setBanner("");
    setError("");
    try {
      const res = await adminApi.purgeExpiredStorage({ retrain_first: true, deep: true });
      const r = (res.report || {}) as Record<string, unknown>;
      setBanner(
        `تم التدريب والتطهير العميق بنجاح ✓ (ملفات محذوفة: ${Number(r.purged_cloud_files || 0)}، أجزاء سحابية يتيمة: ${Number(r.purged_cloud_tmp_blobs || 0)}، بصمات خام مفرّغة: ${Number(r.cleared_feature_snapshots || 0)}، صفوف ML مقلّصة: ${Number(r.pruned_ml_experiences || 0)}، مهام قديمة: ${Number(r.pruned_old_jobs || 0)}، مخلفات مؤقتة: ${Number(r.purged_tmp_artifacts || 0)}).`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تنفيذ التطهير العميق للمخلفات.");
    } finally {
      setPurging(false);
    }
  }

  if (loading && !data) {
    return (
      <div className="card-glass rounded-2xl p-8 text-center text-sm text-[#9ac3b0]">
        جاري فحص جاهزية المنصة السحابية وبيئة Vercel...
      </div>
    );
  }

  const diag = data?.diagnostics;
  const cfg = data?.config;

  return (
    <div className="space-y-6">
      {banner && (
        <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/40 px-4 py-3 text-xs font-semibold text-emerald-200">
          {banner}
        </div>
      )}
      {error && (
        <div className="rounded-xl bg-rose-500/15 border border-rose-500/40 px-4 py-3 text-xs font-semibold text-rose-200">
          {error}
        </div>
      )}

      {/* Live Infrastructure Diagnostics */}
      {diag && (
        <div className="card-glass rounded-2xl p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-extrabold text-[#f7f4ec] flex items-center gap-2">
                <Cloud className="w-5 h-5 text-[#dfb953]" />
                مركز البنية السحابية والتبديل المرن (Vercel & Multi-Cloud)
              </h2>
              <p className="text-xs text-[#8fb8a4] mt-1">
                مراقبة حية لبيئة الإنتاج، جاهزية المتغيرات السرية، وإدارة النشر المستقبلي أو التحويل الفوري لمنصة احتياطية.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={load}
                className="rounded-xl bg-[#072017] border border-[#1ca675]/35 px-3.5 py-2 text-xs font-bold text-[#cce3d8] hover:border-[#dfb953]/50 flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
                تحديث الفحص
              </button>
              <button
                type="button"
                onClick={triggerDeploy}
                disabled={deploying || !cfg?.has_deploy_hook}
                title={cfg?.has_deploy_hook ? "إطلاق نشر جديد على Vercel" : "أضف رابط Vercel Deploy Hook أولاً"}
                className="rounded-xl bg-gradient-to-l from-[#dfb953] to-[#b88924] px-4 py-2 text-xs font-extrabold text-[#041811] flex items-center gap-1.5 hover:brightness-110 disabled:opacity-45"
              >
                <Rocket className="w-3.5 h-3.5" />
                {deploying ? "جاري الإطلاق..." : "نشر فوري على Vercel"}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
            <div className="rounded-xl bg-[#051a13] p-3.5 border border-[#1db983]/25">
              <div className="text-[#8cb6a3]">المنصة المكتشفة فعلياً</div>
              <div className="font-extrabold text-[#4ce0a8] mt-1 uppercase">{diag.detected_provider}</div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3.5 border border-[#1db983]/25">
              <div className="text-[#8cb6a3]">قاعدة البيانات</div>
              <div className="font-extrabold text-[#f7f4ec] mt-1 uppercase">{diag.db_engine}</div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3.5 border border-[#1db983]/25">
              <div className="text-[#8cb6a3]">مزوّد التخزين الصوتي</div>
              <div className="font-extrabold text-[#f4df9b] mt-1 uppercase">{diag.storage_provider}</div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3.5 border border-[#1db983]/25">
              <div className="text-[#8cb6a3]">البيئة والمنطقة</div>
              <div className="font-extrabold text-[#f7f4ec] mt-1" dir="ltr">
                {diag.vercel_env} · {diag.region}
              </div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3.5 border border-[#1db983]/25">
              <div className="text-[#8cb6a3]">الصيغ الصوتية النشطة</div>
              <div className="font-extrabold text-[#4ce0a8] mt-1 uppercase" dir="ltr">
                {diag.supported_output_formats.join(" · ")}
              </div>
            </div>
          </div>

          {diag.ephemeral_warning && (
            <div className="rounded-xl bg-amber-500/15 border border-amber-400/40 px-4 py-3 flex items-start gap-2.5 text-xs text-amber-200 space-y-1">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
              <div className="space-y-1">
                {diag.db_ephemeral_warning && (
                  <div>
                    <strong>تنبيه قاعدة البيانات المؤقتة:</strong> يعمل الخادم حالياً على SQLite محلية بدلاً من PostgreSQL (`DATABASE_URL`)، ما يعني أن البيانات والإعدادات قد تزول عند إعادة نشر الحاوية.
                  </div>
                )}
                {diag.storage_ephemeral_warning && (
                  <div>
                    <strong>تنبيه التخزين السحابي للصوتيات:</strong> التخزين السحابي (`BLOB_READ_WRITE_TOKEN` أو S3/R2) غير مهيأ بعد، ما يعني أن الصوتيات المحفوظة محلياً قد تزول عند إعادة التشغيل.
                  </div>
                )}
                {!diag.db_ephemeral_warning && !diag.storage_ephemeral_warning && (
                  <div>
                    <strong>تنبيه التخزين المؤقت:</strong> يُوصى بربط قاعدة بيانات PostgreSQL وتخزين سحابي (Blob أو S3) لضمان ثبات الملفات والإعدادات.
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Env Readiness Grid */}
          <div>
            <h3 className="text-xs font-bold text-[#f4df9b] mb-3 flex items-center gap-1.5">
              <HardDrive className="w-4 h-4" />
              قائمة التحقق الأمنية للخدمات والأسرار (دون كشف القيم)
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {diag.env_readiness.map((item) => (
                <div
                  key={item.key}
                  className={`rounded-xl px-3.5 py-2.5 border flex items-center justify-between gap-2 text-xs ${
                    item.configured
                      ? "bg-[#062218] border-emerald-500/30 text-[#e6f0eb]"
                      : item.required
                        ? "bg-rose-950/35 border-rose-500/40 text-rose-200"
                        : "bg-[#051811] border-[#1ca675]/20 text-[#9ac3b0]"
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    {item.configured ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                    ) : (
                      <ShieldAlert className={`w-4 h-4 shrink-0 ${item.required ? "text-rose-400" : "text-amber-300"}`} />
                    )}
                    <span className="truncate font-semibold">{item.label}</span>
                  </div>
                  <span
                    className={`shrink-0 px-2 py-0.5 rounded-full text-[10px] font-bold ${
                      item.configured
                        ? "bg-emerald-500/20 text-emerald-300"
                        : item.required
                          ? "bg-rose-500/25 text-rose-200"
                          : "bg-amber-500/15 text-amber-300"
                    }`}
                  >
                    {item.configured ? "جاهز" : item.required ? "إلزامي" : "اختياري"}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Ephemeral Storage & Zero-Leftovers Hygiene Panel */}
      {storageStats && (
        <div className="card-glass rounded-2xl p-6 space-y-4 border border-[#1db983]/30">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-base font-extrabold text-[#f7f4ec] flex items-center gap-2">
                <Trash2 className="w-5 h-5 text-[#4ce0a8]" />
                نظام التخزين المؤقت وتطهير مخلفات Vercel والذكاء الآلي
              </h3>
              <p className="text-xs text-[#8fb8a4] mt-1">
                بعد تدريب النموذج وحفظ أوزانه المضغوطة، تُفرَّغ البصمات الخام ومخلفات الرفع المؤقتة تلقائياً لضمان بقاء المساحة شبه صفرية.
              </p>
            </div>
            <button
              type="button"
              onClick={runDeepPurge}
              disabled={purging}
              className="rounded-xl bg-gradient-to-l from-[#1ca675] to-[#12704e] px-4 py-2 text-xs font-extrabold text-white flex items-center gap-1.5 hover:brightness-110 disabled:opacity-50"
            >
              <Trash2 className={`w-3.5 h-3.5 ${purging ? "animate-pulse" : ""}`} />
              {purging ? "جاري التدريب والتطهير..." : "تدريب وتطهير المخلفات نهائياً الآن"}
            </button>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5 text-xs">
            <div className="rounded-xl bg-[#051a13] p-3 border border-[#1db983]/20">
              <div className="text-[#8cb6a3]">بصمات خام بالانتظار</div>
              <div className="font-extrabold text-[#f4df9b] mt-1 tabular-nums">{storageStats.debris.jobs_with_features}</div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3 border border-[#1db983]/20">
              <div className="text-[#8cb6a3]">عينات ML (حد {storageStats.policy.ml_experience_max_rows})</div>
              <div className="font-extrabold text-[#4ce0a8] mt-1 tabular-nums">{storageStats.debris.ml_experience_rows}</div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3 border border-[#1db983]/20">
              <div className="text-[#8cb6a3]">ملفات سحابية نشطة</div>
              <div className="font-extrabold text-[#f7f4ec] mt-1 tabular-nums">{storageStats.debris.jobs_with_cloud_outputs}</div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3 border border-[#1db983]/20">
              <div className="text-[#8cb6a3]">أجزاء رفع يتيمة</div>
              <div className="font-extrabold text-amber-300 mt-1 tabular-nums">{storageStats.debris.orphan_upload_chunks}</div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3 border border-[#1db983]/20">
              <div className="text-[#8cb6a3]">مؤقتات Blob/S3</div>
              <div className="font-extrabold text-sky-300 mt-1 tabular-nums">{storageStats.debris.cloud_tmp_blobs_count ?? 0}</div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3 border border-[#1db983]/20">
              <div className="text-[#8cb6a3]">تحققات/حدود منتهية</div>
              <div className="font-extrabold text-[#cce3d8] mt-1 tabular-nums">
                {storageStats.debris.expired_verifications + storageStats.debris.rate_limit_entries}
              </div>
            </div>
            <div className="rounded-xl bg-[#051a13] p-3 border border-[#1db983]/20">
              <div className="text-[#8cb6a3]">مخلفات /tmp المحلية</div>
              <div className="font-extrabold text-[#f7f4ec] mt-1 tabular-nums">{storageStats.debris.tmp_artifacts_count}</div>
            </div>
          </div>
        </div>
      )}

      {/* Vercel Integration & Multi-Cloud Failover Config */}
      <form onSubmit={savePlatform} className="card-glass rounded-2xl p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-base font-bold text-[#f7f4ec] flex items-center gap-2">
            <Server className="w-5 h-5 text-[#1db983]" />
            تهيئة Vercel وخطة الانتقال إلى منصة احتياطية
          </h3>
          <button
            type="submit"
            disabled={saving}
            className="rounded-xl bg-gradient-to-l from-[#1ca675] to-[#12704e] px-5 py-2 text-xs font-bold text-white flex items-center gap-1.5 hover:brightness-110 disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            {saving ? "جاري الحفظ..." : "حفظ إعدادات الاستضافة"}
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div>
            <label className="block text-[#8fb8a4] mb-1.5 font-semibold">المنصة النشطة الأساسية</label>
            <select
              value={activeProvider}
              onChange={(e) => setActiveProvider(e.target.value)}
              className="w-full rounded-xl bg-[#051811] border border-[#1ca675]/35 px-3 py-2.5 text-[#f6f3ea]"
            >
              {PROVIDERS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label} — {p.note}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[#8fb8a4] mb-1.5 font-semibold">المنصة الاحتياطية (Failover المستقبلي)</label>
            <select
              value={standbyProvider}
              onChange={(e) => setStandbyProvider(e.target.value)}
              className="w-full rounded-xl bg-[#051811] border border-[#1ca675]/35 px-3 py-2.5 text-[#f6f3ea]"
            >
              {PROVIDERS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[#8fb8a4] mb-1.5 font-semibold">
              رابط الخادم الاحتياطي العام (اختياري — HTTPS عام محمي ضد SSRF)
            </label>
            <input
              dir="ltr"
              value={standbyUrl}
              onChange={(e) => setStandbyUrl(e.target.value)}
              placeholder="https://naqaa-worker.up.railway.app"
              className="w-full rounded-xl bg-[#051811] border border-[#1ca675]/35 px-3 py-2 text-[#f6f3ea]"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[#8fb8a4] mb-1.5 font-semibold">Vercel Project ID</label>
              <input
                dir="ltr"
                value={vercelProjectId}
                onChange={(e) => setVercelProjectId(e.target.value)}
                placeholder="prj_..."
                className="w-full rounded-xl bg-[#051811] border border-[#1ca675]/35 px-3 py-2 text-[#f6f3ea]"
              />
            </div>
            <div>
              <label className="block text-[#8fb8a4] mb-1.5 font-semibold">Vercel Team ID (اختياري)</label>
              <input
                dir="ltr"
                value={vercelTeamId}
                onChange={(e) => setVercelTeamId(e.target.value)}
                placeholder="team_..."
                className="w-full rounded-xl bg-[#051811] border border-[#1ca675]/35 px-3 py-2 text-[#f6f3ea]"
              />
            </div>
          </div>

          <div>
            <label className="block text-[#8fb8a4] mb-1.5 font-semibold">
              Vercel API Token (مشفر ومحجوب العرض)
              {cfg?.has_vercel_token && (
                <span className="mr-2 text-[#4ce0a8]" dir="ltr">
                  [{cfg.vercel_token_masked}]
                </span>
              )}
            </label>
            <input
              type="password"
              dir="ltr"
              value={vercelTokenInput}
              onChange={(e) => setVercelTokenInput(e.target.value)}
              placeholder="اتركه فارغاً للإبقاء على الرمز المحفوظ"
              className="w-full rounded-xl bg-[#051811] border border-[#1ca675]/35 px-3 py-2 text-[#f6f3ea]"
            />
          </div>

          <div>
            <label className="block text-[#8fb8a4] mb-1.5 font-semibold">
              Vercel Deploy Hook URL
              {cfg?.has_deploy_hook && (
                <span className="mr-2 text-[#4ce0a8]" dir="ltr">
                  [{cfg.deploy_hook_masked}]
                </span>
              )}
            </label>
            <input
              type="password"
              dir="ltr"
              value={deployHookInput}
              onChange={(e) => setDeployHookInput(e.target.value)}
              placeholder="https://api.vercel.com/v1/integrations/deploy/..."
              className="w-full rounded-xl bg-[#051811] border border-[#1ca675]/35 px-3 py-2 text-[#f6f3ea]"
            />
          </div>
        </div>

        <label className="flex items-center justify-between rounded-xl bg-[#072017] p-3.5 border border-[#1ca675]/25 cursor-pointer text-xs">
          <span className="font-semibold text-[#e6f0eb]">
            تفعيل المزامنة التلقائية مع GitHub Releases فور نجاح النشر على Vercel
          </span>
          <input
            type="checkbox"
            checked={autoSyncOnDeploy}
            onChange={(e) => setAutoSyncOnDeploy(e.target.checked)}
            className="w-4 h-4 accent-[#dfb953]"
          />
        </label>
      </form>

      {/* Recent Vercel Deployments */}
      {data && data.vercel_deployments.length > 0 && (
        <div className="card-glass rounded-2xl p-6 space-y-3">
          <h3 className="text-sm font-bold text-[#f4df9b] flex items-center gap-2">
            <Sparkles className="w-4 h-4" />
            أحدث عمليات النشر على Vercel
          </h3>
          <div className="space-y-2">
            {data.vercel_deployments.map((dep) => (
              <div
                key={dep.uid}
                className="rounded-xl bg-[#051811] border border-[#1ca675]/25 px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs"
              >
                <div className="min-w-0 flex-1">
                  <div className="font-bold text-[#f7f4ec] truncate">{dep.commit_msg || dep.url}</div>
                  <div className="text-[11px] text-[#8fb8a4]" dir="ltr">
                    {dep.target} · {dep.url}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[10px] font-extrabold ${
                      dep.state === "READY"
                        ? "bg-emerald-500/20 text-emerald-300"
                        : dep.state === "ERROR"
                          ? "bg-rose-500/20 text-rose-300"
                          : "bg-amber-500/20 text-amber-300"
                    }`}
                  >
                    {dep.state}
                  </span>
                  {dep.url && (
                    <a
                      href={`https://${dep.url}`}
                      target="_blank"
                      rel="noreferrer"
                      className="p-1.5 rounded-lg bg-[#0b3828] text-[#d4af37] hover:brightness-110"
                    >
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Portability Quick Commands */}
      <div className="card-glass rounded-2xl p-6 space-y-3">
        <h3 className="text-sm font-bold text-[#f4df9b] flex items-center gap-2">
          <Terminal className="w-4 h-4" />
          أوامر النشر والترحيل السريع (جاهزة لأي منصة)
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          {[
            {
              key: "vercel",
              title: "نشر Production على Vercel CLI",
              cmd: "vercel --prod",
            },
            {
              key: "docker",
              title: "تشغيل حاوية مستقلة (Railway / Render / VPS)",
              cmd: "docker build -t naqaa-tilawah . && docker run -p 8000:8000 --env-file .env naqaa-tilawah",
            },
          ].map((snip) => (
            <div key={snip.key} className="rounded-xl bg-[#04150f] border border-[#1ca675]/25 p-3 space-y-2">
              <div className="flex items-center justify-between text-[#9ac3b0]">
                <span className="font-semibold">{snip.title}</span>
                <button
                  type="button"
                  onClick={() => copySnippet(snip.key, snip.cmd)}
                  className="inline-flex items-center gap-1 text-[#dfb953] hover:underline"
                >
                  <Copy className="w-3.5 h-3.5" />
                  {copiedKey === snip.key ? "تم النسخ ✓" : "نسخ"}
                </button>
              </div>
              <pre dir="ltr" className="text-[11px] text-[#e6f0eb] overflow-x-auto whitespace-pre-wrap break-all font-mono">
                {snip.cmd}
              </pre>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
