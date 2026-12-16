import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher/url_launcher.dart';

import '../services/api_service.dart';
import '../services/notification_service.dart';
import '../main.dart' show appearance;
import '../services/offline_service.dart';

/// Extra settings: wake word, voice language, offline pack, update
/// check, owner account approval + family roles. Simple English.
class SettingsExtras extends StatefulWidget {
  const SettingsExtras({super.key});
  @override
  State<SettingsExtras> createState() => _SettingsExtrasState();
}

class _SettingsExtrasState extends State<SettingsExtras> {
  bool _wake = false;
  String _voiceLang = 'auto';
  String _note = '';
  List<Map<String, dynamic>> _pending = <Map<String, dynamic>>[];
  List<Map<String, dynamic>> _users = <Map<String, dynamic>>[];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    final List<Map<String, dynamic>> pending =
        await ApiService().pendingUsers();
    final List<Map<String, dynamic>> users = await ApiService().listUsers();
    if (!mounted) return;
    setState(() {
      _wake = prefs.getBool('wake_word_enabled') ?? false;
      _voiceLang = prefs.getString('voice_language') ?? 'auto';
      _pending = pending;
      _users = users;
    });
  }

  Future<void> _downloadOffline() async {
    setState(() => _note = 'Downloading offline pack...');
    try {
      final Map<String, dynamic> pack = await ApiService().offlinePack();
      final int n = await OfflineService.savePack(pack);
      if (mounted) {
        setState(() => _note =
            'Offline pack saved: $n answers on this phone. '
            'Common questions will answer with no internet.');
      }
    } catch (e) {
      if (mounted) setState(() => _note = 'Offline pack failed: $e');
    }
  }

  Future<void> _checkUpdate() async {
    setState(() => _note = 'Checking for update...');
    try {
      final Map<String, dynamic> info = await ApiService().appVersionInfo();
      final String latest = info['latest_version'] as String? ?? '';
      if (!mounted) return;
      if (latest.isNotEmpty && latest != ApiService.appVersion) {
        setState(() => _note =
            'New version $latest is ready. ${info['notes'] ?? ''}');
        final Uri? uri = Uri.tryParse(info['download_url'] as String? ?? '');
        if (uri != null) {
          await launchUrl(uri, mode: LaunchMode.externalApplication);
        }
      } else {
        setState(() => _note =
            'You have the latest version (${ApiService.appVersion}).');
      }
    } catch (e) {
      if (mounted) setState(() => _note = 'Update check failed: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const Divider(height: 32),
        const Text('Voice and offline',
            style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
        SwitchListTile(
          title: const Text('Wake word: "Hey Digital You"'),
          subtitle: const Text(
              'Open the + menu in chat, tap Wake word, say the phrase. '
              'Always-on listening needs a custom model and is not on.'),
          value: _wake,
          onChanged: (bool v) async {
            final SharedPreferences prefs =
                await SharedPreferences.getInstance();
            await prefs.setBool('wake_word_enabled', v);
            if (mounted) setState(() => _wake = v);
          },
        ),
        ListTile(
          title: const Text('Voice language'),
          subtitle: Text(_voiceLang == 'ur'
              ? 'Urdu voice (download ur_PK-fasih-medium on the server)'
              : _voiceLang == 'en'
                  ? 'English voice'
                  : 'Auto: Urdu for Urdu/Roman Urdu, English otherwise'),
          trailing: DropdownButton<String>(
            value: _voiceLang,
            items: const <DropdownMenuItem<String>>[
              DropdownMenuItem<String>(value: 'auto', child: Text('Auto')),
              DropdownMenuItem<String>(value: 'en', child: Text('English')),
              DropdownMenuItem<String>(value: 'ur', child: Text('Urdu')),
            ],
            onChanged: (String? v) async {
              if (v == null) return;
              final SharedPreferences prefs =
                  await SharedPreferences.getInstance();
              await prefs.setString('voice_language', v);
              if (mounted) setState(() => _voiceLang = v);
            },
          ),
        ),
        Wrap(spacing: 8, children: <Widget>[
          OutlinedButton.icon(
            onPressed: _downloadOffline,
            icon: const Icon(Icons.download_for_offline_outlined),
            label: const Text('Download offline pack'),
          ),
          OutlinedButton.icon(
            onPressed: _checkUpdate,
            icon: const Icon(Icons.system_update_outlined),
            label: const Text('Check for update'),
          ),
          OutlinedButton.icon(
            onPressed: () async {
              final List<Map<String, dynamic>> reminders =
                  await ApiService().listReminders();
              await NotificationService.scheduleReminders(reminders);
              if (mounted) {
                setState(() => _note =
                    '${reminders.length} reminder(s) scheduled on this phone.');
              }
            },
            icon: const Icon(Icons.notifications_active_outlined),
            label: const Text('Schedule reminder alerts'),
          ),
        ]),
        if (_note.isNotEmpty) ...<Widget>[
          const SizedBox(height: 8),
          Text(_note),
        ],
        const Divider(height: 32),
        const Text('Appearance',
            style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
        ListTile(
          title: const Text('Theme'),
          trailing: DropdownButton<String>(
            value: appearance.value.mode == ThemeMode.dark
                ? 'dark'
                : appearance.value.mode == ThemeMode.light
                    ? 'light'
                    : 'system',
            items: const <DropdownMenuItem<String>>[
              DropdownMenuItem<String>(value: 'system', child: Text('System')),
              DropdownMenuItem<String>(value: 'light', child: Text('Light')),
              DropdownMenuItem<String>(value: 'dark', child: Text('Dark')),
            ],
            onChanged: (String? v) async {
              if (v == null) return;
              final SharedPreferences prefs =
                  await SharedPreferences.getInstance();
              await prefs.setString('theme_mode', v);
              appearance.value = (
                mode: v == 'dark'
                    ? ThemeMode.dark
                    : v == 'light'
                        ? ThemeMode.light
                        : ThemeMode.system,
                fontScale: appearance.value.fontScale,
              );
              if (mounted) setState(() {});
            },
          ),
        ),
        ListTile(
          title: const Text('Font size'),
          subtitle: Slider(
            value: appearance.value.fontScale,
            min: 0.85,
            max: 1.4,
            divisions: 11,
            label: appearance.value.fontScale.toStringAsFixed(2),
            onChanged: (double v) async {
              appearance.value =
                  (mode: appearance.value.mode, fontScale: v);
              final SharedPreferences prefs =
                  await SharedPreferences.getInstance();
              await prefs.setDouble('font_scale', v);
              if (mounted) setState(() {});
            },
          ),
        ),
        const Divider(height: 32),
        const Text('Backup, usage and floating button',
            style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
        const SizedBox(height: 4),
        const Text(
            'Backup downloads your own data as a zip. Restore: upload '
            'that zip from chat attachments and say restore, or use the '
            'server restore endpoint. Usage shows your counts.'),
        const SizedBox(height: 8),
        Wrap(spacing: 8, children: <Widget>[
          OutlinedButton.icon(
            onPressed: () async {
              final String url =
                  '${ApiService().baseUrl}/api/backup';
              final bool ok = await launchUrl(Uri.parse(url),
                  mode: LaunchMode.externalApplication);
              if (!ok && mounted) {
                setState(() => _note = 'Could not open the backup link.');
              }
            },
            icon: const Icon(Icons.backup_outlined),
            label: const Text('Download backup'),
          ),
          OutlinedButton.icon(
            onPressed: () async {
              try {
                final Map<String, dynamic> u =
                    await ApiService().usageReport();
                if (mounted) {
                  setState(() => _note =
                      'Usage: chats ${u['chats']}, memories ${u['memories']}, '
                      'corpus ${u['corpus']}, expenses ${u['expenses']}, '
                      'reminders ${u['reminders']}.');
                }
              } catch (e) {
                if (mounted) setState(() => _note = 'Usage failed: $e');
              }
            },
            icon: const Icon(Icons.bar_chart_outlined),
            label: const Text('Usage report'),
          ),
        ]),
        const SizedBox(height: 8),
        const Text(
            'Floating button: the mic button floats on the chat screen '
            'and opens Call mode. For a button over OTHER apps, Android '
            'needs the "Display over other apps" permission: Android '
            'Settings -> Apps -> Digital You -> Display over other apps '
            '-> Allow. True system overlay service is not in this build; '
            'the in-app floating button works now.'),
        if (_pending.isNotEmpty || _users.isNotEmpty) ...<Widget>[
          const Divider(height: 32),
          const Text('Family accounts (owner)',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          const Text(
              'Approve new accounts and set roles. Family = normal use. '
              'Limited = chat, memory, dictionary, reminders. '
              'Kids = safe study only (chat + dictionary).'),
          for (final Map<String, dynamic> u in _pending)
            ListTile(
              title: Text('${u['username']} (waiting)'),
              trailing: Row(mainAxisSize: MainAxisSize.min, children: <Widget>[
                IconButton(
                  icon: const Icon(Icons.check_circle, color: Colors.green),
                  tooltip: 'Approve',
                  onPressed: () async {
                    try {
                      await ApiService()
                          .approveUser((u['id'] as num).toInt());
                      await _load();
                    } catch (e) {
                      if (mounted) setState(() => _note = 'Approve failed: $e');
                    }
                  },
                ),
                IconButton(
                  icon: const Icon(Icons.cancel, color: Colors.red),
                  tooltip: 'Reject',
                  onPressed: () async {
                    try {
                      await ApiService().approveUser(
                          (u['id'] as num).toInt(), approve: false);
                      await _load();
                    } catch (e) {
                      if (mounted) setState(() => _note = 'Reject failed: $e');
                    }
                  },
                ),
              ]),
            ),
          for (final Map<String, dynamic> u in _users)
            ListTile(
              title: Text('${u['username']}'),
              subtitle: Text('${u['role'] ?? 'family'} • ${u['status'] ?? 'approved'}'),
              trailing: DropdownButton<String>(
                value: <String>['owner', 'family', 'limited', 'kids']
                        .contains(u['role'])
                    ? u['role'] as String
                    : 'family',
                items: const <DropdownMenuItem<String>>[
                  DropdownMenuItem<String>(value: 'owner', child: Text('Owner')),
                  DropdownMenuItem<String>(value: 'family', child: Text('Family')),
                  DropdownMenuItem<String>(value: 'limited', child: Text('Limited')),
                  DropdownMenuItem<String>(value: 'kids', child: Text('Kids (study only)')),
                ],
                onChanged: (String? role) async {
                  if (role == null) return;
                  try {
                    await ApiService()
                        .setUserRole((u['id'] as num).toInt(), role);
                    await _load();
                  } catch (e) {
                    if (mounted) setState(() => _note = 'Role change failed: $e');
                  }
                },
              ),
            ),
        ],
      ],
    );
  }
}
