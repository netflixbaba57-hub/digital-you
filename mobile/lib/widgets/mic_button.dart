import 'package:flutter/material.dart';

/// Big round mic button for the home screen. Visual only in Phase 1;
/// real speech recognition (Whisper) is wired in Phase 3.
class MicButton extends StatelessWidget {
  const MicButton({super.key, required this.listening, required this.onPressed});

  final bool listening;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onPressed,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 200),
        width: 120,
        height: 120,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: listening ? Colors.red : Theme.of(context).colorScheme.primary,
          boxShadow: <BoxShadow>[
            BoxShadow(
              color: (listening ? Colors.red : Theme.of(context).colorScheme.primary).withOpacity(0.4),
              blurRadius: listening ? 24 : 12,
              spreadRadius: listening ? 6 : 2,
            ),
          ],
        ),
        child: Icon(listening ? Icons.mic : Icons.mic_none, size: 56, color: Colors.white),
      ),
    );
  }
}
