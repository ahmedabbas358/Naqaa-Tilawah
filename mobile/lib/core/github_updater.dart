import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'security_shield.dart';

class GithubReleaseAsset {
  final String name;
  final String downloadUrl;
  final int sizeBytes;

  const GithubReleaseAsset({
    required this.name,
    required this.downloadUrl,
    required this.sizeBytes,
  });
}

class GithubReleaseInfo {
  final String tagName;
  final String version;
  final String notes;
  final String htmlUrl;
  final List<GithubReleaseAsset> assets;

  const GithubReleaseInfo({
    required this.tagName,
    required this.version,
    required this.notes,
    required this.htmlUrl,
    required this.assets,
  });
}

/// Pure internal GitHub Release updater:
/// Queries GitHub Releases API inside the app, matches the device ABI/OS package,
/// streams download with byte verification, and launches in-place upgrade over
/// the existing installation (matching deterministic signing certificate).
class GithubInAppUpdater {
  static const MethodChannel _updaterChannel = MethodChannel('com.naqaatilawah/app_updater');

  static bool get supportsInAppDownload =>
      !kIsWeb && (Platform.isAndroid || Platform.isWindows || Platform.isLinux);

  static Future<GithubReleaseInfo> fetchLatestRelease(String repo) async {
    final cleanRepo = repo.trim().isNotEmpty ? repo.trim() : 'ahmedabbas358/Naqaa-Tilawah';
    final uri = Uri.parse('https://api.github.com/repos/$cleanRepo/releases/latest');
    final client = http.Client();
    try {
      final res = await client.get(
        uri,
        headers: const {'Accept': 'application/vnd.github+json'},
      ).timeout(const Duration(seconds: 15));
      if (res.statusCode < 200 || res.statusCode >= 300) {
        throw Exception('تعذر التحقق من التحديثات حالياً.');
      }
      final body = jsonDecode(utf8.decode(res.bodyBytes));
      if (body is! Map<String, dynamic>) {
        throw Exception('بيانات الإصدار غير مكتملة.');
      }
      final tag = (body['tag_name'] ?? '').toString().trim();
      final ver = tag.replaceFirst(RegExp(r'^v', caseSensitive: false), '');
      final notes = (body['body'] ?? '').toString().trim();
      final htmlUrl = (body['html_url'] ?? '').toString().trim();
      final rawAssets = (body['assets'] as List?) ?? const [];
      final assets = rawAssets
          .whereType<Map<String, dynamic>>()
          .map((a) => GithubReleaseAsset(
                name: (a['name'] ?? '').toString(),
                downloadUrl: (a['browser_download_url'] ?? '').toString(),
                sizeBytes: (a['size'] as num?)?.toInt() ?? 0,
              ))
          .where((a) => a.downloadUrl.startsWith('https://'))
          .toList();
      return GithubReleaseInfo(
        tagName: tag,
        version: ver,
        notes: notes,
        htmlUrl: htmlUrl,
        assets: assets,
      );
    } catch (e) {
      throw Exception(NaqaaSecurityShield.redactError(e));
    } finally {
      client.close();
    }
  }

  static int compareSemver(String a, String b) {
    List<int> parse(String s) => s
        .split('.')
        .take(3)
        .map((p) => int.tryParse(p.replaceAll(RegExp(r'[^0-9]'), '')) ?? 0)
        .toList();
    final pa = parse(a);
    final pb = parse(b);
    while (pa.length < 3) {
      pa.add(0);
    }
    while (pb.length < 3) {
      pb.add(0);
    }
    for (int i = 0; i < 3; i++) {
      if (pa[i] != pb[i]) return pa[i].compareTo(pb[i]);
    }
    return 0;
  }

