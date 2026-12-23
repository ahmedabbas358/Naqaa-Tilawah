import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/islamic_patterns.dart';
import '../widgets/pro_paywall_sheet.dart';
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

  void _promptSaveBookmark(BuildContext context, OutputAudioFile activeFile) {
    final ctrl = TextEditingController();
    final isAb = state.loopStart != null && state.loopEnd != null;
    final startDur = isAb ? state.loopStart! : state.playerPos;
    final endDur = isAb ? state.loopEnd : null;
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(isAb ? 'حفظ مقطع الحفظ A-B' : 'حفظ علامة مرجعية'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              isAb
                  ? 'المدى: ${_fmt(startDur)} ⟷ ${_fmt(endDur!)}'
                  : 'الموضع: ${_fmt(startDur)}',
              style: const TextStyle(fontSize: 12, color: NaqaaColors.gold),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: ctrl,
              autofocus: true,
              decoration: const InputDecoration(
                labelText: 'تسمية العلامة (مثال: أواخر الكهف)',
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('إلغاء'),
          ),
          FilledButton(
            onPressed: () {
              state.addBookmark(
                job,
                activeFile,
                label: ctrl.text.trim(),
                start: startDur,
                end: endDur,
              );
              Navigator.pop(ctx);
            },
            child: const Text('حفظ'),
          ),
        ],
      ),
    );
  }

  Future<void> _copyRecitationCard(BuildContext context) async {
    final surahsTxt = job.surahs.isNotEmpty ? job.surahs.join(' · ') : 'تلاوة صافية';
    final card = '🕌 ${job.title}\n'
        '📖 السور: $surahsTxt\n'
        '✨ درجة النقاء: ${job.purityScore}% · ${job.rakahsDetected} ركعة\n'
        '🎧 نُقّيت عبر تطبيق نقاء التلاوة';
    await Clipboard.setData(ClipboardData(text: card));
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('تم نسخ بطاقة التلاوة إلى الحافظة ✓')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final activeFile =
        (state.currentPlayingJob?.jobId == job.jobId && state.currentPlayingFile != null)
            ? state.currentPlayingFile!
            : file;
    final dur = state.playerDur > Duration.zero
        ? state.playerDur
        : Duration(seconds: activeFile.durationSec.round());
    final pos = state.playerPos > dur ? dur : state.playerPos;
    final frac = dur.inMilliseconds > 0
        ? (pos.inMilliseconds / dur.inMilliseconds).clamp(0.0, 1.0)
        : 0.0;
    final loopStartFrac = (state.loopStart != null && dur.inMilliseconds > 0)
        ? (state.loopStart!.inMilliseconds / dur.inMilliseconds).clamp(0.0, 1.0)
        : null;
    final loopEndFrac = (state.loopEnd != null && dur.inMilliseconds > 0)
        ? (state.loopEnd!.inMilliseconds / dur.inMilliseconds).clamp(0.0, 1.0)
        : null;
    final segments = job.analysis.segments;
    final approxOriginalSec = job.durationSec > 0 ? job.durationSec * frac : pos.inSeconds.toDouble();
    final isCached = state.cachedJobIds.contains(job.jobId);
    final dlProg = state.cacheDownloadProgress[job.jobId];
    final files = job.outputFiles;
    final activeIdx = files.indexWhere((f) => f.filename == activeFile.filename);

    return Scaffold(
      backgroundColor: NaqaaColors.deepForest,
      appBar: AppBar(
        foregroundColor: Colors.white,
        title: const Text('مشغّل التلاوة', style: TextStyle(color: Colors.white)),
        actions: [
          IconButton(
            onPressed: dlProg != null
                ? null
                : () => handleOfflineToggle(context, state, job),
            icon: dlProg != null
                ? SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(
                      value: dlProg,
                      strokeWidth: 2,
                      color: NaqaaColors.goldSoft,
                    ),
                  )
                : Icon(
                    isCached
                        ? Icons.offline_pin_rounded
                        : Icons.download_for_offline_outlined,
                    color: isCached ? NaqaaColors.emeraldMint : Colors.white,
                  ),
            tooltip: isCached ? 'محفوظ بدون نت (اضغط للإزالة)' : 'حفظ للاستماع بدون إنترنت',
          ),
          IconButton(
            onPressed: () => state.toggleCinemaTheaterMode(),
            icon: Icon(
              state.cinemaTheaterMode
                  ? Icons.wb_twilight_rounded
                  : Icons.auto_awesome_outlined,
              color: state.cinemaTheaterMode ? NaqaaColors.goldSoft : Colors.white,
            ),
            tooltip: state.cinemaTheaterMode
                ? 'إنهاء وضع الخشوع السينمائي'
                : 'وضع الخشوع السينمائي',
          ),
          IconButton(
            onPressed: onOpenAnalysis,
            icon: const Icon(Icons.analytics_outlined),
            tooltip: 'تفاصيل التحليل',
          ),
        ],
      ),
      body: CinematicAuroraBackdrop(
        forceDark: true,
        cinemaLighting: state.cinemaLighting,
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
              '${job.rakahsDetected} ركعة · نقاء ${job.purityScore}% · ${activeFile.filename}${isCached ? ' · أوفلاين' : ''}',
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
              height: 68,
              seed: job.jobId.hashCode ^ activeFile.filename.hashCode,
              peaks: job.analysis.waveformPeaks,
              darkSurface: true,
              loopStartFraction: loopStartFrac,
              loopEndFraction: loopEndFrac,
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
                if (state.loopStart != null || state.loopEnd != null)
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(999),
                      color: NaqaaColors.gold.withValues(alpha: 0.18),
                      border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.45)),
                    ),
                    child: Text(
                      'تكرار A-B: ${state.loopStart != null ? _fmt(state.loopStart!) : "--:--"} ⟷ ${state.loopEnd != null ? _fmt(state.loopEnd!) : "--:--"}',
                      style: const TextStyle(
                        color: NaqaaColors.goldSoft,
                        fontSize: 10.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                Text(_fmt(dur), style: const TextStyle(color: NaqaaColors.textMutedDark, fontSize: 12)),
              ],
            ),

            const SizedBox(height: 10),
            LuminousLightStrip(progress: frac, height: 3.5),
            const SizedBox(height: 14),

            // Audio Listening Clarity Focus Selector
            CinematicGlassCard(
              forceDark: true,
              borderRadius: 16,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              child: Row(
                children: [
                  const Icon(Icons.graphic_eq_rounded,
                      size: 16, color: NaqaaColors.goldSoft),
                  const SizedBox(width: 8),
                  const Text(
                    'نمط الاستماع:',
                    style: TextStyle(
                      color: NaqaaColors.textMutedDark,
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: Row(
                        children: [
                          for (final p in const [
                            ('standard', 'نقاء قياسي', 1.0),
                            ('warm_mosque', 'دفء الحرم', 0.95),
                            ('hifz_focus', 'تركيز الحفظ', 0.85),
                          ])
                            Padding(
                              padding: const EdgeInsets.only(left: 6),
                              child: ChoiceChip(
                                visualDensity: VisualDensity.compact,
                                label: Text(p.$2,
                                    style: const TextStyle(
                                        fontSize: 10.5, fontWeight: FontWeight.w700)),
                                selected: state.audioClarityPreset == p.$1,
                                onSelected: (_) async {
                                  await state.setAudioClarityPreset(p.$1);
                                  await state.setSpeed(p.$3);
                                  if (p.$1 == 'warm_mosque' && !state.cinemaTheaterMode) {
                                    state.toggleCinemaTheaterMode(true);
                                  } else if (p.$1 == 'standard' && state.cinemaTheaterMode) {
                                    state.toggleCinemaTheaterMode(false);
                                  }
                                },
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),

            const SizedBox(height: 12),

            CinematicGlassCard(
              forceDark: true,
              highlighted: state.isPlaying,
              borderRadius: 22,
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 12),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                children: [
                  IconButton(
                    onPressed: () => state.toggleLoop(),
                    tooltip: 'تكرار المقطع',
                    icon: Icon(
                      Icons.repeat_rounded,
                      color: state.loopAudio ? NaqaaColors.gold : Colors.white54,
                    ),
                  ),
                  if (files.length > 1)
                    IconButton(
                      onPressed: activeIdx > 0 ? () => state.playPrevInJob() : null,
                      tooltip: 'السورة/الركعة السابقة',
                      icon: Icon(
                        Icons.skip_next_rounded,
                        color: activeIdx > 0 ? Colors.white : Colors.white24,
                        size: 30,
                      ),
                    )
                  else
                    IconButton(
                      tooltip: 'ترجيع ${state.skipIntervalSec} ثانية',
                      onPressed: () => state.seekRelative(-state.skipIntervalSec),
                      icon: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(Icons.replay_rounded, color: Colors.white, size: 24),
                          Text(
                            '-${state.skipIntervalSec}ث',
                            style: const TextStyle(color: NaqaaColors.goldSoft, fontSize: 9.5, fontWeight: FontWeight.w800),
                          ),
                        ],
                      ),
                    ),
                  CinematicTapScale(
                    onTap: () {
                      if (state.currentPlayingFile?.filename != activeFile.filename) {
                        state.playJobFile(job, activeFile);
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
                            color: NaqaaColors.goldSoft.withValues(alpha: 0.78), width: 1.8),
                        boxShadow: [
                          BoxShadow(
                            color: NaqaaColors.emeraldBright.withValues(alpha: 0.52),
                            blurRadius: 28,
                            spreadRadius: 3,
                          ),
                          BoxShadow(
                            color: NaqaaColors.gold.withValues(alpha: 0.28),
                            blurRadius: 18,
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
                  if (files.length > 1)
                    IconButton(
                      onPressed: (activeIdx >= 0 && activeIdx + 1 < files.length)
                          ? () => state.playNextInJob()
                          : null,
                      tooltip: 'السورة/الركعة التالية',
                      icon: Icon(
                        Icons.skip_previous_rounded,
                        color: (activeIdx >= 0 && activeIdx + 1 < files.length)
                            ? Colors.white
                            : Colors.white24,
                        size: 30,
                      ),
                    )
                  else
                    IconButton(
                      tooltip: 'تقديم ${state.skipIntervalSec} ثانية',
                      onPressed: () => state.seekRelative(state.skipIntervalSec),
                      icon: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(Icons.forward_rounded, color: Colors.white, size: 24),
                          Text(
                            '+${state.skipIntervalSec}ث',
                            style: const TextStyle(color: NaqaaColors.goldSoft, fontSize: 9.5, fontWeight: FontWeight.w800),
                          ),
                        ],
                      ),
                    ),
                  PopupMenuButton<double>(
                    initialValue: state.playbackSpeed,
                    onSelected: (v) => state.setSpeed(v),
                    itemBuilder: (_) => const [
                      PopupMenuItem(value: 0.5, child: Text('0.5x (مراجعة دقيقة)')),
                      PopupMenuItem(value: 0.75, child: Text('0.75x')),
                      PopupMenuItem(value: 1.0, child: Text('1.0x (طبيعي)')),
                      PopupMenuItem(value: 1.25, child: Text('1.25x')),
                      PopupMenuItem(value: 1.5, child: Text('1.5x')),
                      PopupMenuItem(value: 2.0, child: Text('2.0x')),
                    ],
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(10),
                        color: Colors.white.withValues(alpha: 0.12),
                        border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.35)),
                      ),
                      child: Text(
                        '${state.playbackSpeed}x',
                        style: const TextStyle(
                            color: NaqaaColors.goldSoft, fontWeight: FontWeight.w800, fontSize: 12),
                      ),
                    ),
                  ),
                ],
              ),
            ),

            const SizedBox(height: 14),

            if (state.playQueue.length > 1 && files.length <= 1) ...[
              Container(
                margin: const EdgeInsets.only(bottom: 10),
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(12),
                  color: NaqaaColors.emerald.withValues(alpha: 0.2),
                  border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.3)),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    IconButton(
                      onPressed: state.playQueueIndex > 0 ? () => state.playPrevQueued() : null,
                      icon: const Icon(Icons.skip_next_rounded, color: Colors.white, size: 22),
                    ),
                    Text(
                      'قائمة التشغيل: ${state.playQueueIndex + 1} / ${state.playQueue.length}',
                      style: const TextStyle(color: NaqaaColors.goldSoft, fontSize: 12, fontWeight: FontWeight.w700),
                    ),
                    IconButton(
                      onPressed: state.playQueueIndex + 1 < state.playQueue.length
                          ? () => state.playNextQueued()
                          : null,
                      icon: const Icon(Icons.skip_previous_rounded, color: Colors.white, size: 22),
                    ),
                  ],
                ),
              ),
            ],
            // A-B Hifz Loop Glass Console (hidden in pure Cinema Theater Mode)
            if (!state.cinemaTheaterMode)
              CinematicGlassCard(
                forceDark: true,
                highlighted: state.loopStart != null && state.loopEnd != null,
                borderRadius: 18,
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Expanded(
                          child: Text(
                            'وضع الحفظ والمراجعة (تكرار مقطع محدد A-B)',
                            style: TextStyle(
                              color: NaqaaColors.goldSoft,
                              fontSize: 11.5,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                        TextButton.icon(
                          style: TextButton.styleFrom(
                            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                            minimumSize: Size.zero,
                            tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                          ),
                          onPressed: () => _promptSaveBookmark(context, activeFile),
                          icon: const Icon(Icons.bookmark_add_outlined,
                              color: NaqaaColors.emeraldMint, size: 16),
                          label: const Text(
                            'حفظ علامة',
                            style: TextStyle(
                              color: NaqaaColors.emeraldMint,
                              fontSize: 11,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Expanded(
                          child: OutlinedButton(
                            style: OutlinedButton.styleFrom(
                              foregroundColor: state.loopStart != null ? NaqaaColors.goldSoft : Colors.white70,
                              side: BorderSide(
                                color: state.loopStart != null
                                    ? NaqaaColors.gold
                                    : Colors.white24,
                              ),
                              padding: const EdgeInsets.symmetric(vertical: 8),
                            ),
                            onPressed: () => state.setLoopPointA(),
                            child: Text(
                              state.loopStart != null ? 'نقطة أ (${_fmt(state.loopStart!)})' : 'تحديد أ',
                              style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: OutlinedButton(
                            style: OutlinedButton.styleFrom(
                              foregroundColor: state.loopEnd != null ? NaqaaColors.goldSoft : Colors.white70,
                              side: BorderSide(
                                color: state.loopEnd != null
                                    ? NaqaaColors.gold
                                    : Colors.white24,
                              ),
                              padding: const EdgeInsets.symmetric(vertical: 8),
                            ),
                            onPressed: () => state.setLoopPointB(),
                            child: Text(
                              state.loopEnd != null ? 'نقطة ب (${_fmt(state.loopEnd!)})' : 'تحديد ب',
                              style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
                            ),
                          ),
                        ),
                        if (state.loopStart != null || state.loopEnd != null) ...[
                          const SizedBox(width: 6),
                          IconButton(
                            tooltip: 'مسح تكرار A-B',
                            onPressed: () => state.clearABLoop(),
                            icon: const Icon(Icons.close_rounded, color: Colors.white60, size: 20),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Text(
                          state.abRepeatTarget > 0
                              ? 'عداد التكرار (${state.abRepeatsDone}/${state.abRepeatTarget}):'
                              : 'عداد التكرار:',
                          style: const TextStyle(color: NaqaaColors.textMutedDark, fontSize: 11),
                        ),
                        const SizedBox(width: 8),
                        for (final cnt in [0, 3, 5, 10])
                          Padding(
                            padding: const EdgeInsets.only(left: 5),
                            child: InkWell(
                              borderRadius: BorderRadius.circular(8),
                              onTap: () => state.setAbRepeatTarget(cnt),
                              child: Container(
                                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(8),
                                  color: state.abRepeatTarget == cnt
                                      ? NaqaaColors.gold.withValues(alpha: 0.25)
                                      : Colors.white.withValues(alpha: 0.06),
                                  border: Border.all(
                                    color: state.abRepeatTarget == cnt
                                        ? NaqaaColors.gold
                                        : Colors.white12,
                                  ),
                                ),
                                child: Text(
                                  cnt == 0 ? '∞' : '$cnt×',
                                  style: TextStyle(
                                    color: state.abRepeatTarget == cnt
                                        ? NaqaaColors.goldSoft
                                        : Colors.white70,
                                    fontSize: 11,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                              ),
                            ),
                          ),
                      ],
                    ),
                  ],
                ),
              ),

            Builder(builder: (ctx) {
              final jobBookmarks = state.bookmarksForJob(job.jobId);
              if (jobBookmarks.isEmpty) return const SizedBox.shrink();
              return Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Text(
                      'إشارات ومقاطع الحفظ المحفوظة',
                      style: TextStyle(
                          color: NaqaaColors.goldSoft, fontWeight: FontWeight.w800, fontSize: 13),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: jobBookmarks.map((bm) {
                        final rangeLabel = bm.isLoop
                            ? '${_fmt(Duration(milliseconds: bm.startMs))} ⟷ ${_fmt(Duration(milliseconds: bm.endMs!))}'
                            : _fmt(Duration(milliseconds: bm.startMs));
                        return InputChip(
                          avatar: Icon(
                            bm.isLoop ? Icons.repeat_on_rounded : Icons.bookmark_rounded,
                            size: 15,
                            color: NaqaaColors.gold,
                          ),
                          backgroundColor: NaqaaColors.darkSurface,
                          side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.35)),
                          label: Text(
                            '${bm.label} ($rangeLabel)',
                            style: const TextStyle(color: Colors.white, fontSize: 11.5),
                          ),
                          onPressed: () {
                            final start = Duration(milliseconds: bm.startMs);
                            if (bm.isLoop) {
                              state.loopBetween(start, Duration(milliseconds: bm.endMs!));
                            } else {
                              state.clearABLoop();
                              state.seekTo(start);
                            }
                          },
                          onDeleted: () => state.removeBookmark(bm.id),
                          deleteIconColor: Colors.white54,
                        );
                      }).toList(),
                    ),
                  ],
                ),
              );
            }),

            if (files.length > 1) ...[
              const SizedBox(height: 14),
              Text(
                'المقاطع الناتجة (${activeIdx >= 0 ? activeIdx + 1 : 1} / ${files.length})',
                style: const TextStyle(
                  color: Colors.white,
                  fontWeight: FontWeight.w800,
                  fontSize: 13.5,
                ),
              ),
              const SizedBox(height: 8),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: files.asMap().entries.map((e) {
                    final f = e.value;
                    final isAct = f.filename == activeFile.filename;
                    return Padding(
                      padding: const EdgeInsets.only(left: 8),
                      child: ChoiceChip(
                        label: Text(
                          '${e.key + 1}. ${f.filename}',
                          style: TextStyle(
                            fontSize: 11.5,
                            color: isAct ? NaqaaColors.goldSoft : Colors.white70,
                          ),
                        ),
                        selected: isAct,
                        selectedColor: NaqaaColors.emerald.withValues(alpha: 0.45),
                        backgroundColor: NaqaaColors.darkSurface,
                        onSelected: (_) => state.playJobFile(job, f),
                      ),
                    );
                  }).toList(),
                ),
              ),
            ],

            const SizedBox(height: 16),

            Wrap(
              alignment: WrapAlignment.center,
              spacing: 8,
              runSpacing: 4,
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
                TextButton.icon(
                  onPressed: () => _copyRecitationCard(context),
                  icon: const Icon(Icons.copy_all_rounded, color: NaqaaColors.emeraldMint, size: 18),
                  label: const Text('نسخ الملخص',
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
