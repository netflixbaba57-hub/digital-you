import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';
import '../services/auth_service.dart';
import '../services/vault_service.dart';

/// Password vault. First time: set a master password (typed twice).
/// After that: fingerprint (when the phone has one) + master password.
/// A phone with NO biometrics/device lock must not lock the owner out
/// forever — then the master password alone unlocks, with a note.
/// Everything stays on this phone (AES + HMAC, see VaultService).
class VaultScreen extends StatefulWidget {
  const VaultScreen({super.key});
  @override
  State<VaultScreen> createState() => _VaultScreenState();
}

class _VaultScreenState extends State<VaultScreen> {
  final TextEditingController _master = TextEditingController();
  final TextEditingController _confirm = TextEditingController();
  final TextEditingController _search = TextEditingController();
  List<Map<String, String>>? _entries;
  bool? _exists; // null = still checking
  bool _busy = false;
  bool _showMaster = false;
  // Revealed by entry identity, not list index: sorting/deleting/
  // searching must never reveal a different entry's password.
  final Set<String> _revealed = <String>{};
  Timer? _clipboardTimer;
  static String _entryKey(Map<String, String> e) =>
      '${e['site']}\u0000${e['username']}';
  String _note = 'Vault stays on this phone only — never sent to the server.';

  VaultService get _vault => VaultService(ApiService.authUsername ?? 'user');

  @override
  void initState() {
    super.initState();
    _vault.exists().then((bool e) {
      if (mounted) {
        setState(() {
          _exists = e;
          _note = e
              ? 'Enter your master password to unlock.'
              : 'First time: create a master password. '
                  'You will need it every time — it cannot be recovered.';
        });
      }
    }).catchError((Object e) {
      if (mounted) {
        setState(() {
          _exists = false;
          _note = 'Could not read the vault on this phone: $e';
        });
      }
    });
  }

  @override
  void dispose() {
    _clipboardTimer?.cancel();
    _master.dispose();
    _confirm.dispose();
    _search.dispose();
    super.dispose();
  }

