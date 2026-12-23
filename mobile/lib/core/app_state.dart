import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';
import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher/url_launcher.dart';
import 'api_client.dart';
import 'billing_service.dart';
import 'models.dart';
import 'offline_cache.dart';
import 'secure_store.dart';
import 'security_shield.dart';

class OfflineQuotaExceededException implements Exception {
  final int limit;
  const OfflineQuotaExceededException(this.limit);
  @override
  String toString() => 'تجاوزت الحد المجاني للحفظ بدون إنترنت ($limit تلاوات). رقِّ لباقة نقاء برو للحفظ غير المحدود.';
}

class NaqaaAppState extends ChangeNotifier {
  static const String appVersion = String.fromEnvironment(
    'NAQAA_APP_VERSION',
    defaultValue: '1.8.3',
  );
  static const String defaultApiBase = String.fromEnvironment(
    'NAQAA_API_BASE',
    defaultValue: 'https://naqaa-tilawah.vercel.app',
  );
  static const String _kToken = 'naqaa_jwt_v1';
  static const String _kDeviceId = 'naqaa_device_id_v1';
  static const String _kDeviceSecret = 'naqaa_device_secret_v1';
  static const String _kVaultSeal = 'naqaa_vault_seal_v1';
  static const String _kPinHash = 'naqaa_pin_hash_v1';
  static const String _kPinSalt = 'naqaa_pin_salt_v1';
  static const String _kQuality = 'naqaa_quality_v1';
  static const String _kOutputFormat = 'naqaa_output_format_v1';
  static const String _kRemoveFatiha = 'naqaa_remove_fatiha_v1';
  static const String _kSilenceGap = 'naqaa_silence_gap_v1';
  static const String _kLegacyServer = 'naqaa_server_v1';
  static const String _kPrivacyShield = 'naqaa_privacy_shield_v1';
  static const String _kAudioClarity = 'naqaa_audio_clarity_v1';
  static const String _kOnboarded = 'naqaa_onboarded_v1';
  static const String _kDark = 'naqaa_dark_v1';
  static const String _kFavs = 'naqaa_favs_v1';
  static const String _kLang = 'naqaa_lang_v1';
  static const String _kNotif = 'naqaa_notif_v1';
  static const String _kBookmarks = 'naqaa_bookmarks_v1';
  static const String _kResume = 'naqaa_resume_v1';
  static const String _kListenDay = 'naqaa_listen_day_v1';
  static const String _kListenSec = 'naqaa_listen_sec_v1';
  static const String _kCinemaLighting = 'naqaa_cinema_lighting_v1';
  static const String _kSkipSec = 'naqaa_skip_sec_v1';
  static const String _kDailyGoal = 'naqaa_daily_goal_min_v1';
  static const String _kCachedJobs = 'naqaa_cached_jobs_v1';

  final NaqaaApiClient api;
  final NaqaaSecureStore _secureStore;
  final NaqaaStoreBilling storeBilling = NaqaaStoreBilling();
  final bool disableAudioPlugin;
  AudioPlayer? _playerInstance;
  AudioPlayer? get _player =>
      disableAudioPlugin ? null : (_playerInstance ??= AudioPlayer());

  bool booting = true;
  bool seenOnboarding = false;
  bool isDark = true;
  bool cinemaLighting = true;
  bool cinemaTheaterMode = false;
  bool privacyShieldEnabled = true;
  bool hasPrivacyPin = false;
  bool isPinLocked = false;
  String audioClarityPreset = 'standard'; // standard | warm_mosque | hifz_focus
  int skipIntervalSec = 15;
  int dailyGoalMin = 20;
  int abRepeatTarget = 0; // 0 = infinite loop, >0 = exact repetition count
  int abRepeatsDone = 0;
  List<Map<String, dynamic>> boundLicenses = const [];
  int? vipDaysRemaining;
  bool notificationsEnabled = true;
  String languageCode = 'ar';
  int navIndex = 0;
  String librarySearchPreset = '';

  void openLibraryWithQuery(String query) {
    librarySearchPreset = query.trim();
    navIndex = 1;
    notifyListeners();
  }

  RemoteAppConfig remoteConfig = const RemoteAppConfig();
  List<AppAnnouncement> announcements = const [];
  UserProfile? user;
  UserSettings localSettings = const UserSettings();
  String _deviceId = '';
  String _deviceSecret = '';
  int usedToday = 0;
  int? dailyLimit;
  List<JobRecord> jobs = const [];
  UserAnalytics analytics = const UserAnalytics();
  Set<String> favoriteJobIds = <String>{};
  Set<String> cachedJobIds = <String>{};
  final Map<String, double> cacheDownloadProgress = <String, double>{};
  List<HifzBookmark> bookmarks = const [];
  String lastResumeJobId = '';
  String lastResumeFilename = '';
  int lastResumeMs = 0;
  int listeningSecToday = 0;
  String _listenDateStr = '';
  DateTime? _lastPersistAt;
  DateTime? _lastTickAt;

  JobRecord? activeJob;
  ProcessDraft? lastProcessDraft;
  DateTime? _lastPosNotifyAt;
  JobRecord? currentPlayingJob;
  OutputAudioFile? currentPlayingFile;
  List<({JobRecord job, OutputAudioFile file})> playQueue = const [];
  int playQueueIndex = -1;
  bool isPlaying = false;
  Duration playerPos = Duration.zero;
  Duration playerDur = Duration.zero;
  double playbackSpeed = 1.0;
  bool loopAudio = false;
  Duration? loopStart;
  Duration? loopEnd;
  DateTime? _lastAbSeekAt;
  Timer? _sleepTimer;
  int sleepMinutesRemaining = 0;

