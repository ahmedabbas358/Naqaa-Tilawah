import 'dart:async';
import 'dart:math';
import 'dart:typed_data';
import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher/url_launcher.dart';
import 'api_client.dart';
import 'models.dart';
import 'offline_cache.dart';

class OfflineQuotaExceededException implements Exception {
  final int limit;
  const OfflineQuotaExceededException(this.limit);
  @override
  String toString() => 'تجاوزت الحد المجاني للحفظ بدون إنترنت ($limit تلاوات). رقِّ لباقة نقاء برو للحفظ غير المحدود.';
}

class NaqaaAppState extends ChangeNotifier {
  static const String appVersion = String.fromEnvironment(
    'NAQAA_APP_VERSION',
    defaultValue: '1.3.1',
  );
  static const String defaultApiBase = String.fromEnvironment(
    'NAQAA_API_BASE',
    defaultValue: 'http://127.0.0.1:8000',
  );
  static const String _kToken = 'naqaa_jwt_v1';
  static const String _kDeviceId = 'naqaa_device_id_v1';
  static const String _kDeviceSecret = 'naqaa_device_secret_v1';
  static const String _kQuality = 'naqaa_quality_v1';
  static const String _kRemoveFatiha = 'naqaa_remove_fatiha_v1';
  static const String _kSilenceGap = 'naqaa_silence_gap_v1';
  static const String _kServer = 'naqaa_server_v1';
  static const String _kOnboarded = 'naqaa_onboarded_v1';
  static const String _kDark = 'naqaa_dark_v1';
  static const String _kFavs = 'naqaa_favs_v1';
  static const String _kLang = 'naqaa_lang_v1';
  static const String _kNotif = 'naqaa_notif_v1';

  final NaqaaApiClient api;
  final AudioPlayer _player = AudioPlayer();

  bool booting = true;
  bool seenOnboarding = false;
  bool isDark = true;
  bool notificationsEnabled = true;
  String languageCode = 'ar';
  int navIndex = 0;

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

  JobRecord? activeJob;
  JobRecord? currentPlayingJob;
  OutputAudioFile? currentPlayingFile;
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
  String lastError = '';
  String playerError = '';
  double uploadProgress = 0.0;

  NaqaaAppState({NaqaaApiClient? apiClient}) : api = apiClient ?? NaqaaApiClient() {
    _player.onPlayerStateChanged.listen((s) {
      isPlaying = (s == PlayerState.playing);
      notifyListeners();
    });
    _player.onPositionChanged.listen((p) {
      playerPos = p;
      final a = loopStart;
      final b = loopEnd;
      if (a != null && b != null && b > a && p >= b) {
        final now = DateTime.now();
        if (_lastAbSeekAt == null ||
            now.difference(_lastAbSeekAt!) > const Duration(milliseconds: 450)) {
          _lastAbSeekAt = now;
          _player.seek(a);
          playerPos = a;
        }
      }
      notifyListeners();
    });
    _player.onDurationChanged.listen((d) {
      playerDur = d;
      notifyListeners();
    });
    _player.onPlayerComplete.listen((_) async {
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
        isPlaying = false;
        playerPos = Duration.zero;
        notifyListeners();
      } else {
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
    languageCode = prefs.getString(_kLang) ?? 'ar';
    notificationsEnabled = prefs.getBool(_kNotif) ?? true;
    favoriteJobIds = (prefs.getStringList(_kFavs) ?? const []).toSet();
    localSettings = UserSettings(
      quality: prefs.getString(_kQuality) ?? 'medium',
      removeFatiha: prefs.getBool(_kRemoveFatiha) ?? true,
      silenceGap: prefs.getDouble(_kSilenceGap) ?? 0.8,
    );
    cachedJobIds = await OfflineAudioCache.listCachedJobIds();
    _deviceId = prefs.getString(_kDeviceId) ?? '';
    if (_deviceId.isEmpty) {
      _deviceId = _generateDeviceId();
      await prefs.setString(_kDeviceId, _deviceId);
    }
    _deviceSecret = prefs.getString(_kDeviceSecret) ?? '';
    final savedUrl = prefs.getString(_kServer);
    if (savedUrl != null && savedUrl.isNotEmpty) {
      api.baseUrl = savedUrl;
    } else if (kIsWeb && (defaultApiBase.isEmpty || defaultApiBase == 'SAME_ORIGIN')) {
      api.baseUrl = Uri.base.origin;
    }
    api.token = prefs.getString(_kToken) ?? '';

    if (!skipRemoteFetch) {
      await syncRemoteAndSession();
    }
    booting = false;
    notifyListeners();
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

  Future<void> setServerUrl(String url) async {
    api.baseUrl = url.trim();
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kServer, api.baseUrl);
    await syncRemoteAndSession();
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

  Future<void> syncRemoteAndSession() async {
    lastError = '';
    try {
      final remote = await api.fetchAppConfig(appVersion: appVersion);
      remoteConfig = remote.config;
      announcements = remote.announcements;
    } catch (_) {}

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
          final prefs = await SharedPreferences.getInstance();
          await prefs.remove(_kToken);
        }
      } catch (_) {}
    }

    if (api.token.isEmpty) {
      try {
        await ensureDeviceSession();
      } catch (_) {}
    }
    notifyListeners();
  }

