import 'dart:async';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../core/api_client.dart';
import '../core/app_state.dart';
import '../core/models.dart';
import '../core/security_shield.dart';
import '../core/theme.dart';
import '../core/youtube_local_puller.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/pro_paywall_sheet.dart';

class _TrimRowCtrl {
  final TextEditingController start;
  final TextEditingController end;
  _TrimRowCtrl({String s = '00:00', String e = '01:00'})
      : start = TextEditingController(text: s),
        end = TextEditingController(text: e);
  void dispose() {
    start.dispose();
    end.dispose();
  }
}

class ProcessScreen extends StatefulWidget {
  final NaqaaAppState state;
  final ValueChanged<JobRecord> onJobStarted;
  final String? initialMode;
  final ProcessDraft? initialDraft;

  const ProcessScreen({
    super.key,
    required this.state,
    required this.onJobStarted,
    this.initialMode,
    this.initialDraft,
  });

  @override
  State<ProcessScreen> createState() => _ProcessScreenState();
}

class _ProcessScreenState extends State<ProcessScreen> {
  int _sourceTab = 0; // 0 = File, 1 = Link, 2 = YouTube
  late String _selectedMode;
  late bool _removeFatiha;
  late String _quality;
  late String _outputFormat;
  late double _silenceGap;
  String _sensitivity = 'normal';
  String _activePreset = '';
  bool _customMerged = true;
  final List<_TrimRowCtrl> _trimRows = [];
  bool _showAdvanced = false;
  bool _submitting = false;
  bool _cancelRequested = false;
  double _uploadFraction = 0.0;
  String _submitStatus = '';
  String _error = '';

  PlatformFile? _pickedFile;
  int _fileSizeBytes = 0;
  String _fileName = '';
  final _urlCtrl = TextEditingController();
  final _titleCtrl = TextEditingController();
  YoutubeVideoPreview? _ytPreview;
  bool _loadingPreview = false;
  Timer? _previewDebounce;
  String _lastPreviewVid = '';

  static const _allowedAudioExts = [
    'mp3',
    'm4a',
    'wav',
    'ogg',
    'opus',
    'flac',
    'aac',
    'wma',
    'webm',
    'mp4',
    'mkv',
    'mov',
    'amr',
    '3gp',
    'aiff',
    'aif',
    'alac',
    'm4b',
    'caf',
  ];

  static const _outputFormatOptions = [
    ('mp3', 'MP3', false),
    ('m4a', 'M4A', false),
    ('opus', 'OPUS', false),
    ('flac', 'FLAC', true),
    ('wav', 'WAV', true),
  ];

  static String _fmtSecInput(double sec) {
    final total = sec.round().clamp(0, 86400);
    final h = total ~/ 3600;
    final m = (total % 3600) ~/ 60;
    final s = total % 60;
    if (h > 0) {
      return '${h.toString().padLeft(2, '0')}:${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
    }
    return '${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
  }

  static String _normalizeDigits(String raw) {
    const ar = '٠١٢٣٤٥٦٧٨٩';
    const fa = '۰۱۲۳۴۵۶۷۸۹';
    final buf = StringBuffer();
    for (int i = 0; i < raw.length; i++) {
      final ch = raw[i];
      final ai = ar.indexOf(ch);
      if (ai >= 0) {
        buf.write(ai);
        continue;
      }
      final fi = fa.indexOf(ch);
      if (fi >= 0) {
        buf.write(fi);
        continue;
      }
      buf.write(ch);
    }
    return buf.toString();
  }

  static double? _parseTimeSec(String raw) {
    final clean = _normalizeDigits(raw)
        .trim()
        .replaceAll('،', ':')
        .replaceAll('٫', '.')
        .replaceAll(',', '.')
        .replaceAll(' ', '');
    if (clean.isEmpty) return null;
    if (clean.contains(':')) {
      final parts = clean.split(':').map((p) => p.trim()).toList();
      if (parts.length == 2) {
        final m = int.tryParse(parts[0]);
        final s = double.tryParse(parts[1]);
        if (m == null || s == null || m < 0 || s < 0 || s >= 60) return null;
        return m * 60.0 + s;
      }
      if (parts.length == 3) {
        final h = int.tryParse(parts[0]);
        final m = int.tryParse(parts[1]);
        final s = double.tryParse(parts[2]);
        if (h == null || m == null || s == null || h < 0 || m < 0 || m >= 60 || s < 0 || s >= 60) {
          return null;
        }
        return h * 3600.0 + m * 60.0 + s;
      }
      return null;
    }
    final val = double.tryParse(clean);
    if (val == null || val < 0 || !val.isFinite) return null;
    return val;
  }

