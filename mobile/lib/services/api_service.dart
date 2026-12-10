import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/memory_item.dart';

/// Talks to the local FastAPI backend over the LAN. No cloud, no API key.
///
/// Base URL priority:
///   1. `--dart-define BACKEND_URL=...` at `flutter run` time
///   2. Saved value in Settings (SharedPreferences)
///   3. Default: http://10.0.2.2:8000 (Android emulator alias for the host PC)
/// One chat reply from the backend, with Phase 2 brain metadata:
/// which local model (if any) answered, what intent was detected, and
/// which tool (if any) was used. `source` is "ollama" or "fallback".
class ChatReply {
  const ChatReply({
    required this.reply,
    required this.source,
    required this.model,
    required this.intent,
    this.tool,
    this.confidence = 0,
  });

  factory ChatReply.fromJson(Map<String, dynamic> json) => ChatReply(
        reply: json['reply'] as String? ?? '',
        source: json['source'] as String? ?? 'fallback',
        model: json['model'] as String? ?? '',
        intent: json['intent'] as String? ?? 'general_chat',
        tool: json['tool'] as String?,
        confidence: (json['confidence'] as num?)?.toDouble() ?? 0,
      );

  final String reply;
  final String source;
  final String model;
  final String intent;
  final String? tool;
  final double confidence;

  /// Short label shown under the assistant's message, e.g. "Ollama • llama3.1:8b".
  String get label {
    final via = source == 'ollama' ? 'Ollama' : 'Local fallback';
    final toolPart = tool == null ? '' : ' • $tool';
    return '$via • $model • $intent$toolPart';
  }
}

class ApiService {
  static const String backendUrlKey = 'backend_url';
  static const String defaultBaseUrl = 'http://10.0.2.2:8000';

  final String baseUrl;

  ApiService({String? baseUrl})
      : baseUrl = (baseUrl ?? const String.fromEnvironment('BACKEND_URL', defaultValue: defaultBaseUrl))
            .replaceAll(RegExp(r'/$'), '');

  Uri _uri(String path) => Uri.parse('$baseUrl$path');

  Future<bool> healthCheck() async {
    try {
      final http.Response r = await http.get(_uri('/health')).timeout(const Duration(seconds: 5));
      return r.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  Future<ChatReply> sendChat(String message, {List<Map<String, String>>? history}) async {
    final http.Response r = await http
        .post(
          _uri('/api/chat'),
          headers: <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'message': message,
            if (history != null) 'history': history,
          }),
        )
        .timeout(const Duration(seconds: 60));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
    return ChatReply.fromJson(jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<List<MemoryItem>> listMemories() async {
    final http.Response r = await http.get(_uri('/api/memory')).timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
    final List<dynamic> items = (jsonDecode(r.body) as Map<String, dynamic>)['memories'] as List<dynamic>;
    return items.map((dynamic e) => MemoryItem.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<void> addMemory(String content, {String category = 'personal'}) async {
    final http.Response r = await http
        .post(
          _uri('/api/memory'),
          headers: <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, String>{'category': category, 'content': content}),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 201) throw Exception('Backend error ${r.statusCode}');
  }

  Future<void> deleteMemory(int id) async {
    final http.Response r = await http.delete(_uri('/api/memory/$id')).timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
  }
}
