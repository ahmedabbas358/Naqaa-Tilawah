import 'package:flutter/material.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/islamic_patterns.dart';

class SplashOnboardingScreen extends StatefulWidget {
  final VoidCallback onComplete;
  const SplashOnboardingScreen({super.key, required this.onComplete});

  @override
  State<SplashOnboardingScreen> createState() => _SplashOnboardingScreenState();
}

class _SplashOnboardingScreenState extends State<SplashOnboardingScreen> {
  final PageController _pager = PageController();
  int _page = 0;

  static const _slides = [
    (
      icon: Icons.auto_awesome,
      title: 'استخراج ذكي للتلاوة الصافية',
      body: 'قص تلقائي لتكبيرات الانتقال والركوع والسجود بدقة التعلم الآلي مع الحفاظ على الخشوع.',
    ),
    (
      icon: Icons.content_cut_rounded,
      title: 'فصل الركعات وتقليم الفاتحة',
      body: 'استخرج سورة كل ركعة منفردة أو مدمجة، مع خيار الإبقاء على الفاتحة أو إزالتها تلقائياً.',
    ),
    (
      icon: Icons.graphic_eq_rounded,
      title: 'تنقية صوتية ومشغّل بالفواصل',
      body: 'إزالة ضجيج المكيف وموازنة مستوى الصوت مع مشغّل متقدّم للتنقل بين الركعات ومؤقت نوم.',
    ),
    (
      icon: Icons.bookmark_added_rounded,
      title: 'حفظ ومراجعة بلا إنترنت (A-B)',
      body: 'سحب يوتيوب من جهازك مباشرة، وحفظ التلاوات أوفلاين مع تكرار المقاطع وإشارات الحفظ.',
    ),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: CinematicAuroraBackdrop(
        forceDark: true,
        child: SafeArea(
          child: Stack(
            children: [
              Positioned(
                left: 0,
                right: 0,
                bottom: 0,
                child: MosqueSkylineWatermark(
                  height: 165,
                  color: NaqaaColors.emeraldBright.withValues(alpha: 0.14),
                ),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 16),
                child: Column(
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(999),
                            color: NaqaaColors.gold.withValues(alpha: 0.14),
                            border: Border.all(
                              color: NaqaaColors.gold.withValues(alpha: 0.32),
                            ),
                          ),
                          child: Text(
                            '${_page + 1} / ${_slides.length}',
                            style: const TextStyle(
                              color: NaqaaColors.goldSoft,
                              fontSize: 11.5,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                        TextButton(
                          onPressed: widget.onComplete,
                          child: const Text(
                            'تخطي',
                            style: TextStyle(color: NaqaaColors.textMutedDark),
                          ),
                        ),
                      ],
                    ),
                    const Spacer(),
                    const StaggeredReveal(
                      index: 0,
                      beginOffset: Offset(0, -14),
                      child: NaqaaLogoBadge(size: 112),
                    ),
                    const SizedBox(height: 20),
                    const StaggeredReveal(
                      index: 1,
                      child: Column(
                        children: [
                          Text(
                            'نقاء التلاوة',
                            style: TextStyle(
                              fontSize: 31,
                              fontWeight: FontWeight.w800,
                              color: Colors.white,
                            ),
                          ),
                          SizedBox(height: 2),
                          Text(
                            'Naqaa Tilawah · معاً نحو تلاوة أصفى',
                            style: TextStyle(
                              fontSize: 13,
                              color: NaqaaColors.goldSoft,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 28),
                    StaggeredReveal(
                      index: 2,
                      child: SizedBox(
                        height: 176,
                        child: PageView.builder(
                          controller: _pager,
                          itemCount: _slides.length,
                          onPageChanged: (i) => setState(() => _page = i),
                          itemBuilder: (_, i) {
                            final s = _slides[i];
                            return Container(
                              margin: const EdgeInsets.symmetric(horizontal: 6),
                              padding: const EdgeInsets.all(20),
                              decoration: BoxDecoration(
                                borderRadius: BorderRadius.circular(24),
                                gradient: LinearGradient(
                                  begin: Alignment.topRight,
                                  end: Alignment.bottomLeft,
                                  colors: [
                                    Colors.white.withValues(alpha: 0.09),
                                    Colors.white.withValues(alpha: 0.03),
                                  ],
                                ),
                                border: Border.all(
                                  color: NaqaaColors.gold.withValues(alpha: 0.30),
                                ),
                              ),
                              child: Column(
                                mainAxisAlignment: MainAxisAlignment.center,
                                children: [
                                  Container(
                                    padding: const EdgeInsets.all(11),
                                    decoration: BoxDecoration(
                                      shape: BoxShape.circle,
                                      gradient: LinearGradient(
                                        colors: [
                                          NaqaaColors.gold.withValues(alpha: 0.24),
                                          NaqaaColors.emerald.withValues(alpha: 0.22),
                                        ],
                                      ),
                                      border: Border.all(
                                        color: NaqaaColors.gold.withValues(alpha: 0.42),
                                      ),
                                    ),
                                    child: Icon(s.icon, color: NaqaaColors.goldSoft, size: 28),
                                  ),
                                  const SizedBox(height: 10),
                                  Text(
                                    s.title,
                                    textAlign: TextAlign.center,
                                    style: const TextStyle(
                                      color: Colors.white,
                                      fontSize: 16,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                  const SizedBox(height: 6),
                                  Text(
                                    s.body,
                                    textAlign: TextAlign.center,
                                    style: const TextStyle(
                                      color: NaqaaColors.textMutedDark,
                                      fontSize: 12.5,
                                      height: 1.5,
                                    ),
                                  ),
                                ],
                              ),
                            );
                          },
                        ),
                      ),
                    ),
                    const SizedBox(height: 16),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: List.generate(_slides.length, (i) {
                        final active = i == _page;
                        return AnimatedContainer(
                          duration: const Duration(milliseconds: 240),
                          margin: const EdgeInsets.symmetric(horizontal: 4),
                          width: active ? 28 : 8,
                          height: 8,
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(8),
                            color: active ? NaqaaColors.gold : Colors.white24,
                          ),
                        );
                      }),
                    ),
                    const Spacer(),
                    StaggeredReveal(
                      index: 3,
                      child: CinematicTapScale(
                        onTap: () {
                          if (_page < _slides.length - 1) {
                            _pager.nextPage(
                              duration: const Duration(milliseconds: 300),
                              curve: Curves.easeOutCubic,
                            );
                          } else {
                            widget.onComplete();
                          }
                        },
                        child: Container(
                          width: double.infinity,
                          height: 54,
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(18),
                            gradient: NaqaaColors.actionGradient,
                            border: Border.all(
                                color: NaqaaColors.goldSoft.withValues(alpha: 0.48)),
                            boxShadow: [
                              BoxShadow(
                                color: NaqaaColors.emeraldBright.withValues(alpha: 0.38),
                                blurRadius: 20,
                                offset: const Offset(0, 6),
                              ),
                            ],
                          ),
                          child: Center(
                            child: Text(
                              _page < _slides.length - 1 ? 'التالي' : 'ابدأ الآن ←',
                              style: const TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.w800,
                                color: Colors.white,
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
