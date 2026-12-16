import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'screens/brain_screen.dart';
import 'screens/conversation_screen.dart';
import 'screens/dictionary_screen.dart';
import 'screens/home_screen.dart';
import 'screens/integrations_screen.dart';
import 'screens/login_screen.dart';
import 'screens/memory_screen.dart';
import 'screens/research_screen.dart';
import 'screens/responder_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/tools_screen.dart';
import 'screens/video_screen.dart';
import 'services/api_service.dart';
import 'services/auth_service.dart';

void main() {
  runApp(const DigitalYouApp());
}

/// Phase 10: when the biometric lock is on (Settings → Security), the
/// app starts on a lock screen and only shows the main shell after a
/// successful fingerprint / face / device-PIN check. If the device
/// cannot authenticate at all, the lock screen offers to continue
/// without the lock instead of stranding the user — see AuthService.
class DigitalYouApp extends StatefulWidget {
  const DigitalYouApp({super.key});

  @override
  State<DigitalYouApp> createState() => _DigitalYouAppState();
}

class _DigitalYouAppState extends State<DigitalYouApp> {
  bool _checking = true;
  bool _locked = false;
  bool _loggedIn = false;
  String _lockNote = '';

  @override
  void initState() {
    super.initState();
    _checkLock();
  }

  Future<void> _checkLock() async {
    bool lockOn = false;
    try {
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      lockOn = prefs.getBool('biometric_lock') ?? false;
    } catch (_) {
      // No stored preference readable (e.g. widget test) — start unlocked.
      lockOn = false;
    }
    await ApiService.loadAuth();
    // Fresh install / no token / expired token -> login page lazmi.
    bool loggedIn = false;
    if (ApiService.authToken != null) {
      loggedIn = await ApiService().validateSession();
    }
    if (!mounted) return;
    setState(() {
      _locked = lockOn;
      _loggedIn = loggedIn;
      _checking = false;
    });
    if (lockOn) await _unlock();
  }

  Future<void> _unlock() async {
    final bool ok = await AuthService.authenticate();
    if (!mounted) return;
    if (ok) {
      setState(() => _locked = false);
    } else {
      setState(() => _lockNote = 'Unlock failed or cancelled — try again, or continue without the lock.');
    }
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Digital You',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: Colors.deepPurple),
        useMaterial3: true,
      ),
      home: _checking
          ? const Scaffold(body: Center(child: CircularProgressIndicator()))
          : _locked
              ? LockScreen(note: _lockNote, onUnlock: _unlock, onSkip: () => setState(() => _locked = false))
              : !_loggedIn
                  ? LoginScreen(onLoggedIn: () => setState(() => _loggedIn = true))
                  : MainShell(onLoggedOut: () => setState(() => _loggedIn = false)),
    );
  }
}

/// Lock screen shown at startup when the biometric lock is on.
class LockScreen extends StatelessWidget {
  const LockScreen({super.key, required this.note, required this.onUnlock, required this.onSkip});

  final String note;
  final VoidCallback onUnlock;
  final VoidCallback onSkip;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              const Icon(Icons.fingerprint, size: 64),
              const SizedBox(height: 16),
              const Text('Digital You is locked', style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold)),
              const SizedBox(height: 8),
              const Text('Unlock with your fingerprint, face, or device PIN to continue.', textAlign: TextAlign.center),
              if (note.isNotEmpty) ...<Widget>[
                const SizedBox(height: 12),
                Text(note, textAlign: TextAlign.center),
              ],
              const SizedBox(height: 24),
              FilledButton.icon(onPressed: onUnlock, icon: const Icon(Icons.fingerprint), label: const Text('Unlock')),
              const SizedBox(height: 8),
              TextButton(onPressed: onSkip, child: const Text('Continue without unlocking')),
            ],
          ),
        ),
      ),
    );
  }
}

class MainShell extends StatefulWidget {
  const MainShell({super.key, required this.onLoggedOut});

  final VoidCallback onLoggedOut;

  @override
  State<MainShell> createState() => _MainShellState();
}

class _MainShellState extends State<MainShell> {
  int _index = 0;

  List<Widget> get _pages => <Widget>[
        HomeScreen(onNavigate: (int i) => setState(() => _index = i)),
        const ConversationScreen(),
        const MemoryScreen(),
        const VideoScreen(),
        const IntegrationsScreen(),
        const ResponderScreen(),
        const ToolsScreen(),
        const BrainScreen(),
        const ResearchScreen(),
        const DictionaryScreen(),
        SettingsScreen(onLoggedOut: widget.onLoggedOut),
      ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: IndexedStack(index: _index, children: _pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (int i) => setState(() => _index = i),
        destinations: const <NavigationDestination>[
          NavigationDestination(icon: Icon(Icons.home_outlined), selectedIcon: Icon(Icons.home), label: 'Home'),
          NavigationDestination(icon: Icon(Icons.chat_bubble_outline), selectedIcon: Icon(Icons.chat_bubble), label: 'Chat'),
          NavigationDestination(icon: Icon(Icons.bookmark_border), selectedIcon: Icon(Icons.bookmark), label: 'Memory'),
          NavigationDestination(icon: Icon(Icons.video_library_outlined), selectedIcon: Icon(Icons.video_library), label: 'Videos'),
          NavigationDestination(icon: Icon(Icons.hub_outlined), selectedIcon: Icon(Icons.hub), label: 'Apps'),
          NavigationDestination(icon: Icon(Icons.mark_email_read_outlined), selectedIcon: Icon(Icons.mark_email_read), label: 'Responder'),
          NavigationDestination(icon: Icon(Icons.build_outlined), selectedIcon: Icon(Icons.build), label: 'Tools'),
          NavigationDestination(icon: Icon(Icons.psychology_outlined), selectedIcon: Icon(Icons.psychology), label: 'Brain'),
          NavigationDestination(icon: Icon(Icons.article_outlined), selectedIcon: Icon(Icons.article), label: 'Research'),
          NavigationDestination(icon: Icon(Icons.menu_book_outlined), selectedIcon: Icon(Icons.menu_book), label: 'Dictionary'),
          NavigationDestination(icon: Icon(Icons.settings_outlined), selectedIcon: Icon(Icons.settings), label: 'Settings'),
        ],
      ),
    );
  }
}
