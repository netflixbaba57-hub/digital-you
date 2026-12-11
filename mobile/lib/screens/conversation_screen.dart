import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../models/chat_message.dart';
import '../services/api_service.dart';
import '../services/voice_service.dart';

/// Conversation screen — Phase 2 text chat + Phase 3 voice.
/// Mic button in the input row: tap to record, tap again to stop and
/// transcribe — the transcript is sent as a chat message automatically.
/// Speaker button on each assistant message plays it back with Piper TTS
/// (tap again to stop). While recording, a Cancel button discards it.
/// When Whisper/Piper are not installed on the backend, the app shows the
/// backend's honest message instead of a fake transcript or fake audio.
class ConversationScreen extends StatefulWidget {
  const ConversationScreen({super.key});

  @override
  State<ConversationScreen> createState() => _ConversationScreenState();
}

class _ConversationScreenState extends State<ConversationScreen> {
  final ApiService _api = ApiService();
  final VoiceService _voice = VoiceService();
  final TextEditingController _controller = TextEditingController();
  final List<ChatMessage> _messages = <ChatMessage>[];
  bool _sending = false;
  bool _recording = false;
  bool _taskMode = false;
  int _speakingIndex = -1;

  @override
  void dispose() {
    _controller.dispose();
    _voice.dispose();
    super.dispose();
  }

  Future<void> _send([String? text]) async {
    final String message = (text ?? _controller.text).trim();
    if (message.isEmpty || _sending) return;
    _controller.clear();
    setState(() {
      _messages.add(ChatMessage(text: message, isUser: true, isVoice: text != null));
      _sending = true;
    });
    try {
      if (_taskMode) {
        // Phase 9: multi-step task — the backend plans the instruction,
        // runs the steps in order, and returns one combined answer.
        final TaskRun run = await _api.runTask(
          message,
          history: _messages
              .map((ChatMessage m) => <String, String>{
                    'role': m.isUser ? 'user' : 'assistant',
                    'content': m.text,
                  })
              .toList(),
        );
        if (!mounted) return;
        setState(() => _messages.add(ChatMessage(
              text: run.finalAnswer,
              isUser: false,
              meta: 'Multi-step task • ${run.status} • ${run.language}',
              steps: run.stepLines,
            )));
      } else {
        final reply = await _api.sendChat(
          message,
          history: _messages
              .map((ChatMessage m) => <String, String>{
                    'role': m.isUser ? 'user' : 'assistant',
                    'content': m.text,
                  })
              .toList(),
        );
        if (!mounted) return;
        setState(() => _messages.add(ChatMessage(
              text: reply.reply,
              isUser: false,
              meta: reply.label,
              imageBase64: reply.imageBase64,
            )));
      }
    } catch (e) {
      if (!mounted) return;
      setState(() => _messages.add(ChatMessage(text: 'Could not reach the backend: $e', isUser: false)));
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _onMicPressed() async {
    if (_recording) {
      setState(() => _recording = false);
      try {
        final String? text = await _voice.stopRecordingAndTranscribe();
        if (text != null && mounted) await _send(text);
      } on VoiceUnavailableException catch (e) {
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
      } catch (e) {
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Voice error: $e')));
      }
      return;
    }
    final bool started = await _voice.startRecording();
    if (!mounted) return;
    if (!started) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Microphone permission denied — allow it in Android Settings.')),
      );
      return;
    }
    setState(() => _recording = true);
  }

  Future<void> _cancelRecording() async {
    await _voice.stopRecordingAndTranscribe(cancelled: true);
    if (mounted) setState(() => _recording = false);
  }

