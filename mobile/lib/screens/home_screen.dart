import 'package:flutter/material.dart';

import '../services/api_service.dart';
import '../widgets/mic_button.dart';

/// Home / dashboard — mic-centred. Phase 1: status + quick actions only.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final ApiService _api = ApiService();
  String _status = 'Checking backend…';
  bool _listening = false;

  @override
  void initState() {
    super.initState();
    _checkStatus();
  }

  Future<void> _checkStatus() async {
    final ok = await _api.healthCheck();
    if (!mounted) return;
    setState(() {
      _status = ok ? 'Backend connected' : 'Backend not reachable — check Settings → Backend URL';
    });
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Digital You')),
      body: RefreshIndicator(
        onRefresh: _checkStatus,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            Card(
              child: ListTile(
                leading: Icon(
                  _status.startsWith('Backend connected') ? Icons.check_circle : Icons.cloud_off,
                  color: _status.startsWith('Backend connected') ? Colors.green : Colors.orange,
                ),
                title: Text(_status),
                subtitle: Text('Backend: ${_api.baseUrl}'),
                trailing: IconButton(icon: const Icon(Icons.refresh), onPressed: _checkStatus),
              ),
            ),
            const SizedBox(height: 24),
            Center(
              child: MicButton(
                listening: _listening,
                onPressed: () {
                  // Phase 3 wires this to real speech recognition (Whisper).
                  // Phase 1: visual state only, with an honest note.
                  setState(() => _listening = !_listening);
                  ScaffoldMessenger.of(context).showSnackBar(
                    const SnackBar(content: Text('Voice input arrives in Phase 3 — type in Chat for now.')),
                  );
                },
              ),
            ),
            const SizedBox(height: 8),
            const Center(child: Text('Tap the mic to talk (Phase 3)')),
            const SizedBox(height: 24),
            const Text('Quick actions', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                ActionChip(label: 'Ask something', avatar: const Icon(Icons.chat, size: 18), onPressed: () {}),
                ActionChip(label: 'Teach me', avatar: const Icon(Icons.school, size: 18), onPressed: () {}),
                ActionChip(label: 'Learn a video', avatar: const Icon(Icons.video_call, size: 18), onPressed: () {}),
              ],
            ),
            const SizedBox(height: 24),
            const Card(
              child: ListTile(
                leading: Icon(Icons.info_outline),
                title: Text('Phase 1'),
                subtitle: Text(
                  'Local backend + memory stub are live. Local AI brain (Phase 2), '
                  'voice (Phase 3) and video learning (Phase 6) come next — one phase at a time.',
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
