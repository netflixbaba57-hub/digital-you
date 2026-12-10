import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';

/// Connected apps — Phase 7 (real screen).
///
/// Official APIs only: WhatsApp Business Cloud, Telegram Bot, Gmail
/// OAuth, Messenger Platform, Instagram Messaging. The backend reports
/// each platform as configured / not configured; this screen never
/// holds a token or secret. Drafts only in this phase — the "Draft a
/// reply" box asks the local brain for a suggested reply and clearly
/// says nothing was sent. Snapchat has no approved personal-chat API,
/// so it is shown as investigated / not available, not as a connector.
class IntegrationsScreen extends StatefulWidget {
  const IntegrationsScreen({super.key});

  @override
  State<IntegrationsScreen> createState() => _IntegrationsScreenState();
}

class _IntegrationsScreenState extends State<IntegrationsScreen> {
  final ApiService _api = ApiService();
  List<IntegrationStatus> _platforms = <IntegrationStatus>[];
  List<IntegrationAuditEntry> _audit = <IntegrationAuditEntry>[];
  bool _loading = true;
  String? _error;
  String? _expanded;
  String? _testResult;
  IntegrationDraft? _draft;
  bool _drafting = false;
  final TextEditingController _incomingController = TextEditingController();
  String _draftPlatform = 'telegram';

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _incomingController.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final List<IntegrationStatus> platforms = await _api.listIntegrations();
      final List<IntegrationAuditEntry> audit = await _api.listIntegrationAudit();
      if (!mounted) return;
      setState(() {
        _platforms = platforms;
        _audit = audit;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = 'Could not reach the backend: $e';
        _loading = false;
      });
    }
  }

  Future<void> _test(String platform) async {
    try {
      final Map<String, dynamic> result = await _api.testIntegration(platform);
      if (!mounted) return;
      setState(() {
        _testResult = '${result['status']}: ${result['message']}';
      });
      await _load();
    } catch (e) {
      if (!mounted) return;
      setState(() => _testResult = 'Test failed: $e');
    }
  }

  Future<void> _createDraft() async {
    final String text = _incomingController.text.trim();
    if (text.isEmpty) return;
    setState(() {
      _drafting = true;
      _draft = null;
    });
    try {
      final IntegrationDraft draft = await _api.draftIntegrationReply(_draftPlatform, text);
      if (!mounted) return;
      setState(() {
        _draft = draft;
        _drafting = false;
      });
      await _load();
    } catch (e) {
      if (!mounted) return;
      setState(() => _drafting = false);
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Draft failed: $e')));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Connected apps'),
        actions: <Widget>[IconButton(icon: const Icon(Icons.refresh), onPressed: _load)],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(_error!, textAlign: TextAlign.center)))
              : ListView(
                  padding: const EdgeInsets.all(16),
                  children: <Widget>[
                    const Text(
                      'Official APIs only. Each platform needs your own developer '
                      'account and approval — personal WhatsApp / Facebook / '
                      'Instagram accounts cannot be automated. Sending is off by '
                      'default; this screen only drafts replies.',
                    ),
                    const SizedBox(height: 12),
                    ..._platforms.map((IntegrationStatus p) => _platformCard(p)),
                    _snapchatNote(),
                    const SizedBox(height: 16),
                    const Text('Draft a reply', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
                    const SizedBox(height: 8),
                    DropdownButton<String>(
                      value: _draftPlatform,
                      isExpanded: true,
                      items: _platforms.map((IntegrationStatus p) => DropdownMenuItem<String>(value: p.platform, child: Text(p.displayName))).toList(),
                      onChanged: (String? v) => setState(() => _draftPlatform = v ?? 'telegram'),
                    ),
                    TextField(
                      controller: _incomingController,
                      decoration: const InputDecoration(labelText: 'Incoming message (paste it here)', border: OutlineInputBorder()),
                      maxLines: 3,
                    ),
                    const SizedBox(height: 8),
                    ElevatedButton.icon(
                      onPressed: _drafting ? null : _createDraft,
                      icon: const Icon(Icons.edit_note_outlined),
                      label: Text(_drafting ? 'Drafting…' : 'Draft a reply (sends nothing)'),
                    ),
                    if (_draft != null) ...<Widget>[
                      const SizedBox(height: 12),
                      Card(
                        color: Theme.of(context).colorScheme.surfaceContainerHighest,
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              const Text('Suggested reply — DRAFT ONLY, nothing was sent', style: TextStyle(fontWeight: FontWeight.bold)),
                              const SizedBox(height: 6),
                              Text(_draft!.draft),
                              const SizedBox(height: 6),
                              Text('intent: ${_draft!.intent} • ${_draft!.source}', style: const TextStyle(fontSize: 12)),
                              Text(_draft!.note, style: const TextStyle(fontSize: 12)),
                            ],
                          ),
                        ),
                      ),
                    ],
                    if (_testResult != null) ...<Widget>[
                      const SizedBox(height: 12),
                      Text(_testResult!, style: const TextStyle(fontStyle: FontStyle.italic)),
                    ],
                    const SizedBox(height: 16),
                    const Text('Audit log', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
                    const Text('Every test / draft / send attempt. No message bodies are stored.', style: TextStyle(fontSize: 12)),
                    const SizedBox(height: 8),
                    if (_audit.isEmpty)
                      const Text('No integration activity yet.')
                    else
                      ..._audit.take(20).map(
                            (IntegrationAuditEntry e) => ListTile(
                              leading: const Icon(Icons.history),
                              title: Text('${e.platform} • ${e.action}'),
                              subtitle: Text(e.detail ?? e.status),
                              trailing: Text(e.status, style: const TextStyle(fontSize: 12)),
                            ),
                          ),
                  ],
                ),
    );
  }

  Widget _platformCard(IntegrationStatus p) {
    final bool open = _expanded == p.platform;
    return Card(
      child: Column(
        children: <Widget>[
          ListTile(
            leading: const Icon(Icons.hub_outlined),
            title: Text(p.displayName),
            subtitle: Text('${p.apiName} • ${p.stateLabel}'),
            trailing: Chip(label: Text(p.configured ? 'Ready' : 'Setup needed')),
            onTap: () => setState(() => _expanded = open ? null : p.platform),
          ),
          if (open)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(p.description),
                  const SizedBox(height: 8),
                  const Text('Can do:', style: TextStyle(fontWeight: FontWeight.bold)),
                  ...p.canDo.map((String s) => Text('• $s')),
                  const SizedBox(height: 6),
                  const Text('Cannot do:', style: TextStyle(fontWeight: FontWeight.bold)),
                  ...p.cannotDo.map((String s) => Text('• $s')),
                  const SizedBox(height: 6),
                  Text('Needs in backend/.env: ${p.requires.join(', ')}'),
                  Text('Setup guide: ${p.setupUrl}'),
                  const SizedBox(height: 8),
                  OutlinedButton.icon(
                    onPressed: () => _test(p.platform),
                    icon: const Icon(Icons.wifi_tethering_outlined),
                    label: const Text('Test connection (sends nothing)'),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _snapchatNote() {
    return const Card(
      child: ListTile(
        leading: Icon(Icons.block_outlined),
        title: Text('Snapchat'),
        subtitle: Text('Investigated — no approved personal-chat API. Snapchat personal-chat automation is not available through any supported integration, so there is no Snapchat connector.'),
        trailing: Chip(label: Text('Not available')),
      ),
    );
  }
}
