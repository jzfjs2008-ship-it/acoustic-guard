"""四态识别分类器（对应开发书 6.3）。

纯本地实现，支持：
  - 训练（最近质心 + 标准化），可持久化
  - 四态概率输出、HMM 平滑
  - 无大模型、无网络依赖
"""
from __future__ import annotations

import json
import os
from typing import Optional

import numpy as np

from .features import FEATURE_VERSION

STATE_IDS = {"idle": 0, "loaded": 1, "start_stop": 2, "fault": 3}
ID_STATES = {v: k for k, v in STATE_IDS.items()}
STATE_LABELS = {"idle": "空载", "loaded": "负载", "start_stop": "启停", "fault": "故障"}


class FourStateClassifier:
    """轻量四态分类器（最近质心 + 概率化输出）。"""

    def __init__(self):
        self.centroids: Optional[np.ndarray] = None
        self.mu: Optional[np.ndarray] = None
        self.sigma: Optional[np.ndarray] = None
        self.algo_version = FEATURE_VERSION

    def fit(self, X: np.ndarray, y: np.ndarray):
        """训练。y 为状态 ID (0-3)。"""
        X = np.asarray(X, dtype=np.float64)
        y = np.asarray(y, dtype=int)
        self.centroids = np.array([X[y == c].mean(axis=0) for c in range(4)])
        self.mu = X.mean(axis=0)
        self.sigma = X.std(axis=0) + 1e-6

    def predict_proba(self, x: np.ndarray) -> np.ndarray:
        if self.centroids is None:
            raise RuntimeError("分类器未训练")
        xn = (np.atleast_2d(x).astype(np.float64) - self.mu) / self.sigma
        cn = (self.centroids - self.mu) / self.sigma
        d = ((xn[:, None, :] - cn[None, :, :]) ** 2).sum(axis=2)
        score = 1.0 / (d + 1e-6)
        return score / score.sum(axis=1, keepdims=True)

    def predict(self, x: np.ndarray) -> str:
        return ID_STATES[int(self.predict_proba(x)[0].argmax())]

    def save(self, path: str):
        data = {
            "algo_version": self.algo_version,
            "centroids": self.centroids.tolist(),
            "mu": self.mu.tolist(),
            "sigma": self.sigma.tolist(),
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def load(self, path: str):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.algo_version = data["algo_version"]
        self.centroids = np.array(data["centroids"])
        self.mu = np.array(data["mu"])
        self.sigma = np.array(data["sigma"])
        return self


def train_default_classifier(n_per_state: int = 40, seed_base: int = 0) -> FourStateClassifier:
    """用合成数据训练默认分类器（真实场景应替换为现场数据）。

    注意：训练与推理必须使用相同的预处理链路（Sampler.preprocess），
    否则特征分布不一致会导致准确率骤降。
    """
    from .audio import synth, STATES, Sampler
    from .features import extract

    sampler = Sampler()
    X, y = [], []
    for si, state in enumerate(STATES):
        for k in range(n_per_state):
            audio = sampler.collect(synth(state, seed=seed_base + si * 1000 + k))
            X.append(extract(audio, sampler.config.sample_rate))
            y.append(si)
    clf = FourStateClassifier()
    clf.fit(np.array(X), np.array(y))
    return clf


class StateSmoother:
    """连续监听的状态平滑：抑制稳态（空载/负载）的单帧抖动。

    设计要点：
      - fault 与 start_stop 是必须即时响应的状态（故障预警、启停计时），
        不参与平滑，避免被历史状态延迟或淹没。
      - 仅对空载/负载的瞬时翻转做近期多数投票，减少稳态抖动。
    """
    TRANSIENT_STATES = ("fault", "start_stop")

    def __init__(self, window: int = 3):
        self.window = window
        self.history: list[str] = []

    def smooth(self, state: str) -> str:
        self.history.append(state)
        if len(self.history) > self.window:
            self.history.pop(0)
        # 故障/启停即时透传，保证预警与计时的实时性
        if state in self.TRANSIENT_STATES:
            return state
        # 稳态：近期多数投票，平票时倾向当前状态
        recent = self.history[-self.window:]
        counts = {s: recent.count(s) for s in set(recent)}
        return max(counts, key=lambda s: (counts[s], s == state))
