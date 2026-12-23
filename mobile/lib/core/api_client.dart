import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:http/http.dart' as http;
import 'models.dart';
import 'security_shield.dart';

class ApiException implements Exception {
  final int statusCode;
  final String message;
  const ApiException(this.statusCode, this.message);

  @override
  String toString() => message;
}

class NaqaaApiClient {
  static const String envBaseUrl = String.fromEnvironment(
    'NAQAA_API_BASE',
    defaultValue: 'https://naqaa-tilawah.vercel.app',
  );
  static const Duration _bootstrapTimeout = Duration(seconds: 10);
  static const Duration _timeout = Duration(seconds: 30);
  static const Duration _uploadTimeout = Duration(seconds: 120);
  static const int _directUploadLimitBytes = 2 * 1024 * 1024; // Safe under Vercel's 4.5MB edge cap

  final String baseUrl;
  String token;
  final http.Client _client;

  NaqaaApiClient({
    String? baseUrl,
    this.token = '',
    http.Client? client,
  })  : baseUrl = NaqaaSecurityShield.resolveLockedOrigin(
          baseUrl ?? envBaseUrl,
          isWeb: kIsWeb,
          webOrigin: kIsWeb ? Uri.base.origin : '',
        ),
        _client = client ?? http.Client();

  String get cleanBase => baseUrl.replaceAll(RegExp(r'/+$'), '');

  Map<String, String> _headers({bool jsonBody = true}) {
    final h = <String, String>{
      'X-Client-Platform': kIsWeb ? 'web' : 'app',
      'X-Client-Timestamp': '${DateTime.now().millisecondsSinceEpoch ~/ 1000}',
      'X-Client-Nonce': NaqaaSecurityShield.generateNonce(),
    };
    if (jsonBody) h['Content-Type'] = 'application/json';
    if (token.isNotEmpty) h['Authorization'] = 'Bearer $token';
    return h;
  }

  Future<Map<String, dynamic>> _handle(http.Response res) async {
    Map<String, dynamic> body = {};
    try {
      final decoded = jsonDecode(utf8.decode(res.bodyBytes));
      if (decoded is Map<String, dynamic>) body = decoded;
    } catch (_) {}
    if (res.statusCode >= 200 && res.statusCode < 300) return body;
    String? customFallback;
    if (res.statusCode == 413) {
      customFallback = 'حجم الملف يتجاوز حد النقل المسموح.';
    } else if (res.statusCode == 502 || res.statusCode == 504) {
      customFallback = 'الخدمة مشغولة حالياً أو انتهت مهلة الاستجابة.';
    }
    final detail = body['detail']?.toString() ?? '';
    throw ApiException(
      res.statusCode,
      NaqaaSecurityShield.redactServerDetail(
        detail,
        res.statusCode,
        customFallback: customFallback,
      ),
    );
  }

  static ApiException _wrapTransportError(Object err) {
    if (err is ApiException) return err;
    if (err is TimeoutException) {
      return const ApiException(504, 'انتهت مهلة الاتصال؛ يرجى التحقق من الشبكة والمحاولة مجدداً.');
    }
    return ApiException(503, NaqaaSecurityShield.redactError(err));
  }

  Future<({RemoteAppConfig config, List<AppAnnouncement> announcements})> fetchAppConfig({
    String appVersion = '1.0.0',
  }) async {
    final res = await _client
        .get(
          Uri.parse('$cleanBase/api/v1/app-config?app_version=$appVersion'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_bootstrapTimeout);
    final data = await _handle(res);
    final anns = ((data['announcements'] as List?) ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(AppAnnouncement.fromJson)
        .toList();
    return (config: RemoteAppConfig.fromPayload(data), announcements: anns);
  }

  Future<({String token, UserProfile user, String deviceSecret})> authenticateDevice({
    required String deviceId,
    String deviceSecret = '',
    String displayName = 'قارئ',
  }) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/auth/device'),
          headers: _headers(),
          body: jsonEncode({
            'device_id': deviceId,
            'device_secret': deviceSecret,
            'display_name': displayName,
          }),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return (
      token: data['access_token'].toString(),
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
      deviceSecret: (data['device_secret'] ?? '').toString(),
    );
  }

  Future<({UserProfile user, String message})> redeemLicenseKey(String key) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/billing/redeem-license'),
          headers: _headers(),
          body: jsonEncode({'license_key': key.trim()}),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return (
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
      message: (data['message'] ?? 'تم التفعيل بنجاح').toString(),
    );
  }

