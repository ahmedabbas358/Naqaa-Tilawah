import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/l10n.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/islamic_patterns.dart';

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
  void _editServerDialog() {
    final ctrl = TextEditingController(text: widget.state.api.baseUrl);
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        title: const Text('عنوان خادم التحكم (Vercel / محلي)'),
        content: TextField(
          controller: ctrl,
          decoration: const InputDecoration(hintText: 'https://your-project.vercel.app'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('إلغاء')),
          FilledButton(
            onPressed: () async {
              Navigator.pop(context);
              await widget.state.setServerUrl(ctrl.text);
            },
            child: const Text('حفظ واتصال'),
          ),
        ],
      ),
    );
  }

  void _openVerifyEmailDialog(String email) {
    final otpCtrl = TextEditingController();
    String msg = '';
    String err = '';
    bool busy = false;
    bool sent = false;

    showDialog(
      context: context,
      builder: (dCtx) => StatefulBuilder(
        builder: (ctx, setD) => AlertDialog(
          title: const Text('توثيق البريد الإلكتروني'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text('البريد: $email', style: const TextStyle(fontSize: 12)),
              const SizedBox(height: 10),
              OutlinedButton.icon(
                onPressed: busy
                    ? null
                    : () async {
                        setD(() {
                          busy = true;
                          err = '';
                          msg = '';
                        });
                        try {
                          final m = await widget.state.sendEmailVerificationCode(
                            email: email,
                            purpose: 'verify_account',
                            displayName: widget.state.user?.displayName ?? '',
                          );
                          setD(() {
                            sent = true;
                            msg = m;
                          });
                        } catch (e) {
                          setD(() => err = e.toString());
                        } finally {
                          setD(() => busy = false);
                        }
                      },
                icon: const Icon(Icons.mark_email_read_outlined, size: 18),
                label: Text(sent ? 'إعادة إرسال الرمز' : 'إرسال رمز التحقق الآن'),
              ),
              if (sent) ...[
                const SizedBox(height: 10),
                TextField(
                  controller: otpCtrl,
                  keyboardType: TextInputType.number,
                  maxLength: 6,
                  textAlign: TextAlign.center,
                  decoration: const InputDecoration(
                    labelText: 'أدخل الرمز (6 أرقام)',
                    counterText: '',
                  ),
                ),
              ],
              if (msg.isNotEmpty) ...[
                const SizedBox(height: 8),
                Text(msg, style: const TextStyle(color: NaqaaColors.emeraldBright, fontSize: 12)),
              ],
              if (err.isNotEmpty) ...[
                const SizedBox(height: 8),
                Text(err, style: const TextStyle(color: NaqaaColors.danger, fontSize: 12)),
              ],
            ],
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(dCtx), child: const Text('إغلاق')),
            if (sent)
              FilledButton(
                onPressed: busy
                    ? null
                    : () async {
                        setD(() {
                          busy = true;
                          err = '';
                        });
                        try {
                          await widget.state.verifyCurrentEmail(otpCtrl.text.trim());
                          if (dCtx.mounted) Navigator.pop(dCtx);
                          if (mounted) {
                            ScaffoldMessenger.of(context).showSnackBar(
                              const SnackBar(content: Text('تم توثيق البريد الإلكتروني بنجاح.')),
                            );
                          }
                        } catch (e) {
                          setD(() => err = e.toString());
                        } finally {
                          setD(() => busy = false);
                        }
                      },
                child: const Text('تأكيد'),
              ),
          ],
        ),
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
    final s = u?.settings;
    final quality = s?.quality ?? 'medium';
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
            child: Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Row(
                  children: [
                    CircleAvatar(
                      radius: 26,
                      backgroundColor: NaqaaColors.emerald.withValues(alpha: 0.2),
                      child: const Icon(Icons.person, color: NaqaaColors.emeraldBright),
                    ),
                    const SizedBox(width: 14),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(u?.displayName ?? 'مستخدم',
                              style:
                                  const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
                          Row(
                            children: [
                              Flexible(
                                child: Text(
                                  u?.email ?? (str.en ? 'Quick Guest Account' : 'حساب سريع'),
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    fontSize: 12,
                                    color: Theme.of(context)
                                        .colorScheme
                                        .onSurface
                                        .withValues(alpha: 0.65),
                                  ),
                                ),
                              ),
                              if (u?.email != null && u!.email!.isNotEmpty) ...[
                                const SizedBox(width: 6),
                                Icon(
                                  u.emailVerified ? Icons.verified_rounded : Icons.warning_amber_rounded,
                                  size: 14,
                                  color: u.emailVerified ? NaqaaColors.emeraldBright : NaqaaColors.warning,
                                ),
                              ],
                            ],
                          ),
                          if (u?.email != null && u!.email!.isNotEmpty && !u.emailVerified)
                            Padding(
                              padding: const EdgeInsets.only(top: 4),
                              child: InkWell(
                                onTap: () => _openVerifyEmailDialog(u.email!),
                                child: const Text(
                                  'البريد غير موثّق · اضغط لتوثيقه الآن',
                                  style: TextStyle(
                                    color: NaqaaColors.warning,
                                    fontSize: 11.5,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                    Chip(
                      label: Text((u?.role ?? 'user').toUpperCase(),
                          style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w800)),
                    ),
                  ],
                ),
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
                  if (val != null) widget.state.updateUserSettings(quality: val);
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
                    const RadioListTile<String>(
                      value: 'high',
                      title: Text('320 kbps · جودة استوديو عالية'),
                      dense: true,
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
                    value: s?.removeFatiha ?? true,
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
                    leading: const Icon(Icons.cloud_done_outlined, color: NaqaaColors.gold),
                    title: Text(str.serverLabel),
                    subtitle: Text(widget.state.api.baseUrl,
                        style: const TextStyle(fontSize: 11)),
                    onTap: _editServerDialog,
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
                    title: Text(str.en ? 'Updates & Releases' : 'الإصدارات والتحديثات'),
                    subtitle: Text(
                      'v${NaqaaAppState.appVersion} -> v${widget.state.remoteConfig.latestAppVersion}',
                      style: const TextStyle(fontSize: 11),
                    ),
                    trailing: const Icon(Icons.open_in_new, size: 18),
                    onTap: () => widget.state
                        .openExternalUrl(widget.state.currentPlatformReleaseUrl),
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

          const SizedBox(height: 18),

          StaggeredReveal(
            index: 4,
            child: OutlinedButton.icon(
              style: OutlinedButton.styleFrom(
                foregroundColor: NaqaaColors.danger,
                side: BorderSide(color: NaqaaColors.danger.withValues(alpha: 0.45)),
                padding: const EdgeInsets.symmetric(vertical: 14),
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
              ),
              onPressed: () => widget.state.logout(),
              icon: const Icon(Icons.logout_rounded),
              label: Text(str.logoutLabel),
            ),
          ),
        ],
      ),
    );
  }
}
