import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:digital_you/services/call_state_machine.dart';
import 'package:digital_you/services/vault_service.dart';
import 'package:encrypt/encrypt.dart' as enc;
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  group('VaultService', () {
    setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

    test('setup persists; restart (new instance) unlocks; wrong password null',
        () async {
      final VaultService v = VaultService('Yasir');
      expect(await v.exists(), isFalse);
      await v.create('master123');
      expect(await v.exists(), isTrue);
      await v.save('master123', <Map<String, String>>[
        <String, String>{'site': 'Gmail', 'username': 'y', 'password': 'p1'},
      ]);
      // Simulated restart: brand-new service instance, same storage.
      final VaultService v2 = VaultService('yasir');
      final List<Map<String, String>>? entries = await v2.unlock('master123');
      expect(entries, hasLength(1));
      expect(entries!.first['password'], 'p1');
      expect(await v2.unlock('wrong-pass'), isNull);
      expect(await v2.unlock('master124'), isNull);
    });

    test('per-user isolation', () async {
      await VaultService('yasir').create('aaaaaa');
      expect(await VaultService('ahad').exists(), isFalse);
      expect(await VaultService('ahad').unlock('aaaaaa'), isEmpty);
    });

    test('save with wrong master throws instead of re-encrypting', () async {
      final VaultService v = VaultService('yasir');
      await v.create('right123');
      expect(
        () => v.save('wrong123', <Map<String, String>>[]),
        throwsStateError,
      );
      expect(await v.unlock('right123'), isEmpty);
    });

    test('change master: old stops working, new works, data kept', () async {
      final VaultService v = VaultService('yasir');
      await v.create('oldpass1');
      await v.save('oldpass1', <Map<String, String>>[
        <String, String>{'site': 'Bank', 'username': 'u', 'password': 'x'},
      ]);
      expect(await v.changeMaster('badpass', 'newpass1'), isFalse);
      expect(await v.changeMaster('oldpass1', 'newpass1'), isTrue);
      expect(await v.unlock('oldpass1'), isNull);
      expect((await v.unlock('newpass1'))!.first['site'], 'Bank');
    });

    test('tampered data is rejected (HMAC)', () async {
      final VaultService v = VaultService('yasir');
      await v.create('master123');
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      final Map<String, dynamic> box =
          jsonDecode(prefs.getString('vault_yasir')!) as Map<String, dynamic>;
      box['data'] = base64Encode(List<int>.filled(32, 7));
      await prefs.setString('vault_yasir', jsonEncode(box));
      expect(await v.unlock('master123'), isNull);
    });

    test('legacy v1 vault still unlocks and migrates on save', () async {
      // Build a v1 box exactly like the old code did.
      const String salt = '1730000000000000';
      List<int> bytes = utf8.encode('$salt:legacypass');
      for (int i = 0; i < 10000; i++) {
        bytes = sha256.convert(bytes).bytes;
      }
      final enc.IV iv = enc.IV.fromSecureRandom(16);
      final String data = enc.Encrypter(enc.AES(
              enc.Key.fromBase64(base64Encode(bytes)),
              mode: enc.AESMode.cbc))
          .encrypt(
              jsonEncode(<Map<String, String>>[
                <String, String>{
                  'site': 'Old',
                  'username': 'u',
                  'password': 'pw'
                }
              ]),
              iv: iv)
          .base64;
      SharedPreferences.setMockInitialValues(<String, Object>{
        'vault_yasir': jsonEncode(<String, String>{
          'salt': salt,
          'iv': iv.base64,
          'data': data,
        }),
      });
      final VaultService v = VaultService('yasir');
      expect((await v.unlock('legacypass'))!.first['site'], 'Old');
      expect(await v.unlock('wrong'), isNull);
      await v.save('legacypass', (await v.unlock('legacypass'))!);
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      final Map<String, dynamic> box =
          jsonDecode(prefs.getString('vault_yasir')!) as Map<String, dynamic>;
      expect(box['v'], 2);
      expect(box['mac'], isNotNull);
      expect((await v.unlock('legacypass'))!.first['password'], 'pw');
    });
  });

  group('SilenceDetector', () {
    test('speech then 1.2s silence = end of turn', () {
      final SilenceDetector d = SilenceDetector()..reset(0);
      for (int t = 0; t <= 1000; t += 100) {
        expect(d.feed(-20, t), SilenceEvent.none);
      }
      expect(d.heardSpeech, isTrue);
      expect(d.feed(-60, 2000), SilenceEvent.none);
      expect(d.feed(-60, 2200), SilenceEvent.endOfTurn);
    });

    test('no speech for 8s = noSpeech; short blip is not speech', () {
      final SilenceDetector d = SilenceDetector()..reset(0);
      expect(d.feed(-20, 100), SilenceEvent.none); // blip
      expect(d.feed(-60, 500), SilenceEvent.none);
      expect(d.heardSpeech, isFalse);
      expect(d.feed(-60, 8000), SilenceEvent.noSpeech);
    });

    test('max turn cap', () {
      final SilenceDetector d = SilenceDetector()..reset(0);
      expect(d.feed(-20, 30000), SilenceEvent.maxTurn);
    });
  });

  group('BargeInDetector', () {
    test('sustained loud input interrupts; echo-level does not', () {
      final BargeInDetector b = BargeInDetector();
      expect(b.feed(-30, 0), isFalse); // speaker echo level
      expect(b.feed(-30, 1000), isFalse);
      expect(b.feed(-15, 1100), isFalse);
      expect(b.feed(-15, 1400), isFalse);
      expect(b.feed(-15, 1500), isTrue);
    });
  });

  group('CallStateMachine', () {
    test('natural loop + interrupt + mute + end; illegal moves ignored', () {
      final CallStateMachine m = CallStateMachine();
      expect(m.go(CallState.speaking), isFalse); // idle -> speaking illegal
      expect(m.go(CallState.listening), isTrue);
      expect(m.go(CallState.thinking), isTrue);
      expect(m.go(CallState.speaking), isTrue);
      expect(m.go(CallState.listening), isTrue); // barge-in
      expect(m.go(CallState.muted), isTrue);
      expect(m.go(CallState.listening), isTrue); // unmute
      expect(m.go(CallState.ended), isTrue);
      expect(m.go(CallState.thinking), isFalse); // late event after end
      expect(m.inCall, isFalse);
    });
  });
}
