import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../services/api_service.dart';

/// Settings — backend URL, security notes. Biometrics / encryption: Phase 10.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final TextEditingController _urlController = TextEditingController();
  final TextEditingController _sampleController = TextEditingController();
  String _saved = '';
  PersonalityProfile _profile = PersonalityProfile.empty();
  String _profileNote = 'Loading personality…';
  String _styleResult = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    final url = prefs.getString(ApiService.backendUrlKey) ?? ApiService.defaultBaseUrl;
    if (mounted) {
      _urlController.text = url;
      setState(() => _saved = url);
    }
    await _loadProfile();
  }

  Future<void> _loadProfile() async {
    try {
      final profile = await ApiService(baseUrl: _urlController.text.trim().isEmpty ? null : _urlController.text.trim()).getPersonalityProfile();
      if (mounted) setState(() { _profile = profile; _profileNote = profile.summary; });
    } catch (e) {
      if (mounted) setState(() => _profileNote = 'Personality unavailable — is the backend running? ($e)');
    }
  }

  Future<void> _addSample() async {
    final text = _sampleController.text.trim();
    if (text.length < 3) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Write a longer sample first (at least 3 characters).')));
      return;
    }
    try {
      final profile = await ApiService(baseUrl: _urlController.text.trim()).addPersonalitySample(text);
      _sampleController.clear();
      if (mounted) {
        setState(() { _profile = profile; _profileNote = profile.summary; });
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Sample added — your style profile was updated.')));
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not add sample: $e')));
    }
  }

  Future<void> _resetProfile() async {
    final bool? yes = await showDialog<bool>(
      context: context,
      builder: (BuildContext ctx) => AlertDialog(
        title: const Text('Reset personality?'),
        content: const Text('This deletes all your style samples. The AI will go back to its default style.'),
        actions: <Widget>[
          TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.of(ctx).pop(true), child: const Text('Reset')),
        ],
      ),
    );
    if (yes != true) return;
    try {
      await ApiService(baseUrl: _urlController.text.trim()).resetPersonality();
      if (mounted) {
        setState(() { _profile = PersonalityProfile.empty(); _profileNote = _profile.summary; _styleResult = ''; });
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Personality reset.')));
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not reset: $e')));
    }
  }

  Future<void> _testStyle() async {
    try {
      final reply = await ApiService(baseUrl: _urlController.text.trim()).styleTest('Salam, kya haal hai?');
      if (mounted) setState(() => _styleResult = reply);
    } catch (e) {
      if (mounted) setState(() => _styleResult = 'Style test failed: $e');
    }
  }

  Future<void> _save() async {
    final url = _urlController.text.trim();
    if (url.isEmpty) return;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(ApiService.backendUrlKey, url);
    if (mounted) {
      setState(() => _saved = url);
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Backend URL saved. Restart the app to apply.')));
    }
  }

  @override
  void dispose() {
    _urlController.dispose();
    _sampleController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Settings')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          const Text('Backend', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          TextField(
            controller: _urlController,
            decoration: const InputDecoration(
              labelText: 'Backend URL',
              hintText: 'http://192.168.1.10:8000',
              border: OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: 8),
          FilledButton(onPressed: _save, child: const Text('Save backend URL')),
          Text('Saved: $_saved'),
          const Divider(height: 32),
          const Text('Personality', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          const Text('Teach Digital You your style with your own messages. It learns greetings, tone and reply length — it never pretends to be literally you, and it never agrees to meetings or payments on your behalf.'),
          const SizedBox(height: 8),
          Text(_profileNote),
          if (_profile.learned) Text('Top words: ${_profile.topWords.join(', ')}'),
          const SizedBox(height: 8),
          TextField(
            controller: _sampleController,
            decoration: const InputDecoration(
              labelText: 'Add a sample message (your own words)',
              hintText: 'Salam bhai, aaj ka kaam theek hai?',
              border: OutlineInputBorder(),
            ),
            maxLines: 3,
          ),
          const SizedBox(height: 8),
          Row(
            children: <Widget>[
              FilledButton(onPressed: _addSample, child: const Text('Add sample')),
              const SizedBox(width: 8),
              OutlinedButton(onPressed: _testStyle, child: const Text('Test my style')),
              const SizedBox(width: 8),
              TextButton(onPressed: _resetProfile, child: const Text('Reset')),
            ],
          ),
          if (_styleResult.isNotEmpty) Text('Style test reply: $_styleResult'),
          const Divider(height: 32),
          const ListTile(
            leading: Icon(Icons.security),
            title: Text('Security'),
            subtitle: Text('Biometric lock, encryption and backup arrive in Phase 10. Your data stays on your own PC.'),
          ),
          const ListTile(
            leading: Icon(Icons.info_outline),
            title: Text('About'),
            subtitle: Text('Digital You v0.4.0 — Phase 4. Free / open-source only, no paid AI APIs.'),
          ),
        ],
      ),
    );
  }
}
