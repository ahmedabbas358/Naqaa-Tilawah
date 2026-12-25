import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/pro_paywall_sheet.dart';
import '../widgets/waveform_view.dart';

class ResultsScreen extends StatefulWidget {
  final NaqaaAppState state;
  final JobRecord job;
  final ValueChanged<OutputAudioFile> onPlayFile;
  final VoidCallback onOpenAnalysis;
  final VoidCallback? onRecut;

  const ResultsScreen({
    super.key,
    required this.state,
    required this.job,
    required this.onPlayFile,
    required this.onOpenAnalysis,
    this.onRecut,
  });

  @override
  State<ResultsScreen> createState() => _ResultsScreenState();
}

class _ResultsScreenState extends State<ResultsScreen> {
  String _feedbackSent = '';
  bool _sendingFb = false;

  Future<void> _sendFeedback(String fb) async {
    setState(() => _sendingFb = true);
    try {
      final n = await widget.state.sendFeedback(widget.job.jobId, fb);
      if (mounted) {
        setState(() => _feedbackSent = fb);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('شكراً! تم حفظ التجربة لتدريب النموذج ($n سمة).')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(NaqaaAppState.sanitizeUiError(e))),
        );
      }
    } finally {
      if (mounted) setState(() => _sendingFb = false);
    }
  }

  Future<void> _downloadResultFile(OutputAudioFile file) async {
    final url = widget.state.api.resolveDownloadUrl(file);
    final launched = await widget.state.openExternalUrl(url);
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            launched
                ? 'بدأ فتح وتحميل ${file.filename}'
                : 'تم نسخ رابط التحميل المباشر لـ ${file.filename}',
          ),
        ),
      );
    }
  }

  Future<void> _shareSummary(List<String> surahs) async {
    final j = widget.job;
    final url = j.outputFiles.isNotEmpty
        ? widget.state.api.resolveAudioUrl(j.outputFiles.first)
        : '';
    final summary =
        'تلاوة منقّاة عبر نقاء التلاوة\n'
        '• ${j.title}\n'
        '• الركعات: ${j.rakahsDetected} · درجة النقاء: ${j.purityScore}%\n'
        '${surahs.isNotEmpty ? '• السور: ${surahs.join('، ')}\n' : ''}'
        '${url.isNotEmpty ? 'الرابط: $url' : ''}';
    await Clipboard.setData(ClipboardData(text: summary));
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('تم نسخ ملخص التلاوة ورابطها للمشاركة.')),
      );
    }
  }

  String _fmtDur(double sec) {
    final m = (sec ~/ 60).toString().padLeft(2, '0');
    final s = (sec.round() % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  @override
  Widget build(BuildContext context) {
    final job = widget.job;
    final files = job.outputFiles;
    final primaryFile = files.isNotEmpty ? files.first : null;
    final surahs = job.surahs.isNotEmpty
        ? job.surahs
        : List.generate(job.rakahsDetected, (i) => 'الركعة ${i + 1}');
    final outputDur = files.isNotEmpty
        ? files.fold<double>(0, (acc, f) => acc + (f.durationSec > 0 ? f.durationSec : 0))
        : 0.0;
    final resolvedOutputDur = outputDur > 0 ? outputDur : job.analysis.keptSec;

    final playingThis = widget.state.currentPlayingJob?.jobId == job.jobId;
    final fraction = (playingThis && widget.state.playerDur.inMilliseconds > 0)
        ? (widget.state.playerPos.inMilliseconds / widget.state.playerDur.inMilliseconds)
            .clamp(0.0, 1.0)
        : 0.32;

    return Scaffold(
      appBar: AppBar(title: const Text('نتائج المعالجة')),
      body: CinematicAuroraBackdrop(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(18, 8, 18, 32),
          children: [
            StaggeredReveal(
              index: 0,
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(22),
                  child: Column(
                    children: [
                      SizedBox(
                        height: 98,
                        child: Stack(
                          alignment: Alignment.center,
                          children: [
                            const CelebrationSparkles(height: 98),
                            Container(
                              width: 72,
                              height: 72,
                              decoration: BoxDecoration(
                                shape: BoxShape.circle,
                                gradient: const LinearGradient(
                                  colors: [NaqaaColors.emeraldBright, NaqaaColors.emerald],
                                ),
                                border: Border.all(
                                    color: NaqaaColors.gold.withValues(alpha: 0.55), width: 1.5),
                                boxShadow: [
                                  BoxShadow(
                                    color: NaqaaColors.emeraldBright.withValues(alpha: 0.35),
                                    blurRadius: 20,
                                  ),
                                ],
                              ),
                              child: const Icon(
                                Icons.check_rounded,
                                color: Colors.white,
                                size: 40,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 8),
                      const Text(
                        'تمت المعالجة بنجاح!',
                        style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'درجة النقاء الصوتي ${job.purityScore}%',
                        style: const TextStyle(
                          fontSize: 13,
                          color: NaqaaColors.emeraldBright,
                          fontWeight: FontWeight.w700,
                        ),
                      ),

                      const SizedBox(height: 14),

                      // 3 Structured Result Summary Rows matching user mockups
                      Row(
                        children: [
                          _SummaryBox(
                            icon: Icons.menu_book_outlined,
                            label: job.mode == 'custom' ? 'المقاطع' : 'السور/المقاطع',
                            value: job.mode == 'clean' ? '${files.length}' : '${surahs.length}',
                          ),
                          const SizedBox(width: 8),
                          _SummaryBox(
                            icon: job.mode == 'custom' ? Icons.content_cut_rounded : Icons.layers_outlined,
                            label: job.mode == 'custom'
                                ? 'نطاقات القص'
                                : (job.mode == 'clean' ? 'النمط' : 'عدد الركعات'),
                            value: job.mode == 'clean' ? 'تنقية' : '${job.rakahsDetected}',
                          ),
                          const SizedBox(width: 8),
                          _SummaryBox(
                            icon: Icons.timer_outlined,
                            label: files.length > 1 ? 'إجمالي المدة' : 'مدة التلاوة',
                            value: _fmtDur(resolvedOutputDur),
                          ),
                        ],
                      ),

                      if (job.analysis.keptSec + job.analysis.removedSec > 0) ...[
                        const SizedBox(height: 14),
                        _TimeCompositionBar(
                          keptSec: job.analysis.keptSec,
                          removedSec: job.analysis.removedSec,
                        ),
                      ],

                      if (job.analysis.originalSec > 0) ...[
                        const SizedBox(height: 10),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(14),
                            color: NaqaaColors.emerald.withValues(alpha: 0.08),
                            border: Border.all(
                              color: NaqaaColors.gold.withValues(alpha: 0.22),
                            ),
                          ),
                          child: Row(
                            mainAxisAlignment: MainAxisAlignment.spaceAround,
                            children: [
                              _BeforeAfterMetric(
                                label: 'الأصل -> المنقّى',
                                value:
                                    '${_fmtDur(job.analysis.originalSec)} → ${_fmtDur(resolvedOutputDur)}',
                              ),
                              Container(
                                  width: 1,
                                  height: 26,
                                  color: NaqaaColors.gold.withValues(alpha: 0.22)),
                              _BeforeAfterMetric(
                                label: 'نقاء الإشارة SNR',
                                value: '+${job.analysis.snrDb.toStringAsFixed(1)} dB',
                              ),
                              Container(
                                  width: 1,
                                  height: 26,
                                  color: NaqaaColors.gold.withValues(alpha: 0.22)),
                              _BeforeAfterMetric(
                                label: 'المحرك',
                                value: job.mode == 'custom'
                                    ? 'قص مخصص'
                                    : (job.mode == 'clean'
                                        ? 'تنقية FFmpeg'
                                        : 'ML v${job.analysis.mlVersion}'),
                              ),
                            ],
                          ),
                        ),
                      ],

                      if (surahs.isNotEmpty) ...[
                        const SizedBox(height: 14),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          alignment: WrapAlignment.center,
                          children: surahs
                              .map((s) => Chip(
                                    label: Text(
                                      s,
                                      style: const TextStyle(
                                        fontFamily: 'Amiri',
                                        fontSize: 13.5,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                    backgroundColor: NaqaaColors.emerald.withValues(alpha: 0.14),
                                    side: BorderSide(
                                        color: NaqaaColors.gold.withValues(alpha: 0.45)),
                                  ))
                              .toList(),
                        ),
                      ],
                      const SizedBox(height: 18),
                      InteractiveWaveform(
                        progress: fraction,
                        height: 54,
                        seed: job.jobId.hashCode,
                        peaks: job.analysis.waveformPeaks,
                        darkSurface: Theme.of(context).brightness == Brightness.dark,
                      ),
                      const SizedBox(height: 18),
                      if (primaryFile != null)
                        CinematicTapScale(
                          onTap: () => widget.onPlayFile(primaryFile),
                          child: Container(
                            width: double.infinity,
                            height: 52,
                            decoration: BoxDecoration(
                              borderRadius: BorderRadius.circular(15),
                              gradient: const LinearGradient(
                                colors: [NaqaaColors.emeraldBright, NaqaaColors.emerald],
                              ),
                              boxShadow: [
                                BoxShadow(
                                  color: NaqaaColors.emeraldBright.withValues(alpha: 0.35),
                                  blurRadius: 14,
                                  offset: const Offset(0, 5),
                                ),
                              ],
                            ),
                            child: const Row(
                              mainAxisAlignment: MainAxisAlignment.center,
                              children: [
                                Icon(Icons.play_arrow_rounded, color: Colors.white),
                                SizedBox(width: 8),
                                Text(
                                  'استماع الآن',
                                  style: TextStyle(
                                      fontWeight: FontWeight.w800,
                                      fontSize: 15,
                                      color: Colors.white),
                                ),
                              ],
                            ),
                          ),
                        ),
                      const SizedBox(height: 10),
                      Row(
                        children: [
                          if (primaryFile != null)
                            Expanded(
                              child: OutlinedButton.icon(
                                onPressed: () => _downloadResultFile(primaryFile),
                                icon: const Icon(Icons.download_rounded, size: 18),
                                label: const Text('تحميل النتائج'),
                              ),
                            ),
                          if (primaryFile != null) const SizedBox(width: 8),
                          Expanded(
                            child: OutlinedButton.icon(
                              onPressed: () => _shareSummary(surahs),
                              icon: const Icon(Icons.share_outlined, size: 18),
                              label: const Text('مشاركة'),
                            ),
                          ),
                        ],
                      ),
                      if (widget.onRecut != null) ...[
                        const SizedBox(height: 8),
                        SizedBox(
                          width: double.infinity,
                          child: OutlinedButton.icon(
                            onPressed: widget.onRecut,
                            icon: const Icon(Icons.content_cut_rounded, size: 18, color: NaqaaColors.gold),
                            label: const Text('قص حسب الطلب / إعادة تعديل الخيارات'),
                          ),
                        ),
                      ],
                      if (files.isNotEmpty) ...[
                        const SizedBox(height: 8),
                        SizedBox(
                          width: double.infinity,
                          child: Builder(
                            builder: (ctx) {
                              final cached = widget.state.cachedJobIds.contains(job.jobId);
                              final prog = widget.state.cacheDownloadProgress[job.jobId];
                              return OutlinedButton.icon(
                                onPressed: prog != null
                                    ? null
                                    : () => handleOfflineToggle(context, widget.state, job),
                                icon: prog != null
                                    ? const SizedBox(
                                        width: 16,
                                        height: 16,
                                        child: CircularProgressIndicator(strokeWidth: 2),
                                      )
                                    : Icon(
                                        cached
                                            ? Icons.offline_pin_rounded
                                            : Icons.download_for_offline_outlined,
                                        size: 18,
                                        color: cached
                                            ? NaqaaColors.emeraldBright
                                            : NaqaaColors.gold,
                                      ),
                                label: Text(
                                  prog != null
                                      ? 'جاري الحفظ بدون نت (${(prog * 100).round()}%)...'
                                      : (cached
                                          ? 'محفوظ للاستماع بدون إنترنت ✓'
                                          : 'حفظ للاستماع بدون إنترنت'),
                                ),
                              );
                            },
                          ),
                        ),
                      ],
                      if (widget.state.remoteConfig.monetizationEnabled &&
                          widget.state.user?.isPro != true &&
                          widget.state.remoteConfig.freeRetentionDays > 0) ...[
                        const SizedBox(height: 8),
                        InkWell(
                          borderRadius: BorderRadius.circular(10),
                          onTap: () => showProPaywallSheet(context, widget.state),
                          child: Container(
                            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
                            decoration: BoxDecoration(
                              borderRadius: BorderRadius.circular(10),
                              color: NaqaaColors.gold.withValues(alpha: 0.12),
                              border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.32)),
                            ),
                            child: Text(
                              'تُحفظ الملفات سحابياً ${widget.state.remoteConfig.freeRetentionDays} أيام مجاناً · احفظها أوفلاين أو ترقّ لـ VIP للأرشفة الدائمة ↗',
                              textAlign: TextAlign.center,
                              style: TextStyle(fontSize: 11, color: NaqaaColors.goldAdaptive(context)),
                            ),
                          ),
                        ),
                      ],
                      const SizedBox(height: 6),
                      TextButton.icon(
                        onPressed: widget.onOpenAnalysis,
                        icon: const Icon(Icons.analytics_outlined, size: 18),
                        label: const Text('عرض تفاصيل التحليل الصوتي الكامل'),
                      ),
                    ],
                  ),
                ),
              ),
            ),

            if (files.length > 1) ...[
              const SizedBox(height: 16),
              Text(
                'الملفات الناتجة (${files.length})',
                style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
              ),
              const SizedBox(height: 8),
              ...files.asMap().entries.map((entry) {
                final f = entry.value;
                return StaggeredReveal(
                  index: entry.key + 1,
                  child: Card(
                    margin: const EdgeInsets.only(bottom: 8),
                    child: ListTile(
                      leading: const Icon(Icons.audiotrack_rounded,
                          color: NaqaaColors.emeraldBright),
                      title: Text(f.filename,
                          style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13)),
                      subtitle: Text(
                          '${f.durationSec.toStringAsFixed(1)} ث · ${(f.sizeBytes / 1048576).toStringAsFixed(2)} MB'),
                      trailing: IconButton(
                        icon: const Icon(Icons.download_rounded, color: NaqaaColors.gold),
                        onPressed: () => _downloadResultFile(f),
                      ),
                      onTap: () => widget.onPlayFile(f),
                    ),
                  ),
                );
              }),
            ],

            const SizedBox(height: 16),

            StaggeredReveal(
              index: 2,
              child: (job.mode == 'custom' || job.mode == 'clean')
                  ? Card(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Row(
                          children: [
                            Icon(
                              job.mode == 'custom'
                                  ? Icons.content_cut_rounded
                                  : Icons.cleaning_services_outlined,
                              color: NaqaaColors.gold,
                              size: 20,
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: Text(
                                job.mode == 'custom'
                                    ? 'تم قص النطاقات الزمنية بدقة وفق اختيارك. يمكنك الضغط على "قص حسب الطلب / إعادة تعديل الخيارات" لتغيير الأوقات في أي وقت.'
                                    : 'هذا الوضع ينقّي الصوت ويوازن الشدة دون قص أو عزل ركعات.',
                                style: const TextStyle(fontSize: 12, height: 1.45),
                              ),
                            ),
                          ],
                        ),
                      ),
                    )
                  : Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Text(
                              'تقييمك يدرّب نموذج التعلم الآلي مباشرة:',
                              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
                            ),
                            const SizedBox(height: 10),
                            Wrap(
                              spacing: 8,
                              runSpacing: 8,
                              children: [
                                _FbChip(
                                  label: 'ممتاز ودقيق',
                                  icon: Icons.thumb_up_alt_outlined,
                                  active: _feedbackSent == 'good' || job.feedback == 'good',
                                  onTap: _sendingFb ? null : () => _sendFeedback('good'),
                                ),
                                if (job.mode != 'rakahs')
                                  _FbChip(
                                    label: 'بقيت الفاتحة',
                                    icon: Icons.menu_book_outlined,
                                    active: _feedbackSent == 'missed_fatiha',
                                    onTap: _sendingFb ? null : () => _sendFeedback('missed_fatiha'),
                                  ),
                                _FbChip(
                                  label: 'قص من السورة',
                                  icon: Icons.content_cut,
                                  active: _feedbackSent == 'clipped_surah',
                                  onTap: _sendingFb ? null : () => _sendFeedback('clipped_surah'),
                                ),
                                _FbChip(
                                  label: 'بقي تكبير/ركوع',
                                  icon: Icons.warning_amber_rounded,
                                  active: _feedbackSent == 'kept_takbeer',
                                  onTap: _sendingFb ? null : () => _sendFeedback('kept_takbeer'),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
            ),
          ],
        ),
      ),
    );
  }
}

