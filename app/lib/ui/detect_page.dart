library;

import 'dart:async';
import 'package:flutter/material.dart';
import '../core/app_theme.dart';
import '../core/offline_engine.dart';
import '../core/recorder_service.dart';
import '../core/models.dart';
import 'widgets.dart';

/// 巡检页：分段切换「点检」与「统一监听」。
class DetectPage extends StatefulWidget {
  const DetectPage({super.key});

  @override
  State<DetectPage> createState() => _DetectPageState();
}

class _DetectPageState extends State<DetectPage> {
  int _mode = 0; // 0 点检, 1 监听
  final _deviceId = TextEditingController();
  final _engine = OfflineEngine();
  final _recorder = RecorderService();

  CheckResult? _checkResult;
  JudgeResult? _judgeResult;
  bool _busy = false;
  bool _recording = false;
  int _secondsLeft = 0;
  Timer? _countdown;

  Future<void> _run() async {
    final id = _deviceId.text.trim();
    if (id.isEmpty) {
      _toast('请先填写设备 ID');
      return;
    }
    if (_recording) {
      // 录音中点击 = 提前停止等待采集窗口结束
      return;
    }
    final seconds = _mode == 0 ? 3 : 3;
    setState(() {
      _busy = true;
      _recording = true;
      _secondsLeft = seconds;
      _checkResult = null;
      _judgeResult = null;
    });
    _countdown = Timer.periodic(const Duration(seconds: 1), (t) {
      if (!mounted) return;
      setState(() => _secondsLeft = (t.tick >= seconds) ? 0 : seconds - t.tick);
    });

    try {
      await _engine.store.addDevice(id, id, '', '');
      final audio = await _recorder.recordFor(seconds);
      if (audio.length < 16000) throw StateError('录音太短，请重试');
      if (!mounted) return;
      setState(() {
        _recording = false;
        _secondsLeft = 0;
      });
      if (_mode == 0) {
        final r = await _engine.check(id, audio);
        if (mounted) setState(() => _checkResult = r);
      } else {
        final r = await _engine.judgeDevice(id, [audio]);
        if (mounted) setState(() => _judgeResult = r);
      }
    } catch (e) {
      if (mounted) _toast('检测失败：$e');
    } finally {
      _countdown?.cancel();
      _countdown = null;
      if (mounted) setState(() {
        _busy = false;
        _recording = false;
        _secondsLeft = 0;
      });
    }
  }

  Future<void> _enroll() async {
    final id = _deviceId.text.trim();
    if (id.isEmpty) {
      _toast('请先填写设备 ID');
      return;
    }
    setState(() => _busy = true);
    try {
      await _engine.store.addDevice(id, id, '', '');
      final audio = await _recorder.recordFor(5);
      if (audio.length < 16000) throw StateError('录音太短');
      final r = await _engine.enrollBaseline(id, [audio]);
      if (mounted) _toast('已录入 ${r['sample_count']} 段健康声纹');
    } catch (e) {
      if (mounted) _toast('录入失败：$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _toast(String msg) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(msg), behavior: SnackBarBehavior.floating));
  }

  @override
  void dispose() {
    _countdown?.cancel();
    _deviceId.dispose();
    _recorder.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(AppTheme.spacing),
      children: [
        SegmentedButton<int>(
          segments: const [
            ButtonSegment(value: 0, label: Text('点检'), icon: Icon(Icons.fact_check_outlined)),
            ButtonSegment(value: 1, label: Text('统一监听'), icon: Icon(Icons.hearing_outlined)),
          ],
          selected: {_mode},
          onSelectionChanged: (s) => setState(() => _mode = s.first),
        ),
        const SizedBox(height: 20),
        SectionHeader(
          _mode == 0 ? Icons.precision_manufacturing_outlined : Icons.hearing,
          _mode == 0 ? '设备点检' : '统一监听判定',
          subtitle: _mode == 0
              ? '采集设备运行声音，判定四态并与健康声纹比对'
              : '采集现场声音，融合多节点意见给出结论',
        ),
        const SizedBox(height: 14),
        TextField(
          controller: _deviceId,
          enabled: !_busy,
          decoration: const InputDecoration(
            labelText: '设备 ID',
            hintText: '例如 PUMP-001…',
            prefixIcon: Icon(Icons.qr_code_2_outlined),
          ),
          textInputAction: TextInputAction.done,
        ),
        const SizedBox(height: 16),
        RecordButton(
          busy: _busy,
          recording: _recording && _mode == 0,
          secondsLeft: _secondsLeft,
          label: _mode == 0 ? '开始点检（3 秒）' : '开始监听判定（3 秒）',
          onPressed: _busy ? () {} : _run,
        ),
        const SizedBox(height: 12),
        OutlinedButton.icon(
          onPressed: _busy ? null : _enroll,
          icon: const Icon(Icons.fingerprint_outlined),
          label: const Text('录入健康声纹（5 秒）'),
        ),
        const SizedBox(height: 20),
        if (_mode == 0 && _checkResult != null)
          _CheckResultCard(result: _checkResult!)
        else if (_mode == 1 && _judgeResult != null)
          _JudgeResultCard(result: _judgeResult!)
        else
          Card(
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: EmptyState(
                Icons.analytics_outlined,
                '完成一次${_mode == 0 ? '点检' : '监听'}后，判定结果会显示在这里',
              ),
            ),
          ),
      ],
    );
  }
}

class _CheckResultCard extends StatelessWidget {
  final CheckResult result;
  const _CheckResultCard({required this.result});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text('判定结果',
                    style: Theme.of(context).textTheme.titleMedium
                        ?.copyWith(fontWeight: FontWeight.w700)),
                VerdictBadge(result.verdict),
              ],
            ),
            const SizedBox(height: 20),
            Row(
              children: [
                Icon(Icons.circle,
                    size: 18, color: AppTheme.stateColor(result.state)),
                const SizedBox(width: 8),
                Text(result.stateLabel,
                    style: Theme.of(context)
                        .textTheme
                        .headlineSmall
                        ?.copyWith(fontWeight: FontWeight.w700)),
              ],
            ),
            const SizedBox(height: 20),
            Row(
              children: [
                MetricTile('置信度', '${(result.confidence * 100).toStringAsFixed(0)}%',
                    color: AppTheme.info),
                const SizedBox(width: 10),
                MetricTile('声纹相似度',
                    '${(result.similarity * 100).toStringAsFixed(0)}%',
                    color: AppTheme.success),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _JudgeResultCard extends StatelessWidget {
  final JudgeResult result;
  const _JudgeResultCard({required this.result});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text('监听结论',
                    style: Theme.of(context).textTheme.titleMedium
                        ?.copyWith(fontWeight: FontWeight.w700)),
                VerdictBadge(result.verdict),
              ],
            ),
            const SizedBox(height: 20),
            Row(
              children: [
                Icon(Icons.circle,
                    size: 18, color: AppTheme.stateColor(result.state)),
                const SizedBox(width: 8),
                Text(result.stateLabel,
                    style: Theme.of(context)
                        .textTheme
                        .headlineSmall
                        ?.copyWith(fontWeight: FontWeight.w700)),
              ],
            ),
            const SizedBox(height: 20),
            Row(
              children: [
                MetricTile('置信度', '${(result.confidence * 100).toStringAsFixed(0)}%',
                    color: AppTheme.info),
                const SizedBox(width: 10),
                MetricTile('一致度', '${(result.agreement * 100).toStringAsFixed(0)}%',
                    color: AppTheme.success),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
