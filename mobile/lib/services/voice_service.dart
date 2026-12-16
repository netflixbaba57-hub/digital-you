import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:audioplayers/audioplayers.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:record/record.dart';

import 'package:shared_preferences/shared_preferences.dart';

import 'api_service.dart';
import 'server_manager.dart';

/// Voice control — Phase 3.
///
/// Flow: record on the phone (mic permission) → upload the audio to the
/// local backend `/api/voice/transcribe` (Whisper, on your own PC) → the
/// transcript comes back as text → send it to chat. Assistant replies can
/// be spoken back with `/api/voice/speak` (Piper, on your own PC).
///
/// Nothing here uses a cloud speech service. When the backend has no
/// Whisper/Piper installed it answers 503 with a clear message, and this
/// service surfaces that message as a [VoiceUnavailableException] instead
/// of pretending anything was heard or said.
///
/// Wake word: NOT in this phase. openWakeWord needs an on-device model and
/// is documented as optional in docs/PHASE-3.md — there is no always-on
/// listening here; recording starts only when the user taps the mic.
class VoiceUnavailableException implements Exception {
  const VoiceUnavailableException(this.message);
  final String message;

  @override
  String toString() => message;
}

class VoiceStatus {
  const VoiceStatus({
    required this.sttAvailable,
    required this.ttsAvailable,
    required this.wakeWordSupported,
    this.sttModel,
    this.ttsModel,
    this.ffmpegAvailable = false,
  });

  factory VoiceStatus.fromJson(Map<String, dynamic> json) => VoiceStatus(
        sttAvailable: json['stt_available'] as bool? ?? false,
        ttsAvailable: json['tts_available'] as bool? ?? false,
        wakeWordSupported: json['wake_word_supported'] as bool? ?? false,
        sttModel: json['stt_model'] as String?,
        ttsModel: json['tts_model'] as String?,
        ffmpegAvailable: json['ffmpeg_available'] as bool? ?? false,
      );

  final bool sttAvailable;
  final bool ttsAvailable;
  final bool wakeWordSupported;
  final String? sttModel;
  final String? ttsModel;
  final bool ffmpegAvailable;

  String get label {
    if (!sttAvailable && !ttsAvailable) return 'Voice not installed on backend';
    if (!sttAvailable) return 'Voice: TTS only (Whisper not installed)';
    if (!ttsAvailable) {
      return 'Voice: speech-to-text only (Piper voice not installed)';
    }
    return 'Voice ready (Whisper + Piper)';
  }
}

class VoiceService {
  VoiceService({String? baseUrl}) : baseUrl = _resolve(baseUrl);

  static String _resolve(String? given) {
    final String clean = ServerManager.normalizeUrl(given ?? '');
    if (clean.isNotEmpty) return clean;
    return ServerManager.selectedUrl ?? ApiService.defaultBaseUrl;
  }

  final String baseUrl;
  final AudioRecorder _recorder = AudioRecorder();
  final AudioPlayer _player = AudioPlayer();

  bool _recording = false;
  bool _speaking = false;
  Completer<void>? _playDone;
  String? lastStartError;

  bool get isRecording => _recording;
  bool get isSpeaking => _speaking;

  /// Live mic level (dBFS) while recording — drives silence
  /// detection, barge-in and the call waveform.
  Stream<double> get amplitudeDb => _recorder
      .onAmplitudeChanged(const Duration(milliseconds: 120))
      .map((Amplitude a) => a.current);

  bool _speakerphone = true;
  bool get speakerphone => _speakerphone;

  /// Speakerphone on/off for call playback (Android audio context;
  /// harmless no-op elsewhere). Default ON like a normal call.
  Future<void> setSpeakerphone(bool on) async {
    _speakerphone = on;
    try {
      await _player.setAudioContext(AudioContext(
        android: AudioContextAndroid(
          isSpeakerphoneOn: on,
          audioMode: AndroidAudioMode.inCommunication,
          contentType: AndroidContentType.speech,
          usageType: AndroidUsageType.voiceCommunication,
        ),
        iOS: AudioContextIOS(
          category: AVAudioSessionCategory.playAndRecord,
          options: on
              ? <AVAudioSessionOptions>{AVAudioSessionOptions.defaultToSpeaker}
              : <AVAudioSessionOptions>{},
        ),
      ));
    } catch (_) {
      // Platform without audio-context support: keep default routing.
    }
  }

  /// Discard the current recording without sending anything.
  Future<void> cancelRecording() async {
    if (!_recording) return;
    _recording = false;
    try {
      final String? path = await _recorder.stop();
      if (path != null) await File(path).delete();
    } catch (_) {}
  }

  Uri _uri(String path) => Uri.parse('$baseUrl$path');

