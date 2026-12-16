import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../services/api_service.dart';
import '../widgets/skeleton.dart';

/// Choose your AI — v1.3.0.
///
/// Simple, easy English only on this screen. You cannot log in to
/// Muse inside this app — Muse has no login for other apps, and
/// sharing Muse tokens would break the rules and put the account at
/// risk. Chat uses either Ollama on the user's own server (free) or
/// the user's own Anthropic / OpenAI / Gemini key. Keys are stored
/// encrypted on the backend and only come back masked.
class AiProvidersScreen extends StatefulWidget {
  const AiProvidersScreen({super.key});

  @override
  State<AiProvidersScreen> createState() => _AiProvidersScreenState();
}

class _AiProvidersScreenState extends State<AiProvidersScreen> {
  final ApiService _api = ApiService();
  List<Map<String, dynamic>> _providers = <Map<String, dynamic>>[];
  String _selected = 'ollama';
  bool _loading = true;
  String? _error;
  String? _busy; // "provider:action" currently running
  final Map<String, String> _result = <String, String>{};

  final Map<String, TextEditingController> _keyControllers =
      <String, TextEditingController>{};
  final Map<String, TextEditingController> _modelControllers =
      <String, TextEditingController>{};
  final Map<String, bool> _showKey = <String, bool>{};

