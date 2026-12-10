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
    this.memoryUsed = false,
    this.memoryIds = const <int>[],
  });

  factory ChatReply.fromJson(Map<String, dynamic> json) => ChatReply(
        reply: json['reply'] as String? ?? '',
        source: json['source'] as String? ?? 'fallback',
        model: json['model'] as String? ?? '',
        intent: json['intent'] as String? ?? 'general_chat',
        tool: json['tool'] as String?,
        confidence: (json['confidence'] as num?)?.toDouble() ?? 0,
        memoryUsed: json['memory_used'] as bool? ?? false,
        memoryIds: (json['memory_ids'] as List<dynamic>? ?? const <dynamic>[]).map((dynamic e) => (e as num).toInt()).toList(),
      );

  final String reply;
  final String source;
  final String model;
  final String intent;
  final String? tool;
  final double confidence;
  final bool memoryUsed;
  final List<int> memoryIds;

  /// Short label shown under the assistant's message, e.g. "Ollama • llama3.1:8b".
  String get label {
    final via = source == 'ollama' ? 'Ollama' : 'Local fallback';
    final toolPart = tool == null ? '' : ' • $tool';
    final memoryPart = memoryUsed ? ' • memory' : '';
    return '$via • $model • $intent$toolPart$memoryPart';
  }
}

/// Learned style profile (Phase 4): what the backend learned from the
/// user's own messages. `learned` is false until at least one sample exists.
class PersonalityProfile {
  const PersonalityProfile({
    required this.learned,
    required this.sampleCount,
    required this.language,
    required this.tone,
    required this.greeting,
    required this.avgWords,
    required this.romanUrduRatio,
    required this.topWords,
  });

  factory PersonalityProfile.fromJson(Map<String, dynamic> json) => PersonalityProfile(
        learned: json['learned'] as bool? ?? false,
        sampleCount: (json['sample_count'] as num?)?.toInt() ?? 0,
        language: json['preferred_language'] as String? ?? 'English',
        tone: json['tone'] as String? ?? 'mixed',
        greeting: json['greeting_style'] as String? ?? 'none',
        avgWords: (json['avg_words_per_sample'] as num?)?.toDouble() ?? 0,
        romanUrduRatio: (json['roman_urdu_ratio'] as num?)?.toDouble() ?? 0,
        topWords: (json['top_words'] as List<dynamic>? ?? const <dynamic>[]).map((dynamic e) => e.toString()).toList(),
      );

  factory PersonalityProfile.empty() => const PersonalityProfile(
        learned: false,
        sampleCount: 0,
        language: 'English',
        tone: 'mixed',
        greeting: 'none',
        avgWords: 0,
        romanUrduRatio: 0,
        topWords: <String>[],
      );

  final bool learned;
  final int sampleCount;
  final String language;
  final String tone;
  final String greeting;
  final double avgWords;
  final double romanUrduRatio;
  final List<String> topWords;

  String get summary => learned
      ? '$sampleCount samples • $language • $tone • greeting: $greeting • ~${avgWords.toStringAsFixed(0)} words/message'
      : 'Not learned yet — add some of your own messages below.';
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

  // --- Memory (Phase 5) ----------------------------------------------------
  // Semantic search (?q=), category filter, edit (PUT) and category
  // counts. Scores come back on search results only.

  Future<List<MemoryItem>> listMemories({String? category, String? query}) async {
    final Map<String, String> params = <String, String>{};
    if (category != null && category != 'all') params['category'] = category;
    if (query != null && query.trim().isNotEmpty) params['q'] = query.trim();
    final Uri uri = _uri('/api/memory').replace(queryParameters: params.isEmpty ? null : params);
    final http.Response r = await http.get(uri).timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
    final List<dynamic> items = (jsonDecode(r.body) as Map<String, dynamic>)['memories'] as List<dynamic>;
    return items.map((dynamic e) => MemoryItem.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<List<Map<String, dynamic>>> getMemoryCategories() async {
    final http.Response r = await http.get(_uri('/api/memory/categories')).timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
    return ((jsonDecode(r.body) as Map<String, dynamic>)['categories'] as List<dynamic>)
        .map((dynamic e) => e as Map<String, dynamic>)
        .toList();
  }

  Future<void> addMemory(String content, {String category = 'personal', String? source}) async {
    final http.Response r = await http
        .post(
          _uri('/api/memory'),
          headers: <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            'category': category,
            'content': content,
            if (source != null && source.isNotEmpty) 'source': source,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 201 && r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
  }

  Future<void> updateMemory(int id, {String? content, String? category, String? source}) async {
    final http.Response r = await http
        .put(
          _uri('/api/memory/$id'),
          headers: <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, dynamic>{
            if (content != null) 'content': content,
            if (category != null) 'category': category,
            if (source != null) 'source': source,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
  }

  Future<void> deleteMemory(int id) async {
    final http.Response r = await http.delete(_uri('/api/memory/$id')).timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
  }

  // --- Personality (Phase 4) -------------------------------------------------
  // Style is learned from the user's own messages, stored on the backend
  // only. The AI never claims to be literally the user.

  Future<PersonalityProfile> getPersonalityProfile() async {
    final http.Response r = await http.get(_uri('/api/personality/profile')).timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
    return PersonalityProfile.fromJson(jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<PersonalityProfile> addPersonalitySample(String text) async {
    final http.Response r = await http
        .post(
          _uri('/api/personality/samples'),
          headers: <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, String>{'text': text}),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 201) throw Exception('Backend error ${r.statusCode}');
    return PersonalityProfile.fromJson((jsonDecode(r.body) as Map<String, dynamic>)['profile'] as Map<String, dynamic>);
  }

  Future<void> resetPersonality() async {
    final http.Response r = await http
        .post(
          _uri('/api/personality/reset'),
          headers: <String, String>{'Content-Type': 'application/json'},
          body: jsonEncode(<String, bool>{'confirm': true}),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
  }

  Future<String> styleTest(String prompt) async {
    final http.Response r = await http
        .get(_uri('/api/personality/style-test?prompt=${Uri.encodeComponent(prompt)}'))
        .timeout(const Duration(seconds: 60));
    if (r.statusCode != 200) throw Exception('Backend error ${r.statusCode}');
    return (jsonDecode(r.body) as Map<String, dynamic>)['reply'] as String? ?? '';
  }
}
