import 'package:flutter/material.dart';

/// Connected apps — Phase 7 placeholder. Integrations only ever work through
/// each platform's official permissions; nothing here bypasses that.
class IntegrationsScreen extends StatelessWidget {
  const IntegrationsScreen({super.key});

  static const List<Map<String, String>> _apps = <Map<String, String>>[
    {'name': 'WhatsApp', 'note': 'Official Business Cloud API only (Phase 7)'},
    {'name': 'Gmail', 'note': 'Gmail API with OAuth (Phase 7)'},
    {'name': 'Telegram', 'note': 'Telegram Bot API (Phase 7)'},
    {'name': 'Facebook', 'note': 'Messenger Platform (Phase 7)'},
    {'name': 'Instagram', 'note': 'Official Messaging API (Phase 7)'},
    {'name': 'Snapchat', 'note': 'Approved developer integrations only (Phase 7)'},
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Connected apps')),
      body: ListView.builder(
        itemCount: _apps.length,
        itemBuilder: (BuildContext context, int i) {
          final Map<String, String> app = _apps[i];
          return ListTile(
            leading: const Icon(Icons.hub_outlined),
            title: Text(app['name']!),
            subtitle: Text(app['note']!),
            trailing: const Chip(label: Text('Phase 7')),
          );
        },
      ),
    );
  }
}
