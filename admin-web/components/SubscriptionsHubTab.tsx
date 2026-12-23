"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Copy,
  CreditCard,
  Crown,
  Download,
  Gift,
  Lock,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  Smartphone,
  Unlock,
  UserX,
  Wallet,
} from "lucide-react";
import {
  adminApi,
  AdminUser,
  BillingDashboardSnapshot,
  RemoteConfig,
} from "@/lib/api";

type SubSection = "reports" | "subscribers" | "transactions" | "gateways";

const GATEWAY_LABELS: Record<string, string> = {
  google_play: "Google Play",
  apple_iap: "Apple App Store",
  lemonsqueezy: "LemonSqueezy",
  paddle: "Paddle",
  paymob: "Paymob",
  moyasar: "Moyasar",
  stripe: "Stripe",
  license_key: "مفتاح ترخيص",
  admin_comp: "إعفاء مجاني (إداري)",
  manual: "تحويل / دفع يدوي",
  bank_transfer: "تحويل بنكي",
  admin_revoke: "سحب إداري",
  web_checkout: "دفع ويب",
};

const STATUS_BADGES: Record<string, { label: string; cls: string }> = {
  completed: { label: "مدفوعة ✓", cls: "bg-emerald-500/20 text-emerald-300 border-emerald-400/30" },
  comp_free: { label: "إعفاء مجاني 🎁", cls: "bg-amber-500/20 text-[#f4df9b] border-[#dfb953]/35" },
  refunded: { label: "مستردة ↩", cls: "bg-rose-500/20 text-rose-300 border-rose-400/30" },
  cancelled: { label: "ملغاة ✕", cls: "bg-rose-500/20 text-rose-300 border-rose-400/30" },
  revoked: { label: "مسحوبة 🚫", cls: "bg-slate-600/30 text-slate-300 border-slate-500/30" },
};

function fmtMoney(cents: number, currency = "USD") {
  const amt = (Number(cents || 0) / 100).toFixed(2);
  return `${amt} ${currency || "USD"}`;
}

