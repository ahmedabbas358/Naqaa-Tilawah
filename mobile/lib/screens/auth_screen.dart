import 'package:flutter/material.dart';
import '../core/app_state.dart';
import '../core/theme.dart';
import '../widgets/cinematic_effects.dart';
import '../widgets/islamic_patterns.dart';

class AuthScreen extends StatefulWidget {
  final NaqaaAppState state;
  const AuthScreen({super.key, required this.state});

  @override
  State<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends State<AuthScreen> {
  bool _isRegister = false;
  bool _showServerBox = false;
  bool _busy = false;
  String _error = '';

  final _nameCtrl = TextEditingController();
  final _emailCtrl = TextEditingController();
  final _passCtrl = TextEditingController();
  late final TextEditingController _serverCtrl;

  @override
  void initState() {
    super.initState();
    _serverCtrl = TextEditingController(text: widget.state.api.baseUrl);
  }

  Future<void> _submit() async {
    setState(() {
      _error = '';
      _busy = true;
    });
    try {
      if (_showServerBox && _serverCtrl.text.trim().isNotEmpty) {
        await widget.state.setServerUrl(_serverCtrl.text.trim());
      }
      if (_isRegister) {
        await widget.state.register(
          _nameCtrl.text.trim(),
          _emailCtrl.text.trim(),
          _passCtrl.text,
        );
      } else {
        await widget.state.login(_emailCtrl.text.trim(), _passCtrl.text);
      }
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _guest() async {
    setState(() {
      _error = '';
      _busy = true;
    });
    try {
      if (_showServerBox && _serverCtrl.text.trim().isNotEmpty) {
        await widget.state.setServerUrl(_serverCtrl.text.trim());
      }
      await widget.state.loginAsGuest();
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final allowGuest = widget.state.remoteConfig.guestEnabled;
    return Scaffold(
      body: CinematicAuroraBackdrop(
        forceDark: true,
        child: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(24),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: Column(
                  children: [
                    const StaggeredReveal(
                      index: 0,
                      child: NaqaaLogoBadge(size: 86),
                    ),
                    const SizedBox(height: 16),
                    StaggeredReveal(
                      index: 1,
                      child: Column(
                        children: [
                          Text(
                            _isRegister ? 'إنشاء حساب جديد' : 'مرحباً بك في نقاء التلاوة',
                            style: const TextStyle(
                              color: Colors.white,
                              fontSize: 22,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                          const SizedBox(height: 4),
                          const Text(
                            'سجّل لحفظ مكتبتك وإعداداتك عبر كل الأجهزة',
                            style: TextStyle(color: NaqaaColors.textMutedDark, fontSize: 13),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 24),
                    StaggeredReveal(
                      index: 2,
                      child: Container(
                        padding: const EdgeInsets.all(22),
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(26),
                          gradient: LinearGradient(
                            begin: Alignment.topRight,
                            end: Alignment.bottomLeft,
                            colors: [
                              NaqaaColors.darkSurface.withValues(alpha: 0.9),
                              NaqaaColors.darkCard.withValues(alpha: 0.96),
                            ],
                          ),
                          border: Border.all(
                            color: NaqaaColors.gold.withValues(alpha: 0.28),
                          ),
                          boxShadow: [
                            BoxShadow(
                              color: Colors.black.withValues(alpha: 0.35),
                              blurRadius: 24,
                            ),
                          ],
                        ),
                        child: Column(
                          children: [
                            AnimatedSize(
                              duration: const Duration(milliseconds: 240),
                              curve: Curves.easeOutCubic,
                              child: _isRegister
                                  ? Padding(
                                      padding: const EdgeInsets.only(bottom: 12),
                                      child: TextField(
                                        controller: _nameCtrl,
                                        style: const TextStyle(color: Colors.white),
                                        decoration: const InputDecoration(
                                          labelText: 'الاسم',
                                          prefixIcon: Icon(Icons.person_outline),
                                        ),
                                      ),
                                    )
                                  : const SizedBox.shrink(),
                            ),
                            TextField(
                              controller: _emailCtrl,
                              keyboardType: TextInputType.emailAddress,
                              style: const TextStyle(color: Colors.white),
                              decoration: const InputDecoration(
                                labelText: 'البريد الإلكتروني',
                                prefixIcon: Icon(Icons.email_outlined),
                              ),
                            ),
                            const SizedBox(height: 12),
                            TextField(
                              controller: _passCtrl,
                              obscureText: true,
                              style: const TextStyle(color: Colors.white),
                              decoration: const InputDecoration(
                                labelText: 'كلمة المرور',
                                prefixIcon: Icon(Icons.lock_outline),
                              ),
                            ),
                            if (_error.isNotEmpty) ...[
                              const SizedBox(height: 12),
                              Container(
                                width: double.infinity,
                                padding: const EdgeInsets.all(10),
                                decoration: BoxDecoration(
                                  color: NaqaaColors.danger.withValues(alpha: 0.16),
                                  borderRadius: BorderRadius.circular(12),
                                ),
                                child: Text(
                                  _error,
                                  style: const TextStyle(color: Color(0xFFFFB4B0), fontSize: 12),
                                ),
                              ),
                            ],
                            const SizedBox(height: 18),
                            CinematicTapScale(
                              onTap: _busy ? null : _submit,
                              child: Container(
                                width: double.infinity,
                                height: 50,
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(14),
                                  gradient: const LinearGradient(
                                    colors: [NaqaaColors.emeraldBright, NaqaaColors.emerald],
                                  ),
                                ),
                                child: Center(
                                  child: Text(
                                    _busy
                                        ? 'جاري الاتصال...'
                                        : (_isRegister ? 'إنشاء الحساب' : 'تسجيل الدخول'),
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w800,
                                      fontSize: 15,
                                      color: Colors.white,
                                    ),
                                  ),
                                ),
                              ),
                            ),
                            const SizedBox(height: 10),
                            TextButton(
                              onPressed: () => setState(() {
                                _isRegister = !_isRegister;
                                _error = '';
                              }),
                              child: Text(
                                _isRegister
                                    ? 'لديك حساب؟ تسجيل الدخول'
                                    : 'جديد هنا؟ إنشاء حساب مجاني',
                                style: const TextStyle(color: NaqaaColors.goldSoft),
                              ),
                            ),
                            if (allowGuest) ...[
                              const Divider(color: Colors.white12),
                              SizedBox(
                                width: double.infinity,
                                child: OutlinedButton.icon(
                                  style: OutlinedButton.styleFrom(
                                    foregroundColor: Colors.white,
                                    side: BorderSide(
                                        color: NaqaaColors.gold.withValues(alpha: 0.35)),
                                    padding: const EdgeInsets.symmetric(vertical: 12),
                                    shape: RoundedRectangleBorder(
                                      borderRadius: BorderRadius.circular(14),
                                    ),
                                  ),
                                  onPressed: _busy ? null : _guest,
                                  icon: const Icon(Icons.flash_on, color: NaqaaColors.gold),
                                  label: const Text('متابعة كزائر سريع'),
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 14),
                    TextButton.icon(
                      onPressed: () => setState(() => _showServerBox = !_showServerBox),
                      icon: const Icon(Icons.dns_outlined,
                          size: 16, color: NaqaaColors.textMutedDark),
                      label: const Text(
                        'عنوان خادم التحكم (Vercel / محلي)',
                        style: TextStyle(color: NaqaaColors.textMutedDark, fontSize: 12),
                      ),
                    ),
                    if (_showServerBox)
                      Padding(
                        padding: const EdgeInsets.only(top: 6),
                        child: TextField(
                          controller: _serverCtrl,
                          style: const TextStyle(color: Colors.white, fontSize: 12),
                          decoration: const InputDecoration(
                            hintText: 'https://your-project.vercel.app',
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
