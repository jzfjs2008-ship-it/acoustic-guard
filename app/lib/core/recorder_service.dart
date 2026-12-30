/// 麦克风录音：16kHz 单声道 PCM，返回 Float32 采样值。
library;

import 'dart:async';
import 'dart:io';
import 'dart:typed_data';
import 'package:permission_handler/permission_handler.dart';
import 'package:record/record.dart';
import 'package:path_provider/path_provider.dart';
import 'package:path/path.dart' as p;

class RecorderService {
  final AudioRecorder _recorder = AudioRecorder();
  bool _recording = false;

  bool get isRecording => _recording;

  Future<bool> ensurePermission() async {
    final status = await Permission.microphone.request();
    return status.isGranted;
  }

  /// 录制指定秒数，返回 16kHz 单声道 float 采样。
  Future<List<double>> recordFor(int seconds) async {
    if (!await ensurePermission()) {
      throw StateError('未获得麦克风权限');
    }
    final dir = await getTemporaryDirectory();
    final path = p.join(dir.path, 'capture_${DateTime.now().millisecondsSinceEpoch}.wav');
    const config = RecordConfig(
      encoder: AudioEncoder.pcm16bits,
      sampleRate: 16000,
      numChannels: 1,
      echoCancel: false,
      noiseSuppress: false,
      autoGain: false,
    );
    await _recorder.start(config, path: path);
    _recording = true;
    await Future<void>.delayed(Duration(seconds: seconds));
    final out = await _recorder.stop();
    _recording = false;
    if (out == null) return [];
    return _readPcm16(out);
  }

  Future<void> stop() async {
    if (_recording) {
      await _recorder.stop();
      _recording = false;
    }
  }

  /// 解析 WAV（PCM16）为 [-1,1] 的 float 采样，跳过 RIFF 头。
  Future<List<double>> _readPcm16(String path) async {
    final bytes = await File(path).readAsBytes();
    if (bytes.length < 44) return [];
    // 查找 data 块
    int dataOffset = 12;
    while (dataOffset + 8 <= bytes.length) {
      final id = String.fromCharCodes(bytes.sublist(dataOffset, dataOffset + 4));
      final size = bytes[dataOffset + 4] |
          (bytes[dataOffset + 5] << 8) |
          (bytes[dataOffset + 6] << 16) |
          (bytes[dataOffset + 7] << 24);
      if (id == 'data') {
        final pcm = Uint8List.sublistView(bytes, dataOffset + 8, dataOffset + 8 + size);
        final out = <double>[];
        for (var i = 0; i + 1 < pcm.length; i += 2) {
          final raw = pcm[i] | (pcm[i + 1] << 8);
          final signed = raw > 32767 ? raw - 65536 : raw;
          out.add(signed / 32768.0);
        }
        return out;
      }
      dataOffset += 8 + size + (size.isOdd ? 1 : 0);
    }
    return [];
  }

  void dispose() => _recorder.dispose();
}