  /// Short, simple steps per AI. Shown instead of the backend guide
  /// text so this screen stays in easy English.
  static const Map<String, String> _guides = <String, String>{
    'anthropic':
        'Open the site below. Go to API Keys. Tap Create Key. Copy the key and paste it here. You pay Anthropic for what you use.',
    'openai':
        'Open the site below. Go to API Keys. Tap Create. Copy the key and paste it here. A ChatGPT plan is not the same as an API key. You pay OpenAI for what you use.',
    'gemini':
        'Open the site below. Tap Get API Key. Copy the key and paste it here. A free plan is also there.',
  };

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    for (final TextEditingController c in _keyControllers.values) {
      c.dispose();
    }
    for (final TextEditingController c in _modelControllers.values) {
      c.dispose();
    }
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
      final Map<String, dynamic> data = await _api.getAiProviders();
      if (!mounted) return;
      final List<Map<String, dynamic>> providers =
          (data['providers'] as List<dynamic>? ?? const <dynamic>[])
              .map((dynamic e) => Map<String, dynamic>.from(e as Map))
              .toList();
      for (final Map<String, dynamic> p in providers) {
        final String id = p['provider'].toString();
        _keyControllers.putIfAbsent(id, () => TextEditingController());
        final TextEditingController model =
            _modelControllers.putIfAbsent(id, () => TextEditingController());
        if (model.text.isEmpty) {
          model.text = (p['model']?.toString().isNotEmpty ?? false)
              ? p['model'].toString()
              : (p['default_model']?.toString() ?? '');
        }
      }
      setState(() {
        _providers = providers;
        _selected = data['selected']?.toString() ?? 'ollama';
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

  Future<void> _select(String provider) async {
    if (provider == _selected || _busy != null) return;
    // Picking an AI with no saved key would break chat — stop first.
    if (provider != 'ollama') {
      final Map<String, dynamic>? p = _providers
          .where((Map<String, dynamic> e) => e['provider'] == provider)
          .firstOrNull;
      if (p == null || p['configured'] != true) {
        _snack('Save your key first. Then tap to use it.');
        return;
      }
    }
    final String previous = _selected;
    setState(() {
      _selected = provider;
      _busy = '$provider:select';
    });
    try {
      await _api.selectAiProvider(provider);
      _snack(provider == 'ollama'
          ? 'Now using Ollama on your server. It is free.'
          : 'Done. Chat will now use this AI.');
    } catch (_) {
      if (!mounted) return;
      setState(() => _selected = previous);
      _snack('Could not change. Try again.');
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  Future<void> _save(Map<String, dynamic> p) async {
    final String id = p['provider'].toString();
    final String key = _keyControllers[id]?.text.trim() ?? '';
    final String model = _modelControllers[id]?.text.trim() ?? '';
    if (key.isEmpty) {
      _snack(
          'Paste your key first. A saved key is hidden, so paste it again to save.');
      return;
    }
    setState(() => _busy = '$id:save');
    try {
      await _api.saveAiProvider(id, key, model);
      _keyControllers[id]?.clear();
      if (!mounted) return;
      setState(() => _result[id] =
          'Key saved. Now tap Test. Then tap the circle above to use it.');
      _snack('${p['display_name']} key saved.');
      await _load(silent: true);
    } catch (_) {
      _snack('Could not save. Check the key and try again.');
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  Future<void> _test(Map<String, dynamic> p) async {
    final String id = p['provider'].toString();
    setState(() => _busy = '$id:test');
    try {
      final Map<String, dynamic> result = await _api.testAiProvider(id);
      if (!mounted) return;
      final bool reachable = result['reachable'] as bool? ?? false;
      setState(() {
        _result[id] = reachable
            ? '✅ Connected. Your key works.'
            : '⚠️ Not working yet. ${result['message'] ?? ''}';
      });
    } catch (_) {
      if (!mounted) return;
      setState(() =>
          _result[id] = '⚠️ Test failed. Check your internet and try again.');
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  Future<void> _delete(Map<String, dynamic> p) async {
    final String id = p['provider'].toString();
    final bool? confirm = await showDialog<bool>(
      context: context,
      builder: (BuildContext context) => AlertDialog(
        title: Text('Remove the ${p['display_name']} key?'),
        content: const Text(
            'The key will be deleted from the server. If chat was using this AI, it will go back to Ollama.'),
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
    setState(() => _busy = '$id:delete');
    try {
      await _api.deleteAiProvider(id);
      _keyControllers[id]?.clear();
      if (!mounted) return;
      setState(() => _result[id] = 'Key removed.');
      _snack('${p['display_name']} key removed.');
      await _load(silent: true);
    } catch (_) {
      _snack('Could not remove. Try again.');
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Choose your AI'),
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
                      _museCard(),
                      const SizedBox(height: 16),
                      const Text('Which AI answers your chats?',
                          style: TextStyle(
                              fontSize: 18, fontWeight: FontWeight.bold)),
                      const SizedBox(height: 4),
                      const Text(
                          'Tap a circle to choose. Ollama runs on your own server. It is free.'),
                      const SizedBox(height: 12),
                      _ollamaCard(),
                      ..._providers.map(_providerCard),
                    ],
                  ),
                ),
    );
  }

  Widget _museCard() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            const Row(
              children: <Widget>[
                Icon(Icons.link_off_outlined),
                SizedBox(width: 8),
                Expanded(
                  child: Text('About Muse',
                      style:
                          TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
                ),
              ],
            ),
            const SizedBox(height: 8),
            const Text(
              'You cannot log in to Muse inside this app. Muse has no login for other apps. '
              'Tap below to open Muse. Or add your own AI key here.',
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              onPressed: () => _openUrl('https://muse.ai'),
              icon: const Icon(Icons.open_in_new),
              label: const Text('Open muse.ai'),
            ),
          ],
        ),
      ),
    );
  }

  Widget _radio(String value) {
    final bool active = _selected == value;
    return Icon(
      active ? Icons.radio_button_checked : Icons.radio_button_unchecked,
      color: active ? Theme.of(context).colorScheme.primary : null,
    );
  }

  Widget _ollamaCard() {
    // Ollama is only for the owner, Yasir. Normal users add their
    // own Gemini / Claude / OpenAI key below (server also enforces).
    final bool isOwner =
        (ApiService.authUsername ?? '').toLowerCase() == 'yasir';
    if (!isOwner) {
      return const Card(
        child: ListTile(
          leading: Icon(Icons.lock_outline),
          title: Text('Ollama — owner only'),
          subtitle:
              Text('The server model is only for Yasir. Corpus, dictionary '
                  'and internet research work for you. For AI answers, '
                  'add your own free Gemini key below.'),
          trailing: Chip(label: Text('Locked')),
        ),
      );
    }
    final bool active = _selected == 'ollama';
    return Card(
      child: ListTile(
        leading: _radio('ollama'),
        title: const Text('Ollama on your server (free)'),
        subtitle: Text(active
            ? 'In use. Chat runs on your own server. No cost.'
            : 'Runs on your own server. No key. No cost.'),
        trailing: active ? const Chip(label: Text('In use')) : null,
        onTap: _busy != null ? null : () => _select('ollama'),
      ),
    );
  }

  Widget _providerCard(Map<String, dynamic> p) {
    final String id = p['provider'].toString();
    final String name = p['display_name']?.toString() ?? id;
    final bool configured = p['configured'] as bool? ?? false;
    final bool active = _selected == id;
    final String keyMasked = p['key_masked']?.toString() ?? '';
    final String defaultModel = p['default_model']?.toString() ?? '';
    final String guide = _guides[id] ??
        'Open the site below. Make a key. Copy it and paste it here.';
    final String keyUrl = p['key_url']?.toString() ?? '';
    final bool show = _showKey[id] ?? false;
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(8, 8, 16, 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: _radio(id),
              title: Text(name),
              subtitle: Text(
                active
                    ? '✅ In use. Chat uses this AI.'
                    : configured
                        ? 'Key saved${keyMasked.isEmpty ? '' : ' ($keyMasked)'}. Tap to use it.'
                        : 'No key yet. Add your key below.',
              ),
              trailing: Chip(
                  label: Text(active
                      ? 'In use'
                      : (configured ? 'Key saved' : 'No key'))),
              onTap: _busy != null ? null : () => _select(id),
            ),
            Text(guide),
            if (keyUrl.isNotEmpty)
              TextButton.icon(
                onPressed: () => _openUrl(keyUrl),
                icon: const Icon(Icons.open_in_new, size: 18),
                label: const Text('Get a key'),
              ),
            const SizedBox(height: 8),
            TextField(
              controller: _keyControllers[id],
              obscureText: !show,
              autocorrect: false,
              enableSuggestions: false,
              decoration: InputDecoration(
                labelText: 'AI key',
                hintText: keyMasked.isEmpty ? null : 'Saved: $keyMasked',
                helperText: keyMasked.isEmpty
                    ? null
                    : 'Paste it again if you want to save changes.',
                border: const OutlineInputBorder(),
                suffixIcon: IconButton(
                  icon: Icon(show
                      ? Icons.visibility_off_outlined
                      : Icons.visibility_outlined),
                  tooltip: show ? 'Hide' : 'Show',
                  onPressed: () => setState(() => _showKey[id] = !show),
                ),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _modelControllers[id],
              autocorrect: false,
              enableSuggestions: false,
              decoration: InputDecoration(
                labelText: 'Model name',
                hintText:
                    defaultModel.isEmpty ? null : 'Default: $defaultModel',
                border: const OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                FilledButton.icon(
                  onPressed: _busy != null ? null : () => _save(p),
                  icon: _busy == '$id:save'
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.save_outlined),
                  label: const Text('Save'),
                ),
                OutlinedButton.icon(
                  onPressed: _busy != null ? null : () => _test(p),
                  icon: _busy == '$id:test'
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.wifi_tethering_outlined),
                  label: const Text('Test'),
                ),
                if (configured)
                  OutlinedButton.icon(
                    onPressed: _busy != null ? null : () => _delete(p),
                    icon: const Icon(Icons.delete_outline),
                    label: const Text('Remove key'),
                  ),
              ],
            ),
            if (_result[id] != null) ...<Widget>[
              const SizedBox(height: 10),
              Text(_result[id]!,
                  style: const TextStyle(fontStyle: FontStyle.italic)),
            ],
          ],
        ),
      ),
    );
  }
}
