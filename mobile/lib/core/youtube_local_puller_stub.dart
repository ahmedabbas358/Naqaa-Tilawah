import 'dart:async';
import 'youtube_local_puller_types.dart';

class YoutubeLocalPuller {
  static bool get supportsLocalPull => false;
  static bool get supportsGenericMediaLocalPull => false;

  static Future<YoutubeVideoPreview?> previewMetadata(String rawUrl) async => null;

  static Future<void> cancelMetadata() async {}

  static Future<void> cancelPull() async {}

  static Future<PulledYoutubeAudio> pullAudio({
    required String url,
    int maxBytes = 120 * 1024 * 1024,
    void Function(double progress)? onProgress,
    void Function(String status)? onStatus,
  }) async {
    throw UnsupportedError(
      'السحب المحلي المباشر متاح عبر تطبيق الهاتف وسطح المكتب.',
    );
  }
}
