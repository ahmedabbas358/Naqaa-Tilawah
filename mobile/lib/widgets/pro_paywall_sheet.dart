import 'dart:ui';
import 'package:flutter/foundation.dart' show TargetPlatform, defaultTargetPlatform, kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/theme.dart';
import 'cinematic_effects.dart';
import 'islamic_patterns.dart';

Future<void> showProPaywallSheet(BuildContext context, NaqaaAppState state) {
  state.refreshBillingStatus();
  return showModalBottomSheet(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    builder: (ctx) => _ProPaywallSheet(state: state),
  );
}

/// Toggle offline storage for [job], surfacing quota paywall or friendly error SnackBar uniformly.
Future<void> handleOfflineToggle(
  BuildContext context,
  NaqaaAppState state,
  JobRecord job,
) async {
  final messenger = ScaffoldMessenger.of(context);
  final isCached = state.cachedJobIds.contains(job.jobId);
  if (isCached) {
    try {
      await state.removeJobOffline(job.jobId);
    } catch (e) {
      messenger.showSnackBar(
        SnackBar(content: Text('تعذر إزالة النسخة المحفوظة: $e')),
      );
    }
    return;
  }
  try {
    await state.saveJobOffline(job);
  } on OfflineQuotaExceededException {
    if (context.mounted) {
      showProPaywallSheet(context, state);
    }
  } catch (e) {
    messenger.showSnackBar(
      SnackBar(content: Text('تعذر حفظ التلاوة أوفلاين: $e')),
    );
  }
}

class _ProPaywallSheet extends StatefulWidget {
  final NaqaaAppState state;
  const _ProPaywallSheet({required this.state});

  @override
  State<_ProPaywallSheet> createState() => _ProPaywallSheetState();
}

class _ProPaywallSheetState extends State<_ProPaywallSheet> {
  final _keyCtrl = TextEditingController();
  String _selectedTier = 'yearly';
  bool _busy = false;
  String _err = '';
  String _ok = '';

  @override
  void dispose() {
    _keyCtrl.dispose();
    super.dispose();
  }

  Future<void> _pasteClipboard() async {
    try {
      final clip = await Clipboard.getData(Clipboard.kTextPlain);
      final text = clip?.text?.trim() ?? '';
      if (text.isNotEmpty && mounted) {
        _keyCtrl.text = text;
        setState(() => _err = '');
      }
    } catch (_) {}
  }

