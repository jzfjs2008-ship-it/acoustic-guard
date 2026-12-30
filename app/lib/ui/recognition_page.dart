library;

import 'package:flutter/material.dart';
import '../core/app_theme.dart';
import '../core/offline_engine.dart';
import '../core/recorder_service.dart';
import '../core/deviceid.dart';
import '../core/models.dart';
import 'widgets.dart';

class RecognitionPage extends StatelessWidget {
  const RecognitionPage({super.key});

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: TabBar(
          tabs: const [
            Tab(text: '设备识别', icon: Icon(Icons.fingerprint_outlined, size: 18)),
            Tab(text: '环境噪音', icon: Icon(Icons.noise_aware_outlined, size: 18)),
          ],
        ),
        body: const TabBarView(
          children: [
            _DeviceRecognition(),
            _NoiseLibraryPage(),
          ],
        ),
      ),
    );
  }
}

class _DeviceRecognition extends StatefulWidget {
  const _DeviceRecognition();

  @override
  State<_DeviceRecognition> createState() => _DeviceRecognitionState();
}

class _DeviceRecognitionState extends State<_DeviceRecognition> {
  final _engine = OfflineEngine();
  final _recorder = RecorderService();
  final _deviceId = TextEditingController();
  IdentifyResult? _result;
  bool _busy = false;

