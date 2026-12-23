import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:youtube_explode_dart/youtube_explode_dart.dart';
import 'security_shield.dart';
import 'youtube_local_puller_types.dart';

class _YtDlpRunner {
  final String executable;
  final List<String> prefixArgs;
  const _YtDlpRunner(this.executable, [this.prefixArgs = const []]);
}

/// Local YouTube & media puller modeled directly after V-Downloader:
/// - Canonical URL normalization (extracts URL out of shared text, strips tracking & playlist bloat)
/// - Android: native `youtubedl-android` (`com.naqaatilawah/yt_native`) + `YoutubeExplode` fallback
/// - Desktop: yt-dlp with V-Downloader's multi-client strategy + `YoutubeExplode` fallback
/// - iOS: `youtube_explode_dart` prioritizing `[ios, androidVr, tv, ...]` with Range resume fallback
class YoutubeLocalPuller {
  static bool get supportsLocalPull => true;
  static bool get supportsGenericMediaLocalPull => _isDesktop || Platform.isAndroid;

  static const MethodChannel _androidYtChannel = MethodChannel('com.naqaatilawah/yt_native');
  static const String _browserUa =
      'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36';
  static final RegExp _dlPctRe = RegExp(r'\[download\]\s+(\d+(?:\.\d+)?)%');
  static final Map<String, YoutubeVideoPreview> _previewCache = {};
  static Process? _activeDesktopProc;
  static bool _cancelRequested = false;

  static Future<void> cancelMetadata() async {
    if (Platform.isAndroid) {
      try {
        await _androidYtChannel.invokeMethod('cancelMeta');
      } catch (_) {}
    }
  }

  static Future<void> cancelPull() async {
    _cancelRequested = true;
    final proc = _activeDesktopProc;
    _activeDesktopProc = null;
    if (proc != null) {
      try {
        proc.kill();
      } catch (_) {}
    }
    if (Platform.isAndroid) {
      try {
        await _androidYtChannel.invokeMethod('cancelPull');
      } catch (_) {}
    }
  }

  static bool get _isDesktop =>
      Platform.isWindows || Platform.isLinux || Platform.isMacOS;

  static String _sanitizeFilename(String rawTitle, String ext) {
    final cleaned = rawTitle
        .replaceAll(RegExp(r'[\\/:*?"<>|]+'), '_')
        .replaceAll(RegExp(r'\s+'), ' ')
        .trim();
    final base = cleaned.isEmpty
        ? 'youtube_tilawah'
        : (cleaned.length > 56 ? cleaned.substring(0, 56).trim() : cleaned);
    final normExt = ext.startsWith('.') ? ext : '.$ext';
    return '$base$normExt';
  }

  /// Fetches local YouTube video metadata (title, author, duration, thumbnail)
  /// purely on-device without hitting any backend server.
  static Future<YoutubeVideoPreview?> previewMetadata(String rawUrl) async {
    final normalized = YoutubeUrlHelper.normalizeUrl(rawUrl);
    final vidId = YoutubeUrlHelper.extractVideoId(normalized);
    if (vidId == null || !YoutubeUrlHelper.isYoutubeUrl(normalized)) {
      return null;
    }
    final cached = _previewCache[vidId];
    if (cached != null) return cached;

    if (Platform.isAndroid) {
      try {
        final rawMap = await _androidYtChannel
            .invokeMapMethod<dynamic, dynamic>('fetchMetadata', {'url': normalized})
            .timeout(const Duration(seconds: 22));
        if (rawMap != null) {
          final title = (rawMap['title'] ?? '').toString().trim();
          final author = (rawMap['author'] ?? '').toString().trim();
          final dur = (rawMap['duration_sec'] as num?)?.toInt() ?? 0;
          if (title.isNotEmpty) {
            final preview = YoutubeVideoPreview(
              videoId: vidId,
              title: title,
              author: author.isNotEmpty ? author : 'YouTube',
              durationSeconds: dur,
              thumbnailUrl: 'https://i.ytimg.com/vi/$vidId/hqdefault.jpg',
              normalizedUrl: normalized,
            );
            _previewCache[vidId] = preview;
            return preview;
          }
        }
      } catch (_) {}
    }

    final yt = YoutubeExplode();
    try {
      final video =
          await yt.videos.get(VideoId(vidId)).timeout(const Duration(seconds: 12));
      final preview = YoutubeVideoPreview(
        videoId: video.id.value,
        title: video.title.trim(),
        author: video.author.trim(),
        durationSeconds: video.duration?.inSeconds ?? 0,
        thumbnailUrl: video.thumbnails.highResUrl,
        normalizedUrl: normalized,
      );
      if (_previewCache.length > 30) {
        _previewCache.remove(_previewCache.keys.first);
      }
      _previewCache[vidId] = preview;
      return preview;
    } catch (_) {
      return null;
    } finally {
      yt.close();
    }
  }

