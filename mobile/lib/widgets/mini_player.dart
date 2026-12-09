import 'dart:ui';
import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/theme.dart';
import 'cinematic_effects.dart';

class MiniPlayerBar extends StatelessWidget {
  final NaqaaAppState state;
  final VoidCallback onTap;

  const MiniPlayerBar({super.key, required this.state, required this.onTap});

  @override
  Widget build(BuildContext context) {
    final job = state.currentPlayingJob;
    final file = state.currentPlayingFile;
    if (job == null || file == null) return const SizedBox.shrink();

    final progress = state.playerDur.inMilliseconds > 0
        ? (state.playerPos.inMilliseconds / state.playerDur.inMilliseconds).clamp(0.0, 1.0)
        : 0.0;

    return Padding(
      padding: const EdgeInsets.fromLTRB(14, 0, 14, 8),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(20),
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 14, sigmaY: 14),
          child: InkWell(
            onTap: onTap,
            borderRadius: BorderRadius.circular(20),
            child: Container(
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(20),
                gradient: LinearGradient(
                  begin: Alignment.topRight,
                  end: Alignment.bottomLeft,
                  colors: [
                    const Color(0xFF114B36).withValues(alpha: 0.94),
                    const Color(0xFF051C13).withValues(alpha: 0.97),
                  ],
                ),
                border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.46), width: 1.1),
                boxShadow: [
                  BoxShadow(
                    color: Colors.black.withValues(alpha: 0.40),
                    blurRadius: 20,
                    offset: const Offset(0, 8),
                  ),
                ],
              ),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
                    child: Row(
                      children: [
                        Hero(
                          tag: 'player_art_${job.jobId}',
                          child: Container(
                            width: 40,
                            height: 40,
                            decoration: BoxDecoration(
                              borderRadius: BorderRadius.circular(12),
                              gradient: const LinearGradient(
                                colors: [NaqaaColors.emeraldBright, Color(0xFF0A3A29)],
                              ),
                              border: Border.all(
                                  color: NaqaaColors.gold.withValues(alpha: 0.45)),
                            ),
                            child: Center(
                              child: LiveEqualizerBars(active: state.isPlaying),
                            ),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                job.title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  color: Colors.white,
                                  fontWeight: FontWeight.w700,
                                  fontSize: 13,
                                ),
                              ),
                              Text(
                                '${job.rakahsDetected} ركعة · نقاء ${job.purityScore}%${state.playQueue.length > 1 && state.playQueueIndex >= 0 ? ' · ${state.playQueueIndex + 1}/${state.playQueue.length}' : ''}',
                                style: const TextStyle(
                                  color: NaqaaColors.textMutedDark,
                                  fontSize: 11,
                                ),
                              ),
                            ],
                          ),
                        ),
                        if (state.playQueue.length > 1 || job.outputFiles.length > 1)
                          IconButton(
                            tooltip: 'التالي',
                            onPressed: () {
                              if (job.outputFiles.length > 1) {
                                state.playNextInJob();
                              } else {
                                state.playNextQueued();
                              }
                            },
                            icon: const Icon(
                              Icons.skip_previous_rounded,
                              color: Colors.white70,
                              size: 24,
                            ),
                          ),
                        IconButton(
                          onPressed: () => state.togglePlayPause(),
                          icon: Icon(
                            state.isPlaying
                                ? Icons.pause_circle_filled
                                : Icons.play_circle_filled,
                            color: NaqaaColors.goldSoft,
                            size: 36,
                          ),
                        ),
                        IconButton(
                          tooltip: 'إغلاق',
                          onPressed: () => state.stopPlayback(),
                          icon: const Icon(
                            Icons.close_rounded,
                            color: Colors.white54,
                            size: 20,
                          ),
                        ),
                      ],
                    ),
                  ),
                  LinearProgressIndicator(
                    value: progress,
                    minHeight: 3,
                    backgroundColor: Colors.white.withValues(alpha: 0.1),
                    valueColor: const AlwaysStoppedAnimation<Color>(NaqaaColors.gold),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
