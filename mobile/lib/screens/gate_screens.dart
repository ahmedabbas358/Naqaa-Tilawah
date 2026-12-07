import 'package:flutter/material.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/islamic_patterns.dart';

class RemoteGateScreen extends StatelessWidget {
  final IconData icon;
  final Color iconColor;
  final String title;
  final String message;
  final String buttonLabel;
  final VoidCallback onAction;
  final VoidCallback? onSecondary;
  final String secondaryLabel;

  const RemoteGateScreen({
    super.key,
    required this.icon,
    required this.iconColor,
    required this.title,
    required this.message,
    required this.buttonLabel,
    required this.onAction,
    this.onSecondary,
    this.secondaryLabel = '',
  });

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: CinematicAuroraBackdrop(
        forceDark: true,
        child: SafeArea(
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(28),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  const StaggeredReveal(index: 0, child: NaqaaLogoBadge(size: 80)),
                  const SizedBox(height: 28),
                  StaggeredReveal(
                    index: 1,
                    child: Container(
                      padding: const EdgeInsets.all(24),
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(24),
                        color: NaqaaColors.darkCard,
                        border: Border.all(color: iconColor.withValues(alpha: 0.45)),
                        boxShadow: [
                          BoxShadow(
                            color: iconColor.withValues(alpha: 0.14),
                            blurRadius: 24,
                          ),
                        ],
                      ),
                      child: Column(
                        children: [
                          Icon(icon, size: 52, color: iconColor),
                          const SizedBox(height: 14),
                          Text(
                            title,
                            textAlign: TextAlign.center,
                            style: const TextStyle(
                              color: Colors.white,
                              fontSize: 20,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                          const SizedBox(height: 10),
                          Text(
                            message,
                            textAlign: TextAlign.center,
                            style: const TextStyle(
                              color: NaqaaColors.textMutedDark,
                              fontSize: 14,
                              height: 1.6,
                            ),
                          ),
                          const SizedBox(height: 22),
                          SizedBox(
                            width: double.infinity,
                            height: 48,
                            child: FilledButton(
                              style: FilledButton.styleFrom(
                                backgroundColor: NaqaaColors.emeraldBright,
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(14),
                                ),
                              ),
                              onPressed: onAction,
                              child: Text(buttonLabel,
                                  style: const TextStyle(color: Colors.white)),
                            ),
                          ),
                          if (onSecondary != null) ...[
                            const SizedBox(height: 8),
                            TextButton(
                              onPressed: onSecondary,
                              child: Text(
                                secondaryLabel,
                                style: const TextStyle(color: NaqaaColors.goldSoft),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