  static Directory _privateBinDir() {
    final sep = Platform.pathSeparator;
    if (Platform.isWindows) {
      final base = Platform.environment['LOCALAPPDATA'] ??
          Platform.environment['USERPROFILE'] ??
          Directory.systemTemp.path;
      return Directory('$base${sep}NaqaaTilawah${sep}bin');
    }
    final home = Platform.environment['HOME'] ?? Directory.systemTemp.path;
    return Directory('$home$sep.local${sep}share${sep}naqaa_tilawah${sep}bin');
  }

  static Future<String?> _computeFileSha256(File file) async {
    try {
      if (Platform.isWindows) {
        final res = await Process.run('certutil', ['-hashfile', file.path, 'SHA256'])
            .timeout(const Duration(seconds: 20));
        if (res.exitCode == 0) {
          for (final line in res.stdout.toString().split(RegExp(r'[\r\n]+'))) {
            final clean = line.replaceAll(' ', '').trim().toLowerCase();
            if (RegExp(r'^[0-9a-f]{64}$').hasMatch(clean)) return clean;
          }
        }
      } else {
        final res = await Process.run('sha256sum', [file.path])
            .timeout(const Duration(seconds: 20));
        if (res.exitCode == 0) {
          final tok =
              res.stdout.toString().trim().split(RegExp(r'\s+')).first.toLowerCase();
          if (RegExp(r'^[0-9a-f]{64}$').hasMatch(tok)) return tok;
        }
      }
    } catch (_) {}
    return null;
  }

  static Future<String?> _fetchExpectedYtDlpSha256(
      http.Client client, String assetName) async {
    try {
      final res = await client
          .get(Uri.parse(
              'https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS'))
          .timeout(const Duration(seconds: 15));
      if (res.statusCode < 200 || res.statusCode >= 300) return null;
      for (final line in res.body.split(RegExp(r'[\r\n]+'))) {
        final parts = line.trim().split(RegExp(r'\s+'));
        if (parts.length >= 2 &&
            parts.last == assetName &&
            RegExp(r'^[0-9a-fA-F]{64}$').hasMatch(parts.first)) {
          return parts.first.toLowerCase();
        }
      }
    } catch (_) {}
    return null;
  }

