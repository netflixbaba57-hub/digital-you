import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../services/api_service.dart';

/// Internet research: write a topic, get a proper paper with sources.
/// Only real fetched URLs are cited. Papers are saved per user.
class ResearchScreen extends StatefulWidget {
  const ResearchScreen({super.key});
  @override
  State<ResearchScreen> createState() => _ResearchScreenState();
}

class _ResearchScreenState extends State<ResearchScreen> {
  final ApiService _api = ApiService();
  final TextEditingController _topic = TextEditingController();
  String _depth = 'quick';
  bool _busy = false;
  bool _pdfBusy = false;
  String? _paper;
  int? _paperId;
  List<dynamic> _papers = <dynamic>[];
  final ScrollController _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    _loadPapers();
  }

  Future<void> _loadPapers() async {
    try {
      final List<dynamic> papers = await _api.researchPapers();
      if (mounted) setState(() => _papers = papers);
    } catch (_) {}
  }

  Future<void> _run() async {
    final String topic = _topic.text.trim();
    if (topic.length < 2) {
      ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Write a research topic first.')));
      return;
    }
    setState(() => _busy = true); // keep old paper until the new one lands
    try {
      final Map<String, dynamic> res = await _api.research(topic, _depth);
      if (!mounted) return;
      setState(() {
        _paper = res['paper_markdown'] as String?;
        final dynamic saved = res['saved'];
        _paperId = saved is Map ? (saved['id'] as num?)?.toInt() : null;
      });
      await _loadPapers();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Research failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _topic.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _sharePdf(int id, String topic) async {
    setState(() => _pdfBusy = true);
    try {
      final Uint8List bytes = await _api.researchPaperPdf(id);
      await SharePlus.instance.share(ShareParams(
        files: <XFile>[
          XFile.fromData(bytes,
              name: 'research-$id.pdf', mimeType: 'application/pdf'),
        ],
        subject: 'Research paper: $topic',
        text: 'Research paper (PDF): $topic',
      ));
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text('PDF failed: ${ApiService.friendlyError(e)}')));
      }
    } finally {
      if (mounted) setState(() => _pdfBusy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Research'), actions: <Widget>[
        if (_paper != null)
          IconButton(
            icon: const Icon(Icons.share),
            tooltip: 'Share paper',
            onPressed: () async {
              try {
                await SharePlus.instance.share(ShareParams(
                    text: _paper!, subject: 'Research: ${_topic.text}'));
              } catch (e) {
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(content: Text('Could not share: $e')));
                }
              }
            },
          ),
      ]),
      body: ListView(
          controller: _scroll,
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            const Text('Write a topic. I will search the internet and make '
                'a proper research paper with sources.'),
            const SizedBox(height: 12),
            TextField(
              controller: _topic,
              decoration: const InputDecoration(
                  labelText: 'Research topic',
                  hintText: 'e.g. MikroTik queue best practice',
                  border: OutlineInputBorder()),
              onSubmitted: (_) => _run(),
            ),
            const SizedBox(height: 8),
            Wrap(
                spacing: 8,
                runSpacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  ChoiceChip(
                      label: const Text('Quick'),
                      selected: _depth == 'quick',
                      onSelected: (_) => setState(() => _depth = 'quick')),
                  ChoiceChip(
                      label: const Text('Deep'),
                      selected: _depth == 'deep',
                      onSelected: (_) => setState(() => _depth = 'deep')),
                  FilledButton.icon(
                    onPressed: _busy ? null : _run,
                    icon: _busy
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.search),
                    label: Text(_busy ? 'Researching…' : 'Make paper'),
                  ),
                ]),
            if (_paper != null) ...<Widget>[
              const SizedBox(height: 16),
              if (_paperId != null)
                FilledButton.icon(
                  onPressed: _pdfBusy
                      ? null
                      : () => _sharePdf(_paperId!, _topic.text.trim()),
                  icon: _pdfBusy
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.picture_as_pdf_outlined),
                  label: const Text('Download / share PDF'),
                ),
              const SizedBox(height: 12),
              SelectableText(_paper!),
            ],
            if (_papers.isNotEmpty) ...<Widget>[
              const SizedBox(height: 24),
              const Text('Saved papers',
                  style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
              ..._papers.map((dynamic p) => ListTile(
                    leading: const Icon(Icons.article_outlined),
                    title: Text(
                        (p as Map<String, dynamic>)['topic']?.toString() ?? ''),
                    subtitle: Text(p['created_at']?.toString() ?? ''),
                    trailing: IconButton(
                      icon: const Icon(Icons.picture_as_pdf_outlined),
                      tooltip: 'Download / share PDF',
                      onPressed: _pdfBusy
                          ? null
                          : () => _sharePdf((p['id'] as num).toInt(),
                              p['topic']?.toString() ?? 'Research'),
                    ),
                    onTap: () async {
                      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
                          content: Text('Opening paper…'),
                          duration: Duration(seconds: 1)));
                      try {
                        final Map<String, dynamic> full =
                            await _api.researchPaper((p['id'] as num).toInt());
                        if (mounted) {
                          setState(() {
                            _paper = full['paper_markdown'] as String?;
                            _paperId = (p['id'] as num).toInt();
                          });
                          if (_scroll.hasClients) _scroll.jumpTo(0);
                        }
                      } catch (e) {
                        if (context.mounted) {
                          ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                              content: Text('Could not open paper: $e')));
                        }
                      }
                    },
                  )),
            ],
          ]),
    );
  }
}
