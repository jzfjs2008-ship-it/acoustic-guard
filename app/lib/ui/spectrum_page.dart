library;

import 'dart:async';
import 'package:flutter/material.dart';
import '../core/app_theme.dart';
import '../core/offline_engine.dart';
import '../core/recorder_service.dart';
import 'widgets.dart';

class SpectrumPage extends StatefulWidget {
  const SpectrumPage({super.key});

  @override
  State<SpectrumPage> createState() => _SpectrumPageState();
}

class _SpectrumPageState extends State<SpectrumPage> {
  final _engine = OfflineEngine();
  final _recorder = RecorderService();
  Timer? _timer;
  List<double> _spectrum = [];
  List<double> _peakHold = [];
  bool _running = false;
  bool _capturing = false;
  String? _error;
  double _peakDb = -100;
  double _peakFreq = 0;

  Future<void> _start() async {
    setState(() {
      _error = null;
      _running = true;
    });
    try {
      if (!await _recorder.ensurePermission()) {
        throw StateError('未获得麦克风权限，请在系统设置中允许');
      }
      _timer = Timer.periodic(const Duration(milliseconds: 1200), (_) async {
        if (!_running || _capturing) return;
        _capturing = true;
        try {
          final audio = await _recorder.recordFor(1);
          if (audio.isEmpty) return;
          final spec = _engine.spectrum(audio);
          if (!mounted) return;
          setState(() {
            _spectrum = spec;
            if (_peakHold.length != spec.length) {
              _peakHold = List<double>.filled(spec.length, -100);
            }
            for (var i = 0; i < spec.length; i++) {
              if (spec[i] > _peakHold[i]) _peakHold[i] = spec[i];
            }
            _peakDb = -100;
            _peakFreq = 0;
            for (var i = 0; i < spec.length; i++) {
              if (spec[i] > _peakDb) {
                _peakDb = spec[i];
                _peakFreq = i * 16000 / 2 / spec.length;
              }
            }
          });
        } catch (e) {
          if (mounted) setState(() => _error = '采集失败：$e');
        } finally {
          _capturing = false;
        }
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _running = false;
          _error = '启动失败：$e';
        });
      }
    }
  }

  void _stop() {
    _timer?.cancel();
    _timer = null;
    _running = false;
    _recorder.stop();
    setState(() {});
  }

  void _reset() {
    _peakHold = List<double>.filled(_spectrum.length, -100);
    setState(() {});
  }

  @override
  void dispose() {
    _timer?.cancel();
    _recorder.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(AppTheme.spacing),
      children: [
        SectionHeader(Icons.show_chart, '实时识别',
            subtitle: '实时显示环境声音的频率分布，仅作可视化，不绑定设备'),
        const SizedBox(height: 16),
        Card(
          clipBehavior: Clip.antiAlias,
          child: AspectRatio(
            aspectRatio: 1.6,
            child: CustomPaint(
              painter: _SpectrumPainter(_spectrum, _peakHold),
              size: Size.infinite,
            ),
          ),
        ),
        const SizedBox(height: 10),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            const _LegendDot(color: Color(0xFF4F8CFF), label: '实时'),
            const _LegendDot(color: Colors.pinkAccent, label: '历史峰值'),
            const _LegendDot(color: Color(0xFFFFB020), label: '峰值点'),
          ],
        ),
        const SizedBox(height: 16),
        Row(
          children: [
            MetricTile(
                '实时峰值',
                _spectrum.isEmpty
                    ? '—'
                    : '${_peakDb.toStringAsFixed(0)} dB',
                color: AppTheme.info),
            const SizedBox(width: 10),
            MetricTile(
                '峰值频率',
                _spectrum.isEmpty
                    ? '—'
                    : '${(_peakFreq / 1000).toStringAsFixed(2)} kHz',
                color: AppTheme.warning),
          ],
        ),
        const SizedBox(height: 20),
        Row(
          children: [
            Expanded(
              flex: 2,
              child: FilledButton.icon(
                onPressed: _running ? null : _start,
                icon: const Icon(Icons.mic_none),
                label: Text(_running ? '采集中…' : '开始采集'),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: OutlinedButton.icon(
                onPressed: _reset,
                icon: const Icon(Icons.restart_alt),
                label: const Text('清零'),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: OutlinedButton.icon(
                onPressed: _running ? _stop : null,
                icon: const Icon(Icons.stop),
                label: const Text('停止'),
              ),
            ),
          ],
        ),
        if (_error != null) ...[
          const SizedBox(height: 16),
          ErrorBanner(_error!, onRetry: _start),
        ],
        if (_spectrum.isEmpty && _error == null)
          Padding(
            padding: const EdgeInsets.only(top: 16),
            child: EmptyState(Icons.show_chart, '点击“开始采集”查看实时频谱'),
          ),
      ],
    );
  }
}

class _LegendDot extends StatelessWidget {
  final Color color;
  final String label;
  const _LegendDot({required this.color, required this.label});

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(width: 12, height: 3, color: color),
        const SizedBox(width: 6),
        Text(label, style: Theme.of(context).textTheme.bodySmall),
      ],
    );
  }
}

class _SpectrumPainter extends CustomPainter {
  final List<double> spectrum;
  final List<double> peak;

  _SpectrumPainter(this.spectrum, this.peak);

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(
        Offset.zero & size,
        Paint()..color = const Color(0xFF070B14));
    if (spectrum.isEmpty) return;

    const dbMin = -100.0;
    const dbMax = 0.0;
    final grid = Paint()
      ..color = const Color(0x22FFFFFF)
      ..strokeWidth = 0.5;
    for (var i = 0; i <= 4; i++) {
      final y = size.height * i / 4;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), grid);
    }

    double toY(double db) => size.height -
        ((db - dbMin) / (dbMax - dbMin)).clamp(0.0, 1.0) * size.height;

    _drawCurve(
        canvas,
        peak,
        toY,
        Paint()
          ..color = Colors.pinkAccent.withValues(alpha: 0.7)
          ..strokeWidth = 1
          ..style = PaintingStyle.stroke,
        size);

    _drawCurve(
        canvas,
        spectrum,
        toY,
        Paint()
          ..color = const Color(0xFF4F8CFF)
          ..strokeWidth = 1.4
          ..style = PaintingStyle.stroke,
        size);

    // 实时最高点标记
    var maxIdx = 0;
    for (var i = 1; i < spectrum.length; i++) {
      if (spectrum[i] > spectrum[maxIdx]) maxIdx = i;
    }
    final px = maxIdx / (spectrum.length - 1) * size.width;
    final py = toY(spectrum[maxIdx]);
    canvas.drawCircle(
        Offset(px, py),
        3.5,
        Paint()..color = const Color(0xFFFFB020));
  }

  void _drawCurve(Canvas canvas, List<double> data, double Function(double) toY,
      Paint paint, Size size) {
    if (data.length < 2) return;
    final path = Path();
    for (var i = 0; i < data.length; i++) {
      final x = i / (data.length - 1) * size.width;
      final y = toY(data[i]);
      if (i == 0) {
        path.moveTo(x, y);
      } else {
        path.lineTo(x, y);
      }
    }
    canvas.drawPath(path, paint);
  }

  @override
  bool shouldRepaint(covariant _SpectrumPainter old) => true;
}
