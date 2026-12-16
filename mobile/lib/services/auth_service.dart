import 'package:flutter/services.dart';
import 'package:local_auth/local_auth.dart';

/// Biometric / device-credential unlock (Phase 10).
///
/// Everything here fails *soft*: a phone with no biometrics enrolled,
/// no lock screen, or no biometric hardware simply reports
/// `available: false` with a reason — the app never crashes and never
/// locks the user out. When the user turns the lock on in Settings,
/// the app shows a lock screen on start (see main.dart); turning it
/// off again needs one successful unlock first.
///
/// NOT tested on a real device here (no Flutter / phone on this VM) —
/// see docs/PHASE-10.md.
class AuthService {
  static final LocalAuthentication _auth = LocalAuthentication();

  /// Can this device authenticate at all (biometrics or device PIN /
  /// pattern / password)? Never throws.
  static Future<({bool available, String reason})> canAuthenticate() async {
    try {
      final bool canCheck = await _auth.canCheckBiometrics;
      final bool deviceSupported = await _auth.isDeviceSupported();
      if (!canCheck && !deviceSupported) {
        return (
          available: false,
          reason: 'This device has no biometric or device lock set up.'
        );
      }
      final List<BiometricType> types = await _auth.getAvailableBiometrics();
      if (types.isEmpty && !deviceSupported) {
        return (
          available: false,
          reason: 'No biometrics enrolled on this device.'
        );
      }
      final String label = types.isEmpty
          ? 'device PIN / pattern / password'
          : types.map((BiometricType t) => t.name).join(', ');
      return (available: true, reason: 'Available: $label.');
    } on PlatformException catch (e) {
      return (
        available: false,
        reason: 'Biometrics unavailable: ${e.message ?? e.code}'
      );
    } catch (_) {
      return (
        available: false,
        reason: 'Biometrics unavailable on this device.'
      );
    }
  }

  /// Ask the user to authenticate. Returns true only on success.
  /// `biometricOnly: false` lets the device fall back to PIN / pattern /
  /// password when biometrics fail — so a fingerprint reader that
  /// misreads never locks the user out of their own app.
  static Future<bool> authenticate(
      {String reason = 'Unlock Digital You'}) async {
    try {
      return await _auth.authenticate(
        localizedReason: reason,
        options:
            const AuthenticationOptions(biometricOnly: false, stickyAuth: true),
      );
    } on PlatformException {
      return false;
    } catch (_) {
      return false;
    }
  }
}
