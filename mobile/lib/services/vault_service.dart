import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:encrypt/encrypt.dart' as enc;
import 'package:shared_preferences/shared_preferences.dart';

/// Password vault — LOCAL ONLY on this phone.
/// AES-256-CBC with a key derived from the master password
/// (SHA-256 stretched 10,000 rounds with a per-user salt).
/// The master password and vault contents are NEVER sent to the
/// backend. Storage key is scoped per username, so users sharing
/// one phone cannot see each other's vault.
class VaultService {
  VaultService(this.username);

  final String username;

  String get _key => 'vault_${username.toLowerCase()}';

  enc.Key _derive(String master, String salt) {
    List<int> bytes = utf8.encode('$salt:$master');
    for (int i = 0; i < 10000; i++) {
      bytes = sha256.convert(bytes).bytes;
    }
    return enc.Key.fromBase64(base64Encode(bytes));
  }

  Future<bool> exists() async {
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    return prefs.getString(_key) != null;
  }

  /// Returns entries, or null when the master password is wrong.
  Future<List<Map<String, String>>?> unlock(String master) async {
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    final String? raw = prefs.getString(_key);
    if (raw == null) return <Map<String, String>>[];
    try {
      final Map<String, dynamic> box =
          jsonDecode(raw) as Map<String, dynamic>;
      final enc.Encrypter crypter = enc.Encrypter(
          enc.AES(_derive(master, box['salt'] as String),
              mode: enc.AESMode.cbc));
      final String plain = crypter.decrypt64(box['data'] as String,
          iv: enc.IV.fromBase64(box['iv'] as String));
      final List<dynamic> list = jsonDecode(plain) as List<dynamic>;
      return list
          .map((dynamic e) => Map<String, String>.from(e as Map))
          .toList();
    } catch (_) {
      return null; // wrong master password
    }
  }

  Future<void> save(String master, List<Map<String, String>> entries) async {
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    final String? raw = prefs.getString(_key);
    String salt = DateTime.now().microsecondsSinceEpoch.toString();
    if (raw != null) {
      try {
        salt = (jsonDecode(raw) as Map<String, dynamic>)['salt'] as String;
      } catch (_) {}
    }
    final enc.IV iv = enc.IV.fromSecureRandom(16);
    final enc.Encrypter crypter = enc.Encrypter(
        enc.AES(_derive(master, salt), mode: enc.AESMode.cbc));
    final String data =
        crypter.encrypt(jsonEncode(entries), iv: iv).base64;
    await prefs.setString(
        _key, jsonEncode(<String, String>{
      'salt': salt,
      'iv': iv.base64,
      'data': data,
    }));
  }
}
