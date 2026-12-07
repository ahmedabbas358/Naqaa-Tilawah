import 'package:flutter/material.dart';
import 'core/app_state.dart';
import 'core/l10n.dart';
import 'core/models.dart';
import 'core/theme.dart';
import 'screens/analysis_screen.dart';
import 'screens/auth_screen.dart';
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

class _RootRouterState extends State<_RootRouter> {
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
        onOpenAnalysis: () => Navigator.of(ctx).push(
          buildCinematicRoute(
            AnalysisScreen(state: widget.state, selectedJob: job),
          ),
        ),
      ),
    );
  }

  void _openNewProcess(String? presetMode) {
    Navigator.of(context).push(
      buildCinematicRoute(
        ProcessScreen(
          state: widget.state,
          initialMode: presetMode,
          onJobStarted: (job) {
            Navigator.of(context).pushReplacement(
              buildCinematicRoute(
                AnimatedBuilder(
                  animation: widget.state,
                  builder: (pCtx, _) => ProcessingScreen(
                    state: widget.state,
                    onCancel: () => Navigator.of(pCtx).pop(),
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
        title: 'تم إيقاف الحساب',
        message: s.user!.banReason.isNotEmpty
            ? 'السبب: ${s.user!.banReason}'
            : 'يرجى التواصل مع إدارة التطبيق لمراجعة الحساب.',
        buttonLabel: 'تسجيل الخروج',
        onAction: () => s.logout(),
        onSecondary: () => s.syncRemoteAndSession(),
        secondaryLabel: 'تحديث الحالة',
      );
    }

    if (s.user == null) {
      return AuthScreen(state: s);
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
          // Adaptive Tablet / Web / Windows Desktop NavigationRail shell
          return Scaffold(
            body: CinematicAuroraBackdrop(
              child: Row(
                children: [
                  Container(
                    decoration: BoxDecoration(
                      color: Theme.of(context).colorScheme.surface.withValues(alpha: 0.92),
                      border: Border(
                        left: BorderSide(
                            color: NaqaaColors.gold.withValues(alpha: 0.22)),
                        right: BorderSide(
                            color: NaqaaColors.gold.withValues(alpha: 0.22)),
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
                      leading: const Padding(
                        padding: EdgeInsets.symmetric(vertical: 16),
                        child: NaqaaLogoBadge(size: 52),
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

        // Standard Mobile NavigationBar + Floating MiniPlayer
        return Scaffold(
          body: CinematicAuroraBackdrop(
            child: IndexedStack(index: s.navIndex, children: pages),
          ),
          bottomNavigationBar: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              MiniPlayerBar(
                state: s,
                onTap: () => _openMiniPlayerTarget(s),
              ),
              NavigationBar(
                selectedIndex: s.navIndex,
                onDestinationSelected: (i) => setState(() => s.navIndex = i),
                destinations: [
                  NavigationDestination(
                    icon: const Icon(Icons.home_outlined),
                    selectedIcon: const Icon(Icons.home_rounded),
                    label: str.tabHome,
                  ),
                  NavigationDestination(
                    icon: const Icon(Icons.library_music_outlined),
                    selectedIcon: const Icon(Icons.library_music_rounded),
                    label: str.tabLibrary,
                  ),
                  NavigationDestination(
                    icon: const Icon(Icons.history_rounded),
                    selectedIcon: const Icon(Icons.history_toggle_off_rounded),
                    label: str.tabHistory,
                  ),
                  NavigationDestination(
                    icon: const Icon(Icons.settings_outlined),
                    selectedIcon: const Icon(Icons.settings_rounded),
                    label: str.tabSettings,
                  ),
                ],
              ),
            ],
          ),
        );
      },
    );
  }
}
