class ChatMessage {
  const ChatMessage({
    required this.text,
    required this.isUser,
    this.meta,
    this.isVoice = false,
    this.steps = const <String>[],
    this.imageBase64,
    this.attachmentName,
  });

  final String text;
  final bool isUser;

  /// Phase 2 brain label for assistant messages, e.g. "Ollama • llama3.1:8b • greeting".
  final String? meta;

  /// Phase 3: true when the message arrived via voice (mic) rather than typing.
  final bool isVoice;

  /// Phase 9: the plan steps a multi-step task ran, shown under the reply.
  final List<String> steps;

  /// Locally generated image (flowchart / poster PNG, base64) shown
  /// inside the chat bubble when the user asks for an image or flowchart.
  final String? imageBase64;

  /// Attached file name shown in the bubble, when the user attached one.
  final String? attachmentName;
}
