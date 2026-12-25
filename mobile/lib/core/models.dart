import 'package:flutter/foundation.dart' show TargetPlatform;

class RemoteAppConfig {
  final bool maintenanceMode;
  final String maintenanceMsg;
  final String minAppVersion;
  final String latestAppVersion;
  final String forceUpdateUrl;
  final String releaseNotes;
  final String githubRepo;
  final Map<String, String> platformDownloadUrls;
  final bool allowYoutube;
  final bool allowAi;
  final bool mlEnabled;
  final bool guestEnabled;
  final int maxUploadMb;
  final int rateLimitSec;
  final int defaultDailyQuota;
  final String defaultOutputFormat;
  final int freeDailyQuota;
  final int freeOfflineLimit;
  final int freeRetentionDays;
  final bool monetizationEnabled;
  final bool paymentsFrozen;
  final bool googlePlayEnabled;
  final String googlePlayPackageName;
  final String googlePlaySkuMonthly;
  final String googlePlaySkuYearly;
  final String googlePlaySkuLifetime;
  final String googlePlaySkuB2b;
  final bool appleIapEnabled;
  final String appleSkuMonthly;
  final String appleSkuYearly;
  final String appleSkuLifetime;
  final bool webCheckoutEnabled;
  final bool licenseKeysEnabled;
  final String proPriceMonthlyLabel;
  final String proPriceYearlyLabel;
  final String proPriceLifetimeLabel;
  final String proPriceB2bLabel;
  final String proCheckoutUrl;
  final String proCheckoutMonthlyUrl;
  final String proCheckoutYearlyUrl;
  final String proCheckoutLifetimeUrl;
  final String proCheckoutB2bUrl;
  final String proContactUrl;
  final bool updateRequired;
  final bool emailVerificationRequired;
  final bool emailDeliveryConfigured;

  const RemoteAppConfig({
    this.maintenanceMode = false,
    this.maintenanceMsg = '',
    this.minAppVersion = '1.0.0',
    this.latestAppVersion = '1.0.0',
    this.forceUpdateUrl = '',
    this.releaseNotes = '',
    this.githubRepo = 'ahmedabbas358/Naqaa-Tilawah',
    this.platformDownloadUrls = const {},
    this.allowYoutube = true,
    this.allowAi = true,
    this.mlEnabled = true,
    this.guestEnabled = true,
    this.maxUploadMb = 120,
    this.rateLimitSec = 10,
    this.defaultDailyQuota = 50,
    this.defaultOutputFormat = 'mp3',
    this.freeDailyQuota = 5,
    this.freeOfflineLimit = 5,
    this.freeRetentionDays = 7,
    this.monetizationEnabled = false,
    this.paymentsFrozen = false,
    this.googlePlayEnabled = false,
    this.googlePlayPackageName = 'com.naqaatilawah.naqaa_tilawah',
    this.googlePlaySkuMonthly = 'naqaa_pro_monthly',
    this.googlePlaySkuYearly = 'naqaa_pro_yearly',
    this.googlePlaySkuLifetime = 'naqaa_pro_lifetime',
    this.googlePlaySkuB2b = 'naqaa_pro_mosque_b2b',
    this.appleIapEnabled = false,
    this.appleSkuMonthly = 'com.naqaatilawah.pro.monthly',
    this.appleSkuYearly = 'com.naqaatilawah.pro.yearly',
    this.appleSkuLifetime = 'com.naqaatilawah.pro.lifetime',
    this.webCheckoutEnabled = false,
    this.licenseKeysEnabled = true,
    this.proPriceMonthlyLabel = r'$2.99 / شهر',
    this.proPriceYearlyLabel = r'$19.99 / سنة',
    this.proPriceLifetimeLabel = r'$34.99 / مدى الحياة',
    this.proPriceB2bLabel = r'$79 / سنة',
    this.proCheckoutUrl = '',
    this.proCheckoutMonthlyUrl = '',
    this.proCheckoutYearlyUrl = '',
    this.proCheckoutLifetimeUrl = '',
    this.proCheckoutB2bUrl = '',
    this.proContactUrl = '',
    this.updateRequired = false,
    this.emailVerificationRequired = true,
    this.emailDeliveryConfigured = false,
  });

