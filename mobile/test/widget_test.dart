import 'dart:convert';
import 'dart:typed_data';

import 'package:digital_you/main.dart';
import 'package:digital_you/screens/image_viewer_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  imageViewerTests();
  testWidgets('Fresh install shows login page with server list', (WidgetTester tester) async {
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
    // No saved token on a fresh install -> login page lazmi aana chahiye,
    // with the live-IP and LAN server presets to connect to.
    expect(find.text('Digital You login'), findsOneWidget);
    expect(find.text('Server select karo'), findsOneWidget);
    expect(find.text('Live IP (internet)'), findsOneWidget);
    expect(find.text('LAN (ghar/office Wi-Fi)'), findsOneWidget);
    expect(find.text('Login'), findsOneWidget);
  });
}

// v1.2.1: chat image tap -> fullscreen viewer khulta hai.

const String _png1x1 =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=';

void imageViewerTests() {
  testWidgets('Chat image tap opens fullscreen viewer', (WidgetTester tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: Scaffold(body: ChatImage(imageBase64: _png1x1, title: 'Network Diagram'))),
    );
    expect(find.text('Tap: bara karo'), findsOneWidget);
    await tester.tap(find.text('Tap: bara karo'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.byType(ImageViewerScreen), findsOneWidget);
    expect(find.byType(InteractiveViewer), findsOneWidget);
    expect(find.byIcon(Icons.download), findsOneWidget);
    expect(find.byIcon(Icons.share), findsOneWidget);
    // sanity: base64 decodes
    expect(base64Decode(_png1x1), isA<Uint8List>());
  });
}
