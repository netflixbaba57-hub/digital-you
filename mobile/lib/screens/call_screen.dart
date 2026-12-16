import 'dart:async';
import 'dart:math';

import 'package:material_ui/material_ui.dart';

import '../services/call_state_machine.dart';
import '../services/voice_service.dart';

/// Call mode — continuous conversation like a real person:
/// listen -> (you stop talking: silence detected) -> think -> speak
/// -> listen again, until you end the call. Talk over the reply
/// (barge-in) or tap the avatar to interrupt. One round trip per turn
/// (/api/voice/chat: audio in, transcript+answer+voice out) and the
/// same conversation_id is kept, so context is remembered.
class CallScreen extends StatefulWidget {
  const CallScreen({super.key, this.conversationId});
  final int? conversationId;
  @override
  State<CallScreen> createState() => _CallScreenState();
}

class _CallScreenState extends State<CallScreen>
    with SingleTickerProviderStateMixin {
  final VoiceService _voice = VoiceService();
  final CallStateMachine _machine = CallStateMachine();
  final SilenceDetector _silence = SilenceDetector();
  final BargeInDetector _barge = BargeInDetector();
  late final AnimationController _pulse = AnimationController(
      vsync: this, duration: const Duration(milliseconds: 900));

  int? _conversationId;
  int _generation = 0; // invalidates stale async loops
  int _noSpeechCount = 0;
  bool _muted = false;
  bool _speaker = true;
  bool _interruptRequested = false;
  String _stage = 'Tap Start call';
  String _lastUser = '';
  String _lastReply = '';
  final List<double> _levels = List<double>.filled(24, 0);
  StreamSubscription<double>? _ampSub;
  Completer<SilenceEvent>? _turnDone;

  CallState get _state => _machine.state;
  bool get _inCall => _machine.inCall;

  @override
  void initState() {
    super.initState();
    _conversationId = widget.conversationId;
  }

  @override
  void dispose() {
    _generation++;
    _ampSub?.cancel();
    _pulse.dispose();
    _voice.stopSpeaking();
    _voice.cancelRecording();
    _voice.dispose();
    super.dispose();
  }

  void _set(CallState next, String stage) {
    _machine.go(next);
    if (_inCall) {
      if (!_pulse.isAnimating) _pulse.repeat(reverse: true);
    } else {
      _pulse.stop();
    }
    if (mounted) setState(() => _stage = stage);
  }

  void _pushLevel(double db) {
    final double v = ((db + 60) / 45).clamp(0.0, 1.0);
    _levels.removeAt(0);
    _levels.add(v);
    if (mounted) setState(() {});
  }

  Future<void> _startCall() async {
    if (_inCall) return;
    final int gen = ++_generation;
    _noSpeechCount = 0;
    _muted = false;
    if (mounted) setState(() => _stage = 'Starting call…');
    await _voice.setSpeakerphone(_speaker);
    if (gen != _generation) return;
    if (!_machine.go(CallState.listening)) return;
    await _listenTurn(gen);
  }

  Future<void> _listenTurn(int gen) async {
    if (gen != _generation || !_inCall) return;
    if (_muted) {
      _set(CallState.muted, 'Muted — tap mic to talk');
      return;
    }
    _set(CallState.listening, 'Listening… speak now');
    final bool ok = await _voice.startRecording();
    if (gen != _generation) return;
    if (!ok) {
      _set(CallState.error, 'Microphone permission needed.');
      return;
    }
    _silence.reset(DateTime.now().millisecondsSinceEpoch);
    _turnDone = Completer<SilenceEvent>();
    await _ampSub?.cancel();
    _ampSub = _voice.amplitudeDb.listen((double db) {
      _pushLevel(db);
      final SilenceEvent e =
          _silence.feed(db, DateTime.now().millisecondsSinceEpoch);
      if (e != SilenceEvent.none &&
          _turnDone != null &&
          !_turnDone!.isCompleted) {
        _turnDone!.complete(e);
      }
    }, onError: (_) {});
    // Safety net if amplitude stream is unavailable on a device.
    final SilenceEvent event = await _turnDone!.future.timeout(
      const Duration(seconds: 32),
      onTimeout: () => SilenceEvent.maxTurn,
    );
    await _ampSub?.cancel();
    if (gen != _generation || !_inCall) return;
    if (event == SilenceEvent.noSpeech) {
      await _voice.cancelRecording();
      if (_muted) {
        _set(CallState.muted, 'Muted — tap mic to talk');
        return;
      }
      _noSpeechCount++;
      if (_noSpeechCount >= 3) {
        await _endCall(note: 'I could not hear you. Call ended.');
        return;
      }
      if (mounted) {
        setState(() => _stage = 'I did not hear anything — speak again');
      }
      await _listenTurn(gen);
      return;
    }
    _noSpeechCount = 0;
    await _thinkAndSpeak(gen);
  }

  Future<void> _thinkAndSpeak(int gen) async {
    _set(CallState.thinking, 'Thinking…');
    Map<String, dynamic>? result;
    try {
      result = await _voice.stopRecordingAndVoiceChat(
          speak: true, conversationId: _conversationId);
    } catch (e) {
      if (gen != _generation) return;
      if (mounted) {
        setState(() => _stage = 'Voice server problem. Listening again…');
      }
      await Future<void>.delayed(const Duration(seconds: 1));
      await _listenTurn(gen);
      return;
    }
    if (gen != _generation || !_inCall) return;
    if (result == null || (result['transcript'] as String? ?? '').isEmpty) {
      if (mounted) {
        setState(() => _stage = 'I did not catch that — speak again');
      }
      await _listenTurn(gen);
      return;
    }
    // Keep context: same thread for the whole call.
    _conversationId =
        (result['conversation_id'] as num?)?.toInt() ?? _conversationId;
    if (mounted) {
      setState(() {
        _lastUser = result!['transcript'] as String? ?? '';
        _lastReply = result['reply'] as String? ?? '';
      });
    }
    final String? audio = result['audio_base64'] as String?;
    if (audio == null || audio.isEmpty) {
      await _listenTurn(gen);
      return;
    }
    _set(CallState.speaking, 'Speaking… talk to interrupt');
    _interruptRequested = false;
    await _monitorBargeIn(gen);
    await _voice.playWavBase64(audio); // completes when really done
    await _ampSub?.cancel();
    if (_voice.isRecording) await _voice.cancelRecording();
    if (gen != _generation || !_inCall) return;
    await _listenTurn(gen);
  }

  /// While speaking, keep the mic open only to hear a barge-in.
  /// Threshold is high (speaker echo); tapping the avatar always works.
  Future<void> _monitorBargeIn(int gen) async {
    _barge.reset();
    final bool ok = await _voice.startRecording();
    if (!ok) return;
    await _ampSub?.cancel();
    _ampSub = _voice.amplitudeDb.listen((double db) {
      _pushLevel(db);
      if (_state == CallState.speaking &&
          _barge.feed(db, DateTime.now().millisecondsSinceEpoch)) {
        _interrupt();
      }
    }, onError: (_) {});
  }

  void _interrupt() {
    if (_state != CallState.speaking || _interruptRequested) return;
    _interruptRequested = true;
    _voice.stopSpeaking(); // playWavBase64 completes, loop listens again
    if (mounted) setState(() => _stage = 'Okay, listening…');
  }

  /// "Done speaking" manual end-of-turn (also the fallback if silence
  /// detection is unavailable).
  void _finishTurn() {
    if (_state == CallState.listening &&
        _voice.isRecording &&
        _turnDone != null &&
        !_turnDone!.isCompleted) {
      _turnDone!.complete(SilenceEvent.endOfTurn);
    }
  }

  Future<void> _toggleMute() async {
    setState(() => _muted = !_muted);
    if (_muted && _state == CallState.listening) {
      // Wake the waiting turn at once (it must not sit on its 32s
      // timeout and later cancel the next turn's mic stream).
      if (_turnDone != null && !_turnDone!.isCompleted) {
        _turnDone!.complete(SilenceEvent.noSpeech);
      }
      await _ampSub?.cancel();
      await _voice.cancelRecording();
      _set(CallState.muted, 'Muted — tap mic to talk');
    } else if (_muted &&
        (_state == CallState.thinking || _state == CallState.speaking)) {
      // Takes effect when this turn finishes: _listenTurn sees _muted.
      if (mounted) {
        setState(() => _stage = 'Muted after this reply — tap mic to talk');
      }
    } else if (!_muted && _state == CallState.muted) {
      await _listenTurn(_generation);
    }
  }

  Future<void> _toggleSpeaker() async {
    setState(() => _speaker = !_speaker);
    await _voice.setSpeakerphone(_speaker);
  }

  Future<void> _endCall({String note = 'Call ended'}) async {
    _generation++;
    if (_turnDone != null && !_turnDone!.isCompleted) {
      _turnDone!.complete(SilenceEvent.noSpeech);
    }
    _machine.go(CallState.ended);
    _pulse.stop();
    if (mounted) {
      setState(() {
        _stage = note;
        _muted = false;
      });
    }
    await _ampSub?.cancel();
    await _voice.stopSpeaking();
    await _voice.cancelRecording();
    _machine.go(CallState.ended);
    if (mounted) {
      setState(() {
        _stage = note;
        _muted = false;
      });
    }
  }

  Widget _waveform() {
    final Color color = switch (_state) {
      CallState.listening => Colors.green,
      CallState.speaking => Theme.of(context).colorScheme.primary,
      CallState.thinking => Colors.orange,
      _ => Colors.grey,
    };
    return SizedBox(
      height: 48,
      child: AnimatedBuilder(
        animation: _pulse,
        builder: (BuildContext context, Widget? _) => Row(
          mainAxisAlignment: MainAxisAlignment.center,
          crossAxisAlignment: CrossAxisAlignment.center,
          children: <Widget>[
            for (int i = 0; i < _levels.length; i++)
              Container(
                width: 4,
                margin: const EdgeInsets.symmetric(horizontal: 2),
                height: 6 +
                    40 *
                        (_state == CallState.speaking
                            ? (0.35 +
                                0.65 *
                                    (0.5 +
                                        0.5 *
                                            sin(_pulse.value * pi * 2 +
                                                i * 0.55)))
                            : _state == CallState.thinking
                                ? 0.15 +
                                    0.2 *
                                        (0.5 +
                                            0.5 *
                                                sin(_pulse.value * pi * 2 -
                                                    i * 0.3))
                                : _levels[i]),
                decoration: BoxDecoration(
                    color: color, borderRadius: BorderRadius.circular(2)),
              ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Call Digital You')),
      body: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(children: <Widget>[
          const Spacer(),
          GestureDetector(
            onTap: _interrupt,
            child: AnimatedBuilder(
              animation: _pulse,
              builder: (BuildContext context, Widget? child) {
                final double scale = (_state == CallState.speaking ||
                        _state == CallState.listening)
                    ? 1 + _pulse.value * 0.06
                    : 1;
                return Transform.scale(scale: scale, child: child);
              },
              child: CircleAvatar(
                radius: 56,
                backgroundColor: switch (_state) {
                  CallState.listening => Colors.green.shade100,
                  CallState.speaking =>
                    Theme.of(context).colorScheme.primaryContainer,
                  CallState.thinking => Colors.orange.shade100,
                  CallState.muted => Colors.grey.shade300,
                  _ => null,
                },
                child: Icon(
                  switch (_state) {
                    CallState.listening => Icons.mic,
                    CallState.speaking => Icons.record_voice_over,
                    CallState.thinking => Icons.psychology_outlined,
                    CallState.muted => Icons.mic_off,
                    _ => Icons.call,
                  },
                  size: 56,
                ),
              ),
            ),
          ),
          const SizedBox(height: 16),
          _waveform(),
          const SizedBox(height: 12),
          Text(_stage,
              style: Theme.of(context).textTheme.headlineSmall,
              textAlign: TextAlign.center),
          const SizedBox(height: 16),
          Expanded(
            child: SingleChildScrollView(
              child: Column(children: <Widget>[
                if (_lastUser.isNotEmpty)
                  Text('You: $_lastUser', textAlign: TextAlign.center),
                if (_lastReply.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 8),
                  Text('Digital You: $_lastReply', textAlign: TextAlign.center),
                ],
              ]),
            ),
          ),
          if (!_inCall)
            FilledButton.icon(
              onPressed: _startCall,
              icon: const Icon(Icons.call),
              label: const Text('Start call'),
            )
          else
            Wrap(
                alignment: WrapAlignment.center,
                crossAxisAlignment: WrapCrossAlignment.center,
                spacing: 12,
                runSpacing: 8,
                children: <Widget>[
                  IconButton.filledTonal(
                    tooltip: _muted ? 'Unmute' : 'Mute',
                    onPressed: _toggleMute,
                    icon: Icon(_muted ? Icons.mic_off : Icons.mic),
                  ),
                  IconButton.filledTonal(
                    tooltip: _speaker ? 'Speaker on' : 'Speaker off',
                    onPressed: _toggleSpeaker,
                    icon: Icon(_speaker ? Icons.volume_up : Icons.volume_off),
                  ),
                  if (_state == CallState.listening)
                    FilledButton.icon(
                      onPressed: _finishTurn,
                      icon: const Icon(Icons.done),
                      label: const Text('Done'),
                    ),
                  if (_state == CallState.speaking)
                    FilledButton.icon(
                      onPressed: _interrupt,
                      icon: const Icon(Icons.pan_tool_outlined),
                      label: const Text('Interrupt'),
                    ),
                  FilledButton.icon(
                    style: FilledButton.styleFrom(backgroundColor: Colors.red),
                    onPressed: () => _endCall(),
                    icon: const Icon(Icons.call_end),
                    label: const Text('End'),
                  ),
                ]),
          const SizedBox(height: 24),
        ]),
      ),
    );
  }
}
