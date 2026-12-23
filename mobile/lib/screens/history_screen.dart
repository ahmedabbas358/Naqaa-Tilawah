import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';

class HistoryScreen extends StatefulWidget {
  final NaqaaAppState state;
  final ValueChanged<JobRecord> onOpenJob;

  const HistoryScreen({
    super.key,
    required this.state,
    required this.onOpenJob,
  });

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  String _status = 'all';

  String _sourceLabel(String src) {
    switch (src) {
      case 'youtube_local':
        return 'يوتيوب محلي';
      case 'url':
      case 'url_local':
        return 'رابط مباشر';
      default:
        return 'ملف صوتي';
    }
  }

  String _modeLabel(String m) {
    switch (m) {
      case 'merged':
        return 'مدمجة';
      case 'separate':
        return 'منفصلة';
      case 'rakahs':
        return 'ركعات كاملة';
      case 'clean':
        return 'تنقية';
      default:
        return m;
    }
  }

  (Color bg, Color fg, String label) _badge(String st) {
    switch (st) {
      case 'completed':
        return (NaqaaColors.emeraldBright.withValues(alpha: 0.16), NaqaaColors.emeraldBright, 'ناجحة');
      case 'processing':
      case 'queued':
        return (NaqaaColors.warning.withValues(alpha: 0.18), NaqaaColors.warning, 'قيد المعالجة');
      case 'failed':
        return (NaqaaColors.danger.withValues(alpha: 0.18), NaqaaColors.danger, 'تعذرت');
      default:
        return (Colors.grey.withValues(alpha: 0.18), Colors.grey, 'ملغاة');
    }
  }

  @override
  Widget build(BuildContext context) {
    final items = widget.state.jobs.where((j) {
      if (_status == 'all') return true;
      return j.status == _status;
    }).toList();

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
                      const Text('السجل',
                          style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(999),
                          color: NaqaaColors.emerald.withValues(alpha: 0.16),
                          border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.35)),
                        ),
                        child: Text(
                          '${items.length} عملية',
                          style: TextStyle(
                            fontSize: 11.5,
                            fontWeight: FontWeight.w700,
                            color: NaqaaColors.goldAdaptive(context),
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: [
                        _filterChip('all', 'الكل'),
                        _filterChip('completed', 'ناجحة'),
                        _filterChip('processing', 'قيد المعالجة'),
                        _filterChip('failed', 'بها أخطاء'),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          Expanded(
            child: RefreshIndicator(
              onRefresh: () => widget.state.refreshJobsAndAnalytics(),
              child: items.isEmpty
                  ? ListView(
                      children: const [
                        SizedBox(height: 120),
                        Center(child: Text('السجل فارغ حالياً.')),
                      ],
                    )
                  : ListView.builder(
                      padding: const EdgeInsets.fromLTRB(18, 6, 18, 110),
                      itemCount: items.length,
                      itemBuilder: (_, i) {
                        final j = items[i];
                        final b = _badge(j.status);
                        return StaggeredReveal(
                          index: i.clamp(0, 6),
                          child: Card(
                            margin: const EdgeInsets.only(bottom: 10),
                            child: ListTile(
                              title: Text(j.title,
                                  style: const TextStyle(fontWeight: FontWeight.w700)),
                              subtitle: Text(
                                '${_modeLabel(j.mode)} · ${_sourceLabel(j.sourceType)} · ${j.rakahsDetected} ركعة${j.errorMsg.isNotEmpty ? '\n${j.errorMsg}' : ''}',
                                style: const TextStyle(fontSize: 12),
                              ),
                              trailing: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Container(
                                    padding: const EdgeInsets.symmetric(
                                        horizontal: 10, vertical: 4),
                                    decoration: BoxDecoration(
                                      borderRadius: BorderRadius.circular(12),
                                      color: b.$1,
                                    ),
                                    child: Text(
                                      b.$3,
                                      style: TextStyle(
                                          color: b.$2,
                                          fontWeight: FontWeight.w700,
                                          fontSize: 11),
                                    ),
                                  ),
                                  IconButton(
                                    icon: const Icon(Icons.delete_outline, size: 20),
                                    onPressed: () async {
                                      final messenger = ScaffoldMessenger.of(context);
                                      try {
                                        await widget.state.deleteJob(j.jobId);
                                      } catch (e) {
                                        messenger.showSnackBar(
                                          SnackBar(
                                            content: Text(NaqaaAppState.sanitizeUiError(e)),
                                          ),
                                        );
                                      }
                                    },
                                  ),
                                ],
                              ),
                              onTap: () => widget.onOpenJob(j),
                            ),
                          ),
                        );
                      },
                    ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _filterChip(String id, String label) {
    return Padding(
      padding: const EdgeInsets.only(left: 8),
      child: ChoiceChip(
        label: Text(label),
        selected: _status == id,
        onSelected: (_) => setState(() => _status = id),
      ),
    );
  }
}
