import 'dart:async';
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
  bool _awaitingOtp = false;
  bool _showServerBox = false;
  bool _obscurePassword = true;
  bool _busy = false;
  String _error = '';
  String _info = '';
  int _resendSec = 0;
  Timer? _resendTimer;

  final _nameCtrl = TextEditingController();
  final _emailCtrl = TextEditingController();
  final _passCtrl = TextEditingController();
  final _otpCtrl = TextEditingController();
  late final TextEditingController _serverCtrl;

  @override
  void initState() {
    super.initState();
    _serverCtrl = TextEditingController(text: widget.state.api.baseUrl);
  }

  @override
  void dispose() {
    _resendTimer?.cancel();
    _nameCtrl.dispose();
    _emailCtrl.dispose();
    _passCtrl.dispose();
    _otpCtrl.dispose();
    _serverCtrl.dispose();
    super.dispose();
  }

  void _startResendCooldown([int sec = 45]) {
    _resendTimer?.cancel();
    setState(() => _resendSec = sec);
    _resendTimer = Timer.periodic(const Duration(seconds: 1), (t) {
      if (!mounted) {
        t.cancel();
        return;
      }
      if (_resendSec <= 1) {
        t.cancel();
        setState(() => _resendSec = 0);
      } else {
        setState(() => _resendSec -= 1);
      }
    });
  }

  Future<void> _sendOtp() async {
    final name = _nameCtrl.text.trim();
    final email = _emailCtrl.text.trim();
    final pass = _passCtrl.text;
    if (name.length < 2) {
      setState(() => _error = 'يرجى إدخال اسم لا يقل عن حرفين.');
      return;
    }
    if (!email.contains('@') || !email.contains('.')) {
      setState(() => _error = 'يرجى إدخال بريد إلكتروني صحيح.');
      return;
    }
    if (pass.length < 6) {
      setState(() => _error = 'كلمة المرور يجب أن لا تقل عن 6 أحرف.');
      return;
    }

    setState(() {
      _error = '';
      _info = '';
      _busy = true;
    });
    try {
      if (_showServerBox && _serverCtrl.text.trim().isNotEmpty) {
        await widget.state.setServerUrl(_serverCtrl.text.trim());
      }
      final msg = await widget.state.sendEmailVerificationCode(
        email: email,
        purpose: 'register',
        displayName: name,
      );
      if (mounted) {
        setState(() {
          _awaitingOtp = true;
          _info = msg;
        });
        _startResendCooldown(45);
      }
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _submit() async {
    setState(() {
      _error = '';
      _info = '';
      _busy = true;
    });
    try {
      if (_showServerBox && _serverCtrl.text.trim().isNotEmpty) {
        await widget.state.setServerUrl(_serverCtrl.text.trim());
      }
      if (_isRegister) {
        final needOtp = widget.state.remoteConfig.emailVerificationRequired;
        if (needOtp && !_awaitingOtp) {
          if (mounted) setState(() => _busy = false);
          await _sendOtp();
          return;
        }
        await widget.state.register(
          _nameCtrl.text.trim(),
          _emailCtrl.text.trim(),
          _passCtrl.text,
          verificationCode: _otpCtrl.text.trim(),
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
                            Container(
                              padding: const EdgeInsets.all(4),
                              margin: const EdgeInsets.only(bottom: 16),
                              decoration: BoxDecoration(
                                borderRadius: BorderRadius.circular(14),
                                color: Colors.black.withValues(alpha: 0.25),
                                border: Border.all(
                                  color: NaqaaColors.gold.withValues(alpha: 0.22),
                                ),
                              ),
                              child: Row(
                                children: [
                                  Expanded(
                                    child: GestureDetector(
                                      onTap: () => setState(() {
                                        _isRegister = false;
                                        _awaitingOtp = false;
                                        _otpCtrl.clear();
                                        _error = '';
                                        _info = '';
                                      }),
                                      child: AnimatedContainer(
                                        duration: const Duration(milliseconds: 220),
                                        padding: const EdgeInsets.symmetric(vertical: 9),
                                        decoration: BoxDecoration(
                                          borderRadius: BorderRadius.circular(10),
                                          gradient: !_isRegister
                                              ? NaqaaColors.actionGradient
                                              : null,
                                        ),
                                        child: Center(
                                          child: Text(
                                            'الدخول',
                                            style: TextStyle(
                                              fontSize: 13,
                                              fontWeight: FontWeight.w800,
                                              color: !_isRegister
                                                  ? Colors.white
                                                  : NaqaaColors.textMutedDark,
                                            ),
                                          ),
                                        ),
                                      ),
                                    ),
                                  ),
                                  Expanded(
                                    child: GestureDetector(
                                      onTap: () => setState(() {
                                        _isRegister = true;
                                        _awaitingOtp = false;
                                        _otpCtrl.clear();
                                        _error = '';
                                        _info = '';
                                      }),
                                      child: AnimatedContainer(
                                        duration: const Duration(milliseconds: 220),
                                        padding: const EdgeInsets.symmetric(vertical: 9),
                                        decoration: BoxDecoration(
                                          borderRadius: BorderRadius.circular(10),
                                          gradient: _isRegister
                                              ? NaqaaColors.actionGradient
                                              : null,
                                        ),
                                        child: Center(
                                          child: Text(
                                            'حساب جديد',
                                            style: TextStyle(
                                              fontSize: 13,
                                              fontWeight: FontWeight.w800,
                                              color: _isRegister
                                                  ? Colors.white
                                                  : NaqaaColors.textMutedDark,
                                            ),
                                          ),
                                        ),
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            AnimatedSize(
                              duration: const Duration(milliseconds: 240),
                              curve: Curves.easeOutCubic,
                              child: _isRegister
                                  ? Padding(
                                      padding: const EdgeInsets.only(bottom: 12),
                                      child: TextField(
                                        controller: _nameCtrl,
                                        enabled: !_awaitingOtp,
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
                              enabled: !(_isRegister && _awaitingOtp),
                              keyboardType: TextInputType.emailAddress,
                              style: const TextStyle(color: Colors.white),
                              decoration: const InputDecoration(
                                labelText: 'البريد الإلكتروني',
                                prefixIcon: Icon(Icons.email_outlined),
                              ),
                            ),
                            const SizedBox(height: 12),
                            if (!(_isRegister && _awaitingOtp))
                              TextField(
                                controller: _passCtrl,
                                obscureText: _obscurePassword,
                                style: const TextStyle(color: Colors.white),
                                decoration: InputDecoration(
                                  labelText: 'كلمة المرور',
                                  prefixIcon: const Icon(Icons.lock_outline),
                                  suffixIcon: IconButton(
                                    tooltip: _obscurePassword
                                        ? 'إظهار كلمة المرور'
                                        : 'إخفاء كلمة المرور',
                                    icon: Icon(
                                      _obscurePassword
                                          ? Icons.visibility_outlined
                                          : Icons.visibility_off_outlined,
                                      color: NaqaaColors.goldSoft.withValues(alpha: 0.78),
                                      size: 20,
                                    ),
                                    onPressed: () => setState(
                                      () => _obscurePassword = !_obscurePassword,
                                    ),
                                  ),
                                ),
                              ),
                            if (_isRegister && _awaitingOtp) ...[
                              TextField(
                                controller: _otpCtrl,
                                keyboardType: TextInputType.number,
                                maxLength: 6,
                                textAlign: TextAlign.center,
                                style: const TextStyle(
                                  color: NaqaaColors.goldSoft,
                                  fontSize: 22,
                                  fontWeight: FontWeight.w800,
                                  letterSpacing: 8,
                                ),
                                decoration: const InputDecoration(
                                  labelText: 'رمز التحقق المرسل لبريدك (6 أرقام)',
                                  prefixIcon: Icon(Icons.mark_email_read_outlined),
                                  counterText: '',
                                ),
                              ),
                              const SizedBox(height: 8),
                              Row(
                                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                children: [
                                  TextButton(
                                    onPressed: _busy || _resendSec > 0 ? null : _sendOtp,
                                    child: Text(
                                      _resendSec > 0
                                          ? 'إعادة الإرسال بعد $_resendSec ث'
                                          : 'إعادة إرسال الرمز',
                                      style: const TextStyle(fontSize: 12, color: NaqaaColors.goldSoft),
                                    ),
                                  ),
                                  TextButton(
                                    onPressed: _busy
                                        ? null
                                        : () => setState(() {
                                              _awaitingOtp = false;
                                              _otpCtrl.clear();
                                              _error = '';
                                              _info = '';
                                            }),
                                    child: const Text(
                                      'تغيير البريد',
                                      style: TextStyle(fontSize: 12, color: NaqaaColors.textMutedDark),
                                    ),
                                  ),
                                ],
                              ),
                            ],
                            if (_info.isNotEmpty) ...[
                              const SizedBox(height: 10),
                              Container(
                                width: double.infinity,
                                padding: const EdgeInsets.all(10),
                                decoration: BoxDecoration(
                                  color: NaqaaColors.emerald.withValues(alpha: 0.22),
                                  borderRadius: BorderRadius.circular(12),
                                ),
                                child: Text(
                                  _info,
                                  style: const TextStyle(color: Color(0xFFBDF5DB), fontSize: 12),
                                ),
                              ),
                            ],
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
                                  gradient: NaqaaColors.actionGradient,
                                  border: Border.all(
                                    color: NaqaaColors.goldSoft.withValues(alpha: 0.45),
                                  ),
                                  boxShadow: [
                                    BoxShadow(
                                      color: NaqaaColors.emeraldBright.withValues(alpha: 0.35),
                                      blurRadius: 16,
                                      offset: const Offset(0, 5),
                                    ),
                                  ],
                                ),
                                child: Center(
                                  child: Text(
                                    _busy
                                        ? 'جاري الاتصال...'
                                        : _isRegister
                                            ? (_awaitingOtp
                                                ? 'تأكيد الرمز وإنشاء الحساب'
                                                : (widget.state.remoteConfig.emailVerificationRequired
                                                    ? 'إرسال رمز التحقق للبريد'
                                                    : 'إنشاء الحساب'))
                                            : 'تسجيل الدخول',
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
                                _awaitingOtp = false;
                                _otpCtrl.clear();
                                _error = '';
                                _info = '';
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