  static Future<_YtDlpRunner?> _findOrProvisionYtDlp({
    void Function(String status)? onStatus,
  }) async {
    final exeName = Platform.isWindows ? 'yt-dlp.exe' : 'yt-dlp';
    final appDir = File(Platform.resolvedExecutable).parent.path;
    final bundled = File('$appDir${Platform.pathSeparator}$exeName');
    if (bundled.existsSync() && bundled.lengthSync() > 100000) {
      return _YtDlpRunner(bundled.path);
    }

    final toolsDir = _privateBinDir();
    final cachedBin = File('${toolsDir.path}${Platform.pathSeparator}$exeName');
    if (cachedBin.existsSync() && cachedBin.lengthSync() > 100000) {
      return _YtDlpRunner(cachedBin.path);
    }

    try {
      final probe = await Process.run(
        Platform.isWindows ? 'where' : 'which',
        ['yt-dlp'],
      ).timeout(const Duration(seconds: 5));
      if (probe.exitCode == 0) {
        final lines = probe.stdout
            .toString()
            .split(RegExp(r'[\r\n]+'))
            .map((e) => e.trim())
            .where((e) => e.isNotEmpty)
            .toList();
        if (lines.isNotEmpty && File(lines.first).existsSync()) {
          return _YtDlpRunner(lines.first);
        }
      }
    } catch (_) {}

    for (final py in Platform.isWindows ? ['python', 'py'] : ['python3', 'python']) {
      try {
        final res = await Process.run(py, ['-m', 'yt_dlp', '--version'])
            .timeout(const Duration(seconds: 5));
        if (res.exitCode == 0) {
          return _YtDlpRunner(py, ['-m', 'yt_dlp']);
        }
      } catch (_) {}
    }

    if (!Platform.isWindows && !Platform.isLinux) {
      return null;
    }
    try {
      onStatus?.call('جاري تجهيز أداة السحب المحلي بأمان...');
      await toolsDir.create(recursive: true);
      final assetName = Platform.isWindows ? 'yt-dlp.exe' : 'yt-dlp_linux';
      final dlUrl = 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/$assetName';
      final client = http.Client();
      try {
        final expectedHash = await _fetchExpectedYtDlpSha256(client, assetName);
        if (expectedHash == null) return null;
        final req = http.Request('GET', Uri.parse(dlUrl));
        final streamed =
            await client.send(req).timeout(const Duration(seconds: 45));
        if (streamed.statusCode >= 200 && streamed.statusCode < 300) {
          final part = File('${cachedBin.path}.part');
          final sink = part.openWrite();
          await for (final chunk in streamed.stream) {
            sink.add(chunk);
          }
          await sink.flush();
          await sink.close();
          final actualHash = await _computeFileSha256(part);
          if (part.existsSync() &&
              part.lengthSync() > 1000000 &&
              actualHash != null &&
              actualHash == expectedHash) {
            if (cachedBin.existsSync()) cachedBin.deleteSync();
            await part.rename(cachedBin.path);
            if (!Platform.isWindows) {
              await Process.run('chmod', ['700', cachedBin.path]);
            }
            return _YtDlpRunner(cachedBin.path);
          }
          if (part.existsSync()) part.deleteSync();
        }
      } finally {
        client.close();
      }
    } catch (_) {}

    return null;
  }

  static String _sanitizeYtError(String raw) {
    final up = raw.toUpperCase();
    final low = raw.toLowerCase();
    if (up.contains('CANCELED')) {
      return 'تم إلغاء سحب المقطع.';
    }
    if (up.contains('DISK_FULL') || low.contains('no space left')) {
      return 'المساحة التخزينية في الجهاز ممتلئة؛ حرّر مساحة ثم حاول مجدداً.';
    }
    if (up.contains('FILE_TOO_LARGE') || low.contains('larger than max-filesize')) {
      return 'حجم المقطع يتجاوز الحد الأقصى المسموح به حالياً.';
    }
    if (up.contains('RUNTIME_INIT')) {
      return 'تعذر تشغيل محرك السحب المحلي على الجهاز. جرّب إعادة فتح التطبيق أو رفع الملف مباشرة.';
    }
    if (up.contains('BOT_CHECK') ||
        low.contains('sign in') ||
        low.contains('not a bot') ||
        low.contains('cookies')) {
      return 'طلب المزود تحققاً مؤقتاً؛ حاول رابطاً آخر أو ارفع الملف من جهازك.';
    }
    if (up.contains('PRIVATE_UNAVAILABLE') ||
        low.contains('private') ||
        low.contains('unavailable') ||
        low.contains('removed')) {
      return 'هذا المقطع خاص أو غير متاح حالياً.';
    }
    if (up.contains('FORMAT_UNAVAILABLE') ||
        low.contains('requested format is not available')) {
      return 'لا يتوفر مسار صوتي متوافق لهذا الرابط؛ جرّب رابطاً آخر أو ارفع الملف.';
    }
    if (up.contains('HTTP_403') || low.contains('403') || low.contains('forbidden')) {
      return 'تعذر سحب المقطع بعد تجربة عدة مسارات بديلة؛ يرجى تجربة رابط آخر أو رفع الملف.';
    }
    if (up.contains('NETWORK_TIMEOUT') ||
        low.contains('timeout') ||
        low.contains('timed out') ||
        low.contains('socket')) {
      return 'انتهت مهلة الاتصال؛ تحقق من جودة الإنترنت وحاول مجدداً.';
    }
    if (low.contains('يتجاوز الحد الأقصى')) {
      return raw.replaceFirst('Exception: ', '');
    }
    return 'تعذر سحب المقطع محلياً حالياً. جرّب رابطاً آخر أو ارفع الملف مباشرة.';
  }

