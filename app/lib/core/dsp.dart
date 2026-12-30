/// 离线 DSP 基础：实数 FFT（radix-2 Cooley-Tukey）、窗函数与向量运算。
/// 与 Python 端 numpy.fft.rfft / np.hanning 数值对齐。
library;

import 'dart:math' as math;

/// 计算实数序列的幅度谱（rfft 的 abs），长度为 n~/2+1。
/// [n] 必须为 2 的幂；不足处由调用方补零。
List<double> rfftMagnitude(List<double> samples, int n) {
  final re = List<double>.filled(n, 0.0);
  final im = List<double>.filled(n, 0.0);
  for (var i = 0; i < samples.length && i < n; i++) {
    re[i] = samples[i];
  }
  _fftInPlace(re, im, false);
  final half = n ~/ 2 + 1;
  final out = List<double>.filled(half, 0.0);
  for (var k = 0; k < half; k++) {
    out[k] = math.sqrt(re[k] * re[k] + im[k] * im[k]);
  }
  return out;
}

/// 计算复数 rfft（供需要相位的场景）。
({List<double> re, List<double> im}) rfft(List<double> samples, int n) {
  final re = List<double>.filled(n, 0.0);
  final im = List<double>.filled(n, 0.0);
  for (var i = 0; i < samples.length && i < n; i++) {
    re[i] = samples[i];
  }
  _fftInPlace(re, im, false);
  final half = n ~/ 2 + 1;
  return (
    re: re.sublist(0, half),
    im: im.sublist(0, half),
  );
}

void _fftInPlace(List<double> re, List<double> im, bool inverse) {
  final n = re.length;
  // 位反转置换
  for (var i = 1, j = 0; i < n; i++) {
    var bit = n >> 1;
    while (j & bit != 0) {
      j ^= bit;
      bit >>= 1;
    }
    j ^= bit;
    if (i < j) {
      final tr = re[i]; re[i] = re[j]; re[j] = tr;
      final ti = im[i]; im[i] = im[j]; im[j] = ti;
    }
  }
  // 蝶形迭代
  for (var len = 2; len <= n; len <<= 1) {
    final ang = (inverse ? 2 : -2) * math.pi / len;
    final wLenRe = math.cos(ang);
    final wLenIm = math.sin(ang);
    for (var i = 0; i < n; i += len) {
      var wRe = 1.0;
      var wIm = 0.0;
      final half = len >> 1;
      for (var j = 0; j < half; j++) {
        final uRe = re[i + j];
        final uIm = im[i + j];
        final vRe = re[i + j + half] * wRe - im[i + j + half] * wIm;
        final vIm = re[i + j + half] * wIm + im[i + j + half] * wRe;
        re[i + j] = uRe + vRe;
        im[i + j] = uIm + vIm;
        re[i + j + half] = uRe - vRe;
        im[i + j + half] = uIm - vIm;
        final nextRe = wRe * wLenRe - wIm * wLenIm;
        wIm = wRe * wLenIm + wIm * wLenRe;
        wRe = nextRe;
      }
    }
  }
  if (inverse) {
    for (var i = 0; i < n; i++) {
      re[i] /= n;
      im[i] /= n;
    }
  }
}

/// numpy.hanning(n) 对称窗：0.5 - 0.5*cos(2*pi*n/(N-1))。
List<double> hanning(int n) {
  if (n <= 1) return List<double>.filled(n, 1.0);
  return List<double>.generate(
    n,
    (i) => 0.5 - 0.5 * math.cos(2 * math.pi * i / (n - 1)),
  );
}

/// 常用数学辅助（dart:math 未提供 log10/log1p）。
double log10(double x) => math.log(x) / math.ln10;
double log1p(double x) => math.log(1.0 + x);

/// 麦尔频率转换（Hz -> mel）。
double hzToMel(double hz) => 2595.0 * log10(1.0 + hz / 700.0);

/// 麦尔频率转换（mel -> Hz）。
double melToHz(double mel) => 700.0 * (math.pow(10.0, mel / 2595.0) - 1.0);

/// 标准三角 Mel 滤波器组，返回 [n_mels][n_freqs]。
List<List<double>> melFilterbank(int sampleRate, int nFft, int nMels) {
  final nFreqs = nFft ~/ 2 + 1;
  final melPoints = _linspace(0.0, hzToMel(sampleRate / 2.0), nMels + 2);
  final hzPoints = melPoints.map(melToHz).toList();
  final bins = hzPoints
      .map((h) => (h / (sampleRate / 2.0) * (nFreqs - 1)).floor())
      .toList();
  final fb = List<List<double>>.generate(
    nMels,
    (_) => List<double>.filled(nFreqs, 0.0),
  );
  for (var m = 1; m <= nMels; m++) {
    final left = bins[m - 1];
    final center = bins[m];
    final right = bins[m + 1];
    if (center > left) {
      for (var k = left; k < center; k++) {
        fb[m - 1][k] = (k - left) / (center - left);
      }
    }
    if (right > center) {
      for (var k = center; k < right; k++) {
        fb[m - 1][k] = (right - k) / (right - center);
      }
    }
  }
  return fb;
}

List<double> _linspace(double start, double end, int n) {
  if (n <= 1) return [start];
  final step = (end - start) / (n - 1);
  return List<double>.generate(n, (i) => start + step * i);
}

double mean(List<double> x) {
  if (x.isEmpty) return 0.0;
  var s = 0.0;
  for (final v in x) {
    s += v;
  }
  return s / x.length;
}

double rms(List<double> x) {
  if (x.isEmpty) return 0.0;
  var s = 0.0;
  for (final v in x) {
    s += v * v;
  }
  return math.sqrt(s / x.length);
}

double dot(List<double> a, List<double> b) {
  final n = math.min(a.length, b.length);
  var s = 0.0;
  for (var i = 0; i < n; i++) {
    s += a[i] * b[i];
  }
  return s;
}

double norm(List<double> x) => math.sqrt(dot(x, x));

/// 将向量减均值后做 L2 归一化（零均值单位长度）。
List<double> zeroMeanUnit(List<double> x) {
  if (x.isEmpty) return [];
  final m = mean(x);
  final y = x.map((v) => v - m).toList();
  final n = norm(y);
  if (n <= 1e-9) return List<double>.filled(x.length, 0.0);
  return y.map((v) => v / n).toList();
}

/// L2 归一化。
List<double> l2Normalize(List<double> x) {
  final n = norm(x);
  if (n < 1e-12) return List<double>.filled(x.length, 0.0);
  return x.map((v) => v / n).toList();
}