  String checkoutUrlForTier(String tier) {
    switch (tier) {
      case 'monthly':
        return proCheckoutMonthlyUrl.isNotEmpty ? proCheckoutMonthlyUrl : proCheckoutUrl;
      case 'yearly':
        return proCheckoutYearlyUrl.isNotEmpty ? proCheckoutYearlyUrl : proCheckoutUrl;
      case 'lifetime':
        return proCheckoutLifetimeUrl.isNotEmpty ? proCheckoutLifetimeUrl : proCheckoutUrl;
      case 'b2b':
        return proCheckoutB2bUrl.isNotEmpty ? proCheckoutB2bUrl : proCheckoutUrl;
      default:
        return proCheckoutUrl;
    }
  }

  String googlePlaySkuForTier(String tier) {
    switch (tier) {
      case 'monthly':
        return googlePlaySkuMonthly;
      case 'yearly':
        return googlePlaySkuYearly;
      case 'lifetime':
        return googlePlaySkuLifetime;
      case 'b2b':
        return googlePlaySkuB2b;
      default:
        return googlePlaySkuYearly;
    }
  }

  String appleSkuForTier(String tier) {
    switch (tier) {
      case 'monthly':
        return appleSkuMonthly;
      case 'lifetime':
        return appleSkuLifetime;
      default:
        return appleSkuYearly;
    }
  }

  String resolveDownloadUrl(TargetPlatform platform, {required bool isWeb}) {
    if (isWeb && (platformDownloadUrls['web']?.isNotEmpty == true)) {
      return platformDownloadUrls['web']!;
    }
    switch (platform) {
      case TargetPlatform.android:
        return platformDownloadUrls['android'] ?? forceUpdateUrl;
      case TargetPlatform.windows:
        return platformDownloadUrls['windows'] ?? forceUpdateUrl;
      case TargetPlatform.linux:
        return platformDownloadUrls['linux'] ?? forceUpdateUrl;
      case TargetPlatform.macOS:
        return platformDownloadUrls['macos'] ?? forceUpdateUrl;
      case TargetPlatform.iOS:
        return platformDownloadUrls['ios'] ?? forceUpdateUrl;
      default:
        return forceUpdateUrl;
    }
  }

