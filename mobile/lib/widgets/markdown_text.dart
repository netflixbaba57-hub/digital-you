import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

/// Gemini-style markdown answer rendering, built in (no extra package):
/// headings, **bold**, _italic_, `code`, bullet/numbered lists, tables,
/// code blocks with copy button, and tappable links. Plain text that is
/// not markdown renders as clean paragraphs.
class MarkdownText extends StatelessWidget {
  const MarkdownText(this.text, {super.key, this.fontSize = 16});
  final String text;
  final double fontSize;

  @override
  Widget build(BuildContext context) {
    final List<Widget> blocks = <Widget>[];
    final List<String> lines = text.split('\n');
    int i = 0;
    while (i < lines.length) {
      final String line = lines[i];
      final String trimmed = line.trim();
      if (trimmed.isEmpty) {
        i++;
        continue;
      }
      // Code block
      if (trimmed.startsWith('```')) {
        final StringBuffer code = StringBuffer();
        i++;
        while (i < lines.length && !lines[i].trim().startsWith('```')) {
          code.writeln(lines[i]);
          i++;
        }
        i++; // closing fence
        blocks.add(_codeBlock(context, code.toString().trimRight()));
        continue;
      }
      // Table: header row + separator row
      if (trimmed.startsWith('|') &&
          i + 1 < lines.length &&
          RegExp(r'^\|[\s:|-]+\|$').hasMatch(lines[i + 1].trim())) {
        final List<List<String>> rows = <List<String>>[_cells(trimmed)];
        i += 2;
        while (i < lines.length && lines[i].trim().startsWith('|')) {
          rows.add(_cells(lines[i].trim()));
          i++;
        }
        blocks.add(_table(context, rows));
        continue;
      }
      // Heading
      final RegExpMatch? h = RegExp(r'^(#{1,3})\s+(.*)$').firstMatch(trimmed);
      if (h != null) {
        final int level = h.group(1)!.length;
        blocks.add(Padding(
          padding: const EdgeInsets.only(top: 14, bottom: 4),
          child: _inline(context, h.group(2)!,
              size: fontSize +
                  (level == 1
                      ? 6
                      : level == 2
                          ? 3
                          : 1),
              weight: FontWeight.w600),
        ));
        i++;
        continue;
      }
      // Bullet / numbered list (consecutive lines)
      if (RegExp(r'^[-*]\s+').hasMatch(trimmed) ||
          RegExp(r'^\d+[.)]\s+').hasMatch(trimmed)) {
        final List<Widget> items = <Widget>[];
        while (i < lines.length) {
          final String t = lines[i].trim();
          final RegExpMatch? b = RegExp(r'^[-*]\s+(.*)$').firstMatch(t);
          final RegExpMatch? n = RegExp(r'^(\d+)[.)]\s+(.*)$').firstMatch(t);
          if (b == null && n == null) break;
          items.add(Padding(
            padding: const EdgeInsets.only(left: 8, top: 3, bottom: 3),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                SizedBox(
                  width: 24,
                  child: Text(b != null ? '•' : '${n!.group(1)}.',
                      style: TextStyle(fontSize: fontSize, height: 1.45)),
                ),
                Expanded(
                    child:
                        _inline(context, (b ?? n)!.group(b != null ? 1 : 2)!)),
              ],
            ),
          ));
          i++;
        }
        blocks.add(Column(
            crossAxisAlignment: CrossAxisAlignment.start, children: items));
        continue;
      }
      // Paragraph: join following plain lines.
      final StringBuffer para = StringBuffer(trimmed);
      i++;
      while (i < lines.length &&
          lines[i].trim().isNotEmpty &&
          !RegExp(r'^(#{1,3}\s|[-*]\s|\d+[.)]\s|\||```)')
              .hasMatch(lines[i].trim())) {
        para.write(' ${lines[i].trim()}');
        i++;
      }
      blocks.add(Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: _inline(context, para.toString()),
      ));
    }
    if (blocks.isEmpty) {
      return Text(text, style: TextStyle(fontSize: fontSize, height: 1.45));
    }
    return Column(
        crossAxisAlignment: CrossAxisAlignment.start, children: blocks);
  }

  List<String> _cells(String row) => row
      .replaceAll(RegExp(r'^\||\|$'), '')
      .split('|')
      .map((String c) => c.trim())
      .toList();

  Widget _table(BuildContext context, List<List<String>> rows) {
    final int cols = rows
        .map((List<String> r) => r.length)
        .reduce((int a, int b) => a > b ? a : b);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Table(
          border: TableBorder.all(
              color: Theme.of(context).colorScheme.outlineVariant),
          defaultColumnWidth: const IntrinsicColumnWidth(),
          children: <TableRow>[
            for (int r = 0; r < rows.length; r++)
              TableRow(
                decoration: r == 0
                    ? BoxDecoration(
                        color: Theme.of(context)
                            .colorScheme
                            .surfaceContainerHighest)
                    : null,
                children: <Widget>[
                  for (int c = 0; c < cols; c++)
                    Padding(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 10, vertical: 6),
                      child: _inline(
                          context, c < rows[r].length ? rows[r][c] : '',
                          size: fontSize - 1,
                          weight: r == 0 ? FontWeight.w600 : null),
                    ),
                ],
              ),
          ],
        ),
      ),
    );
  }

  Widget _codeBlock(BuildContext context, String code) {
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 8),
      padding: const EdgeInsets.fromLTRB(12, 8, 8, 12),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Align(
            alignment: Alignment.centerRight,
            child: IconButton(
              icon: const Icon(Icons.copy, size: 16),
              tooltip: 'Copy code',
              visualDensity: VisualDensity.compact,
              onPressed: () async {
                await Clipboard.setData(ClipboardData(text: code));
                if (context.mounted) {
                  ScaffoldMessenger.of(context)
                      .showSnackBar(const SnackBar(content: Text('Copied')));
                }
              },
            ),
          ),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: SelectableText(code,
                style:
                    TextStyle(fontFamily: 'monospace', fontSize: fontSize - 2)),
          ),
        ],
      ),
    );
  }

  /// Inline **bold**, _italic_, `code`, [text](url) and bare URLs.
  Widget _inline(BuildContext context, String text,
      {double? size, FontWeight? weight}) {
    final double fs = size ?? fontSize;
    final TextStyle base =
        TextStyle(fontSize: fs, height: 1.5, fontWeight: weight);
    final List<InlineSpan> spans = <InlineSpan>[];
    final RegExp pattern = RegExp(
        r'(\*\*[^*]+\*\*|_[^_]+_|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|https?://[^\s)]+)');
    int pos = 0;
    for (final RegExpMatch m in pattern.allMatches(text)) {
      if (m.start > pos) {
        spans.add(TextSpan(text: text.substring(pos, m.start), style: base));
      }
      final String tok = m.group(0)!;
      if (tok.startsWith('**')) {
        spans.add(TextSpan(
            text: tok.substring(2, tok.length - 2),
            style: base.copyWith(fontWeight: FontWeight.w700)));
      } else if (tok.startsWith('`')) {
        spans.add(TextSpan(
            text: tok.substring(1, tok.length - 1),
            style: base.copyWith(
                fontFamily: 'monospace',
                fontSize: fs - 1,
                backgroundColor:
                    Theme.of(context).colorScheme.surfaceContainerHighest)));
      } else if (tok.startsWith('[')) {
        final RegExpMatch link =
            RegExp(r'\[([^\]]+)\]\(([^)]+)\)').firstMatch(tok)!;
        spans.add(_linkSpan(context, link.group(1)!, link.group(2)!, base));
      } else if (tok.startsWith('http')) {
        spans.add(_linkSpan(context, tok, tok, base));
      } else {
        spans.add(TextSpan(
            text: tok.substring(1, tok.length - 1),
            style: base.copyWith(fontStyle: FontStyle.italic)));
      }
      pos = m.end;
    }
    if (pos < text.length) {
      spans.add(TextSpan(text: text.substring(pos), style: base));
    }
    return SelectableText.rich(TextSpan(children: spans));
  }

  InlineSpan _linkSpan(
      BuildContext context, String label, String url, TextStyle base) {
    return WidgetSpan(
      alignment: PlaceholderAlignment.baseline,
      baseline: TextBaseline.alphabetic,
      child: InkWell(
        onTap: () async {
          final Uri? uri = Uri.tryParse(url);
          // Only web/mail links from an answer may open outside.
          if (uri == null ||
              !<String>['http', 'https', 'mailto'].contains(uri.scheme)) {
            return;
          }
          try {
            await launchUrl(uri, mode: LaunchMode.externalApplication);
          } catch (_) {}
        },
        child: Text(label,
            style: base.copyWith(
                color: Theme.of(context).colorScheme.primary,
                decoration: TextDecoration.underline)),
      ),
    );
  }
}
