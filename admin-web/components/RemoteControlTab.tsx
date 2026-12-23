"use client";

import { useEffect, useState } from "react";
import { DownloadCloud, ExternalLink, FileAudio, Lock, MailCheck, Megaphone, Power, RefreshCw, Save, ShieldAlert, Smartphone, Trash2 } from "lucide-react";
import { adminApi, AnnouncementItem, EmailDeliveryStatus, RemoteConfig } from "@/lib/api";

export default function RemoteControlTab({
  config,
  announcements,
  emailDelivery,
  telegramBotConfigured = false,
  onConfigSaved,
  onAnnouncementsChanged,
}: {
  config: RemoteConfig;
  announcements: AnnouncementItem[];
  emailDelivery?: EmailDeliveryStatus | null;
  telegramBotConfigured?: boolean;
  onConfigSaved: (cfg: RemoteConfig) => void;
  onAnnouncementsChanged: () => void;
}) {
  const [draft, setDraft] = useState<RemoteConfig>(config);
  const [saving, setSaving] = useState(false);
  const [syncingGh, setSyncingGh] = useState(false);
  const [testingEmail, setTestingEmail] = useState(false);
  const [purgingStorage, setPurgingStorage] = useState(false);
  const [forceSyncMin, setForceSyncMin] = useState(false);
  const [savedBanner, setSavedBanner] = useState("");
  const [errorBanner, setErrorBanner] = useState("");
  const [alsoBroadcastTg, setAlsoBroadcastTg] = useState(false);
  const [panicModalOpen, setPanicModalOpen] = useState(false);
  const [panicLoading, setPanicLoading] = useState(false);

  useEffect(() => {
    setDraft(config);
  }, [config]);

  const [annTitle, setAnnTitle] = useState("");
  const [annBody, setAnnBody] = useState("");
  const [annLevel, setAnnLevel] = useState("feature");
  const [annLoading, setAnnLoading] = useState(false);

  async function saveConfig() {
    setSaving(true);
    setSavedBanner("");
    setErrorBanner("");
    try {
      const res = await adminApi.updateConfig(draft);
      onConfigSaved(res.config);
      setSavedBanner("تم حفظ ونشر التعديلات فوراً على جميع أجهزة المستخدمين.");
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "تعذر حفظ الإعدادات.");
    } finally {
      setSaving(false);
    }
  }

  async function syncGithubRelease() {
    setSyncingGh(true);
    setSavedBanner("");
    setErrorBanner("");
    try {
      const res = await adminApi.syncGithubRelease({
        repo: draft.github_repo,
        force_min: forceSyncMin,
      });
      setDraft(res.config);
      onConfigSaved(res.config);
      setSavedBanner(
        `تمت مزامنة الإصدار v${res.synced_version} من GitHub Releases (${res.assets_count} ملف/منصة).`
      );
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "تعذر جلب الإصدار من GitHub.");
    } finally {
      setSyncingGh(false);
    }
  }

  async function sendTestEmail() {
    setTestingEmail(true);
    setSavedBanner("");
    setErrorBanner("");
    try {
      const res = await adminApi.testAdminEmail("");
      setSavedBanner(`تم إرسال رسالة التحقق التجريبية بنجاح إلى ${res.to_email} عبر ${res.provider}.`);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "تعذر إرسال البريد التجريبي.");
    } finally {
      setTestingEmail(false);
    }
  }

  async function purgeExpiredCloud() {
    setPurgingStorage(true);
    setSavedBanner("");
    setErrorBanner("");
    try {
      const res = await adminApi.purgeExpiredStorage({ retrain_first: true, deep: true });
      const r = (res.report || {}) as Record<string, unknown>;
      setSavedBanner(
        `تم تدريب النموذج وتطهير المخلفات نهائياً (ملفات منتهية: ${res.purged_jobs}، بصمات خام محذوفة: ${Number(r.cleared_feature_snapshots || 0)}، أجزاء رفع يتيمة: ${Number(r.purged_orphan_chunks || 0)}).`
      );
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "تعذر تنظيف التخزين السحابي.");
    } finally {
      setPurgingStorage(false);
    }
  }

  async function executePanicStoreLock() {
    setPanicLoading(true);
    setSavedBanner("");
    setErrorBanner("");
    try {
      const res = await adminApi.panicSafeStoreLock();
      setDraft(res.config);
      onConfigSaved(res.config);
      setPanicModalOpen(false);
      setSavedBanner("تم تفعيل قفل النشر الآمن فوراً: أُغلقت جميع بوابات الدفع والتحصيل لضمان سلامة مراجعة المتاجر.");
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "تعذر تنفيذ قفل النشر الآمن.");
    } finally {
      setPanicLoading(false);
    }
  }

  async function publishAnnouncement(e: React.FormEvent) {
    e.preventDefault();
    if (!annTitle.trim() || !annBody.trim()) return;
    setAnnLoading(true);
    setErrorBanner("");
    try {
      await adminApi.createAnnouncement({ title: annTitle, body: annBody, level: annLevel });
      let extraMsg = "";
      if (alsoBroadcastTg) {
        try {
          const tgRes = await adminApi.sendTelegramBroadcast({ title: annTitle, body: annBody });
          extraMsg = ` وإرسال البث لتيليجرام (نجح ${tgRes.sent} / فشل ${tgRes.failed}).`;
        } catch (tgErr) {
          setErrorBanner(tgErr instanceof Error ? tgErr.message : "تم نشر إعلان التطبيق لكن تعذر بث تيليجرام.");
        }
      }
      setAnnTitle("");
      setAnnBody("");
      if (extraMsg) setSavedBanner(`تم نشر الإعلان داخل التطبيق${extraMsg}`);
      onAnnouncementsChanged();
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "تعذر نشر الإعلان.");
    } finally {
      setAnnLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="card-glass rounded-2xl p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#1ca675]/20 pb-4">
          <div>
            <h2 className="text-lg font-bold text-[#f6f3ea] flex items-center gap-2">
              <Smartphone className="w-5 h-5 text-[#d4af37]" />
              لوحة التحكم الموحدة (التطبيق وبوت تيليجرام)
            </h2>
            <p className="text-xs text-[#8fb8a4] mt-1">
              مصدر تحكم واحد للتطبيق وبوت تيليجرام دون تكرار اللوحات، مع مراعاة الفروق التقنية لكل منصة.
            </p>
          </div>
          <button
            onClick={saveConfig}
            disabled={saving}
            className="rounded-xl bg-gradient-to-l from-[#1ca675] to-[#12704e] px-5 py-2.5 text-sm font-bold text-white flex items-center gap-2 hover:brightness-110 disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            {saving ? "جاري الحفظ..." : "حفظ وتطبيق الآن"}
          </button>
        </div>

        {savedBanner && (
          <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/40 px-4 py-2.5 text-xs text-emerald-200">
            {savedBanner}
          </div>
        )}

        {errorBanner && (
          <div className="rounded-xl bg-red-500/15 border border-red-400/40 px-4 py-2.5 text-xs text-red-200">
            {errorBanner}
          </div>
        )}

        {/* 1-Click Safe Publish Store Lock Card */}
        <div
          className={`rounded-xl p-4 border flex flex-wrap items-center justify-between gap-3 ${
            draft.payments_frozen || !draft.monetization_enabled
              ? "bg-emerald-950/35 border-emerald-500/35"
              : "bg-rose-950/30 border-rose-500/40"
          }`}
        >
          <div className="space-y-1">
            <div className="text-sm font-bold text-[#f6f3ea] flex items-center gap-2">
              <Lock className="w-4 h-4 text-[#dfb953]" />
              قفل النشر الآمن في المتاجر (1-Click Panic Safe-Lock)
            </div>
            <div className="text-xs text-[#9ec4b2]">
              {draft.payments_frozen || !draft.monetization_enabled
                ? "مفعّل حالياً: التطبيق يعمل بوضع مجاني آمن ومقفل المدفوعات لمراجعة Google Play وApp Store."
                : "تحذير: المدفوعات الحية مفعلة حالياً — يمكنك تفعيل القفل الآمن بضغطة واحدة لإغلاق كل البوابات فوراً."}
            </div>
          </div>
          <button
            type="button"
            onClick={() => setPanicModalOpen(true)}
            disabled={panicLoading}
            className="rounded-xl bg-rose-600/85 hover:bg-rose-600 text-white px-4 py-2 text-xs font-extrabold flex items-center gap-1.5 border border-rose-400/40 shadow-lg disabled:opacity-50"
          >
            <ShieldAlert className="w-4 h-4" />
            تفعيل القفل الآمن الآن
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-xl bg-[#072017] p-4 border border-amber-400/25 space-y-3">
            <label className="flex items-center justify-between cursor-pointer">
              <span className="text-sm font-bold text-[#f6f3ea] flex items-center gap-2">
                <Power className="w-4 h-4 text-amber-400" />
                إيقاف التطبيق (وضع الصيانة الإجباري)
              </span>
              <input
                type="checkbox"
                checked={draft.maintenance_mode}
                onChange={(e) => setDraft({ ...draft, maintenance_mode: e.target.checked })}
                className="w-5 h-5 accent-[#d4af37]"
              />
            </label>
            <textarea
              rows={2}
              value={draft.maintenance_msg}
              onChange={(e) => setDraft({ ...draft, maintenance_msg: e.target.value })}
              placeholder="رسالة الصيانة التي تظهر في التطبيق"
              className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 p-2.5 text-xs text-[#f6f3ea]"
            />
          </div>

          <div className="rounded-xl bg-[#072017] p-4 border border-[#1ca675]/25 space-y-3">
            <div className="text-sm font-bold text-[#f6f3ea]">إجبار التحديث وإصدار التطبيق</div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] text-[#8fb8a4] mb-1">أقل إصدار مسموح</label>
                <input
                  value={draft.min_app_version}
                  onChange={(e) => setDraft({ ...draft, min_app_version: e.target.value })}
                  className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-xs text-[#f6f3ea]"
                  dir="ltr"
                />
              </div>
              <div>
                <label className="block text-[11px] text-[#8fb8a4] mb-1">أحدث إصدار متاح</label>
                <input
                  value={draft.latest_app_version}
                  onChange={(e) => setDraft({ ...draft, latest_app_version: e.target.value })}
                  className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-xs text-[#f6f3ea]"
                  dir="ltr"
                />
              </div>
            </div>
            <input
              value={draft.force_update_url}
              onChange={(e) => setDraft({ ...draft, force_update_url: e.target.value })}
              placeholder="رابط صفحة التحديث (GitHub Release / Store)"
              className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-xs text-[#f6f3ea]"
              dir="ltr"
            />
            <textarea
              rows={2}
              value={draft.release_notes || ""}
              onChange={(e) => setDraft({ ...draft, release_notes: e.target.value })}
              placeholder="ملاحظات التحديث للمستخدمين..."
              className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 p-2 text-xs text-[#f6f3ea]"
            />
          </div>
        </div>

        {/* GitHub Releases Sync Bar */}
        <div className="rounded-xl bg-[#072017] p-4 border border-[#d4af37]/30 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-sm font-bold text-[#f6f3ea]">
              <DownloadCloud className="w-4 h-4 text-[#d4af37]" />
              ربط ومزامنة نسخ GitHub Releases تلقائياً
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-1.5 text-xs text-[#c7ddd2] cursor-pointer">
                <input
                  type="checkbox"
                  checked={forceSyncMin}
                  onChange={(e) => setForceSyncMin(e.target.checked)}
                  className="w-4 h-4 accent-[#d4af37]"
                />
                جعله تحديثاً إجبارياً
              </label>
              <button
                type="button"
                onClick={syncGithubRelease}
                disabled={syncingGh}
                className="rounded-xl bg-[#0b3828] border border-[#d4af37]/45 px-3.5 py-2 text-xs font-bold text-[#d4af37] hover:bg-[#104934] flex items-center gap-1.5 disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${syncingGh ? "animate-spin" : ""}`} />
                {syncingGh ? "جاري الجلب..." : "جلب أحدث إصدار من GitHub"}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 items-center">
            <input
              value={draft.github_repo || "ahmedabbas358/Naqaa-Tilawah"}
              onChange={(e) => setDraft({ ...draft, github_repo: e.target.value })}
              placeholder="owner/repo"
              className="rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-xs text-[#f6f3ea]"
              dir="ltr"
            />
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(draft.platform_download_urls || {}).map(([plat, url]) => (
                <a
                  key={plat}
                  href={url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#051811] border border-[#1ca675]/30 text-[11px] text-[#9ec4b2] hover:text-[#d4af37]"
                >
                  <span>{plat}</span>
                  <ExternalLink className="w-3 h-3" />
                </a>
              ))}
              {Object.keys(draft.platform_download_urls || {}).length === 0 && (
                <span className="text-[11px] text-[#7da793]">
                  اضغط جلب عند نشر أي إصدار على GitHub لربط روابط Android وWindows وWeb تلقائياً.
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          {[
            { key: "allow_youtube", label: "استيراد يوتيوب والروابط" },
            { key: "ml_enabled", label: "محرك التعلم الآلي ML" },
            { key: "allow_ai", label: "التسمية الذكية AI" },
            { key: "user_accounts_enabled", label: "تفعيل حسابات المستخدمين (اختياري)" },
            { key: "email_verification_required", label: "التحقق بالبريد لإعداد الإدارة (OTP)" },
          ].map((item) => (
            <label
              key={item.key}
              className="rounded-xl bg-[#072017] p-3.5 border border-[#1ca675]/25 flex items-center justify-between cursor-pointer"
            >
              <span className="text-xs font-semibold text-[#e6f0eb]">{item.label}</span>
              <input
                type="checkbox"
                checked={Boolean(draft[item.key as keyof RemoteConfig])}
                onChange={(e) => setDraft({ ...draft, [item.key]: e.target.checked })}
                className="w-4 h-4 accent-[#1ca675]"
              />
            </label>
          ))}
        </div>

        <div className="rounded-xl bg-[#072017] p-4 border border-[#1ca675]/25 flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="text-sm font-bold text-[#f6f3ea] flex items-center gap-2">
              <MailCheck className="w-4 h-4 text-[#d4af37]" />
              خدمة إرسال رموز التحقق عبر البريد الإلكتروني
            </div>
            <div className="text-xs text-[#9ec4b2]">
              {emailDelivery?.configured
                ? `مفعلة (${emailDelivery.provider.toUpperCase()} · ${emailDelivery.sender})`
                : "غير مفعلة بعد — أضف RESEND_API_KEY أو إعدادات SMTP (SMTP_USER + SMTP_PASS) في Vercel Env Vars."}
            </div>
          </div>
          <button
            type="button"
            onClick={sendTestEmail}
            disabled={testingEmail}
            className="rounded-xl bg-[#0b3828] border border-[#1ca675]/45 px-3.5 py-2 text-xs font-bold text-[#e6f0eb] hover:bg-[#104934] disabled:opacity-50"
          >
            {testingEmail ? "جاري الإرسال..." : "اختبار إرسال بريد لحسابي"}
          </button>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div>
            <label className="block text-xs text-[#8fb8a4] mb-1">وزن ML ({draft.ml_blend_weight})</label>
            <input
              type="range"
              min="0"
              max="1"
              step="0.05"
              value={draft.ml_blend_weight}
              onChange={(e) => setDraft({ ...draft, ml_blend_weight: Number(e.target.value) })}
              className="w-full accent-[#d4af37]"
            />
          </div>
          <div>
            <label className="block text-xs text-[#8fb8a4] mb-1">أقصى حجم رفع (MB)</label>
            <input
              type="number"
              value={draft.max_upload_mb}
              onChange={(e) => setDraft({ ...draft, max_upload_mb: Number(e.target.value) })}
              className="w-full rounded-lg bg-[#072017] border border-[#1ca675]/30 px-3 py-1.5 text-xs text-[#f6f3ea]"
            />
          </div>
          <div>
            <label className="block text-xs text-[#8fb8a4] mb-1">الحد الزمني بين الطلبات (ث)</label>
            <input
              type="number"
              value={draft.rate_limit_sec}
              onChange={(e) => setDraft({ ...draft, rate_limit_sec: Number(e.target.value) })}
              className="w-full rounded-lg bg-[#072017] border border-[#1ca675]/30 px-3 py-1.5 text-xs text-[#f6f3ea]"
            />
          </div>
          <div>
            <label className="block text-xs text-[#8fb8a4] mb-1">الحصة اليومية الافتراضية</label>
            <input
              type="number"
              value={draft.default_daily_quota}
              onChange={(e) => setDraft({ ...draft, default_daily_quota: Number(e.target.value) })}
              className="w-full rounded-lg bg-[#072017] border border-[#1ca675]/30 px-3 py-1.5 text-xs text-[#f6f3ea]"
            />
          </div>
          <div>
            <label className="text-xs text-[#8fb8a4] mb-1 flex items-center gap-1">
              <FileAudio className="w-3.5 h-3.5 text-[#dfb953]" />
              صيغة التصدير الافتراضية
            </label>
            <select
              dir="ltr"
              value={draft.default_output_format || "mp3"}
              onChange={(e) => setDraft({ ...draft, default_output_format: e.target.value })}
              className="w-full rounded-lg bg-[#072017] border border-[#1ca675]/30 px-3 py-1.5 text-xs text-[#f6f3ea] uppercase font-bold"
            >
              <option value="mp3">MP3 (الأكثر توافقاً)</option>
              <option value="m4a">M4A / AAC (خفيف ونقي)</option>
              <option value="opus">OPUS (حجم مضغوط عالي الوضوح)</option>
              <option value="flac">FLAC (Lossless استوديو)</option>
              <option value="wav">WAV (PCM غير مضغوط)</option>
            </select>
          </div>
        </div>

        {/* Freemium & Pro VIP Monetization Control Panel */}
        <div className="rounded-xl bg-[#072017] p-4 border border-[#dfb953]/35 space-y-4">
          <label className="flex items-center justify-between cursor-pointer gap-3">
            <div>
              <div className="text-sm font-bold text-[#f4df9b]">
                نظام الباقات والربح (نقاء برو VIP / Freemium)
              </div>
              <div className="text-[11px] text-[#8fb8a4] mt-0.5">
                عند التفعيل: تُحصر جودة 320k والذكاء الهجين AI لمشتركي VIP، ويُطبّق الحد اليومي للباقة المجانية.
              </div>
            </div>
            <input
              type="checkbox"
              checked={Boolean(draft.monetization_enabled)}
              onChange={(e) => setDraft({ ...draft, monetization_enabled: e.target.checked })}
              className="w-5 h-5 accent-[#d4af37]"
            />
          </label>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <div>
              <label className="block text-[#8fb8a4] mb-1">الحصة اليومية للمجاني</label>
              <input
                type="number"
                value={draft.free_daily_quota ?? 5}
                onChange={(e) => setDraft({ ...draft, free_daily_quota: Number(e.target.value) })}
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
            <div>
              <label className="block text-[#8fb8a4] mb-1">سعر الباقة الشهرية</label>
              <input
                value={draft.pro_price_monthly_label || "$2.99 / شهر"}
                onChange={(e) => setDraft({ ...draft, pro_price_monthly_label: e.target.value })}
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
            <div>
              <label className="block text-[#8fb8a4] mb-1">سعر الباقة السنوية</label>
              <input
                value={draft.pro_price_yearly_label || "$19.99 / سنة"}
                onChange={(e) => setDraft({ ...draft, pro_price_yearly_label: e.target.value })}
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
            <div>
              <label className="block text-[#8fb8a4] mb-1">سعر رخصة مدى الحياة</label>
              <input
                value={draft.pro_price_lifetime_label || "$34.99 / مدى الحياة"}
                onChange={(e) => setDraft({ ...draft, pro_price_lifetime_label: e.target.value })}
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div>
              <label className="block text-[#8fb8a4] mb-1">رابط صفحة الدفع (LemonSqueezy / Paymob / متجر)</label>
              <input
                dir="ltr"
                value={draft.pro_checkout_url || ""}
                onChange={(e) => setDraft({ ...draft, pro_checkout_url: e.target.value })}
                placeholder="https://checkout.yourdomain.com/naqaa-pro"
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
            <div>
              <label className="block text-[#8fb8a4] mb-1">رابط التواصل لطلب ترخيص (واتساب / تيليجرام)</label>
              <input
                dir="ltr"
                value={draft.pro_contact_url || ""}
                onChange={(e) => setDraft({ ...draft, pro_contact_url: e.target.value })}
                placeholder="https://t.me/yourhandle"
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs items-end pt-1">
            <div>
              <label className="block text-[#8fb8a4] mb-1">حد الحفظ أوفلاين للمجاني (ملفات)</label>
              <input
                type="number"
                min={0}
                max={100}
                value={draft.free_offline_limit ?? 5}
                onChange={(e) => setDraft({ ...draft, free_offline_limit: Number(e.target.value) })}
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
            <div>
              <label className="block text-[#8fb8a4] mb-1">بقاء ملفات المجاني بالسحابة (أيام · 0=مؤقت فوري)</label>
              <input
                type="number"
                min={0}
                max={365}
                value={draft.free_retention_days ?? 1}
                onChange={(e) => setDraft({ ...draft, free_retention_days: Number(e.target.value) })}
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
            <div>
              <label className="block text-[#8fb8a4] mb-1">حفظ سجل العمليات (أيام)</label>
              <input
                type="number"
                min={1}
                max={90}
                value={draft.job_history_max_days ?? 7}
                onChange={(e) => setDraft({ ...draft, job_history_max_days: Number(e.target.value) })}
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
            <button
              type="button"
              onClick={purgeExpiredCloud}
              disabled={purgingStorage}
              className="rounded-xl bg-[#0b3828] border border-[#dfb953]/35 px-3.5 py-2 text-xs font-bold text-[#f4df9b] hover:bg-[#104934] disabled:opacity-50"
            >
              {purgingStorage ? "جاري التدريب والتطهير..." : "تدريب النموذج + تطهير المخلفات نهائياً"}
            </button>
          </div>

          <label className="flex items-center justify-between rounded-xl bg-[#051811] p-3 border border-[#1ca675]/25 cursor-pointer text-xs">
            <span className="text-[#cde3d8] font-semibold">
              الوضع المؤقت التلقائي (حذف البصمات الخام والملفات الزائدة فوراً بعد استيعاب التعلم الآلي لتوفير مساحة Vercel)
            </span>
            <input
              type="checkbox"
              checked={draft.ephemeral_mode !== false}
              onChange={(e) => setDraft({ ...draft, ephemeral_mode: e.target.checked })}
              className="w-4 h-4 accent-[#1ca675]"
            />
          </label>
        </div>

        {/* Telegram Bot Companion Differences Panel */}
        <div className="rounded-xl bg-[#072017] p-4 border border-sky-400/25 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-sm font-bold text-[#f6f3ea]">
                إعدادات بوت تيليجرام المرافق (مراعاة الفروقات عن التطبيق)
              </div>
              <div className="text-[11px] text-[#8fb8a4] mt-0.5">
                التطبيق يرفع حتى {draft.max_upload_mb} MB ويسحب يوتيوب محلياً، بينما البوت مقيد بحدود تيليجرام (20 MB تنزيل / 50 MB رفع).
              </div>
            </div>
            <label className="flex items-center gap-2 cursor-pointer text-xs font-bold text-[#e6f0eb]">
              <span>تفعيل البوت</span>
              <input
                type="checkbox"
                checked={draft.bot_enabled !== false}
                onChange={(e) => setDraft({ ...draft, bot_enabled: e.target.checked })}
                className="w-4 h-4 accent-[#1ca675]"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <div className="md:col-span-1">
              <label className="block text-[#8fb8a4] mb-1">التزامن الأقصى للبوت (مهام متوازية)</label>
              <input
                type="number"
                min={1}
                max={10}
                value={draft.bot_max_concurrent ?? 3}
                onChange={(e) => setDraft({ ...draft, bot_max_concurrent: Number(e.target.value) })}
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
            <div className="md:col-span-1">
              <label className="block text-[#8fb8a4] mb-1">تدريب ML تلقائي كل (N تقييمات)</label>
              <input
                type="number"
                min={1}
                max={100}
                value={draft.bot_auto_retrain_every ?? 5}
                onChange={(e) => setDraft({ ...draft, bot_auto_retrain_every: Number(e.target.value) })}
                className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-[#f6f3ea]"
              />
            </div>
            <div className="md:col-span-1">
              <label className="block text-[#8fb8a4] mb-1">حالة البث المباشر لتيليجرام</label>
              <div className="rounded-lg bg-[#051811] border border-[#1ca675]/20 px-3 py-1.5 text-[#9ec4b2]">
                {telegramBotConfigured ? "متصل (TELEGRAM_BOT_TOKEN ✓)" : "أضف TELEGRAM_BOT_TOKEN للبث من هنا"}
              </div>
            </div>
          </div>

          <div>
            <label className="block text-xs text-[#8fb8a4] mb-1">رسالة توقف البوت المستقل (عند تعطيل البوت فقط)</label>
            <input
              value={draft.bot_maintenance_msg || ""}
              onChange={(e) => setDraft({ ...draft, bot_maintenance_msg: e.target.value })}
              placeholder="رسالة تظهر لمستخدمي البوت عند إيقافه دون التأثير على تطبيق الهاتف..."
              className="w-full rounded-lg bg-[#051811] border border-[#1ca675]/30 px-3 py-1.5 text-xs text-[#f6f3ea]"
            />
          </div>
        </div>
      </div>

      {/* Announcements Broadcast Panel */}
      <div className="card-glass rounded-2xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-base font-bold text-[#f6f3ea] flex items-center gap-2">
            <Megaphone className="w-5 h-5 text-[#1ca675]" />
            إشعارات التطبيق وإذاعة تيليجرام الموحدة
          </h3>
          <label className="flex items-center gap-2 text-xs text-[#9ec4b2] cursor-pointer">
            <input
              type="checkbox"
              checked={alsoBroadcastTg}
              onChange={(e) => setAlsoBroadcastTg(e.target.checked)}
              className="w-4 h-4 accent-[#d4af37]"
            />
            بث رسالة الإعلان مباشرة عبر بوت تيليجرام أيضاً
          </label>
        </div>
        <form onSubmit={publishAnnouncement} className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <input
            value={annTitle}
            onChange={(e) => setAnnTitle(e.target.value)}
            placeholder="عنوان الإشعار..."
            className="rounded-xl bg-[#072017] border border-[#1ca675]/30 px-3 py-2 text-xs text-[#f6f3ea]"
          />
          <input
            value={annBody}
            onChange={(e) => setAnnBody(e.target.value)}
            placeholder="نص الرسالة التي تظهر داخل التطبيق..."
            className="md:col-span-2 rounded-xl bg-[#072017] border border-[#1ca675]/30 px-3 py-2 text-xs text-[#f6f3ea]"
          />
          <div className="flex gap-2">
            <select
              value={annLevel}
              onChange={(e) => setAnnLevel(e.target.value)}
              className="rounded-xl bg-[#072017] border border-[#1ca675]/30 px-2.5 py-2 text-xs text-[#f6f3ea]"
            >
              <option value="feature">ميزة جديدة</option>
              <option value="info">تنويه عام</option>
              <option value="warning">تنبيه مهم</option>
            </select>
            <button
              type="submit"
              disabled={annLoading}
              className="flex-1 rounded-xl bg-[#1ca675] text-white text-xs font-bold px-3 py-2 hover:brightness-110"
            >
              نشر
            </button>
          </div>
        </form>

        <div className="space-y-2">
          {announcements.map((a) => (
            <div
              key={a.id}
              className="rounded-xl bg-[#072017] border border-[#1ca675]/20 px-4 py-3 flex items-center justify-between gap-4"
            >
              <div>
                <div className="text-sm font-bold text-[#f6f3ea]">{a.title}</div>
                <div className="text-xs text-[#9ec4b2]">{a.body}</div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  onClick={async () => {
                    setErrorBanner("");
                    try {
                      await adminApi.toggleAnnouncement(a.id, !a.active);
                      onAnnouncementsChanged();
                    } catch (err) {
                      setErrorBanner(err instanceof Error ? err.message : "تعذر تحديث حالة الإعلان.");
                    }
                  }}
                  className={`px-3 py-1 rounded-lg text-xs font-semibold ${
                    a.active ? "bg-emerald-500/20 text-emerald-300" : "bg-zinc-700/40 text-zinc-400"
                  }`}
                >
                  {a.active ? "نشط" : "معطل"}
                </button>
                <button
                  onClick={async () => {
                    setErrorBanner("");
                    try {
                      await adminApi.deleteAnnouncement(a.id);
                      onAnnouncementsChanged();
                    } catch (err) {
                      setErrorBanner(err instanceof Error ? err.message : "تعذر حذف الإعلان.");
                    }
                  }}
                  className="p-1.5 rounded-lg text-red-300 hover:bg-red-500/15"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
      {panicModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="card-glass max-w-md w-full rounded-2xl p-6 space-y-4 border border-rose-500/45 shadow-2xl">
            <div className="flex items-center gap-2.5 text-rose-300 font-extrabold text-base">
              <ShieldAlert className="w-5 h-5" />
              تأكيد قفل النشر الآمن الفوري
            </div>
            <p className="text-xs text-[#cce3d8] leading-relaxed">
              سيقوم هذا الإجراء بإغلاق جميع بوابات الدفع (Google Play وApple IAP والدفع عبر الويب)، وإيقاف جدار الدفع (`monetization_enabled = false`) وتجميد التحصيل (`payments_frozen = true`) فوراً على جميع الأجهزة لضمان قبول التطبيق في مراجعة المتاجر دون التأثير على التراخيص السارية.
            </p>
            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setPanicModalOpen(false)}
                disabled={panicLoading}
                className="rounded-xl bg-[#072017] border border-[#1ca675]/30 px-4 py-2 text-xs font-bold text-[#cce3d8]"
              >
                إلغاء
              </button>
              <button
                type="button"
                onClick={executePanicStoreLock}
                disabled={panicLoading}
                className="rounded-xl bg-rose-600 hover:bg-rose-500 px-4 py-2 text-xs font-extrabold text-white disabled:opacity-50"
              >
                {panicLoading ? "جاري التنفيذ..." : "تأكيد القفل الآمن"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
