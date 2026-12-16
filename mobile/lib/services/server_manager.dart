import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

/// One saved Digital You backend server (name + URL).
class ServerProfile {
  const ServerProfile(
      {required this.id, required this.name, required this.url});

  factory ServerProfile.fromJson(Map<String, dynamic> json) => ServerProfile(
        id: json['id'] as String? ?? '',
        name: json['name'] as String? ?? 'Server',
        url: ServerManager.normalizeUrl(json['url'] as String? ?? ''),
      );

  final String id;
  final String name;
  final String url;

  Map<String, dynamic> toJson() =>
      <String, dynamic>{'id': id, 'name': name, 'url': url};

  ServerProfile copyWith({String? name, String? url}) =>
      ServerProfile(id: id, name: name ?? this.name, url: url ?? this.url);
}

/// Multiple saved servers: add / edit / delete / select any of them.
/// The selected server is what ApiService and VoiceService talk to.
/// Presets are always available on a fresh install so the login page
/// can connect to the live IP or the LAN address immediately.
class ServerManager {
  static const String serversKey = 'servers_json';
  static const String selectedKey = 'selected_server_id';
  static const String legacyUrlKey = 'backend_url';

  static const ServerProfile livePreset = ServerProfile(
    id: 'preset-live',
    name: 'Live IP (internet)',
    url: 'http://103.177.241.50:1123',
  );
  static const ServerProfile lanPreset = ServerProfile(
    id: 'preset-lan',
    name: 'LAN (home/office Wi-Fi)',
    url: 'http://192.168.9.198:1123',
  );
  static const List<ServerProfile> presets = <ServerProfile>[
    livePreset,
    lanPreset
  ];

  static List<ServerProfile> servers = <ServerProfile>[...presets];
  static ServerProfile selected = livePreset;
  static bool _loaded = false;

  static String? get selectedUrl => _loaded ? selected.url : null;

  /// "103.177.241.50:1123", "192.168.9.198:1123/" and full URLs all
  /// become a clean "http://host:port" (no trailing slash). Returns
  /// '' for input that cannot be a server address — never throws.
  static String normalizeUrl(String raw) {
    String s = raw.trim().replaceAll(' ', '');
    if (s.isEmpty) return '';
    if (!s.contains('://')) s = 'http://$s';
    final Uri? uri = Uri.tryParse(s);
    if (uri == null || uri.host.isEmpty) return '';
    final String scheme = uri.scheme.isEmpty ? 'http' : uri.scheme;
    if (scheme != 'http' && scheme != 'https') return '';
    final String port = uri.hasPort ? ':${uri.port}' : '';
    final String host = uri.host.contains(':') ? '[${uri.host}]' : uri.host;
    String path = uri.path;
    while (path.endsWith('/')) {
      path = path.substring(0, path.length - 1);
    }
    return '$scheme://$host$port$path';
  }

  static bool isValidUrl(String raw) => normalizeUrl(raw).isNotEmpty;

  /// True for plain http:// on a public address (not LAN/localhost):
  /// password/tokens travel unencrypted until HTTPS is enabled.
  static bool isCleartextPublic(String raw) {
    final String url = normalizeUrl(raw);
    final Uri? uri = Uri.tryParse(url);
    if (uri == null || uri.scheme != 'http') return false;
    final String host = uri.host;
    final List<int> octets =
        host.split('.').map((String o) => int.tryParse(o) ?? -1).toList();
    final bool private172 = octets.length == 4 &&
        octets[0] == 172 &&
        octets[1] >= 16 &&
        octets[1] <= 31;
    if (host == 'localhost' ||
        host.startsWith('192.168.') ||
        host.startsWith('10.') ||
        host.startsWith('127.') ||
        private172) {
      return false;
    }
    return true;
  }

  static Future<void> load() async {
    try {
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      final String? raw = prefs.getString(serversKey);
      List<ServerProfile> list = <ServerProfile>[];
      if (raw != null && raw.isNotEmpty) {
        final dynamic decoded = jsonDecode(raw);
        if (decoded is List) {
          list = decoded
              .whereType<Map<String, dynamic>>()
              .map(ServerProfile.fromJson)
              .where((ServerProfile s) => s.id.isNotEmpty && s.url.isNotEmpty)
              .toList();
        }
      }
      if (list.isEmpty) {
        list = <ServerProfile>[...presets];
        // Migrate the old single Backend URL setting, if it was custom.
        final String legacy = normalizeUrl(prefs.getString(legacyUrlKey) ?? '');
        if (legacy.isNotEmpty &&
            !list.any((ServerProfile s) => s.url == legacy)) {
          list.add(ServerProfile(
              id: 'saved-legacy', name: 'Saved server', url: legacy));
        }
      }
      servers = list;
      final String? selectedId = prefs.getString(selectedKey);
      selected = servers.firstWhere(
        (ServerProfile s) => s.id == selectedId,
        orElse: () => servers.first,
      );
      _loaded = true;
      await _save(prefs);
    } catch (_) {
      servers = <ServerProfile>[...presets];
      selected = livePreset;
      _loaded = true;
    }
  }

  static Future<void> _save([SharedPreferences? existing]) async {
    try {
      final SharedPreferences prefs =
          existing ?? await SharedPreferences.getInstance();
      await prefs.setString(
        serversKey,
        jsonEncode(servers.map((ServerProfile s) => s.toJson()).toList()),
      );
      await prefs.setString(selectedKey, selected.id);
      // Keep the legacy key in sync for any old code path.
      await prefs.setString(legacyUrlKey, selected.url);
    } catch (_) {}
  }

  static Future<void> select(ServerProfile profile) async {
    selected = profile;
    _loaded = true;
    await _save();
  }

  /// Adds a server (or returns the existing one with the same URL)
  /// and selects it.
  static Future<ServerProfile> add(String name, String url) async {
    final String clean = normalizeUrl(url);
    for (final ServerProfile s in servers) {
      if (s.url == clean) {
        await select(s);
        return s;
      }
    }
    final ServerProfile profile = ServerProfile(
      id: 'server-${DateTime.now().millisecondsSinceEpoch}',
      name: name.trim().isEmpty ? clean : name.trim(),
      url: clean,
    );
    servers = <ServerProfile>[...servers, profile];
    await select(profile);
    return profile;
  }

  static Future<void> update(
      ServerProfile profile, String name, String url) async {
    final ServerProfile updated = profile.copyWith(
      name: name.trim().isEmpty ? profile.name : name.trim(),
      url: normalizeUrl(url),
    );
    servers = servers
        .map((ServerProfile s) => s.id == profile.id ? updated : s)
        .toList();
    if (selected.id == profile.id) selected = updated;
    await _save();
  }

  /// Deletes a server. The last remaining server is never deleted,
  /// so the login page always has something to connect to.
  static Future<bool> delete(ServerProfile profile) async {
    if (servers.length <= 1) return false;
    servers = servers.where((ServerProfile s) => s.id != profile.id).toList();
    if (selected.id == profile.id) selected = servers.first;
    await _save();
    return true;
  }
}
