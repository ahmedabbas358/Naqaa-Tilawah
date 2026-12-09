import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:http/http.dart' as http;
import 'package:youtube_explode_dart/youtube_explode_dart.dart';
import 'youtube_local_puller_types.dart';

class _YtDlpRunner {
  final String executable;
  final List<String> prefixArgs;
  const _YtDlpRunner(this.executable, [this.prefixArgs = const []]);
}

class YoutubeLocalPuller {
  static bool get supportsLocalPull => true;
  static bool get supportsGenericMediaLocalPull => _isDesktop;

  static final RegExp _dlPctRe = RegExp(r'\[download\]\s+(\d+(?:\.\d+)?)%');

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
          final tok = res.stdout.toString().trim().split(RegExp(r'\s+')).first.toLowerCase();
          if (RegExp(r'^[0-9a-f]{64}$').hasMatch(tok)) return tok;
        }
      }
    } catch (_) {}
    return null;
  }

  static Future<String?> _fetchExpectedYtDlpSha256(http.Client client, String assetName) async {
    try {
      final res = await client
          .get(Uri.parse('https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS'))
          .timeout(const Duration(seconds: 15));
      if (res.statusCode < 200 || res.statusCode >= 300) return null;
      for (final line in res.body.split(RegExp(r'[\r\n]+'))) {
        final parts = line.trim().split(RegExp(r'\s+'));
        if (parts.length >= 2 && parts.last == assetName && RegExp(r'^[0-9a-fA-F]{64}$').hasMatch(parts.first)) {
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

    // Check PATH (`where` on Windows, `which` on Linux/macOS)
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

    // Check Python module `python -m yt_dlp` / `python3 -m yt_dlp`
    for (final py in Platform.isWindows ? ['python', 'py'] : ['python3', 'python']) {
      try {
        final res = await Process.run(py, ['-m', 'yt_dlp', '--version'])
            .timeout(const Duration(seconds: 5));
        if (res.exitCode == 0) {
          return _YtDlpRunner(py, ['-m', 'yt_dlp']);
        }
      } catch (_) {}
    }

    // Auto-bootstrap standalone official yt-dlp binary on Windows/Linux desktop
    if (!Platform.isWindows && !Platform.isLinux) {
      return null;
    }
    try {
      onStatus?.call('جاري تجهيز أداة yt-dlp محلياً مع التحقق من التوقيع الرقمي SHA-256...');
      await toolsDir.create(recursive: true);
      final assetName = Platform.isWindows ? 'yt-dlp.exe' : 'yt-dlp_linux';
      final dlUrl = 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/$assetName';
      final client = http.Client();
      try {
        final expectedHash = await _fetchExpectedYtDlpSha256(client, assetName);
        if (expectedHash == null) {
          return null;
        }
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
    final low = raw.toLowerCase();
    if (low.contains('sign in') || low.contains('not a bot') || low.contains('cookies')) {
      return 'طلب يوتيوب تحققاً مؤقتاً؛ حاول رابطاً آخر أو ارفع الملف مباشرة من جهازك.';
    }
    if (low.contains('private') || low.contains('unavailable') || low.contains('removed')) {
      return 'هذا المقطع خاص أو غير متاح على يوتيوب حالياً.';
    }
    if (low.contains('403') || low.contains('forbidden')) {
      return 'رفض خادم يوتيوب المسار الحالي بعد تجربة عدة عملاء بديلين؛ حاول لاحقاً أو ارفع الملف.';
    }
    if (low.contains('timeout') || low.contains('timed out') || low.contains('socket')) {
      return 'انتهت مهلة الاتصال بيوتيوب؛ تحقق من شبكة الإنترنت وحاول مجدداً.';
    }
    if (low.contains('يتجاوز الحد الأقصى')) {
      return raw.replaceFirst('Exception: ', '');
    }
    return 'تعذر سحب المقطع من يوتيوب محلياً. جرّب رابطاً آخر أو رفع الملف مباشرة.';
  }

  static Future<PulledYoutubeAudio> _pullViaLocalYtDlp({
    required _YtDlpRunner runner,
    required String url,
    required Directory outDir,
    required int maxBytes,
    void Function(double progress)? onProgress,
    void Function(String status)? onStatus,
  }) async {
    final sep = Platform.pathSeparator;
    final outTmpl = '${outDir.path}${sep}audio.%(ext)s';

    // Dynamic YouTube client chains inspired by V-Downloader (avoiding bare web PO-Token failures)
    final strategies = <List<String>>[
      ['--extractor-args', 'youtube:player_client=default,-web'],
      ['--extractor-args', 'youtube:player_client=tv_samsung,visionos,tv_downgraded,web_embedded,ios_producer,-web'],
      ['--extractor-args', 'youtube:player_client=tv,web_embedded,android_sdkless,default,-web'],
      ['--extractor-args', 'youtube:player_client=visionos,tv_downgraded,mweb,android_vr,-web', '--force-ipv4'],
    ];

    String lastErr = 'تعذر سحب المقطع عبر yt-dlp.';

    for (var sIdx = 0; sIdx < strategies.length; sIdx++) {
      // Purge partial files before retrying strategy
      for (final entity in outDir.listSync()) {
        if (entity is File) {
          try {
            entity.deleteSync();
          } catch (_) {}
        }
      }

      onStatus?.call(
        sIdx == 0
            ? 'جاري سحب الصوت محلياً عبر yt-dlp من جهازك...'
            : 'تبديل عميل يوتيوب تلقائياً (محاولة ${sIdx + 1}/${strategies.length})...',
      );

      final trimmedUrl = url.trim();
      if (!trimmedUrl.startsWith('https://') && !trimmedUrl.startsWith('http://')) {
        throw Exception('رابط يوتيوب غير صالح.');
      }

      final args = <String>[
        ...runner.prefixArgs,
        '--ignore-config',
        '--no-playlist',
        '--no-warnings',
        '--newline',
        '--progress',
        '--no-part',
        '--no-simulate',
        '--socket-timeout',
        '25',
        '--retries',
        '3',
        '--fragment-retries',
        '3',
        '--max-filesize',
        '${(maxBytes / (1024 * 1024)).floor()}M',
        '-f',
        'ba[ext=m4a]/ba[ext=webm]/ba/b',
        ...strategies[sIdx],
        '--print',
        'after_move:NAQAA_TITLE:%(title)s',
        '--print',
        'after_move:NAQAA_FILE:%(filepath)s',
        '-o',
        outTmpl,
        '--',
        trimmedUrl,
      ];

      final proc = await Process.start(runner.executable, args);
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

      final code = await proc.exitCode.timeout(
        const Duration(minutes: 6),
        onTimeout: () {
          proc.kill();
          return -1;
        },
      );
      await outSub.cancel();
      await errSub.cancel();

      File? targetFile;
      if (parsedFile.isNotEmpty) {
        final f = File(parsedFile);
        if (f.existsSync() && f.lengthSync() > 8192) {
          targetFile = f;
        }
      }
      targetFile ??= outDir
          .listSync()
          .whereType<File>()
          .where((f) => !f.path.endsWith('.part') && f.lengthSync() > 8192)
          .fold<File?>(
            null,
            (best, f) =>
                (best == null || f.lengthSync() > best.lengthSync()) ? f : best,
          );

      if (code == 0 && targetFile != null) {
        final size = targetFile.lengthSync();
        if (size > maxBytes) {
          throw Exception(
            'حجم مقطع يوتيوب يتجاوز الحد الأقصى (${(maxBytes / (1024 * 1024)).round()} MB).',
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

      if (errBuf.isNotEmpty) {
        lastErr = _sanitizeYtError(errBuf.toString());
      }
    }

    throw Exception(lastErr);
  }

  static Future<PulledYoutubeAudio> _pullViaYoutubeExplode({
    required String url,
    required Directory outDir,
    required int maxBytes,
    void Function(double progress)? onProgress,
    void Function(String status)? onStatus,
  }) async {
    onStatus?.call('جاري سحب الصوت محلياً من جهازك مباشرة...');
    final rawId = YoutubeUrlHelper.extractVideoId(url);
    final videoId = rawId != null ? VideoId(rawId) : VideoId.fromString(url);

    final yt = YoutubeExplode();
    try {
      String videoTitle = 'تلاوة من يوتيوب';
      try {
        final video =
            await yt.videos.get(videoId).timeout(const Duration(seconds: 20));
        if (video.title.trim().isNotEmpty) {
          videoTitle = video.title.trim();
        }
      } catch (_) {}

      const clientRotation = <YoutubeApiClient>[
        YoutubeApiClient.androidVr,
        YoutubeApiClient.tv,
        YoutubeApiClient.androidSdkless,
        YoutubeApiClient.safari,
        YoutubeApiClient.mweb,
        YoutubeApiClient.mediaConnect,
      ];

      String lastErr = 'تعذر الوصول إلى المسار الصوتي لهذا المقطع على يوتيوب.';

      for (var cIdx = 0; cIdx < clientRotation.length; cIdx++) {
        final clientProfile = clientRotation[cIdx];
        if (cIdx > 0) {
          onStatus?.call(
            'تبديل عميل يوتيوب المحلي (${cIdx + 1}/${clientRotation.length})...',
          );
        }

        // Purge any partial file from previous client attempt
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

          final audioStreams = manifest.audioOnly.toList();
          if (audioStreams.isEmpty) continue;

          audioStreams.sort((a, b) => b.bitrate.bitsPerSecond.compareTo(a.bitrate.bitsPerSecond));
          AudioOnlyStreamInfo? chosen;
          for (final s in audioStreams) {
            if (s.size.totalBytes <= maxBytes && s.container.name.toLowerCase() == 'mp4') {
              chosen = s;
              break;
            }
          }
          chosen ??= audioStreams.firstWhere(
            (s) => s.size.totalBytes <= maxBytes,
            orElse: () => audioStreams.last,
          );

          if (chosen.size.totalBytes > maxBytes) {
            throw Exception(
              'حجم المقطع الصوتي يتجاوز الحد الأقصى المسموح (${(maxBytes / (1024 * 1024)).round()} MB).',
            );
          }

          final extName = chosen.container.name.toLowerCase() == 'mp4'
              ? '.m4a'
              : '.${chosen.container.name.toLowerCase()}';
          final outFile = File('${outDir.path}${Platform.pathSeparator}audio$extName');
          final sink = outFile.openWrite();
          int received = 0;
          final expected = chosen.size.totalBytes;

          try {
            await for (final chunk in yt.videos.streams.get(chosen)) {
              sink.add(chunk);
              received += chunk.length;
              if (expected > 0) {
                onProgress?.call((received / expected).clamp(0.02, 0.99));
              }
            }
            await sink.flush();
          } finally {
            await sink.close();
          }

          final actualSize = outFile.existsSync() ? outFile.lengthSync() : 0;
          if (actualSize <= 8192) {
            if (outFile.existsSync()) outFile.deleteSync();
            continue;
          }

          onProgress?.call(1.0);
          return PulledYoutubeAudio(
            openStream: () => outFile.openRead().map(Uint8List.fromList),
            totalBytes: actualSize,
            filename: _sanitizeFilename(videoTitle, extName),
            title: videoTitle,
            engineUsed: 'youtube_explode_dart',
            cleanup: () async {
              if (outDir.existsSync()) {
                await outDir.delete(recursive: true);
              }
            },
          );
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

  static Future<PulledYoutubeAudio> pullAudio({
    required String url,
    int maxBytes = 120 * 1024 * 1024,
    void Function(double progress)? onProgress,
    void Function(String status)? onStatus,
  }) async {
    final tempDir = await Directory.systemTemp.createTemp('naqaa_yt_');
    try {
      String ytDlpError = '';
      if (_isDesktop) {
        final runner = await _findOrProvisionYtDlp(onStatus: onStatus);
        if (runner != null) {
          try {
            return await _pullViaLocalYtDlp(
              runner: runner,
              url: url,
              outDir: tempDir,
              maxBytes: maxBytes,
              onProgress: onProgress,
              onStatus: onStatus,
            );
          } catch (e) {
            ytDlpError = _sanitizeYtError(e.toString());
          }
        }
      }

      if (!YoutubeUrlHelper.isYoutubeUrl(url)) {
        throw Exception(
          ytDlpError.isNotEmpty
              ? ytDlpError
              : 'سحب الروابط المتعددة محلياً متاح عبر yt-dlp على سطح المكتب فقط.',
        );
      }

      try {
        return await _pullViaYoutubeExplode(
          url: url,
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
