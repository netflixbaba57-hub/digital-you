import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';

/// Super admin screen — ONLY for username "yasir" (server also
/// checks; other users get 403 and never see this menu item).
/// Shows training every user gave: user, type, content, date.
/// Personal chat history is NOT shown here.
class AdminScreen extends StatefulWidget {
  const AdminScreen({super.key});

  @override
  State<AdminScreen> createState() => _AdminScreenState();
}

class _AdminScreenState extends State<AdminScreen> {
  final TextEditingController _search = TextEditingController();
  String _kind = '';
  List<Map<String, dynamic>> _items = <Map<String, dynamic>>[];
  String _note = 'Loading training…';

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    if (mounted) setState(() => _note = 'Loading training…');
    try {
      final List<Map<String, dynamic>> items =
          await ApiService().adminTraining(q: _search.text.trim(), kind: _kind);
      if (!mounted) return;
      setState(() {
        _items = items;
        _note = '${items.length} training item(s). '
            'Chat history is private and not shown.';
      });
    } catch (e) {
      if (mounted) setState(() => _note = 'Admin data not available: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Admin — training')),
      body: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(children: <Widget>[
          TextField(
            controller: _search,
            decoration: InputDecoration(
              labelText: 'Search user or content',
              suffixIcon:
                  IconButton(icon: const Icon(Icons.search), onPressed: _load),
              border: const OutlineInputBorder(),
            ),
            onSubmitted: (_) => _load(),
          ),
          const SizedBox(height: 8),
          Wrap(spacing: 8, children: <Widget>[
            for (final String k in <String>[
              '',
              'memory',
              'brain',
              'research',
              'video',
              'document',
              'corpus'
            ])
              ChoiceChip(
                label: Text(k.isEmpty ? 'All' : k),
                selected: _kind == k,
                onSelected: (_) {
                  setState(() => _kind = k);
                  _load();
                },
              ),
          ]),
          const SizedBox(height: 8),
          Align(alignment: Alignment.centerLeft, child: Text(_note)),
          const SizedBox(height: 8),
          Expanded(
            child: ListView.builder(
              itemCount: _items.length,
              itemBuilder: (BuildContext ctx, int i) {
                final Map<String, dynamic> item = _items[i];
                return Card(
                  child: ListTile(
                    title: Text(
                        '${item['user']} • ${item['kind']} • ${item['date']}'),
                    subtitle: Text('${item['content']}',
                        maxLines: 4, overflow: TextOverflow.ellipsis),
                    trailing:
                        Row(mainAxisSize: MainAxisSize.min, children: <Widget>[
                      IconButton(
                        icon:
                            const Icon(Icons.check_circle, color: Colors.green),
                        tooltip: 'Approve (keep)',
                        onPressed: () async {
                          try {
                            await ApiService().adminTrainingApprove(
                                '${item['table']}',
                                (item['id'] as num).toInt());
                            if (ctx.mounted) {
                              ScaffoldMessenger.of(ctx).showSnackBar(
                                  const SnackBar(
                                      content: Text('Approved — kept.')));
                            }
                            await _load();
                          } catch (e) {
                            if (ctx.mounted) {
                              ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(
                                  content: Text('Approve failed: $e')));
                            }
                          }
                        },
                      ),
                      IconButton(
                        icon:
                            const Icon(Icons.delete_outline, color: Colors.red),
                        tooltip: 'Reject / delete training',
                        onPressed: () async {
                          final bool? yes = await showDialog<bool>(
                            context: ctx,
                            builder: (BuildContext d) => AlertDialog(
                              title: const Text('Delete this training?'),
                              content: Text('${item['content']}',
                                  maxLines: 3, overflow: TextOverflow.ellipsis),
                              actions: <Widget>[
                                TextButton(
                                    onPressed: () => Navigator.pop(d, false),
                                    child: const Text('Cancel')),
                                FilledButton(
                                    onPressed: () => Navigator.pop(d, true),
                                    child: const Text('Delete')),
                              ],
                            ),
                          );
                          if (yes != true) return;
                          try {
                            await ApiService().adminTrainingDelete(
                                '${item['table']}',
                                (item['id'] as num).toInt());
                            if (ctx.mounted) {
                              ScaffoldMessenger.of(ctx).showSnackBar(
                                  const SnackBar(content: Text('Deleted.')));
                            }
                            await _load();
                          } catch (e) {
                            if (ctx.mounted) {
                              ScaffoldMessenger.of(ctx).showSnackBar(
                                  SnackBar(content: Text('Delete failed: $e')));
                            }
                          }
                        },
                      ),
                    ]),
                  ),
                );
              },
            ),
          ),
        ]),
      ),
    );
  }
}
