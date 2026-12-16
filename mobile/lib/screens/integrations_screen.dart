import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../services/api_service.dart';
import '../widgets/skeleton.dart';
import 'ai_providers_screen.dart';

/// Link your apps — v1.3.0.
///
/// Simple, easy English only on this screen. The user pastes their own
/// keys/tokens here; the backend stores them encrypted and only ever
/// sends back a masked value (****1234). Snapchat cannot be linked:
/// it has no approved API for personal chats.
class IntegrationsScreen extends StatefulWidget {
  const IntegrationsScreen({super.key});

  @override
  State<IntegrationsScreen> createState() => _IntegrationsScreenState();
}

class _IntegrationsScreenState extends State<IntegrationsScreen> {
  final ApiService _api = ApiService();
  List<IntegrationStatus> _apps = <IntegrationStatus>[];
  bool _loading = true;
  String? _error;

  /// platform -> field key -> controller. Controllers stay across
  /// reloads so an open tile and typed text are not lost; after Save
  /// or Remove that app's fields are cleared (the saved value shows
  /// as a masked hint).
  final Map<String, Map<String, TextEditingController>> _controllers =
      <String, Map<String, TextEditingController>>{};
  final Map<String, bool> _showSecret = <String, bool>{};
  String? _busy; // "platform:action" currently running
  final Map<String, String> _result = <String, String>{};

  final TextEditingController _waTo = TextEditingController();
  final TextEditingController _waMessage = TextEditingController(
      text: 'Hello! This is a test message from Digital You.');

  static const Map<String, IconData> _icons = <String, IconData>{
    'whatsapp': Icons.chat_outlined,
    'telegram': Icons.send_outlined,
    'gmail': Icons.mail_outline,
    'messenger': Icons.forum_outlined,
    'instagram': Icons.camera_alt_outlined,
    'snapchat': Icons.block_outlined,
  };