  Future<VoiceStatus> getStatus() async {
    final http.Response r =
        await http.get(_uri('/api/voice/status'), headers: <String, String>{
      if (ApiService.authToken != null)
        'Authorization': 'Bearer ${ApiService.authToken}'
    }).timeout(const Duration(seconds: 5));
    if (r.statusCode != 200) throw Exception(ApiService.friendlyHttpError(r));
    return VoiceStatus.fromJson(jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<bool> requestMicrophonePermission() async {
    try {
      final PermissionStatus status = await Permission.microphone.request();
      return status.isGranted;
    } catch (_) {
      return false;
    }
  }

  /// Start recording. Returns false when the mic permission is denied.
  Future<bool> startRecording() async {
    if (_recording) return true;
    lastStartError = null;
    try {
      if (!await requestMicrophonePermission()) {
        lastStartError =
            'Microphone permission denied — allow it in Android Settings.';
        return false;
      }
      if (!await _recorder.hasPermission()) {
        lastStartError =
            'Microphone permission denied — allow it in Android Settings.';
        return false;
      }
      final Directory dir = await getTemporaryDirectory();
      final String path =
          '${dir.path}/digital-you-voice-${DateTime.now().microsecondsSinceEpoch}.m4a';
      await _recorder.start(
        const RecordConfig(
            encoder: AudioEncoder.aacLc,
            bitRate: 32000,
            sampleRate: 16000,
            numChannels: 1),
        path: path,
      );
      _recording = true;
      return true;
    } catch (e) {
      // Recorder busy / no mic / plugin error: report, never crash a tap.
      _recording = false;
      lastStartError = 'Microphone could not start: $e';
      return false;
    }
  }

  /// Stop recording and transcribe. Returns the transcript, or throws
  /// [VoiceUnavailableException] when the backend has no Whisper installed.
  /// [cancelled] is true when the user tapped the mic again to cancel —
  /// the recording is discarded and nothing is sent.
  Future<String?> stopRecordingAndTranscribe({bool cancelled = false}) async {
    if (!_recording) return null;
    _recording = false;
    final String? path = await _recorder.stop();
    if (cancelled || path == null) return null;
    final File file = File(path);
    if (!await file.exists() || await file.length() == 0) return null;
    try {
      final http.MultipartRequest req =
          http.MultipartRequest('POST', _uri('/api/voice/transcribe'))
            ..files.add(await http.MultipartFile.fromPath('audio', path));
      if (ApiService.authToken != null) {
        req.headers['Authorization'] = 'Bearer ${ApiService.authToken}';
      }
      final http.StreamedResponse streamed =
          await req.send().timeout(const Duration(seconds: 120));
      final http.Response r = await http.Response.fromStream(streamed);
      if (r.statusCode == 503) {
        final String detail = _detailFromBody(r.body);
        throw VoiceUnavailableException(detail);
      }
      if (r.statusCode != 200) throw Exception(ApiService.friendlyHttpError(r));
      final Map<String, dynamic> body =
          jsonDecode(r.body) as Map<String, dynamic>;
      final String text = (body['text'] as String? ?? '').trim();
      return text.isEmpty ? null : text;
    } finally {
      try {
        await file.delete();
      } catch (_) {
        // Temp file cleanup is best-effort.
      }
    }
  }

  /// Speak [text] out loud via the backend Piper TTS. Throws
  /// [VoiceUnavailableException] when Piper / the voice model is missing.
  /// Call [stopSpeaking] to interrupt playback.
  Future<void> speak(String text) async {
    if (_speaking) await stopSpeaking();
    final http.Response r = await http
        .post(
          _uri('/api/voice/speak'),
          headers: <String, String>{
            'Content-Type': 'application/json',
            if (ApiService.authToken != null)
              'Authorization': 'Bearer ${ApiService.authToken}'
          },
          body: jsonEncode(<String, String>{
            'text': text,
            'lang': (await SharedPreferences.getInstance())
                    .getString('voice_language') ??
                'auto',
          }),
        )
        .timeout(const Duration(seconds: 60));
    if (r.statusCode == 503) {
      throw VoiceUnavailableException(_detailFromBody(r.body));
    }
    if (r.statusCode != 200) throw Exception(ApiService.friendlyHttpError(r));
    final Directory dir = await getTemporaryDirectory();
    final File file = File('${dir.path}/digital-you-reply.wav');
    await file.writeAsBytes(r.bodyBytes);
    await _playFile(file.path);
  }

  /// Play and complete on natural finish OR stopSpeaking() — the
  /// player does not emit onPlayerComplete when stopped, so without
  /// this race an interrupt would hang the call loop for minutes.
  Future<void> _playFile(String path) async {
    _speaking = true;
    final Completer<void> done = Completer<void>();
    _playDone = done;
    final StreamSubscription<void> sub = _player.onPlayerComplete.listen((_) {
      if (!done.isCompleted) done.complete();
    });
    try {
      await _player.play(DeviceFileSource(path));
      await done.future.timeout(const Duration(minutes: 3), onTimeout: () {});
    } finally {
      await sub.cancel();
      if (identical(_playDone, done)) _playDone = null;
      _speaking = false;
    }
  }

  /// Stop recording and do the whole voice chat in ONE round trip:
  /// audio -> transcript + answer + spoken reply audio.
  /// Returns null when cancelled. Throws VoiceUnavailableException.
  Future<Map<String, dynamic>?> stopRecordingAndVoiceChat(
      {bool cancelled = false, bool speak = true, int? conversationId}) async {
    if (!_recording) return null;
    _recording = false;
    final String? path = await _recorder.stop();
    if (cancelled || path == null) return null;
    final File file = File(path);
    if (!await file.exists() || await file.length() == 0) return null;
    try {
      final String lang =
          (await SharedPreferences.getInstance()).getString('voice_language') ??
              'auto';
      final http.MultipartRequest req = http.MultipartRequest(
          'POST',
          _uri(
              '/api/voice/chat?speak=$speak&lang=$lang${conversationId == null ? '' : '&conversation_id=$conversationId'}'))
        ..files.add(await http.MultipartFile.fromPath('audio', path));
      if (ApiService.authToken != null) {
        req.headers['Authorization'] = 'Bearer ${ApiService.authToken}';
      }
      final http.StreamedResponse streamed =
          await req.send().timeout(const Duration(seconds: 180));
      final http.Response r = await http.Response.fromStream(streamed);
      if (r.statusCode == 503) {
        throw VoiceUnavailableException(_detailFromBody(r.body));
      }
      if (r.statusCode == 404) {
        // Old backend without /voice/chat: fall back to transcribe+chat.
        throw const VoiceUnavailableException('old-backend');
      }
      if (r.statusCode != 200) throw Exception(ApiService.friendlyHttpError(r));
      return jsonDecode(r.body) as Map<String, dynamic>;
    } finally {
      try {
        await file.delete();
      } catch (_) {}
    }
  }

  /// Play WAV bytes (base64 from /voice/chat) and complete only when
  /// playback really finishes (or is stopped/interrupted) — callers
  /// must not guess the duration. Natural pace: rate 1.0.
  Future<void> playWavBase64(String b64) async {
    if (_speaking) await stopSpeaking();
    final Directory dir = await getTemporaryDirectory();
    final File file = File('${dir.path}/digital-you-reply.wav');
    await file.writeAsBytes(base64Decode(b64));
    try {
      await _player.setPlaybackRate(1.0);
    } catch (_) {}
    await _playFile(file.path);
  }

  /// Foreground wake word: record ~3 seconds, ask the backend if
  /// "Hey Digital You" was said. True always-on listening needs a
  /// custom openWakeWord model (not bundled) — this is honest
  /// push-to-listen keyword spotting while the app is open.
  Future<bool> listenForWakeWord() async {
    if (!await startRecording()) return false;
    await Future<void>.delayed(const Duration(seconds: 3));
    _recording = false;
    final String? path = await _recorder.stop();
    if (path == null) return false;
    try {
      final http.MultipartRequest req =
          http.MultipartRequest('POST', _uri('/api/voice/wake-check'))
            ..files.add(await http.MultipartFile.fromPath('audio', path));
      if (ApiService.authToken != null) {
        req.headers['Authorization'] = 'Bearer ${ApiService.authToken}';
      }
      final http.StreamedResponse streamed =
          await req.send().timeout(const Duration(seconds: 60));
      final http.Response r = await http.Response.fromStream(streamed);
      if (r.statusCode != 200) return false;
      final Map<String, dynamic> body =
          jsonDecode(r.body) as Map<String, dynamic>;
      return body['detected'] as bool? ?? false;
    } catch (_) {
      return false;
    } finally {
      try {
        await File(path).delete();
      } catch (_) {}
    }
  }

  Future<void> stopSpeaking() async {
    _speaking = false;
    final Completer<void>? done = _playDone;
    if (done != null && !done.isCompleted) done.complete();
    try {
      await _player.stop();
    } catch (_) {}
  }

  Future<void> dispose() async {
    await _player.dispose();
    _recorder.dispose();
  }

  static String _detailFromBody(String body) {
    try {
      final dynamic decoded = jsonDecode(body);
      if (decoded is Map<String, dynamic> && decoded['detail'] is String) {
        return decoded['detail'] as String;
      }
    } catch (_) {
      // Fall through to the raw body.
    }
    return body.isEmpty ? 'Voice service unavailable' : body;
  }
}