  Future<void> _redeem() async {
    final code = _keyCtrl.text.trim();
    if (code.length < 6) {
      setState(() => _err = 'يرجى إدخال رمز ترخيص صحيح (مثال: NQ-PRO-...)');
      return;
    }
    setState(() {
      _busy = true;
      _err = '';
      _ok = '';
    });
    try {
      final msg = await widget.state.redeemLicenseKey(code);
      await widget.state.refreshBillingStatus();
      if (mounted) {
        setState(() => _ok = msg);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _err = e.toString().replaceFirst('Exception: ', ''));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _restore() async {
    setState(() {
      _busy = true;
      _err = '';
      _ok = '';
    });
    try {
      final res = await widget.state.restorePurchases(licenseKey: _keyCtrl.text.trim());
      if (mounted) {
        setState(() {
          if (res.restored) {
            _ok = res.message;
          } else {
            _err = res.message;
          }
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() => _err = e.toString().replaceFirst('Exception: ', ''));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deactivateSeat(String keyCode) async {
    setState(() {
      _busy = true;
      _err = '';
      _ok = '';
    });
    try {
      final msg = await widget.state.deactivateLicenseSeat(keyCode);
      if (mounted) {
        setState(() => _ok = msg);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _err = e.toString().replaceFirst('Exception: ', ''));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _buyViaStore() async {
    setState(() {
      _busy = true;
      _err = '';
      _ok = '';
    });
    widget.state.storeBilling.onStatusMessage = (msg, {bool isError = false}) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        if (isError) {
          _err = msg;
        } else {
          _ok = msg;
        }
      });
    };
    try {
      await widget.state.startStorePurchase(_selectedTier);
      if (mounted) {
        setState(() => _busy = false);
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _err = e.toString().replaceFirst('Exception: ', '');
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.state,
      builder: (context, _) {
        final cfg = widget.state.remoteConfig;
        final isPro = widget.state.user?.isPro == true;
        final isCompFree = widget.state.user?.isCompFree == true;
        final paymentsFrozen = cfg.paymentsFrozen;
        final storeIapOpen = widget.state.isStoreIapEnabledForDevice;
        final webCheckoutOpen = cfg.webCheckoutEnabled && !paymentsFrozen;
        final checkoutUrl = webCheckoutOpen ? cfg.checkoutUrlForTier(_selectedTier).trim() : '';
        final contactUrl = cfg.proContactUrl.trim();
        final isAndroid = !kIsWeb && defaultTargetPlatform == TargetPlatform.android;
        final plans = [
          (
            id: 'monthly',
            label: 'شهري',
            price: cfg.proPriceMonthlyLabel,
            sub: '3 أجهزة',
            badge: '',
          ),
          (
            id: 'yearly',
            label: 'سنوي',
            price: cfg.proPriceYearlyLabel,
            sub: '3 أجهزة',
            badge: 'الأوفر 44%',
          ),
          (
            id: 'lifetime',
            label: 'مدى الحياة',
            price: cfg.proPriceLifetimeLabel,
            sub: 'دفعة واحدة',
            badge: 'VIP',
          ),
          (
            id: 'b2b',
            label: 'المساجد B2B',
            price: cfg.proPriceB2bLabel,
            sub: '5 أجهزة',
            badge: 'مؤسسات',
          ),
        ];

        return Padding(
          padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
          child: ClipRRect(
            borderRadius: const BorderRadius.vertical(top: Radius.circular(30)),
            child: BackdropFilter(
              filter: ImageFilter.blur(sigmaX: 24, sigmaY: 24),
              child: Container(
                decoration: BoxDecoration(
                  borderRadius: const BorderRadius.vertical(top: Radius.circular(30)),
                  gradient: LinearGradient(
                    begin: Alignment.topRight,
                    end: Alignment.bottomLeft,
                    colors: [
                      const Color(0xFF134E38).withValues(alpha: 0.94),
                      const Color(0xFF072118).withValues(alpha: 0.96),
                      NaqaaColors.deepForest.withValues(alpha: 0.98),
                    ],
                  ),
                  border: Border.all(
                      color: NaqaaColors.gold.withValues(alpha: 0.52), width: 1.2),
                ),
                child: SingleChildScrollView(
                  padding: const EdgeInsets.fromLTRB(22, 14, 22, 28),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Center(
                        child: Container(
                          width: 48,
                          height: 4,
                          decoration: BoxDecoration(
                            gradient: NaqaaColors.goldGradient,
                            borderRadius: BorderRadius.circular(999),
                          ),
                        ),
                      ),
                      const SizedBox(height: 16),
                      const Row(
                        children: [
                          NaqaaLogoBadge(size: 54),
                          SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'نقاء برو · VIP Studio',
                                  style: TextStyle(
                                    color: Colors.white,
                                    fontSize: 19.5,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                                Text(
                                  'بلا إعلانات · بلا حسابات · تفعيل فوري على أجهزتك',
                                  style: TextStyle(color: NaqaaColors.goldSoft, fontSize: 12),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 14),
                      CinematicGlassCard(
                        forceDark: true,
                        borderRadius: 16,
                        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                        child: Column(
                          children: [
                            for (final f in [
                              (
                                'معالجات يومية غير محدودة (المجاني ${cfg.freeDailyQuota}/يوم)',
                                Icons.all_inclusive_rounded
                              ),
                              ('تصدير استوديو فائق 320 kbps + أولوية معالجة', Icons.high_quality_rounded),
                              ('تسمية السور وعزل الفاتحة بالذكاء الهجين AI', Icons.auto_awesome_rounded),
                              (
                                cfg.freeRetentionDays > 0
                                    ? 'حفظ سحابي طويل وأوفلاين بلا حد (المجاني ${cfg.freeOfflineLimit} تلاوات)'
                                    : 'حفظ سحابي وأوفلاين غير محدود للتلاوات',
                                Icons.cloud_done_rounded
                              ),
                            ])
                              Padding(
                                padding: const EdgeInsets.symmetric(vertical: 4),
                                child: Row(
                                  children: [
                                    Icon(f.$2, color: NaqaaColors.emeraldMint, size: 17),
                                    const SizedBox(width: 9),
                                    Expanded(
                                      child: Text(
                                        f.$1,
                                        style: const TextStyle(color: Colors.white, fontSize: 12.5),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 14),
                      GridView.count(
                        shrinkWrap: true,
                        physics: const NeverScrollableScrollPhysics(),
                        crossAxisCount: 2,
                        mainAxisSpacing: 8,
                        crossAxisSpacing: 8,
                        childAspectRatio: 1.95,
                        children: plans.map((p) {
                          final active = _selectedTier == p.id;
                          return GestureDetector(
                            onTap: () => setState(() => _selectedTier = p.id),
                            child: _PlanCard(
                              label: p.label,
                              price: p.price,
                              sub: p.sub,
                              badge: p.badge,
                              highlighted: active,
                            ),
                          );
                        }).toList(),
                      ),
                      if (paymentsFrozen) ...[
                        const SizedBox(height: 12),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(14),
                            color: Colors.teal.withValues(alpha: 0.18),
                            border: Border.all(color: NaqaaColors.emeraldMint.withValues(alpha: 0.4)),
                          ),
                          child: const Text(
                            'المدفوعات متوقفة مؤقتاً من لوحة التحكم — استمتع بالتطبيق بدون حواجز دفع.',
                            textAlign: TextAlign.center,
                            style: TextStyle(color: NaqaaColors.emeraldMint, fontSize: 12, fontWeight: FontWeight.w700),
                          ),
                        ),
                      ],
                      if (storeIapOpen || checkoutUrl.isNotEmpty || contactUrl.isNotEmpty) ...[
                        const SizedBox(height: 14),
                        if (storeIapOpen) ...[
                          SizedBox(
                            height: 48,
                            child: FilledButton.icon(
                              style: FilledButton.styleFrom(
                                backgroundColor: NaqaaColors.emeraldBright,
                                foregroundColor: Colors.white,
                              ),
                              onPressed: _busy ? null : _buyViaStore,
                              icon: const Icon(Icons.verified_user_rounded),
                              label: Text(
                                isAndroid
                                    ? 'اشترك عبر Google Play'
                                    : 'اشترك عبر App Store',
                                style: const TextStyle(fontWeight: FontWeight.w800),
                              ),
                            ),
                          ),
                          const SizedBox(height: 8),
                        ],
                        Row(
                          children: [
                            if (checkoutUrl.isNotEmpty)
                              Expanded(
                                child: FilledButton.icon(
                                  style: FilledButton.styleFrom(
                                    backgroundColor: NaqaaColors.emeraldBright,
                                    padding: const EdgeInsets.symmetric(vertical: 13),
                                  ),
                                  onPressed: () => widget.state.openExternalUrl(checkoutUrl),
                                  icon: const Icon(Icons.shopping_bag_outlined, color: Colors.white),
                                  label: const Text('اشترك واحصل على الرمز',
                                      style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800)),
                                ),
                              ),
                            if (checkoutUrl.isNotEmpty && contactUrl.isNotEmpty)
                              const SizedBox(width: 8),
                            if (contactUrl.isNotEmpty)
                              Expanded(
                                child: OutlinedButton.icon(
                                  style: OutlinedButton.styleFrom(
                                    foregroundColor: NaqaaColors.goldSoft,
                                    side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.45)),
                                    padding: const EdgeInsets.symmetric(vertical: 13),
                                  ),
                                  onPressed: () => widget.state.openExternalUrl(contactUrl),
                                  icon: const Icon(Icons.support_agent_rounded),
                                  label: const Text('رخصة مسجد / دعم'),
                                ),
                              ),
                          ],
                        ),
                      ],
                      if (isPro) ...[
                        const SizedBox(height: 14),
                        CinematicGlassCard(
                          forceDark: true,
                          highlighted: true,
                          borderRadius: 15,
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Row(
                                mainAxisAlignment: MainAxisAlignment.center,
                                children: [
                                  Icon(
                                    isCompFree ? Icons.card_giftcard_rounded : Icons.verified_rounded,
                                    color: NaqaaColors.emeraldMint,
                                  ),
                                  const SizedBox(width: 8),
                                  Flexible(
                                    child: Text(
                                      isCompFree
                                          ? 'تم منحك باقة نقاء برو VIP مجاناً من الإدارة ✓'
                                          : widget.state.vipDaysRemaining != null
                                              ? 'باقة نقاء برو VIP فعّالة (متبقي ${widget.state.vipDaysRemaining} يوم) ✓'
                                              : 'باقة نقاء برو VIP مفعّلة على هذا الجهاز ✓',
                                      style: const TextStyle(
                                        color: NaqaaColors.emeraldMint,
                                        fontWeight: FontWeight.w800,
                                        fontSize: 12.5,
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                              for (final lic in widget.state.boundLicenses) ...[
                                const SizedBox(height: 8),
                                Row(
                                  children: [
                                    Expanded(
                                      child: Text(
                                        '${lic['key_code']} (${lic['redeemed_count']}/${lic['max_devices']} أجهزة)',
                                        style: const TextStyle(
                                          color: NaqaaColors.goldSoft,
                                          fontSize: 11.5,
                                          fontWeight: FontWeight.w700,
                                        ),
                                      ),
                                    ),
                                    TextButton(
                                      onPressed: _busy
                                          ? null
                                          : () => _deactivateSeat((lic['key_code'] ?? '').toString()),
                                      child: const Text(
                                        'تحرير مقعد الجهاز',
                                        style: TextStyle(color: Color(0xFFFFB4B0), fontSize: 11),
                                      ),
                                    ),
                                  ],
                                ),
                              ],
                            ],
                          ),
                        ),
                      ],
                      const SizedBox(height: 14),
                      TextField(
                        controller: _keyCtrl,
                        textAlign: TextAlign.center,
                        style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700),
                        decoration: InputDecoration(
                          labelText: 'هل لديك مفتاح ترخيص؟ (NQ-PRO-XXXX-...)',
                          prefixIcon: const Icon(Icons.key_rounded, color: NaqaaColors.gold),
                          suffixIcon: IconButton(
                            tooltip: 'لصق من الحافظة',
                            onPressed: _pasteClipboard,
                            icon: const Icon(Icons.content_paste_rounded, color: NaqaaColors.goldSoft, size: 18),
                          ),
                        ),
                      ),
                      if (_err.isNotEmpty) ...[
                        const SizedBox(height: 8),
                        Text(_err, style: const TextStyle(color: Color(0xFFFFB4B0), fontSize: 12)),
                      ],
                      if (_ok.isNotEmpty) ...[
                        const SizedBox(height: 8),
                        Text(
                          _ok,
                          style: const TextStyle(
                            color: NaqaaColors.emeraldMint,
                            fontSize: 12.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ],
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            flex: 3,
                            child: SizedBox(
                              height: 48,
                              child: FilledButton(
                                style: FilledButton.styleFrom(
                                  backgroundColor: NaqaaColors.gold,
                                  foregroundColor: Colors.black,
                                ),
                                onPressed: _busy ? null : _redeem,
                                child: Text(
                                  _busy ? 'جاري التحقق...' : 'تفعيل مفتاح الترخيص',
                                  style: const TextStyle(fontWeight: FontWeight.w800),
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            flex: 2,
                            child: SizedBox(
                              height: 48,
                              child: OutlinedButton(
                                style: OutlinedButton.styleFrom(
                                  foregroundColor: NaqaaColors.goldSoft,
                                  side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.45)),
                                ),
                                onPressed: _busy ? null : _restore,
                                child: const Text(
                                  'استعادة المشتريات',
                                  textAlign: TextAlign.center,
                                  style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

class _PlanCard extends StatelessWidget {
  final String label;
  final String price;
  final String sub;
  final String badge;
  final bool highlighted;

  const _PlanCard({
    required this.label,
    required this.price,
    required this.sub,
    required this.badge,
    required this.highlighted,
  });

  @override
  Widget build(BuildContext context) {
    return AnimatedContainer(
      duration: const Duration(milliseconds: 180),
      padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 10),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(15),
        gradient: highlighted
            ? LinearGradient(
                colors: [
                  NaqaaColors.emerald.withValues(alpha: 0.46),
                  const Color(0xFF0A3224).withValues(alpha: 0.85),
                ],
              )
            : null,
        color: highlighted ? null : Colors.white.withValues(alpha: 0.05),
        border: Border.all(
          color: highlighted
              ? NaqaaColors.gold
              : NaqaaColors.gold.withValues(alpha: 0.22),
          width: highlighted ? 1.5 : 1,
        ),
      ),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Text(
                label,
                style: TextStyle(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w800,
                  color: highlighted ? NaqaaColors.goldSoft : NaqaaColors.textMutedDark,
                ),
              ),
              if (badge.isNotEmpty) ...[
                const SizedBox(width: 5),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(6),
                    color: NaqaaColors.gold.withValues(alpha: 0.24),
                  ),
                  child: Text(
                    badge,
                    style: const TextStyle(
                      fontSize: 9,
                      fontWeight: FontWeight.w800,
                      color: NaqaaColors.goldSoft,
                    ),
                  ),
                ),
              ],
            ],
          ),
          const SizedBox(height: 3),
          Text(
            price,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontSize: 12.5,
              fontWeight: FontWeight.w800,
              color: Colors.white,
            ),
          ),
          Text(
            sub,
            style: const TextStyle(fontSize: 10, color: NaqaaColors.textMutedDark),
          ),
        ],
      ),
    );
  }
}
