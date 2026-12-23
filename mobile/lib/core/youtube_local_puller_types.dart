import 'dart:async';
import 'dart:typed_data';

class YoutubeUrlHelper {
  static final RegExp _urlRegex = RegExp(
    r'https?://[^\s<>"{}|\\^`\[\]]+',
    caseSensitive: false,
  );

  static final RegExp _ytHostRe = RegExp(
    r'(?:^|://|\.)(?:youtube\.com|youtu\.be|music\.youtube\.com|m\.youtube\.com|youtube-nocookie\.com)(?:/|$|\?)',
    caseSensitive: false,
  );

  static final List<RegExp> _idPatterns = [
    RegExp(r'(?:youtu\.be/)([a-zA-Z0-9_-]{11})'),
    RegExp(r'(?:youtube\.com/watch\?[^#]*\bv=)([a-zA-Z0-9_-]{11})'),
    RegExp(r'(?:youtube\.com/embed/)([a-zA-Z0-9_-]{11})'),
    RegExp(r'(?:youtube\.com/shorts/)([a-zA-Z0-9_-]{11})'),
    RegExp(r'(?:youtube\.com/live/)([a-zA-Z0-9_-]{11})'),
    RegExp(r'[?&]v=([a-zA-Z0-9_-]{11})'),
  ];

  static String? extractFirstUrl(String raw) {
    final m = _urlRegex.firstMatch(raw.trim());
    if (m == null) return null;
    var candidate = m.group(0) ?? '';
    while (candidate.isNotEmpty &&
        ".,;:!?)]'\"".contains(candidate[candidate.length - 1])) {
      candidate = candidate.substring(0, candidate.length - 1);
    }
    return candidate.startsWith('http') ? candidate : null;
  }

  static bool isYoutubeUrl(String raw) {
    final u = extractFirstUrl(raw) ?? raw.trim();
    return _ytHostRe.hasMatch(u);
  }

  static String? extractVideoId(String raw) {
    final clean = extractFirstUrl(raw) ?? raw.trim();
    for (final p in _idPatterns) {
      final m = p.firstMatch(clean);
      if (m != null && m.groupCount >= 1) {
        return m.group(1);
      }
    }
    return null;
  }

  /// Normalizes any shared YouTube URL (shorts, live, youtu.be, music, shared text)
  /// into a clean single-video canonical watch URL without tracking or playlist bloat.
  static String normalizeUrl(String raw) {
    final clean = extractFirstUrl(raw) ?? raw.trim();
    final id = extractVideoId(clean);
    if (id != null && isYoutubeUrl(clean)) {
      return 'https://www.youtube.com/watch?v=$id';
    }
    final uri = Uri.tryParse(clean);
    if (uri == null || !uri.hasScheme) return clean;
    const noisy = {
      'si',
      'pp',
      'fbclid',
      'igshid',
      'igsh',
      'utm_source',
      'utm_medium',
      'utm_campaign',
      'utm_content',
      'feature',
    };
    if (uri.queryParameters.isNotEmpty) {
      final filtered = Map<String, String>.fromEntries(
        uri.queryParameters.entries
            .where((e) => !noisy.contains(e.key.toLowerCase())),
      );
      return uri
          .replace(queryParameters: filtered.isEmpty ? null : filtered)
          .toString();
    }
    return clean;
  }
}

class YoutubeVideoPreview {
  final String videoId;
  final String title;
  final String author;
  final int durationSeconds;
  final String thumbnailUrl;
  final String normalizedUrl;

  const YoutubeVideoPreview({
    required this.videoId,
    required this.title,
    required this.author,
    required this.durationSeconds,
    required this.thumbnailUrl,
    required this.normalizedUrl,
  });

  String get formattedDuration {
    if (durationSeconds <= 0) return '--:--';
    final h = durationSeconds ~/ 3600;
    final m = (durationSeconds % 3600) ~/ 60;
    final s = durationSeconds % 60;
    if (h > 0) {
      return '${h.toString().padLeft(2, '0')}:${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
    }
    return '${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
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
