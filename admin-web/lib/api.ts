export interface AdminUser {
  user_id: string;
  email: string | null;
  email_verified?: boolean;
  mfa_enabled?: boolean;
  platform?: "app" | "telegram" | "admin";
  telegram_id?: string | null;
  telegram_username?: string;
  is_pro?: boolean;
  vip_expires_at?: number | null;
  vip_source?: string;
  vip_plan?: string;
  is_comp_free?: boolean;
  comp_reason?: string;
  comp_granted_by?: string;
  display_name: string;
  role: "device" | "guest" | "user" | "vip" | "admin";
  is_banned: boolean;
  ban_reason: string;
  custom_rate_sec: number | null;
  daily_quota: number | null;
  jobs_count: number;
  total_audio_sec: number;
  created_at: number;
  last_seen: number;
}

export interface EmailDeliveryStatus {
  configured: boolean;
  provider: "resend" | "smtp" | "none";
  sender: string;
}

export interface RemoteConfig {
  maintenance_mode: boolean;
  maintenance_msg: string;
  min_app_version: string;
  latest_app_version: string;
  force_update_url: string;
  release_notes: string;
  github_repo: string;
  platform_download_urls: Record<string, string>;
  allow_youtube: boolean;
  allow_ai: boolean;
  ml_enabled: boolean;
  ml_blend_weight: number;
  max_upload_mb: number;
  rate_limit_sec: number;
  default_daily_quota: number;
  default_output_format?: string;
  free_daily_quota?: number;
  free_offline_limit?: number;
  free_retention_days?: number;
  pro_retention_days?: number;
  ephemeral_mode?: boolean;
  ml_experience_max_rows?: number;
  job_history_max_days?: number;
  monetization_enabled?: boolean;
  payments_frozen?: boolean;
  google_play_enabled?: boolean;
  google_play_package_name?: string;
  google_play_sku_monthly?: string;
  google_play_sku_yearly?: string;
  google_play_sku_lifetime?: string;
  google_play_sku_b2b?: string;
  apple_iap_enabled?: boolean;
  apple_sku_monthly?: string;
  apple_sku_yearly?: string;
  apple_sku_lifetime?: string;
  web_checkout_enabled?: boolean;
  web_payment_provider?: string;
  license_keys_enabled?: boolean;
  pro_price_monthly_label?: string;
  pro_price_yearly_label?: string;
  pro_price_lifetime_label?: string;
  pro_price_b2b_label?: string;
  pro_checkout_url?: string;
  pro_checkout_monthly_url?: string;
  pro_checkout_yearly_url?: string;
  pro_checkout_lifetime_url?: string;
  pro_checkout_b2b_url?: string;
  pro_contact_url?: string;
  bot_enabled?: boolean;
  bot_maintenance_msg?: string;
  bot_max_concurrent?: number;
  bot_auto_retrain_every?: number;
  guest_enabled: boolean;
  user_accounts_enabled?: boolean;
  email_verification_required?: boolean;
}

export interface LicenseKeyItem {
  key_code: string;
  plan_name: string;
  duration_days: number;
  max_devices: number;
  redeemed_count: number;
  redeemed_users: string[];
  note: string;
  active: boolean;
  created_at: number;
}

export interface EnvReadinessItem {
  key: string;
  label: string;
  configured: boolean;
  required: boolean;
}

export interface VercelDeploymentItem {
  uid: string;
  url: string;
  state: string;
  target: string;
  created_at: number;
  commit_msg: string;
}

export interface PlatformHostingConfig {
  active_provider: string;
  standby_provider: string;
  standby_api_base_url: string;
  vercel_project_id: string;
  vercel_team_id: string;
  auto_sync_on_deploy: boolean;
  has_vercel_token: boolean;
  vercel_token_masked: string;
  has_deploy_hook: boolean;
  deploy_hook_masked: string;
}

export interface PlatformStatusPayload {
  config: PlatformHostingConfig;
  diagnostics: {
    detected_provider: string;
    storage_provider: string;
    db_engine: string;
    vercel_env: string;
    region: string;
    ephemeral_warning: boolean;
    db_ephemeral_warning?: boolean;
    storage_ephemeral_warning?: boolean;
    env_readiness: EnvReadinessItem[];
    supported_output_formats: string[];
  };
  vercel_deployments: VercelDeploymentItem[];
}

