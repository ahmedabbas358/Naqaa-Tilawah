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
      child: Container(
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(22),
          boxShadow: [
            BoxShadow(
              color: Colors.black.withValues(alpha: 0.44),
              blurRadius: 24,
              offset: const Offset(0, 10),
            ),
            if (state.isPlaying)
              BoxShadow(
                color: NaqaaColors.emeraldBright.withValues(alpha: 0.24),
                blurRadius: 20,
                spreadRadius: -4,
              ),
          ],
        ),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(22),
          child: BackdropFilter(
            filter: ImageFilter.blur(sigmaX: 20, sigmaY: 20),
            child: InkWell(
              onTap: onTap,
              borderRadius: BorderRadius.circular(22),
              child: Container(
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(22),
                  gradient: LinearGradient(
                    begin: Alignment.topRight,
                    end: Alignment.bottomLeft,
                    colors: [
                      const Color(0xFF14573F).withValues(alpha: 0.88),
                      const Color(0xFF051C13).withValues(alpha: 0.94),
                    ],
                  ),
                  border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.52), width: 1.15),
                ),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    LuminousLightStrip(progress: progress, height: 2.8),
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
                      child: Row(
                        children: [
                          Hero(
                            tag: 'player_art_${job.jobId}',
                            child: Container(
                              width: 42,
                              height: 42,
                              decoration: BoxDecoration(
                                borderRadius: BorderRadius.circular(13),
                                gradient: const LinearGradient(
                                  colors: [NaqaaColors.emeraldBright, Color(0xFF0A3A29)],
                                ),
                                border: Border.all(
                                    color: NaqaaColors.goldSoft.withValues(alpha: 0.60)),
                                boxShadow: [
                                  if (state.isPlaying)
                                    BoxShadow(
                                      color: NaqaaColors.gold.withValues(alpha: 0.35),
                                      blurRadius: 12,
                                    ),
                                ],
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
                                    fontWeight: FontWeight.w800,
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
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
