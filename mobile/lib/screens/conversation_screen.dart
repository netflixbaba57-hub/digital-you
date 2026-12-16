import 'dart:convert';

import 'package:file_picker/file_picker.dart';
import 'package:image_picker/image_picker.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../models/chat_message.dart';
import '../services/api_service.dart';
import '../services/notification_service.dart';
import '../services/offline_service.dart';
import '../services/voice_service.dart';
import '../widgets/markdown_text.dart';
import 'image_viewer_screen.dart';

/// Conversation screen — Phase 2 text chat + Phase 3 voice.
/// Mic button in the input row: tap to record, tap again to stop and
/// transcribe — the transcript is sent as a chat message automatically.
/// Speaker button on each assistant message plays it back with Piper TTS
/// (tap again to stop). While recording, a Cancel button discards it.
/// When Whisper/Piper are not installed on the backend, the app shows the
/// backend's honest message instead of a fake transcript or fake audio.
class ConversationScreen extends StatefulWidget {
  const ConversationScreen({super.key, this.conversationId, this.embedded = false});
  final int? conversationId;
  final bool embedded;

  @override
  State<ConversationScreen> createState() => _ConversationScreenState();
}

class _ConversationScreenState extends State<ConversationScreen> {
  final ApiService _api = ApiService();
  final VoiceService _voice = VoiceService();
  final TextEditingController _controller = TextEditingController();
  final ScrollController _scroll = ScrollController();
  final List<ChatMessage> _messages = <ChatMessage>[];
  bool _sending = false;
  bool _recording = false;
  bool _taskMode = false;
  int _speakingIndex = -1;
  // Pending attachment (uploaded, next message ke sath jayegi).
  String? _pendingAttId;
  String? _pendingAttName;
  String? _pendingAttImage; // base64 preview when the file is an image
  bool _uploading = false;
  bool _voiceReply = true; // spoken answer for voice messages (default ON)
  String _voiceStage = ''; // Listening / Thinking / Speaking + seconds
  bool _wakeEnabled = false;

  @override
  void initState() {
    super.initState();
    _loadHistory();
    ApiService().listReminders().then(NotificationService.scheduleReminders);
    SharedPreferences.getInstance().then((SharedPreferences prefs) {
      if (mounted) {
        setState(() => _wakeEnabled = prefs.getBool('wake_word_enabled') ?? false);
      }
    }).catchError((_) {});
    SharedPreferences.getInstance().then((SharedPreferences prefs) {
      if (mounted) setState(() => _voiceReply = prefs.getBool('voice_reply') ?? true);
    }).catchError((_) {});
  }