  factory RemoteAppConfig.fromPayload(Map<String, dynamic> payload) {
    final cfg = (payload['config'] as Map<String, dynamic>?) ?? payload;
    final rawUrls = (cfg['platform_download_urls'] as Map<String, dynamic>?) ?? const {};
    final emailVerif = (payload['email_verification'] as Map<String, dynamic>?) ?? const {};
    return RemoteAppConfig(
      maintenanceMode: cfg['maintenance_mode'] == true,
      maintenanceMsg: (cfg['maintenance_msg'] ?? '').toString(),
      minAppVersion: (cfg['min_app_version'] ?? '1.0.0').toString(),
      latestAppVersion: (cfg['latest_app_version'] ?? '1.0.0').toString(),
      forceUpdateUrl: (cfg['force_update_url'] ?? '').toString(),
      releaseNotes: (cfg['release_notes'] ?? '').toString(),
      githubRepo: (cfg['github_repo'] ?? 'ahmedabbas358/Naqaa-Tilawah').toString(),
      platformDownloadUrls: rawUrls.map((k, v) => MapEntry(k, v.toString())),
      allowYoutube: cfg['allow_youtube'] != false,
      allowAi: cfg['allow_ai'] != false,
      mlEnabled: cfg['ml_enabled'] != false,
      guestEnabled: cfg['guest_enabled'] != false,
      maxUploadMb: (cfg['max_upload_mb'] as num?)?.toInt() ?? 120,
      rateLimitSec: (cfg['rate_limit_sec'] as num?)?.toInt() ?? 10,
      defaultDailyQuota: (cfg['default_daily_quota'] as num?)?.toInt() ?? 50,
      defaultOutputFormat: (cfg['default_output_format'] ?? 'mp3').toString().toLowerCase(),
      freeDailyQuota: (cfg['free_daily_quota'] as num?)?.toInt() ?? 5,
      freeOfflineLimit: (cfg['free_offline_limit'] as num?)?.toInt() ?? 5,
      freeRetentionDays: (cfg['free_retention_days'] as num?)?.toInt() ?? 7,
      monetizationEnabled: cfg['monetization_enabled'] == true,
      paymentsFrozen: cfg['payments_frozen'] == true,
      googlePlayEnabled: cfg['google_play_enabled'] == true,
      googlePlayPackageName: (cfg['google_play_package_name'] ?? 'com.naqaatilawah.naqaa_tilawah').toString(),
      googlePlaySkuMonthly: (cfg['google_play_sku_monthly'] ?? 'naqaa_pro_monthly').toString(),
      googlePlaySkuYearly: (cfg['google_play_sku_yearly'] ?? 'naqaa_pro_yearly').toString(),
      googlePlaySkuLifetime: (cfg['google_play_sku_lifetime'] ?? 'naqaa_pro_lifetime').toString(),
      googlePlaySkuB2b: (cfg['google_play_sku_b2b'] ?? 'naqaa_pro_mosque_b2b').toString(),
      appleIapEnabled: cfg['apple_iap_enabled'] == true,
      appleSkuMonthly: (cfg['apple_sku_monthly'] ?? 'com.naqaatilawah.pro.monthly').toString(),
      appleSkuYearly: (cfg['apple_sku_yearly'] ?? 'com.naqaatilawah.pro.yearly').toString(),
      appleSkuLifetime: (cfg['apple_sku_lifetime'] ?? 'com.naqaatilawah.pro.lifetime').toString(),
      webCheckoutEnabled: cfg['web_checkout_enabled'] == true,
      licenseKeysEnabled: cfg['license_keys_enabled'] != false,
      proPriceMonthlyLabel: (cfg['pro_price_monthly_label'] ?? r'$2.99 / شهر').toString(),
      proPriceYearlyLabel: (cfg['pro_price_yearly_label'] ?? r'$19.99 / سنة').toString(),
      proPriceLifetimeLabel: (cfg['pro_price_lifetime_label'] ?? r'$34.99 / مدى الحياة').toString(),
      proPriceB2bLabel: (cfg['pro_price_b2b_label'] ?? r'$79 / سنة').toString(),
      proCheckoutUrl: (cfg['pro_checkout_url'] ?? '').toString(),
      proCheckoutMonthlyUrl: (cfg['pro_checkout_monthly_url'] ?? '').toString(),
      proCheckoutYearlyUrl: (cfg['pro_checkout_yearly_url'] ?? '').toString(),
      proCheckoutLifetimeUrl: (cfg['pro_checkout_lifetime_url'] ?? '').toString(),
      proCheckoutB2bUrl: (cfg['pro_checkout_b2b_url'] ?? '').toString(),
      proContactUrl: (cfg['pro_contact_url'] ?? '').toString(),
      updateRequired: payload['update_required'] == true,
      emailVerificationRequired:
          emailVerif['required'] != null ? emailVerif['required'] == true : cfg['email_verification_required'] != false,
      emailDeliveryConfigured: emailVerif['delivery_configured'] == true,
    );
  }
}

class AppAnnouncement {
  final String id;
  final String title;
  final String body;
  final String level;
  final double createdAt;

  const AppAnnouncement({
    required this.id,
    required this.title,
    required this.body,
    required this.level,
    required this.createdAt,
  });

  factory AppAnnouncement.fromJson(Map<String, dynamic> json) {
    return AppAnnouncement(
      id: (json['id'] ?? '').toString(),
      title: (json['title'] ?? '').toString(),
      body: (json['body'] ?? '').toString(),
      level: (json['level'] ?? 'info').toString(),
      createdAt: (json['created_at'] as num?)?.toDouble() ?? 0,
    );
  }
}

