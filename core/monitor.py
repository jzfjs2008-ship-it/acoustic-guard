"""统一监听判断模式（对应开发书 9.3）。

多节点持续采样上报特征，中心引擎集中判断（纯本地算法，无大模型）。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .audio import Sampler, AudioConfig, STATE_LABELS, detect_switch_envelope
from .features import extract
from .classifier import FourStateClassifier, ID_STATES, StateSmoother
from .noise import NoiseLibrary
from .storage import Store


@dataclass
class MonitorNode:
    node_id: str
    device_id: str
    area: str = ""

    def report(self, audio: np.ndarray, classifier: FourStateClassifier,
               sampler: Sampler, noise: float = 0.0) -> np.ndarray:
        """节点端本地初判，上报四态概率（而非原始音频）。"""
        y = sampler.collect(audio)
        x = extract(y, sampler.config.sample_rate)
        if noise:
            x = x + np.random.normal(0, noise, len(x))
        return classifier.predict_proba(x)[0]


class CentralJudge:
    """中心判断引擎：时间对齐、设备归属、多源融合、冲突消解、状态平滑。"""

    def __init__(self, store: Store, classifier: FourStateClassifier):
        self.store = store
        self.classifier = classifier
        # 每台设备独立的状态平滑器，抑制连续监听中的瞬时抖动
        self._smoothers: dict[str, StateSmoother] = {}

    def judge(self, device_id: str, reports: list[np.ndarray],
              source: str = "monitor", noise: dict | None = None) -> dict:
        """融合同一设备的多节点概率报告，输出统一状态。"""
        if not reports:
            raise ValueError("无节点报告")
        avg = np.mean(np.stack(reports), axis=0)
        idx = int(avg.argmax())
        raw_state = ID_STATES[idx]
        confidence = float(avg[idx])

        # 连续监听链路：对瞬时状态做时序平滑（点检不走此路径）
        smoother = self._smoothers.setdefault(device_id, StateSmoother())
        state = smoother.smooth(raw_state)

        # 冲突消解：节点间 top1 不一致时记录低一致度
        tops = [int(r.argmax()) for r in reports]
        agreement = sum(1 for t in tops if t == idx) / len(tops)
        if noise and noise.get("is_noise"):
            detail = f"环境噪声={noise.get('label_name','')}:{noise.get('confidence',0):.3f}"
            verdict = "环境噪声"
        elif agreement < 0.6:
            detail = f"节点一致度低({agreement:.2f})，建议点检复核"
            verdict = "待复核"
        else:
            detail = f"节点数={len(reports)}, 一致度={agreement:.2f}"
            verdict = state

        self.store.add_event(device_id, state, confidence, source, detail=detail)
        return {
            "device_id": device_id,
            "state": state,
            "state_label": STATE_LABELS.get(state, state),
            "confidence": round(confidence, 3),
            "agreement": round(agreement, 3),
            "verdict": verdict,
            "noise_label": noise.get("label_name", "") if noise else "",
        }

    def global_state(self) -> dict:
        """全局设备状态表：每个设备取最近一次事件。"""
        return {
            ev["device_id"]: {
                "state": ev["state"],
                "confidence": ev["confidence"],
                "source": ev["source"],
                "ts": ev["ts_local"],
            }
            for ev in self.store.latest_state_per_device()
        }


class UnifiedMonitor:
    """统一监听模式高层封装。"""

    def __init__(self, store: Store, classifier: FourStateClassifier,
                 noise_library: NoiseLibrary | None = None):
        self.store = store
        self.classifier = classifier
        self.sampler = Sampler(AudioConfig(mode="monitor"))
        self.nodes: dict[str, MonitorNode] = {}
        self.judge = CentralJudge(store, classifier)
        self.noise_library = noise_library

    def register_node(self, node_id: str, device_id: str, area: str = ""):
        node = MonitorNode(node_id, device_id, area)
        self.nodes[node_id] = node
        self.store.add_node(node_id, device_id, area)
        return node

    def ingest(self, node_id: str, audio: np.ndarray, noise: float = 0.0) -> dict:
        """节点上报音频 → 本地初判 → 中心融合判断。"""
        node = self.nodes.get(node_id)
        if not node:
            raise ValueError(f"未注册节点: {node_id}")
        report = node.report(audio, self.classifier, self.sampler, noise)
        noise_match = (self.noise_library.match(audio, self.sampler.config.sample_rate)
                       if self.noise_library else None)
        # 真实场景中此处为异步批量上报；演示中直接按设备聚合最近报告
        return {"node_id": node_id, "device_id": node.device_id,
                "report": report.tolist(), "noise": noise_match}

    def judge_device(self, device_id: str, reports: list[np.ndarray],
                     noise: dict | None = None) -> dict:
        return self.judge.judge(device_id, reports, noise=noise)

    def detect_switch(self, audio: np.ndarray) -> bool:
        return detect_switch_envelope(audio, self.sampler.config.sample_rate)
