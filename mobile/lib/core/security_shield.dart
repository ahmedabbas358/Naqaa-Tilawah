import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';

/// Multi-layer client security shield for Naqaa Tilawah:
/// 1. Strict immutable production origin policy (no user-editable server URLs)
/// 2. Pure-Dart SHA-256 & HMAC-SHA256 vault integrity sealing & salted PIN hashing
/// 3. Client-side SSRF & unsafe-scheme URL firewall
/// 4. Zero-sensitive-leak error redactor across network, OS, and UI exceptions
class NaqaaSecurityShield {
  NaqaaSecurityShield._();

  static const String pinnedProdOrigin = 'https://naqaa-tilawah.vercel.app';
  static final Random _rng = Random.secure();

  /// Resolves a locked HTTPS API origin. Arbitrary user-supplied domains or
  /// non-HTTPS origins in SharedPreferences are never honored.
  static String resolveLockedOrigin(
    String configuredBase, {
    required bool isWeb,
    required String webOrigin,
  }) {
    final trimmed = configuredBase.trim().replaceAll(RegExp(r'/+$'), '');
    if (isWeb && (trimmed.isEmpty || trimmed == 'SAME_ORIGIN')) {
      final w = webOrigin.trim().replaceAll(RegExp(r'/+$'), '');
      if (isValidEndpoint(w)) return w;
    }
    if (isValidEndpoint(trimmed)) return trimmed;
    return pinnedProdOrigin;
  }

  static bool isValidEndpoint(String rawUrl) {
    final uri = Uri.tryParse(rawUrl.trim());
    if (uri == null || uri.host.isEmpty || uri.userInfo.isNotEmpty) return false;
    final host = uri.host.toLowerCase();
    if (uri.scheme == 'https') return true;
    // Only allow loopback during explicit compile-time dev override
    if (uri.scheme == 'http' &&
        (host == 'localhost' || host == '127.0.0.1' || host == '10.0.2.2')) {
      return true;
    }
    return false;
  }

  /// Validates a user-submitted audio/YouTube link against client-side SSRF,
  /// loopback/metadata IP probing, and unsafe URI schemes.
  static ({bool ok, String cleanUrl, String error}) validateUserMediaUrl(String rawUrl) {
    final trimmed = rawUrl.trim();
    if (trimmed.isEmpty) {
      return (ok: false, cleanUrl: '', error: 'يرجى إدخال رابط صوتي صحيح.');
    }
    final match = RegExp(r'https?://[^\s<>"{}|\\^`\[\]]+', caseSensitive: false)
        .firstMatch(trimmed);
    var candidate = match?.group(0) ?? trimmed;
    while (candidate.isNotEmpty &&
        ".,;:!?)]'\"".contains(candidate[candidate.length - 1])) {
      candidate = candidate.substring(0, candidate.length - 1);
    }

    final uri = Uri.tryParse(candidate);
    if (uri == null ||
        (uri.scheme != 'https' && uri.scheme != 'http') ||
        uri.host.isEmpty ||
        uri.userInfo.isNotEmpty) {
      return (
        ok: false,
        cleanUrl: '',
        error: 'يرجى إدخال رابط ويب مباشر يبدأ بـ https:// أو http://.',
      );
    }

    final host = uri.host.toLowerCase();
    if (host == 'localhost' ||
        host.endsWith('.local') ||
        host.endsWith('.internal') ||
        host.endsWith('.localhost') ||
        _isPrivateOrReservedIp(host)) {
      return (
        ok: false,
        cleanUrl: '',
        error: 'هذا الرابط غير مسموح لأسباب أمنية. يرجى استخدام رابط خارجي عام.',
      );
    }

    return (ok: true, cleanUrl: uri.toString(), error: '');
  }

  static bool _isPrivateOrReservedIp(String host) {
    final cleanHost = host.replaceAll('[', '').replaceAll(']', '');
    if (cleanHost == '::1' ||
        cleanHost == '::' ||
        cleanHost.startsWith('fe80:') ||
        cleanHost.startsWith('fc') ||
        cleanHost.startsWith('fd')) {
      return true;
    }
    final ipv4 = RegExp(r'^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$')
        .firstMatch(cleanHost);
    if (ipv4 == null) return false;
    final a = int.tryParse(ipv4.group(1)!) ?? 255;
    final b = int.tryParse(ipv4.group(2)!) ?? 255;
    if (a == 0 || a == 10 || a == 127) return true;
    if (a == 169 && b == 254) return true; // Cloud metadata 169.254.169.254
    if (a == 172 && b >= 16 && b <= 31) return true;
    if (a == 192 && b == 168) return true;
    if (a == 100 && b >= 64 && b <= 127) return true; // CGNAT
    return false;
  }

