"""设备库与特征库导出、迁移和关联校验（对应开发书第 10 章）。

两类归档边界：
- 设备库：设备台账与监听节点，不包含声纹基线/事件/分类器。
- 特征库：基线、Embedding、分类器参数、事件历史；只携带设备关联快照，
  导入时按 link_policy 校验或补齐设备台账，避免产生孤儿特征数据。

归档为单个 JSON 文件，含 manifest（schema/算法版本/校验和/脱敏标记）与 payload。
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any, Optional

from .storage import Store

SCHEMA_VERSION = "1.0"
DEVICE_LIBRARY_KIND = "device_library"
FEATURE_LIBRARY_KIND = "feature_library"


@dataclass
class ExportResult:
    path: str
    checksum: str
    size_bytes: int
    item_count: int


def _manifest(kind: str, desensitized: bool = True) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": kind,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "desensitized": desensitized,
        "contains_raw_audio": False,
    }


def _write_archive(path: str, package: dict) -> ExportResult:
    payload = json.dumps(package, ensure_ascii=False, sort_keys=True).encode("utf-8")
    checksum = hashlib.sha256(payload).hexdigest()
    archive = {"checksum": checksum, "payload": payload.decode("utf-8")}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(archive, f, ensure_ascii=False)
    return ExportResult(path, checksum, len(payload), 0)


def _read_archive(path: str) -> tuple[bool, Optional[dict]]:
    """校验归档完整性与基础结构，损坏/字段缺失一律返回 (False, None)。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            archive = json.load(f)
        if not isinstance(archive, dict) or "payload" not in archive or "checksum" not in archive:
            return False, None
        payload = archive["payload"].encode("utf-8")
        if hashlib.sha256(payload).hexdigest() != archive["checksum"]:
            return False, None
        package = json.loads(payload.decode("utf-8"))
        if not isinstance(package, dict) or "manifest" not in package:
            return False, None
        if not isinstance(package["manifest"], dict):
            return False, None
        return True, package
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False, None


def _package_kind(package: dict) -> str:
    # 老版本归档没有 kind 字段，按特征库处理，保证向后兼容。
    return package.get("manifest", {}).get("kind", FEATURE_LIBRARY_KIND)


def _records(value: Any) -> list[dict]:
    """兼容 list[dict] 与 dict[id -> payload] 两种归档形式。"""
    if value is None:
        return []
    if isinstance(value, dict):
        result = []
        for key, item in value.items():
            if isinstance(item, dict):
                row = {"id": key}
                row.update(item)
                result.append(row)
            else:
                result.append({"id": key})
        return result
    if isinstance(value, list):
        return [dict(item) for item in value if isinstance(item, dict)]
    return []


def _device_snapshot(device: dict) -> dict[str, str | int]:
    return {
        "id": str(device.get("id", "") or ""),
        "name": str(device.get("name", "") or ""),
        "type": str(device.get("type", "") or ""),
        "location": str(device.get("location", "") or ""),
        "sort_order": int(device.get("sort_order", 0) or 0),
    }