  static Future<PulledYoutubeAudio> _pullViaLocalYtDlp({
    required _YtDlpRunner runner,
    required String normalizedUrl,
    required Directory outDir,
    required int maxBytes,
    void Function(double progress)? onProgress,
    void Function(String status)? onStatus,
  }) async {
    final sep = Platform.pathSeparator;
    final outTmpl = '${outDir.path}${sep}audio.%(ext)s';
    final isYt = YoutubeUrlHelper.isYoutubeUrl(normalizedUrl);

    // Exact multi-client strategy rotation ported cleanly from V-Downloader (`YoutubeClientStrategy`)
    final strategies = isYt
        ? <List<String>>[
            ['--extractor-args', 'youtube:player_client=android_vr,tv,default'],
            ['--extractor-args', 'youtube:player_client=ios,mweb,android_vr,default'],
            ['--extractor-args', 'youtube:player_client=tv_embedded,android_sdkless,web_embedded,default'],
            ['--extractor-args', 'youtube:player_client=web,mweb,android,default'],
            ['--extractor-args', 'youtube:player_client=tv,visionos,mweb,-web', '--force-ipv4'],
          ]
        : <List<String>>[[]];
    final formatSelectors = const ['ba[ext=m4a]/ba[ext=webm]/ba/b', 'bestaudio/best'];

    String lastErr = 'تعذر سحب المقطع محلياً.';

    for (var sIdx = 0; sIdx < strategies.length; sIdx++) {
      if (_cancelRequested) throw Exception('CANCELED');
      for (var fIdx = 0; fIdx < formatSelectors.length; fIdx++) {
        if (_cancelRequested) throw Exception('CANCELED');
        for (final entity in outDir.listSync()) {
          if (entity is File) {
            try {
              entity.deleteSync();
            } catch (_) {}
          }
        }

        onStatus?.call(
          fIdx > 0
              ? 'اختيار جودة صوت بديلة تلقائياً...'
              : (sIdx == 0
                  ? 'جاري سحب الصوت محلياً من جهازك بأعلى دقة...'
                  : 'تجربة مسار استخراج بديل محلياً (${sIdx + 1}/${strategies.length})...'),
        );

        final guard = NaqaaSecurityShield.validateUserMediaUrl(normalizedUrl);
        if (!guard.ok) {
          throw Exception(guard.error);
        }

        final args = <String>[
          ...runner.prefixArgs,
          '--ignore-config',
          '--no-playlist',
          '--no-warnings',
          '--no-mtime',
          '--no-cache-dir',
          '--no-check-certificates',
          '--newline',
          '--progress',
          '--no-part',
          '--no-simulate',
          '--geo-bypass',
          '--add-header',
          'Accept-Language: en-US,en;q=0.9,ar;q=0.8',
          // Critical V-Downloader parity: YouTube MUST keep yt-dlp native per-client UA!
          if (!isYt) ...[
            '--user-agent',
            _browserUa,
            '--add-header',
            'Sec-Fetch-Mode: navigate',
          ],
          '--socket-timeout',
          '25',
          '--retries',
          '8',
          '--fragment-retries',
          '8',
          '--file-access-retries',
          '3',
          '--max-filesize',
          '${(maxBytes / (1024 * 1024)).floor()}M',
          '-f',
          formatSelectors[fIdx],
          ...strategies[sIdx],
          '--print',
          'after_move:NAQAA_TITLE:%(title)s',
          '--print',
          'after_move:NAQAA_FILE:%(filepath)s',
          '-o',
          outTmpl,
          '--',
          guard.cleanUrl,
        ];

        final proc = await Process.start(runner.executable, args);
        _activeDesktopProc = proc;
        String parsedTitle = '';
        String parsedFile = '';
        final errBuf = StringBuffer();

        final outSub = proc.stdout
            .transform(const Utf8Decoder(allowMalformed: true))
            .transform(const LineSplitter())
            .listen((line) {
          final clean = line.trim();
          if (clean.startsWith('NAQAA_TITLE:')) {
            parsedTitle = clean.substring('NAQAA_TITLE:'.length).trim();
          } else if (clean.startsWith('NAQAA_FILE:')) {
            parsedFile = clean.substring('NAQAA_FILE:'.length).trim();
          } else {
            final m = _dlPctRe.firstMatch(clean);
            if (m != null) {
              final pct = double.tryParse(m.group(1) ?? '');
              if (pct != null) {
                onProgress?.call((pct / 100.0).clamp(0.02, 0.98));
              }
            }
          }
        });

        final errSub = proc.stderr
            .transform(const Utf8Decoder(allowMalformed: true))
            .transform(const LineSplitter())
            .listen((line) {
          final clean = line.trim();
          if (clean.isNotEmpty) {
            if (errBuf.isNotEmpty) errBuf.write('\n');
            errBuf.write(clean);
          }
        });

        int code = -1;
        try {
          code = await proc.exitCode.timeout(
            const Duration(minutes: 6),
            onTimeout: () {
              proc.kill();
              return -1;
            },
          );
        } finally {
          if (identical(_activeDesktopProc, proc)) {
            _activeDesktopProc = null;
          }
          await outSub.cancel();
          await errSub.cancel();
        }

        if (_cancelRequested) throw Exception('CANCELED');

        File? targetFile;
        if (parsedFile.isNotEmpty) {
          final f = File(parsedFile);
          if (f.existsSync() && f.lengthSync() > 4096) {
            targetFile = f;
          }
        }
        targetFile ??= outDir
            .listSync()
            .whereType<File>()
            .where((f) =>
                !f.path.endsWith('.part') &&
                !f.path.endsWith('.ytdl') &&
                !f.path.endsWith('.tmp') &&
                !f.path.endsWith('.json') &&
                f.lengthSync() > 4096)
            .fold<File?>(
              null,
              (best, f) =>
                  (best == null || f.lengthSync() > best.lengthSync()) ? f : best,
            );

        if (code == 0 && targetFile != null) {
          final size = targetFile.lengthSync();
          if (size > maxBytes) {
            throw Exception(
              'حجم المقطع يتجاوز الحد الأقصى المسموح (${(maxBytes / (1024 * 1024)).round()} MB).',
            );
          }
          onProgress?.call(1.0);
          final dot = targetFile.path.lastIndexOf('.');
          final ext = dot != -1 ? targetFile.path.substring(dot) : '.m4a';
          final finalFile = targetFile;
          return PulledYoutubeAudio(
            openStream: () => finalFile.openRead().map(Uint8List.fromList),
            totalBytes: size,
            filename: _sanitizeFilename(parsedTitle, ext),
            title: parsedTitle.isNotEmpty ? parsedTitle : 'تلاوة من يوتيوب',
            engineUsed: 'yt-dlp',
            cleanup: () async {
              if (outDir.existsSync()) {
                await outDir.delete(recursive: true);
              }
            },
          );
        }

        final errText = errBuf.toString();
        if (errText.isNotEmpty) {
          lastErr = _sanitizeYtError(errText);
        }
        final lowErr = errText.toLowerCase();
        if (!lowErr.contains('requested format is not available') &&
            !lowErr.contains('no video formats')) {
          break;
        }
      }
    }

    throw Exception(lastErr);
  }

