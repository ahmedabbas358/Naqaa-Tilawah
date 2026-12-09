"use client";

import { useCallback, useEffect, useState } from "react";
import { Brain, Cloud, KeyRound, LayoutDashboard, ListMusic, LogOut, RefreshCw, ShieldCheck, Sliders, Users, Wallet } from "lucide-react";
import {
  adminApi,
  AdminUser,
  AnnouncementItem,
  AppJob,
  AuditLogEntry,
  BillingDashboardSnapshot,
  EmailDeliveryStatus,
  LicenseKeyItem,
  OverviewStats,
  purgeLegacyLocalStorageToken,
  RemoteConfig,
  SecurityPosture,
} from "@/lib/api";
import AuthGate from "@/components/AuthGate";
import JobsTab from "@/components/JobsTab";
import LicensesTab from "@/components/LicensesTab";
import MLTab from "@/components/MLTab";
import OverviewTab from "@/components/OverviewTab";
import { NaqaaBrandMark } from "@/components/NaqaaBrandMark";
import PlatformTab from "@/components/PlatformTab";
import RemoteControlTab from "@/components/RemoteControlTab";
import SecurityTab from "@/components/SecurityTab";
import SubscriptionsHubTab from "@/components/SubscriptionsHubTab";
import UsersTab from "@/components/UsersTab";

type TabId = "overview" | "remote" | "platform" | "users" | "billing" | "licenses" | "jobs" | "ml" | "security";