export interface StorageDebrisStatus {
  storage: {
    provider: string;
    vercel_blob_configured: boolean;
    s3_configured: boolean;
  };
  debris: {
    total_jobs: number;
    jobs_with_features: number;
    jobs_with_cloud_outputs: number;
    orphan_upload_chunks: number;
    expired_verifications: number;
    rate_limit_entries: number;
    ml_experience_rows: number;
    tmp_artifacts_count: number;
    cloud_tmp_blobs_count?: number;
  };
  policy: {
    ephemeral_mode: boolean;
    free_retention_days: number;
    ml_experience_max_rows: number;
    job_history_max_days: number;
  };
}

export interface AuditLogEntry {
  id: number;
  actor_id: string;
  actor_email: string;
  action: string;
  target: string;
  details: Record<string, unknown>;
  ip_addr: string;
  created_at: number;
}

export interface PaymentGatewayStatus {
  monetization_enabled: boolean;
  payments_frozen: boolean;
  google_play: {
    enabled: boolean;
    credentials_configured: boolean;
    service_account_hint: string;
    package_name: string;
    skus: Record<string, string>;
  };
  apple_iap: {
    enabled: boolean;
    credentials_configured: boolean;
    skus: Record<string, string>;
  };
  web_checkout: {
    enabled: boolean;
    provider: string;
    webhook_secret_configured: boolean;
    checkout_url: string;
    checkout_urls: Record<string, string>;
  };
  license_keys: {
    enabled: boolean;
  };
}

export interface PaymentTransaction {
  tx_id: string;
  user_id: string;
  user_display_name?: string;
  user_telegram_username?: string;
  platform: string;
  gateway: string;
  plan_id: string;
  amount_cents: number;
  currency: string;
  status: string;
  external_order_id: string;
  license_key: string;
  note: string;
  actor_admin: string;
  created_at: number;
  updated_at: number;
}

export interface BillingReports {
  window_days: number;
  total_users: number;
  active_pro: number;
  paid_pro: number;
  comp_free_pro: number;
  expiring_7d: number;
  conversion_pct: number;
  paid_conversion_pct: number;
  gross_revenue_cents: number;
  refunded_cents: number;
  net_revenue_cents: number;
  completed_tx_count: number;
  refunded_tx_count: number;
  comp_tx_count: number;
  recent_tx_count: number;
  by_gateway: Array<{ gateway: string; count: number; revenue_cents: number; refunded_cents: number }>;
  by_plan: Array<{ plan_id: string; count: number; revenue_cents: number }>;
  daily_series: Array<{ date: string; revenue_cents: number; paid_count: number; comp_count: number; refund_count: number }>;
}

export interface BillingDashboardSnapshot {
  reports: BillingReports;
  gateways: PaymentGatewayStatus;
  subscribers: AdminUser[];
  transactions: PaymentTransaction[];
  licenses: LicenseKeyItem[];
  config: RemoteConfig;
}

export interface SecurityPosture {
  jwt_secret_env_configured: boolean;
  domain_separated_kdf: boolean;
  cors_restricted: boolean;
  ssrf_url_guard_enabled: boolean;
  non_root_container: boolean;
  signed_audio_urls: boolean;
  public_config_allowlist_enforced?: boolean;
  token_version_session_revocation?: boolean;
  chunk_upload_bounds_enforced?: boolean;
  httponly_cookie_csrf_guard?: boolean;
  totp_mfa_supported?: boolean;
  admin_mfa_enabled?: boolean;
  admin_setup_token_configured: boolean;
  billing_webhook_configured: boolean;
  google_play_configured?: boolean;
  apple_iap_configured: boolean;
  release_sync_secret_configured: boolean;
  blob_storage_configured: boolean;
  storage_provider?: "vercel_blob" | "s3" | "local";
  s3_compatible_configured?: boolean;
  hosting_platform?: string;
  postgres_unified_db: boolean;
  email_delivery: EmailDeliveryStatus;
  admin_count: number;
}

