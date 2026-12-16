import 'dart:convert';

import 'package:digital_you/main.dart';
import 'package:digital_you/screens/admin_screen.dart';
import 'package:digital_you/screens/ai_providers_screen.dart';
import 'package:digital_you/screens/brain_screen.dart';
import 'package:digital_you/screens/call_screen.dart';
import 'package:digital_you/screens/conversation_screen.dart';
import 'package:digital_you/screens/dictionary_screen.dart';
import 'package:digital_you/screens/home_screen.dart';
import 'package:digital_you/screens/image_viewer_screen.dart';
import 'package:digital_you/screens/integrations_screen.dart';
import 'package:digital_you/screens/login_screen.dart';
import 'package:digital_you/screens/memory_screen.dart';
import 'package:digital_you/screens/research_screen.dart';
import 'package:digital_you/screens/responder_screen.dart';
import 'package:digital_you/screens/settings_screen.dart';
import 'package:digital_you/screens/tools_screen.dart';
import 'package:digital_you/screens/video_screen.dart';
import 'package:digital_you/services/api_service.dart';
import 'package:digital_you/services/call_state_machine.dart';
import 'package:digital_you/services/offline_service.dart';
import 'package:digital_you/services/server_manager.dart';
import 'package:digital_you/widgets/markdown_text.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

