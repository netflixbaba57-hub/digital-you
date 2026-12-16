import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

/// Offline mode: a corpus + dictionary pack cached on the phone.
/// When the server cannot be reached, common questions still answer
/// from this pack (keyword match), clearly labelled offline.
class OfflineService {
  static const String _key = 'offline_pack_json';
  static List<Map<String, dynamic>> _qa = <Map<String, dynamic>>[];
  static List<Map<String, dynamic>> _dict = <Map<String, dynamic>>[];
  static bool _loaded = false;
  static Future<void>? _loading;

  static Future<void> load() {
    if (_loaded) return Future<void>.value();
    return _loading ??= _loadNow();
  }

  static Future<void> _loadNow() async {
    _loaded = true;
    try {
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      final String? raw = prefs.getString(_key);
      if (raw == null || raw.isEmpty) return;
      final Map<String, dynamic> pack = jsonDecode(raw) as Map<String, dynamic>;
      _qa = ((pack['qa'] as List<dynamic>?) ?? <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .toList();
      _dict = ((pack['dictionary'] as List<dynamic>?) ?? <dynamic>[])
          .whereType<Map<String, dynamic>>()
          .toList();
    } catch (_) {}
  }

  static Future<int> savePack(Map<String, dynamic> pack) async {
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    final bool ok = await prefs.setString(_key, jsonEncode(pack));
    if (!ok) throw StateError('Could not save the offline pack on this phone.');
    _loaded = false;
    _loading = null;
    await load();
    return _qa.length;
  }

  static int get cachedCount => _qa.length;

  /// Best offline answer or null. Keyword overlap scoring.
  static Future<String?> answer(String question) async {
    await load();
    final String low = question.toLowerCase();
    final RegExpMatch? dictMatch =
        RegExp(r'meaning of\s+([a-z]+)').firstMatch(low) ??
            RegExp(r'([a-z]+)\s+ka matlab').firstMatch(low);
    if (dictMatch != null) {
      final String word = dictMatch.group(1)!;
      for (final Map<String, dynamic> d in _dict) {
        if (d['word'] == word) {
          return '## $word\n\n**Urdu meaning:** ${d['urdu']}\n\n'
              '_Offline answer (server not reachable)._';
        }
      }
    }
    final Set<String> words = low
        .split(RegExp(r'[^a-z0-9]+'))
        .where((String w) => w.length > 2)
        .toSet();
    if (words.isEmpty) return null;
    Map<String, dynamic>? best;
    double bestScore = 0;
    for (final Map<String, dynamic> row in _qa) {
      final String q = (row['q'] as String? ?? '').toLowerCase();
      final Set<String> qWords = q.split(RegExp(r'[^a-z0-9]+')).toSet();
      final int hits = words.where(qWords.contains).length;
      final double score = hits / words.length;
      if (score > bestScore) {
        bestScore = score;
        best = row;
      }
    }
    if (best == null || bestScore < 0.4) return null;
    return '${best['a']}\n\n_Offline answer from saved pack '
        '(server not reachable)._';
  }
}
