import 'dart:io';
import 'package:http/http.dart' as http;

class OfflineAudioCache {
  static bool get isSupported => true;

  static Directory _rootDir() {
    final sep = Platform.pathSeparator;
    try {
      if (Platform.isWindows) {
        final local = Platform.environment['LOCALAPPDATA'];
        if (local != null && local.trim().isNotEmpty) {
          return Directory('$local${sep}NaqaaTilawah${sep}offline_cache');
        }
      } else if (Platform.isLinux || Platform.isMacOS) {
        final home = Platform.environment['HOME'];
        if (home != null && home.trim().isNotEmpty) {
          return Directory('$home$sep.local${sep}share${sep}naqaa_tilawah${sep}offline_cache');
        }
      } else if (Platform.isAndroid) {
        final filesSibling = Directory('${Directory.systemTemp.parent.path}${sep}files${sep}naqaa_offline');
        if (filesSibling.parent.existsSync()) {
          return filesSibling;
        }
      } else if (Platform.isIOS) {
        final docsSibling = Directory('${Directory.systemTemp.parent.path}${sep}Documents${sep}naqaa_offline');
        if (docsSibling.parent.existsSync()) {
          return docsSibling;
        }
      }
    } catch (_) {}
    return Directory('${Directory.systemTemp.path}${sep}naqaa_offline_cache');
  }

  static String _safeSegment(String raw, {String fallback = 'item'}) {
    var cleaned = raw
        .replaceAll('..', '_')
        .replaceAll(RegExp(r'[\\/:*?"<>|\x00-\x1F]+'), '_')
        .trim();
    cleaned = cleaned.replaceAll(RegExp(r'^\.+|\.+$'), '');
    if (cleaned.isEmpty || cleaned == '.' || cleaned == '..') {
      return fallback;
    }
    return cleaned.length > 100 ? cleaned.substring(0, 100) : cleaned;
  }

  static File _targetFile(String jobId, String filename) {
    final sep = Platform.pathSeparator;
    final rootPath = _rootDir().absolute.path;
    final cleanJob = _safeSegment(jobId, fallback: 'job');
    final cleanName = _safeSegment(
      filename.isEmpty ? 'tilawah.mp3' : filename,
      fallback: 'tilawah.mp3',
    );
    final candidate = File('$rootPath$sep$cleanJob$sep$cleanName');
    final normRoot = rootPath.endsWith(sep) ? rootPath : '$rootPath$sep';
    if (!candidate.absolute.path.startsWith(normRoot)) {
      throw StateError('Invalid cache path outside offline root');
    }
    return candidate;
  }

  static Future<String?> findExistingLocalPath(String jobId, String filename) async {
    try {
      final f = _targetFile(jobId, filename);
      if (f.existsSync() && f.lengthSync() > 4096) {
        return f.path;
      }
    } catch (_) {}
    return null;
  }

  static Future<Set<String>> listCachedJobIds() async {
    final ids = <String>{};
    try {
      final root = _rootDir();
      if (!root.existsSync()) return ids;
      for (final entity in root.listSync()) {
        if (entity is Directory) {
          final files = entity
              .listSync()
              .whereType<File>()
              .where((f) => !f.path.endsWith('.part') && f.lengthSync() > 4096);
          if (files.isNotEmpty) {
            final name = entity.path.split(Platform.pathSeparator).last;
            if (name.isNotEmpty) ids.add(name);
          }
        }
      }
    } catch (_) {}
    return ids;
  }

  static Future<String> downloadFile({
    required String url,
    required String jobId,
    required String filename,
    void Function(double fraction)? onProgress,
  }) async {
    final file = _targetFile(jobId, filename);
    await file.parent.create(recursive: true);
    if (await file.exists() && await file.length() > 4096) {
      onProgress?.call(1.0);
      return file.path;
    }

    final part = File('${file.path}.part');
    final client = http.Client();
    try {
      final req = http.Request('GET', Uri.parse(url));
      final streamed = await client.send(req).timeout(const Duration(seconds: 60));
      if (streamed.statusCode < 200 || streamed.statusCode >= 300) {
        throw Exception('فشل تنزيل الملف (${streamed.statusCode})');
      }
      final expected = streamed.contentLength ?? 0;
      int received = 0;
      final sink = part.openWrite();
      try {
        await for (final chunk in streamed.stream) {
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
      if (!await part.exists() || await part.length() <= 4096) {
        if (await part.exists()) await part.delete();
        throw Exception('تعذر حفظ الملف أوفلاين.');
      }
      if (await file.exists()) await file.delete();
      await part.rename(file.path);
      onProgress?.call(1.0);
      return file.path;
    } finally {
      client.close();
    }
  }

  static Future<void> removeJob(String jobId) async {
    try {
      final sep = Platform.pathSeparator;
      final rootPath = _rootDir().absolute.path;
      final cleanJob = _safeSegment(jobId, fallback: '');
      if (cleanJob.isEmpty) return;
      final dir = Directory('$rootPath$sep$cleanJob');
      final normRoot = rootPath.endsWith(sep) ? rootPath : '$rootPath$sep';
      if (!dir.absolute.path.startsWith(normRoot)) return;
      if (await dir.exists()) {
        await dir.delete(recursive: true);
      }
    } catch (_) {}
  }

  static Future<void> clearAll() async {
    try {
      final root = _rootDir();
      if (await root.exists()) {
        await root.delete(recursive: true);
      }
    } catch (_) {}
  }
}
