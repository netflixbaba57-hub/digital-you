import 'package:digital_you/main.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  testWidgets('Home screen shows dashboard title and mic button', (WidgetTester tester) async {
    // The app reads the biometric-lock flag from SharedPreferences on
    // startup; without mock values that call never completes in a
    // widget test and the app stays on its loading spinner.
    SharedPreferences.setMockInitialValues(<String, Object>{});
    // The home screen is a lazily-built ListView taller than the
    // default 800x600 test viewport, so the mic button below the fold
    // would never be built. Use a tall viewport for this test.
    tester.view.physicalSize = const Size(800, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(const DigitalYouApp());
    // Let the startup preference read and the home screen's backend
    // checks (no backend in tests — the test binding answers HTTP
    // with 400) settle.
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(seconds: 6));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Digital You'), findsWidgets);
    expect(find.byIcon(Icons.mic_none), findsOneWidget);
    expect(find.text('Home'), findsOneWidget);
    expect(find.text('Chat'), findsOneWidget);
    expect(find.text('Memory'), findsOneWidget);
  });
}
