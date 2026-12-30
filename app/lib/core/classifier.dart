/// 四态分类器（最近质心 + z-score 标准化），与 Python core/classifier.py 对齐。
/// 常量由 Python 训练后导出到 classifier_constants.dart。
library;

import 'dart:math' as math;
import 'classifier_constants.dart';

const List<String> kStates = ['idle', 'loaded', 'start_stop', 'fault'];
const Map<String, String> kStateLabels = {
  'idle': '空载',
  'loaded': '负载',
  'start_stop': '启停',
  'fault': '故障',
};

class Prediction {
  final String state;
  final double confidence;
  final List<double> proba;

  Prediction({required this.state, required this.confidence, required this.proba});
}

class FourStateClassifier {
  late final List<List<double>> _cn;

  FourStateClassifier() {
    // cn[c] = (centroid[c] - mu) / sigma
    _cn = kCentroids.map((row) {
      return List<double>.generate(row.length, (k) => (row[k] - kMu[k]) / kSigma[k]);
    }).toList();
  }

  /// 返回四态概率 [idle, loaded, start_stop, fault]。
  List<double> predictProba(List<double> x) {
    final xn = List<double>.generate(x.length, (k) => (x[k] - kMu[k]) / kSigma[k]);
    final scores = List<double>.filled(4, 0.0);
    for (var c = 0; c < 4; c++) {
      var d = 0.0;
      final cn = _cn[c];
      final n = math.min(xn.length, cn.length);
      for (var k = 0; k < n; k++) {
        final diff = xn[k] - cn[k];
        d += diff * diff;
      }
      scores[c] = 1.0 / (d + 1e-6);
    }
    final total = scores.fold(0.0, (a, b) => a + b);
    return scores.map((s) => s / total).toList();
  }

  Prediction predict(List<double> x) {
    final proba = predictProba(x);
    var idx = 0;
    for (var i = 1; i < proba.length; i++) {
      if (proba[i] > proba[idx]) idx = i;
    }
    return Prediction(state: kStates[idx], confidence: proba[idx], proba: proba);
  }
}

/// 状态平滑：fault/start_stop 即时透传；idle/loaded 近 3 帧多数投票，平票倾向当前。
class StateSmoother {
  final int window;
  final List<String> _history = [];

  StateSmoother({this.window = 3});

  String smooth(String state) {
    if (state == 'fault' || state == 'start_stop') {
      _history.clear();
      return state;
    }
    _history.add(state);
    if (_history.length > window) _history.removeAt(0);
    final counts = <String, int>{};
    for (final s in _history) {
      counts[s] = (counts[s] ?? 0) + 1;
    }
    var best = state;
    var bestCount = 0;
    for (final entry in counts.entries) {
      if (entry.value > bestCount ||
          (entry.value == bestCount && entry.key == state)) {
        best = entry.key;
        bestCount = entry.value;
      }
    }
    return best;
  }

  void reset() => _history.clear();
}
