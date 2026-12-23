import 'package:flutter/material.dart';

class NaqaaColors {
  // Royal Haramain Sanctuary & Sovereign Champagne Gold palette
  static const Color deepForest = Color(0xFF03120D);
  static const Color darkCard = Color(0xFF082219);
  static const Color darkSurface = Color(0xFF0D2F23);
  static const Color darkElevated = Color(0xFF123C2D);
  static const Color emerald = Color(0xFF0F7751);
  static const Color emeraldBright = Color(0xFF1DB983);
  static const Color emeraldMint = Color(0xFF4CE0A8);
  static const Color gold = Color(0xFFDFB953);
  static const Color goldSoft = Color(0xFFF4DF9B);
  static const Color goldBronze = Color(0xFF9A7218);
  static const Color creamBg = Color(0xFFF7F4EC);
  static const Color creamCard = Color(0xFFFFFFFF);
  static const Color creamSoft = Color(0xFFECE6D6);
  static const Color textDark = Color(0xFF0D241B);
  static const Color textMutedLight = Color(0xFF536E62);
  static const Color textLight = Color(0xFFF7F4EC);
  static const Color textMutedDark = Color(0xFF97BEB0);
  static const Color danger = Color(0xFFE0524E);
  static const Color warning = Color(0xFFF0B449);
  static const Color info = Color(0xFF4FB6D6);

  static const LinearGradient heroGradient = LinearGradient(
    begin: Alignment.topRight,
    end: Alignment.bottomLeft,
    colors: [Color(0xFF18885E), Color(0xFF0B3C2B), Color(0xFF041911)],
  );

  static const LinearGradient actionGradient = LinearGradient(
    begin: Alignment.centerRight,
    end: Alignment.centerLeft,
    colors: [emeraldBright, emerald],
  );

  static const LinearGradient goldGradient = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [goldSoft, gold, goldBronze],
  );

  static const Color royalGlassGradientTop = Color(0xFF0E3A2B);

  static bool isDarkCtx(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark;

  /// High-contrast gold text/icon color that stays crisp on both dark emerald & warm ivory surfaces.
  static Color goldAdaptive(BuildContext context) =>
      isDarkCtx(context) ? goldSoft : goldBronze;

  /// High-contrast emerald accent for text/badges across Dark & Light modes.
  static Color emeraldAdaptive(BuildContext context) =>
      isDarkCtx(context) ? emeraldMint : emerald;

  /// High-contrast secondary text color across Dark & Light modes.
  static Color mutedAdaptive(BuildContext context) =>
      isDarkCtx(context) ? textMutedDark : textMutedLight;

  static Color trackBgAdaptive(BuildContext context) => isDarkCtx(context)
      ? Colors.white.withValues(alpha: 0.12)
      : emerald.withValues(alpha: 0.14);

  static const LinearGradient royalGlassGradient = LinearGradient(
    begin: Alignment.topRight,
    end: Alignment.bottomLeft,
    colors: [Color(0xFF0E3A2B), Color(0xFF072219), Color(0xFF04140E)],
  );
}