class UserSettings {
  final String quality;
  final String outputFormat;
  final bool removeFatiha;
  final double silenceGap;

  const UserSettings({
    this.quality = 'medium',
    this.outputFormat = 'mp3',
    this.removeFatiha = true,
    this.silenceGap = 0.8,
  });

  factory UserSettings.fromJson(Map<String, dynamic>? json) {
    final m = json ?? const {};
    return UserSettings(
      quality: (m['quality'] ?? 'medium').toString(),
      outputFormat: (m['output_format'] ?? 'mp3').toString().toLowerCase(),
      removeFatiha: m['remove_fatiha'] != false,
      silenceGap: (m['silence_gap'] as num?)?.toDouble() ?? 0.8,
    );
  }
}

class UserProfile {
  final String userId;
  final String? email;
  final bool emailVerified;
  final String displayName;
  final String role;
  final bool isBanned;
  final String banReason;
  final int jobsCount;
  final double totalAudioSec;
  final double? vipExpiresAt;
  final bool isCompFree;
  final String vipSource;
  final String compReason;
  final UserSettings settings;

  const UserProfile({
    required this.userId,
    this.email,
    this.emailVerified = false,
    required this.displayName,
    this.role = 'user',
    this.isBanned = false,
    this.banReason = '',
    this.jobsCount = 0,
    this.totalAudioSec = 0,
    this.vipExpiresAt,
    this.isCompFree = false,
    this.vipSource = '',
    this.compReason = '',
    this.settings = const UserSettings(),
  });

  bool get isPro {
    if (role == 'admin') return true;
    if (role == 'vip') {
      if (vipExpiresAt == null) return true;
      return vipExpiresAt! * 1000 > DateTime.now().millisecondsSinceEpoch;
    }
    return false;
  }

  int? get vipDaysRemaining {
    if (!isPro || role == 'admin' || vipExpiresAt == null) return null;
    final ms = (vipExpiresAt! * 1000).round() - DateTime.now().millisecondsSinceEpoch;
    if (ms <= 0) return 0;
    return (ms / 86400000).ceil();
  }

  factory UserProfile.fromJson(Map<String, dynamic> json) {
    return UserProfile(
      userId: (json['user_id'] ?? '').toString(),
      email: json['email']?.toString(),
      emailVerified: json['email_verified'] == true,
      displayName: (json['display_name'] ?? 'مستخدم').toString(),
      role: (json['role'] ?? 'user').toString(),
      isBanned: json['is_banned'] == true,
      banReason: (json['ban_reason'] ?? '').toString(),
      jobsCount: (json['jobs_count'] as num?)?.toInt() ?? 0,
      totalAudioSec: (json['total_audio_sec'] as num?)?.toDouble() ?? 0,
      vipExpiresAt: (json['vip_expires_at'] as num?)?.toDouble(),
      isCompFree: json['is_comp_free'] == true,
      vipSource: (json['vip_source'] ?? '').toString(),
      compReason: (json['comp_reason'] ?? '').toString(),
      settings: UserSettings.fromJson(json['settings'] as Map<String, dynamic>?),
    );
  }

  UserProfile copyWithSettings(UserSettings nextSettings) {
    return UserProfile(
      userId: userId,
      email: email,
      emailVerified: emailVerified,
      displayName: displayName,
      role: role,
      isBanned: isBanned,
      banReason: banReason,
      jobsCount: jobsCount,
      totalAudioSec: totalAudioSec,
      vipExpiresAt: vipExpiresAt,
      isCompFree: isCompFree,
      vipSource: vipSource,
      compReason: compReason,
      settings: nextSettings,
    );
  }
}

class RakahSegment {
  final int rakah;
  final String surah;
  final double? fatihaStartSec;
  final double? fatihaEndSec;
  final double? surahStartSec;
  final double? surahEndSec;

  const RakahSegment({
    required this.rakah,
    required this.surah,
    this.fatihaStartSec,
    this.fatihaEndSec,
    this.surahStartSec,
    this.surahEndSec,
  });

