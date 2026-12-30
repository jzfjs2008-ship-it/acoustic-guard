library;

import 'package:flutter/material.dart';
import '../core/offline_engine.dart';
import '../core/recorder_service.dart';
import '../core/models.dart';
import 'widgets.dart';

class PointCheckPage extends StatefulWidget {
  const PointCheckPage({super.key});

  @override
  State<PointCheckPage> createState() => _PointCheckPageState();
}

class _PointCheckPageState extends State<PointCheckPage> {
  final _engine = OfflineEngine();
  final _recorder = RecorderService();
  final _deviceId = TextEditingController();
  CheckResult? _result;
  String _message = '';
  bool _busy = false;

  Future<void> _check() async {
    final id = _deviceId.text.trim();
    if (id.isEmpty) {
      setState(() => _message = '请先填写设备 ID');
      return;
    }
    setState(() {
      _busy = true;
      _message = '正在录音 3 秒…';
      _result = null;
    });
    try {
      await _engine.store.addDevice(id, id, '', '');
      final audio = await _recorder.recordFor(3);
      if (audio.length < 16000) throw StateError('录音太短');
      setState(() => _message = '正在分析…');
      final result = await _engine.check(id, audio);
      setState(() {
        _result = result;
        _message = '';
      });
    } catch (e) {
      setState(() => _message = '点检失败：$e');
    } finally {
      setState(() => _busy = false);
    }
  }

  Future<void> _enroll() async {
    final id = _deviceId.text.trim();
    if (id.isEmpty) {
      setState(() => _message = '请先填写设备 ID');
      return;
    }
    setState(() {
      _busy = true;
      _message = '正在录音 5 秒建立基线…';
    });
    try {
      await _engine.store.addDevice(id, id, '', '');
      final audio = await _recorder.recordFor(5);
      if (audio.length < 16000) throw StateError('录音太短');
      final r = await _engine.enrollBaseline(id, [audio]);
      setState(() => _message = '声纹录入成功：${r['sample_count']} 段样本');
    } catch (e) {
      setState(() => _message = '录入失败：$e');
    } finally {
      setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TextField(
            controller: _deviceId,
            decoration: const InputDecoration(
              labelText: '设备 ID',
              border: OutlineInputBorder(),
              prefixIcon: Icon(Icons.precision_manufacturing_outlined),
            ),
          ),
          const SizedBox(height: 16),
          FilledButton.icon(
            onPressed: _busy ? null : _check,
            icon: const Icon(Icons.mic),
            label: const Text('🎤 点检（录 3 秒）'),
          ),
          const SizedBox(height: 10),
          OutlinedButton.icon(
            onPressed: _busy ? null : _enroll,
            icon: const Icon(Icons.fingerprint),
            label: const Text('录入健康声纹（录 5 秒）'),
          ),
          if (_message.isNotEmpty) ...[
            const SizedBox(height: 14),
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
                    const SizedBox(height: 12),
                    Text('状态：${_result!.stateLabel}', style: const TextStyle(fontSize: 18)),
                    Text('置信度：${(_result!.confidence * 100).toStringAsFixed(0)}%'),
                    Text('声纹相似度：${(_result!.similarity * 100).toStringAsFixed(0)}%'),
                  ],
                ),
              ),
            ),
          ],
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
