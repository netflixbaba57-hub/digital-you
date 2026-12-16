import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'screens/brain_screen.dart';
import 'screens/home_screen.dart';
import 'screens/admin_screen.dart';
import 'screens/call_screen.dart';
import 'screens/vault_screen.dart';
import 'screens/conversation_screen.dart';
import 'screens/dictionary_screen.dart';
import 'screens/ai_providers_screen.dart';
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

/// Appearance (suggestion 32): theme mode + font size, saved on phone.
final ValueNotifier<({ThemeMode mode, double fontScale})> appearance =
    ValueNotifier<({ThemeMode mode, double fontScale})>(
        (mode: ThemeMode.system, fontScale: 1.0));

Future<void> loadAppearance() async {
  try {
    final SharedPreferences prefs = await SharedPreferences.getInstance();
    final String mode = prefs.getString('theme_mode') ?? 'system';
    appearance.value = (
      mode: mode == 'dark'
          ? ThemeMode.dark
          : mode == 'light'
              ? ThemeMode.light
              : ThemeMode.system,
      fontScale: prefs.getDouble('font_scale') ?? 1.0,
    );
  } catch (_) {}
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
    loadAppearance();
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
    // Fresh install / no token -> login page. With a saved token go
    // straight to chat (no 8s splash wait) and validate in the
    // background; only a rejected token drops back to login.
    final bool loggedIn = ApiService.authToken != null;
    if (loggedIn) {
      ApiService().validateSession().then((bool ok) {
        if (!ok && mounted) setState(() => _loggedIn = false);
      }).catchError((_) {});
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
      setState(() => _lockNote =
          'Unlock failed or cancelled — try again, or continue without the lock.');
    }
  }

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<({ThemeMode mode, double fontScale})>(
      valueListenable: appearance,
      builder: (BuildContext context, ({ThemeMode mode, double fontScale}) look,
          Widget? _) {
        return MaterialApp(
          builder: (BuildContext context, Widget? child) => MediaQuery(
            data: MediaQuery.of(context)
                .copyWith(textScaler: TextScaler.linear(look.fontScale)),
            child: child ?? const SizedBox.shrink(),
          ),
          title: 'Digital You',
          debugShowCheckedModeBanner: false,
          theme: ThemeData(
            colorScheme: ColorScheme.fromSeed(
                seedColor: const Color(0xFF4285F4),
                brightness: Brightness.light),
            useMaterial3: true,
            scaffoldBackgroundColor: const Color(0xFFF8F9FA),
            appBarTheme: const AppBarTheme(
                backgroundColor: Color(0xFFF8F9FA),
                elevation: 0,
                centerTitle: false),
          ),
          darkTheme: ThemeData(
            colorScheme: ColorScheme.fromSeed(
                seedColor: const Color(0xFF4285F4),
                brightness: Brightness.dark),
            useMaterial3: true,
            scaffoldBackgroundColor: const Color(0xFF131314),
            appBarTheme: const AppBarTheme(
                backgroundColor: Color(0xFF131314),
                elevation: 0,
                centerTitle: false),
          ),
          themeMode: look.mode,
          home: _checking
              ? const Scaffold(
                  body: Center(
                      child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: <Widget>[
                      Icon(Icons.smart_toy_outlined, size: 56),
                      SizedBox(height: 16),
                      Text('Digital You',
                          style: TextStyle(
                              fontSize: 22, fontWeight: FontWeight.bold)),
                      SizedBox(height: 16),
                      CircularProgressIndicator(),
                    ])))
              : _locked
                  ? LockScreen(
                      note: _lockNote,
                      onUnlock: _unlock,
                      onSkip: () => setState(() => _locked = false))
                  : !_loggedIn
                      ? LoginScreen(
                          onLoggedIn: () => setState(() => _loggedIn = true))
                      : MainShell(
                          onLoggedOut: () => setState(() => _loggedIn = false)),
        );
      },
    );
  }
}

/// Lock screen shown at startup when the biometric lock is on.
class LockScreen extends StatelessWidget {
  const LockScreen(
      {super.key,
      required this.note,
      required this.onUnlock,
      required this.onSkip});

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
              const Text('Digital You is locked',
                  style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold)),
              const SizedBox(height: 8),
              const Text(
                  'Unlock with your fingerprint, face, or device PIN to continue.',
                  textAlign: TextAlign.center),
              if (note.isNotEmpty) ...<Widget>[
                const SizedBox(height: 12),
                Text(note, textAlign: TextAlign.center),
              ],
              const SizedBox(height: 24),
              FilledButton.icon(
                  onPressed: onUnlock,
                  icon: const Icon(Icons.fingerprint),
                  label: const Text('Unlock')),
              const SizedBox(height: 8),
              TextButton(
                  onPressed: onSkip,
                  child: const Text('Continue without unlocking')),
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

