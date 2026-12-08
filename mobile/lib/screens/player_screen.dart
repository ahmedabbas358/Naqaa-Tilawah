import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/islamic_patterns.dart';
import '../widgets/waveform_view.dart';

class PlayerScreen extends StatelessWidget {
  final NaqaaAppState state;
  final JobRecord job;
  final OutputAudioFile file;
  final String heroTag;
  final VoidCallback onOpenAnalysis;

  const PlayerScreen({
    super.key,
    required this.state,
    required this.job,
    required this.file,
    this.heroTag = '',
    required this.onOpenAnalysis,
  });

  String _fmt(Duration d) {
    final m = d.inMinutes.toString().padLeft(2, '0');
    final s = (d.inSeconds % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  void _pickSleepTimer(BuildContext context) {
    showModalBottomSheet(
      context: context,
      builder: (_) => Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('مؤقت إيقاف التلاوة (Sleep Timer)',
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
            const SizedBox(height: 12),
            Wrap(
              spacing: 10,
              children: [0, 5, 15, 30, 60]
                  .map((m) => ChoiceChip(
                        label: Text(m == 0 ? 'إيقاف المؤقت' : '$m دقيقة'),
                        selected: state.sleepMinutesRemaining == m,
                        onSelected: (_) {
                          state.setSleepTimer(m);
                          Navigator.pop(context);
                        },
                      ))
                  .toList(),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final dur = state.playerDur > Duration.zero
        ? state.playerDur
        : Duration(seconds: file.durationSec.round());
    final pos = state.playerPos > dur ? dur : state.playerPos;
    final frac = dur.inMilliseconds > 0
        ? (pos.inMilliseconds / dur.inMilliseconds).clamp(0.0, 1.0)
        : 0.0;
    final segments = job.analysis.segments;
    final approxOriginalSec = job.durationSec > 0 ? job.durationSec * frac : pos.inSeconds.toDouble();

    return Scaffold(
      backgroundColor: NaqaaColors.deepForest,
      appBar: AppBar(
        foregroundColor: Colors.white,
        title: const Text('مشغّل التلاوة', style: TextStyle(color: Colors.white)),
        actions: [
          IconButton(
            onPressed: onOpenAnalysis,
            icon: const Icon(Icons.analytics_outlined),
            tooltip: 'تفاصيل التحليل',
          ),
        ],
      ),
      body: CinematicAuroraBackdrop(
        forceDark: true,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(22, 8, 22, 32),
          children: [
            Hero(
              tag: heroTag.isEmpty ? 'player_art_${job.jobId}' : heroTag,
              child: Container(
                height: 215,
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(28),
                  gradient: const LinearGradient(
                    begin: Alignment.topRight,
                    end: Alignment.bottomLeft,
                    colors: [Color(0xFF17855B), Color(0xFF093625), Color(0xFF03120D)],
                  ),
                  border: Border.all(
                      color: NaqaaColors.gold.withValues(alpha: 0.45), width: 1.4),
                  boxShadow: [
                    BoxShadow(
                      color: NaqaaColors.emeraldBright.withValues(alpha: 0.25),
                      blurRadius: 28,
                      offset: const Offset(0, 12),
                    ),
                  ],
                ),
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(28),
                  child: Stack(
                    alignment: Alignment.center,
                    children: [
                      Positioned.fill(
                        child: CustomPaint(
                          painter: IslamicStarLatticePainter(
                            color: NaqaaColors.gold.withValues(alpha: 0.08),
                          ),
                        ),
                      ),
                      Positioned(
                        bottom: 0,
                        left: 0,
                        right: 0,
                        child: MosqueSkylineWatermark(
                          height: 118,
                          color: Colors.white.withValues(alpha: 0.14),
                        ),
                      ),
                      Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Container(
                            padding: const EdgeInsets.all(6),
                            decoration: BoxDecoration(
                              shape: BoxShape.circle,
                              boxShadow: [
                                BoxShadow(
                                  color: NaqaaColors.gold.withValues(alpha: 0.24),
                                  blurRadius: 24,
                                  spreadRadius: 2,
                                ),
                              ],
                            ),
                            child: const NaqaaLogoBadge(size: 84),
                          ),
                          const SizedBox(height: 10),
                          Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              LiveEqualizerBars(active: state.isPlaying, height: 14),
                              const SizedBox(width: 8),
                              const Text(
                                'تلاوة منقّاة بالذكاء الصوتي',
                                style: TextStyle(
                                  color: NaqaaColors.goldSoft,
                                  fontSize: 12.5,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ),

            const SizedBox(height: 22),

            Text(
              job.title,
              textAlign: TextAlign.center,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 22,
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              '${job.rakahsDetected} ركعة · نقاء ${job.purityScore}% · ${file.filename}',
              textAlign: TextAlign.center,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: NaqaaColors.textMutedDark, fontSize: 12.5),
            ),

            const SizedBox(height: 22),

            if (state.playerError.isNotEmpty) ...[
              Container(
                margin: const EdgeInsets.only(bottom: 14),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: NaqaaColors.danger.withValues(alpha: 0.18),
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Text(
                  state.playerError,
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: Color(0xFFFFB4B0), fontSize: 12),
                ),
              ),
            ],

            InteractiveWaveform(
              progress: frac,
              height: 66,
              seed: job.jobId.hashCode,
              darkSurface: true,
              onSeekFraction: (f) {
                final targetMs = (dur.inMilliseconds * f).round();
                state.seekTo(Duration(milliseconds: targetMs));
              },
            ),

            const SizedBox(height: 8),

            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(_fmt(pos), style: const TextStyle(color: NaqaaColors.goldSoft, fontSize: 12)),
                Text(_fmt(dur), style: const TextStyle(color: NaqaaColors.textMutedDark, fontSize: 12)),
              ],
            ),

            const SizedBox(height: 18),

            Row(
              mainAxisAlignment: MainAxisAlignment.spaceEvenly,
              children: [
                IconButton(
                  onPressed: () => state.toggleLoop(),
                  icon: Icon(
                    Icons.repeat_rounded,
                    color: state.loopAudio ? NaqaaColors.gold : Colors.white54,
                  ),
                ),
                IconButton(
                  onPressed: () => state.seekRelative(-15),
                  icon: const Icon(Icons.replay_10_rounded, color: Colors.white, size: 32),
                ),
                CinematicTapScale(
                  onTap: () {
                    if (state.currentPlayingFile?.filename != file.filename) {
                      state.playJobFile(job, file);
                    } else {
                      state.togglePlayPause();
                    }
                  },
                  child: Container(
                    width: 76,
                    height: 76,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      gradient: NaqaaColors.actionGradient,
                      border: Border.all(
                          color: NaqaaColors.goldSoft.withValues(alpha: 0.72), width: 1.6),
                      boxShadow: [
                        BoxShadow(
                          color: NaqaaColors.emeraldBright.withValues(alpha: 0.45),
                          blurRadius: 24,
                          spreadRadius: 2,
                        ),
                        BoxShadow(
                          color: NaqaaColors.gold.withValues(alpha: 0.18),
                          blurRadius: 16,
                        ),
                      ],
                    ),
                    child: Icon(
                      state.isPlaying ? Icons.pause_rounded : Icons.play_arrow_rounded,
                      color: Colors.white,
                      size: 42,
                    ),
                  ),
                ),
                IconButton(
                  onPressed: () => state.seekRelative(15),
                  icon: const Icon(Icons.forward_10_rounded, color: Colors.white, size: 32),
                ),
                PopupMenuButton<double>(
                  initialValue: state.playbackSpeed,
                  onSelected: (v) => state.setSpeed(v),
                  itemBuilder: (_) => const [
                    PopupMenuItem(value: 0.75, child: Text('0.75x')),
                    PopupMenuItem(value: 1.0, child: Text('1.0x')),
                    PopupMenuItem(value: 1.25, child: Text('1.25x')),
                    PopupMenuItem(value: 1.5, child: Text('1.5x')),
                  ],
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(10),
                      color: Colors.white.withValues(alpha: 0.1),
                    ),
                    child: Text(
                      '${state.playbackSpeed}x',
                      style: const TextStyle(
                          color: NaqaaColors.goldSoft, fontWeight: FontWeight.w700, fontSize: 12),
                    ),
                  ),
                ),
              ],
            ),

            const SizedBox(height: 16),

            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                TextButton.icon(
                  onPressed: () => _pickSleepTimer(context),
                  icon: const Icon(Icons.bedtime_outlined, color: NaqaaColors.goldSoft, size: 18),
                  label: Text(
                    state.sleepMinutesRemaining > 0
                        ? 'إيقاف بعد ${state.sleepMinutesRemaining} د'
                        : 'مؤقت نوم',
                    style: const TextStyle(color: NaqaaColors.textMutedDark, fontSize: 12),
                  ),
                ),
                const SizedBox(width: 14),
                TextButton.icon(
                  onPressed: () => state.toggleFavorite(job.jobId),
                  icon: Icon(
                    state.favoriteJobIds.contains(job.jobId)
                        ? Icons.favorite
                        : Icons.favorite_border,
                    color: NaqaaColors.gold,
                    size: 18,
                  ),
                  label: const Text('المفضلة',
                      style: TextStyle(color: NaqaaColors.textMutedDark, fontSize: 12)),
                ),
              ],
            ),

            // Interactive Rakah Chapters Strip with live active chapter highlighting
            if (segments.isNotEmpty) ...[
              const SizedBox(height: 18),
              const Text(
                'فواصل الركعات (اضغط للانتقال المباشر)',
                style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 14),
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: segments.map((seg) {
                  final startS = seg.surahStartSec ?? 0.0;
                  final endS = seg.surahEndSec ?? startS;
                  final isCurrent = approxOriginalSec >= startS && approxOriginalSec <= endS;
                  return ActionChip(
                    avatar: isCurrent
                        ? const Icon(Icons.graphic_eq_rounded,
                            size: 15, color: NaqaaColors.goldSoft)
                        : null,
                    backgroundColor: isCurrent
                        ? NaqaaColors.emerald.withValues(alpha: 0.48)
                        : NaqaaColors.darkSurface,
                    side: BorderSide(
                      color: isCurrent
                          ? NaqaaColors.gold
                          : NaqaaColors.emeraldBright.withValues(alpha: 0.35),
                    ),
                    label: Text(
                      'ركعة ${seg.rakah}: ${seg.surah} (${startS.toStringAsFixed(0)}ث)',
                      style: TextStyle(
                        fontFamily: 'Amiri',
                        color: isCurrent ? NaqaaColors.goldSoft : Colors.white,
                        fontWeight: isCurrent ? FontWeight.w800 : FontWeight.w600,
                        fontSize: 13.5,
                      ),
                    ),
                    onPressed: () {
                      final targetRatio = job.durationSec > 0
                          ? (startS / job.durationSec).clamp(0.0, 0.95)
                          : 0.0;
                      state.seekTo(Duration(
                        milliseconds: (dur.inMilliseconds * targetRatio).round(),
                      ));
                    },
                  );
                }).toList(),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
