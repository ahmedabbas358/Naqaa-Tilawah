import 'dart:math' as math;
import 'dart:ui';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../core/theme.dart';
import 'islamic_patterns.dart';

/// Smooth slide + fade + gentle scale entrance that settles cleanly for crisp 60fps UX.
class StaggeredReveal extends StatelessWidget {
  final Widget child;
  final int index;
  final Offset beginOffset;

  const StaggeredReveal({
    super.key,
    required this.child,
    this.index = 0,
    this.beginOffset = const Offset(0, 18),
  });

  @override
  Widget build(BuildContext context) {
    final delayMs = (index * 55).clamp(0, 380);
    final totalMs = 360 + delayMs;
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0.0, end: 1.0),
      duration: Duration(milliseconds: totalMs),
      curve: Curves.easeOutCubic,
      builder: (context, t, childWidget) {
        final threshold = delayMs / totalMs;
        final localT = t <= threshold ? 0.0 : ((t - threshold) / (1.0 - threshold)).clamp(0.0, 1.0);
        final eased = Curves.easeOutCubic.transform(localT);
        return Opacity(
          opacity: eased,
          child: Transform.translate(
            offset: Offset(
              beginOffset.dx * (1.0 - eased),
              beginOffset.dy * (1.0 - eased),
            ),
            child: Transform.scale(
              scale: 0.97 + 0.03 * eased,
              child: childWidget,
            ),
          ),
        );
      },
      child: child,
    );
  }
}

/// Tactile springy scale button wrapper with subtle haptic feedback.
class CinematicTapScale extends StatefulWidget {
  final Widget child;
  final VoidCallback? onTap;
  final BorderRadius? borderRadius;

  const CinematicTapScale({
    super.key,
    required this.child,
    this.onTap,
    this.borderRadius,
  });

  @override
  State<CinematicTapScale> createState() => _CinematicTapScaleState();
}

class _CinematicTapScaleState extends State<CinematicTapScale> {
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTapDown: widget.onTap == null ? null : (_) => setState(() => _pressed = true),
      onTapUp: widget.onTap == null
          ? null
          : (_) {
              setState(() => _pressed = false);
              HapticFeedback.selectionClick();
              widget.onTap?.call();
            },
      onTapCancel: () => setState(() => _pressed = false),
      child: AnimatedScale(
        scale: _pressed ? 0.968 : 1.0,
        duration: const Duration(milliseconds: 130),
        curve: Curves.easeOut,
        child: widget.child,
      ),
    );
  }
}

/// Cinematic multi-halo aurora gradient + volumetric spotlighting + geometric Islamic lattice.
class CinematicAuroraBackdrop extends StatelessWidget {
  final Widget child;
  final bool forceDark;
  final bool cinemaLighting;

  const CinematicAuroraBackdrop({
    super.key,
    required this.child,
    this.forceDark = false,
    this.cinemaLighting = true,
  });

  @override
  Widget build(BuildContext context) {
    final dark = forceDark || Theme.of(context).brightness == Brightness.dark;
    return Container(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topRight,
          end: Alignment.bottomLeft,
          colors: dark
              ? const [Color(0xFF0A3425), Color(0xFF041710), Color(0xFF020B08)]
              : const [Color(0xFFFBF8F1), Color(0xFFF3EEE0), Color(0xFFE9E2CE)],
        ),
      ),
      child: Stack(
        children: [
          if (cinemaLighting) ...[
            // Top-right emerald cinema key light
            Positioned(
              top: -95,
              right: -70,
              child: IgnorePointer(
                child: Container(
                  width: 320,
                  height: 320,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    gradient: RadialGradient(
                      colors: [
                        NaqaaColors.emeraldBright.withValues(alpha: dark ? 0.22 : 0.10),
                        NaqaaColors.emerald.withValues(alpha: dark ? 0.08 : 0.03),
                        Colors.transparent,
                      ],
                    ),
                  ),
                ),
              ),
            ),
            // Top-left warm royal gold rim glow
            Positioned(
              top: -40,
              left: -80,
              child: IgnorePointer(
                child: Container(
                  width: 240,
                  height: 240,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    gradient: RadialGradient(
                      colors: [
                        NaqaaColors.gold.withValues(alpha: dark ? 0.14 : 0.09),
                        Colors.transparent,
                      ],
                    ),
                  ),
                ),
              ),
            ),
            // Bottom-left sanctuary bounce light
            Positioned(
              bottom: -85,
              left: -65,
              child: IgnorePointer(
                child: Container(
                  width: 290,
                  height: 290,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    gradient: RadialGradient(
                      colors: [
                        NaqaaColors.goldSoft.withValues(alpha: dark ? 0.11 : 0.07),
                        NaqaaColors.emeraldMint.withValues(alpha: dark ? 0.05 : 0.02),
                        Colors.transparent,
                      ],
                    ),
                  ),
                ),
              ),
            ),
            // Hairline top cinema light beam
            Positioned(
              top: 0,
              left: 0,
              right: 0,
              child: IgnorePointer(
                child: Container(
                  height: 1.4,
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      colors: [
                        Colors.transparent,
                        NaqaaColors.goldSoft.withValues(alpha: dark ? 0.45 : 0.25),
                        NaqaaColors.emeraldMint.withValues(alpha: dark ? 0.38 : 0.20),
                        Colors.transparent,
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
          Positioned.fill(
            child: IgnorePointer(
              child: CustomPaint(
                painter: IslamicStarLatticePainter(
                  color: (dark ? NaqaaColors.gold : NaqaaColors.emerald)
                      .withValues(alpha: dark ? 0.048 : 0.036),
                ),
              ),
            ),
          ),
          child,
        ],
      ),
    );
  }
}