/// Chat-first shell: chat is always the main screen. Everything else
/// lives in the top hamburger drawer; opening a section pushes a page
/// and Back returns to the chat. No bottom navigation.
class _MainShellState extends State<MainShell> {
  final ApiService _api = ApiService();
  bool _makingChat = false;
  List<Map<String, dynamic>> _chats = <Map<String, dynamic>>[];
  int? _conversationId;
  String _chatTitle = 'Digital You';

  @override
  void initState() {
    super.initState();
    _loadChats();
  }

  Future<void> _loadChats() async {
    // Instant drawer: cached chat list first, server refresh after.
    try {
      final SharedPreferences prefs = await SharedPreferences.getInstance();
      final String? cached =
          prefs.getString('chats_${ApiService.authUsername ?? 'user'}');
      if (cached != null && mounted && _chats.isEmpty) {
        final List<Map<String, dynamic>> chats =
            (jsonDecode(cached) as List<dynamic>)
                .map((dynamic e) => Map<String, dynamic>.from(e as Map))
                .toList();
        setState(() {
          _chats = chats;
          if (_conversationId == null && chats.isNotEmpty) {
            _conversationId = (chats.first['id'] as num).toInt();
            _chatTitle = chats.first['title'] as String? ?? 'Digital You';
          }
        });
      }
    } catch (_) {}
    try {
      final List<Map<String, dynamic>> chats = await _api.listConversations();
      try {
        final SharedPreferences prefs = await SharedPreferences.getInstance();
        await prefs.setString(
            'chats_${ApiService.authUsername ?? 'user'}', jsonEncode(chats));
      } catch (_) {}
      if (!mounted) return;
      setState(() {
        _chats = chats;
        if (_conversationId == null && chats.isNotEmpty) {
          _conversationId = (chats.first['id'] as num).toInt();
          _chatTitle = chats.first['title'] as String? ?? 'Digital You';
        }
      });
    } catch (_) {
      // Offline / old backend: single chat still works.
    }
  }