  void _toast(String msg) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(msg), behavior: SnackBarBehavior.floating));
  }

  Future<void> _enroll() async {
    final id = _deviceId.text.trim();
    if (id.isEmpty) return _toast('请先填写设备 ID');
    setState(() => _busy = true);
    try {
      await _engine.store.addDevice(id, id, '', '');
      final a = await _recorder.recordFor(5);
      if (a.length < 16000) throw StateError('录音太短');
      await _engine.enrollFingerprint(id, [a]);
      if (mounted) _toast('已录入 $id 的识别指纹');
    } catch (e) {
      if (mounted) _toast('录入失败：$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _identify() async {
    setState(() {
      _busy = true;
      _result = null;
    });
    try {
      final a = await _recorder.recordFor(3);
      if (a.length < 16000) throw StateError('录音太短');
      final r = await _engine.identify(a);
      if (mounted) setState(() => _result = r);
    } catch (e) {
      if (mounted) _toast('识别失败：$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _deviceId.dispose();
    _recorder.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(AppTheme.spacing),
      children: [
        SectionHeader(Icons.fingerprint, '设备身份识别',
            subtitle: '建立设备专属声纹指纹，在噪声下识别是哪台设备'),
        const SizedBox(height: 16),
        TextField(
          controller: _deviceId,
          enabled: !_busy,
          decoration: const InputDecoration(
            labelText: '设备 ID（建立指纹用）',
            hintText: '例如 PUMP-001…',
            prefixIcon: Icon(Icons.qr_code_2_outlined),
          ),
        ),
        const SizedBox(height: 14),
        Row(
          children: [
            Expanded(
              child: OutlinedButton.icon(
                onPressed: _busy ? null : _enroll,
                icon: const Icon(Icons.fingerprint_outlined),
                label: const Text('录入指纹'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: FilledButton.icon(
                onPressed: _busy ? null : _identify,
                icon: _busy
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(
                            strokeWidth: 2, color: Colors.white))
                    : const Icon(Icons.search),
                label: const Text('录音识别'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 20),
        if (_result != null)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  VerdictBadge(_result!.identified ? '识别成功' : '未知设备'),
                  const SizedBox(height: 16),
                  Text(
                    _result!.identified ? _result!.deviceId : '未匹配到已录入设备',
                    style: Theme.of(context)
                        .textTheme
                        .headlineSmall
                        ?.copyWith(fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 16),
                  Row(
                    children: [
                      MetricTile('相似度',
                          '${(_result!.similarity * 100).toStringAsFixed(0)}%',
                          color: _result!.identified
                              ? AppTheme.success
                              : AppTheme.warning),
                      const SizedBox(width: 10),
                      if (_result!.noiseLabel != null)
                        MetricTile('噪声', _result!.noiseLabel!,
                            color: AppTheme.info),
                    ],
                  ),
                  if (_result!.topK.isNotEmpty) ...[
                    const SizedBox(height: 20),
                    Text('候选设备',
                        style: Theme.of(context).textTheme.titleSmall),
                    const SizedBox(height: 8),
                    ..._result!.topK.map((c) => ListTile(
                          dense: true,
                          leading: CircleAvatar(
                              child: Text('${(c.similarity * 100).round()}')),
                          title: Text(c.deviceId),
                          trailing: LinearProgressIndicator(
                            value: c.similarity.clamp(0.0, 1.0),
                            minHeight: 4,
                          ),
                        )),
                  ],
                ],
              ),
            ),
          )
        else
          Card(
            child: EmptyState(Icons.search_off_outlined,
                '点击“录音识别”后，识别结果会显示在这里'),
          ),
      ],
    );
  }
}

class _NoiseLibraryPage extends StatefulWidget {
  const _NoiseLibraryPage();

  @override
  State<_NoiseLibraryPage> createState() => _NoiseLibraryPageState();
}

class _NoiseLibraryPageState extends State<_NoiseLibraryPage> {
  final _engine = OfflineEngine();
  final _recorder = RecorderService();
  final _name = TextEditingController();
  String _label = 'forklift';
  List<NoiseSample> _samples = [];
  bool _busy = false;
  String? _matchResult;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final samples = await _engine.noiseSamples();
    if (mounted) setState(() => _samples = samples);
  }

  void _toast(String msg) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(msg), behavior: SnackBarBehavior.floating));
  }

  Future<void> _record() async {
    setState(() => _busy = true);
    try {
      final a = await _recorder.recordFor(5);
      if (a.length < 16000) throw StateError('录音太短');
      await _engine.addNoiseSample(
        label: _label,
        name: _name.text.trim(),
        location: '',
        rawAudio: a,
      );
      _name.clear();
      if (mounted) {
        _toast('已录入环境噪音样本');
        await _load();
      }
    } catch (e) {
      if (mounted) _toast('录入失败：$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _match() async {
    setState(() {
      _busy = true;
      _matchResult = null;
    });
    try {
      final a = await _recorder.recordFor(3);
      if (a.length < 16000) throw StateError('录音太短');
      final m = await _engine.matchNoise(a);
      if (mounted) {
        setState(() => _matchResult = m.isNoise
            ? '命中 ${m.labelName}（${(m.confidence * 100).toStringAsFixed(0)}%）'
            : '未命中噪音库（${(m.confidence * 100).toStringAsFixed(0)}%）');
      }
    } catch (e) {
      if (mounted) _toast('匹配失败：$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _delete(NoiseSample s) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('删除样本'),
        content: const Text('确认删除这条环境噪音样本？此操作不可撤销。'),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('取消')),
          FilledButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('删除')),
        ],
      ),
    );
    if (ok == true && s.id != null) {
      await _engine.store.deleteNoiseSample(s.id!);
      await _load();
      if (mounted) _toast('已删除样本');
    }
  }

  @override
  void dispose() {
    _name.dispose();
    _recorder.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(AppTheme.spacing),
      children: [
        SectionHeader(Icons.noise_aware, '环境噪音库',
            subtitle: '录入现场干扰声音，命中后不再误报为设备故障'),
        const SizedBox(height: 16),
        DropdownButtonFormField<String>(
          initialValue: _label,
          decoration: const InputDecoration(
            labelText: '噪音类别',
            prefixIcon: Icon(Icons.category_outlined),
          ),
          items: kNoiseLabelNames.entries
              .map((e) =>
                  DropdownMenuItem(value: e.key, child: Text(e.value)))
              .toList(),
          onChanged: (v) => setState(() => _label = v ?? 'forklift'),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _name,
          enabled: !_busy,
          decoration: const InputDecoration(
            labelText: '样本名称（可选）',
            prefixIcon: Icon(Icons.edit_outlined),
          ),
        ),
        const SizedBox(height: 14),
        Row(
          children: [
            Expanded(
              child: OutlinedButton.icon(
                onPressed: _busy ? null : _record,
                icon: const Icon(Icons.mic_none),
                label: const Text('录入样本'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: FilledButton.icon(
                onPressed: _busy ? null : _match,
                icon: const Icon(Icons.compare_arrows),
                label: const Text('录制并匹配'),
              ),
            ),
          ],
        ),
        if (_matchResult != null) ...[
          const SizedBox(height: 14),
          Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: AppTheme.info.withValues(alpha: 0.10),
              borderRadius: BorderRadius.circular(14),
            ),
            child: Row(
              children: [
                const Icon(Icons.graphic_eq, color: AppTheme.info),
                const SizedBox(width: 10),
                Expanded(
                    child: Text(_matchResult!,
                        style: const TextStyle(fontSize: 14))),
              ],
            ),
          ),
        ],
        const SizedBox(height: 20),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text('样本清单（${_samples.length}）',
                style: Theme.of(context).textTheme.titleMedium),
            IconButton(
              tooltip: '刷新',
              icon: const Icon(Icons.refresh),
              onPressed: _load,
            ),
          ],
        ),
        const SizedBox(height: 4),
        if (_samples.isEmpty)
          Card(
            child: EmptyState(Icons.library_music_outlined,
                '暂无噪音样本，先用“录入样本”积累现场干扰声音'),
          )
        else
          ..._samples.map((s) => Card(
                child: ListTile(
                  leading: CircleAvatar(
                    backgroundColor:
                        AppTheme.info.withValues(alpha: 0.14),
                    child: const Icon(Icons.audiotrack_outlined,
                        color: AppTheme.info),
                  ),
                  title: Text(
                      s.name.isNotEmpty
                          ? s.name
                          : (kNoiseLabelNames[s.label] ?? s.label),
                      overflow: TextOverflow.ellipsis),
                  subtitle: Text(
                      '${s.duration.toStringAsFixed(1)} 秒 · RMS ${s.rms.toStringAsFixed(4)}'),
                  trailing: IconButton(
                    tooltip: '删除',
                    icon: const Icon(Icons.delete_outline,
                        color: AppTheme.danger),
                    onPressed: () => _delete(s),
                  ),
                ),
              )),
      ],
    );
  }
}