export default function AdminDashboardPage() {
  const [booting, setBooting] = useState(true);
  const [needsSetup, setNeedsSetup] = useState(false);
  const [setupOtpRequired, setSetupOtpRequired] = useState(false);
  const [adminUser, setAdminUser] = useState<AdminUser | null>(null);

  const [tab, setTab] = useState<TabId>("overview");
  const [overview, setOverview] = useState<OverviewStats | null>(null);
  const [config, setConfig] = useState<RemoteConfig | null>(null);
  const [emailDelivery, setEmailDelivery] = useState<EmailDeliveryStatus | null>(null);
  const [telegramBotConfigured, setTelegramBotConfigured] = useState(false);
  const [ml, setMl] = useState<Record<string, unknown>>({});
  const [announcements, setAnnouncements] = useState<AnnouncementItem[]>([]);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [userSearch, setUserSearch] = useState("");
  const [userFilter, setUserFilter] = useState("all");
  const [jobs, setJobs] = useState<AppJob[]>([]);
  const [jobFilter, setJobFilter] = useState("all");
  const [licenses, setLicenses] = useState<LicenseKeyItem[]>([]);
  const [billingSnapshot, setBillingSnapshot] = useState<BillingDashboardSnapshot | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [securityPosture, setSecurityPosture] = useState<SecurityPosture | null>(null);
  const [actionErr, setActionErr] = useState("");

  const loadAll = useCallback(async () => {
    const [ov, anns, us, js, lic, bill, secLogs, secPos] = await Promise.all([
      adminApi.getOverview(),
      adminApi.listAnnouncements(),
      adminApi.listUsers(userSearch, userFilter),
      adminApi.listJobs(jobFilter),
      adminApi.listLicenses().catch(() => ({ licenses: [] as LicenseKeyItem[] })),
      adminApi.getBillingDashboard().catch(() => null),
      adminApi.getAuditLogs().catch(() => ({ logs: [] as AuditLogEntry[] })),
      adminApi.getSecurityPosture().catch(() => ({ posture: null as SecurityPosture | null })),
    ]);
    setOverview(ov.overview);
    setConfig(ov.config);
    setEmailDelivery(ov.email_delivery || null);
    setTelegramBotConfigured(Boolean(ov.telegram_bot_configured));
    setMl(ov.ml);
    setAnnouncements(anns.announcements);
    setUsers(us.users);
    setJobs(js.jobs);
    setLicenses(lic.licenses || []);
    setBillingSnapshot(bill);
    setAuditLogs(secLogs.logs || []);
    setSecurityPosture(secPos.posture || null);
  }, [userSearch, userFilter, jobFilter]);

  useEffect(() => {
    let active = true;
    purgeLegacyLocalStorageToken();
    (async () => {
      try {
        const init = await adminApi.getAppInitStatus();
        if (!active) return;
        setNeedsSetup(!init.admin_initialized);
        setSetupOtpRequired(Boolean(init.email_verification?.required && init.email_verification?.delivery_configured));
        if (init.admin_initialized) {
          try {
            const me = await adminApi.getMe();
            if (active && me.user.role === "admin" && !me.user.is_banned) {
              setAdminUser(me.user);
              await loadAll();
            }
          } catch {
            // No active HttpOnly cookie session yet
          }
        }
      } catch {
        // Backend unreachable or uninitialized
      } finally {
        if (active) setBooting(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [loadAll]);

  useEffect(() => {
    const onUnauthorized = () => {
      purgeLegacyLocalStorageToken();
      setAdminUser(null);
    };
    window.addEventListener("naqaa-admin-unauthorized", onUnauthorized);
    return () => window.removeEventListener("naqaa-admin-unauthorized", onUnauthorized);
  }, []);

  async function handleLogout() {
    try {
      await adminApi.logout();
    } catch {
      // ignore network error on logout
    }
    purgeLegacyLocalStorageToken();
    setAdminUser(null);
  }

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center text-[#9ec4b2] text-sm">
        جاري الاتصال بخادم نقاء التلاوة...
      </div>
    );
  }

  if (!adminUser) {
    return (
      <AuthGate
        needsSetup={needsSetup}
        requireSetupOtp={setupOtpRequired}
        onAuthenticated={async (u) => {
          setNeedsSetup(false);
          setAdminUser(u);
          await loadAll();
        }}
      />
    );
  }

  const navItems: Array<{ id: TabId; label: string; icon: typeof LayoutDashboard }> = [
    { id: "overview", label: "نظرة عامة", icon: LayoutDashboard },
    { id: "remote", label: "التحكم الموحّد", icon: Sliders },
    { id: "platform", label: "منصة الاستضافة و Vercel", icon: Cloud },
    { id: "users", label: "المستخدمون والأجهزة", icon: Users },
    { id: "billing", label: "الاشتراكات والمدفوعات", icon: Wallet },
    { id: "licenses", label: "تراخيص برو", icon: KeyRound },
    { id: "jobs", label: "المعالجات", icon: ListMusic },
    { id: "ml", label: "التعلم الآلي", icon: Brain },
    { id: "security", label: "الأمان والتدقيق", icon: ShieldCheck },
  ];

  return (
    <div className="min-h-screen flex flex-col lg:flex-row">
      <aside className="lg:w-64 bg-[#041811]/95 border-b lg:border-b-0 lg:border-l border-[#dfb953]/20 p-5 flex flex-col justify-between gap-6">
        <div className="space-y-6">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <NaqaaBrandMark size={44} className="rounded-xl shadow-lg ring-1 ring-[#dfb953]/30 shrink-0" />
              <div>
                <div className="font-extrabold text-sm text-[#f7f4ec]">نقاء التلاوة</div>
                <div className="text-[11px] text-[#8fb8a4]">لوحة الإدارة والتحكم</div>
              </div>
            </div>
            <button
              onClick={handleLogout}
              title="تسجيل الخروج"
              className="lg:hidden p-2 rounded-lg text-red-300 hover:bg-red-500/15"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>

          <nav className="flex lg:flex-col gap-1.5 overflow-x-auto">
            {navItems.map((n) => (
              <button
                key={n.id}
                onClick={() => setTab(n.id)}
                className={`flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl text-xs font-semibold transition whitespace-nowrap ${
                  tab === n.id
                    ? "bg-gradient-to-l from-[#1db983] to-[#0f7751] text-white border border-[#f4df9b]/30 shadow-lg"
                    : "text-[#9ac3b0] hover:bg-[#0d2f23]/75 hover:text-[#f7f4ec]"
                }`}
              >
                <n.icon className="w-4 h-4" />
                {n.label}
              </button>
            ))}
          </nav>
        </div>

        <div className="hidden lg:flex items-center justify-between pt-4 border-t border-[#1ca675]/20 text-xs">
          <div>
            <div className="font-bold text-[#f6f3ea]">{adminUser.display_name}</div>
            <div className="text-[11px] text-[#7da793]">مدير المنصة</div>
          </div>
          <button
            onClick={handleLogout}
            title="تسجيل الخروج"
            className="p-2 rounded-lg text-red-300 hover:bg-red-500/15"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </aside>

      <main className="flex-1 p-5 lg:p-8 space-y-6 max-w-7xl w-full mx-auto">
        <header className="flex flex-wrap items-center justify-between gap-4 card-glass rounded-2xl px-5 py-3.5">
          <div className="flex items-center gap-3">
            <h1 className="text-xl font-extrabold text-[#f7f4ec]">
              {navItems.find((i) => i.id === tab)?.label}
            </h1>
            {config && (
              <div className="hidden sm:flex items-center gap-2">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-bold border ${
                    config.maintenance_mode
                      ? "bg-amber-500/15 text-amber-300 border-amber-400/30"
                      : "bg-emerald-500/15 text-emerald-300 border-emerald-400/30"
                  }`}
                >
                  <span className={`w-1.5 h-1.5 rounded-full ${config.maintenance_mode ? "bg-amber-400" : "bg-emerald-400 animate-pulse"}`} />
                  {config.maintenance_mode ? "وضع الصيانة" : "النظام يعمل"}
                </span>
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold border ${
                    config.payments_frozen || !config.monetization_enabled
                      ? "bg-[#0b3828]/80 text-[#f4df9b] border-[#dfb953]/35"
                      : "bg-sky-500/15 text-sky-300 border-sky-400/30"
                  }`}
                >
                  {config.payments_frozen || !config.monetization_enabled ? "قفل المتجر الآمن ✓" : "بوابة برو نشطة"}
                </span>
              </div>
            )}
          </div>
          <button
            onClick={() => {
              setActionErr("");
              loadAll().catch((err) => {
                setActionErr(err instanceof Error ? err.message : "تعذر تحديث البيانات من الخادم.");
              });
            }}
            className="rounded-xl card-glass px-3.5 py-2 text-xs text-[#cce3d8] flex items-center gap-1.5 hover:border-[#d4af37]/50"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            تحديث
          </button>
        </header>

        {actionErr && (
          <div className="rounded-xl bg-rose-500/15 border border-rose-500/35 px-4 py-2.5 text-xs text-rose-200 font-semibold">
            {actionErr}
          </div>
        )}

        {tab === "overview" && overview && config && (
          <OverviewTab overview={overview} config={config} ml={ml} />
        )}

        {tab === "remote" && config && (
          <RemoteControlTab
            config={config}
            announcements={announcements}
            emailDelivery={emailDelivery}
            telegramBotConfigured={telegramBotConfigured}
            onConfigSaved={(c) => setConfig(c)}
            onAnnouncementsChanged={loadAll}
          />
        )}

        {tab === "platform" && <PlatformTab />}

        {tab === "users" && (
          <UsersTab
            users={users}
            search={userSearch}
            filterType={userFilter}
            onFilterChange={async (s, f) => {
              setUserSearch(s);
              setUserFilter(f);
              setActionErr("");
              try {
                const res = await adminApi.listUsers(s, f);
                setUsers(res.users);
              } catch (err) {
                setActionErr(err instanceof Error ? err.message : "تعذر تصفية قائمة المستخدمين.");
              }
            }}
            onReload={loadAll}
          />
        )}

        {tab === "jobs" && (
          <JobsTab
            jobs={jobs}
            statusFilter={jobFilter}
            onFilterChange={async (st) => {
              setJobFilter(st);
              setActionErr("");
              try {
                const res = await adminApi.listJobs(st);
                setJobs(res.jobs);
              } catch (err) {
                setActionErr(err instanceof Error ? err.message : "تعذر تصفية قائمة المعالجات.");
              }
            }}
            onReload={loadAll}
          />
        )}

        {tab === "billing" && (
          <SubscriptionsHubTab
            snapshot={billingSnapshot}
            allUsers={users}
            onReloadAll={loadAll}
            onConfigSaved={(c) => setConfig(c)}
          />
        )}

        {tab === "licenses" && (
          <LicensesTab licenses={licenses} onReload={loadAll} />
        )}

        {tab === "ml" && <MLTab ml={ml} onUpdated={(next) => setMl(next)} />}

        {tab === "security" && (
          <SecurityTab posture={securityPosture} logs={auditLogs} onReload={loadAll} />
        )}
      </main>
    </div>
  );
}
