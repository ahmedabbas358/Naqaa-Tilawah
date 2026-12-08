import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';

class ProcessScreen extends StatefulWidget {
  final NaqaaAppState state;
  final ValueChanged<JobRecord> onJobStarted;
  final String? initialMode;

  const ProcessScreen({
    super.key,
    required this.state,
    required this.onJobStarted,
    this.initialMode,
  });

  @override
  State<ProcessScreen> createState() => _ProcessScreenState();
}

class _ProcessScreenState extends State<ProcessScreen> {
  int _sourceTab = 0; // 0 = File, 1 = Link, 2 = YouTube
  late String _selectedMode;
  late bool _removeFatiha;
  late String _quality;
  String _sensitivity = 'normal';
  bool _showAdvanced = false;
  bool _submitting = false;
  double _uploadFraction = 0.0;
  String _error = '';

  PlatformFile? _pickedFile;
  int _fileSizeBytes = 0;
  String _fileName = '';
  final _urlCtrl = TextEditingController();
  final _titleCtrl = TextEditingController();

  static const _allowedAudioExts = [
    'mp3',
    'wav',
    'flac',
    'm4a',
    'ogg',
    'aac',
    'opus',
    'webm',
    'mp4',
  ];

  @override
  void initState() {
    super.initState();
    final s = widget.state.user?.settings;
    _selectedMode = widget.initialMode ?? 'merged';
    _removeFatiha = s?.removeFatiha ?? true;
    _quality = s?.quality ?? 'medium';
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    _titleCtrl.dispose();
    super.dispose();
  }

  Future<void> _pickFile() async {
    setState(() => _error = '');
    PlatformFile? f;
    try {
      f = await FilePicker.pickFile(
        type: FileType.custom,
        allowedExtensions: _allowedAudioExts,
      );
    } catch (_) {
      // Fallback for OEM Android file pickers rejecting certain custom audio MIME filters
      f = await FilePicker.pickFile(type: FileType.any);
    }
    if (f == null) return;
    final picked = f;
    final sz = picked.lengthSync() ?? (await picked.length()) ?? 0;
    if (sz <= 0) {
      setState(() => _error = 'تعذر قراءة الملف المختار أو حجمه فارغ.');
      return;
    }
    setState(() {
      _pickedFile = picked;
      _fileSizeBytes = sz;
      _fileName = picked.name;
    });
  }

