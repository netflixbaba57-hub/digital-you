import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import '../models/memory_item.dart';
import 'server_manager.dart';

/// Talks to the local FastAPI backend over the LAN. No cloud, no API key.
///
/// Base URL priority:
///   1. `--dart-define BACKEND_URL=...` at `flutter run` time
///   2. Saved value in Settings (SharedPreferences)
///   3. Default: http://103.177.241.50:1123 (Android emulator alias for the host PC)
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
    this.imageBase64,
    this.imageKind,
    this.remembered = const <String>[],
    this.conversationId,
    this.timingsMs = const <String, dynamic>{},
    this.cached = false,
  });

  factory ChatReply.fromJson(Map<String, dynamic> json) => ChatReply(
        reply: json['reply'] as String? ?? '',
        source: json['source'] as String? ?? 'fallback',
        model: json['model'] as String? ?? '',
        intent: json['intent'] as String? ?? 'general_chat',
        tool: json['tool'] as String?,
        confidence: (json['confidence'] as num?)?.toDouble() ?? 0,
        memoryUsed: json['memory_used'] as bool? ?? false,
        memoryIds: (json['memory_ids'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => (e as num).toInt())
            .toList(),
        imageBase64: json['image_base64'] as String?,
        imageKind: json['image_kind'] as String?,
        remembered: (json['remembered'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => e.toString())
            .toList(),
        conversationId: (json['conversation_id'] as num?)?.toInt(),
        timingsMs: (json['timings_ms'] as Map<String, dynamic>?) ??
            const <String, dynamic>{},
        cached: json['cached'] as bool? ?? false,
      );

  final String reply;
  final String source;
  final String model;
  final String intent;
  final String? tool;
  final double confidence;
  final bool memoryUsed;
  final List<int> memoryIds;

  /// Locally generated flowchart/poster PNG (base64), when the user
  /// asked the chat to make an image or flowchart.
  final int? conversationId;
  final String? imageBase64;
  final String? imageKind;
  final List<String> remembered;
  final Map<String, dynamic> timingsMs;
  final bool cached;

  /// Short label shown under the assistant's message, e.g. "Ollama • llama3.1:8b".
  String get label {
    final via = cached
        ? 'Instant (saved answer)'
        : source == 'corpus-fast'
            ? 'Fast answer'
            : source == 'ollama'
                ? 'Ollama'
                : source;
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

  factory PersonalityProfile.fromJson(Map<String, dynamic> json) =>
      PersonalityProfile(
        learned: json['learned'] as bool? ?? false,
        sampleCount: (json['sample_count'] as num?)?.toInt() ?? 0,
        language: json['preferred_language'] as String? ?? 'English',
        tone: json['tone'] as String? ?? 'mixed',
        greeting: json['greeting_style'] as String? ?? 'none',
        avgWords: (json['avg_words_per_sample'] as num?)?.toDouble() ?? 0,
        romanUrduRatio: (json['roman_urdu_ratio'] as num?)?.toDouble() ?? 0,
        topWords: (json['top_words'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => e.toString())
            .toList(),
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

/// One learned video (Phase 6). `status` is "done", "failed" (with an
/// honest `error` reason) or "processing". The list endpoint omits the
/// full transcript; the detail endpoint includes it.
class VideoItem {
  const VideoItem({
    required this.id,
    required this.title,
    required this.status,
    this.filename,
    this.durationSeconds,
    this.fileSize,
    this.error,
    this.summary,
    this.keyPoints = const <String>[],
    this.notes = const <String>[],
    this.transcript,
    this.memoryId,
    this.createdAt,
  });

  factory VideoItem.fromJson(Map<String, dynamic> json) => VideoItem(
        id: (json['id'] as num).toInt(),
        title: json['title'] as String? ?? 'Untitled video',
        status: json['status'] as String? ?? 'processing',
        filename: json['filename'] as String?,
        durationSeconds: (json['duration_seconds'] as num?)?.toDouble(),
        fileSize: (json['file_size'] as num?)?.toInt(),
        error: json['error'] as String?,
        summary: json['summary'] as String?,
        keyPoints: (json['key_points'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => e.toString())
            .toList(),
        notes: (json['notes'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => e.toString())
            .toList(),
        transcript: json['transcript'] as String?,
        memoryId: (json['memory_id'] as num?)?.toInt(),
        createdAt: json['created_at'] as String?,
      );

  final int id;
  final String title;
  final String status;
  final String? filename;
  final double? durationSeconds;
  final int? fileSize;
  final String? error;
  final String? summary;
  final List<String> keyPoints;
  final List<String> notes;
  final String? transcript;
  final int? memoryId;
  final String? createdAt;

  bool get isDone => status == 'done';
  bool get isFailed => status == 'failed';

  String get durationLabel {
    if (durationSeconds == null) return '';
    final int total = durationSeconds!.round();
    return '${total ~/ 60}:${(total % 60).toString().padLeft(2, '0')}';
  }

  String get sizeLabel {
    if (fileSize == null) return '';
    if (fileSize! >= 1024 * 1024) {
      return '${(fileSize! / (1024 * 1024)).toStringAsFixed(1)} MB';
    }
    if (fileSize! >= 1024) return '${(fileSize! / 1024).toStringAsFixed(0)} KB';
    return '$fileSize B';
  }
}

/// One communication platform (Phase 7). `configured` means its
/// credentials are present in backend/.env; `sendingEnabled` means its
/// explicit opt-in send flag is on. No secrets ever come back here.
class IntegrationStatus {
  const IntegrationStatus({
    required this.platform,
    required this.displayName,
    required this.apiName,
    required this.description,
    required this.setupUrl,
    required this.configured,
    required this.sendingEnabled,
    this.canDo = const <String>[],
    this.cannotDo = const <String>[],
    this.requires = const <String>[],
    this.fields = const <Map<String, dynamic>>[],
    this.values = const <String, dynamic>{},
    this.guide = const <String>[],
    this.unavailable = false,
    this.source = 'none',
    this.sourceLabel = '',
    this.envConfigured = false,
    this.ownConfigured = false,
  });

  factory IntegrationStatus.fromJson(Map<String, dynamic> json) =>
      IntegrationStatus(
        platform: json['platform'] as String? ?? '',
        displayName: json['display_name'] as String? ?? '',
        apiName: json['api_name'] as String? ?? '',
        description: json['description'] as String? ?? '',
        setupUrl: json['setup_url'] as String? ?? '',
        configured: json['configured'] as bool? ?? false,
        sendingEnabled: json['sending_enabled'] as bool? ?? false,
        canDo: (json['can_do'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => e.toString())
            .toList(),
        cannotDo: (json['cannot_do'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => e.toString())
            .toList(),
        requires: (json['requires'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => e.toString())
            .toList(),
        fields: (json['fields'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => Map<String, dynamic>.from(e as Map))
            .toList(),
        values: Map<String, dynamic>.from(
            json['values'] as Map? ?? const <String, dynamic>{}),
        guide: (json['guide'] as List<dynamic>? ?? const <dynamic>[])
            .map((dynamic e) => e.toString())
            .toList(),
        unavailable: json['unavailable'] as bool? ?? false,
        source: json['source'] as String? ?? 'none',
        sourceLabel: json['source_label'] as String? ?? '',
        envConfigured: json['env_configured'] as bool? ?? false,
        ownConfigured: json['own_configured'] as bool? ??
            (json['configured'] as bool? ?? false),
      );

  final String platform;
  final String displayName;
  final String apiName;
  final String description;
  final String setupUrl;
  final bool configured;
  final bool sendingEnabled;
  final List<String> canDo;
  final List<String> cannotDo;
  final List<String> requires;
  final List<Map<String, dynamic>> fields;
  final Map<String, dynamic> values;
  final List<String> guide;
  final bool unavailable;

  /// 'your saved key' | 'server settings (.env)' | 'none'.
  /// [configured] is true only for the user's own saved key.
  final String source;
  final String sourceLabel;
  final bool envConfigured;
  final bool ownConfigured;

  String get stateLabel => !configured
      ? 'Not configured'
      : (sendingEnabled
          ? 'Configured • sending on'
          : 'Configured • draft only');
}

/// A suggested reply generated by the local brain (Phase 7). Drafts
/// only — `sent` is always false in this phase; nothing was sent.
class IntegrationDraft {
  const IntegrationDraft(
      {required this.draft,
      required this.intent,
      required this.source,
      required this.note});

  factory IntegrationDraft.fromJson(Map<String, dynamic> json) =>
      IntegrationDraft(
        draft: json['draft'] as String? ?? '',
        intent: json['intent'] as String? ?? 'general_chat',
        source: json['source'] as String? ?? 'fallback',
        note: json['note'] as String? ?? '',
      );

  final String draft;
  final String intent;
  final String source;
  final String note;
}

/// One row of the integrations audit log (Phase 7). No message bodies.
class IntegrationAuditEntry {
  const IntegrationAuditEntry(
      {required this.id,
      required this.platform,
      required this.action,
      required this.status,
      this.detail,
      this.createdAt});

  factory IntegrationAuditEntry.fromJson(Map<String, dynamic> json) =>
      IntegrationAuditEntry(
        id: (json['id'] as num?)?.toInt() ?? 0,
        platform: json['platform'] as String? ?? '',
        action: json['action'] as String? ?? '',
        status: json['status'] as String? ?? '',
        detail: json['detail'] as String?,
        createdAt: json['created_at'] as String?,
      );

  final int id;
  final String platform;
  final String action;
  final String status;
  final String? detail;
  final String? createdAt;
}

/// Responder settings (Phase 8): mode, allowed contact categories,
/// routine reply templates. The mode decides whether anything may
/// auto-send; "manual" and "available" never auto-send.
class ResponderSettings {
  const ResponderSettings(
      {required this.mode,
      this.allowedCategories = const <String>[],
      this.routineTemplates = const <String, String>{}});

  factory ResponderSettings.fromJson(Map<String, dynamic> json) =>
      ResponderSettings(
        mode: json['mode'] as String? ?? 'manual',
        allowedCategories:
            (json['allowed_categories'] as List<dynamic>? ?? const <dynamic>[])
                .map((dynamic e) => e.toString())
                .toList(),
        routineTemplates: (json['routine_templates'] as Map<String, dynamic>? ??
                const <String, dynamic>{})
            .map((String k, dynamic v) =>
                MapEntry<String, String>(k, v.toString())),
      );

  final String mode;
  final List<String> allowedCategories;
  final Map<String, String> routineTemplates;
}

/// One inbox message (Phase 8). `decisionAction` is "draft", "send",
/// "needs_approval" or "blocked"; `draftReply` is a template reply,
/// never a free-text model reply.
class ResponderInboxItem {
  const ResponderInboxItem({
    required this.id,
    required this.platform,
    required this.sender,
    required this.senderCategory,
    required this.message,
    required this.priority,
    required this.status,
    this.decisionAction,
    this.draftReply,
    this.confidence,
    this.reason,
    this.createdAt,
  });

  factory ResponderInboxItem.fromJson(Map<String, dynamic> json) =>
      ResponderInboxItem(
        id: (json['id'] as num).toInt(),
        platform: json['platform'] as String? ?? '',
        sender: json['sender'] as String? ?? '',
        senderCategory: json['sender_category'] as String? ?? 'unknown',
        message: json['message'] as String? ?? '',
        priority: json['priority'] as String? ?? 'low',
        status: json['status'] as String? ?? 'new',
        decisionAction: json['decision_action'] as String?,
        draftReply: json['draft_reply'] as String?,
        confidence: (json['confidence'] as num?)?.toDouble(),
        reason: json['reason'] as String?,
        createdAt: json['created_at'] as String?,
      );

  final int id;
  final String platform;
  final String sender;
  final String senderCategory;
  final String message;
  final String priority;
  final String status;
  final String? decisionAction;
  final String? draftReply;
  final double? confidence;
  final String? reason;
  final String? createdAt;
}

/// One responder history row (Phase 8): a decision, a send, a
/// rejection, or a failed send — newest first.
class ResponderHistoryEntry {
  const ResponderHistoryEntry({
    required this.id,
    required this.platform,
    required this.sender,
    required this.senderCategory,
    required this.action,
    required this.decision,
    this.draftReply,
    this.reason,
    this.createdAt,
  });

  factory ResponderHistoryEntry.fromJson(Map<String, dynamic> json) =>
      ResponderHistoryEntry(
        id: (json['id'] as num).toInt(),
        platform: json['platform'] as String? ?? '',
        sender: json['sender'] as String? ?? '',
        senderCategory: json['sender_category'] as String? ?? 'unknown',
        action: json['action'] as String? ?? '',
        decision: json['decision'] as String? ?? '',
        draftReply: json['draft_reply'] as String?,
        reason: json['reason'] as String?,
        createdAt: json['created_at'] as String?,
      );

  final int id;
  final String platform;
  final String sender;
  final String senderCategory;
  final String action;
  final String decision;
  final String? draftReply;
  final String? reason;
  final String? createdAt;
}

class ApiService {
  static const String backendUrlKey = 'backend_url';
  static const String authTokenKey = 'auth_token';
  static const String authUsernameKey = 'auth_username';

  /// Session token for the logged-in user. Every request carries it so
  /// the backend scopes data to this login only — another user's data
  /// is never returned.
  static String? authToken;
  static String? authUsername;

  /// Greet THIS logged-in user by their own name. Yasir sees Yasir,
  /// Ahad sees Ahad — never a fixed name. Cleared on logout.
  static String get greetingName {
    final String name = (authUsername ?? '').trim();
    if (name.isEmpty) return 'there';
    return name[0].toUpperCase() + name.substring(1);
  }

  static String _tokenKeyFor(String url) => 'auth_token::$url';
  static String _usernameKeyFor(String url) => 'auth_username::$url';

  /// Friendly simple-English message for any failure — the app must never
  /// show a raw exception or crash on a bad URL / offline server.
  static String friendlyError(Object e) {
    if (e is TimeoutException) {
      return 'Server did not reply in time. Is the server on? Try again.';
    }
    if (e is SocketException || e is http.ClientException) {
      return 'Could not reach the server. Check IP/port, Wi-Fi or mobile data.';
    }
    if (e is FormatException) {
      return 'Could not understand the server reply. Select the correct Digital You server.';
    }
    return e.toString().replaceFirst('Exception: ', '');
  }

  static String friendlyHttpError(http.Response r) {
    String detail = '';
    try {
      final dynamic decoded = jsonDecode(r.body);
      if (decoded is Map && decoded['detail'] != null) {
        detail = decoded['detail'].toString();
      }
    } catch (_) {}
    if (r.statusCode == 401 || r.statusCode == 403) {
      return 'Login expired — please log in again.';
    }
    if (r.statusCode == 404) return 'Not found on the server (404).';
    if (r.statusCode >= 500) {
      return detail.isEmpty
          ? 'Server error (${r.statusCode}) — try again later.'
          : 'Server error: $detail';
    }
    return detail.isEmpty ? 'Request failed (${r.statusCode}).' : detail;
  }

  /// Loads the session token saved for the SELECTED server only —
  /// a token from one server is never sent to another.
  static Future<void> loadAuth() async {
    try {
      await ServerManager.load();
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      final String url = ServerManager.selected.url;
      authToken = prefs.getString(_tokenKeyFor(url));
      authUsername = prefs.getString(_usernameKeyFor(url));
      if (authToken == null) {
        // Migrate the old single-server token if it belonged here.
        final String legacyUrl =
            ServerManager.normalizeUrl(prefs.getString(backendUrlKey) ?? '');
        final String? legacyToken = prefs.getString(authTokenKey);
        if (legacyToken != null && (legacyUrl.isEmpty || legacyUrl == url)) {
          authToken = legacyToken;
          authUsername = prefs.getString(authUsernameKey);
          await prefs.setString(_tokenKeyFor(url), legacyToken);
          if (authUsername != null) {
            await prefs.setString(_usernameKeyFor(url), authUsername!);
          }
        }
      }
    } catch (_) {}
  }

  static Future<void> saveAuth(String token, String username,
      {String? serverUrl}) async {
    authToken = token;
    authUsername = username;
    final String url =
        ServerManager.normalizeUrl(serverUrl ?? ServerManager.selected.url);
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    await prefs.setString(_tokenKeyFor(url), token);
    await prefs.setString(_usernameKeyFor(url), username);
  }

  static Future<void> clearAuth({String? serverUrl}) async {
    authToken = null;
    authUsername = null;
    final String url =
        ServerManager.normalizeUrl(serverUrl ?? ServerManager.selected.url);
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    await prefs.remove(_tokenKeyFor(url));
    await prefs.remove(_usernameKeyFor(url));
    await prefs.remove(authTokenKey);
    await prefs.remove(authUsernameKey);
  }

  /// Startup session check: true only if the selected server accepts
  /// the saved token. Expired/invalid token -> cleared, login page.
  /// Server unreachable -> keep the session (offline), Tools screen
  /// shows the connection problem instead of trapping the user.
  Future<bool> validateSession() async {
    if (authToken == null) return false;
    try {
      final http.Response r = await http
          .get(_uri('/api/auth/me'), headers: _authHeaders)
          .timeout(const Duration(seconds: 8));
      if (r.statusCode == 200) {
        try {
          final Map<String, dynamic> json =
              jsonDecode(r.body) as Map<String, dynamic>;
          final Map<String, dynamic>? user =
              json['user'] as Map<String, dynamic>?;
          if (user != null && user['username'] is String) {
            authUsername = user['username'] as String;
          }
        } catch (_) {}
        return true;
      }
      if (r.statusCode == 401 || r.statusCode == 403) {
        await clearAuth(serverUrl: baseUrl);
        return false;
      }
      return true;
    } catch (_) {
      return true;
    }
  }

  Map<String, String> get _headers => <String, String>{
        'Content-Type': 'application/json',
        if (authToken != null) 'Authorization': 'Bearer $authToken',
      };

  Map<String, String> get _authHeaders => <String, String>{
        if (authToken != null) 'Authorization': 'Bearer $authToken',
      };

  /// Register a new separate account. Returns error text or null on success.
  Future<String?> register(String username, String password,
          {String inviteCode = ''}) =>
      _authCall('/api/auth/register', username, password,
          inviteCode: inviteCode);

  /// Log in to an existing account. Returns error text or null on success.
  Future<String?> login(String username, String password) =>
      _authCall('/api/auth/login', username, password);

  Future<String?> _authCall(String path, String username, String password,
      {String inviteCode = ''}) async {
    try {
      final http.Response r = await http
          .post(_uri(path),
              headers: _headers,
              body: jsonEncode(<String, String>{
                'username': username,
                'password': password,
                if (inviteCode.isNotEmpty) 'invite_code': inviteCode,
              }))
          .timeout(const Duration(seconds: 15));
      final Map<String, dynamic> json =
          jsonDecode(r.body) as Map<String, dynamic>;
      if (r.statusCode != 200) {
        return friendlyHttpError(r);
      }
      if (json['pending'] == true || json['token'] == null) {
        return json['message'] as String? ??
            'Account created. Please wait for owner approval.';
      }
      final Map<String, dynamic> user = json['user'] as Map<String, dynamic>;
      await saveAuth(json['token'] as String, user['username'] as String,
          serverUrl: baseUrl);
      return null;
    } catch (e) {
      return friendlyError(e);
    }
  }

  Future<void> logout() async {
    try {
      await http
          .post(_uri('/api/auth/logout'), headers: _authHeaders)
          .timeout(const Duration(seconds: 10));
    } catch (_) {}
    await clearAuth(serverUrl: baseUrl);
  }

  static const String defaultBaseUrl = 'http://103.177.241.50:1123';

  final String baseUrl;

  ApiService({String? baseUrl}) : baseUrl = _resolveBaseUrl(baseUrl);

  static String _resolveBaseUrl(String? given) {
    final String clean = ServerManager.normalizeUrl(given ?? '');
    if (clean.isNotEmpty) return clean;
    // Selected saved server wins over the build-time URL, so a fresh
    // APK always starts on the live IP preset / user's choice.
    final String? selected = ServerManager.selectedUrl;
    if (selected != null && selected.isNotEmpty) return selected;
    final String env = ServerManager.normalizeUrl(const String.fromEnvironment(
        'BACKEND_URL',
        defaultValue: defaultBaseUrl));
    return env.isEmpty ? defaultBaseUrl : env;
  }

  Uri _uri(String path) => Uri.parse('$baseUrl$path');

  Future<bool> healthCheck() async {
    try {
      final http.Response r = await http
          .get(_uri('/health'), headers: _authHeaders)
          .timeout(const Duration(seconds: 5));
      return r.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  /// Raw JSON GET for the Tools screen; returns null instead of
  /// throwing so one dead check never hides the others.
  Future<Map<String, dynamic>?> getJsonOrNull(String path) async {
    try {
      final http.Response r = await http
          .get(_uri(path), headers: _authHeaders)
          .timeout(const Duration(seconds: 8));
      if (r.statusCode != 200) return null;
      final dynamic decoded = jsonDecode(r.body);
      return decoded is Map<String, dynamic> ? decoded : null;
    } catch (_) {
      return null;
    }
  }

  /// Timed health check for one server URL (Tools / server list).
  static Future<({bool ok, int millis, String note})> testServer(
      String url) async {
    final Stopwatch sw = Stopwatch()..start();
    try {
      final ApiService api = ApiService(baseUrl: url);
      final http.Response r = await http
          .get(api._uri('/health'))
          .timeout(const Duration(seconds: 6));
      sw.stop();
      if (r.statusCode == 200) {
        String version = '';
        try {
          version = (jsonDecode(r.body) as Map<String, dynamic>)['version']
                  as String? ??
              '';
        } catch (_) {}
        return (
          ok: true,
          millis: sw.elapsedMilliseconds,
          note: version.isEmpty ? 'ok' : 'v$version'
        );
      }
      return (
        ok: false,
        millis: sw.elapsedMilliseconds,
        note: 'HTTP ${r.statusCode}'
      );
    } catch (e) {
      sw.stop();
      return (
        ok: false,
        millis: sw.elapsedMilliseconds,
        note: friendlyError(e)
      );
    }
  }

  Future<Map<String, dynamic>> dictionary(String word) async {
    final http.Response r = await http
        .get(_uri('/api/dictionary/${Uri.encodeComponent(word)}'),
            headers: _authHeaders)
        .timeout(const Duration(seconds: 30));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> research(String topic, String depth) async {
    final http.Response r = await http
        .post(_uri('/api/research'),
            headers: _headers,
            body: jsonEncode(<String, String>{'topic': topic, 'depth': depth}))
        .timeout(const Duration(seconds: 180));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<List<dynamic>> researchPapers() async {
    final http.Response r = await http
        .get(_uri('/api/research/papers'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return (jsonDecode(r.body) as Map<String, dynamic>)['papers']
            as List<dynamic>? ??
        <dynamic>[];
  }

  Future<Map<String, dynamic>> researchPaper(int id) async {
    final http.Response r = await http
        .get(_uri('/api/research/papers/$id'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  /// Download a saved research paper as PDF bytes (login required;
  /// the backend only serves this user's own papers).
  Future<Uint8List> researchPaperPdf(int id) async {
    final http.Response r = await http
        .get(_uri('/api/research/papers/$id/pdf'), headers: _authHeaders)
        .timeout(const Duration(seconds: 60));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return r.bodyBytes;
  }

  Future<Map<String, dynamic>> brainProfile() async {
    final http.Response r = await http
        .get(_uri('/api/brain/profile'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<void> setBrainLearning(bool enabled) async {
    final http.Response r = await http
        .post(_uri('/api/brain/learning?enabled=$enabled'),
            headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<void> brainFeedback(String reply, int rating,
      {String? correction}) async {
    final http.Response r = await http
        .post(_uri('/api/brain/feedback'),
            headers: _headers,
            body: jsonEncode(<String, dynamic>{
              'reply': reply,
              'rating': rating,
              'correction': correction
            }))
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<List<Map<String, String>>> chatHistory({int? conversationId}) async {
    final http.Response r = await http
        .get(
            _uri(
                '/api/chat/history?limit=100${conversationId == null ? '' : '&conversation_id=$conversationId'}'),
            headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final List<dynamic> items = (jsonDecode(r.body)
            as Map<String, dynamic>)['history'] as List<dynamic>? ??
        <dynamic>[];
    return items.map((dynamic e) {
      final Map<String, dynamic> m = e as Map<String, dynamic>;
      return <String, String>{
        'role': m['role'] as String? ?? 'user',
        'content': m['content'] as String? ?? ''
      };
    }).toList();
  }

  Future<void> clearChatHistory({int? conversationId}) async {
    final http.Response r = await http
        .delete(
            _uri(
                '/api/chat/history${conversationId == null ? '' : '?conversation_id=$conversationId'}'),
            headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<ChatReply> sendChat(String message,
      {List<Map<String, String>>? history,
      List<String> attachmentIds = const <String>[],
      int? conversationId}) async {
    final http.Response r = await http
        .post(
          _uri('/api/chat'),
          headers: _headers,
          body: jsonEncode(<String, dynamic>{
            'message': message,
            if (history != null) 'history': history,
            if (attachmentIds.isNotEmpty) 'attachment_ids': attachmentIds,
            if (conversationId != null) 'conversation_id': conversationId,
          }),
        )
        .timeout(const Duration(seconds: 180));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ChatReply.fromJson(jsonDecode(r.body) as Map<String, dynamic>);
  }

  /// Streaming chat (SSE): [onPartial] is called with the answer text
  /// so far as tokens arrive, so first words show fast. Falls back to
  /// plain sendChat when the server is old (no /chat/stream).
  Future<ChatReply> sendChatStream(
    String message, {
    required void Function(String partial) onPartial,
    List<String> attachmentIds = const <String>[],
    int? conversationId,
  }) async {
    final http.Client client = http.Client();
    try {
      final http.Request request =
          http.Request('POST', _uri('/api/chat/stream'))
            ..headers.addAll(_headers)
            ..body = jsonEncode(<String, dynamic>{
              'message': message,
              if (attachmentIds.isNotEmpty) 'attachment_ids': attachmentIds,
              if (conversationId != null) 'conversation_id': conversationId,
            });
      final http.StreamedResponse streamed =
          await client.send(request).timeout(const Duration(seconds: 30));
      if (streamed.statusCode == 404 || streamed.statusCode == 405) {
        return await sendChat(message,
            attachmentIds: attachmentIds, conversationId: conversationId);
      }
      if (streamed.statusCode != 200) {
        final String body = await streamed.stream.bytesToString();
        throw Exception(
            friendlyHttpError(http.Response(body, streamed.statusCode)));
      }
      final StringBuffer partial = StringBuffer();
      ChatReply? done;
      await for (final String line in streamed.stream
          .transform(utf8.decoder)
          .transform(const LineSplitter())
          .timeout(const Duration(seconds: 180))) {
        if (!line.startsWith('data:')) continue;
        final String payload = line.substring(5).trim();
        if (payload.isEmpty || payload == '[DONE]') continue;
        Map<String, dynamic> event;
        try {
          event = jsonDecode(payload) as Map<String, dynamic>;
        } catch (_) {
          continue; // one bad line must not kill the whole reply
        }
        if (event['type'] == 'token') {
          partial.write(event['text'] as String? ?? '');
          onPartial(partial.toString());
        } else if (event['type'] == 'done') {
          done = ChatReply.fromJson(event);
        }
      }
      if (done != null) return done;
      if (partial.isNotEmpty) {
        return ChatReply(
            reply: partial.toString(),
            source: 'stream',
            model: '',
            intent: 'general_chat');
      }
      throw Exception('Empty reply from server.');
    } finally {
      client.close();
    }
  }

  static const String appVersion = '1.4.2';

  Future<Map<String, dynamic>> appVersionInfo() async {
    final http.Response r = await http
        .get(_uri('/api/app/version'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<List<Map<String, dynamic>>> listReminders() async {
    final http.Response r = await http
        .get(_uri('/api/reminders'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) return <Map<String, dynamic>>[];
    return ((jsonDecode(r.body) as Map<String, dynamic>)['reminders']
                as List<dynamic>? ??
            <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .toList();
  }

  Future<List<Map<String, dynamic>>> adminTraining(
      {String q = '', String kind = ''}) async {
    final http.Response r = await http
        .get(
            _uri(
                '/api/admin/training?q=${Uri.encodeQueryComponent(q)}&kind=$kind'),
            headers: _headers)
        .timeout(const Duration(seconds: 20));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final Map<String, dynamic> body =
        jsonDecode(r.body) as Map<String, dynamic>;
    return (body['items'] as List<dynamic>? ?? <dynamic>[])
        .map((dynamic e) => Map<String, dynamic>.from(e as Map))
        .toList();
  }

  Future<void> adminTrainingApprove(String table, int id) async {
    final http.Response r = await http
        .post(_uri('/api/admin/training/$table/$id/approve'), headers: _headers)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<void> adminTrainingDelete(String table, int id) async {
    final http.Response r = await http
        .delete(_uri('/api/admin/training/$table/$id'), headers: _headers)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<Map<String, dynamic>> usageReport() async {
    final http.Response r = await http
        .get(_uri('/api/usage'), headers: _headers)
        .timeout(const Duration(seconds: 15));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> offlinePack() async {
    final http.Response r = await http
        .get(_uri('/api/offline/pack?limit=2000'), headers: _authHeaders)
        .timeout(const Duration(seconds: 60));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<List<Map<String, dynamic>>> pendingUsers() async {
    final http.Response r = await http
        .get(_uri('/api/auth/pending'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) return <Map<String, dynamic>>[];
    return ((jsonDecode(r.body) as Map<String, dynamic>)['pending']
                as List<dynamic>? ??
            <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .toList();
  }

  Future<List<Map<String, dynamic>>> listUsers() async {
    final http.Response r = await http
        .get(_uri('/api/auth/users'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) return <Map<String, dynamic>>[];
    return ((jsonDecode(r.body) as Map<String, dynamic>)['users']
                as List<dynamic>? ??
            <dynamic>[])
        .whereType<Map<String, dynamic>>()
        .toList();
  }

  Future<void> approveUser(int id, {bool approve = true}) async {
    final http.Response r = await http
        .post(_uri('/api/auth/${approve ? 'approve' : 'reject'}/$id'),
            headers: _headers)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<void> setUserRole(int id, String role) async {
    final http.Response r = await http
        .post(_uri('/api/auth/users/$id/role'),
            headers: _headers, body: jsonEncode(<String, String>{'role': role}))
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<Map<String, dynamic>> askPhoto(String path, String question) async {
    final http.MultipartRequest req =
        http.MultipartRequest('POST', _uri('/api/vision/ask'))
          ..headers.addAll(_authHeaders)
          ..fields['question'] = question
          ..files.add(await http.MultipartFile.fromPath('image', path));
    final http.StreamedResponse streamed =
        await req.send().timeout(const Duration(seconds: 120));
    final String body = await streamed.stream.bytesToString();
    if (streamed.statusCode != 200) {
      throw Exception('Photo question failed (${streamed.statusCode}).');
    }
    return jsonDecode(body) as Map<String, dynamic>;
  }

  Future<List<Map<String, dynamic>>> listConversations() async {
    final http.Response r = await http
        .get(_uri('/api/conversations'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ((jsonDecode(r.body) as Map<String, dynamic>)['conversations']
                as List<dynamic>? ??
            <dynamic>[])
        .map((dynamic e) => e as Map<String, dynamic>)
        .toList();
  }

  Future<Map<String, dynamic>> createConversation(
      [String title = 'New chat']) async {
    final http.Response r = await http
        .post(_uri('/api/conversations'),
            headers: _headers,
            body: jsonEncode(<String, dynamic>{'title': title}))
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 201 && r.statusCode != 200) {
      throw Exception(friendlyHttpError(r));
    }
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<void> renameConversation(int id, String title) async {
    final http.Response r = await http
        .patch(_uri('/api/conversations/$id'),
            headers: _headers,
            body: jsonEncode(<String, dynamic>{'title': title}))
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<void> deleteConversation(int id) async {
    final http.Response r = await http
        .delete(_uri('/api/conversations/$id'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  // --- Attachments: attach any kind of file in chat ----------------------
  Future<Map<String, dynamic>> uploadAttachment(
      String filePath, String filename) async {
    final http.MultipartRequest request =
        http.MultipartRequest('POST', _uri('/api/attachments'));
    request.headers.addAll(_authHeaders);
    request.files.add(await http.MultipartFile.fromPath('file', filePath,
        filename: filename));
    final http.StreamedResponse streamed =
        await request.send().timeout(const Duration(minutes: 3));
    final http.Response r = await http.Response.fromStream(streamed);
    if (r.statusCode != 201 && r.statusCode != 200) {
      throw Exception(friendlyHttpError(r));
    }
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<List<Map<String, dynamic>>> listAttachments() async {
    final http.Response r = await http
        .get(_uri('/api/attachments'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ((jsonDecode(r.body) as Map<String, dynamic>)['attachments']
            as List<dynamic>)
        .map((dynamic e) => e as Map<String, dynamic>)
        .toList();
  }

  Future<void> deleteAttachment(String id) async {
    final http.Response r = await http
        .delete(_uri('/api/attachments/$id'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  // --- Memory (Phase 5) ----------------------------------------------------
  // Semantic search (?q=), category filter, edit (PUT) and category
  // counts. Scores come back on search results only.

  Future<List<MemoryItem>> listMemories(
      {String? category, String? query}) async {
    final Map<String, String> params = <String, String>{};
    if (category != null && category != 'all') params['category'] = category;
    if (query != null && query.trim().isNotEmpty) params['q'] = query.trim();
    final Uri uri = _uri('/api/memory')
        .replace(queryParameters: params.isEmpty ? null : params);
    final http.Response r = await http
        .get(uri, headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final List<dynamic> items = (jsonDecode(r.body)
        as Map<String, dynamic>)['memories'] as List<dynamic>;
    return items
        .map((dynamic e) => MemoryItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<List<Map<String, dynamic>>> getMemoryCategories() async {
    final http.Response r = await http
        .get(_uri('/api/memory/categories'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ((jsonDecode(r.body) as Map<String, dynamic>)['categories']
            as List<dynamic>)
        .map((dynamic e) => e as Map<String, dynamic>)
        .toList();
  }

  Future<void> addMemory(String content,
      {String category = 'personal', String? source}) async {
    final http.Response r = await http
        .post(
          _uri('/api/memory'),
          headers: _headers,
          body: jsonEncode(<String, dynamic>{
            'category': category,
            'content': content,
            if (source != null && source.isNotEmpty) 'source': source,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 201 && r.statusCode != 200) {
      throw Exception(friendlyHttpError(r));
    }
  }

  Future<void> updateMemory(int id,
      {String? content, String? category, String? source}) async {
    final http.Response r = await http
        .put(
          _uri('/api/memory/$id'),
          headers: _headers,
          body: jsonEncode(<String, dynamic>{
            if (content != null) 'content': content,
            if (category != null) 'category': category,
            if (source != null) 'source': source,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<void> deleteMemory(int id) async {
    final http.Response r = await http
        .delete(_uri('/api/memory/$id'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  // --- Video learning (Phase 6) ---------------------------------------------
  // Upload a video the user owns / is authorised to use. The backend
  // transcribes + summarises it locally and indexes it in memory.
  // Processing is synchronous-but-bounded on the backend, so an upload
  // of a long video can take a while — the timeout is generous on purpose.

  Future<List<VideoItem>> listVideos() async {
    final http.Response r = await http
        .get(_uri('/api/videos'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final List<dynamic> items =
        (jsonDecode(r.body) as Map<String, dynamic>)['videos'] as List<dynamic>;
    return items
        .map((dynamic e) => VideoItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<VideoItem> getVideo(int id) async {
    final http.Response r = await http
        .get(_uri('/api/videos/$id'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return VideoItem.fromJson(jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<VideoItem> uploadVideo(String filePath, {String? title}) async {
    final http.MultipartRequest request =
        http.MultipartRequest('POST', _uri('/api/videos/upload'));
    request.headers.addAll(_authHeaders);
    if (title != null && title.trim().isNotEmpty) {
      request.fields['title'] = title.trim();
    }
    request.files.add(await http.MultipartFile.fromPath('video', filePath));
    final http.StreamedResponse streamed =
        await request.send().timeout(const Duration(minutes: 5));
    final http.Response r = await http.Response.fromStream(streamed);
    if (r.statusCode != 201 && r.statusCode != 200) {
      throw Exception(friendlyHttpError(r));
    }
    return VideoItem.fromJson(jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<void> deleteVideo(int id) async {
    final http.Response r = await http
        .delete(_uri('/api/videos/$id'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<String> askVideo(int id, String question) async {
    final http.Response r = await http
        .post(
          _uri('/api/videos/$id/ask'),
          headers: _headers,
          body: jsonEncode(<String, String>{'question': question}),
        )
        .timeout(const Duration(seconds: 120));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return (jsonDecode(r.body) as Map<String, dynamic>)['reply'] as String? ??
        '';
  }

  // --- Personality (Phase 4) -------------------------------------------------
  // Style is learned from the user's own messages, stored on the backend
  // only. The AI never claims to be literally the user.

  Future<PersonalityProfile> getPersonalityProfile() async {
    final http.Response r = await http
        .get(_uri('/api/personality/profile'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return PersonalityProfile.fromJson(
        jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<PersonalityProfile> addPersonalitySample(String text) async {
    final http.Response r = await http
        .post(
          _uri('/api/personality/samples'),
          headers: _headers,
          body: jsonEncode(<String, String>{'text': text}),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 201 && r.statusCode != 200) {
      throw Exception(friendlyHttpError(r));
    }
    return PersonalityProfile.fromJson((jsonDecode(r.body)
        as Map<String, dynamic>)['profile'] as Map<String, dynamic>);
  }

  Future<void> resetPersonality() async {
    final http.Response r = await http
        .post(
          _uri('/api/personality/reset'),
          headers: _headers,
          body: jsonEncode(<String, bool>{'confirm': true}),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<String> styleTest(String prompt) async {
    final http.Response r = await http
        .get(
            _uri(
                '/api/personality/style-test?prompt=${Uri.encodeComponent(prompt)}'),
            headers: _authHeaders)
        .timeout(const Duration(seconds: 60));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return (jsonDecode(r.body) as Map<String, dynamic>)['reply'] as String? ??
        '';
  }

  // --- Communication integrations (Phase 7) -------------------------------
  // Official APIs only. Drafts only in this phase — the app never sends
  // a message from here; sending is double-gated on the backend and
  // belongs to the Phase 8 responder.

  Future<List<IntegrationStatus>> listIntegrations() async {
    final http.Response r = await http
        .get(_uri('/api/integrations'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final List<dynamic> items = (jsonDecode(r.body)
        as Map<String, dynamic>)['integrations'] as List<dynamic>;
    return items
        .map((dynamic e) =>
            IntegrationStatus.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<Map<String, dynamic>> testIntegration(String platform) async {
    final http.Response r = await http
        .post(_uri('/api/integrations/$platform/test'), headers: _authHeaders)
        .timeout(const Duration(seconds: 15));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> saveIntegration(
      String platform, Map<String, String> fields) async {
    final http.Response r = await http
        .post(_uri('/api/integrations/$platform'),
            headers: _headers,
            body: jsonEncode(<String, dynamic>{'fields': fields}))
        .timeout(const Duration(seconds: 15));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<void> deleteIntegration(String platform) async {
    final http.Response r = await http
        .delete(_uri('/api/integrations/$platform'), headers: _authHeaders)
        .timeout(const Duration(seconds: 15));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<Map<String, dynamic>> whatsappSendTest(
      String to, String message) async {
    final http.Response r = await http
        .post(_uri('/api/integrations/whatsapp/send-test'),
            headers: _headers,
            body: jsonEncode(<String, dynamic>{'to': to, 'message': message}))
        .timeout(const Duration(seconds: 30));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> getAiProviders() async {
    final http.Response r = await http
        .get(_uri('/api/ai-providers'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> saveAiProvider(
      String provider, String apiKey, String model) async {
    final http.Response r = await http
        .post(_uri('/api/ai-providers/$provider'),
            headers: _headers,
            body: jsonEncode(
                <String, dynamic>{'api_key': apiKey, 'model': model}))
        .timeout(const Duration(seconds: 15));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> testAiProvider(String provider) async {
    final http.Response r = await http
        .post(_uri('/api/ai-providers/$provider/test'), headers: _authHeaders)
        .timeout(const Duration(seconds: 20));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<void> deleteAiProvider(String provider) async {
    final http.Response r = await http
        .delete(_uri('/api/ai-providers/$provider'), headers: _authHeaders)
        .timeout(const Duration(seconds: 15));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<void> selectAiProvider(String provider) async {
    final http.Response r = await http
        .post(_uri('/api/ai-providers/select'),
            headers: _headers,
            body: jsonEncode(<String, dynamic>{'provider': provider}))
        .timeout(const Duration(seconds: 15));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
  }

  Future<IntegrationDraft> draftIntegrationReply(
      String platform, String incomingMessage,
      {String? sender}) async {
    final http.Response r = await http
        .post(
          _uri('/api/integrations/$platform/draft'),
          headers: _headers,
          body: jsonEncode(<String, dynamic>{
            'incoming_message': incomingMessage,
            if (sender != null && sender.isNotEmpty) 'sender': sender,
          }),
        )
        .timeout(const Duration(seconds: 60));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return IntegrationDraft.fromJson(
        jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<List<IntegrationAuditEntry>> listIntegrationAudit(
      {int limit = 50}) async {
    final http.Response r = await http
        .get(_uri('/api/integrations/audit?limit=$limit'),
            headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final List<dynamic> items =
        (jsonDecode(r.body) as Map<String, dynamic>)['audit'] as List<dynamic>;
    return items
        .map((dynamic e) =>
            IntegrationAuditEntry.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  // --- Personal AI responder (Phase 8) -------------------------------------
  // Four modes, template replies only, never confirms a meeting or a
  // payment, never discloses private info. Approve is the only way a
  // reply is sent, and the backend double-gates it (Phase 7).

  Future<ResponderSettings> getResponderSettings() async {
    final http.Response r = await http
        .get(_uri('/api/responder/settings'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ResponderSettings.fromJson(
        jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<ResponderSettings> updateResponderSettings(
      {String? mode,
      List<String>? allowedCategories,
      Map<String, String>? routineTemplates}) async {
    final http.Response r = await http
        .put(
          _uri('/api/responder/settings'),
          headers: _headers,
          body: jsonEncode(<String, dynamic>{
            if (mode != null) 'mode': mode,
            if (allowedCategories != null)
              'allowed_categories': allowedCategories,
            if (routineTemplates != null) 'routine_templates': routineTemplates,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ResponderSettings.fromJson(
        jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<List<ResponderInboxItem>> listResponderInbox({String? status}) async {
    final Uri uri = status == null
        ? _uri('/api/responder/inbox')
        : _uri('/api/responder/inbox?status=$status');
    final http.Response r = await http
        .get(uri, headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final List<dynamic> items =
        (jsonDecode(r.body) as Map<String, dynamic>)['inbox'] as List<dynamic>;
    return items
        .map((dynamic e) =>
            ResponderInboxItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<ResponderInboxItem> addResponderInbox(
      String platform, String sender, String message,
      {String senderCategory = 'unknown', String? priority}) async {
    final http.Response r = await http
        .post(
          _uri('/api/responder/inbox'),
          headers: _headers,
          body: jsonEncode(<String, dynamic>{
            'platform': platform,
            'sender': sender,
            'message': message,
            'sender_category': senderCategory,
            if (priority != null) 'priority': priority,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 201) throw Exception(friendlyHttpError(r));
    return ResponderInboxItem.fromJson(
        jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<ResponderInboxItem> decideResponderInbox(int id) async {
    final http.Response r = await http
        .post(_uri('/api/responder/inbox/$id/decide'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ResponderInboxItem.fromJson(
        jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<ResponderInboxItem> approveResponderInbox(int id) async {
    final http.Response r = await http
        .post(_uri('/api/responder/inbox/$id/approve'), headers: _authHeaders)
        .timeout(const Duration(seconds: 15));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ResponderInboxItem.fromJson(
        jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<ResponderInboxItem> rejectResponderInbox(int id) async {
    final http.Response r = await http
        .post(_uri('/api/responder/inbox/$id/reject'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ResponderInboxItem.fromJson(
        jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<List<ResponderHistoryEntry>> listResponderHistory(
      {int limit = 50}) async {
    final http.Response r = await http
        .get(_uri('/api/responder/history?limit=$limit'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final List<dynamic> items = (jsonDecode(r.body)
        as Map<String, dynamic>)['history'] as List<dynamic>;
    return items
        .map((dynamic e) =>
            ResponderHistoryEntry.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  // --- Advanced intelligence (Phase 9) -------------------------------------
  // Multi-step tasks: the backend plans a complex instruction, runs
  // the steps in order (video / memory / draft), and returns one
  // combined answer. Reminders are stored notes only — no daemon,
  // no push. Notifications are a ranked list, not push messages.

  Future<TaskRun> runTask(String instruction,
      {List<Map<String, String>>? history}) async {
    final http.Response r = await http
        .post(
          _uri('/api/tasks/run'),
          headers: _headers,
          body: jsonEncode(<String, dynamic>{
            'instruction': instruction,
            if (history != null) 'history': history,
          }),
        )
        .timeout(const Duration(seconds: 120));
    if (r.statusCode != 201) throw Exception(friendlyHttpError(r));
    return TaskRun.fromJson(jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<List<TaskRun>> listTaskHistory({int limit = 20}) async {
    final http.Response r = await http
        .get(_uri('/api/tasks/history?limit=$limit'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final List<dynamic> items =
        (jsonDecode(r.body) as Map<String, dynamic>)['tasks'] as List<dynamic>;
    return items
        .map((dynamic e) => TaskRun.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<Map<String, dynamic>> scheduleReminder(String text, String remindAt,
      {String? priority}) async {
    final http.Response r = await http
        .post(
          _uri('/api/tasks/schedule'),
          headers: _headers,
          body: jsonEncode(<String, dynamic>{
            'text': text,
            'remind_at': remindAt,
            if (priority != null) 'priority': priority,
          }),
        )
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 201) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<List<NotificationItem>> listNotifications({int limit = 20}) async {
    final http.Response r = await http
        .get(_uri('/api/notifications?limit=$limit'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    final List<dynamic> items = (jsonDecode(r.body)
        as Map<String, dynamic>)['notifications'] as List<dynamic>;
    return items
        .map(
            (dynamic e) => NotificationItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<Map<String, dynamic>> uploadDocument(String filePath,
      {String? title}) async {
    final http.MultipartRequest request =
        http.MultipartRequest('POST', _uri('/api/documents/upload'));
    request.headers.addAll(_authHeaders);
    if (title != null && title.trim().isNotEmpty) {
      request.fields['title'] = title.trim();
    }
    request.files.add(await http.MultipartFile.fromPath('document', filePath));
    final http.StreamedResponse streamed =
        await request.send().timeout(const Duration(minutes: 2));
    final http.Response r = await http.Response.fromStream(streamed);
    if (r.statusCode != 201) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<String> askDocument(int id, String question) async {
    final http.Response r = await http
        .post(
          _uri('/api/documents/$id/ask'),
          headers: _headers,
          body: jsonEncode(<String, String>{'question': question}),
        )
        .timeout(const Duration(seconds: 60));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return (jsonDecode(r.body) as Map<String, dynamic>)['reply'] as String? ??
        '';
  }

  // --- Security, backup & erase (Phase 10) --------------------------------
  // Local only. The backup is the user's own data as JSON — it never
  // contains tokens or secrets. Erase needs an explicit confirm and
  // deletes everything on the backend; there is no undo.

  Future<SecurityStatus> getSecurityStatus() async {
    final http.Response r = await http
        .get(_uri('/api/security/status'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return SecurityStatus.fromJson(jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<List<Map<String, dynamic>>> getSecurityAudit({int limit = 50}) async {
    final http.Response r = await http
        .get(_uri('/api/security/audit?limit=$limit'), headers: _authHeaders)
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return ((jsonDecode(r.body) as Map<String, dynamic>)['audit']
            as List<dynamic>)
        .map((dynamic e) => e as Map<String, dynamic>)
        .toList();
  }

  /// Downloads the backup JSON. The caller saves it to a file
  /// (Settings uses path_provider's documents directory).
  Future<Map<String, dynamic>> exportBackup() async {
    final http.Response r = await http
        .post(_uri('/api/backup/export'), headers: _authHeaders)
        .timeout(const Duration(seconds: 60));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> importBackup(Map<String, dynamic> backup,
      {bool confirm = false}) async {
    final http.Response r = await http
        .post(
          _uri('/api/backup/import'),
          headers: _headers,
          body: jsonEncode(
              <String, dynamic>{'backup': backup, 'confirm': confirm}),
        )
        .timeout(const Duration(seconds: 60));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> eraseAllData({bool confirm = false}) async {
    final http.Response r = await http
        .delete(
          _uri('/api/data/erase'),
          headers: _headers,
          body: jsonEncode(<String, bool>{'confirm': confirm}),
        )
        .timeout(const Duration(seconds: 30));
    if (r.statusCode != 200) throw Exception(friendlyHttpError(r));
    return jsonDecode(r.body) as Map<String, dynamic>;
  }
}

/// One multi-step task run (Phase 9): the plan the backend ran, each
/// step's status, and the combined final answer.
class TaskRun {
  const TaskRun(
      {required this.id,
      required this.instruction,
      required this.language,
      required this.plan,
      required this.finalAnswer,
      required this.status,
      this.imageBase64,
      this.imageKind});

  factory TaskRun.fromJson(Map<String, dynamic> json) {
    final List<dynamic> plan =
        json['plan'] as List<dynamic>? ?? const <dynamic>[];
    return TaskRun(
      id: (json['id'] as num?)?.toInt() ?? 0,
      instruction: json['instruction'] as String? ?? '',
      language: json['language'] as String? ?? 'english',
      plan: plan.map((dynamic e) => e as Map<String, dynamic>).toList(),
      finalAnswer: json['final_answer'] as String? ?? '',
      status: json['status'] as String? ?? 'done',
    );
  }

  final int id;
  final String instruction;
  final String language;
  final List<Map<String, dynamic>> plan;
  final String finalAnswer;
  final String status;
  final String? imageBase64;
  final String? imageKind;

  /// Short one-line summary of each step, e.g. "✓ video_search: done".
  List<String> get stepLines => plan.map((Map<String, dynamic> s) {
        final String mark = s['status'] == 'done' ? '✓' : '✗';
        return '$mark ${s['type']}: ${s['status']}';
      }).toList();
}

/// One ranked notification (Phase 9): a pending reminder, a responder
/// queue item, or a partial task run. Ranking only — no push.
class NotificationItem {
  const NotificationItem(
      {required this.id,
      required this.kind,
      required this.title,
      this.detail,
      required this.priority,
      required this.score});

  factory NotificationItem.fromJson(Map<String, dynamic> json) =>
      NotificationItem(
        id: json['id'] as String? ?? '',
        kind: json['kind'] as String? ?? '',
        title: json['title'] as String? ?? '',
        detail: json['detail'] as String?,
        priority: json['priority'] as String? ?? 'low',
        score: (json['score'] as num?)?.toInt() ?? 0,
      );

  final String id;
  final String kind;
  final String title;
  final String? detail;
  final String priority;
  final int score;
}

/// Security status (Phase 10): encryption state, backup availability,
/// rate-limit + cache config, token/audit counts. No secrets, no
/// token values — the backend never sends them.
class SecurityStatus {
  const SecurityStatus({
    required this.encryptionEnabled,
    required this.encryptionKeySource,
    required this.encryptionKeyFileExists,
    required this.backupAvailable,
    required this.dataCounts,
    required this.rateLimitMaxRequests,
    required this.rateLimitWindowSeconds,
    required this.tokensStored,
    required this.securityAuditEvents,
  });

  factory SecurityStatus.fromJson(Map<String, dynamic> json) => SecurityStatus(
        encryptionEnabled: json['encryption_enabled'] as bool? ?? false,
        encryptionKeySource: json['encryption_key_source'] as String? ?? 'file',
        encryptionKeyFileExists:
            json['encryption_key_file_exists'] as bool? ?? false,
        backupAvailable: json['backup_available'] as bool? ?? false,
        dataCounts: (json['data_counts'] as Map<String, dynamic>? ??
                const <String, dynamic>{})
            .map((String k, dynamic v) =>
                MapEntry<String, int>(k, (v as num?)?.toInt() ?? 0)),
        rateLimitMaxRequests:
            (json['rate_limit_max_requests'] as num?)?.toInt() ?? 0,
        rateLimitWindowSeconds:
            (json['rate_limit_window_seconds'] as num?)?.toInt() ?? 0,
        tokensStored: (json['tokens_stored'] as num?)?.toInt() ?? 0,
        securityAuditEvents:
            (json['security_audit_events'] as num?)?.toInt() ?? 0,
      );

  final bool encryptionEnabled;
  final String encryptionKeySource;
  final bool encryptionKeyFileExists;
  final bool backupAvailable;
  final Map<String, int> dataCounts;
  final int rateLimitMaxRequests;
  final int rateLimitWindowSeconds;
  final int tokensStored;
  final int securityAuditEvents;

  String get summary {
    final int total = dataCounts.values.fold<int>(0, (int a, int b) => a + b);
    return 'Encryption ${encryptionEnabled ? 'on' : 'off'} (key: $encryptionKeySource)'
        ' • $total items stored • $tokensStored tokens • $securityAuditEvents audit events';
  }
}