  /// Short, simple steps. Shown instead of the backend guide text so
  /// this screen stays in easy English.
  static const Map<String, List<String>> _guides = <String, List<String>>{
    'whatsapp': <String>[
      'Open developers.facebook.com and make a Meta developer account.',
      'Tap Create App. Choose Business.',
      'Add WhatsApp to the app. Add and verify your business number.',
      'Open WhatsApp, then API Setup. Copy the Phone Number ID and the Access Token.',
      'Paste them below. Tap Save, then Test.',
      'This is for a business number only. A personal WhatsApp account cannot be linked.',
    ],
    'telegram': <String>[
      'Open Telegram. Search for @BotFather.',
      'Send /newbot. Give your bot a name.',
      'BotFather will give you a token. Copy it.',
      'Paste it below. Tap Save, then Test.',
    ],
    'gmail': <String>[
      'Open console.cloud.google.com. Make a project. Turn on the Gmail API.',
      'Open APIs & Services, then Credentials. Make an OAuth Client ID (Desktop app).',
      'Open developers.google.com/oauthplayground. Add your Client ID and Secret, allow Gmail, and copy the Refresh Token.',
      'Paste all three below. Tap Save, then Test.',
      'Never type your Gmail password here.',
    ],
    'messenger': <String>[
      'Open developers.facebook.com and make an app. Add Messenger.',
      'Link your Facebook Page. Make a Page Access Token.',
      'Paste the Page ID and token below. Tap Save, then Test.',
      'This works for a Facebook Page only, not a personal account.',
    ],
    'instagram': <String>[
      'Make your Instagram account Business or Creator. Link it to a Facebook Page.',
      'Open developers.facebook.com and make an app. Add Instagram and make a token.',
      'Paste the Account ID and token below. Tap Save, then Test.',
    ],
    'snapchat': <String>[
      'Snapchat does not let other apps read or send personal chats.',
      'So Snapchat cannot be linked here.',
    ],
  };

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    for (final Map<String, TextEditingController> perApp
        in _controllers.values) {
      for (final TextEditingController c in perApp.values) {
        c.dispose();
      }
    }
    _waTo.dispose();
    _waMessage.dispose();
    super.dispose();
  }

  Future<void> _load({bool silent = false}) async {
    // Silent reload after Save/Remove: keep the list, scroll position
    // and open tiles instead of flashing the skeleton from the top.
    if (!silent) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }
    try {
      final List<IntegrationStatus> apps = await _api.listIntegrations();
      if (!mounted) return;
      for (final IntegrationStatus app in apps) {
        final Map<String, TextEditingController> perApp = _controllers
            .putIfAbsent(app.platform, () => <String, TextEditingController>{});
        for (final Map<String, dynamic> field in app.fields) {
          perApp.putIfAbsent(
              field['key'].toString(), () => TextEditingController());
        }
      }
      setState(() {
        _apps = apps;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error =
            'Could not reach the server. Check your internet and try again.';
        _loading = false;
      });
    }
  }

  void _snack(String text) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _openUrl(String url) async {
    final Uri? uri = Uri.tryParse(url);
    if (uri == null || url.isEmpty) return;
    bool ok = false;
    try {
      ok = await launchUrl(uri, mode: LaunchMode.externalApplication);
    } catch (_) {}
    if (!ok) _snack('Could not open the link.');
  }

  void _clearFields(String platform) {
    final Map<String, TextEditingController>? perApp = _controllers[platform];
    if (perApp == null) return;
    for (final TextEditingController c in perApp.values) {
      c.clear();
    }
  }

  Future<void> _save(IntegrationStatus app) async {
    final Map<String, String> fields = <String, String>{};
    for (final Map<String, dynamic> field in app.fields) {
      final String key = field['key'].toString();
      final String label = field['label']?.toString() ?? key;
      final String value = _controllers[app.platform]?[key]?.text.trim() ?? '';
      fields[key] = value;
      // Optional fields (e.g. Gmail address) may stay blank. A blank
      // box also keeps the value already saved, so a saved secret
      // never has to be pasted again just to change one field.
      final bool optional = field['optional'] as bool? ??
          label.toLowerCase().contains('optional');
      final bool hasSaved = (app.values[key]?.toString() ?? '').isNotEmpty;
      if (value.isEmpty && !optional && !hasSaved) {
        _snack('Please fill in $label, then tap Save.');
        return;
      }
    }
    setState(() => _busy = '${app.platform}:save');
    try {
      await _api.saveIntegration(app.platform, fields);
      _clearFields(app.platform);
      if (!mounted) return;
      setState(() => _result[app.platform] = 'Saved. Now tap Test.');
      _snack('${app.displayName} saved.');
      await _load(silent: true);
    } catch (e) {
      // Show the backend's own simple-English reason, not a generic one.
      final String msg = ApiService.friendlyError(e);
      if (mounted) setState(() => _result[app.platform] = '⚠️ $msg');
      _snack(msg);
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  Future<void> _test(IntegrationStatus app) async {
    setState(() => _busy = '${app.platform}:test');
    try {
      final Map<String, dynamic> result =
          await _api.testIntegration(app.platform);
      if (!mounted) return;
      final bool reachable = result['reachable'] as bool? ?? false;
      setState(() {
        _result[app.platform] = reachable
            ? '✅ Connected. It works.'
            : '⚠️ Not working yet. ${result['message'] ?? ''}';
      });
    } catch (e) {
      if (!mounted) return;
      setState(
          () => _result[app.platform] = '⚠️ ${ApiService.friendlyError(e)}');
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  Future<void> _disconnect(IntegrationStatus app) async {
    final bool? confirm = await showDialog<bool>(
      context: context,
      builder: (BuildContext context) => AlertDialog(
        title: Text('Remove ${app.displayName}?'),
        content: const Text(
            'Your saved key will be deleted from the server. You can add it again later.'),
        actions: <Widget>[
          TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('No')),
          FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Yes, remove')),
        ],
      ),
    );
    if (confirm != true) return;
    setState(() => _busy = '${app.platform}:delete');
    try {
      await _api.deleteIntegration(app.platform);
      _clearFields(app.platform);
      if (!mounted) return;
      setState(() => _result[app.platform] = 'Removed. Not connected now.');
      _snack('${app.displayName} removed.');
      await _load(silent: true);
    } catch (e) {
      _snack(ApiService.friendlyError(e));
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  Future<void> _sendWhatsAppTest() async {
    final String to = _waTo.text.trim();
    final String message = _waMessage.text.trim();
    if (to.isEmpty || message.isEmpty) {
      _snack(
          'Type a number and a message. Start the number with the country code, like 923001234567.');
      return;
    }
    setState(() => _busy = 'whatsapp:send-test');
    try {
      final Map<String, dynamic> result =
          await _api.whatsappSendTest(to, message);
      if (!mounted) return;
      final bool sent = result['sent'] as bool? ?? false;
      setState(() {
        _result['whatsapp'] = sent
            ? '✅ Test message sent.'
            : '⚠️ Message not sent. ${result['message'] ?? ''}';
      });
      _snack(sent
          ? 'Test message sent.'
          : 'Message not sent. See the note below.');
    } catch (e) {
      _snack(ApiService.friendlyError(e));
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Link your apps'),
        actions: <Widget>[
          IconButton(
              icon: const Icon(Icons.refresh),
              tooltip: 'Reload',
              onPressed: _loading ? null : _load),
        ],
      ),
      body: _loading
          ? const SkeletonList()
          : _error != null
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: <Widget>[
                        Text(_error!, textAlign: TextAlign.center),
                        const SizedBox(height: 12),
                        FilledButton.icon(
                            onPressed: _load,
                            icon: const Icon(Icons.refresh),
                            label: const Text('Try again')),
                      ],
                    ),
                  ),
                )
              : RefreshIndicator(
                  onRefresh: _load,
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: <Widget>[
                      _aiCard(),
                      const SizedBox(height: 8),
                      const Padding(
                        padding:
                            EdgeInsets.symmetric(horizontal: 4, vertical: 8),
                        child: Text(
                          'Tap an app. Follow the steps. Paste your key, then tap Save and Test. '
                          'Your key stays safe on your own server. Here you only see the last 4 letters.',
                        ),
                      ),
                      ..._apps.map(_appCard),
                      const SizedBox(height: 12),
                      const Padding(
                        padding: EdgeInsets.symmetric(horizontal: 4),
                        child: Text(
                          'Note: a personal WhatsApp, Messenger or Instagram account cannot be linked. '
                          'Only business accounts work. Never type your password here. Only paste a key or token.',
                          style: TextStyle(fontSize: 12),
                        ),
                      ),
                    ],
                  ),
                ),
    );
  }

  Widget _aiCard() {
    return Card(
      child: ListTile(
        leading: const Icon(Icons.smart_toy_outlined),
        title: const Text('Muse / AI'),
        subtitle: const Text('Choose which AI answers your chats.'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(
              builder: (BuildContext context) => const AiProvidersScreen()),
        ),
      ),
    );
  }

  Widget _appCard(IntegrationStatus app) {
    final bool unavailable = app.unavailable || app.platform == 'snapchat';
    final String status = unavailable
        ? 'Cannot be linked'
        : app.configured
            ? '✅ Connected with your saved key'
            : app.envConfigured
                ? 'Server key is set — save your own key to link'
                : 'Not connected';
    final List<String> guide = _guides[app.platform] ?? app.guide;
    return Card(
      child: ExpansionTile(
        key: PageStorageKey<String>('app-${app.platform}'),
        leading: Icon(_icons[app.platform] ?? Icons.hub_outlined),
        title: Text(app.displayName.isEmpty ? app.platform : app.displayName),
        subtitle: Text(status),
        trailing: Chip(
          label: Text(unavailable
              ? 'Cannot link'
              : (app.configured ? 'Connected' : 'Not connected')),
        ),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        expandedCrossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          if (guide.isNotEmpty) ...<Widget>[
            const Text('How to connect:',
                style: TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            for (int i = 0; i < guide.length; i++)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Text('${i + 1}. ${guide[i]}'),
              ),
            const SizedBox(height: 4),
          ],
          if (app.setupUrl.isNotEmpty)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                onPressed: () => _openUrl(app.setupUrl),
                icon: const Icon(Icons.open_in_new, size: 18),
                label: const Text('Open help page'),
              ),
            ),
          if (!unavailable) ...<Widget>[
            const SizedBox(height: 8),
            for (final Map<String, dynamic> field in app.fields)
              _field(app, field),
            const SizedBox(height: 4),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                FilledButton.icon(
                  onPressed: _busy != null ? null : () => _save(app),
                  icon: _busy == '${app.platform}:save'
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.save_outlined),
                  label: const Text('Save'),
                ),
                OutlinedButton.icon(
                  onPressed: _busy != null ? null : () => _test(app),
                  icon: _busy == '${app.platform}:test'
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.wifi_tethering_outlined),
                  label: const Text('Test'),
                ),
                if (app.configured)
                  OutlinedButton.icon(
                    onPressed: _busy != null ? null : () => _disconnect(app),
                    icon: const Icon(Icons.link_off_outlined),
                    label: const Text('Remove'),
                  ),
              ],
            ),
          ],
          if (_result[app.platform] != null) ...<Widget>[
            const SizedBox(height: 10),
            Text(_result[app.platform]!,
                style: const TextStyle(fontStyle: FontStyle.italic)),
          ],
          if (app.platform == 'whatsapp' &&
              app.configured &&
              !unavailable) ...<Widget>[
            const Divider(height: 32),
            const Text('Send a test message',
                style: TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            const Text(
              'Send a test message to your own number. WhatsApp may only allow a ready-made template first, '
              'or a free reply within 24 hours after the person messages you.',
              style: TextStyle(fontSize: 12),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _waTo,
              keyboardType: TextInputType.phone,
              decoration: const InputDecoration(
                labelText: 'Number (with country code)',
                hintText: '923001234567',
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _waMessage,
              maxLines: 2,
              decoration: const InputDecoration(
                  labelText: 'Message', border: OutlineInputBorder()),
            ),
            const SizedBox(height: 8),
            FilledButton.icon(
              onPressed: _busy != null ? null : _sendWhatsAppTest,
              icon: _busy == 'whatsapp:send-test'
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.send_outlined),
              label: const Text('Send test'),
            ),
          ],
        ],
      ),
    );
  }

  Widget _field(IntegrationStatus app, Map<String, dynamic> field) {
    final String key = field['key'].toString();
    final String label = field['label']?.toString() ?? key;
    final bool secret = field['secret'] as bool? ?? false;
    final String saved = app.values[key]?.toString() ?? '';
    final String showKey = '${app.platform}:$key';
    final bool show = _showSecret[showKey] ?? false;
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: TextField(
        controller: _controllers[app.platform]?[key],
        obscureText: secret && !show,
        autocorrect: false,
        enableSuggestions: false,
        decoration: InputDecoration(
          labelText: label,
          hintText: saved.isEmpty ? null : 'Saved: $saved',
          helperText: saved.isEmpty
              ? null
              : 'Saved. Leave blank to keep it, or paste a new one to change it.',
          border: const OutlineInputBorder(),
          suffixIcon: secret
              ? IconButton(
                  icon: Icon(show
                      ? Icons.visibility_off_outlined
                      : Icons.visibility_outlined),
                  tooltip: show ? 'Hide' : 'Show',
                  onPressed: () => setState(() => _showSecret[showKey] = !show),
                )
              : null,
        ),
      ),
    );
  }
}
