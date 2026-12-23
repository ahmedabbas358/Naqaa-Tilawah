import 'dart:io';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/github_updater.dart';
import '../core/l10n.dart';
import '../core/theme.dart';
import 'cinematic_effects.dart';
import 'islamic_patterns.dart';

Future<void> showInAppUpdaterSheet(BuildContext context, NaqaaAppState state) {
  return showModalBottomSheet(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    builder: (_) => _InAppUpdaterSheet(state: state),
  );
}

class _InAppUpdaterSheet extends StatefulWidget {
  final NaqaaAppState state;
  const _InAppUpdaterSheet({required this.state});

  @override
  State<_InAppUpdaterSheet> createState() => _InAppUpdaterSheetState();
}

class _InAppUpdaterSheetState extends State<_InAppUpdaterSheet> {
  bool _checking = true;
  bool _downloading = false;
  double _progress = 0.0;
  int _rxBytes = 0;
  int _totBytes = 0;
  String _error = '';
  String _statusMsg = '';
  String? _downloadedPath;
  GithubReleaseInfo? _release;
  GithubReleaseAsset? _asset;

  @override
  void initState() {
    super.initState();
    _checkLatest();
  }

  Future<void> _checkLatest() async {
    setState(() {
      _checking = true;
      _error = '';
    });
    try {
      final info = await GithubInAppUpdater.fetchLatestRelease(
        widget.state.remoteConfig.githubRepo,
      );
      final asset = await GithubInAppUpdater.selectBestAssetForDevice(info);
      if (!mounted) return;
      setState(() {
        _release = info;
        _asset = asset;
        _checking = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = NaqaaAppState.sanitizeUiError(e);
        _checking = false;
      });
    }
  }

