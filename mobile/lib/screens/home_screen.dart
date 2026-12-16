import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';
import 'brain_screen.dart';
import 'conversation_screen.dart';
import 'integrations_screen.dart';
import 'memory_screen.dart';
import 'tools_screen.dart';
import 'video_screen.dart';
import '../services/voice_service.dart';
import '../widgets/mic_button.dart';

/// Home / dashboard — mic-centred. Phase 3: tap the mic to talk.
/// Tap once to start recording, tap again to stop and transcribe (Whisper
/// on your own PC). A second tap while recording stops it; "Cancel"
/// discards the recording. If Whisper is not installed on the backend the
/// app shows the backend's honest message instead of a fake transcript.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, this.onNavigate});
  final void Function(int index)? onNavigate;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final ApiService _api = ApiService();
  final VoiceService _voice = VoiceService();
  String _status = 'Checking backend…';
  String _voiceStatus = 'Checking voice…';
  bool _listening = false;
  bool _checked = false;
  bool _micStarting = false;
  String? _lastTranscript;
  String? _lastReply;
  List<NotificationItem> _notifications = <NotificationItem>[];
  String? _notificationsError;

  @override
  void initState() {
    super.initState();
    _checkStatus();
    _checkVoice();
    _loadNotifications();
  }

  @override
  void dispose() {
    _voice.dispose();
    super.dispose();
  }

  /// Quick actions navigate by themselves when no shell callback is
  /// given (previously they silently did nothing standalone).
  void _go(int index) {
    if (widget.onNavigate != null) {
      widget.onNavigate!(index);
      return;
    }
    final Widget page = switch (index) {
      1 => const ConversationScreen(),
      2 => const MemoryScreen(),
      3 => const VideoScreen(),
      4 => const IntegrationsScreen(),
      6 => const ToolsScreen(),
      7 => const BrainScreen(),
      _ => const ConversationScreen(),
    };
    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => page));
  }

  Future<void> _checkStatus() async {
    final ok = await _api.healthCheck();
    if (!mounted) return;
    setState(() {
      _checked = true;
      _status = ok
          ? 'Backend connected'
          : 'Backend not reachable — check Settings → Servers';
    });
  }

  Future<void> _checkVoice() async {
    try {
      final VoiceStatus s = await _voice.getStatus();
      if (!mounted) return;
      setState(() => _voiceStatus = s.label);
    } catch (_) {
      if (!mounted) return;
      setState(
          () => _voiceStatus = 'Voice status unknown — backend not reachable');
    }
  }

  /// Phase 9: priority-ranked notifications (reminders, responder
  /// queue, partial tasks). Ranking only — no push notifications.
  Future<void> _loadNotifications() async {
    try {
      final List<NotificationItem> items =
          await _api.listNotifications(limit: 5);
      if (!mounted) return;
      setState(() {
        _notifications = items;
        _notificationsError = null;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() => _notificationsError =
          'Notifications unavailable — backend not reachable');
    }
  }

  Future<void> _onMicPressed() async {
    if (_listening) {
      // Stop and transcribe.
      setState(() => _listening = false);
      try {
        final Map<String, dynamic>? res =
            await _voice.stopRecordingAndVoiceChat();
        if (!mounted) return;
        if (res == null || (res['transcript'] as String? ?? '').isEmpty) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
                content: Text(
                    'Nothing heard — try again, a little closer to the mic.')),
          );
          return;
        }
        setState(() {
          _lastTranscript = res['transcript'] as String?;
          _lastReply = res['reply'] as String?;
        });
        final String? audio = res['audio_base64'] as String?;
        if (audio != null && audio.isNotEmpty) {
          await _voice.playWavBase64(audio);
        }
      } on VoiceUnavailableException catch (e) {
        if (!mounted) return;
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      } catch (e) {
        if (!mounted) return;
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Voice error: $e')));
      }
      return;
    }
    if (_micStarting) return;
    setState(() {
      _micStarting = true;
      _listening = true; // instant feedback
    });
    final bool started = await _voice.startRecording();
    if (!mounted) return;
    setState(() => _micStarting = false);
    if (!started) {
      setState(() => _listening = false);
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text(_voice.lastStartError ??
              'Microphone permission denied — allow it in Android Settings.')));
    }
  }

  Future<void> _cancelRecording() async {
    setState(() => _listening = false);
    await _voice.stopRecordingAndVoiceChat(cancelled: true);
    if (!mounted) return;
    ScaffoldMessenger.of(context)
        .showSnackBar(const SnackBar(content: Text('Recording cancelled.')));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Digital You')),
      body: RefreshIndicator(
        onRefresh: () async {
          await _checkStatus();
          await _checkVoice();
          await _loadNotifications();
        },
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            // Phase 10: offline banner — when the backend is unreachable
            // the app says so plainly and keeps showing whatever local /
            // cached data it already has instead of a blank screen.
            if (_checked && !_status.startsWith('Backend connected'))
              Card(
                color: Theme.of(context).colorScheme.errorContainer,
                child: const ListTile(
                  leading: Icon(Icons.wifi_off, color: Colors.orange),
                  title: Text('Offline — backend not reachable'),
                  subtitle: Text(
                      'You are offline. Chat, voice and new learning need the backend on your PC. Saved memories and videos already on this phone stay visible.'),
                ),
              ),
            if (_checked && !_status.startsWith('Backend connected'))
              const SizedBox(height: 8),
            Card(
              child: ListTile(
                leading: Icon(
                  _status.startsWith('Backend connected')
                      ? Icons.check_circle
                      : Icons.cloud_off,
                  color: _status.startsWith('Backend connected')
                      ? Colors.green
                      : Colors.orange,
                ),
                title: Text(_status),
                subtitle: Text('Backend: ${_api.baseUrl}'),
                trailing: IconButton(
                    icon: const Icon(Icons.refresh), onPressed: _checkStatus),
              ),
            ),
            const SizedBox(height: 8),
            Card(
              child: ListTile(
                leading: const Icon(Icons.mic),
                title: Text(_voiceStatus),
                subtitle: const Text(
                    'Speech: Whisper (PC) • Voice replies: Piper (PC)'),
                trailing: IconButton(
                    icon: const Icon(Icons.refresh), onPressed: _checkVoice),
              ),
            ),
            const SizedBox(height: 8),
            Card(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  ListTile(
                    leading: const Icon(Icons.notifications),
                    title: const Text('Notifications'),
                    subtitle: Text(_notificationsError ??
                        (_notifications.isEmpty
                            ? 'Nothing needs your attention.'
                            : 'Ranked by priority — reminders, responder queue, tasks.')),
                    trailing: IconButton(
                        icon: const Icon(Icons.refresh),
                        onPressed: _loadNotifications),
                  ),
                  if (_notifications.isNotEmpty)
                    ..._notifications.map((NotificationItem n) => ListTile(
                          leading: Icon(
                            n.kind == 'reminder'
                                ? Icons.alarm
                                : n.kind == 'responder'
                                    ? Icons.mark_email_read
                                    : Icons.task_alt,
                            size: 20,
                          ),
                          title: Text(n.title,
                              maxLines: 2, overflow: TextOverflow.ellipsis),
                          subtitle: n.detail == null ? null : Text(n.detail!),
                          trailing: Chip(
                              label: Text(n.priority),
                              visualDensity: VisualDensity.compact),
                        )),
                ],
              ),
            ),
            const SizedBox(height: 24),
            Center(
              child: MicButton(
                listening: _listening,
                onPressed: _onMicPressed,
              ),
            ),
            const SizedBox(height: 8),
            Center(
              child: Text(_listening
                  ? 'Listening… tap the mic again to stop'
                  : 'Tap the mic to talk'),
            ),
            if (_listening) ...<Widget>[
              const SizedBox(height: 8),
              Center(
                child: TextButton.icon(
                  icon: const Icon(Icons.close),
                  label: const Text('Cancel recording'),
                  onPressed: _cancelRecording,
                ),
              ),
            ],
            if (_lastTranscript != null) ...<Widget>[
              const SizedBox(height: 16),
              Card(
                child: ListTile(
                  leading: const Icon(Icons.record_voice_over),
                  title: const Text('You said'),
                  subtitle: Text(_lastTranscript!),
                  trailing: IconButton(
                    icon: const Icon(Icons.clear),
                    onPressed: () => setState(() => _lastTranscript = null),
                  ),
                ),
              ),
            ],
            if (_lastReply != null) ...<Widget>[
              const SizedBox(height: 8),
              Card(
                child: ListTile(
                  leading: const Icon(Icons.smart_toy_outlined),
                  title: const Text('Digital You'),
                  subtitle: Text(_lastReply!),
                ),
              ),
            ],
            const SizedBox(height: 24),
            const Text('Quick actions',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                ActionChip(
                    label: const Text('Ask something'),
                    avatar: const Icon(Icons.chat, size: 18),
                    onPressed: () => _go(1)),
                ActionChip(
                    label: const Text('Teach me'),
                    avatar: const Icon(Icons.school, size: 18),
                    onPressed: () => _go(2)),
                ActionChip(
                    label: const Text('Learn a video'),
                    avatar: const Icon(Icons.video_call, size: 18),
                    onPressed: () => _go(3)),
                ActionChip(
                    label: const Text('Link your apps'),
                    avatar: const Icon(Icons.hub, size: 18),
                    onPressed: () => _go(4)),
                ActionChip(
                    label: const Text('My Brain'),
                    avatar: const Icon(Icons.psychology, size: 18),
                    onPressed: () => _go(7)),
                ActionChip(
                    label: const Text('Server tools'),
                    avatar: const Icon(Icons.build, size: 18),
                    onPressed: () => _go(6)),
              ],
            ),
            const SizedBox(height: 24),
            const Card(
              child: ListTile(
                leading: Icon(Icons.info_outline),
                title: Text('Phase 3 — Voice control'),
                subtitle: Text(
                  'Tap the mic and speak. Digital You will answer and speak the reply. '
                  'Wake word is push-to-listen in chat (+ menu), not always-on, '
                  'and no cloud service is used for voice.',
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
