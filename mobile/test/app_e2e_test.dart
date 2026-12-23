import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:naqaa_tilawah/core/api_client.dart';
import 'package:naqaa_tilawah/core/app_state.dart';
import 'package:naqaa_tilawah/core/models.dart';
import 'package:naqaa_tilawah/core/secure_store.dart';
import 'package:naqaa_tilawah/main.dart';
import 'package:naqaa_tilawah/screens/analysis_screen.dart';
import 'package:naqaa_tilawah/screens/player_screen.dart';
import 'package:naqaa_tilawah/screens/results_screen.dart';
import 'package:shared_preferences/shared_preferences.dart';

http.Response _jsonRes(Object body, [int status = 200]) {
  return http.Response.bytes(
    utf8.encode(jsonEncode(body)),
    status,
    headers: const {'content-type': 'application/json; charset=utf-8'},
  );
}

void main() {
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
  });

  test('Full NaqaaAppState & NaqaaApiClient lifecycle: auth, direct + chunked upload, license & billing refresh',
      () async {
    SharedPreferences.setMockInitialValues({
      'naqaa_onboarded_v1': true,
      'naqaa_server_v1': 'http://insecure-stale.example.com',
    });

    final uploadedChunks = <int>[];
    String role = 'device';
    bool deleteShouldFail = false;

    final client = MockClient((req) async {
      final path = req.url.path;
      if (path == '/api/v1/app-config') {
        return _jsonRes({
            'config': {
              'latest_app_version': '1.7.0',
              'maintenance_mode': false,
              'monetization_enabled': true,
              'license_keys_enabled': true,
              'google_play_enabled': false,
              'apple_iap_enabled': false,
              'payments_frozen': false,
              'max_upload_mb': 120,
            },
            'announcements': [
              {
                'id': 'ann_e2e',
                'title': 'تحديث E2E',
                'body': 'اختبار تكامل التطبيق يعمل بنجاح',
                'level': 'feature',
                'created_at': 1700000000,
              }
            ],
          });
      }

      if (path == '/api/v1/auth/device') {
        return _jsonRes({
            'access_token': 'jwt_e2e_token',
            'device_secret': 'dev_sec_e2e',
            'user': {
              'user_id': 'u_e2e_1',
              'display_name': 'قارئ',
              'role': role,
              'is_pro': role == 'vip',
              'settings': {'quality': 'medium', 'remove_fatiha': true, 'silence_gap': 0.8},
            },
          });
      }

      if (path == '/api/v1/jobs' && req.method == 'GET') {
        return _jsonRes({
            'jobs': [
              {
                'job_id': 'job_srv_1',
                'title': 'تلاوة الفجر',
                'mode': 'merged',
                'source_type': 'file',
                'status': 'completed',
                'progress': 100,
                'stage': 'completed',
                'stage_msg': 'مكتملة',
                'duration_sec': 120,
                'rakahs_detected': 2,
                'surahs': ['الفاتحة', 'الإخلاص'],
                'purity_score': 96,
                'analysis': {
                  'snr_db': 28.4,
                  'original_sec': 120,
                  'kept_sec': 96,
                  'removed_sec': 24,
                  'notes': ['تمت تنقية الصوت بنجاح'],
                },
                'output_files': [
                  {
                    'filename': 'fajr_merged.mp3',
                    'size_bytes': 240000,
                    'duration_sec': 96,
                    'blob_url': '',
                    'stream_path': '/api/v1/files/job_srv_1/fajr_merged.mp3',
                  }
                ],
                'created_at': 1700000100,
              }
            ]
          });
      }

      if (path == '/api/v1/analytics/me') {
        return _jsonRes({
            'analytics': {
              'total_jobs': 1,
              'completed_jobs': 1,
              'total_rakahs': 2,
              'avg_purity': 96,
              'total_audio_sec': 120,
            }
          });
      }

      if (path == '/api/v1/jobs/upload') {
        return _jsonRes({
            'job': {
              'job_id': 'job_direct_1',
              'title': 'رفع مباشر',
              'mode': 'clean',
              'source_type': 'file',
              'status': 'completed',
              'progress': 100,
              'stage': 'completed',
              'stage_msg': 'مكتملة',
              'purity_score': 94,
              'output_files': [],
              'created_at': 1700000200,
            }
          });
      }

      if (path == '/api/v1/jobs/upload/init') {
        return _jsonRes({'upload_id': 'up_e2e_1', 'chunk_size': 2 * 1024 * 1024});
      }

      if (path == '/api/v1/jobs/upload/up_e2e_1/chunk') {
        final idx = int.parse(req.url.queryParameters['index'] ?? '-1');
        uploadedChunks.add(idx);
        return _jsonRes({'ok': true, 'index': idx});
      }

      if (path == '/api/v1/jobs/upload/up_e2e_1/complete') {
        return _jsonRes({
            'job': {
              'job_id': 'job_chunked_1',
              'title': 'رفع مجزأ',
              'mode': 'merged',
              'source_type': 'youtube_local',
              'status': 'completed',
              'progress': 100,
              'stage': 'completed',
              'stage_msg': 'مكتملة',
              'purity_score': 98,
              'output_files': [],
              'created_at': 1700000300,
            }
          });
      }

      if (path == '/api/v1/billing/redeem-license') {
        role = 'vip';
        return _jsonRes({
            'message': 'تم تفعيل باقة نقاء برو بنجاح.',
            'user': {
              'user_id': 'u_e2e_1',
              'display_name': 'قارئ',
              'role': 'vip',
              'is_pro': true,
              'vip_source': 'license_key',
              'vip_plan': 'yearly',
            },
          });
      }

      if (path == '/api/v1/billing/status') {
        return _jsonRes({
            'is_pro': role == 'vip',
            'days_remaining': role == 'vip' ? 365 : null,
            'licenses': role == 'vip'
                ? [
                    {
                      'key_code': 'NQ-PRO-TEST-2026',
                      'plan_name': 'yearly',
                      'redeemed_count': 1,
                      'max_devices': 3,
                    }
                  ]
                : [],
          });
      }

      if (path.startsWith('/api/v1/jobs/') && req.method == 'DELETE') {
        if (deleteShouldFail) {
          return _jsonRes({'detail': 'فشل حذف الاختبار'}, 500);
        }
        return _jsonRes({'ok': true});
      }

      return _jsonRes({'detail': 'Not found: $path'}, 404);
    });

    final vault = NaqaaSecureStore(useMemoryOnly: true);
    final api = NaqaaApiClient(client: client);
    final state = NaqaaAppState(
      apiClient: api,
      secureStore: vault,
      disableAudioPlugin: true,
    );

    await state.init(skipRemoteFetch: false);
    // Non-blocking startup renders Home immediately before remote sync completes
    expect(state.booting, isFalse);
    await state.syncRemoteAndSession();

    // 1. Stale insecure SharedPreferences server URL was ignored; defaults safely to HTTPS production
    expect(state.api.baseUrl, startsWith('https://'));
    expect(state.api.token, 'jwt_e2e_token');
    expect(await vault.read('naqaa_device_secret_v1'), 'dev_sec_e2e');
    expect(state.announcements.first.title, 'تحديث E2E');
    expect(state.jobs.length, 1);

    // 2. Direct upload (<2MB)
    final directJob = await state.startUploadJob(
      bytes: Uint8List(4096),
      filename: 'small.wav',
      mode: 'clean',
      title: 'رفع مباشر',
    );
    expect(directJob.jobId, 'job_direct_1');

    // 3. Chunked upload (>2MB -> 2 chunks: index 0 and 1)
    final bigSize = 2 * 1024 * 1024 + 50000;
    final bigBytes = Uint8List(bigSize);
    final chunkedJob = await state.startUploadJob(
      byteStream: Stream.fromIterable([
        bigBytes.sublist(0, 1024 * 1024),
        bigBytes.sublist(1024 * 1024),
      ]),
      totalBytes: bigSize,
      filename: 'big_yt.m4a',
      mode: 'merged',
      title: 'رفع مجزأ',
      sourceType: 'youtube_local',
    );
    expect(uploadedChunks, [0, 1]);
    expect(chunkedJob.jobId, 'job_chunked_1');

    // 4. License redemption refreshes boundLicenses and vipDaysRemaining immediately
    final msg = await state.redeemLicenseKey('NQ-PRO-TEST-2026');
    expect(msg, contains('نقاء برو'));
    expect(state.user?.isPro, isTrue);
    expect(state.vipDaysRemaining, 365);
    expect(state.boundLicenses.length, 1);

    // 5. History delete error path surfaces ApiException cleanly
    deleteShouldFail = true;
    expect(() => state.deleteJob('job_srv_1'), throwsA(isA<ApiException>()));
  });

  testWidgets('App screens flow: Home -> Library -> History -> Settings, Results, Analysis & Player A-B',
      (tester) async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final vault = NaqaaSecureStore(useMemoryOnly: true);
    final state = NaqaaAppState(secureStore: vault, disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);

    const sampleFile = OutputAudioFile(
      filename: 'recitation_01.mp3',
      sizeBytes: 512000,
      durationSec: 95,
      blobUrl: '',
      streamPath: '/api/v1/files/job_ui_1/recitation_01.mp3',
    );
    const sampleJob = JobRecord(
      jobId: 'job_ui_1',
      title: 'صلاة التراويح',
      mode: 'merged',
      sourceType: 'youtube_local',
      status: 'completed',
      progress: 100,
      stage: 'completed',
      stageMsg: 'تمت المعالجة',
      durationSec: 120,
      rakahsDetected: 2,
      surahs: ['الفاتحة', 'الرحمن'],
      purityScore: 95,
      analysis: AnalysisReport(
        snrDb: 31.2,
        originalSec: 120,
        keptSec: 95,
        removedSec: 25,
        notes: ['تمت تنقية الضوضاء بنجاح'],
        segments: [
          RakahSegment(
            rakah: 1,
            surah: 'الرحمن',
            surahStartSec: 10,
            surahEndSec: 55,
          ),
        ],
      ),
      outputFiles: [sampleFile],
      feedback: '',
      errorMsg: '',
      createdAt: 1700000000,
    );
    state.jobs = [sampleJob];
    state.user = const UserProfile(userId: 'u_ui_1', displayName: 'قارئ', role: 'vip');

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    // Navigate across bottom nav destinations
    for (final dest in ['مكتبتي', 'السجل', 'الإعدادات', 'الرئيسية']) {
      await tester.tap(find.text(dest).last);
      await tester.pumpAndSettle();
    }

    // Open ResultsScreen directly
    await tester.pumpWidget(
      MaterialApp(
        home: Directionality(
          textDirection: TextDirection.rtl,
          child: ResultsScreen(
            state: state,
            job: sampleJob,
            onPlayFile: (_) {},
            onOpenAnalysis: () {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('نتائج المعالجة'), findsOneWidget);
    expect(find.text('تمت المعالجة بنجاح!'), findsOneWidget);
    expect(find.text('درجة النقاء الصوتي 95%'), findsOneWidget);
    expect(find.text('+31.2 dB'), findsOneWidget);
    expect(find.text('الرحمن'), findsWidgets);

    // Open AnalysisScreen
    await tester.pumpWidget(
      MaterialApp(
        home: Directionality(
          textDirection: TextDirection.rtl,
          child: AnalysisScreen(state: state, selectedJob: sampleJob),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('التحليل والإحصائيات'), findsOneWidget);

    // Open PlayerScreen + set A-B loop points + add Hifz bookmark
    state.playJobFile(sampleJob, sampleFile);
    await tester.pumpWidget(
      MaterialApp(
        home: Directionality(
          textDirection: TextDirection.rtl,
          child: PlayerScreen(
            state: state,
            job: sampleJob,
            file: sampleFile,
            onOpenAnalysis: () {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    state.setLoopPointA(const Duration(seconds: 12));
    state.setLoopPointB(const Duration(seconds: 28));
    await state.addBookmark(sampleJob, sampleFile, label: 'موضع حفظ اختباري');
    await tester.pumpAndSettle();
    expect(state.bookmarksForJob('job_ui_1').length, 1);

    // Output format selection persists in localSettings and client error sanitizer hides internal sockets
    await state.updateUserSettings(outputFormat: 'opus');
    expect(state.effectiveSettings.outputFormat, 'opus');
    final cleanErr = NaqaaAppState.sanitizeUiError(
      Exception('SocketException: Connection refused (OS Error: Connection refused, address = 10.0.0.5, port = 5432)'),
    );
    expect(cleanErr.contains('SocketException'), isFalse);
    expect(cleanErr.contains('10.0.0.5'), isFalse);
  });
}
