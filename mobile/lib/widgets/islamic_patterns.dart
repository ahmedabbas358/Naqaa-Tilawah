import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../core/theme.dart';

class NaqaaLogoBadge extends StatelessWidget {
  final double size;
  const NaqaaLogoBadge({super.key, this.size = 92});

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(size * 0.25),
        gradient: const RadialGradient(
          center: Alignment(0, -0.15),
          radius: 0.85,
          colors: [Color(0xFF17855B), Color(0xFF083222), Color(0xFF03120D)],
        ),
        border: Border.all(
          color: NaqaaColors.gold.withValues(alpha: 0.72),
          width: math.max(1.4, size * 0.022),
        ),
        boxShadow: [
          BoxShadow(
            color: NaqaaColors.emeraldBright.withValues(alpha: 0.38),
            blurRadius: 30,
            spreadRadius: 3,
          ),
          BoxShadow(
            color: NaqaaColors.gold.withValues(alpha: 0.22),
            blurRadius: 16,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: CustomPaint(
        painter: _NaqaaEmblemPainter(),
      ),
    );
  }
}

class _NaqaaEmblemPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;

    // 1. Soft radial gold glow behind the mihrab
    final haloPaint = Paint()
      ..shader = RadialGradient(
        colors: [
          NaqaaColors.goldSoft.withValues(alpha: 0.26),
          NaqaaColors.gold.withValues(alpha: 0.06),
          Colors.transparent,
        ],
      ).createShader(Rect.fromCircle(center: Offset(w * 0.5, h * 0.45), radius: w * 0.38));
    canvas.drawCircle(Offset(w * 0.5, h * 0.45), w * 0.38, haloPaint);

    // 2. Subtle 8-point Rub-el-Hizb sacred octagram behind the arch
    final starPaint = Paint()
      ..color = NaqaaColors.gold.withValues(alpha: 0.24)
      ..style = PaintingStyle.stroke
      ..strokeWidth = w * 0.012;
    final side = w * 0.48;
    final sqRect = Rect.fromCenter(center: Offset(w * 0.5, h * 0.47), width: side, height: side);
    canvas.drawRRect(RRect.fromRectAndRadius(sqRect, Radius.circular(w * 0.03)), starPaint);
    canvas.save();
    canvas.translate(w * 0.5, h * 0.47);
    canvas.rotate(math.pi / 4);
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromCenter(center: Offset.zero, width: side, height: side),
        Radius.circular(w * 0.03),
      ),
      starPaint,
    );
    canvas.restore();

    final goldShader = const LinearGradient(
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
      colors: [Color(0xFFFFF5D4), NaqaaColors.goldSoft, NaqaaColors.gold, NaqaaColors.goldBronze],
    ).createShader(Rect.fromLTWH(0, 0, w, h));

    // 3. Outer & Inner Mihrab arch frames
    final archFill = Paint()
      ..color = const Color(0xFF041911).withValues(alpha: 0.68)
      ..style = PaintingStyle.fill;
    final outerArch = Path()
      ..moveTo(w * 0.24, h * 0.68)
      ..lineTo(w * 0.24, h * 0.41)
      ..cubicTo(w * 0.24, h * 0.26, w * 0.35, h * 0.17, w * 0.50, h * 0.125)
      ..cubicTo(w * 0.65, h * 0.17, w * 0.76, h * 0.26, w * 0.76, h * 0.41)
      ..lineTo(w * 0.76, h * 0.68);
    canvas.drawPath(outerArch, archFill);

    final archPaint = Paint()
      ..shader = goldShader
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..strokeWidth = w * 0.025;
    canvas.drawPath(outerArch, archPaint);

    final innerArch = Path()
      ..moveTo(w * 0.278, h * 0.67)
      ..lineTo(w * 0.278, h * 0.415)
      ..cubicTo(w * 0.278, h * 0.288, w * 0.37, h * 0.205, w * 0.50, h * 0.165)
      ..cubicTo(w * 0.63, h * 0.205, w * 0.722, h * 0.288, w * 0.722, h * 0.415)
      ..lineTo(w * 0.722, h * 0.67);
    canvas.drawPath(
      innerArch,
      Paint()
        ..color = NaqaaColors.goldSoft.withValues(alpha: 0.48)
        ..style = PaintingStyle.stroke
        ..strokeWidth = w * 0.008,
    );

    // 4. Minimal Crescent Finial
    final crescentCenter = Offset(w * 0.505, h * 0.24);
    final moonOuter = Path()..addOval(Rect.fromCircle(center: crescentCenter, radius: w * 0.033));
    final moonCut = Path()
      ..addOval(Rect.fromCircle(
        center: Offset(w * 0.517, h * 0.233),
        radius: w * 0.027,
      ));
    final crescent = Path.combine(PathOperation.difference, moonOuter, moonCut);
    canvas.drawPath(crescent, Paint()..shader = goldShader);

    // 5. 7 Symmetrical Harmonic Equalizer Bars inside the Mihrab
    const heights = [0.11, 0.175, 0.238, 0.292, 0.238, 0.175, 0.11];
    final startX = w * 0.34;
    final step = (w * 0.32) / (heights.length - 1);
    final goldBarPaint = Paint()
      ..shader = const LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [Color(0xFFFFF6D6), NaqaaColors.gold, NaqaaColors.goldBronze],
      ).createShader(Rect.fromLTWH(0, h * 0.31, w, h * 0.32))
      ..strokeCap = StrokeCap.round
      ..strokeWidth = w * 0.027;
    final jadeBarPaint = Paint()
      ..shader = const LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [NaqaaColors.emeraldMint, NaqaaColors.emerald],
      ).createShader(Rect.fromLTWH(0, h * 0.38, w, h * 0.18))
      ..strokeCap = StrokeCap.round
      ..strokeWidth = w * 0.024;

    for (int i = 0; i < heights.length; i++) {
      final x = startX + i * step;
      final bh = h * heights[i];
      final paint = (i == 0 || i == heights.length - 1) ? jadeBarPaint : goldBarPaint;
      canvas.drawLine(
        Offset(x, h * 0.468 - bh / 2),
        Offset(x, h * 0.468 + bh / 2),
        paint,
      );
    }

    // 6. Dual Open Mushaf Cradle + Spine Diamond
    final mushafGoldPaint = Paint()
      ..shader = goldShader
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeWidth = w * 0.032;
    final bookGold = Path()
      ..moveTo(w * 0.20, h * 0.708)
      ..quadraticBezierTo(w * 0.345, h * 0.654, w * 0.50, h * 0.764)
      ..quadraticBezierTo(w * 0.655, h * 0.654, w * 0.80, h * 0.708);
    canvas.drawPath(bookGold, mushafGoldPaint);

    final bookCream = Path()
      ..moveTo(w * 0.228, h * 0.748)
      ..quadraticBezierTo(w * 0.36, h * 0.698, w * 0.50, h * 0.802)
      ..quadraticBezierTo(w * 0.64, h * 0.698, w * 0.772, h * 0.748);
    canvas.drawPath(
      bookCream,
      Paint()
        ..color = NaqaaColors.creamBg.withValues(alpha: 0.90)
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round
        ..strokeWidth = w * 0.015,
    );

    final jewel = Path()
      ..moveTo(w * 0.50, h * 0.816)
      ..lineTo(w * 0.517, h * 0.836)
      ..lineTo(w * 0.50, h * 0.856)
      ..lineTo(w * 0.483, h * 0.836)
      ..close();
    canvas.drawPath(jewel, Paint()..shader = goldShader);
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

