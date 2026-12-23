import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/l10n.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/in_app_updater_sheet.dart';
import '../widgets/islamic_patterns.dart';
import '../widgets/pro_paywall_sheet.dart';

class SettingsScreen extends StatefulWidget {
  final NaqaaAppState state;
  final VoidCallback onOpenAnalytics;

  const SettingsScreen({
    super.key,
    required this.state,
    required this.onOpenAnalytics,
  });

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  Future<void> _configurePinDialog(AppStrings str) async {
    final pinCtrl = TextEditingController();
    final confirmCtrl = TextEditingController();
    final alreadySet = widget.state.hasPrivacyPin;
    await showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(alreadySet
            ? (str.en ? 'Manage App PIN Lock' : 'إدارة رمز قفل التطبيق')
            : (str.en ? 'Set App PIN Lock' : 'تعيين رمز قفل التطبيق (PIN)')),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              str.en
                  ? 'Protect your library and recitation history with a 4-8 digit PIN encrypted inside secure device storage.'
                  : 'احمِ مكتبتك وسجل تلاواتك برمز مرور من 4 إلى 8 أرقام محفوظ ومشفّر داخل خزنة الجهاز.',
              style: const TextStyle(fontSize: 12.5, height: 1.5),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: pinCtrl,
              keyboardType: TextInputType.number,
              obscureText: true,
              maxLength: 8,
              decoration: InputDecoration(
                labelText: str.en ? 'New PIN (4-8 digits)' : 'الرمز الجديد (4 إلى 8 أرقام)',
                prefixIcon: const Icon(Icons.pin_outlined),
              ),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: confirmCtrl,
              keyboardType: TextInputType.number,
              obscureText: true,
              maxLength: 8,
              decoration: InputDecoration(
                labelText: str.en ? 'Confirm PIN' : 'تأكيد الرمز',
                prefixIcon: const Icon(Icons.verified_user_outlined),
              ),
            ),
          ],
        ),
        actions: [
          if (alreadySet)
            TextButton(
              style: TextButton.styleFrom(foregroundColor: NaqaaColors.danger),
              onPressed: () async {
                final messenger = ScaffoldMessenger.of(context);
                await widget.state.clearPrivacyPin();
                if (ctx.mounted) Navigator.pop(ctx);
                messenger.showSnackBar(
                  SnackBar(
                    content: Text(str.en ? 'App PIN lock disabled.' : 'تم إيقاف رمز قفل التطبيق.'),
                  ),
                );
              },
              child: Text(str.en ? 'Remove PIN' : 'إلغاء القفل'),
            ),
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: Text(str.en ? 'Cancel' : 'إلغاء'),
          ),
          FilledButton(
            onPressed: () async {
              final messenger = ScaffoldMessenger.of(context);
              final a = pinCtrl.text.trim();
              final b = confirmCtrl.text.trim();
              if (!RegExp(r'^\d{4,8}$').hasMatch(a) || a != b) {
                messenger.showSnackBar(
                  SnackBar(
                    content: Text(str.en
                        ? 'Please enter matching 4-8 digits.'
                        : 'تأكد من تطابق الرمزين (4 إلى 8 أرقام).'),
                  ),
                );
                return;
              }
              try {
                await widget.state.setPrivacyPin(a);
                if (ctx.mounted) Navigator.pop(ctx);
                messenger.showSnackBar(
                  SnackBar(
                    content: Text(str.en ? 'Privacy PIN saved securely ✓' : 'تم حفظ رمز الأمان بنجاح ✓'),
                  ),
                );
              } catch (e) {
                messenger.showSnackBar(
                  SnackBar(content: Text(NaqaaAppState.sanitizeUiError(e))),
                );
              }
            },
            child: Text(str.en ? 'Save PIN' : 'حفظ الرمز'),
          ),
        ],
      ),
    );
  }

  void _showSupportDialog() {
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        title: const Text('المساعدة والدعم الفني'),
        content: const Text(
          'لأفضل نتائج عزل الركعات:\n'
          '• استخدم وضع "تلاوة مدمجة" لجمع السور في ملف واحد.\n'
          '• استخدم التقييم بعد كل معالجة لتدريب النموذج تلقائياً.\n'
          '• في حال كانت سرعة الإنترنت بطيئة، اختر جودة 128 أو 192 kbps.',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('حسناً')),
        ],
      ),
    );
  }

  void _showPrivacyAndDeleteDialog(AppStrings str) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(str.en ? 'Privacy & Data Deletion' : 'الخصوصية وحذف البيانات'),
        content: Text(
          str.en
              ? 'Naqaa Tilawah works without accounts, ads, or trackers. Uploaded recitations are automatically purged after temporary processing. You can also erase your temporary cloud history and offline cache immediately.'
              : 'يعمل «نقاء التلاوة» بلا حسابات وبلا إعلانات وبلا تتبع. تُحذف الملفات المؤقتة والبصمات الصوتية الخام تلقائياً بعد المعالجة.\n\nيمكنك مسح سجل تلاواتك السحابي والمحلي فوراً بضغطة واحدة.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: Text(str.en ? 'Close' : 'إغلاق'),
          ),
          FilledButton.tonal(
            style: FilledButton.styleFrom(
              foregroundColor: NaqaaColors.danger,
            ),
            onPressed: () async {
              final messenger = ScaffoldMessenger.of(context);
              Navigator.pop(ctx);
              try {
                final msg = await widget.state.deleteMyServerData();
                messenger.showSnackBar(SnackBar(content: Text(msg)));
              } catch (e) {
                messenger.showSnackBar(
                  SnackBar(content: Text(NaqaaAppState.sanitizeUiError(e))),
                );
              }
            },
            child: Text(str.en ? 'Delete All My Data' : 'حذف بياناتي وسجلي الآن'),
          ),
        ],
      ),
    );
  }

  void _openAboutPage() {
    Navigator.of(context).push(
      buildCinematicRoute(
        Scaffold(
          appBar: AppBar(title: const Text('حول التطبيق')),
          body: CinematicAuroraBackdrop(
            forceDark: true,
            child: Stack(
              children: [
                Positioned(
                  bottom: 0,
                  left: 0,
                  right: 0,
                  child: MosqueSkylineWatermark(
                    height: 150,
                    color: NaqaaColors.emeraldBright.withValues(alpha: 0.14),
                  ),
                ),
                Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        const NaqaaLogoBadge(size: 102),
                        const SizedBox(height: 18),
                        const Text(
                          'نقاء التلاوة',
                          style: TextStyle(
                            color: Colors.white,
                            fontSize: 28,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        const SizedBox(height: 4),
                        const Text(
                          'v${NaqaaAppState.appVersion}',
                          style: TextStyle(color: NaqaaColors.goldSoft, fontSize: 13),
                        ),
                        const SizedBox(height: 14),
                        const Text(
                          'تطبيق متكامل لمعالجة وتحليل تسجيلات التلاوة والصلاة واستخراج التلاوة الصافية بالذكاء الصوتي والتعلم الآلي.',
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            color: NaqaaColors.textMutedDark,
                            fontSize: 13.5,
                            height: 1.6,
                          ),
                        ),
                        const SizedBox(height: 24),
                        Container(
                          padding: const EdgeInsets.all(16),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(18),
                            color: NaqaaColors.darkCard,
                            border: Border.all(
                                color: NaqaaColors.gold.withValues(alpha: 0.3)),
                          ),
                          child: const Column(
                            children: [
                              Text(
                                'تجربة عصرية لخدمة كتاب الله',
                                style: TextStyle(
                                    color: NaqaaColors.goldSoft,
                                    fontWeight: FontWeight.w700),
                              ),
                              SizedBox(height: 6),
                              Text(
                                'عزل الركعات · حذف الفاتحة · إزالة التكبيرات · تنقية الصوت',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                    color: NaqaaColors.textMutedDark, fontSize: 12),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final u = widget.state.user;
    final s = widget.state.effectiveSettings;
    final quality = s.quality;
    final connected = widget.state.api.token.isNotEmpty;
    final str = AppStrings(widget.state.languageCode == 'en');

    return SafeArea(
      child: ListView(
        padding: const EdgeInsets.fromLTRB(18, 14, 18, 110),
        children: [
          StaggeredReveal(
            index: 0,
            child: Text(str.tabSettings,
                style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
          ),
          const SizedBox(height: 14),

          StaggeredReveal(
            index: 1,
            child: CinematicGlassCard(
              highlighted: u?.isPro == true,
              borderRadius: 20,
              padding: const EdgeInsets.all(16),
              child: Row(
                children: [
                  CircleAvatar(
                    radius: 26,
                    backgroundColor: NaqaaColors.emerald.withValues(alpha: 0.24),
                    child: Icon(
                      u?.isPro == true
                          ? Icons.workspace_premium_rounded
                          : Icons.verified_user_outlined,
                      color: NaqaaColors.goldAdaptive(context),
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          str.en ? 'Direct Sanctuary Access' : 'وصول مباشر بلا حساب',
                          style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15.5),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          connected
                              ? (str.en
                                  ? 'Encrypted device session · Zero passwords'
                                  : 'جلسة جهاز محمية ومشفّرة · دون كلمة مرور')
                              : (str.en
                                  ? 'Offline preferences saved locally'
                                  : 'يعمل مباشرة دون تسجيل دخول أو كلمة مرور'),
                          style: TextStyle(
                            fontSize: 11.5,
                            color: Theme.of(context)
                                .colorScheme
                                .onSurface
                                .withValues(alpha: 0.68),
                          ),
                        ),
                      ],
                    ),
                  ),
                  Chip(
                    label: Text(
                      (widget.state.remoteConfig.monetizationEnabled && u?.isPro == true)
                          ? 'VIP PRO'
                          : (connected ? (str.en ? 'SYNCED' : 'متصل') : (str.en ? 'LOCAL' : 'تلقائي')),
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w800,
                        color: (widget.state.remoteConfig.monetizationEnabled && u?.isPro == true)
                            ? NaqaaColors.goldAdaptive(context)
                            : NaqaaColors.emeraldAdaptive(context),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),

          const SizedBox(height: 12),

          StaggeredReveal(
            index: 2,
            child: Card(
              child: RadioGroup<String>(
                groupValue: quality,
                onChanged: (val) {
                  if (val == null) return;
                  final proLocked = widget.state.remoteConfig.monetizationEnabled &&
                      widget.state.user?.isPro != true;
                  if (val == 'high' && proLocked) {
                    showProPaywallSheet(context, widget.state);
                    return;
                  }
                  widget.state.updateUserSettings(quality: val);
                },
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 14, 16, 4),
                      child: Text(str.audioQualityLabel,
                          style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 14)),
                    ),
                    const RadioListTile<String>(
                      value: 'low',
                      title: Text('128 kbps · خفيفة وسريعة'),
                      dense: true,
                    ),
                    const RadioListTile<String>(
                      value: 'medium',
                      title: Text('192 kbps · متوازنة وموصى بها'),
                      dense: true,
                    ),
                    RadioListTile<String>(
                      value: 'high',
                      title: Text(
                        widget.state.remoteConfig.monetizationEnabled &&
                                widget.state.user?.isPro != true
                            ? '320 kbps · جودة استوديو عالية (VIP)'
                            : '320 kbps · جودة استوديو عالية',
                      ),
                      dense: true,
                    ),
                    const Divider(height: 1),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 12, 16, 6),
                      child: Text(
                        str.en ? 'Default Output Format' : 'صيغة التصدير الافتراضية',
                        style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13),
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
                      child: Builder(builder: (context) {
                        final proLocked = widget.state.remoteConfig.monetizationEnabled &&
                            widget.state.user?.isPro != true;
                        final curFmt = s.outputFormat.isNotEmpty ? s.outputFormat : 'mp3';
                        const fmts = [
                          ('mp3', 'MP3', false),
                          ('m4a', 'M4A', false),
                          ('opus', 'OPUS', false),
                          ('flac', 'FLAC', true),
                          ('wav', 'WAV', true),
                        ];
                        return Wrap(
                          spacing: 8,
                          runSpacing: 6,
                          children: fmts.map((f) {
                            final locked = f.$3 && proLocked;
                            return ChoiceChip(
                              label: Text(locked ? '${f.$2} ★' : f.$2,
                                  style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700)),
                              selected: curFmt == f.$1,
                              onSelected: (_) {
                                if (locked) {
                                  showProPaywallSheet(context, widget.state);
                                  return;
                                }
                                widget.state.updateUserSettings(outputFormat: f.$1);
                              },
                            );
                          }).toList(),
                        );
                      }),
                    ),
                  ],
                ),
              ),
            ),
          ),

          const SizedBox(height: 10),

          StaggeredReveal(
            index: 3,
            child: Card(
              child: Column(
                children: [
                  SwitchListTile(
                    secondary: const Icon(Icons.auto_fix_high_outlined,
                        color: NaqaaColors.emeraldBright),
                    title: Text(str.autoFatihaLabel),
                    value: s.removeFatiha,
                    onChanged: (v) => widget.state.updateUserSettings(removeFatiha: v),
                  ),
                  const Divider(height: 1),
                  SwitchListTile(
                    secondary: const Icon(Icons.notifications_active_outlined,
                        color: NaqaaColors.emeraldBright),
                    title: Text(str.notificationsLabel),
                    value: widget.state.notificationsEnabled,
                    onChanged: (v) => widget.state.toggleNotifications(v),
                  ),
                  const Divider(height: 1),
                  SwitchListTile(
                    secondary: const Icon(Icons.dark_mode_outlined, color: NaqaaColors.gold),
                    title: Text(str.themeLabel),
                    value: widget.state.isDark,
                    onChanged: (v) => widget.state.toggleTheme(v),
                  ),
                  const Divider(height: 1),
                  SwitchListTile(
                    secondary: Icon(Icons.auto_awesome_rounded,
                        color: NaqaaColors.goldAdaptive(context)),
                    title: Text(str.en
                        ? 'Cinematic Lighting & Glass Glow'
                        : 'الإضاءة السينمائية والتأثيرات الزجاجية'),
                    value: widget.state.cinemaLighting,
                    onChanged: (v) => widget.state.setCinemaLighting(v),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.fast_forward_rounded,
                        color: NaqaaColors.emeraldBright),
                    title: Text(str.en ? 'Quick Skip Interval' : 'خطوة التقديم والترجيع السريع'),
                    trailing: DropdownButton<int>(
                      value: widget.state.skipIntervalSec,
                      underline: const SizedBox.shrink(),
                      items: const [
                        DropdownMenuItem(value: 5, child: Text('5ث')),
                        DropdownMenuItem(value: 10, child: Text('10ث')),
                        DropdownMenuItem(value: 15, child: Text('15ث')),
                        DropdownMenuItem(value: 30, child: Text('30ث')),
                      ],
                      onChanged: (v) {
                        if (v != null) widget.state.setSkipIntervalSec(v);
                      },
                    ),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.brightness_auto_rounded, color: NaqaaColors.gold),
                    title: Text(str.en ? 'Daily Listening Goal' : 'وِرد الاستماع اليومي'),
                    trailing: DropdownButton<int>(
                      value: widget.state.dailyGoalMin,
                      underline: const SizedBox.shrink(),
                      items: const [
                        DropdownMenuItem(value: 10, child: Text('10 د')),
                        DropdownMenuItem(value: 20, child: Text('20 د')),
                        DropdownMenuItem(value: 30, child: Text('30 د')),
                        DropdownMenuItem(value: 60, child: Text('60 د')),
                      ],
                      onChanged: (v) {
                        if (v != null) widget.state.setDailyGoalMin(v);
                      },
                    ),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.translate_rounded,
                        color: NaqaaColors.emeraldBright),
                    title: Text(str.languageLabel),
                    trailing: SegmentedButton<String>(
                      segments: const [
                        ButtonSegment(value: 'ar', label: Text('العربية')),
                        ButtonSegment(value: 'en', label: Text('EN')),
                      ],
                      selected: {widget.state.languageCode},
                      onSelectionChanged: (sel) => widget.state.setLanguage(sel.first),
                    ),
                  ),
                  if (widget.state.remoteConfig.monetizationEnabled) ...[
                    const Divider(height: 1),
                    ListTile(
                      leading: const Icon(Icons.workspace_premium_rounded,
                          color: NaqaaColors.gold),
                      title: Text(str.en ? 'Naqaa Pro VIP & License' : 'باقة نقاء برو VIP · التراخيص'),
                      subtitle: Text(
                        u?.isPro == true
                            ? (str.en ? 'Pro Studio active ✓' : 'مفعّلة بالكامل على هذا الجهاز ✓')
                            : (str.en
                                ? 'Unlock 320 kbps, Hybrid AI & unlimited quota'
                                : 'ترقية إلى 320 kbps والذكاء الهجين أو إدخال مفتاح ترخيص'),
                        style: const TextStyle(fontSize: 11),
                      ),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => showProPaywallSheet(context, widget.state),
                    ),
                  ],
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.bar_chart_rounded,
                        color: NaqaaColors.emeraldBright),
                    title: Text(str.analyticsLabel),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: widget.onOpenAnalytics,
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: Icon(Icons.offline_pin_outlined,
                        color: NaqaaColors.emeraldAdaptive(context)),
                    title: Text(str.en ? 'Offline Saved Audio' : 'التلاوات المحفوظة بدون إنترنت'),
                    subtitle: Text(
                      str.en
                          ? '${widget.state.cachedJobIds.length} recitations stored locally'
                          : '${widget.state.cachedJobIds.length} تلاوات جاهزة للتشغيل دون اتصال',
                      style: const TextStyle(fontSize: 11),
                    ),
                    trailing: widget.state.cachedJobIds.isNotEmpty
                        ? TextButton(
                            onPressed: () => widget.state.clearAllOfflineCache(),
                            child: Text(str.en ? 'Clear' : 'مسح'),
                          )
                        : null,
                  ),
                  const Divider(height: 1),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 14, 16, 6),
                    child: Row(
                      children: [
                        Icon(Icons.shield_outlined,
                            size: 16, color: NaqaaColors.emeraldAdaptive(context)),
                        const SizedBox(width: 6),
                        Text(
                          str.securitySectionLabel,
                          style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w800,
                            color: NaqaaColors.emeraldAdaptive(context),
                          ),
                        ),
                      ],
                    ),
                  ),
                  SwitchListTile(
                    secondary: Icon(Icons.visibility_off_outlined,
                        color: NaqaaColors.goldAdaptive(context)),
                    title: Text(str.privacyShieldLabel),
                    subtitle: Text(
                      str.en
                          ? 'Blur app preview in recent apps switcher'
                          : 'إخفاء محتوى الشاشة عند التنقل بين التطبيقات',
                      style: const TextStyle(fontSize: 11),
                    ),
                    value: widget.state.privacyShieldEnabled,
                    onChanged: (v) => widget.state.setPrivacyShield(v),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: Icon(
                      widget.state.hasPrivacyPin
                          ? Icons.lock_rounded
                          : Icons.lock_open_rounded,
                      color: widget.state.hasPrivacyPin
                          ? NaqaaColors.gold
                          : NaqaaColors.emeraldBright,
                    ),
                    title: Text(str.appPinLabel),
                    subtitle: Text(
                      widget.state.hasPrivacyPin
                          ? (str.en ? 'Enabled · Tap to change or remove' : 'مفعّل · اضغط للتعديل أو الإلغاء')
                          : (str.en ? 'Optional 4-8 digit lock' : 'قفل اختياري لحماية مكتبتك'),
                      style: const TextStyle(fontSize: 11),
                    ),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => _configurePinDialog(str),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: Icon(Icons.privacy_tip_outlined,
                        color: NaqaaColors.emeraldAdaptive(context)),
                    title: Text(str.en ? 'Privacy & Data Deletion' : 'الخصوصية وحذف السجل السحابي'),
                    subtitle: Text(
                      str.en
                          ? 'Auto-expiring cloud storage · Erase my jobs'
                          : 'ملفات مؤقتة تلقائية الحذف · مسح سجلي فوراً',
                      style: const TextStyle(fontSize: 11),
                    ),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => _showPrivacyAndDeleteDialog(str),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.support_agent_outlined,
                        color: NaqaaColors.emeraldBright),
                    title: Text(str.supportLabel),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: _showSupportDialog,
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.system_update_outlined,
                        color: NaqaaColors.emeraldBright),
                    title: Text(str.en ? 'In-App Updates (GitHub)' : 'التحديثات والترقية من GitHub'),
                    subtitle: Text(
                      'الإصدار الحالي v${NaqaaAppState.appVersion} · فحص وتثبيت مباشر',
                      style: const TextStyle(fontSize: 11),
                    ),
                    trailing: const Icon(Icons.system_update_alt_rounded, size: 19),
                    onTap: () => showInAppUpdaterSheet(context, widget.state),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.info_outline),
                    title: Text(str.aboutLabel),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: _openAboutPage,
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
