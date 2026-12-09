import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Cross-platform encrypted credential vault backed by:
/// - Android: Android KeyStore (RSA OAEP + AES-GCM)
/// - iOS / macOS: Keychain (`first_unlock_this_device`)
/// - Windows: DPAPI / Credential Vault
/// - Linux: libsecret keyring
/// - Web: WebCrypto AES-GCM IndexedDB
///
/// Falls back gracefully to an ephemeral in-memory map if the native plugin
/// channel is unavailable (such as headless unit/widget tests or locked
/// keyrings) without ever writing secrets back to plaintext SharedPreferences.
class NaqaaSecureStore {
  final FlutterSecureStorage _storage;
  final Map<String, String> _memoryFallback = <String, String>{};
  final bool useMemoryOnly;

  NaqaaSecureStore({
    FlutterSecureStorage? storage,
    this.useMemoryOnly = false,
  }) : _storage = storage ??
            const FlutterSecureStorage(
              aOptions: AndroidOptions(resetOnError: true),
              iOptions: IOSOptions(
                accessibility: KeychainAccessibility.first_unlock_this_device,
              ),
              mOptions: MacOsOptions(
                accessibility: KeychainAccessibility.first_unlock_this_device,
              ),
              wOptions: WindowsOptions(),
              lOptions: LinuxOptions(),
              webOptions: WebOptions(
                dbName: 'naqaa_secure_vault',
                publicKey: 'naqaa_tilawah_v1',
              ),
            );

  Future<String?> read(String key) async {
    if (useMemoryOnly) {
      return _memoryFallback[key];
    }
    try {
      final val = await _storage.read(key: key);
      if (val != null) return val;
      return _memoryFallback[key];
    } on MissingPluginException {
      return _memoryFallback[key];
    } on PlatformException {
      return _memoryFallback[key];
    } catch (_) {
      return _memoryFallback[key];
    }
  }

  Future<void> write(String key, String value) async {
    _memoryFallback[key] = value;
    if (useMemoryOnly) return;
    try {
      await _storage.write(key: key, value: value);
    } on MissingPluginException {
      // Headless widget test environment without platform channels
    } on PlatformException {
      // Keep ephemeral memory copy only; never downgrade to plaintext prefs
    } catch (_) {}
  }

  Future<void> delete(String key) async {
    _memoryFallback.remove(key);
    if (useMemoryOnly) return;
    try {
      await _storage.delete(key: key);
    } on MissingPluginException {
      // Headless widget test environment without platform channels
    } on PlatformException {
      // Ignore platform deletion errors
    } catch (_) {}
  }

  /// Reads [key] from encrypted storage, migrating any legacy plaintext value
  /// from [prefs] into the secure vault and immediately deleting the plaintext
  /// copy from [prefs].
  Future<String> readAndMigrate(SharedPreferences prefs, String key) async {
    final existingSecure = await read(key);
    final legacyPlain = prefs.getString(key);

    if (existingSecure != null && existingSecure.isNotEmpty) {
      if (prefs.containsKey(key)) {
        await prefs.remove(key);
      }
      return existingSecure;
    }

    if (legacyPlain != null && legacyPlain.isNotEmpty) {
      await write(key, legacyPlain);
      await prefs.remove(key);
      return legacyPlain;
    }

    if (prefs.containsKey(key)) {
      await prefs.remove(key);
    }
    return '';
  }
}