  factory RakahSegment.fromJson(Map<String, dynamic> json) {
    return RakahSegment(
      rakah: (json['rakah'] as num?)?.toInt() ?? 1,
      surah: (json['surah'] ?? '').toString(),
      fatihaStartSec: (json['fatiha_start_sec'] as num?)?.toDouble(),
      fatihaEndSec: (json['fatiha_end_sec'] as num?)?.toDouble(),
      surahStartSec: (json['surah_start_sec'] as num?)?.toDouble(),
      surahEndSec: (json['surah_end_sec'] as num?)?.toDouble(),
    );
  }

  Map<String, dynamic> toJson() => {
        'rakah': rakah,
        'surah': surah,
        'fatiha_start_sec': fatihaStartSec,
        'fatiha_end_sec': fatihaEndSec,
        'surah_start_sec': surahStartSec,
        'surah_end_sec': surahEndSec,
      };
}

class OutputAudioFile {
  final String filename;
  final int sizeBytes;
  final double durationSec;
  final String blobUrl;
  final String streamPath;

  const OutputAudioFile({
    required this.filename,
    required this.sizeBytes,
    required this.durationSec,
    required this.blobUrl,
    required this.streamPath,
  });

  factory OutputAudioFile.fromJson(Map<String, dynamic> json) {
    return OutputAudioFile(
      filename: (json['filename'] ?? 'tilawah.mp3').toString(),
      sizeBytes: (json['size_bytes'] as num?)?.toInt() ?? 0,
      durationSec: (json['duration_sec'] as num?)?.toDouble() ?? 0,
      blobUrl: (json['blob_url'] ?? '').toString(),
      streamPath: (json['stream_path'] ?? '').toString(),
    );
  }

  Map<String, dynamic> toJson() => {
        'filename': filename,
        'size_bytes': sizeBytes,
        'duration_sec': durationSec,
        'blob_url': blobUrl,
        'stream_path': streamPath,
      };
}

class TrimRange {
  final double startSec;
  final double endSec;

  const TrimRange({required this.startSec, required this.endSec});

  double get durationSec => (endSec - startSec) > 0 ? (endSec - startSec) : 0;

  Map<String, dynamic> toJson() => {
        'start_sec': double.parse(startSec.toStringAsFixed(3)),
        'end_sec': double.parse(endSec.toStringAsFixed(3)),
      };

  factory TrimRange.fromJson(Map<String, dynamic> json) {
    return TrimRange(
      startSec: (json['start_sec'] as num?)?.toDouble() ?? 0,
      endSec: (json['end_sec'] as num?)?.toDouble() ?? 0,
    );
  }
}

class ProcessDraft {
  final String mode;
  final String title;
  final bool removeFatiha;
  final String quality;
  final String outputFormat;
  final String sensitivity;
  final double silenceGap;
  final List<TrimRange> trimRanges;
  final bool customMerged;
  final int sourceTab;
  final String sourceUrl;

  const ProcessDraft({
    this.mode = 'merged',
    this.title = '',
    this.removeFatiha = true,
    this.quality = 'medium',
    this.outputFormat = 'mp3',
    this.sensitivity = 'normal',
    this.silenceGap = 0.8,
    this.trimRanges = const [],
    this.customMerged = true,
    this.sourceTab = 0,
    this.sourceUrl = '',
  });
}

class AnalysisReport {
  final double noiseFloorDb;
  final double speechLevelDb;
  final double snrDb;
  final double originalSec;
  final double keptSec;
  final double removedSec;
  final double removedPct;
  final int mlVersion;
  final String engineUsed;
  final List<String> notes;
  final List<RakahSegment> segments;
  final List<int> waveformPeaks;

  const AnalysisReport({
    this.noiseFloorDb = -45.0,
    this.speechLevelDb = -15.0,
    this.snrDb = 30.0,
    this.originalSec = 0,
    this.keptSec = 0,
    this.removedSec = 0,
    this.removedPct = 0,
    this.mlVersion = 1,
    this.engineUsed = 'ml_acoustic',
    this.notes = const [],
    this.segments = const [],
    this.waveformPeaks = const [],
  });

