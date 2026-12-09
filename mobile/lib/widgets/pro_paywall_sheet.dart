import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/theme.dart';
import 'islamic_patterns.dart';

Future<void> showProPaywallSheet(BuildContext context, NaqaaAppState state) {
  return showModalBottomSheet(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    builder: (ctx) => _ProPaywallSheet(state: state),
  );
}

class _ProPaywallSheet extends StatefulWidget {
  final NaqaaAppState state;
  const _ProPaywallSheet({required this.state});

  @override
  State<_ProPaywallSheet> createState() => _ProPaywallSheetState();
}

class _ProPaywallSheetState extends State<_ProPaywallSheet> {
  final _keyCtrl = TextEditingController();
  bool _busy = false;
  String _err = '';
  String _ok = '';

  @override
  void dispose() {
    _keyCtrl.dispose();
    super.dispose();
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

  @override
  Widget build(BuildContext context) {
    final cfg = widget.state.remoteConfig;
    final isPro = widget.state.user?.isPro == true;
    final checkoutUrl = cfg.proCheckoutUrl.trim();
    final contactUrl = cfg.proContactUrl.trim();

    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
      child: Container(
        decoration: BoxDecoration(
          borderRadius: const BorderRadius.vertical(top: Radius.circular(28)),
          gradient: const LinearGradient(
            begin: Alignment.topRight,
            end: Alignment.bottomLeft,
            colors: [Color(0xFF0F402E), Color(0xFF072118), NaqaaColors.deepForest],
          ),
          border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.45)),
        ),
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(22, 16, 22, 28),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Center(
                child: Container(
                  width: 44,
                  height: 4,
                  decoration: BoxDecoration(
                    color: NaqaaColors.gold.withValues(alpha: 0.45),
                    borderRadius: BorderRadius.circular(999),
                  ),
                ),
              ),
              const SizedBox(height: 16),
              const Row(
                children: [
                  NaqaaLogoBadge(size: 52),
                  SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'نقاء برو · VIP Studio',
                          style: TextStyle(
                            color: Colors.white,
                            fontSize: 19,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        Text(
                          'قوة معالجة كاملة للقرّاء والمساجد والاستوديوهات',
                          style: TextStyle(color: NaqaaColors.goldSoft, fontSize: 12),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              for (final f in [
                (
                  'معالجات يومية غير محدودة (بدل ${cfg.freeDailyQuota}/يوم)',
                  Icons.all_inclusive_rounded
                ),
                ('تصدير جودة الاستوديو الفائقة 320 kbps', Icons.high_quality_rounded),
                ('تسمية السور وعزل الفاتحة بالذكاء الهجين AI', Icons.auto_awesome_rounded),
                (
                  cfg.freeRetentionDays > 0
                      ? 'أرشفة سحابية طويلة + حفظ أوفلاين بلا حد (المجاني ${cfg.freeOfflineLimit})'
                      : 'أولوية قصوى على الخادم وحفظ أوفلاين بلا حد',
                  Icons.cloud_done_rounded
                ),
              ])
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 5),
                  child: Row(
                    children: [
                      Icon(f.$2, color: NaqaaColors.emeraldMint, size: 18),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          f.$1,
                          style: const TextStyle(color: Colors.white, fontSize: 13),
                        ),
                      ),
                    ],
                  ),
                ),
              const SizedBox(height: 16),
              Row(
                children: [
                  Expanded(
                    child: _PlanCard(
                      label: 'شهري',
                      price: cfg.proPriceMonthlyLabel,
                      highlighted: false,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: _PlanCard(
                      label: 'سنوي (الأوفر)',
                      price: cfg.proPriceYearlyLabel,
                      highlighted: true,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: _PlanCard(
                      label: 'مدى الحياة',
                      price: cfg.proPriceLifetimeLabel,
                      highlighted: false,
                    ),
                  ),
                ],
              ),
              if (checkoutUrl.isNotEmpty || contactUrl.isNotEmpty) ...[
                const SizedBox(height: 14),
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
                          label: const Text('تواصل للحصول على رخصة'),
                        ),
                      ),
                  ],
                ),
              ],
              const SizedBox(height: 16),
              if (isPro)
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(14),
                    color: NaqaaColors.emerald.withValues(alpha: 0.25),
                    border: Border.all(color: NaqaaColors.emeraldMint.withValues(alpha: 0.5)),
                  ),
                  child: const Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Icon(Icons.verified_rounded, color: NaqaaColors.emeraldMint),
                      SizedBox(width: 8),
                      Text(
                        'باقة نقاء برو VIP مفعّلة على هذا الجهاز ✓',
                        style: TextStyle(
                          color: NaqaaColors.emeraldMint,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ],
                  ),
                ),
              const SizedBox(height: 12),
              TextField(
                controller: _keyCtrl,
                textAlign: TextAlign.center,
                style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700),
                decoration: const InputDecoration(
                  labelText: 'هل لديك مفتاح ترخيص؟ (NQ-PRO-XXXX-...)',
                  prefixIcon: Icon(Icons.key_rounded, color: NaqaaColors.gold),
                ),
              ),
              if (_err.isNotEmpty) ...[
                const SizedBox(height: 8),
                Text(_err, style: const TextStyle(color: Color(0xFFFFB4B0), fontSize: 12)),
              ],
              if (_ok.isNotEmpty) ...[
                const SizedBox(height: 8),
                Text(_ok, style: const TextStyle(color: NaqaaColors.emeraldMint, fontSize: 12.5, fontWeight: FontWeight.w700)),
              ],
              const SizedBox(height: 12),
              SizedBox(
                height: 48,
                child: FilledButton(
                  style: FilledButton.styleFrom(
                    backgroundColor: NaqaaColors.gold,
                    foregroundColor: Colors.black,
                  ),
                  onPressed: _busy ? null : _redeem,
                  child: Text(
                    _busy ? 'جاري التحقق من المفتاح...' : 'تفعيل مفتاح الترخيص',
                    style: const TextStyle(fontWeight: FontWeight.w800),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _PlanCard extends StatelessWidget {
  final String label;
  final String price;
  final bool highlighted;

  const _PlanCard({
    required this.label,
    required this.price,
    required this.highlighted,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 6),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(14),
        color: highlighted
            ? NaqaaColors.emerald.withValues(alpha: 0.35)
            : Colors.white.withValues(alpha: 0.05),
        border: Border.all(
          color: highlighted
              ? NaqaaColors.gold
              : NaqaaColors.gold.withValues(alpha: 0.22),
          width: highlighted ? 1.5 : 1,
        ),
      ),
      child: Column(
        children: [
          Text(
            label,
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w800,
              color: highlighted ? NaqaaColors.goldSoft : NaqaaColors.textMutedDark,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            price,
            textAlign: TextAlign.center,
            style: const TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w800,
              color: Colors.white,
            ),
          ),
        ],
      ),
    );
  }
}
