import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:timezone/data/latest.dart' as tz_data;
import 'package:timezone/timezone.dart' as tz;

/// Local phone notifications for reminders (no push server needed).
/// The app schedules pending reminders it fetches from the backend.
class NotificationService {
  static final FlutterLocalNotificationsPlugin _plugin =
      FlutterLocalNotificationsPlugin();
  static bool _ready = false;

  static Future<void> init() async {
    if (_ready) return;
    try {
      tz_data.initializeTimeZones();
      try {
        tz.setLocalLocation(tz.getLocation('Asia/Karachi'));
      } catch (_) {}
      await _plugin.initialize(
        settings: const InitializationSettings(
          android: AndroidInitializationSettings('@mipmap/ic_launcher'),
        ),
      );
      await _plugin
          .resolvePlatformSpecificImplementation<
              AndroidFlutterLocalNotificationsPlugin>()
          ?.requestNotificationsPermission();
      _ready = true;
    } catch (_) {
      // Notifications are best-effort; reminders still show in chat.
    }
  }

  static Future<void> scheduleReminders(
      List<Map<String, dynamic>> reminders) async {
    await init();
    if (!_ready) return;
    // Drop alerts for reminders that were deleted/done on the server.
    try {
      await _plugin.cancelAll();
    } catch (_) {}
    for (final Map<String, dynamic> r in reminders) {
      final DateTime? when = DateTime.tryParse(r['remind_at'] as String? ?? '');
      if (when == null || when.isBefore(DateTime.now())) continue;
      try {
        await _plugin.zonedSchedule(
          id: (r['id'] as num?)?.toInt() ??
              when.millisecondsSinceEpoch % 100000,
          title: 'Digital You reminder',
          body: r['text'] as String? ?? 'Reminder',
          scheduledDate: tz.TZDateTime.from(when, tz.local),
          notificationDetails: const NotificationDetails(
            android: AndroidNotificationDetails(
              'reminders',
              'Reminders',
              channelDescription: 'Digital You reminders',
              importance: Importance.high,
              priority: Priority.high,
            ),
          ),
          androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
        );
      } catch (_) {}
    }
  }
}
