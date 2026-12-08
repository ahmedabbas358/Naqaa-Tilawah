import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';
import 'package:http/http.dart' as http;
import 'models.dart';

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
    defaultValue: 'http://127.0.0.1:8000',
  );
  static const Duration _timeout = Duration(seconds: 30);
  static const Duration _uploadTimeout = Duration(seconds: 120);
  static const int _directUploadLimitBytes = 2 * 1024 * 1024; // Safe under Vercel's 4.5MB edge cap

  String baseUrl;
  String token;
  final http.Client _client;

  NaqaaApiClient({
    String? baseUrl,
    this.token = '',
    http.Client? client,
  })  : baseUrl = baseUrl ?? envBaseUrl,
        _client = client ?? http.Client();

  String get cleanBase => baseUrl.replaceAll(RegExp(r'/+$'), '');

  Map<String, String> _headers({bool jsonBody = true}) {
    final h = <String, String>{};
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
    String fallback = 'تعذر الاتصال بالخادم (${res.statusCode})';
    if (res.statusCode == 413) {
      fallback = 'حجم الطلب يتجاوز حد النقل؛ يرجى المحاولة عبر الرفع المجزأ.';
    } else if (res.statusCode == 502 || res.statusCode == 504) {
      fallback = 'الخادم مشغول حالياً أو انتهت مهلة الاستجابة (${res.statusCode}).';
    }
    final detail = body['detail']?.toString() ?? fallback;
    throw ApiException(res.statusCode, detail);
  }

  Future<({RemoteAppConfig config, List<AppAnnouncement> announcements})> fetchAppConfig({
    String appVersion = '1.0.0',
  }) async {
    final res = await _client
        .get(
          Uri.parse('$cleanBase/api/v1/app-config?app_version=$appVersion'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    final anns = ((data['announcements'] as List?) ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(AppAnnouncement.fromJson)
        .toList();
    return (config: RemoteAppConfig.fromPayload(data), announcements: anns);
  }

  Future<String> sendEmailCode({
    required String email,
    String purpose = 'register',
    String displayName = '',
  }) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/auth/email/send-code'),
          headers: _headers(),
          body: jsonEncode({
            'email': email,
            'purpose': purpose,
            'display_name': displayName,
          }),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return (data['message'] ?? 'تم إرسال رمز التحقق إلى بريدك الإلكتروني.').toString();
  }

  Future<UserProfile> verifyCurrentEmail(String code) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/auth/email/verify'),
          headers: _headers(),
          body: jsonEncode({'verification_code': code}),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return UserProfile.fromJson(data['user'] as Map<String, dynamic>);
  }

  Future<({String token, UserProfile user})> login(String email, String password) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/auth/login'),
          headers: _headers(),
          body: jsonEncode({'email': email, 'password': password}),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return (
      token: data['access_token'].toString(),
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
    );
  }

  Future<({String token, UserProfile user})> register(
    String displayName,
    String email,
    String password, {
    String verificationCode = '',
  }) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/auth/register'),
          headers: _headers(),
          body: jsonEncode({
            'display_name': displayName,
            'email': email,
            'password': password,
            'verification_code': verificationCode,
          }),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return (
      token: data['access_token'].toString(),
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
    );
  }

  Future<({String token, UserProfile user})> guestLogin({String displayName = 'زائر كريم'}) async {
    final res = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/auth/guest'),
          headers: _headers(),
          body: jsonEncode({'display_name': displayName}),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return (
      token: data['access_token'].toString(),
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
    );
  }

  Future<({UserProfile user, int usedToday, int? dailyLimit})> getMe() async {
    final res = await _client
        .get(
          Uri.parse('$cleanBase/api/v1/auth/me'),
          headers: _headers(jsonBody: false),
        )
        .timeout(_timeout);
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
    bool? removeFatiha,
  }) async {
    final res = await _client
        .put(
          Uri.parse('$cleanBase/api/v1/users/me/settings'),
          headers: _headers(),
          body: jsonEncode({
            'quality': ?quality,
            'remove_fatiha': ?removeFatiha,
          }),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return UserProfile.fromJson(data['user'] as Map<String, dynamic>);
  }

  Future<JobRecord> uploadAudio({
    required Uint8List bytes,
    required String filename,
    required String mode,
    String title = '',
    bool removeFatiha = true,
    String quality = 'medium',
    String sensitivity = 'normal',
    void Function(double fraction)? onProgress,
  }) async {
    if (bytes.length > _directUploadLimitBytes) {
      return uploadAudioChunked(
        byteStream: Stream.value(bytes),
        totalBytes: bytes.length,
        filename: filename,
        mode: mode,
        title: title,
        removeFatiha: removeFatiha,
        quality: quality,
        sensitivity: sensitivity,
        onProgress: onProgress,
      );
    }

    final req = http.MultipartRequest('POST', Uri.parse('$cleanBase/api/v1/jobs/upload'));
    if (token.isNotEmpty) req.headers['Authorization'] = 'Bearer $token';
    req.fields['mode'] = mode;
    req.fields['title'] = title;
    req.fields['remove_fatiha'] = removeFatiha.toString();
    req.fields['quality'] = quality;
    req.fields['sensitivity'] = sensitivity;
    req.files.add(http.MultipartFile.fromBytes('file', bytes, filename: filename));
    final streamed = await _client.send(req).timeout(_uploadTimeout);
    final res = await http.Response.fromStream(streamed).timeout(_uploadTimeout);
    if (res.statusCode == 413) {
      return uploadAudioChunked(
        byteStream: Stream.value(bytes),
        totalBytes: bytes.length,
        filename: filename,
        mode: mode,
        title: title,
        removeFatiha: removeFatiha,
        quality: quality,
        sensitivity: sensitivity,
        onProgress: onProgress,
      );
    }
    onProgress?.call(1.0);
    final data = await _handle(res);
    return JobRecord.fromJson(data['job'] as Map<String, dynamic>);
  }

  Future<JobRecord> uploadAudioChunked({
    required Stream<Uint8List> byteStream,
    required int totalBytes,
    required String filename,
    required String mode,
    String title = '',
    bool removeFatiha = true,
    String quality = 'medium',
    String sensitivity = 'normal',
    void Function(double fraction)? onProgress,
  }) async {
    const int chunkSize = _directUploadLimitBytes;
    final totalChunks = ((totalBytes + chunkSize - 1) ~/ chunkSize).clamp(1, 500);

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
            'remove_fatiha': removeFatiha,
            'quality': quality,
            'sensitivity': sensitivity,
          }),
        )
        .timeout(_timeout);
    final initData = await _handle(initRes);
    final uploadId = initData['upload_id'].toString();
    final serverChunkSize = (initData['chunk_size'] as num?)?.toInt() ?? chunkSize;

    final buffer = BytesBuilder(copy: false);
    int chunkIndex = 0;

    Future<void> flushChunk(Uint8List slice) async {
      final req = http.MultipartRequest(
        'POST',
        Uri.parse('$cleanBase/api/v1/jobs/upload/$uploadId/chunk?index=$chunkIndex'),
      );
      if (token.isNotEmpty) req.headers['Authorization'] = 'Bearer $token';
      req.files.add(http.MultipartFile.fromBytes('file', slice, filename: 'part_$chunkIndex.bin'));
      final streamed = await _client.send(req).timeout(_uploadTimeout);
      final resp = await http.Response.fromStream(streamed).timeout(_uploadTimeout);
      await _handle(resp);
      chunkIndex += 1;
      onProgress?.call((chunkIndex / totalChunks).clamp(0.0, 0.96));
    }

    await for (final block in byteStream) {
      buffer.add(block);
      while (buffer.length >= serverChunkSize) {
        final full = buffer.takeBytes();
        final slice = Uint8List.sublistView(full, 0, serverChunkSize);
        await flushChunk(slice);
        if (full.length > serverChunkSize) {
          buffer.add(Uint8List.sublistView(full, serverChunkSize));
        }
      }
    }
    if (buffer.length > 0) {
      await flushChunk(buffer.takeBytes());
    }

    final compRes = await _client
        .post(
          Uri.parse('$cleanBase/api/v1/jobs/upload/$uploadId/complete'),
          headers: _headers(),
        )
        .timeout(_uploadTimeout);
    final compData = await _handle(compRes);
    onProgress?.call(1.0);
    return JobRecord.fromJson(compData['job'] as Map<String, dynamic>);
  }

  Future<JobRecord> submitUrlJob({
    required String url,
    required String mode,
    String title = '',
    bool removeFatiha = true,
    String quality = 'medium',
    String sensitivity = 'normal',
  }) async {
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
            'sensitivity': sensitivity,
          }),
        )
        .timeout(_timeout);
    final data = await _handle(res);
    return JobRecord.fromJson(data['job'] as Map<String, dynamic>);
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
    return '$cleanBase${file.streamPath}?download=true';
  }
}