  void _snack(String text) {
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
    }
  }

  Future<bool> _fingerprintGate() async {
    final ({bool available, String reason}) check =
        await AuthService.canAuthenticate();
    if (!check.available) {
      // No fingerprint/PIN on this phone: master password alone.
      _note = 'No fingerprint on this phone — master password only.';
      return true;
    }
    try {
      return await AuthService.authenticate(
          reason: 'Unlock your password vault');
    } catch (_) {
      return false;
    }
  }

  Future<void> _setup() async {
    if (_master.text.length < 6) {
      setState(() => _note = 'Master password must be at least 6 characters.');
      return;
    }
    if (_master.text != _confirm.text) {
      setState(() => _note = 'Both passwords do not match. Type again.');
      return;
    }
    setState(() => _busy = true);
    try {
      if (!await _fingerprintGate()) {
        setState(() => _note = 'Fingerprint check failed or cancelled.');
        return;
      }
      await _vault.create(_master.text);
      if (!mounted) return;
      setState(() {
        _exists = true;
        _entries = <Map<String, String>>[];
        _note = 'Vault created. Tap + to add your first password.';
      });
    } catch (e) {
      if (mounted) setState(() => _note = 'Could not create vault: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _unlock() async {
    if (_master.text.isEmpty) {
      setState(() => _note = 'Type your master password first.');
      return;
    }
    setState(() => _busy = true);
    try {
      if (!await _fingerprintGate()) {
        setState(() => _note = 'Fingerprint check failed or cancelled.');
        return;
      }
      final List<Map<String, String>>? entries =
          await _vault.unlock(_master.text);
      if (!mounted) return;
      setState(() {
        _entries = entries;
        _note = entries == null
            ? 'Wrong master password. Try again.'
            : entries.isEmpty
                ? 'Vault is empty. Tap + to add your first password.'
                : 'Unlocked. Tap an entry to copy its password.';
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _lock() => setState(() {
        _entries = null;
        _revealed.clear();
        _master.clear();
        _search.clear();
        _note = 'Locked. Enter your master password to unlock.';
      });

  Future<void> _persist() async {
    try {
      await _vault.save(_master.text, _entries!);
    } catch (e) {
      _snack('Could not save vault: $e');
    }
  }

  Future<void> _addOrEdit([int? index]) async {
    final Map<String, String>? existing =
        index == null ? null : _entries![index];
    final TextEditingController site =
        TextEditingController(text: existing?['site'] ?? '');
    final TextEditingController user =
        TextEditingController(text: existing?['username'] ?? '');
    final TextEditingController pass =
        TextEditingController(text: existing?['password'] ?? '');
    String error = '';
    final bool? ok = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => StatefulBuilder(
        builder: (BuildContext ctx, StateSetter setDialog) => AlertDialog(
          title: Text(existing == null ? 'Add password' : 'Edit password'),
          content: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, children: <Widget>[
            TextField(
                controller: site,
                decoration: const InputDecoration(labelText: 'Site / app')),
            TextField(
                controller: user,
                decoration: const InputDecoration(labelText: 'Username')),
            TextField(
                controller: pass,
                obscureText: true,
                decoration: const InputDecoration(labelText: 'Password')),
            if (error.isNotEmpty) ...<Widget>[
              const SizedBox(height: 8),
              Text(error, style: const TextStyle(color: Colors.red)),
            ],
          ])),
          actions: <Widget>[
            TextButton(
                onPressed: () => Navigator.pop(ctx, false),
                child: const Text('Cancel')),
            FilledButton(
              onPressed: () {
                if (site.text.trim().isEmpty || pass.text.isEmpty) {
                  setDialog(() => error = 'Site and password are required.');
                  return;
                }
                Navigator.pop(ctx, true);
              },
              child: const Text('Save'),
            ),
          ],
        ),
      ),
    );
    if (ok != true || _entries == null) return;
    final Map<String, String> entry = <String, String>{
      'site': site.text.trim(),
      'username': user.text.trim(),
      'password': pass.text,
    };
    setState(() {
      if (index == null) {
        _entries!.add(entry);
      } else {
        _entries![index] = entry;
      }
      _entries!.sort((Map<String, String> a, Map<String, String> b) =>
          (a['site'] ?? '')
              .toLowerCase()
              .compareTo((b['site'] ?? '').toLowerCase()));
    });
    await _persist();
    _snack(existing == null ? 'Password added.' : 'Password updated.');
  }

  Future<void> _delete(int index) async {
    final bool? yes = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => AlertDialog(
        title: const Text('Delete this password?'),
        content:
            Text('${_entries![index]['site']} will be removed from the vault.'),
        actions: <Widget>[
          TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Delete')),
        ],
      ),
    );
    if (yes != true) return;
    setState(() => _entries!.removeAt(index));
    await _persist();
    _snack('Password deleted.');
  }

  Future<void> _changeMaster() async {
    final TextEditingController oldC = TextEditingController();
    final TextEditingController newC = TextEditingController();
    final TextEditingController confirmC = TextEditingController();
    String error = '';
    final bool? ok = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => StatefulBuilder(
        builder: (BuildContext ctx, StateSetter setDialog) => AlertDialog(
          title: const Text('Change master password'),
          content: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, children: <Widget>[
            TextField(
                controller: oldC,
                obscureText: true,
                decoration: const InputDecoration(
                    labelText: 'Current master password')),
            TextField(
                controller: newC,
                obscureText: true,
                decoration: const InputDecoration(
                    labelText: 'New master password (6+)')),
            TextField(
                controller: confirmC,
                obscureText: true,
                decoration: const InputDecoration(
                    labelText: 'Type new password again')),
            if (error.isNotEmpty) ...<Widget>[
              const SizedBox(height: 8),
              Text(error, style: const TextStyle(color: Colors.red)),
            ],
          ])),
          actions: <Widget>[
            TextButton(
                onPressed: () => Navigator.pop(ctx, false),
                child: const Text('Cancel')),
            FilledButton(
              onPressed: () {
                if (newC.text.length < 6) {
                  setDialog(() =>
                      error = 'New password must be at least 6 characters.');
                } else if (newC.text != confirmC.text) {
                  setDialog(() => error = 'New passwords do not match.');
                } else {
                  Navigator.pop(ctx, true);
                }
              },
              child: const Text('Change'),
            ),
          ],
        ),
      ),
    );
    if (ok != true) return;
    final bool done = await _vault.changeMaster(oldC.text, newC.text);
    if (!mounted) return;
    if (done) {
      _master.text = newC.text;
      _snack('Master password changed.');
    } else {
      _snack('Current master password is wrong — nothing changed.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final bool setup = _exists == false;
    final String q = _search.text.trim().toLowerCase();
    final List<int> visible = <int>[
      if (_entries != null)
        for (int i = 0; i < _entries!.length; i++)
          if (q.isEmpty ||
              (_entries![i]['site'] ?? '').toLowerCase().contains(q) ||
              (_entries![i]['username'] ?? '').toLowerCase().contains(q))
            i,
    ];
    return Scaffold(
      appBar: AppBar(
        title: const Text('Password vault'),
        actions: <Widget>[
          if (_entries != null) ...<Widget>[
            IconButton(
              icon: const Icon(Icons.key_outlined),
              tooltip: 'Change master password',
              onPressed: _changeMaster,
            ),
            IconButton(
              icon: const Icon(Icons.lock_outline),
              tooltip: 'Lock vault',
              onPressed: _lock,
            ),
          ],
        ],
      ),
      floatingActionButton: _entries == null
          ? null
          : FloatingActionButton(
              onPressed: () => _addOrEdit(),
              tooltip: 'Add password',
              child: const Icon(Icons.add)),
      body: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(_note),
              const SizedBox(height: 12),
              if (_exists == null)
                const LinearProgressIndicator()
              else if (_entries == null) ...<Widget>[
                TextField(
                  key: const ValueKey<String>('vault-master'),
                  controller: _master,
                  obscureText: !_showMaster,
                  decoration: InputDecoration(
                    labelText:
                        setup ? 'Create master password' : 'Master password',
                    border: const OutlineInputBorder(),
                    suffixIcon: IconButton(
                      icon: Icon(_showMaster
                          ? Icons.visibility_off
                          : Icons.visibility),
                      tooltip: _showMaster ? 'Hide' : 'Show',
                      onPressed: () =>
                          setState(() => _showMaster = !_showMaster),
                    ),
                  ),
                  onSubmitted: (_) =>
                      _busy ? null : (setup ? _setup() : _unlock()),
                ),
                if (setup) ...<Widget>[
                  const SizedBox(height: 12),
                  TextField(
                    key: const ValueKey<String>('vault-confirm'),
                    controller: _confirm,
                    obscureText: !_showMaster,
                    decoration: const InputDecoration(
                      labelText: 'Type master password again',
                      border: OutlineInputBorder(),
                    ),
                    onSubmitted: (_) => _busy ? null : _setup(),
                  ),
                ],
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: _busy ? null : (setup ? _setup : _unlock),
                  icon: _busy
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.fingerprint),
                  label:
                      Text(setup ? 'Create vault' : 'Unlock with fingerprint'),
                ),
              ] else ...<Widget>[
                TextField(
                  key: const ValueKey<String>('vault-search'),
                  controller: _search,
                  decoration: InputDecoration(
                    hintText: 'Search site or username...',
                    prefixIcon: const Icon(Icons.search),
                    border: const OutlineInputBorder(),
                    suffixIcon: q.isEmpty
                        ? null
                        : IconButton(
                            icon: const Icon(Icons.clear),
                            onPressed: () => setState(_search.clear),
                          ),
                  ),
                  onChanged: (_) => setState(() {}),
                ),
                const SizedBox(height: 8),
                Expanded(
                  child: visible.isEmpty
                      ? Center(
                          child: Text(_entries!.isEmpty
                              ? 'No passwords yet. Tap + to add one.'
                              : 'Nothing matches "$q".'))
                      : ListView.builder(
                          padding: const EdgeInsets.only(bottom: 88),
                          itemCount: visible.length,
                          itemBuilder: (BuildContext ctx, int vi) {
                            final int i = visible[vi];
                            final Map<String, String> e = _entries![i];
                            final bool shown = _revealed.contains(_entryKey(e));
                            return ListTile(
                              leading: const Icon(Icons.lock_outline),
                              title: Text(e['site'] ?? ''),
                              subtitle: Text(shown
                                  ? '${e['username'] ?? ''} • ${e['password'] ?? ''}'
                                  : (e['username'] ?? '')),
                              trailing: Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: <Widget>[
                                    IconButton(
                                      icon: Icon(shown
                                          ? Icons.visibility_off_outlined
                                          : Icons.visibility_outlined),
                                      tooltip: shown
                                          ? 'Hide password'
                                          : 'Show password',
                                      onPressed: () => setState(() => shown
                                          ? _revealed.remove(_entryKey(e))
                                          : _revealed.add(_entryKey(e))),
                                    ),
                                    IconButton(
                                      icon: const Icon(Icons.edit_outlined),
                                      tooltip: 'Edit',
                                      onPressed: () => _addOrEdit(i),
                                    ),
                                    IconButton(
                                      icon: const Icon(Icons.delete_outline),
                                      tooltip: 'Delete',
                                      onPressed: () => _delete(i),
                                    ),
                                  ]),
                              onTap: () async {
                                await Clipboard.setData(
                                    ClipboardData(text: e['password'] ?? ''));
                                _snack(
                                    'Password copied. It will be cleared from the clipboard in 45 seconds.');
                                _clipboardTimer?.cancel();
                                _clipboardTimer =
                                    Timer(const Duration(seconds: 45), () {
                                  Clipboard.setData(
                                      const ClipboardData(text: ''));
                                });
                              },
                            );
                          },
                        ),
                ),
              ],
            ]),
      ),
    );
  }
}
