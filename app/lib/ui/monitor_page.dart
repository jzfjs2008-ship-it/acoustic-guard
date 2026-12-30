library;

import 'package:flutter/material.dart';
import '../core/offline_engine.dart';
import '../core/recorder_service.dart';
import '../core/models.dart';
import 'widgets.dart';

class MonitorPage extends StatefulWidget {
  const MonitorPage({super.key});

  @override
  State<MonitorPage> createState() => _MonitorPageState();
}

class _MonitorPageState extends State<MonitorPage> {
  final _engine = OfflineEngine();
  final _recorder = RecorderService();
  final _deviceId = TextEditingController();
  Map<String, String> _states = {};
  JudgeResult? _result;
  String _message = '';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final states = await _engine.store.globalState();
    if (mounted) setState(() => _states = states);
  }

  Future<void> _judge() async {
    final id = _deviceId.text.trim();
    if (id.isEmpty) {
      setState(() => _message = '请先填写设备 ID');
      return;
    }
    setState(() {
      _busy = true;
      _message = '正在录音 3 秒（统一监听）…';
      _result = null;
    });
    try {
      await _engine.store.addDevice(id, id, '', '');
      final audio = await _recorder.recordFor(3);
      if (audio.length < 16000) throw StateError('录音太短');
      final result = await _engine.judgeDevice(id, [audio]);
      setState(() {
        _result = result;
        _message = '';
      });
      await _load();
    } catch (e) {
      setState(() => _message = '监听失败：$e');
    } finally {
      setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextField(
            controller: _deviceId,
            decoration: const InputDecoration(
              labelText: '设备 ID',
              border: OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: 12),
          FilledButton.icon(
            onPressed: _busy ? null : _judge,
            icon: const Icon(Icons.hearing),
            label: const Text('监听判定（录 3 秒）'),
          ),
          if (_message.isNotEmpty) ...[
            const SizedBox(height: 12),
            Text(_message, style: const TextStyle(color: Colors.amber)),
          ],
          if (_result != null) ...[
            const SizedBox(height: 16),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    VerdictBadge(_result!.verdict),
                    Text('状态：${_result!.stateLabel}'),
                    Text('置信度：${(_result!.confidence * 100).toStringAsFixed(0)}%'),
                    Text('节点一致度：${(_result!.agreement * 100).toStringAsFixed(0)}%'),
                  ],
                ),
              ),
            ),
          ],
          const SizedBox(height: 20),
          Text('全局设备状态', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          if (_states.isEmpty)
            const Text('暂无设备状态', style: TextStyle(color: Colors.grey)),
          ..._states.entries.map((e) => ListTile(
                leading: const Icon(Icons.circle, size: 10),
                title: Text(e.key),
                trailing: Text(e.value),
              )),
        ],
      ),
    );
  }

  @override
  void dispose() {
    _deviceId.dispose();
    _recorder.dispose();
    super.dispose();
  }
}
