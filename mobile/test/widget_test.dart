import 'package:digital_you/main.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('Home screen shows dashboard title and mic button', (WidgetTester tester) async {
    await tester.pumpWidget(const DigitalYouApp());
    expect(find.text('Digital You'), findsWidgets);
    expect(find.byIcon(Icons.mic_none), findsOneWidget);
    expect(find.text('Home'), findsOneWidget);
    expect(find.text('Chat'), findsOneWidget);
    expect(find.text('Memory'), findsOneWidget);
  });
}