  List<String> _validateTrimRowMessages({int maxDurSec = 0}) {
    final errs = <String>[];
    for (int i = 0; i < _trimRows.length; i++) {
      final s = _parseTimeSec(_trimRows[i].start.text);
      final e = _parseTimeSec(_trimRows[i].end.text);
      if (s == null || e == null) {
        errs.add('النطاق ${i + 1}: صيغة غير صالحة (استخدم MM:SS أو HH:MM:SS أو ثوانٍ).');
      } else if (e - s < 0.3) {
        errs.add('النطاق ${i + 1}: يجب أن تكون النهاية أكبر من البداية بـ 0.3 ثانية على الأقل.');
      } else if (maxDurSec > 0 && s >= maxDurSec) {
        errs.add('النطاق ${i + 1}: البداية تتجاوز مدة التسجيل (${_fmtSecInput(maxDurSec.toDouble())}).');
      } else if (maxDurSec > 0 && e > maxDurSec) {
        errs.add('النطاق ${i + 1}: النهاية تتجاوز مدة التسجيل (${_fmtSecInput(maxDurSec.toDouble())}) وسيتم قصّها لنهاية الملف.');
      }
    }
    return errs;
  }

  List<TrimRange> _collectValidRanges({bool throwOnError = false}) {
    final out = <TrimRange>[];
    final maxDur = (_sourceTab == 2 && (_ytPreview?.durationSeconds ?? 0) > 0)
        ? _ytPreview!.durationSeconds
        : 0;
    for (int i = 0; i < _trimRows.length; i++) {
      final s = _parseTimeSec(_trimRows[i].start.text);
      final e = _parseTimeSec(_trimRows[i].end.text);
      if (s == null || e == null) {
        if (throwOnError) {
          throw Exception('صيغة وقت النطاق ${i + 1} غير صحيحة؛ استخدم الثواني أو MM:SS مثل 01:30.');
        }
        continue;
      }
      if (e - s < 0.3) {
        if (throwOnError) {
          throw Exception('في النطاق ${i + 1} يجب أن تكون النهاية أكبر من البداية بـ 0.3 ثانية على الأقل.');
        }
        continue;
      }
      if (maxDur > 0 && s >= maxDur) {
        if (throwOnError) {
          throw Exception('في النطاق ${i + 1} وقت البداية يتجاوز مدة الفيديو (${_fmtSecInput(maxDur.toDouble())}).');
        }
        continue;
      }
      out.add(TrimRange(startSec: s, endSec: maxDur > 0 ? e.clamp(0.0, maxDur.toDouble()) : e));
    }
    if (throwOnError && out.isEmpty) {
      throw Exception('أضف نطاق قص صالح واحد على الأقل.');
    }
    return out;
  }

  @override
  void initState() {
    super.initState();
    final s = widget.state.effectiveSettings;
    final d = widget.initialDraft;
    _selectedMode = d?.mode ?? widget.initialMode ?? 'merged';
    _removeFatiha = d?.removeFatiha ?? s.removeFatiha;
    _quality = d?.quality ?? s.quality;
    final cfgFmt = widget.state.remoteConfig.defaultOutputFormat;
    _outputFormat = d?.outputFormat.isNotEmpty == true
        ? d!.outputFormat
        : (s.outputFormat.isNotEmpty ? s.outputFormat : (cfgFmt.isNotEmpty ? cfgFmt : 'mp3'));
    _silenceGap = (d?.silenceGap ?? s.silenceGap).clamp(0.2, 2.0);
    _sensitivity = d?.sensitivity ?? 'normal';
    _customMerged = d?.customMerged ?? true;
    if (d != null) {
      _sourceTab = d.sourceTab;
      if (d.title.isNotEmpty) _titleCtrl.text = d.title;
      if (d.sourceUrl.isNotEmpty) _urlCtrl.text = d.sourceUrl;
      for (final r in d.trimRanges) {
        _trimRows.add(_TrimRowCtrl(s: _fmtSecInput(r.startSec), e: _fmtSecInput(r.endSec)));
      }
    }
    if (_trimRows.isEmpty) {
      _trimRows.add(_TrimRowCtrl(s: '00:00', e: '01:00'));
    }
  }

  void _applyPreset(String id) {
    setState(() {
      _activePreset = id;
      switch (id) {
        case 'recitation_smooth':
          _selectedMode = 'merged';
          _removeFatiha = true;
          _quality = 'medium';
          _sensitivity = 'normal';
          _silenceGap = 0.7;
          break;
        case 'taraweeh':
          _selectedMode = 'rakahs';
          _removeFatiha = false;
          _quality = 'medium';
          _sensitivity = 'missed_fatiha';
          _silenceGap = 0.9;
          break;
        case 'echo_mosque':
          _selectedMode = 'merged';
          _removeFatiha = true;
          _quality = 'high';
          _sensitivity = 'kept_takbeer';
          _silenceGap = 0.8;
          break;
        case 'lite_clean':
          _selectedMode = 'clean';
          _removeFatiha = false;
          _quality = 'low';
          _sensitivity = 'normal';
          _silenceGap = 0.5;
          break;
      }
    });
  }

