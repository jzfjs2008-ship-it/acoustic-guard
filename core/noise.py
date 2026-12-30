"""环境噪音样本库。

用于采集叉车、下雨、人声、汽车喇叭、天车等现场干扰声音，提取特征指纹，
在点检/监听时识别"这是环境噪声"而不是设备本体故障，从而降低误报。
"""
from __future__ import annotations

import json
import math
from typing import Optional

import numpy as np

from .audio import NOISE_LABELS, Sampler, AudioConfig
from .features import extract, spectral_envelope
from .storage import Store

DEFAULT_NOISE_THRESHOLD = 0.72


class NoiseLibrary:
    def __init__(self, store: Store, sampler: Optional[Sampler] = None):
        self.store = store
        self.sampler = sampler or Sampler(AudioConfig(mode="event"))

    @staticmethod
    def labels() -> list[dict]:
        return [{"value": key, "label": name} for key, name in NOISE_LABELS.items()]

    @staticmethod
    def _label_name(label: str) -> str:
        return NOISE_LABELS.get(label, label or "未分类")

    def _resample(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        y = np.asarray(audio, dtype=np.float32)
        if sample_rate == 16000 or y.size == 0:
            return y
        n = max(1, int(len(y) * 16000 / sample_rate))
        return np.interp(np.linspace(0, len(y) - 1, n),
                         np.arange(len(y)), y).astype(np.float32)

    def analyze(self, audio, sample_rate: int = 16000) -> tuple[np.ndarray, float]:
        """预处理 + 特征提取。返回 (特征向量, RMS)。"""
        y = self.sampler.collect(self._resample(audio, sample_rate))
        if y.size == 0:
            y = np.zeros(16000, dtype=np.float32)
        return extract(y, 16000), float(np.sqrt(np.mean(y ** 2)))

    def add_sample(self, label: str, name: str, location: str, audio,
                   sample_rate: int = 16000, recording_path: str = "") -> dict:
        if label not in NOISE_LABELS:
            raise ValueError(f"未知环境噪音类别: {label}")
        features, rms = self.analyze(audio, sample_rate)
        y = self._resample(audio, sample_rate)
        env = spectral_envelope(y, 16000)
        sample_id = self.store.add_noise_sample(
            label=label,
            name=name or self._label_name(label),
            location=location or "",
            path=recording_path,
            sample_rate=16000,
            duration=round(len(y) / 16000, 2),
            features=json.dumps(features.tolist()),
            rms=round(rms, 5),
            profile=json.dumps(env.tolist()),
        )
        return {
            "id": sample_id,
            "label": label,
            "label_name": self._label_name(label),
            "name": name or self._label_name(label),
            "location": location or "",
            "duration": round(len(y) / 16000, 2),
            "rms": round(rms, 5),
            "feature_count": len(features),
        }

    def samples(self, label: Optional[str] = None, limit: int = 200) -> list[dict]:
        result = []
        for row in self.store.noise_samples(label, limit):
            item = dict(row)
            try:
                item["feature_count"] = len(json.loads(item.get("features") or "[]"))
            except (ValueError, TypeError):
                item["feature_count"] = 0
            item.pop("features", None)
            item["label_name"] = self._label_name(item.get("label", ""))
            result.append(item)
        return result

    def stats(self) -> dict:
        raw = self.store.noise_stats()
        stats = {key: 0 for key in NOISE_LABELS}
        stats.update(raw)
        return stats

    def profile(self, label: Optional[str] = None) -> Optional[np.ndarray]:
        """噪音类别的平均特征谱，用于特征域谱减补偿。"""
        vectors = []
        for row in self.store.noise_samples(label, 1000):
            try:
                vectors.append(np.asarray(json.loads(row["features"]), dtype=np.float64))
            except (TypeError, ValueError):
                continue
        if not vectors:
            return None
        return np.mean(np.stack(vectors), axis=0)

    @staticmethod
    def _profile_from_wav(path: str) -> Optional[np.ndarray]:
        try:
            import wave
            with wave.open(path, "rb") as wf:
                pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2")
                rate = wf.getframerate()
            if pcm.size == 0:
                return None
            y = pcm.astype(np.float32) / 32768.0
            return spectral_envelope(y, rate or 16000)
        except (OSError, ValueError, EOFError):
            return None

    def spectral_profile(self, label: Optional[str] = None) -> Optional[np.ndarray]:
        """噪音类别的高分辨率谱包络均值，用于设备识别补偿。"""
        vectors = []
        for row in self.store.noise_samples(label, 1000):
            raw = row.get("profile")
            vector = None
            if raw:
                try:
                    vector = np.asarray(json.loads(raw), dtype=np.float64)
                except (TypeError, ValueError):
                    vector = None
            if vector is None and row.get("path"):
                vector = self._profile_from_wav(row["path"])
            if vector is not None:
                vectors.append(vector)
        if not vectors:
            return None
        profile = np.mean(np.stack(vectors), axis=0)
        norm = float(np.linalg.norm(profile))
        return profile / norm if norm > 1e-9 else profile

    def delete(self, sample_id: int) -> Optional[dict]:
        return self.store.delete_noise_sample(sample_id)

    @staticmethod
    def _shape(features: np.ndarray) -> np.ndarray:
        """梅尔频带形状向量，去均值后做余弦比较，弱化绝对音量影响。"""
        mel = np.asarray(features[3:], dtype=np.float64)
        mel = mel - mel.mean()
        norm = float(np.linalg.norm(mel))
        return mel / norm if norm > 1e-9 else np.zeros_like(mel)

    @staticmethod
    def _ratio_score(a: float, b: float) -> float:
        a, b = abs(float(a)) + 1e-6, abs(float(b)) + 1e-6
        return float(math.exp(-abs(math.log(a / b))))

    def _score(self, features: np.ndarray, stored: np.ndarray) -> float:
        shape = float(np.dot(self._shape(features), self._shape(stored)))
        shape01 = 0.5 + 0.5 * max(-1.0, min(1.0, shape))
        rms_score = self._ratio_score(features[0], stored[0])
        zcr_score = self._ratio_score(features[1], stored[1])
        flux_score = self._ratio_score(features[2], stored[2])
        return 0.70 * shape01 + 0.12 * zcr_score + 0.10 * flux_score + 0.08 * rms_score

    def match_features(self, features, threshold: float = DEFAULT_NOISE_THRESHOLD) -> dict:
        """用已提取的特征匹配环境噪音库，用于点检/监听抑制误报。"""
        features = np.asarray(features, dtype=np.float64)
        best = {"is_noise": False, "label": "", "label_name": "",
                "confidence": 0.0, "sample_id": None, "threshold": threshold}
        for row in self.store.noise_samples(limit=1000):
            try:
                stored = np.asarray(json.loads(row["features"]), dtype=np.float64)
            except (TypeError, ValueError):
                continue
            if stored.shape != features.shape:
                continue
            score = self._score(features, stored)
            if score > best["confidence"]:
                best = {
                    "is_noise": score >= threshold,
                    "label": row["label"],
                    "label_name": self._label_name(row["label"]),
                    "confidence": round(score, 3),
                    "sample_id": row["id"],
                    "threshold": threshold,
                }
        return best

    def match(self, audio, sample_rate: int = 16000,
              threshold: float = DEFAULT_NOISE_THRESHOLD) -> dict:
        features, _ = self.analyze(audio, sample_rate)
        return self.match_features(features, threshold)
