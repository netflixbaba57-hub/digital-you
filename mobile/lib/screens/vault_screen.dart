import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';
import '../services/auth_service.dart';
import '../services/vault_service.dart';

/// Password vault screen. Fingerprint gate first, then master
/// password. Everything stays on this phone (AES encrypted).
class VaultScreen extends StatefulWidget {
  const VaultScreen({super.key});

  @override
  State<VaultScreen> createState() => _VaultScreenState();
}

class _VaultScreenState extends State<VaultScreen> {
  final TextEditingController _master = TextEditingController();
  List<Map<String, String>>? _entries;
  String _note = 'Use your fingerprint, then your master password. '
      'Vault stays on this phone only — never sent to the server.';

  VaultService get _vault =>
      VaultService(ApiService.authUsername ?? 'user');

  Future<void> _unlock() async {
    final bool finger = await AuthService.authenticate(
        reason: 'Unlock your password vault');
    if (!finger) {
      setState(() => _note = 'Fingerprint check failed or cancelled.');
      return;
    }
    if (_master.text.length < 4) {
      setState(() => _note = 'Master password must be at least 4 characters.');
      return;
    }
    final List<Map<String, String>>? entries =
        await _vault.unlock(_master.text);
    if (!mounted) return;
    setState(() {
      _entries = entries;
      _note = entries == null
          ? 'Wrong master password.'
          : entries.isEmpty
              ? 'Vault is empty. Tap + to add your first password.'
              : 'Unlocked. Tap an entry to copy its password.';
    });
  }

  Future<void> _add() async {
    final TextEditingController site = TextEditingController();
    final TextEditingController user = TextEditingController();
    final TextEditingController pass = TextEditingController();
    final bool? ok = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => AlertDialog(
        title: const Text('Add password'),
        content: Column(mainAxisSize: MainAxisSize.min, children: <Widget>[
          TextField(controller: site, decoration: const InputDecoration(labelText: 'Site / app')),
          TextField(controller: user, decoration: const InputDecoration(labelText: 'Username')),
          TextField(controller: pass, obscureText: true, decoration: const InputDecoration(labelText: 'Password')),
        ]),
        actions: <Widget>[
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Save')),
        ],
      ),
    );
    if (ok != true || _entries == null) return;
    _entries!.add(<String, String>{
      'site': site.text.trim(),
      'username': user.text.trim(),
      'password': pass.text,
    });
    await _vault.save(_master.text, _entries!);
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Password vault')),
      floatingActionButton: _entries == null
          ? null
          : FloatingActionButton(
              onPressed: _add, child: const Icon(Icons.add)),
      body: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(_note),
              const SizedBox(height: 12),
              if (_entries == null) ...<Widget>[
                TextField(
                  controller: _master,
                  obscureText: true,
                  decoration: const InputDecoration(
                      labelText: 'Master password',
                      border: OutlineInputBorder()),
                ),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: _unlock,
                  icon: const Icon(Icons.fingerprint),
                  label: const Text('Unlock with fingerprint'),
                ),
              ] else
                Expanded(
                  child: ListView.builder(
                    itemCount: _entries!.length,
                    itemBuilder: (BuildContext ctx, int i) {
                      final Map<String, String> e = _entries![i];
                      return ListTile(
                        leading: const Icon(Icons.lock_outline),
                        title: Text(e['site'] ?? ''),
                        subtitle: Text(e['username'] ?? ''),
                        trailing: IconButton(
                          icon: const Icon(Icons.delete_outline),
                          onPressed: () async {
                            _entries!.removeAt(i);
                            await _vault.save(_master.text, _entries!);
                            if (mounted) setState(() {});
                          },
                        ),
                        onTap: () async {
                          await Clipboard.setData(
                              ClipboardData(text: e['password'] ?? ''));
                          if (!ctx.mounted) return;
                          ScaffoldMessenger.of(ctx).showSnackBar(
                              const SnackBar(
                                  content: Text('Password copied.')));
                        },
                      );
                    },
                  ),
                ),
            ]),
      ),
    );
  }
}
