import 'dart:convert';
import 'dart:typed_data';

import 'package:gal/gal.dart';
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

/// Fullscreen image viewer: pinch zoom, save to gallery, share.
/// Chat bubble image par tap karne se khulta hai (generated diagram /
/// image aur attached photo dono).
class ImageViewerScreen extends StatefulWidget {
  const ImageViewerScreen({super.key, required this.imageBase64, this.title = 'Image'});

  final String imageBase64;
  final String title;

  @override
  State<ImageViewerScreen> createState() => _ImageViewerScreenState();
}

class _ImageViewerScreenState extends State<ImageViewerScreen> {
  Uint8List? _bytes;
  String _error = '';

  @override
  void initState() {
    super.initState();
    _decode();
  }

  void _decode() {
    try {
      _bytes = base64Decode(widget.imageBase64);
      _error = '';
    } catch (_) {
      _bytes = null;
      _error = 'Image khul nahi saki (data kharab hai). Dobara banao ya retry karo.';
    }
  }

  Future<void> _save() async {
    if (_bytes == null) return;
    try {
      final bool hasAccess = await Gal.hasPermission();
      if (!hasAccess) await Gal.requestPermission();
      await Gal.putImageBytes(_bytes!, name: 'digital-you-${DateTime.now().millisecondsSinceEpoch}');
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Gallery me save ho gayi hai.')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Save nahi hui: $e — Share se bhi save kar sakte ho.')),
        );
      }
    }
  }

  Future<void> _share() async {
    if (_bytes == null) return;
    await SharePlus.instance.share(
      ShareParams(
        files: <XFile>[XFile.fromData(_bytes!, name: 'digital-you.png', mimeType: 'image/png')],
        text: widget.title,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        title: Text(widget.title),
        actions: <Widget>[
          IconButton(onPressed: _bytes == null ? null : _save, icon: const Icon(Icons.download), tooltip: 'Gallery me save karo'),
          IconButton(onPressed: _bytes == null ? null : _share, icon: const Icon(Icons.share), tooltip: 'Share karo'),
        ],
      ),
      body: Center(
        child: _bytes == null
            ? Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  const Icon(Icons.broken_image, color: Colors.white70, size: 64),
                  const SizedBox(height: 12),
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 32),
                    child: Text(_error, style: const TextStyle(color: Colors.white), textAlign: TextAlign.center),
                  ),
                  const SizedBox(height: 12),
                  FilledButton(
                    onPressed: () => setState(_decode),
                    child: const Text('Retry'),
                  ),
                ],
              )
            : InteractiveViewer(
                minScale: 0.5,
                maxScale: 6,
                child: Image.memory(
                  _bytes!,
                  fit: BoxFit.contain,
                  errorBuilder: (BuildContext c, Object e, StackTrace? s) => const Padding(
                    padding: EdgeInsets.all(32),
                    child: Text('Image khul nahi saki. Back ja kar dobara try karo.',
                        style: TextStyle(color: Colors.white), textAlign: TextAlign.center),
                  ),
                ),
              ),
      ),
    );
  }
}

/// Chat bubble ke andar image: tap = fullscreen viewer.
class ChatImage extends StatelessWidget {
  const ChatImage({super.key, required this.imageBase64, this.title = 'Image'});

  final String imageBase64;
  final String title;

  @override
  Widget build(BuildContext context) {
    Uint8List? bytes;
    try {
      bytes = base64Decode(imageBase64);
    } catch (_) {
      bytes = null;
    }
    if (bytes == null) {
      return const Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Icon(Icons.broken_image, size: 20),
          SizedBox(width: 6),
          Text('Image khul nahi saki'),
        ],
      );
    }
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: () => Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (BuildContext c) => ImageViewerScreen(imageBase64: imageBase64, title: title),
        ),
      ),
      child: Stack(
        children: <Widget>[
          ClipRRect(
            borderRadius: BorderRadius.circular(12),
            child: ConstrainedBox(
              constraints: const BoxConstraints(minWidth: 220, minHeight: 120),
              child: Image.memory(bytes, width: 320, fit: BoxFit.contain),
            ),
          ),
          const Positioned(
            right: 6,
            bottom: 6,
            child: DecoratedBox(
              decoration: BoxDecoration(color: Colors.black54, borderRadius: BorderRadius.all(Radius.circular(8))),
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    Icon(Icons.zoom_in, color: Colors.white, size: 16),
                    SizedBox(width: 4),
                    Text('Tap: bara karo', style: TextStyle(color: Colors.white, fontSize: 12)),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
