import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:image_picker/image_picker.dart';

import '../services/api_service.dart';
import '../widgets/skeleton.dart';

/// Video learning — Phase 6.
///
/// Upload a video from the phone's gallery (only videos the user owns /
/// is authorised to use — the app never downloads online videos), see
/// the backend transcribe + summarise it locally, then ask questions
/// about it. A video whose processing failed shows its honest reason
/// instead of a fake transcript.
class VideoScreen extends StatefulWidget {
  const VideoScreen({super.key});

  @override
  State<VideoScreen> createState() => _VideoScreenState();
}

class _VideoScreenState extends State<VideoScreen> {
  final ApiService _api = ApiService();
  final ImagePicker _picker = ImagePicker();
  List<VideoItem> _videos = <VideoItem>[];
  bool _loading = true;
  bool _uploading = false;
  Timer? _poll;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  void _startPolling() {
    _poll?.cancel();
    _poll = Timer.periodic(const Duration(seconds: 3), (Timer t) async {
      await _load(silent: true);
      if (!_videos.any((VideoItem v) => !v.isDone && !v.isFailed)) t.cancel();
    });
  }

  Future<void> _load({bool silent = false}) async {
    // Silent while polling: no skeleton flash every 3 seconds.
    if (mounted && !silent && _videos.isEmpty) {
      setState(() => _loading = true);
    }
    try {
      final videos = await _api.listVideos();
      if (mounted) setState(() => _videos = videos);
      // Keep updating a video that is still learning, even when this
      // screen was reopened after the upload.
      if (videos.any((VideoItem v) => !v.isDone && !v.isFailed) &&
          (_poll == null || !_poll!.isActive)) {
        _startPolling();
      }
    } catch (e) {
      if (mounted && !silent) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Could not load videos: $e')));
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _upload() async {
    XFile? picked;
    try {
      picked = await _picker.pickVideo(source: ImageSource.gallery);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text('Could not open the gallery: $e')));
      }
      return;
    }
    if (!mounted) return;
    if (picked == null) return;
    final String suggestedTitle =
        picked.name.split('.').first.replaceAll(RegExp(r'[_-]+'), ' ');
    final titleController = TextEditingController(text: suggestedTitle);
    final String? title = await showDialog<String>(
      context: context,
      builder: (BuildContext context) => AlertDialog(
        title: const Text('Learn this video'),
        content: TextField(
          controller: titleController,
          decoration: const InputDecoration(
              labelText: 'Title', border: OutlineInputBorder()),
        ),
        actions: <Widget>[
          TextButton(
              onPressed: () => Navigator.of(context).pop(null),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () =>
                  Navigator.of(context).pop(titleController.text.trim()),
              child: const Text('Upload')),
        ],
      ),
    );
    titleController.dispose();
    if (title == null) return;
    setState(() => _uploading = true);
    try {
      final VideoItem video = await _api.uploadVideo(picked.path,
          title: title.isEmpty ? null : title);
      await _load();
      if (!video.isDone && !video.isFailed) _startPolling();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              video.isDone
                  ? 'Learned "${video.title}" — you can ask about it now.'
                  : video.isFailed
                      ? 'Could not learn "${video.title}": ${video.error ?? 'unknown error'}'
                      : '"${video.title}" is learning in the background. This page will update automatically.',
            ),
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Upload failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Color _statusColor(String status) {
    switch (status) {
      case 'done':
        return Colors.green;
      case 'failed':
        return Colors.red;
      default:
        return Colors.amber;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Videos'),
        actions: <Widget>[
          IconButton(icon: const Icon(Icons.refresh), onPressed: _load),
        ],
      ),
      body: Column(
        children: <Widget>[
          const Padding(
            padding: EdgeInsets.fromLTRB(16, 8, 16, 0),
            child: Text(
              'Upload a video you own and I will learn it — transcript, summary and key points, stored locally. Ask about it any time, even after restarting the app.',
              textAlign: TextAlign.center,
            ),
          ),
          if (_videos.any((VideoItem v) => !v.isDone && !v.isFailed))
            const Padding(
              padding: EdgeInsets.all(8),
              child: Row(children: <Widget>[
                SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2)),
                SizedBox(width: 8),
                Expanded(
                    child:
                        Text('Learning video in the background… please wait.')),
              ]),
            ),
          Expanded(
            child: _loading
                ? const SkeletonList()
                : _videos.isEmpty
                    ? const Center(
                        child: Padding(
                          padding: EdgeInsets.all(24),
                          child: Text(
                              'No videos learned yet. Tap + below to upload one.',
                              textAlign: TextAlign.center),
                        ),
                      )
                    : ListView.builder(
                        padding: const EdgeInsets.only(bottom: 88),
                        itemCount: _videos.length,
                        itemBuilder: (BuildContext context, int i) {
                          final VideoItem video = _videos[i];
                          final String subtitle = <String>[
                            video.status,
                            if (video.durationLabel.isNotEmpty)
                              video.durationLabel,
                            if (video.sizeLabel.isNotEmpty) video.sizeLabel,
                            if (video.isFailed && video.error != null)
                              video.error!,
                          ].join(' • ');
                          return ListTile(
                            leading: Icon(
                              video.isDone
                                  ? Icons.video_library
                                  : video.isFailed
                                      ? Icons.error_outline
                                      : Icons.hourglass_top,
                              color: _statusColor(video.status),
                            ),
                            title: Text(video.title),
                            subtitle: Text(subtitle,
                                maxLines: 2, overflow: TextOverflow.ellipsis),
                            trailing: IconButton(
                              icon: const Icon(Icons.delete_outline),
                              tooltip: 'Delete video',
                              onPressed: () async {
                                final bool? yes = await showDialog<bool>(
                                  context: context,
                                  builder: (BuildContext ctx) => AlertDialog(
                                    title: const Text('Delete this video?'),
                                    content: Text(
                                        '"${video.title}" and what was learned from it will be deleted.'),
                                    actions: <Widget>[
                                      TextButton(
                                          onPressed: () =>
                                              Navigator.pop(ctx, false),
                                          child: const Text('Cancel')),
                                      FilledButton(
                                          onPressed: () =>
                                              Navigator.pop(ctx, true),
                                          child: const Text('Delete')),
                                    ],
                                  ),
                                );
                                if (yes != true) return;
                                try {
                                  await _api.deleteVideo(video.id);
                                  await _load();
                                } catch (e) {
                                  if (context.mounted) {
                                    ScaffoldMessenger.of(context).showSnackBar(
                                        SnackBar(
                                            content: Text(
                                                'Could not delete video: $e')));
                                  }
                                }
                              },
                            ),
                            onTap: () async {
                              await Navigator.of(context).push(
                                MaterialPageRoute<void>(
                                  builder: (BuildContext context) =>
                                      _VideoDetailPage(videoId: video.id),
                                ),
                              );
                              await _load();
                            },
                          );
                        },
                      ),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _uploading ? null : _upload,
        icon: _uploading
            ? const SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(strokeWidth: 2))
            : const Icon(Icons.upload),
        label: Text(_uploading ? 'Uploading…' : 'Upload video'),
      ),
    );
  }
}