  Future<void> _start() async {
    setState(() {
      _error = '';
      _submitting = true;
      _uploadFraction = 0.0;
    });
    try {
      JobRecord job;
      if (_sourceTab > 0) {
        final u = _urlCtrl.text.trim();
        if (u.isEmpty || !u.startsWith(RegExp(r'https?://'))) {
          throw Exception('أدخل رابطاً صحيحاً يبدأ بـ http:// أو https://.');
        }
        job = await widget.state.startUrlJob(
          url: u,
          mode: _selectedMode,
          title: _titleCtrl.text.trim(),
          removeFatiha: _removeFatiha,
          quality: _quality,
          sensitivity: _sensitivity,
        );
      } else {
        final pf = _pickedFile;
        if (pf == null) throw Exception('اختر ملفاً صوتياً أولاً.');
        if (_fileSizeBytes <= 2 * 1024 * 1024) {
          final bytes = await pf.readAsBytes();
          job = await widget.state.startUploadJob(
            bytes: bytes,
            filename: _fileName,
            mode: _selectedMode,
            title: _titleCtrl.text.trim(),
            removeFatiha: _removeFatiha,
            quality: _quality,
            sensitivity: _sensitivity,
            onProgress: (p) {
              if (mounted) setState(() => _uploadFraction = p);
            },
          );
        } else {
          job = await widget.state.startUploadJob(
            byteStream: pf.readAsByteStream(),
            totalBytes: _fileSizeBytes,
            filename: _fileName,
            mode: _selectedMode,
            title: _titleCtrl.text.trim(),
            removeFatiha: _removeFatiha,
            quality: _quality,
            sensitivity: _sensitivity,
            onProgress: (p) {
              if (mounted) setState(() => _uploadFraction = p);
            },
          );
        }
      }
      widget.onJobStarted(job);
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final allowYt = widget.state.remoteConfig.allowYoutube;
    final maxMb = widget.state.remoteConfig.maxUploadMb;

    return Scaffold(
      appBar: AppBar(title: const Text('معالجة جديدة')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(18, 8, 18, 32),
        children: [
          StaggeredReveal(
            index: 0,
            child: Container(
              padding: const EdgeInsets.all(4),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(16),
                color: Theme.of(context).colorScheme.surface,
                border: Border.all(color: NaqaaColors.emerald.withValues(alpha: 0.2)),
              ),
              child: Row(
                children: [
                  Expanded(
                    child: _TabPill(
                      label: 'ملف من الجهاز',
                      selected: _sourceTab == 0,
                      onTap: () => setState(() => _sourceTab = 0),
                    ),
                  ),
                  Expanded(
                    child: _TabPill(
                      label: allowYt ? 'رابط مباشر' : 'معطل',
                      selected: _sourceTab == 1,
                      onTap: allowYt ? () => setState(() => _sourceTab = 1) : null,
                    ),
                  ),
                  Expanded(
                    child: _TabPill(
                      label: allowYt ? 'يوتيوب' : 'معطل',
                      selected: _sourceTab == 2,
                      onTap: allowYt ? () => setState(() => _sourceTab = 2) : null,
                    ),
                  ),
                ],
              ),
            ),
          ),

          const SizedBox(height: 16),

          StaggeredReveal(
            index: 1,
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 240),
              child: _sourceTab == 0
                  ? CinematicTapScale(
                      key: const ValueKey('file_drop'),
                      onTap: _pickFile,
                      child: Container(
                        width: double.infinity,
                        padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 20),
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(24),
                          gradient: LinearGradient(
                            begin: Alignment.topRight,
                            end: Alignment.bottomLeft,
                            colors: [
                              Theme.of(context).colorScheme.surface,
                              NaqaaColors.emerald.withValues(alpha: 0.06),
                            ],
                          ),
                          border: Border.all(
                            color: _pickedFile != null
                                ? NaqaaColors.emeraldBright
                                : NaqaaColors.gold.withValues(alpha: 0.45),
                            width: 1.5,
                          ),
                        ),
                        child: Column(
                          children: [
                            Container(
                              padding: const EdgeInsets.all(14),
                              decoration: BoxDecoration(
                                shape: BoxShape.circle,
                                color: NaqaaColors.emeraldBright.withValues(alpha: 0.14),
                              ),
                              child: Icon(
                                _pickedFile != null
                                    ? Icons.audio_file_rounded
                                    : Icons.cloud_upload_outlined,
                                size: 38,
                                color: NaqaaColors.emeraldBright,
                              ),
                            ),
                            const SizedBox(height: 12),
                            Text(
                              _pickedFile != null ? _fileName : 'اسحب الملف أو اختر من الجهاز',
                              textAlign: TextAlign.center,
                              style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              _pickedFile != null
                                  ? '${(_fileSizeBytes / (1024 * 1024)).toStringAsFixed(1)} MB · اضغط للتغيير'
                                  : 'MP3 · WAV · FLAC · M4A · OGG · OPUS (حتى $maxMb MB)',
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
                    )
                  : Card(
                      key: const ValueKey('link_drop'),
                      child: Padding(
                        padding: const EdgeInsets.all(18),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              _sourceTab == 2
                                  ? 'أدخل رابط تلاوة من يوتيوب أو ساوندكلاود:'
                                  : 'أدخل الرابط الصوتي المباشر:',
                              style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              controller: _urlCtrl,
                              decoration: const InputDecoration(
                                hintText: 'https://youtu.be/...',
                                prefixIcon: Icon(Icons.link),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
            ),
          ),

          const SizedBox(height: 18),
          const Text(
            'اختر وضع المعالجة',
            style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 10),

          StaggeredReveal(
            index: 2,
            child: GridView.count(
              crossAxisCount: 2,
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              mainAxisSpacing: 10,
              crossAxisSpacing: 10,
              childAspectRatio: 1.32,
              children: [
                _ModeCard(
                  title: 'تلاوة مدمجة',
                  sub: 'استخراج نظيف في ملف واحد',
                  badge: 'موصى به',
                  icon: Icons.merge_type_rounded,
                  selected: _selectedMode == 'merged',
                  onTap: () => setState(() => _selectedMode = 'merged'),
                ),
                _ModeCard(
                  title: 'تلاوات منفصلة',
                  sub: 'ملف مستقل لكل سورة',
                  icon: Icons.splitscreen_rounded,
                  selected: _selectedMode == 'separate',
                  onTap: () => setState(() => _selectedMode = 'separate'),
                ),
                _ModeCard(
                  title: 'كل ركعة كاملة',
                  sub: 'الفاتحة + السورة لكل ركعة',
                  icon: Icons.layers_outlined,
                  selected: _selectedMode == 'rakahs',
                  onTap: () => setState(() => _selectedMode = 'rakahs'),
                ),
                _ModeCard(
                  title: 'تنظيف الصوت فقط',
                  sub: 'إزالة الضجيج وموازنة الصوت',
                  icon: Icons.cleaning_services_outlined,
                  selected: _selectedMode == 'clean',
                  onTap: () => setState(() => _selectedMode = 'clean'),
                ),
              ],
            ),
          ),

          const SizedBox(height: 12),

          StaggeredReveal(
            index: 3,
            child: Card(
              child: ExpansionTile(
                title: const Text('خيارات الاستوديو المتقدمة',
                    style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700)),
                initiallyExpanded: _showAdvanced,
                onExpansionChanged: (v) => setState(() => _showAdvanced = v),
                children: [
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                    child: Column(
                      children: [
                        TextField(
                          controller: _titleCtrl,
                          decoration: const InputDecoration(
                            labelText: 'عنوان مخصص للتلاوة (اختياري)',
                            prefixIcon: Icon(Icons.edit_outlined),
                          ),
                        ),
                        const SizedBox(height: 8),
                        SwitchListTile(
                          title: const Text('حذف الفاتحة تلقائياً في أوضاع التلاوة',
                              style: TextStyle(fontSize: 13)),
                          value: _removeFatiha,
                          onChanged: (v) => setState(() => _removeFatiha = v),
                        ),
                        const SizedBox(height: 6),
                        SegmentedButton<String>(
                          segments: const [
                            ButtonSegment(value: 'low', label: Text('128k')),
                            ButtonSegment(value: 'medium', label: Text('192k')),
                            ButtonSegment(value: 'high', label: Text('320k')),
                          ],
                          selected: {_quality},
                          onSelectionChanged: (s) => setState(() => _quality = s.first),
                        ),
                        const SizedBox(height: 12),
                        const Align(
                          alignment: Alignment.centerRight,
                          child: Text(
                            'حساسية العزل الصوتي:',
                            style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                          ),
                        ),
                        const SizedBox(height: 6),
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: const [
                            ('normal', 'متوازن (افتراضي)'),
                            ('missed_fatiha', 'كشف أدق للفاتحة'),
                            ('clipped_surah', 'حماية أطراف السور'),
                            ('kept_takbeer', 'قص أشد للتكبير'),
                          ].map((opt) {
                            return ChoiceChip(
                              label: Text(opt.$2, style: const TextStyle(fontSize: 11)),
                              selected: _sensitivity == opt.$1,
                              onSelected: (_) => setState(() => _sensitivity = opt.$1),
                            );
                          }).toList(),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),

          if (_error.isNotEmpty) ...[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: NaqaaColors.danger.withValues(alpha: 0.15),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Text(_error, style: const TextStyle(color: NaqaaColors.danger, fontSize: 13)),
            ),
          ],

          const SizedBox(height: 18),
          StaggeredReveal(
            index: 4,
            child: CinematicTapScale(
              onTap: _submitting ? null : _start,
              child: Container(
                height: 54,
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(16),
                  gradient: const LinearGradient(
                    colors: [NaqaaColors.emeraldBright, NaqaaColors.emerald],
                  ),
                  boxShadow: [
                    BoxShadow(
                      color: NaqaaColors.emeraldBright.withValues(alpha: 0.35),
                      blurRadius: 16,
                      offset: const Offset(0, 6),
                    ),
                  ],
                ),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    const Icon(Icons.rocket_launch_outlined, color: Colors.white),
                    const SizedBox(width: 8),
                    Text(
                      _submitting
                          ? (_sourceTab == 0 && _uploadFraction > 0 && _uploadFraction < 1.0
                              ? 'جاري رفع الصوت (${(_uploadFraction * 100).round()}%)...'
                              : 'جاري الرفع والتجهيز...')
                          : 'بدء المعالجة الآن',
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w800,
                        color: Colors.white,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _TabPill extends StatelessWidget {
  final String label;
  final bool selected;
  final VoidCallback? onTap;
  const _TabPill({required this.label, required this.selected, this.onTap});

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(12),
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 200),
        padding: const EdgeInsets.symmetric(vertical: 10),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(12),
          color: selected ? NaqaaColors.emerald : Colors.transparent,
        ),
        child: Text(
          label,
          textAlign: TextAlign.center,
          style: TextStyle(
            fontWeight: FontWeight.w700,
            fontSize: 12.5,
            color: selected
                ? Colors.white
                : Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.7),
          ),
        ),
      ),
    );
  }
}

class _ModeCard extends StatelessWidget {
  final String title;
  final String sub;
  final String? badge;
  final IconData icon;
  final bool selected;
  final VoidCallback onTap;

  const _ModeCard({
    required this.title,
    required this.sub,
    this.badge,
    required this.icon,
    required this.selected,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return CinematicTapScale(
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 200),
        padding: const EdgeInsets.all(13),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(20),
          color: selected
              ? NaqaaColors.emerald.withValues(alpha: 0.16)
              : Theme.of(context).colorScheme.surface,
          border: Border.all(
            color: selected
                ? NaqaaColors.gold
                : NaqaaColors.emerald.withValues(alpha: 0.16),
            width: selected ? 1.8 : 1,
          ),
        ),
        child: Stack(
          children: [
            if (badge != null)
              Positioned(
                top: 0,
                left: 0,
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(8),
                    color: NaqaaColors.gold.withValues(alpha: 0.22),
                  ),
                  child: Text(
                    badge!,
                    style: const TextStyle(
                      fontSize: 9.5,
                      color: NaqaaColors.gold,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
              ),
            Center(
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(
                    icon,
                    size: 28,
                    color: selected ? NaqaaColors.gold : NaqaaColors.emeraldBright,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    title,
                    textAlign: TextAlign.center,
                    style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    sub,
                    textAlign: TextAlign.center,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 10.5,
                      color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.65),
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
}
