"""点检模式（对应开发书 9.2）：单设备主动巡检，四态判定 + 基线比对。

完全离线，不依赖大模型。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .audio import Sampler, AudioConfig, STATE_LABELS
from .features import extract, build_baseline, MFCCBaseline
from .classifier import FourStateClassifier
from .noise import NoiseLibrary
from .storage import Store


@dataclass
class CheckResult:
    device_id: str
    state: str
    state_label: str
    confidence: float
    similarity: float
    verdict: str
    noise_label: str = ""
    noise_confidence: float = 0.0

    def to_dict(self):
        return {
            "device_id": self.device_id,
            "state": self.state,
            "state_label": self.state_label,
            "confidence": round(self.confidence, 3),
            "similarity": round(self.similarity, 3),
            "verdict": self.verdict,
            "noise_label": self.noise_label,
            "noise_confidence": round(self.noise_confidence, 3),
        }


class PointChecker:
    def __init__(self, classifier: FourStateClassifier, store: Store,
                 sampler: Sampler | None = None, noise_library: NoiseLibrary | None = None):
        self.classifier = classifier
        self.store = store
        self.sampler = sampler or Sampler(AudioConfig(mode="point_check"))
        self.noise_library = noise_library
        # 点检为独立单次判断，不做跨样本平滑（平滑仅用于连续监听）

    def set_baseline(self, device_id: str, audio_samples: list[np.ndarray]):
        """由正常音频样本提取特征并建立、保存设备基线。"""
        features = [extract(self.sampler.collect(a), self.sampler.config.sample_rate)
                    for a in audio_samples]
        baseline = build_baseline(device_id, features)
        self.store.save_baseline(device_id, _baseline_to_json(baseline))

    def check(self, device_id: str, audio: np.ndarray) -> CheckResult:
        """对一段点检录音做四态判定与基线比对。"""
        y = self.sampler.collect(audio)
        x = extract(y, self.sampler.config.sample_rate)
        proba = self.classifier.predict_proba(x)[0]
        idx = int(proba.argmax())
        state = self.classifier.predict(x)
        confidence = float(proba[idx])

        similarity = 1.0
        payload = self.store.load_baseline(device_id)
        if payload:
            baseline = _baseline_from_json(payload)
            similarity = baseline.similarity(x)

        noise_match = (self.noise_library.match_features(x)
                       if self.noise_library else {"is_noise": False, "label_name": "",
                                                   "confidence": 0.0})
        if self.sampler.is_silent(y):
            verdict = "无效"
        elif noise_match["is_noise"]:
            # 现场干扰（叉车/雨声/人声/喇叭/天车）命中噪音库时，不当作设备本体异常
            verdict = "环境噪声"
        elif state == "fault":
            verdict = "异常"
        elif similarity < 0.3:
            # 与基线偏离较大（可能是未见过的新工况或劣化）
            verdict = "漂移"
        else:
            # 四态判定为正常状态（空载/负载/启停）且未显著偏离基线
            verdict = "正常"

        detail = f"similarity={similarity:.3f}, verdict={verdict}"
        if noise_match["is_noise"]:
            detail += f", noise={noise_match['label_name']}:{noise_match['confidence']:.3f}"
        self.store.add_event(device_id, state, confidence, "point_check", detail=detail)
        return CheckResult(device_id, state, STATE_LABELS.get(state, state),
                           confidence, similarity, verdict,
                           noise_label=noise_match.get("label_name", ""),
                           noise_confidence=noise_match.get("confidence", 0.0))


def _baseline_to_json(baseline: MFCCBaseline) -> str:
    import json
    return json.dumps(baseline.to_dict())


def _baseline_from_json(payload: str) -> MFCCBaseline:
    import json
    return MFCCBaseline.from_dict(json.loads(payload))
