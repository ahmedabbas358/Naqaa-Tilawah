import 'package:flutter/material.dart';

class NaqaaColors {
  // Brand Emerald & Gold palette aligned with the Naqaa Tilawah visual identity
  static const Color deepForest = Color(0xFF061B14);
  static const Color darkCard = Color(0xFF0B291E);
  static const Color darkSurface = Color(0xFF103729);
  static const Color emerald = Color(0xFF127A54);
  static const Color emeraldBright = Color(0xFF1CA675);
  static const Color gold = Color(0xFFD4AF37);
  static const Color goldSoft = Color(0xFFE7CA6B);
  static const Color creamBg = Color(0xFFF6F4EC);
  static const Color creamCard = Color(0xFFFFFFFF);
  static const Color creamSoft = Color(0xFFEDE9DC);
  static const Color textDark = Color(0xFF102A20);
  static const Color textMutedLight = Color(0xFF5C776C);
  static const Color textLight = Color(0xFFF5F3EA);
  static const Color textMutedDark = Color(0xFF9AC2B0);
  static const Color danger = Color(0xFFD9534F);
  static const Color warning = Color(0xFFE6A23C);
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
          fontWeight: FontWeight.w700,
          color: NaqaaColors.textDark,
        ),
      ),
      cardTheme: CardThemeData(
        color: NaqaaColors.creamCard,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: BorderSide(color: NaqaaColors.emerald.withValues(alpha: 0.12)),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: NaqaaColors.creamSoft.withValues(alpha: 0.55),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: NaqaaColors.emerald.withValues(alpha: 0.2)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: NaqaaColors.emerald.withValues(alpha: 0.18)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: NaqaaColors.gold, width: 1.5),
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
          borderRadius: BorderRadius.circular(20),
          side: BorderSide(color: NaqaaColors.emeraldBright.withValues(alpha: 0.2)),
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
