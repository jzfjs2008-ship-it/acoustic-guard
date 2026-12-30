/// 轻量特征提取：与 Python core/features.py 数值对齐。
/// extract() 返回 19 维 [RMS, ZCR, flux, mel_0..15]。
/// spectralEnvelope() 返回 96 维设备指纹（零均值单位长度）。
library;

import 'dart:math' as math;
import 'dsp.dart';

class Features {
  final int sampleRate;
  late final List<double> _hanning1024;
  late final List<double> _hanning4096;
  late final List<List<double>> _mel16;

  Features({this.sampleRate = 16000}) {
    _hanning1024 = hanning(1024);
    _hanning4096 = hanning(4096);
    _mel16 = melFilterbank(sampleRate, 1024, 16);
  }

  /// 分帧：补零到 nFft 后按 hop 切窗。
  List<List<double>> _frames(List<double> y, int nFft, int hop) {
    final x = List<double>.from(y);
    if (x.length < nFft) {
      x.addAll(List<double>.filled(nFft - x.length, 0.0));
    }
    final out = <List<double>>[];
    for (var i = 0; i + nFft <= x.length; i += hop) {
      out.add(x.sublist(i, i + nFft));
    }
    if (out.isEmpty) out.add(x.sublist(0, nFft));
    return out;
  }

  /// 19 维端侧特征（四态分类器输入）。
  List<double> extract(List<double> input, {int nFft = 1024, int hop = 256, int nMels = 16}) {
    final frames = _frames(input, nFft, hop);
    final n = frames.length;

    // energy = mean(sum(frame^2))
    var energySum = 0.0;
    // zcr = mean(|diff(sign(frame))|.sum())/nFft
    var zcrSum = 0.0;
    // 幅度谱矩阵
    final windowed = <List<double>>[];
    for (final f in frames) {
      var s = 0.0;
      var signChanges = 0;
      double? prevSign;
      final w = List<double>.filled(nFft, 0.0);
      for (var i = 0; i < nFft; i++) {
        final v = f[i];
        s += v * v;
        final sg = v > 0 ? 1.0 : (v < 0 ? -1.0 : 0.0);
        if (prevSign != null && sg != prevSign) signChanges++;
        prevSign = sg;
        w[i] = v * (i < _hanning1024.length ? _hanning1024[i] : 1.0);
      }
      energySum += s;
      zcrSum += signChanges;
      windowed.add(w);
    }
    final energy = energySum / n;
    final zcr = (zcrSum / n) / nFft;

    final specs = windowed.map((w) => rfftMagnitude(w, nFft)).toList();
    // flux = mean(|diff(spec, axis=0)|)
    var flux = 0.0;
    if (specs.length > 1) {
      var fs = 0.0;
      var cnt = 0;
      for (var t = 1; t < specs.length; t++) {
        for (var k = 0; k < specs[t].length; k++) {
          fs += (specs[t][k] - specs[t - 1][k]).abs();
          cnt++;
        }
      }
      flux = cnt > 0 ? fs / cnt : 0.0;
    }

    // mel_energy = (spec @ fb.T).mean(axis=0)，不做归一化
    final melEnergy = List<double>.filled(nMels, 0.0);
    for (final spec in specs) {
      for (var m = 0; m < nMels; m++) {
        var s = 0.0;
        final row = _mel16[m];
        for (var k = 0; k < spec.length && k < row.length; k++) {
          s += spec[k] * row[k];
        }
        melEnergy[m] += s;
      }
    }
    for (var m = 0; m < nMels; m++) {
      melEnergy[m] /= n;
    }

    return [math.sqrt(energy), zcr, flux, ...melEnergy];
  }

  /// 96 维高分辨率对数频带包络（设备身份指纹）。
  List<double> spectralEnvelope(List<double> input,
      {int nFft = 4096, int bands = 96, double fMin = 20.0, double fMax = 4000.0}) {
    final frames = _frames(input, nFft, nFft ~/ 2);
    // power = mean(|rfft(frame*hanning)|^2)
    final power = List<double>.filled(nFft ~/ 2 + 1, 0.0);
    for (final f in frames) {
      final w = List<double>.filled(nFft, 0.0);
      for (var i = 0; i < nFft; i++) {
        w[i] = f[i] * _hanning4096[i];
      }
      final spec = rfft(w, nFft);
      for (var k = 0; k < power.length; k++) {
        power[k] += spec.re[k] * spec.re[k] + spec.im[k] * spec.im[k];
      }
    }
    for (var k = 0; k < power.length; k++) {
      power[k] /= frames.length;
    }

    final maxF = math.min(fMax, sampleRate / 2 - 1);
    final logMin = math.log(fMin) / math.ln10;
    final logMax = math.log(maxF) / math.ln10;
    final edges = List<double>.generate(bands + 1,
        (i) => math.pow(10.0, logMin + (logMax - logMin) * i / bands).toDouble());

    final envelope = List<double>.filled(bands, 0.0);
    for (var b = 0; b < bands; b++) {
      final lo = edges[b], hi = edges[b + 1];
      var s = 0.0;
      for (var k = 0; k < power.length; k++) {
        final freq = k * sampleRate / nFft;
        if (freq >= lo && freq < hi) s += power[k];
      }
      envelope[b] = log1p(s);
    }
    return zeroMeanUnit(envelope);
  }
}