  Future<Map<String, dynamic>> getBillingStatus() async {
    final res = await _client
        .get(
          Uri.parse('$cleanBase/api/v1/billing/status'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_timeout);
    return _handle(res);
  }

  Future<({UserProfile user, String message})> deactivateLicenseSeat(String key) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/billing/deactivate-seat'),
          headers: _headers(),
          body: jsonEncode({'license_key': key.trim()}),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return (
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
      message: (data['message'] ?? 'تم تحرير المقعد بنجاح').toString(),
    );
  }

  Future<({bool restored, UserProfile user, String message})> restorePurchases({
    String licenseKey = '',
  }) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/billing/restore-purchases'),
          headers: _headers(),
          body: jsonEncode({'license_key': licenseKey.trim()}),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return (
      restored: data['restored'] == true || data['ok'] == true,
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
      message: (data['message'] ?? '').toString(),
    );
  }

  Future<({UserProfile user, String message})> verifyIapPurchase({
    required String platform,
    required String productId,
    String purchaseToken = '',
    String receiptData = '',
    String transactionId = '',
    bool? isSubscription,
  }) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/billing/verify-iap'),
          headers: _headers(),
          body: jsonEncode({
            'platform': platform,
            'product_id': productId,
            'purchase_token': purchaseToken,
            'receipt_data': receiptData,
            'transaction_id': transactionId,
            'is_subscription': ?isSubscription,
          }),
        )
        .timeout(const Duration(seconds: 25));
    final data = await _handle(res);
    return (
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
      message: (data['message'] ?? 'تم تفعيل نقاء برو بنجاح ✓').toString(),
    );
  }

  Future<({UserProfile user, int usedToday, int? dailyLimit})> getMe() async {
    final res = await _client
        .get(
          Uri.parse('$cleanBase/api/v1/auth/me'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_bootstrapTimeout);
    final data = await _handle(res);
    final q = (data['quota'] as Map<String, dynamic>?) ?? const {};
    return (
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
      usedToday: (q['used_today'] as num?)?.toInt() ?? 0,
      dailyLimit: (q['daily_limit'] as num?)?.toInt(),
    );
  }

  Future<UserProfile> updateSettings({
    String? quality,
    String? outputFormat,
    bool? removeFatiha,
    double? silenceGap,
  }) async {
    final res = await _client
        .put(
          Uri.parse('$cleanBase/api/v1/users/me/settings'),
          headers: _headers(),
          body: jsonEncode({
            'quality': ?quality,
            'output_format': ?outputFormat,
            'remove_fatiha': ?removeFatiha,
            'silence_gap': ?silenceGap,
          }),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return UserProfile.fromJson(data['user'] as Map<String, dynamic>);
  }

  Future<void> abortChunkedUpload(String uploadId) async {
    if (uploadId.isEmpty) return;
    try {
      await _client
          .delete(
            Uri.parse('$cleanBase/api/v1/jobs/upload/$uploadId'),
            headers: _headers(jsonBody: false),
          )
          .timeout(const Duration(seconds: 8));
    } catch (_) {
      // Best-effort cleanup; server hygiene sweep also removes stale uploads.
    }
  }

  Future<JobRecord> uploadAudio({
    required Uint8List bytes,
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
  }) async {
    if (bytes.length > _directUploadLimitBytes) {
      return uploadAudioChunked(
        byteStream: Stream.value(bytes),
        totalBytes: bytes.length,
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
        onProgress: onProgress,
      );
    }

    try {
      final req = http.MultipartRequest('POST', Uri.parse('$cleanBase/api/v1/jobs/upload'));
      req.headers.addAll(_headers(jsonBody: false));
      req.fields['mode'] = mode;
      req.fields['title'] = title;
      req.fields['source_type'] = sourceType;
      req.fields['source_url'] = sourceUrl;
      req.fields['remove_fatiha'] = removeFatiha.toString();
      req.fields['quality'] = quality;
      req.fields['output_format'] = outputFormat;
      req.fields['sensitivity'] = sensitivity;
      req.fields['silence_gap'] = silenceGap.toStringAsFixed(2);
      req.fields['custom_merged'] = customMerged.toString();
      if (trimRanges.isNotEmpty) {
        req.fields['trim_ranges'] = jsonEncode(trimRanges.map((r) => r.toJson()).toList());
      }
      req.files.add(http.MultipartFile.fromBytes('file', bytes, filename: filename));
      final streamed = await _client.send(req).timeout(_uploadTimeout);
      final res = await http.Response.fromStream(streamed).timeout(_uploadTimeout);
      if (res.statusCode == 413) {
        return await uploadAudioChunked(
          byteStream: Stream.value(bytes),
          totalBytes: bytes.length,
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
          onProgress: onProgress,
        );
      }
      onProgress?.call(1.0);
      final data = await _handle(res);
      return JobRecord.fromJson(data['job'] as Map<String, dynamic>);
    } catch (e) {
      throw _wrapTransportError(e);
    }
  }

  Future<JobRecord> uploadAudioChunked({
    required Stream<Uint8List> byteStream,
    required int totalBytes,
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
    const int chunkSize = _directUploadLimitBytes;
    final totalChunks = ((totalBytes + chunkSize - 1) ~/ chunkSize).clamp(1, 500);
    String uploadId = '';
    bool completed = false;

    try {
      if (isCancelled?.call() == true) {
        throw Exception('تم إلغاء الرفع.');
      }
      final initRes = await _client
          .post(
            Uri.parse('$cleanBase/api/v1/jobs/upload/init'),
            headers: _headers(),
            body: jsonEncode({
              'filename': filename,
              'total_bytes': totalBytes,
              'total_chunks': totalChunks,
              'mode': mode,
              'title': title,
              'source_type': sourceType,
              'source_url': sourceUrl,
              'remove_fatiha': removeFatiha,
              'quality': quality,
              'output_format': outputFormat,
              'sensitivity': sensitivity,
              'silence_gap': silenceGap,
              'custom_merged': customMerged,
              if (trimRanges.isNotEmpty)
                'trim_ranges': trimRanges.map((r) => r.toJson()).toList(),
            }),
          )
          .timeout(_timeout);
      final initData = await _handle(initRes);
      uploadId = initData['upload_id'].toString();
      final serverHint = (initData['chunk_size'] as num?)?.toInt() ?? chunkSize;
      final effectiveChunkSize =
          serverHint >= chunkSize ? serverHint : chunkSize;

      final buffer = BytesBuilder(copy: false);
      int chunkIndex = 0;

      Future<void> flushChunk(Uint8List slice) async {
        Object? lastErr;
        for (int attempt = 1; attempt <= 3; attempt++) {
          if (isCancelled?.call() == true) {
            throw Exception('تم إلغاء الرفع.');
          }
          try {
            final req = http.MultipartRequest(
              'POST',
              Uri.parse('$cleanBase/api/v1/jobs/upload/$uploadId/chunk?index=$chunkIndex'),
            );
            req.headers.addAll(_headers(jsonBody: false));
            req.files.add(http.MultipartFile.fromBytes('file', slice, filename: 'part_$chunkIndex.bin'));
            final streamed = await _client.send(req).timeout(_uploadTimeout);
            final resp = await http.Response.fromStream(streamed).timeout(_uploadTimeout);
            await _handle(resp);
            chunkIndex += 1;
            final frac = (chunkIndex / totalChunks).clamp(0.0, 0.96);
            onProgress?.call(frac);
            onChunkProgress?.call(chunkIndex, totalChunks, frac);
            return;
          } catch (e) {
            lastErr = e;
            // Do not retry non-transient 4xx authorization/validation errors
            if (e is ApiException && e.statusCode >= 400 && e.statusCode < 500 && e.statusCode != 408 && e.statusCode != 429) {
              rethrow;
            }
            if (attempt < 3) {
              await Future<void>.delayed(Duration(milliseconds: 700 * attempt));
            }
          }
        }
        throw lastErr ?? Exception('تعذر رفع أحد أجزاء الملف الصوتي.');
      }

      await for (final block in byteStream) {
        if (isCancelled?.call() == true) {
          throw Exception('تم إلغاء الرفع.');
        }
        buffer.add(block);
        while (buffer.length >= effectiveChunkSize) {
          final full = buffer.takeBytes();
          final slice = Uint8List.sublistView(full, 0, effectiveChunkSize);
          await flushChunk(slice);
          if (full.length > effectiveChunkSize) {
            buffer.add(Uint8List.sublistView(full, effectiveChunkSize));
          }
        }
      }
      if (buffer.length > 0) {
        await flushChunk(buffer.takeBytes());
      }

      if (isCancelled?.call() == true) {
        throw Exception('تم إلغاء الرفع.');
      }
      final compRes = await _client
          .post(
            Uri.parse('$cleanBase/api/v1/jobs/upload/$uploadId/complete'),
            headers: _headers(),
          )
          .timeout(_uploadTimeout);
      final compData = await _handle(compRes);
      completed = true;
      onProgress?.call(1.0);
      return JobRecord.fromJson(compData['job'] as Map<String, dynamic>);
    } catch (e) {
      if (uploadId.isNotEmpty && !completed) {
        unawaited(abortChunkedUpload(uploadId));
      }
      throw _wrapTransportError(e);
    }
  }

  Future<JobRecord> submitUrlJob({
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
    try {
      final res = await _client
          .post(
            Uri.parse('$cleanBase/api/v1/jobs/url'),
            headers: _headers(),
            body: jsonEncode({
              'url': url,
              'mode': mode,
              'title': title,
              'remove_fatiha': removeFatiha,
              'quality': quality,
              'output_format': outputFormat,
              'sensitivity': sensitivity,
              'silence_gap': silenceGap,
              'custom_merged': customMerged,
              if (trimRanges.isNotEmpty)
                'trim_ranges': trimRanges.map((r) => r.toJson()).toList(),
            }),
          )
          .timeout(_timeout);
      final data = await _handle(res);
      return JobRecord.fromJson(data['job'] as Map<String, dynamic>);
    } catch (e) {
      throw _wrapTransportError(e);
    }
  }

  Future<List<JobRecord>> listJobs({String status = 'all'}) async {
    final res = await _client
        .get(
          Uri.parse('$cleanBase/api/v1/jobs?status=$status&limit=50'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return ((data['jobs'] as List?) ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(JobRecord.fromJson)
        .toList();
  }

  Future<JobRecord> getJob(String jobId) async {
    final res = await _client
        .get(
          Uri.parse('$cleanBase/api/v1/jobs/$jobId'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return JobRecord.fromJson(data['job'] as Map<String, dynamic>);
  }

  Future<void> cancelJob(String jobId) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/jobs/$jobId/cancel'),
          headers: _headers(),
        )
        .timeout(_timeout);
    await _handle(res);
  }

  Future<void> deleteJob(String jobId) async {
    final res = await _client
        .delete(
          Uri.parse('$cleanBase/api/v1/jobs/$jobId'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_timeout);
    await _handle(res);
  }

  Future<String> deleteMyData() async {
    try {
      final res = await _client
          .delete(
            Uri.parse('$cleanBase/api/v1/users/me/data'),
            headers: _headers(jsonBody: false),
          )
          .timeout(_timeout);
      final data = await _handle(res);
      return (data['message'] ?? 'تم مسح سجلاتك المؤقتة بنجاح ✓').toString();
    } catch (e) {
      throw _wrapTransportError(e);
    }
  }

  Future<int> sendFeedback(String jobId, String feedback) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/jobs/$jobId/feedback'),
          headers: _headers(),
          body: jsonEncode({'feedback': feedback}),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return (data['learned_samples'] as num?)?.toInt() ?? 0;
  }

  Future<UserAnalytics> getMyAnalytics() async {
    final res = await _client
        .get(
          Uri.parse('$cleanBase/api/v1/analytics/me'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return UserAnalytics.fromJson((data['analytics'] as Map<String, dynamic>?) ?? const {});
  }

  String resolveAudioUrl(OutputAudioFile file) {
    if (file.blobUrl.isNotEmpty) return file.blobUrl;
    return '$cleanBase${file.streamPath}';
  }

  String resolveDownloadUrl(OutputAudioFile file) {
    if (file.blobUrl.isNotEmpty) {
      final sep = file.blobUrl.contains('?') ? '&' : '?';
      return '${file.blobUrl}${sep}download=1';
    }
    final sep = file.streamPath.contains('?') ? '&' : '?';
    return '$cleanBase${file.streamPath}${sep}download=true';
  }
}