function fmtDate(ts?: number | null) {
  if (!ts) return "مدى الحياة";
  return new Date(ts * 1000).toLocaleDateString("ar-EG", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function SubscriptionsHubTab({
  snapshot,
  allUsers,
  onReloadAll,
  onConfigSaved,
}: {
  snapshot: BillingDashboardSnapshot | null;
  allUsers: AdminUser[];
  onReloadAll: () => Promise<void>;
  onConfigSaved: (cfg: RemoteConfig) => void;
}) {
  const [section, setSection] = useState<SubSection>("reports");
  const [localSnap, setLocalSnap] = useState<BillingDashboardSnapshot | null>(snapshot);
  const [days, setDays] = useState(30);
  const [subFilter, setSubFilter] = useState("all_pro");
  const [subSearch, setSubSearch] = useState("");
  const [txStatus, setTxStatus] = useState("all");
  const [txGateway, setTxGateway] = useState("all");
  const [txSearch, setTxSearch] = useState("");

  // Free Comp Grant form
  const [compUserId, setCompUserId] = useState("");
  const [compDays, setCompDays] = useState(0);
  const [compReason, setCompReason] = useState("إعفاء مجاني من الإدارة");
  const [compQuota, setCompQuota] = useState("");

  // Manual / B2B Payment form
  const [manUserId, setManUserId] = useState("");
  const [manGateway, setManGateway] = useState("bank_transfer");
  const [manPlan, setManPlan] = useState("yearly");
  const [manAmountUsd, setManAmountUsd] = useState("19.99");
  const [manCurrency, setManCurrency] = useState("USD");
  const [manDays, setManDays] = useState(365);
  const [manOrderRef, setManOrderRef] = useState("");
  const [manNote, setManNote] = useState("");
  const [manIssueKey, setManIssueKey] = useState(true);
  const [manMaxDevices, setManMaxDevices] = useState(3);

  // Gateway settings draft
  const [gwDraft, setGwDraft] = useState<RemoteConfig | null>(snapshot?.config || null);
  const [gpSaJson, setGpSaJson] = useState("");
  const [gpManualUid, setGpManualUid] = useState("");
  const [gpManualSku, setGpManualSku] = useState("naqaa_pro_yearly");
  const [gpManualToken, setGpManualToken] = useState("");

  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [copiedKey, setCopiedKey] = useState("");

  useEffect(() => {
    setLocalSnap(snapshot);
    if (snapshot?.config) {
      setGwDraft(snapshot.config);
    }
  }, [snapshot]);

  async function refreshBilling(overrides?: Partial<{
    days: number;
    sub_filter: string;
    sub_search: string;
    tx_status: string;
    tx_gateway: string;
    tx_search: string;
  }>) {
    setBusy(true);
    setErr("");
    try {
      const next = await adminApi.getBillingDashboard({
        days: overrides?.days ?? days,
        sub_filter: overrides?.sub_filter ?? subFilter,
        sub_search: overrides?.sub_search ?? subSearch,
        tx_status: overrides?.tx_status ?? txStatus,
        tx_gateway: overrides?.tx_gateway ?? txGateway,
        tx_search: overrides?.tx_search ?? txSearch,
      });
      setLocalSnap(next);
      setGwDraft(next.config);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر تحديث بيانات الاشتراكات.");
    } finally {
      setBusy(false);
    }
  }

  async function handleFreezeToggle(freeze: boolean) {
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const res = await adminApi.emergencyFreezePayments(
        freeze,
        freeze ? "تجميد وإغلاق المدفوعات من لوحة الإدارة" : "إعادة تشغيل نظام الباقات والمدفوعات"
      );
      onConfigSaved(res.config);
      await onReloadAll();
      await refreshBilling();
      setMsg(
        freeze
          ? "تم إيقاف وتجميد جميع بوابات الدفع وتحويل التطبيق إلى المجاني مؤقتاً ✓"
          : "تم فك تجميد المدفوعات (يمكنك تفعيل كل بوابة على حدة)."
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر تغيير حالة التجميد.");
    } finally {
      setBusy(false);
    }
  }

  async function handleGrantComp(e: React.FormEvent) {
    e.preventDefault();
    if (!compUserId.trim()) {
      setErr("اختر المستخدم أو أدخل المعرّف أولاً.");
      return;
    }
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const res = await adminApi.grantCompFree({
        user_id: compUserId.trim(),
        duration_days: compDays,
        reason: compReason.trim() || "إعفاء مجاني من الإدارة",
        custom_daily_quota: compQuota.trim() ? Number(compQuota) : null,
      });
      setMsg(res.message);
      await onReloadAll();
      await refreshBilling();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر منح الاشتراك المجاني.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRevokeUser(userId: string) {
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const res = await adminApi.revokeSubscription({
        user_id: userId,
        reason: "إلغاء الاشتراك من مركز إدارة الاشتراكات",
        deactivate_licenses: true,
      });
      setMsg(res.message);
      await onReloadAll();
      await refreshBilling();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر إلغاء الاشتراك.");
    } finally {
      setBusy(false);
    }
  }

  async function handleManualPayment(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const cents = Math.max(0, Math.round(Number(manAmountUsd || 0) * 100));
      const res = await adminApi.recordManualTx({
        user_id: manUserId.trim(),
        gateway: manGateway,
        plan_id: manPlan,
        amount_cents: cents,
        currency: manCurrency,
        duration_days: manDays,
        external_order_id: manOrderRef.trim(),
        note: manNote.trim(),
        issue_license_key: manIssueKey,
        max_devices: manMaxDevices,
      });
      setMsg(
        res.license_key
          ? `تم تسجيل الدفعة وإصدار مفتاح الترخيص: ${res.license_key}`
          : "تم تسجيل الدفعة وتحديث صلاحية الاشتراك بنجاح ✓"
      );
      setManOrderRef("");
      setManNote("");
      await onReloadAll();
      await refreshBilling();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر تسجيل الدفعة.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelTx(txId: string, action: "refunded" | "cancelled") {
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const res = await adminApi.cancelOrRefundTx(txId, {
        action,
        reason: action === "refunded" ? "استرداد مالي وإلغاء ترخيص" : "إلغاء معاملة من الإدارة",
      });
      setMsg(`تم تحديث حالة المعاملة إلى (${action === "refunded" ? "مستردة" : "ملغاة"}) وسحب الصلاحية المرتبطة.`);
      await onReloadAll();
      await refreshBilling();
      void res;
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر إلغاء المعاملة.");
    } finally {
      setBusy(false);
    }
  }

  async function saveGatewaySettings(e: React.FormEvent) {
    e.preventDefault();
    if (!gwDraft) return;
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const updated = await adminApi.updateConfig({
        monetization_enabled: gwDraft.monetization_enabled,
        payments_frozen: gwDraft.payments_frozen,
        google_play_enabled: gwDraft.google_play_enabled,
        google_play_package_name: gwDraft.google_play_package_name,
        google_play_sku_monthly: gwDraft.google_play_sku_monthly,
        google_play_sku_yearly: gwDraft.google_play_sku_yearly,
        google_play_sku_lifetime: gwDraft.google_play_sku_lifetime,
        google_play_sku_b2b: gwDraft.google_play_sku_b2b,
        apple_iap_enabled: gwDraft.apple_iap_enabled,
        apple_sku_monthly: gwDraft.apple_sku_monthly,
        apple_sku_yearly: gwDraft.apple_sku_yearly,
        apple_sku_lifetime: gwDraft.apple_sku_lifetime,
        web_checkout_enabled: gwDraft.web_checkout_enabled,
        web_payment_provider: gwDraft.web_payment_provider,
        license_keys_enabled: gwDraft.license_keys_enabled,
        pro_price_monthly_label: gwDraft.pro_price_monthly_label,
        pro_price_yearly_label: gwDraft.pro_price_yearly_label,
        pro_price_lifetime_label: gwDraft.pro_price_lifetime_label,
        pro_price_b2b_label: gwDraft.pro_price_b2b_label,
        pro_checkout_url: gwDraft.pro_checkout_url,
        pro_checkout_monthly_url: gwDraft.pro_checkout_monthly_url,
        pro_checkout_yearly_url: gwDraft.pro_checkout_yearly_url,
        pro_checkout_lifetime_url: gwDraft.pro_checkout_lifetime_url,
        pro_checkout_b2b_url: gwDraft.pro_checkout_b2b_url,
        pro_contact_url: gwDraft.pro_contact_url,
      });
      onConfigSaved(updated.config);
      setGwDraft(updated.config);
      await refreshBilling();
      setMsg("تم حفظ إعدادات بوابات الدفع وقفل النشر بنجاح ✓");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر حفظ إعدادات البوابات.");
    } finally {
      setBusy(false);
    }
  }

  async function switchBillingMode(mode: "free_open" | "web_and_licenses" | "google_play_live") {
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const res = await adminApi.setBillingMode(mode);
      onConfigSaved(res.config);
      setGwDraft(res.config);
      await onReloadAll();
      await refreshBilling();
      const labels = {
        free_open: "تم التبديل للوضع المجاني المفتوح وتجميد الدفع مؤقتاً ✓",
        web_and_licenses: "تم تفعيل وضع الدفع الحالي (مفاتيح الترخيص + بوابة الويب، مع إغلاق Google Play حتى الرفع) ✓",
        google_play_live: "تم تفعيل استقبال اشتراكات Google Play حياً عبر التطبيق ✓",
      };
      setMsg(labels[mode]);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر تبديل وضع الفوترة.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveGoogleSa() {
    if (!gpSaJson.trim()) {
      setErr("الصق محتوى ملف Google Play Service Account JSON أولاً.");
      return;
    }
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const res = await adminApi.saveGooglePlayCredentials(gpSaJson.trim());
      setGpSaJson("");
      await refreshBilling();
      setMsg(res.message);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر حفظ حساب خدمة Google Play.");
    } finally {
      setBusy(false);
    }
  }

  async function handleTestGooglePlay() {
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const res = await adminApi.testGooglePlayConnection();
      setMsg(res.message);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "فشل اختبار الاتصال مع Google Play API.");
    } finally {
      setBusy(false);
    }
  }

  async function handleVerifyGoogleManual() {
    if (!gpManualUid.trim() || !gpManualToken.trim()) {
      setErr("أدخل معرّف المستخدم ورمز شراء Google Play (purchase_token).");
      return;
    }
    setBusy(true);
    setMsg("");
    setErr("");
    try {
      const res = await adminApi.verifyGooglePlayManual({
        user_id: gpManualUid.trim(),
        product_id: gpManualSku.trim() || "naqaa_pro_yearly",
        purchase_token: gpManualToken.trim(),
        is_subscription: !gpManualSku.toLowerCase().includes("lifetime"),
      });
      setGpManualToken("");
      await onReloadAll();
      await refreshBilling();
      setMsg(res.message);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "تعذر التحقق من إيصال Google Play.");
    } finally {
      setBusy(false);
    }
  }

  const reports = localSnap?.reports;
  const gateways = localSnap?.gateways;
  const subscribers = localSnap?.subscribers || [];
  const transactions = localSnap?.transactions || [];
  const nonAdminUsers = allUsers.filter((u) => u.role !== "admin");
  const maxDailyRev = Math.max(
    100,
    ...(reports?.daily_series || []).map((d) => d.revenue_cents)
  );

  return (
    <div className="space-y-5 animate-reveal">
      {/* Top Emergency Control & Sub-Navigation */}
      <div className="card-sanctuary-glow rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3.5">
          <div className="w-12 h-12 rounded-2xl bg-[#dfb953]/15 border border-[#dfb953]/40 flex items-center justify-center">
            <Wallet className="w-6 h-6 text-[#f4df9b]" />
          </div>
          <div>
            <h2 className="text-base font-extrabold text-[#f7f4ec]">
              مركز الاشتراكات والمدفوعات والتقارير المالية
            </h2>
            <p className="text-xs text-[#9ac3b0]">
              تحكم كامل: إيقاف المدفوعات، منح الإعفاءات المجانية لأي مستخدم، إلغاء الاشتراكات، وإدارة Google Play وبوابات الدفع.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {gateways?.payments_frozen ? (
            <button
              disabled={busy}
              onClick={() => handleFreezeToggle(false)}
              className="rounded-xl bg-emerald-500/20 border border-emerald-400/40 px-3.5 py-2 text-xs font-bold text-emerald-200 hover:bg-emerald-500/30 flex items-center gap-1.5"
            >
              <Unlock className="w-3.5 h-3.5" />
              المدفوعات مجمدة (فك التجميد)
            </button>
          ) : (
            <button
              disabled={busy}
              onClick={() => handleFreezeToggle(true)}
              className="rounded-xl bg-rose-500/20 border border-rose-400/45 px-3.5 py-2 text-xs font-bold text-rose-200 hover:bg-rose-500/30 flex items-center gap-1.5"
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              إلغاء وتجميد كل المدفوعات فوراً
            </button>
          )}
          <button
            disabled={busy}
            onClick={() => refreshBilling()}
            className="btn-emerald rounded-xl px-3.5 py-2 text-xs font-bold text-white flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`} />
            تحديث
          </button>
        </div>
      </div>

      {/* Store-Review Safety Banner + 1-Click Mode Switcher */}
      <div className="rounded-2xl bg-[#072017]/90 border border-[#dfb953]/30 px-4 py-3.5 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-[#f4df9b]">
            <Lock className="w-4 h-4 shrink-0 text-[#dfb953]" />
            <span>
              <strong>حماية نشر المتاجر:</strong> بوابة الدفع عبر{" "}
              <span className="font-mono">Google Play</span>{" "}
              {gateways?.google_play.enabled ? (
                <span className="text-emerald-300 font-bold">مفعّلة حياً</span>
              ) : (
                <span className="text-amber-300 font-bold">مغلقة حالياً من التحكم</span>
              )}{" "}
              · ووضع الربح العام{" "}
              {gateways?.monetization_enabled && !gateways?.payments_frozen ? (
                <span className="text-emerald-300 font-bold">نشط</span>
              ) : (
                <span className="text-sky-300 font-bold">مغلق (التطبيق يعمل بسلاسة دون حواجز دفع)</span>
              )}
            </span>
          </div>
          <button
            onClick={() => setSection("gateways")}
            className="px-3 py-1 rounded-lg bg-[#0d3325] border border-[#1db983]/35 text-[#e6f0eb] hover:border-[#dfb953] font-bold"
          >
            ضبط البوابات & Google Play
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-[#1db983]/15">
          <span className="text-[#9ac3b0] font-semibold">تبديل الوضع السريع:</span>
          <button
            type="button"
            disabled={busy}
            onClick={() => switchBillingMode("free_open")}
            className={`px-3 py-1.5 rounded-xl font-bold border transition ${
              !gateways?.monetization_enabled || gateways?.payments_frozen
                ? "bg-sky-500/20 text-sky-200 border-sky-400/45"
                : "bg-[#051a13] text-[#9ac3b0] border-[#1db983]/20 hover:border-sky-400/40"
            }`}
          >
            1) وضع مجاني مفتوح (بدون دفع)
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => switchBillingMode("web_and_licenses")}
            className={`px-3 py-1.5 rounded-xl font-bold border transition ${
              gateways?.monetization_enabled && !gateways?.payments_frozen && !gateways?.google_play.enabled
                ? "bg-amber-500/20 text-[#f4df9b] border-[#dfb953]/50"
                : "bg-[#051a13] text-[#9ac3b0] border-[#1db983]/20 hover:border-[#dfb953]/40"
            }`}
          >
            2) الوضع الحالي (مفاتيح + ويب · Google Play مغلق)
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => switchBillingMode("google_play_live")}
            className={`px-3 py-1.5 rounded-xl font-bold border transition ${
              gateways?.monetization_enabled && !gateways?.payments_frozen && gateways?.google_play.enabled
                ? "bg-emerald-500/25 text-emerald-200 border-emerald-400/50"
                : "bg-[#051a13] text-[#9ac3b0] border-[#1db983]/20 hover:border-emerald-400/40"
            }`}
          >
            3) وضع متجر Google Play حيّ
          </button>
        </div>
      </div>

      {/* Section Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: "reports" as const, label: "التقارير المالية والإحصائيات", icon: BarChart3 },
          { id: "subscribers" as const, label: "المشتركون والإعفاء المجاني 🎁", icon: Gift },
          { id: "transactions" as const, label: "سجل المدفوعات والاسترداد", icon: CreditCard },
          { id: "gateways" as const, label: "بوابات الدفع و Google Play", icon: Smartphone },
        ].map((item) => (
          <button
            key={item.id}
            onClick={() => setSection(item.id)}
            className={`px-4 py-2.5 rounded-xl text-xs font-bold flex items-center gap-2 transition ${
              section === item.id
                ? "bg-gradient-to-l from-[#1db983] to-[#0f7751] text-white border border-[#f4df9b]/35 shadow-lg"
                : "bg-[#061c14] text-[#9ac3b0] border border-[#1db983]/20 hover:text-white"
            }`}
          >
            <item.icon className="w-4 h-4" />
            {item.label}
          </button>
        ))}
      </div>

      {msg && (
        <div className="rounded-xl bg-emerald-500/15 border border-emerald-400/40 px-4 py-2.5 text-xs text-emerald-200 font-semibold">
          {msg}
        </div>
      )}
      {err && (
        <div className="rounded-xl bg-rose-500/15 border border-rose-400/40 px-4 py-2.5 text-xs text-rose-200 font-semibold">
          {err}
        </div>
      )}

      {/* ══════════════ SECTION 1: FINANCIAL REPORTS ══════════════ */}
      {section === "reports" && reports && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs">
              <span className="text-[#9ac3b0]">نطاق التقرير:</span>
              {[7, 30, 90].map((d) => (
                <button
                  key={d}
                  onClick={() => {
                    setDays(d);
                    refreshBilling({ days: d });
                  }}
                  className={`px-3 py-1.5 rounded-lg font-bold ${
                    days === d
                      ? "bg-[#1ca675] text-white"
                      : "bg-[#051a13] text-[#9ac3b0] border border-[#1db983]/20"
                  }`}
                >
                  {d} يوماً
                </button>
              ))}
            </div>
            <button
              onClick={() => adminApi.downloadBillingCsv(txStatus, txGateway).catch((e) => setErr(e.message))}
              className="rounded-xl bg-[#051a13] border border-[#dfb953]/40 px-3.5 py-2 text-xs font-bold text-[#f4df9b] hover:border-[#dfb953] flex items-center gap-1.5"
            >
              <Download className="w-3.5 h-3.5" />
              تصدير التقرير المالي CSV (آمن)
            </button>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
            {[
              {
                label: "صافي الإيرادات",
                value: fmtMoney(reports.net_revenue_cents),
                sub: `${reports.completed_tx_count} عملية ناجحة`,
                accent: "text-[#4ce0a8]",
              },
              {
                label: "إجمالي المدفوع",
                value: fmtMoney(reports.gross_revenue_cents),
                sub: `مسترد: ${fmtMoney(reports.refunded_cents)}`,
                accent: "text-[#f4df9b]",
              },
              {
                label: "مشتركو VIP النشطون",
                value: String(reports.active_pro),
                sub: `مدفوع: ${reports.paid_pro} · مجاني: ${reports.comp_free_pro}`,
                accent: "text-white",
              },
              {
                label: "إعفاءات مجانية فعّالة",
                value: String(reports.comp_free_pro),
                sub: `${reports.comp_tx_count} منحة مسجلة`,
                accent: "text-amber-300",
              },
              {
                label: "نسبة التحويل لـ VIP",
                value: `${reports.conversion_pct}%`,
                sub: `تحويل مدفوع: ${reports.paid_conversion_pct}%`,
                accent: "text-sky-300",
              },
              {
                label: "تنتهي خلال 7 أيام",
                value: String(reports.expiring_7d),
                sub: `مستردات: ${reports.refunded_tx_count}`,
                accent: reports.expiring_7d > 0 ? "text-amber-300" : "text-[#9ac3b0]",
              },
            ].map((k) => (
              <div key={k.label} className="card-glass rounded-2xl p-4 space-y-1">
                <div className="text-[11px] text-[#8cb6a3]">{k.label}</div>
                <div className={`text-lg font-extrabold tabular-nums ${k.accent}`}>{k.value}</div>
                <div className="text-[11px] text-[#7da793]">{k.sub}</div>
              </div>
            ))}
          </div>

          {/* 14-Day Revenue Activity Chart */}
          <div className="card-glass rounded-2xl p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-bold text-[#f7f4ec]">التدفق المالي اليومي (آخر 14 يوماً)</div>
              <div className="flex items-center gap-4 text-[11px] text-[#9ac3b0]">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-[#1db983]" /> إيراد مدفوع
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-[#dfb953]" /> منح مجانية
                </span>
              </div>
            </div>
            <div className="grid grid-cols-14 gap-1.5 items-end h-36 pt-2" style={{ gridTemplateColumns: "repeat(14, minmax(0, 1fr))" }}>
              {reports.daily_series.map((d) => {
                const hPct = Math.max(6, Math.round((d.revenue_cents / maxDailyRev) * 100));
                return (
                  <div key={d.date} className="flex flex-col items-center justify-end h-full gap-1 group">
                    <div className="text-[10px] text-[#f4df9b] opacity-0 group-hover:opacity-100 transition tabular-nums">
                      {d.revenue_cents > 0 ? `$${(d.revenue_cents / 100).toFixed(0)}` : d.comp_count ? `${d.comp_count}🎁` : "0"}
                    </div>
                    <div className="w-full flex flex-col justify-end h-24 bg-[#041811]/70 rounded-md overflow-hidden p-0.5">
                      <div
                        style={{ height: `${d.revenue_cents > 0 ? hPct : d.comp_count > 0 ? 18 : 4}%` }}
                        className={`w-full rounded-sm transition-all ${
                          d.revenue_cents > 0
                            ? "bg-gradient-to-t from-[#0f7751] to-[#4ce0a8]"
                            : d.comp_count > 0
                            ? "bg-[#dfb953]/75"
                            : "bg-[#1db983]/15"
                        }`}
                      />
                    </div>
                    <span className="text-[9px] text-[#7da793] tabular-nums">{d.date.slice(5)}</span>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="card-glass rounded-2xl p-5 space-y-3">
              <div className="text-sm font-bold text-[#f7f4ec]">التوزيع حسب بوابة الدفع / المصدر</div>
              {reports.by_gateway.length === 0 ? (
                <p className="text-xs text-[#8cb6a3]">لا توجد معاملات مسجلة بعد.</p>
              ) : (
                <div className="space-y-2.5 text-xs">
                  {reports.by_gateway.map((g) => (
                    <div key={g.gateway} className="flex items-center justify-between rounded-xl bg-[#051a13] px-3.5 py-2.5 border border-[#1db983]/15">
                      <div>
                        <div className="font-bold text-[#f7f4ec]">{GATEWAY_LABELS[g.gateway] || g.gateway}</div>
                        <div className="text-[11px] text-[#8cb6a3]">{g.count} عملية</div>
                      </div>
                      <div className="text-left tabular-nums">
                        <div className="font-bold text-[#4ce0a8]">{fmtMoney(g.revenue_cents)}</div>
                        {g.refunded_cents > 0 && (
                          <div className="text-[11px] text-rose-300">مسترد: {fmtMoney(g.refunded_cents)}</div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="card-glass rounded-2xl p-5 space-y-3">
              <div className="text-sm font-bold text-[#f7f4ec]">التوزيع حسب الباقة</div>
              {reports.by_plan.length === 0 ? (
                <p className="text-xs text-[#8cb6a3]">لا توجد باقات مفعّلة بعد.</p>
              ) : (
                <div className="space-y-2.5 text-xs">
                  {reports.by_plan.map((p) => (
                    <div key={p.plan_id} className="flex items-center justify-between rounded-xl bg-[#051a13] px-3.5 py-2.5 border border-[#1db983]/15">
                      <div>
                        <div className="font-bold text-[#f4df9b]">{p.plan_id}</div>
                        <div className="text-[11px] text-[#8cb6a3]">{p.count} اشتراك</div>
                      </div>
                      <div className="font-bold text-[#4ce0a8] tabular-nums">{fmtMoney(p.revenue_cents)}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ══════════════ SECTION 2: SUBSCRIBERS & FREE COMP OVERRIDES ══════════════ */}
      {section === "subscribers" && (
        <div className="space-y-5">
          {/* Grant Free Comp VIP Form */}
          <form onSubmit={handleGrantComp} className="card-sanctuary-glow rounded-2xl p-5 space-y-4">
            <div className="flex items-center gap-2 text-sm font-extrabold text-[#f4df9b]">
              <Gift className="w-5 h-5 text-[#dfb953]" />
              <span>منح اشتراك مجاني VIP (إعفاء كامل من الدفع لمن تريد)</span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
              <div className="lg:col-span-2">
                <label className="block text-[#9ac3b0] mb-1">المستخدم / الجهاز / حساب تيليجرام</label>
                <div className="flex gap-2">
                  <select
                    value={compUserId}
                    onChange={(e) => setCompUserId(e.target.value)}
                    className="flex-1 rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec]"
                  >
                    <option value="">-- اختر مستخدماً من القائمة --</option>
                    {nonAdminUsers.map((u) => (
                      <option key={u.user_id} value={u.user_id}>
                        {u.display_name} ({u.platform === "telegram" ? "تيليجرام" : "تطبيق"} · {u.user_id})
                        {u.is_pro ? " [VIP]" : ""}
                      </option>
                    ))}
                  </select>
                  <input
                    dir="ltr"
                    value={compUserId}
                    onChange={(e) => setCompUserId(e.target.value)}
                    placeholder="user_id"
                    className="w-32 rounded-xl bg-[#051a13] border border-[#1db983]/30 px-2.5 py-2 text-[#f4df9b] font-mono"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[#9ac3b0] mb-1">مدة الإعفاء المجاني</label>
                <select
                  value={compDays}
                  onChange={(e) => setCompDays(Number(e.target.value))}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec]"
                >
                  <option value={0}>مفتوح (مدى الحياة)</option>
                  <option value={7}>7 أيام (تجريبي)</option>
                  <option value={30}>30 يوماً (شهر)</option>
                  <option value={90}>90 يوماً (3 أشهر)</option>
                  <option value={365}>365 يوماً (سنة كاملة)</option>
                </select>
              </div>
              <div>
                <label className="block text-[#9ac3b0] mb-1">حصة يومية خاصة (اختياري)</label>
                <input
                  type="number"
                  min={0}
                  value={compQuota}
                  onChange={(e) => setCompQuota(e.target.value)}
                  placeholder="فارغ = VIP مفتوح"
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec]"
                />
              </div>
              <div>
                <label className="block text-[#9ac3b0] mb-1">سبب الإعفاء</label>
                <div className="flex gap-2">
                  <input
                    value={compReason}
                    onChange={(e) => setCompReason(e.target.value)}
                    className="flex-1 rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec]"
                  />
                  <button
                    type="submit"
                    disabled={busy}
                    className="btn-emerald px-4 py-2 rounded-xl text-white font-bold whitespace-nowrap"
                  >
                    منح 🎁
                  </button>
                </div>
              </div>
            </div>
          </form>

          {/* Filter & Search Subscribers */}
          <div className="card-glass rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-4 h-4 text-[#8cb6a3] absolute right-3 top-1/2 -translate-y-1/2" />
              <input
                value={subSearch}
                onChange={(e) => {
                  const v = e.target.value;
                  setSubSearch(v);
                  refreshBilling({ sub_search: v });
                }}
                placeholder="بحث باسم المستخدم أو المعرف أو سبب الإعفاء..."
                className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 pr-9 pl-3 py-2 text-xs text-[#f7f4ec]"
              />
            </div>
            <div className="flex flex-wrap gap-1.5">
              {[
                { id: "all_pro", label: "كل VIP" },
                { id: "comp_free", label: "الإعفاء المجاني 🎁" },
                { id: "paid", label: "المدفوع فقط" },
                { id: "expiring_soon", label: "قريب الانتهاء (7ي)" },
                { id: "free_users", label: "المجانيون" },
              ].map((f) => (
                <button
                  key={f.id}
                  onClick={() => {
                    setSubFilter(f.id);
                    refreshBilling({ sub_filter: f.id });
                  }}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold ${
                    subFilter === f.id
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
                  <th className="p-3.5">المستخدم</th>
                  <th className="p-3.5">نوع الاشتراك</th>
                  <th className="p-3.5">المصدر / الخطة</th>
                  <th className="p-3.5">تاريخ الانتهاء</th>
                  <th className="p-3.5">ملاحظة / سبب الإعفاء</th>
                  <th className="p-3.5">تحكم فوري</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1db983]/10">
                {subscribers.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="p-6 text-center text-[#8cb6a3]">
                      لا يوجد مشتركون مطابقون لهذا الفلتر.
                    </td>
                  </tr>
                ) : (
                  subscribers.map((u) => (
                    <tr key={u.user_id} className="hover:bg-[#0d2f23]/45">
                      <td className="p-3.5">
                        <div className="font-bold text-[#f7f4ec]">{u.display_name}</div>
                        <div className="text-[11px] text-[#7da793] font-mono" dir="ltr">
                          {u.user_id} · {u.platform === "telegram" ? "Telegram" : "App"}
                        </div>
                      </td>
                      <td className="p-3.5">
                        {u.is_comp_free ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-bold bg-amber-500/20 text-[#f4df9b] border border-[#dfb953]/35">
                            <Gift className="w-3 h-3" /> إعفاء مجاني
                          </span>
                        ) : u.is_pro ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-bold bg-emerald-500/20 text-emerald-300">
                            <Crown className="w-3 h-3" /> VIP مدفوع
                          </span>
                        ) : (
                          <span className="px-2.5 py-1 rounded-full text-[11px] bg-slate-700/30 text-slate-300">
                            مجاني
                          </span>
                        )}
                      </td>
                      <td className="p-3.5 text-[#cce3d8]">
                        {GATEWAY_LABELS[u.vip_source || ""] || u.vip_source || "—"}
                        {u.vip_plan ? ` · ${u.vip_plan}` : ""}
                      </td>
                      <td className="p-3.5 text-[#f7f4ec]">{u.is_pro ? fmtDate(u.vip_expires_at) : "—"}</td>
                      <td className="p-3.5 text-[#9ac3b0]">{u.comp_reason || "—"}</td>
                      <td className="p-3.5 flex flex-wrap gap-1.5">
                        <button
                          disabled={busy}
                          onClick={() => {
                            setCompUserId(u.user_id);
                            adminApi
                              .grantCompFree({
                                user_id: u.user_id,
                                duration_days: 0,
                                reason: "إعفاء مجاني مدى الحياة",
                              })
                              .then(async (r) => {
                                setMsg(r.message);
                                await onReloadAll();
                                await refreshBilling();
                              })
                              .catch((e) => setErr(e.message));
                          }}
                          className="px-2.5 py-1 rounded-lg bg-amber-500/15 border border-[#dfb953]/35 text-[#f4df9b] hover:bg-amber-500/25 font-bold"
                        >
                          مجاني دائم 🎁
                        </button>
                        {u.is_pro && (
                          <button
                            disabled={busy}
                            onClick={() => handleRevokeUser(u.user_id)}
                            className="px-2.5 py-1 rounded-lg bg-rose-500/20 text-rose-300 hover:bg-rose-500/30 font-bold inline-flex items-center gap-1"
                          >
                            <UserX className="w-3 h-3" />
                            إلغاء الاشتراك
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ══════════════ SECTION 3: TRANSACTIONS & REFUND/CANCEL ══════════════ */}
      {section === "transactions" && (
        <div className="space-y-5">
          <form onSubmit={handleManualPayment} className="card-sanctuary-glow rounded-2xl p-5 space-y-4">
            <div className="flex items-center gap-2 text-sm font-extrabold text-[#f4df9b]">
              <Plus className="w-4 h-4 text-[#dfb953]" />
              <span>تسجيل دفعة يدوية / تحويل بنكي / ترخيص مسجد B2B</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 text-xs">
              <div>
                <label className="block text-[#9ac3b0] mb-1">المستخدم (اختياري)</label>
                <select
                  value={manUserId}
                  onChange={(e) => setManUserId(e.target.value)}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-2.5 py-2 text-[#f7f4ec]"
                >
                  <option value="">-- إصدار مفتاح فقط --</option>
                  {nonAdminUsers.map((u) => (
                    <option key={u.user_id} value={u.user_id}>
                      {u.display_name} ({u.user_id})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[#9ac3b0] mb-1">وسيلة الدفع</label>
                <select
                  value={manGateway}
                  onChange={(e) => setManGateway(e.target.value)}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-2.5 py-2 text-[#f7f4ec]"
                >
                  <option value="bank_transfer">تحويل بنكي</option>
                  <option value="paymob">Paymob / فوري</option>
                  <option value="moyasar">Moyasar / مدى</option>
                  <option value="manual">نقدي / B2B مباشر</option>
                </select>
              </div>
              <div>
                <label className="block text-[#9ac3b0] mb-1">المبلغ والعملة</label>
                <div className="flex gap-1.5">
                  <input
                    dir="ltr"
                    type="number"
                    step="0.01"
                    value={manAmountUsd}
                    onChange={(e) => setManAmountUsd(e.target.value)}
                    className="w-20 rounded-xl bg-[#051a13] border border-[#1db983]/30 px-2.5 py-2 text-[#f7f4ec]"
                  />
                  <select
                    value={manCurrency}
                    onChange={(e) => setManCurrency(e.target.value)}
                    className="flex-1 rounded-xl bg-[#051a13] border border-[#1db983]/30 px-2 py-2 text-[#f7f4ec]"
                  >
                    <option value="USD">USD</option>
                    <option value="SAR">SAR</option>
                    <option value="EGP">EGP</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-[#9ac3b0] mb-1">الباقة والمدة</label>
                <select
                  value={`${manPlan}:${manDays}`}
                  onChange={(e) => {
                    const [pl, dy] = e.target.value.split(":");
                    setManPlan(pl);
                    setManDays(Number(dy));
                    if (pl === "b2b") setManMaxDevices(5);
                  }}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-2.5 py-2 text-[#f7f4ec]"
                >
                  <option value="monthly:30">شهري (30 يوماً)</option>
                  <option value="yearly:365">سنوي (365 يوماً)</option>
                  <option value="lifetime:0">مدى الحياة (دائم)</option>
                  <option value="b2b:365">مساجد B2B (5 أجهزة)</option>
                </select>
              </div>
              <div>
                <label className="block text-[#9ac3b0] mb-1">مرجع التحويل / ملاحظة</label>
                <input
                  value={manNote}
                  onChange={(e) => setManNote(e.target.value)}
                  placeholder="مثال: حوالة جامع النور #412"
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-2.5 py-2 text-[#f7f4ec]"
                />
              </div>
              <div className="flex flex-col justify-end gap-1.5">
                <label className="flex items-center gap-1.5 text-[11px] text-[#cce3d8] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={manIssueKey}
                    onChange={(e) => setManIssueKey(e.target.checked)}
                    className="w-3.5 h-3.5 accent-[#dfb953]"
                  />
                  توليد مفتاح NQ-PRO ({manMaxDevices} أجهزة)
                </label>
                <button
                  type="submit"
                  disabled={busy}
                  className="btn-emerald px-3 py-2 rounded-xl text-white font-bold"
                >
                  تسجيل وتفعيل ✓
                </button>
              </div>
            </div>
          </form>

          <div className="card-glass rounded-2xl p-4 flex flex-wrap items-center gap-3 justify-between">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-4 h-4 text-[#8cb6a3] absolute right-3 top-1/2 -translate-y-1/2" />
              <input
                value={txSearch}
                onChange={(e) => {
                  setTxSearch(e.target.value);
                  refreshBilling({ tx_search: e.target.value });
                }}
                placeholder="بحث برقم المعاملة أو المفتاح أو الملاحظة..."
                className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 pr-9 pl-3 py-2 text-xs text-[#f7f4ec]"
              />
            </div>
            <div className="flex flex-wrap gap-2 text-xs">
              <select
                value={txStatus}
                onChange={(e) => {
                  setTxStatus(e.target.value);
                  refreshBilling({ tx_status: e.target.value });
                }}
                className="rounded-xl bg-[#051a13] border border-[#1db983]/25 px-3 py-2 text-[#f7f4ec]"
              >
                <option value="all">كل الحالات</option>
                <option value="completed">مدفوعة</option>
                <option value="comp_free">إعفاء مجاني</option>
                <option value="refunded">مستردة</option>
                <option value="cancelled">ملغاة</option>
                <option value="revoked">مسحوبة</option>
              </select>
              <select
                value={txGateway}
                onChange={(e) => {
                  setTxGateway(e.target.value);
                  refreshBilling({ tx_gateway: e.target.value });
                }}
                className="rounded-xl bg-[#051a13] border border-[#1db983]/25 px-3 py-2 text-[#f7f4ec]"
              >
                <option value="all">كل البوابات</option>
                <option value="google_play">Google Play</option>
                <option value="apple_iap">Apple Store</option>
                <option value="lemonsqueezy">LemonSqueezy</option>
                <option value="paddle">Paddle</option>
                <option value="paymob">Paymob</option>
                <option value="bank_transfer">تحويل بنكي</option>
                <option value="license_key">مفتاح ترخيص</option>
                <option value="admin_comp">إعفاء إداري</option>
              </select>
            </div>
          </div>

          <div className="card-glass rounded-2xl overflow-x-auto">
            <table className="w-full text-right text-xs">
              <thead>
                <tr className="border-b border-[#dfb953]/15 text-[#8cb6a3] bg-[#041811]/55">
                  <th className="p-3.5">التاريخ والمعاملة</th>
                  <th className="p-3.5">المستخدم</th>
                  <th className="p-3.5">البوابة / الخطة</th>
                  <th className="p-3.5">المبلغ</th>
                  <th className="p-3.5">المفتاح / المرجع</th>
                  <th className="p-3.5">الحالة</th>
                  <th className="p-3.5">تحكم</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1db983]/10">
                {transactions.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="p-6 text-center text-[#8cb6a3]">
                      لا توجد معاملات مالية مسجلة حتى الآن.
                    </td>
                  </tr>
                ) : (
                  transactions.map((tx) => {
                    const badge = STATUS_BADGES[tx.status] || {
                      label: tx.status,
                      cls: "bg-slate-600/25 text-slate-300 border-slate-500/30",
                    };
                    return (
                      <tr key={tx.tx_id} className="hover:bg-[#0d2f23]/45">
                        <td className="p-3.5">
                          <div className="font-semibold text-[#f7f4ec]">{fmtDate(tx.created_at)}</div>
                          <div className="text-[11px] font-mono text-[#7da793]" dir="ltr">
                            {tx.tx_id}
                          </div>
                        </td>
                        <td className="p-3.5">
                          <div className="text-[#f7f4ec]">{tx.user_display_name || "—"}</div>
                          <div className="text-[11px] font-mono text-[#7da793]" dir="ltr">
                            {tx.user_id || "Key-only"}
                          </div>
                        </td>
                        <td className="p-3.5 text-[#cce3d8]">
                          <div className="font-bold">{GATEWAY_LABELS[tx.gateway] || tx.gateway}</div>
                          <div className="text-[11px] text-[#8cb6a3]">{tx.plan_id}</div>
                        </td>
                        <td className="p-3.5 font-bold text-[#4ce0a8] tabular-nums">
                          {tx.status === "comp_free" ? "مجاني" : fmtMoney(tx.amount_cents, tx.currency)}
                        </td>
                        <td className="p-3.5">
                          {tx.license_key && (
                            <button
                              type="button"
                              onClick={() => {
                                navigator.clipboard?.writeText(tx.license_key);
                                setCopiedKey(tx.tx_id);
                                setTimeout(() => setCopiedKey(""), 1600);
                              }}
                              className="inline-flex items-center gap-1 font-mono text-[#f4df9b] hover:underline"
                              dir="ltr"
                            >
                              <Copy className="w-3 h-3" />
                              {copiedKey === tx.tx_id ? "تم النسخ ✓" : tx.license_key}
                            </button>
                          )}
                          {tx.external_order_id && (
                            <div className="text-[11px] text-[#8cb6a3] font-mono" dir="ltr">
                              #{tx.external_order_id}
                            </div>
                          )}
                          {tx.note && <div className="text-[11px] text-[#9ac3b0]">{tx.note}</div>}
                        </td>
                        <td className="p-3.5">
                          <span className={`px-2.5 py-1 rounded-full text-[11px] font-bold border ${badge.cls}`}>
                            {badge.label}
                          </span>
                        </td>
                        <td className="p-3.5">
                          {(tx.status === "completed" || tx.status === "comp_free") && (
                            <div className="flex flex-wrap gap-1.5">
                              <button
                                disabled={busy}
                                onClick={() => handleCancelTx(tx.tx_id, "cancelled")}
                                className="px-2.5 py-1 rounded-lg bg-rose-500/20 text-rose-200 hover:bg-rose-500/30 font-bold"
                              >
                                إلغاء وسحب
                              </button>
                              {tx.amount_cents > 0 && (
                                <button
                                  disabled={busy}
                                  onClick={() => handleCancelTx(tx.tx_id, "refunded")}
                                  className="px-2.5 py-1 rounded-lg bg-amber-500/20 text-amber-200 hover:bg-amber-500/30 font-bold inline-flex items-center gap-1"
                                >
                                  <RotateCcw className="w-3 h-3" /> استرداد
                                </button>
                              )}
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ══════════════ SECTION 4: GATEWAYS & GOOGLE PLAY LOCK ══════════════ */}
      {section === "gateways" && gwDraft && gateways && (
        <form onSubmit={saveGatewaySettings} className="space-y-5">
          {/* Global Monetization & Kill-Switch Card */}
          <div className="card-sanctuary-glow rounded-2xl p-5 space-y-4">
            <div className="text-sm font-extrabold text-[#f4df9b]">
              المفاتيح الرئيسية للربح والمدفوعات (تحكم قبل وبعد نشر المتجر)
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              <label className="rounded-xl bg-[#051a13] p-4 border border-[#dfb953]/30 flex items-center justify-between gap-3 cursor-pointer">
                <div>
                  <div className="font-bold text-[#f7f4ec]">تفعيل نظام الباقات (Freemium Pro)</div>
                  <div className="text-[11px] text-[#8cb6a3] mt-0.5">
                    إظهار باقة نقاء برو وتطبيق حدود الباقة المجانية
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={Boolean(gwDraft.monetization_enabled)}
                  onChange={(e) => setGwDraft({ ...gwDraft, monetization_enabled: e.target.checked })}
                  className="w-5 h-5 accent-[#dfb953]"
                />
              </label>

              <label className="rounded-xl bg-[#051a13] p-4 border border-rose-400/30 flex items-center justify-between gap-3 cursor-pointer">
                <div>
                  <div className="font-bold text-rose-200">إغلاق وتجميد المدفوعات بالكامل</div>
                  <div className="text-[11px] text-[#8cb6a3] mt-0.5">
                    يوقف كل بوابات الدفع والتحقق فوراً ويجعل التطبيق مجانياً
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={Boolean(gwDraft.payments_frozen)}
                  onChange={(e) => setGwDraft({ ...gwDraft, payments_frozen: e.target.checked })}
                  className="w-5 h-5 accent-rose-500"
                />
              </label>

              <label className="rounded-xl bg-[#051a13] p-4 border border-[#1db983]/30 flex items-center justify-between gap-3 cursor-pointer">
                <div>
                  <div className="font-bold text-[#f7f4ec]">تفعيل مفاتيح الترخيص (NQ-PRO)</div>
                  <div className="text-[11px] text-[#8cb6a3] mt-0.5">
                    يسمح بالإهداء والتراخيص اليدوية للمساجد والويندوز
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={gwDraft.license_keys_enabled !== false}
                  onChange={(e) => setGwDraft({ ...gwDraft, license_keys_enabled: e.target.checked })}
                  className="w-5 h-5 accent-[#1db983]"
                />
              </label>
            </div>
          </div>

          {/* Google Play Billing Card — Locked OFF until App Store Publish */}
          <div className="card-glass rounded-2xl p-5 space-y-4 border border-[#1db983]/25">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-emerald-500/15 border border-emerald-400/30 flex items-center justify-center">
                  <Smartphone className="w-5 h-5 text-emerald-300" />
                </div>
                <div>
                  <div className="text-sm font-extrabold text-[#f7f4ec] flex items-center gap-2">
                    <span>بوابة دفع Google Play Billing</span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                        gwDraft.google_play_enabled
                          ? "bg-emerald-500/20 text-emerald-300"
                          : "bg-amber-500/20 text-amber-300"
                      }`}
                    >
                      {gwDraft.google_play_enabled ? "مفعّلة حياً" : "مغلقة افتراضياً للنشر الآمن"}
                    </span>
                  </div>
                  <div className="text-[11px] text-[#8cb6a3]">
                    حساب الخدمة في Vercel:{" "}
                    {gateways.google_play.credentials_configured ? (
                      <span className="text-emerald-300 font-semibold">
                        مضبوط ✓ ({gateways.google_play.service_account_hint || "Service Account"})
                      </span>
                    ) : (
                      <span className="text-amber-300">
                        أضف GOOGLE_PLAY_SERVICE_ACCOUNT_JSON في Vercel عند جاهزية النشر
                      </span>
                    )}
                  </div>
                </div>
              </div>

              <label className="inline-flex items-center gap-2 rounded-xl bg-[#051a13] border border-[#1db983]/35 px-3.5 py-2 text-xs font-bold text-[#f7f4ec] cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(gwDraft.google_play_enabled)}
                  onChange={(e) => setGwDraft({ ...gwDraft, google_play_enabled: e.target.checked })}
                  className="w-4 h-4 accent-[#1db983]"
                />
                تفعيل الدفع داخل التطبيق عبر Google Play
              </label>
            </div>

            {gwDraft.google_play_enabled && !gateways.google_play.credentials_configured && (
              <div className="rounded-xl bg-amber-500/15 border border-amber-400/35 p-3 text-xs text-amber-200 flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                تحذير: قمت بتفعيل Google Play لكن متغير GOOGLE_PLAY_SERVICE_ACCOUNT_JSON غير مضبوط في Vercel؛ سيتم رفض التحقق من الإيصالات بأمان حتى تضيفه.
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-5 gap-3 text-xs" dir="ltr">
              <div>
                <label className="block text-[#8cb6a3] mb-1 text-right">Android Package Name</label>
                <input
                  value={gwDraft.google_play_package_name || "com.naqaatilawah.naqaa_tilawah"}
                  onChange={(e) => setGwDraft({ ...gwDraft, google_play_package_name: e.target.value })}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f4df9b] font-mono"
                />
              </div>
              <div>
                <label className="block text-[#8cb6a3] mb-1 text-right">SKU الشهري</label>
                <input
                  value={gwDraft.google_play_sku_monthly || "naqaa_pro_monthly"}
                  onChange={(e) => setGwDraft({ ...gwDraft, google_play_sku_monthly: e.target.value })}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec] font-mono"
                />
              </div>
              <div>
                <label className="block text-[#8cb6a3] mb-1 text-right">SKU السنوي</label>
                <input
                  value={gwDraft.google_play_sku_yearly || "naqaa_pro_yearly"}
                  onChange={(e) => setGwDraft({ ...gwDraft, google_play_sku_yearly: e.target.value })}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec] font-mono"
                />
              </div>
              <div>
                <label className="block text-[#8cb6a3] mb-1 text-right">SKU مدى الحياة</label>
                <input
                  value={gwDraft.google_play_sku_lifetime || "naqaa_pro_lifetime"}
                  onChange={(e) => setGwDraft({ ...gwDraft, google_play_sku_lifetime: e.target.value })}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec] font-mono"
                />
              </div>
              <div>
                <label className="block text-[#8cb6a3] mb-1 text-right">SKU المساجد B2B</label>
                <input
                  value={gwDraft.google_play_sku_b2b || "naqaa_pro_mosque_b2b"}
                  onChange={(e) => setGwDraft({ ...gwDraft, google_play_sku_b2b: e.target.value })}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/30 px-3 py-2 text-[#f7f4ec] font-mono"
                />
              </div>
            </div>

            {/* Google Play Service Account Vault + Test + RTDN + Manual Receipt Receiver */}
            <div className="rounded-xl bg-[#051a13] border border-[#1db983]/25 p-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-bold text-[#f4df9b]">
                  خزنة حساب خدمة Google Play (Service Account JSON) واختبار الربط
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleTestGooglePlay}
                    className="px-3 py-1.5 rounded-lg bg-[#0d3325] border border-emerald-400/40 text-emerald-200 font-bold hover:brightness-110"
                  >
                    اختبار الاتصال الفعلي مع Google Play API
                  </button>
                  {gateways.google_play.credentials_configured && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        adminApi
                          .clearGooglePlayCredentials()
                          .then(async (r) => {
                            setMsg(r.message);
                            await refreshBilling();
                          })
                          .catch((e) => setErr(e.message));
                      }}
                      className="px-3 py-1.5 rounded-lg bg-rose-500/20 text-rose-200 font-bold"
                    >
                      مسح المفتاح المحفوظ
                    </button>
                  )}
                </div>
              </div>
              <div className="flex flex-col md:flex-row gap-2 items-stretch">
                <textarea
                  rows={2}
                  dir="ltr"
                  value={gpSaJson}
                  onChange={(e) => setGpSaJson(e.target.value)}
                  placeholder='الصق محتوى ملف google-play-service-account.json هنا لحفظه بأمان في الخزنة (بدلاً من Vercel Env إذا أردت)...'
                  className="flex-1 rounded-xl bg-[#04150f] border border-[#1db983]/25 p-2.5 text-[11px] font-mono text-[#e6f0eb]"
                />
                <button
                  type="button"
                  disabled={busy || !gpSaJson.trim()}
                  onClick={handleSaveGoogleSa}
                  className="btn-emerald px-4 py-2 rounded-xl text-white font-bold whitespace-nowrap disabled:opacity-45"
                >
                  حفظ حساب الخدمة
                </button>
              </div>
              <div className="rounded-lg bg-[#041811] border border-[#1db983]/20 px-3 py-2 text-[11px] text-[#9ac3b0]" dir="ltr">
                Google Play RTDN (Pub/Sub Cancellation & Renewal Webhook):{" "}
                {(process.env.NEXT_PUBLIC_API_URL || (typeof window !== "undefined" ? window.location.origin : "https://naqaa-tilawah.vercel.app")).replace(/\/+$/, "")}
                /api/v1/webhooks/google-play
              </div>

              <div className="pt-2 border-t border-[#1db983]/15 grid grid-cols-1 md:grid-cols-4 gap-2 items-center">
                <select
                  value={gpManualUid}
                  onChange={(e) => setGpManualUid(e.target.value)}
                  className="rounded-lg bg-[#041811] border border-[#1db983]/25 px-2.5 py-2 text-[#f7f4ec]"
                >
                  <option value="">-- تلقي/تفعيل إيصال Play لمستخدم --</option>
                  {nonAdminUsers.map((u) => (
                    <option key={u.user_id} value={u.user_id}>
                      {u.display_name} ({u.user_id})
                    </option>
                  ))}
                </select>
                <input
                  dir="ltr"
                  value={gpManualSku}
                  onChange={(e) => setGpManualSku(e.target.value)}
                  placeholder="naqaa_pro_yearly"
                  className="rounded-lg bg-[#041811] border border-[#1db983]/25 px-2.5 py-2 text-[#f7f4ec] font-mono"
                />
                <input
                  dir="ltr"
                  value={gpManualToken}
                  onChange={(e) => setGpManualToken(e.target.value)}
                  placeholder="Google Play purchaseToken..."
                  className="rounded-lg bg-[#041811] border border-[#1db983]/25 px-2.5 py-2 text-[#f7f4ec] font-mono"
                />
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleVerifyGoogleManual}
                  className="rounded-lg bg-[#0b3828] border border-[#dfb953]/40 px-3 py-2 text-[#f4df9b] font-bold hover:bg-[#104934]"
                >
                  فحص وتلقي إيصال Google Play
                </button>
              </div>
            </div>
          </div>

          {/* Apple IAP & Web Checkout Gateways */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="card-glass rounded-2xl p-5 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-sm font-bold text-[#f7f4ec]">Apple App Store IAP</div>
                  <div className="text-[11px] text-[#8cb6a3]">
                    APPLE_SHARED_SECRET:{" "}
                    {gateways.apple_iap.credentials_configured ? (
                      <span className="text-emerald-300">مضبوط ✓</span>
                    ) : (
                      <span className="text-amber-300">غير مضاف في Vercel</span>
                    )}
                  </div>
                </div>
                <label className="flex items-center gap-2 font-bold text-[#f7f4ec] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(gwDraft.apple_iap_enabled)}
                    onChange={(e) => setGwDraft({ ...gwDraft, apple_iap_enabled: e.target.checked })}
                    className="w-4 h-4 accent-[#1db983]"
                  />
                  تفعيل Apple IAP
                </label>
              </div>
              <div className="grid grid-cols-3 gap-2" dir="ltr">
                <input
                  value={gwDraft.apple_sku_monthly || ""}
                  onChange={(e) => setGwDraft({ ...gwDraft, apple_sku_monthly: e.target.value })}
                  placeholder="pro.monthly"
                  className="rounded-xl bg-[#051a13] border border-[#1db983]/25 px-2.5 py-2 text-[#f7f4ec] font-mono"
                />
                <input
                  value={gwDraft.apple_sku_yearly || ""}
                  onChange={(e) => setGwDraft({ ...gwDraft, apple_sku_yearly: e.target.value })}
                  placeholder="pro.yearly"
                  className="rounded-xl bg-[#051a13] border border-[#1db983]/25 px-2.5 py-2 text-[#f7f4ec] font-mono"
                />
                <input
                  value={gwDraft.apple_sku_lifetime || ""}
                  onChange={(e) => setGwDraft({ ...gwDraft, apple_sku_lifetime: e.target.value })}
                  placeholder="pro.lifetime"
                  className="rounded-xl bg-[#051a13] border border-[#1db983]/25 px-2.5 py-2 text-[#f7f4ec] font-mono"
                />
              </div>
            </div>

            <div className="card-glass rounded-2xl p-5 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-sm font-bold text-[#f7f4ec]">بوابة دفع الويب والسطح المكتب (Web Checkout)</div>
                  <div className="text-[11px] text-[#8cb6a3]">
                    BILLING_WEBHOOK_SECRET:{" "}
                    {gateways.web_checkout.webhook_secret_configured ? (
                      <span className="text-emerald-300">محمي بـ HMAC ✓</span>
                    ) : (
                      <span className="text-amber-300">غير مضاف في Vercel</span>
                    )}
                  </div>
                </div>
                <label className="flex items-center gap-2 font-bold text-[#f7f4ec] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(gwDraft.web_checkout_enabled)}
                    onChange={(e) => setGwDraft({ ...gwDraft, web_checkout_enabled: e.target.checked })}
                    className="w-4 h-4 accent-[#dfb953]"
                  />
                  تفعيل الدفع عبر الويب
                </label>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[#8cb6a3] mb-1">مزود الدفع (Webhook)</label>
                  <select
                    value={gwDraft.web_payment_provider || "lemonsqueezy"}
                    onChange={(e) => setGwDraft({ ...gwDraft, web_payment_provider: e.target.value })}
                    className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 px-3 py-2 text-[#f7f4ec]"
                  >
                    <option value="lemonsqueezy">LemonSqueezy</option>
                    <option value="paddle">Paddle</option>
                    <option value="paymob">Paymob (مصر/العالم العربي)</option>
                    <option value="moyasar">Moyasar (السعودية)</option>
                    <option value="stripe">Stripe</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[#8cb6a3] mb-1">رابط الدفع العام الافتراضي</label>
                  <input
                    dir="ltr"
                    value={gwDraft.pro_checkout_url || ""}
                    onChange={(e) => setGwDraft({ ...gwDraft, pro_checkout_url: e.target.value })}
                    placeholder="https://pay.naqaatilawah.com/..."
                    className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 px-3 py-2 text-[#f7f4ec]"
                  />
                </div>
              </div>
              <div className="rounded-lg bg-[#041811] border border-[#1db983]/20 px-3 py-2 text-[11px] text-[#9ac3b0]" dir="ltr">
                Webhook URL:{" "}
                {(process.env.NEXT_PUBLIC_API_URL || (typeof window !== "undefined" ? window.location.origin : "https://naqaa-tilawah.vercel.app")).replace(/\/+$/, "")}
                /api/v1/webhooks/payment
              </div>
            </div>
          </div>

          {/* Pricing Labels & Save */}
          <div className="card-glass rounded-2xl p-5 flex flex-wrap items-end justify-between gap-4 text-xs">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 flex-1">
              <div>
                <label className="block text-[#8cb6a3] mb-1">عرض سعر الشهري</label>
                <input
                  value={gwDraft.pro_price_monthly_label || ""}
                  onChange={(e) => setGwDraft({ ...gwDraft, pro_price_monthly_label: e.target.value })}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 px-3 py-2 text-[#f7f4ec]"
                />
              </div>
              <div>
                <label className="block text-[#8cb6a3] mb-1">عرض سعر السنوي</label>
                <input
                  value={gwDraft.pro_price_yearly_label || ""}
                  onChange={(e) => setGwDraft({ ...gwDraft, pro_price_yearly_label: e.target.value })}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 px-3 py-2 text-[#f7f4ec]"
                />
              </div>
              <div>
                <label className="block text-[#8cb6a3] mb-1">عرض سعر الدائم</label>
                <input
                  value={gwDraft.pro_price_lifetime_label || ""}
                  onChange={(e) => setGwDraft({ ...gwDraft, pro_price_lifetime_label: e.target.value })}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 px-3 py-2 text-[#f7f4ec]"
                />
              </div>
              <div>
                <label className="block text-[#8cb6a3] mb-1">عرض سعر B2B</label>
                <input
                  value={gwDraft.pro_price_b2b_label || "$79 / سنة"}
                  onChange={(e) => setGwDraft({ ...gwDraft, pro_price_b2b_label: e.target.value })}
                  className="w-full rounded-xl bg-[#051a13] border border-[#1db983]/25 px-3 py-2 text-[#f7f4ec]"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={busy}
              className="btn-emerald px-5 py-2.5 rounded-xl text-white font-bold flex items-center gap-2"
            >
              <CheckCircle2 className="w-4 h-4" />
              حفظ إعدادات البوابات والتسعير
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