  static Future<GithubReleaseAsset?> selectBestAssetForDevice(
    GithubReleaseInfo info,
  ) async {
    if (kIsWeb || info.assets.isEmpty) return null;
    if (Platform.isAndroid) {
      String abi = '';
      try {
        abi = (await _updaterChannel.invokeMethod<String>('getDeviceAbi'))?.trim() ?? '';
      } catch (_) {}
      if (abi.isNotEmpty) {
        for (final a in info.assets) {
          if (a.name.toLowerCase().contains(abi.toLowerCase()) &&
              a.name.toLowerCase().endsWith('.apk')) {
            return a;
          }
        }
      }
      for (final a in info.assets) {
        if (a.name.toLowerCase().contains('universal') &&
            a.name.toLowerCase().endsWith('.apk')) {
          return a;
        }
      }
      for (final a in info.assets) {
        if (a.name.toLowerCase().endsWith('.apk')) return a;
      }
    } else if (Platform.isWindows) {
      for (final a in info.assets) {
        if (a.name.toLowerCase().endsWith('windows-x64.zip')) return a;
      }
    } else if (Platform.isLinux) {
      for (final a in info.assets) {
        if (a.name.toLowerCase().endsWith('linux-x64.tar.gz')) return a;
      }
    }
    return null;
  }

  static Future<String> downloadReleaseAsset(
    GithubReleaseAsset asset, {
    required void Function(double progress, int received, int total) onProgress,
  }) async {
    if (kIsWeb) {
      throw UnsupportedError('التنزيل الداخلي متاح عبر تطبيق الجهاز فقط.');
    }
    final dir = await _resolveUpdatesDir();
    await dir.create(recursive: true);

    // Purge previous installer packages cleanly before saving new one
    for (final entity in dir.listSync()) {
      if (entity is File) {
        try {
          await entity.delete();
        } catch (_) {}
      }
    }

    final safeName = asset.name.replaceAll(RegExp(r'[^a-zA-Z0-9._-]'), '_');
    final target = File('${dir.path}${Platform.pathSeparator}$safeName');
    final client = http.Client();
    try {
      final req = http.Request('GET', Uri.parse(asset.downloadUrl));
      final res = await client.send(req).timeout(const Duration(seconds: 45));
      if (res.statusCode < 200 || res.statusCode >= 300) {
        throw Exception('تعذر تنزيل حزمة التحديث حالياً.');
      }
      final total = res.contentLength ?? asset.sizeBytes;
      final sink = target.openWrite();
      int received = 0;
      try {
        await for (final chunk in res.stream) {
          sink.add(chunk);
          received += chunk.length;
          if (total > 0) {
            onProgress((received / total).clamp(0.01, 0.99), received, total);
          }
        }
        await sink.flush();
      } finally {
        await sink.close();
      }
      if (!target.existsSync() || target.lengthSync() < 512 * 1024) {
        if (target.existsSync()) await target.delete();
        throw Exception('حزمة التحديث غير مكتملة؛ حاول مجدداً.');
      }
      if (safeName.toLowerCase().endsWith('.apk') || safeName.toLowerCase().endsWith('.zip')) {
        final raf = await target.open();
        final magic = await raf.read(2);
        await raf.close();
        if (magic.length < 2 || magic[0] != 0x50 || magic[1] != 0x4B) {
          await target.delete();
          throw Exception('ملف التحديث تالف أو غير صالح.');
        }
      }
      onProgress(1.0, received, total > 0 ? total : received);
      return target.path;
    } catch (e) {
      throw Exception(NaqaaSecurityShield.redactError(e));
    } finally {
      client.close();
    }
  }

  /// Triggers native Android in-place Package Installer or desktop explorer launch.
  /// Returns: `'started'` | `'needs_permission'` | `'opened_desktop'`.
  static Future<String> launchDownloadedPackage(String filePath) async {
    if (Platform.isAndroid) {
      final res = await _updaterChannel.invokeMethod<String>(
        'installApk',
        {'filePath': filePath},
      );
      return res ?? 'started';
    }
    if (Platform.isWindows) {
      final folder = File(filePath).parent.path;
      await Process.start('explorer.exe', ['/select,', filePath]);
      return folder;
    }
    return filePath;
  }

  static Future<Directory> _resolveUpdatesDir() async {
    final sep = Platform.pathSeparator;
    if (Platform.isAndroid) {
      // Maps cleanly inside Android FileProvider <cache-path name="apk_cache" path="." />
      return Directory('${Directory.systemTemp.path}${sep}naqaa_updates');
    }
    final base = Platform.environment['LOCALAPPDATA'] ??
        Platform.environment['HOME'] ??
        Directory.systemTemp.path;
    return Directory('$base${sep}NaqaaTilawah${sep}updates');
  }
}
