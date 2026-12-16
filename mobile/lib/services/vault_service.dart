import 'dart:convert';
import 'dart:isolate';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:encrypt/encrypt.dart' as enc;
import 'package:shared_preferences/shared_preferences.dart';

/// Password vault — LOCAL ONLY on this phone, never sent to the server.
///
/// Format v2: AES-256-CBC + HMAC-SHA256 (encrypt-then-MAC, so a wrong
/// password or tampered data is detected reliably, not by CBC padding
/// luck), random 16-byte salt (v1 used a predictable timestamp),
/// KDF iterations stored in the box. v1 boxes still unlock and are
/// migrated to v2 on the next save. Key is scoped per username; the
/// master password itself is never stored.
class VaultService {
  VaultService(this.username);
  final String username;

  static const int _iterations = 100000;
  static const int _legacyIterations = 10000;

  String get _key => 'vault_${username.toLowerCase()}';

  static List<int> _derive(
      String master, String salt, int iter, String purpose) {
    List<int> bytes = utf8.encode('$purpose:$salt:$master');
    for (int i = 0; i < iter; i++) {
      bytes = sha256.convert(bytes).bytes;
    }
    return bytes;
  }

  static enc.Key _encKey(String m, String s, int i) =>
      enc.Key.fromBase64(base64Encode(_derive(m, s, i, 'enc')));

  static String _mac(String m, String s, int i, String iv, String data) =>
      base64Encode(Hmac(sha256, _derive(m, s, i, 'mac'))
          .convert(utf8.encode('$s.$iv.$data'))
          .bytes);

  static bool _macOk(String master, Map<String, dynamic> box) {
    final String expected = _mac(
        master,
        box['salt'] as String,
        (box['iter'] as num?)?.toInt() ?? _iterations,
        box['iv'] as String,
        box['data'] as String);
    final String actual = box['mac'] as String? ?? '';
    if (expected.length != actual.length) return false;
    int diff = 0;
    for (int i = 0; i < expected.length; i++) {
      diff |= expected.codeUnitAt(i) ^ actual.codeUnitAt(i);
    }
    return diff == 0;
  }

  Future<bool> exists() async {
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    return prefs.getString(_key) != null;
  }

  /// First-time setup: persist an empty vault under [master] at once,
  /// so a typo'd first unlock can never silently become the master
  /// password protecting entries added later.
  Future<void> create(String master) async {
    if (await exists()) throw StateError('Vault already exists.');
    await _write(master, <Map<String, String>>[]);
  }

  /// Entries, or null = wrong master password / tampered data.
  /// [] when no vault exists yet (use [exists]/[create] for setup).
  Future<List<Map<String, String>>?> unlock(String master) async {
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    final String? raw = prefs.getString(_key);
    if (raw == null) return <Map<String, String>>[];
    // 100k-round KDF runs off the UI isolate: no frozen screen.
    final String? plain = await Isolate.run(() => _decodeBox(master, raw));
    if (plain == null) return null;
    try {
      final List<dynamic> list = jsonDecode(plain) as List<dynamic>;
      return list
          .map((dynamic e) => Map<String, String>.from(e as Map))
          .toList();
    } catch (_) {
      return null;
    }
  }

  static List<int> _legacyDerive(String master, String salt) {
    List<int> bytes = utf8.encode('$salt:$master');
    for (int i = 0; i < _legacyIterations; i++) {
      bytes = sha256.convert(bytes).bytes;
    }
    return bytes;
  }

  /// Save entries. If a vault exists, [master] must unlock it —
  /// otherwise throw instead of silently re-encrypting everything
  /// under a different (wrong) password.
  Future<void> save(String master, List<Map<String, String>> entries) async {
    if (await exists() && await unlock(master) == null) {
      throw StateError('Wrong master password — vault not saved.');
    }
    await _write(master, entries);
  }

  /// Verify old master, re-encrypt under new master + fresh salt.
  /// False when the old password is wrong.
  Future<bool> changeMaster(String oldMaster, String newMaster) async {
    final List<Map<String, String>>? entries = await unlock(oldMaster);
    if (entries == null) return false;
    await _write(newMaster, entries);
    return true;
  }

  static String? _decodeBox(String master, String raw) {
    try {
      final Map<String, dynamic> box = jsonDecode(raw) as Map<String, dynamic>;
      final bool v2 = (box['v'] as num?)?.toInt() == 2;
      if (v2 && !_macOk(master, box)) return null;
      final enc.Key key = v2
          ? _encKey(master, box['salt'] as String,
              (box['iter'] as num?)?.toInt() ?? _iterations)
          : enc.Key.fromBase64(
              base64Encode(_legacyDerive(master, box['salt'] as String)));
      return enc.Encrypter(enc.AES(key, mode: enc.AESMode.cbc)).decrypt64(
          box['data'] as String,
          iv: enc.IV.fromBase64(box['iv'] as String));
    } catch (_) {
      return null;
    }
  }

  static String _buildBox(String master, String entriesJson) {
    final Random rng = Random.secure();
    final String salt =
        base64Encode(List<int>.generate(16, (_) => rng.nextInt(256)));
    final enc.IV iv = enc.IV.fromSecureRandom(16);
    final String data = enc.Encrypter(
            enc.AES(_encKey(master, salt, _iterations), mode: enc.AESMode.cbc))
        .encrypt(entriesJson, iv: iv)
        .base64;
    return jsonEncode(<String, Object>{
      'v': 2,
      'salt': salt,
      'iter': _iterations,
      'iv': iv.base64,
      'data': data,
      'mac': _mac(master, salt, _iterations, iv.base64, data),
    });
  }

  Future<void> _write(String master, List<Map<String, String>> entries) async {
    final String entriesJson = jsonEncode(entries);
    final String box = await Isolate.run(() => _buildBox(master, entriesJson));
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    final bool ok = await prefs.setString(_key, box);
    if (!ok) throw StateError('Could not save the vault on this phone.');
  }
}