class IslamicStarLatticePainter extends CustomPainter {
  final Color color;
  IslamicStarLatticePainter({required this.color});

  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 0.9;
    const cell = 64.0;
    for (double y = cell / 2; y < size.height + cell; y += cell) {
      for (double x = cell / 2; x < size.width + cell; x += cell) {
        final r = 14.0;
        final path = Path();
        for (int k = 0; k < 8; k++) {
          final ang = (k * math.pi) / 4;
          final rr = k.isEven ? r : r * 0.55;
          final px = x + math.cos(ang) * rr;
          final py = y + math.sin(ang) * rr;
          if (k == 0) {
            path.moveTo(px, py);
          } else {
            path.lineTo(px, py);
          }
        }
        path.close();
        canvas.drawPath(path, p);
      }
    }
  }

  @override
  bool shouldRepaint(covariant IslamicStarLatticePainter oldDelegate) =>
      oldDelegate.color != color;
}

class MosqueSkylineWatermark extends StatelessWidget {
  final double height;
  final Color? color;
  const MosqueSkylineWatermark({super.key, this.height = 120, this.color});

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: height,
      width: double.infinity,
      child: CustomPaint(
        painter: _MosqueSkylinePainter(
          color ?? NaqaaColors.emeraldBright.withValues(alpha: 0.16),
        ),
      ),
    );
  }
}