  /// Direct CDN resumable Range downloader modeled on V-Downloader's `_downloadWithResume`
  /// when InnerTube chunked stream hits transient connection reset or throttling.
  static Future<bool> _downloadStreamViaHttpRange({
    required Uri streamUri,
    required File outFile,
    required int expectedBytes,
    required int maxBytes,
    void Function(double progress)? onProgress,
  }) async {
    final client = http.Client();
    try {
      int received = outFile.existsSync() ? outFile.lengthSync() : 0;
      const chunkSize = 2 * 1024 * 1024;
      final sink = outFile.openWrite(mode: received > 0 ? FileMode.append : FileMode.write);
      try {
        while (expectedBytes <= 0 || received < expectedBytes) {
          final end = expectedBytes > 0
              ? (received + chunkSize - 1).clamp(received, expectedBytes - 1)
              : (received + chunkSize - 1);
          final req = http.Request('GET', streamUri);
          if (!YoutubeUrlHelper.isYoutubeUrl(streamUri.toString())) {
            req.headers['User-Agent'] = _browserUa;
          }
          req.headers['Range'] = 'bytes=$received-$end';
          final res = await client.send(req).timeout(const Duration(seconds: 25));
          if (res.statusCode != 200 && res.statusCode != 206) {
            return received > 8192 && (expectedBytes <= 0 || received >= expectedBytes);
          }
          int chunkGot = 0;
          await for (final bytes in res.stream) {
            sink.add(bytes);
            received += bytes.length;
            chunkGot += bytes.length;
            if (received > maxBytes) {
              throw Exception(
                'حجم المقطع الصوتي يتجاوز الحد الأقصى (${(maxBytes / (1024 * 1024)).round()} MB).',
              );
            }
            if (expectedBytes > 0) {
              onProgress?.call((received / expectedBytes).clamp(0.02, 0.99));
            }
          }
          if (chunkGot == 0 || res.statusCode == 200) break;
        }
        await sink.flush();
      } finally {
        await sink.close();
      }
      return outFile.existsSync() && outFile.lengthSync() > 8192;
    } catch (e) {
      if (e.toString().contains('يتجاوز الحد الأقصى')) rethrow;
      return false;
    } finally {
      client.close();
    }
  }

