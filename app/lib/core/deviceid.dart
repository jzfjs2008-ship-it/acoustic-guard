/// 设备身份识别：与 Python core/deviceid.py 对齐的归一化 Mel 形状指纹与余弦比对。
library;

import 'dart:math' as math;
import 'dsp.dart';

const double kIdThreshold = 0.62;

class IdentifyCandidate {
  final String deviceId;
  final double similarity;
  final double rawScore;

  IdentifyCandidate({
    required this.deviceId,
    required this.similarity,
    required this.rawScore,
  });
}

class IdentifyResult {
  final String deviceId;
  final double similarity;
  final List<IdentifyCandidate> topK;
  final String? noiseLabel;

  IdentifyResult({
    required this.deviceId,
    required this.similarity,
    required this.topK,
    this.noiseLabel,
  });

  bool get identified => deviceId.isNotEmpty && similarity >= kIdThreshold;
}

class DeviceIdentifier {
  /// cos01 = 0.5 + 0.5*clip(cos, -1, 1)。
  double _cosine01(List<double> a, List<double> b) {
    final n = math.min(a.length, b.length);
    if (n == 0) return 0.0;
    var d = 0.0, na = 0.0, nb = 0.0;
    for (var i = 0; i < n; i++) {
      d += a[i] * b[i];
      na += a[i] * a[i];
      nb += b[i] * b[i];
    }
    final denom = math.sqrt(na) * math.sqrt(nb);
    if (denom < 1e-12) return 0.0;
    final cos = d / denom;
    return 0.5 + 0.5 * math.max(-1.0, math.min(1.0, cos));
  }

  /// 18 维归一化 Mel 形状指纹（16 mel + 2 辅助）。
  List<double> fingerprint(List<double> features) {
    if (features.length < 19) return [];
    final mel = features.sublist(3, 19).map((v) => log1p(math.max(v, 0.0))).toList();
    final zeroMean = zeroMeanUnit(mel);
    final aux = [
      0.12 * (math.log(features[1] + 1e-4) / math.ln10),
      0.08 * (math.log(features[2] + 1e-6) / math.ln10),
    ];
    return l2Normalize([...zeroMean, ...aux]);
  }

  /// 特征域谱减（低分辨率 19 维域）。
  List<double> enhanceFeatures(List<double> x, List<double> noiseProfile) {
    if (noiseProfile.length != 19 || x.length != 19) return x;
    final out = List<double>.from(x);
    final melX = out.sublist(3, 19).map((v) => math.max(v, 0.0)).toList();
    final melN = noiseProfile.sublist(3, 19).map((v) => math.max(v, 0.0)).toList();
    final denom = dot(melN, melN);
    if (denom < 1e-12) return out;
    final gain = math.max(0.0, math.min(1.0, dot(melX, melN) / denom));
    for (var i = 0; i < 16; i++) {
      out[3 + i] = math.max(melX[i] - 0.85 * gain * melN[i], 0.0);
    }
    out[0] = math.max(out[0] - 0.85 * gain * noiseProfile[0].abs(), 0.0);
    out[1] = math.max(out[1] - 0.25 * gain * noiseProfile[1].abs(), 0.0);
    out[2] = math.max(out[2] - 0.25 * gain * noiseProfile[2].abs(), 0.0);
    return out;
  }

  /// 特征域谱减（高分辨率 96 维包络域）。
  List<double> enhanceEnvelope(List<double> x, List<double> noiseProfile) {
    if (noiseProfile.length != x.length) return x;
    final denom = dot(noiseProfile, noiseProfile);
    if (denom < 1e-12) return x;
    final gain = math.max(0.0, math.min(1.0, dot(x, noiseProfile) / denom));
    final out = x
        .asMap()
        .map((i, v) => MapEntry(i, math.max(v - 0.45 * gain * noiseProfile[i], 0.0)))
        .values
        .toList();
    return l2Normalize(out);
  }

  /// 识别：给定 19 维特征、96 维包络、各设备指纹与基线向量。
  IdentifyResult identify({
    required List<double> rawFeatures,
    required List<double> rawEnvelope,
    required Map<String, List<double>> deviceProfiles, // 96 维
    required Map<String, List<double>> baselineVectors, // 18 维
    List<double> noiseProfile = const [],
    List<double> noiseSpectral = const [],
    String? noiseLabel,
    int topK = 3,
  }) {
    final enhancedHi = noiseSpectral.isNotEmpty
        ? enhanceEnvelope(rawEnvelope, noiseSpectral)
        : rawEnvelope;
    final enhancedLo = noiseProfile.isNotEmpty
        ? enhanceFeatures(rawFeatures, noiseProfile)
        : rawFeatures;
    final queryLo = fingerprint(enhancedLo);

    final candidates = <IdentifyCandidate>[];
    for (final entry in deviceProfiles.entries) {
      final hiScore = _cosine01(enhancedHi, entry.value);
      final rawScore = _cosine01(rawEnvelope, entry.value);
      candidates.add(IdentifyCandidate(
          deviceId: entry.key, similarity: hiScore, rawScore: rawScore));
    }
    for (final entry in baselineVectors.entries) {
      if (deviceProfiles.containsKey(entry.key)) continue;
      candidates.add(IdentifyCandidate(
          deviceId: entry.key,
          similarity: _cosine01(queryLo, entry.value),
          rawScore: _cosine01(fingerprint(rawFeatures), entry.value)));
    }
    candidates.sort((a, b) => b.similarity.compareTo(a.similarity));
    final k = math.max(1, math.min(topK, 10));
    final best = candidates.isEmpty ? null : candidates.first;
    return IdentifyResult(
      deviceId: (best != null && best.similarity >= kIdThreshold) ? best.deviceId : '',
      similarity: best?.similarity ?? 0.0,
      topK: candidates.take(k).toList(),
      noiseLabel: noiseLabel,
    );
  }
}
