import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';
import '../widgets/skeleton.dart';

/// Personal AI responder — Phase 8 (real screen).
///
/// Four modes: Available (draft only), Busy (routine replies to
/// allowed contacts only), Unavailable (permitted conversations
/// within the rules), Manual (no auto-send at all).
///
/// Safety rules, shown on this screen and enforced on the backend:
/// the responder NEVER confirms a meeting, NEVER agrees to money
/// or a payment, NEVER discloses private information, and NEVER
/// sends a sensitive message without your explicit approval.
/// Replies are templates, never free-text — so nothing can be
/// invented. Sending is double-gated (Phase 7): the platform must
/// be configured AND its *_ENABLED flag on, and every send still
/// needs an explicit approval here.
class ResponderScreen extends StatefulWidget {
  const ResponderScreen({super.key});

  @override
  State<ResponderScreen> createState() => _ResponderScreenState();
}

class _ResponderScreenState extends State<ResponderScreen> {
  final ApiService _api = ApiService();
  ResponderSettings? _settings;
  List<ResponderInboxItem> _inbox = <ResponderInboxItem>[];
  List<ResponderHistoryEntry> _history = <ResponderHistoryEntry>[];
  bool _loading = true;
  String? _error;
  String? _notice;
  final TextEditingController _senderController = TextEditingController();
  final TextEditingController _messageController = TextEditingController();
  String _testPlatform = 'telegram';
  String _testCategory = 'friends';

