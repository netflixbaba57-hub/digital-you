import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../services/voice_service.dart';

/// Call mode: continuous voice conversation.
/// Speak -> Digital You answers out loud -> listen again, until
/// you end the call. Tap "Done speaking" or wait 8 seconds.
class CallScreen extends StatefulWidget {
  const CallScreen({super.key});

  @override
  State<CallScreen> createState() => _CallScreenState();
}

class _CallScreenState extends State<CallScreen> {
  final VoiceService _voice = VoiceService();
  String _stage = 'Tap Start call';
  String _last = '';
  bool _inCall = false;
  bool _busy = false;
  Timer? _autoStop;

  Future<void> _turn() async {
    if (!_inCall || _busy) return;
    _busy = true;
    try {
      setState(() => _stage = 'Listening… speak now');
      final bool ok = await _voice.startRecording();
      if (!ok) {
        setState(() => _stage = 'Microphone permission needed.');
        _inCall = false;
        return;
      }
      _autoStop?.cancel();
      _autoStop = Timer(const Duration(seconds: 8), _finishTurn);
    } catch (e) {
      setState(() => _stage = 'Call error. Try again.');
      _inCall = false;
    } finally {
      _busy = false;
    }
  }

  Future<void> _finishTurn() async {
    if (!_voice.isRecording) return;
    _autoStop?.cancel();
    setState(() => _stage = 'Thinking…');
    try {
      final Map<String, dynamic>? result =
          await _voice.stopRecordingAndVoiceChat(speak: true);
      if (!mounted) return;
      if (result == null) {
        setState(() => _stage = 'I did not hear anything.');
      } else {
        setState(() {
          _stage = 'Speaking…';
          _last = 'You: ${result['transcript'] ?? ''}\n'
              'Digital You: ${result['reply'] ?? ''}';
        });
        final String? audio = result['audio_base64'] as String?;
        if (audio != null && audio.isNotEmpty) {
          await _voice.playWavBase64(audio);
          // Give the reply time to play before listening again.
          final String reply = (result['reply'] ?? '').toString();
          await Future<void>.delayed(
              Duration(milliseconds: 1200 + reply.length * 55));
        }
      }
    } catch (_) {
      if (mounted) setState(() => _stage = 'Voice server problem. Retrying…');
      await Future<void>.delayed(const Duration(seconds: 2));
    }
    if (_inCall && mounted) await _turn();
  }

  Future<void> _end() async {
    _inCall = false;
    _autoStop?.cancel();
    await _voice.stopSpeaking();
    if (_voice.isRecording) {
      await _voice.stopRecordingAndVoiceChat(cancelled: true);
    }
    if (mounted) setState(() => _stage = 'Call ended');
  }

  @override
  void dispose() {
    _autoStop?.cancel();
    _inCall = false;
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Call Digital You')),
      body: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(children: <Widget>[
          const Spacer(),
          CircleAvatar(
            radius: 56,
            child: Icon(_inCall ? Icons.mic : Icons.call, size: 56),
          ),
          const SizedBox(height: 24),
          Text(_stage,
              style: Theme.of(context).textTheme.headlineSmall,
              textAlign: TextAlign.center),
          const SizedBox(height: 16),
          if (_last.isNotEmpty)
            Expanded(child: SingleChildScrollView(child: Text(_last)))
          else
            const Spacer(),
          Row(mainAxisAlignment: MainAxisAlignment.center, children: <Widget>[
            if (!_inCall)
              FilledButton.icon(
                onPressed: () {
                  setState(() => _inCall = true);
                  _turn();
                },
                icon: const Icon(Icons.call),
                label: const Text('Start call'),
              )
            else ...<Widget>[
              FilledButton.icon(
                onPressed: _finishTurn,
                icon: const Icon(Icons.done),
                label: const Text('Done speaking'),
              ),
              const SizedBox(width: 12),
              FilledButton.icon(
                style: FilledButton.styleFrom(
                    backgroundColor: Colors.red),
                onPressed: _end,
                icon: const Icon(Icons.call_end),
                label: const Text('End call'),
              ),
            ],
          ]),
          const SizedBox(height: 24),
        ]),
      ),
    );
  }
}