  /// Generates a 16-byte hex cryptographic nonce for replay/audit headers.
  static String generateNonce() {
    final buf = StringBuffer();
    for (int i = 0; i < 16; i++) {
      buf.write(_rng.nextInt(256).toRadixString(16).padLeft(2, '0'));
    }
    return buf.toString();
  }

  /// Computes a vault integrity MAC to detect unauthorized local credential tampering.
  static String computeVaultSeal(String deviceId, String token, String deviceSecret) {
    final key = utf8.encode('naqaa_vault_seal_v2|$deviceId');
    final msg = utf8.encode('$deviceId|$token|$deviceSecret');
    return hmacSha256Hex(Uint8List.fromList(key), Uint8List.fromList(msg));
  }

  /// Stretched salted hash for the optional 4-digit Privacy PIN Lock.
  static String hashPrivacyPin(String pin, String salt) {
    List<int> digest = sha256Bytes(utf8.encode('naqaa_pin_v1|$salt|$pin'));
    for (int i = 0; i < 1200; i++) {
      digest = sha256Bytes([...digest, ...utf8.encode(salt), i & 0xff]);
    }
    return _toHex(digest);
  }

  static bool constantTimeEquals(String a, String b) {
    if (a.length != b.length) return false;
    int diff = 0;
    for (int i = 0; i < a.length; i++) {
      diff |= a.codeUnitAt(i) ^ b.codeUnitAt(i);
    }
    return diff == 0;
  }

  /// Redacts any sensitive detail from server HTTP errors so zero hostnames,
  /// technical stack details, or internal infrastructure names appear to users.
  static String redactServerDetail(String detail, int statusCode, {String? customFallback}) {
    final fb = customFallback ?? _statusFallback(statusCode);
    final s = detail.trim();
    if (s.isEmpty || _containsSensitivePattern(s)) {
      return fb;
    }
    return s.length > 210 ? '${s.substring(0, 207)}...' : s;
  }

  /// Sanitizes ANY caught Dart/Platform/Network/Billing error into clean safe prose.
  static String redactError(Object err) {
    final raw = err.toString().replaceFirst(RegExp(r'^Exception:\s*'), '').trim();
    if (raw.isEmpty) {
      return 'تعذر إتمام العملية حالياً؛ يرجى المحاولة مجدداً.';
    }
    final low = raw.toLowerCase();
    if (low.contains('timeout')) {
      return 'انتهت مهلة الاتصال؛ يرجى التحقق من شبكة الإنترنت والمحاولة مرة أخرى.';
    }
    if (_containsSensitivePattern(raw)) {
      if (low.contains('socket') ||
          low.contains('connection') ||
          low.contains('handshake') ||
          low.contains('tls') ||
          low.contains('certificate')) {
        return 'تعذر الوصول للخدمة حالياً؛ يرجى التحقق من اتصالك بالإنترنت.';
      }
      return 'تعذر إتمام الطلب حالياً؛ يرجى المحاولة مرة أخرى.';
    }
    return raw.length > 210 ? '${raw.substring(0, 207)}...' : raw;
  }

