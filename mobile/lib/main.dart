import 'dart:ui';
import 'package:flutter/foundation.dart' show FlutterError, PlatformDispatcher;
import 'package:flutter/material.dart';
import 'core/app_state.dart';
import 'core/l10n.dart';
import 'core/models.dart';
import 'core/theme.dart';
import 'screens/analysis_screen.dart';
import 'screens/gate_screens.dart';
import 'screens/history_screen.dart';
import 'screens/home_screen.dart';
import 'screens/library_screen.dart';
import 'screens/player_screen.dart';
import 'screens/process_screen.dart';
import 'screens/processing_screen.dart';
import 'screens/results_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/splash_onboarding_screen.dart';
import 'widgets/cinematic_effects.dart';
import 'widgets/islamic_patterns.dart';
import 'widgets/mini_player.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  FlutterError.onError = (details) {
    // Suppress leaking internal paths, URIs, or secrets in uncaught error handlers
  };
  PlatformDispatcher.instance.onError = (error, stack) => true;
  final appState = NaqaaAppState()..init();
  runApp(NaqaaTilawahApp(state: appState));
}

class NaqaaTilawahApp extends StatelessWidget {
  final NaqaaAppState state;
  const NaqaaTilawahApp({super.key, required this.state});

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: state,
      builder: (context, _) {
        final isEn = state.languageCode == 'en';
        return MaterialApp(
          debugShowCheckedModeBanner: false,
          title: isEn ? 'Naqaa Tilawah' : 'نقاء التلاوة',
          theme: NaqaaTheme.light(),
          darkTheme: NaqaaTheme.dark(),
          themeMode: state.isDark ? ThemeMode.dark : ThemeMode.light,
          builder: (context, child) {
            return Directionality(
              textDirection: isEn ? TextDirection.ltr : TextDirection.rtl,
              child: child ?? const SizedBox.shrink(),
            );
          },
          home: _RootRouter(state: state),
        );
      },
    );
  }
}

class _RootRouter extends StatefulWidget {
  final NaqaaAppState state;
  const _RootRouter({required this.state});

  @override
  State<_RootRouter> createState() => _RootRouterState();
}