def _safe_confidence(value: Any) -> float:
    """把不可信归档中的置信度规整为 [0,1] 内的有限浮点数。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not (v == v and abs(v) != float("inf")):  # NaN / inf
        return 0.0
    return min(1.0, max(0.0, v))


def _normalize_map(device_map: Optional[dict]) -> dict[str, str]:
    if not device_map:
        return {}
    return {str(k): str(v) for k, v in device_map.items() if k and v}


class DeviceLibrary:
    """设备台账独立导入导出。"""

    def __init__(self, store: Store):
        self.store = store

    def build_package(self) -> dict:
        devices = [_device_snapshot(d) for d in self.store.devices()]
        nodes = []
        for n in self.store.nodes():
            nodes.append({
                "id": str(n.get("id", "") or ""),
                "device_id": str(n.get("device_id", "") or ""),
                "area": str(n.get("area", "") or ""),
            })
        return {
            "manifest": _manifest(DEVICE_LIBRARY_KIND, desensitized=False),
            "devices": devices,
            "nodes": nodes,
        }

    def export(self, path: str) -> ExportResult:
        package = self.build_package()
        result = _write_archive(path, package)
        result.item_count = len(package["devices"]) + len(package["nodes"])
        return result

    def verify(self, path: str) -> tuple[bool, Optional[dict]]:
        ok, package = _read_archive(path)
        if not ok or package is None:
            return False, None
        if package["manifest"].get("schema_version") != SCHEMA_VERSION:
            return False, None
        if _package_kind(package) != DEVICE_LIBRARY_KIND:
            return False, None
        return True, package

    def import_(self, path: str, conflict: str = "merge",
                device_map: Optional[dict] = None) -> dict:
        """导入设备库。device_map 可将源设备 ID 映射为目标设备 ID。"""
        if conflict not in ("merge", "overwrite", "skip"):
            raise ValueError(f"未知冲突策略: {conflict}")
        ok, package = _read_archive(path)
        if not ok or package is None:
            raise ValueError("校验失败：设备库包损坏")
        if package["manifest"].get("schema_version") != SCHEMA_VERSION:
            raise ValueError(f"Schema 版本不兼容: {package['manifest'].get('schema_version')}")
        kind = _package_kind(package)
        if kind != DEVICE_LIBRARY_KIND:
            if kind == FEATURE_LIBRARY_KIND:
                raise ValueError("文件类型不匹配：这是特征库包，不能作为设备库导入")
            raise ValueError(f"文件类型不匹配: {kind}")

        mapping = _normalize_map(device_map)
        existing = {d["id"]: d for d in self.store.devices()}
        imported = {"devices": 0, "nodes": 0, "device_map": mapping}
        ordered_ids: list[str] = []

        for raw in _records(package.get("devices")):
            source_id = str(raw.get("id", "") or "").strip()
            if not source_id:
                continue
            target_id = mapping.get(source_id, source_id)
            if conflict == "skip" and target_id in existing:
                continue
            if conflict == "merge" and target_id in existing:
                current = existing[target_id]
                device = _device_snapshot({
                    "id": target_id,
                    "name": current.get("name") or raw.get("name", ""),
                    "type": current.get("type") or raw.get("type", ""),
                    "location": current.get("location") or raw.get("location", ""),
                })
            else:
                device = _device_snapshot(raw)
                device["id"] = target_id
            self.store.add_device(device["id"], device["name"], device["type"], device["location"])
            existing[target_id] = device
            imported["devices"] += 1
            ordered_ids.append(target_id)

        # 归档中的设备顺序随设备库一并恢复；不在归档中的设备保持相对顺序置后
        if ordered_ids:
            self.store.reorder_devices(ordered_ids)

        existing_nodes = {n["id"] for n in self.store.nodes()}
        for raw in _records(package.get("nodes")):
            node_id = str(raw.get("id", "") or "").strip()
            if not node_id:
                continue
            if conflict == "skip" and node_id in existing_nodes:
                continue
            source_device = str(raw.get("device_id", "") or "")
            target_device = mapping.get(source_device, source_device)
            self.store.add_node(node_id, target_device, str(raw.get("area", "") or ""))
            existing_nodes.add(node_id)
            imported["nodes"] += 1
        return imported


class FeatureLibrary:
    """特征库独立导入导出；设备只作为关联快照携带。"""

    def __init__(self, store: Store, classifier=None):
        self.store = store
        self.classifier = classifier

    def _device_index(self) -> list[dict]:
        devices = {d["id"]: d for d in self.store.devices()}
        all_ids = set(devices)
        all_ids.update(self.store.baseline_device_ids())
        all_ids.update({e["device_id"] for e in self.store.events(limit=100000) if e.get("device_id")})
        all_ids.update({n["device_id"] for n in self.store.nodes() if n.get("device_id")})
        return [_device_snapshot(devices.get(did, {"id": did})) for did in sorted(all_ids)]

    def build_package(self, desensitized: bool = True) -> dict:
        baselines = {}
        for dev_id in self.store.baseline_device_ids():
            payload = self.store.load_baseline(dev_id)
            if payload:
                baselines[dev_id] = json.loads(payload)
        classifier_data = None
        if self.classifier and getattr(self.classifier, "centroids", None) is not None:
            classifier_data = {
                "algo_version": self.classifier.algo_version,
                "centroids": self.classifier.centroids.tolist(),
                "mu": self.classifier.mu.tolist(),
                "sigma": self.classifier.sigma.tolist(),
            }
        return {
            "manifest": {
                **_manifest(FEATURE_LIBRARY_KIND, desensitized),
                "algo_version": classifier_data["algo_version"] if classifier_data else "unknown",
            },
            "device_index": self._device_index(),
            "baselines": baselines,
            "classifier": classifier_data,
            "events": self.store.events(limit=100000),
        }

    def export(self, path: str, desensitized: bool = True) -> ExportResult:
        package = self.build_package(desensitized)
        result = _write_archive(path, package)
        result.item_count = (len(package["device_index"]) + len(package["baselines"]) +
                             len(package["events"]))
        return result

    def verify(self, path: str) -> tuple[bool, Optional[dict]]:
        ok, package = _read_archive(path)
        if not ok or package is None:
            return False, None
        if package["manifest"].get("schema_version") != SCHEMA_VERSION:
            return False, None
        if _package_kind(package) != FEATURE_LIBRARY_KIND:
            return False, None
        return True, package

    def import_(self, path: str, conflict: str = "merge",
                link_policy: str = "auto_create",
                device_map: Optional[dict] = None) -> dict:
        """导入特征库。

        conflict 语义：
          - merge     : 保留双方，事件按 import_key 幂等去重
          - overwrite : 覆盖同名基线/分类器，事件仍按 import_key 去重
          - skip      : 已有基线/分类器则跳过，事件按 import_key 去重

        link_policy 语义：
          - auto_create : 目标设备不存在时按设备快照补建（默认，兼容旧行为）
          - strict      : 目标设备库必须已存在对应设备，否则拒绝导入
          - map         : 必须按 device_map 显式映射目标设备
          - ignore      : 跳过无对应设备的孤儿基线/事件/节点
        """
        if conflict not in ("merge", "overwrite", "skip"):
            raise ValueError(f"未知冲突策略: {conflict}")
        if link_policy not in ("auto_create", "strict", "map", "ignore"):
            raise ValueError(f"未知关联策略: {link_policy}")
        ok, package = _read_archive(path)
        if not ok or package is None:
            raise ValueError("校验失败：特征库包损坏")
        if package["manifest"].get("schema_version") != SCHEMA_VERSION:
            raise ValueError(f"Schema 版本不兼容: {package['manifest'].get('schema_version')}")
        kind = _package_kind(package)
        if kind != FEATURE_LIBRARY_KIND:
            if kind == DEVICE_LIBRARY_KIND:
                raise ValueError("文件类型不匹配：这是设备库包，不能作为特征库导入")
            raise ValueError(f"文件类型不匹配: {kind}")

        mapping = _normalize_map(device_map)
        index = {d["id"]: d for d in _records(package.get("device_index") or package.get("devices"))}
        baselines = package.get("baselines") or {}
        events = _records(package.get("events"))
        legacy_nodes = _records(package.get("nodes"))

        source_ids = set()
        if isinstance(baselines, dict):
            source_ids.update(str(k) for k in baselines if k)
        source_ids.update(str(e.get("device_id", "")) for e in events if e.get("device_id"))
        source_ids.update(str(n.get("device_id", "")) for n in legacy_nodes if n.get("device_id"))

        existing = {d["id"]: d for d in self.store.devices()}
        imported = {"devices": 0, "baselines": 0, "events": 0, "nodes": 0,
                    "classifier": False}
        skipped = set()
        mapped = {}

        for source_id in sorted(source_ids):
            target_id = mapping.get(source_id, source_id)
            if source_id in mapping and mapping[source_id] != source_id:
                mapped[source_id] = target_id
            if target_id in existing:
                continue
            if link_policy == "auto_create":
                snapshot = index.get(source_id, {"id": source_id, "name": ""})
                device = _device_snapshot(snapshot)
                device["id"] = target_id
                self.store.add_device(device["id"], device["name"], device["type"], device["location"])
                existing[target_id] = device
                imported["devices"] += 1
            elif link_policy == "ignore":
                skipped.add(source_id)
            elif link_policy == "map":
                raise ValueError(f"设备未映射: {source_id}")
            else:
                raise ValueError(f"目标设备库缺少设备: {source_id}")

        def target(source_id: str) -> str:
            return mapping.get(source_id, source_id)

        def ignored(source_id: str) -> bool:
            return source_id in skipped

        if isinstance(baselines, dict):
            for source_id, payload in baselines.items():
                source_id = str(source_id)
                if ignored(source_id):
                    continue
                target_id = target(source_id)
                if conflict == "skip" and self.store.load_baseline(target_id):
                    continue
                payload_text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
                self.store.save_baseline(target_id, payload_text)
                imported["baselines"] += 1

        for ev in events:
            source_id = str(ev.get("device_id", "") or "")
            if not source_id or ignored(source_id):
                continue
            import_key = ev.get("import_key")
            if not import_key:
                source = f"{source_id}|{ev.get('state','')}|{ev.get('ts_utc','')}|{ev.get('detail','')}"
                import_key = hashlib.sha1(source.encode("utf-8")).hexdigest()
            inserted = self.store.add_event(
                target(source_id), ev.get("state", ""),
                _safe_confidence(ev.get("confidence", 0)), ev.get("source", "import"),
                ev.get("node_id", ""), ev.get("detail", ""),
                ts_utc=ev.get("ts_utc"), ts_local=ev.get("ts_local"),
                created_at=ev.get("created_at"), import_key=import_key,
                feedback=ev.get("feedback", "pending"),
                feedback_note=ev.get("feedback_note", ""),
                feedback_at=ev.get("feedback_at", ""),
            )
            if inserted:
                imported["events"] += 1

        # 兼容老特征库包：其中携带的 nodes 作为设备关联数据恢复。
        for node in legacy_nodes:
            source_id = str(node.get("device_id", "") or "")
            node_id = str(node.get("id", "") or "")
            if not node_id or not source_id or ignored(source_id):
                continue
            self.store.add_node(node_id, target(source_id), str(node.get("area", "") or ""))
            imported["nodes"] += 1

        if self.classifier and package.get("classifier") and conflict != "skip":
            cd = package["classifier"]
            import numpy as np
            self.classifier.centroids = np.array(cd["centroids"])
            self.classifier.mu = np.array(cd["mu"])
            self.classifier.sigma = np.array(cd["sigma"])
            self.classifier.algo_version = cd["algo_version"]
            imported["classifier"] = True

        imported["links"] = {
            "policy": link_policy,
            "mapped": mapped,
            "skipped_devices": sorted(skipped),
        }
        return imported
