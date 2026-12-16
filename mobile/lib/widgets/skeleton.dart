import 'package:material_ui/material_ui.dart';

/// Instant skeleton placeholder: screens show their shape immediately
/// instead of a blank wait / lonely spinner while the server answers.
class SkeletonList extends StatefulWidget {
  const SkeletonList({super.key, this.rows = 5});
  final int rows;
  @override
  State<SkeletonList> createState() => _SkeletonListState();
}

class _SkeletonListState extends State<SkeletonList>
    with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(
      vsync: this, duration: const Duration(milliseconds: 900))
    ..repeat(reverse: true);
  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final Color base = Theme.of(context).colorScheme.surfaceContainerHighest;
    return AnimatedBuilder(
      animation: _c,
      builder: (BuildContext context, Widget? _) => ListView.builder(
        padding: const EdgeInsets.all(16),
        itemCount: widget.rows,
        itemBuilder: (BuildContext context, int i) => Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Opacity(
            opacity: 0.45 + 0.35 * _c.value,
            child: Row(children: <Widget>[
              Container(
                width: 44,
                height: 44,
                decoration: BoxDecoration(
                    color: base, borderRadius: BorderRadius.circular(12)),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Container(
                          height: 14,
                          width: 140.0 + (i % 3) * 50,
                          decoration: BoxDecoration(
                              color: base,
                              borderRadius: BorderRadius.circular(6))),
                      const SizedBox(height: 8),
                      Container(
                          height: 12,
                          decoration: BoxDecoration(
                              color: base,
                              borderRadius: BorderRadius.circular(6))),
                    ]),
              ),
            ]),
          ),
        ),
      ),
    );
  }
}