export interface AnnouncementItem {
  id: string;
  title: string;
  body: string;
  level: string;
  active: boolean;
  created_at: number;
}

export interface JobOutputFile {
  filename: string;
  size_bytes?: number;
  duration_sec?: number;
  blob_url?: string;
  stream_path?: string;
}

export interface AppJob {
  job_id: string;
  user_id: string;
  title: string;
  mode: string;
  source_type: string;
  status: string;
  progress: number;
  stage: string;
  stage_msg: string;
  duration_sec: number;
  rakahs_detected: number;
  surahs: string[];
  purity_score: number;
  analysis: Record<string, unknown>;
  output_files?: JobOutputFile[];
  feedback: string;
  error_msg: string;
  engine_used: string;
  processing_ms: number;
  created_at: number;
}

export interface OverviewStats {
  users_total: number;
  users_24h: number;
  users_vip: number;
  users_banned: number;
  users_app?: number;
  users_telegram?: number;
  licenses_active?: number;
  licenses_redeemptions?: number;
  jobs_total: number;
  jobs_completed: number;
  jobs_failed: number;
  jobs_active: number;
  jobs_telegram?: number;
  total_audio_min: number;
  avg_purity: number;
  modes: Record<string, number>;
}

const LEGACY_TOKEN_KEY = "naqaa_admin_jwt";
const BASE_URL = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/+$/, "");

export function resolveApiUrl(pathOrUrl: string): string {
  if (!pathOrUrl) return "";
  if (/^https?:\/\//i.test(pathOrUrl)) return pathOrUrl;
  return `${BASE_URL}${pathOrUrl.startsWith("/") ? "" : "/"}${pathOrUrl}`;
}

export function purgeLegacyLocalStorageToken() {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(LEGACY_TOKEN_KEY);
  } catch {
    // ignore storage errors
  }
}

export function getStoredToken(): string {
  // Admin JWT is stored exclusively in HttpOnly; Secure; SameSite=Strict cookie
  return "";
}

