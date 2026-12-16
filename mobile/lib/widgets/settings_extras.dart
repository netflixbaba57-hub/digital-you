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

  String? _updateUrl;

  Future<void> _load() async {
    // Local prefs first and on their own: a slow/dead server must not
    // leave the switches showing wrong values.
    try {
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      if (mounted) {
        setState(() {
          _wake = prefs.getBool('wake_word_enabled') ?? false;
          _voiceLang = prefs.getString('voice_language') ?? 'auto';
        });
      }
    } catch (_) {}
    try {
      final List<List<Map<String, dynamic>>> both =
          await Future.wait(<Future<List<Map<String, dynamic>>>>[
        ApiService().pendingUsers(),
        ApiService().listUsers(),
      ]);
      if (mounted) {
        setState(() {
          _pending = both[0];
          _users = both[1];
        });
      }
    } catch (_) {}
  }

  static int _versionCompare(String a, String b) {
    final List<int> pa =
        a.split('.').map((String s) => int.tryParse(s) ?? 0).toList();
    final List<int> pb =
        b.split('.').map((String s) => int.tryParse(s) ?? 0).toList();
    for (int i = 0; i < 3; i++) {
      final int d = (i < pa.length ? pa[i] : 0) - (i < pb.length ? pb[i] : 0);
      if (d != 0) return d;
    }
    return 0;
  }

  Future<void> _downloadOffline() async {
    setState(() => _note = 'Downloading offline pack...');
    try {
      final Map<String, dynamic> pack = await ApiService().offlinePack();
      final int n = await OfflineService.savePack(pack);
      if (mounted) {
        setState(() => _note = 'Offline pack saved: $n answers on this phone. '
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
      if (latest.isNotEmpty &&
          _versionCompare(latest, ApiService.appVersion) > 0) {
        setState(() {
          _note = 'New version $latest is ready. ${info['notes'] ?? ''}';
          final String url = info['download_url'] as String? ?? '';
          _updateUrl = url.isEmpty ? null : url;
        });
      } else {
        setState(() =>
            _note = 'You have the latest version (${ApiService.appVersion}).');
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
            setState(() => _wake = v); // instant
            final SharedPreferences prefs =
                await SharedPreferences.getInstance();
            await prefs.setBool('wake_word_enabled', v);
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
              setState(() => _voiceLang = v);
              final SharedPreferences prefs =
                  await SharedPreferences.getInstance();
              await prefs.setString('voice_language', v);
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
              setState(() => _note = 'Scheduling reminder alerts…');
              try {
                final List<Map<String, dynamic>> reminders =
                    await ApiService().listReminders();
                await NotificationService.scheduleReminders(reminders);
                if (mounted) {
                  setState(() => _note =
                      '${reminders.length} reminder(s) scheduled on this phone.');
                }
              } catch (e) {
                if (mounted) {
                  setState(() => _note = 'Reminder alerts failed: $e');
                }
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
        if (_updateUrl != null) ...<Widget>[
          const SizedBox(height: 8),
          FilledButton.icon(
            onPressed: () async {
              final Uri? uri = Uri.tryParse(_updateUrl!);
              bool ok = false;
              if (uri != null) {
                try {
                  ok = await launchUrl(uri,
                      mode: LaunchMode.externalApplication);
                } catch (_) {}
              }
              if (!ok && mounted) {
                setState(() => _note = 'Could not open the update link.');
              }
            },
            icon: const Icon(Icons.system_update_outlined),
            label: const Text('Open update page'),
          ),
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
              appearance.value = (
                mode: v == 'dark'
                    ? ThemeMode.dark
                    : v == 'light'
                        ? ThemeMode.light
                        : ThemeMode.system,
                fontScale: appearance.value.fontScale,
              );
              if (mounted) setState(() {});
              final SharedPreferences prefs =
                  await SharedPreferences.getInstance();
              await prefs.setString('theme_mode', v);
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
            onChanged: (double v) {
              appearance.value = (mode: appearance.value.mode, fontScale: v);
              setState(() {});
            },
            onChangeEnd: (double v) async {
              final SharedPreferences prefs =
                  await SharedPreferences.getInstance();
              await prefs.setDouble('font_scale', v);
            },
          ),
        ),
        const Divider(height: 32),
        const Text('Backup, usage and floating button',
            style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
        const SizedBox(height: 4),
        const Text('Backup and restore are above (Export backup, then Share '
            'backup to keep the file safe). Usage shows your counts.'),
        const SizedBox(height: 8),
        Wrap(spacing: 8, children: <Widget>[
          OutlinedButton.icon(
            onPressed: () async {
              try {
                final Map<String, dynamic> u = await ApiService().usageReport();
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
        const Text('Floating button: there is no floating button in this '
            'build (it covered the chat send button). Call mode is in '
            'the menu: Call Digital You. A button over other apps is '
            'not in this build.'),
        if (_pending.isNotEmpty || _users.isNotEmpty) ...<Widget>[
          const Divider(height: 32),
          const Text('Family accounts (owner)',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          const Text('Approve new accounts and set roles. Family = normal use. '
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
                    setState(() => _note = 'Approving ${u['username']}…');
                    try {
                      await ApiService().approveUser((u['id'] as num).toInt());
                      if (mounted) {
                        setState(() => _note = '${u['username']} approved.');
                      }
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
                    final bool? yes = await showDialog<bool>(
                      context: context,
                      builder: (BuildContext ctx) => AlertDialog(
                        title: Text('Reject ${u['username']}?'),
                        content: const Text(
                            'This account will not be able to log in.'),
                        actions: <Widget>[
                          TextButton(
                              onPressed: () => Navigator.pop(ctx, false),
                              child: const Text('Cancel')),
                          FilledButton(
                              onPressed: () => Navigator.pop(ctx, true),
                              child: const Text('Reject')),
                        ],
                      ),
                    );
                    if (yes != true) return;
                    setState(() => _note = 'Rejecting ${u['username']}…');
                    try {
                      await ApiService().approveUser((u['id'] as num).toInt(),
                          approve: false);
                      if (mounted) {
                        setState(() => _note = '${u['username']} rejected.');
                      }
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
              subtitle: Text(
                  '${u['role'] ?? 'family'} • ${u['status'] ?? 'approved'}'),
              trailing: DropdownButton<String>(
                value: <String>['owner', 'family', 'limited', 'kids']
                        .contains(u['role'])
                    ? u['role'] as String
                    : 'family',
                items: const <DropdownMenuItem<String>>[
                  DropdownMenuItem<String>(
                      value: 'owner', child: Text('Owner')),
                  DropdownMenuItem<String>(
                      value: 'family', child: Text('Family')),
                  DropdownMenuItem<String>(
                      value: 'limited', child: Text('Limited')),
                  DropdownMenuItem<String>(
                      value: 'kids', child: Text('Kids (study only)')),
                ],
                onChanged: (String? role) async {
                  if (role == null) return;
                  setState(() => _note = 'Changing ${u['username']} to $role…');
                  try {
                    await ApiService()
                        .setUserRole((u['id'] as num).toInt(), role);
                    await _load();
                  } catch (e) {
                    if (mounted) {
                      setState(() => _note = 'Role change failed: $e');
                    }
                  }
                },
              ),
            ),
        ],
      ],
    );
  }
}
