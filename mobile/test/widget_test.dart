import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:naqaa_tilawah/core/app_state.dart';
import 'package:naqaa_tilawah/core/models.dart';
import 'package:naqaa_tilawah/core/youtube_local_puller_types.dart';
import 'package:naqaa_tilawah/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  testWidgets('Onboarding opens Home directly without login and Maintenance Gate locks app',
      (tester) async {
    SharedPreferences.setMockInitialValues({});
    final state = NaqaaAppState();
    await state.init(skipRemoteFetch: true);

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    expect(find.text('نقاء التلاوة'), findsOneWidget);
    expect(find.text('تخطي'), findsOneWidget);

    await tester.tap(find.text('تخطي'));
    await tester.pumpAndSettle();

    // Opens directly into Home without any login/account screen
    expect(find.text('ابدأ المعالجة الآن'), findsOneWidget);
    expect(find.text('تسجيل الدخول'), findsNothing);

    state.updateRemoteConfig(
      const RemoteAppConfig(
        maintenanceMode: true,
        maintenanceMsg: 'تحديث جاري الآن',
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('نقاء التلاوة في صيانة مجدولة'), findsOneWidget);
    expect(find.text('تحديث جاري الآن'), findsOneWidget);
  });

  testWidgets('Accountless user navigates tabs, toggles language/theme, and sees banned device gate',
      (tester) async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState();
    await state.init(skipRemoteFetch: true);

    state.user = const UserProfile(
      userId: 'u_test',
      displayName: 'قارئ',
      role: 'vip',
    );
    state.announcements = const [
      AppAnnouncement(
        id: 'a1',
        title: 'ميزة',
        body: 'تم تفعيل المشغّل المطور',
        level: 'feature',
        createdAt: 0,
      ),
    ];

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    expect(find.textContaining('مرحباً بك، قارئ'), findsOneWidget);
    expect(find.textContaining('تم تفعيل المشغّل المطور'), findsOneWidget);
    expect(find.text('ابدأ المعالجة الآن'), findsOneWidget);

    state.jobs = const [
      JobRecord(
        jobId: 'job_hero_1',
        title: 'صلاة الفجر',
        mode: 'merged',
        sourceType: 'youtube_local',
        status: 'completed',
        progress: 100,
        stage: 'completed',
        stageMsg: 'تمت المعالجة',
        durationSec: 60,
        rakahsDetected: 2,
        surahs: ['الضحى', 'الشرح'],
        purityScore: 97,
        analysis: AnalysisReport(keptSec: 50, removedSec: 10),
        outputFiles: [
          OutputAudioFile(
            filename: 'fajr.mp3',
            sizeBytes: 102400,
            durationSec: 50,
            blobUrl: '',
            streamPath: '/api/v1/files/job_hero_1/fajr.mp3',
          ),
        ],
        feedback: '',
        errorMsg: '',
        createdAt: 0,
      ),
    ];
    state.updateRemoteConfig(
      const RemoteAppConfig(
        latestAppVersion: '1.4.0',
        forceUpdateUrl: 'https://github.com/ahmedabbas358/Naqaa-Tilawah/releases/latest',
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('v1.4.0'), findsOneWidget);

    // Navigate to Process screen and check presets, local-first YouTube tab & 4 modes
    await tester.tap(find.text('ابدأ المعالجة الآن'));
    await tester.pumpAndSettle();
    expect(find.text('مصحف مرتل متصل'), findsOneWidget);
    expect(find.text('قيام وتراويح'), findsOneWidget);
    await tester.tap(find.text('قيام وتراويح'));
    await tester.pumpAndSettle();
    expect(find.text('ملف من الجهاز'), findsOneWidget);
    expect(find.text('رابط مباشر'), findsOneWidget);
    expect(find.text('يوتيوب'), findsOneWidget);

    await tester.tap(find.text('يوتيوب'));
    await tester.pumpAndSettle();
    expect(find.textContaining('يُسحب المقطع محلياً عبر yt-dlp'), findsOneWidget);

    expect(find.text('تلاوة مدمجة'), findsWidgets);
    expect(find.text('تلاوات منفصلة'), findsOneWidget);
    expect(find.text('كل ركعة كاملة'), findsWidgets);
    expect(find.text('تنظيف الصوت فقط'), findsWidgets);

    await tester.pageBack();
    await tester.pumpAndSettle();

    // Open Result -> Verify before/after summary + offline save + open Player A-B Hifz loop
    await tester.ensureVisible(find.text('صلاة الفجر').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('صلاة الفجر').first);
    await tester.pumpAndSettle();
    expect(find.text('تمت المعالجة بنجاح!'), findsOneWidget);
    expect(find.text('حفظ للاستماع بدون إنترنت'), findsOneWidget);

    await tester.ensureVisible(find.text('استماع الآن'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('استماع الآن'));
    await tester.pumpAndSettle();
    expect(find.text('وضع الحفظ والمراجعة (تكرار مقطع محدد A-B)'), findsOneWidget);
    expect(find.text('تحديد أ'), findsOneWidget);
    expect(find.text('تحديد ب'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.pageBack();
    await tester.pumpAndSettle();

    // Switch to Library & Settings tabs, verify offline filter, sort menu & cache tile
    await tester.tap(find.text('مكتبتي'));
    await tester.pumpAndSettle();
    expect(find.text('مكتبتي'), findsWidgets);
    expect(find.text('بدون نت'), findsOneWidget);
    expect(find.text('ترتيب'), findsOneWidget);

    await tester.tap(find.text('الإعدادات'));
    await tester.pumpAndSettle();
    expect(find.text('وصول مباشر بلا حساب'), findsOneWidget);
    expect(find.text('التلاوات المحفوظة بدون إنترنت'), findsOneWidget);
    expect(find.text('تسجيل الخروج'), findsNothing);
    expect(find.text('الوضع الليلي الزمردي'), findsOneWidget);

    await tester.ensureVisible(find.text('حول التطبيق'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('حول التطبيق'));
    await tester.pumpAndSettle();
    expect(find.text('تجربة عصرية لخدمة كتاب الله'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('الوضع الليلي الزمردي'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('الوضع الليلي الزمردي'));
    await tester.pumpAndSettle();
    expect(state.isDark, isFalse);

    // Language switch to EN switches navigation bar labels & LTR directionality cleanly
    await tester.ensureVisible(find.text('EN'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('EN'));
    await tester.pumpAndSettle();
    expect(find.text('Home'), findsOneWidget);
    expect(find.text('Library'), findsOneWidget);
    expect(find.text('Settings'), findsWidgets);

    // Mandatory Remote Update Gate locks screen when updateRequired is true
    state.updateRemoteConfig(
      const RemoteAppConfig(
        minAppVersion: '2.0.0',
        latestAppVersion: '2.0.0',
        updateRequired: true,
        releaseNotes: 'تحسينات كبيرة في النقاء الصوتي',
        forceUpdateUrl: 'https://github.com/ahmedabbas358/Naqaa-Tilawah/releases/latest',
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('يتوفر تحديث ضروري للتطبيق'), findsOneWidget);
    expect(find.text('تنزيل التحديث الآن'), findsOneWidget);

    // Admin bans device -> App immediately switches to Suspended Gate without Sign Out
    state.user = const UserProfile(
      userId: 'u_test',
      displayName: 'قارئ',
      isBanned: true,
      banReason: 'مخالفة السياسة',
    );
    state.updateRemoteConfig(const RemoteAppConfig());
    await tester.pumpAndSettle();
    expect(find.text('تم إيقاف الوصول لهذا الجهاز'), findsOneWidget);
    expect(find.textContaining('مخالفة السياسة'), findsOneWidget);
  });

  testWidgets('Wide tablet/desktop viewport renders responsive NavigationRail with brand title',
      (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState();
    await state.init(skipRemoteFetch: true);

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    expect(find.byType(NavigationRail), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
    expect(find.text('Naqaa Studio'), findsOneWidget);
  });

  test('YoutubeUrlHelper accurately identifies URLs and extracts video IDs', () {
    expect(YoutubeUrlHelper.isYoutubeUrl('https://www.youtube.com/watch?v=dQw4w9WgXcQ'), isTrue);
    expect(YoutubeUrlHelper.isYoutubeUrl('https://youtu.be/dQw4w9WgXcQ?si=123'), isTrue);
    expect(YoutubeUrlHelper.isYoutubeUrl('https://youtube.com/shorts/abcdefghijk'), isTrue);
    expect(YoutubeUrlHelper.isYoutubeUrl('https://archive.org/download/tilawah.mp3'), isFalse);

    expect(
      YoutubeUrlHelper.extractVideoId('https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42'),
      'dQw4w9WgXcQ',
    );
    expect(YoutubeUrlHelper.extractVideoId('https://youtu.be/dQw4w9WgXcQ'), 'dQw4w9WgXcQ');
    expect(
      YoutubeUrlHelper.extractVideoId('https://www.youtube.com/live/abcdefghijk?feature=share'),
      'abcdefghijk',
    );
  });

  testWidgets('Settings Pro VIP tile opens paywall sheet when monetization is enabled',
      (tester) async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState();
    await state.init(skipRemoteFetch: true);
    state.updateRemoteConfig(
      const RemoteAppConfig(
        monetizationEnabled: true,
        freeDailyQuota: 5,
        proPriceMonthlyLabel: '3.99 \$ / شهر',
        proPriceYearlyLabel: '29 \$ / سنة',
        proPriceLifetimeLabel: '59 \$ مدى الحياة',
      ),
    );

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    await tester.tap(find.text('الإعدادات'));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('باقة نقاء برو VIP · التراخيص'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('باقة نقاء برو VIP · التراخيص'));
    await tester.pumpAndSettle();

    expect(find.text('نقاء برو · VIP Studio'), findsOneWidget);
    expect(find.text('تفعيل مفتاح الترخيص'), findsOneWidget);
    expect(find.text('29 \$ / سنة'), findsOneWidget);
  });

  test('saveJobOffline enforces freeOfflineLimit for non-Pro users when monetization is enabled', () async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState();
    await state.init(skipRemoteFetch: true);
    state.updateRemoteConfig(
      const RemoteAppConfig(
        monetizationEnabled: true,
        freeOfflineLimit: 1,
      ),
    );
    state.user = const UserProfile(userId: 'u_free', displayName: 'قارئ', role: 'device');
    state.cachedJobIds = {'job_existing_1'};

    const secondJob = JobRecord(
      jobId: 'job_second_2',
      title: 'العشاء',
      mode: 'clean',
      sourceType: 'file',
      status: 'completed',
      progress: 100,
      stage: 'completed',
      stageMsg: 'ok',
      durationSec: 12,
      rakahsDetected: 0,
      surahs: [],
      purityScore: 95,
      analysis: AnalysisReport(),
      outputFiles: [
        OutputAudioFile(
          filename: 'isha.mp3',
          sizeBytes: 10240,
          durationSec: 12,
          blobUrl: '',
          streamPath: '/api/v1/files/s/sig/job_second_2/isha.mp3',
        ),
      ],
      feedback: '',
      errorMsg: '',
      createdAt: 0,
    );

    expect(
      () => state.saveJobOffline(secondJob),
      throwsA(isA<OfflineQuotaExceededException>()),
    );
  });
}