export function setStoredToken(_token: string) {
  purgeLegacyLocalStorageToken();
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  purgeLegacyLocalStorageToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-Naqaa-CSRF": "1",
    ...(init.headers as Record<string, string> | undefined),
  };
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    credentials: "include",
    headers,
  });
  const text = await res.text();
  let data: Record<string, unknown> = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = {};
  }
  if (!res.ok) {
    if (
      res.status === 401 &&
      typeof window !== "undefined" &&
      !path.includes("/auth/login") &&
      !path.includes("/auth/mfa/verify") &&
      !path.includes("/auth/admin-setup") &&
      !path.includes("/auth/me")
    ) {
      window.dispatchEvent(new CustomEvent("naqaa-admin-unauthorized"));
    }
    const msg = typeof data.detail === "string" ? data.detail : `خطأ (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export const adminApi = {
  getAppInitStatus: () =>
    req<{
      admin_initialized: boolean;
      accounts_enabled?: boolean;
      config: RemoteConfig;
      email_verification?: { required: boolean; delivery_configured: boolean; provider: string };
    }>("/api/v1/app-config"),

  sendEmailCode: (body: { email: string; purpose: string; display_name?: string }) =>
    req<{ ok: boolean; email: string; message: string }>("/api/v1/auth/email/send-code", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  verifyCurrentEmail: (verification_code: string) =>
    req<{ ok: boolean; user: AdminUser }>("/api/v1/auth/email/verify", {
      method: "POST",
      body: JSON.stringify({ verification_code }),
    }),

  adminSetup: (body: {
    display_name: string;
    email: string;
    password: string;
    setup_token?: string;
    verification_code?: string;
  }) =>
    req<{ access_token: string; user: AdminUser }>("/api/v1/auth/admin-setup", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  login: (email: string, password: string) =>
    req<{
      access_token?: string;
      user?: AdminUser;
      mfa_required?: boolean;
      mfa_challenge_token?: string;
    }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  verifyMfaLogin: (challenge_token: string, code: string) =>
    req<{ access_token: string; user: AdminUser }>("/api/v1/auth/mfa/verify", {
      method: "POST",
      body: JSON.stringify({ challenge_token, code }),
    }),

  logout: () => req<{ ok: boolean }>("/api/v1/auth/logout", { method: "POST" }),

  getMe: () => req<{ user: AdminUser }>("/api/v1/auth/me"),

  getOverview: () =>
    req<{
      overview: OverviewStats;
      ml: Record<string, unknown>;
      config: RemoteConfig;
      email_delivery?: EmailDeliveryStatus;
      telegram_bot_configured?: boolean;
    }>("/api/v1/admin/overview"),

  testAdminEmail: (to_email = "") =>
    req<{ ok: boolean; to_email: string; provider: string }>("/api/v1/admin/email/test", {
      method: "POST",
      body: JSON.stringify({ to_email }),
    }),

  updateConfig: (updates: Partial<RemoteConfig>) =>
    req<{ config: RemoteConfig }>("/api/v1/admin/config", {
      method: "PATCH",
      body: JSON.stringify(updates),
    }),

  listAnnouncements: () => req<{ announcements: AnnouncementItem[] }>("/api/v1/admin/announcements"),

  createAnnouncement: (body: { title: string; body: string; level: string }) =>
    req<{ announcement: AnnouncementItem }>("/api/v1/admin/announcements", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  toggleAnnouncement: (id: string, active: boolean) =>
    req<{ ok: boolean }>(`/api/v1/admin/announcements/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ active }),
    }),

  deleteAnnouncement: (id: string) =>
    req<{ ok: boolean }>(`/api/v1/admin/announcements/${id}`, { method: "DELETE" }),

  listUsers: (search = "", filter = "all") =>
    req<{ users: AdminUser[]; total: number }>(
      `/api/v1/admin/users?search=${encodeURIComponent(search)}&filter_type=${encodeURIComponent(filter)}&limit=100`
    ),

  patchUser: (userId: string, updates: Record<string, unknown>) =>
    req<{ user: AdminUser }>(`/api/v1/admin/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(updates),
    }),

  createAdmin: (body: { display_name: string; email: string; password: string }) =>
    req<{ user: AdminUser }>("/api/v1/admin/users/admin", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listJobs: (status = "all") =>
    req<{ jobs: AppJob[] }>(`/api/v1/admin/jobs?status=${encodeURIComponent(status)}&limit=80`),

  deleteJob: (jobId: string) =>
    req<{ ok: boolean }>(`/api/v1/admin/jobs/${jobId}`, { method: "DELETE" }),

  getMlSummary: () => req<{ ml: Record<string, unknown> }>("/api/v1/admin/ml"),

  retrainMl: () => req<{ report: Record<string, unknown>; ml: Record<string, unknown> }>("/api/v1/admin/ml/retrain", { method: "POST" }),

  benchmarkMl: () => req<{ results: Array<{ name: string; ok: boolean; rakahs: number; surah_dur: number[] }> }>("/api/v1/admin/ml/benchmark", { method: "POST" }),

  resetMl: (clear_experiences = false) =>
    req<{ ml: Record<string, unknown>; cleared_experiences?: boolean }>("/api/v1/admin/ml/reset", {
      method: "POST",
      body: JSON.stringify({ clear_experiences }),
    }),

  syncGithubRelease: (body: { repo?: string; force_min?: boolean }) =>
    req<{ config: RemoteConfig; synced_version: string; assets_count: number }>(
      "/api/v1/admin/releases/sync-github",
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    ),

  listLicenses: () =>
    req<{ licenses: LicenseKeyItem[] }>("/api/v1/admin/licenses"),

  createLicenses: (body: {
    plan_name: string;
    duration_days: number;
    max_devices: number;
    count: number;
    note?: string;
    custom_code?: string;
  }) =>
    req<{ licenses: LicenseKeyItem[] }>("/api/v1/admin/licenses", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  toggleLicense: (keyCode: string, active: boolean) =>
    req<{ ok: boolean }>(`/api/v1/admin/licenses/${encodeURIComponent(keyCode)}`, {
      method: "PATCH",
      body: JSON.stringify({ active }),
    }),

  deleteLicense: (keyCode: string) =>
    req<{ ok: boolean }>(`/api/v1/admin/licenses/${encodeURIComponent(keyCode)}`, {
      method: "DELETE",
    }),

  sendTelegramBroadcast: (body: { title: string; body: string }) =>
    req<{ ok: boolean; total: number; sent: number; failed: number }>("/api/v1/admin/telegram/broadcast", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  sendTelegramDm: (userId: string, message: string) =>
    req<{ ok: boolean }>(`/api/v1/admin/telegram/dm/${encodeURIComponent(userId)}`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),

  getStorageStatus: () => req<StorageDebrisStatus>("/api/v1/admin/storage/status"),

  purgeExpiredStorage: (opts?: { retrain_first?: boolean; deep?: boolean }) =>
    req<{
      ok: boolean;
      purged_jobs: number;
      report?: Record<string, unknown>;
      debris?: StorageDebrisStatus["debris"];
    }>("/api/v1/admin/storage/purge-expired", {
      method: "POST",
      body: JSON.stringify(opts || { retrain_first: true, deep: true }),
    }),

  releaseLicenseSeat: (keyCode: string, userId: string) =>
    req<{ ok: boolean; user: AdminUser }>(
      `/api/v1/admin/licenses/${encodeURIComponent(keyCode)}/release-seat`,
      {
        method: "POST",
        body: JSON.stringify({ user_id: userId }),
      }
    ),

  getAuditLogs: (limit = 80) =>
    req<{ logs: AuditLogEntry[] }>(`/api/v1/admin/audit-logs?limit=${limit}`),

  getSecurityPosture: () =>
    req<{ posture: SecurityPosture }>("/api/v1/admin/security-posture"),

  logoutAllSessions: () =>
    req<{ ok: boolean; token_version: number | null }>("/api/v1/auth/logout-all", {
      method: "POST",
    }),

  changeAdminPassword: (current_password: string, new_password: string) =>
    req<{ ok: boolean; access_token: string; user: AdminUser }>("/api/v1/admin/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),

  setupMfa: () =>
    req<{ secret: string; otpauth_uri: string }>("/api/v1/admin/mfa/setup", {
      method: "POST",
    }),

  enableMfa: (code: string) =>
    req<{ ok: boolean; recovery_codes: string[]; user: AdminUser }>("/api/v1/admin/mfa/enable", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),

  disableMfa: (current_password: string, code: string) =>
    req<{ ok: boolean; access_token: string; user: AdminUser }>("/api/v1/admin/mfa/disable", {
      method: "POST",
      body: JSON.stringify({ current_password, code }),
    }),

  getBillingDashboard: (params?: {
    days?: number;
    sub_filter?: string;
    sub_search?: string;
    tx_status?: string;
    tx_gateway?: string;
    tx_search?: string;
  }) => {
    const q = new URLSearchParams();
    if (params?.days) q.set("days", String(params.days));
    if (params?.sub_filter) q.set("sub_filter", params.sub_filter);
    if (params?.sub_search) q.set("sub_search", params.sub_search);
    if (params?.tx_status) q.set("tx_status", params.tx_status);
    if (params?.tx_gateway) q.set("tx_gateway", params.tx_gateway);
    if (params?.tx_search) q.set("tx_search", params.tx_search);
    const qs = q.toString();
    return req<BillingDashboardSnapshot>(`/api/v1/admin/billing/dashboard${qs ? `?${qs}` : ""}`);
  },

  grantCompFree: (body: {
    user_id: string;
    duration_days: number;
    reason: string;
    custom_daily_quota?: number | null;
    custom_rate_sec?: number | null;
  }) =>
    req<{ ok: boolean; user: AdminUser; message: string }>("/api/v1/admin/billing/comp-grant", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  revokeSubscription: (body: { user_id: string; reason: string; deactivate_licenses?: boolean }) =>
    req<{ ok: boolean; user: AdminUser; message: string }>("/api/v1/admin/billing/revoke-subscription", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  recordManualTx: (body: {
    user_id?: string;
    gateway: string;
    plan_id: string;
    amount_cents: number;
    currency: string;
    duration_days: number;
    external_order_id?: string;
    note?: string;
    issue_license_key?: boolean;
    max_devices?: number;
  }) =>
    req<{ ok: boolean; transaction: PaymentTransaction; license_key: string; user: AdminUser | null }>(
      "/api/v1/admin/billing/transactions/manual",
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    ),

  cancelOrRefundTx: (txId: string, body: { action: "refunded" | "cancelled"; reason?: string }) =>
    req<{ ok: boolean; transaction: PaymentTransaction; affected_users: number }>(
      `/api/v1/admin/billing/transactions/${encodeURIComponent(txId)}/cancel`,
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    ),

  emergencyFreezePayments: (freeze: boolean, reason = "") =>
    req<{ ok: boolean; config: RemoteConfig; gateways: PaymentGatewayStatus }>(
      "/api/v1/admin/billing/emergency-freeze",
      {
        method: "POST",
        body: JSON.stringify({ freeze, reason }),
      }
    ),

  setBillingMode: (mode: "free_open" | "web_and_licenses" | "google_play_live") =>
    req<{ ok: boolean; mode: string; config: RemoteConfig; gateways: PaymentGatewayStatus }>(
      "/api/v1/admin/billing/set-mode",
      {
        method: "POST",
        body: JSON.stringify({ mode }),
      }
    ),

  saveGooglePlayCredentials: (serviceAccountJson: string) =>
    req<{ ok: boolean; gateways: PaymentGatewayStatus; message: string }>(
      "/api/v1/admin/billing/google-play/credentials",
      {
        method: "POST",
        body: JSON.stringify({ action: "save", service_account_json: serviceAccountJson }),
      }
    ),

  clearGooglePlayCredentials: () =>
    req<{ ok: boolean; gateways: PaymentGatewayStatus; message: string }>(
      "/api/v1/admin/billing/google-play/credentials",
      {
        method: "POST",
        body: JSON.stringify({ action: "clear" }),
      }
    ),

  testGooglePlayConnection: () =>
    req<{ ok: boolean; info: Record<string, unknown>; message: string }>(
      "/api/v1/admin/billing/google-play/test",
      {
        method: "POST",
        body: JSON.stringify({}),
      }
    ),

  verifyGooglePlayManual: (body: {
    user_id: string;
    product_id: string;
    purchase_token: string;
    is_subscription?: boolean;
  }) =>
    req<{ ok: boolean; user: AdminUser; transaction: PaymentTransaction; order_id: string; message: string }>(
      "/api/v1/admin/billing/google-play/verify-manual",
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    ),

  panicSafeStoreLock: () =>
    req<{ ok: boolean; config: RemoteConfig }>("/api/v1/admin/panic-lock", {
      method: "POST",
      body: JSON.stringify({}),
    }),

  getPlatformStatus: () => req<PlatformStatusPayload>("/api/v1/admin/platform"),

  updatePlatformStatus: (payload: {
    active_provider?: string;
    standby_provider?: string;
    standby_api_base_url?: string;
    vercel_project_id?: string;
    vercel_team_id?: string;
    vercel_token?: string;
    vercel_deploy_hook_url?: string;
    auto_sync_on_deploy?: boolean;
  }) =>
    req<PlatformStatusPayload>("/api/v1/admin/platform", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  triggerVercelDeploy: () =>
    req<{ ok: boolean; job_id: string }>("/api/v1/admin/platform/deploy", {
      method: "POST",
      body: JSON.stringify({}),
    }),

  downloadBillingCsv: async (status = "all", gateway = "all") => {
    const res = await fetch(
      `${BASE_URL}/api/v1/admin/billing/reports/export.csv?status=${encodeURIComponent(status)}&gateway=${encodeURIComponent(gateway)}`,
      { credentials: "include", headers: { "X-Naqaa-CSRF": "1" } }
    );
    if (!res.ok) throw new Error("تعذر تصدير التقرير المالي.");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `naqaa_financial_report_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  },
};