class _RootRouterState extends State<_RootRouter> with WidgetsBindingObserver {
  bool _inBackground = false;
  final _pinUnlockCtrl = TextEditingController();
  String _pinErr = '';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _pinUnlockCtrl.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState appLifecycleState) {
    final obscured = appLifecycleState == AppLifecycleState.inactive ||
        appLifecycleState == AppLifecycleState.paused ||
        appLifecycleState == AppLifecycleState.hidden;
    if (obscured != _inBackground && mounted) {
      setState(() => _inBackground = obscured);
      if (appLifecycleState == AppLifecycleState.paused) {
        widget.state.lockAppPrivacy();
      }
    }
  }
  void _openJobFlow(JobRecord job, {String heroTag = ''}) {
    if (job.status == 'processing' || job.status == 'queued') {
      widget.state.activeJob = job;
      Navigator.of(context).push(
        buildCinematicRoute(
          AnimatedBuilder(
            animation: widget.state,
            builder: (ctx, _) => ProcessingScreen(
              state: widget.state,
              onCancel: () => Navigator.of(ctx).pop(),
              onRetry: () {
                Navigator.of(ctx).pop();
                _openNewProcess(widget.state.lastProcessDraft?.mode, draft: widget.state.lastProcessDraft);
              },
              onDone: (completed) {
                Navigator.of(ctx).pushReplacement(
                  buildCinematicRoute(_buildResultsRoute(completed, heroTag: heroTag)),
                );
              },
            ),
          ),
        ),
      );
      return;
    }
    Navigator.of(context).push(buildCinematicRoute(_buildResultsRoute(job, heroTag: heroTag)));
  }

  Widget _buildResultsRoute(JobRecord job, {String heroTag = ''}) {
    return AnimatedBuilder(
      animation: widget.state,
      builder: (ctx, _) => ResultsScreen(
        state: widget.state,
        job: job,
        onPlayFile: (file) {
          widget.state.playJobFile(job, file);
          Navigator.of(ctx).push(
            buildCinematicRoute(
              AnimatedBuilder(
                animation: widget.state,
                builder: (pCtx, _) => PlayerScreen(
                  state: widget.state,
                  job: job,
                  file: file,
                  heroTag: heroTag.isEmpty ? 'player_art_${job.jobId}' : heroTag,
                  onOpenAnalysis: () => Navigator.of(pCtx).push(
                    buildCinematicRoute(
                      AnalysisScreen(state: widget.state, selectedJob: job),
                    ),
                  ),
                ),
              ),
            ),
          );
        },
        onRecut: () {
          final srcUrl = job.sourceUrl.trim();
          final srcTab = (job.sourceType == 'youtube_local' ||
                  (job.sourceType == 'url' && srcUrl.contains('youtu')))
              ? 2
              : ((job.sourceType == 'url_local' || job.sourceType == 'url') ? 1 : 0);
          final savedRanges = job.mode == 'custom'
              ? job.analysis.segments
                  .where((seg) =>
                      seg.surahStartSec != null &&
                      seg.surahEndSec != null &&
                      seg.surahEndSec! > seg.surahStartSec!)
                  .map((seg) => TrimRange(
                        startSec: seg.surahStartSec!,
                        endSec: seg.surahEndSec!,
                      ))
                  .toList()
              : const <TrimRange>[];
          _openNewProcess(
            'custom',
            draft: ProcessDraft(
              mode: 'custom',
              title: job.title,
              quality: widget.state.effectiveSettings.quality,
              outputFormat: widget.state.effectiveSettings.outputFormat,
              removeFatiha: widget.state.effectiveSettings.removeFatiha,
              silenceGap: widget.state.effectiveSettings.silenceGap,
              trimRanges: savedRanges,
              customMerged: job.outputFiles.length <= 1,
              sourceTab: srcUrl.isNotEmpty ? srcTab : 0,
              sourceUrl: srcUrl,
            ),
          );
        },
        onOpenAnalysis: () => Navigator.of(ctx).push(
          buildCinematicRoute(
            AnalysisScreen(state: widget.state, selectedJob: job),
          ),
        ),
      ),
    );
  }

  void _openNewProcess(String? presetMode, {ProcessDraft? draft}) {
    Navigator.of(context).push(
      buildCinematicRoute(
        ProcessScreen(
          state: widget.state,
          initialMode: presetMode,
          initialDraft: draft,
          onJobStarted: (job) {
            Navigator.of(context).pushReplacement(
              buildCinematicRoute(
                AnimatedBuilder(
                  animation: widget.state,
                  builder: (pCtx, _) => ProcessingScreen(
                    state: widget.state,
                    onCancel: () => Navigator.of(pCtx).pop(),
                    onRetry: () {
                      Navigator.of(pCtx).pop();
                      _openNewProcess(
                        widget.state.lastProcessDraft?.mode,
                        draft: widget.state.lastProcessDraft,
                      );
                    },
                    onDone: (doneJob) {
                      Navigator.of(pCtx).pushReplacement(
                        buildCinematicRoute(_buildResultsRoute(doneJob)),
                      );
                    },
                  ),
                ),
              ),
            );
          },
        ),
      ),
    );
  }

  void _openMiniPlayerTarget(NaqaaAppState s) {
    final j = s.currentPlayingJob;
    final f = s.currentPlayingFile;
    if (j != null && f != null) {
      Navigator.of(context).push(
        buildCinematicRoute(
          AnimatedBuilder(
            animation: s,
            builder: (pCtx, _) => PlayerScreen(
              state: s,
              job: j,
              file: f,
              onOpenAnalysis: () => Navigator.of(pCtx).push(
                buildCinematicRoute(
                  AnalysisScreen(state: s, selectedJob: j),
                ),
              ),
            ),
          ),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.state;
    final str = AppStrings(s.languageCode == 'en');

    if (s.booting) {
      return const Scaffold(
        backgroundColor: NaqaaColors.deepForest,
        body: Center(child: CircularProgressIndicator(color: NaqaaColors.gold)),
      );
    }

    if (s.isPinLocked) {
      return Scaffold(
        body: CinematicAuroraBackdrop(
          forceDark: true,
          child: SafeArea(
            child: Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 380),
                  child: CinematicGlassCard(
                    forceDark: true,
                    highlighted: true,
                    borderRadius: 24,
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const NaqaaLogoBadge(size: 74),
                        const SizedBox(height: 16),
                        Text(
                          str.en ? 'Naqaa Security Lock' : 'قفل الأمان والخصوصية',
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 19,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          str.en
                              ? 'Enter your PIN to access your recitations.'
                              : 'أدخل رمز الأمان لفتح مكتبة التلاوات.',
                          style: const TextStyle(color: NaqaaColors.textMutedDark, fontSize: 12.5),
                        ),
                        const SizedBox(height: 16),
                        TextField(
                          controller: _pinUnlockCtrl,
                          keyboardType: TextInputType.number,
                          obscureText: true,
                          maxLength: 8,
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 20,
                            letterSpacing: 6,
                            fontWeight: FontWeight.w800,
                          ),
                          decoration: const InputDecoration(
                            hintText: '••••',
                            counterText: '',
                          ),
                          onSubmitted: (_) async {
                            final ok = await s.unlockWithPrivacyPin(_pinUnlockCtrl.text);
                            if (!ok && mounted) {
                              setState(() => _pinErr = 'رمز الأمان غير صحيح.');
                            } else {
                              _pinUnlockCtrl.clear();
                              _pinErr = '';
                            }
                          },
                        ),
                        if (_pinErr.isNotEmpty) ...[
                          const SizedBox(height: 8),
                          Text(_pinErr, style: const TextStyle(color: NaqaaColors.danger, fontSize: 12)),
                        ],
                        const SizedBox(height: 14),
                        SizedBox(
                          width: double.infinity,
                          height: 46,
                          child: FilledButton(
                            onPressed: () async {
                              final ok = await s.unlockWithPrivacyPin(_pinUnlockCtrl.text);
                              if (!ok && mounted) {
                                setState(() => _pinErr = 'رمز الأمان غير صحيح.');
                              } else {
                                _pinUnlockCtrl.clear();
                                _pinErr = '';
                              }
                            },
                            child: Text(str.en ? 'Unlock' : 'فتح التطبيق'),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    }

    if (_inBackground && s.privacyShieldEnabled) {
      return const Scaffold(
        backgroundColor: NaqaaColors.deepForest,
        body: CinematicAuroraBackdrop(
          forceDark: true,
          child: Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                NaqaaLogoBadge(size: 88),
                SizedBox(height: 14),
                Text(
                  'نقاء التلاوة',
                  style: TextStyle(
                    color: NaqaaColors.goldSoft,
                    fontSize: 22,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ],
            ),
          ),
        ),
      );
    }

    if (!s.seenOnboarding) {
      return SplashOnboardingScreen(onComplete: () => s.completeOnboarding());
    }

    if (s.remoteConfig.updateRequired) {
      final dlUrl = s.currentPlatformReleaseUrl;
      final notes = s.remoteConfig.releaseNotes.trim();
      return RemoteGateScreen(
        icon: Icons.system_update_rounded,
        iconColor: NaqaaColors.gold,
        title: 'يتوفر تحديث ضروري للتطبيق (v${s.remoteConfig.latestAppVersion})',
        message: notes.isNotEmpty
            ? notes
            : 'يرجى تحديث التطبيق إلى الإصدار ${s.remoteConfig.latestAppVersion} للمتابعة بأعلى دقة وأمان.',
        buttonLabel: 'تنزيل التحديث الآن',
        onAction: () => s.openExternalUrl(dlUrl),
        onSecondary: () => s.syncRemoteAndSession(),
        secondaryLabel: 'التحقق من الحالة',
      );
    }

    if (s.remoteConfig.maintenanceMode && s.user?.role != 'admin') {
      return RemoteGateScreen(
        icon: Icons.engineering_rounded,
        iconColor: NaqaaColors.warning,
        title: 'نقاء التلاوة في صيانة مجدولة',
        message: s.remoteConfig.maintenanceMsg.isNotEmpty
            ? s.remoteConfig.maintenanceMsg
            : 'نعمل على تحسين الخدمة حالياً، وسنعود خلال لحظات.',
        buttonLabel: 'إعادة المحاولة',
        onAction: () => s.syncRemoteAndSession(),
      );
    }

    if (s.user?.isBanned == true) {
      return RemoteGateScreen(
        icon: Icons.block_rounded,
        iconColor: NaqaaColors.danger,
        title: 'تم إيقاف الوصول لهذا الجهاز',
        message: s.user!.banReason.isNotEmpty
            ? 'السبب: ${s.user!.banReason}'
            : 'يرجى التواصل مع إدارة التطبيق لمراجعة الحالة.',
        buttonLabel: 'تحديث الحالة',
        onAction: () => s.syncRemoteAndSession(),
      );
    }

    final pages = [
      HomeScreen(
        state: s,
        onStartNew: _openNewProcess,
        onViewLibrary: () => setState(() => s.navIndex = 1),
        onOpenJob: (j) => _openJobFlow(j, heroTag: 'home_art_${j.jobId}'),
      ),
      LibraryScreen(
        state: s,
        onPlayJob: (j) {
          if (j.outputFiles.isNotEmpty) {
            final f = j.outputFiles.first;
            s.playJobFile(j, f);
            Navigator.of(context).push(
              buildCinematicRoute(
                AnimatedBuilder(
                  animation: s,
                  builder: (pCtx, _) => PlayerScreen(
                    state: s,
                    job: j,
                    file: f,
                    heroTag: 'library_art_${j.jobId}',
                    onOpenAnalysis: () => Navigator.of(pCtx).push(
                      buildCinematicRoute(
                        AnalysisScreen(state: s, selectedJob: j),
                      ),
                    ),
                  ),
                ),
              ),
            );
          } else {
            _openJobFlow(j, heroTag: 'library_art_${j.jobId}');
          }
        },
        onOpenAnalysis: (j) => Navigator.of(context).push(
          buildCinematicRoute(
            AnalysisScreen(state: s, selectedJob: j),
          ),
        ),
      ),
      HistoryScreen(state: s, onOpenJob: _openJobFlow),
      SettingsScreen(
        state: s,
        onOpenAnalytics: () => Navigator.of(context).push(
          buildCinematicRoute(AnalysisScreen(state: s)),
        ),
      ),
    ];

    return LayoutBuilder(
      builder: (context, constraints) {
        final isWide = constraints.maxWidth >= 840;

        if (isWide) {
          final isExtended = constraints.maxWidth >= 1120;
          final isDark = Theme.of(context).brightness == Brightness.dark;
          // Adaptive Tablet / Web / Windows Desktop NavigationRail shell
          return Scaffold(
            body: CinematicAuroraBackdrop(
              child: Row(
                children: [
                  Container(
                    decoration: BoxDecoration(
                      color: isDark
                          ? NaqaaColors.deepForest.withValues(alpha: 0.96)
                          : const Color(0xFFF3EFE3).withValues(alpha: 0.96),
                      border: Border(
                        left: BorderSide(
                            color: NaqaaColors.gold.withValues(alpha: 0.24)),
                        right: BorderSide(
                            color: NaqaaColors.gold.withValues(alpha: 0.24)),
                      ),
                    ),
                    child: NavigationRail(
                      extended: isExtended,
                      labelType: isExtended
                          ? NavigationRailLabelType.none
                          : NavigationRailLabelType.all,
                      selectedIndex: s.navIndex,
                      onDestinationSelected: (i) => setState(() => s.navIndex = i),
                      backgroundColor: Colors.transparent,
                      indicatorColor:
                          NaqaaColors.emerald.withValues(alpha: isDark ? 0.36 : 0.16),
                      indicatorShape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(14),
                        side: BorderSide(
                          color: NaqaaColors.gold.withValues(alpha: 0.38),
                        ),
                      ),
                      selectedIconTheme: IconThemeData(
                        color: isDark ? NaqaaColors.goldSoft : NaqaaColors.emerald,
                      ),
                      selectedLabelTextStyle: TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: 12.5,
                        color: isDark ? NaqaaColors.goldSoft : NaqaaColors.emerald,
                      ),
                      leading: Padding(
                        padding: EdgeInsets.symmetric(
                          vertical: 16,
                          horizontal: isExtended ? 14 : 6,
                        ),
                        child: isExtended
                            ? Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  const NaqaaLogoBadge(size: 46),
                                  const SizedBox(width: 10),
                                  Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      Text(
                                        str.appName,
                                        style: const TextStyle(
                                          fontSize: 15.5,
                                          fontWeight: FontWeight.w800,
                                        ),
                                      ),
                                      Text(
                                        'Naqaa Studio',
                                        style: TextStyle(
                                          fontSize: 10.5,
                                          fontWeight: FontWeight.w600,
                                          color: isDark
                                              ? NaqaaColors.goldSoft
                                              : NaqaaColors.goldBronze,
                                        ),
                                      ),
                                    ],
                                  ),
                                ],
                              )
                            : const NaqaaLogoBadge(size: 48),
                      ),
                      destinations: [
                        NavigationRailDestination(
                          icon: const Icon(Icons.home_outlined),
                          selectedIcon: const Icon(Icons.home_rounded),
                          label: Text(str.tabHome),
                        ),
                        NavigationRailDestination(
                          icon: const Icon(Icons.library_music_outlined),
                          selectedIcon: const Icon(Icons.library_music_rounded),
                          label: Text(str.tabLibrary),
                        ),
                        NavigationRailDestination(
                          icon: const Icon(Icons.history_rounded),
                          selectedIcon: const Icon(Icons.history_toggle_off_rounded),
                          label: Text(str.tabHistory),
                        ),
                        NavigationRailDestination(
                          icon: const Icon(Icons.settings_outlined),
                          selectedIcon: const Icon(Icons.settings_rounded),
                          label: Text(str.tabSettings),
                        ),
                      ],
                    ),
                  ),
                  Expanded(
                    child: Column(
                      children: [
                        Expanded(
                          child: Center(
                            child: ConstrainedBox(
                              constraints: const BoxConstraints(maxWidth: 880),
                              child: IndexedStack(index: s.navIndex, children: pages),
                            ),
                          ),
                        ),
                        ConstrainedBox(
                          constraints: const BoxConstraints(maxWidth: 880),
                          child: MiniPlayerBar(
                            state: s,
                            onTap: () => _openMiniPlayerTarget(s),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          );
        }

        // Frosted Sanctuary Floating Cinema Glass Dock + Floating MiniPlayer
        final isDark = Theme.of(context).brightness == Brightness.dark;
        return Scaffold(
          body: CinematicAuroraBackdrop(
            cinemaLighting: s.cinemaLighting,
            child: IndexedStack(index: s.navIndex, children: pages),
          ),
          bottomNavigationBar: SafeArea(
            top: false,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                MiniPlayerBar(
                  state: s,
                  onTap: () => _openMiniPlayerTarget(s),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
                  child: Container(
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(24),
                      boxShadow: [
                        BoxShadow(
                          color: Colors.black.withValues(alpha: isDark ? 0.45 : 0.12),
                          blurRadius: 24,
                          offset: const Offset(0, 8),
                        ),
                        BoxShadow(
                          color: NaqaaColors.emeraldBright
                              .withValues(alpha: isDark ? 0.14 : 0.06),
                          blurRadius: 18,
                          spreadRadius: -4,
                        ),
                      ],
                    ),
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(24),
                      child: BackdropFilter(
                        filter: ImageFilter.blur(sigmaX: 22, sigmaY: 22),
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(24),
                            gradient: LinearGradient(
                              begin: Alignment.topCenter,
                              end: Alignment.bottomCenter,
                              colors: isDark
                                  ? [
                                      const Color(0xFF0E3829).withValues(alpha: 0.86),
                                      const Color(0xFF041610).withValues(alpha: 0.94),
                                    ]
                                  : [
                                      Colors.white.withValues(alpha: 0.92),
                                      const Color(0xFFF6F1E5).withValues(alpha: 0.96),
                                    ],
                            ),
                            border: Border.all(
                              color: NaqaaColors.gold
                                  .withValues(alpha: isDark ? 0.36 : 0.30),
                              width: 1.0,
                            ),
                          ),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Container(
                                height: 1.2,
                                margin: const EdgeInsets.symmetric(horizontal: 28),
                                decoration: BoxDecoration(
                                  gradient: LinearGradient(
                                    colors: [
                                      Colors.transparent,
                                      NaqaaColors.goldSoft
                                          .withValues(alpha: isDark ? 0.55 : 0.35),
                                      Colors.transparent,
                                    ],
                                  ),
                                ),
                              ),
                              NavigationBar(
                                height: 64,
                                backgroundColor: Colors.transparent,
                                elevation: 0,
                                indicatorColor: NaqaaColors.emerald
                                    .withValues(alpha: isDark ? 0.42 : 0.16),
                                selectedIndex: s.navIndex,
                                onDestinationSelected: (i) =>
                                    setState(() => s.navIndex = i),
                                destinations: [
                                  NavigationDestination(
                                    icon: const Icon(Icons.home_outlined),
                                    selectedIcon: Icon(Icons.home_rounded,
                                        color: isDark
                                            ? NaqaaColors.goldSoft
                                            : NaqaaColors.emerald),
                                    label: str.tabHome,
                                  ),
                                  NavigationDestination(
                                    icon: const Icon(Icons.library_music_outlined),
                                    selectedIcon: Icon(Icons.library_music_rounded,
                                        color: isDark
                                            ? NaqaaColors.goldSoft
                                            : NaqaaColors.emerald),
                                    label: str.tabLibrary,
                                  ),
                                  NavigationDestination(
                                    icon: const Icon(Icons.history_rounded),
                                    selectedIcon: Icon(
                                        Icons.history_toggle_off_rounded,
                                        color: isDark
                                            ? NaqaaColors.goldSoft
                                            : NaqaaColors.emerald),
                                    label: str.tabHistory,
                                  ),
                                  NavigationDestination(
                                    icon: const Icon(Icons.settings_outlined),
                                    selectedIcon: Icon(Icons.settings_rounded,
                                        color: isDark
                                            ? NaqaaColors.goldSoft
                                            : NaqaaColors.emerald),
                                    label: str.tabSettings,
                                  ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