  Future<void> ensureDeviceSession() async {
    if (_deviceId.isEmpty) {
      _deviceId = _generateDeviceId();
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kDeviceId, _deviceId);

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
        await prefs.setString(_kDeviceId, _deviceId);
        await prefs.remove(_kDeviceSecret);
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
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kToken, tok);
    if (issuedSecret.isNotEmpty) {
      _deviceSecret = issuedSecret;
      await prefs.setString(_kDeviceSecret, issuedSecret);
    }
    await refreshJobsAndAnalytics();
  }

  Future<String> redeemLicenseKey(String licenseKey) async {
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    final res = await api.redeemLicenseKey(licenseKey);
    user = res.user;
    dailyLimit = null;
    notifyListeners();
    return res.message;
  }

  Future<void> refreshJobsAndAnalytics() async {
    if (api.token.isEmpty) return;
    try {
      jobs = await api.listJobs();
      analytics = await api.getMyAnalytics();
      notifyListeners();
    } catch (_) {}
  }

  Future<void> updateUserSettings({
    String? quality,
    bool? removeFatiha,
    double? silenceGap,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final nextQ = quality ?? localSettings.quality;
    final nextF = removeFatiha ?? localSettings.removeFatiha;
    final nextG = silenceGap ?? localSettings.silenceGap;
    localSettings = UserSettings(
      quality: nextQ,
      removeFatiha: nextF,
      silenceGap: nextG,
    );
    await prefs.setString(_kQuality, nextQ);
    await prefs.setBool(_kRemoveFatiha, nextF);
    await prefs.setDouble(_kSilenceGap, nextG);
    notifyListeners();
    if (api.token.isNotEmpty) {
      try {
        user = await api.updateSettings(
          quality: quality,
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
    if (uri == null) return false;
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
    String sensitivity = 'normal',
    double silenceGap = 0.8,
    void Function(double fraction)? onProgress,
  }) async {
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
        sensitivity: sensitivity,
        silenceGap: silenceGap,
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
        sensitivity: sensitivity,
        silenceGap: silenceGap,
        onProgress: (p) {
          uploadProgress = p;
          onProgress?.call(p);
          notifyListeners();
        },
      );
    }

    uploadProgress = 1.0;
    activeJob = job;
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
    String sensitivity = 'normal',
    double silenceGap = 0.8,
  }) async {
    if (api.token.isEmpty) {
      await ensureDeviceSession();
    }
    final job = await api.submitUrlJob(
      url: url,
      mode: mode,
      title: title,
      removeFatiha: removeFatiha,
      quality: quality,
      sensitivity: sensitivity,
      silenceGap: silenceGap,
    );
    activeJob = job;
    _startPolling(job.jobId);
    notifyListeners();
    return job;
  }

  void _startPolling(String jobId) {
    _pollTimer?.cancel();
    _pollTimer = Timer.periodic(const Duration(seconds: 2), (_) async {
      try {
        final updated = await api.getJob(jobId);
        activeJob = updated;
        notifyListeners();
        if (updated.status == 'completed' ||
            updated.status == 'failed' ||
            updated.status == 'canceled') {
          _pollTimer?.cancel();
          await refreshJobsAndAnalytics();
        }
      } catch (_) {}
    });
  }

  Future<void> cancelActiveJob() async {
    final j = activeJob;
    if (j == null) return;
    _pollTimer?.cancel();
    if (j.status == 'queued' || j.status == 'processing') {
      await api.cancelJob(j.jobId);
      activeJob = await api.getJob(j.jobId);
      await refreshJobsAndAnalytics();
    } else {
      activeJob = null;
    }
    notifyListeners();
  }

  void clearActiveJob() {
    _pollTimer?.cancel();
    activeJob = null;
    notifyListeners();
  }

  Future<void> deleteJob(String jobId) async {
    await api.deleteJob(jobId);
    jobs = jobs.where((j) => j.jobId != jobId).toList();
    if (currentPlayingJob?.jobId == jobId) {
      await _player.stop();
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
    try {
      final localPath =
          await OfflineAudioCache.findExistingLocalPath(job.jobId, file.filename);
      if (localPath != null) {
        await _player.play(DeviceFileSource(localPath));
      } else {
        await _player.play(UrlSource(url));
      }
      await _player.setPlaybackRate(playbackSpeed);
    } catch (e) {
      playerError = 'تعذر تشغيل المقطع الصوتي: $e';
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
    notifyListeners();
  }

  void clearPlayerError() {
    if (playerError.isEmpty) return;
    playerError = '';
    notifyListeners();
  }

  Future<void> togglePlayPause() async {
    if (isPlaying) {
      await _player.pause();
    } else if (currentPlayingFile != null) {
      await _player.resume();
    }
    notifyListeners();
  }

  Future<void> seekTo(Duration target) async {
    final clamped = target < Duration.zero
        ? Duration.zero
        : (playerDur > Duration.zero && target > playerDur ? playerDur : target);
    await _player.seek(clamped);
    playerPos = clamped;
    notifyListeners();
  }

  Future<void> seekRelative(int deltaSec) async {
    await seekTo(playerPos + Duration(seconds: deltaSec));
  }

  Future<void> setSpeed(double rate) async {
    playbackSpeed = rate;
    try {
      await _player.setPlaybackRate(rate);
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
        await _player.pause();
      }
      notifyListeners();
    });
    notifyListeners();
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _sleepTimer?.cancel();
    _player.dispose();
    super.dispose();
  }
}
