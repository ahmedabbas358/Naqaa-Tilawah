class OfflineAudioCache {
  static bool get isSupported => false;

  static Future<String?> findExistingLocalPath(String jobId, String filename) async => null;

  static Future<Set<String>> listCachedJobIds() async => <String>{};

  static Future<String> downloadFile({
    required String url,
    required String jobId,
    required String filename,
    void Function(double fraction)? onProgress,
  }) async {
    throw UnsupportedError('التخزين المحلي أوفلاين متاح في تطبيقات الجهاز وليس المتصفح.');
  }

  static Future<void> removeJob(String jobId) async {}

  static Future<void> clearAll() async {}
}
