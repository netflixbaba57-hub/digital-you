/// Pure-Dart call turn-taking logic (no plugins), so it can be unit
/// tested with fake timestamps and levels.
///
/// Natural conversation loop:
///   idle -> listening -(silence after speech)-> thinking -> speaking
///        -> listening -> ... -> ended
/// While speaking, sustained loud input = barge-in (interrupt).
/// Mute pauses listening without ending the call.
enum CallState { idle, listening, thinking, speaking, muted, ended, error }

enum SilenceEvent { none, endOfTurn, noSpeech, maxTurn }

/// Detects end-of-turn from microphone levels (dBFS, e.g. -60 quiet,
/// -20 loud speech). Feed every amplitude sample with its timestamp.
class SilenceDetector {
  SilenceDetector({
    this.speechThresholdDb = -35,
    this.silenceMs = 1200,
    this.minSpeechMs = 350,
    this.noSpeechMs = 8000,
    this.maxTurnMs = 30000,
  });

  final double speechThresholdDb;
  final int silenceMs;
  final int minSpeechMs;
  final int noSpeechMs;
  final int maxTurnMs;

  int? _startedAt;
  int? _speechStartedAt;
  int? _lastLoudAt;
  bool _heardSpeech = false;

  bool get heardSpeech => _heardSpeech;

  void reset(int nowMs) {
    _startedAt = nowMs;
    _speechStartedAt = null;
    _lastLoudAt = null;
    _heardSpeech = false;
  }

  SilenceEvent feed(double db, int nowMs) {
    _startedAt ??= nowMs;
    if (nowMs - _startedAt! >= maxTurnMs) return SilenceEvent.maxTurn;
    if (db >= speechThresholdDb) {
      _speechStartedAt ??= nowMs;
      _lastLoudAt = nowMs;
      if (nowMs - _speechStartedAt! >= minSpeechMs) _heardSpeech = true;
      return SilenceEvent.none;
    }
    // Quiet sample.
    if (!_heardSpeech) {
      // Short blip then quiet: not real speech yet.
      if (_lastLoudAt != null && nowMs - _lastLoudAt! > silenceMs) {
        _speechStartedAt = null;
        _lastLoudAt = null;
      }
      if (nowMs - _startedAt! >= noSpeechMs) return SilenceEvent.noSpeech;
      return SilenceEvent.none;
    }
    if (_lastLoudAt != null && nowMs - _lastLoudAt! >= silenceMs) {
      return SilenceEvent.endOfTurn;
    }
    return SilenceEvent.none;
  }
}

/// Barge-in: while Digital You is speaking, sustained loud input means
/// the user is talking over it — stop speaking and listen. Threshold
/// is higher than normal speech detection because the phone speaker
/// itself feeds the mic (echo); a tap on the avatar also interrupts.
class BargeInDetector {
  BargeInDetector({this.thresholdDb = -22, this.sustainMs = 350});

  final double thresholdDb;
  final int sustainMs;
  int? _loudSince;

  void reset() => _loudSince = null;

  /// True once loud input has been sustained long enough.
  bool feed(double db, int nowMs) {
    if (db < thresholdDb) {
      _loudSince = null;
      return false;
    }
    _loudSince ??= nowMs;
    return nowMs - _loudSince! >= sustainMs;
  }
}

/// Valid state transitions for one call. Illegal moves are ignored
/// (return false) instead of corrupting the loop — e.g. a late
/// "speaking finished" arriving after the user already ended the call.
class CallStateMachine {
  CallState _state = CallState.idle;
  CallState get state => _state;
  bool get inCall =>
      _state != CallState.idle &&
      _state != CallState.ended &&
      _state != CallState.error;

  static const Map<CallState, Set<CallState>> _allowed =
      <CallState, Set<CallState>>{
    CallState.idle: <CallState>{CallState.listening, CallState.error},
    CallState.listening: <CallState>{
      CallState.thinking,
      CallState.muted,
      CallState.ended,
      CallState.error,
      CallState.listening,
    },
    CallState.thinking: <CallState>{
      CallState.speaking,
      CallState.listening,
      CallState.ended,
      CallState.error,
      CallState.muted,
    },
    CallState.speaking: <CallState>{
      CallState.listening, // finished or barge-in interrupt
      CallState.muted, CallState.ended, CallState.error,
    },
    CallState.muted: <CallState>{
      CallState.listening,
      CallState.ended,
      CallState.error,
      CallState.thinking,
      CallState.speaking,
    },
    CallState.error: <CallState>{
      CallState.listening,
      CallState.ended,
      CallState.idle,
    },
    CallState.ended: <CallState>{CallState.idle, CallState.listening},
  };

  bool go(CallState next) {
    if (next == _state) return true;
    if (!(_allowed[_state]?.contains(next) ?? false)) return false;
    _state = next;
    return true;
  }
}