  Future<void> _onSpeakerPressed(int index) async {
    if (_speakingIndex == index) {
      await _voice.stopSpeaking();
      if (mounted) setState(() => _speakingIndex = -1);
      return;
    }
    setState(() => _speakingIndex = index);
    try {
      await _voice.speak(_messages[index].text);
    } on VoiceUnavailableException catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Voice error: $e')));
    } finally {
      if (mounted) setState(() => _speakingIndex = -1);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Conversation')),
      body: Column(
        children: <Widget>[
          Expanded(
            child: _messages.isEmpty
                ? const Center(child: Text('Say hello — type, or tap the mic to talk.'))
                : ListView.builder(
                    padding: const EdgeInsets.all(12),
                    itemCount: _messages.length,
                    itemBuilder: (BuildContext context, int i) {
                      final ChatMessage m = _messages[i];
                      return Align(
                        alignment: m.isUser ? Alignment.centerRight : Alignment.centerLeft,
                        child: Card(
                          color: m.isUser ? Theme.of(context).colorScheme.primaryContainer : null,
                          child: Padding(
                            padding: const EdgeInsets.all(12),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              mainAxisSize: MainAxisSize.min,
                              children: <Widget>[
                                Row(
                                  mainAxisSize: MainAxisSize.min,
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: <Widget>[
                                    Flexible(child: Text(m.text)),
                                    if (!m.isUser) ...<Widget>[
                                      const SizedBox(width: 4),
                                      InkWell(
                                        onTap: () => _onSpeakerPressed(i),
                                        child: Icon(
                                          _speakingIndex == i ? Icons.volume_off : Icons.volume_up,
                                          size: 18,
                                        ),
                                      ),
                                    ],
                                  ],
                                ),
                                // Locally generated image / flowchart in chat.
                                if (m.imageBase64 != null) ...<Widget>[
                                  const SizedBox(height: 8),
                                  ClipRRect(
                                    borderRadius: BorderRadius.circular(12),
                                    child: Image.memory(
                                      base64Decode(m.imageBase64!),
                                      width: 320,
                                      fit: BoxFit.contain,
                                    ),
                                  ),
                                ],
                                if (m.meta != null) ...<Widget>[
                                  const SizedBox(height: 6),
                                  Text(
                                    m.meta!,
                                    style: Theme.of(context).textTheme.labelSmall,
                                  ),
                                ],
                                // Phase 9: the plan steps a multi-step task ran.
                                if (m.steps.isNotEmpty) ...<Widget>[
                                  const SizedBox(height: 6),
                                  ...m.steps.map((String s) => Text(
                                        s,
                                        style: Theme.of(context).textTheme.labelSmall,
                                      )),
                                ],
                                if (m.isVoice) ...<Widget>[
                                  const SizedBox(height: 6),
                                  Text(
                                    'via voice',
                                    style: Theme.of(context).textTheme.labelSmall,
                                  ),
                                ],
                              ],
                            ),
                          ),
                        ),
                      );
                    },
                  ),
          ),
          if (_sending) const LinearProgressIndicator(),
          Padding(
            padding: const EdgeInsets.fromLTRB(8, 8, 8, 0),
            child: Row(
              children: <Widget>[
                ChoiceChip(
                  label: const Text('Chat'),
                  selected: !_taskMode,
                  onSelected: (_) => setState(() => _taskMode = false),
                ),
                const SizedBox(width: 8),
                ChoiceChip(
                  label: const Text('Multi-step task'),
                  selected: _taskMode,
                  onSelected: (_) => setState(() => _taskMode = true),
                ),
                const SizedBox(width: 8),
                if (_taskMode)
                  const Expanded(
                    child: Text(
                      'One instruction, several steps — e.g. find a video, explain it, compare with your notes, draft a message.',
                      style: TextStyle(fontSize: 12),
                    ),
                  ),
              ],
            ),
          ),
          if (_recording)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Row(
                children: <Widget>[
                  const Icon(Icons.mic, color: Colors.red),
                  const SizedBox(width: 8),
                  const Expanded(child: Text('Listening… tap the mic again to stop')),
                  TextButton(onPressed: _cancelRecording, child: const Text('Cancel')),
                ],
              ),
            ),
          Padding(
            padding: const EdgeInsets.all(8),
            child: Row(
              children: <Widget>[
                IconButton(
                  icon: Icon(_recording ? Icons.mic : Icons.mic_none, color: _recording ? Colors.red : null),
                  onPressed: _sending ? null : _onMicPressed,
                  tooltip: 'Tap to talk',
                ),
                Expanded(
                  child: TextField(
                    controller: _controller,
                    decoration: const InputDecoration(hintText: 'Type a message…', border: OutlineInputBorder()),
                    onSubmitted: (_) => _send(),
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(icon: const Icon(Icons.send), onPressed: _sending ? null : () => _send()),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
