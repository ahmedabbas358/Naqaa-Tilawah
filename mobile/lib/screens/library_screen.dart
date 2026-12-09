import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/islamic_patterns.dart';
import '../widgets/pro_paywall_sheet.dart';

class LibraryScreen extends StatefulWidget {
  final NaqaaAppState state;
  final ValueChanged<JobRecord> onPlayJob;
  final ValueChanged<JobRecord> onOpenAnalysis;

  const LibraryScreen({
    super.key,
    required this.state,
    required this.onPlayJob,
    required this.onOpenAnalysis,
  });

  @override
  State<LibraryScreen> createState() => _LibraryScreenState();
}

class _LibraryScreenState extends State<LibraryScreen> {
  String _filter = 'all';
  String _sortBy = 'newest';
  String _query = '';

  @override
  Widget build(BuildContext context) {
    final completed = widget.state.jobs.where((j) => j.status == 'completed').toList();
    final filtered = completed.where((j) {
      if (_filter == 'fav' && !widget.state.favoriteJobIds.contains(j.jobId)) {
        return false;
      }
      if (_filter == 'offline' && !widget.state.cachedJobIds.contains(j.jobId)) {
        return false;
      }
      if (_filter == 'merged' && j.mode != 'merged') return false;
      if (_filter == 'separate' && j.mode != 'separate') return false;
      if (_filter == 'rakahs' && j.mode != 'rakahs') return false;
      if (_query.isNotEmpty) {
        final q = _query.toLowerCase();
        final matchTitle = j.title.toLowerCase().contains(q);
        final matchSurah = j.surahs.any((s) => s.toLowerCase().contains(q));
        if (!matchTitle && !matchSurah) return false;
      }
      return true;
    }).toList()
      ..sort((a, b) {
        switch (_sortBy) {
          case 'purity':
            return b.purityScore.compareTo(a.purityScore);
          case 'rakahs':
            return b.rakahsDetected.compareTo(a.rakahsDetected);
          default:
            return b.createdAt.compareTo(a.createdAt);
        }
      });

    return SafeArea(
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(18, 14, 18, 8),
            child: StaggeredReveal(
              index: 0,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      const Text('مكتبتي',
                          style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          PopupMenuButton<String>(
                            initialValue: _sortBy,
                            onSelected: (v) => setState(() => _sortBy = v),
                            itemBuilder: (_) => const [
                              PopupMenuItem(value: 'newest', child: Text('الأحدث أولاً')),
                              PopupMenuItem(value: 'purity', child: Text('الأعلى نقاءً')),
                              PopupMenuItem(value: 'rakahs', child: Text('الأكثر ركعات')),
                            ],
                            child: Container(
                              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                              decoration: BoxDecoration(
                                borderRadius: BorderRadius.circular(999),
                                color: NaqaaColors.emerald.withValues(alpha: 0.14),
                                border: Border.all(
                                  color: NaqaaColors.emeraldBright.withValues(alpha: 0.35),
                                ),
                              ),
                              child: const Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Icon(Icons.sort_rounded,
                                      size: 14, color: NaqaaColors.emeraldMint),
                                  SizedBox(width: 4),
                                  Text(
                                    'ترتيب',
                                    style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
                                  ),
                                ],
                              ),
                            ),
                          ),
                          const SizedBox(width: 6),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                            decoration: BoxDecoration(
                              borderRadius: BorderRadius.circular(999),
                              color: NaqaaColors.emerald.withValues(alpha: 0.16),
                              border: Border.all(
                                color: NaqaaColors.gold.withValues(alpha: 0.35),
                              ),
                            ),
                            child: Text(
                              '${completed.length} تلاوة منقاة',
                              style: const TextStyle(
                                fontSize: 11.5,
                                fontWeight: FontWeight.w700,
                                color: NaqaaColors.goldSoft,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    onChanged: (v) => setState(() => _query = v),
                    decoration: const InputDecoration(
                      hintText: 'ابحث باسم التلاوة أو السورة...',
                      prefixIcon: Icon(Icons.search),
                    ),
                  ),
                  const SizedBox(height: 10),
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: [
                        _filterChip('all', 'الكل'),
                        _filterChip('fav', 'المفضلة'),
                        _filterChip('offline', 'بدون نت'),
                        _filterChip('merged', 'مدمجة'),
                        _filterChip('separate', 'منفصلة'),
                        _filterChip('rakahs', 'ركعات كاملة'),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          Expanded(
            child: filtered.isEmpty
                ? const Center(child: Text('لا توجد ملفات مطابقة في المكتبة بعد.'))
                : ListView.builder(
                    padding: const EdgeInsets.fromLTRB(18, 6, 18, 110),
                    itemCount: filtered.length,
                    itemBuilder: (_, idx) {
                      final j = filtered[idx];
                      final isFav = widget.state.favoriteJobIds.contains(j.jobId);
                      final isCached = widget.state.cachedJobIds.contains(j.jobId);
                      final dlProg = widget.state.cacheDownloadProgress[j.jobId];
                      return StaggeredReveal(
                        index: idx.clamp(0, 6),
                        child: Card(
                          margin: const EdgeInsets.only(bottom: 10),
                          child: ListTile(
                            leading: Hero(
                              tag: 'library_art_${j.jobId}',
                              child: MosqueTrackArt(
                                size: 46,
                                seed: idx,
                                overlayIcon: Icons.music_note_rounded,
                              ),
                            ),
                            title: Row(
                              children: [
                                Expanded(
                                  child: Text(
                                    j.title,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(fontWeight: FontWeight.w700),
                                  ),
                                ),
                                if (isCached)
                                  Container(
                                    margin: const EdgeInsets.only(right: 6),
                                    padding: const EdgeInsets.symmetric(
                                        horizontal: 6, vertical: 2),
                                    decoration: BoxDecoration(
                                      borderRadius: BorderRadius.circular(6),
                                      color: NaqaaColors.emeraldBright.withValues(alpha: 0.18),
                                    ),
                                    child: const Text(
                                      'أوفلاين',
                                      style: TextStyle(
                                        fontSize: 9.5,
                                        fontWeight: FontWeight.w800,
                                        color: NaqaaColors.emeraldMint,
                                      ),
                                    ),
                                  ),
                              ],
                            ),
                            subtitle: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(
                                  '${j.rakahsDetected} ركعة · نقاء ${j.purityScore}% · ${j.outputFiles.length} ملف',
                                  style: const TextStyle(fontSize: 12),
                                ),
                                if (j.surahs.isNotEmpty)
                                  Text(
                                    j.surahs.take(3).join(' · '),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(
                                      fontFamily: 'Amiri',
                                      fontSize: 12.5,
                                      color: NaqaaColors.goldSoft,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                              ],
                            ),
                            trailing: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                IconButton(
                                  tooltip: 'تشغيل',
                                  icon: const Icon(Icons.play_circle_filled_rounded,
                                      color: NaqaaColors.emeraldBright),
                                  onPressed: () => widget.onPlayJob(j),
                                ),
                                IconButton(
                                  tooltip: isCached ? 'محفوظ بدون نت' : 'حفظ أوفلاين',
                                  icon: dlProg != null
                                      ? SizedBox(
                                          width: 18,
                                          height: 18,
                                          child: CircularProgressIndicator(
                                            value: dlProg,
                                            strokeWidth: 2,
                                          ),
                                        )
                                      : Icon(
                                          isCached
                                              ? Icons.offline_pin_rounded
                                              : Icons.download_for_offline_outlined,
                                          size: 20,
                                          color: isCached ? NaqaaColors.emeraldMint : null,
                                        ),
                                  onPressed: dlProg != null
                                      ? null
                                      : () async {
                                          if (isCached) {
                                            await widget.state.removeJobOffline(j.jobId);
                                          } else {
                                            try {
                                              await widget.state.saveJobOffline(j);
                                            } on OfflineQuotaExceededException {
                                              if (context.mounted) {
                                                showProPaywallSheet(context, widget.state);
                                              }
                                            }
                                          }
                                        },
                                ),
                                IconButton(
                                  icon: Icon(
                                    isFav ? Icons.favorite : Icons.favorite_border,
                                    color: isFav ? NaqaaColors.gold : null,
                                  ),
                                  onPressed: () => widget.state.toggleFavorite(j.jobId),
                                ),
                                IconButton(
                                  icon: const Icon(Icons.analytics_outlined),
                                  onPressed: () => widget.onOpenAnalysis(j),
                                ),
                              ],
                            ),
                            onTap: () => widget.onPlayJob(j),
                          ),
                        ),
                      );
                    },
                  ),
          ),
        ],
      ),
    );
  }

  Widget _filterChip(String id, String label) {
    final active = _filter == id;
    return Padding(
      padding: const EdgeInsets.only(left: 8),
      child: ChoiceChip(
        label: Text(label),
        selected: active,
        onSelected: (_) => setState(() => _filter = id),
      ),
    );
  }
}
