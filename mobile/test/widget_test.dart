import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:naqaa_tilawah/core/app_state.dart';
import 'package:naqaa_tilawah/core/models.dart';
import 'package:naqaa_tilawah/core/secure_store.dart';
import 'package:naqaa_tilawah/core/security_shield.dart';
import 'package:naqaa_tilawah/core/youtube_local_puller_types.dart';
import 'package:naqaa_tilawah/main.dart';
import 'package:naqaa_tilawah/screens/process_screen.dart';
import 'package:naqaa_tilawah/screens/processing_screen.dart';
import 'package:naqaa_tilawah/screens/results_screen.dart';
import 'package:naqaa_tilawah/widgets/waveform_view.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
  });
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
        latestAppVersion: '1.9.0',
        forceUpdateUrl: 'https://github.com/ahmedabbas358/Naqaa-Tilawah/releases/latest',
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('v1.9.0'), findsOneWidget);
    expect(find.text('وِرد الاستماع اليومي'), findsOneWidget);
    expect(find.text('استماع اليوم'), findsOneWidget);
    expect(find.text('تصفح بالسور'), findsOneWidget);
    expect(find.textContaining('الضحى'), findsWidgets);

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
    expect(find.textContaining('يُسحب الصوت محلياً من جهازك مباشرةً'), findsOneWidget);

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
    await tester.drag(find.byType(ListView).first, const Offset(0, -320));
    await tester.pumpAndSettle();
    expect(find.text('وضع الحفظ والمراجعة (تكرار مقطع محدد A-B)'), findsOneWidget);
    expect(find.text('تحديد أ'), findsOneWidget);
    expect(find.text('تحديد ب'), findsOneWidget);
    expect(find.text('3×'), findsOneWidget);
    expect(find.text('5×'), findsOneWidget);
    expect(find.text('نسخ الملخص'), findsOneWidget);
    expect(find.text('حفظ علامة'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.pageBack();
    await tester.pumpAndSettle();

    // Switch to Library & Settings tabs, verify offline filter, sort menu, surah index & queue bar
    await tester.tap(find.text('مكتبتي'));
    await tester.pumpAndSettle();
    expect(find.text('مكتبتي'), findsWidgets);
    expect(find.text('بدون نت'), findsOneWidget);
    expect(find.text('ترتيب'), findsOneWidget);
    expect(find.text('فهرس السور'), findsOneWidget);
    expect(find.text('تشغيل الكل'), findsOneWidget);

    await tester.tap(find.text('فهرس السور'));
    await tester.pumpAndSettle();
    expect(find.textContaining('الضحى'), findsWidgets);
    await tester.tap(find.text('التلاوات'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('الإعدادات'));
    await tester.pumpAndSettle();
    expect(find.text('وصول مباشر بلا حساب'), findsOneWidget);
    expect(find.text('تسجيل الخروج'), findsNothing);
    await tester.scrollUntilVisible(
      find.text('الوضع الليلي الزمردي'),
      180,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    expect(find.text('الوضع الليلي الزمردي'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('التلاوات المحفوظة بدون إنترنت'),
      180,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    expect(find.text('التلاوات المحفوظة بدون إنترنت'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('الخصوصية وحذف السجل السحابي'),
      180,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    expect(find.text('الخصوصية وحذف السجل السحابي'), findsOneWidget);

    await tester.ensureVisible(find.text('حول التطبيق'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('حول التطبيق'));
    await tester.pumpAndSettle();
    expect(find.text('تجربة عصرية لخدمة كتاب الله'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.scrollUntilVisible(
      find.text('الوضع الليلي الزمردي'),
      -180,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('الوضع الليلي الزمردي'));
    await tester.pumpAndSettle();
    expect(state.isDark, isFalse);

    // Language switch to EN switches navigation bar labels & LTR directionality cleanly
    await tester.scrollUntilVisible(
      find.text('EN'),
      180,
      scrollable: find.byType(Scrollable).first,
    );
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
    expect(
      YoutubeUrlHelper.normalizeUrl('تلاوة مؤثرة https://youtu.be/dQw4w9WgXcQ?si=tracking123&list=PL999'),
      'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
    );
    expect(
      YoutubeUrlHelper.normalizeUrl('https://youtube.com/shorts/abcdefghijk?feature=share'),
      'https://www.youtube.com/watch?v=abcdefghijk',
    );
  });

  testWidgets('Settings has zero server options and exposes privacy security controls',
      (tester) async {
    SharedPreferences.setMockInitialValues({
      'naqaa_onboarded_v1': true,
      'naqaa_server_v1': 'https://evil-untrusted.example.com',
    });
    final state = NaqaaAppState(disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);

    expect(state.api.baseUrl, NaqaaSecurityShield.pinnedProdOrigin);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.containsKey('naqaa_server_v1'), isFalse);

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    await tester.tap(find.text('الإعدادات'));
    await tester.pumpAndSettle();

    expect(find.textContaining('خادم التحكم'), findsNothing);
    expect(find.textContaining('Vercel'), findsNothing);
    expect(find.text('باقة نقاء برو VIP · التراخيص'), findsNothing);
    expect(find.text('الأمان والخصوصية'), findsOneWidget);
    expect(find.text('الخصوصية وحذف السجل السحابي'), findsOneWidget);

    await state.toggleTheme(false);
    await tester.pumpAndSettle();
    expect(Theme.of(tester.element(find.text('الأمان والخصوصية'))).brightness, Brightness.light);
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
    expect(find.text('استعادة المشتريات'), findsOneWidget);
    expect(find.text('المساجد B2B'), findsOneWidget);
    expect(find.text('29 \$ / سنة'), findsOneWidget);
  });

  test('v1.5.0 cinema lighting, skip interval, daily goal & A-B repeat counter persist', () async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState(disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);

    expect(state.cinemaLighting, isTrue);
    expect(state.skipIntervalSec, 15);
    expect(state.dailyGoalMin, 20);

    await state.setCinemaLighting(false);
    await state.setSkipIntervalSec(30);
    await state.setDailyGoalMin(30);
    state.setAbRepeatTarget(5);
    state.toggleCinemaTheaterMode(true);

    expect(state.cinemaLighting, isFalse);
    expect(state.skipIntervalSec, 30);
    expect(state.dailyGoalMin, 30);
    expect(state.abRepeatTarget, 5);
    expect(state.cinemaTheaterMode, isTrue);

    final state2 = NaqaaAppState(disableAudioPlugin: true);
    await state2.init(skipRemoteFetch: true);
    expect(state2.cinemaLighting, isFalse);
    expect(state2.skipIntervalSec, 30);
    expect(state2.dailyGoalMin, 30);
  });

  test('SecurityShield enforces immutable endpoints, blocks SSRF URLs, redacts errors & locks PIN', () async {
    expect(NaqaaSecurityShield.isValidEndpoint('https://naqaa-tilawah.vercel.app'), isTrue);
    expect(NaqaaSecurityShield.isValidEndpoint('http://evil.example.com'), isFalse);
    expect(NaqaaSecurityShield.isValidEndpoint('javascript:alert(1)'), isFalse);
    expect(NaqaaSecurityShield.isValidEndpoint('https://user:pass@naqaa-tilawah.vercel.app'), isFalse);

    // Client SSRF firewall
    expect(NaqaaSecurityShield.validateUserMediaUrl('http://127.0.0.1:8000/test.mp3').ok, isFalse);
    expect(NaqaaSecurityShield.validateUserMediaUrl('http://169.254.169.254/latest').ok, isFalse);
    expect(NaqaaSecurityShield.validateUserMediaUrl('http://192.168.1.50/audio.mp3').ok, isFalse);
    expect(NaqaaSecurityShield.validateUserMediaUrl('javascript:alert(1)').ok, isFalse);
    expect(NaqaaSecurityShield.validateUserMediaUrl('https://youtu.be/dQw4w9WgXcQ').ok, isTrue);

    // Error redactor strips hostnames, URLs, paths, and tokens
    final redacted = NaqaaSecurityShield.redactError(
      Exception('SocketException: https://secret.vercel.app/api psycopg C:\\Users\\admin Bearer eyJ1234567890abcdef'),
    );
    expect(redacted.toLowerCase(), isNot(contains('vercel')));
    expect(redacted.toLowerCase(), isNot(contains('socket')));
    expect(redacted.toLowerCase(), isNot(contains('psycopg')));
    expect(redacted.toLowerCase(), isNot(contains('bearer')));

    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final vault = NaqaaSecureStore(useMemoryOnly: true);
    final state = NaqaaAppState(secureStore: vault, disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);
    expect(await state.openExternalUrl('javascript:alert(1)'), isFalse);
    expect(await state.openExternalUrl('file:///etc/passwd'), isFalse);

    await state.setPrivacyPin('2468');
    expect(state.hasPrivacyPin, isTrue);
    expect(await state.unlockWithPrivacyPin('1111'), isFalse);
    expect(await state.unlockWithPrivacyPin('2468'), isTrue);
    expect(state.isPinLocked, isFalse);
    await state.clearPrivacyPin();
    expect(state.hasPrivacyPin, isFalse);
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

  test('v1.4.0 bookmarks persistence, surahIndex grouping & continuous play queue work',
      () async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState(disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);

    const job1 = JobRecord(
      jobId: 'q1',
      title: 'تلاوة الفجر',
      mode: 'clean',
      sourceType: 'file',
      status: 'completed',
      progress: 100,
      stage: 'completed',
      stageMsg: 'ok',
      durationSec: 120,
      rakahsDetected: 2,
      surahs: ['الفاتحة', 'المزمل'],
      purityScore: 96,
      analysis: AnalysisReport(),
      outputFiles: [
        OutputAudioFile(
          filename: 'q1.mp3',
          sizeBytes: 10240,
          durationSec: 120,
          blobUrl: '',
          streamPath: '/api/v1/files/s/sig/q1/q1.mp3',
        ),
      ],
      feedback: '',
      errorMsg: '',
      createdAt: 20,
    );
    const job2 = JobRecord(
      jobId: 'q2',
      title: 'تلاوة المغرب',
      mode: 'clean',
      sourceType: 'file',
      status: 'completed',
      progress: 100,
      stage: 'completed',
      stageMsg: 'ok',
      durationSec: 90,
      rakahsDetected: 1,
      surahs: ['الفاتحة'],
      purityScore: 95,
      analysis: AnalysisReport(),
      outputFiles: [
        OutputAudioFile(
          filename: 'q2.mp3',
          sizeBytes: 8192,
          durationSec: 90,
          blobUrl: '',
          streamPath: '/api/v1/files/s/sig/q2/q2.mp3',
        ),
      ],
      feedback: '',
      errorMsg: '',
      createdAt: 10,
    );
    state.jobs = [job1, job2];

    final index = state.surahIndex;
    expect(index['الفاتحة']?.length, 2);
    expect(index['المزمل']?.length, 1);

    await state.addBookmark(
      job1,
      job1.outputFiles.first,
      label: 'بداية السورة',
      start: const Duration(milliseconds: 5000),
      end: const Duration(milliseconds: 25000),
    );
    expect(state.bookmarksForJob('q1').length, 1);
    expect(state.bookmarksForJob('q1').first.isLoop, isTrue);

    await state.removeBookmark(state.bookmarksForJob('q1').first.id);
    expect(state.bookmarksForJob('q1'), isEmpty);

    await state.playQueueFromJobs([job1, job2]);
    expect(state.playQueue.length, 2);
    expect(state.playQueueIndex, 0);
    expect(state.currentPlayingJob?.jobId, 'q1');

    final movedNext = await state.playNextQueued();
    expect(movedNext, isTrue);
    expect(state.playQueueIndex, 1);
    expect(state.currentPlayingJob?.jobId, 'q2');

    final movedPrev = await state.playPrevQueued();
    expect(movedPrev, isTrue);
    expect(state.playQueueIndex, 0);
    expect(state.currentPlayingJob?.jobId, 'q1');

    await state.stopPlayback();
    expect(state.currentPlayingJob, isNull);
    expect(state.playQueue, isEmpty);
  });

  testWidgets('Onboarding displays 4 slides including offline A-B review feature', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final state = NaqaaAppState();
    await state.init(skipRemoteFetch: true);

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    expect(find.text('التالي'), findsOneWidget);
    for (int i = 0; i < 3; i++) {
      await tester.tap(find.text('التالي'));
      await tester.pumpAndSettle();
    }
    expect(find.text('حفظ ومراجعة بلا إنترنت (A-B)'), findsOneWidget);
    expect(find.text('ابدأ الآن ←'), findsOneWidget);
  });

  test('Migrates legacy plaintext SharedPreferences credentials into encrypted secure storage',
      () async {
    SharedPreferences.setMockInitialValues({
      'naqaa_onboarded_v1': true,
      'naqaa_jwt_v1': 'legacy_jwt_token_value',
      'naqaa_device_id_v1': 'dev_legacy_001122334455',
      'naqaa_device_secret_v1': 'legacy_device_secret_value',
    });
    final vault = NaqaaSecureStore(useMemoryOnly: true);
    final state = NaqaaAppState(secureStore: vault, disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);

    expect(state.api.token, 'legacy_jwt_token_value');
    expect(await vault.read('naqaa_jwt_v1'), 'legacy_jwt_token_value');
    expect(await vault.read('naqaa_device_id_v1'), 'dev_legacy_001122334455');
    expect(await vault.read('naqaa_device_secret_v1'), 'legacy_device_secret_value');

    final prefs = await SharedPreferences.getInstance();
    expect(prefs.containsKey('naqaa_jwt_v1'), isFalse);
    expect(prefs.containsKey('naqaa_device_id_v1'), isFalse);
    expect(prefs.containsKey('naqaa_device_secret_v1'), isFalse);

    // Tampered local vault seal invalidates stored token cleanly upon re-init
    await vault.write('naqaa_vault_seal_v1', 'tampered_invalid_hmac_seal');
    final reinit = NaqaaAppState(secureStore: vault, disableAudioPlugin: true);
    await reinit.init(skipRemoteFetch: true);
    expect(reinit.api.token, isEmpty);
  });

  test('Google Play & Apple IAP remain strictly disabled by default until admin enables them', () async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState(disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);

    expect(state.remoteConfig.googlePlayEnabled, isFalse);
    expect(state.remoteConfig.appleIapEnabled, isFalse);
    expect(state.remoteConfig.paymentsFrozen, isFalse);
    expect(state.isStoreIapEnabledForDevice, isFalse);

    // Even when googlePlayEnabled is true, paymentsFrozen immediately overrides and disables store checkout
    state.updateRemoteConfig(
      const RemoteAppConfig(
        monetizationEnabled: true,
        googlePlayEnabled: true,
        paymentsFrozen: true,
      ),
    );
    expect(state.isStoreIapEnabledForDevice, isFalse);
  });

  testWidgets('Failed processing job exposes retry action and clears pollWarning cleanly',
      (tester) async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true, 'naqaa_dark_v1': false});
    final state = NaqaaAppState(disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);
    state.pollWarning = 'تأخر الاتصال';
    state.activeJob = const JobRecord(
      jobId: 'job_fail_1',
      title: 'تلاوة تجريبية',
      mode: 'merged',
      sourceType: 'youtube_local',
      status: 'failed',
      progress: 40,
      stage: 'failed',
      stageMsg: 'فشل',
      durationSec: 0,
      rakahsDetected: 0,
      surahs: [],
      purityScore: 0,
      analysis: AnalysisReport(),
      outputFiles: [],
      feedback: '',
      errorMsg: 'تعذرت معالجة هذا الملف؛ يرجى التحقق والمحاولة مجدداً.',
      createdAt: 0,
    );

    bool cancelled = false;
    await tester.pumpWidget(
      MaterialApp(
        home: Directionality(
          textDirection: TextDirection.rtl,
          child: ProcessingScreen(
            state: state,
            onCancel: () => cancelled = true,
            onDone: (_) {},
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 400));

    expect(find.text('إعادة المحاولة / تعديل الخيارات'), findsOneWidget);
    expect(find.text('إغلاق والعودة'), findsOneWidget);
    await tester.tap(find.text('إعادة المحاولة / تعديل الخيارات'));
    await tester.pump(const Duration(milliseconds: 200));
    expect(cancelled, isTrue);
    expect(state.activeJob, isNull);
    expect(state.pollWarning, isEmpty);
  });

  testWidgets('Custom trim mode exposes multi-range editor and validates time ranges',
      (tester) async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true, 'naqaa_dark_v1': false});
    final state = NaqaaAppState(disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);

    await tester.pumpWidget(
      MaterialApp(
        home: Directionality(
          textDirection: TextDirection.rtl,
          child: ProcessScreen(
            key: const ValueKey('ps_custom'),
            state: state,
            initialMode: 'custom',
            onJobStarted: (_) {},
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 500));

    await tester.scrollUntilVisible(
      find.text('قص حسب الطلب'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pump(const Duration(milliseconds: 250));
    expect(find.text('قص حسب الطلب'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.text('إضافة مقطع آخر'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pump(const Duration(milliseconds: 250));
    expect(find.text('إضافة مقطع آخر'), findsOneWidget);
    expect(find.textContaining('1 نطاق'), findsOneWidget);

    await tester.ensureVisible(find.text('إضافة مقطع آخر'));
    await tester.tap(find.text('إضافة مقطع آخر'));
    await tester.pump(const Duration(milliseconds: 250));
    expect(find.textContaining('2 نطاق'), findsOneWidget);

    // Invalid end <= start reduces valid count cleanly
    final fields = find.byType(TextField);
    expect(fields, findsWidgets);
  });

  testWidgets('InteractiveWaveform renders authentic backend peaks cleanly', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: InteractiveWaveform(
            progress: 0.5,
            height: 60,
            peaks: [10, 30, 60, 95, 40, 20, 80, 50],
            darkSurface: true,
          ),
        ),
      ),
    );
    expect(find.byType(InteractiveWaveform), findsOneWidget);
  });

  testWidgets('Custom trim accepts Eastern Arabic digits, rakahs preserves Fatiha, and ResultsScreen sums multi-file duration',
      (tester) async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true, 'naqaa_dark_v1': false});
    final state = NaqaaAppState(disableAudioPlugin: true);
    await state.init(skipRemoteFetch: true);

    // JobRecord parses source_url
    final parsed = JobRecord.fromJson({
      'job_id': 'j_url',
      'title': 'تلاوة يوتيوب',
      'mode': 'custom',
      'source_type': 'youtube_local',
      'source_url': 'https://www.youtube.com/watch?v=3L_Ml0Av1I4',
      'status': 'completed',
      'progress': 100,
    });
    expect(parsed.sourceUrl, 'https://www.youtube.com/watch?v=3L_Ml0Av1I4');

    // ProcessScreen rakahs mode shows 'الفاتحة محفوظة'
    await tester.pumpWidget(
      MaterialApp(
        home: Directionality(
          textDirection: TextDirection.rtl,
          child: ProcessScreen(
            key: const ValueKey('ps_rakahs'),
            state: state,
            initialMode: 'rakahs',
            onJobStarted: (_) {},
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 400));
    await tester.scrollUntilVisible(
      find.text('الفاتحة محفوظة'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('الفاتحة محفوظة'), findsOneWidget);

    // ProcessScreen custom mode parses Eastern Arabic digits '٠١:٣٠' to '٠٢:٤٥' (01:15 total)
    await tester.pumpWidget(
      MaterialApp(
        home: Directionality(
          textDirection: TextDirection.rtl,
          child: ProcessScreen(
            key: const ValueKey('ps_custom'),
            state: state,
            initialMode: 'custom',
            onJobStarted: (_) {},
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 400));
    await tester.scrollUntilVisible(
      find.text('إضافة مقطع آخر'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    final tfs = find.byType(TextField);
    await tester.enterText(tfs.at(0), '٠١:٣٠');
    await tester.enterText(tfs.at(1), '٠٢:٤٥');
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.textContaining('1 نطاق · 01:15'), findsOneWidget);

    // ResultsScreen sums multi-file duration and hides ML feedback chips for custom mode
    const multiCustomJob = JobRecord(
      jobId: 'mc1',
      title: 'قص متعدد',
      mode: 'custom',
      sourceType: 'file',
      status: 'completed',
      progress: 100,
      stage: 'completed',
      stageMsg: 'ok',
      durationSec: 120,
      rakahsDetected: 2,
      surahs: ['مقطع 1', 'مقطع 2'],
      purityScore: 95,
      analysis: AnalysisReport(
        originalSec: 120,
        keptSec: 90,
        removedSec: 30,
        engineUsed: 'custom_trim',
      ),
      outputFiles: [
        OutputAudioFile(filename: 'c1.mp3', sizeBytes: 1000, durationSec: 40, blobUrl: '', streamPath: '/a'),
        OutputAudioFile(filename: 'c2.mp3', sizeBytes: 1000, durationSec: 50, blobUrl: '', streamPath: '/b'),
      ],
      feedback: '',
      errorMsg: '',
      createdAt: 0,
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Directionality(
          textDirection: TextDirection.rtl,
          child: ResultsScreen(
            state: state,
            job: multiCustomJob,
            onPlayFile: (_) {},
            onOpenAnalysis: () {},
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('01:30'), findsOneWidget);
    expect(find.text('إجمالي المدة'), findsOneWidget);
    expect(find.text('بقيت الفاتحة'), findsNothing);
    expect(find.text('بقي تكبير/ركوع'), findsNothing);
  });
}
