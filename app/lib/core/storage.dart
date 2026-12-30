/// 本地持久化：sqflite 数据表与 Python core/storage.py 一一对应。
library;

import 'dart:convert';
import 'package:sqflite/sqflite.dart';
import 'package:path/path.dart' as p;

class LocalStore {
  Database? _db;

  Future<Database> get database async {
    if (_db != null) return _db!;
    final dir = await getDatabasesPath();
    final path = p.join(dir, 'acoustic_guard.db');
    _db = await openDatabase(
      path,
      version: 1,
      onCreate: _create,
      onOpen: _migrate,
    );
    return _db!;
  }

  Future<void> _create(Database db, int version) async {
    await db.execute('''
      CREATE TABLE devices (
        id TEXT PRIMARY KEY, name TEXT, type TEXT, location TEXT,
        sort_order INTEGER NOT NULL DEFAULT 0
      )
    ''');
    await db.execute('''
      CREATE TABLE nodes (
        id TEXT PRIMARY KEY, device_id TEXT, area TEXT,
        status TEXT, last_seen REAL
      )
    ''');
    await db.execute('''
      CREATE TABLE events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        import_key TEXT UNIQUE,
        device_id TEXT, state TEXT, ts_utc TEXT, ts_local TEXT,
        confidence REAL, source TEXT, node_id TEXT, detail TEXT,
        created_at REAL,
        feedback TEXT DEFAULT 'pending',
        feedback_note TEXT DEFAULT '',
        feedback_at TEXT DEFAULT ''
      )
    ''');
    await db.execute('''
      CREATE TABLE baselines (
        device_id TEXT PRIMARY KEY, payload TEXT, created_at REAL
      )
    ''');
    await db.execute('''
      CREATE TABLE noise_samples (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        label TEXT, name TEXT, location TEXT, path TEXT,
        sample_rate INTEGER, duration REAL, features TEXT, rms REAL,
        profile TEXT, created_at REAL
      )
    ''');
    await db.execute('''
      CREATE TABLE device_profiles (
        device_id TEXT PRIMARY KEY, profile TEXT, created_at REAL
      )
    ''');
  }

  Future<void> _migrate(Database db) async {
    // 旧库兼容：补列（存在则忽略）。
    for (final sql in [
      'ALTER TABLE devices ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0',
      'ALTER TABLE events ADD COLUMN feedback TEXT DEFAULT "pending"',
      'ALTER TABLE events ADD COLUMN feedback_note TEXT DEFAULT ""',
      'ALTER TABLE events ADD COLUMN feedback_at TEXT DEFAULT ""',
      'ALTER TABLE noise_samples ADD COLUMN profile TEXT',
    ]) {
      try {
        await db.execute(sql);
      } catch (_) {}
    }
  }

  Future<void> close() async {
    await _db?.close();
    _db = null;
  }

  // ---- 设备 ----
  Future<List<Map<String, dynamic>>> devices() async {
    final db = await database;
    return db.query('devices', orderBy: 'sort_order, rowid');
  }

  Future<void> addDevice(String id, String name, String type, String location) async {
    final db = await database;
    final existing = await db.query('devices', where: 'id=?', whereArgs: [id]);
    if (existing.isNotEmpty) {
      await db.update('devices', {'name': name, 'type': type, 'location': location},
          where: 'id=?', whereArgs: [id]);
    } else {
      final rows = await db.rawQuery(
          'SELECT COALESCE(MAX(sort_order), -1) + 1 AS nxt FROM devices');
      final nxt = (rows.first['nxt'] as int?) ?? 0;
      await db.insert('devices', {
        'id': id, 'name': name, 'type': type, 'location': location,
        'sort_order': nxt,
      });
    }
  }

  Future<void> reorderDevices(List<String> ids) async {
    final db = await database;
    final current = (await devices()).map((d) => d['id'] as String).toList();
    final known = current.toSet();
    final front = ids.where((id) => known.contains(id)).toSet().toList();
    final seen = front.toSet();
    final tail = current.where((id) => !seen.contains(id)).toList();
    final finalOrder = [...front, ...tail];
    final batch = db.batch();
    for (var i = 0; i < finalOrder.length; i++) {
      batch.update('devices', {'sort_order': i},
          where: 'id=?', whereArgs: [finalOrder[i]]);
    }
    await batch.commit(noResult: true);
  }

  Future<bool> deleteDevice(String id) async {
    final db = await database;
    final existing = await db.query('devices', where: 'id=?', whereArgs: [id]);
    if (existing.isEmpty) return false;
    final batch = db.batch();
    for (final table in ['baselines', 'events', 'nodes', 'device_profiles']) {
      batch.delete(table, where: 'device_id=?', whereArgs: [id]);
    }
    batch.delete('devices', where: 'id=?', whereArgs: [id]);
    await batch.commit(noResult: true);
    return true;
  }