/// Detail page for one learned video: summary, key points, notes,
/// full transcript, and an ask-a-question box about that video.
class _VideoDetailPage extends StatefulWidget {
  const _VideoDetailPage({required this.videoId});

  final int videoId;

  @override
  State<_VideoDetailPage> createState() => _VideoDetailPageState();
}

class _VideoDetailPageState extends State<_VideoDetailPage> {
  final ApiService _api = ApiService();
  final TextEditingController _askController = TextEditingController();
  VideoItem? _video;
  String? _answer;
  bool _loading = true;
  bool _asking = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final video = await _api.getVideo(widget.videoId);
      if (mounted) setState(() => _video = video);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Could not load video: $e')));
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _ask() async {
    final String question = _askController.text.trim();
    if (question.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Write a question first.')));
      return;
    }
    if (_video == null) return;
    setState(() => _asking = true);
    try {
      final String reply = await _api.askVideo(_video!.id, question);
      if (mounted) setState(() => _answer = reply);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Could not ask: $e')));
      }
    } finally {
      if (mounted) setState(() => _asking = false);
    }
  }

  @override
  void dispose() {
    _askController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final VideoItem? video = _video;
    return Scaffold(
      appBar: AppBar(title: Text(video?.title ?? 'Video'), actions: <Widget>[
        IconButton(
            icon: const Icon(Icons.refresh),
            tooltip: 'Refresh status',
            onPressed: _load),
      ]),
      body: _loading
          ? const SkeletonList()
          : video == null
              ? const Center(child: Text('Video not found.'))
              : ListView(
                  padding: const EdgeInsets.all(16),
                  children: <Widget>[
                    Text('Status: ${video.status}',
                        style: const TextStyle(fontWeight: FontWeight.bold)),
                    if (video.isFailed && video.error != null) ...<Widget>[
                      const SizedBox(height: 8),
                      Text('Could not learn this video: ${video.error}'),
                    ],
                    if (video.summary != null &&
                        video.summary!.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 16),
                      const Text('Summary',
                          style: TextStyle(
                              fontSize: 18, fontWeight: FontWeight.bold)),
                      const SizedBox(height: 4),
                      Text(video.summary!),
                    ],
                    if (video.keyPoints.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 16),
                      const Text('Key points',
                          style: TextStyle(
                              fontSize: 18, fontWeight: FontWeight.bold)),
                      const SizedBox(height: 4),
                      ...video.keyPoints.map((String p) => Padding(
                            padding: const EdgeInsets.only(bottom: 4),
                            child: Text('• $p'),
                          )),
                    ],
                    if (video.notes.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 16),
                      const Text('Topics',
                          style: TextStyle(
                              fontSize: 18, fontWeight: FontWeight.bold)),
                      const SizedBox(height: 4),
                      Text(video.notes.join(', ')),
                    ],
                    if (video.isDone) ...<Widget>[
                      const SizedBox(height: 16),
                      const Text('Ask about this video',
                          style: TextStyle(
                              fontSize: 18, fontWeight: FontWeight.bold)),
                      const SizedBox(height: 8),
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: TextField(
                              controller: _askController,
                              decoration: const InputDecoration(
                                hintText:
                                    'e.g. What were the three strategies?',
                                border: OutlineInputBorder(),
                              ),
                              onSubmitted: (_) => _ask(),
                            ),
                          ),
                          const SizedBox(width: 8),
                          IconButton.filled(
                            icon: _asking
                                ? const SizedBox(
                                    width: 18,
                                    height: 18,
                                    child: CircularProgressIndicator(
                                        strokeWidth: 2))
                                : const Icon(Icons.send),
                            onPressed: _asking ? null : _ask,
                          ),
                        ],
                      ),
                      if (_answer != null) ...<Widget>[
                        const SizedBox(height: 12),
                        Container(
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            border: Border.all(
                                color: Theme.of(context).dividerColor),
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Text(_answer!),
                        ),
                      ],
                    ],
                    if (video.transcript != null &&
                        video.transcript!.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 16),
                      const Text('Transcript',
                          style: TextStyle(
                              fontSize: 18, fontWeight: FontWeight.bold)),
                      const SizedBox(height: 4),
                      Text(video.transcript!),
                    ],
                  ],
                ),
    );
  }
}