class _SummaryBox extends StatelessWidget {
  final IconData icon;
  final String label;
  final String value;

  const _SummaryBox({
    required this.icon,
    required this.label,
    required this.value,
  });

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 6),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(14),
          color: NaqaaColors.emerald.withValues(alpha: 0.10),
          border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.24)),
        ),
        child: Column(
          children: [
            Icon(icon, size: 18, color: NaqaaColors.gold),
            const SizedBox(height: 4),
            Text(value, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
            Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 10.5,
                color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.65),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _TimeCompositionBar extends StatelessWidget {
  final double keptSec;
  final double removedSec;

  const _TimeCompositionBar({
    required this.keptSec,
    required this.removedSec,
  });

  @override
  Widget build(BuildContext context) {
    final total = keptSec + removedSec;
    if (total <= 0) return const SizedBox.shrink();
    final keptPct = ((keptSec / total) * 100).round().clamp(1, 99);
    final keptFlex = keptPct;
    final remFlex = 100 - keptFlex;
    final muted = Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.68);

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(14),
        color: NaqaaColors.emerald.withValues(alpha: 0.07),
        border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.2)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Container(
                    width: 8,
                    height: 8,
                    decoration: const BoxDecoration(
                      shape: BoxShape.circle,
                      color: NaqaaColors.emeraldBright,
                    ),
                  ),
                  const SizedBox(width: 6),
                  Text(
                    'صافي التلاوة (${keptSec.toStringAsFixed(0)}ث · $keptPct%)',
                    style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
                  ),
                ],
              ),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Container(
                    width: 8,
                    height: 8,
                    decoration: const BoxDecoration(
                      shape: BoxShape.circle,
                      color: NaqaaColors.gold,
                    ),
                  ),
                  const SizedBox(width: 6),
                  Text(
                    'مُزال (${removedSec.toStringAsFixed(0)}ث)',
                    style: TextStyle(fontSize: 11, color: muted, fontWeight: FontWeight.w600),
                  ),
                ],
              ),
            ],
          ),
          const SizedBox(height: 8),
          ClipRRect(
            borderRadius: BorderRadius.circular(999),
            child: SizedBox(
              height: 8,
              child: Row(
                children: [
                  Expanded(
                    flex: keptFlex,
                    child: Container(
                      decoration: const BoxDecoration(
                        gradient: LinearGradient(
                          colors: [NaqaaColors.emeraldMint, NaqaaColors.emeraldBright],
                        ),
                      ),
                    ),
                  ),
                  if (remFlex > 0)
                    Expanded(
                      flex: remFlex,
                      child: Container(
                        color: NaqaaColors.gold.withValues(alpha: 0.55),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _BeforeAfterMetric extends StatelessWidget {
  final String label;
  final String value;

  const _BeforeAfterMetric({required this.label, required this.value});

  @override
  Widget build(BuildContext context) {
    final muted = Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.65);
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          value,
          style: TextStyle(
            fontWeight: FontWeight.w800,
            fontSize: 12,
            color: NaqaaColors.emeraldAdaptive(context),
          ),
        ),
        const SizedBox(height: 2),
        Text(
          label,
          style: TextStyle(fontSize: 10, color: muted),
        ),
      ],
    );
  }
}

class _FbChip extends StatelessWidget {
  final String label;
  final IconData icon;
  final bool active;
  final VoidCallback? onTap;

  const _FbChip({
    required this.label,
    required this.icon,
    required this.active,
    this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return ActionChip(
      avatar: Icon(icon, size: 16, color: active ? Colors.white : NaqaaColors.emeraldBright),
      label: Text(
        label,
        style: TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w600,
          color: active ? Colors.white : null,
        ),
      ),
      backgroundColor: active ? NaqaaColors.emerald : null,
      onPressed: onTap,
    );
  }
}
