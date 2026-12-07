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
    final detail = body['detail']?.toString() ?? 'تعذر الاتصال بالخادم (${res.statusCode})';
    throw ApiException(res.statusCode, detail);
  }

  Future<({RemoteAppConfig config, List<AppAnnouncement> announcements})> fetchAppConfig({
    String appVersion = '1.0.0',
  }) async {
    final res = await _client.get(
      Uri.parse('$cleanBase/api/v1/app-config?app_version=$appVersion'),
      headers: _headers(jsonBody: false),
    );
    final data = await _handle(res);
    final anns = ((data['announcements'] as List?) ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(AppAnnouncement.fromJson)
        .toList();
    return (config: RemoteAppConfig.fromPayload(data), announcements: anns);
  }

  Future<({String token, UserProfile user})> login(String email, String password) async {
    final res = await _client.post(
      Uri.parse('$cleanBase/api/v1/auth/login'),
      headers: _headers(),
      body: jsonEncode({'email': email, 'password': password}),
    );
    final data = await _handle(res);
    return (
      token: data['access_token'].toString(),
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
    );
  }

  Future<({String token, UserProfile user})> register(
      String displayName, String email, String password) async {
    final res = await _client.post(
      Uri.parse('$cleanBase/api/v1/auth/register'),
      headers: _headers(),
      body: jsonEncode({'display_name': displayName, 'email': email, 'password': password}),
    );
    final data = await _handle(res);
    return (
      token: data['access_token'].toString(),
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
    );
  }

  Future<({String token, UserProfile user})> guestLogin({String displayName = 'زائر كريم'}) async {
    final res = await _client.post(
      Uri.parse('$cleanBase/api/v1/auth/guest'),
      headers: _headers(),
      body: jsonEncode({'display_name': displayName}),
    );
    final data = await _handle(res);
    return (
      token: data['access_token'].toString(),
      user: UserProfile.fromJson(data['user'] as Map<String, dynamic>),
    );
  }

  Future<({UserProfile user, int usedToday, int? dailyLimit})> getMe() async {
    final res = await _client.get(
      Uri.parse('$cleanBase/api/v1/auth/me'),
      headers: _headers(jsonBody: false),
    );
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
    final res = await _client.put(
      Uri.parse('$cleanBase/api/v1/users/me/settings'),
      headers: _headers(),
      body: jsonEncode({
        'quality': ?quality,
        'remove_fatiha': ?removeFatiha,
      }),
    );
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
  }) async {
    final req = http.MultipartRequest('POST', Uri.parse('$cleanBase/api/v1/jobs/upload'));
    if (token.isNotEmpty) req.headers['Authorization'] = 'Bearer $token';
    req.fields['mode'] = mode;
    req.fields['title'] = title;
    req.fields['remove_fatiha'] = removeFatiha.toString();
    req.fields['quality'] = quality;
    req.fields['sensitivity'] = sensitivity;
    req.files.add(http.MultipartFile.fromBytes('file', bytes, filename: filename));
    final streamed = await _client.send(req);
    final res = await http.Response.fromStream(streamed);
    final data = await _handle(res);
    return JobRecord.fromJson(data['job'] as Map<String, dynamic>);
  }

  Future<JobRecord> submitUrlJob({
    required String url,
    required String mode,
    String title = '',
    bool removeFatiha = true,
    String quality = 'medium',
    String sensitivity = 'normal',
  }) async {
    final res = await _client.post(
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
    );
    final data = await _handle(res);
    return JobRecord.fromJson(data['job'] as Map<String, dynamic>);
  }

  Future<List<JobRecord>> listJobs({String status = 'all'}) async {
    final res = await _client.get(
      Uri.parse('$cleanBase/api/v1/jobs?status=$status&limit=50'),
      headers: _headers(jsonBody: false),
    );
    final data = await _handle(res);
    return ((data['jobs'] as List?) ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(JobRecord.fromJson)
        .toList();
  }

  Future<JobRecord> getJob(String jobId) async {
    final res = await _client.get(
      Uri.parse('$cleanBase/api/v1/jobs/$jobId'),
      headers: _headers(jsonBody: false),
    );
    final data = await _handle(res);
    return JobRecord.fromJson(data['job'] as Map<String, dynamic>);
  }

  Future<void> cancelJob(String jobId) async {
    final res = await _client.post(
      Uri.parse('$cleanBase/api/v1/jobs/$jobId/cancel'),
      headers: _headers(),
    );
    await _handle(res);
  }

  Future<void> deleteJob(String jobId) async {
    final res = await _client.delete(
      Uri.parse('$cleanBase/api/v1/jobs/$jobId'),
      headers: _headers(jsonBody: false),
    );
    await _handle(res);
  }

  Future<int> sendFeedback(String jobId, String feedback) async {
    final res = await _client.post(
      Uri.parse('$cleanBase/api/v1/jobs/$jobId/feedback'),
      headers: _headers(),
      body: jsonEncode({'feedback': feedback}),
    );
    final data = await _handle(res);
    return (data['learned_samples'] as num?)?.toInt() ?? 0;
  }

  Future<UserAnalytics> getMyAnalytics() async {
    final res = await _client.get(
      Uri.parse('$cleanBase/api/v1/analytics/me'),
      headers: _headers(jsonBody: false),
    );
    final data = await _handle(res);
    return UserAnalytics.fromJson((data['analytics'] as Map<String, dynamic>?) ?? const {});
  }

  String resolveAudioUrl(OutputAudioFile file) {
    if (file.blobUrl.isNotEmpty) return file.blobUrl;
    return '$cleanBase${file.streamPath}';
  }
}
