import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../services/api_service.dart';
import '../services/auth_service.dart';
import '../services/server_manager.dart';
import '../widgets/server_picker.dart';
import '../widgets/settings_extras.dart';

/// Settings — backend URL, security notes. Biometrics / encryption: Phase 10.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key, required this.onLoggedOut});

  final VoidCallback onLoggedOut;

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final TextEditingController _sampleController = TextEditingController();
  final TextEditingController _importPathController = TextEditingController();
  PersonalityProfile _profile = PersonalityProfile.empty();
  String _profileNote = 'Loading personality…';
  String _styleResult = '';
  // Phase 10: security.
  String _securityNote = 'Loading security status…';
  bool _lockOn = false;
  String _biometricNote = '';
  String _backupNote = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    await ServerManager.load();
    await _loadProfile();
    await _loadSecurity();
  }

  /// Phase 10: security status from the backend + the local lock switch.
  Future<void> _loadSecurity() async {
    final prefs = await SharedPreferences.getInstance();
    final bool lockOn = prefs.getBool('biometric_lock') ?? false;
    try {
      final SecurityStatus status = await ApiService().getSecurityStatus();
      if (mounted) {
        setState(() {
          _securityNote = status.summary;
          _lockOn = lockOn;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _securityNote = 'Security status unavailable — backend not reachable ($e)';
          _lockOn = lockOn;
        });
      }
    }
    final ({bool available, String reason}) check = await AuthService.canAuthenticate();
    if (mounted) setState(() => _biometricNote = check.reason);
  }

  /// Turning the lock on needs one successful unlock first, so a
  /// stranger cannot lock the owner out of their own app.
  Future<void> _toggleLock(bool value) async {
    if (value) {
      final bool ok = await AuthService.authenticate(reason: 'Turn on the app lock');
      if (!ok) {
        if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Unlock failed — lock was not turned on.')));
        return;
      }
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool('biometric_lock', value);
    if (mounted) setState(() => _lockOn = value);
  }

  Future<void> _testBiometrics() async {
    final bool ok = await AuthService.authenticate(reason: 'Test your unlock');
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(ok ? 'Unlock worked.' : 'Unlock failed or was cancelled.')));
    }
  }

  /// Phase 10: download the backup JSON and save it in the app's
  /// documents folder on the phone. The file holds your own data in
  /// plain text (never tokens) — keep it somewhere safe.
  Future<void> _exportBackup() async {
    try {
      final Map<String, dynamic> backup = await ApiService().exportBackup();
      final Directory dir = await getApplicationDocumentsDirectory();
      final String name = 'digital-you-backup-${DateTime.now().toIso8601String().replaceAll(':', '-').split('.').first}.json';
      final File file = File('${dir.path}/$name');
      await file.writeAsString(jsonEncode(backup));
      if (mounted) {
        setState(() {
          _backupNote = 'Backup saved: ${file.path} (${(backup['memories'] as List).length} memories, ${(backup['personality_samples'] as List).length} samples).';
          _importPathController.text = file.path;
        });
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Backup exported.')));
      }
      await _loadSecurity();
    } catch (e) {
      if (mounted) setState(() => _backupNote = 'Backup export failed: $e');
    }
  }

  /// Phase 10: restore from a backup file. The path defaults to the
  /// last export. Import merges — re-importing never doubles memories.
  Future<void> _importBackup() async {
    final String path = _importPathController.text.trim();
    if (path.isEmpty) {
      if (mounted) setState(() => _backupNote = 'Enter the backup file path first (export a backup to fill it in).');
      return;
    }
    final bool? yes = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => AlertDialog(
        title: const Text('Restore backup?'),
        content: const Text('This merges the backup into your current data. Memories are de-duplicated; nothing is overwritten blindly.'),
        actions: <Widget>[
          TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.of(ctx).pop(true), child: const Text('Restore')),
        ],
      ),
    );
    if (yes != true) return;
    try {
      final String raw = await File(path).readAsString();
      final Map<String, dynamic> backup = jsonDecode(raw) as Map<String, dynamic>;
      final Map<String, dynamic> result = await ApiService().importBackup(backup, confirm: true);
      if (mounted) {
        setState(() => _backupNote = 'Backup restored: ${result['imported']}');
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Backup restored.')));
      }
      await _loadSecurity();
    } catch (e) {
      if (mounted) setState(() => _backupNote = 'Backup restore failed: $e');
    }
  }

  /// Phase 10: erase ALL local data on the backend. Two confirmations,
  /// no undo. Tokens and the encryption key are kept (delete them
  /// explicitly if you want a full reset).
  Future<void> _eraseData() async {
    final bool? yes = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => AlertDialog(
        title: const Text('Erase all my data?'),
        content: const Text('This deletes every memory, personality sample, video, message, reminder and document on the backend. There is no undo.'),
        actions: <Widget>[
          TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.of(ctx).pop(true), child: const Text('Erase everything')),
        ],
      ),
    );
    if (yes != true) return;
    try {
      final Map<String, dynamic> result = await ApiService().eraseAllData(confirm: true);
      if (mounted) {
        setState(() {
          _backupNote = 'All data erased: ${result['deleted']}';
          _profile = PersonalityProfile.empty();
          _profileNote = _profile.summary;
        });
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('All local data erased.')));
      }
      await _loadSecurity();
    } catch (e) {
      if (mounted) setState(() => _backupNote = 'Erase failed: $e');
    }
  }

  Future<void> _loadProfile() async {
    try {
      final profile = await ApiService().getPersonalityProfile();
      if (mounted) setState(() { _profile = profile; _profileNote = profile.summary; });
    } catch (e) {
      if (mounted) setState(() => _profileNote = 'Personality unavailable — is the backend running? ($e)');
    }
  }

  Future<void> _addSample() async {
    final text = _sampleController.text.trim();
    if (text.length < 3) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Write a longer sample first (at least 3 characters).')));
      return;
    }
    try {
      final profile = await ApiService().addPersonalitySample(text);
      _sampleController.clear();
      if (mounted) {
        setState(() { _profile = profile; _profileNote = profile.summary; });
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Sample added — your style profile was updated.')));
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not add sample: $e')));
    }
  }

  Future<void> _resetProfile() async {
    final bool? yes = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => AlertDialog(
        title: const Text('Reset personality?'),
        content: const Text('This deletes all your style samples. The AI will go back to its default style.'),
        actions: <Widget>[
          TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.of(ctx).pop(true), child: const Text('Reset')),
        ],
      ),
    );
    if (yes != true) return;
    try {
      await ApiService().resetPersonality();
      if (mounted) {
        setState(() { _profile = PersonalityProfile.empty(); _profileNote = _profile.summary; _styleResult = ''; });
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Personality reset.')));
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not reset: $e')));
    }
  }

  Future<void> _testStyle() async {
    try {
      final reply = await ApiService().styleTest('Hello, how are you?');
      if (mounted) setState(() => _styleResult = reply);
    } catch (e) {
      if (mounted) setState(() => _styleResult = 'Style test failed: $e');
    }
  }

  @override
  void dispose() {
    _sampleController.dispose();
    _importPathController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Settings')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          const Text('Servers', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          const Text('Select the server you want to connect to. Changing the server will log you out, then log in on that server.'),
          const SizedBox(height: 8),
          ServerPicker(
            onSelected: (ServerProfile profile, bool changed) async {
              if (!changed) return;
              await ApiService().logout();
              if (mounted) widget.onLoggedOut();
            },
          ),
          const Divider(height: 32),
          const Text('Personality', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          const Text('Teach Digital You your style with your own messages. It learns greetings, tone and reply length — it never pretends to be literally you, and it never agrees to meetings or payments on your behalf.'),
          const SizedBox(height: 8),
          Text(_profileNote),
          if (_profile.learned) Text('Top words: ${_profile.topWords.join(', ')}'),
          const SizedBox(height: 8),
          TextField(
            controller: _sampleController,
            decoration: const InputDecoration(
              labelText: 'Add a sample message (your own words)',
              hintText: 'Hello, how is work today?',
              border: OutlineInputBorder(),
            ),
            maxLines: 3,
          ),
          const SizedBox(height: 8),
          Row(
            children: <Widget>[
              FilledButton(onPressed: _addSample, child: const Text('Add sample')),
              const SizedBox(width: 8),
              OutlinedButton(onPressed: _testStyle, child: const Text('Test my style')),
              const SizedBox(width: 8),
              TextButton(onPressed: _resetProfile, child: const Text('Reset')),
            ],
          ),
          if (_styleResult.isNotEmpty) Text('Style test reply: $_styleResult'),
          const Divider(height: 32),
          const Text('Security', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          Text(_securityNote),
          if (_biometricNote.isNotEmpty) Text(_biometricNote),
          const SizedBox(height: 8),
          SwitchListTile(
            title: const Text('Lock app with biometrics'),
            subtitle: const Text('Fingerprint / face / device PIN on startup. Turning it on needs one unlock first.'),
            value: _lockOn,
            onChanged: _toggleLock,
          ),
          OutlinedButton(onPressed: _testBiometrics, child: const Text('Test my unlock')),
          const SizedBox(height: 16),
          const Text('Backup & data', style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          const Text('Backups are local JSON files on your phone — memories, personality, settings, reminders, documents. They never contain tokens or secrets. Keep the file somewhere safe.'),
          const SizedBox(height: 8),
          Row(
            children: <Widget>[
              FilledButton(onPressed: _exportBackup, child: const Text('Export backup')),
              const SizedBox(width: 8),
              OutlinedButton(onPressed: _importBackup, child: const Text('Restore backup')),
            ],
          ),
          const SizedBox(height: 8),
          TextField(
            controller: _importPathController,
            decoration: const InputDecoration(
              labelText: 'Backup file path (filled in after an export)',
              border: OutlineInputBorder(),
            ),
          ),
          if (_backupNote.isNotEmpty) ...<Widget>[const SizedBox(height: 8), Text(_backupNote)],
          const SizedBox(height: 8),
          TextButton(
            onPressed: _eraseData,
            child: const Text('Erase all my data…', style: TextStyle(color: Colors.red)),
          ),
          const SettingsExtras(),
          const Divider(height: 32),
          ListTile(
            leading: const Icon(Icons.logout),
            title: Text('Logout (${ApiService.authUsername ?? 'user'})'),
            subtitle: const Text('Another user will use their own login. They cannot see your data.'),
            onTap: () async {
              await ApiService().logout();
              if (mounted) widget.onLoggedOut();
            },
          ),
          ListTile(
            leading: const Icon(Icons.info_outline),
            title: const Text('About'),
            subtitle: const Text('Digital You v1.3.3 — fast chat, reminders, family mode, offline pack. Your data stays on your own server.'),
            onTap: () => showAboutDialog(
              context: context,
              applicationName: 'Digital You',
              applicationVersion: ApiService.appVersion,
              children: const <Widget>[
                Text('Your data stays on your own server. '
                    'The password vault stays only on this phone.'),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