  Future<void> _newChat() async {
    if (_makingChat) return; // double tap must not make two chats
    setState(() => _makingChat = true);
    try {
      final Map<String, dynamic> chat = await _api.createConversation();
      if (!mounted) return;
      setState(() {
        _conversationId = (chat['id'] as num).toInt();
        _chatTitle = chat['title'] as String? ?? 'New chat';
      });
      await _loadChats();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text('Could not make a new chat: $e')));
      }
    } finally {
      if (mounted) setState(() => _makingChat = false);
    }
  }

  Future<void> _renameChat(Map<String, dynamic> chat) async {
    final TextEditingController controller =
        TextEditingController(text: chat['title'] as String? ?? '');
    final String? title = await showDialog<String>(
      context: context,
      builder: (BuildContext context) => AlertDialog(
        title: const Text('Rename chat'),
        content: TextField(controller: controller, autofocus: true),
        actions: <Widget>[
          TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.pop(context, controller.text.trim()),
              child: const Text('Save')),
        ],
      ),
    );
    if (title == null || title.isEmpty) return;
    try {
      await _api.renameConversation((chat['id'] as num).toInt(), title);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Could not rename chat: $e')));
      }
      return;
    }
    if (_conversationId == (chat['id'] as num).toInt()) {
      setState(() => _chatTitle = title);
    }
    await _loadChats();
  }

  Future<void> _deleteChat(Map<String, dynamic> chat) async {
    final int id = (chat['id'] as num).toInt();
    final bool? yes = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => AlertDialog(
        title: const Text('Delete this chat?'),
        content: Text(
            '"${chat['title'] ?? 'Chat'}" will be deleted. Memories stay.'),
        actions: <Widget>[
          TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Delete')),
        ],
      ),
    );
    if (yes != true) return;
    try {
      await _api.deleteConversation(id);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Could not delete chat: $e')));
      }
      return;
    }
    if (_conversationId == id) {
      setState(() {
        _conversationId = null;
        _chatTitle = 'Digital You';
      });
    }
    await _loadChats();
  }

  void _open(Widget page) {
    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => page));
  }

  Widget _item(IconData icon, String label, Widget page) {
    return ListTile(
      leading: Icon(icon),
      title: Text(label),
      onTap: () {
        Navigator.pop(context); // close drawer
        _open(page); // Back returns to chat
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(_chatTitle),
        actions: <Widget>[
          IconButton(
            icon: _makingChat
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.add_comment_outlined),
            tooltip: 'New chat',
            onPressed: _makingChat ? null : _newChat,
          ),
          Padding(
            padding: const EdgeInsets.only(right: 12),
            child: Tooltip(
              message: 'Settings and servers',
              child: InkWell(
                customBorder: const CircleBorder(),
                onTap: () =>
                    _open(SettingsScreen(onLoggedOut: widget.onLoggedOut)),
                child: CircleAvatar(
                  radius: 16,
                  child: Text(
                      (ApiService.authUsername?.trim().isNotEmpty ?? false)
                          ? ApiService.authUsername!.trim()[0].toUpperCase()
                          : 'Y'),
                ),
              ),
            ),
          ),
        ],
      ),
      drawer: Drawer(
        child: SafeArea(
          child: ListView(
            children: <Widget>[
              ListTile(
                leading: const Icon(Icons.smart_toy_outlined),
                title: const Text('Digital You'),
                subtitle: Text(ApiService.authUsername ?? ''),
              ),
              const Divider(),
              ListTile(
                leading: const Icon(Icons.add),
                title: const Text('New chat'),
                onTap: () {
                  Navigator.pop(context);
                  _newChat();
                },
              ),
              const Padding(
                padding: EdgeInsets.fromLTRB(16, 8, 16, 4),
                child: Text('My chats',
                    style: TextStyle(fontWeight: FontWeight.bold)),
              ),
              if (_chats.isEmpty) const ListTile(title: Text('No chats yet')),
              ..._chats.map((Map<String, dynamic> chat) {
                final int id = (chat['id'] as num).toInt();
                return ListTile(
                  leading: const Icon(Icons.chat_bubble_outline),
                  title: Text(chat['title'] as String? ?? 'Chat',
                      maxLines: 1, overflow: TextOverflow.ellipsis),
                  selected: id == _conversationId,
                  onTap: () {
                    setState(() {
                      _conversationId = id;
                      _chatTitle = chat['title'] as String? ?? 'Digital You';
                    });
                    Navigator.pop(context);
                  },
                  trailing: PopupMenuButton<String>(
                    onSelected: (String v) {
                      if (v == 'rename') _renameChat(chat);
                      if (v == 'delete') _deleteChat(chat);
                    },
                    itemBuilder: (_) => const <PopupMenuEntry<String>>[
                      PopupMenuItem<String>(
                          value: 'rename', child: Text('Rename')),
                      PopupMenuItem<String>(
                          value: 'delete', child: Text('Delete')),
                    ],
                  ),
                );
              }),
              const Divider(),
              _item(Icons.home_outlined, 'Home / status', const HomeScreen()),
              if ((ApiService.authUsername ?? '').toLowerCase() == 'yasir')
                _item(Icons.admin_panel_settings_outlined, 'Admin — training',
                    const AdminScreen()),
              _item(
                  Icons.call_outlined, 'Call Digital You', const CallScreen()),
              _item(Icons.lock_outline, 'Password vault', const VaultScreen()),
              _item(Icons.psychology_outlined, 'My Brain', const BrainScreen()),
              _item(Icons.bookmark_border, 'Memory', const MemoryScreen()),
              _item(Icons.article_outlined, 'Research', const ResearchScreen()),
              _item(Icons.menu_book_outlined, 'Dictionary',
                  const DictionaryScreen()),
              _item(Icons.video_library_outlined, 'Learn a video',
                  const VideoScreen()),
              _item(Icons.hub_outlined, 'Link your apps',
                  const IntegrationsScreen()),
              _item(Icons.auto_awesome_outlined, 'Choose your AI',
                  const AiProvidersScreen()),
              _item(Icons.mark_email_read_outlined, 'Responder',
                  const ResponderScreen()),
              _item(Icons.build_outlined, 'Server tools', const ToolsScreen()),
              _item(Icons.settings_outlined, 'Settings and servers',
                  SettingsScreen(onLoggedOut: widget.onLoggedOut)),
              ListTile(
                leading: const Icon(Icons.logout),
                title: const Text('Logout'),
                onTap: () async {
                  Navigator.pop(context);
                  await ApiService().logout();
                  if (mounted) widget.onLoggedOut();
                },
              ),
            ],
          ),
        ),
      ),
      // No floating mic button: it sat on top of the chat send
      // button. Call mode is in the drawer ('Call Digital You').
      body: ConversationScreen(
        key: ValueKey<int?>(_conversationId),
        conversationId: _conversationId,
        embedded: true,
      ),
    );
  }
}
