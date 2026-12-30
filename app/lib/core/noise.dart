/// 环境噪音库：与 Python core/noise.py 对齐的匹配打分。
library;

import 'dart:math' as math;
import 'dsp.dart';
import 'models.dart';

const double kNoiseThreshold = 0.72;
const List<String> kNoiseLabels = ['forklift', 'rain', 'voice', 'horn', 'crane', 'other'];

class NoiseMatch {
  final bool isNoise;
  final String label;
  final String labelName;
  final double confidence;
  final int? sampleId;
  final double threshold;

  NoiseMatch({
    required this.isNoise,
    required this.label,
    required this.labelName,
    required this.confidence,
    this.sampleId,
    required this.threshold,
  });
}

class NoiseLibrary {
  /// 19 维特征 -> 16 维 mel 形状（减均值 + L2）。
  List<double> _shape(List<double> features) {
    if (features.length < 19) return [];
    return zeroMeanUnit(features.sublist(3, 19));
  }

  double _ratioScore(double a, double b) {
    final ratio = (a.abs() + 1e-6) / (b.abs() + 1e-6);
    return math.exp(-(math.log(ratio)).abs());
  }

  /// 打分 = 0.70*shape + 0.12*zcr + 0.10*flux + 0.08*rms。
  double score(List<double> f, List<double> s) {
    if (f.length < 19 || s.length < 19) return 0.0;
    final sf = _shape(f);
    final ss = _shape(s);
    final shape01 = 0.5 + 0.5 * math.max(-1.0, math.min(1.0, dot(sf, ss)));
    final zcr = _ratioScore(f[1], s[1]);
    final flux = _ratioScore(f[2], s[2]);
    final rms = _ratioScore(f[0], s[0]);
    return 0.70 * shape01 + 0.12 * zcr + 0.10 * flux + 0.08 * rms;
  }

  /// 用样本列表匹配环境噪音（阈值 0.72）。
  NoiseMatch match(List<double> features, List<NoiseSample> samples,
      {double threshold = kNoiseThreshold}) {
    var bestScore = 0.0;
    String bestLabel = '';
    int? bestId;
    for (final s in samples) {
      final sc = score(features, s.features);
      if (sc > bestScore) {
        bestScore = sc;
        bestLabel = s.label;
        bestId = s.id;
      }
    }
    return NoiseMatch(
      isNoise: bestScore >= threshold,
      label: bestLabel,
      labelName: kNoiseLabelNames[bestLabel] ?? bestLabel,
      confidence: bestScore,
      sampleId: bestId,
      threshold: threshold,
    );
  }

  /// 该类样本 19 维特征的逐维均值（供特征域谱减）。
  List<double> profile(List<NoiseSample> samples, String label) {
    final list = samples.where((s) => s.label == label && s.features.length == 19).toList();
    if (list.isEmpty) return [];
    final out = List<double>.filled(19, 0.0);
    for (final s in list) {
      for (var i = 0; i < 19; i++) {
        out[i] += s.features[i];
      }
    }
    return out.map((v) => v / list.length).toList();
  }

  /// 该类样本 96 维包络的均值 + L2 归一化（供设备识别补偿）。
  List<double> spectralProfile(List<NoiseSample> samples, String label) {
    final list = samples.where((s) => s.label == label && s.profile.length == 96).toList();
    if (list.isEmpty) return [];
    final out = List<double>.filled(96, 0.0);
    for (final s in list) {
      for (var i = 0; i < 96; i++) {
        out[i] += s.profile[i];
      }
    }
    for (var i = 0; i < 96; i++) {
      out[i] /= list.length;
    }
    return l2Normalize(out);
  }
}
