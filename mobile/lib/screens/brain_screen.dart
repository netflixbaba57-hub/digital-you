import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';
import '../widgets/skeleton.dart';

/// Safe learning brain: what it learned about me. It only answers and
/// remembers — it never runs commands, sends messages, deletes data,
/// or changes the network. Actions always need the user's tap.
class BrainScreen extends StatefulWidget {
  const BrainScreen({super.key});
  @override
  State<BrainScreen> createState() => _BrainScreenState();
}

class _BrainScreenState extends State<BrainScreen> {
  final ApiService _api = ApiService();
  Map<String, dynamic>? _profile;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (mounted && _profile == null) setState(() => _loading = true);
    try {
      final Map<String, dynamic> p = await _api.brainProfile();
      if (mounted) setState(() => _profile = p);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text('Could not load brain profile: $e')));
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Widget _section(String title, List<dynamic> items) {
    if (items.isEmpty) return const SizedBox.shrink();
    return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          const SizedBox(height: 16),
          Text(title,
              style:
                  const TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
          ...items.map((dynamic e) => ListTile(
                dense: true,
                leading: const Icon(Icons.psychology_outlined, size: 18),
                title: Text(e.toString()),
              )),
        ]);
  }

  @override
  Widget build(BuildContext context) {
    final Map<String, dynamic>? p = _profile;
    return Scaffold(
      appBar: AppBar(title: const Text('My Brain'), actions: <Widget>[
        IconButton(icon: const Icon(Icons.refresh), onPressed: _load),
      ]),
      body: _loading
          ? const SkeletonList()
          : p == null
              ? const Center(child: Text('Brain profile not available.'))
              : ListView(padding: const EdgeInsets.all(16), children: <Widget>[
                  Card(
                      child: ListTile(
                    leading: const Icon(Icons.shield_outlined),
                    title: Text('Owner: ${p['owner'] ?? 'You'}'),
                    subtitle: Text(p['safety']?.toString() ?? ''),
                  )),
                  SwitchListTile(
                    title: const Text('Learning'),
                    subtitle: const Text('Learn facts from my chats'),
                    value: p['learning_enabled'] as bool? ?? true,
                    onChanged: (bool v) async {
                      // Instant: flip now, confirm with the server after.
                      setState(() => p['learning_enabled'] = v);
                      try {
                        await _api.setBrainLearning(v);
                      } catch (e) {
                        if (mounted) {
                          setState(() => p['learning_enabled'] = !v);
                        }
                        if (context.mounted) {
                          ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                              content: Text('Could not change learning: $e')));
                        }
                      }
                    },
                  ),
                  _section('What it learned about me',
                      (p['facts'] as List<dynamic>?) ?? <dynamic>[]),
                  _section('My preferences',
                      (p['preferences'] as List<dynamic>?) ?? <dynamic>[]),
                  _section('My decisions',
                      (p['decisions'] as List<dynamic>?) ?? <dynamic>[]),
                  _section('Topics I ask about',
                      (p['topics'] as List<dynamic>?) ?? <dynamic>[]),
                  _section('Questions it could not answer yet',
                      (p['knowledge_gaps'] as List<dynamic>?) ?? <dynamic>[]),
                  const SizedBox(height: 16),
                  const Text('Teach it in chat: say "remember this: ..." or '
                      'correct a reply with the thumbs-down button. '
                      'Edit or delete memories in the Memory tab.'),
                ]),
    );
  }
}