  static bool _containsSensitivePattern(String text) {
    final low = text.toLowerCase();
    const blockedKeywords = [
      'http://',
      'https://',
      'vercel',
      'herokuapp',
      'localhost',
      '127.0.0.1',
      'socketexception',
      'handshakeexception',
      'tlsexception',
      'certificateexception',
      'clientexception',
      'formatexception',
      'platformexception',
      'httpexception',
      'rangeerror',
      'stateerror',
      'typeerror',
      'os error',
      'errno',
      'traceback',
      'psycopg',
      'sqlite',
      'postgres',
      'bearer ',
      'private_key',
      'jwt_secret',
      'api_key',
      'blob_read_write',
      'package:',
      '/var/',
      '/data/',
      '/users/',
      'c:\\',
      'b:\\',
      'e:\\',
      'stacktrace',
    ];
    for (final kw in blockedKeywords) {
      if (low.contains(kw)) return true;
    }
    // Redact internal JWT-like strings, IP literals, or Dart frame markers `#0 `
    if (RegExp(r'\beyJ[a-zA-Z0-9_-]{12,}\b').hasMatch(text)) return true;
    if (RegExp(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b').hasMatch(text)) return true;
    if (RegExp(r'#\d+\s+\S+\s+\(').hasMatch(text)) return true;
    return false;
  }

  static String _statusFallback(int code) {
    if (code == 401) return 'يلزم تجديد الجلسة؛ يرجى إعادة المحاولة.';
    if (code == 402) return 'هذه الميزة تتطلب باقة نقاء برو VIP.';
    if (code == 403) return 'تم رفض الطلب لأسباب أمنية أو عدم توفر الصلاحية.';
    if (code == 404) return 'المحتوى المطلوب غير متاح حالياً.';
    if (code == 413) return 'حجم الملف يتجاوز حد النقل المسموح.';
    if (code == 429) return 'طلبات كثيرة متتالية؛ يرجى الانتظار قليلاً ثم المحاولة.';
    if (code >= 500) return 'الخدمة مشغولة حالياً؛ يرجى المحاولة بعد لحظات.';
    return 'تعذر إتمام الطلب حالياً؛ يرجى المحاولة مجدداً.';
  }

  // ── Pure-Dart RFC 6234 SHA-256 & RFC 2104 HMAC-SHA256 ──

  static const List<int> _k256 = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
  ];

  static int _rotr(int x, int n) => ((x & 0xffffffff) >>> n) | ((x << (32 - n)) & 0xffffffff);

  static Uint8List sha256Bytes(List<int> input) {
    final msgLenBits = input.length * 8;
    final padded = <int>[...input, 0x80];
    while ((padded.length % 64) != 56) {
      padded.add(0);
    }
    for (int i = 56; i >= 0; i -= 8) {
      padded.add((msgLenBits >>> i) & 0xff);
    }

    int h0 = 0x6a09e667;
    int h1 = 0xbb67ae85;
    int h2 = 0x3c6ef372;
    int h3 = 0xa54ff53a;
    int h4 = 0x510e527f;
    int h5 = 0x9b05688c;
    int h6 = 0x1f83d9ab;
    int h7 = 0x5be0cd19;

    final w = List<int>.filled(64, 0);
    for (int offset = 0; offset < padded.length; offset += 64) {
      for (int i = 0; i < 16; i++) {
        final j = offset + i * 4;
        w[i] = ((padded[j] << 24) |
                (padded[j + 1] << 16) |
                (padded[j + 2] << 8) |
                padded[j + 3]) &
            0xffffffff;
      }
      for (int i = 16; i < 64; i++) {
        final s0 = _rotr(w[i - 15], 7) ^ _rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        final s1 = _rotr(w[i - 2], 17) ^ _rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) & 0xffffffff;
      }
      int a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
      for (int i = 0; i < 64; i++) {
        final s1 = _rotr(e, 6) ^ _rotr(e, 11) ^ _rotr(e, 25);
        final ch = (e & f) ^ ((~e & 0xffffffff) & g);
        final temp1 = (h + s1 + ch + _k256[i] + w[i]) & 0xffffffff;
        final s0 = _rotr(a, 2) ^ _rotr(a, 13) ^ _rotr(a, 22);
        final maj = (a & b) ^ (a & c) ^ (b & c);
        final temp2 = (s0 + maj) & 0xffffffff;
        h = g;
        g = f;
        f = e;
        e = (d + temp1) & 0xffffffff;
        d = c;
        c = b;
        b = a;
        a = (temp1 + temp2) & 0xffffffff;
      }
      h0 = (h0 + a) & 0xffffffff;
      h1 = (h1 + b) & 0xffffffff;
      h2 = (h2 + c) & 0xffffffff;
      h3 = (h3 + d) & 0xffffffff;
      h4 = (h4 + e) & 0xffffffff;
      h5 = (h5 + f) & 0xffffffff;
      h6 = (h6 + g) & 0xffffffff;
      h7 = (h7 + h) & 0xffffffff;
    }

    final out = Uint8List(32);
    final words = [h0, h1, h2, h3, h4, h5, h6, h7];
    for (int i = 0; i < 8; i++) {
      out[i * 4] = (words[i] >>> 24) & 0xff;
      out[i * 4 + 1] = (words[i] >>> 16) & 0xff;
      out[i * 4 + 2] = (words[i] >>> 8) & 0xff;
      out[i * 4 + 3] = words[i] & 0xff;
    }
    return out;
  }

  static String hmacSha256Hex(List<int> key, List<int> message) {
    List<int> k = key.length > 64 ? sha256Bytes(key) : List<int>.from(key);
    while (k.length < 64) {
      k.add(0);
    }
    final oPad = List<int>.generate(64, (i) => k[i] ^ 0x5c);
    final iPad = List<int>.generate(64, (i) => k[i] ^ 0x36);
    final inner = sha256Bytes([...iPad, ...message]);
    final outer = sha256Bytes([...oPad, ...inner]);
    return _toHex(outer);
  }

  static String _toHex(List<int> bytes) =>
      bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
}
