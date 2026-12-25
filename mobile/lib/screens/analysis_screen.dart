import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/islamic_patterns.dart';
import '../widgets/progress_ring.dart';

class AnalysisScreen extends StatelessWidget {
  final NaqaaAppState state;
  final JobRecord? selectedJob;

  const AnalysisScreen({
    super.key,
    required this.state,
    this.selectedJob,
  });

  @override
  Widget build(BuildContext context) {
    final job = selectedJob ?? (state.jobs.isNotEmpty ? state.jobs.first : null);
    final analytics = state.analytics;

    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('التحليل والإحصائيات'),
          bottom: const TabBar(
            tabs: [
              Tab(text: 'تفاصيل التلاوة'),
              Tab(text: 'إحصائياتي وتطور الأداء'),
            ],
          ),
        ),
        body: CinematicAuroraBackdrop(
          child: TabBarView(
            children: [
              _JobAnalysisTab(job: job),
              _GlobalAnalyticsTab(analytics: analytics, state: state),
            ],
          ),
        ),
      ),
    );
  }
}

String _fmtAnalysisTs(double? sec) {
  if (sec == null) return '--:--';
  final total = sec.round().clamp(0, 86400);
  final h = total ~/ 3600;
  final m = (total % 3600) ~/ 60;
  final s = total % 60;
  if (h > 0) {
    return '${h.toString().padLeft(2, '0')}:${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
  }
  return '${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
}

class _JobAnalysisTab extends StatelessWidget {
  final JobRecord? job;
  const _JobAnalysisTab({required this.job});

  @override
  Widget build(BuildContext context) {
    if (job == null) {
      return const Center(child: Text('اختر تلاوة أو أجرِ معالجة لعرض التحليل التفصيلي.'));
    }
    final a = job!.analysis;
    final label = job!.purityScore >= 90
        ? 'ممتاز'
        : (job!.purityScore >= 78 ? 'جيد جداً' : 'جيد');
    final keptFrac = a.originalSec > 0 ? (a.keptSec / a.originalSec).clamp(0.05, 1.0) : 0.75;

    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 14, 18, 30),
      children: [
        StaggeredReveal(
          index: 0,
          child: EmeraldHeroCard(
            padding: const EdgeInsets.all(22),
            child: Column(
              children: [
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 5),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(20),
                    color: NaqaaColors.emeraldBright.withValues(alpha: 0.25),
                    border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.45)),
                  ),
                  child: Text(
                    '$label · جودة التلاوة عالية جداً',
                    style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800),
                  ),
                ),
                const SizedBox(height: 16),
                GlowingProgressRing(
                  percent: job!.purityScore.toDouble(),
                  size: 168,
                  title: 'درجة النقاء',
                  subtitle: job!.title,
                ),
              ],
            ),
          ),
        ),

        const SizedBox(height: 14),

        // Proportional Audio Composition Bar (Kept Recitation vs Removed Silences/Takbeers)
        StaggeredReveal(
          index: 1,
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text('التلاوة الصافية (${a.keptSec.toStringAsFixed(0)}ث)',
                          style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700)),
                      Text('المستبعد (${a.removedPct}%)',
                          style: const TextStyle(
                              fontSize: 12,
                              color: NaqaaColors.gold,
                              fontWeight: FontWeight.w700)),
                    ],
                  ),
                  const SizedBox(height: 8),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(8),
                    child: SizedBox(
                      height: 10,
                      child: Row(
                        children: [
                          Expanded(
                            flex: (keptFrac * 100).round().clamp(5, 98),
                            child: Container(color: NaqaaColors.emeraldBright),
                          ),
                          Expanded(
                            flex: ((1.0 - keptFrac) * 100).round().clamp(2, 95),
                            child: Container(color: NaqaaColors.gold),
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

        const SizedBox(height: 10),

        StaggeredReveal(
          index: 2,
          child: GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            crossAxisSpacing: 10,
            mainAxisSpacing: 10,
            childAspectRatio: 1.9,
            children: [
              _MetricBox('نسبة الإشارة للضجيج', '${a.snrDb.toStringAsFixed(1)} dB'),
              _MetricBox('الزمن المستبعد', '${a.removedSec.toStringAsFixed(1)} ث (${a.removedPct}%)'),
              _MetricBox('ضوضاء الخلفية', '${a.noiseFloorDb.toStringAsFixed(1)} dB'),
              _MetricBox(
                'نموذج التحليل',
                a.engineUsed == 'custom_trim'
                    ? 'قص مخصص حسب الطلب'
                    : (a.engineUsed == 'ffmpeg_clean'
                        ? 'تنقية وموازنة صوتية'
                        : '${a.engineUsed} · ML v${a.mlVersion}'),
              ),
            ],
          ),
        ),

        if (a.notes.isNotEmpty) ...[
          const SizedBox(height: 16),
          const Text('ملاحظات ومخرجات المعالجة',
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800)),
          const SizedBox(height: 8),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                children: a.notes
                    .map((n) => Padding(
                          padding: const EdgeInsets.symmetric(vertical: 5),
                          child: Row(
                            children: [
                              const Icon(Icons.check_circle,
                                  color: NaqaaColors.emeraldBright, size: 18),
                              const SizedBox(width: 10),
                              Expanded(child: Text(n, style: const TextStyle(fontSize: 12.5))),
                            ],
                          ),
                        ))
                    .toList(),
              ),
            ),
          ),
        ],

        if (a.segments.isNotEmpty) ...[
          const SizedBox(height: 16),
          Text(
            a.engineUsed == 'custom_trim' ? 'المقاطع المقصوصة حسب الطلب' : 'الخريطة الزمنية للركعات',
            style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 8),
          ...a.segments.map((s) => Card(
                margin: const EdgeInsets.only(bottom: 8),
                child: ListTile(
                  leading: CircleAvatar(
                    backgroundColor: NaqaaColors.emerald.withValues(alpha: 0.18),
                    child: Text('${s.rakah}',
                        style: const TextStyle(
                            color: NaqaaColors.emeraldBright, fontWeight: FontWeight.w800)),
                  ),
                  title: Text(s.surah, style: const TextStyle(fontWeight: FontWeight.w700)),
                  subtitle: Text(
                    a.engineUsed == 'custom_trim'
                        ? 'النطاق: ${_fmtAnalysisTs(s.surahStartSec)} → ${_fmtAnalysisTs(s.surahEndSec)}'
                        : 'الفاتحة: ${_fmtAnalysisTs(s.fatihaStartSec)} → ${_fmtAnalysisTs(s.fatihaEndSec)}  |  السورة: ${_fmtAnalysisTs(s.surahStartSec)} → ${_fmtAnalysisTs(s.surahEndSec)}',
                    style: const TextStyle(fontSize: 11.5),
                  ),
                ),
              )),
        ],
      ],
    );
  }
}

