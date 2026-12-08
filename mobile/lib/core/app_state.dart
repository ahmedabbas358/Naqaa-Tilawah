import 'dart:async';
import 'dart:typed_data';
import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher/url_launcher.dart';
import 'api_client.dart';
import 'models.dart';

class NaqaaAppState extends ChangeNotifier {
  static const String appVersion = String.fromEnvironment(
    'NAQAA_APP_VERSION',
    defaultValue: '1.0.0',
  );
  static const String defaultApiBase = String.fromEnvironment(
    'NAQAA_API_BASE',
    defaultValue: 'http://127.0.0.1:8000',
  );
  static const String _kToken = 'naqaa_jwt_v1';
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
  int usedToday = 0;
  int? dailyLimit;
  List<JobRecord> jobs = const [];
  UserAnalytics analytics = const UserAnalytics();
  Set<String> favoriteJobIds = <String>{};

  JobRecord? activeJob;
  JobRecord? currentPlayingJob;
  OutputAudioFile? currentPlayingFile;
  bool isPlaying = false;
  Duration playerPos = Duration.zero;
  Duration playerDur = Duration.zero;
  double playbackSpeed = 1.0;
  bool loopAudio = false;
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
      notifyListeners();
    });
    _player.onDurationChanged.listen((d) {
      playerDur = d;
      notifyListeners();
    });
    _player.onPlayerComplete.listen((_) {
      if (loopAudio && currentPlayingFile != null) {
        playJobFile(currentPlayingJob!, currentPlayingFile!);
      } else {
        isPlaying = false;
        playerPos = Duration.zero;
        notifyListeners();
      }
    });
  }

  Future<void> init({bool skipRemoteFetch = false}) async {
    final prefs = await SharedPreferences.getInstance();
    seenOnboarding = prefs.getBool(_kOnboarded) ?? false;
    isDark = prefs.getBool(_kDark) ?? true;
    languageCode = prefs.getString(_kLang) ?? 'ar';
    notificationsEnabled = prefs.getBool(_kNotif) ?? true;
    favoriteJobIds = (prefs.getStringList(_kFavs) ?? const []).toSet();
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
    } catch (_) {
      // Offline / server unreachable will still let user update server URL if unauthenticated
    }

    if (api.token.isNotEmpty) {
      try {
        final me = await api.getMe();
        user = me.user;
        usedToday = me.usedToday;
        dailyLimit = me.dailyLimit;
        await refreshJobsAndAnalytics();
      } on ApiException catch (e) {
        if (e.statusCode == 401) {
          await logout();
        }
      } catch (_) {}
    }
    notifyListeners();
  }

  Future<void> _saveAuth(String tok, UserProfile profile) async {
    api.token = tok;
    user = profile;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kToken, tok);
    await syncRemoteAndSession();
  }

  Future<void> login(String email, String password) async {
    final res = await api.login(email, password);
    await _saveAuth(res.token, res.user);
  }

  Future<String> sendEmailVerificationCode({
    required String email,
    String purpose = 'register',
    String displayName = '',
  }) {
    return api.sendEmailCode(
      email: email,
      purpose: purpose,
      displayName: displayName,
    );
  }

  Future<void> verifyCurrentEmail(String code) async {
    user = await api.verifyCurrentEmail(code);
    notifyListeners();
  }

  Future<void> register(
    String name,
    String email,
    String password, {
    String verificationCode = '',
  }) async {
    final res = await api.register(
      name,
      email,
      password,
      verificationCode: verificationCode,
    );
    await _saveAuth(res.token, res.user);
  }

  Future<void> loginAsGuest() async {
    final res = await api.guestLogin();
    await _saveAuth(res.token, res.user);
  }

  Future<void> logout() async {
    _pollTimer?.cancel();
    api.token = '';
    user = null;
    jobs = const [];
    activeJob = null;
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_kToken);
    notifyListeners();
  }

  Future<void> refreshJobsAndAnalytics() async {
    if (api.token.isEmpty) return;
    try {
      jobs = await api.listJobs();
      analytics = await api.getMyAnalytics();
      notifyListeners();
    } catch (_) {}
  }

  Future<void> updateUserSettings({String? quality, bool? removeFatiha}) async {
    if (user == null) return;
    user = await api.updateSettings(quality: quality, removeFatiha: removeFatiha);
    notifyListeners();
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
    bool removeFatiha = true,
    String quality = 'medium',
    String sensitivity = 'normal',
    void Function(double fraction)? onProgress,
  }) async {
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
        removeFatiha: removeFatiha,
        quality: quality,
        sensitivity: sensitivity,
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
        removeFatiha: removeFatiha,
        quality: quality,
        sensitivity: sensitivity,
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
  }) async {
    final job = await api.submitUrlJob(
      url: url,
      mode: mode,
      title: title,
      removeFatiha: removeFatiha,
      quality: quality,
      sensitivity: sensitivity,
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

  // ── Audio Player Controls ──

  Future<void> playJobFile(JobRecord job, OutputAudioFile file) async {
    playerError = '';
    currentPlayingJob = job;
    currentPlayingFile = file;
    final url = api.resolveAudioUrl(file);
    try {
      await _player.play(UrlSource(url));
      await _player.setPlaybackRate(playbackSpeed);
    } catch (e) {
      playerError = 'تعذر تشغيل المقطع الصوتي: $e';
    }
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
