"""统一引擎入口：组合所有核心能力，完全离线可用。

大模型为可选增强层，本引擎不依赖任何网络或大模型。
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass

from .audio import Sampler, AudioConfig, synth, STATE_LABELS
from .classifier import train_default_classifier, FourStateClassifier
from .features import extract
from .storage import Store
from .pointcheck import PointChecker, CheckResult
from .monitor import UnifiedMonitor
from .noise import NoiseLibrary
from .deviceid import DeviceIdentifier, DEFAULT_ID_THRESHOLD
from .migration import FeatureLibrary, DeviceLibrary, ExportResult


class AcousticEngine:
    """核心引擎：点检 + 统一监听 + 特征库迁移，全程离线。"""

    def __init__(self, db_path: str = ":memory:"):
        self.store = Store(db_path)
        self.classifier = train_default_classifier()
        self.noise = NoiseLibrary(self.store)
        self.identifier = DeviceIdentifier(self.store, self.noise)
        self.point_checker = PointChecker(self.classifier, self.store, noise_library=self.noise)
        self.monitor = UnifiedMonitor(self.store, self.classifier, noise_library=self.noise)
        self.library = FeatureLibrary(self.store, self.classifier)
        self.device_library = DeviceLibrary(self.store)

    # ---- 点检 ----
    def add_device(self, device_id: str, name: str = "", dtype: str = "", location: str = ""):
        self.store.add_device(device_id, name, dtype, location)

    def delete_device(self, device_id: str) -> bool:
        return self.store.delete_device(device_id)

    def set_baseline(self, device_id: str, healthy_samples: list):
        self.point_checker.set_baseline(device_id, healthy_samples)

    def enroll_baseline(self, device_id: str, healthy_samples: list) -> dict:
        """声纹录入：由设备健康状态下的多段音频建立基线，返回录入结果。"""
        self.set_baseline(device_id, healthy_samples)
        profile = self.identifier.enroll(device_id, healthy_samples)
        payload = self.store.load_baseline(device_id)
        return {"device_id": device_id, "enrolled": payload is not None,
                "sample_count": len(healthy_samples), "fingerprint_dim": profile["dim"]}

    def device_status(self) -> list[dict]:
        """设备运行状况清单：设备信息 + 基线状态 + 最新状态 + 事件数。"""
        states = self.global_state()
        result = []
        for d in self.store.devices():
            did = d["id"]
            st = states.get(did, {})
            state = st.get("state", "")
            result.append({
                "id": did,
                "name": d.get("name") or did,
                "type": d.get("type", ""),
                "location": d.get("location", ""),
                "has_baseline": self.store.load_baseline(did) is not None,
                "state": state,
                "state_label": STATE_LABELS.get(state, "未检测"),
                "confidence": round(st.get("confidence", 0), 3),
                "last_seen": st.get("ts", ""),
                "event_count": len(self.store.events(did, limit=10000)),
            })
        return result

    def check(self, device_id: str, audio) -> CheckResult:
        return self.point_checker.check(device_id, audio)

    # ---- 统一监听 ----
    def register_node(self, node_id: str, device_id: str, area: str = ""):
        return self.monitor.register_node(node_id, device_id, area)

    def node_report(self, node_id: str, audio, noise: float = 0.0):
        return self.monitor.ingest(node_id, audio, noise)

    def judge_device(self, device_id: str, reports, noise: dict | None = None):
        return self.monitor.judge_device(device_id, reports, noise)

    def global_state(self):
        return self.monitor.judge.global_state()

    def events(self, device_id: str | None = None, limit: int = 100):
        return self.store.events(device_id, limit)

    # ---- 人工反馈闭环 ----
    def set_feedback(self, event_id: int, verdict: str, note: str = "") -> bool:
        """标记诊断结果：normal(正常)/abnormal(异常)/pending(待确认)。"""
        return self.store.set_feedback(event_id, verdict, note)

    def reports(self, feedback: str | None = None, device_id: str | None = None,
                limit: int = 200) -> list[dict]:
        """诊断报告列表。"""
        return self.store.reports(feedback, device_id, limit)

    def feedback_stats(self) -> dict:
        return self.store.feedback_stats()

    # ---- 环境噪音库 ----
    @staticmethod
    def noise_labels() -> list[dict]:
        return NoiseLibrary.labels()

    def add_noise_sample(self, label: str, name: str, location: str, audio,
                         sample_rate: int = 16000, recording_path: str = "") -> dict:
        return self.noise.add_sample(label, name, location, audio, sample_rate, recording_path)

    def noise_samples(self, label: str | None = None, limit: int = 200) -> list[dict]:
        return self.noise.samples(label, limit)

    def noise_stats(self) -> dict:
        return self.noise.stats()

    def match_noise(self, audio, sample_rate: int = 16000, threshold: float = 0.72) -> dict:
        return self.noise.match(audio, sample_rate, threshold)

    def delete_noise_sample(self, sample_id: int):
        return self.noise.delete(sample_id)

    # ---- 噪声下设备身份识别 ----
    def enroll_device_fingerprint(self, device_id: str, samples: list) -> dict:
        """录入设备声学指纹（复用健康声纹基线作为身份模板）。"""
        return self.enroll_baseline(device_id, samples)

    def identify_device(self, audio, sample_rate: int = 16000,
                        top_k: int = 3, threshold: float = DEFAULT_ID_THRESHOLD) -> dict:
        """在环境噪音干扰下根据声学特征识别设备身份。"""
        return self.identifier.identify(audio, sample_rate, top_k, threshold)

    # ---- 设备库迁移 ----
    def export_device_library(self, path: str) -> ExportResult:
        return self.device_library.export(path)

    def import_device_library(self, path: str, conflict: str = "merge",
                              device_map: dict | None = None):
        return self.device_library.import_(path, conflict, device_map)

    def verify_device_library(self, path: str):
        return self.device_library.verify(path)

    # ---- 特征库迁移 ----
    def export_library(self, path: str, desensitized: bool = True) -> ExportResult:
        return self.library.export(path, desensitized)

    def import_library(self, path: str, conflict: str = "merge",
                       link_policy: str = "auto_create",
                       device_map: dict | None = None):
        return self.library.import_(path, conflict, link_policy, device_map)

    def verify_library(self, path: str):
        return self.library.verify(path)

    # ---- 迁移关联状态 ----
    def migration_link_status(self) -> dict:
        return self.store.link_status()

    def repair_links(self, mode: str = "create_devices") -> dict:
        return self.store.repair_links(mode)