  factory AnalysisReport.fromJson(Map<String, dynamic>? json) {
    final m = json ?? const {};
    final rawNotes = (m['notes'] as List?) ?? const [];
    final rawSegs = (m['segments'] as List?) ?? const [];
    final rawPeaks = (m['waveform_peaks'] as List?) ?? const [];
    return AnalysisReport(
      noiseFloorDb: (m['noise_floor_db'] as num?)?.toDouble() ?? -45.0,
      speechLevelDb: (m['speech_level_db'] as num?)?.toDouble() ?? -15.0,
      snrDb: (m['snr_db'] as num?)?.toDouble() ?? 28.0,
      originalSec: (m['original_sec'] as num?)?.toDouble() ?? 0,
      keptSec: (m['kept_sec'] as num?)?.toDouble() ?? 0,
      removedSec: (m['removed_sec'] as num?)?.toDouble() ?? 0,
      removedPct: (m['removed_pct'] as num?)?.toDouble() ?? 0,
      mlVersion: (m['ml_version'] as num?)?.toInt() ?? 1,
      engineUsed: (m['engine_used'] ?? 'ml_acoustic').toString(),
      notes: rawNotes.map((e) => e.toString()).toList(),
      segments: rawSegs
          .whereType<Map<String, dynamic>>()
          .map(RakahSegment.fromJson)
          .toList(),
      waveformPeaks: rawPeaks
          .whereType<num>()
          .map((e) => e.toInt().clamp(0, 100))
          .toList(),
    );
  }

  Map<String, dynamic> toJson() => {
        'noise_floor_db': noiseFloorDb,
        'speech_level_db': speechLevelDb,
        'snr_db': snrDb,
        'original_sec': originalSec,
        'kept_sec': keptSec,
        'removed_sec': removedSec,
        'removed_pct': removedPct,
        'ml_version': mlVersion,
        'engine_used': engineUsed,
        'notes': notes,
        'segments': segments.map((s) => s.toJson()).toList(),
        'waveform_peaks': waveformPeaks,
      };
}

class JobRecord {
  final String jobId;
  final String title;
  final String mode;
  final String sourceType;
  final String sourceUrl;
  final String status;
  final int progress;
  final String stage;
  final String stageMsg;
  final double durationSec;
  final int rakahsDetected;
  final List<String> surahs;
  final int purityScore;
  final AnalysisReport analysis;
  final List<OutputAudioFile> outputFiles;
  final String feedback;
  final String errorMsg;
  final double createdAt;

  const JobRecord({
    required this.jobId,
    required this.title,
    required this.mode,
    required this.sourceType,
    this.sourceUrl = '',
    required this.status,
    required this.progress,
    required this.stage,
    required this.stageMsg,
    required this.durationSec,
    required this.rakahsDetected,
    required this.surahs,
    required this.purityScore,
    required this.analysis,
    required this.outputFiles,
    required this.feedback,
    required this.errorMsg,
    required this.createdAt,
  });

