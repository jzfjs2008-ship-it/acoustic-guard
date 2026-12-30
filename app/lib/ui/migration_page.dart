library;

import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';
import 'package:path/path.dart' as p;
import '../core/app_theme.dart';
import '../core/offline_engine.dart';
import 'widgets.dart';

/// 数据页：特征库迁移 + 数据概览。
class MigrationPage extends StatefulWidget {
  const MigrationPage({super.key});

  @override
  State<MigrationPage> createState() => _MigrationPageState();
}

class _MigrationPageState extends State<MigrationPage> {
  final _engine = OfflineEngine();
  bool _busy = false;
  int _deviceCount = 0;
  int _eventCount = 0;
  int _noiseCount = 0;
  String _exportPath = '';

  @override
  void initState() {
    super.initState();
    _loadStats();
  }

  Future<void> _loadStats() async {
    final devices = await _engine.store.devices();
    final events = await _engine.store.events(limit: 100000);
    final noises = await _engine.store.noiseSamples(limit: 100000);
    if (!mounted) return;
    setState(() {
      _deviceCount = devices.length;
      _eventCount = events.length;
      _noiseCount = noises.length;
    });
  }

  Future<String> _archivePath() async {
    final dir = await getApplicationDocumentsDirectory();
    return p.join(dir.path, 'feature_library_export.json');
  }

  void _toast(String msg) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(msg), behavior: SnackBarBehavior.floating));
  }

  Future<void> _export() async {
    setState(() => _busy = true);
    try {
      final devices = await _engine.store.devices();
      final events = await _engine.store.events(limit: 100000);
      final noises = await _engine.store.noiseSamples(limit: 100000);
      final profiles = <String, dynamic>{};
      for (final d in devices) {
        final id = d['id'] as String;
        final b = await _engine.store.loadBaseline(id);
        final fp = await _engine.store.loadDeviceProfile(id);
        if (b != null) profiles['baseline_$id'] = b;
        if (fp != null) profiles['profile_$id'] = fp;
      }
      final payload = {
        'kind': 'feature_library',
        'schema_version': '1.0',
        'exported_at': DateTime.now().toIso8601String(),
        'devices': devices,
        'events': events,
        'noise_samples': noises,
        'profiles': profiles,
      };
      final path = await _archivePath();
      await File(path).writeAsString(jsonEncode(payload));
      if (mounted) {
        setState(() => _exportPath = path);
        _toast('已导出 ${devices.length} 台设备、${events.length} 条事件');
      }
    } catch (e) {
      if (mounted) _toast('导出失败：$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _import() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('导入特征库'),
        content: const Text('将合并本地文件中的数据到当前库，已有记录可能被覆盖。确认继续？'),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('取消')),
          FilledButton(
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('确认导入')),
        ],
      ),
    );
    if (ok != true) return;

    setState(() => _busy = true);
    try {
      final file = File(await _archivePath());
      if (!await file.exists()) throw StateError('未找到导出文件，请先导出');
      final data = jsonDecode(await file.readAsString()) as Map<String, dynamic>;
      if (data['kind'] != 'feature_library') throw StateError('文件类型不匹配');

      for (final d in (data['devices'] as List?) ?? []) {
        final row = d as Map<String, dynamic>;
        await _engine.store.addDevice(
          row['id'] as String,
          row['name'] as String? ?? '',
          row['type'] as String? ?? '',
          row['location'] as String? ?? '',
        );
      }
      for (final entry in ((data['profiles'] as Map?) ?? {}).entries) {
        final key = entry.key as String;
        final value = entry.value;
        if (key.startsWith('baseline_') && value is Map) {
          await _engine.store.saveBaseline(
              key.substring('baseline_'.length),
              Map<String, dynamic>.from(value));
        } else if (key.startsWith('profile_') && value is List) {
          await _engine.store.saveDeviceProfile(
              key.substring('profile_'.length),
              value.map((e) => (e as num).toDouble()).toList());
        }
      }
      for (final n in (data['noise_samples'] as List?) ?? []) {
        final row = Map<String, dynamic>.from(n as Map);
        row.remove('id');
        await _engine.store.addNoiseSample(
          label: row['label'] as String? ?? '',
          name: row['name'] as String? ?? '',
          location: row['location'] as String? ?? '',
          path: row['path'] as String? ?? '',
          sampleRate: (row['sample_rate'] as int?) ?? 16000,
          duration: (row['duration'] as num?)?.toDouble() ?? 0,
          features: (row['features'] as List?)
                  ?.map((e) => (e as num).toDouble()).toList() ?? [],
          rms: (row['rms'] as num?)?.toDouble() ?? 0,
          profile: (row['profile'] as List?)
                  ?.map((e) => (e as num).toDouble()).toList() ?? [],
        );
      }
      if (mounted) {
        _toast('导入完成');
        await _loadStats();
      }
    } catch (e) {
      if (mounted) _toast('导入失败：$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(AppTheme.spacing),
      children: [
        SectionHeader(Icons.storage_outlined, '数据概览',
            subtitle: '全部数据保存在本机，离线可用'),
        const SizedBox(height: 16),
        Row(
          children: [
            MetricTile('设备', '$_deviceCount', color: AppTheme.info),
            const SizedBox(width: 10),
            MetricTile('事件', '$_eventCount', color: AppTheme.success),
            const SizedBox(width: 10),
            MetricTile('噪音样本', '$_noiseCount', color: AppTheme.warning),
          ],
        ),
        const SizedBox(height: 24),
        SectionHeader(Icons.backup_outlined, '特征库迁移',
            subtitle: '导出为 JSON 备份，或合并到另一台设备'),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(18),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    CircleAvatar(
                      backgroundColor: AppTheme.info.withValues(alpha: 0.14),
                      child: const Icon(Icons.download, color: AppTheme.info),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('导出特征库',
                              style: Theme.of(context)
                                  .textTheme
                                  .titleMedium
                                  ?.copyWith(fontWeight: FontWeight.w700)),
                          Text('设备台账、声纹基线、指纹、噪音样本与事件',
                              style: Theme.of(context).textTheme.bodySmall
                                  ?.copyWith(
                                      color: Theme.of(context).disabledColor)),
                        ],
                      ),
                    ),
                  ],
                ),
                if (_exportPath.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  Text(_exportPath,
                      style: Theme.of(context)
                          .textTheme
                          .bodySmall
                          ?.copyWith(color: Theme.of(context).disabledColor)),
                ],
                const SizedBox(height: 16),
                FilledButton.icon(
                  onPressed: _busy ? null : _export,
                  icon: _busy
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(
                              strokeWidth: 2, color: Colors.white))
                      : const Icon(Icons.download),
                  label: const Text('导出到本机文件'),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(18),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    CircleAvatar(
                      backgroundColor:
                          AppTheme.success.withValues(alpha: 0.14),
                      child: const Icon(Icons.upload, color: AppTheme.success),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('导入特征库',
                              style: Theme.of(context)
                                  .textTheme
                                  .titleMedium
                                  ?.copyWith(fontWeight: FontWeight.w700)),
                          Text('合并 feature_library_export.json 到本地',
                              style: Theme.of(context).textTheme.bodySmall
                                  ?.copyWith(
                                      color: Theme.of(context).disabledColor)),
                        ],
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 16),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _import,
                  icon: const Icon(Icons.upload),
                  label: const Text('从本机文件导入'),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