/// True frosted glassmorphic panel with BackdropFilter blur, specular top highlight, and ambient glow.
class CinematicGlassCard extends StatelessWidget {
  final Widget child;
  final EdgeInsetsGeometry padding;
  final double borderRadius;
  final double blurSigma;
  final bool highlighted;
  final bool forceDark;
  final Color? glowColor;

  const CinematicGlassCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(14),
    this.borderRadius = 20,
    this.blurSigma = 16,
    this.highlighted = false,
    this.forceDark = false,
    this.glowColor,
  });

  @override
  Widget build(BuildContext context) {
    final dark = forceDark || Theme.of(context).brightness == Brightness.dark;
    final radius = BorderRadius.circular(borderRadius);
    final accent = glowColor ?? (highlighted ? NaqaaColors.gold : NaqaaColors.emeraldBright);

    return Container(
      decoration: BoxDecoration(
        borderRadius: radius,
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: dark ? 0.36 : 0.08),
            blurRadius: 22,
            offset: const Offset(0, 10),
          ),
          if (highlighted)
            BoxShadow(
              color: accent.withValues(alpha: dark ? 0.22 : 0.12),
              blurRadius: 24,
              spreadRadius: -4,
            ),
        ],
      ),
      child: ClipRRect(
        borderRadius: radius,
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: blurSigma, sigmaY: blurSigma),
          child: Container(
            padding: padding,
            decoration: BoxDecoration(
              borderRadius: radius,
              gradient: LinearGradient(
                begin: Alignment.topRight,
                end: Alignment.bottomLeft,
                colors: dark
                    ? [
                        (highlighted ? const Color(0xFF144B37) : const Color(0xFF0E3426))
                            .withValues(alpha: 0.78),
                        const Color(0xFF051811).withValues(alpha: 0.86),
                      ]
                    : [
                        Colors.white.withValues(alpha: 0.84),
                        const Color(0xFFF6F1E5).withValues(alpha: 0.90),
                      ],
              ),
              border: Border.all(
                color: highlighted
                    ? NaqaaColors.gold.withValues(alpha: dark ? 0.52 : 0.42)
                    : (dark
                        ? NaqaaColors.goldSoft.withValues(alpha: 0.18)
                        : NaqaaColors.emerald.withValues(alpha: 0.16)),
                width: highlighted ? 1.25 : 0.95,
              ),
            ),
            child: Stack(
              children: [
                Positioned(
                  top: 0,
                  left: 20,
                  right: 20,
                  child: Container(
                    height: 1.1,
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        colors: [
                          Colors.transparent,
                          (highlighted ? NaqaaColors.goldSoft : NaqaaColors.emeraldMint)
                              .withValues(alpha: dark ? 0.55 : 0.35),
                          Colors.transparent,
                        ],
                      ),
                    ),
                  ),
                ),
                child,
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Luminous horizontal hairline divider/progress strip for cinema bars and panels.
class LuminousLightStrip extends StatelessWidget {
  final double progress;
  final double height;

  const LuminousLightStrip({
    super.key,
    required this.progress,
    this.height = 4,
  });

  @override
  Widget build(BuildContext context) {
    final clamped = progress.clamp(0.0, 1.0);
    return LayoutBuilder(
      builder: (context, constraints) {
        final fillW = constraints.maxWidth * clamped;
        return Container(
          height: height,
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(999),
            color: Colors.white.withValues(alpha: 0.10),
          ),
          child: Align(
            alignment: AlignmentDirectional.centerStart,
            child: Container(
              width: fillW,
              height: height,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(999),
                gradient: const LinearGradient(
                  colors: [NaqaaColors.emeraldMint, NaqaaColors.gold, NaqaaColors.goldSoft],
                ),
                boxShadow: [
                  BoxShadow(
                    color: NaqaaColors.gold.withValues(alpha: 0.45),
                    blurRadius: 8,
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}

/// One-shot celebratory golden-emerald particle burst on results completion.
class CelebrationSparkles extends StatelessWidget {
  final double height;
  const CelebrationSparkles({super.key, this.height = 120});

  @override
  Widget build(BuildContext context) {
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0.0, end: 1.0),
      duration: const Duration(milliseconds: 1100),
      curve: Curves.easeOutCubic,
      builder: (context, t, _) {
        return SizedBox(
          height: height,
          width: double.infinity,
          child: CustomPaint(painter: _SparklesPainter(t)),
        );
      },
    );
  }
}

class _SparklesPainter extends CustomPainter {
  final double t;
  _SparklesPainter(this.t);

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height * 0.52);
    final opacity = (1.0 - (t * 0.65)).clamp(0.0, 1.0);
    final rng = math.Random(1447);

    for (int i = 0; i < 20; i++) {
      final angle = (i / 20.0) * 2 * math.pi + rng.nextDouble() * 0.25;
      final radius = (22 + rng.nextDouble() * 70) * t;
      final dx = center.dx + math.cos(angle) * radius * 1.35;
      final dy = center.dy + math.sin(angle) * radius * 0.72;
      final dotR = (3.6 - t * 1.5).clamp(1.2, 4.0);
      final paint = Paint()
        ..color = (i.isEven ? NaqaaColors.goldSoft : NaqaaColors.emeraldBright)
            .withValues(alpha: opacity);
      canvas.drawCircle(Offset(dx, dy), dotR, paint);
    }
  }

  @override
  bool shouldRepaint(covariant _SparklesPainter oldDelegate) => oldDelegate.t != t;
}

/// Smooth cinematic modal page transition combining slide, fade, and subtle scale.
Route<T> buildCinematicRoute<T>(Widget page) {
  return PageRouteBuilder<T>(
    transitionDuration: const Duration(milliseconds: 340),
    reverseTransitionDuration: const Duration(milliseconds: 280),
    pageBuilder: (_, _, _) => page,
    transitionsBuilder: (context, anim, secAnim, child) {
      final curved = CurvedAnimation(parent: anim, curve: Curves.easeOutCubic);
      return FadeTransition(
        opacity: curved,
        child: SlideTransition(
          position: Tween<Offset>(
            begin: const Offset(0, 0.04),
            end: Offset.zero,
          ).animate(curved),
      child: ScaleTransition(
        scale: Tween<double>(begin: 0.97, end: 1.0).animate(curved),
        child: child,
      ),
    ),
  );
},
);
}

/// 4-bar audio spectrum that animates smoothly ONLY while [active] is true,
/// remaining completely idle with zero active Ticker when paused or in tests.
class LiveEqualizerBars extends StatefulWidget {
  final bool active;
  final Color color;
  final double height;

  const LiveEqualizerBars({
    super.key,
    required this.active,
    this.color = NaqaaColors.goldSoft,
    this.height = 18,
  });

  @override
  State<LiveEqualizerBars> createState() => _LiveEqualizerBarsState();
}

class _LiveEqualizerBarsState extends State<LiveEqualizerBars>
    with SingleTickerProviderStateMixin {
  late final AnimationController _ctrl = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 900),
  );

  @override
  void initState() {
    super.initState();
    if (widget.active) _ctrl.repeat();
  }

  @override
  void didUpdateWidget(covariant LiveEqualizerBars oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.active && !_ctrl.isAnimating) {
      _ctrl.repeat();
    } else if (!widget.active && _ctrl.isAnimating) {
      _ctrl.stop();
    }
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _ctrl,
      builder: (_, _) {
        final phase = widget.active ? _ctrl.value * 2 * math.pi : 0.6;
        return SizedBox(
          height: widget.height,
          child: Row(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.end,
            children: List.generate(4, (i) {
              final factor = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(phase + i * 1.3));
              return Container(
                width: 3,
                height: (widget.height * factor).clamp(4.0, widget.height),
                margin: const EdgeInsets.symmetric(horizontal: 1.3),
                decoration: BoxDecoration(
                  color: widget.color,
                  borderRadius: BorderRadius.circular(2),
                ),
              );
            }),
          ),
        );
      },
    );
  }
}