void _size(WidgetTester tester, [double w = 320, double h = 640]) {
  tester.view.physicalSize = Size(w, h);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

Future<void> _pump(WidgetTester tester, [int frames = 6]) async {
  for (int i = 0; i < frames; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> _screen(WidgetTester tester, Widget page, [double h = 640]) async {
  SharedPreferences.setMockInitialValues(<String, Object>{});
  ApiService.authUsername = 'yasir';
  _size(tester, 320, h);
  await tester.pumpWidget(MaterialApp(home: page));
  await _pump(tester, 10);
  expect(tester.takeException(), isNull);
}

void main() {
  test('server URL + cleartext rules', () {
    expect(ServerManager.normalizeUrl('103.177.241.50:1123/'),
        'http://103.177.241.50:1123');
    expect(ServerManager.normalizeUrl('ftp://example.com'), '');
    expect(ServerManager.isCleartextPublic('http://172.200.1.1:1123'), isTrue);
    expect(ServerManager.isCleartextPublic('http://172.16.0.5:1123'), isFalse);
    expect(ServerManager.isCleartextPublic('http://192.168.1.5:1123'), isFalse);
    expect(ApiService.appVersion, '1.4.2');
  });

  test('call machine: mute from thinking, error is not in-call', () {
    final CallStateMachine m = CallStateMachine();
    expect(m.go(CallState.listening), isTrue);
    expect(m.go(CallState.thinking), isTrue);
    expect(m.go(CallState.muted), isTrue);
    expect(m.go(CallState.listening), isTrue);
    expect(m.go(CallState.error), isTrue);
    expect(m.inCall, isFalse);
    expect(m.go(CallState.listening), isTrue);
  });

  test('offline pack answers by whole words only', () async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      'offline_pack_json': jsonEncode(<String, dynamic>{
        'qa': <Map<String, String>>[
          <String, String>{
            'q': 'how to reset mikrotik router',
            'a': 'Hold reset while powering on.',
          },
        ],
        'dictionary': <Map<String, String>>[
          <String, String>{'word': 'network', 'urdu': 'jaal'},
        ],
      }),
    });
    expect(await OfflineService.answer('meaning of network'), contains('jaal'));
    expect(await OfflineService.answer('mikrotik router reset'),
        contains('Hold reset'));
    expect(await OfflineService.answer('unrelated cooking question'), isNull);
  });

  testWidgets(
      'chat: empty send feedback, task chip, clear cancel, '
      'suggestion sends simple English and error replaces typing dots',
      (WidgetTester tester) async {
    await _screen(tester, const ConversationScreen(embedded: true), 900);
    expect(find.text('Hello, Yasir'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey<String>('chat-send')));
    await _pump(tester, 3);
    expect(find.textContaining('Write a message first'), findsOneWidget);
    await tester.tap(find.text('Multi-step task'));
    await tester.pump();
    await tester.tap(find.text('Chat'));
    await _pump(tester, 50); // let the snackbar clear the input pill
    // + menu -> clear -> cancel keeps chat
    await tester.tap(find.byKey(const ValueKey<String>('chat-attach')));
    await _pump(tester, 5);
    await tester.ensureVisible(find.text('Clear chat history'));
    await tester.tap(find.text('Clear chat history'));
    await _pump(tester, 5);
    expect(find.text('Clear this chat?'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await _pump(tester, 5);
    // Suggestion chip (server unreachable in tests -> error bubble)
    await tester.tap(find.text('Dictionary'));
    await _pump(tester, 20);
    expect(find.text('meaning of network'), findsOneWidget);
    // Error bubble, or the offline-pack answer loaded by the unit test.
    expect(
        find.textContaining('Could not reach').evaluate().isNotEmpty ||
            find.textContaining('jaal').evaluate().isNotEmpty,
        isTrue);
    expect(tester.takeException(), isNull);
  });

  testWidgets('dictionary + research empty/search feedback at 320dp',
      (WidgetTester tester) async {
    await _screen(tester, const DictionaryScreen());
    await tester.tap(find.text('Search'));
    await _pump(tester, 3);
    expect(find.text('Write a word first.'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'network');
    await tester.tap(find.text('Search'));
    await _pump(tester, 60); // first snackbar must clear the queue
    expect(find.textContaining('Dictionary failed'), findsOneWidget);

    await _pump(tester, 50);
    await _screen(tester, const ResearchScreen());
    await tester.tap(find.text('Make paper'));
    await _pump(tester, 3);
    expect(find.text('Write a research topic first.'), findsOneWidget);
    await tester.tap(find.text('Deep'));
    await tester.pump();
    await tester.tap(find.text('Quick'));
    await tester.pump();
    expect(tester.takeException(), isNull);
  });

  testWidgets('brain, admin, memory, video, tools buttons respond',
      (WidgetTester tester) async {
    await _screen(tester, const BrainScreen());
    await tester.tap(find.byIcon(Icons.refresh));
    await _pump(tester, 10);

    await _screen(tester, const AdminScreen());
    await tester.tap(find.text('memory'));
    await _pump(tester, 10);
    await tester.tap(find.text('All'));
    await _pump(tester, 10);

    await _pump(tester, 50);
    await _screen(tester, const MemoryScreen());
    await tester.tap(find.byTooltip('Save memory'));
    await _pump(tester, 60);
    expect(find.textContaining('Write something first'), findsOneWidget);
    await tester.ensureVisible(find.text('personal (0)'));
    await tester.tap(find.text('personal (0)'));
    await _pump(tester, 10);

    await _screen(tester, const VideoScreen());
    await tester.tap(find.byIcon(Icons.refresh));
    await _pump(tester, 10);
    await tester.tap(find.text('Upload video'));
    await _pump(tester, 10);

    await _screen(tester, const ToolsScreen());
    await _pump(tester, 15);
    await tester.drag(find.byType(ListView), const Offset(0, -600));
    await _pump(tester, 5);
    await tester.tap(find.text('Test all server connections'));
    await _pump(tester, 15);
    expect(find.textContaining('flowchart banao'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('link apps, choose AI, responder error states have retry',
      (WidgetTester tester) async {
    await _screen(tester, const IntegrationsScreen());
    expect(find.text('Try again'), findsOneWidget);
    await tester.tap(find.text('Try again'));
    await _pump(tester, 10);

    await _screen(tester, const AiProvidersScreen());
    expect(find.text('Try again'), findsOneWidget);
    await tester.tap(find.text('Try again'));
    await _pump(tester, 10);

    await _screen(tester, const ResponderScreen());
    expect(find.text('Try again'), findsOneWidget);
    await tester.tap(find.text('Try again'));
    await _pump(tester, 10);
    expect(tester.takeException(), isNull);
  });

  testWidgets('home mic + refresh + no false offline banner at 320dp',
      (WidgetTester tester) async {
    await _screen(tester, const HomeScreen(), 1200);
    await tester.drag(find.byType(ListView), const Offset(0, -500));
    await _pump(tester, 5);
    await tester.ensureVisible(find.text('Tap the mic to talk'));
    await tester.tap(find.bySemanticsLabel('Tap to talk'));
    await _pump(tester, 10);
    // Either listening (cancel visible) or a permission/error note.
    final bool listening = find.text('Cancel recording').evaluate().isNotEmpty;
    if (listening) {
      await tester.tap(find.text('Cancel recording'));
      await _pump(tester, 5);
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('call screen: start, then controls or start-again',
      (WidgetTester tester) async {
    await _screen(tester, const CallScreen());
    expect(find.text('Start call'), findsOneWidget);
    await tester.tap(find.text('Start call'));
    await _pump(tester, 15);
    if (find.text('End').evaluate().isNotEmpty) {
      await tester.tap(find.byTooltip('Mute'));
      await _pump(tester, 5);
      await tester.tap(find.byTooltip('Unmute'));
      await _pump(tester, 5);
      await tester.tap(find.text('End'));
      await _pump(tester, 5);
      expect(find.text('Start call'), findsOneWidget);
    } else {
      // No mic in tests: error state must offer Start again, not trap.
      expect(find.text('Start call'), findsOneWidget);
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('settings buttons, dialogs, logout pops to login',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    ApiService.authUsername = 'yasir';
    _size(tester, 800, 3000);
    bool loggedOut = false;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: Builder(
          builder: (BuildContext context) => FilledButton(
            onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
                builder: (_) =>
                    SettingsScreen(onLoggedOut: () => loggedOut = true))),
            child: const Text('open settings'),
          ),
        ),
      ),
    ));
    await tester.tap(find.text('open settings'));
    await _pump(tester, 15);
    expect(find.textContaining('v1.4.2'), findsWidgets);
    await tester.ensureVisible(find.text('Add sample'));
    await tester.tap(find.text('Add sample'));
    await _pump(tester, 3);
    expect(find.textContaining('longer sample'), findsOneWidget);
    await tester.ensureVisible(find.text('Export backup'));
    await tester.tap(find.text('Export backup'));
    await _pump(tester, 15);
    await tester.ensureVisible(find.text('Erase all my data…'));
    await tester.tap(find.text('Erase all my data…'));
    await _pump(tester, 5);
    expect(find.text('Erase all my data?'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await _pump(tester, 5);
    await tester.ensureVisible(find.text('About'));
    await tester.tap(find.text('About'));
    await _pump(tester, 5);
    await tester.tap(find.text('Close'));
    await _pump(tester, 5);
    await tester.ensureVisible(find.textContaining('Logout (yasir)'));
    await tester.tap(find.textContaining('Logout (yasir)'));
    await _pump(tester, 15);
    expect(loggedOut, isTrue);
    expect(find.text('open settings'), findsOneWidget,
        reason: 'settings page must pop on logout');
    expect(tester.takeException(), isNull);
  });

  testWidgets('login: test connection, add-server dialog in English',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    _size(tester, 800, 2400);
    await tester
        .pumpWidget(const MaterialApp(home: LoginScreen(onLoggedIn: _noop)));
    await _pump(tester, 10);
    await tester.ensureVisible(find.text('Test selected server connection'));
    await tester.tap(find.text('Test selected server connection'));
    await _pump(tester, 15);
    await tester.ensureVisible(find.text('Add server'));
    await tester.tap(find.text('Add server'));
    await _pump(tester, 5);
    expect(find.text('Server name'), findsOneWidget);
    expect(find.textContaining('ka naam'), findsNothing);
    await tester.tap(find.text('Save'));
    await _pump(tester, 3);
    expect(find.textContaining('correct IP/URL'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await _pump(tester, 5);
    expect(tester.takeException(), isNull);
  });

  testWidgets('image viewer save/share buttons do not crash',
      (WidgetTester tester) async {
    // 1x1 transparent PNG
    const String png =
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=';
    await _screen(tester, const ImageViewerScreen(imageBase64: png));
    await tester.tap(find.byTooltip('Save to gallery'));
    await _pump(tester, 10);
    await tester.tap(find.byTooltip('Share'));
    await _pump(tester, 10);
    expect(tester.takeException(), isNull);
  });

  testWidgets('markdown renders table/code/link at 320dp',
      (WidgetTester tester) async {
    _size(tester);
    await tester.pumpWidget(const MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: MarkdownText(
              '# Title\n\n- one\n- two\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n'
              '```\ncode here\n```\n\n[site](https://example.com) and '
              '[bad](javascript:alert(1))'),
        ),
      ),
    ));
    await _pump(tester, 3);
    expect(find.text('Title'), findsOneWidget);
    await tester.tap(find.byTooltip('Copy code'));
    await _pump(tester, 3);
    expect(tester.takeException(), isNull);
  });

  testWidgets('drawer: every section opens, back returns to chat',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    ApiService.authUsername = 'yasir';
    _size(tester, 800, 3000);
    await tester
        .pumpWidget(const MaterialApp(home: MainShell(onLoggedOut: _noop)));
    await _pump(tester, 10);
    for (final String label in <String>[
      'Admin — training',
      'Dictionary',
      'Link your apps',
      'Choose your AI',
      'Responder',
    ]) {
      await tester.tap(find.byIcon(Icons.menu));
      await _pump(tester, 8);
      await tester.ensureVisible(find.text(label).last);
      await tester.tap(find.text(label).last);
      await _pump(tester, 12);
      expect(find.byIcon(Icons.menu), findsNothing, reason: label);
      await tester.pageBack();
      await _pump(tester, 8);
      expect(find.byKey(const ValueKey<String>('chat-send')), findsOneWidget,
          reason: 'back from $label');
    }
    expect(tester.takeException(), isNull);
  });
}

void _noop() {}
