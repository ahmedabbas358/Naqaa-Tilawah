import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../core/theme.dart';

class InteractiveWaveform extends StatelessWidget {
  final double progress; // 0..1
  final double height;
  final ValueChanged<double>? onSeekFraction;
  final int seed;
  final bool darkSurface;
  final bool showPlayhead;
  final double? loopStartFraction;
  final double? loopEndFraction;
  final List<int> peaks;

  const InteractiveWaveform({
    super.key,
    required this.progress,
    this.height = 56,
    this.onSeekFraction,
    this.seed = 1447,
    this.darkSurface = true,
    this.showPlayhead = true,
    this.loopStartFraction,
    this.loopEndFraction,
    this.peaks = const [],
  });

  void _emitSeek(BuildContext context, double dx) {
    if (onSeekFraction == null) return;
    final box = context.findRenderObject() as RenderBox?;
    if (box == null || box.size.width <= 0) return;
    onSeekFraction!((dx / box.size.width).clamp(0.0, 1.0));
  }

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTapDown: (d) => _emitSeek(context, d.localPosition.dx),
      onHorizontalDragUpdate: (d) => _emitSeek(context, d.localPosition.dx),
      child: SizedBox(
        height: height,
        width: double.infinity,
        child: CustomPaint(
          painter: _WaveformPainter(
            progress: progress.clamp(0.0, 1.0),
            seed: seed,
            darkSurface: darkSurface,
            showPlayhead: showPlayhead && onSeekFraction != null,
            loopStartFraction: loopStartFraction?.clamp(0.0, 1.0),
            loopEndFraction: loopEndFraction?.clamp(0.0, 1.0),
            peaks: peaks,
          ),
        ),
      ),
    );
  }
}

class _WaveformPainter extends CustomPainter {
  final double progress;
  final int seed;
  final bool darkSurface;
  final bool showPlayhead;
  final double? loopStartFraction;
  final double? loopEndFraction;
  final List<int> peaks;

  _WaveformPainter({
    required this.progress,
    required this.seed,
    required this.darkSurface,
    required this.showPlayhead,
    this.loopStartFraction,
    this.loopEndFraction,
    this.peaks = const [],
  });

  @override
  void paint(Canvas canvas, Size size) {
    // Draw golden A-B loop region behind bars when configured
    if (loopStartFraction != null &&
        loopEndFraction != null &&
        loopEndFraction! > loopStartFraction!) {
      final lx1 = loopStartFraction! * size.width;
      final lx2 = loopEndFraction! * size.width;
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          Rect.fromLTRB(lx1, 2, lx2, size.height - 2),
          const Radius.circular(8),
        ),
        Paint()..color = NaqaaColors.gold.withValues(alpha: 0.16),
      );
      final markerPaint = Paint()
        ..color = NaqaaColors.goldSoft.withValues(alpha: 0.8)
        ..strokeWidth = 1.6;
      canvas.drawLine(Offset(lx1, 2), Offset(lx1, size.height - 2), markerPaint);
      canvas.drawLine(Offset(lx2, 2), Offset(lx2, size.height - 2), markerPaint);
    } else if (loopStartFraction != null) {
      final lx1 = loopStartFraction! * size.width;
      canvas.drawLine(
        Offset(lx1, 2),
        Offset(lx1, size.height - 2),
        Paint()
          ..color = NaqaaColors.goldSoft
          ..strokeWidth = 1.6,
      );
    }

    const barCount = 54;
    final rng = math.Random(seed);
    final barSlot = size.width / barCount;
    final barW = math.max(2.0, barSlot * 0.56);
    final midY = size.height / 2;

    final activeShader = LinearGradient(
      begin: Alignment.bottomCenter,
      end: Alignment.topCenter,
      colors: darkSurface
          ? [NaqaaColors.emeraldBright, NaqaaColors.goldSoft]
          : [NaqaaColors.emerald, NaqaaColors.emeraldBright],
    ).createShader(Rect.fromLTWH(0, 0, size.width, size.height));

    final activePaint = Paint()
      ..shader = activeShader
      ..strokeCap = StrokeCap.round
      ..strokeWidth = barW;

    final inactivePaint = Paint()
      ..color = darkSurface
          ? Colors.white.withValues(alpha: 0.20)
          : NaqaaColors.emerald.withValues(alpha: 0.18)
      ..strokeCap = StrokeCap.round
      ..strokeWidth = barW;

    for (int i = 0; i < barCount; i++) {
      final frac = i / barCount;
      final double amp;
      if (peaks.isNotEmpty) {
        final pIdx = ((i * peaks.length) / barCount).floor().clamp(0, peaks.length - 1);
        amp = (peaks[pIdx] / 100.0).clamp(0.10, 1.0);
      } else {
        final env = math.sin(frac * math.pi) * 0.22 + 0.78;
        amp = (0.20 + 0.72 * (0.5 + 0.5 * math.sin(i * 0.48 + rng.nextDouble() * 1.4))) * env;
      }
      final halfH = (size.height * 0.44) * amp;
      final x = i * barSlot + barSlot / 2;
      final paint = frac <= progress ? activePaint : inactivePaint;
      canvas.drawLine(Offset(x, midY - halfH), Offset(x, midY + halfH), paint);
    }

    if (showPlayhead) {
      final px = (progress * size.width).clamp(2.0, size.width - 2.0);
      canvas.drawLine(
        Offset(px, 2),
        Offset(px, size.height - 2),
        Paint()
          ..color = darkSurface ? NaqaaColors.goldSoft : NaqaaColors.goldBronze
          ..strokeWidth = 2.0
          ..strokeCap = StrokeCap.round,
      );
      canvas.drawCircle(
        Offset(px, 4),
        3.6,
        Paint()..color = darkSurface ? NaqaaColors.gold : NaqaaColors.emerald,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _WaveformPainter oldDelegate) =>
      oldDelegate.progress != progress ||
      oldDelegate.seed != seed ||
      oldDelegate.darkSurface != darkSurface ||
      oldDelegate.showPlayhead != showPlayhead ||
      oldDelegate.loopStartFraction != loopStartFraction ||
      oldDelegate.loopEndFraction != loopEndFraction ||
      oldDelegate.peaks != peaks;
}