  Timer? _pollTimer;
  Timer? _pollImmediateTimer;
  bool _pollInFlight = false;
  int _consecutivePollErrors = 0;
  String pollWarning = '';
  String lastError = '';
  String playerError = '';
  double uploadProgress = 0.0;

  NaqaaAppState({
    NaqaaApiClient? apiClient,
    NaqaaSecureStore? secureStore,
    this.disableAudioPlugin = false,
  })  : api = apiClient ?? NaqaaApiClient(),
        _secureStore = secureStore ?? NaqaaSecureStore() {
    final p = _player;
    if (p == null) return;
    p.onPlayerStateChanged.listen((s) {
      isPlaying = (s == PlayerState.playing);
      if (isPlaying) {
        _lastTickAt = DateTime.now();
      } else {
        _lastTickAt = null;
        _persistPlaybackState();
      }
      notifyListeners();
    });
    p.onPositionChanged.listen((pos) {
      playerPos = pos;
      final now = DateTime.now();
      if (isPlaying && _lastTickAt != null) {
        final dt = now.difference(_lastTickAt!).inMilliseconds;
        if (dt > 0 && dt < 5000) {
          final today = _todayIso();
          if (_listenDateStr != today) {
            _listenDateStr = today;
            listeningSecToday = 0;
          }
          listeningSecToday += (dt / 1000).round();
        }
      }
      _lastTickAt = now;
      if (_lastPersistAt == null || now.difference(_lastPersistAt!) > const Duration(seconds: 8)) {
        _lastPersistAt = now;
        _persistPlaybackState();
      }
      final a = loopStart;
      final b = loopEnd;
      bool abTriggered = false;
      if (a != null && b != null && b > a && pos >= b) {
        if (_lastAbSeekAt == null ||
            now.difference(_lastAbSeekAt!) > const Duration(milliseconds: 450)) {
          _lastAbSeekAt = now;
          abTriggered = true;
          abRepeatsDone += 1;
          if (abRepeatTarget > 0 && abRepeatsDone >= abRepeatTarget) {
            abRepeatsDone = 0;
            p.pause();
            p.seek(a);
            playerPos = a;
          } else {
            p.seek(a);
            playerPos = a;
          }
        }
      }
      if (abTriggered ||
          _lastPosNotifyAt == null ||
          now.difference(_lastPosNotifyAt!) >= const Duration(milliseconds: 120)) {
        _lastPosNotifyAt = now;
        notifyListeners();
      }
    });
    p.onDurationChanged.listen((d) {
      playerDur = d;
      notifyListeners();
    });
    p.onPlayerComplete.listen((_) async {
      final job = currentPlayingJob;
      final file = currentPlayingFile;
      if (loopAudio && job != null && file != null) {
        await playJobFile(job, file);
      } else if (job != null && file != null && job.outputFiles.length > 1) {
        final idx = job.outputFiles.indexWhere((f) => f.filename == file.filename);
        if (idx >= 0 && idx + 1 < job.outputFiles.length) {
          await playJobFile(job, job.outputFiles[idx + 1]);
          return;
        }
        if (await playNextQueued()) return;
        isPlaying = false;
        playerPos = Duration.zero;
        notifyListeners();
      } else {
        if (await playNextQueued()) return;
        isPlaying = false;
        playerPos = Duration.zero;
        notifyListeners();
      }
    });
  }

  static String _generateDeviceId() {
    final rng = Random.secure();
    final bytes = List<int>.generate(12, (_) => rng.nextInt(256));
    final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
    return 'dev_$hex';
  }

  UserSettings get effectiveSettings => user?.settings ?? localSettings;

  Future<void> init({bool skipRemoteFetch = false}) async {
    final prefs = await SharedPreferences.getInstance();
    seenOnboarding = prefs.getBool(_kOnboarded) ?? false;
    isDark = prefs.getBool(_kDark) ?? true;
    cinemaLighting = prefs.getBool(_kCinemaLighting) ?? true;
    privacyShieldEnabled = prefs.getBool(_kPrivacyShield) ?? true;
    audioClarityPreset = prefs.getString(_kAudioClarity) ?? 'standard';
    skipIntervalSec = (prefs.getInt(_kSkipSec) ?? 15).clamp(5, 60);
    dailyGoalMin = (prefs.getInt(_kDailyGoal) ?? 20).clamp(5, 180);
    languageCode = prefs.getString(_kLang) ?? 'ar';
    notificationsEnabled = prefs.getBool(_kNotif) ?? true;
    favoriteJobIds = (prefs.getStringList(_kFavs) ?? const []).toSet();
    localSettings = UserSettings(
      quality: prefs.getString(_kQuality) ?? 'medium',
      outputFormat: prefs.getString(_kOutputFormat) ?? 'mp3',
      removeFatiha: prefs.getBool(_kRemoveFatiha) ?? true,
      silenceGap: prefs.getDouble(_kSilenceGap) ?? 0.8,
    );
    cachedJobIds = await OfflineAudioCache.listCachedJobIds();
    final rawBms = prefs.getString(_kBookmarks) ?? '';
    if (rawBms.isNotEmpty) {
      try {
        final decoded = (jsonDecode(rawBms) as List)
            .whereType<Map<String, dynamic>>()
            .map(HifzBookmark.fromJson)
            .toList();
        bookmarks = decoded;
      } catch (_) {}
    }
    final rawRes = prefs.getString(_kResume) ?? '';
    if (rawRes.isNotEmpty) {
      try {
        final m = jsonDecode(rawRes) as Map<String, dynamic>;
        lastResumeJobId = (m['job_id'] ?? '').toString();
        lastResumeFilename = (m['filename'] ?? '').toString();
        lastResumeMs = (m['pos_ms'] as num?)?.toInt() ?? 0;
      } catch (_) {}
    }
    final today = _todayIso();
    _listenDateStr = prefs.getString(_kListenDay) ?? today;
    listeningSecToday =
        (_listenDateStr == today) ? (prefs.getInt(_kListenSec) ?? 0) : 0;
    final rawCachedJobs = prefs.getString(_kCachedJobs) ?? '';
    if (rawCachedJobs.isNotEmpty) {
      try {
        final decoded = jsonDecode(rawCachedJobs);
        if (decoded is List) {
          jobs = decoded
              .whereType<Map<String, dynamic>>()
              .map(JobRecord.fromJson)
              .toList();
        }
      } catch (_) {}
    }
    _deviceId = await _secureStore.readAndMigrate(prefs, _kDeviceId);
    if (_deviceId.isEmpty) {
      _deviceId = _generateDeviceId();
      await _secureStore.write(_kDeviceId, _deviceId);
    }
    _deviceSecret = await _secureStore.readAndMigrate(prefs, _kDeviceSecret);
    // Remove any legacy server override key from older app versions (server is locked)
    if (prefs.containsKey(_kLegacyServer)) {
      await prefs.remove(_kLegacyServer);
    }
    api.token = await _secureStore.readAndMigrate(prefs, _kToken);

    // Verify local vault integrity seal when credentials already exist
    final savedSeal = await _secureStore.read(_kVaultSeal) ?? '';
    if (api.token.isNotEmpty) {
      final expectedSeal =
          NaqaaSecurityShield.computeVaultSeal(_deviceId, api.token, _deviceSecret);
      if (savedSeal.isNotEmpty &&
          !NaqaaSecurityShield.constantTimeEquals(savedSeal, expectedSeal)) {
        // Tampered local vault state: invalidate token cleanly so a fresh session re-authenticates
        api.token = '';
        await _secureStore.delete(_kToken);
      } else if (savedSeal.isEmpty) {
        await _secureStore.write(_kVaultSeal, expectedSeal);
      }
    }

    // Check optional local Privacy PIN lock
    final storedPinHash = await _secureStore.read(_kPinHash) ?? '';
    hasPrivacyPin = storedPinHash.isNotEmpty;
    isPinLocked = hasPrivacyPin;

    // Render Home/Onboarding immediately from local state without blocking on remote network calls
    booting = false;
    notifyListeners();

    if (!skipRemoteFetch) {
      unawaited(syncRemoteAndSession());
    }
  }

