import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../core/theme.dart';

class GlowingProgressRing extends StatelessWidget {
  final double percent; // 0..100
  final double size;
  final String title;
  final String subtitle;

  const GlowingProgressRing({
    super.key,
    required this.percent,
    this.size = 186,
    this.title = '',
    this.subtitle = '',
  });

  @override
  Widget build(BuildContext context) {
    final target = percent.clamp(0.0, 100.0);
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0.0, end: target),
      duration: const Duration(milliseconds: 900),
      curve: Curves.easeOutCubic,
      builder: (context, animated, _) {
        return SizedBox(
          width: size,
          height: size,
          child: Stack(
            alignment: Alignment.center,
            children: [
              Container(
                width: size * 0.86,
                height: size * 0.86,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  boxShadow: [
                    BoxShadow(
                      color: NaqaaColors.emeraldBright.withValues(alpha: 0.28),
                      blurRadius: 38,
                      spreadRadius: 6,
                    ),
                    BoxShadow(
                      color: NaqaaColors.gold.withValues(alpha: 0.12),
                      blurRadius: 22,
                    ),
                  ],
                ),
              ),
              CustomPaint(
                size: Size(size, size),
                painter: _RingPainter(animated / 100.0),
              ),
              Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    '${animated.round()}%',
                    style: TextStyle(
                      fontSize: size * 0.21,
                      fontWeight: FontWeight.w800,
                      color: Colors.white,
                      height: 1.05,
                    ),
                  ),
                  if (title.isNotEmpty) ...[
                    const SizedBox(height: 4),
                    Text(
                      title,
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                        color: NaqaaColors.goldSoft,
                      ),
                    ),
                  ],
                  if (subtitle.isNotEmpty)
                    ConstrainedBox(
                      constraints: BoxConstraints(maxWidth: size * 0.68),
                      child: Text(
                        subtitle,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 11,
                          color: NaqaaColors.textMutedDark,
                        ),
                      ),
                    ),
                ],
              ),
            ],
          ),
        );
      },
    );
  }
}

class _RingPainter extends CustomPainter {
  final double fraction;
  _RingPainter(this.fraction);

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height / 2);
    final radius = size.width * 0.42;

    // Precision acoustic dial tick marks around the exterior ring
    final tickPaint = Paint()
      ..color = NaqaaColors.gold.withValues(alpha: 0.25)
      ..strokeWidth = 1.2
      ..strokeCap = StrokeCap.round;
    const ticks = 36;
    for (int i = 0; i < ticks; i++) {
      final a = (i / ticks) * 2 * math.pi - math.pi / 2;
      final rIn = radius + 9;
      final rOut = radius + (i % 3 == 0 ? 15 : 12);
      canvas.drawLine(
        Offset(center.dx + math.cos(a) * rIn, center.dy + math.sin(a) * rIn),
        Offset(center.dx + math.cos(a) * rOut, center.dy + math.sin(a) * rOut),
        tickPaint,
      );
    }

    final trackPaint = Paint()
      ..color = Colors.white.withValues(alpha: 0.11)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 11.5;
    canvas.drawCircle(center, radius, trackPaint);

    final innerRing = Paint()
      ..color = NaqaaColors.gold.withValues(alpha: 0.24)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.3;
    canvas.drawCircle(center, radius - 12, innerRing);

    final sweep = 2 * math.pi * fraction;
    if (sweep > 0.01) {
      final arcPaint = Paint()
        ..shader = const SweepGradient(
          startAngle: -math.pi / 2,
          endAngle: 1.5 * math.pi,
          colors: [
            NaqaaColors.emeraldBright,
            NaqaaColors.goldSoft,
            NaqaaColors.emeraldBright,
          ],
        ).createShader(Rect.fromCircle(center: center, radius: radius))
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round
        ..strokeWidth = 11.5;

      canvas.drawArc(
        Rect.fromCircle(center: center, radius: radius),
        -math.pi / 2,
        sweep,
        false,
        arcPaint,
      );

      // Glowing specular head orb
      final headAngle = -math.pi / 2 + sweep;
      final hx = center.dx + math.cos(headAngle) * radius;
      final hy = center.dy + math.sin(headAngle) * radius;
      canvas.drawCircle(
        Offset(hx, hy),
        6.5,
        Paint()..color = NaqaaColors.goldSoft.withValues(alpha: 0.45),
      );
      canvas.drawCircle(Offset(hx, hy), 3.6, Paint()..color = Colors.white);
    }
  }

  @override
  bool shouldRepaint(covariant _RingPainter oldDelegate) =>
      oldDelegate.fraction != fraction;
}
