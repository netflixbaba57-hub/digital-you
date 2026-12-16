import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';
import '../widgets/skeleton.dart';
import '../services/server_manager.dart';

/// Tools — one place to check the whole system: selected server
/// health, brain (Ollama), voice, image/flowchart, memory/corpus
/// count, and a connection test of every saved server.
class ToolsScreen extends StatefulWidget {
  const ToolsScreen({super.key});

  @override
  State<ToolsScreen> createState() => _ToolsScreenState();
}

class _ToolsScreenState extends State<ToolsScreen> {
  bool _loading = true;
  final List<({String title, String value, bool ok})> _rows =
      <({String title, String value, bool ok})>[];
  final Map<String, String> _serverNotes = <String, String>{};

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _refresh() async {
    setState(() => _loading = true);
    await ServerManager.load();
    final ApiService api = ApiService();
    final Map<String, dynamic>? health = await api.getJsonOrNull('/health');
    final Map<String, dynamic>? status = await api.getJsonOrNull('/api/status');
    final Map<String, dynamic>? voice = await api.getJsonOrNull('/api/voice/status');
    final Map<String, dynamic>? images = await api.getJsonOrNull('/api/images/status');
    List<Map<String, dynamic>> categories = <Map<String, dynamic>>[];
    try {
      categories = await api.getMemoryCategories();
    } catch (_) {}
    final int memoryTotal = categories.fold<int>(
        0, (int sum, Map<String, dynamic> c) => sum + ((c['count'] as num?)?.toInt() ?? 0));
    final String corpus = categories
        .where((Map<String, dynamic> c) => c['category'] == 'educational')
        .map((Map<String, dynamic> c) => '${c['count']}')
        .join();

    final List<({String title, String value, bool ok})> rows =
        <({String title, String value, bool ok})>[
      (
        title: 'Selected server',
        value: '${ServerManager.selected.name}\n${ServerManager.selected.url}',
        ok: health != null,
      ),
      (
        title: 'Backend health',
        value: health == null
            ? 'Not found — is the server on? Check IP/port.'
            : 'ok, version ${health['version'] ?? '?'}',
        ok: health != null,
      ),
      (
        title: 'Login',
        value: ApiService.authUsername == null
            ? 'Not logged in'
            : 'Logged in: ${ApiService.authUsername}',
        ok: ApiService.authUsername != null,
      ),
      (
        title: 'Brain (Ollama)',
        value: status == null
            ? 'Status not available'
            : '${status['ollama_model'] ?? '?'} — '
                '${status['ollama_reachable'] == true ? 'reachable' : 'not reachable'}',
        ok: status?['ollama_reachable'] == true,
      ),
      (
        title: 'Voice (Whisper + Piper)',
        value: voice == null
            ? 'Status not available'
            : 'Listening (STT): ${voice['stt_available'] == true ? 'ready' : 'not ready'} • '
                'Speaking (TTS): ${voice['tts_available'] == true ? 'ready' : 'not ready'} • '
                'ffmpeg: ${voice['ffmpeg_available'] == true ? 'ready' : 'not ready'}',
        ok: voice?['stt_available'] == true && voice?['tts_available'] == true,
      ),
      (
        title: 'Image / flowchart',
        value: images == null
            ? 'Status not available'
            : images['available'] == true
                ? 'Ready (${images['engine'] ?? 'local'}) — in chat write: flowchart banao: A -> B'
                : 'Not available',
        ok: images?['available'] == true,
      ),
      (
        title: 'Memory / corpus',
        value: categories.isEmpty
            ? 'Count not available (check login/server)'
            : 'Total $memoryTotal memories'
                '${corpus.isEmpty ? '' : ' • corpus (educational) $corpus'}',
        ok: categories.isNotEmpty,
      ),
    ];
    if (!mounted) return;
    setState(() {
      _rows
        ..clear()
        ..addAll(rows);
      _loading = false;
    });
  }

  Future<void> _testAllServers() async {
    for (final ServerProfile profile in ServerManager.servers) {
      if (!mounted) return;
      setState(() => _serverNotes[profile.id] = 'Checking...');
      final ({bool ok, int millis, String note}) r =
          await ApiService.testServer(profile.url);
      if (!mounted) return;
      setState(() => _serverNotes[profile.id] =
          r.ok ? 'Found (${r.note}, ${r.millis}ms)' : 'Not found — ${r.note}');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Tools'),
        actions: <Widget>[
          IconButton(
            onPressed: _loading ? null : _refresh,
            icon: const Icon(Icons.refresh),
            tooltip: 'Check again',
          ),
        ],
      ),
      body: _loading
          ? const SkeletonList()
          : ListView(
              padding: const EdgeInsets.all(16),
              children: <Widget>[
                for (final ({String title, String value, bool ok}) row in _rows)
                  Card(
                    child: ListTile(
                      leading: Icon(
                        row.ok ? Icons.check_circle : Icons.error_outline,
                        color: row.ok ? Colors.green : Colors.red,
                      ),
                      title: Text(row.title),
                      subtitle: Text(row.value),
                    ),
                  ),
                const SizedBox(height: 16),
                const Text('Test all saved servers',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
                const SizedBox(height: 8),
                FilledButton.icon(
                  onPressed: _testAllServers,
                  icon: const Icon(Icons.wifi_tethering),
                  label: const Text('Test all server connections'),
                ),
                const SizedBox(height: 8),
                for (final ServerProfile profile in ServerManager.servers)
                  ListTile(
                    leading: const Icon(Icons.dns_outlined),
                    title: Text(profile.name),
                    subtitle: Text(
                      _serverNotes[profile.id] == null
                          ? profile.url
                          : '${profile.url}\n${_serverNotes[profile.id]}',
                    ),
                    isThreeLine: _serverNotes[profile.id] != null,
                  ),
              ],
            ),
    );
  }
}
