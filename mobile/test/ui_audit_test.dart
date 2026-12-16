import 'package:digital_you/main.dart';
import 'package:digital_you/screens/conversation_screen.dart';
import 'package:digital_you/screens/home_screen.dart';
import 'package:digital_you/screens/login_screen.dart';
import 'package:digital_you/screens/vault_screen.dart';
import 'package:digital_you/services/api_service.dart';
import 'package:digital_you/widgets/settings_extras.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

void _size(WidgetTester tester, double w, double h) {
  tester.view.physicalSize = Size(w, h);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  testWidgets(
      'Input pill at 320px: attach/mic/send fixed 40dp, no overlap, '
      'multiline safe; camera+wake live in + menu',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(
        <String, Object>{'wake_word_enabled': true});
    _size(tester, 320, 640);
    ApiService.authUsername = 'yasir';
    await tester.pumpWidget(
        const MaterialApp(home: ConversationScreen(embedded: true)));
    await tester.pump(const Duration(milliseconds: 300));

    Rect rectOf(String key) =>
        tester.getRect(find.byKey(ValueKey<String>(key)));
    for (final String key in <String>['chat-attach', 'chat-mic', 'chat-send']) {
      expect(rectOf(key).width, 40, reason: key);
      expect(rectOf(key).height, 40, reason: key);
    }
    expect(rectOf('chat-attach').right <= rectOf('chat-input').left, isTrue);
    expect(rectOf('chat-input').right <= rectOf('chat-mic').left, isTrue);
    expect(rectOf('chat-mic').right <= rectOf('chat-send').left, isTrue);
    expect(rectOf('chat-mic').overlaps(rectOf('chat-send')), isFalse);
    // No camera/wake buttons crowding the pill any more.
    expect(find.byIcon(Icons.photo_camera_outlined), findsNothing);
    expect(find.byIcon(Icons.hearing_outlined), findsNothing);

    // Multiline growth keeps buttons separate and bottom-pinned.
    await tester.enterText(find.byKey(const ValueKey<String>('chat-input')),
        'line one\nline two\nline three\nline four');
    await tester.pump();
    expect(rectOf('chat-mic').overlaps(rectOf('chat-send')), isFalse);
    expect(rectOf('chat-mic').bottom, rectOf('chat-send').bottom);
    expect(tester.takeException(), isNull); // no overflow at 320px

    // + menu sheet holds attach/photo/wake/voice-reply/clear.
    await tester.tap(find.byKey(const ValueKey<String>('chat-attach')));
    await tester.pumpAndSettle();
    expect(find.text('Attach a file'), findsOneWidget);
    expect(find.text('Ask about a photo'), findsOneWidget);
    expect(find.text('Wake word'), findsOneWidget);
    expect(find.text('Voice reply'), findsOneWidget);
    expect(find.text('Clear chat history'), findsOneWidget);
    await tester.tap(find.text('Voice reply'));
    await tester.pumpAndSettle();
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    expect(prefs.getBool('voice_reply'), isFalse);
  });

  testWidgets('Drawer items navigate and back returns to chat',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    _size(tester, 800, 2400);
    ApiService.authUsername = 'yasir';
    await tester
        .pumpWidget(const MaterialApp(home: MainShell(onLoggedOut: _noop)));
    await tester.pump(const Duration(milliseconds: 300));
    // No floating mic overlapping the send button.
    expect(find.byType(FloatingActionButton), findsNothing);

    for (final String label in <String>[
      'Home / status',
      'My Brain',
      'Memory',
      'Research',
      'Learn a video',
      'Server tools',
      'Password vault',
      'Call Digital You',
      'Settings and servers',
    ]) {
      await tester.tap(find.byIcon(Icons.menu));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text(label).last);
      await tester.tap(find.text(label).last);
      // Skeleton shimmer animates forever: pump fixed frames instead
      // of pumpAndSettle.
      for (int i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      expect(find.byIcon(Icons.menu), findsNothing,
          reason: '$label should open its screen');
      await tester.pageBack();
      // Skeleton shimmer animates forever: pump fixed frames instead
      // of pumpAndSettle.
      for (int i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      expect(find.byKey(const ValueKey<String>('chat-send')), findsOneWidget,
          reason: 'back from $label returns to chat');
    }
  });

  testWidgets('Home quick actions navigate standalone (were dead)',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    _size(tester, 800, 3000);
    await tester.pumpWidget(const MaterialApp(home: HomeScreen()));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.ensureVisible(find.text('My Brain'));
    await tester.tap(find.text('My Brain'));
    await tester.pumpAndSettle();
    expect(find.text('My Brain'), findsWidgets);
    expect(find.byType(HomeScreen, skipOffstage: false), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Ask something'));
    await tester.tap(find.text('Ask something'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey<String>('chat-send')), findsOneWidget);
  });

  testWidgets('Login toggles: register mode + show password',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    _size(tester, 800, 2400);
    await tester
        .pumpWidget(const MaterialApp(home: LoginScreen(onLoggedIn: _noop)));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.text('Digital You login'), findsOneWidget);
    await tester.tap(find.byIcon(Icons.visibility));
    await tester.pump();
    expect(find.byIcon(Icons.visibility_off), findsOneWidget);
    await tester.ensureVisible(find.text('New user? Create account'));
    await tester.tap(find.text('New user? Create account'));
    await tester.pump();
    expect(find.text('Create new account'), findsOneWidget);
    expect(find.textContaining('Invite code'), findsOneWidget);
    await tester.tap(find.text('Already have an account? Log in'));
    await tester.pump();
    expect(find.text('Digital You login'), findsOneWidget);
    // Empty submit gives instant feedback, not a silent no-op.
    await tester.ensureVisible(find.text('Login'));
    await tester.tap(find.text('Login'));
    await tester.pump();
    expect(find.textContaining('at least 3 characters'), findsOneWidget);
  });

  testWidgets('Settings extras switches/dropdowns respond instantly',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    _size(tester, 800, 3000);
    await tester.pumpWidget(const MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: SettingsExtras()))));
    await tester.pump(const Duration(milliseconds: 300));
    final Finder wake = find.byType(Switch).first;
    await tester.ensureVisible(wake);
    await tester.tap(wake);
    await tester.pump(const Duration(milliseconds: 200));
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    expect(prefs.getBool('wake_word_enabled'), isTrue);
    expect(find.text('Download offline pack'), findsOneWidget);
    expect(find.text('Check for update'), findsOneWidget);
    expect(find.text('Usage report'), findsOneWidget);
  });

  testWidgets('Vault: setup, add, search, lock, wrong then right unlock',
      (WidgetTester tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    _size(tester, 800, 2400);
    ApiService.authUsername = 'yasir';
    // No fingerprint on this "phone": master-password-only path.
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('plugins.flutter.io/local_auth'),
      (MethodCall call) async => false,
    );
    await tester.pumpWidget(const MaterialApp(home: VaultScreen()));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.text('Create vault'), findsOneWidget);
    // Mismatched confirm is caught.
    await tester.enterText(
        find.byKey(const ValueKey<String>('vault-master')), 'master123');
    await tester.enterText(
        find.byKey(const ValueKey<String>('vault-confirm')), 'master124');
    await tester.tap(find.text('Create vault'));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.textContaining('do not match'), findsOneWidget);
    await tester.enterText(
        find.byKey(const ValueKey<String>('vault-confirm')), 'master123');
    await tester.ensureVisible(find.text('Create vault'));
    await tester.pump();
    await tester.tap(find.widgetWithText(FilledButton, 'Create vault'));
    await tester
        .runAsync(() => Future<void>.delayed(const Duration(seconds: 5)));
    for (int i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    expect(find.byKey(const ValueKey<String>('vault-search')), findsOneWidget);
    // Add entry.
    await tester.tap(find.byIcon(Icons.add));
    await tester.pumpAndSettle();
    await tester.enterText(
        find.widgetWithText(TextField, 'Site / app'), 'Gmail');
    await tester.enterText(find.widgetWithText(TextField, 'Username'), 'yasir');
    await tester.enterText(
        find.widgetWithText(TextField, 'Password'), 'secret1');
    await tester.tap(find.text('Save'));
    await tester
        .runAsync(() => Future<void>.delayed(const Duration(seconds: 5)));
    for (int i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    expect(find.text('Gmail'), findsOneWidget);
    // Search filters.
    await tester.enterText(
        find.byKey(const ValueKey<String>('vault-search')), 'bank');
    await tester.pump();
    expect(find.text('Gmail'), findsNothing);
    await tester.enterText(
        find.byKey(const ValueKey<String>('vault-search')), '');
    await tester.pump();
    expect(find.text('Gmail'), findsOneWidget);
    // Lock, wrong password, right password (data persisted).
    await tester.tap(find.byTooltip('Lock vault'));
    await tester.pump();
    await tester.enterText(
        find.byKey(const ValueKey<String>('vault-master')), 'wrongpass');
    await tester.tap(find.text('Unlock with fingerprint'));
    await tester
        .runAsync(() => Future<void>.delayed(const Duration(seconds: 5)));
    for (int i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    expect(find.textContaining('Wrong master password'), findsOneWidget);
    await tester.enterText(
        find.byKey(const ValueKey<String>('vault-master')), 'master123');
    await tester.tap(find.text('Unlock with fingerprint'));
    await tester
        .runAsync(() => Future<void>.delayed(const Duration(seconds: 5)));
    for (int i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    expect(find.text('Gmail'), findsOneWidget);
  });
}

void _noop() {}
