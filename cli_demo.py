#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CLI 演示：端到端展示核心引擎全部能力（离线、无大模型）。

运行: python cli_demo.py
"""
import os
import tempfile

import numpy as np

from core.audio import synth, STATES, STATE_LABELS, detect_switch_envelope
from core.engine import AcousticEngine


def hr(t):
    print("\n" + "=" * 68)
    print(f" {t}")
    print("=" * 68)


def main():
    print("\n" + "#" * 68)
    print("# 工厂设备声纹检测核心引擎 - 端到端演示")
    print("# 全程离线，零网络请求，零大模型调用")
    print("#" * 68)

    engine = AcousticEngine(db_path=":memory:")

    # ---------- 1. 点检模式 ----------
    hr("1. 点检模式：建立基线 + 四态判定")
    engine.add_device("PUMP-001", "1号冷却泵", "pump", "车间A")
    healthy = [synth("loaded", seed=100 + k) for k in range(10)]
    engine.set_baseline("PUMP-001", healthy)
    print("  已建立 PUMP-001 健康基线（10 条负载样本）")
    for state in STATES:
        audio = synth(state, seed=500 + STATES.index(state))
        r = engine.check("PUMP-001", audio)
        print(f"    真实={STATE_LABELS[state]:<3} → 判定={r.state_label:<3} "
              f"置信度={r.confidence:.2f} 相似度={r.similarity:.2f} 结论={r.verdict}")

    # ---------- 2. 统一监听判断 ----------
    hr("2. 统一监听判断：多节点 + 中心融合")
    engine.add_device("FAN-002", "2号风机", "fan", "车间A")
    for i in range(2):
        engine.register_node(f"NODE-{i+1}", "FAN-002", "车间A")
    print("  已注册 2 个监听节点覆盖 FAN-002")

    for state in ["idle", "loaded", "fault"]:
        reports = []
        for i in range(2):
            audio = synth(state, seed=700 + i * 10 + STATES.index(state))
            rep = engine.node_report(f"NODE-{i+1}", audio, noise=0.03)
            reports.append(np.array(rep["report"]))
        result = engine.judge_device("FAN-002", reports)
        print(f"    真实={STATE_LABELS[state]:<3} → 融合判定={result['state_label']:<3} "
              f"置信度={result['confidence']:.2f} 一致度={result['agreement']:.2f} "
              f"结论={result['verdict']}")

    # ---------- 3. 开关机事件 ----------
    hr("3. 开关机事件检测（纯能量包络）")
    on = detect_switch_envelope(synth("start_stop", seed=1))
    steady = detect_switch_envelope(synth("loaded", seed=2))
    print(f"    启停音频 → 检测到开关机事件: {on}")
    print(f"    稳态音频 → 误触发开关机事件: {steady}")

    # ---------- 4. 全局状态 ----------
    hr("4. 全局设备状态表")
    gs = engine.global_state()
    for dev, st in gs.items():
        print(f"    {dev}: {STATE_LABELS.get(st['state'], st['state'])} "
              f"(来源={st['source']}, 置信度={st['confidence']:.2f})")

    # ---------- 5. 特征库迁移 ----------
    hr("5. 特征库导出 / 导入（数据迁移）")
    tmpdir = tempfile.gettempdir()
    path = os.path.join(tmpdir, "acoustic_feature_library.json")
    exp = engine.export_library(path)
    print(f"  导出: {exp.size_bytes/1024:.1f} KB, {exp.item_count} 条目")
    print(f"  校验和(SHA-256): {exp.checksum[:16]}...")
    ok, _ = engine.verify_library(path)
    print(f"  完整性校验: {'通过' if ok else '失败'}")

    # 模拟新设备导入
    engine2 = AcousticEngine(db_path=":memory:")
    imp = engine2.import_library(path)
    print(f"  导入新环境: 设备={imp['devices']}, 基线={imp['baselines']}, "
          f"事件={imp['events']}, 分类器={'恢复' if imp['classifier'] else '未恢复'}")
    r2 = engine2.check("PUMP-001", synth("fault", seed=99))
    print(f"  导入后点检 PUMP-001: {r2.state_label} (证明分类器可用)")

    hr("演示完成")
    print("  全部核心能力（点检/统一监听判断/开关机/特征库迁移）")
    print("  均在离线、无大模型环境下完成。大模型为可选增强层。")


if __name__ == "__main__":
    main()
