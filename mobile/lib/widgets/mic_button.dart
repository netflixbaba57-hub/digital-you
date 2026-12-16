import 'package:material_ui/material_ui.dart';

/// Big round mic button for the home screen. Phase 3 wires it to real
/// speech recording (Whisper on the backend); the parent screen owns the
/// recording state and shows listening / transcript feedback.
class MicButton extends StatelessWidget {
  const MicButton(
      {super.key, required this.listening, required this.onPressed});

  final bool listening;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: listening ? 'Stop recording' : 'Tap to talk',
      child: GestureDetector(
        onTap: onPressed,
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 200),
          width: 120,
          height: 120,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color:
                listening ? Colors.red : Theme.of(context).colorScheme.primary,
            boxShadow: <BoxShadow>[
              BoxShadow(
                color: (listening
                        ? Colors.red
                        : Theme.of(context).colorScheme.primary)
                    .withValues(alpha: 0.4),
                blurRadius: listening ? 24 : 12,
                spreadRadius: listening ? 6 : 2,
              ),
            ],
          ),
          child: Icon(listening ? Icons.mic : Icons.mic_none,
              size: 56, color: Colors.white),
        ),
      ),
    );
  }
}
