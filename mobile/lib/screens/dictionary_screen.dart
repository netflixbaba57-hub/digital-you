import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';

/// Dictionary: English meanings, Urdu meaning, examples, synonyms.
/// Offline list + WordNet on the server, online free sources as backup.
class DictionaryScreen extends StatefulWidget {
  const DictionaryScreen({super.key});
  @override
  State<DictionaryScreen> createState() => _DictionaryScreenState();
}

class _DictionaryScreenState extends State<DictionaryScreen> {
  final ApiService _api = ApiService();
  final TextEditingController _word = TextEditingController();
  Map<String, dynamic>? _entry;
  bool _busy = false;

  Future<void> _search() async {
    if (_busy) return;
    final String word = _word.text.trim();
    if (word.isEmpty) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('Write a word first.')));
      return;
    }
    setState(() => _busy = true);
    try {
      final Map<String, dynamic> e = await _api.dictionary(word);
      if (mounted) setState(() => _entry = e);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Dictionary failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _word.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final Map<String, dynamic>? e = _entry;
    return Scaffold(
      appBar: AppBar(title: const Text('Dictionary')),
      body: ListView(padding: const EdgeInsets.all(16), children: <Widget>[
        const Text('Write any word. You will get its meaning, Urdu '
            'meaning, example and synonyms.'),
        const SizedBox(height: 12),
        Row(children: <Widget>[
          Expanded(
              child: TextField(
            controller: _word,
            decoration: const InputDecoration(
                labelText: 'Word',
                hintText: 'e.g. network',
                border: OutlineInputBorder()),
            onSubmitted: (_) => _search(),
          )),
          const SizedBox(width: 8),
          FilledButton.icon(
            onPressed: _busy ? null : _search,
            icon: _busy
                ? const SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.search),
            label: const Text('Search'),
          ),
        ]),
        if (e != null) ...<Widget>[
          const SizedBox(height: 16),
          Text(e['word']?.toString() ?? '',
              style:
                  const TextStyle(fontSize: 24, fontWeight: FontWeight.bold)),
          if ((e['urdu_meaning']?.toString() ?? '').isNotEmpty)
            Text('Urdu meaning: ${e['urdu_meaning']}'),
          if ((e['english_meaning']?.toString() ?? '').isNotEmpty)
            Text('English meaning: ${e['english_meaning']}'),
          ...((e['meanings'] as List<dynamic>?) ?? <dynamic>[])
              .map((dynamic m) => ListTile(
                    dense: true,
                    title: Text(m is Map
                        ? (m['definition']?.toString() ?? '')
                        : m.toString()),
                    subtitle: Text(m is Map
                        ? (m['part_of_speech']?.toString() ?? '')
                        : ''),
                  )),
          if (((e['examples'] as List<dynamic>?) ?? <dynamic>[]).isNotEmpty)
            Text('Example: ${(e['examples'] as List<dynamic>).first}'),
          if (((e['synonyms'] as List<dynamic>?) ?? <dynamic>[]).isNotEmpty)
            Text('Synonyms: ${(e['synonyms'] as List<dynamic>).join(', ')}'),
          if (((e['antonyms'] as List<dynamic>?) ?? <dynamic>[]).isNotEmpty)
            Text('Antonyms: ${(e['antonyms'] as List<dynamic>).join(', ')}'),
          const SizedBox(height: 8),
          Text('Source: ${e['source'] ?? ''}',
              style: Theme.of(context).textTheme.labelSmall),
          if (e['note'] != null) Text(e['note'].toString()),
        ],
      ]),
    );
  }
}
