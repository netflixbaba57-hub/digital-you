class ChatMessage {
  const ChatMessage({required this.text, required this.isUser, this.meta});

  final String text;
  final bool isUser;

  /// Phase 2 brain label for assistant messages, e.g. "Ollama • llama3.1:8b • greeting".
  final String? meta;
}