  void _onUrlChanged(String val) {
    if (_sourceTab == 1 &&
        widget.state.remoteConfig.allowYoutube &&
        YoutubeUrlHelper.isYoutubeUrl(val.trim())) {
      _sourceTab = 2;
    }
    setState(() {});
    _previewDebounce?.cancel();
    if (_sourceTab != 2 || !YoutubeLocalPuller.supportsLocalPull) return;
    final vid = YoutubeUrlHelper.extractVideoId(val.trim()) ?? '';
    if (vid.isEmpty) {
      if (_ytPreview != null || _loadingPreview) {
        setState(() {
          _ytPreview = null;
          _loadingPreview = false;
          _lastPreviewVid = '';
        });
      }
      return;
    }
    if (vid == _lastPreviewVid) return;
    _lastPreviewVid = vid;
    setState(() => _loadingPreview = true);
    _previewDebounce = Timer(const Duration(milliseconds: 420), () async {
      final prev = await YoutubeLocalPuller.previewMetadata(val);
      if (!mounted) return;
      setState(() {
        _ytPreview = prev;
        _loadingPreview = false;
        if (prev != null && prev.title.isNotEmpty && _titleCtrl.text.trim().isEmpty) {
          _titleCtrl.text = prev.title;
        }
      });
    });
  }

  @override
  void dispose() {
    _previewDebounce?.cancel();
    YoutubeLocalPuller.cancelMetadata();
    _urlCtrl.dispose();
    _titleCtrl.dispose();
    for (final row in _trimRows) {
      row.dispose();
    }
    super.dispose();
  }

  Future<void> _pasteUrlFromClipboard() async {
    try {
      final clip = await Clipboard.getData(Clipboard.kTextPlain);
      final raw = clip?.text?.trim() ?? '';
      if (raw.isEmpty) return;
      final normalized = YoutubeUrlHelper.normalizeUrl(raw);
      _urlCtrl.text = normalized;
      _onUrlChanged(normalized);
    } catch (_) {}
  }