  Future<void> _downloadAndInstall() async {
    final asset = _asset;
    if (asset == null) {
      await widget.state.openExternalUrl(widget.state.currentPlatformReleaseUrl);
      return;
    }
    setState(() {
      _downloading = true;
      _progress = 0.02;
      _error = '';
      _statusMsg = 'جاري تنزيل التحديث داخل التطبيق...';
    });
    try {
      final path = await GithubInAppUpdater.downloadReleaseAsset(
        asset,
        onProgress: (p, rx, tot) {
          if (!mounted) return;
          setState(() {
            _progress = p;
            _rxBytes = rx;
            _totBytes = tot;
          });
        },
      );
      if (!mounted) return;
      setState(() {
        _downloadedPath = path;
        _downloading = false;
        _statusMsg = 'اكتمل التنزيل ✓ جاهز للتثبيت فوق النسخة الحالية.';
      });
      await _triggerInstall(path);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _downloading = false;
        _error = NaqaaAppState.sanitizeUiError(e);
      });
    }
  }

  Future<void> _triggerInstall(String path) async {
    try {
      final res = await GithubInAppUpdater.launchDownloadedPackage(path);
      if (!mounted) return;
      if (res == 'needs_permission') {
        setState(() {
          _statusMsg =
              'اسمح بتثبيت التطبيقات من هذا المصدر في النافذة المفتوحة، ثم اضغط "تثبيت الحزمة المحمّلة".';
        });
      } else if (!kIsWeb && Platform.isWindows) {
        setState(() {
          _statusMsg = 'تم فتح مجلد التحديث المحمّل؛ أغلق التطبيق واستبدل الملفات بأمان.';
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = NaqaaAppState.sanitizeUiError(e));
    }
  }

  String _fmtMb(int bytes) =>
      bytes > 0 ? '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB' : '';

  @override
  Widget build(BuildContext context) {
    final str = AppStrings(widget.state.languageCode == 'en');
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final hasUpdate = _release != null &&
        GithubInAppUpdater.compareSemver(_release!.version, NaqaaAppState.appVersion) > 0;

    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
      child: CinematicGlassCard(
        borderRadius: 26,
        padding: const EdgeInsets.fromLTRB(20, 18, 20, 26),
        highlighted: hasUpdate,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Center(
              child: Container(
                width: 42,
                height: 4,
                margin: const EdgeInsets.only(bottom: 14),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(99),
                  color: NaqaaColors.mutedAdaptive(context).withValues(alpha: 0.35),
                ),
              ),
            ),
            Row(
              children: [
                const NaqaaLogoBadge(size: 46),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        str.en ? 'In-App GitHub Updates' : 'مركز التحديثات الداخلي',
                        style: const TextStyle(fontSize: 16.5, fontWeight: FontWeight.w800),
                      ),
                      Text(
                        'الإصدار المثبّت: v${NaqaaAppState.appVersion}',
                        style: TextStyle(
                          fontSize: 12,
                          color: NaqaaColors.mutedAdaptive(context),
                        ),
                      ),
                    ],
                  ),
                ),
                IconButton(
                  tooltip: 'إعادة الفحص',
                  onPressed: (_checking || _downloading) ? null : _checkLatest,
                  icon: const Icon(Icons.refresh_rounded),
                ),
              ],
            ),
            const SizedBox(height: 16),
            if (_checking)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: 22),
                child: Center(
                  child: CircularProgressIndicator(color: NaqaaColors.emeraldBright),
                ),
              )
            else if (_error.isNotEmpty) ...[
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(14),
                  color: NaqaaColors.danger.withValues(alpha: 0.12),
                ),
                child: Text(
                  _error,
                  style: const TextStyle(color: NaqaaColors.danger, fontSize: 12.5),
                ),
              ),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                onPressed: _checkLatest,
                icon: const Icon(Icons.refresh_rounded),
                label: const Text('إعادة المحاولة'),
              ),
            ] else if (_release != null) ...[
              Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(16),
                  color: NaqaaColors.emerald.withValues(alpha: isDark ? 0.18 : 0.08),
                  border: Border.all(
                    color: NaqaaColors.gold.withValues(alpha: 0.35),
                  ),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          hasUpdate
                              ? 'إصدار جديد متاح: v${_release!.version}'
                              : 'أنت تستخدم أحدث إصدار (v${_release!.version}) ✓',
                          style: TextStyle(
                            fontSize: 13.5,
                            fontWeight: FontWeight.w800,
                            color: hasUpdate
                                ? NaqaaColors.goldAdaptive(context)
                                : NaqaaColors.emeraldAdaptive(context),
                          ),
                        ),
                        if (_asset != null && _asset!.sizeBytes > 0)
                          Text(
                            _fmtMb(_asset!.sizeBytes),
                            style: TextStyle(
                              fontSize: 11.5,
                              fontWeight: FontWeight.w700,
                              color: NaqaaColors.mutedAdaptive(context),
                            ),
                          ),
                      ],
                    ),
                    if (_release!.notes.isNotEmpty) ...[
                      const SizedBox(height: 8),
                      Text(
                        _release!.notes,
                        maxLines: 5,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontSize: 12, height: 1.5),
                      ),
                    ],
                  ],
                ),
              ),
              if (_downloading) ...[
                const SizedBox(height: 14),
                LuminousLightStrip(progress: _progress, height: 6),
                const SizedBox(height: 8),
                Text(
                  'جاري التنزيل (${(_progress * 100).round()}%)${_totBytes > 0 ? ' · ${_fmtMb(_rxBytes)} / ${_fmtMb(_totBytes)}' : ''}',
                  textAlign: TextAlign.center,
                  style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                ),
              ],
              if (_statusMsg.isNotEmpty && !_downloading) ...[
                const SizedBox(height: 10),
                Text(
                  _statusMsg,
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                    color: NaqaaColors.emeraldAdaptive(context),
                  ),
                ),
              ],
              const SizedBox(height: 14),
              if (_downloadedPath != null)
                FilledButton.icon(
                  onPressed: () => _triggerInstall(_downloadedPath!),
                  icon: const Icon(Icons.install_mobile_rounded),
                  label: const Text('تثبيت الحزمة المحمّلة فوق النسخة الحالية'),
                )
              else if (GithubInAppUpdater.supportsInAppDownload && _asset != null)
                FilledButton.icon(
                  onPressed: _downloading ? null : _downloadAndInstall,
                  icon: const Icon(Icons.system_update_rounded),
                  label: Text(
                    hasUpdate ? 'تنزيل وتثبيت التحديث داخلياً' : 'إعادة تثبيت النسخة الحالية',
                  ),
                )
              else if (_release!.htmlUrl.isNotEmpty)
                OutlinedButton.icon(
                  onPressed: () => widget.state.openExternalUrl(_release!.htmlUrl),
                  icon: const Icon(Icons.open_in_new_rounded),
                  label: const Text('فتح صفحة الإصدار'),
                ),
            ],
          ],
        ),
      ),
    );
  }
}
