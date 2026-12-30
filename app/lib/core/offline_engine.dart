/// 离线引擎：把 Python 核心引擎的能力在设备端串起来。
/// 全部本地计算，无需网络、无需电脑。
library;

import 'dart:convert';
import 'dart:math' as math;
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'dart:io';

import 'audio.dart';
import 'classifier.dart';
import 'deviceid.dart';
import 'dsp.dart';
import 'features.dart';
import 'noise.dart';
import 'storage.dart';
import 'models.dart';

class OfflineEngine {
  static final OfflineEngine _instance = OfflineEngine._();
  factory OfflineEngine() => _instance;
  OfflineEngine._();

  final LocalStore store = LocalStore();
  final Features _features = Features();
  final AudioPreprocessor _sampler = AudioPreprocessor();
  final FourStateClassifier _classifier = FourStateClassifier();
  final NoiseLibrary _noise = NoiseLibrary();
  final DeviceIdentifier _identifier = DeviceIdentifier();
  final Map<String, StateSmoother> _smoothers = {};

  Future<String> _recordingDir() async {
    final dir = await getApplicationDocumentsDirectory();
    final path = p.join(dir.path, 'recordings');
    await Directory(path).create(recursive: true);
    return path;
  }

  /// 点检：音频 -> 预处理 -> 19 维特征 -> 四态判定，并记录事件。
  Future<CheckResult> check(String deviceId, List<double> rawAudio) async {
    final y = _sampler.preprocess(rawAudio);
    final x = _features.extract(y);
    final pred = _classifier.predict(x);

    double similarity = 0.0;
    final baseline = await store.loadBaseline(deviceId);
    if (baseline != null) {
      final mu = (baseline['mu'] as List?)?.map((e) => (e as num).toDouble()).toList();
      if (mu != null && mu.length == x.length) {
        similarity = 1.0 / (1.0 + norm(_diffSquares(x, mu)) / math.sqrt(x.length));
      }
    }
    String verdict = pred.state == 'fault' ? '异常' : '正常';
    if (baseline != null && similarity < 0.3) verdict = '漂移';

    await store.addEvent(
      deviceId: deviceId,
      state: pred.state,
      confidence: pred.confidence,
      source: 'point_check',
      detail: jsonEncode({'similarity': similarity}),
    );

    return CheckResult(
      deviceId: deviceId,
      state: pred.state,
      stateLabel: kStateLabels[pred.state] ?? pred.state,
      confidence: pred.confidence,
      similarity: similarity,
      verdict: verdict,
    );
  }

  List<double> _diffSquares(List<double> a, List<double> b) {
    final n = math.min(a.length, b.length);
    return List<double>.generate(n, (i) {
      final d = a[i] - b[i];
      return d * d;
    });
  }

  /// 声纹录入：健康状态下的多段音频建立 19 维基线。
  Future<Map<String, dynamic>> enrollBaseline(
      String deviceId, List<List<double>> samples) async {
    final vectors = <List<double>>[];
    for (final s in samples) {
      vectors.add(_features.extract(_sampler.preprocess(s)));
    }
    if (vectors.isEmpty) {
      return {'enrolled': false, 'sample_count': 0, 'fingerprint_dim': 0};
    }
    final mu = List<double>.filled(19, 0.0);
    final sigma = List<double>.filled(19, 0.0);
    for (final v in vectors) {
      for (var i = 0; i < 19; i++) {
        mu[i] += v[i];
      }
    }
    for (var i = 0; i < 19; i++) {
      mu[i] /= vectors.length;
    }
    for (final v in vectors) {
      for (var i = 0; i < 19; i++) {
        final d = v[i] - mu[i];
        sigma[i] += d * d;
      }
    }
    for (var i = 0; i < 19; i++) {
      sigma[i] = math.sqrt(sigma[i] / vectors.length) + 1e-6;
    }
    await store.saveBaseline(deviceId, {'mu': mu, 'sigma': sigma});
    return {
      'enrolled': true,
      'sample_count': vectors.length,
      'fingerprint_dim': 19,
    };
  }

  /// 设备识别指纹录入（96 维高分辨率包络）。
  Future<void> enrollFingerprint(String deviceId, List<List<double>> samples) async {
    final vectors = <List<double>>[];
    for (final s in samples) {
      vectors.add(_features.spectralEnvelope(_sampler.preprocess(s)));
    }
    if (vectors.isEmpty) return;
    final out = List<double>.filled(96, 0.0);
    for (final v in vectors) {
      for (var i = 0; i < 96; i++) {
        out[i] += v[i];
      }
    }
    for (var i = 0; i < 96; i++) {
      out[i] /= vectors.length;
    }
    await store.saveDeviceProfile(deviceId, l2Normalize(out));
  }

  /// 环境噪音样本入库：保存 WAV + 19 维特征 + 96 维包络。
  Future<NoiseSample> addNoiseSample({
    required String label,
    required String name,
    required String location,
    required List<double> rawAudio,
  }) async {
    final y = _sampler.preprocess(rawAudio);
    final feats = _features.extract(y);
    final profile = _features.spectralEnvelope(y);
    final dir = await _recordingDir();
    final fileName = 'noise_${label}_${DateTime.now().millisecondsSinceEpoch}.wav';
    final path = p.join(dir, fileName);
    await _writeWav(path, y);
    final id = await store.addNoiseSample(
      label: label,
      name: name,
      location: location,
      path: path,
      sampleRate: 16000,
      duration: y.length / 16000,
      features: feats,
      rms: rms(y),
      profile: profile,
    );
    return NoiseSample(
      id: id,
      label: label,
      name: name,
      location: location,
      path: path,
      sampleRate: 16000,
      duration: y.length / 16000,
      features: feats,
      rms: rms(y),
      profile: profile,
    );
  }

