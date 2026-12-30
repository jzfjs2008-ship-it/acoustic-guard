import 'dart:async';

import 'package:flutter/services.dart';

/// MethodChannel 封装：与原生层通信，原生层桥接到 Python 核心引擎。
class ApiClient {
  static const _channel = MethodChannel('com.factory.acoustic/engine');
  static const _spectrumChannel = EventChannel('com.factory.acoustic/spectrum');
  static final ApiClient _instance = ApiClient._internal();
  factory ApiClient() => _instance;
  ApiClient._internal();

  Future<Map<dynamic, dynamic>> invoke(String method, [Map<String, dynamic>? args]) async {
    try {
      final result = await _channel.invokeMethod<Map<dynamic, dynamic>>(method, args);
      return result ?? {};
    } on PlatformException catch (e) {
      throw EngineException(e.code, e.message ?? '未知错误');
    }
  }

  /// 实时识别数据流（原生层持续推送 FFT bins）。
  Stream<List<double>> spectrumStream() {
    return _spectrumChannel.receiveBroadcastStream().map((data) {
      final list = (data as List).map((e) => (e as num).toDouble()).toList();
      return list;
    });
  }
}

class EngineException implements Exception {
  final String code;
  final String message;
  EngineException(this.code, this.message);

  @override
  String toString() => 'EngineException($code): $message';
}
