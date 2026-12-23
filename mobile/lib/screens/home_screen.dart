import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/l10n.dart';
import '../core/models.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/in_app_updater_sheet.dart';
import '../widgets/islamic_patterns.dart';
import '../widgets/pro_paywall_sheet.dart';

class HomeScreen extends StatelessWidget {
  final NaqaaAppState state;
  final ValueChanged<String?> onStartNew;
  final VoidCallback onViewLibrary;
  final ValueChanged<JobRecord> onOpenJob;

  const HomeScreen({
    super.key,
    required this.state,
    required this.onStartNew,
    required this.onViewLibrary,
    required this.onOpenJob,
  });

  void _showAnnouncementsSheet(BuildContext context) {
    showModalBottomSheet(
      context: context,
      builder: (_) => Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'إشعارات وتحديثات الإدارة',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 12),
            if (state.announcements.isEmpty)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: 16),
                child: Text('لا توجد إشعارات جديدة حالياً.'),
              )
            else
              ...state.announcements.map((a) => Card(
                    margin: const EdgeInsets.only(bottom: 10),
                    child: ListTile(
                      leading: Icon(
                        a.level == 'warning' ? Icons.warning_amber : Icons.campaign,
                        color: NaqaaColors.gold,
                      ),
                      title: Text(a.title, style: const TextStyle(fontWeight: FontWeight.w700)),
                      subtitle: Text(a.body),
                    ),
                  )),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final user = state.user;
    final recent = state.jobs.take(4).toList();
    final anns = state.announcements;
    final s = AppStrings(state.languageCode == 'en');

    return RefreshIndicator(
      onRefresh: () => state.syncRemoteAndSession(),
      child: ListView(
        padding: const EdgeInsets.only(bottom: 110),
        children: [
          // Curved Deep Emerald Mosque Canopy + Overlapping Hero Card (matching Mockup #2)
          Stack(
            clipBehavior: Clip.none,
            children: [
              ClipPath(
                clipper: _CurvedBottomClipper(),
                child: Container(
                  width: double.infinity,
                  padding: EdgeInsets.fromLTRB(
                    20,
                    MediaQuery.of(context).padding.top + 14,
                    20,
                    92,
                  ),
                  decoration: const BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topRight,
                      end: Alignment.bottomLeft,
                      colors: [Color(0xFF157652), Color(0xFF0A3928), Color(0xFF062016)],
                    ),
                  ),
                  child: Stack(
                    children: [
                      Positioned(
                        left: 0,
                        right: 0,
                        bottom: -60,
                        child: MosqueSkylineWatermark(
                          height: 110,
                          color: Colors.white.withValues(alpha: 0.08),
                        ),
                      ),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          StaggeredReveal(
                            index: 0,
                            child: Row(
                              children: [
                                Container(
                                  width: 46,
                                  height: 46,
                                  decoration: BoxDecoration(
                                    shape: BoxShape.circle,
                                    color: Colors.white.withValues(alpha: 0.14),
                                    border: Border.all(
                                        color: NaqaaColors.gold.withValues(alpha: 0.65),
                                        width: 1.4),
                                  ),
                                  child: Center(
                                    child: Text(
                                      (user?.displayName.isNotEmpty == true
                                          ? user!.displayName[0]
                                          : 'ن'),
                                      style: const TextStyle(
                                        fontWeight: FontWeight.w800,
                                        color: Colors.white,
                                        fontSize: 18,
                                      ),
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 12),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        s.en
                                            ? 'Welcome, ${user?.displayName ?? 'Reader'} 👋'
                                            : 'مرحباً بك، ${user?.displayName ?? 'قارئ'} 👋',
                                        style: const TextStyle(
                                          fontSize: 18,
                                          fontWeight: FontWeight.w800,
                                          color: Colors.white,
                                        ),
                                      ),
                                        Row(
                                          children: [
                                            if (user?.isPro == true)
                                              const Padding(
                                                padding: EdgeInsets.only(left: 5),
                                                child: Icon(Icons.workspace_premium,
                                                    color: NaqaaColors.goldSoft, size: 15),
                                              ),
                                            Expanded(
                                              child: Text(
                                                user?.isPro == true
                                                    ? (user?.vipDaysRemaining != null
                                                        ? 'عضوية نقاء برو VIP · متبقي ${user!.vipDaysRemaining} يوم'
                                                        : (s.en
                                                            ? 'VIP Membership · Priority Studio Engine'
                                                            : 'عضوية نقاء برو VIP · أولوية فائقة للمعالجة'))
                                                    : s.tagline,
                                                maxLines: 1,
                                                overflow: TextOverflow.ellipsis,
                                                style: const TextStyle(
                                                  fontSize: 12,
                                                  color: NaqaaColors.textMutedDark,
                                                ),
                                              ),
                                            ),
                                          ],
                                        ),
                                    ],
                                  ),
                                ),
                                if (state.hasPrivacyPin)
                                  IconButton(
                                    tooltip: 'قفل التطبيق فوراً',
                                    onPressed: () => state.lockAppPrivacy(),
                                    icon: const Icon(
                                      Icons.lock_outline_rounded,
                                      color: NaqaaColors.goldSoft,
                                      size: 22,
                                    ),
                                  ),
                                IconButton(
                                  onPressed: () => _showAnnouncementsSheet(context),
                                  icon: Badge(
                                    isLabelVisible: anns.isNotEmpty,
                                    label: Text('${anns.length}'),
                                    child: const Icon(
                                      Icons.notifications_none_rounded,
                                      size: 28,
                                      color: Colors.white,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),

              // Floating Hero Action Card bridging canopy curve and canvas
              Padding(
                padding: EdgeInsets.fromLTRB(
                  18,
                  MediaQuery.of(context).padding.top + 86,
                  18,
                  0,
                ),
                child: StaggeredReveal(
                  index: 1,
                  child: CinematicTapScale(
                    onTap: () => onStartNew(null),
                    child: Card(
                      elevation: 8,
                      shadowColor: Colors.black.withValues(alpha: 0.28),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(24),
                        side: BorderSide(
                            color: NaqaaColors.gold.withValues(alpha: 0.42), width: 1.2),
                      ),
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Column(
                          children: [
                            Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                GestureDetector(
                                  onTap: state.remoteConfig.monetizationEnabled && user?.isPro != true
                                      ? () => showProPaywallSheet(context, state)
                                      : null,
                                  child: Container(
                                    padding: const EdgeInsets.symmetric(
                                        horizontal: 10, vertical: 4),
                                    decoration: BoxDecoration(
                                      borderRadius: BorderRadius.circular(20),
                                      color: user?.isPro == true
                                          ? NaqaaColors.gold.withValues(alpha: 0.16)
                                          : NaqaaColors.emerald.withValues(alpha: 0.14),
                                    ),
                                    child: Text(
                                      (state.remoteConfig.monetizationEnabled && user?.isPro == true)
                                          ? 'نقاء برو VIP ★ بلا حدود'
                                          : (state.dailyLimit != null
                                              ? 'المتبقي اليوم: ${(state.dailyLimit! - state.usedToday).clamp(0, 999)} / ${state.dailyLimit}${state.remoteConfig.monetizationEnabled ? ' · ترقية ↗' : ''}'
                                              : (s.en ? 'Open Free Studio' : 'مفتوح ومتاح للجميع')),
                                      style: TextStyle(
                                        color: (state.remoteConfig.monetizationEnabled && user?.isPro == true)
                                            ? NaqaaColors.goldAdaptive(context)
                                            : NaqaaColors.emeraldAdaptive(context),
                                        fontSize: 11,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                  ),
                                ),
                                const Icon(Icons.auto_awesome, color: NaqaaColors.gold),
                              ],
                            ),
                            const SizedBox(height: 12),
                            Text(
                              s.startNewTitle,
                              style: const TextStyle(
                                fontSize: 21,
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              s.startNewSub,
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                fontSize: 12.5,
                                color: Theme.of(context)
                                    .colorScheme
                                    .onSurface
                                    .withValues(alpha: 0.68),
                              ),
                            ),
                            const SizedBox(height: 14),
                            Container(
                              width: double.infinity,
                              height: 50,
                              decoration: BoxDecoration(
                                borderRadius: BorderRadius.circular(15),
                                gradient: NaqaaColors.actionGradient,
                                border: Border.all(
                                  color: NaqaaColors.goldSoft.withValues(alpha: 0.45),
                                ),
                                boxShadow: [
                                  BoxShadow(
                                    color: NaqaaColors.emeraldBright
                                        .withValues(alpha: 0.38),
                                    blurRadius: 16,
                                    offset: const Offset(0, 5),
                                  ),
                                ],
                              ),
                              child: Row(
                                mainAxisAlignment: MainAxisAlignment.center,
                                children: [
                                  const Icon(Icons.add_circle_outline,
                                      color: Colors.white),
                                  const SizedBox(width: 8),
                                  Text(
                                    s.startNowBtn,
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w800,
                                      fontSize: 15,
                                      color: Colors.white,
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
            ],
          ),

          Padding(
            padding: const EdgeInsets.fromLTRB(18, 14, 18, 0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (state.hasOptionalUpdate) ...[
                  StaggeredReveal(
                    index: 2,
                    child: Card(
                      color: NaqaaColors.emerald.withValues(alpha: 0.16),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(18),
                        side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.55)),
                      ),
                      child: ListTile(
                        leading: const Icon(Icons.system_update_alt_rounded,
                            color: NaqaaColors.gold),
                        title: Text(
                          s.en
                              ? 'New Release v${state.remoteConfig.latestAppVersion} Available'
                              : 'يتوفر إصدار أحدث v${state.remoteConfig.latestAppVersion}',
                          style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w800),
                        ),
                        subtitle: Text(
                          state.remoteConfig.releaseNotes.isNotEmpty
                              ? state.remoteConfig.releaseNotes
                              : (s.en
                                  ? 'Tap to download the latest build from GitHub Releases.'
                                  : 'اضغط لتنزيل أحدث نسخة من GitHub Releases'),
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(fontSize: 11.5),
                        ),
                        trailing: FilledButton(
                          style: FilledButton.styleFrom(
                            backgroundColor: NaqaaColors.emeraldBright,
                            padding: const EdgeInsets.symmetric(horizontal: 12),
                          ),
                          onPressed: () => showInAppUpdaterSheet(context, state),
                          child: Text(s.en ? 'Update' : 'تحديث',
                              style: const TextStyle(color: Colors.white, fontSize: 12)),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 10),
                ],
                if (anns.isNotEmpty) ...[
                  StaggeredReveal(
                    index: 2,
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(18),
                        color: NaqaaColors.gold.withValues(alpha: 0.14),
                        border:
                            Border.all(color: NaqaaColors.gold.withValues(alpha: 0.45)),
                      ),
                      child: Row(
                        children: [
                          const Icon(Icons.campaign_rounded, color: NaqaaColors.gold),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Text(
                              '${anns.first.title}: ${anns.first.body}',
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                  fontSize: 12.5, fontWeight: FontWeight.w600),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                ],

                  const SizedBox(height: 12),

                if (state.resumableJob != null && state.currentPlayingJob == null) ...[
                  StaggeredReveal(
                    index: 3,
                    child: Card(
                      color: NaqaaColors.emerald.withValues(alpha: 0.14),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(18),
                        side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.45)),
                      ),
                      child: ListTile(
                        leading: const CircleAvatar(
                          backgroundColor: NaqaaColors.emerald,
                          child: Icon(Icons.play_arrow_rounded, color: NaqaaColors.goldSoft),
                        ),
                        title: Text(
                          s.continueListening,
                          style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800),
                        ),
                        subtitle: Text(
                          state.resumableJob!.title,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: NaqaaColors.goldAdaptive(context),
                          ),
                        ),
                        trailing: FilledButton(
                          style: FilledButton.styleFrom(
                            backgroundColor: NaqaaColors.gold,
                            foregroundColor: Colors.black,
                            padding: const EdgeInsets.symmetric(horizontal: 12),
                          ),
                          onPressed: () => state.resumeLastPlayback(),
                          child: Text(s.en ? 'Resume' : 'متابعة',
                              style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w800)),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                ],

                StaggeredReveal(
                  index: 3,
                  child: Row(
                    children: [
                      _QuickPresetPill(
                        label: s.modeName('merged'),
                        icon: Icons.merge_type_rounded,
                        onTap: () => onStartNew('merged'),
                      ),
                      const SizedBox(width: 8),
                      _QuickPresetPill(
                        label: s.modeName('rakahs'),
                        icon: Icons.layers_outlined,
                        onTap: () => onStartNew('rakahs'),
                      ),
                      const SizedBox(width: 8),
                      _QuickPresetPill(
                        label: s.modeName('clean'),
                        icon: Icons.cleaning_services_outlined,
                        onTap: () => onStartNew('clean'),
                      ),
                    ],
                  ),
                ),

                const SizedBox(height: 12),

                // Cinematic Daily Listening Goal & Glass Status Ribbon
                StaggeredReveal(
                  index: 4,
                  child: CinematicGlassCard(
                    highlighted: state.dailyGoalProgress >= 1.0,
                    borderRadius: 18,
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            Row(
                              children: [
                                Icon(
                                  state.dailyGoalProgress >= 1.0
                                      ? Icons.verified_rounded
                                      : Icons.brightness_auto_rounded,
                                  color: NaqaaColors.goldAdaptive(context),
                                  size: 17,
                                ),
                                const SizedBox(width: 7),
                                Text(
                                  s.en ? 'Daily Listening Goal' : 'وِرد الاستماع اليومي',
                                  style: const TextStyle(
                                      fontSize: 12.5, fontWeight: FontWeight.w800),
                                ),
                              ],
                            ),
                            PopupMenuButton<int>(
                              tooltip: 'تعديل هدف الاستماع اليومي',
                              initialValue: state.dailyGoalMin,
                              onSelected: (m) => state.setDailyGoalMin(m),
                              itemBuilder: (_) => const [
                                PopupMenuItem(value: 10, child: Text('10 دقائق يومياً')),
                                PopupMenuItem(value: 20, child: Text('20 دقيقة يومياً')),
                                PopupMenuItem(value: 30, child: Text('30 دقيقة يومياً')),
                                PopupMenuItem(value: 60, child: Text('60 دقيقة يومياً')),
                              ],
                              child: Container(
                                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(999),
                                  color: NaqaaColors.emerald.withValues(alpha: 0.14),
                                  border: Border.all(
                                      color: NaqaaColors.gold.withValues(alpha: 0.38)),
                                ),
                                child: Text(
                                  '${(state.listeningSecToday / 60).floor()} / ${state.dailyGoalMin} د ▾',
                                  style: TextStyle(
                                    color: NaqaaColors.goldAdaptive(context),
                                    fontSize: 11,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 8),
                        LuminousLightStrip(progress: state.dailyGoalProgress, height: 5),
                      ],
                    ),
                  ),
                ),

                const SizedBox(height: 12),

                StaggeredReveal(
                  index: 5,
                  child: Row(
                    children: [
                      _StatChip(
                        label: s.en ? 'Rakahs' : 'الركعات المعزولة',
                        value: '${state.analytics.totalRakahs}',
                        icon: Icons.auto_awesome,
                      ),
                      const SizedBox(width: 8),
                      _StatChip(
                        label: s.en ? 'Avg Purity' : 'متوسط النقاء',
                        value: '${state.analytics.avgPurity}%',
                        icon: Icons.verified_outlined,
                      ),
                      const SizedBox(width: 8),
                      _StatChip(
                        label: s.en ? 'Trimmed' : 'مختصر',
                        value: '${state.analytics.removedNonRecitationMin}د',
                        icon: Icons.timer_outlined,
                      ),
                      const SizedBox(width: 8),
                      _StatChip(
                        label: s.listeningToday,
                        value: '${(state.listeningSecToday / 60).floor()}د',
                        icon: Icons.headphones_rounded,
                      ),
                    ],
                  ),
                ),

                if (state.surahIndex.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text(
                        s.surahBrowse,
                        style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w800),
                      ),
                      Text(
                        '${state.surahIndex.length}',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w800,
                          color: NaqaaColors.goldAdaptive(context),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: state.surahIndex.entries.take(10).map((entry) {
                        return Padding(
                          padding: const EdgeInsets.only(left: 8),
                          child: ActionChip(
                            avatar: Icon(Icons.menu_book_rounded,
                                size: 15, color: NaqaaColors.goldAdaptive(context)),
                            label: Text(
                              '${entry.key} (${entry.value.length})',
                              style: const TextStyle(
                                fontFamily: 'Amiri',
                                fontSize: 13.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            backgroundColor: NaqaaColors.emerald.withValues(alpha: 0.14),
                            side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.35)),
                            onPressed: () => state.openLibraryWithQuery(entry.key),
                          ),
                        );
                      }).toList(),
                    ),
                  ),
                ],

                const SizedBox(height: 18),

                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(
                      s.recentFiles,
                      style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800),
                    ),
                    TextButton(
                      onPressed: onViewLibrary,
                      child: Text(s.viewAll),
                    ),
                  ],
                ),

                if (recent.isEmpty)
                  StaggeredReveal(
                    index: 5,
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.all(22),
                        child: Column(
                          children: [
                            const MosqueTrackArt(size: 56),
                            const SizedBox(height: 10),
                            Text(
                              s.en ? 'No recitations yet' : 'لا توجد معالجات بعد',
                              style: const TextStyle(fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              s.en
                                  ? 'Tap Start Processing Now to clean your first prayer recording.'
                                  : 'اضغط على "ابدأ المعالجة الآن" لتجربة أول تسجيل.',
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                fontSize: 12,
                                color: Theme.of(context)
                                    .colorScheme
                                    .onSurface
                                    .withValues(alpha: 0.65),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  )
                else
                  ...recent.asMap().entries.map((entry) {
                    final i = entry.key;
                    final j = entry.value;
                    return StaggeredReveal(
                      index: 5 + i,
                      child: Card(
                        margin: const EdgeInsets.only(bottom: 10),
                        child: ListTile(
                          contentPadding:
                              const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
                          leading: Hero(
                            tag: 'home_art_${j.jobId}',
                            child: MosqueTrackArt(
                              size: 48,
                              seed: i,
                              overlayIcon: j.status == 'completed'
                                  ? Icons.play_arrow_rounded
                                  : Icons.hourglass_bottom_rounded,
                            ),
                          ),
                          title: Text(j.title,
                              style: const TextStyle(fontWeight: FontWeight.w700)),
                          subtitle: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(
                                '${j.status == 'completed' ? '${j.rakahsDetected} ركعات · نقاء ${j.purityScore}%' : j.stageMsg}${state.cachedJobIds.contains(j.jobId) ? ' · أوفلاين ✓' : ''}',
                                style: const TextStyle(fontSize: 12),
                              ),
                              if (j.status == 'completed' && j.surahs.isNotEmpty)
                                Text(
                                  j.surahs.take(2).join(' · '),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    fontFamily: 'Amiri',
                                    fontSize: 12.5,
                                    color: NaqaaColors.goldAdaptive(context),
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                            ],
                          ),
                          trailing: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              if (j.purityScore > 0)
                                Container(
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 9, vertical: 4),
                                  decoration: BoxDecoration(
                                    borderRadius: BorderRadius.circular(10),
                                    color:
                                        NaqaaColors.emeraldBright.withValues(alpha: 0.14),
                                    border: Border.all(
                                      color: NaqaaColors.gold.withValues(alpha: 0.28),
                                    ),
                                  ),
                                  child: Text(
                                    '${j.purityScore}%',
                                    style: TextStyle(
                                      color: NaqaaColors.emeraldAdaptive(context),
                                      fontWeight: FontWeight.w800,
                                      fontSize: 12,
                                    ),
                                  ),
                                ),
                              if (j.status == 'completed') ...[
                                const SizedBox(width: 6),
                                Icon(
                                  Icons.chevron_left_rounded,
                                  color: NaqaaColors.goldAdaptive(context),
                                  size: 20,
                                ),
                              ],
                            ],
                          ),
                          onTap: () => onOpenJob(j),
                        ),
                      ),
                    );
                  }),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _CurvedBottomClipper extends CustomClipper<Path> {
  @override
  Path getClip(Size size) {
    final p = Path()
      ..lineTo(0, size.height - 28)
      ..quadraticBezierTo(
        size.width * 0.5,
        size.height + 16,
        size.width,
        size.height - 28,
      )
      ..lineTo(size.width, 0)
      ..close();
    return p;
  }

  @override
  bool shouldReclip(covariant CustomClipper<Path> oldClipper) => false;
}

class _QuickPresetPill extends StatelessWidget {
  final String label;
  final IconData icon;
  final VoidCallback onTap;

  const _QuickPresetPill({
    required this.label,
    required this.icon,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: CinematicTapScale(
        onTap: onTap,
        child: Card(
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 6),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(icon, size: 15, color: NaqaaColors.emeraldBright),
                const SizedBox(width: 5),
                Flexible(
                  child: Text(
                    label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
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

class _StatChip extends StatelessWidget {
  final String label;
  final String value;
  final IconData icon;

  const _StatChip({
    required this.label,
    required this.value,
    required this.icon,
  });

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: Card(
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 8),
          child: Column(
            children: [
              Icon(icon, size: 18, color: NaqaaColors.gold),
              const SizedBox(height: 6),
              Text(value, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
              Text(
                label,
                textAlign: TextAlign.center,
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
      ),
    );
  }
}
