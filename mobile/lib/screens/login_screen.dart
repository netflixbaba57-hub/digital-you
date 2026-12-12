import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../services/api_service.dart';

/// Separate login per user. Each account's data (memory, personality,
/// videos, documents, tasks, reminders) is scoped on the backend to
/// that login — one user can never see another user's data.
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.onLoggedIn});

  final VoidCallback onLoggedIn;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final TextEditingController _username = TextEditingController();
  final TextEditingController _password = TextEditingController();
  bool _registerMode = false;
  bool _busy = false;
  String _error = '';

  Future<ApiService> _api() async {
    String? saved;
    try {
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      saved = prefs.getString(ApiService.backendUrlKey);
    } catch (_) {}
    return ApiService(baseUrl: saved);
  }

  Future<void> _submit() async {
    final String username = _username.text.trim();
    final String password = _password.text;
    if (username.length < 3 || password.length < 6) {
      setState(() => _error = 'Username kam se kam 3 aur password 6 characters ka ho.');
      return;
    }
    setState(() {
      _busy = true;
      _error = '';
    });
    final ApiService api = await _api();
    final String? error = _registerMode
        ? await api.register(username, password)
        : await api.login(username, password);
    if (!mounted) return;
    setState(() => _busy = false);
    if (error == null) {
      widget.onLoggedIn();
    } else {
      setState(() => _error = error);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(32),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              const Icon(Icons.lock_person, size: 64),
              const SizedBox(height: 16),
              Text(
                _registerMode ? 'Naya account banao' : 'Digital You login',
                style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 8),
              const Text(
                'Har user ka alag login hai. Tumhara data sirf tumhe dikhega, kisi aur ko nahi.',
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 24),
              TextField(
                controller: _username,
                decoration: const InputDecoration(
                  labelText: 'Username',
                  border: OutlineInputBorder(),
                ),
                autocorrect: false,
              ),
              const SizedBox(height: 12),
              TextField(
                controller: _password,
                obscureText: true,
                decoration: const InputDecoration(
                  labelText: 'Password',
                  border: OutlineInputBorder(),
                ),
                onSubmitted: (_) => _submit(),
              ),
              if (_error.isNotEmpty) ...<Widget>[
                const SizedBox(height: 12),
                Text(_error, style: const TextStyle(color: Colors.red)),
              ],
              const SizedBox(height: 20),
              FilledButton(
                onPressed: _busy ? null : _submit,
                child: Text(_busy
                    ? 'Wait karo...'
                    : _registerMode
                        ? 'Account banao'
                        : 'Login'),
              ),
              const SizedBox(height: 8),
              TextButton(
                onPressed: () => setState(() {
                  _registerMode = !_registerMode;
                  _error = '';
                }),
                child: Text(_registerMode
                    ? 'Pehle se account hai? Login karo'
                    : 'Naya user ho? Account banao'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
