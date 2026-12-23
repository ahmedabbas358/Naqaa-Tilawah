/// Lightweight bilingual Arabic/English UI localization helper.
class AppStrings {
  final bool en;
  const AppStrings(this.en);

  String get appName => en ? 'Naqaa Tilawah' : 'نقاء التلاوة';
  String get tagline =>
      en ? 'Together for purer Quranic recitations' : 'معاً نحو تلاوة أصفى';

  String get tabHome => en ? 'Home' : 'الرئيسية';
  String get tabLibrary => en ? 'Library' : 'مكتبتي';
  String get tabHistory => en ? 'History' : 'السجل';
  String get tabSettings => en ? 'Settings' : 'الإعدادات';

  String get startNewTitle => en ? 'New Recitation Process' : 'ابدأ معالجة جديدة';
  String get startNewSub => en
      ? 'Upload an audio recording or link to isolate Surahs and remove Takbeers.'
      : 'ارفع ملفاً أو أدخل رابطاً لعزل الركعات وإزالة التكبيرات وتنقية الصوت.';
  String get startNowBtn => en ? 'Start Processing Now' : 'ابدأ المعالجة الآن';
  String get recentFiles => en ? 'Recent Recitations' : 'آخر الملفات';
  String get viewAll => en ? 'View All ←' : 'عرض الكل ←';
  String get continueListening => en ? 'Continue Listening' : 'استئناف الاستماع';
  String get surahBrowse => en ? 'Browse by Surah' : 'تصفح بالسور';
  String get listeningToday => en ? 'Today Listening' : 'استماع اليوم';
  String get playAllBtn => en ? 'Play All' : 'تشغيل الكل';
  String get shuffleBtn => en ? 'Shuffle' : 'تشغيل عشوائي';
  String get surahIndexTab => en ? 'Surah Index' : 'فهرس السور';
  String get listViewTab => en ? 'Recitations' : 'التلاوات';

  String get languageLabel => en ? 'Language' : 'اللغة';
  String get notificationsLabel => en ? 'Notifications' : 'الإشعارات';
  String get themeLabel => en ? 'Emerald Night Mode' : 'الوضع الليلي الزمردي';
  String get autoFatihaLabel =>
      en ? 'Remove Al-Fatiha automatically' : 'حذف الفاتحة تلقائياً عند المعالجة';
  String get audioQualityLabel => en ? 'Audio Bitrate' : 'جودة الصوت';
  String get analyticsLabel => en ? 'Analytics & Trends' : 'إحصائياتي وتطور الأداء';
  String get securitySectionLabel => en ? 'Privacy & App Shield' : 'الأمان والخصوصية';
  String get privacyShieldLabel =>
      en ? 'App-Switcher Privacy Shield' : 'إخفاء الشاشة عند تبديل التطبيقات';
  String get appPinLabel => en ? 'App Lock PIN' : 'رمز قفل التطبيق (PIN)';
  String get aboutLabel => en ? 'About Naqaa Tilawah' : 'حول التطبيق';
  String get supportLabel => en ? 'Help & Support' : 'المساعدة والدعم';

  String modeName(String mode) {
    switch (mode) {
      case 'merged':
        return en ? 'Merged Recitation' : 'تلاوة مدمجة';
      case 'separate':
        return en ? 'Split Surahs' : 'تلاوات منفصلة';
      case 'rakahs':
        return en ? 'Full Rakahs' : 'كل ركعة كاملة';
      case 'clean':
        return en ? 'Denoise Only' : 'تنظيف الصوت فقط';
      default:
        return mode;
    }
  }
}
