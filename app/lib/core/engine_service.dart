import 'api_client.dart';
import 'models.dart';

/// 业务服务层：对齐 Python AcousticEngine 的公开 API。
class EngineService {
  final ApiClient _api = ApiClient();

  // 设备台账
  Future<void> addDevice(String id, {String name = '', String type = '', String location = ''}) =>
      _api.invoke('addDevice', {'id': id, 'name': name, 'type': type, 'location': location});

  Future<List<Device>> devices() async {
    final r = await _api.invoke('devices');
    final list = (r['devices'] as List? ?? []);
    return list.map((e) => Device.fromJson(e)).toList();
  }

  // 点检
  Future<void> setBaseline(String deviceId, List<String> audioPaths) =>
      _api.invoke('setBaseline', {'device_id': deviceId, 'audio_paths': audioPaths});

  Future<CheckResult> check(String deviceId, String audioPath) async {
    final r = await _api.invoke('check', {'device_id': deviceId, 'audio_path': audioPath});
    return CheckResult.fromJson(r);
  }

  // 统一监听判断
  Future<void> registerNode(String nodeId, String deviceId, {String area = ''}) =>
      _api.invoke('registerNode', {'node_id': nodeId, 'device_id': deviceId, 'area': area});

  Future<List<double>> nodeReport(String nodeId, String audioPath) async {
    final r = await _api.invoke('nodeReport', {'node_id': nodeId, 'audio_path': audioPath});
    return (r['report'] as List? ?? []).map((e) => (e as num).toDouble()).toList();
  }

  Future<JudgeResult> judgeDevice(String deviceId, List<List<double>> reports) async {
    final r = await _api.invoke('judgeDevice', {
      'device_id': deviceId,
      'reports': reports,
    });
    return JudgeResult.fromJson(r);
  }

  Future<Map<String, DeviceState>> globalState() async {
    final r = await _api.invoke('globalState');
    final map = <String, DeviceState>{};
    (r['states'] as Map? ?? {}).forEach((k, v) {
      map[k.toString()] = DeviceState.fromJson(v);
    });
    return map;
  }

  // 特征库迁移
  Future<ExportResult> exportLibrary({bool desensitized = true}) async {
    final r = await _api.invoke('exportLibrary', {'desensitized': desensitized});
    return ExportResult.fromJson(r);
  }

  Future<bool> verifyLibrary(String path) async {
    final r = await _api.invoke('verifyLibrary', {'path': path});
    return r['ok'] == true;
  }

  Future<Map<dynamic, dynamic>> importLibrary(String path, {String conflict = 'merge'}) =>
      _api.invoke('importLibrary', {'path': path, 'conflict': conflict});
}