  @override
  void didUpdateWidget(ConversationScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.conversationId != widget.conversationId) {
      setState(() => _messages.clear());
      _loadHistory();
    }
  }

  String get _historyCacheKey =>
      'chat_history_${ApiService.authUsername ?? 'user'}_'
      '${widget.conversationId ?? 'latest'}';

  Future<void> _loadHistory() async {
    // Instant: show the cached copy first (no blank wait), then
    // refresh from the server and update the cache.
    try {
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      final String? cached = prefs.getString(_historyCacheKey);
      if (cached != null && mounted && _messages.isEmpty) {
        final List<dynamic> list = jsonDecode(cached) as List<dynamic>;
        setState(() => _messages.addAll(list.map((dynamic t) => ChatMessage(
              text: (t as Map)['content']?.toString() ?? '',
              isUser: t['role'] == 'user'))));
        _scrollToBottom();
      }
    } catch (_) {}
    try {
      final List<Map<String, String>> history = await _api.chatHistory(conversationId: widget.conversationId);
      if (!mounted) return;
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      await prefs.setString(_historyCacheKey, jsonEncode(history));
      if (history.isEmpty) return;
      setState(() {
        _messages.clear();
        _messages.addAll(history.map((Map<String, String> t) => ChatMessage(
              text: t['content'] ?? '', isUser: t['role'] == 'user')));
      });
      _scrollToBottom();
    } catch (_) {
      // Offline: cached copy (if any) stays on screen.
    }
  }

  void _setStage(String stage) {
    if (!mounted) return;
    setState(() { _voiceStage = stage; });
  }

  @override
  void dispose() {
    _scroll.dispose();
    _controller.dispose();
    _voice.dispose();
    super.dispose();
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(_scroll.position.maxScrollExtent,
            duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
      }
    });
  }

  Future<void> _send([String? text]) async {
    String message = (text ?? _controller.text).trim();
    if ((message.isEmpty && _pendingAttId == null) || _sending) return;
    if (message.isEmpty) message = 'Read this attached file and give me a summary.';
    final List<String> attIds = _pendingAttId == null ? const <String>[] : <String>[_pendingAttId!];
    final String? attName = _pendingAttName;
    final String? attImage = _pendingAttImage;
    _controller.clear();
    setState(() {
      _messages.add(ChatMessage(
        text: message, isUser: true, isVoice: text != null,
        imageBase64: attImage, attachmentName: attName,
      ));
      _pendingAttId = null;
      _pendingAttName = null;
      _pendingAttImage = null;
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
              imageBase64: run.imageBase64,
            )));
      } else {
        // Streaming: placeholder bubble fills token by token (typing
        // dots until first words arrive), Gemini-style.
        final int placeholder = _messages.length;
        setState(() => _messages.add(const ChatMessage(text: '', isUser: false)));
        _scrollToBottom();
        final reply = await _api.sendChatStream(
          message,
          conversationId: widget.conversationId,
          attachmentIds: attIds,
          onPartial: (String partial) {
            if (!mounted || placeholder >= _messages.length) return;
            setState(() => _messages[placeholder] =
                ChatMessage(text: partial, isUser: false));
            _scrollToBottom();
          },
        );
        if (!mounted) return;
        final Object? totalMs = reply.timingsMs['total'];
        setState(() => _messages[placeholder] = ChatMessage(
              text: reply.reply,
              isUser: false,
              meta: '${reply.label}${totalMs == null ? '' : ' • ${(totalMs as num) / 1000}s'}'
                  '${reply.remembered.isEmpty ? '' : ' • Remembered: ${reply.remembered.join('; ')}'}',
              imageBase64: reply.imageBase64,
            ));
        _scrollToBottom();
      }
    } catch (e) {
      if (!mounted) return;
      final String? offline = await OfflineService.answer(message);
      if (!mounted) return;
      setState(() => _messages.add(ChatMessage(
          text: offline ?? 'Could not reach the backend: $e\n\n'
              'Tip: download the offline pack in Settings for offline answers.',
          isUser: false,
          meta: offline == null ? null : 'Offline pack')));
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _photoQuestion() async {
    final ImageSource? source = await showModalBottomSheet<ImageSource>(
      context: context,
      builder: (BuildContext ctx) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: <Widget>[
          ListTile(
            leading: const Icon(Icons.photo_camera_outlined),
            title: const Text('Take a photo'),
            onTap: () => Navigator.of(ctx).pop(ImageSource.camera),
          ),
          ListTile(
            leading: const Icon(Icons.photo_library_outlined),
            title: const Text('Choose from gallery'),
            onTap: () => Navigator.of(ctx).pop(ImageSource.gallery),
          ),
        ]),
      ),
    );
    if (source == null) return;
    final XFile? photo = await ImagePicker().pickImage(source: source);
    if (photo == null || !mounted) return;
    final String question = _controller.text.trim().isEmpty
        ? 'What is in this photo? Read any text in it.'
        : _controller.text.trim();
    _controller.clear();
    setState(() {
      _messages.add(ChatMessage(text: question, isUser: true));
      _sending = true;
    });
    try {
      final Map<String, dynamic> res = await _api.askPhoto(photo.path, question);
      if (!mounted) return;
      setState(() => _messages.add(ChatMessage(
          text: res['reply'] as String? ?? '', isUser: false,
          meta: 'Photo • ${res['source'] ?? ''}')));
    } catch (e) {
      if (mounted) {
        setState(() => _messages.add(
            ChatMessage(text: 'Photo question failed: $e', isUser: false)));
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _wakePressed() async {
    // Foreground wake word: short listen, check phrase, then normal mic.
    setState(() => _voiceStage = 'Say: Hey Digital You');
    final bool detected = await _voice.listenForWakeWord();
    if (!mounted) return;
    if (detected) {
      setState(() => _voiceStage = 'Wake word heard. Tap mic and speak.');
      await _onMicPressed();
    } else {
      setState(() => _voiceStage = 'Wake word not heard. Try again.');
    }
  }


  /// Gemini-style "+" menu: everything that used to crowd the input
  /// pill (camera, wake word) plus voice-reply and clear-chat, which
  /// were unreachable when embedded in the chat-first shell.
  Future<void> _showAttachMenu() async {
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (BuildContext ctx) => SafeArea(
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, children: <Widget>[
          ListTile(
            leading: const Icon(Icons.attach_file),
            title: const Text('Attach a file'),
            subtitle: const Text('Image, PDF, doc, sheet, text, zip...'),
            onTap: () { Navigator.of(ctx).pop(); _attach(); },
          ),
          ListTile(
            leading: const Icon(Icons.photo_camera_outlined),
            title: const Text('Ask about a photo'),
            subtitle: const Text('Take a photo or choose from gallery'),
            onTap: () { Navigator.of(ctx).pop(); _photoQuestion(); },
          ),
          if (_wakeEnabled)
            ListTile(
              leading: const Icon(Icons.hearing_outlined),
              title: const Text('Wake word'),
              subtitle: const Text('Say: Hey Digital You'),
              onTap: () { Navigator.of(ctx).pop(); _wakePressed(); },
            ),
          SwitchListTile(
            secondary: const Icon(Icons.volume_up_outlined),
            title: const Text('Voice reply'),
            subtitle: const Text('Speak the answer to voice messages'),
            value: _voiceReply,
            onChanged: (bool v) async {
              Navigator.of(ctx).pop();
              setState(() => _voiceReply = v);
              final SharedPreferences prefs =
                  await SharedPreferences.getInstance();
              await prefs.setBool('voice_reply', v);
              if (!v) await _voice.stopSpeaking();
            },
          ),
          ListTile(
            leading: const Icon(Icons.delete_sweep_outlined),
            title: const Text('Clear chat history'),
            subtitle: const Text('Memories stay'),
            onTap: () async {
              Navigator.of(ctx).pop();
              try {
                await _api.clearChatHistory(
                    conversationId: widget.conversationId);
                if (mounted) setState(() => _messages.clear());
              } catch (e) {
                if (mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(content: Text('Could not clear chat: $e')));
                }
              }
            },
          ),
          ]),
        ),
      ),
    );
  }

  Future<void> _attach() async {
    final PlatformFile? f = await FilePicker.pickFile(
      type: FileType.any, // har tarah ki file: image/pdf/doc/xls/txt/zip...
    );
    if (f == null || f.path == null) return;
    setState(() => _uploading = true);
    try {
      final Map<String, dynamic> att = await _api.uploadAttachment(f.path!, f.name);
      if (!mounted) return;
      final String ext = f.extension?.toLowerCase() ?? '';
      String? preview;
      if (<String>['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'].contains(ext)) {
        try {
          preview = base64Encode(await f.readAsBytes());
        } catch (_) {}
      }
      if (!mounted) return;
      setState(() {
        _pendingAttId = att['id'] as String?;
        _pendingAttName = f.name;
        _pendingAttImage = preview;
      });
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Attached: ${f.name} — now write your question and send.')),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not attach: $e')));
      }
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _onMicPressed() async {
    // Tap mic while speaking = stop speaking first.
    if (_voice.isSpeaking || _speakingIndex >= 0) {
      await _voice.stopSpeaking();
      if (mounted) setState(() { _speakingIndex = -1; _voiceStage = ''; });
      return;
    }
    if (_recording) {
      setState(() => _recording = false);
      _setStage('Thinking…');
      setState(() => _sending = true);
      try {
        final Map<String, dynamic>? res =
            await _voice.stopRecordingAndVoiceChat(speak: _voiceReply, conversationId: widget.conversationId);
        if (res == null || !mounted) return;
        final String transcript = (res['transcript'] as String? ?? '').trim();
        final String reply = (res['reply'] as String? ?? '').trim();
        final Map<String, dynamic> timings =
            (res['timings_ms'] as Map<String, dynamic>?) ?? <String, dynamic>{};
        setState(() {
          if (transcript.isNotEmpty) {
            _messages.add(ChatMessage(text: transcript, isUser: true, isVoice: true));
          }
          _messages.add(ChatMessage(
            text: reply, isUser: false,
            meta: 'Voice • ${res['source'] ?? ''} • ${(timings['total'] ?? 0) / 1000}s',
            imageBase64: res['image_base64'] as String?,
          ));
        });
        final String? audio = res['audio_base64'] as String?;
        if (_voiceReply && audio != null && audio.isNotEmpty) {
          _setStage('Speaking… tap mic to stop');
          setState(() => _speakingIndex = _messages.length - 1);
          await _voice.playWavBase64(audio);
        }
      } on VoiceUnavailableException catch (e) {
        if (!mounted) return;
        if (e.message == 'old-backend') {
          ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
              content: Text('Server update needed for fast voice. Please update backend.')));
        } else {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
        }
      } catch (e) {
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Voice error: $e')));
      } finally {
        if (mounted) setState(() { _sending = false; if (!_voice.isSpeaking) { _voiceStage = ''; _speakingIndex = -1; } });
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
    _setStage('Listening… tap mic again to send');
  }

  Future<void> _cancelRecording() async {
    await _voice.stopRecordingAndVoiceChat(cancelled: true);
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
      await _voice.speak(_messages[index].text.replaceAll(RegExp(r'[#*`>|]'), ' '));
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

  Widget _greeting() {
    const List<(IconData, String, String)> suggestions = <(IconData, String, String)>[
      (Icons.account_tree_outlined, 'Network diagram', 'network diagram banao'),
      (Icons.article_outlined, 'Research', 'research: MikroTik queue best practice'),
      (Icons.menu_book_outlined, 'Dictionary', 'meaning of network'),
      (Icons.psychology_outlined, 'My Brain', 'what have you learned?'),
      (Icons.hub_outlined, 'Linked apps', 'linked apps status'),
      (Icons.help_outline, 'Help', 'help'),
    ];
    return ListView(
      padding: const EdgeInsets.fromLTRB(24, 48, 24, 24),
      children: <Widget>[
        ShaderMask(
          shaderCallback: (Rect bounds) => const LinearGradient(
            colors: <Color>[Color(0xFF4285F4), Color(0xFF9B72CB), Color(0xFFD96570)],
          ).createShader(bounds),
          child: Text('Hello, ${ApiService.greetingName}',
              style: const TextStyle(
                  fontSize: 40, fontWeight: FontWeight.w500, color: Colors.white)),
        ),
        const SizedBox(height: 8),
        Text('How can I help you today?',
            style: TextStyle(
                fontSize: 22,
                color: Theme.of(context).colorScheme.onSurfaceVariant)),
        const SizedBox(height: 32),
        Wrap(
          spacing: 10,
          runSpacing: 10,
          children: suggestions
              .map(((IconData, String, String) item) => ActionChip(
                    avatar: Icon(item.$1, size: 18),
                    label: Text(item.$2),
                    onPressed: () => _send(item.$3),
                  ))
              .toList(),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: widget.embedded ? null : AppBar(title: const Text('Conversation'), actions: <Widget>[
        IconButton(
          icon: const Icon(Icons.delete_sweep_outlined),
          tooltip: 'Clear chat history (memories stay)',
          onPressed: () async {
            await _api.clearChatHistory(conversationId: widget.conversationId);
            if (mounted) setState(() => _messages.clear());
          },
        ),
        Row(mainAxisSize: MainAxisSize.min, children: <Widget>[
          const Text('Voice reply', style: TextStyle(fontSize: 12)),
          Switch(
            value: _voiceReply,
            onChanged: (bool v) async {
              setState(() => _voiceReply = v);
              final SharedPreferences prefs = await SharedPreferences.getInstance();
              await prefs.setBool('voice_reply', v);
              if (!v) await _voice.stopSpeaking();
            },
          ),
        ]),
      ]),
      body: Column(
        children: <Widget>[
          Expanded(
            child: _messages.isEmpty
                ? _greeting()
                : ListView.builder(
                    controller: _scroll,
                    padding: const EdgeInsets.all(12),
                    itemCount: _messages.length,
                    itemBuilder: (BuildContext context, int i) {
                      final ChatMessage m = _messages[i];
                      return Align(
                        alignment: m.isUser ? Alignment.centerRight : Alignment.centerLeft,
                        child: Container(
                          constraints: BoxConstraints(
                              maxWidth: m.isUser
                                  ? MediaQuery.of(context).size.width * 0.78
                                  : MediaQuery.of(context).size.width * 0.96),
                          margin: const EdgeInsets.symmetric(vertical: 4),
                          decoration: m.isUser
                              ? BoxDecoration(
                                  color: Theme.of(context).colorScheme.surfaceContainerHighest,
                                  borderRadius: BorderRadius.circular(24))
                              : null,
                          child: Padding(
                            padding: EdgeInsets.symmetric(
                                horizontal: m.isUser ? 16 : 8, vertical: 10),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              mainAxisSize: MainAxisSize.min,
                              children: <Widget>[
                                Row(
                                  mainAxisSize: MainAxisSize.min,
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: <Widget>[
                                    Flexible(
                                      child: m.isUser
                                          ? Text(m.text, style: const TextStyle(fontSize: 16, height: 1.45))
                                          : m.text.isEmpty
                                              ? const _TypingDots()
                                              : MarkdownText(m.text),
                                    ),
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
                                if (m.attachmentName != null) ...<Widget>[
                                  const SizedBox(height: 6),
                                  Chip(
                                    avatar: const Icon(Icons.attach_file, size: 16),
                                    label: Text(m.attachmentName!),
                                    visualDensity: VisualDensity.compact,
                                  ),
                                ],
                                // Generated diagram/image ya attached photo:
                                // tap = fullscreen viewer (zoom/save/share).
                                if (m.imageBase64 != null) ...<Widget>[
                                  const SizedBox(height: 8),
                                  ChatImage(imageBase64: m.imageBase64!),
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
                                if (!m.isUser) ...<Widget>[
                                  Row(mainAxisSize: MainAxisSize.min, children: <Widget>[
                                    IconButton(
                                      icon: const Icon(Icons.thumb_up_outlined, size: 16),
                                      tooltip: 'Good answer',
                                      onPressed: () async {
                                        try {
                                          await _api.brainFeedback(m.text, 1);
                                          if (context.mounted) {
                                            ScaffoldMessenger.of(context).showSnackBar(
                                                const SnackBar(content: Text('Thanks — noted as a good answer.')));
                                          }
                                        } catch (e) {
                                          if (context.mounted) {
                                            ScaffoldMessenger.of(context).showSnackBar(
                                                SnackBar(content: Text('Could not save feedback: $e')));
                                          }
                                        }
                                      },
                                    ),
                                    IconButton(
                                      icon: const Icon(Icons.thumb_down_outlined, size: 16),
                                      tooltip: 'Wrong answer — teach the correct one',
                                      onPressed: () async {
                                        final TextEditingController c = TextEditingController();
                                        final String? correction = await showDialog<String>(
                                          context: context,
                                          builder: (BuildContext ctx) => AlertDialog(
                                            title: const Text('Teach the correct answer'),
                                            content: TextField(controller: c, decoration: const InputDecoration(hintText: 'Write the correct answer')),
                                            actions: <Widget>[
                                              TextButton(onPressed: () => Navigator.of(ctx).pop(), child: const Text('Cancel')),
                                              FilledButton(onPressed: () => Navigator.of(ctx).pop(c.text.trim()), child: const Text('Save')),
                                            ],
                                          ),
                                        );
                                        if (correction == null) return; // cancelled: send nothing
                                        await _api.brainFeedback(m.text, -1, correction: correction);
                                        if (context.mounted) {
                                          ScaffoldMessenger.of(context).showSnackBar(
                                              const SnackBar(content: Text('Thank you. I will remember this.')));
                                        }
                                      },
                                    ),
                                  ]),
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
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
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
                  const SizedBox(
                    width: 220,
                    child: Text(
                      'One instruction, several steps — e.g. find a video, explain it, compare with your notes, draft a message.',
                      style: TextStyle(fontSize: 12),
                    ),
                  ),
              ],
              ),
            ),
          ),
          if (_voiceStage.isNotEmpty && !_recording)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Row(children: <Widget>[
                const Icon(Icons.graphic_eq, size: 18),
                const SizedBox(width: 8),
                Expanded(child: Text(_voiceStage)),
                if (_voice.isSpeaking)
                  TextButton(
                    onPressed: () async { await _voice.stopSpeaking(); if (mounted) setState(() { _voiceStage = ''; _speakingIndex = -1; }); },
                    child: const Text('Stop'),
                  ),
              ]),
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
          if (_pendingAttName != null || _uploading)
            Padding(
              padding: const EdgeInsets.fromLTRB(8, 4, 8, 0),
              child: Row(
                children: <Widget>[
                  if (_uploading) const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
                  if (_pendingAttName != null)
                    Chip(
                      avatar: const Icon(Icons.attach_file, size: 16),
                      label: Text(_pendingAttName!),
                      onDeleted: () => setState(() {
                        _pendingAttId = null;
                        _pendingAttName = null;
                        _pendingAttImage = null;
                      }),
                    ),
                ],
              ),
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 4, 12, 12),
            child: Container(
              decoration: BoxDecoration(
                color: Theme.of(context).colorScheme.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(32),
              ),
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
              // Gemini-style pill: attach (+) left, text field, mic,
              // send right. Every button is a fixed 40dp box in its
              // own slot, so mic and send can never overlap — not at
              // 320dp width and not when the field grows multiline
              // (buttons stay pinned to the bottom edge).
              child: Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: <Widget>[
                _PillButton(
                  key: const ValueKey<String>('chat-attach'),
                  icon: Icons.add,
                  tooltip: 'Attach, photo, wake word and more',
                  onPressed: (_sending || _uploading) ? null : _showAttachMenu,
                ),
                Expanded(
                  child: TextField(
                    key: const ValueKey<String>('chat-input'),
                    controller: _controller,
                    decoration: const InputDecoration(
                      hintText: 'Ask Digital You…',
                      border: InputBorder.none,
                      isDense: true,
                      contentPadding: EdgeInsets.symmetric(horizontal: 8, vertical: 10),
                    ),
                    maxLines: 5,
                    minLines: 1,
                    onSubmitted: (_) => _send(),
                  ),
                ),
                _PillButton(
                  key: const ValueKey<String>('chat-mic'),
                  icon: _recording ? Icons.mic : Icons.mic_none,
                  color: _recording ? Colors.red : null,
                  tooltip: 'Tap to talk',
                  onPressed: (_sending && !_voice.isSpeaking && _speakingIndex < 0) ? null : _onMicPressed,
                ),
                const SizedBox(width: 4),
                _PillButton(
                  key: const ValueKey<String>('chat-send'),
                  icon: Icons.arrow_upward,
                  tooltip: 'Send',
                  filled: true,
                  onPressed: _sending ? null : () => _send(),
                ),
              ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}


/// One fixed 40x40dp slot in the input pill.
class _PillButton extends StatelessWidget {
  const _PillButton({
    super.key,
    required this.icon,
    required this.tooltip,
    required this.onPressed,
    this.color,
    this.filled = false,
  });
  final IconData icon;
  final String tooltip;
  final VoidCallback? onPressed;
  final Color? color;
  final bool filled;

  @override
  Widget build(BuildContext context) {
    final Widget button = filled
        ? IconButton.filled(
            icon: Icon(icon, size: 20),
            tooltip: tooltip,
            onPressed: onPressed,
            constraints: const BoxConstraints.tightFor(width: 40, height: 40),
            padding: EdgeInsets.zero,
          )
        : IconButton(
            icon: Icon(icon, size: 22, color: color),
            tooltip: tooltip,
            onPressed: onPressed,
            constraints: const BoxConstraints.tightFor(width: 40, height: 40),
            padding: EdgeInsets.zero,
          );
    return SizedBox(width: 40, height: 40, child: button);
  }
}

/// Three animated dots shown while waiting for the first token.
class _TypingDots extends StatefulWidget {
  const _TypingDots();
  @override
  State<_TypingDots> createState() => _TypingDotsState();
}

class _TypingDotsState extends State<_TypingDots>
    with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(
      vsync: this, duration: const Duration(milliseconds: 900))
    ..repeat();
  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _c,
      builder: (BuildContext context, Widget? child) => Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          for (int i = 0; i < 3; i++)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 3, vertical: 8),
              child: Opacity(
                opacity: 0.25 +
                    0.75 *
                        ((_c.value * 3 - i).clamp(0.0, 1.0) -
                                (_c.value * 3 - i - 1).clamp(0.0, 1.0))
                            .abs(),
                child: Container(
                  width: 8,
                  height: 8,
                  decoration: BoxDecoration(
                    color: Theme.of(context).colorScheme.primary,
                    shape: BoxShape.circle,
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
