import 'dart:convert';
import 'dart:typed_data';

import 'package:gal/gal.dart';
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

/// Fullscreen image viewer: pinch zoom, save to gallery, share.
/// Opens when a chat image is tapped (generated diagram or photo).
class ImageViewerScreen extends StatefulWidget {
  const ImageViewerScreen(
      {super.key, required this.imageBase64, this.title = 'Image'});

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

  static Uint8List? decodeImage(String b64) {
    try {
      final String clean = b64.contains(',') ? b64.split(',').last : b64;
      return base64Decode(clean.trim());
    } catch (_) {
      return null;
    }
  }

  void _decode() {
    try {
      _bytes = decodeImage(widget.imageBase64);
      if (_bytes == null) throw const FormatException('bad image');
      _error = '';
    } catch (_) {
      _bytes = null;
      _error = 'Could not open image (bad data). Please try again.';
    }
  }

  Future<void> _save() async {
    if (_bytes == null || _busy) return;
    setState(() => _busy = true);
    try {
      final bool hasAccess = await Gal.hasPermission();
      if (!hasAccess) await Gal.requestPermission();
      await Gal.putImageBytes(_bytes!,
          name: 'digital-you-${DateTime.now().millisecondsSinceEpoch}');
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Saved to gallery.')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
              content:
                  Text('Could not save: $e — you can also save with Share.')),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  bool _busy = false;

  Future<void> _share() async {
    if (_bytes == null || _busy) return;
    setState(() => _busy = true);
    try {
      await SharePlus.instance.share(
        ShareParams(
          files: <XFile>[
            XFile.fromData(_bytes!,
                name: 'digital-you.png', mimeType: 'image/png')
          ],
          text: widget.title,
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Could not share: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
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
          IconButton(
              onPressed: _bytes == null ? null : _save,
              icon: const Icon(Icons.download),
              tooltip: 'Save to gallery'),
          IconButton(
              onPressed: _bytes == null ? null : _share,
              icon: const Icon(Icons.share),
              tooltip: 'Share'),
        ],
      ),
      body: Center(
        child: _bytes == null
            ? Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  const Icon(Icons.broken_image,
                      color: Colors.white70, size: 64),
                  const SizedBox(height: 12),
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 32),
                    child: Text(_error,
                        style: const TextStyle(color: Colors.white),
                        textAlign: TextAlign.center),
                  ),
                  const SizedBox(height: 12),
                  FilledButton(
                    onPressed: () => Navigator.of(context).maybePop(),
                    child: const Text('Go back'),
                  ),
                ],
              )
            : InteractiveViewer(
                minScale: 0.5,
                maxScale: 6,
                child: Image.memory(
                  _bytes!,
                  fit: BoxFit.contain,
                  errorBuilder: (BuildContext c, Object e, StackTrace? s) =>
                      const Padding(
                    padding: EdgeInsets.all(32),
                    child: Text('Could not open image. Go back and try again.',
                        style: TextStyle(color: Colors.white),
                        textAlign: TextAlign.center),
                  ),
                ),
              ),
      ),
    );
  }
}

/// Chat bubble image: tap = fullscreen viewer. Decoded once (not on
/// every rebuild/streaming token) and downscaled for the bubble.
class ChatImage extends StatefulWidget {
  const ChatImage({super.key, required this.imageBase64, this.title = 'Image'});

  final String imageBase64;
  final String title;

  @override
  State<ChatImage> createState() => _ChatImageState();
}

class _ChatImageState extends State<ChatImage> {
  Uint8List? _bytes;

  @override
  void initState() {
    super.initState();
    _bytes = _ImageViewerScreenState.decodeImage(widget.imageBase64);
  }

  @override
  void didUpdateWidget(ChatImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.imageBase64 != widget.imageBase64) {
      _bytes = _ImageViewerScreenState.decodeImage(widget.imageBase64);
    }
  }

  @override
  Widget build(BuildContext context) {
    final Uint8List? bytes = _bytes;
    if (bytes == null) {
      return const Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Icon(Icons.broken_image, size: 20),
          SizedBox(width: 6),
          Flexible(child: Text('Could not open image')),
        ],
      );
    }
    final double width =
        (MediaQuery.of(context).size.width * 0.72).clamp(180.0, 320.0);
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: () => Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (BuildContext c) => ImageViewerScreen(
              imageBase64: widget.imageBase64, title: widget.title),
        ),
      ),
      child: Stack(
        children: <Widget>[
          ClipRRect(
            borderRadius: BorderRadius.circular(12),
            child: ConstrainedBox(
              constraints: BoxConstraints(minWidth: width, minHeight: 120),
              child: Image.memory(
                bytes,
                width: width,
                fit: BoxFit.contain,
                cacheWidth: 720,
                errorBuilder: (BuildContext c, Object e, StackTrace? s) =>
                    const Padding(
                  padding: EdgeInsets.all(16),
                  child: Text('Could not open image'),
                ),
              ),
            ),
          ),
          const Positioned(
            right: 6,
            bottom: 6,
            child: DecoratedBox(
              decoration: BoxDecoration(
                  color: Colors.black54,
                  borderRadius: BorderRadius.all(Radius.circular(8))),
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    Icon(Icons.zoom_in, color: Colors.white, size: 16),
                    SizedBox(width: 4),
                    Text('Tap to zoom',
                        style: TextStyle(color: Colors.white, fontSize: 12)),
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