  Future<void> _updateVaultSeal() async {
    if (_deviceId.isEmpty) return;
    final seal =
        NaqaaSecurityShield.computeVaultSeal(_deviceId, api.token, _deviceSecret);
    await _secureStore.write(_kVaultSeal, seal);
  }

  Future<void> completeOnboarding() async {
    seenOnboarding = true;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kOnboarded, true);
    notifyListeners();
  }

  void updateRemoteConfig(RemoteAppConfig cfg) {
    remoteConfig = cfg;
    notifyListeners();
  }

  Future<void> setPrivacyShield(bool enabled) async {
    privacyShieldEnabled = enabled;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kPrivacyShield, enabled);
    notifyListeners();
  }

  Future<void> setPrivacyPin(String pin) async {
    final clean = pin.trim();
    if (!RegExp(r'^\d{4,8}$').hasMatch(clean)) {
      throw Exception('يجب أن يتكون رمز القفل من 4 إلى 8 أرقام.');
    }
    final salt = NaqaaSecurityShield.generateNonce();
    final hash = NaqaaSecurityShield.hashPrivacyPin(clean, salt);
    await _secureStore.write(_kPinSalt, salt);
    await _secureStore.write(_kPinHash, hash);
    hasPrivacyPin = true;
    isPinLocked = false;
    notifyListeners();
  }

  Future<bool> unlockWithPrivacyPin(String pin) async {
    final salt = await _secureStore.read(_kPinSalt) ?? '';
    final expected = await _secureStore.read(_kPinHash) ?? '';
    if (salt.isEmpty || expected.isEmpty) {
      hasPrivacyPin = false;
      isPinLocked = false;
      notifyListeners();
      return true;
    }
    final candidate = NaqaaSecurityShield.hashPrivacyPin(pin.trim(), salt);
    if (NaqaaSecurityShield.constantTimeEquals(candidate, expected)) {
      isPinLocked = false;
      notifyListeners();
      return true;
    }
    return false;
  }

  Future<void> clearPrivacyPin() async {
    await _secureStore.delete(_kPinSalt);
    await _secureStore.delete(_kPinHash);
    hasPrivacyPin = false;
    isPinLocked = false;
    notifyListeners();
  }

  void lockAppPrivacy() {
    if (hasPrivacyPin) {
      isPinLocked = true;
      notifyListeners();
    }
  }

  Future<void> setAudioClarityPreset(String preset) async {
    audioClarityPreset = preset;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kAudioClarity, preset);
    notifyListeners();
  }

  Future<void> toggleTheme(bool dark) async {
    isDark = dark;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kDark, dark);
    notifyListeners();
  }

  Future<void> setLanguage(String code) async {
    languageCode = (code == 'en') ? 'en' : 'ar';
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kLang, languageCode);
    notifyListeners();
  }

  Future<void> toggleNotifications(bool enabled) async {
    notificationsEnabled = enabled;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kNotif, enabled);
    notifyListeners();
  }

  Future<void> toggleFavorite(String jobId) async {
    if (favoriteJobIds.contains(jobId)) {
      favoriteJobIds.remove(jobId);
    } else {
      favoriteJobIds.add(jobId);
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setStringList(_kFavs, favoriteJobIds.toList());
    notifyListeners();
  }

  Future<void> _syncRemoteConfigOnly() async {
    try {
      final remote = await api.fetchAppConfig(appVersion: appVersion);
      remoteConfig = remote.config;
      announcements = remote.announcements;
      if (storeBilling.isEnabledByRemoteConfig(remoteConfig)) {
        storeBilling.ensureListening(verifyStoreReceipt, remoteConfig);
      }
    } catch (_) {}
  }

  Future<void> _syncSessionOnly() async {
    if (api.token.isNotEmpty) {
      try {
        final me = await api.getMe();
        user = me.user;
        usedToday = me.usedToday;
        dailyLimit = me.dailyLimit;
        await refreshJobsAndAnalytics();
      } on ApiException catch (e) {
        if (e.statusCode == 401) {
          api.token = '';
          await _secureStore.delete(_kToken);
        }
      } catch (_) {}
    }

    if (api.token.isEmpty) {
      try {
        await ensureDeviceSession();
      } catch (_) {}
    }
  }

  Future<void> syncRemoteAndSession() async {
    lastError = '';
    await Future.wait([
      _syncRemoteConfigOnly(),
      _syncSessionOnly(),
    ]);
    notifyListeners();
  }

  Future<void> ensureDeviceSession() async {
    if (_deviceId.isEmpty) {
      _deviceId = _generateDeviceId();
    }
    await _secureStore.write(_kDeviceId, _deviceId);

    try {
      final res = await api.authenticateDevice(
        deviceId: _deviceId,
        deviceSecret: _deviceSecret,
        displayName: 'قارئ',
      );
      await _saveDeviceAuth(res.token, res.user, res.deviceSecret);
    } on ApiException catch (e) {
      if (e.statusCode == 403) {
        _deviceId = _generateDeviceId();
        _deviceSecret = '';
        await _secureStore.write(_kDeviceId, _deviceId);
        await _secureStore.delete(_kDeviceSecret);
        final res = await api.authenticateDevice(
          deviceId: _deviceId,
          displayName: 'قارئ',
        );
        await _saveDeviceAuth(res.token, res.user, res.deviceSecret);
      } else {
        rethrow;
      }
    }
  }

  Future<void> _saveDeviceAuth(String tok, UserProfile profile, String issuedSecret) async {
    api.token = tok;
    user = profile;
    await _secureStore.write(_kToken, tok);
    if (issuedSecret.isNotEmpty) {
      _deviceSecret = issuedSecret;
      await _secureStore.write(_kDeviceSecret, issuedSecret);
    }
    await _updateVaultSeal();
    await refreshJobsAndAnalytics();
  }

  Future<String> redeemLicenseKey(String licenseKey) async {
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    final res = await api.redeemLicenseKey(licenseKey);
    user = res.user;
    dailyLimit = null;
    await refreshBillingStatus();
    await refreshJobsAndAnalytics();
    notifyListeners();
    return res.message;
  }

  Future<void> _persistCachedJobs() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final slim = jobs.take(25).map((j) => j.toJson()).toList();
      await prefs.setString(_kCachedJobs, jsonEncode(slim));
    } catch (_) {}
  }

  void _upsertJobLocal(JobRecord job) {
    final idx = jobs.indexWhere((j) => j.jobId == job.jobId);
    if (idx >= 0) {
      final next = List<JobRecord>.from(jobs);
      next[idx] = job;
      jobs = next;
    } else {
      jobs = [job, ...jobs];
    }
  }

  Future<void> refreshJobsAndAnalytics() async {
    if (api.token.isEmpty) return;
    try {
      final results = await Future.wait([
        api.listJobs(),
        api.getMyAnalytics(),
      ]);
      jobs = results[0] as List<JobRecord>;
      analytics = results[1] as UserAnalytics;
      unawaited(_persistCachedJobs());
      // Auto-resume polling if an in-flight job was found after opening the app
      final inFlight = jobs.where((j) => j.status == 'processing' || j.status == 'queued').toList();
      if (inFlight.isNotEmpty && activeJob == null) {
        activeJob = inFlight.first;
        _startPolling(inFlight.first.jobId);
      }
      notifyListeners();
    } catch (_) {}
  }

  static String sanitizeUiError(Object err) {
    if (err is ApiException) {
      return err.message;
    }
    if (err is OfflineQuotaExceededException) {
      return err.toString();
    }
    return NaqaaSecurityShield.redactError(err);
  }

  Future<void> updateUserSettings({
    String? quality,
    String? outputFormat,
    bool? removeFatiha,
    double? silenceGap,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final nextQ = quality ?? localSettings.quality;
    final nextFmt = outputFormat ?? localSettings.outputFormat;
    final nextF = removeFatiha ?? localSettings.removeFatiha;
    final nextG = silenceGap ?? localSettings.silenceGap;
    localSettings = UserSettings(
      quality: nextQ,
      outputFormat: nextFmt,
      removeFatiha: nextF,
      silenceGap: nextG,
    );
    user = user?.copyWithSettings(localSettings);
    await prefs.setString(_kQuality, nextQ);
    await prefs.setString(_kOutputFormat, nextFmt);
    await prefs.setBool(_kRemoveFatiha, nextF);
    await prefs.setDouble(_kSilenceGap, nextG);
    notifyListeners();
    if (api.token.isNotEmpty) {
      try {
        user = await api.updateSettings(
          quality: quality,
          outputFormat: outputFormat,
          removeFatiha: removeFatiha,
          silenceGap: silenceGap,
        );
        notifyListeners();
      } catch (_) {}
    }
  }

  static List<int> _verParts(String v) {
    return v
        .split('.')
        .take(3)
        .map((p) => int.tryParse(p.replaceAll(RegExp(r'[^0-9]'), '')) ?? 0)
        .toList();
  }

  bool get hasOptionalUpdate {
    final latest = _verParts(remoteConfig.latestAppVersion);
    final current = _verParts(appVersion);
    while (latest.length < 3) {
      latest.add(0);
    }
    while (current.length < 3) {
      current.add(0);
    }
    for (int i = 0; i < 3; i++) {
      if (latest[i] > current[i]) {
        return !remoteConfig.updateRequired &&
            (remoteConfig.forceUpdateUrl.isNotEmpty ||
                remoteConfig.platformDownloadUrls.isNotEmpty);
      }
      if (latest[i] < current[i]) return false;
    }
    return false;
  }

  String get currentPlatformReleaseUrl {
    final direct = remoteConfig.resolveDownloadUrl(defaultTargetPlatform, isWeb: kIsWeb);
    if (direct.isNotEmpty) return direct;
    return 'https://github.com/${remoteConfig.githubRepo}/releases/latest';
  }

  Future<bool> openExternalUrl(String url) async {
    final clean = url.trim();
    if (clean.isEmpty) return false;
    final uri = Uri.tryParse(clean);
    if (uri == null || (uri.scheme != 'https' && uri.scheme != 'http') || uri.host.isEmpty) {
      return false;
    }
    try {
      final ok = await launchUrl(uri, mode: LaunchMode.externalApplication);
      if (ok) return true;
    } catch (_) {}
    await Clipboard.setData(ClipboardData(text: clean));
    return false;
  }

  Future<JobRecord> startUploadJob({
    Uint8List? bytes,
    Stream<Uint8List>? byteStream,
    int? totalBytes,
    required String filename,
    required String mode,
    String title = '',
    String sourceType = 'file',
    String sourceUrl = '',
    bool removeFatiha = true,
    String quality = 'medium',
    String outputFormat = 'mp3',
    String sensitivity = 'normal',
    double silenceGap = 0.8,
    List<TrimRange> trimRanges = const [],
    bool customMerged = true,
    void Function(double fraction)? onProgress,
    void Function(int doneChunks, int totalChunks, double fraction)? onChunkProgress,
    bool Function()? isCancelled,
  }) async {
    lastProcessDraft = ProcessDraft(
      mode: mode,
      title: title,
      removeFatiha: removeFatiha,
      quality: quality,
      outputFormat: outputFormat,
      sensitivity: sensitivity,
      silenceGap: silenceGap,
      trimRanges: trimRanges,
      customMerged: customMerged,
      sourceTab: sourceType == 'youtube_local' ? 2 : (sourceType == 'url_local' ? 1 : 0),
      sourceUrl: sourceUrl,
    );
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    uploadProgress = 0.0;
    notifyListeners();

    final JobRecord job;
    if (byteStream != null && (totalBytes ?? 0) > 2 * 1024 * 1024) {
      job = await api.uploadAudioChunked(
        byteStream: byteStream,
        totalBytes: totalBytes!,
        filename: filename,
        mode: mode,
        title: title,
        sourceType: sourceType,
        sourceUrl: sourceUrl,
        removeFatiha: removeFatiha,
        quality: quality,
        outputFormat: outputFormat,
        sensitivity: sensitivity,
        silenceGap: silenceGap,
        trimRanges: trimRanges,
        customMerged: customMerged,
        onChunkProgress: onChunkProgress,
        isCancelled: isCancelled,
        onProgress: (p) {
          uploadProgress = p;
          onProgress?.call(p);
          notifyListeners();
        },
      );
    } else {
      final dataBytes = bytes ??
          (await (() async {
            final builder = BytesBuilder(copy: false);
            await for (final chunk in byteStream!) {
              builder.add(chunk);
            }
            return builder.takeBytes();
          })());
      job = await api.uploadAudio(
        bytes: dataBytes,
        filename: filename,
        mode: mode,
        title: title,
        sourceType: sourceType,
        sourceUrl: sourceUrl,
        removeFatiha: removeFatiha,
        quality: quality,
        outputFormat: outputFormat,
        sensitivity: sensitivity,
        silenceGap: silenceGap,
        trimRanges: trimRanges,
        customMerged: customMerged,
        onProgress: (p) {
          uploadProgress = p;
          onProgress?.call(p);
          notifyListeners();
        },
      );
    }

    uploadProgress = 1.0;
    activeJob = job;
    _upsertJobLocal(job);
    _startPolling(job.jobId);
    notifyListeners();
    return job;
  }

  Future<JobRecord> startUrlJob({
    required String url,
    required String mode,
    String title = '',
    bool removeFatiha = true,
    String quality = 'medium',
    String outputFormat = 'mp3',
    String sensitivity = 'normal',
    double silenceGap = 0.8,
    List<TrimRange> trimRanges = const [],
    bool customMerged = true,
  }) async {
    lastProcessDraft = ProcessDraft(
      mode: mode,
      title: title,
      removeFatiha: removeFatiha,
      quality: quality,
      outputFormat: outputFormat,
      sensitivity: sensitivity,
      silenceGap: silenceGap,
      trimRanges: trimRanges,
      customMerged: customMerged,
      sourceTab: url.contains('youtu') ? 2 : 1,
      sourceUrl: url,
    );
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    final job = await api.submitUrlJob(
      url: url,
      mode: mode,
      title: title,
      removeFatiha: removeFatiha,
      quality: quality,
      outputFormat: outputFormat,
      sensitivity: sensitivity,
      silenceGap: silenceGap,
      trimRanges: trimRanges,
      customMerged: customMerged,
    );
    activeJob = job;
    _upsertJobLocal(job);
    _startPolling(job.jobId);
    notifyListeners();
    return job;
  }

  void retryPollActiveJob() {
    final j = activeJob;
    if (j == null) return;
    _consecutivePollErrors = 0;
    pollWarning = '';
    notifyListeners();
    _startPolling(j.jobId);
  }

  void _startPolling(String jobId) {
    _pollTimer?.cancel();
    _pollImmediateTimer?.cancel();
    _pollInFlight = false;
    _consecutivePollErrors = 0;
    pollWarning = '';

    Future<void> tick() async {
      if (_pollInFlight) return;
      _pollInFlight = true;
      try {
        final updated = await api.getJob(jobId);
        _consecutivePollErrors = 0;
        pollWarning = '';
        activeJob = updated;
        _upsertJobLocal(updated);
        notifyListeners();
        if (updated.status == 'completed' ||
            updated.status == 'failed' ||
            updated.status == 'canceled') {
          _pollTimer?.cancel();
          _pollImmediateTimer?.cancel();
          unawaited(refreshJobsAndAnalytics());
        }
      } catch (_) {
        _consecutivePollErrors += 1;
        if (_consecutivePollErrors >= 3) {
          pollWarning = 'تأخر تحديث الحالة بسبب الاتصال — جاري إعادة المحاولة تلقائياً...';
          notifyListeners();
        }
      } finally {
        _pollInFlight = false;
      }
    }

    _pollImmediateTimer = Timer(const Duration(milliseconds: 550), () => unawaited(tick()));
    _pollTimer = Timer.periodic(const Duration(seconds: 2), (_) => unawaited(tick()));
  }

  Future<void> cancelActiveJob() async {
    final j = activeJob;
    if (j == null) return;
    _pollTimer?.cancel();
    _pollImmediateTimer?.cancel();
    _consecutivePollErrors = 0;
    pollWarning = '';
    if (j.status == 'queued' || j.status == 'processing') {
      await api.cancelJob(j.jobId);
      activeJob = await api.getJob(j.jobId);
      if (activeJob != null) _upsertJobLocal(activeJob!);
      unawaited(refreshJobsAndAnalytics());
    } else {
      activeJob = null;
    }
    notifyListeners();
  }

  void clearActiveJob() {
    _pollTimer?.cancel();
    _pollImmediateTimer?.cancel();
    _consecutivePollErrors = 0;
    pollWarning = '';
    activeJob = null;
    notifyListeners();
  }

  Future<void> deleteJob(String jobId) async {
    await api.deleteJob(jobId);
    jobs = jobs.where((j) => j.jobId != jobId).toList();
    if (currentPlayingJob?.jobId == jobId) {
      try {
        await _player?.stop();
      } catch (_) {}
      currentPlayingJob = null;
      currentPlayingFile = null;
    }
    notifyListeners();
  }

  Future<int> sendFeedback(String jobId, String fb) async {
    final count = await api.sendFeedback(jobId, fb);
    await refreshJobsAndAnalytics();
    if (activeJob?.jobId == jobId) {
      activeJob = await api.getJob(jobId);
    }
    notifyListeners();
    return count;
  }

  // ── Offline Cache Controls ──

  Future<void> saveJobOffline(JobRecord job) async {
    if (!OfflineAudioCache.isSupported || job.outputFiles.isEmpty) return;
    if (cacheDownloadProgress.containsKey(job.jobId)) return;
    if (remoteConfig.monetizationEnabled &&
        user?.isPro != true &&
        !cachedJobIds.contains(job.jobId) &&
        remoteConfig.freeOfflineLimit >= 0 &&
        cachedJobIds.length >= remoteConfig.freeOfflineLimit) {
      throw OfflineQuotaExceededException(remoteConfig.freeOfflineLimit);
    }
    cacheDownloadProgress[job.jobId] = 0.02;
    notifyListeners();
    try {
      final files = job.outputFiles;
      for (int i = 0; i < files.length; i++) {
        final f = files[i];
        final url = api.resolveAudioUrl(f);
        await OfflineAudioCache.downloadFile(
          url: url,
          jobId: job.jobId,
          filename: f.filename,
          onProgress: (p) {
            cacheDownloadProgress[job.jobId] =
                ((i + p) / files.length).clamp(0.02, 0.99);
            notifyListeners();
          },
        );
      }
      cachedJobIds = {...cachedJobIds, job.jobId};
    } finally {
      cacheDownloadProgress.remove(job.jobId);
      notifyListeners();
    }
  }

  Future<void> removeJobOffline(String jobId) async {
    await OfflineAudioCache.removeJob(jobId);
    cachedJobIds = cachedJobIds.where((id) => id != jobId).toSet();
    notifyListeners();
  }

  Future<void> clearAllOfflineCache() async {
    await OfflineAudioCache.clearAll();
    cachedJobIds = <String>{};
    notifyListeners();
  }

  Future<String> deleteMyServerData() async {
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    final msg = await api.deleteMyData();
    await clearAllOfflineCache();
    jobs = const [];
    activeJob = null;
    analytics = const UserAnalytics();
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_kCachedJobs);
    notifyListeners();
    return msg;
  }

  // ── Audio Player Controls ──

  Future<void> playJobFile(JobRecord job, OutputAudioFile file) async {
    playerError = '';
    if (currentPlayingJob?.jobId != job.jobId ||
        currentPlayingFile?.filename != file.filename) {
      loopStart = null;
      loopEnd = null;
    }
    currentPlayingJob = job;
    currentPlayingFile = file;
    final url = api.resolveAudioUrl(file);
    final player = _player;
    if (player != null) {
      try {
        final localPath =
            await OfflineAudioCache.findExistingLocalPath(job.jobId, file.filename);
        if (localPath != null) {
          await player
              .play(DeviceFileSource(localPath))
              .timeout(const Duration(seconds: 8));
        } else {
          await player
              .play(UrlSource(url))
              .timeout(const Duration(seconds: 8));
        }
        await player.setPlaybackRate(playbackSpeed);
      } catch (e) {
        playerError = 'تعذر تشغيل المقطع الصوتي: ${sanitizeUiError(e)}';
      }
    }
    notifyListeners();
  }

  Future<void> playNextInJob() async {
    final job = currentPlayingJob;
    final cur = currentPlayingFile;
    if (job == null || cur == null || job.outputFiles.length <= 1) return;
    final idx = job.outputFiles.indexWhere((f) => f.filename == cur.filename);
    if (idx < 0 || idx + 1 >= job.outputFiles.length) return;
    await playJobFile(job, job.outputFiles[idx + 1]);
  }

  Future<void> playPrevInJob() async {
    final job = currentPlayingJob;
    final cur = currentPlayingFile;
    if (job == null || cur == null || job.outputFiles.length <= 1) return;
    final idx = job.outputFiles.indexWhere((f) => f.filename == cur.filename);
    if (idx <= 0) return;
    await playJobFile(job, job.outputFiles[idx - 1]);
  }

  void setLoopPointA([Duration? at]) {
    loopStart = at ?? playerPos;
    if (loopEnd != null && loopEnd! <= loopStart!) {
      loopEnd = null;
    }
    notifyListeners();
  }

  void setLoopPointB([Duration? at]) {
    final target = at ?? playerPos;
    final baseStart = loopStart ?? Duration.zero;
    if (target > baseStart) {
      loopStart = baseStart;
      loopEnd = target;
    }
    notifyListeners();
  }

  Future<void> loopBetween(Duration start, Duration end) async {
    if (end <= start) return;
    loopStart = start;
    loopEnd = end;
    await seekTo(start);
    notifyListeners();
  }

  void clearABLoop() {
    loopStart = null;
    loopEnd = null;
    abRepeatsDone = 0;
    notifyListeners();
  }

  void setAbRepeatTarget(int count) {
    abRepeatTarget = count.clamp(0, 50);
    abRepeatsDone = 0;
    notifyListeners();
  }

  void toggleCinemaTheaterMode([bool? value]) {
    cinemaTheaterMode = value ?? !cinemaTheaterMode;
    notifyListeners();
  }

  Future<void> setCinemaLighting(bool enabled) async {
    cinemaLighting = enabled;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kCinemaLighting, enabled);
    notifyListeners();
  }

  Future<void> setSkipIntervalSec(int sec) async {
    skipIntervalSec = sec.clamp(5, 60);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setInt(_kSkipSec, skipIntervalSec);
    notifyListeners();
  }

  Future<void> setDailyGoalMin(int minutes) async {
    dailyGoalMin = minutes.clamp(5, 180);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setInt(_kDailyGoal, dailyGoalMin);
    notifyListeners();
  }

  double get dailyGoalProgress {
    final targetSec = (dailyGoalMin * 60).clamp(60, 10800);
    return (listeningSecToday / targetSec).clamp(0.0, 1.0);
  }

  Future<void> refreshBillingStatus() async {
    if (api.token.isEmpty) return;
    try {
      final data = await api.getBillingStatus();
      boundLicenses = ((data['licenses'] as List?) ?? const [])
          .whereType<Map<String, dynamic>>()
          .toList();
      vipDaysRemaining = (data['days_remaining'] as num?)?.toInt();
      notifyListeners();
    } catch (_) {}
  }

  Future<String> deactivateLicenseSeat(String keyCode) async {
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    final res = await api.deactivateLicenseSeat(keyCode);
    user = res.user;
    await refreshBillingStatus();
    await refreshJobsAndAnalytics();
    notifyListeners();
    return res.message;
  }

  Future<String> verifyStoreReceipt({
    required String platform,
    required String productId,
    required String purchaseToken,
    required String receiptData,
    required String transactionId,
    required bool isSubscription,
  }) async {
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    final res = await api.verifyIapPurchase(
      platform: platform,
      productId: productId,
      purchaseToken: purchaseToken,
      receiptData: receiptData,
      transactionId: transactionId,
      isSubscription: isSubscription,
    );
    user = res.user;
    await refreshBillingStatus();
    await refreshJobsAndAnalytics();
    notifyListeners();
    return res.message;
  }

  bool get isStoreIapEnabledForDevice =>
      storeBilling.isEnabledByRemoteConfig(remoteConfig);

  Future<void> startStorePurchase(String tier) async {
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    await storeBilling.purchaseTier(tier, remoteConfig, verifyStoreReceipt);
  }

  Future<({bool restored, String message})> restorePurchases({String licenseKey = ''}) async {
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    if (isStoreIapEnabledForDevice && licenseKey.trim().isEmpty) {
      try {
        await storeBilling.restoreStorePurchases(remoteConfig, verifyStoreReceipt);
      } catch (_) {}
    }
    final res = await api.restorePurchases(licenseKey: licenseKey);
    user = res.user;
    await refreshBillingStatus();
    notifyListeners();
    return (restored: res.restored, message: res.message);
  }

  void clearPlayerError() {
    if (playerError.isEmpty) return;
    playerError = '';
    notifyListeners();
  }

  static String _todayIso() {
    final now = DateTime.now();
    return '${now.year}-${now.month.toString().padLeft(2, '0')}-${now.day.toString().padLeft(2, '0')}';
  }

  Future<void> _persistPlaybackState() async {
    final job = currentPlayingJob;
    final file = currentPlayingFile;
    if (job != null && file != null) {
      lastResumeJobId = job.jobId;
      lastResumeFilename = file.filename;
      lastResumeMs = playerPos.inMilliseconds;
    }
    try {
      final prefs = await SharedPreferences.getInstance();
      if (lastResumeJobId.isNotEmpty) {
        await prefs.setString(
          _kResume,
          jsonEncode({
            'job_id': lastResumeJobId,
            'filename': lastResumeFilename,
            'pos_ms': lastResumeMs,
          }),
        );
      }
      await prefs.setString(_kListenDay, _listenDateStr.isEmpty ? _todayIso() : _listenDateStr);
      await prefs.setInt(_kListenSec, listeningSecToday);
    } catch (_) {}
  }

  JobRecord? get resumableJob {
    if (lastResumeJobId.isEmpty) return null;
    for (final j in jobs) {
      if (j.jobId == lastResumeJobId && j.status == 'completed' && j.outputFiles.isNotEmpty) {
        return j;
      }
    }
    return null;
  }

  Future<void> resumeLastPlayback() async {
    final j = resumableJob;
    if (j == null) return;
    final f = j.outputFiles.firstWhere(
      (x) => x.filename == lastResumeFilename,
      orElse: () => j.outputFiles.first,
    );
    await playJobFile(j, f);
    if (lastResumeMs > 1000) {
      await seekTo(Duration(milliseconds: lastResumeMs));
    }
  }

  List<HifzBookmark> bookmarksForJob(String jobId) =>
      bookmarks.where((b) => b.jobId == jobId).toList();

  Future<void> addBookmark(
    JobRecord job,
    OutputAudioFile file, {
    String label = '',
    Duration? start,
    Duration? end,
  }) async {
    final sMs = (start ?? playerPos).inMilliseconds.clamp(0, 86400000);
    final eMs = end != null && end.inMilliseconds > sMs ? end.inMilliseconds : null;
    final cleanLabel = label.trim().isNotEmpty
        ? label.trim()
        : (eMs != null ? 'مقطع حفظ A-B' : 'علامة تلاوة');
    final bm = HifzBookmark(
      id: 'bm_${DateTime.now().microsecondsSinceEpoch}',
      jobId: job.jobId,
      filename: file.filename,
      title: job.title,
      label: cleanLabel,
      startMs: sMs,
      endMs: eMs,
      createdAt: DateTime.now().millisecondsSinceEpoch / 1000.0,
    );
    bookmarks = [bm, ...bookmarks];
    await _saveBookmarks();
    notifyListeners();
  }

  Future<void> removeBookmark(String bookmarkId) async {
    bookmarks = bookmarks.where((b) => b.id != bookmarkId).toList();
    await _saveBookmarks();
    notifyListeners();
  }

  Future<void> _saveBookmarks() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(
        _kBookmarks,
        jsonEncode(bookmarks.map((b) => b.toJson()).toList()),
      );
    } catch (_) {}
  }

  Map<String, List<JobRecord>> get surahIndex {
    final map = <String, List<JobRecord>>{};
    for (final j in jobs) {
      if (j.status != 'completed') continue;
      for (final raw in j.surahs) {
        final name = raw.trim();
        if (name.isEmpty) continue;
        map.putIfAbsent(name, () => <JobRecord>[]).add(j);
      }
    }
    return map;
  }

  Future<void> playQueueFromJobs(List<JobRecord> list, {bool shuffle = false}) async {
    final items = <({JobRecord job, OutputAudioFile file})>[];
    for (final j in list) {
      if (j.status == 'completed' && j.outputFiles.isNotEmpty) {
        items.add((job: j, file: j.outputFiles.first));
      }
    }
    if (items.isEmpty) return;
    if (shuffle) {
      items.shuffle(Random());
    }
    playQueue = items;
    playQueueIndex = 0;
    await playJobFile(items.first.job, items.first.file);
  }

  Future<bool> playNextQueued() async {
    if (playQueue.isEmpty || playQueueIndex < 0 || playQueueIndex + 1 >= playQueue.length) {
      return false;
    }
    playQueueIndex += 1;
    final next = playQueue[playQueueIndex];
    await playJobFile(next.job, next.file);
    return true;
  }

  Future<bool> playPrevQueued() async {
    if (playQueue.isEmpty || playQueueIndex <= 0) {
      return false;
    }
    playQueueIndex -= 1;
    final prev = playQueue[playQueueIndex];
    await playJobFile(prev.job, prev.file);
    return true;
  }

  Future<void> stopPlayback() async {
    try {
      await _player?.stop();
    } catch (_) {}
    await _persistPlaybackState();
    currentPlayingJob = null;
    currentPlayingFile = null;
    playQueue = const [];
    playQueueIndex = -1;
    isPlaying = false;
    playerPos = Duration.zero;
    loopStart = null;
    loopEnd = null;
    notifyListeners();
  }

  Future<void> togglePlayPause() async {
    try {
      if (isPlaying) {
        await _player?.pause();
      } else if (currentPlayingFile != null) {
        await _player?.resume();
      }
    } catch (_) {}
    notifyListeners();
  }

  Future<void> seekTo(Duration target) async {
    final clamped = target < Duration.zero
        ? Duration.zero
        : (playerDur > Duration.zero && target > playerDur ? playerDur : target);
    try {
      await _player?.seek(clamped);
    } catch (_) {}
    playerPos = clamped;
    notifyListeners();
  }

  Future<void> seekRelative(int deltaSec) async {
    await seekTo(playerPos + Duration(seconds: deltaSec));
  }

  Future<void> setSpeed(double rate) async {
    playbackSpeed = rate;
    try {
      await _player?.setPlaybackRate(rate);
    } catch (_) {}
    notifyListeners();
  }

  void toggleLoop() {
    loopAudio = !loopAudio;
    notifyListeners();
  }

  void setSleepTimer(int minutes) {
    _sleepTimer?.cancel();
    sleepMinutesRemaining = minutes;
    if (minutes <= 0) {
      notifyListeners();
      return;
    }
    _sleepTimer = Timer.periodic(const Duration(minutes: 1), (t) async {
      sleepMinutesRemaining = (sleepMinutesRemaining - 1).clamp(0, 120);
      if (sleepMinutesRemaining <= 0) {
        t.cancel();
        try {
          await _player?.pause();
        } catch (_) {}
      }
      notifyListeners();
    });
    notifyListeners();
  }

  @override
  void dispose() {
    storeBilling.dispose();
    _pollImmediateTimer?.cancel();
    _pollTimer?.cancel();
    _sleepTimer?.cancel();
    _playerInstance?.dispose();
    super.dispose();
  }
}
