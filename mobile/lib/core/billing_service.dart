import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:in_app_purchase/in_app_purchase.dart';
import 'models.dart';
import 'security_shield.dart';

typedef StoreVerifyCallback = Future<String> Function({
  required String platform,
  required String productId,
  required String purchaseToken,
  required String receiptData,
  required String transactionId,
  required bool isSubscription,
});

/// Store Billing Controller for Google Play Billing (Android) and App StoreKit (iOS).
///
/// Strictly remains inert/disabled whenever `paymentsFrozen` is true OR the
/// remote admin toggle (`google_play_enabled` / `apple_iap_enabled`) is OFF,
/// guaranteeing zero unintended billing flows prior to official store release.
class NaqaaStoreBilling {
  StreamSubscription<List<PurchaseDetails>>? _sub;
  bool _initialized = false;
  void Function(String msg, {bool isError})? onStatusMessage;

  bool get isSupportedStorePlatform {
    if (kIsWeb) return false;
    return defaultTargetPlatform == TargetPlatform.android ||
        defaultTargetPlatform == TargetPlatform.iOS;
  }

  bool isEnabledByRemoteConfig(RemoteAppConfig cfg) {
    if (cfg.paymentsFrozen) return false;
    if (!isSupportedStorePlatform) return false;
    if (defaultTargetPlatform == TargetPlatform.android) {
      return cfg.googlePlayEnabled;
    }
    if (defaultTargetPlatform == TargetPlatform.iOS) {
      return cfg.appleIapEnabled;
    }
    return false;
  }

  void ensureListening(StoreVerifyCallback onVerify, RemoteAppConfig cfg) {
    if (_initialized || !isEnabledByRemoteConfig(cfg)) return;
    _initialized = true;
    try {
      _sub = InAppPurchase.instance.purchaseStream.listen(
        (purchases) async {
          for (final p in purchases) {
            await _handlePurchaseUpdate(p, onVerify);
          }
        },
        onError: (Object err) {
          onStatusMessage?.call(
            NaqaaSecurityShield.redactError(err),
            isError: true,
          );
        },
      );
    } catch (_) {
      _initialized = false;
    }
  }

  Future<void> _handlePurchaseUpdate(
    PurchaseDetails p,
    StoreVerifyCallback onVerify,
  ) async {
    try {
      if (p.status == PurchaseStatus.error) {
        final rawErr = p.error?.message ?? '';
        onStatusMessage?.call(
          rawErr.isEmpty
              ? 'تعذر إتمام عملية الدفع من المتجر.'
              : NaqaaSecurityShield.redactError(rawErr),
          isError: true,
        );
      } else if (p.status == PurchaseStatus.canceled) {
        onStatusMessage?.call('تم إلغاء عملية الدفع.', isError: true);
      } else if (p.status == PurchaseStatus.purchased ||
          p.status == PurchaseStatus.restored) {
        final plat =
            defaultTargetPlatform == TargetPlatform.iOS ? 'ios' : 'android';
        final token = p.verificationData.serverVerificationData;
        final isSub = !p.productID.toLowerCase().contains('lifetime');
        final msg = await onVerify(
          platform: plat,
          productId: p.productID,
          purchaseToken: plat == 'android' ? token : '',
          receiptData: plat == 'ios' ? token : '',
          transactionId: p.purchaseID ?? '',
          isSubscription: isSub,
        );
        onStatusMessage?.call(msg, isError: false);
      }
    } catch (e) {
      onStatusMessage?.call(
        NaqaaSecurityShield.redactError(e),
        isError: true,
      );
    } finally {
      if (p.pendingCompletePurchase) {
        try {
          await InAppPurchase.instance.completePurchase(p);
        } catch (_) {}
      }
    }
  }

  Future<void> purchaseTier(
    String tier,
    RemoteAppConfig cfg,
    StoreVerifyCallback onVerify,
  ) async {
    if (cfg.paymentsFrozen) {
      throw Exception('المدفوعات مجمدة مؤقتاً من لوحة الإدارة.');
    }
    if (!isEnabledByRemoteConfig(cfg)) {
      throw Exception('بوابة الدفع عبر المتجر مغلقة حالياً من لوحة الإدارة حتى النشر.');
    }
    ensureListening(onVerify, cfg);

    final bool available = await InAppPurchase.instance.isAvailable();
    if (!available) {
      throw Exception('خدمات الدفع الخاصة بالمتجر غير متوفرة على هذا الجهاز حالياً.');
    }

    final sku = defaultTargetPlatform == TargetPlatform.iOS
        ? cfg.appleSkuForTier(tier)
        : cfg.googlePlaySkuForTier(tier);
    if (sku.isEmpty) {
      throw Exception('لم يتم ضبط معرّف الباقة لهذه المنصة.');
    }

    final response = await InAppPurchase.instance.queryProductDetails({sku});
    if (response.productDetails.isEmpty) {
      throw Exception('الباقة ($sku) غير منشورة أو غير متاحة في متجر التطبيقات بعد.');
    }
    final param = PurchaseParam(productDetails: response.productDetails.first);
    final launched = await InAppPurchase.instance.buyNonConsumable(purchaseParam: param);
    if (!launched) {
      throw Exception('تعذر فتح نافذة الدفع في المتجر.');
    }
  }

  Future<void> restoreStorePurchases(
    RemoteAppConfig cfg,
    StoreVerifyCallback onVerify,
  ) async {
    if (!isEnabledByRemoteConfig(cfg)) return;
    ensureListening(onVerify, cfg);
    final available = await InAppPurchase.instance.isAvailable();
    if (available) {
      await InAppPurchase.instance.restorePurchases();
    }
  }

  void dispose() {
    _sub?.cancel();
    _sub = null;
    _initialized = false;
  }
}
