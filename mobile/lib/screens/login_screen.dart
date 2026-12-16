import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';
import '../services/server_manager.dart';
import '../widgets/server_picker.dart';

/// Login page — always shown on a fresh install and whenever there
/// is no valid session for the selected server. Pick any saved
/// server (live IP, LAN, or your own added server), test it, then
/// login/register. Each account's data is scoped on the backend to
/// that login — one user can never see another user's data.
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.onLoggedIn});

  final VoidCallback onLoggedIn;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final TextEditingController _username = TextEditingController();
  final TextEditingController _invite = TextEditingController();
  final TextEditingController _password = TextEditingController();
  String _connNote = '';
  bool _registerMode = false;
  bool _busy = false;
  bool _showPassword = false;
  bool _testing = false;
  String _error = '';

  @override
  void dispose() {
    _username.dispose();
    _invite.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _testConnection() async {
    if (_testing) return;
    setState(() {
      _testing = true;
      _connNote = 'Checking server...';
    });
    final ({bool ok, int millis, String note}) r =
        await ApiService.testServer(ServerManager.selected.url);
    if (!mounted) return;
    setState(() {
      _testing = false;
      _connNote = r.ok
          ? 'Server found: ${ServerManager.selected.url} (${r.note}, ${r.millis}ms)'
          : 'Server not found: ${ServerManager.selected.url} — ${r.note}';
    });
  }

  Future<void> _submit() async {
    final String username = _username.text.trim().toLowerCase();
    final String password = _password.text;
    if (username.contains(' ')) {
      setState(() => _error = 'Username cannot have spaces.');
      return;
    }
    if (username.length < 3 || password.length < 6) {
      setState(() => _error =
          'Username must be at least 3 characters and password at least 6.');
      return;
    }
    setState(() {
      _busy = true;
      _error = '';
    });
    final ApiService api = ApiService();
    final String? error = _registerMode
        ? await api.register(username, password,
            inviteCode: _invite.text.trim())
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
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              const Icon(Icons.lock_person, size: 64),
              const SizedBox(height: 16),
              Text(
                _registerMode ? 'Create new account' : 'Digital You login',
                style:
                    const TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 8),
              const Text(
                'Every user has a separate login. Only you can see your data.',
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 20),
              ServerPicker(
                onSelected: (ServerProfile profile, bool changed) {
                  setState(() {
                    _connNote = '';
                    _error = '';
                  });
                },
              ),
              TextButton.icon(
                onPressed: (_busy || _testing) ? null : _testConnection,
                icon: const Icon(Icons.wifi_tethering),
                label: const Text('Test selected server connection'),
              ),
              if (_connNote.isNotEmpty)
                Text(_connNote, textAlign: TextAlign.center),
              if (ServerManager.isCleartextPublic(ServerManager.selected.url))
                const Padding(
                  padding: EdgeInsets.only(top: 8),
                  child: Text(
                    'Warning: this server uses plain http (no HTTPS yet). '
                    'On mobile data your password is not encrypted. '
                    'Use home Wi-Fi, or add the https server when ready.',
                    style: TextStyle(color: Colors.orange),
                    textAlign: TextAlign.center,
                  ),
                ),
              const SizedBox(height: 12),
              TextField(
                controller: _username,
                decoration: const InputDecoration(
                  labelText: 'Username',
                  border: OutlineInputBorder(),
                ),
                autocorrect: false,
                autofillHints: const <String>[AutofillHints.username],
                textInputAction: TextInputAction.next,
              ),
              const SizedBox(height: 12),
              TextField(
                controller: _password,
                obscureText: !_showPassword,
                autofillHints: const <String>[AutofillHints.password],
                decoration: InputDecoration(
                  labelText: 'Password',
                  border: const OutlineInputBorder(),
                  suffixIcon: IconButton(
                    onPressed: () =>
                        setState(() => _showPassword = !_showPassword),
                    icon: Icon(_showPassword
                        ? Icons.visibility_off
                        : Icons.visibility),
                  ),
                ),
                onSubmitted: (_) => _busy ? null : _submit(),
              ),
              if (_registerMode) ...<Widget>[
                const SizedBox(height: 12),
                TextField(
                  controller: _invite,
                  decoration: const InputDecoration(
                    labelText: 'Invite code (if the owner gave you one)',
                    helperText:
                        'No code? Your account will wait for owner approval.',
                    border: OutlineInputBorder(),
                  ),
                ),
              ],
              if (_error.isNotEmpty) ...<Widget>[
                const SizedBox(height: 12),
                Text(_error,
                    style: const TextStyle(color: Colors.red),
                    textAlign: TextAlign.center),
              ],
              const SizedBox(height: 20),
              FilledButton(
                onPressed: _busy ? null : _submit,
                child: Text(_busy
                    ? 'Please wait...'
                    : _registerMode
                        ? 'Create account'
                        : 'Login'),
              ),
              const SizedBox(height: 8),
              TextButton(
                onPressed: _busy
                    ? null
                    : () => setState(() {
                          _registerMode = !_registerMode;
                          _error = '';
                        }),
                child: Text(_registerMode
                    ? 'Already have an account? Log in'
                    : 'New user? Create account'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