  factory JobRecord.fromJson(Map<String, dynamic> json) {
    final surahList = ((json['surahs'] as List?) ?? const []).map((e) => e.toString()).toList();
    final filesList = ((json['output_files'] as List?) ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(OutputAudioFile.fromJson)
        .toList();
    return JobRecord(
      jobId: (json['job_id'] ?? '').toString(),
      title: (json['title'] ?? 'تلاوة صلاة').toString(),
      mode: (json['mode'] ?? 'merged').toString(),
      sourceType: (json['source_type'] ?? 'file').toString(),
      sourceUrl: (json['source_url'] ?? '').toString(),
      status: (json['status'] ?? 'completed').toString(),
      progress: (json['progress'] as num?)?.toInt() ?? 0,
      stage: (json['stage'] ?? '').toString(),
      stageMsg: (json['stage_msg'] ?? '').toString(),
      durationSec: (json['duration_sec'] as num?)?.toDouble() ?? 0,
      rakahsDetected: (json['rakahs_detected'] as num?)?.toInt() ?? 0,
      surahs: surahList,
      purityScore: (json['purity_score'] as num?)?.toInt() ?? 0,
      analysis: AnalysisReport.fromJson(json['analysis'] as Map<String, dynamic>?),
      outputFiles: filesList,
      feedback: (json['feedback'] ?? '').toString(),
      errorMsg: (json['error_msg'] ?? '').toString(),
      createdAt: (json['created_at'] as num?)?.toDouble() ?? 0,
    );
  }

  Map<String, dynamic> toJson() => {
        'job_id': jobId,
        'title': title,
        'mode': mode,
        'source_type': sourceType,
        'source_url': sourceUrl,
        'status': status,
        'progress': progress,
        'stage': stage,
        'stage_msg': stageMsg,
        'duration_sec': durationSec,
        'rakahs_detected': rakahsDetected,
        'surahs': surahs,
        'purity_score': purityScore,
        'analysis': analysis.toJson(),
        'output_files': outputFiles.map((f) => f.toJson()).toList(),
        'feedback': feedback,
        'error_msg': errorMsg,
        'created_at': createdAt,
      };
}

class UserAnalytics {
  final int totalJobs;
  final int completedJobs;
  final int avgPurity;
  final int totalRakahs;
  final double totalAudioMin;
  final double removedNonRecitationMin;
  final List<Map<String, dynamic>> trend;
  final Map<String, int> distribution;

  const UserAnalytics({
    this.totalJobs = 0,
    this.completedJobs = 0,
    this.avgPurity = 0,
    this.totalRakahs = 0,
    this.totalAudioMin = 0,
    this.removedNonRecitationMin = 0,
    this.trend = const [],
    this.distribution = const {},
  });

  factory UserAnalytics.fromJson(Map<String, dynamic> json) {
    final rawTrend = ((json['trend'] as List?) ?? const [])
        .whereType<Map<String, dynamic>>()
        .toList();
    final rawDist = (json['distribution'] as Map<String, dynamic>?) ?? const {};
    return UserAnalytics(
      totalJobs: (json['total_jobs'] as num?)?.toInt() ?? 0,
      completedJobs: (json['completed_jobs'] as num?)?.toInt() ?? 0,
      avgPurity: (json['avg_purity'] as num?)?.toInt() ?? 0,
      totalRakahs: (json['total_rakahs'] as num?)?.toInt() ?? 0,
      totalAudioMin: (json['total_audio_min'] as num?)?.toDouble() ?? 0,
      removedNonRecitationMin:
          (json['removed_non_recitation_min'] as num?)?.toDouble() ?? 0,
      trend: rawTrend,
      distribution: rawDist.map((k, v) => MapEntry(k, (v as num?)?.toInt() ?? 0)),
    );
  }
}

class HifzBookmark {
  final String id;
  final String jobId;
  final String filename;
  final String title;
  final String label;
  final int startMs;
  final int? endMs;
  final double createdAt;

  const HifzBookmark({
    required this.id,
    required this.jobId,
    required this.filename,
    required this.title,
    required this.label,
    required this.startMs,
    this.endMs,
    required this.createdAt,
  });

  bool get isLoop => endMs != null && endMs! > startMs;

  Map<String, dynamic> toJson() => {
        'id': id,
        'job_id': jobId,
        'filename': filename,
        'title': title,
        'label': label,
        'start_ms': startMs,
        'end_ms': endMs,
        'created_at': createdAt,
      };

  factory HifzBookmark.fromJson(Map<String, dynamic> json) {
    return HifzBookmark(
      id: (json['id'] ?? '').toString(),
      jobId: (json['job_id'] ?? '').toString(),
      filename: (json['filename'] ?? '').toString(),
      title: (json['title'] ?? '').toString(),
      label: (json['label'] ?? '').toString(),
      startMs: (json['start_ms'] as num?)?.toInt() ?? 0,
      endMs: (json['end_ms'] as num?)?.toInt(),
      createdAt: (json['created_at'] as num?)?.toDouble() ?? 0,
    );
  }
}