  // ---- 基线 / 指纹 ----
  Future<void> saveBaseline(String deviceId, Map<String, dynamic> payload) async {
    final db = await database;
    await db.insert('baselines', {
      'device_id': deviceId,
      'payload': jsonEncode(payload),
      'created_at': DateTime.now().millisecondsSinceEpoch / 1000,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<Map<String, dynamic>?> loadBaseline(String deviceId) async {
    final db = await database;
    final rows = await db.query('baselines', where: 'device_id=?', whereArgs: [deviceId]);
    if (rows.isEmpty) return null;
    final raw = rows.first['payload'] as String?;
    if (raw == null) return null;
    return jsonDecode(raw) as Map<String, dynamic>;
  }

  Future<void> saveDeviceProfile(String deviceId, List<double> profile) async {
    final db = await database;
    await db.insert('device_profiles', {
      'device_id': deviceId,
      'profile': jsonEncode(profile),
      'created_at': DateTime.now().millisecondsSinceEpoch / 1000,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<List<double>?> loadDeviceProfile(String deviceId) async {
    final db = await database;
    final rows = await db.query('device_profiles', where: 'device_id=?', whereArgs: [deviceId]);
    if (rows.isEmpty) return null;
    final raw = rows.first['profile'] as String?;
    if (raw == null) return null;
    return (jsonDecode(raw) as List).map((e) => (e as num).toDouble()).toList();
  }

  Future<List<String>> profileDeviceIds() async {
    final db = await database;
    final rows = await db.query('device_profiles', columns: ['device_id']);
    return rows.map((r) => r['device_id'] as String).toList();
  }

  // ---- 事件 ----
  Future<int> addEvent({
    required String deviceId,
    required String state,
    required double confidence,
    String source = 'point_check',
    String nodeId = '',
    String detail = '',
  }) async {
    final db = await database;
    final now = DateTime.now();
    return db.insert('events', {
      'device_id': deviceId,
      'state': state,
      'ts_utc': now.toUtc().toIso8601String(),
      'ts_local': now.toLocal().toIso8601String(),
      'confidence': confidence,
      'source': source,
      'node_id': nodeId,
      'detail': detail,
      'created_at': now.millisecondsSinceEpoch / 1000,
      'feedback': 'pending',
    });
  }

  Future<List<Map<String, dynamic>>> events({String? deviceId, int limit = 200}) async {
    final db = await database;
    if (deviceId != null && deviceId.isNotEmpty) {
      return db.query('events', where: 'device_id=?', whereArgs: [deviceId],
          orderBy: 'id DESC', limit: limit);
    }
    return db.query('events', orderBy: 'id DESC', limit: limit);
  }

  Future<Map<String, dynamic>?> latestEventFor(String deviceId) async {
    final db = await database;
    final rows = await db.query('events', where: 'device_id=?', whereArgs: [deviceId],
        orderBy: 'id DESC', limit: 1);
    return rows.isEmpty ? null : rows.first;
  }

  Future<Map<String, String>> globalState() async {
    final db = await database;
    final rows = await db.rawQuery('''
      SELECT device_id, state, confidence, ts_local FROM events
      WHERE device_id != '' AND id IN (
        SELECT MAX(id) FROM events WHERE device_id != '' GROUP BY device_id
      )
    ''');
    return {
      for (final r in rows) r['device_id'] as String: r['state'] as String,
    };
  }

  // ---- 环境噪音 ----
  Future<int> addNoiseSample({
    required String label,
    required String name,
    required String location,
    required String path,
    required int sampleRate,
    required double duration,
    required List<double> features,
    required double rms,
    List<double> profile = const [],
  }) async {
    final db = await database;
    return db.insert('noise_samples', {
      'label': label,
      'name': name,
      'location': location,
      'path': path,
      'sample_rate': sampleRate,
      'duration': duration,
      'features': jsonEncode(features),
      'rms': rms,
      'profile': jsonEncode(profile),
      'created_at': DateTime.now().millisecondsSinceEpoch / 1000,
    });
  }

  Future<List<Map<String, dynamic>>> noiseSamples({String? label, int limit = 200}) async {
    final db = await database;
    if (label != null && label.isNotEmpty && label != 'all') {
      return db.query('noise_samples', where: 'label=?', whereArgs: [label],
          orderBy: 'id DESC', limit: limit);
    }
    return db.query('noise_samples', orderBy: 'id DESC', limit: limit);
  }

  Future<bool> deleteNoiseSample(int id) async {
    final db = await database;
    return (await db.delete('noise_samples', where: 'id=?', whereArgs: [id])) > 0;
  }

  Future<Map<String, int>> noiseStats() async {
    final db = await database;
    final rows = await db.rawQuery(
        'SELECT label, COUNT(*) AS n FROM noise_samples GROUP BY label');
    final stats = <String, int>{'total': 0};
    for (final r in rows) {
      final label = r['label'] as String;
      final n = (r['n'] as int?) ?? 0;
      stats[label] = n;
      stats['total'] = (stats['total'] ?? 0) + n;
    }
    return stats;
  }
}
