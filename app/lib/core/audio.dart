/// 音频预处理：与 Python core/audio.py 的 Sampler.preprocess 对齐。
/// 削波压缩 + 一阶高通 IIR + VAD。
library;

import 'dart:math' as math;

class AudioPreprocessor {
  final int sampleRate;
  final double highpassHz;
  final double clipThreshold;

  AudioPreprocessor({
    this.sampleRate = 16000,
    this.highpassHz = 80.0,
    this.clipThreshold = 0.98,
  });

  /// 预加重 + 高通滤波 + 削波压缩。
  List<double> preprocess(List<double> input) {
    if (input.isEmpty) return [];
    var y = List<double>.from(input);
    var maxAbs = 0.0;
    for (final v in y) {
      final a = v.abs();
      if (a > maxAbs) maxAbs = a;
    }
    if (maxAbs >= clipThreshold) {
      final scale = (clipThreshold * 0.95) / maxAbs;
      y = y.map((v) => v * scale).toList();
    }
    final rc = 1.0 / (2 * math.pi * highpassHz);
    final a = rc / (rc + 1.0 / sampleRate);
    final out = List<double>.filled(y.length, 0.0);
    var prev = 0.0;
    for (var i = 0; i < y.length; i++) {
      final before = i > 0 ? y[i - 1] : 0.0;
      out[i] = a * (prev + y[i] - before);
      prev = out[i];
    }
    return out;
  }

  /// VAD：短时 RMS < 0.01 判静音。
  bool isSilent(List<double> y, {double threshold = 0.01}) {
    if (y.isEmpty) return true;
    var s = 0.0;
    for (final v in y) {
      s += v * v;
    }
    return math.sqrt(s / y.length) < threshold;
  }

  /// 线性重采样到 16kHz（对应 Python noise.py::_resample）。
  List<double> resampleTo16k(List<double> samples, int sampleRate) {
    if (sampleRate == 16000 || samples.isEmpty) return samples;
    final n = (samples.length * 16000 / sampleRate).floor();
    if (n <= 0) return [];
    final out = List<double>.filled(n, 0.0);
    for (var i = 0; i < n; i++) {
      final pos = i * (samples.length - 1) / (n - 1);
      final lo = pos.floor();
      final hi = math.min(lo + 1, samples.length - 1);
      final t = pos - lo;
      out[i] = samples[lo] * (1 - t) + samples[hi] * t;
    }
    return out;
  }
}
