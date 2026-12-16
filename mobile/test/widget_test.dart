import 'dart:convert';
import 'dart:typed_data';

import 'package:digital_you/main.dart';
import 'package:digital_you/services/api_service.dart';
import 'package:digital_you/screens/home_screen.dart';
import 'package:digital_you/screens/image_viewer_screen.dart';
import 'package:digital_you/widgets/markdown_text.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  imageViewerTests();
  quickActionTests();
  drawerTests();
  markdownTests();
  testWidgets('Fresh install shows login page with server list',
      (WidgetTester tester) async {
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
    // Fresh install must show the login page,
    // with the live-IP and LAN server presets to connect to.
    expect(find.text('Digital You login'), findsOneWidget);
    expect(find.text('Select server'), findsOneWidget);
    expect(find.text('Live IP (internet)'), findsOneWidget);
    expect(find.text('LAN (home/office Wi-Fi)'), findsOneWidget);
    expect(find.text('Login'), findsOneWidget);
  });
}

// Chat image tap opens the fullscreen viewer.

const String _png1x1 =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=';

void imageViewerTests() {
  testWidgets('Chat image tap opens fullscreen viewer',
      (WidgetTester tester) async {
    await tester.pumpWidget(
      const MaterialApp(
          home: Scaffold(
              body: ChatImage(imageBase64: _png1x1, title: 'Network Diagram'))),
    );
    expect(find.text('Tap to zoom'), findsOneWidget);
    await tester.tap(find.text('Tap to zoom'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.byType(ImageViewerScreen), findsOneWidget);
    expect(find.byType(InteractiveViewer), findsOneWidget);
    expect(find.byIcon(Icons.download), findsOneWidget);
    expect(find.byIcon(Icons.share), findsOneWidget);
    // sanity: base64 decodes
    expect(base64Decode(_png1x1), isA<Uint8List>());
  });
}

void quickActionTests() {
  testWidgets('Quick actions navigate', (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    tester.view.physicalSize = const Size(800, 3000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    int? nav;
    await tester.pumpWidget(
        MaterialApp(home: HomeScreen(onNavigate: (int i) => nav = i)));
    await tester.pump(const Duration(milliseconds: 100));
    for (final (String label, int index) in <(String, int)>[
      ('Ask something', 1),
      ('Teach me', 2),
      ('Learn a video', 3),
      ('Link your apps', 4),
      ('Server tools', 6),
    ]) {
      await tester.ensureVisible(find.text(label));
      await tester.tap(find.text(label));
      await tester.pump();
      expect(nav, index, reason: label);
    }
  });
}

void drawerTests() {
  testWidgets('Chat first: hamburger drawer, no bottom nav, back to chat',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    tester.view.physicalSize = const Size(800, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    ApiService.authUsername = 'yasir';
    await tester
        .pumpWidget(const MaterialApp(home: MainShell(onLoggedOut: _noop)));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byType(NavigationBar), findsNothing);
    expect(find.byIcon(Icons.menu), findsOneWidget);
    await tester.tap(find.byIcon(Icons.menu));
    await tester.pumpAndSettle();
    expect(find.text('New chat'), findsWidgets);
    expect(find.text('My Brain'), findsWidgets);
    expect(find.text('Hello, Yasir'), findsOneWidget);
    expect(find.text('Link your apps'), findsOneWidget);
    await tester.tap(find.text('Dictionary').last);
    await tester.pumpAndSettle();
    expect(find.text('Dictionary'), findsWidgets);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byIcon(Icons.menu), findsOneWidget);
    expect(find.text('Hello, Yasir'), findsOneWidget);
  });

  testWidgets('Greeting follows logged-in user, logout clears name',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    ApiService.authUsername = 'ahad';
    await tester
        .pumpWidget(const MaterialApp(home: MainShell(onLoggedOut: _noop)));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.text('Hello, Ahad'), findsOneWidget);
    expect(find.text('Hello, Yasir'), findsNothing);
    await ApiService.clearAuth();
    expect(ApiService.authUsername, isNull);
    expect(ApiService.greetingName, 'there');
  });
}

void _noop() {}

void markdownTests() {
  testWidgets('Markdown answer: heading, list, table, code copy',
      (WidgetTester tester) async {
    await tester.pumpWidget(const MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: MarkdownText(
            '**Summary:** All good.\n\n## Steps\n1. First check\n'
            '2. Then test\n\n- bullet one\n\n'
            '| A | B |\n|---|---|\n| 1 | 2 |\n\n'
            '```\n/ip firewall nat print\n```\n\n'
            'See [docs](https://example.com) now.',
          ),
        ),
      ),
    ));
    expect(find.textContaining('Summary:'), findsOneWidget);
    expect(find.textContaining('Steps'), findsOneWidget);
    expect(find.textContaining('First check'), findsOneWidget);
    expect(find.textContaining('bullet one'), findsOneWidget);
    expect(find.byType(Table), findsOneWidget);
    expect(find.byIcon(Icons.copy), findsOneWidget);
    expect(find.text('docs'), findsOneWidget);
  });
}
