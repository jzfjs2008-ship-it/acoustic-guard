import 'package:flutter_test/flutter_test.dart';
import 'package:acoustic_guard/core/classifier.dart';
import 'package:acoustic_guard/core/classifier_constants.dart';
import 'package:acoustic_guard/core/features.dart';

void main() {
  test('轻量特征维度为 19 且全部有限', () {
    final f = Features();
    final signal = List<double>.generate(
      16000,
      (i) => 0.3 * (i % 2 == 0 ? 1 : -1) + 0.1 * (i % 7 == 0 ? 1 : -1),
    );
    final x = f.extract(signal);
    expect(x.length, 19);
    expect(x.every((v) => v.isFinite), isTrue);
  });

  test('四态分类器对四个质心均判定正确', () {
    final clf = FourStateClassifier();
    for (var i = 0; i < kCentroids.length; i++) {
      final p = clf.predict(kCentroids[i]);
      expect(p.state, kStates[i]);
      expect(p.confidence, greaterThan(0.9));
    }
  });

  test('状态平滑：故障与启停即时透传', () {
    final smoother = StateSmoother();
    expect(smoother.smooth('fault'), 'fault');
    expect(smoother.smooth('start_stop'), 'start_stop');
  });

  test('状态平滑：稳态抖动被多数投票吸收', () {
    final smoother = StateSmoother();
    expect(smoother.smooth('loaded'), 'loaded');
    expect(smoother.smooth('loaded'), 'loaded');
    expect(smoother.smooth('idle'), 'loaded');
  });
}
