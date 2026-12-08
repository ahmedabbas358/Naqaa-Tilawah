import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:naqaa_tilawah/core/app_state.dart';
import 'package:naqaa_tilawah/core/models.dart';
import 'package:naqaa_tilawah/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  testWidgets('Onboarding transitions to Auth and Remote Maintenance Gate locks app',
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

    expect(find.text('مرحباً بك في نقاء التلاوة'), findsOneWidget);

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

  testWidgets('Signed-in user navigates tabs, toggles language/theme, and sees banned gate',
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

    // Navigate to Home & test Update Banner + Hero uniqueness when Library also has same job
    state.jobs = const [
      JobRecord(
        jobId: 'job_hero_1',
        title: 'صلاة الفجر',
        mode: 'merged',
        sourceType: 'file',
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
        latestAppVersion: '1.2.0',
        forceUpdateUrl: 'https://github.com/ahmedabbas358/Naqaa-Tilawah/releases/latest',
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('v1.2.0'), findsOneWidget);

    // Navigate to Process screen and check 3 source tabs + 4 modes
    await tester.tap(find.text('ابدأ المعالجة الآن'));
    await tester.pumpAndSettle();
    expect(find.text('ملف من الجهاز'), findsOneWidget);
    expect(find.text('رابط مباشر'), findsOneWidget);
    expect(find.text('يوتيوب'), findsOneWidget);
    expect(find.text('تلاوة مدمجة'), findsWidgets);
    expect(find.text('تلاوات منفصلة'), findsOneWidget);
    expect(find.text('كل ركعة كاملة'), findsWidgets);
    expect(find.text('تنظيف الصوت فقط'), findsWidgets);

    await tester.pageBack();
    await tester.pumpAndSettle();

    // Open Result -> Verify no duplicate Hero tag exception occurs inside IndexedStack
    await tester.ensureVisible(find.text('صلاة الفجر').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('صلاة الفجر').first);
    await tester.pumpAndSettle();
    expect(find.text('تمت المعالجة بنجاح!'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    // Switch to Library & Settings tabs, inspect About page, toggle theme & language
    await tester.tap(find.text('مكتبتي'));
    await tester.pumpAndSettle();
    expect(find.text('مكتبتي'), findsWidgets);

    await tester.tap(find.text('الإعدادات'));
    await tester.pumpAndSettle();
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

    // Admin suspends user -> App immediately switches to Suspended Gate
    state.user = const UserProfile(
      userId: 'u_test',
      displayName: 'قارئ',
      isBanned: true,
      banReason: 'مخالفة السياسة',
    );
    state.updateRemoteConfig(const RemoteAppConfig());
    await tester.pumpAndSettle();
    expect(find.text('تم إيقاف الحساب'), findsOneWidget);
    expect(find.textContaining('مخالفة السياسة'), findsOneWidget);
  });

  testWidgets('Wide tablet/desktop viewport renders responsive NavigationRail',
      (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState();
    await state.init(skipRemoteFetch: true);
    state.user = const UserProfile(userId: 'u_wide', displayName: 'قارئ');

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    expect(find.byType(NavigationRail), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
  });

  testWidgets('Registration enables Email OTP flow and Settings shows unverified badge',
      (tester) async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState();
    await state.init(skipRemoteFetch: true);
    state.updateRemoteConfig(
      const RemoteAppConfig(emailVerificationRequired: true),
    );

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    await tester.tap(find.text('جديد هنا؟ إنشاء حساب مجاني'));
    await tester.pumpAndSettle();
    expect(find.text('إرسال رمز التحقق للبريد'), findsOneWidget);

    state.user = const UserProfile(
      userId: 'u_unverified',
      email: 'qari@gmail.com',
      emailVerified: false,
      displayName: 'قارئ غير موثق',
    );
    state.updateRemoteConfig(const RemoteAppConfig());
    await tester.pumpAndSettle();

    await tester.tap(find.text('الإعدادات'));
    await tester.pumpAndSettle();
    expect(find.textContaining('البريد غير موثّق'), findsOneWidget);
  });

  testWidgets('Upgraded AuthScreen tabs, password toggle, and Sanctuary branding render',
      (tester) async {
    SharedPreferences.setMockInitialValues({'naqaa_onboarded_v1': true});
    final state = NaqaaAppState();
    await state.init(skipRemoteFetch: true);

    await tester.pumpWidget(NaqaaTilawahApp(state: state));
    await tester.pumpAndSettle();

    expect(find.text('الدخول'), findsOneWidget);
    expect(find.text('حساب جديد'), findsOneWidget);
    final eyeBtn = find.byIcon(Icons.visibility_outlined);
    expect(eyeBtn, findsOneWidget);

    await tester.ensureVisible(eyeBtn);
    await tester.tap(eyeBtn);
    await tester.pumpAndSettle();
    expect(find.byIcon(Icons.visibility_off_outlined), findsOneWidget);

    final regTab = find.text('حساب جديد');
    await tester.ensureVisible(regTab);
    await tester.tap(regTab);
    await tester.pumpAndSettle();
    expect(find.text('الاسم'), findsOneWidget);
  });
}