  static const Map<String, String> _modeHelp = <String, String>{
    'available': 'Available — drafts only, you reply yourself.',
    'busy': 'Busy — routine replies to allowed contacts only.',
    'unavailable': 'Unavailable — permitted replies within the rules.',
    'manual': 'Manual — no automatic sending at all.',
  };

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _senderController.dispose();
    _messageController.dispose();
    super.dispose();
  }

  Future<void> _load({bool silent = false}) async {
    if (!silent) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }
    try {
      final List<Object> all = await Future.wait<Object>(<Future<Object>>[
        _api.getResponderSettings(),
        _api.listResponderInbox(),
        _api.listResponderHistory(),
      ]);
      final ResponderSettings settings = all[0] as ResponderSettings;
      final List<ResponderInboxItem> inbox = all[1] as List<ResponderInboxItem>;
      final List<ResponderHistoryEntry> history =
          all[2] as List<ResponderHistoryEntry>;
      if (!mounted) return;
      setState(() {
        _settings = settings;
        _inbox = inbox;
        _history = history;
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

  Future<void> _setMode(String mode) async {
    try {
      final ResponderSettings settings =
          await _api.updateResponderSettings(mode: mode);
      if (!mounted) return;
      setState(() {
        _settings = settings;
        _notice = 'Mode set to $mode.';
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _notice = 'Could not change mode: $e');
    }
  }

  Future<void> _toggleCategory(String category, bool allowed) async {
    if (_settings == null) return;
    final List<String> next = List<String>.from(_settings!.allowedCategories);
    if (allowed) {
      if (!next.contains(category)) next.add(category);
    } else {
      next.remove(category);
    }
    try {
      final ResponderSettings settings =
          await _api.updateResponderSettings(allowedCategories: next);
      if (!mounted) return;
      setState(() => _settings = settings);
    } catch (e) {
      if (!mounted) return;
      setState(() => _notice = 'Could not update contacts: $e');
    }
  }

  Future<void> _addTestMessage() async {
    final String sender = _senderController.text.trim();
    final String message = _messageController.text.trim();
    if (sender.isEmpty || message.isEmpty) {
      setState(() => _notice = 'Write a sender name and a message first.');
      return;
    }
    try {
      await _api.addResponderInbox(_testPlatform, sender, message,
          senderCategory: _testCategory);
      _senderController.clear();
      _messageController.clear();
      if (!mounted) return;
      setState(() => _notice = 'Test message added to the inbox.');
      await _load(silent: true);
    } catch (e) {
      if (!mounted) return;
      setState(() => _notice = 'Could not add message: $e');
    }
  }

  Future<void> _decide(int id) async {
    try {
      await _api.decideResponderInbox(id);
      await _load(silent: true);
    } catch (e) {
      if (!mounted) return;
      setState(() => _notice = 'Decide failed: $e');
    }
  }

  Future<void> _approve(int id) async {
    final bool? yes = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => AlertDialog(
        title: const Text('Approve and send?'),
        content:
            const Text('This reply will be sent now through the linked app.'),
        actions: <Widget>[
          TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Send')),
        ],
      ),
    );
    if (yes != true) return;
    if (mounted) setState(() => _notice = 'Sending…');
    try {
      await _api.approveResponderInbox(id);
      if (!mounted) return;
      setState(() =>
          _notice = 'Approved and sent (via the platform — see history).');
      await _load(silent: true);
    } catch (e) {
      if (!mounted) return;
      setState(() => _notice = 'Send was blocked: $e');
      await _load(silent: true);
    }
  }

  Future<void> _reject(int id) async {
    try {
      await _api.rejectResponderInbox(id);
      await _load(silent: true);
    } catch (e) {
      if (!mounted) return;
      setState(() => _notice = 'Reject failed: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('AI responder'),
        actions: <Widget>[
          IconButton(
              icon: const Icon(Icons.refresh),
              tooltip: 'Refresh',
              onPressed: () => _load(silent: true))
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
                          ])))
              : ListView(
                  padding: const EdgeInsets.all(16),
                  children: <Widget>[
                    const Text(
                      'Answers messages when you are unavailable — under strict rules. '
                      'It NEVER confirms a meeting, NEVER agrees to money or a payment, '
                      'NEVER shares private information, and NEVER sends a sensitive '
                      'message without your approval.',
                    ),
                    const SizedBox(height: 12),
                    if (_notice != null) ...<Widget>[
                      Text(_notice!,
                          style: const TextStyle(fontStyle: FontStyle.italic)),
                      const SizedBox(height: 12),
                    ],
                    const Text('Mode',
                        style: TextStyle(
                            fontSize: 18, fontWeight: FontWeight.bold)),
                    const SizedBox(height: 8),
                    DropdownButton<String>(
                      value: _settings?.mode ?? 'manual',
                      isExpanded: true,
                      items: _modeHelp.entries
                          .map((MapEntry<String, String> e) =>
                              DropdownMenuItem<String>(
                                  value: e.key, child: Text(e.value)))
                          .toList(),
                      onChanged: (String? v) {
                        if (v != null) _setMode(v);
                      },
                    ),
                    const SizedBox(height: 12),
                    const Text('Allowed contacts for routine auto-replies',
                        style: TextStyle(
                            fontSize: 18, fontWeight: FontWeight.bold)),
                    ...<String>['family', 'work', 'friends'].map(
                      (String c) => CheckboxListTile(
                        title: Text(c),
                        value:
                            _settings?.allowedCategories.contains(c) ?? false,
                        onChanged: (bool? v) => _toggleCategory(c, v ?? false),
                      ),
                    ),
                    const Text('Unknown senders never get an auto-reply.',
                        style: TextStyle(fontSize: 12)),
                    const SizedBox(height: 16),
                    const Text('Test an incoming message',
                        style: TextStyle(
                            fontSize: 18, fontWeight: FontWeight.bold)),
                    const Text(
                        'Simulated inbox — real messages arrive through the Phase 7 connectors.',
                        style: TextStyle(fontSize: 12)),
                    const SizedBox(height: 8),
                    DropdownButton<String>(
                      value: _testPlatform,
                      isExpanded: true,
                      items: const <DropdownMenuItem<String>>[
                        DropdownMenuItem<String>(
                            value: 'telegram', child: Text('Telegram')),
                        DropdownMenuItem<String>(
                            value: 'whatsapp', child: Text('WhatsApp')),
                        DropdownMenuItem<String>(
                            value: 'gmail', child: Text('Gmail')),
                        DropdownMenuItem<String>(
                            value: 'messenger', child: Text('Messenger')),
                        DropdownMenuItem<String>(
                            value: 'instagram', child: Text('Instagram')),
                      ],
                      onChanged: (String? v) =>
                          setState(() => _testPlatform = v ?? 'telegram'),
                    ),
                    DropdownButton<String>(
                      value: _testCategory,
                      isExpanded: true,
                      items: const <DropdownMenuItem<String>>[
                        DropdownMenuItem<String>(
                            value: 'family', child: Text('Family')),
                        DropdownMenuItem<String>(
                            value: 'work', child: Text('Work')),
                        DropdownMenuItem<String>(
                            value: 'friends', child: Text('Friends')),
                        DropdownMenuItem<String>(
                            value: 'unknown', child: Text('Unknown')),
                      ],
                      onChanged: (String? v) =>
                          setState(() => _testCategory = v ?? 'friends'),
                    ),
                    TextField(
                        controller: _senderController,
                        decoration: const InputDecoration(
                            labelText: 'Sender', border: OutlineInputBorder())),
                    const SizedBox(height: 8),
                    TextField(
                      controller: _messageController,
                      decoration: const InputDecoration(
                          labelText: 'Incoming message',
                          border: OutlineInputBorder()),
                      maxLines: 3,
                    ),
                    const SizedBox(height: 8),
                    ElevatedButton.icon(
                      onPressed: _addTestMessage,
                      icon: const Icon(Icons.add),
                      label: const Text('Add test message (sends nothing)'),
                    ),
                    const SizedBox(height: 16),
                    const Text('Approval queue',
                        style: TextStyle(
                            fontSize: 18, fontWeight: FontWeight.bold)),
                    const SizedBox(height: 8),
                    if (_inbox.isEmpty)
                      const Text('Inbox is empty.')
                    else
                      ..._inbox
                          .map((ResponderInboxItem item) => _inboxCard(item)),
                    const SizedBox(height: 16),
                    const Text('History',
                        style: TextStyle(
                            fontSize: 18, fontWeight: FontWeight.bold)),
                    const SizedBox(height: 8),
                    if (_history.isEmpty)
                      const Text('No responder decisions yet.')
                    else
                      ..._history.take(20).map(
                            (ResponderHistoryEntry e) => ListTile(
                              leading: const Icon(Icons.history),
                              title: Text(
                                  '${e.platform} • ${e.action} • ${e.decision}'),
                              subtitle: Text(e.reason ?? e.sender),
                              trailing: Text(e.senderCategory,
                                  style: const TextStyle(fontSize: 12)),
                            ),
                          ),
                  ],
                ),
    );
  }

  Widget _inboxCard(ResponderInboxItem item) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
                '${item.platform} • ${item.sender} (${item.senderCategory}) • ${item.priority} priority',
                style: const TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            Text(item.message),
            const SizedBox(height: 6),
            Text(
                'Status: ${item.status}${item.decisionAction == null ? '' : ' • decision: ${item.decisionAction}'}'),
            if (item.reason != null)
              Text(item.reason!, style: const TextStyle(fontSize: 12)),
            if (item.draftReply != null) ...<Widget>[
              const SizedBox(height: 6),
              const Text('Draft reply:',
                  style: TextStyle(fontWeight: FontWeight.bold, fontSize: 12)),
              Text(item.draftReply!, style: const TextStyle(fontSize: 12)),
            ],
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              children: <Widget>[
                if (item.status != 'sent' && item.status != 'rejected')
                  OutlinedButton(
                      onPressed: () => _decide(item.id),
                      child: const Text('Decide')),
                if (item.decisionAction != null &&
                    item.decisionAction != 'blocked' &&
                    item.status != 'sent')
                  ElevatedButton(
                      onPressed: () => _approve(item.id),
                      child: const Text('Approve & send')),
                if (item.status != 'sent' && item.status != 'rejected')
                  TextButton(
                      onPressed: () => _reject(item.id),
                      child: const Text('Reject')),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