  String _modeExplanation(String mode, bool removeFatiha) {
    switch (mode) {
      case 'merged':
        return removeFatiha
            ? 'يستخرج الآيات والسور الصافية في ملف واحد متصل مع حذف الفاتحة والتكبيرات والسكون.'
            : 'يدمج جميع الركعات والتلاوات في ملف واحد مع الحفاظ على سورة الفاتحة وإزالة الضوضاء.';
      case 'separate':
        return 'يفصل كل سورة من كل ركعة إلى ملف صوتي مستقل باسم السورة لسهولة الأرشفة.';
      case 'rakahs':
        return 'يُخرج كل ركعة كملف مستقل يبدأ بقراءة الركعة متصلة ومصانة.';
      case 'clean':
        return 'يزيل التشويش والضوضاء ويوازن الصوت بدون قص أو فصل بين الركعات.';
      case 'custom':
        return _customMerged
            ? 'يقص النطاقات الزمنية التي تحددها يدوياً بدقة (MM:SS) ويدمجها في ملف واحد منقّى.'
            : 'يقص كل نطاق زمني تحدده يدوياً ويُخرجه كملف مستقل منقّى وموازن الصوت.';
      default:
        return '';
    }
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

  Future<void> _cancelCurrentSubmission() async {
    setState(() {
      _cancelRequested = true;
      _submitStatus = 'جاري الإلغاء...';
    });
    await YoutubeLocalPuller.cancelPull();
  }

  Future<void> _start() async {
    _previewDebounce?.cancel();
    await YoutubeLocalPuller.cancelMetadata();
    setState(() {
      _error = '';
      _submitting = true;
      _cancelRequested = false;
      _uploadFraction = 0.0;
      _submitStatus = '';
    });
    PulledYoutubeAudio? pulledYt;
    try {
      final trimRanges = _selectedMode == 'custom'
          ? _collectValidRanges(throwOnError: true)
          : const <TrimRange>[];
      JobRecord job;
      if (_sourceTab > 0) {
        final normalizedRaw = YoutubeUrlHelper.normalizeUrl(_urlCtrl.text.trim());
        final urlCheck = NaqaaSecurityShield.validateUserMediaUrl(normalizedRaw);
        if (!urlCheck.ok) {
          throw Exception(urlCheck.error);
        }
        final u = urlCheck.cleanUrl;

        final shouldPullLocally =
            (YoutubeLocalPuller.supportsLocalPull &&
                (YoutubeUrlHelper.isYoutubeUrl(u) || _sourceTab == 2)) ||
            (YoutubeLocalPuller.supportsGenericMediaLocalPull && _sourceTab == 1);

        if (shouldPullLocally) {
          if (!YoutubeUrlHelper.isYoutubeUrl(u) && _sourceTab == 2) {
            throw Exception('يرجى إدخال رابط يوتيوب صحيح (youtube.com أو youtu.be).');
          }
          final maxBytes = widget.state.remoteConfig.maxUploadMb * 1024 * 1024;
          pulledYt = await YoutubeLocalPuller.pullAudio(
            url: u,
            maxBytes: maxBytes,
            onStatus: (msg) {
              if (mounted) setState(() => _submitStatus = msg);
            },
            onProgress: (p) {
              if (mounted) {
                setState(() => _uploadFraction = (p * 0.5).clamp(0.01, 0.5));
              }
            },
          );

          final pulled = pulledYt;
          if (mounted) {
            setState(() {
              _submitStatus = 'تم سحب الصوت محلياً · جاري الرفع للمعالجة...';
              _uploadFraction = 0.5;
            });
          }
          final titleToUse = _titleCtrl.text.trim().isNotEmpty
              ? _titleCtrl.text.trim()
              : pulled.title;

          job = await widget.state.startUploadJob(
            byteStream: pulled.openStream(),
            totalBytes: pulled.totalBytes,
            filename: pulled.filename,
            mode: _selectedMode,
            title: titleToUse,
            sourceType: YoutubeUrlHelper.isYoutubeUrl(u) ? 'youtube_local' : 'url_local',
            sourceUrl: u,
            removeFatiha: _removeFatiha,
            quality: _quality,
            outputFormat: _outputFormat,
            sensitivity: _sensitivity,
            silenceGap: _silenceGap,
            trimRanges: trimRanges,
            customMerged: _customMerged,
            isCancelled: () => _cancelRequested,
            onChunkProgress: (done, total, _) {
              if (mounted) {
                setState(() => _submitStatus = 'جاري رفع الجزء $done من $total...');
              }
            },
            onProgress: (p) {
              if (mounted) {
                setState(() => _uploadFraction = (0.5 + p * 0.5).clamp(0.5, 1.0));
              }
            },
          );
        } else {
          if (!kIsWeb && _sourceTab == 2) {
            throw Exception('يرجى استخدام تطبيق الجهاز لسحب روابط يوتيوب محلياً.');
          }
          if (mounted) {
            setState(() => _submitStatus = 'جاري إرسال الرابط للتجهيز...');
          }
          job = await widget.state.startUrlJob(
            url: u,
            mode: _selectedMode,
            title: _titleCtrl.text.trim(),
            removeFatiha: _removeFatiha,
            quality: _quality,
            outputFormat: _outputFormat,
            sensitivity: _sensitivity,
            silenceGap: _silenceGap,
            trimRanges: trimRanges,
            customMerged: _customMerged,
          );
        }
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
            outputFormat: _outputFormat,
            sensitivity: _sensitivity,
            silenceGap: _silenceGap,
            trimRanges: trimRanges,
            customMerged: _customMerged,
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
            outputFormat: _outputFormat,
            sensitivity: _sensitivity,
            silenceGap: _silenceGap,
            trimRanges: trimRanges,
            customMerged: _customMerged,
            isCancelled: () => _cancelRequested,
            onChunkProgress: (done, total, _) {
              if (mounted) {
                setState(() => _submitStatus = 'جاري رفع الجزء $done من $total...');
              }
            },
            onProgress: (p) {
              if (mounted) setState(() => _uploadFraction = p);
            },
          );
        }
      }
      widget.onJobStarted(job);
    } catch (e) {
      final msg = NaqaaAppState.sanitizeUiError(e);
      if (mounted) {
        setState(() => _error = msg);
        if (e is ApiException && e.statusCode == 402) {
          showProPaywallSheet(context, widget.state);
        }
      }
    } finally {
      if (pulledYt != null) {
        try {
          await pulledYt.cleanup();
        } catch (_) {}
      }
      if (mounted) {
        setState(() {
          _submitting = false;
          _submitStatus = '';
        });
      }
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
          if (widget.state.remoteConfig.monetizationEnabled) ...[
            GestureDetector(
              onTap: widget.state.user?.isPro == true
                  ? null
                  : () => showProPaywallSheet(context, widget.state),
              child: Container(
                margin: const EdgeInsets.only(bottom: 12),
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(14),
                  color: widget.state.user?.isPro == true
                      ? NaqaaColors.gold.withValues(alpha: 0.14)
                      : NaqaaColors.emerald.withValues(alpha: 0.14),
                  border: Border.all(
                    color: NaqaaColors.gold.withValues(alpha: 0.42),
                  ),
                ),
                child: Row(
                  children: [
                    Icon(
                      widget.state.user?.isPro == true
                          ? Icons.workspace_premium_rounded
                          : Icons.bolt_rounded,
                      color: NaqaaColors.gold,
                      size: 18,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        widget.state.user?.isPro == true
                            ? 'استوديو نقاء برو VIP مفعّل · 320 kbps والذكاء الهجين'
                            : 'الباقة المجانية (${widget.state.dailyLimit ?? widget.state.remoteConfig.freeDailyQuota} يومياً) · اضغط للترقية إلى 320 kbps وAI',
                        style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
                      ),
                    ),
                    if (widget.state.user?.isPro != true)
                      Icon(Icons.chevron_left_rounded,
                          color: NaqaaColors.goldAdaptive(context), size: 18),
                  ],
                ),
              ),
            ),
          ],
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
                            Row(
                              children: [
                                Expanded(
                                  child: TextField(
                                    controller: _urlCtrl,
                                    onChanged: _onUrlChanged,
                                    decoration: const InputDecoration(
                                      hintText: 'https://youtu.be/...',
                                      prefixIcon: Icon(Icons.link),
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Tooltip(
                                  message: 'لصق الرابط من الحافظة',
                                  child: FilledButton.tonal(
                                    style: FilledButton.styleFrom(
                                      padding: const EdgeInsets.symmetric(
                                          horizontal: 12, vertical: 15),
                                      shape: RoundedRectangleBorder(
                                        borderRadius: BorderRadius.circular(14),
                                      ),
                                    ),
                                    onPressed: _pasteUrlFromClipboard,
                                    child: const Icon(Icons.content_paste_go_rounded, size: 20),
                                  ),
                                ),
                              ],
                            ),
                            if (_sourceTab == 2 &&
                                (_loadingPreview || _ytPreview != null || YoutubeUrlHelper.extractVideoId(_urlCtrl.text.trim()) != null)) ...[
                              const SizedBox(height: 10),
                              CinematicGlassCard(
                                highlighted: _ytPreview != null,
                                borderRadius: 14,
                                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                                child: Row(
                                  children: [
                                    _loadingPreview
                                        ? const SizedBox(
                                            width: 18,
                                            height: 18,
                                            child: CircularProgressIndicator(
                                              strokeWidth: 2,
                                              color: NaqaaColors.gold,
                                            ),
                                          )
                                        : const Icon(Icons.play_circle_filled,
                                            color: NaqaaColors.gold, size: 22),
                                    const SizedBox(width: 10),
                                    Expanded(
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: [
                                          Text(
                                            _ytPreview?.title.isNotEmpty == true
                                                ? _ytPreview!.title
                                                : (_loadingPreview
                                                    ? 'جاري قراءة بيانات التلاوة محلياً...'
                                                    : 'تم رصد رابط يوتيوب جاهز (${YoutubeUrlHelper.extractVideoId(_urlCtrl.text.trim())})'),
                                            maxLines: 1,
                                            overflow: TextOverflow.ellipsis,
                                            style: TextStyle(
                                              fontSize: 12,
                                              fontWeight: FontWeight.w800,
                                              color: NaqaaColors.goldAdaptive(context),
                                            ),
                                          ),
                                          if (_ytPreview != null)
                                            Text(
                                              '${_ytPreview!.author} · المدة ${_ytPreview!.formattedDuration} · سحب محلي جاهز ✓',
                                              maxLines: 1,
                                              overflow: TextOverflow.ellipsis,
                                              style: TextStyle(
                                                fontSize: 10.5,
                                                color: NaqaaColors.emeraldAdaptive(context),
                                                fontWeight: FontWeight.w700,
                                              ),
                                            ),
                                        ],
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ],
                            if (_sourceTab == 2) ...[
                              const SizedBox(height: 10),
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(12),
                                  color: NaqaaColors.emerald.withValues(alpha: 0.12),
                                  border: Border.all(
                                    color: NaqaaColors.gold.withValues(alpha: 0.28),
                                  ),
                                ),
                                child: Row(
                                  children: [
                                    Icon(Icons.security_rounded,
                                        size: 16, color: NaqaaColors.emeraldAdaptive(context)),
                                    const SizedBox(width: 8),
                                    Expanded(
                                      child: Text(
                                        YoutubeLocalPuller.supportsLocalPull
                                            ? 'يُسحب الصوت محلياً من جهازك مباشرةً بأقصى موثوقية ثم يدخل استوديو التنقية الصوتي فوراً.'
                                            : 'للسحب المباشر عبر الجهاز يُفضَّل استخدام تطبيق أندرويد أو سطح المكتب.',
                                        style: const TextStyle(fontSize: 11, height: 1.4),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                    ),
            ),
          ),

          const SizedBox(height: 18),
          const Text(
            'قوالب الاستوديو الجاهزة (ضبط تلقائي بنقرة)',
            style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 8),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                for (final p in const [
                  ('recitation_smooth', 'مصحف مرتل متصل', Icons.auto_awesome_rounded),
                  ('taraweeh', 'قيام وتراويح', Icons.nights_stay_outlined),
                  ('echo_mosque', 'تسجيل مسجد بصدى', Icons.mosque_outlined),
                  ('lite_clean', 'تنقية سريعة خفيفة', Icons.speed_rounded),
                ])
                  Padding(
                    padding: const EdgeInsets.only(left: 8),
                    child: ChoiceChip(
                      avatar: Icon(p.$3, size: 16,
                          color: _activePreset == p.$1
                              ? NaqaaColors.goldAdaptive(context)
                              : NaqaaColors.emeraldAdaptive(context)),
                      label: Text(p.$2, style: const TextStyle(fontSize: 12)),
                      selected: _activePreset == p.$1,
                      onSelected: (_) => _applyPreset(p.$1),
                    ),
                  ),
              ],
            ),
          ),

          const SizedBox(height: 16),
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
                  onTap: () => setState(() {
                    _selectedMode = 'merged';
                    _activePreset = '';
                  }),
                ),
                _ModeCard(
                  title: 'تلاوات منفصلة',
                  sub: 'ملف مستقل لكل سورة',
                  icon: Icons.splitscreen_rounded,
                  selected: _selectedMode == 'separate',
                  onTap: () => setState(() {
                    _selectedMode = 'separate';
                    _activePreset = '';
                  }),
                ),
                _ModeCard(
                  title: 'كل ركعة كاملة',
                  sub: 'الفاتحة + السورة لكل ركعة',
                  icon: Icons.layers_outlined,
                  selected: _selectedMode == 'rakahs',
                  onTap: () => setState(() {
                    _selectedMode = 'rakahs';
                    _activePreset = '';
                  }),
                ),
                _ModeCard(
                  title: 'تنظيف الصوت فقط',
                  sub: 'إزالة الضجيج وموازنة الصوت',
                  icon: Icons.cleaning_services_outlined,
                  selected: _selectedMode == 'clean',
                  onTap: () => setState(() {
                    _selectedMode = 'clean';
                    _activePreset = '';
                  }),
                ),
              ],
            ),
          ),

          const SizedBox(height: 10),
          StaggeredReveal(
            index: 2,
            child: CinematicTapScale(
              onTap: () => setState(() {
                _selectedMode = 'custom';
                _activePreset = '';
              }),
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 220),
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(18),
                  gradient: _selectedMode == 'custom'
                      ? LinearGradient(
                          colors: [
                            NaqaaColors.emerald.withValues(alpha: 0.24),
                            NaqaaColors.gold.withValues(alpha: 0.14),
                          ],
                        )
                      : null,
                  color: _selectedMode == 'custom'
                      ? null
                      : Theme.of(context).colorScheme.surface,
                  border: Border.all(
                    color: _selectedMode == 'custom'
                        ? NaqaaColors.gold
                        : NaqaaColors.emerald.withValues(alpha: 0.22),
                    width: _selectedMode == 'custom' ? 1.8 : 1,
                  ),
                ),
                child: Row(
                  children: [
                    Container(
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: NaqaaColors.gold.withValues(alpha: 0.16),
                      ),
                      child: Icon(
                        Icons.content_cut_rounded,
                        size: 22,
                        color: _selectedMode == 'custom'
                            ? NaqaaColors.gold
                            : NaqaaColors.emeraldBright,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              const Text(
                                'قص حسب الطلب',
                                style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
                              ),
                              const SizedBox(width: 6),
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(8),
                                  color: NaqaaColors.gold.withValues(alpha: 0.22),
                                ),
                                child: Text(
                                  'دقيق يدوياً',
                                  style: TextStyle(
                                    fontSize: 9.5,
                                    fontWeight: FontWeight.w800,
                                    color: NaqaaColors.goldAdaptive(context),
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 2),
                          Text(
                            'حدد بداية ونهاية مقطع واحد أو عدة مقاطع (MM:SS) مع التنقية والدمج أو الفصل.',
                            style: TextStyle(
                              fontSize: 11,
                              color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.68),
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (_selectedMode == 'custom')
                      const Icon(Icons.check_circle_rounded, color: NaqaaColors.gold, size: 22),
                  ],
                ),
              ),
            ),
          ),

          if (_selectedMode == 'custom') ...[
            const SizedBox(height: 12),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Text(
                          'نطاقات القص المطلوبة (MM:SS أو ثوانٍ)',
                          style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800),
                        ),
                        Builder(builder: (ctx) {
                          final valid = _collectValidRanges(throwOnError: false);
                          final totalSec = valid.fold<double>(0, (acc, r) => acc + r.durationSec);
                          return Text(
                            '${valid.length} نطاق · ${_fmtSecInput(totalSec)}',
                            style: TextStyle(
                              fontSize: 11,
                              fontWeight: FontWeight.w800,
                              color: NaqaaColors.emeraldAdaptive(ctx),
                            ),
                          );
                        }),
                      ],
                    ),
                    const SizedBox(height: 10),
                    for (int i = 0; i < _trimRows.length; i++) ...[
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Row(
                          children: [
                            CircleAvatar(
                              radius: 12,
                              backgroundColor: NaqaaColors.emerald.withValues(alpha: 0.16),
                              child: Text(
                                '${i + 1}',
                                style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w800),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: TextField(
                                controller: _trimRows[i].start,
                                textDirection: TextDirection.ltr,
                                textAlign: TextAlign.center,
                                keyboardType: TextInputType.datetime,
                                onChanged: (_) => setState(() {}),
                                decoration: const InputDecoration(
                                  labelText: 'من',
                                  hintText: '00:00',
                                  isDense: true,
                                ),
                              ),
                            ),
                            const Padding(
                              padding: EdgeInsets.symmetric(horizontal: 6),
                              child: Icon(Icons.arrow_back_rounded, size: 16, color: NaqaaColors.gold),
                            ),
                            Expanded(
                              child: TextField(
                                controller: _trimRows[i].end,
                                textDirection: TextDirection.ltr,
                                textAlign: TextAlign.center,
                                keyboardType: TextInputType.datetime,
                                onChanged: (_) => setState(() {}),
                                decoration: const InputDecoration(
                                  labelText: 'إلى',
                                  hintText: '01:30',
                                  isDense: true,
                                ),
                              ),
                            ),
                            if (_trimRows.length > 1)
                              IconButton(
                                tooltip: 'حذف النطاق',
                                onPressed: () {
                                  final removed = _trimRows.removeAt(i);
                                  removed.dispose();
                                  setState(() {});
                                },
                                icon: const Icon(Icons.delete_outline_rounded, size: 19, color: NaqaaColors.danger),
                              ),
                          ],
                        ),
                      ),
                    ],
                    Row(
                      children: [
                        Expanded(
                          child: OutlinedButton.icon(
                            onPressed: _trimRows.length >= 20
                                ? null
                                : () {
                                    final lastEnd = _parseTimeSec(_trimRows.last.end.text) ?? 60.0;
                                    setState(() {
                                      _trimRows.add(_TrimRowCtrl(
                                        s: _fmtSecInput(lastEnd + 5),
                                        e: _fmtSecInput(lastEnd + 65),
                                      ));
                                    });
                                  },
                            icon: const Icon(Icons.add_rounded, size: 18),
                            label: const Text('إضافة مقطع آخر', style: TextStyle(fontSize: 12)),
                          ),
                        ),
                        if (_sourceTab == 2 && (_ytPreview?.durationSeconds ?? 0) > 0) ...[
                          const SizedBox(width: 6),
                          OutlinedButton(
                            onPressed: () {
                              setState(() {
                                _trimRows.last.end.text =
                                    _fmtSecInput(_ytPreview!.durationSeconds.toDouble());
                              });
                            },
                            child: const Text('إلى النهاية', style: TextStyle(fontSize: 11)),
                          ),
                        ],
                        const SizedBox(width: 8),
                        SegmentedButton<bool>(
                          segments: const [
                            ButtonSegment(value: true, label: Text('دمج', style: TextStyle(fontSize: 11))),
                            ButtonSegment(value: false, label: Text('منفصل', style: TextStyle(fontSize: 11))),
                          ],
                          selected: {_customMerged},
                          onSelectionChanged: (s) => setState(() => _customMerged = s.first),
                        ),
                      ],
                    ),
                    Builder(builder: (ctx) {
                      final maxDur = (_sourceTab == 2 && (_ytPreview?.durationSeconds ?? 0) > 0)
                          ? _ytPreview!.durationSeconds
                          : 0;
                      final warnings = _validateTrimRowMessages(maxDurSec: maxDur);
                      if (warnings.isEmpty) return const SizedBox.shrink();
                      return Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Container(
                          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(10),
                            color: NaqaaColors.warning.withValues(alpha: 0.14),
                            border: Border.all(color: NaqaaColors.warning.withValues(alpha: 0.4)),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: warnings
                                .map((w) => Text(
                                      '• $w',
                                      style: const TextStyle(
                                        fontSize: 11,
                                        color: NaqaaColors.warning,
                                        fontWeight: FontWeight.w600,
                                      ),
                                    ))
                                .toList(),
                          ),
                        ),
                      );
                    }),
                  ],
                ),
              ),
            ),
          ],

          const SizedBox(height: 10),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(14),
              color: NaqaaColors.emerald.withValues(alpha: 0.08),
              border: Border.all(color: NaqaaColors.emerald.withValues(alpha: 0.22)),
            ),
            child: Row(
              children: [
                Icon(Icons.info_outline_rounded,
                    size: 16, color: NaqaaColors.emeraldAdaptive(context)),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    _modeExplanation(_selectedMode, _removeFatiha),
                    style: const TextStyle(fontSize: 11.5, height: 1.45),
                  ),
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
                          subtitle: (_selectedMode == 'rakahs' ||
                                  _selectedMode == 'clean' ||
                                  _selectedMode == 'custom')
                              ? Text(
                                  _selectedMode == 'rakahs'
                                      ? 'غير مُفعّل في وضع "كل ركعة كاملة" لأن الفاتحة محفوظة دائماً مع السورة.'
                                      : 'لا يُطبّق في هذا الوضع.',
                                  style: const TextStyle(fontSize: 11),
                                )
                              : null,
                          value: (_selectedMode == 'rakahs' ||
                                  _selectedMode == 'clean' ||
                                  _selectedMode == 'custom')
                              ? false
                              : _removeFatiha,
                          onChanged: (_selectedMode == 'rakahs' ||
                                  _selectedMode == 'clean' ||
                                  _selectedMode == 'custom')
                              ? null
                              : (v) => setState(() => _removeFatiha = v),
                        ),
                        const SizedBox(height: 6),
                        Builder(builder: (context) {
                          final proLocked = widget.state.remoteConfig.monetizationEnabled &&
                              widget.state.user?.isPro != true;
                          return SegmentedButton<String>(
                            segments: [
                              const ButtonSegment(value: 'low', label: Text('128k')),
                              const ButtonSegment(value: 'medium', label: Text('192k')),
                              ButtonSegment(
                                value: 'high',
                                label: Text(proLocked ? '320k ★' : '320k'),
                              ),
                            ],
                            selected: {_quality},
                            onSelectionChanged: (s) {
                              if (s.first == 'high' && proLocked) {
                                showProPaywallSheet(context, widget.state);
                                return;
                              }
                              setState(() => _quality = s.first);
                            },
                          );
                        }),
                        const SizedBox(height: 12),
                        const Align(
                          alignment: Alignment.centerRight,
                          child: Text(
                            'صيغة التصدير النهائية:',
                            style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                          ),
                        ),
                        const SizedBox(height: 6),
                        Builder(builder: (context) {
                          final proLocked = widget.state.remoteConfig.monetizationEnabled &&
                              widget.state.user?.isPro != true;
                          return Wrap(
                            spacing: 6,
                            runSpacing: 6,
                            children: _outputFormatOptions.map((fmt) {
                              final needsPro = fmt.$3 && proLocked;
                              return ChoiceChip(
                                label: Text(
                                  needsPro ? '${fmt.$2} ★' : fmt.$2,
                                  style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
                                ),
                                selected: _outputFormat == fmt.$1,
                                onSelected: (_) {
                                  if (needsPro) {
                                    showProPaywallSheet(context, widget.state);
                                    return;
                                  }
                                  setState(() => _outputFormat = fmt.$1);
                                },
                              );
                            }).toList(),
                          );
                        }),
                        const SizedBox(height: 12),
                        const Align(
                          alignment: Alignment.centerRight,
                          child: Text(
                            'حساسية العزل الصوتي (مع حماية أطراف السورة):',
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
                        const SizedBox(height: 14),
                        Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            const Text(
                              'فجوة السكون بين السور والركعات:',
                              style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                            ),
                            Text(
                              '${_silenceGap.toStringAsFixed(1)} ث',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w800,
                                color: NaqaaColors.goldAdaptive(context),
                              ),
                            ),
                          ],
                        ),
                        Slider(
                          min: 0.2,
                          max: 2.0,
                          divisions: 9,
                          value: _silenceGap,
                          onChanged: (v) => setState(() => _silenceGap = v),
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

          if (_submitting) ...[
            const SizedBox(height: 14),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(14),
                color: NaqaaColors.emerald.withValues(alpha: 0.12),
                border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.3)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          _submitStatus.isNotEmpty
                              ? _submitStatus
                              : (_uploadFraction > 0
                                  ? 'جاري رفع الصوت (${(_uploadFraction * 100).round()}%)...'
                                  : 'جاري تجهيز العملية...'),
                          style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                        ),
                      ),
                      TextButton.icon(
                        style: TextButton.styleFrom(
                          foregroundColor: NaqaaColors.danger,
                          visualDensity: VisualDensity.compact,
                          padding: const EdgeInsets.symmetric(horizontal: 8),
                        ),
                        onPressed: _cancelRequested ? null : _cancelCurrentSubmission,
                        icon: const Icon(Icons.close_rounded, size: 16),
                        label: const Text('إلغاء', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700)),
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(999),
                    child: LinearProgressIndicator(
                      value: _uploadFraction > 0 ? _uploadFraction : null,
                      minHeight: 6,
                      backgroundColor: NaqaaColors.trackBgAdaptive(context),
                      valueColor: const AlwaysStoppedAnimation<Color>(NaqaaColors.emeraldBright),
                    ),
                  ),
                ],
              ),
            ),
          ],

          const SizedBox(height: 14),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(14),
              color: Theme.of(context).colorScheme.surface.withValues(alpha: 0.7),
              border: Border.all(color: NaqaaColors.gold.withValues(alpha: 0.22)),
            ),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(
                  'الجودة: ${_quality == 'high' ? '320k' : (_quality == 'low' ? '128k' : '192k')} · ${_outputFormat.toUpperCase()}',
                  style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
                ),
                Text(
                  'السكون: ${_silenceGap.toStringAsFixed(1)} ث',
                  style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
                ),
                Text(
                  _selectedMode == 'custom'
                      ? 'قص مخصص (${_collectValidRanges(throwOnError: false).length})'
                      : (_selectedMode == 'clean'
                          ? 'تنقية فقط'
                          : (_selectedMode == 'rakahs'
                              ? 'الفاتحة محفوظة'
                              : (_removeFatiha ? 'حذف الفاتحة ✓' : 'إبقاء الفاتحة'))),
                  style: TextStyle(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700,
                    color: NaqaaColors.emeraldAdaptive(context),
                  ),
                ),
              ],
            ),
          ),

          const SizedBox(height: 14),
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
                          ? (_uploadFraction > 0 && _uploadFraction < 1.0
                              ? '${_submitStatus.isNotEmpty && _uploadFraction < 0.5 ? "سحب محلي" : "رفع الصوت"} (${(_uploadFraction * 100).round()}%)...'
                              : 'جاري السحب والتجهيز...')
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
                    style: TextStyle(
                      fontSize: 9.5,
                      color: NaqaaColors.goldAdaptive(context),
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
