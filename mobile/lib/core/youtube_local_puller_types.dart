import 'dart:async';
import 'dart:typed_data';

class YoutubeUrlHelper {
  static final RegExp _ytHostRe = RegExp(
    r'(?:^|://|\.)(?:youtube\.com|youtu\.be|music\.youtube\.com|m\.youtube\.com)(?:/|$|\?)',
    caseSensitive: false,
  );

  static final List<RegExp> _idPatterns = [
    RegExp(r'(?:youtu\.be/)([a-zA-Z0-9_-]{11})'),
    RegExp(r'(?:youtube\.com/watch\?v=)([a-zA-Z0-9_-]{11})'),
    RegExp(r'(?:youtube\.com/embed/)([a-zA-Z0-9_-]{11})'),
    RegExp(r'(?:youtube\.com/shorts/)([a-zA-Z0-9_-]{11})'),
    RegExp(r'(?:youtube\.com/live/)([a-zA-Z0-9_-]{11})'),
    RegExp(r'[?&]v=([a-zA-Z0-9_-]{11})'),
  ];

  static bool isYoutubeUrl(String raw) => _ytHostRe.hasMatch(raw.trim());

  static String? extractVideoId(String raw) {
    final clean = raw.trim();
    for (final p in _idPatterns) {
      final m = p.firstMatch(clean);
      if (m != null && m.groupCount >= 1) {
        return m.group(1);
      }
    }
    return null;
  }
}

class PulledYoutubeAudio {
  final Stream<Uint8List> Function() openStream;
  final int totalBytes;
  final String filename;
  final String title;
  final String engineUsed;
  final Future<void> Function() cleanup;

  const PulledYoutubeAudio({
    required this.openStream,
    required this.totalBytes,
    required this.filename,
    required this.title,
    required this.engineUsed,
    required this.cleanup,
  });
}