  static Future<PulledYoutubeAudio> _pullViaYoutubeExplode({
    required String normalizedUrl,
    required Directory outDir,
    required int maxBytes,
    void Function(double progress)? onProgress,
    void Function(String status)? onStatus,
  }) async {
    onStatus?.call('جاري سحب الصوت محلياً من جهازك مباشرة...');
    final rawId = YoutubeUrlHelper.extractVideoId(normalizedUrl);
    final videoId = rawId != null ? VideoId(rawId) : VideoId.fromString(normalizedUrl);

    final yt = YoutubeExplode();
    try {
      String videoTitle = _previewCache[videoId.value]?.title ?? 'تلاوة من يوتيوب';
      if (videoTitle == 'تلاوة من يوتيوب') {
        try {
          final video =
              await yt.videos.get(videoId).timeout(const Duration(seconds: 20));
          if (video.title.trim().isNotEmpty) {
            videoTitle = video.title.trim();
          }
        } catch (_) {}
      }

      // Prioritizes `YoutubeApiClient.ios` first exactly like V-Downloader-Alt
      final clientRotation = <YoutubeApiClient>[
        YoutubeApiClient.ios,
        YoutubeApiClient.androidVr,
        YoutubeApiClient.tv,
        YoutubeApiClient.androidSdkless,
        YoutubeApiClient.safari,
        YoutubeApiClient.mweb,
        YoutubeApiClient.mediaConnect,
      ];

      String lastErr = 'تعذر الوصول إلى المسار الصوتي لهذا المقطع حالياً.';

      for (var cIdx = 0; cIdx < clientRotation.length; cIdx++) {
        final clientProfile = clientRotation[cIdx];
        if (cIdx > 0) {
          onStatus?.call(
            'تبديل مسار السحب المحلي (${cIdx + 1}/${clientRotation.length})...',
          );
        }

        for (final entity in outDir.listSync()) {
          if (entity is File) {
            try {
              entity.deleteSync();
            } catch (_) {}
          }
        }

        try {
          final manifest = await yt.videos.streams.getManifest(
            videoId,
            ytClients: [clientProfile],
          ).timeout(const Duration(seconds: 25));

          final candidates = <StreamInfo>[];
          final audioStreams = manifest.audioOnly.toList()
            ..sort((a, b) => b.bitrate.bitsPerSecond.compareTo(a.bitrate.bitsPerSecond));
          final mp4Audio = audioStreams
              .where((s) => s.size.totalBytes <= maxBytes && s.container.name.toLowerCase() == 'mp4');
          final otherAudio = audioStreams
              .where((s) => s.size.totalBytes <= maxBytes && s.container.name.toLowerCase() != 'mp4');
          candidates.addAll(mp4Audio);
          candidates.addAll(otherAudio);

          // Muxed fallback (sorted smallest first) if all audioOnly fail or are blocked
          final muxedStreams = manifest.muxed
              .where((s) => s.size.totalBytes <= maxBytes)
              .toList()
            ..sort((a, b) => a.size.totalBytes.compareTo(b.size.totalBytes));
          candidates.addAll(muxedStreams);

          if (candidates.isEmpty) {
            if (audioStreams.any((s) => s.size.totalBytes > maxBytes)) {
              throw Exception(
                'حجم المقطع الصوتي يتجاوز الحد الأقصى المسموح (${(maxBytes / (1024 * 1024)).round()} MB).',
              );
            }
            continue;
          }

          for (final chosen in candidates) {
            final container = chosen.container.name.toLowerCase();
            final extName = container == 'mp4'
                ? (chosen is MuxedStreamInfo ? '.mp4' : '.m4a')
                : '.$container';
            final outFile = File('${outDir.path}${Platform.pathSeparator}audio$extName');
            if (outFile.existsSync()) outFile.deleteSync();

            final expected = chosen.size.totalBytes;
            bool ok = false;

            try {
              final sink = outFile.openWrite();
              int received = 0;
              try {
                await for (final chunk in yt.videos.streams.get(chosen)) {
                  sink.add(chunk);
                  received += chunk.length;
                  if (received > maxBytes) {
                    throw Exception(
                      'حجم المقطع يتجاوز الحد الأقصى (${(maxBytes / (1024 * 1024)).round()} MB).',
                    );
                  }
                  if (expected > 0) {
                    onProgress?.call((received / expected).clamp(0.02, 0.99));
                  }
                }
                await sink.flush();
              } finally {
                await sink.close();
              }
              ok = outFile.existsSync() && outFile.lengthSync() > 8192;
            } catch (streamErr) {
              if (streamErr.toString().contains('يتجاوز الحد الأقصى')) rethrow;
              // Resumable Range fallback (V-Downloader pattern)
              ok = await _downloadStreamViaHttpRange(
                streamUri: chosen.url,
                outFile: outFile,
                expectedBytes: expected,
                maxBytes: maxBytes,
                onProgress: onProgress,
              );
            }

            if (ok) {
              final actualSize = outFile.lengthSync();
              onProgress?.call(1.0);
              return PulledYoutubeAudio(
                openStream: () => outFile.openRead().map(Uint8List.fromList),
                totalBytes: actualSize,
                filename: _sanitizeFilename(videoTitle, extName),
                title: videoTitle,
                engineUsed: 'v-dl-local',
                cleanup: () async {
                  if (outDir.existsSync()) {
                    await outDir.delete(recursive: true);
                  }
                },
              );
            }
          }
        } catch (e) {
          final msg = e.toString();
          if (msg.contains('يتجاوز الحد الأقصى')) rethrow;
          lastErr = _sanitizeYtError(msg);
        }
      }

      throw Exception(lastErr);
    } finally {
      yt.close();
    }
  }

