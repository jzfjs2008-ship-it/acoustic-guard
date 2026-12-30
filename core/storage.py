"""本地事件与设备存储（SQLite，对应开发书 11.3）。"""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Optional


class Store:
    """SQLite 存储。

    使用单一持久连接（保证 :memory: 数据库跨操作共享），并用可重入锁
    保护所有操作，避免 FastAPI 线程池并发写时事务互相干扰。
    """

    def __init__(self, db_path: str = ":memory:"):
        self.db_path = db_path
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(db_path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._init()

    @contextmanager
    def _conn(self):
        with self._lock:
            try:
                yield self._connection
                self._connection.commit()
            except Exception:
                self._connection.rollback()
                raise

    def close(self):
        with self._lock:
            self._connection.close()

    def _init(self):
        with self._conn() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS devices (
                id TEXT PRIMARY KEY, name TEXT, type TEXT, location TEXT,
                sort_order INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS nodes (
                id TEXT PRIMARY KEY, device_id TEXT, area TEXT, status TEXT, last_seen REAL
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                import_key TEXT UNIQUE,
                device_id TEXT, state TEXT, ts_utc TEXT, ts_local TEXT,
                confidence REAL, source TEXT, node_id TEXT,
                detail TEXT, created_at REAL
            );
            CREATE TABLE IF NOT EXISTS baselines (
                device_id TEXT PRIMARY KEY, payload TEXT, created_at REAL
            );
            CREATE TABLE IF NOT EXISTS noise_samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                label TEXT, name TEXT, location TEXT, path TEXT,
                sample_rate INTEGER, duration REAL, features TEXT, rms REAL,
                profile TEXT, created_at REAL
            );
            CREATE TABLE IF NOT EXISTS device_profiles (
                device_id TEXT PRIMARY KEY, profile TEXT, created_at REAL
            );
            """)
            # 兼容旧库：devices 增加排序字段，并按当前行顺序初始化
            try:
                c.execute("ALTER TABLE devices ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
                rows = c.execute("SELECT id FROM devices ORDER BY rowid").fetchall()
                for i, row in enumerate(rows):
                    c.execute("UPDATE devices SET sort_order=? WHERE id=?", (i, row["id"]))
            except sqlite3.OperationalError:
                pass  # 列已存在
            # 兼容旧库：为 events 增加人工反馈字段
            for col, decl in (("feedback", "TEXT DEFAULT 'pending'"),
                              ("feedback_note", "TEXT DEFAULT ''"),
                              ("feedback_at", "TEXT DEFAULT ''")):
                try:
                    c.execute(f"ALTER TABLE events ADD COLUMN {col} {decl}")
                except sqlite3.OperationalError:
                    pass  # 列已存在
            # 兼容旧库：环境噪音样本增加高分辨率谱指纹
            try:
                c.execute("ALTER TABLE noise_samples ADD COLUMN profile TEXT")
            except sqlite3.OperationalError:
                pass

    def add_device(self, device_id: str, name: str = "", dtype: str = "", location: str = ""):
        with self._conn() as c:
            row = c.execute("SELECT 1 FROM devices WHERE id=?", (device_id,)).fetchone()
            if row:
                # 已存在：保留原排序位置，仅更新信息（兼容导入覆盖）
                c.execute("UPDATE devices SET name=?, type=?, location=? WHERE id=?",
                          (name, dtype, location, device_id))
            else:
                nxt = c.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 FROM devices").fetchone()[0]
                c.execute("""INSERT INTO devices (id,name,type,location,sort_order)
                             VALUES (?,?,?,?,?)""",
                          (device_id, name, dtype, location, nxt))

    def delete_device(self, device_id: str) -> bool:
        """删除设备及其声纹、事件、节点和识别指纹，避免残留孤儿数据。"""
        with self._conn() as c:
            existed = c.execute("SELECT 1 FROM devices WHERE id=?", (device_id,)).fetchone()
            c.execute("DELETE FROM devices WHERE id=?", (device_id,))
            c.execute("DELETE FROM baselines WHERE device_id=?", (device_id,))
            c.execute("DELETE FROM events WHERE device_id=?", (device_id,))
            c.execute("DELETE FROM nodes WHERE device_id=?", (device_id,))
            c.execute("DELETE FROM device_profiles WHERE device_id=?", (device_id,))
            return existed is not None

    def add_node(self, node_id: str, device_id: str = "", area: str = ""):
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO nodes VALUES (?,?,?,?,?)",
                      (node_id, device_id, area, "online", time.time()))

    def add_event(self, device_id: str, state: str, confidence: float,
                  source: str = "point_check", node_id: str = "", detail: str = "",
                  ts_utc: Optional[str] = None, ts_local: Optional[str] = None,
                  created_at: Optional[float] = None,
                  import_key: Optional[str] = None,
                  feedback: str = "pending", feedback_note: str = "",
                  feedback_at: str = "") -> bool:
        """新增事件。返回是否实际插入（import_key 重复时返回 False）。

        时间戳与反馈参数用于特征库迁移时保留原始事件信息。
        """
        now = time.time()
        ts = ts_utc or time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now))
        local = ts_local or time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))
        created = created_at if created_at is not None else now
        feedback = feedback if feedback in ("pending", "normal", "abnormal") else "pending"
        with self._conn() as c:
            cur = c.execute("""INSERT OR IGNORE INTO events
                (import_key, device_id,state,ts_utc,ts_local,confidence,source,node_id,detail,created_at,
                 feedback,feedback_note,feedback_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (import_key, device_id, state, ts, local, confidence, source, node_id, detail, created,
                 feedback, feedback_note, feedback_at))
            return cur.rowcount > 0

    def events(self, device_id: Optional[str] = None, limit: int = 100):
        with self._conn() as c:
            if device_id:
                rows = c.execute("SELECT * FROM events WHERE device_id=? ORDER BY id DESC LIMIT ?",
                                 (device_id, limit)).fetchall()
            else:
                rows = c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def latest_state_per_device(self) -> list[dict]:
        """每台设备取最近一条事件（不受固定窗口截断）。"""
        with self._conn() as c:
            rows = c.execute("""
                SELECT device_id, state, confidence, source, ts_local
                FROM events
                WHERE device_id != '' AND id IN (
                    SELECT MAX(id) FROM events WHERE device_id != '' GROUP BY device_id
                )
            """).fetchall()
            return [dict(r) for r in rows]

    def set_feedback(self, event_id: int, verdict: str, note: str = "") -> bool:
        """人工反馈诊断结果。verdict: normal/abnormal/pending。返回是否更新成功。"""
        if verdict not in ("normal", "abnormal", "pending"):
            raise ValueError(f"未知反馈结论: {verdict}")
        with self._conn() as c:
            cur = c.execute("""UPDATE events
                SET feedback=?, feedback_note=?, feedback_at=? WHERE id=?""",
                (verdict, note, time.strftime("%Y-%m-%dT%H:%M:%S"), event_id))
            return cur.rowcount > 0

    def reports(self, feedback: Optional[str] = None,
                device_id: Optional[str] = None, limit: int = 200) -> list[dict]:
        """诊断报告列表（关联设备名称，支持按反馈/设备筛选）。"""
        clauses, params = [], []
        if feedback and feedback != "all":
            clauses.append("e.feedback=?")
            params.append(feedback)
        if device_id:
            clauses.append("e.device_id=?")
            params.append(device_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        with self._conn() as c:
            rows = c.execute(f"""
                SELECT e.*, d.name AS device_name, d.type AS device_type
                FROM events e LEFT JOIN devices d ON e.device_id=d.id
                {where} ORDER BY e.id DESC LIMIT ?""", params).fetchall()
            return [dict(r) for r in rows]

    def feedback_stats(self) -> dict:
        """反馈统计：待确认/正常/异常数量。"""
        with self._conn() as c:
            rows = c.execute("SELECT feedback, COUNT(*) n FROM events GROUP BY feedback").fetchall()
        stats = {"pending": 0, "normal": 0, "abnormal": 0, "total": 0}
        for r in rows:
            key = r["feedback"] or "pending"
            stats[key] = r["n"]
            stats["total"] += r["n"]
        return stats

    def save_baseline(self, device_id: str, payload: str):
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO baselines VALUES (?,?,?)",
                      (device_id, payload, time.time()))

    def load_baseline(self, device_id: str) -> Optional[str]:
        with self._conn() as c:
            row = c.execute("SELECT payload FROM baselines WHERE device_id=?", (device_id,)).fetchone()
            return row["payload"] if row else None

    def baseline_device_ids(self) -> list[str]:
        """列出所有基线关联的设备 ID（包括设备台账已删除的孤儿基线）。"""
        with self._conn() as c:
            rows = c.execute("SELECT device_id FROM baselines").fetchall()
            return sorted({r["device_id"] for r in rows if r["device_id"]})

    def devices(self):
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM devices ORDER BY sort_order, rowid").fetchall()]

    def reorder_devices(self, ordered_ids: list[str]) -> list[str]:
        """按给定 ID 顺序重排设备，返回重排后的 ID 列表。

        仅重排参数中出现的已有设备；未列出的设备保持原相对顺序并置于其后。
        """
        with self._conn() as c:
            current = [r["id"] for r in c.execute(
                "SELECT id FROM devices ORDER BY sort_order, rowid").fetchall()]
            known = set(current)
            front = list(dict.fromkeys(did for did in ordered_ids if did in known))
            seen = set(front)
            tail = [did for did in current if did not in seen]
            final = front + tail
            for i, did in enumerate(final):
                c.execute("UPDATE devices SET sort_order=? WHERE id=?", (i, did))
            return final

    def nodes(self):
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM nodes").fetchall()]

    def link_status(self) -> dict:
        """检查基线/事件/节点与设备台账的关联完整性。"""
        with self._conn() as c:
            device_ids = {r["id"] for r in c.execute("SELECT id FROM devices").fetchall()}
            baseline_ids = {r["device_id"] for r in c.execute(
                "SELECT DISTINCT device_id FROM baselines").fetchall() if r["device_id"]}
            event_ids = {r["device_id"] for r in c.execute(
                "SELECT DISTINCT device_id FROM events").fetchall() if r["device_id"]}
            node_ids = {r["device_id"] for r in c.execute(
                "SELECT DISTINCT device_id FROM nodes").fetchall() if r["device_id"]}
            profile_ids = {r["device_id"] for r in c.execute(
                "SELECT DISTINCT device_id FROM device_profiles").fetchall() if r["device_id"]}

            orphan_baselines = sorted(baseline_ids - device_ids)
            orphan_events = sorted(event_ids - device_ids)
            orphan_nodes = sorted(node_ids - device_ids)
            orphan_profiles = sorted(profile_ids - device_ids)
            missing = sorted((baseline_ids | event_ids | node_ids | profile_ids) - device_ids)
            return {
                "devices": len(device_ids),
                "baselines": len(baseline_ids),
                "events": len(event_ids),
                "nodes": len(node_ids),
                "profiles": len(profile_ids),
                "orphan_baselines": orphan_baselines,
                "orphan_events": orphan_events,
                "orphan_nodes": orphan_nodes,
                "orphan_profiles": orphan_profiles,
                "missing_device_ids": missing,
                "healthy": not missing,
            }

    def repair_links(self, mode: str = "create_devices") -> dict:
        """修复断链：补建缺失设备，或删除孤儿特征数据。"""
        if mode not in ("create_devices", "remove_orphans"):
            raise ValueError(f"未知修复模式: {mode}")
        status = self.link_status()
        missing = status["missing_device_ids"]
        if not missing:
            return {"mode": mode, "created": 0, "removed": 0, "healthy": True}
        with self._conn() as c:
            if mode == "create_devices":
                nxt = c.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 FROM devices").fetchone()[0]
                for i, did in enumerate(missing):
                    c.execute("""INSERT OR IGNORE INTO devices (id,name,type,location,sort_order)
                                 VALUES (?,?,?,?,?)""",
                              (did, f"待补录设备 {did}", "", "", nxt + i))
                return {"mode": mode, "created": len(missing), "removed": 0, "healthy": True}
            cur1 = c.execute("DELETE FROM baselines WHERE device_id NOT IN (SELECT id FROM devices)")
            cur2 = c.execute("DELETE FROM events WHERE device_id NOT IN (SELECT id FROM devices)")
            cur3 = c.execute("DELETE FROM nodes WHERE device_id NOT IN (SELECT id FROM devices)")
            cur4 = c.execute("DELETE FROM device_profiles WHERE device_id NOT IN (SELECT id FROM devices)")
            return {"mode": mode, "created": 0,
                    "removed": cur1.rowcount + cur2.rowcount + cur3.rowcount + cur4.rowcount,
                    "healthy": True}

    # ---- 环境噪音样本 ----
    def add_noise_sample(self, label: str, name: str, location: str, path: str,
                         sample_rate: int, duration: float, features: str,
                         rms: float, profile: str = "") -> int:
        with self._conn() as c:
            cur = c.execute("""INSERT INTO noise_samples
                (label,name,location,path,sample_rate,duration,features,rms,profile,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (label, name, location, path, sample_rate, duration, features, rms,
                 profile, time.time()))
            return int(cur.lastrowid)

    def noise_samples(self, label: Optional[str] = None, limit: int = 200) -> list[dict]:
        with self._conn() as c:
            if label and label != "all":
                rows = c.execute("SELECT * FROM noise_samples WHERE label=? ORDER BY id DESC LIMIT ?",
                                 (label, limit)).fetchall()
            else:
                rows = c.execute("SELECT * FROM noise_samples ORDER BY id DESC LIMIT ?",
                                 (limit,)).fetchall()
            return [dict(r) for r in rows]

    def noise_sample_by_id(self, sample_id: int) -> Optional[dict]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM noise_samples WHERE id=?", (sample_id,)).fetchone()
            return dict(row) if row else None

    def noise_stats(self) -> dict:
        with self._conn() as c:
            rows = c.execute("SELECT label, COUNT(*) n FROM noise_samples GROUP BY label").fetchall()
        stats = {"total": 0}
        for r in rows:
            stats[r["label"]] = r["n"]
            stats["total"] += r["n"]
        return stats

    def delete_noise_sample(self, sample_id: int) -> Optional[dict]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM noise_samples WHERE id=?", (sample_id,)).fetchone()
            if not row:
                return None
            c.execute("DELETE FROM noise_samples WHERE id=?", (sample_id,))
            return dict(row)

    def save_device_profile(self, device_id: str, profile: str):
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO device_profiles VALUES (?,?,?)",
                      (device_id, profile, time.time()))

    def load_device_profile(self, device_id: str) -> Optional[str]:
        with self._conn() as c:
            row = c.execute("SELECT profile FROM device_profiles WHERE device_id=?",
                            (device_id,)).fetchone()
            return row["profile"] if row else None

    def device_profiles(self) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM device_profiles").fetchall()]