class NaqaaTheme {
  static ThemeData light() {
    const scheme = ColorScheme.light(
      primary: NaqaaColors.emerald,
      secondary: NaqaaColors.gold,
      surface: NaqaaColors.creamCard,
      onPrimary: Colors.white,
      onSurface: NaqaaColors.textDark,
      error: NaqaaColors.danger,
    );
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.light,
      colorScheme: scheme,
      scaffoldBackgroundColor: NaqaaColors.creamBg,
      fontFamily: 'Cairo',
      appBarTheme: const AppBarTheme(
        backgroundColor: Colors.transparent,
        elevation: 0,
        centerTitle: true,
        foregroundColor: NaqaaColors.textDark,
        titleTextStyle: TextStyle(
          fontFamily: 'Cairo',
          fontSize: 18,
          fontWeight: FontWeight.w800,
          color: NaqaaColors.textDark,
        ),
      ),
      cardTheme: CardThemeData(
        color: NaqaaColors.creamCard,
        elevation: 1.5,
        shadowColor: const Color(0xFF0F3B2B).withValues(alpha: 0.08),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(22),
          side: BorderSide(color: NaqaaColors.goldBronze.withValues(alpha: 0.24)),
        ),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: NaqaaColors.creamSoft.withValues(alpha: 0.65),
        selectedColor: NaqaaColors.emerald.withValues(alpha: 0.16),
        side: BorderSide(color: NaqaaColors.goldBronze.withValues(alpha: 0.25)),
        labelStyle: const TextStyle(
          fontFamily: 'Cairo',
          fontSize: 12,
          fontWeight: FontWeight.w700,
          color: NaqaaColors.textDark,
        ),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
      dividerTheme: DividerThemeData(
        color: NaqaaColors.goldBronze.withValues(alpha: 0.14),
        thickness: 1,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: NaqaaColors.emerald,
          foregroundColor: Colors.white,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
          textStyle: const TextStyle(fontFamily: 'Cairo', fontWeight: FontWeight.w700),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: NaqaaColors.emerald,
          side: BorderSide(color: NaqaaColors.emerald.withValues(alpha: 0.35)),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
          textStyle: const TextStyle(fontFamily: 'Cairo', fontWeight: FontWeight.w700),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        backgroundColor: NaqaaColors.darkCard,
        contentTextStyle: const TextStyle(fontFamily: 'Cairo', color: NaqaaColors.textLight),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.32)),
        ),
      ),
      bottomSheetTheme: const BottomSheetThemeData(
        backgroundColor: NaqaaColors.creamCard,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(26)),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: Colors.white,
        labelStyle: const TextStyle(color: NaqaaColors.textMutedLight, fontWeight: FontWeight.w600),
        hintStyle: TextStyle(color: NaqaaColors.textMutedLight.withValues(alpha: 0.72)),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: NaqaaColors.emerald.withValues(alpha: 0.24)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: NaqaaColors.emerald.withValues(alpha: 0.22)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: NaqaaColors.emerald, width: 1.6),
        ),
      ),
    );
  }

  static ThemeData dark() {
    const scheme = ColorScheme.dark(
      primary: NaqaaColors.emeraldBright,
      secondary: NaqaaColors.gold,
      surface: NaqaaColors.darkCard,
      onPrimary: Colors.white,
      onSurface: NaqaaColors.textLight,
      error: NaqaaColors.danger,
    );
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      colorScheme: scheme,
      scaffoldBackgroundColor: NaqaaColors.deepForest,
      fontFamily: 'Cairo',
      appBarTheme: const AppBarTheme(
        backgroundColor: Colors.transparent,
        elevation: 0,
        centerTitle: true,
        foregroundColor: NaqaaColors.textLight,
        titleTextStyle: TextStyle(
          fontFamily: 'Cairo',
          fontSize: 18,
          fontWeight: FontWeight.w700,
          color: NaqaaColors.textLight,
        ),
      ),
      cardTheme: CardThemeData(
        color: NaqaaColors.darkCard,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(22),
          side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.18)),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: NaqaaColors.emeraldBright,
          foregroundColor: Colors.white,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
          textStyle: const TextStyle(fontFamily: 'Cairo', fontWeight: FontWeight.w700),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: NaqaaColors.goldSoft,
          side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.32)),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
          textStyle: const TextStyle(fontFamily: 'Cairo', fontWeight: FontWeight.w700),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        backgroundColor: NaqaaColors.darkElevated,
        contentTextStyle: const TextStyle(fontFamily: 'Cairo', color: NaqaaColors.textLight),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.38)),
        ),
      ),
      bottomSheetTheme: const BottomSheetThemeData(
        backgroundColor: NaqaaColors.darkCard,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(26)),
        ),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: NaqaaColors.darkCard,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(22),
          side: BorderSide(color: NaqaaColors.gold.withValues(alpha: 0.28)),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: NaqaaColors.darkSurface,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: NaqaaColors.emeraldBright.withValues(alpha: 0.25)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: NaqaaColors.emeraldBright.withValues(alpha: 0.25)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: NaqaaColors.gold, width: 1.5),
        ),
      ),
    );
  }
}