  static Future<PulledYoutubeAudio> _pullViaAndroidNativeYtDlp({
    required String normalizedUrl,
    required Directory outDir,
    required int maxBytes,
    void Function(double progress)? onProgress,
    void Function(String status)? onStatus,
  }) async {
    _androidYtChannel.setMethodCallHandler((call) async {
      if (call.method == 'onPullProgress' && call.arguments is Map) {
        final args = call.arguments as Map;
        final p = (args['progress'] as num?)?.toDouble();
        final st = args['status']?.toString() ?? '';
        if (p != null) onProgress?.call(p.clamp(0.01, 0.99));
        if (st.isNotEmpty) onStatus?.call(st);
      }
    });
    try {
      final maxMb = (maxBytes / (1024 * 1024)).floor().clamp(10, 5000);
      final raw = await _androidYtChannel.invokeMapMethod<dynamic, dynamic>(
        'pullAudio',
        {
          'url': normalizedUrl,
          'outDir': outDir.path,
          'maxMb': maxMb,
        },
      ).timeout(const Duration(minutes: 6));
      final filePath = (raw?['filePath'] ?? '').toString().trim();
      final title = (raw?['title'] ?? 'تلاوة من يوتيوب').toString().trim();
      final file = File(filePath);
      if (filePath.isEmpty || !file.existsSync() || file.lengthSync() <= 8192) {
        throw Exception('تعذر العثور على الملف الصوتي المسحوب محلياً.');
      }
      final size = file.lengthSync();
      if (size > maxBytes) {
        throw Exception(
          'حجم المقطع يتجاوز الحد الأقصى المسموح (${(maxBytes / (1024 * 1024)).round()} MB).',
        );
      }
      onProgress?.call(1.0);
      final dot = file.path.lastIndexOf('.');
      final ext = dot != -1 ? file.path.substring(dot) : '.m4a';
      return PulledYoutubeAudio(
        openStream: () => file.openRead().map(Uint8List.fromList),
        totalBytes: size,
        filename: _sanitizeFilename(title, ext),
        title: title.isNotEmpty ? title : 'تلاوة من يوتيوب',
        engineUsed: 'youtubedl-android',
        cleanup: () async {
          if (outDir.existsSync()) {
            await outDir.delete(recursive: true);
          }
        },
      );
    } finally {
      _androidYtChannel.setMethodCallHandler(null);
    }
  }

