import 'dart:async';
import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/progress_ring.dart';
import '../widgets/waveform_view.dart';

class ProcessingScreen extends StatefulWidget {
  final NaqaaAppState state;
  final VoidCallback onCancel;
  final VoidCallback? onRetry;
  final ValueChanged<JobRecord> onDone;

  const ProcessingScreen({
    super.key,
    required this.state,
    required this.onCancel,
    this.onRetry,
    required this.onDone,
  });

  @override
  State<ProcessingScreen> createState() => _ProcessingScreenState();
}

class _ProcessingScreenState extends State<ProcessingScreen> {
  bool _didComplete = false;
  int _elapsedSec = 0;
  Timer? _elapsedTimer;

  @override
  void initState() {
    super.initState();
    _elapsedTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _elapsedSec += 1);
    });
  }

  @override
  void dispose() {
    _elapsedTimer?.cancel();
    super.dispose();
  }

  String _fmtElapsed(int s) {
    final m = (s ~/ 60).toString().padLeft(2, '0');
    final r = (s % 60).toString().padLeft(2, '0');
    return '$m:$r';
  }

  List<({String key, String label})> _stepsForMode(String mode) {
    if (mode == 'custom') {
      return const [
        (key: 'preparing', label: 'استلام وتجهيز الملف الصوتي'),
        (key: 'analyzing', label: 'التحقق من النطاقات الزمنية ومدة التسجيل'),
        (key: 'segmenting', label: 'قص المقاطع المحددة بدقة حسب الطلب'),
        (key: 'exporting', label: 'تنقية الصوت وموازنة الشدة وتصدير النتائج'),
      ];
    }
    if (mode == 'clean') {
      return const [
        (key: 'preparing', label: 'استلام وتجهيز الملف الصوتي'),
        (key: 'analyzing', label: 'تحليل مستوى الضجيج والشدة'),
        (key: 'segmenting', label: 'تنقية الصوت وموازنة الشدة (Loudnorm)'),
        (key: 'exporting', label: 'تصدير الملف المنقّى'),
      ];
    }
    return const [
      (key: 'preparing', label: 'استلام وتجهيز الملف الصوتي'),
      (key: 'analyzing', label: 'تحليل الخريطة الصوتية ونموذج ML'),
      (key: 'segmenting', label: 'عزل الركعات واكتشاف السور'),
      (key: 'exporting', label: 'تنقية الصوت وتصدير النتائج'),
    ];
  }

  int _stageRank(String stage) {
    switch (stage) {
      case 'preparing':
        return 0;
      case 'analyzing':
        return 1;
      case 'segmenting':
        return 2;
      case 'exporting':
        return 3;
      case 'completed':
        return 4;
      default:
        return 0;
    }
  }

  @override
  Widget build(BuildContext context) {
    final job = widget.state.activeJob;
    final steps = _stepsForMode(job?.mode ?? 'merged');
    final progress = (job?.progress ?? 12).toDouble();
    final rank = _stageRank(job?.stage ?? 'preparing');

    if (!_didComplete && job != null && job.status == 'completed') {
      _didComplete = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) widget.onDone(job);
      });
    }

    return Scaffold(
      backgroundColor: NaqaaColors.deepForest,
      body: CinematicAuroraBackdrop(
        forceDark: true,
        child: SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              children: [
                const StaggeredReveal(
                  index: 0,
                  child: Text(
                    'جاري معالجة التسجيل...',
                    style: TextStyle(
                      color: Colors.white,
                      fontSize: 21,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  '${job?.stageMsg ?? 'قد تستغرق العملية بضع لحظات حسب طول التسجيل'} · ${_fmtElapsed(_elapsedSec)}',
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: NaqaaColors.textMutedDark, fontSize: 13),
                ),
                const Spacer(),
                GlowingProgressRing(
                  percent: progress,
                  size: 204,
                  title: 'نقاء التلاوة',
                  subtitle: job?.title ?? '',
                ),
                const SizedBox(height: 24),
                InteractiveWaveform(
                  progress: (progress / 100.0).clamp(0.05, 0.98),
                  height: 46,
                  darkSurface: true,
                  showPlayhead: false,
                ),
                const Spacer(),
                if (widget.state.pollWarning.isNotEmpty &&
                    job?.status != 'failed' &&
                    job?.status != 'canceled') ...[
                  Container(
                    width: double.infinity,
                    margin: const EdgeInsets.only(bottom: 12),
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(12),
                      color: NaqaaColors.gold.withValues(alpha: 0.16),
                      border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.45)),
                    ),
                    child: Row(
                      children: [
                        const Icon(Icons.wifi_off_rounded, color: NaqaaColors.goldSoft, size: 17),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            widget.state.pollWarning,
                            style: const TextStyle(color: NaqaaColors.goldSoft, fontSize: 11.5),
                          ),
                        ),
                        TextButton(
                          onPressed: () => widget.state.retryPollActiveJob(),
                          child: const Text('فحص الآن', style: TextStyle(color: Colors.white, fontSize: 11.5)),
                        ),
                      ],
                    ),
                  ),
                ],
                if (job?.status == 'failed' || job?.status == 'canceled')
                  Column(
                    children: [
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(14),
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(16),
                          color: NaqaaColors.danger.withValues(alpha: 0.16),
                        ),
                        child: Text(
                          job?.status == 'canceled'
                              ? 'تم إلغاء هذه المعالجة.'
                              : (job!.errorMsg.isNotEmpty
                                  ? job.errorMsg
                                  : 'تعذرت معالجة هذا الملف؛ يرجى التحقق والمحاولة مجدداً.'),
                          style: const TextStyle(color: Color(0xFFFFB4B0)),
                          textAlign: TextAlign.center,
                        ),
                      ),
                      const SizedBox(height: 12),
                      SizedBox(
                        width: double.infinity,
                        height: 48,
                        child: FilledButton.icon(
                          style: FilledButton.styleFrom(
                            backgroundColor: NaqaaColors.emeraldBright,
                            foregroundColor: Colors.white,
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(14),
                            ),
                          ),
                          onPressed: () {
                            widget.state.clearActiveJob();
                            if (widget.onRetry != null) {
                              widget.onRetry!();
                            } else {
                              widget.onCancel();
                            }
                          },
                          icon: const Icon(Icons.refresh_rounded),
                          label: const Text(
                            'إعادة المحاولة / تعديل الخيارات',
                            style: TextStyle(fontWeight: FontWeight.w800),
                          ),
                        ),
                      ),
                    ],
                  )
                else
                  Column(
                    children: List.generate(steps.length, (i) {
                      final done = i < rank;
                      final active = i == rank;
                      return StaggeredReveal(
                        index: i + 1,
                        child: Padding(
                          padding: const EdgeInsets.symmetric(vertical: 6),
                          child: Row(
                            children: [
                              AnimatedSwitcher(
                                duration: const Duration(milliseconds: 240),
                                child: Icon(
                                  done
                                      ? Icons.check_circle
                                      : (active
                                          ? Icons.radio_button_checked
                                          : Icons.circle_outlined),
                                  key: ValueKey('${i}_${done}_$active'),
                                  color: done
                                      ? NaqaaColors.emeraldBright
                                      : (active ? NaqaaColors.gold : Colors.white24),
                                  size: 20,
                                ),
                              ),
                              const SizedBox(width: 12),
                              Text(
                                steps[i].label,
                                style: TextStyle(
                                  color: done || active
                                      ? Colors.white
                                      : NaqaaColors.textMutedDark,
                                  fontWeight: active ? FontWeight.w700 : FontWeight.w500,
                                ),
                              ),
                            ],
                          ),
                        ),
                      );
                    }),
                  ),
                const Spacer(),
                SizedBox(
                  width: double.infinity,
                  height: 50,
                  child: OutlinedButton(
                    style: OutlinedButton.styleFrom(
                      foregroundColor: Colors.white,
                      side: const BorderSide(color: Colors.white24),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(14),
                      ),
                    ),
                    onPressed: () async {
                      if (job?.status == 'failed' ||
                          job?.status == 'canceled' ||
                          job?.status == 'completed') {
                        widget.state.clearActiveJob();
                      } else {
                        await widget.state.cancelActiveJob();
                      }
                      widget.onCancel();
                    },
                    child: Text(
                      (job?.status == 'failed' || job?.status == 'canceled')
                          ? 'إغلاق والعودة'
                          : 'إلغاء المعالجة',
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
