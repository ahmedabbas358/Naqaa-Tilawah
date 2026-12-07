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
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Color(0xFF19865D), Color(0xFF0A3928), Color(0xFF051C13)],
        ),
        border: Border.all(
          color: NaqaaColors.gold.withValues(alpha: 0.65),
          width: 1.8,
        ),
        boxShadow: [
          BoxShadow(
            color: NaqaaColors.emeraldBright.withValues(alpha: 0.34),
            blurRadius: 28,
            spreadRadius: 3,
          ),
          BoxShadow(
            color: NaqaaColors.gold.withValues(alpha: 0.16),
            blurRadius: 14,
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

    // Soft inner mihrab radial glow
    final haloPaint = Paint()
      ..shader = RadialGradient(
        colors: [
          NaqaaColors.goldSoft.withValues(alpha: 0.20),
          Colors.transparent,
        ],
      ).createShader(Rect.fromCircle(center: Offset(w * 0.5, h * 0.44), radius: w * 0.36));
    canvas.drawCircle(Offset(w * 0.5, h * 0.44), w * 0.36, haloPaint);

    // Outer & inner Mihrab arch frames
    final archPaint = Paint()
      ..color = NaqaaColors.gold.withValues(alpha: 0.92)
      ..style = PaintingStyle.stroke
      ..strokeWidth = w * 0.028;

    final arch = Path()
      ..moveTo(w * 0.21, h * 0.72)
      ..lineTo(w * 0.21, h * 0.42)
      ..quadraticBezierTo(w * 0.21, h * 0.21, w * 0.50, h * 0.13)
      ..quadraticBezierTo(w * 0.79, h * 0.21, w * 0.79, h * 0.42)
      ..lineTo(w * 0.79, h * 0.72);
    canvas.drawPath(arch, archPaint);

    // Acoustic equalizer bars inside the mihrab
    final barPaint = Paint()
      ..color = NaqaaColors.goldSoft
      ..strokeCap = StrokeCap.round
      ..strokeWidth = w * 0.031;
    const heights = [0.11, 0.22, 0.34, 0.19, 0.33, 0.22, 0.11];
    final startX = w * 0.33;
    final step = (w * 0.34) / (heights.length - 1);
    for (int i = 0; i < heights.length; i++) {
      final x = startX + i * step;
      final bh = h * heights[i];
      canvas.drawLine(
        Offset(x, h * 0.44 - bh / 2),
        Offset(x, h * 0.44 + bh / 2),
        barPaint,
      );
    }

    // Open Mushaf cradle with golden rim
    final bookPaint = Paint()
      ..color = NaqaaColors.creamBg
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeWidth = w * 0.044;
    final book = Path()
      ..moveTo(w * 0.18, h * 0.74)
      ..quadraticBezierTo(w * 0.36, h * 0.69, w * 0.50, h * 0.80)
      ..quadraticBezierTo(w * 0.64, h * 0.69, w * 0.82, h * 0.74);
    canvas.drawPath(book, bookPaint);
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
        borderRadius: BorderRadius.circular(26),
        gradient: const LinearGradient(
          begin: Alignment.topRight,
          end: Alignment.bottomLeft,
          colors: [Color(0xFF17845B), Color(0xFF0B3D2B), Color(0xFF062016)],
        ),
        border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.42), width: 1.2),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF0A432E).withValues(alpha: 0.42),
            blurRadius: 24,
            offset: const Offset(0, 12),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(26),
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