class _MetricBox extends StatelessWidget {
  final String label;
  final String value;
  const _MetricBox(this.label, this.value);

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              label,
              style: TextStyle(
                fontSize: 11,
                color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.65),
              ),
            ),
            const SizedBox(height: 4),
            Text(
              value,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w800),
            ),
          ],
        ),
      ),
    );
  }
}

class _GlobalAnalyticsTab extends StatelessWidget {
  final UserAnalytics analytics;
  final NaqaaAppState state;
  const _GlobalAnalyticsTab({required this.analytics, required this.state});

  @override
  Widget build(BuildContext context) {
    final points = analytics.trend
        .map((e) => (e['purity'] as num?)?.toDouble() ?? 0.0)
        .toList();

    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 14, 18, 30),
      children: [
        StaggeredReveal(
          index: 0,
          child: Row(
            children: [
              Expanded(
                child: Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      children: [
                        const Text('الملفات الناجحة', style: TextStyle(fontSize: 12)),
                        const SizedBox(height: 4),
                        Text('${analytics.completedJobs}',
                            style: const TextStyle(
                                fontSize: 28,
                                fontWeight: FontWeight.w800,
                                color: NaqaaColors.emeraldBright)),
                      ],
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      children: [
                        const Text('إجمالي الدقائق', style: TextStyle(fontSize: 12)),
                        const SizedBox(height: 4),
                        Text('${analytics.totalAudioMin} د',
                            style: const TextStyle(
                                fontSize: 28,
                                fontWeight: FontWeight.w800,
                                color: NaqaaColors.gold)),
                      ],
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),

        const SizedBox(height: 10),
        Row(
          children: [
            Expanded(
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 14),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      const Text('استماع اليوم', style: TextStyle(fontSize: 12)),
                      Text(
                        '${(state.listeningSecToday / 60).floor()} د',
                        style: TextStyle(
                          fontWeight: FontWeight.w800,
                          color: NaqaaColors.emeraldAdaptive(context),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 14),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      const Text('إشارات الحفظ', style: TextStyle(fontSize: 12)),
                      Text(
                        '${state.bookmarks.length}',
                        style: TextStyle(
                          fontWeight: FontWeight.w800,
                          color: NaqaaColors.goldAdaptive(context),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),

        const SizedBox(height: 16),

        StaggeredReveal(
          index: 1,
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('تطور الأداء والنقاء',
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                  const SizedBox(height: 14),
                  SizedBox(
                    height: 155,
                    width: double.infinity,
                    child: points.isEmpty
                        ? const Center(child: Text('ستظهر المنحنيات بعد معالجة أول تلاوة.'))
                        : CustomPaint(
                            painter: _TrendAreaPainter(
                              points,
                              isDark: Theme.of(context).brightness == Brightness.dark,
                            ),
                          ),
                  ),
                ],
              ),
            ),
          ),
        ),

        const SizedBox(height: 16),

        StaggeredReveal(
          index: 2,
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(18),
              child: Row(
                children: [
                  GlowingProgressRing(
                    percent: analytics.avgPurity.toDouble(),
                    size: 124,
                    title: 'المتوسط',
                  ),
                  const SizedBox(width: 18),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('ممتاز (90%+): ${analytics.distribution['excellent'] ?? 0}',
                            style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13)),
                        const SizedBox(height: 8),
                        Text('جيد جداً (75-89%): ${analytics.distribution['very_good'] ?? 0}',
                            style: const TextStyle(fontSize: 13)),
                        const SizedBox(height: 8),
                        Text('أخرى: ${analytics.distribution['good'] ?? 0}',
                            style: const TextStyle(fontSize: 13)),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}

class _TrendAreaPainter extends CustomPainter {
  final List<double> points;
  final bool isDark;
  _TrendAreaPainter(this.points, {this.isDark = true});

  @override
  void paint(Canvas canvas, Size size) {
    final p = points.length == 1 ? [points.first, points.first] : points;
    final pts = <Offset>[];
    for (int i = 0; i < p.length; i++) {
      final x = (i / math.max(1, p.length - 1)) * (size.width - 20) + 10;
      final normY = ((p[i] - 60) / 40).clamp(0.0, 1.0);
      final y = size.height - 18 - normY * (size.height - 36);
      pts.add(Offset(x, y));
    }

    final linePath = Path()..moveTo(pts.first.dx, pts.first.dy);
    for (int i = 0; i < pts.length - 1; i++) {
      final midX = (pts[i].dx + pts[i + 1].dx) / 2;
      linePath.cubicTo(midX, pts[i].dy, midX, pts[i + 1].dy, pts[i + 1].dx, pts[i + 1].dy);
    }

    final fillPath = Path.from(linePath)
      ..lineTo(pts.last.dx, size.height)
      ..lineTo(pts.first.dx, size.height)
      ..close();

    canvas.drawPath(
      fillPath,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [
            NaqaaColors.emeraldBright.withValues(alpha: 0.34),
            NaqaaColors.emeraldBright.withValues(alpha: 0.0),
          ],
        ).createShader(Rect.fromLTWH(0, 0, size.width, size.height)),
    );

    canvas.drawPath(
      linePath,
      Paint()
        ..color = NaqaaColors.emeraldBright
        ..style = PaintingStyle.stroke
        ..strokeWidth = 3.2
        ..strokeCap = StrokeCap.round,
    );

    for (final pt in pts) {
      canvas.drawCircle(
        pt,
        5.5,
        Paint()..color = isDark ? NaqaaColors.goldSoft : NaqaaColors.goldBronze,
      );
      canvas.drawCircle(pt, 2.8, Paint()..color = Colors.white);
    }
  }

  @override
  bool shouldRepaint(covariant _TrendAreaPainter oldDelegate) =>
      oldDelegate.points != points || oldDelegate.isDark != isDark;
}
