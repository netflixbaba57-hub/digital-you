import 'package:flutter/material.dart';

/// Video learning — Phase 6 placeholder. Deliberately no fake functionality:
/// upload / transcription / summarising arrive in Phase 6.
class VideoScreen extends StatelessWidget {
  const VideoScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Videos')),
      body: const Center(
        child: Padding(
          padding: EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Icon(Icons.video_library_outlined, size: 64),
              SizedBox(height: 16),
              Text('Video learning arrives in Phase 6', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
              SizedBox(height: 8),
              Text(
                'You will be able to upload a video, have it transcribed locally '
                '(Whisper) and summarised by your local AI brain — then ask questions '
                'about it any time. Only content you are authorised to use.',
                textAlign: TextAlign.center,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
