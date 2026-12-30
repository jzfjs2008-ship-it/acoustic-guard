library;

import 'package:flutter/material.dart';
import '../core/offline_engine.dart';

class EventsPage extends StatefulWidget {
  const EventsPage({super.key});

  @override
  State<EventsPage> createState() => _EventsPageState();
}

class _EventsPageState extends State<EventsPage> {
  final _engine = OfflineEngine();
  List<Map<String, dynamic>> _events = [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final events = await _engine.store.events(limit: 200);
    if (mounted) setState(() => _events = events);
  }

  @override
  Widget build(BuildContext context) {
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.builder(
        padding: const EdgeInsets.all(16),
        itemCount: _events.length,
        itemBuilder: (context, i) {
          final e = _events[i];
          final state = e['state'] as String? ?? '';
          return ListTile(
            leading: CircleAvatar(
              backgroundColor: state == 'fault' ? Colors.red : Colors.blueGrey,
              child: Icon(state == 'fault' ? Icons.warning : Icons.check,
                  color: Colors.white, size: 18),
            ),
            title: Text('${e['device_id']} · $state'),
            subtitle: Text(
              '置信度 ${(((e['confidence'] as num?)?.toDouble() ?? 0)).toStringAsFixed(2)} · '
              '${e['ts_local'] ?? ''}',
            ),
          );
        },
      ),
    );
  }
}
