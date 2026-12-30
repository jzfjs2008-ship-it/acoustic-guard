#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
四态声学特征可分性验证：
验证端侧提取的轻量特征能否区分 空载/负载/启停/故障 四种状态。
这是"四态识别"算法可行性的数据依据。
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.audio import synth
from core.features import extract

STATES = ["idle", "loaded", "start_stop", "fault"]
LABELS = {"idle": "空载", "loaded": "负载", "start_stop": "启停", "fault": "故障"}


def build_dataset(n_per_state=30):
    X, y = [], []
    for si, s in enumerate(STATES):
        for k in range(n_per_state):
            f = extract(synth(s, seed=si * 100 + k))
            vec = [float(f[0]), float(f[1]), float(f[2]),
                   float(max(f[3:11])), float(min(f[3:]))]
            X.append(vec)
            y.append(si)
    return np.array(X), np.array(y)


def nearest_centroid_accuracy(X, y):
    """最近质心分类器：数据可分性的保守估计。"""
    classes = np.unique(y)
    centroids = np.array([X[y == c].mean(axis=0) for c in classes])
    # 标准化，避免能量量纲主导
    mu, sigma = X.mean(axis=0), X.std(axis=0) + 1e-9
    Xn, Cn = (X - mu) / sigma, (centroids - mu) / sigma
    dists = ((Xn[:, None, :] - Cn[None, :, :]) ** 2).sum(axis=2)
    pred = classes[dists.argmin(axis=1)]
    return (pred == y).mean(), pred


def main():
    print("=" * 70)
    print(" 四态声学特征可分性验证（端侧轻量特征）")
    print("=" * 70)
    X, y = build_dataset(30)
    print(f"\n数据集: {X.shape[0]} 样本, 每态 30 个, 特征维度 {X.shape[1]}")
    print("特征: [RMS能量, 过零率, 频谱通量, 低频带峰值, 频带谷值]\n")

    print(f"{'状态':<8}{'RMS能量':>12}{'过零率':>12}{'频谱通量':>14}")
    print("-" * 50)
    for si, s in enumerate(STATES):
        m = X[y == si].mean(axis=0)
        print(f"{LABELS[s]:<8}{m[0]:>12.4f}{m[1]:>12.4f}{m[2]:>14.1f}")

    acc, pred = nearest_centroid_accuracy(X, y)
    print("\n[最近质心分类结果]")
    print(f"  四态整体可分准确率: {acc*100:.1f}%")
    for si, s in enumerate(STATES):
        mask = y == si
        r = (pred[mask] == si).mean()
        print(f"    {LABELS[s]:<6} 召回率 {r*100:5.1f}%")

    print("\n[结论]")
    if acc >= 0.85:
        print("  端侧轻量特征对四态具有良好区分度(>=85%)，可作为分类模型输入。")
    else:
        print("  部分状态在轻量特征空间中重叠，需引入 Log-Mel 频谱 + 轻量CNN 提升区分度。")
    print("  注: 本测试用合成音频验证特征有效性，真实场景需用现场数据重新标定。")


if __name__ == "__main__":
    main()
