"""音频采样与前端处理模块（对应开发书第 5 章采样模块）。

提供：
  - AudioConfig：采样参数配置（三模式）
  - Sampler：采样策略控制器 + 采集器 + 预处理器 + VAD
  - 合成器：用于无硬件环境下的测试与演示
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Iterator, Optional

import numpy as np

STATES = ("idle", "loaded", "start_stop", "fault")
STATE_LABELS = {"idle": "空载", "loaded": "负载", "start_stop": "启停", "fault": "故障"}

# 环境噪音类别：用于采集现场干扰样本，避免叉车/人声/喇叭等被误判为设备故障。
NOISE_LABELS = {
    "forklift": "叉车",
    "rain": "下雨",
    "voice": "人声",
    "horn": "汽车喇叭",
    "crane": "天车",
    "other": "其他",
}


@dataclass
class AudioConfig:
    """采样参数。"""
    sample_rate: int = 16000
    channels: int = 1
    frame_ms: int = 25
    hop_ms: int = 10
    mode: str = "point_check"     # point_check / monitor / event
    highpass_hz: float = 80.0
    clip_threshold: float = 0.98

    @property
    def frame_size(self) -> int:
        return int(self.sample_rate * self.frame_ms / 1000)

    @property
    def hop_size(self) -> int:
        return int(self.sample_rate * self.hop_ms / 1000)


class Sampler:
    """采样模块核心：负责音频获取、预处理、分帧与 VAD。

    真实设备上，``_read_source`` 由麦克风采集实现；本参考实现支持传入
    numpy 数组作为数据源（文件/合成/网络），接口一致。
    """

    def __init__(self, config: Optional[AudioConfig] = None):
        self.config = config or AudioConfig()

    def preprocess(self, y: np.ndarray) -> np.ndarray:
        """预加重 + 高通滤波近似 + 削波检测。"""
        cfg = self.config
        y = np.asarray(y, dtype=np.float32)
        if y.size == 0:
            return y  # 空输入（如空录音/解码失败）直接返回，避免 np.max 抛异常
        if np.max(np.abs(y)) >= cfg.clip_threshold:
            # 削波时压缩幅值，避免特征失真（并可在上层标记无效）
            y = y * (cfg.clip_threshold * 0.95 / np.max(np.abs(y)))
        # 一阶高通：y[n] - a*y[n-1]
        rc = 1.0 / (2 * math.pi * cfg.highpass_hz)
        a = rc / (rc + 1.0 / cfg.sample_rate)
        out = np.empty_like(y)
        prev = 0.0
        for i, v in enumerate(y):
            out[i] = a * (prev + v - (y[i - 1] if i > 0 else 0.0))
            prev = out[i]
        return out.astype(np.float32)

    def frames(self, y: np.ndarray) -> np.ndarray:
        """分帧。"""
        cfg = self.config
        n, hop = cfg.frame_size, cfg.hop_size
        if len(y) < n:
            y = np.pad(y, (0, n - len(y)))
        return np.array([y[i:i + n] for i in range(0, len(y) - n + 1, hop)])

    def is_silent(self, y: np.ndarray, threshold: float = 0.01) -> bool:
        """VAD：基于短时能量的静音判别。"""
        return float(np.sqrt(np.mean(y ** 2))) < threshold

    def collect(self, source: np.ndarray) -> np.ndarray:
        """采集一段音频并预处理。"""
        return self.preprocess(np.asarray(source, dtype=np.float32))

    def stream(self, source: np.ndarray) -> Iterator[np.ndarray]:
        """按帧流式输出，供常驻监听使用。"""
        for frame in self.frames(self.preprocess(source)):
            yield frame


# ---------------------------------------------------------------------------
# 合成器：无硬件环境下的测试数据源
# ---------------------------------------------------------------------------
def synth(state: str, duration: float = 4.0, sample_rate: int = 16000,
          seed: int = 0) -> np.ndarray:
    """合成指定状态的设备音频（用于测试与演示）。"""
    if state not in STATES:
        raise ValueError(f"未知状态: {state}")
    rng = np.random.default_rng(seed)
    t = np.arange(int(sample_rate * duration)) / sample_rate
    base = 0.12 * np.sin(2 * np.pi * 50 * t)
    harmonics = sum(0.05 / h * np.sin(2 * np.pi * 50 * h * t) for h in range(2, 7))

    if state == "idle":
        y = base * 0.6 + harmonics * 0.5 + rng.normal(0, 0.01, len(t))
    elif state == "loaded":
        y = base * 1.6 + harmonics * 1.4 + rng.normal(0, 0.02, len(t))
        y += 0.04 * np.sin(2 * np.pi * 120 * t)
    elif state == "start_stop":
        env = np.clip(t / 1.0, 0, 1) * np.clip((duration - t) / 1.0, 0, 1)
        y = (base + harmonics) * env * 2 + rng.normal(0, 0.015, len(t))
    else:  # fault
        impulse = np.zeros_like(t)
        for k in np.arange(0, duration, 0.25):
            i = int(k * sample_rate)
            impulse[i:i + 200] += np.hanning(200) * 0.9
        y = base + harmonics + impulse + 0.06 * rng.normal(0, 1, len(t))
        y += 0.03 * np.sin(2 * np.pi * 2400 * t)
    return np.clip(y, -1, 1).astype(np.float32)


def synth_noise(label: str, duration: float = 4.0, sample_rate: int = 16000,
                seed: int = 0) -> np.ndarray:
    """合成常见环境噪音（用于无麦克风环境下的测试与演示）。"""
    if label not in NOISE_LABELS:
        raise ValueError(f"未知环境噪音类别: {label}")
    rng = np.random.default_rng(seed)
    t = np.arange(int(sample_rate * duration)) / sample_rate
    n = len(t)

    if label == "forklift":
        y = 0.10 * np.sin(2 * np.pi * 38 * t) + 0.04 * np.sin(2 * np.pi * 76 * t)
        y += rng.normal(0, 0.025, n)
        for k in np.arange(0.6, duration, 1.2):
            i, width = int(k * sample_rate), int(0.15 * sample_rate)
            y[i:i + width] += 0.05 * np.sin(2 * np.pi * 1100 * t[i:i + width]) * np.hanning(width)
    elif label == "rain":
        white = rng.normal(0, 1, n)
        # 简单一阶差分近似高通，突出雨声的高频沙沙感
        y = 0.09 * np.diff(np.concatenate(([0.0], white)))
        y += 0.01 * rng.normal(0, 1, n)
    elif label == "voice":
        syllable = 0.5 + 0.5 * np.sin(2 * np.pi * 3.2 * t)
        y = syllable * (0.07 * np.sin(2 * np.pi * 190 * t) +
                        0.05 * np.sin(2 * np.pi * 320 * t) +
                        0.03 * np.sin(2 * np.pi * 780 * t))
        y += rng.normal(0, 0.012, n)
    elif label == "horn":
        env = np.clip(t / 0.15, 0, 1) * np.clip((duration - t) / 0.25, 0, 1)
        y = env * (0.16 * np.sin(2 * np.pi * 420 * t) + 0.12 * np.sin(2 * np.pi * 525 * t))
        y += rng.normal(0, 0.01, n)
    elif label == "crane":
        y = 0.11 * np.sin(2 * np.pi * 55 * t) + 0.05 * np.sin(2 * np.pi * 110 * t)
        y += rng.normal(0, 0.02, n)
        for k in np.arange(0.5, duration, 1.7):
            i, width = int(k * sample_rate), int(0.08 * sample_rate)
            y[i:i + width] += 0.12 * rng.normal(0, 1, width) * np.hanning(width)
    else:
        brown = np.cumsum(rng.normal(0, 0.004, n))
        y = 0.35 * brown + 0.03 * rng.normal(0, 1, n)

    return np.clip(y, -1, 1).astype(np.float32)


def synth_device(device_id: str, state: str = "loaded", duration: float = 4.0,
                 sample_rate: int = 16000, seed: int = 0) -> np.ndarray:
    """按设备 ID 合成带稳定个体差异的设备声纹，用于演示/测试设备识别。

    不同设备有不同基频与谐波结构；同设备多次采样保持指纹稳定。
    """
    if state not in STATES:
        raise ValueError(f"未知状态: {state}")
    digest = hashlib.sha256(device_id.encode("utf-8")).digest()
    base_hz = 42.0 + (digest[0] % 83)          # 42~124 Hz
    harmonic_decay = 0.045 + (digest[1] % 8) * 0.004
    formant_hz = 320.0 + (digest[2] % 12) * 55.0
    seed_value = seed + int.from_bytes(digest[:4], "big") % 10000
    rng = np.random.default_rng(seed_value)
    t = np.arange(int(sample_rate * duration)) / sample_rate

    y = np.zeros_like(t)
    for h in range(1, 7):
        amp = 0.13 / (h ** (1.0 + digest[1] % 3 / 10.0))
        y += amp * np.sin(2 * np.pi * base_hz * h * t + h * 0.31 * digest[3])
    y += harmonic_decay * np.sin(2 * np.pi * formant_hz * t)

    if state == "idle":
        y *= 0.55
    elif state == "loaded":
        y *= 1.15
    elif state == "start_stop":
        env = np.clip(t / 0.8, 0, 1) * np.clip((duration - t) / 0.8, 0, 1)
        y *= env * 1.6
    else:  # fault
        for k in np.arange(0.2, duration, 0.28):
            i, width = int(k * sample_rate), int(0.012 * sample_rate)
            y[i:i + width] += 0.18 * np.hanning(width)
        y += 0.02 * rng.normal(0, 1, len(t))

    y += rng.normal(0, 0.008 + (digest[4] % 5) * 0.001, len(t))
    return np.clip(y, -1, 1).astype(np.float32)


def mix_at_snr(signal: np.ndarray, noise: np.ndarray, snr_db: float = 5.0) -> np.ndarray:
    """把背景噪声按指定信噪比混入目标声音。"""
    x = np.asarray(signal, dtype=np.float32)
    n = np.asarray(noise, dtype=np.float32)
    if x.size == 0:
        return n
    if n.size == 0:
        return x
    if n.size < x.size:
        n = np.tile(n, int(x.size // n.size) + 1)[:x.size]
    else:
        n = n[:x.size]
    px = float(np.mean(x ** 2)) + 1e-12
    pn = float(np.mean(n ** 2)) + 1e-12
    scale = math.sqrt(px / (pn * (10 ** (snr_db / 10.0))))
    return np.clip(x + scale * n, -1, 1).astype(np.float32)


def detect_switch_envelope(y: np.ndarray, sample_rate: int = 16000,
                           window_ms: int = 200) -> bool:
    """纯能量包络检测启停事件（无网络、无大模型）。"""
    win = int(sample_rate * window_ms / 1000)
    if win <= 0 or len(y) < win:
        return False
    env = np.array([math.sqrt(np.mean(y[i:i + win] ** 2))
                    for i in range(0, len(y) - win + 1, win)])
    return bool(env.max() - env.min() > 0.05)
