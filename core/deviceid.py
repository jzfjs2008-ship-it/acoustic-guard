"""噪声干扰下的设备声学身份识别。

落地方案（调研结论的工程化）：
1. 特征域谱减：用环境噪音库的平均特征谱对含噪特征做补偿；
2. 归一化梅尔形状指纹：弱化音量、麦克风增益和噪声能量影响；
3. 设备声纹库比对：与每台设备已录入的声纹基线做余弦匹配，输出 Top-K。
"""
from __future__ import annotations

import json
from typing import Optional

import numpy as np

from .features import MFCCBaseline, spectral_envelope
from .noise import NoiseLibrary
from .storage import Store

DEFAULT_ID_THRESHOLD = 0.62


class DeviceIdentifier:
    def __init__(self, store: Store, noise_library: NoiseLibrary):
        self.store = store
        self.noise = noise_library

    def enroll(self, device_id: str, audio_samples: list, sample_rate: int = 16000) -> dict:
        """建立设备高分辨率谱包络模板（与四态基线并存）。"""
        envelopes = []
        for audio in audio_samples:
            y = self.noise._resample(audio, sample_rate)
            if y.size == 0:
                continue
            envelopes.append(spectral_envelope(y, 16000))
        if not envelopes:
            raise ValueError("录入样本为空")
        profile = np.mean(np.stack(envelopes), axis=0)
        norm = float(np.linalg.norm(profile))
        profile = profile / norm if norm > 1e-9 else profile
        self.store.save_device_profile(device_id, json.dumps(profile.tolist()))
        return {"device_id": device_id, "enrolled": True, "dim": len(profile)}

    @staticmethod
    def enhance_envelope(envelope, noise_profile) -> np.ndarray:
        """高分辨率谱包络上的特征域谱减。"""
        x = np.asarray(envelope, dtype=np.float64)
        if noise_profile is None:
            return x
        n = np.asarray(noise_profile, dtype=np.float64)
        if x.shape != n.shape:
            return x
        denom = float(np.dot(n, n))
        if denom < 1e-12:
            return x
        gain = max(0.0, min(1.0, float(np.dot(x, n) / denom)))
        enhanced = np.maximum(x - 0.45 * gain * n, 0.0)
        norm = float(np.linalg.norm(enhanced))
        return enhanced / norm if norm > 1e-9 else enhanced

    @staticmethod
    def fingerprint(features) -> np.ndarray:
        """把特征向量转成抗音量变化的梅尔形状指纹。"""
        x = np.asarray(features, dtype=np.float64)
        mel = np.log1p(np.maximum(x[3:], 0.0))
        mel = mel - mel.mean()
        norm = float(np.linalg.norm(mel))
        mel = mel / norm if norm > 1e-9 else np.zeros_like(mel)
        # 过零率/频谱通量作为弱辅助维度，避免完全依赖频带形状
        aux = np.array([
            0.12 * np.log10(float(x[1]) + 1e-4),
            0.08 * np.log10(float(x[2]) + 1e-6),
        ])
        vec = np.concatenate([mel, aux])
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 1e-9 else vec

    @staticmethod
    def enhance_features(features, noise_profile) -> np.ndarray:
        """特征域谱减：按噪声投影比例从含噪特征中扣除噪声谱。"""
        x = np.asarray(features, dtype=np.float64).copy()
        if noise_profile is None:
            return x
        n = np.asarray(noise_profile, dtype=np.float64)
        if x.shape != n.shape:
            return x
        mel_x = np.maximum(x[3:], 0.0)
        mel_n = np.maximum(n[3:], 0.0)
        denom = float(np.dot(mel_n, mel_n))
        if denom < 1e-12:
            return x
        gain = float(np.dot(mel_x, mel_n) / denom)
        gain = max(0.0, min(1.0, gain))
        # 0.85 的扣除系数留有安全余量，避免过减把设备基频一起削掉
        x[3:] = np.maximum(mel_x - 0.85 * gain * mel_n, 0.0)
        x[0] = max(float(x[0]) - 0.85 * gain * abs(float(n[0])), 0.0)
        x[1] = max(float(x[1]) - 0.25 * gain * abs(float(n[1])), 0.0)
        x[2] = max(float(x[2]) - 0.25 * gain * abs(float(n[2])), 0.0)
        return x

    @staticmethod
    def _cosine01(a: np.ndarray, b: np.ndarray) -> float:
        denom = float(np.linalg.norm(a) * np.linalg.norm(b))
        if denom < 1e-12:
            return 0.0
        cos = float(np.dot(a, b) / denom)
        return 0.5 + 0.5 * max(-1.0, min(1.0, cos))

    def identify(self, audio, sample_rate: int = 16000,
                 top_k: int = 3, threshold: float = DEFAULT_ID_THRESHOLD) -> dict:
        """识别一段含环境噪音的录音来自哪台已录入设备。"""
        raw_features, rms = self.noise.analyze(audio, sample_rate)
        noise_match = self.noise.match_features(raw_features)
        noise_label = noise_match.get("label") if noise_match.get("is_noise") else None

        y = self.noise._resample(audio, sample_rate)
        envelope = spectral_envelope(y, 16000)
        env_profile = self.noise.spectral_profile(noise_label)
        query_hi = self.enhance_envelope(envelope, env_profile)

        low_profile = self.noise.profile(noise_label)
        query_lo = self.fingerprint(self.enhance_features(raw_features, low_profile))
        raw_query_lo = self.fingerprint(raw_features)

        device_names = {d["id"]: d.get("name") or d["id"] for d in self.store.devices()}
        device_ids = set(self.store.baseline_device_ids())
        device_ids.update(row["device_id"] for row in self.store.device_profiles())
        candidates = []
        for device_id in device_ids:
            high_payload = self.store.load_device_profile(device_id)
            base_vec = None
            if high_payload:
                try:
                    candidate = np.asarray(json.loads(high_payload), dtype=np.float64)
                    if candidate.shape == query_hi.shape:
                        base_vec = candidate
                        score = self._cosine01(query_hi, base_vec)
                        raw_score = self._cosine01(envelope, base_vec)
                except (TypeError, ValueError):
                    base_vec = None
            if base_vec is None:
                payload = self.store.load_baseline(device_id)
                if not payload:
                    continue
                try:
                    baseline = MFCCBaseline.from_dict(json.loads(payload))
                    base_vec = self.fingerprint(baseline.mu)
                except (ValueError, KeyError, TypeError):
                    continue
                score = self._cosine01(query_lo, base_vec)
                raw_score = self._cosine01(raw_query_lo, base_vec)
            candidates.append({
                "device_id": device_id,
                "device_name": device_names.get(device_id, device_id),
                "similarity": round(score, 3),
                "raw_similarity": round(raw_score, 3),
            })
        candidates.sort(key=lambda item: item["similarity"], reverse=True)
        best = candidates[0] if candidates else {
            "device_id": "", "device_name": "", "similarity": 0.0, "raw_similarity": 0.0
        }
        identified = bool(best["similarity"] >= threshold and best["device_id"])
        return {
            "identified": identified,
            "device_id": best["device_id"] if identified else "",
            "device_name": best["device_name"] if identified else "",
            "similarity": best["similarity"],
            "raw_similarity": best["raw_similarity"],
            "threshold": threshold,
            "rms": round(rms, 5),
            "noise": noise_match,
            "noise_compensated": env_profile is not None,
            "fingerprint": "spectral-envelope-96" if env_profile is not None else "mel-shape-19",
            "candidates": candidates[:max(1, min(top_k, 10))],
        }
