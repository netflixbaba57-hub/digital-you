import 'package:material_ui/material_ui.dart';

import '../models/memory_item.dart';
import '../services/api_service.dart';
import '../widgets/skeleton.dart';

/// Memory screen — Phase 5: permanent memory.
/// Category filter chips, semantic search box, add (with category +
/// source) / edit / delete. Each card shows category, source reference
/// and, on search results, the similarity score.
class MemoryScreen extends StatefulWidget {
  const MemoryScreen({super.key});

  @override
  State<MemoryScreen> createState() => _MemoryScreenState();
}

const List<String> _categories = <String>[
  'all',
  'personal',
  'conversational',
  'preferences',
  'educational',
  'instructions',
  'decisions',
];

class _MemoryScreenState extends State<MemoryScreen> {
  final ApiService _api = ApiService();
  final TextEditingController _addController = TextEditingController();
  final TextEditingController _searchController = TextEditingController();
  final TextEditingController _sourceController = TextEditingController();
  List<MemoryItem> _items = <MemoryItem>[];
  Map<String, int> _counts = <String, int>{};
  String _category = 'all';
  String _newCategory = 'personal';
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (mounted) setState(() => _loading = true);
    try {
      final items = await _api.listMemories(
        category: _category,
        query: _searchController.text.trim().isEmpty ? null : _searchController.text.trim(),
      );
      final cats = await _api.getMemoryCategories();
      if (mounted) {
        setState(() {
          _items = items;
          _counts = <String, int>{for (final c in cats) (c['category'] as String): (c['count'] as num).toInt()};
        });
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not load memories: $e')));
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _add() async {
    final text = _addController.text.trim();
    if (text.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
          content: Text('Write something first, then tap +.')));
      return;
    }
    _addController.clear();
    final source = _sourceController.text.trim();
    _sourceController.clear();
    try {
      await _api.addMemory(text, category: _newCategory, source: source.isEmpty ? null : source);
      await _load();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Saved. If this was already remembered, it was merged instead of duplicated.')),
        );
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not save: $e')));
    }
  }

  Future<void> _edit(MemoryItem item) async {
    final controller = TextEditingController(text: item.content);
    String category = item.category;
    final ok = await showDialog<bool>(
      context: context,
      builder: (BuildContext context) => AlertDialog(
        title: const Text('Edit memory'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            TextField(controller: controller, maxLines: 4, decoration: const InputDecoration(border: OutlineInputBorder())),
            const SizedBox(height: 8),
            DropdownButtonFormField<String>(
              initialValue: category,
              items: _categories.skip(1).map((String c) => DropdownMenuItem<String>(value: c, child: Text(c))).toList(),
              onChanged: (String? v) {
                if (v != null) category = v;
              },
            ),
          ],
        ),
        actions: <Widget>[
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('Save')),
        ],
      ),
    );
    final editedText = controller.text.trim();
    controller.dispose();
    if (ok == true) {
      try {
        await _api.updateMemory(item.id, content: editedText, category: category);
        await _load();
      } catch (e) {
        if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not update: $e')));
      }
    }
  }

  @override
  void dispose() {
    _addController.dispose();
    _searchController.dispose();
    _sourceController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final searching = _searchController.text.trim().isNotEmpty;
    return Scaffold(
      appBar: AppBar(title: const Text('Memory')),
      body: Column(
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(8, 8, 8, 0),
            child: TextField(
              controller: _searchController,
              decoration: InputDecoration(
                hintText: 'Search memories — try a paraphrase, not just exact words…',
                border: const OutlineInputBorder(),
                prefixIcon: const Icon(Icons.search),
                suffixIcon: searching
                    ? IconButton(
                        icon: const Icon(Icons.clear),
                        onPressed: () {
                          _searchController.clear();
                          _load();
                        },
                      )
                    : null,
              ),
              onSubmitted: (_) => _load(),
              onChanged: (_) => setState(() {}), // show/hide clear (x)
            ),
          ),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
            child: Row(
              children: _categories.map((String c) {
                final count = c == 'all' ? _items.length : (_counts[c] ?? 0);
                return Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: FilterChip(
                    label: Text(c == 'all' ? 'All' : '$c ($count)'),
                    selected: _category == c,
                    onSelected: (_) {
                      setState(() => _category = c);
                      _load();
                    },
                  ),
                );
              }).toList(),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: TextField(
                    controller: _addController,
                    decoration: const InputDecoration(hintText: 'Teach me something to remember…', border: OutlineInputBorder()),
                    onSubmitted: (_) => _add(),
                  ),
                ),
                const SizedBox(width: 8),
                DropdownButton<String>(
                  value: _newCategory,
                  items: _categories.skip(1).map((String c) => DropdownMenuItem<String>(value: c, child: Text(c))).toList(),
                  onChanged: (String? v) {
                    if (v != null) setState(() => _newCategory = v);
                  },
                ),
                IconButton.filled(icon: const Icon(Icons.add), onPressed: _add),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            child: TextField(
              controller: _sourceController,
              decoration: const InputDecoration(hintText: 'Source (optional — e.g. "you told me", "video: marketing 101")', border: OutlineInputBorder()),
            ),
          ),
          if (searching) const SizedBox(height: 4),
          Expanded(
            child: _loading
                ? const SkeletonList()
                : _items.isEmpty
                    ? const Center(child: Text('Nothing remembered yet. Teach me something above.'))
                    : ListView.builder(
                        itemCount: _items.length,
                        itemBuilder: (BuildContext context, int i) {
                          final MemoryItem item = _items[i];
                          final subtitle = <String>[
                            item.category,
                            if (item.source != null && item.source!.isNotEmpty) 'source: ${item.source}',
                            if (item.score != null) 'match ${(item.score! * 100).toStringAsFixed(0)}%',
                            if (item.createdAt != null) item.createdAt!,
                          ].join(' • ');
                          return ListTile(
                            leading: const Icon(Icons.psychology),
                            title: Text(item.content),
                            subtitle: Text(subtitle),
                            trailing: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: <Widget>[
                                IconButton(icon: const Icon(Icons.edit_outlined), onPressed: () => _edit(item)),
                                IconButton(
                                  icon: const Icon(Icons.delete_outline),
                                  tooltip: 'Delete memory',
                                  onPressed: () async {
                                    final bool? yes = await showDialog<bool>(
                                      context: context,
                                      builder: (BuildContext ctx) => AlertDialog(
                                        title: const Text('Delete this memory?'),
                                        content: Text(item.content, maxLines: 3, overflow: TextOverflow.ellipsis),
                                        actions: <Widget>[
                                          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
                                          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Delete')),
                                        ],
                                      ),
                                    );
                                    if (yes != true) return;
                                    try {
                                      await _api.deleteMemory(item.id);
                                      await _load();
                                    } catch (e) {
                                      if (context.mounted) {
                                        ScaffoldMessenger.of(context).showSnackBar(
                                            SnackBar(content: Text('Could not delete: $e')));
                                      }
                                    }
                                  },
                                ),
                              ],
                            ),
                          );
                        },
                      ),
          ),
        ],
      ),
    );
  }
}