  Future<List<NoiseSample>> noiseSamples({String? label}) async {
    final rows = await store.noiseSamples(label: label);
    return rows.map(NoiseSample.fromDb).toList();
  }

  /// 噪音匹配。
  Future<NoiseMatch> matchNoise(List<double> rawAudio) async {
    final y = _sampler.preprocess(rawAudio);
    final feats = _features.extract(y);
    final samples = await noiseSamples();
    return _noise.match(feats, samples);
  }

  /// 统一监听：多节点概率平均 + 平滑 + 噪音抑制。
  Future<JudgeResult> judgeDevice(
      String deviceId, List<List<double>> nodeAudios) async {
    final probs = <List<double>>[];
    for (final audio in nodeAudios) {
      final x = _features.extract(_sampler.preprocess(audio));
      probs.add(_classifier.predictProba(x));
    }
    if (probs.isEmpty) {
      return JudgeResult(
          deviceId: deviceId, state: 'idle', stateLabel: '空载',
          confidence: 0, agreement: 0, verdict: '待复核');
    }
    final avg = List<double>.filled(4, 0.0);
    for (final pr in probs) {
      for (var i = 0; i < 4; i++) {
        avg[i] += pr[i];
      }
    }
    for (var i = 0; i < 4; i++) {
      avg[i] /= probs.length;
    }
    var idx = 0;
    for (var i = 1; i < 4; i++) {
      if (avg[i] > avg[idx]) idx = i;
    }
    final rawState = kStates[idx];
    final smoother = _smoothers.putIfAbsent(deviceId, () => StateSmoother());
    final state = smoother.smooth(rawState);

    int agree = 0;
    for (final pr in probs) {
      var top = 0;
      for (var i = 1; i < 4; i++) {
        if (pr[i] > pr[top]) top = i;
      }
      if (top == idx) agree++;
    }
    final agreement = agree / probs.length;

    // 噪音检测
    final noiseMatch = await matchNoise(nodeAudios.first);
    String verdict;
    if (noiseMatch.isNoise) {
      verdict = '环境噪声';
    } else if (agreement < 0.6) {
      verdict = '待复核';
    } else {
      verdict = state == 'fault' ? '异常' : '正常';
    }

    await store.addEvent(
      deviceId: deviceId,
      state: state,
      confidence: avg[idx],
      source: 'monitor',
      detail: jsonEncode({'agreement': agreement, 'noise': noiseMatch.label}),
    );

    return JudgeResult(
      deviceId: deviceId,
      state: state,
      stateLabel: kStateLabels[state] ?? state,
      confidence: avg[idx],
      agreement: agreement,
      verdict: verdict,
    );
  }

  /// 设备身份识别。
  Future<IdentifyResult> identify(List<double> rawAudio, {int topK = 3}) async {
    final y = _sampler.preprocess(rawAudio);
    final feats = _features.extract(y);
    final envelope = _features.spectralEnvelope(y);

    final profiles = <String, List<double>>{};
    for (final deviceId in await store.profileDeviceIds()) {
      final v = await store.loadDeviceProfile(deviceId);
      if (v != null) profiles[deviceId] = v;
    }
    final baselines = <String, List<double>>{};
    for (final d in await store.devices()) {
      final id = d['id'] as String;
      final b = await store.loadBaseline(id);
      if (b != null) {
        final mu = (b['mu'] as List?)?.map((e) => (e as num).toDouble()).toList();
        if (mu != null) baselines[id] = _identifier.fingerprint(mu);
      }
    }
    final samples = await noiseSamples();
    final nm = _noise.match(feats, samples);

    return _identifier.identify(
      rawFeatures: feats,
      rawEnvelope: envelope,
      deviceProfiles: profiles,
      baselineVectors: baselines,
      noiseProfile: nm.isNoise ? _noise.profile(samples, nm.label) : const [],
      noiseSpectral: nm.isNoise ? _noise.spectralProfile(samples, nm.label) : const [],
      noiseLabel: nm.isNoise ? nm.label : null,
      topK: topK,
    );
  }

  /// 实时频谱（供可视化页）：返回 dB 数组。
  List<double> spectrum(List<double> rawAudio, {int nFft = 1024}) {
    final y = _sampler.preprocess(rawAudio);
    final windowed = y.length >= nFft ? y.sublist(y.length - nFft) : y;
    final spec = rfftMagnitude(windowed, nFft);
    return spec.map((v) => 20 * (math.log(v + 1e-10) / math.ln10)).toList();
  }

  Future<void> _writeWav(String path, List<double> samples) async {
    final int16 = samples
        .map((v) => (math.max(-1.0, math.min(1.0, v)) * 32767).round())
        .toList();
    final bytes = <int>[];
    final dataSize = int16.length * 2;
    void writeAscii(String s) => bytes.addAll(s.codeUnits);
    void write32(int v) {
      bytes.add(v & 0xff);
      bytes.add((v >> 8) & 0xff);
      bytes.add((v >> 16) & 0xff);
      bytes.add((v >> 24) & 0xff);
    }
    writeAscii('RIFF');
    write32(36 + dataSize);
    writeAscii('WAVE');
    writeAscii('fmt ');
    write32(16);
    bytes.addAll([1, 0, 1, 0]);
    write32(16000);
    write32(32000);
    bytes.addAll([2, 0, 16, 0]);
    writeAscii('data');
    write32(dataSize);
    for (final s in int16) {
      final v = s < 0 ? s + 65536 : s;
      bytes.add(v & 0xff);
      bytes.add((v >> 8) & 0xff);
    }
    await File(path).writeAsBytes(bytes);
  }
}