  static Future<PulledYoutubeAudio> pullAudio({
    required String url,
    int maxBytes = 120 * 1024 * 1024,
    void Function(double progress)? onProgress,
    void Function(String status)? onStatus,
  }) async {
    _cancelRequested = false;
    await cancelMetadata();
    final normalized = YoutubeUrlHelper.normalizeUrl(url);
    final guard = NaqaaSecurityShield.validateUserMediaUrl(normalized);
    if (!guard.ok) {
      throw Exception(guard.error);
    }

    final tempDir = await Directory.systemTemp.createTemp('naqaa_yt_');
    try {
      String ytDlpError = '';
      if (Platform.isAndroid) {
        try {
          return await _pullViaAndroidNativeYtDlp(
            normalizedUrl: guard.cleanUrl,
            outDir: tempDir,
            maxBytes: maxBytes,
            onProgress: onProgress,
            onStatus: onStatus,
          );
        } catch (e) {
          if (_cancelRequested || e.toString().toUpperCase().contains('CANCELED')) {
            throw Exception('تم إلغاء سحب المقطع.');
          }
          ytDlpError = _sanitizeYtError(e.toString());
        }
      }

      if (_isDesktop) {
        final runner = await _findOrProvisionYtDlp(onStatus: onStatus);
        if (_cancelRequested) throw Exception('تم إلغاء سحب المقطع.');
        if (runner != null) {
          try {
            return await _pullViaLocalYtDlp(
              runner: runner,
              normalizedUrl: guard.cleanUrl,
              outDir: tempDir,
              maxBytes: maxBytes,
              onProgress: onProgress,
              onStatus: onStatus,
            );
          } catch (e) {
            if (_cancelRequested || e.toString().toUpperCase().contains('CANCELED')) {
              throw Exception('تم إلغاء سحب المقطع.');
            }
            ytDlpError = _sanitizeYtError(e.toString());
          }
        }
      }

      if (_cancelRequested) throw Exception('تم إلغاء سحب المقطع.');

      if (!YoutubeUrlHelper.isYoutubeUrl(guard.cleanUrl)) {
        throw Exception(
          ytDlpError.isNotEmpty
              ? ytDlpError
              : 'سحب الروابط المتعددة محلياً متاح على أندرويد وسطح المكتب فقط.',
        );
      }

      try {
        return await _pullViaYoutubeExplode(
          normalizedUrl: guard.cleanUrl,
          outDir: tempDir,
          maxBytes: maxBytes,
          onProgress: onProgress,
          onStatus: onStatus,
        );
      } catch (explodeErr) {
        final safeMsg = _sanitizeYtError(explodeErr.toString());
        throw Exception(ytDlpError.isNotEmpty ? ytDlpError : safeMsg);
      }
    } catch (_) {
      if (tempDir.existsSync()) {
        try {
          await tempDir.delete(recursive: true);
        } catch (_) {}
      }
      rethrow;
    }
  }
}
