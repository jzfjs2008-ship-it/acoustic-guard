"""特征提取模块（对应开发书 6.1/6.2）。

纯本地、无依赖大模型。提供：
  - extract：轻量特征（RMS/过零率/频谱通量/梅尔频带能量）
  - Log-Mel 频谱（供 IMPACT 类模型使用）
  - MFCC 基线统计（供点检相似度比对）
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

FEATURE_VERSION = "local-feature-v1"


def _mel_filterbank(sample_rate: int, n_fft: int, n_mels: int) -> np.ndarray:
    """构建梅尔滤波器组。"""
    def hz_to_mel(hz):
        return 2595 * math.log10(1 + hz / 700)

    def mel_to_hz(mel):
        return 700 * (10 ** (mel / 2595) - 1)

    n_freqs = n_fft // 2 + 1
    mel_min, mel_max = hz_to_mel(0), hz_to_mel(sample_rate / 2)
    mel_points = np.linspace(mel_min, mel_max, n_mels + 2)
    hz_points = mel_to_hz(mel_points)
    bins = np.floor(hz_points / (sample_rate / n_fft)).astype(int)

    fb = np.zeros((n_mels, n_freqs), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, center, right = bins[m - 1], bins[m], bins[m + 1]
        for k in range(left, center):
            if center > left:
                fb[m - 1, k] = (k - left) / (center - left)
        for k in range(center, right):
            if right > center:
                fb[m - 1, k] = (right - k) / (right - center)
    return fb


def extract(y: np.ndarray, sample_rate: int = 16000, n_fft: int = 1024,
            hop: int = 256, n_mels: int = 16) -> np.ndarray:
    """提取轻量特征向量（端侧实时四态分类用）。

    返回维度: 3 + n_mels = [RMS, 过零率, 频谱通量, mel_band_0..N]
    """
    y = np.asarray(y, dtype=np.float32)
    if len(y) < n_fft:
        y = np.pad(y, (0, n_fft - len(y)))
    frames = np.array([y[i:i + n_fft] for i in range(0, len(y) - n_fft + 1, hop)])
    if frames.size == 0:
        frames = y[:n_fft][None, :]

    energy = float(np.mean(np.sum(frames ** 2, axis=1)))
    zcr = float(np.mean(np.abs(np.diff(np.sign(frames), axis=1)).sum(axis=1)) / n_fft)
    windowed = frames * np.hanning(n_fft)
    spec = np.abs(np.fft.rfft(windowed, axis=1))
    flux = float(np.mean(np.abs(np.diff(spec, axis=0)))) if len(spec) > 1 else 0.0

    # 频带能量：不做归一化，保留状态间的绝对能量差异
    # （空载/负载的区分正依赖于此，归一化会破坏可分性）
    mel_energy = (spec @ _mel_filterbank(sample_rate, n_fft, n_mels).T).mean(axis=0)

    return np.array([math.sqrt(energy), zcr, flux] + mel_energy.tolist(), dtype=np.float32)


def log_mel_spectrogram(y: np.ndarray, sample_rate: int = 16000,
                        n_fft: int = 2048, hop: int = 512,
                        n_mels: int = 128) -> np.ndarray:
    """生成 Log-Mel 频谱图（供 IMPACT 等模型输入）。"""
    y = np.asarray(y, dtype=np.float32)
    if len(y) < n_fft:
        y = np.pad(y, (0, n_fft - len(y)))
    frames = np.array([y[i:i + n_fft] for i in range(0, len(y) - n_fft + 1, hop)])
    spec = np.abs(np.fft.rfft(frames * np.hanning(n_fft), axis=1)) ** 2
    fb = _mel_filterbank(sample_rate, n_fft, n_mels)
    mel = np.log(np.maximum(spec @ fb.T, 1e-10))
    return mel.astype(np.float32)


def spectral_envelope(y: np.ndarray, sample_rate: int = 16000, n_fft: int = 4096,
                      bands: int = 96, f_min: float = 20.0,
                      f_max: float = 4000.0) -> np.ndarray:
    """高分辨率对数频带包络，用于设备身份指纹（与四态特征解耦）。

    返回零均值、单位长度的向量，可削弱音量/麦克风增益差异，
    突出设备基频、谐波结构和共振峰差异。
    """
    y = np.asarray(y, dtype=np.float32)
    if y.size < n_fft:
        y = np.pad(y, (0, n_fft - y.size))
    hop = n_fft // 2
    frames = np.array([y[i:i + n_fft] for i in range(0, len(y) - n_fft + 1, hop)])
    spec = np.abs(np.fft.rfft(frames * np.hanning(n_fft), axis=1)) ** 2
    power = spec.mean(axis=0)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sample_rate)
    f_max = min(f_max, sample_rate / 2 - 1)
    edges = np.logspace(np.log10(f_min), np.log10(f_max), bands + 1)
    envelope = np.empty(bands, dtype=np.float64)
    for i in range(bands):
        lo, hi = edges[i], edges[i + 1]
        mask = (freqs >= lo) & (freqs < hi)
        envelope[i] = float(power[mask].sum()) if mask.any() else 0.0
    envelope = np.log1p(envelope)
    envelope = envelope - envelope.mean()
    norm = float(np.linalg.norm(envelope))
    return envelope / norm if norm > 1e-9 else envelope


@dataclass
class MFCCBaseline:
    """点检基线：特征的标准化均值与协方差。

    各特征维度量纲差异大（RMS~2 vs 梅尔频带~50），必须先标准化再建模，
    否则协方差逆矩阵被极小方差维度主导，距离数值爆炸。
    """
    device_id: str
    mean: np.ndarray          # 标准化空间的均值（通常为 0）
    inv_cov: np.ndarray       # 标准化空间协方差的逆
    mu: np.ndarray            # 原始特征均值，用于标准化
    sigma: np.ndarray         # 原始特征标准差，用于标准化
    algo_version: str = FEATURE_VERSION

    def similarity(self, x: np.ndarray) -> float:
        """计算与基线的相似度（0-1，越高越接近健康状态）。

        使用标准化特征的归一化欧氏距离。相比完整马氏距离，对小样本
        训练（方差估计不稳）更鲁棒，避免距离数值爆炸。
        """
        xn = (np.asarray(x, dtype=np.float64) - self.mu) / self.sigma
        d = xn - self.mean
        # 平均每维距离（对维度数不敏感），再映射到 0-1
        avg_dist = float(np.linalg.norm(d)) / max(len(d) ** 0.5, 1)
        return float(1.0 / (1.0 + avg_dist))

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "mean": self.mean.tolist(),
            "inv_cov": self.inv_cov.tolist(),
            "mu": self.mu.tolist(),
            "sigma": self.sigma.tolist(),
            "algo_version": self.algo_version,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MFCCBaseline":
        return cls(d["device_id"], np.array(d["mean"]), np.array(d["inv_cov"]),
                   np.array(d.get("mu", d["mean"])),
                   np.array(d.get("sigma", np.ones(len(d["mean"])))),
                   d.get("algo_version", FEATURE_VERSION))


def build_baseline(device_id: str, samples: list[np.ndarray]) -> MFCCBaseline:
    """由多条正常样本建立基线（标准化后建模）。"""
    X = np.asarray(samples, dtype=np.float64)
    mu = X.mean(axis=0)
    sigma = X.std(axis=0) + 1e-6
    Xn = (X - mu) / sigma
    mean = Xn.mean(axis=0)
    cov = np.cov(Xn, rowvar=False) if len(Xn) > 1 else np.eye(len(mean))
    cov = np.atleast_2d(cov) + np.eye(len(mean)) * 0.1   # 正则化，避免病态
    inv_cov = np.linalg.inv(cov)
    return MFCCBaseline(device_id, mean, inv_cov, mu, sigma)