class _MosqueSkylinePainter extends CustomPainter {
  final Color color;
  _MosqueSkylinePainter(this.color);

  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()
      ..color = color
      ..style = PaintingStyle.fill;
    final w = size.width;
    final h = size.height;

    final path = Path()
      ..moveTo(0, h)
      ..lineTo(0, h * 0.75)
      ..lineTo(w * 0.12, h * 0.75)
      ..lineTo(w * 0.13, h * 0.28)
      ..lineTo(w * 0.15, h * 0.16)
      ..lineTo(w * 0.17, h * 0.28)
      ..lineTo(w * 0.18, h * 0.72)
      ..quadraticBezierTo(w * 0.28, h * 0.50, w * 0.36, h * 0.70)
      ..quadraticBezierTo(w * 0.50, h * 0.20, w * 0.64, h * 0.70)
      ..quadraticBezierTo(w * 0.72, h * 0.52, w * 0.80, h * 0.72)
      ..lineTo(w * 0.82, h * 0.30)
      ..lineTo(w * 0.84, h * 0.18)
      ..lineTo(w * 0.86, h * 0.30)
      ..lineTo(w * 0.88, h * 0.75)
      ..lineTo(w, h * 0.75)
      ..lineTo(w, h)
      ..close();

    canvas.drawPath(path, p);
  }

  @override
  bool shouldRepaint(covariant _MosqueSkylinePainter oldDelegate) =>
      oldDelegate.color != color;
}

class EmeraldHeroCard extends StatelessWidget {
  final Widget child;
  final EdgeInsets padding;
  const EmeraldHeroCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(20),
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(28),
        gradient: NaqaaColors.heroGradient,
        border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.46), width: 1.2),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF042217).withValues(alpha: 0.48),
            blurRadius: 28,
            offset: const Offset(0, 14),
          ),
          BoxShadow(
            color: NaqaaColors.emeraldBright.withValues(alpha: 0.14),
            blurRadius: 16,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(28),
        child: Stack(
          children: [
            Positioned.fill(
              child: CustomPaint(
                painter: IslamicStarLatticePainter(
                  color: NaqaaColors.gold.withValues(alpha: 0.06),
                ),
              ),
            ),
            Positioned(
              left: 0,
              right: 0,
              bottom: -8,
              child: MosqueSkylineWatermark(
                height: 78,
                color: Colors.white.withValues(alpha: 0.07),
              ),
            ),
            Padding(padding: padding, child: child),
          ],
        ),
      ),
    );
  }
}

/// Miniature curved emerald-gold Mosque artwork tile for track rows in Home & Library.
class MosqueTrackArt extends StatelessWidget {
  final double size;
  final int seed;
  final IconData? overlayIcon;

  const MosqueTrackArt({
    super.key,
    this.size = 50,
    this.seed = 0,
    this.overlayIcon,
  });

  @override
  Widget build(BuildContext context) {
    final palettes = [
      const [Color(0xFF17845B), Color(0xFF0A3928)],
      const [Color(0xFF0E6848), Color(0xFF07281C)],
      const [Color(0xFF1B7A58), Color(0xFF0B3224)],
    ];
    final colors = palettes[seed.abs() % palettes.length];
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(size * 0.28),
        gradient: LinearGradient(
          begin: Alignment.topRight,
          end: Alignment.bottomLeft,
          colors: colors,
        ),
        border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.42)),
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(size * 0.28),
        child: Stack(
          alignment: Alignment.center,
          children: [
            Positioned(
              left: 0,
              right: 0,
              bottom: 0,
              child: MosqueSkylineWatermark(
                height: size * 0.56,
                color: Colors.white.withValues(alpha: 0.20),
              ),
            ),
            Icon(
              overlayIcon ?? Icons.mosque_rounded,
              color: NaqaaColors.goldSoft.withValues(alpha: 0.92),
              size: size * 0.44,
            ),
          ],
        ),
      ),
    );
  }
}

