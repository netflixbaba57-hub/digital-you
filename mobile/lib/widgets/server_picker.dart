import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';
import '../services/server_manager.dart';

/// Saved-server list used on the login page and in Settings:
/// select any server, add a new one, edit, delete, test connection.
/// [onSelected] fires with the chosen profile and whether it changed.
class ServerPicker extends StatefulWidget {
  const ServerPicker({super.key, required this.onSelected});

  final void Function(ServerProfile profile, bool changed) onSelected;

  @override
  State<ServerPicker> createState() => _ServerPickerState();
}

class _ServerPickerState extends State<ServerPicker> {
  final Map<String, String> _notes = <String, String>{};
  bool _ready = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    await ServerManager.load();
    if (mounted) setState(() => _ready = true);
  }

  Future<void> _select(ServerProfile profile) async {
    final bool changed = ServerManager.selected.id != profile.id;
    await ServerManager.select(profile);
    await ApiService.loadAuth();
    if (mounted) setState(() {});
    widget.onSelected(profile, changed);
  }

  Future<void> _test(ServerProfile profile) async {
    setState(() => _notes[profile.id] = 'Checking...');
    final ({bool ok, int millis, String note}) r =
        await ApiService.testServer(profile.url);
    if (!mounted) return;
    setState(() => _notes[profile.id] =
        r.ok ? 'Found (${r.note}, ${r.millis}ms)' : 'Not found — ${r.note}');
  }

  Future<void> _addOrEdit([ServerProfile? existing]) async {
    final TextEditingController name =
        TextEditingController(text: existing?.name ?? '');
    final TextEditingController url =
        TextEditingController(text: existing?.url ?? '');
    String error = '';
    final bool? saved = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => StatefulBuilder(
        builder: (BuildContext ctx, StateSetter setDialog) => AlertDialog(
          title: Text(existing == null ? 'Add new server' : 'Edit server'),
          content: SingleChildScrollView(
              child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              TextField(
                controller: name,
                decoration: const InputDecoration(
                  labelText: 'Server name',
                  hintText: 'Live IP / Home / Office',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: url,
                decoration: const InputDecoration(
                  labelText: 'Server IP / URL',
                  hintText: '103.177.241.50:1123',
                  border: OutlineInputBorder(),
                ),
                autocorrect: false,
                keyboardType: TextInputType.url,
              ),
              if (error.isNotEmpty) ...<Widget>[
                const SizedBox(height: 8),
                Text(error, style: const TextStyle(color: Colors.red)),
              ],
            ],
          )),
          actions: <Widget>[
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () {
                if (!ServerManager.isValidUrl(url.text)) {
                  setDialog(() => error =
                      'Write a correct IP/URL, for example 103.177.241.50:1123');
                  return;
                }
                Navigator.of(ctx).pop(true);
              },
              child: const Text('Save'),
            ),
          ],
        ),
      ),
    );
    if (saved != true) return;
    if (existing == null) {
      final ServerProfile profile =
          await ServerManager.add(name.text, url.text);
      await ApiService.loadAuth();
      if (mounted) setState(() {});
      widget.onSelected(profile, true);
    } else {
      final bool wasSelected = ServerManager.selected.id == existing.id;
      await ServerManager.update(existing, name.text, url.text);
      if (mounted) setState(() {});
      // Editing the selected server changes where the app talks:
      // notify so login/settings drop the old session, same as a
      // server switch. (Before, the old token was silently reused
      // against the new URL.)
      if (wasSelected) {
        await ApiService.loadAuth();
        widget.onSelected(ServerManager.selected, true);
      }
    }
  }

  Future<void> _delete(ServerProfile profile) async {
    final bool? yes = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => AlertDialog(
        title: const Text('Delete server?'),
        content: Text(
            '"${profile.name}" (${profile.url}) will be removed from the list.'),
        actions: <Widget>[
          TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Delete')),
        ],
      ),
    );
    if (yes != true) return;
    final bool wasSelected = ServerManager.selected.id == profile.id;
    final bool done = await ServerManager.delete(profile);
    if (!mounted) return;
    if (!done) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('You cannot delete the last server.')),
      );
      return;
    }
    await ApiService.loadAuth();
    if (mounted) setState(() {});
    // Only a deleted SELECTED server changes where the app talks;
    // deleting another server must not log the user out.
    widget.onSelected(ServerManager.selected, wasSelected);
  }

  @override
  Widget build(BuildContext context) {
    if (!_ready) return const LinearProgressIndicator();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Row(
          children: <Widget>[
            const Expanded(
              child: Text('Select server',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
            ),
            TextButton.icon(
              onPressed: () => _addOrEdit(),
              icon: const Icon(Icons.add),
              label: const Text('Add server'),
            ),
          ],
        ),
        for (final ServerProfile profile in ServerManager.servers)
          Card(
            child: ListTile(
              leading: Icon(
                ServerManager.selected.id == profile.id
                    ? Icons.radio_button_checked
                    : Icons.radio_button_unchecked,
              ),
              title: Text(profile.name),
              subtitle: Text(
                _notes[profile.id] == null
                    ? profile.url
                    : '${profile.url}\n${_notes[profile.id]}',
              ),
              isThreeLine: _notes[profile.id] != null,
              onTap: () => _select(profile),
              trailing: PopupMenuButton<String>(
                onSelected: (String action) {
                  if (action == 'test') _test(profile);
                  if (action == 'edit') _addOrEdit(profile);
                  if (action == 'delete') _delete(profile);
                },
                itemBuilder: (BuildContext ctx) =>
                    const <PopupMenuEntry<String>>[
                  PopupMenuItem<String>(
                      value: 'test', child: Text('Connection test')),
                  PopupMenuItem<String>(value: 'edit', child: Text('Edit')),
                  PopupMenuItem<String>(value: 'delete', child: Text('Delete')),
                ],
              ),
            ),
          ),
      ],
    );
  }
}
