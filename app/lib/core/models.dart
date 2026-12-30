// 数据模型：字段对齐 Python 核心引擎的 to_dict()/judge() 返回键。

library;

/// 环境噪音类别中文名（与 core/audio.py 的 NOISE_LABELS 一致）。
const Map<String, String> kNoiseLabelNames = {
  'forklift': '叉车',
  'rain': '下雨',
  'voice': '人声',
  'horn': '汽车喇叭',
  'crane': '天车',
  'other': '其他',
};

class NoiseSample {
  final int? id;
  final String label;
  final String name;
  final String location;
  final String path;
  final int sampleRate;
  final double duration;
  final List<double> features;
  final double rms;
  final List<double> profile;
  final double createdAt;

  NoiseSample({
    this.id,
    required this.label,
    this.name = '',
    this.location = '',
    this.path = '',
    this.sampleRate = 16000,
    this.duration = 0,
    required this.features,
    this.rms = 0,
    this.profile = const [],
    this.createdAt = 0,
  });

  factory NoiseSample.fromDb(Map<String, dynamic> row) {
    List<double> parseList(dynamic v) {
      if (v == null) return [];
      if (v is List) return v.map((e) => (e as num).toDouble()).toList();
      return [];
    }
    return NoiseSample(
      id: row['id'] as int?,
      label: row['label'] as String? ?? '',
      name: row['name'] as String? ?? '',
      location: row['location'] as String? ?? '',
      path: row['path'] as String? ?? '',
      sampleRate: (row['sample_rate'] as int?) ?? 16000,
      duration: (row['duration'] as num?)?.toDouble() ?? 0,
      features: parseList(row['features']),
      rms: (row['rms'] as num?)?.toDouble() ?? 0,
      profile: parseList(row['profile']),
      createdAt: (row['created_at'] as num?)?.toDouble() ?? 0,
    );
  }
}

class CheckResult {
  final String deviceId;
  final String state;
  final String stateLabel;
  final double confidence;
  final double similarity;
  final String verdict;

  CheckResult({
    required this.deviceId,
    required this.state,
    required this.stateLabel,
    required this.confidence,
    required this.similarity,
    required this.verdict,
  });

  factory CheckResult.fromJson(Map<dynamic, dynamic> j) => CheckResult(
        deviceId: j['device_id'] ?? '',
        state: j['state'] ?? '',
        stateLabel: j['state_label'] ?? '',
        confidence: (j['confidence'] ?? 0).toDouble(),
        similarity: (j['similarity'] ?? 0).toDouble(),
        verdict: j['verdict'] ?? '',
      );
}

class JudgeResult {
  final String deviceId;
  final String state;
  final String stateLabel;
  final double confidence;
  final double agreement;
  final String verdict;

  JudgeResult({
    required this.deviceId,
    required this.state,
    required this.stateLabel,
    required this.confidence,
    required this.agreement,
    required this.verdict,
  });

  factory JudgeResult.fromJson(Map<dynamic, dynamic> j) => JudgeResult(
        deviceId: j['device_id'] ?? '',
        state: j['state'] ?? '',
        stateLabel: j['state_label'] ?? '',
        confidence: (j['confidence'] ?? 0).toDouble(),
        agreement: (j['agreement'] ?? 0).toDouble(),
        verdict: j['verdict'] ?? '',
      );
}

class ExportResult {
  final String path;
  final String checksum;
  final int sizeBytes;
  final int itemCount;

  ExportResult({
    required this.path,
    required this.checksum,
    required this.sizeBytes,
    required this.itemCount,
  });

  factory ExportResult.fromJson(Map<dynamic, dynamic> j) => ExportResult(
        path: j['path'] ?? '',
        checksum: j['checksum'] ?? '',
        sizeBytes: j['size_bytes'] ?? 0,
        itemCount: j['item_count'] ?? 0,
      );
}

class Device {
  final String id;
  final String name;
  final String type;
  final String location;

  Device({required this.id, this.name = '', this.type = '', this.location = ''});

  factory Device.fromJson(Map<dynamic, dynamic> j) => Device(
        id: j['id'] ?? '',
        name: j['name'] ?? '',
        type: j['type'] ?? '',
        location: j['location'] ?? '',
      );
}

class DeviceState {
  final String state;
  final double confidence;
  final String source;
  final String ts;

  DeviceState({
    required this.state,
    required this.confidence,
    required this.source,
    required this.ts,
  });

  factory DeviceState.fromJson(Map<dynamic, dynamic> j) => DeviceState(
        state: j['state'] ?? '',
        confidence: (j['confidence'] ?? 0).toDouble(),
        source: j['source'] ?? '',
        ts: j['ts'] ?? '',
      );
}
